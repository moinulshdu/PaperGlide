"""The PDF engine: everything that touches PDFium runs on one background thread.

The window never calls PDFium itself, so scrolling and typing never wait for a
page to be drawn. Jobs carry a priority (visible page first) and can be
cancelled, also in the middle of drawing a slow page.

All positions given to the rest of the app are in "view points": 1/72 inch,
origin at the top left of the page as it is shown, y downwards.
"""
from __future__ import annotations

import collections
import ctypes as C
import heapq
import html
import itertools
import os
import threading
import unicodedata
import traceback

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as R
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage

IN_MEMORY_LIMIT = 120 * 1024 * 1024     # smaller files are read whole, so other programs can replace them
MAX_LOADED = 14                         # PDFs kept open inside PDFium; the rest reopen in about 1 ms

P_VISIBLE, P_TEXT, P_NEAR, P_THUMB, P_INDEX = 0, 5, 10, 20, 30


class PasswordNeeded(Exception):
    pass


class Job:
    __slots__ = ("fn", "done", "cancelled", "result", "error", "notify")

    def __init__(self, fn, done=None):
        self.fn, self.done = fn, done
        self.cancelled = False
        self.result = self.error = None
        self.notify = threading.Event()

    def cancel(self):
        self.cancelled = True


class Handle:
    """One PDF as PDFium sees it."""

    def __init__(self, path, password=None):
        self.path, self.password = path, password
        self.buf = None
        src = path
        try:
            if os.path.getsize(path) <= IN_MEMORY_LIMIT:
                with open(path, "rb") as fh:
                    self.buf = src = fh.read()
        except OSError:
            raise
        try:
            self.pdf = pdfium.PdfDocument(src, password=password)
        except pdfium.PdfiumError as ex:
            if "password" in str(ex).lower():
                raise PasswordNeeded(str(ex))
            raise
        self.has_forms = False
        try:
            if self.pdf.get_formtype():
                self.pdf.init_forms()
                self.has_forms = self.pdf.formenv is not None
        except Exception:
            self.has_forms = False
        self.stripped = set()
        self.pages = collections.OrderedDict()

    def page(self, i, strip=None):
        p = self.pages.get(i)
        if p is None:
            p = self.pdf[i]
            if strip and i not in self.stripped:
                for k in sorted(strip.get(i, ()), reverse=True):
                    R.FPDFPage_RemoveAnnot(p.raw, k)
                self.stripped.add(i)
            self.pages[i] = p
            while len(self.pages) > 6:
                _, old = self.pages.popitem(last=False)
                old.close()
        else:
            self.pages.move_to_end(i)
        return p

    def close(self):
        for p in self.pages.values():
            try:
                p.close()
            except Exception:
                pass
        self.pages.clear()
        try:
            self.pdf.close()
        except Exception:
            pass
        self.buf = None


# ------------------------------------------------------------------ letters
_M, _NAME, _FLAGS = R.FS_MATRIX(), C.create_string_buffer(200), C.c_int()
# Symbol fonts of journals (mostly RSC and Elsevier) whose letters stand for other signs
SYMBOLS = {
    "AdvPi1": {"D": "\u0394", "4": ">", "m": "\u00b5"}, "AdvPi2": {"y": "\u03b8", "b": "\u03b2", "k": "\u03ba"},
    "AdvP4C4E74": {"\u00bd": "[", "\x03": "]", "\u00bc": "=", "\u00fe": "+", "\x02": "\u2212", "\u00f0": "(", "\u00de": ")", "\x04": "\u2248"}, "AdvP4C4E46": {"\x02": "(", "\x03": ")", "\x04": "[", "\x05": "]", "X": "\u2211", "P": "\u2211"},
    "AdvEls-ent4": {"o": "<"}, "AdvEls-ent5": {"c": "\u226b", "Z": "\u2265"}, "AdvEls-ent7": {"E": "\u2248", "B": "\u223c"},
    "ChemBats2": {")": "=", "(": "\u00b1"}}
