"""The sound that was made once is kept, sentence by sentence, as small MP3 files. The oldest papers go first when it needs too much space.

folder/audio/<paper>/<name of the sentence>.mp3; the name is made from the sounds, so a corrected word changes only its own sentences.
"""
from __future__ import annotations

import io
import json
import os
import queue
import shutil
import struct
import threading

import numpy as np

from .settings import folder

RATE = 24000
MAGIC = b"PGA1"                      # a whole paper in one file, for Google Drive
MB_HOUR = 29.3                       # megabytes for one hour


def encode(a):
    import soundfile as sf
    b = io.BytesIO()
    kw = dict(format="MP3", subtype="MPEG_LAYER_III")
    try:
        f = sf.SoundFile(b, "w", RATE, 1, bitrate_mode="CONSTANT", compression_level=.62, **kw)
    except TypeError:
        f = sf.SoundFile(b, "w", RATE, 1, **kw)
    with f:
        f.write(np.clip(a, -1, 1))
    return b.getvalue()


def decode(b):
    import soundfile as sf
    a, r = sf.read(io.BytesIO(b), dtype="float32")
    if r != RATE or a.ndim != 1 or len(a) < 100:
        raise ValueError("not a sentence")
    return a


def good(k):
    return len(k) == 24 and all(c in "0123456789abcdef" for c in k)


class Store:
    def __init__(self, root=None):
        self.root = root or os.path.join(folder(), "audio")
        self.lock = threading.Lock()
        self.have = {}                                           # paper -> {name: bytes}
        self.q = queue.Queue()
        self.thread = None
        self.gone = set()
        self.limit = 1000.0                                      # megabytes
        self.keep = lambda: ()                                   # papers that are not deleted to make space
        self.order = lambda pid: 0                               # when a paper was opened; the oldest goes first
        self.usable = True
        try:
            import soundfile as sf
            self.usable = "MP3" in sf.available_formats()
        except Exception:
            self.usable = False

    def dir(self, pid):
        return os.path.join(self.root, pid)

    def names(self, pid):
        with self.lock:
            if pid not in self.have:
                d = {}
                try:
                    for f in os.scandir(self.dir(pid)):
                        n, x = os.path.splitext(f.name)
                        if x == ".mp3" and good(n):
                            d[n] = f.stat().st_size
                except OSError:
                    pass
                self.have[pid] = d
            return self.have[pid]

    def get(self, pid, k):
        if k not in self.names(pid):
            return None
        p = os.path.join(self.dir(pid), k + ".mp3")
        try:
            with open(p, "rb") as fh:
                return decode(fh.read())
        except Exception:                                        # damaged or gone: it is made again
            with self.lock:
                self.have[pid].pop(k, None)
            try:
                os.unlink(p)
            except OSError:
                pass
            return None

    def put(self, pid, k, a):
        """Kept in the background; the caller does not wait."""
        if not self.usable or len(a) < 100 or k in self.names(pid):
            return
        self.gone.discard(pid)
        self.q.put((pid, k, a))
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self._work, name="keeps the sound", daemon=True)
            self.thread.start()

    def flush(self):
        self.q.join()

    def _work(self):
        while True:
            pid, k, a = self.q.get()
            try:
                if pid not in self.gone:
                    self.write(pid, k, encode(a) if isinstance(a, np.ndarray) else a)
            except Exception:
                pass                                             # a full disk: reading aloud goes on without keeping
            finally:
                self.q.task_done()

    def write(self, pid, k, b):
        names = self.names(pid)
        d = self.dir(pid)
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, k + ".mp3")
        with open(p + ".part", "wb") as fh:
            fh.write(b)
        os.replace(p + ".part", p)
        with self.lock:
            names[k] = len(b)

    # ---- space
    def papers(self):
        try:
            return [f.name for f in os.scandir(self.root) if f.is_dir()]
        except OSError:
            return []

    def bytes(self, pid=None):
        return sum(sum(self.names(p).values()) for p in ([pid] if pid else self.papers()))

    def forget(self, pid):
        self.gone.add(pid)
        shutil.rmtree(self.dir(pid), ignore_errors=True)
        with self.lock:
            self.have[pid] = {}

    def tidy(self):
        """-> papers whose sound was deleted, the ones opened long ago first, until it fits."""
        out, used = [], self.bytes()
        for pid in sorted(self.papers(), key=self.order):
            if used <= self.limit * 1e6:
                break
            if pid in self.keep():
                continue
            used -= self.bytes(pid)
            self.forget(pid)
            out.append(pid)
        return out

    # ---- a whole paper as one file
    def pack(self, pid, names, about):
        """bytes: PGA1, length of the list, the list as JSON, and the sentences one after the other."""
        l, body = [], []
        for k in names:
            try:
                with open(os.path.join(self.dir(pid), k + ".mp3"), "rb") as fh:
                    b = fh.read()
            except OSError:
                continue
            l.append([k, len(b)])
            body.append(b)
        head = json.dumps(dict(about, v=1, l=l), ensure_ascii=False, separators=(",", ":")).encode()
        return MAGIC + struct.pack("<I", len(head)) + head + b"".join(body)

    def unpack(self, pid, b):
        """-> how many sentences were new here. ValueError when the file is not complete."""
        if b[:4] != MAGIC or len(b) < 8:
            raise ValueError("not a sound file of PaperGlide")
        n = struct.unpack("<I", b[4:8])[0]
        head = json.loads(b[8:8 + n].decode("utf-8"))
        at, new = 8 + n, 0
        l = head.get("l")
        if not isinstance(l, list) or at + sum(int(q[1]) for q in l) != len(b):
            raise ValueError("the sound file is not complete")
        names = self.names(pid)
        self.gone.discard(pid)
        for k, m in l:
            if good(str(k)) and k not in names and b[at:at + 2][:1] in (b"\xff", b"I"):
                self.write(pid, k, b[at:at + m])
                new += 1
            at += m
        return new
