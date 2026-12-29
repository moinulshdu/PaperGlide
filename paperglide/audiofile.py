"""Save a paper as an audio file, with a chapter for each section, to listen on the phone."""
from __future__ import annotations

import collections
import os
import struct
import threading

import numpy as np

from . import engine as E
from . import voice as V


def _text_frame(tag, t):
    b = b"\x01" + t.encode("utf-16")
    return tag + struct.pack(">IH", len(b), 0) + b


def id3(title, artist, chapters, total):
    """Tags of an MP3 file. chapters: [(name, start in seconds)]."""
    frames = _text_frame(b"TIT2", title) + (_text_frame(b"TPE1", artist) if artist else b"") + _text_frame(b"TALB", "PaperGlide") + _text_frame(b"TCON", "Speech")
    if len(chapters) > 1:
        n = min(255, len(chapters))
        toc = b"toc\0" + bytes([3, n]) + b"".join(b"ch%d\0" % k for k in range(n))
        frames += b"CTOC" + struct.pack(">IH", len(toc), 0) + toc
        for k in range(n):
            name, a = chapters[k]
            e = chapters[k + 1][1] if k + 1 < len(chapters) else total
            b = b"ch%d\0" % k + struct.pack(">IIII", int(a * 1000), int(e * 1000), 0xFFFFFFFF, 0xFFFFFFFF) + _text_frame(b"TIT2", name)
            frames += b"CHAP" + struct.pack(">IH", len(b), 0) + b
    n = len(frames)
    return b"ID3\x03\x00\x00" + bytes([(n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127]) + frames


class Job:
    """Makes the file in the background. progress(done, total, seconds) and finished(error) come from other threads."""

    def __init__(self, doc, pages, path, voice, speed, options, own, progress, finished, quick=False, kept=None):
        self.doc, self.pages, self.path = doc, list(pages), path
        self.voice, self.speed, self.options, self.own = voice, speed, options, own
        self.progress, self.finished, self.quick = progress, finished, quick
        self.cancelled, self.kept = False, kept                  # kept: (store, paper), what was prepared needs not be made again
        self.thread = threading.Thread(target=self._run, name="audio file", daemon=True)
        self.thread.start()

    def _run(self):
        err = ""
        tmp = self.path + ".part"
        try:
            self._make(tmp)
            if self.cancelled:
                err = "stopped"
        except Exception as ex:
            err = str(ex) or ex.__class__.__name__
        if err:
            for f in (tmp, tmp + ".mp3"):
                if os.path.exists(f):
                    os.unlink(f)
        self.finished(err)

    def _ask(self, fn):
        j = self.doc.eng.submit(fn, E.P_NEAR)
        while not j.notify.wait(.2):
            if self.cancelled:
                raise InterruptedError("stopped")
        if j.error:
            raise j.error
        return j.result

    def _make(self, tmp):
        import soundfile as sf
        from . import speech
        d = self.doc
        opt = {k: v for k, v in self.options.items()}
        r = self._ask(lambda e, j: speech.prepare(e, d, opt, self.own, self.quick))
        cache, items = collections.OrderedDict(), []
        for i in range(d.n) if self.quick else self.pages:
            for it in self._ask(lambda e, j, i=i: speech.page_script(e, d, r, i, cache)):
                items.append(dict(it, page=it.get("page", i)))
        if not items:
            raise ValueError("there is no text on these pages")
        total = sum(len(i["say"]) for i in items)
        chapters, at, done = [], 0.0, 0
        mp3 = self.path.lower().endswith(".mp3")
        kw = dict(format="MP3", subtype="MPEG_LAYER_III", bitrate_mode="CONSTANT", compression_level=.62) if mp3 else dict(format="WAV", subtype="PCM_16")
        try:
            out = sf.SoundFile(tmp + ".mp3" if mp3 else tmp, "w", V.RATE, 1, **kw)
        except TypeError:
            kw.pop("bitrate_mode", None), kw.pop("compression_level", None)
            out = sf.SoundFile(tmp + ".mp3" if mp3 else tmp, "w", V.RATE, 1, **kw)
        with out:
            for it in items:
                if self.cancelled:
                    return
                if it["kind"] == "head" or not chapters:
                    chapters.append((it["say"].replace("\u2063", "").rstrip(".")[:80] if it["kind"] == "head" else d.title[:80], at))
                a = np.concatenate([speech._voice.sentence(it["say"], self.voice, .94 if it["kind"] == "head" else 1.0, self.speed, self.kept), np.zeros(int(V.RATE * it["pause"] / self.speed), np.float32)])
                out.write(np.clip(a * .95, -1, 1))
                at += len(a) / V.RATE
                done += len(it["say"])
                self.progress(done, total, at)
        if mp3:
            with open(tmp, "wb") as fh, open(tmp + ".mp3", "rb") as src:
                fh.write(id3(d.title, (d.meta.get("Author") or "")[:120], chapters, at))
                while b := src.read(1 << 20):
                    fh.write(b)
            os.unlink(tmp + ".mp3")
        os.replace(tmp, self.path)