_PI = dict(zip("123456@#~!${%}", "+\u2212\u00d7\u00f7=\u00b1[]()"))
_PI.update({"$": "{", "%": "}"})
_PI.update(zip("abgdezhuiklmnjprstyfxcvDGULJPSYFCV", "\u03b1\u03b2\u03b3\u03b4\u03b5\u03b6\u03b7\u03b8\u03b9\u03ba\u03bb\u03bc\u03bd\u03be\u03c0\u03c1\u03c3\u03c4\u03c5\u03c6\u03c7\u03c8\u03c9\u0394\u0393\u0398\u039b\u039e\u03a0\u03a3\u03a5\u03a6\u03a8\u03a9"))
SYMBOLS["Universal-GreekwithMathPi"] = SYMBOLS["MathematicalPi-One"] = _PI          # Academic Press, AIP and others, up to about 2002
SYMBOLS["Universal-GreekwithMathPi"] = dict(_PI, **{";": "\u223c", "\u00ab": "\u03b5", "\u00de": "\u2260", "\\": "\u0127", "(": "\u2211"})
SYMBOLS["MathematicalPi-One"] = dict(_PI, **{".": ">", ",": "<"})
SYMBOLS["MathematicalPi-Three"] = {"u": "|", "U": "|", "J": "}", "E": "\u222b", "S": "(", "D": ")"}
SYMBOLS["Universal-NewswithCommPi"] = {"8": "\u2032"}
SYMBOLS["AdvP4C4E51"] = {":": ".", ";": ","}
_ADV = {"\u00bc": "=", "\u00fe": "+", "\u00f0": "(", "\u00de": ")"}         # the mathematics fonts of Springer and Elsevier
SYMBOLS["AdvMacMthSyN"] = dict(_ADV, **{"\x02": "\u2212"})
_MAYBE = {c for t in SYMBOLS.values() for c in t}


def _scale(tp, k):
    """Many PDFs say "size 1" and enlarge the letters with a matrix."""
    if not R.FPDFText_GetMatrix(tp, k, C.byref(_M)):
        return 1.0
    s = (_M.c * _M.c + _M.d * _M.d) ** .5
    return s if .01 < s < 1000 else 1.0


def _symbols(tp, chars):
    for k, c in enumerate(chars):
        if c in _MAYBE and R.FPDFText_GetFontInfo(tp, k, _NAME, 200, C.byref(_FLAGS)):
            f = _NAME.value.decode("latin-1").split("+")
            t = SYMBOLS.get(f[-1]) or SYMBOLS.get(f[0]) or (_ADV if f[0].startswith("Adv") or f[-1].startswith("Adv") else None)
            if t and c in t:
                chars[k] = t[c]


