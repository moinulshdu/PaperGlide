"""The natural voice: the Kokoro model (Apache License 2.0), run on this computer without the internet."""
from __future__ import annotations

import collections
import hashlib
import os
import re
import sys
import threading

import numpy as np

from .settings import folder

RATE = 24000
NAMES = {"af_heart": "Heart", "af_bella": "Bella", "af_nicole": "Nicole (whisper)", "af_aoede": "Aoede", "af_kore": "Kore", "af_sarah": "Sarah", "af_nova": "Nova", "af_sky": "Sky", "af_alloy": "Alloy",
         "af_jessica": "Jessica", "af_river": "River", "am_michael": "Michael", "am_fenrir": "Fenrir", "am_puck": "Puck", "am_echo": "Echo", "am_eric": "Eric", "am_liam": "Liam", "am_onyx": "Onyx", "am_adam": "Adam", "am_santa": "Santa",
         "bf_emma": "Emma", "bf_isabella": "Isabella", "bf_alice": "Alice", "bf_lily": "Lily", "bm_george": "George", "bm_fable": "Fable", "bm_lewis": "Lewis", "bm_daniel": "Daniel"}
DEFAULT = "af_heart"
FILES = {  # name: (size, sha256, address)
    "kokoro.onnx": (325532387, "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5", "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"),
}
VOCAB = {";": 1, ":": 2, ",": 3, ".": 4, "!": 5, "?": 6, "—": 9, "…": 10, "\"": 11, "(": 12, ")": 13, "“": 14, "”": 15, " ": 16, "̃": 17, "ʣ": 18, "ʥ": 19, "ʦ": 20, "ʨ": 21, "ᵝ": 22, "ꭧ": 23, "A": 24, "I": 25, "O": 31, "Q": 33, "S": 35, "T": 36, "W": 39, "Y": 41, "ᵊ": 42, "a": 43, "b": 44, "c": 45, "d": 46, "e": 47, "f": 48, "h": 50, "i": 51, "j": 52, "k": 53, "l": 54, "m": 55, "n": 56, "o": 57, "p": 58, "q": 59, "r": 60, "s": 61, "t": 62, "u": 63, "v": 64, "w": 65, "x": 66, "y": 67, "z": 68, "ɑ": 69, "ɐ": 70, "ɒ": 71, "æ": 72, "β": 75, "ɔ": 76, "ɕ": 77, "ç": 78, "ɖ": 80, "ð": 81, "ʤ": 82, "ə": 83, "ɚ": 85, "ɛ": 86, "ɜ": 87, "ɟ": 90, "ɡ": 92, "ɥ": 99, "ɨ": 101, "ɪ": 102, "ʝ": 103, "ɯ": 110, "ɰ": 111, "ŋ": 112, "ɳ": 113, "ɲ": 114, "ɴ": 115, "ø": 116, "ɸ": 118, "θ": 119, "œ": 120, "ɹ": 123, "ɾ": 125, "ɻ": 126, "ʁ": 128, "ɽ": 129, "ʂ": 130, "ʃ": 131, "ʈ": 132, "ʧ": 133, "ʊ": 135, "ʋ": 136, "ʌ": 138, "ɣ": 139, "ɤ": 140, "χ": 142, "ʎ": 143, "ʒ": 147, "ʔ": 148, "ˈ": 156, "ˌ": 157, "ː": 158, "ʰ": 162, "ʲ": 164, "↓": 169, "→": 171, "↗": 172, "↘": 173, "ᵻ": 177}
LIMIT = 480                      # sounds in one go


def group_of(v):
    return {"a": "American English", "b": "British English"}[v[0]] + (", women" if v[1] == "f" else ", men")


def places():
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "voice")
    return [here, os.path.join(getattr(sys, "_MEIPASS", here), "paperglide", "assets", "voice"), os.path.join(folder(), "voice")]


