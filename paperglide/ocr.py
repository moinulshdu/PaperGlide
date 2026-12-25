"""Text recognition for scanned pages, in a separate process so the window stays smooth."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from . import engine as E

SCALE = 200 / 72


def available():
    return importlib.util.find_spec("rapidocr_onnxruntime") is not None


_W = dict(zip("abcdefghijklmnopqrstuvwxyz", (5, 5.5, 4.5, 5.5, 4.6, 3.2, 5.2, 5.5, 2.8, 3, 5.4, 2.8, 8.4, 5.6, 5.2, 5.5, 5.4, 3.9, 4, 3.6, 5.6, 5.2, 7.4, 5.3, 5.2, 4.6)))
_W.update({c: 7 for c in "ABCDEFGHKLNOPQRSTUVXYZ"} | {"M": 9, "W": 10, "I": 3.6, "J": 5} | {c: 5 for c in "0123456789"} | {c: 2.8 for c in ".,;:'!|"} | {"-": 3.4, "(": 3.8, ")": 3.8})


def add_spaces(text, crop):
    """The recognizer often drops the spaces of English text; the gaps in the picture put them back.

    crop: grey picture of the line, white paper. Words are matched to the inked stretches by width.
    """
    import numpy as np
    if len(text) < 4 or crop.size == 0 or sum(ord(c) > 0x2E80 for c in text) > .3 * len(text):
        return text
    g = crop.astype(np.float32)
    lo, hi = np.percentile(g, 2), np.percentile(g, 90)
    if hi - lo < 40:
        return text
    ink = (g < hi - .4 * (hi - lo)).sum(0) > 0
    xs = np.flatnonzero(ink)
    if len(xs) < 5:
        return text
    rows = np.flatnonzero((g < hi - .4 * (hi - lo)).sum(1) > 0)
    h = rows[-1] - rows[0] + 1
    d = np.diff(xs)
    cut = np.flatnonzero(d > max(2, .13 * h))
    gaps = d[cut] - 1
    # letters are close, words are apart: the biggest step between the two decides
    q = np.sort(gaps[(gaps >= .1 * h) & (gaps <= .75 * h)])
    limit = .25 * h
    if len(q) > 2:
        mid, step = (q[1:] + q[:-1]) / 2, np.diff(q)
        fine = (mid > .17 * h) & (mid < .42 * h)
        if fine.any() and step[fine].max() > .05 * h:
            limit = mid[fine][step[fine].argmax()]
    cut = cut[gaps > limit]
    if len(cut) <= text.strip().count(" "):
        return text                               # every gap already has its space
    a = [xs[0]] + [xs[c + 1] for c in cut]
    b = [xs[c] for c in cut] + [xs[-1]]
    seg = [q - p + 1 for p, q in zip(a, b)]
    chars, had = [], set()                       # letters without spaces; where a space was read
    for c in text:
        if c == " ":
            had.add(len(chars))
        else:
            chars.append(c)
    n, m = len(chars), len(seg)
    if m < 2 or m > n:
        return text
    w = np.array([_W.get(c, 5.2) for c in chars])
    cw = np.concatenate([[0], np.cumsum(w)])
    scale = sum(seg) / cw[-1]
    INF = 1e18
    cost = np.full((m + 1, n + 1), INF)
    prev = np.zeros((m + 1, n + 1), int)
    cost[0, 0] = 0
    for s in range(1, m + 1):
        for j in range(s, n - (m - s) + 1):
            for i in range(max(s - 1, j - 45), j):
                if cost[s - 1, i] >= INF:
                    continue
                e = (cw[j] - cw[i]) * scale - seg[s - 1]
                c = cost[s - 1, i] + e * e / (h * h)
                if j < n:
                    c += -2.5 if j in had else .1
                    c += -.12 if chars[j - 1] in ".,;:)" else 0
                    c += .5 if chars[j] in ".,;:)" else 0
                if c < cost[s, j]:
                    cost[s, j], prev[s, j] = c, i
    out, j = [], n
    for s in range(m, 0, -1):
        i = prev[s, j]
        out.insert(0, "".join(chars[i:j]))
        j = i
    if sum(1 for k in had if k not in np.cumsum([len(x) for x in out])) > len(had) * .34:
        return text                               # the two do not agree: leave the text as it was read
    out = " ".join(out)
    return re.sub(r" ([.,;:)\]])", r"\1", out)


_engine = None


def words_in(a):
    """[(text, x0, y0, x1, y1)] in a picture (RGB array): the numbers of a graph that has no text of its own."""
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR()
    res, _ = _engine(a[..., ::-1].copy())
    return [(t.strip(), min(p[0] for p in b), min(p[1] for p in b), max(p[0] for p in b), max(p[1] for p in b)) for b, t, s in res or [] if float(s) > .4]


def worker(folder):
    """Runs in the helper process: reads 0.png, 1.png ... and writes 0.json, 1.json ..."""
    from rapidocr_onnxruntime import RapidOCR
    ocr = RapidOCR()
    k = 0
    idle = time.time()
    while time.time() - idle < 120:
        png = os.path.join(folder, "%d.png" % k)
        if os.path.exists(png):
            try:
                import cv2
                grey = cv2.imread(png, cv2.IMREAD_GRAYSCALE)
                res, _ = ocr(png)
                box = lambda b: grey[max(0, int(min(p[1] for p in b))):int(max(p[1] for p in b)) + 1, max(0, int(min(p[0] for p in b))):int(max(p[0] for p in b)) + 1]
                out = [[add_spaces(t, box(b)), min(p[0] for p in b), min(p[1] for p in b), max(p[0] for p in b), max(p[1] for p in b)]
                       for b, t, s in (res or []) if float(s) > .5]
            except Exception as ex:
                out = {"error": str(ex)}
            tmp = os.path.join(folder, "%d.tmp" % k)
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(out, fh, default=float)
            os.replace(tmp, os.path.join(folder, "%d.json" % k))
            os.unlink(png)
            k += 1
            idle = time.time()
        elif os.path.exists(os.path.join(folder, "end")) and not os.path.exists(png):
            return 0
        else:
            time.sleep(.05)
    return 0


def order_lines(items, width):
    """Reading order for one or two columns."""
    mid = width / 2
    left = [t for t in items if t[3] < mid + 12]
    right = [t for t in items if t[1] > mid - 12]
    wide = [t for t in items if t not in left and t not in right]
    if len(left) > 5 and len(right) > 5 and len(wide) < .25 * len(items):
        out, prev = [], 0.0
        for y in sorted(t[2] for t in wide) + [1e9]:
            for col in (left, right):
                out += sorted((t for t in col if prev <= t[2] < y), key=lambda t: t[2])
            out += [t for t in wide if t[2] == y and t not in out]
            prev = y
        return out
    return sorted(items, key=lambda t: (round(t[2] / 6), t[1]))


class Recognizer(QObject):
    progress = Signal(int, int)
    finished = Signal(str)            # "" or an error

    def __init__(self, doc, pages, parent=None):
        super().__init__(parent)
        self.doc, self.pages = doc, list(pages)
        self.dir = tempfile.mkdtemp(prefix="paperglide-ocr-")
        self.k = self.sent = 0
        self.p = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("OMP_NUM_THREADS", str(max(1, (os.cpu_count() or 2) - 1)))
        self.p.setProcessEnvironment(env)
        if getattr(sys, "frozen", False):
            args = ["--ocr-worker", self.dir]
        else:
            args = ["-c", "import sys; sys.path.insert(0, %r); from paperglide.ocr import worker; worker(%r)"
                    % (os.path.dirname(os.path.dirname(os.path.abspath(__file__))), self.dir)]
        self.p.start(sys.executable, args)
        self.t = QTimer(self, interval=60)
        self.t.timeout.connect(self._poll)
        self.t.start()
        for _ in range(3):
            self._send()

    def _send(self):
        if self.sent >= len(self.pages):
            return
        n, i, did, d = self.sent, self.pages[self.sent], self.doc.id, self.dir
        self.sent += 1

        def work(e, j):
            im = e.render(did, i, SCALE, annots=False)
            tmp = os.path.join(d, "%d.part" % n)
            im.save(tmp, "PNG")
            os.replace(tmp, os.path.join(d, "%d.png" % n))
        self.doc.eng.submit(work, E.P_NEAR)

    def _poll(self):
        f = os.path.join(self.dir, "%d.json" % self.k)
        if os.path.exists(f):
            with open(f, encoding="utf-8") as fh:
                res = json.load(fh)
            if isinstance(res, dict):
                return self._end(res["error"])
            i = self.pages[self.k]
            items = order_lines([(t, a / SCALE, b / SCALE, c / SCALE, d / SCALE) for t, a, b, c, d in res], self.doc.sizes[i, 0])
            doc = self.doc
            doc.ocr[i] = items
            doc.eng.submit(lambda e, j: e.set_ocr(doc.id, i, items), E.P_VISIBLE)
            doc.texts.pop(i, None)
            doc.index.pages.pop(i, None)
            self.k += 1
            self.progress.emit(self.k, len(self.pages))
            if self.k == len(self.pages):
                return self._end("")
            self._send()
        elif self.p.state() == QProcess.ProcessState.NotRunning:
            msg = bytes(self.p.readAllStandardError()).decode("utf-8", "replace").strip().splitlines()
            self._end(msg[-1] if msg else "The text recognition stopped.")

    def _end(self, err):
        self.t.stop()
        try:
            open(os.path.join(self.dir, "end"), "w").close()
        except OSError:
            pass
        if not self.p.waitForFinished(1500):
            self.p.kill()
            self.p.waitForFinished(1500)
        shutil.rmtree(self.dir, ignore_errors=True)
        if self.k:
            self.doc.index.done = False
            self.doc.start_index()
            self.doc._step = next(self.doc._tick)
            self.doc._after()
        self.finished.emit(err)

    def cancel(self):
        self._end("")