class PageText:
    """Characters of one page with their boxes (numpy arrays, view points)."""
    __slots__ = ("chars", "text", "box", "loose", "size", "bold", "lines", "stacks", "w", "h", "ocr", "_words", "_cites", "turn", "pw", "ph")

    def __init__(self, chars, box, loose, size, bold, w, h, ocr=False):
        self.chars, self.box, self.loose, self.size, self.bold = chars, box, loose, size, bold
        self.text = "".join(chars)
        self.w, self.h, self.ocr = w, h, ocr
        self.lines = self.stacks = None
        self._words = self._cites = None
        self.pw, self.ph = w, h
        self.turn = 0
        n = min(len(chars), 6000)
        if n > 30 and not ocr:
            c = np.stack([(box[:n, 0] + box[:n, 2]) / 2, (box[:n, 1] + box[:n, 3]) / 2], 1)
            ok = (box[:n, 2] > box[:n, 0]) & (size[:n] > 0)
            d = np.diff(c[ok], axis=0)
            near = (np.abs(d).sum(1) > .3) & (np.abs(d).max(1) < 2.2 * np.maximum(size[:n][ok][1:], 4))
            d = d[near]
            if len(d) > 25:
                vert = np.abs(d[:, 1]) > 1.5 * np.abs(d[:, 0])
                if vert.mean() > .6:                      # text runs up or down: work in a turned frame
                    self.turn = 1 if (d[vert, 1] > 0).mean() > .5 else -1
                    self.box, self.loose = self._turned(box), self._turned(loose)
                    self.w, self.h = h, w

    def _turned(self, b):
        out = np.empty_like(b)
        if self.turn == 1:                                # reading downwards
            out[:, 0], out[:, 2] = b[:, 1], b[:, 3]
            out[:, 1], out[:, 3] = self.pw - b[:, 2], self.pw - b[:, 0]
        else:                                             # reading upwards
            out[:, 0], out[:, 2] = self.ph - b[:, 3], self.ph - b[:, 1]
            out[:, 1], out[:, 3] = b[:, 0], b[:, 2]
        empty = (b[:, 2] <= b[:, 0]) & (b[:, 3] <= b[:, 1])
        out[empty] = 0
        return out

    def point_in(self, x, y):
        """Page position -> the frame in which the text is horizontal."""
        return (x, y) if not self.turn else (y, self.pw - x) if self.turn == 1 else (self.ph - y, x)

    def rect_in(self, r):
        if not self.turn:
            return r
        a, b = self.point_in(r[0], r[1]), self.point_in(r[2], r[3])
        return min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])

    def rect_out(self, r):
        if not self.turn:
            return r
        if self.turn == 1:
            return self.pw - r[3], r[0], self.pw - r[1], r[2]
        return r[1], self.ph - r[2], r[3], self.ph - r[0]