def model_file():
    for d in places():
        f = os.path.join(d, "kokoro.onnx")
        if os.path.exists(f) and os.path.getsize(f) == FILES["kokoro.onnx"][0]:
            return f
    return None


def _voices_file():
    return next((os.path.join(d, "voices.npz") for d in places() if os.path.exists(os.path.join(d, "voices.npz"))), None)


def available():
    try:
        import onnxruntime  # noqa: F401
    except Exception:
        return False
    return model_file() is not None and _voices_file() is not None


def can_run():
    try:
        import onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def fetch(dst=None, progress=None, stop=lambda: False):
    """Download the model once (only when PaperGlide runs from its source code; the installers contain it)."""
    dst = dst or os.path.join(folder(), "voice")
    os.makedirs(dst, exist_ok=True)
    size, digest, url = FILES["kokoro.onnx"]
    f = os.path.join(dst, "kokoro.onnx")
    if os.path.exists(f) and os.path.getsize(f) == size:
        return f
    from .net import download
    return download(url, f, size, digest, (lambda n, _: progress(n / size)) if progress else None, stop)


class Voice:
    """Text -> sound. Used from one background thread."""

    def __init__(self):
        self._session = self._styles = None
        self._spell, self._sounds = {}, {}
        self._cache = collections.OrderedDict()
        self._lock = threading.Lock()
        self.edition = 0                                         # goes up when words are said in another way

    def speller(self, british=False):
        if british not in self._spell:
            from .pronounce import Speller
            s = Speller(british)
            s.use(self._sounds)
            self._spell[british] = s
        return self._spell[british]

    def use(self, sounds):
        """The exact sounds of the word libraries that are switched on."""
        if sounds == self._sounds:
            return
        with self._lock:
            self._sounds = dict(sounds)
            for s in self._spell.values():
                s.use(self._sounds)
            self._cache.clear()
            self.edition += 1

    def _load(self):
        if self._session is None:
            import onnxruntime as ort
            so = ort.SessionOptions()
            so.intra_op_num_threads = max(1, min(6, (os.cpu_count() or 2) - (1 if (os.cpu_count() or 2) > 3 else 0)))
            so.log_severity_level = 3
            self._session = ort.InferenceSession(model_file(), so, providers=["CPUExecutionProvider"])
            z = np.load(_voices_file())
            self._styles = {k: z[k] for k in z.files}
        return self._session

    def key(self, text, voice, pace=1.0):
        """The name under which a sentence is kept: made from its sounds, so that it is the same on every device.

        The phone apps make the same name, letter for letter."""
        out = ["%s %.2f v2" % (voice, pace)]
        for p in pieces(self.speller(voice[0] == "b").sounds(text), 300, 90):
            out.append("|" + "".join("%d " % VOCAB[c] for c in p if c in VOCAB))
        return hashlib.sha256("".join(out).encode()).hexdigest()[:24]

    def sentence(self, text, voice, pace=1.0, speed=1.0, kept=None):
        """One sentence for listening. pace: headings are a little slower. kept: (store, paper) keeps the sound for the next time."""
        if kept is None:
            return stretch(self.make(text, voice, pace), speed)
        store, pid = kept
        k = self.key(text, voice, pace)
        a = store.get(pid, k)
        if a is None:
            a = self.make(text, voice, pace)
            store.put(pid, k, a)
        return stretch(a, speed)

    def make(self, text, voice=DEFAULT, speed=1.0, sounds=""):
        """Sound of one sentence as float32 at 24 kHz, without silence at its ends. sounds: exactly these."""
        key = (text, sounds, voice, round(speed, 2))
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
            s = self._load()
            style = self._styles.get(voice)
            if style is None:
                style = self._styles[DEFAULT]
            out = []
            ph = sounds or self.speller(voice[0] == "b").sounds(text)
            if not sounds and " " in text.strip():
                ph = first_word(ph)
            for ph in chunks(ph):
                ids = [VOCAB[c] for c in ph if c in VOCAB]
                if not ids:
                    continue
                a = s.run(None, {"tokens": np.array([[0, *ids, 0]], np.int64), "style": style[min(len(ids), len(style)) - 1].reshape(1, -1).astype(np.float32),
                                 "speed": np.array([speed], np.float32)})[0].ravel()
                out.append(trim(a))
                out.append(np.zeros(int(RATE * .12 / speed), np.float32))
            a = np.concatenate(out[:-1]) if out else np.zeros(0, np.float32)
            self._cache[key] = a
            while sum(len(q) for q in self._cache.values()) > RATE * 400:
                self._cache.popitem(last=False)
            return a


