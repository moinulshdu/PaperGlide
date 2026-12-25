"""Read aloud with the voices of the computer, following along on the page."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys

from PySide6.QtCore import QObject, Signal

from . import textlayout as T


def sentences(pt, start=0):
    """[(start, end, words)] of the running text of a page."""
    body = T.body_size(pt)
    out, buf, a, prev = [], "", None, None
    for ln in T.lines_of(pt):
        if ln.b <= start or ln.size < body * .82 or ln.y0 < pt.h * .045 or ln.y1 > pt.h * .955:
            continue
        s = max(start, ln.a)
        t = T.clean_text(pt, s, ln.b)
        if len(re.findall(r"[A-Za-z]{2,}", t)) < 2 and not re.search(r"[A-Za-z]{4,}", t):
            continue
        if prev is not None and (abs(ln.size - prev.size) > 1.3 or ln.y0 - prev.y1 > 1.1 * ln.h) and buf:
            out.append((a, prev.b, buf))
            buf, a = "", None
        k = s
        for m in re.finditer(r".*?(?:[.!?](?=\s+[A-Z\[(]|\s*$)|$)", t, re.S):
            q = m.group(0).strip()
            if not q:
                continue
            e = min(ln.b, s + int(round((m.end() / max(1, len(t))) * (ln.b - s))))
            if a is None:
                a = k
            buf = (buf[:-1] + q if buf.endswith("-") and q[:1].islower() else (buf + " " + q).strip())
            if re.search(r"[.!?]$", q) and not re.search(r"\b(?:Fig|Figs|Eq|Eqs|Ref|Refs|et al|i\.e|e\.g|vs|Dr|No|ca)\.$", q):
                out.append((a, e, buf))
                buf, a = "", None
            k = e
        prev = ln
    if buf and prev is not None:
        out.append((a, prev.b, buf))
    return [(x, y, z) for x, y, z in out if re.search(r"[A-Za-z]{2,}", z)]


def voice_answers():
    """On Linux the voice service can hang; ask it first, so the window never waits for it."""
    if not sys.platform.startswith("linux") or not shutil.which("spd-say"):
        return True
    try:
        return subprocess.run(["spd-say", "-O"], capture_output=True, timeout=4).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class Reader(QObject):
    stateChanged = Signal(bool)
    message = Signal(str)

    def __init__(self, view, rate=0.0):
        super().__init__(view)
        self.view, self.tts, self.rate = view, None, rate
        self.queue, self.page, self.on, self.paused = [], 0, False, False

    def start(self, page=None, char=0):
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech
            if self.tts is None and voice_answers():
                self.tts = QTextToSpeech(self)
                self.tts.setRate(self.rate)
                self.tts.stateChanged.connect(self._state)
        except Exception:
            self.tts = None
        if self.tts is None or not self.tts.availableVoices():
            self.message.emit("This computer's voice does not answer. On Linux, install speech-dispatcher and espeak-ng.")
            return
        self.stop()
        self.on, self.paused = True, False
        self.page = self.view.current() if page is None else page
        self._load(char)
        self.stateChanged.emit(True)

    def _load(self, char=0):
        doc = self.view.doc
        if doc is None or self.page >= doc.n:
            return self.stop()

        def go(tx):
            if not self.on:
                return
            self.queue = sentences(tx[self.page], char)
            if not self.queue:
                self.page += 1
                return self._load()
            self._say()
        self.view.with_texts([self.page], go)

    def _say(self):
        if not self.queue:
            self.page += 1
            return self._load()
        a, b, t = self.queue.pop(0)
        v = self.view
        v.speak = (self.page, a, b)
        pt = v.doc.texts.get(self.page)
        r = T.sel_rects(pt, a, b) if pt else []
        if r:
            q = v.screen_rect(self.page, r[0])
            if q.top() < 0 or q.bottom() > v.viewport().height() * .8:
                v.smooth_to(v.tops[self.page] + r[0][1] * v.zoom - v.viewport().height() * .25)
        v.viewport().update()
        self._speaking = False
        self.tts.say(t)

    def _state(self, s):
        n = getattr(s, "name", str(s))
        if n == "Speaking":
            self._speaking = True
        elif n == "Ready" and self.on and not self.paused and getattr(self, "_speaking", False):
            self._speaking = False
            self._say()
        elif n == "Error" and self.on:
            self.stop()
            self.message.emit("Reading aloud stopped because the computer's voice reported a problem.")

    def pause(self):
        if self.on:
            self.paused = not self.paused
            (self.tts.pause if self.paused else self.tts.resume)()

    def set_rate(self, r):
        self.rate = r
        if self.tts:
            self.tts.setRate(r)

    def stop(self):
        was, self.on = self.on, False
        self.queue = []
        if self.tts:
            self.tts.stop()
        self.view.speak = None
        self.view.viewport().update()
        if was:
            self.stateChanged.emit(False)