class Engine(QObject):
    _deliver = Signal(object)

    def __init__(self):
        super().__init__()
        self._deliver.connect(self._on_deliver, Qt.ConnectionType.QueuedConnection)
        self._heap, self._count = [], itertools.count()
        self._cv = threading.Condition()
        self._stop = False
        self._handles = collections.OrderedDict()     # docid -> Handle
        self._sources = {}                            # docid -> (path, password)
        self._strip = {}                              # docid -> {page: [annotation indexes drawn by the app]}
        self._formvals = {}                           # docid -> list of replayable form actions
        self._ocr = {}                                # (docid, page) -> [(text, x0, y0, x1, y1)]
        self._current = None
        self._thread = threading.Thread(target=self._run, name="pdf-engine", daemon=True)
        self._thread.start()

    # ---------------------------------------------------------- queue
    def submit(self, fn, prio=P_NEAR, done=None) -> Job:
        """Run fn(engine, job) on the engine thread; done(job) is called in the window's thread."""
        job = Job(fn, done)
        with self._cv:
            heapq.heappush(self._heap, (prio, next(self._count), job))
            self._cv.notify()
        return job

    def call(self, fn, timeout=30):
        """Run and wait (used for saving and by the tests, never while scrolling)."""
        job = self.submit(fn, -10)
        if not job.notify.wait(timeout):
            job.cancel()
            raise TimeoutError("The PDF engine did not answer in time.")
        if job.error:
            raise job.error
        return job.result

    def pending(self):
        with self._cv:
            return len(self._heap) + (self._current is not None)

    def shutdown(self):
        with self._cv:
            self._stop = True
            for _, _, j in self._heap:
                j.cancel()
            if self._current:
                self._current.cancel()
            self._cv.notify()
        self._thread.join(5)

    def _on_deliver(self, job):
        if job.done and not job.cancelled:
            job.done(job)

    def _run(self):
        while True:
            with self._cv:
                self._current = None
                while not self._heap and not self._stop:
                    self._cv.wait()
                if self._stop:
                    break
                _, _, job = heapq.heappop(self._heap)
                self._current = job
            if not job.cancelled:
                try:
                    job.result = job.fn(self, job)
                except Exception as ex:
                    job.error = ex
                    if not isinstance(ex, (PasswordNeeded, KeyError, OSError)):
                        traceback.print_exc()
                if job.done and not job.cancelled:
                    try:
                        self._deliver.emit(job)
                    except RuntimeError:
                        break
            job.notify.set()
        for h in self._handles.values():
            h.close()
        self._handles.clear()

    # ---------------------------------------------------------- documents (engine thread)
    def register(self, docid, path, password=None):
        self._sources[docid] = (path, password)

    def set_strip(self, docid, strip):
        self._strip[docid] = strip

    def handle(self, docid) -> Handle:
        h = self._handles.get(docid)
        if h is None:
            path, pw = self._sources[docid]
            h = Handle(path, pw)
            self._handles[docid] = h
            for act in self._formvals.get(docid, ()):
                self._form_apply(h, docid, *act)
            while len(self._handles) > MAX_LOADED:
                _, old = self._handles.popitem(last=False)
                old.close()
        else:
            self._handles.move_to_end(docid)
        return h

    def page(self, docid, i):
        return self.handle(docid).page(i, self._strip.get(docid))

    def drop(self, docid, forget=True):
        """Close a PDF inside PDFium. forget=False keeps its source for reopening."""
        h = self._handles.pop(docid, None)
        if h:
            h.close()
        if forget:
            for d in (self._sources, self._strip, self._formvals):
                d.pop(docid, None)
            for k in [k for k in self._ocr if k[0] == docid]:
                del self._ocr[k]

    # ---------------------------------------------------------- facts about a file
    def info(self, docid):
        h = self.handle(docid)
        n = len(h.pdf)
        sizes = np.zeros((n, 2))
        fs = R.FS_SIZEF()
        for i in range(n):
            if R.FPDF_GetPageSizeByIndexF(h.pdf.raw, i, C.byref(fs)):
                sizes[i] = fs.width, fs.height
            else:
                sizes[i] = 612, 792
        sizes[sizes < 1] = 612
        meta = {}
        try:
            meta = {k: html.unescape(v) for k, v in h.pdf.get_metadata_dict().items() if v}
        except Exception:
            pass
        return {"pages": n, "sizes": sizes, "meta": meta, "forms": h.has_forms}

    def outline(self, docid):
        h = self.handle(docid)
        out = []
        try:
            for bm in h.pdf.get_toc(max_depth=8):
                title = (bm.get_title() or "").strip()
                dest = bm.get_dest()
                page, y = None, 0.0
                if dest:
                    page = dest.get_index()
                    y = self._dest_y(docid, dest.raw, page)
                if title:
                    out.append((bm.level, title, page, y))
        except Exception:
            traceback.print_exc()
        return out

    def _dest_y(self, docid, dest, page):
        """Height of a link target on its page, without loading the page."""
        if page is None or page < 0:
            return 0.0
        hx, hy, hz = C.c_int(), C.c_int(), C.c_int()
        x, y, z = C.c_float(), C.c_float(), C.c_float()
        if R.FPDFDest_GetLocationInPage(dest, C.byref(hx), C.byref(hy), C.byref(hz),
                                        C.byref(x), C.byref(y), C.byref(z)) and hy.value:
            m = self.matrix(docid, page)
            vx = x.value if hx.value else 0.0
            return max(0.0, float(m[1] * vx + m[3] * y.value + m[5]))
        return 0.0

    def matrix(self, docid, i):
        """(a b c d e f): view x = a*X + c*Y + e, view y = b*X + d*Y + f for PDF position X, Y."""
        p = self.page(docid, i)
        w, h = p.get_size()
        k = 1000.0
        W, H = int(w * k), int(h * k)
        pts = []
        dx, dy = C.c_int(), C.c_int()
        for X, Y in ((0, 0), (100, 0), (0, 100)):
            R.FPDF_PageToDevice(p.raw, 0, 0, W, H, 0, float(X), float(Y), C.byref(dx), C.byref(dy))
            pts.append((dx.value / W * w, dy.value / H * h))
        (ox, oy), (ax, ay), (bx, by) = pts
        return ((ax - ox) / 100, (ay - oy) / 100, (bx - ox) / 100, (by - oy) / 100, ox, oy)

    # ---------------------------------------------------------- drawing
    def render(self, docid, i, scale, clip=None, job=None, transparent=False, annots=True, night=False):
        """Draw page i. scale = pixels per point; clip = (x0, y0, x1, y1) in view points."""
        h = self.handle(docid)
        p = self.page(docid, i)
        w, ht = p.get_size()
        x0, y0, x1, y1 = clip or (0, 0, w, ht)
        W, H = max(1, round((x1 - x0) * scale)), max(1, round((y1 - y0) * scale))
        img = QImage(W, H, QImage.Format.Format_ARGB32 if transparent else QImage.Format.Format_RGB32)
        if img.isNull():
            raise MemoryError("This picture is too large.")
        img.fill(0x00FFFFFF if transparent else 0xFFFFFFFF)
        mv = img.bits()
        buf = (C.c_char * mv.nbytes).from_buffer(mv)
        bm = R.FPDFBitmap_CreateEx(W, H, R.FPDFBitmap_BGRA if transparent else R.FPDFBitmap_BGRx,
                                   C.cast(buf, C.c_void_p), img.bytesPerLine())
        try:
            sx, sy = -round(x0 * scale), -round(y0 * scale)
            sw, sh = max(1, round(w * scale)), max(1, round(ht * scale))
            flags = R.FPDF_ANNOT if annots else 0
            if job is not None:
                pause = R.IFSDK_PAUSE(version=1)
                cb = type(pause.NeedToPauseNow)(lambda _p: 1 if job.cancelled else 0)
                pause.NeedToPauseNow = cb
                st = R.FPDF_RenderPageBitmap_Start(bm, p.raw, sx, sy, sw, sh, 0, flags, C.byref(pause))
                while st == R.FPDF_RENDER_TOBECONTINUED and not job.cancelled:
                    st = R.FPDF_RenderPage_Continue(p.raw, C.byref(pause))
                R.FPDF_RenderPage_Close(p.raw)
                if job.cancelled:
                    return None
            else:
                R.FPDF_RenderPageBitmap(bm, p.raw, sx, sy, sw, sh, 0, flags)
            if h.has_forms and annots:
                R.FPDF_FFLDraw(h.pdf.formenv.raw, bm, p.raw, sx, sy, sw, sh, 0, 0)
        finally:
            R.FPDFBitmap_Destroy(bm)
        del buf, mv
        if night:
            night_colors(img)
        return img

    # ---------------------------------------------------------- text
    def text(self, docid, i) -> PageText:
        p = self.page(docid, i)
        w, h = p.get_size()
        if (docid, i) in self._ocr:
            return self._ocr_text(self._ocr[docid, i], w, h)
        tp = R.FPDFText_LoadPage(p.raw)
        try:
            n = max(0, R.FPDFText_CountChars(tp)) if tp else 0
            chars = [""] * n
            box = np.zeros((n, 4))
            loose = np.zeros((n, 4), dtype=np.float32)
            size = np.zeros(n, dtype=np.float32)
            bold = np.zeros(n, dtype=bool)
            l, r, b, t = C.c_double(), C.c_double(), C.c_double(), C.c_double()
            rf = R.FS_RECTF()
            L, RR, B, T, RF = C.byref(l), C.byref(r), C.byref(b), C.byref(t), C.byref(rf)
            uni, cbox, lbox = R.FPDFText_GetUnicode, R.FPDFText_GetCharBox, R.FPDFText_GetLooseCharBox
            fsz, fwt = R.FPDFText_GetFontSize, R.FPDFText_GetFontWeight
            high = 0
            for k in range(n):
                u = uni(tp, k)
                if 0xDC00 <= u < 0xE000 and high:                 # letters of formulas are stored in two halves
                    chars[k - 1] = (unicodedata.normalize("NFKC", chr(0x10000 + (high - 0xD800) * 1024 + u - 0xDC00)) + "\ufffd")[:1]
                    chars[k], high = "\u200b", 0
                    continue
                high = u if 0xD800 <= u < 0xDC00 else 0
                chars[k] = chr(u) if 0 < u < 0xD800 or 0xDFFF < u < 0x110000 else ("" if u == 0 else "\ufffd")
                if len(chars[k]) != 1:
                    chars[k] = "\ufffd"
                if u in (10, 13):
                    continue
                if cbox(tp, k, L, RR, B, T):
                    box[k] = l.value, b.value, r.value, t.value
                if lbox(tp, k, RF):
                    loose[k] = rf.left, rf.bottom, rf.right, rf.top
                size[k] = fsz(tp, k) * _scale(tp, k)
                bold[k] = fwt(tp, k) >= 600
            _symbols(tp, chars)
            for k in range(1, n - 1):                      # joined letters and the ohm, which some fonts leave without a name
                if "\x1b" <= chars[k] <= "\x1f" and (chars[k - 1].islower() or chars[k + 1].islower()):
                    chars[k] = "\ufb00\ufb01\ufb02\ufb03\ufb04"[ord(chars[k]) - 27]
                elif chars[k] == "\x7f" and chars[k - 1] in "kMG \u00b5\u03bc0123456789":
                    chars[k] = "\u03a9"
        finally:
            if tp:
                R.FPDFText_ClosePage(tp)
        m = self.matrix(docid, i)
        box, loose = _map_boxes(box, m), _map_boxes(loose, m)
        return PageText(chars, box, loose, size, bold, w, h)

    @staticmethod
    def _ocr_text(items, w, h):
        chars, box, size = [], [], []
        for text, x0, y0, x1, y1 in items:
            if chars:
                chars.append("\n")
                box.append((0, 0, 0, 0))
                size.append(0)
            text = text.strip()
            step = (x1 - x0) / max(1, len(text))
            for k, ch in enumerate(text):
                chars.append(ch)
                box.append((x0 + k * step, y0, x0 + (k + 1) * step, y1))
                size.append((y1 - y0) * .8)
        a = np.array(box, dtype=float).reshape(-1, 4)
        return PageText(chars, a, a.copy(), np.array(size, dtype=np.float32), np.zeros(len(chars), bool), w, h, True)

    def set_ocr(self, docid, i, items):
        self._ocr[docid, i] = items

    def plain_text(self, docid, i):
        """Only the words, for searching many files quickly."""
        if (docid, i) in self._ocr:
            return "\n".join(t[0] for t in self._ocr[docid, i])
        p = self.page(docid, i)
        tp = p.get_textpage()
        try:
            return tp.get_text_range()
        finally:
            tp.close()

    def ident(self, docid):
        """The number that a PDF keeps for life, also when it is saved again; b"" when it has none."""
        import ctypes
        f = self.handle(docid).pdf.raw
        n = R.FPDF_GetFileIdentifier(f, 0, None, 0)
        if not 1 < n < 500:
            return b""
        b = ctypes.create_string_buffer(n)
        R.FPDF_GetFileIdentifier(f, 0, b, n)
        return b.raw[:n - 1]

    def links(self, docid, i):
        """[(x0, y0, x1, y1, kind, target)]: kind 'page' -> (page, y), 'uri' -> address."""
        h = self.handle(docid)
        p = self.page(docid, i)
        m = self.matrix(docid, i)
        out = []
        pos, link, rf = C.c_int(0), R.FPDF_LINK(), R.FS_RECTF()
        while R.FPDFLink_Enumerate(p.raw, C.byref(pos), C.byref(link)):
            if not R.FPDFLink_GetAnnotRect(link, C.byref(rf)):
                continue
            box = _map_boxes(np.array([[rf.left, rf.bottom, rf.right, rf.top]], dtype=float), m)[0]
            dest = R.FPDFLink_GetDest(h.pdf.raw, link)
            action = R.FPDFLink_GetAction(link)
            if not dest and action:
                kind = R.FPDFAction_GetType(action)
                if kind == R.PDFACTION_GOTO:
                    dest = R.FPDFAction_GetDest(h.pdf.raw, action)
                elif kind == R.PDFACTION_URI:
                    n = R.FPDFAction_GetURIPath(h.pdf.raw, action, None, 0)
                    b = C.create_string_buffer(n)
                    R.FPDFAction_GetURIPath(h.pdf.raw, action, b, n)
                    out.append((*box, "uri", b.value.decode("utf-8", "replace")))
                    continue
            if dest:
                pg = R.FPDFDest_GetDestPageIndex(h.pdf.raw, dest)
                if pg >= 0:
                    out.append((*box, "page", (pg, self._dest_y(docid, dest, pg))))
        return out

    def graphics(self, docid, i):
        """Boxes of pictures and drawings: [(x0, y0, x1, y1, is_image, pixel_width)]."""
        p = self.page(docid, i)
        m = self.matrix(docid, i)
        boxes, extra = [], []
        n = R.FPDFPage_CountObjects(p.raw)
        l, b, r, t = C.c_float(), C.c_float(), C.c_float(), C.c_float()
        pw, ph = C.c_uint(), C.c_uint()
        for k in range(min(n, 40000)):
            o = R.FPDFPage_GetObject(p.raw, k)
            ty = R.FPDFPageObj_GetType(o)
            if ty not in (R.FPDF_PAGEOBJ_PATH, R.FPDF_PAGEOBJ_IMAGE, R.FPDF_PAGEOBJ_SHADING, R.FPDF_PAGEOBJ_FORM):
                continue
            if not R.FPDFPageObj_GetBounds(o, C.byref(l), C.byref(b), C.byref(r), C.byref(t)):
                continue
            px = 0
            if ty == R.FPDF_PAGEOBJ_IMAGE and R.FPDFImageObj_GetImagePixelSize(o, C.byref(pw), C.byref(ph)):
                px = pw.value
            boxes.append((l.value, b.value, r.value, t.value))
            extra.append((ty in (R.FPDF_PAGEOBJ_IMAGE, R.FPDF_PAGEOBJ_FORM), px))
        if not boxes:
            return []
        a = _map_boxes(np.array(boxes, dtype=float), m)
        return [(*map(float, a[k]), *extra[k]) for k in range(len(boxes))]

    # ---------------------------------------------------------- forms
    def fields(self, docid, i):
        """Fillable fields: dicts with rect, type, name, value, options, checked, index."""
        h = self.handle(docid)
        if not h.has_forms:
            return []
        p, fe, m = self.page(docid, i), h.pdf.formenv.raw, self.matrix(docid, i)
        out = []
        for k in range(R.FPDFPage_GetAnnotCount(p.raw)):
            a = R.FPDFPage_GetAnnot(p.raw, k)
            try:
                if R.FPDFAnnot_GetSubtype(a) != R.FPDF_ANNOT_WIDGET:
                    continue
                rf = R.FS_RECTF()
                R.FPDFAnnot_GetRect(a, C.byref(rf))
                ty = R.FPDFAnnot_GetFormFieldType(fe, a)
                fl = R.FPDFAnnot_GetFormFieldFlags(fe, a)
                box = _map_boxes(np.array([[rf.left, rf.bottom, rf.right, rf.top]], dtype=float), m)[0]
                opts = []
                for j in range(max(0, R.FPDFAnnot_GetOptionCount(fe, a))):
                    opts.append(_wstr(lambda b, n: R.FPDFAnnot_GetOptionLabel(fe, a, j, b, n)))
                out.append(dict(index=k, page=i, rect=tuple(map(float, box)), type=ty, options=opts,
                                name=_wstr(lambda b, n: R.FPDFAnnot_GetFormFieldName(fe, a, b, n)),
                                value=_wstr(lambda b, n: R.FPDFAnnot_GetFormFieldValue(fe, a, b, n)),
                                checked=bool(R.FPDFAnnot_IsChecked(fe, a)),
                                readonly=bool(fl & 1), multiline=bool(fl & (1 << 12)) and ty == R.FPDF_FORMFIELD_TEXTFIELD))
            finally:
                R.FPDFPage_CloseAnnot(a)
        return out

    def form_set(self, docid, i, rect, ty, value):
        """Fill one field; remembered so it survives closing the file inside PDFium."""
        act = (i, rect, ty, value)
        lst = self._formvals.setdefault(docid, [])
        self._form_apply(self.handle(docid), docid, *act)
        lst.append(act)
        return self.fields(docid, i)

    def _form_apply(self, h, docid, i, rect, ty, value):
        if not h.has_forms:
            return
        p, fe = h.page(i, self._strip.get(docid)), h.pdf.formenv.raw
        m = self.matrix(docid, i) if docid in self._handles else None
        if m is None:
            return
        if ty in (R.FPDF_FORMFIELD_COMBOBOX, R.FPDF_FORMFIELD_LISTBOX) and isinstance(value, str):
            f = next((f for f in self.fields(docid, i) if max(abs(a - b) for a, b in zip(f["rect"], rect)) < .5), None)
            if f and value in f["options"]:
                value = f["options"].index(value)
        X, Y = _unmap((rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2, m)
        R.FORM_OnMouseMove(fe, p.raw, 0, X, Y)
        R.FORM_OnLButtonDown(fe, p.raw, 0, X, Y)
        R.FORM_OnLButtonUp(fe, p.raw, 0, X, Y)
        if ty in (R.FPDF_FORMFIELD_TEXTFIELD, R.FPDF_FORMFIELD_COMBOBOX) and isinstance(value, str):
            R.FORM_SelectAllText(fe, p.raw)
            enc = (value + "\0").encode("utf-16-le")
            b = (C.c_ushort * (len(enc) // 2)).from_buffer_copy(enc)
            R.FORM_ReplaceSelection(fe, p.raw, b)
        elif isinstance(value, int) and ty in (R.FPDF_FORMFIELD_COMBOBOX, R.FPDF_FORMFIELD_LISTBOX):
            R.FORM_SetIndexSelected(fe, p.raw, value, 1)
        R.FORM_ForceToKillFocus(fe)


# -------------------------------------------------------------- helpers
def _wstr(get):
    n = get(None, 0)
    if n <= 2:
        return ""
    buf = (C.c_ushort * (n // 2 + 1))()
    get(buf, n)
    return bytes(buf)[:n - 2].decode("utf-16-le", "replace")


def _map_boxes(b, m):
    if not len(b):
        return b
    a, bb, c, d, e, f = m
    x = np.stack([a * b[:, 0] + c * b[:, 1] + e, a * b[:, 2] + c * b[:, 3] + e], 1)
    y = np.stack([bb * b[:, 0] + d * b[:, 1] + f, bb * b[:, 2] + d * b[:, 3] + f], 1)
    out = np.stack([x.min(1), y.min(1), x.max(1), y.max(1)], 1)
    return out


def _unmap(x, y, m):
    a, b, c, d, e, f = m
    det = a * d - b * c
    x, y = x - e, y - f
    return (d * x - c * y) / det, (-b * x + a * y) / det


_NIGHT = [np.array([lo + (hi - lo) * v / 255 for v in range(256)], dtype=np.uint8)
          for lo, hi in ((0x2C, 0xF0), (0x26, 0xEA), (0x1E, 0xE6))]      # B, G, R


def night_colors(img: QImage):
    """Dark page, light text; the colors of figures keep their hue."""
    mv = img.bits()
    a = np.frombuffer(mv, dtype=np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width() * 4]
    a = a.reshape(img.height(), img.width(), 4)
    step = 400
    for y in range(0, a.shape[0], step):
        px = a[y:y + step, :, :3]
        mx = np.maximum(np.maximum(px[..., 0], px[..., 1]), px[..., 2]).astype(np.int16)
        mn = np.minimum(np.minimum(px[..., 0], px[..., 1]), px[..., 2])
        shift = 255 - mx - mn
        for c in range(3):
            px[..., c] = _NIGHT[c][(px[..., c] + shift).clip(0, 255).astype(np.uint8)]
