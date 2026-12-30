"""Read aloud: prepares the next sentences while one is playing and follows along on the page."""
from __future__ import annotations

import collections
import os
import re
import shutil
import subprocess
import sys
import threading
import time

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
    return _voice.speller().sure(w)


def prepare(e, doc, options, own, quick=False):
    """On the engine thread: everything the reader must know about the whole paper."""
    text = []
    for i in range(min(doc.n, 400)):
        try:
            text.append(e.plain_text(doc.id, i))
        except Exception:
            text.append("")
    ab = science.find_abbreviations("\n".join(text))
    r = science.Reader(ab, own, options, (), known_word)
    r.quick = quick
    r.text = text                                # for the time that is left, and for finding headings
    r.sizes = [len(t) for t in text]
    if not (options or {}).get("references"):
        for i in range(len(text) // 3, len(text)):
            m = _REFERENCES.search(text[i])
            if m:                                # the reference list is not read
                r.sizes[i] = m.start()
                r.sizes[i + 1:] = [0] * (len(text) - i - 1)
                break
    return r


_REFERENCES = re.compile(r"(?:^|[\r\n])\W*(?:\d{1,2}[.)]?\s*)?(?:references|bibliography|literature cited|notes and references|references and notes)\s*[\r\n]", re.I)
SPOKEN = 1.12                                # letters that are said for each printed one, measured on papers


def page_script(e, doc, r, i, cache):
    """The sentences of page i (engine thread). cache keeps the neighbouring pages."""
    def get(k):
        if not 0 <= k < doc.n:
            return None
        if k not in cache:
            ix = doc.index.pages.get(k) or index_page(e, doc.id, k, doc.n)
            cache[k] = (e.text(doc.id, k), ix)
            while len(cache) > 9:
                cache.pop(next(iter(cache)))
        return cache[k]
    me, before, after = get(i), get(i - 1), get(i + 1)
    near = [q for q in (before, me, after, get(i + 2) if after else None, get(i - 2) if before else None, get(i + 3) if i < 2 else None) if q]
    r.furniture |= science.furniture_of([q[0] for q in near])
    refs = False
    for k in range(i):
        ix = doc.index.pages.get(k)
        if ix is not None:
            refs = science.ends_in_references(ix, refs)
    if before is not None and i - 1 not in doc.index.pages:
        refs = science.ends_in_references(before[1], refs)
    r.fetch = get
    out = science.page_items(r, me[0], me[1], after, before, refs)
    starts = {(it.get("page", i), it["a"]) for it in out}
    for it in out:                               # the first letter after a line end belongs to the next sentence
        if it["b"] - 1 > it["a"] and (it.get("page", i), it["b"] - 1) in starts:
            it["b"] -= 1
    size = float(np.median(me[0].size)) if len(me[0].size) else 0.0
    for it in out:                              # normal text: what counts as read or heard, and gets a line in the margin
        k = me[0].size[it["a"]:it["b"]] if it["kind"] == "text" and it.get("page", i) == i else ()
        it["plain"] = bool(len(k)) and it["b"] - it["a"] + (it["on"][2] - it["on"][1] if it.get("on") else 0) > 12 and not (i == 0 and float(np.median(k)) > 1.15 * size) and not it["say"][:9].upper().startswith("KEYWORDS")
    return out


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
        # far below hearing, between the sentences and at the start: Bluetooth headphones stay awake and do not swallow the first word
        self.hum = np.random.default_rng(1).uniform(-1, 1, V.RATE * 2).astype(np.float32) * .00025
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
        if not self.clock:
            if not self.written and not self.pending:
                self.lead = .18
                a = np.concatenate([np.zeros(int(V.RATE * self.lead), np.float32), a])
            a = a + np.resize(self.hum, len(a))
        self.pending.append(self.convert(a))

    lead = 0.0                                                   # a moment before the first word, for the headphones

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
        return max(0.0, max(0, self.written - waiting) / self.fmt.bytesForDuration(1000000) - self.lead)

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
    figure = Signal(object)              # (page, rect, name) of the figure whose caption is read, or None
    finished = Signal()                  # the whole paper was read
    marked = Signal(str)
    played = Signal(object)              # a sentence was heard to its end

    def kept(self):
        """(store, paper) where the sound of this paper is kept, or None"""
        p = self.papers
        pid = p.pid(self.doc) if p is not None else None
        return (p.store, pid) if pid and p.store.usable else None

    def hungry(self):
        """Is a sentence still to be made for the ears that wait?"""
        with self.cv:
            return any(q.get("audio") is None for q in [q for _, q in self.plan] + self.items[:AHEAD]) or len(self.plan) + len(self.items) < 2

    papers = None

    def __init__(self, view, settings, words=None):
        super().__init__(view)
        self.view, self.set = view, settings
        self.words = words                   # library.Words: your own words and the libraries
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
    def start(self, page=None, char=0, quick=None):
        if quick is not None:
            self.quick = quick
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
        self.skip, self.begin = char, None
        if self.quick:                       # the parts are found from the first page on
            self.begin = (self.next_page, char) if page is not None else None
            self.next_page, self.skip = 0, 0
        self.r, self.cache = None, collections.OrderedDict()
        opt, own = dict(self.set["read"]), self.words if self.words is not None else dict(self.set["say"])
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
        d.eng.submit(lambda e, j: prepare(e, d, opt, own, self.quick), E.P_TEXT, ready)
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
            going = not first
            for it in j.result or ():
                away = it.setdefault("page", i) != i
                # a caption stands elsewhere on the page than where it is read
                own = not away and (it["kind"] != "caption" or it["a"] <= (self.begin[1] if self.begin else first) < it["b"])
                if not going and own and it["b"] > first:
                    going = True
                if self.begin and own and (i, it["b"]) > self.begin:
                    self.begin = None
                if going and not self.begin:
                    it["at"] = i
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
                a = _voice.sentence(it["say"], voice, .94 if it["kind"] == "head" else .85 if it["kind"] == "slow" else 1.0, speed, self.kept())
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
            self._timer() if not self.paused else None
            if not self.on:
                return
            if self.now is None and self.items and not self.paused:
                self._show(self.items.pop(0))
                self._speaking = False
                self.tts.setRate(max(-1, min(1, (self.set["voice_speed"] - 1) * 1.2)))
                self.tts.say(self.now["say"].replace("\u2063", ""))
            elif self.now is None and not self.items and not self.pages_busy and self.next_page >= self.doc.n:
                self._end()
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
        self._timer()
        if not self.on:
            return
        while len(self.plan) > 1 and self.heard >= self.plan[1][0] - .02:
            self.done.append(self.plan.pop(0)[1])
            self.played.emit(self.done[-1])
            del self.done[:-40]
            with self.cv:
                self.cv.notify()
        if self.plan and self.plan[0][1] is not self.now and self.heard >= self.plan[0][0] - .02:
            self._show(self.plan[0][1])
        if self.plan and len(self.plan) == 1 and self.heard >= self.end - .03:
            self.done.append(self.plan.pop(0)[1])
            self.played.emit(self.done[-1])
        self._set_busy(not self.plan)
        if not self.plan and not self.items and not self.pages_busy and self.r is not None and self.next_page >= self.doc.n:
            self._end()

    end = 0.0

    def _show(self, it):
        self.now = it
        self.since = time.monotonic()
        v, d = self.view, self.doc
        card = None
        if it.get("fig"):
            ix = d.index.pages.get(it["page"])
            card = next(((it["page"], c[3], " ".join(it["fig"])) for c in (ix.caps if ix else ()) if (c[0], c[1]) == (it["fig"][0].split(" ")[-1], it["fig"][1])), None)
        if v.doc is d:
            v.speak = (it["page"], it["a"], it["b"]) + ((it["box"],) if it.get("box") else ())
            if card:
                q = v.screen_rect(card[0], card[1])
                if q is not None and q.top() > -20 and q.bottom() < v.viewport().height() + 20:
                    card = None                                  # the figure is on the screen already
            if not card:
                pt = d.texts.get(it["page"]) or d.text(it["page"])
                r = [it["box"]] if it.get("box") else T.sel_rects(pt, it["a"], it["b"]) if pt else []
                q = v.screen_rect(it["page"], r[0]) if r else None
                if q is None or q.top() < 0 or q.bottom() > v.viewport().height() * .8:
                    y = r[0][1] if r else 0
                    v.smooth_to(v.tops[it["page"]] + y * v.zoom - v.viewport().height() * .25)
            v.viewport().update()
        if card != self.card:
            self.card = card
            self.figure.emit(card)
        if it["page"] == it.get("at", it["page"]) and it["kind"] not in ("slow", "caption") and not self.quick:
            self.set["listened"].pop(d.path, None)
            self.set["listened"][d.path] = [it["page"], int(it["a"]), self.heading()]
            while len(self.set["listened"]) > 300:
                self.set["listened"].pop(next(iter(self.set["listened"])))
        self.said.emit(it["say"].replace("\u2063", ""))

    card, quick, since, limit = None, False, 0.0, None

    # ---- where we are: sections, time left, and stopping by itself
    def places(self):
        """[(page, first character, title)] of the headings, in the order of the pages."""
        rows = self.doc.contents()
        key = (len(rows), len(self.doc.index.pages))
        if self.r is not None and getattr(self, "_places", (None,))[0] != key:
            out = []
            for _, t, p, y in rows:
                if p >= len(self.r.text):
                    continue
                w = re.findall(r"\w+", t)[:6]
                m = re.search(r"\W+".join(map(re.escape, w)), self.r.text[p]) if w else None
                if m:
                    out.append((p, m.start(), t))
                elif not re.search(r"[A-Za-z]{3}", t) is None and rows:
                    out.append((p, 0, t))
            self._places = (key, sorted(set(out)))
        return self._places[1] if self.r is not None else []

    def _at(self):
        it = self.now or (self.items[0] if self.items else None)
        if it is None:
            return (self.view.current(), 0)
        if it["kind"] != "caption" and it["page"] == it.get("at", it["page"]):
            return it["page"], it["a"]
        at = it.get("at", it["page"])                         # a caption: the sentence before it says where we are
        return at, max((q["b"] for q in self.done[-12:] if q.get("at") == at and q["kind"] != "caption"), default=0)

    def heading(self, it=None):
        at = self._at() if it is None else (it["page"], it["a"])
        return next((t for p, a, t in reversed(self.places()) if (p, a) <= (at[0], at[1] + 3)), "")

    def left(self):
        """(seconds left in this section or None, seconds left in the paper)"""
        if self.r is None or self.quick:
            return None, None
        p, a = self._at()
        n = self.r.sizes
        if p >= len(n):
            return None, None

        def to(q, b):
            return max(0, sum(n[p:q]) + min(b, n[q]) - min(a, n[p]))
        f = SPOKEN / 15.2 / max(.4, self.set["voice_speed"])
        nx = next(((q, b) for q, b, _ in self.places() if (q, b) > (p, a + 3)), None)
        whole = to(len(n) - 1, n[-1])
        return (min(whole, to(*nx)) if nx and nx[0] < len(n) else whole) * f, whole * f

    def section(self, step):
        """On to the next section, or back to the start of this one, or to the one before."""
        if not self.on:
            return
        if self.quick:
            ahead = [q for _, q in self.plan] + self.items
            if step > 0:
                here = (self.now or {}).get("fig") or (self.now or {}).get("kind")
                k = next((k for k, q in enumerate(ahead) if k and (q["kind"] == "head" or (q.get("fig") or q["kind"]) != here and (q.get("fig") or here in (None,)))), len(ahead) - 1)
                return self._again(ahead[max(0, k):])
            return self.skip_by(-1)
        at, all_ = self._at(), self.places()
        if step > 0:
            to = next((q for q in all_ if (q[0], q[1]) > (at[0], at[1] + 3)), None)
        else:
            before = [q for q in all_ if (q[0], q[1]) <= (at[0], at[1] + 3)]
            to = before[-1] if before else (0, 0, "")
            if len(before) > 1 and at[0] == to[0] and at[1] - to[1] < 220:
                to = before[-2]
        if to is None:
            return self.message.emit("This is the last section." if all_ else "No headings were found in this paper.")
        self._go(to[0], to[1])

    def _go(self, page, char):
        """Read on from another place; nothing has to be prepared again."""
        r, cache, paused, q = self.r, self.cache, self.paused, self.quick
        lim = self.limit
        self.stop(quiet=True)
        self.start(page, char, q)
        self.limit = lim
        if paused:
            self.pause()
        del r, cache

    def stop_in(self, minutes):
        """minutes, "section" or None"""
        self.limit = None if minutes is None else ("section", self.heading()) if minutes == "section" else [minutes * 60.0, time.monotonic()]

    def _timer(self):
        lim = self.limit
        if not lim:
            return
        if lim[0] == "section":
            nx = self.plan[1] if len(self.plan) > 1 else None
            if nx is None or nx[1]["kind"] != "head" or self.heard < nx[0] - .15:
                nx = None
                if self.plan and self.done:                    # the voice was late: the heading comes first, with nothing before it
                    it = self.plan[0][1]
                    if it is not self.now and it["kind"] == "head" and self.heading(it) != lim[1]:
                        nx = self.plan[0]
            if nx or len(self.plan) < 2 and self.now is not None and self.now["kind"] == "head" and self.heading() != lim[1]:
                if nx and not self.quick:                      # it goes on with the heading next time
                    self.set["listened"][self.doc.path] = [nx[1]["page"], int(nx[1]["a"]), nx[1]["say"].rstrip(".")[:80]]
                self._stop_here("Stopped at the end of the section.")
            return
        t = time.monotonic()
        lim[0] -= min(1.0, t - lim[1])
        lim[1] = t
        if lim[0] <= 0:                                        # the sentence is finished first
            if len(lim) == 2:
                lim.append(self.now)
            elif self.now is not lim[2]:
                self._stop_here("The time is over.")

    def _stop_here(self, text):
        self.limit = None
        self.stop()
        self.message.emit(text + " Read Aloud continues here next time.")

    def _end(self):
        if not self.quick:
            self.set["listened"].pop(self.doc.path, None)
        self.stop()
        self.finished.emit()

    # ---- the sentence that was just heard
    def last(self, kind=None):
        """The item that is being read; in its first second still the one before."""
        l = self.done[-6:] + ([self.now] if self.now else [])
        if kind:
            l = [q for q in l if q["kind"] == kind and q.get("full")]
        elif len(l) > 1 and time.monotonic() - self.since < 1.0:
            l = l[:-1]
        return l[-1] if l else None

    def mark(self, color):
        """Highlights it, or takes the highlight away again."""
        it, d = self.last(), self.doc
        if it is None:
            return

        def go(j):
            pt = j.result
            if pt is None:
                return
            q = [it["box"]] if it.get("box") else T.sel_rects(pt, it["a"], it["b"])
            same = [a["id"] for a in d.on_page(it["page"]) if a["kind"] == "highlight" and a.get("quads") and len(a["quads"]) == len(q) and all(abs(x - y) < .5 for u, v in zip(a["quads"], q) for x, y in zip(u, v))]
            if same:
                d.remove(*same)
                self.marked.emit("The highlight was removed.")
            elif q:
                d.add(dict(page=it["page"], kind="highlight", color=color, quads=q, quote=T.clean_text(pt, it["a"], it["b"])))
                self.marked.emit("Highlighted. Press again to remove it.")
        d.eng.submit(lambda e, j: e.text(d.id, it["page"]), E.P_TEXT, go)

    def slowly(self):
        """The last equation, exactly and part by part."""
        it = self.last("equation")
        if not self.on or it is None:
            return self.message.emit("No equation was read just now.")
        parts = [dict(kind="slow", page=it["page"], at=it.get("at", it["page"]), a=it["a"], b=it["b"], box=it.get("box"), say=t[0].upper() + t[1:], pause=.75) for t in it["full"]]
        ahead = [q for _, q in self.plan] + self.items if self.natural else ([self.now] if self.now else []) + self.items
        if ahead and ahead[0] is it:
            self.done.append(ahead.pop(0))
        self._again(parts + [q for q in ahead if q["kind"] != "slow"])

    def _state(self, s):
        n = getattr(s, "name", str(s))
        if n == "Speaking":
            self._speaking = True
        elif n == "Ready" and self.on and not self.paused and getattr(self, "_speaking", False):
            self._speaking = False
            if self.now is not None:
                self.done.append(self.now)
                self.played.emit(self.now)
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
        if self.limit and self.limit[0] == "section":          # after a jump: the end of the section it is in now
            self.limit = ("section", self.heading())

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
            del it
            self._go(*self._at())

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
        if self.card:
            self.card = None
            self.figure.emit(None)
        self._set_busy(False)
        if was and not quiet:
            self.stateChanged.emit(False)
