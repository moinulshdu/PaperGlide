"""Read aloud: prepares the next sentences while one is playing and follows along on the page."""
from __future__ import annotations

import collections
import os
import shutil
import subprocess
import sys
import threading

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal

from . import engine as E
from . import science
from . import textlayout as T
from . import voice as V
from .analysis import index_page

AHEAD = 5                       # sentences made ready in advance
_voice = V.Voice()


def voice_answers():
    """On Linux the voice service can hang; ask it first, so the window never waits for it."""
    if not sys.platform.startswith("linux") or not shutil.which("spd-say"):
        return True
    try:
        return subprocess.run(["spd-say", "-O"], capture_output=True, timeout=4).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# ------------------------------------------------------------------ the text of a paper
def known_word(w):
    return _voice.speller().known(w)


def prepare(e, doc, options, own):
    """On the engine thread: everything the reader must know about the whole paper."""
    text = []
    for i in range(min(doc.n, 400)):
        try:
            text.append(e.plain_text(doc.id, i))
        except Exception:
            text.append("")
    ab = science.find_abbreviations("\n".join(text))
    return science.Reader(ab, own, options, (), known_word)


def page_script(e, doc, r, i, cache):
    """The sentences of page i (engine thread). cache keeps the neighbouring pages."""
    def get(k):
        if not 0 <= k < doc.n:
            return None
        if k not in cache:
            ix = doc.index.pages.get(k) or index_page(e, doc.id, k, doc.n)
            cache[k] = (e.text(doc.id, k), ix)
            while len(cache) > 6:
                cache.pop(next(iter(cache)))
        return cache[k]
    me, before, after = get(i), get(i - 1), get(i + 1)
    near = [q for q in (before, me, after, get(i + 2) if after else None, get(i - 2) if before else None) if q]
    r.furniture |= science.furniture_of([q[0] for q in near])
    refs = False
    for k in range(i):
        ix = doc.index.pages.get(k)
        if ix is not None:
            refs = science.ends_in_references(ix, refs)
    if before is not None and i - 1 not in doc.index.pages:
        refs = science.ends_in_references(before[1], refs)
    return science.page_items(r, me[0], me[1], after, before, refs)


# ------------------------------------------------------------------ the loudspeaker
class Speaker:
    """Plays float32 sound at 24 kHz and knows how much of it was heard."""

    def __init__(self, parent):
        self.sink = self.io = None
        self.written = 0
        self.clock = None
        self.pending = collections.deque()
        if os.environ.get("PAPERGLIDE_SILENT"):
            import time
            self.clock = [time.monotonic(), 0.0, True]            # tests: no loudspeaker is needed
            self.fmt = None
            return
        from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
        dev = QMediaDevices.defaultAudioOutput()
        if dev.isNull():
            raise OSError("no loudspeaker")
        f = QAudioFormat()
        f.setSampleRate(V.RATE)
        f.setChannelCount(1)
        f.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not dev.isFormatSupported(f):
            f = dev.preferredFormat()
            if f.sampleFormat() not in (QAudioFormat.SampleFormat.Int16, QAudioFormat.SampleFormat.Float):
                f.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self.fmt, self.float = f, f.sampleFormat() == QAudioFormat.SampleFormat.Float
        self.sink = QAudioSink(dev, f, parent)
        self.sink.setBufferSize(int(f.bytesForDuration(260000)))
        self.io = self.sink.start()
        if self.io is None:
            raise OSError("the loudspeaker did not start")

    def convert(self, a):
        if self.clock:
            return a
        r, ch = self.fmt.sampleRate(), self.fmt.channelCount()
        if r != V.RATE:
            a = np.interp(np.arange(int(len(a) * r / V.RATE)) * V.RATE / r, np.arange(len(a)), a).astype(np.float32)
        a = np.clip(a * .95, -1, 1)
        a = a.astype(np.float32) if self.float else (a * 32767).astype(np.int16)
        return (np.repeat(a[:, None], ch, 1) if ch > 1 else a).tobytes()

    def add(self, a):
        self.pending.append(self.convert(a))

    def feed(self):
        """Seconds of sound that were heard so far."""
        if self.clock:
            import time
            now = time.monotonic()
            if self.clock[2]:
                self.clock[1] += (now - self.clock[0]) * float(os.environ.get("PAPERGLIDE_SILENT") or 1)
            self.clock[0] = now
            self.written = sum(map(len, self.pending)) / V.RATE
            self.clock[1] = min(self.clock[1], self.written)
            return self.clock[1]
        free = self.sink.bytesFree()
        while free > 0 and self.pending:
            b = self.pending[0]
            n = self.io.write(b[:free])
            if n <= 0:
                break
            self.written += n
            free -= n
            if n >= len(b):
                self.pending.popleft()
            else:
                self.pending[0] = b[n:]
        waiting = self.sink.bufferSize() - self.sink.bytesFree()
        return max(0, self.written - waiting) / self.fmt.bytesForDuration(1000000)

    def pause(self, on):
        if self.clock:
            self.feed()
            self.clock[2] = not on
        elif on:
            self.sink.suspend()
        else:
            self.sink.resume()

    def close(self):
        if self.sink:
            self.sink.stop()
            self.sink.deleteLater()
        self.sink = self.io = None
        self.pending.clear()