FIRST = {"\u00f0\u0259": "\u00f0\u02cc\u0259", "\u00f0i": "\u00f0\u02cci", "\u026an": "\u02cc\u026an", "t\u0259": "t\u02cc\u0259", "tu": "t\u02ccu", "\u028cv": "\u02cc\u028cv", "\u026at": "\u02cc\u026at", "wi": "w\u02cci", "\u00e6t": "\u02cc\u00e6t", "\u00e6nd": "\u02cc\u00e6nd"}


def first_word(ph):
    """The, In, To, Of, It, We, At and And at the beginning of a sentence get a light stress; without it they are over before one hears them."""
    w, gap, rest = ph.partition(" ")
    return FIRST[w] + gap + rest if gap and rest and w in FIRST else ph


def stretch(a, speed):
    """Faster or slower at the same pitch. Pieces of 30 ms are laid over each other where the waves fit best."""
    n = len(a)
    if abs(speed - 1) < .015 or n < 3000:
        return a
    w, reach = 720, 260
    hop = w // 2
    win = np.hanning(w + 1)[:w].astype(np.float32)
    count = max(1, int((n / speed - w) / hop) + 1)
    out = np.zeros(count * hop + w, np.float32)
    src = np.concatenate([a, np.zeros(w + 2 * reach + hop, np.float32)]).astype(np.float32)
    at = 0
    out[:w] = src[:w] * win
    out[:hop] = src[:hop]
    for k in range(1, count):
        want = src[at + hop:at + hop + w]                      # how the last piece would go on
        lo = max(0, int(k * hop * speed) - reach)
        if lo + w + 2 * reach > len(src):
            break
        c = np.correlate(src[lo:lo + 2 * reach + w], want, "valid")
        e = np.cumsum(np.concatenate([[0.0], src[lo:lo + 2 * reach + w].astype(np.float64) ** 2]))
        at = lo + int(np.argmax(c / np.sqrt(e[w:w + len(c)] - e[:len(c)] + 1e-3)))
        out[k * hop:k * hop + w] += src[at:at + w] * win
    return out[:int(n / speed)]


def trim(a):
    k = np.flatnonzero(np.abs(a) > .008)
    return a[max(0, k[0] - 600):k[-1] + 1400] if len(k) else a[:0]


def pieces(ph, most, least):
    """Cut as the phone apps do it; only for the name of a sentence."""
    out = []
    while len(ph) > most:
        q = max(ph.rfind(c, least, most) for c in ";:,.")
        q = q + 1 if q > 0 else max(ph.rfind(" ", least, most), least)
        out.append(ph[:q].strip())
        ph = ph[q:].strip()
    return [p for p in out + [ph] if p]


def chunks(ph):
    """Long sentences are cut at a comma or a space."""
    out = []
    while len(ph) > LIMIT:
        q = max(ph.rfind(c, 120, LIMIT) for c in (";", ":", ",", "."))
        q = q + 1 if q > 0 else ph.rfind(" ", 120, LIMIT)
        q = q if q > 0 else LIMIT
        out.append(ph[:q].strip())
        ph = ph[q:].strip()
    return out + [ph] if ph else out


def seconds(text, speed=1.0):
    """Rough length, for "about 23 minutes left"."""
    return (len(re.sub(r"\s+", " ", text)) / 15.2) / speed