# ------------------------------------------------------------------ the reader
class Reader(QObject):
    stateChanged = Signal(bool)
    message = Signal(str)
    said = Signal(str)
    busy = Signal(bool)

    def __init__(self, view, settings):
        super().__init__(view)
        self.view, self.set = view, settings
        self.on = self.paused = False
        self.doc = None
        self.items = []                      # what comes next: dicts with page, a, b, say, pause, audio
        self.done = []                       # what was read, for going back
        self.speaker = self.tts = None
        self.natural = V.available()
        self.cv = threading.Condition()
        self.thread = None
        self.gen = 0
        self.now = None
        self.next_page, self.pages_busy = 0, False
        self.plan = []                       # (start in seconds, item) of what is in the loudspeaker
        self.heard = 0.0
        self._busy = False
        self.t = QTimer(self, interval=25)
        self.t.timeout.connect(self._tick)

    # ---- start and stop
    def start(self, page=None, char=0):
        self.doc = d = self.view.doc
        if d is None or not d.ready:
            return
        if self.natural:
            try:
                self.speaker = Speaker(self)
            except Exception:
                self.speaker = None
                return self.message.emit("No loudspeaker or headphones were found.")
        elif not self._system_voice():
            return self.message.emit("This computer's voice does not answer. On Linux, install speech-dispatcher and espeak-ng.")
        self.on, self.paused = True, False
        self.gen += 1
        self.next_page = self.view.current() if page is None else page
        self.skip = char
        self.r, self.cache = None, collections.OrderedDict()
        opt, own = dict(self.set["read"]), dict(self.set["say"])
        opt = {k: opt[k] for k in science.OPTIONS if k in opt}
        if self.natural:
            self.thread = threading.Thread(target=self._work, args=(self.gen,), name="voice", daemon=True)
            self.thread.start()
        self.pages_busy = True

        def ready(j):
            self.pages_busy = False
            if j.error or not self.on:
                return self.stop()
            self.r = j.result
            self._more()
        d.eng.submit(lambda e, j: prepare(e, d, opt, own), E.P_TEXT, ready)
        self.t.start()
        self.stateChanged.emit(True)
        self._set_busy(True)

    def _system_voice(self):
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech
            if self.tts is None and voice_answers():
                self.tts = QTextToSpeech(self)
                self.tts.stateChanged.connect(self._state)
        except Exception:
            self.tts = None
        return self.tts is not None and bool(self.tts.availableVoices())

    def _set_busy(self, on):
        if on != self._busy:
            self._busy = on
            self.busy.emit(on)

    def _more(self):
        """Fetch the sentences of the next page when few are left."""
        d = self.doc
        if not self.on or self.pages_busy or self.r is None or len(self.items) > AHEAD + 2 or self.next_page >= d.n:
            return
        i, r, cache, gen, first = self.next_page, self.r, self.cache, self.gen, self.skip
        self.next_page += 1
        self.skip = 0
        self.pages_busy = True

        def got(j):
            self.pages_busy = False
            if gen != self.gen or not self.on:
                return
            for it in j.result or ():
                if it["b"] > first:
                    it["page"] = i
                    with self.cv:
                        self.items.append(it)
                        self.cv.notify()
            self._more()
        d.eng.submit(lambda e, j: page_script(e, d, r, i, cache), E.P_TEXT, got)

    def _work(self, gen):
        """Makes the sound ahead of time."""
        while True:
            with self.cv:
                it = None
                while it is None:
                    if gen != self.gen:
                        return
                    it = next((q for q in [q for _, q in self.plan] + self.items[:AHEAD] if q.get("audio") is None), None)
                    if it is None:
                        self.cv.wait(.5)
                voice, speed = self.set["voice"], self.set["voice_speed"]
            try:
                a = _voice.make(it["say"], voice, speed * (.94 if it["kind"] == "head" else 1))
            except Exception:
                import traceback
                traceback.print_exc()
                a = np.zeros(10, np.float32)
            with self.cv:
                if gen == self.gen and voice == self.set["voice"] and speed == self.set["voice_speed"]:
                    it["audio"] = a

    # ---- playing
    def _tick(self):
        if not self.on:
            return
        self._more()
        if not self.natural:
            if self.now is None and self.items and not self.paused:
                self._show(self.items.pop(0))
                self._speaking = False
                self.tts.setRate(max(-1, min(1, (self.set["voice_speed"] - 1) * 1.2)))
                self.tts.say(self.now["say"])
            elif self.now is None and not self.items and not self.pages_busy and self.next_page >= self.doc.n:
                self.stop()
            return
        with self.cv:
            while self.items and self.items[0].get("audio") is not None and len(self.plan) < 2:
                it = self.items.pop(0)
                at = max(self.end, self.heard) if self.plan else max(self.heard, self.end)
                gap = np.zeros(int(V.RATE * it["pause"] / max(.6, self.set["voice_speed"])), np.float32)
                self.speaker.add(np.concatenate([it["audio"], gap]))
                self.plan.append((self.end, it))
                self.end += (len(it["audio"]) + len(gap)) / V.RATE
                del at
                self.cv.notify()
        if self.paused:
            return
        self.heard = self.speaker.feed()
        while len(self.plan) > 1 and self.heard >= self.plan[1][0] - .02:
            self.done.append(self.plan.pop(0)[1])
            del self.done[:-40]
            with self.cv:
                self.cv.notify()
        if self.plan and self.plan[0][1] is not self.now and self.heard >= self.plan[0][0] - .02:
            self._show(self.plan[0][1])
        if self.plan and len(self.plan) == 1 and self.heard >= self.end - .03:
            self.done.append(self.plan.pop(0)[1])
        self._set_busy(not self.plan)
        if not self.plan and not self.items and not self.pages_busy and self.r is not None and self.next_page >= self.doc.n:
            self.stop()

    end = 0.0

    def _show(self, it):
        self.now = it
        v = self.view
        if v.doc is self.doc:
            v.speak = (it["page"], it["a"], it["b"])
            pt = self.doc.texts.get(it["page"]) or self.doc.text(it["page"])
            r = T.sel_rects(pt, it["a"], it["b"]) if pt else []
            q = v.screen_rect(it["page"], r[0]) if r else None
            if q is None or q.top() < 0 or q.bottom() > v.viewport().height() * .8:
                y = r[0][1] if r else 0
                v.smooth_to(v.tops[it["page"]] + y * v.zoom - v.viewport().height() * .25)
            v.viewport().update()
        self.said.emit(it["say"])

    def _state(self, s):
        n = getattr(s, "name", str(s))
        if n == "Speaking":
            self._speaking = True
        elif n == "Ready" and self.on and not self.paused and getattr(self, "_speaking", False):
            self._speaking = False
            if self.now is not None:
                self.done.append(self.now)
            self.now = None
        elif n == "Error" and self.on:
            self.stop()
            self.message.emit("Reading aloud stopped because the computer's voice reported a problem.")

    # ---- the buttons
    def _again(self, items):
        """Continue with these sentences; the loudspeaker starts afresh."""
        with self.cv:
            self.items = items
            self.plan = []
            self.cv.notify()
        self.now = None
        if self.natural:
            self.speaker.close()
            self.speaker = Speaker(self)
            self.heard = self.end = 0.0
        else:
            self._speaking = False
            self.tts.stop()
        self.paused = False

    def skip_by(self, n):
        if not self.on:
            return
        ahead = [q for _, q in self.plan] + self.items if self.natural else ([self.now] if self.now else []) + self.items
        if n > 0:
            self.done += ahead[:1]
            self._again(ahead[1:])
        elif self.done:
            self._again([self.done.pop()] + ahead)
        else:
            self._again(ahead)

    def renew(self):
        """After another voice or speed was chosen: the sentence that is being read starts again."""
        if self.on and self.natural:
            ahead = [q for _, q in self.plan] + self.items
            for q in ahead + self.done:
                q["audio"] = None
            self._again(ahead)

    def rescript(self):
        """After a reading choice changed: read on from here with the new choice."""
        if self.on:
            it = self.now or (self.items[0] if self.items else None)
            page, char = (it["page"], it["a"]) if it else (self.view.current(), 0)
            paused = self.paused
            self.stop(quiet=True)
            self.start(page, char)
            if paused:
                self.pause()

    def pause(self):
        if self.on:
            self.paused = not self.paused
            if self.natural:
                self.speaker.pause(self.paused)
            else:
                (self.tts.pause if self.paused else self.tts.resume)()

    def stop(self, quiet=False):
        was, self.on = self.on, False
        self.gen += 1
        self.t.stop()
        with self.cv:
            self.items, self.plan = [], []
            self.cv.notify_all()
        self.done, self.now, self.heard, self.end = [], None, 0.0, 0.0
        if self.speaker:
            self.speaker.close()
            self.speaker = None
        if self.tts:
            self.tts.stop()
        self.view.speak = None
        self.view.viewport().update()
        self._set_busy(False)
        if was and not quiet:
            self.stateChanged.emit(False)
