"""Keeps words, reading places and voice choices the same on all devices, through a folder in the user's own Google Drive.

This file has no window and no network code, so that the computer and the phone apps use the very same rules:

- Everything is one map: {key: [time, device, value]}. The newest entry of a key wins on every device; None means "removed".
- A device writes only its own file in Google Drive and reads the files of the others, so nothing can be overwritten.
- `Sync.run()` and `Sync.sign_in()` are generators. They hand out web requests and get the answers sent in; whoever drives them does the talking.
"""
from __future__ import annotations

import base64
import calendar
import copy
import hashlib
import json
import random
import re
import time

from . import library

SCOPE = "https://www.googleapis.com/auth/drive.file"        # only files that PaperGlide made itself. Google refuses its hidden folder (drive.appdata) with a sign-in code.
FOLDER, KIND = "PaperGlide Sync", "application/vnd.google-apps.folder"
AUTH = "https://oauth2.googleapis.com"
API = "https://www.googleapis.com"
FORMAT = 1
MAX_FILE = 12 << 20
PLACES = 1000                        # papers whose place is kept
EARS = 300                           # papers whose heard lines are kept
AUDIO = re.compile(r"audio-([0-9a-f]{16})-([a-z]{2}_[a-z]{2,20})-(\d{1,5})-([0-9a-f]{8})\.pga")      # paper, voice, sentences, which ones
OLD = 400 * 86400000                 # removed entries are forgotten after this time
READ = ("citations", "abbreviations", "equations", "captions", "references", "formulas")
CHOICES = dict({"read." + k: None for k in READ}, voice=None, voice_speed=None)
BASE_CHECKED = 1000000               # words from before the first sync: checked ones win, then the higher version of a library


class SignIn(Exception):
    """The permission is gone; the user has to connect again."""


class Trouble(Exception):
    """A sentence for the user; it is tried again later."""

    def __init__(self, text, offline=False):
        super().__init__(text)
        self.offline = offline


# ------------------------------------------------------------------ the same paper on another device
def _h(t):
    return int.from_bytes(hashlib.blake2b(t.encode("utf-8"), digest_size=5).digest(), "big")


def sketch(texts, pages, ident=b""):
    """What a paper is recognized by: a few numbers made from the words of its first pages, never the words themselves.

    It stays the same when the file is renamed or saved with highlights, or when the publisher stamps a date on each download.
    """
    w = re.findall(r"[a-z]{3,}", " ".join(texts).lower().replace("\ufb01", "fi").replace("\ufb02", "fl"))
    s = sorted({_h(a + " " + b) for a, b in zip(w, w[1:])})[:10] if len(w) >= 40 else []
    return dict(n=int(pages), s=s, i=hashlib.sha256(ident).hexdigest()[:12] if ident and len(set(ident)) > 2 else "")


def same_paper(a, b):
    if a.get("n") != b.get("n"):
        return False
    x, y = a.get("s") or [], b.get("s") or []
    if x and y:
        return len(set(x) & set(y)) >= max(1, .6 * min(len(x), len(y)))
    return bool(a.get("i")) and a.get("i") == b.get("i")


# ------------------------------------------------------------------ setup of Google's side
def read_setup(t):
    """(client id, secret) from Google's JSON file or from the setup code of another device; ValueError with a sentence."""
    t = (t or "").strip().lstrip("\ufeff")
    try:
        if t.startswith("PG4-"):
            q = re.sub(r"\s+", "", t[4:])
            d = json.loads(base64.urlsafe_b64decode(q + "=" * (-len(q) % 4)).decode("utf-8"))
            cid, sec = d["c"], d["s"]
        else:
            d = json.loads(t)
            d = d.get("installed") or d.get("web") or d
            cid, sec = d["client_id"], d.get("client_secret", "")
    except (ValueError, KeyError, TypeError, AttributeError) as ex:
        raise ValueError("this is not Google's client file or a PaperGlide setup code") from ex
    if not re.fullmatch(r"[\w-]{6,120}\.apps\.googleusercontent\.com", str(cid)) or not re.fullmatch(r"[\w.~-]{0,200}", str(sec)):
        raise ValueError("this is not Google's client file or a PaperGlide setup code")
    return str(cid), str(sec)


def setup_code(cid, sec):
    return "PG4-" + base64.urlsafe_b64encode(json.dumps(dict(c=cid, s=sec), separators=(",", ":")).encode()).decode().rstrip("=")


# ------------------------------------------------------------------ what comes in is checked
def _text(v, n):
    return isinstance(v, str) and len(v) <= n


def _good(k, v):
    """Is this an entry that this version understands?"""
    if v is None:
        return True
    p = k.split("\t")
    if p[0] == "w":
        return len(p) == 2 and _text(v, 600) and bool(v.strip())
    if p[0] == "t":
        return len(p) == 3 and isinstance(v, list) and len(v) == 4 and _text(v[0], 600) and _text(v[1], 600) and v[2] in library.KINDS and isinstance(v[3], (bool, int)) and bool(v[0] or v[1])
    if p[0] == "l":
        return len(p) == 2 and isinstance(v, list) and len(v) == 3 and _text(v[0], 60) and _text(v[1], 200) and _text(v[2], 200) and v[0].lower() == p[1]
    if p[0] == "o":
        n = p[1] if len(p) == 2 else ""
        if n == "voice":
            return bool(re.fullmatch(r"[a-z]{2}_[a-z]{2,20}", v)) if isinstance(v, str) else False
        if n == "voice_speed":
            return isinstance(v, (int, float)) and not isinstance(v, bool) and .4 <= v <= 4
        if n == "read.equations":
            return v in ("smart", "words", "announce")
        if n == "read.captions":
            return v in ("full", "first", "name", "none")
        return n in CHOICES and isinstance(v, bool)
    if p[0] in ("p", "h"):
        num = lambda q, hi: isinstance(q, (int, float)) and not isinstance(q, bool) and 0 <= q <= hi
        return len(p) == 2 and isinstance(v, dict) and num(v.get("n"), 100000) and num(v.get("g"), 100000) and num(v.get("y"), 1 if p[0] == "p" else 1e7) and isinstance(v.get("s"), list) and len(v["s"]) <= 16 and \
            all(isinstance(q, int) for q in v["s"]) and _text(v.get("i", ""), 40)
    if p[0] in ("e", "m"):                                              # what was heard: {page: [[first, last], …]}
        if not (len(p) == 2 and isinstance(v, dict) and isinstance(v.get("n"), int) and isinstance(v.get("r"), int) and isinstance(v.get("s"), list) and len(v["s"]) <= 16 and isinstance(v.get("p"), dict) and len(v["p"]) <= 20000):
            return False
        return all(isinstance(q, str) and q.isdigit() and isinstance(l, list) and len(l) <= 5000 and all(isinstance(s, list) and len(s) == 2 and all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x < 1 << 31 for x in s) and s[0] < s[1] for s in l)
                   for q, l in v["p"].items())
    return True                                                  # something from a newer version: kept and passed on, not used


def clean(m):
    """The usable entries of a map that came from Google Drive."""
    out = {}
    if isinstance(m, dict):
        for k, e in m.items():
            if isinstance(k, str) and len(k) < 500 and isinstance(e, list) and len(e) == 3 and isinstance(e[0], int) and not isinstance(e[0], bool) and 0 <= e[0] < 1 << 53 and _text(e[1], 40) and _good(k, e[2]):
                out[k] = e
    return out


def newer(a, b):
    """Does entry a win over entry b? The same answer on every device, whatever the order they meet in."""
    if b is None:
        return True
    if (a[0], a[1]) != (b[0], b[1]):
        return (a[0], a[1]) > (b[0], b[1])
    return json.dumps(a[2], sort_keys=True) > json.dumps(b[2], sort_keys=True)


def merge(into, other):
    """Takes over what is newer -> the keys that changed."""
    ch = [k for k, e in other.items() if newer(e, into.get(k))]
    for k in ch:
        into[k] = other[k]
    return ch


# ------------------------------------------------------------------ one device
class Sync:
    """state: a dictionary that the app keeps in a file. secret: the keys to Google Drive, kept apart from it."""

    def __init__(self, state=None, secret=None, name="", now=None):
        s = state if isinstance(state, dict) and state.get("v") == FORMAT and isinstance(state.get("map"), dict) else {}
        self.now_ = now or (lambda: int(time.time() * 1000))
        self.dev = s.get("dev") or "%012x" % random.SystemRandom().getrandbits(48)
        self.name = s.get("name") or name or "My device"
        self.map = clean(s.get("map", {}))
        self.up = set(s.get("up", [])) & set(self.map)           # changed here and not in Google Drive yet
        self.seen = dict(s.get("seen", {}))                      # file in Google Drive -> its checksum when it was read
        self.names = dict(s.get("names", {}))
        self.mine = s.get("mine", "")
        self.off = int(s.get("off", 0))                          # this device's clock compared with Google's
        self.want = dict(dict(words=True, places=True, choices=True), **{k: bool(v) for k, v in s.get("want", {}).items() if k in ("words", "places", "choices")})
        self.last = int(s.get("last", 0))
        self.told = dict(s.get("told", {}))                      # places of others that were offered already
        self.who = s.get("who") if isinstance(s.get("who"), str) else ""             # the Google account
        self.aud = {k: list((s.get("aud") or {}).get(k, [])) for k in ("sent", "got")}      # sound files that went up and came down
        self.audio_note, self.audio_used = "", 0
        self.secret = dict(secret or {})
        self.token, self.until = "", 0
        self.gone = set()                                        # libraries that the user removed just now
        self.inc, self.inc_seen, self.inc_names = {}, {}, {}     # what arrived and waits for take()
        self.news = 0                                            # goes up when others brought something

    def state(self):
        return dict(v=FORMAT, dev=self.dev, name=self.name, map=self.map, up=sorted(self.up), seen=self.seen, names=self.names, mine=self.mine, off=self.off, want=self.want, last=self.last, told=self.told, who=self.who, aud=self.aud)

    @property
    def on(self):
        return bool(self.secret.get("refresh"))

    def now(self):
        return self.now_() + self.off

    def _put(self, k, v, t=None):
        old = self.map.get(k)
        if t is None:
            t = max(self.now(), old[0] + 1 if old else 0)        # a change made here is always newer than what it replaces
        self.map[k] = [int(t), self.dev, v]
        self.up.add(k)

    # ---- what the user has on this device
    def note(self, say, libs, choices, base=(), sure=False, trust=True):
        """Finds what the user changed since the last time and stamps it with the time. True when there was something.

        say: {word: how}. libs: [library.Library]. choices: {"voice": …, "read.equations": …}. base: [library.Library] that come with PaperGlide.
        sure: the user has just changed the words, so even many removed ones are meant. trust: False when the settings could not be read.
        """
        self._sure, self._trust = sure, trust
        self._join, self.join = self.join, False
        before = dict(self.map)
        built = {b.name.lower(): b for b in base or ()}
        for low in self.gone:                                    # a library was removed, or its changes were thrown away
            old = {"t\t%s\t%s" % (low, q["term"]): _entry(q) for q in built[low].terms} if low in built else {}
            for k in [k for k, e in self.map.items() if k == "l\t" + low or k.startswith("t\t%s\t" % low)]:
                if self.map[k][2] != old.get(k):
                    self._put(k, old.get(k))
        self.gone = set()
        self.hole = False
        if self.want["words"]:
            names = {q.name.lower() for q in libs}
            self.hole = any(k.startswith("l\t") and e[2] is not None and k[2:] not in names for k, e in self.map.items())
            cur = {"w\t" + k: v for k, v in say.items() if _good("w\t" + k, v) and "\t" not in k and len(k) < 200}
            self._compare("w\t", cur, 1)
            for lib in libs:
                low = lib.name.lower()
                b = {q["term"]: _entry(q) for q in built[low].terms} if low in built else {}
                pre, cur = "t\t%s\t" % low, {}
                for q in lib.terms:
                    e = _entry(q)
                    k = pre + q["term"]
                    if (b.get(q["term"]) != e or k in self.map) and len(k) < 500 and _good(k, e):
                        cur[k] = e
                lost = {pre + t for t in b if t not in {q["term"] for q in lib.terms}}
                self._compare(pre, cur, lambda e, v=lib.version: (BASE_CHECKED if e[3] else 0) + min(v, 9999), lost)
                head = [lib.name, lib.author, lib.about]
                if low not in built and _good("l\t" + low, head):
                    self._compare_one("l\t" + low, head, min(lib.version, 9999))
        if self.want["choices"]:
            for k, v in choices.items():
                if k in CHOICES and _good("o\t" + k, v):
                    self._compare_one("o\t" + k, v, 0 if v == DEFAULT.get(k) and not self.last else 1)
        self.hole = self.hole or self._join
        return any(before.get(k) is not e for k, e in self.map.items())

    def _compare(self, pre, cur, t0, lost=()):
        """t0: the time given to what was there before the first sync, so that it never wins over a real change."""
        have = {k for k, e in self.map.items() if k.startswith(pre) and e[2] is not None}
        gone = [k for k in have if k not in cur] + [k for k in lost if k not in self.map]
        if not self._trust or len(gone) > 12 and len(gone) > .5 * len(have) and not self._sure:
            self.hole = self.hole or bool(gone)                  # a damaged or emptied file is not the user's wish: it is filled again
            gone = []
        if self._join:
            gone, cur = [], {k: v for k, v in cur.items() if k not in self.map}
        for k, v in cur.items():
            old = self.map.get(k)
            if old is None:
                self._put(k, v, None if self.last else t0(v) if callable(t0) else t0)
            elif old[2] != v:
                self._put(k, v)
        for k in gone:
            self._put(k, None)

    _sure, _trust = False, True
    hole = False                     # something is missing on this device: the app shows everything again

    def _compare_one(self, k, v, t0):
        old = self.map.get(k)
        if old is None:
            if t0 and not (self.last and k[2:] in DEFAULT and v == DEFAULT[k[2:]]):
                self._put(k, v, None if self.last else t0)
        elif old[2] != v and not self._join:
            self._put(k, v)

    def switch(self, part, on):
        """words, places or choices. What was switched on again first takes what the others have; nothing here counts as removed."""
        if on and not self.want.get(part):
            self.join = True
        self.want[part] = bool(on)

    join = _join = False

    # ---- what the others have
    def say(self):
        return {k[2:]: e[2] for k, e in sorted(self.map.items()) if k.startswith("w\t") and e[2] is not None}

    def libraries(self, base=()):
        """{name in small letters: library.Library} as it should be on this device; only libraries that sync knows about."""
        out, built = {}, {b.name.lower(): b for b in base}
        terms = {}
        for k, e in self.map.items():
            if k.startswith("t\t"):
                _, low, t = k.split("\t")
                terms.setdefault(low, {})[t] = e[2]
        for low in set(terms) | {k[2:] for k, e in self.map.items() if k.startswith("l\t") and e[2] is not None}:
            head = self.map.get("l\t" + low, (0, "", None))[2]
            if low not in built and head is None:
                continue
            lib = copy.copy(built[low]) if low in built else library.Library(head[0], head[1], 1, head[2], [])
            d = {q["term"]: dict(q) for q in lib.terms}
            for t, v in terms.get(low, {}).items():
                if v is None:
                    d.pop(t, None)
                else:
                    d[t] = library.term(t, v[0], v[1], v[2], bool(v[3]))
            if low in built and all(v is None for v in terms.get(low, {}).values()) and len(d) == len(built[low].terms):
                continue
            lib.terms = list(d.values())
            if lib.terms:
                out[low] = lib
        return out

    def removed(self):
        """Libraries that were removed on another device."""
        return {k[2:] for k, e in self.map.items() if k.startswith("l\t") and e[2] is None}

    def choices(self):
        return {k[2:]: e[2] for k, e in self.map.items() if k.startswith("o\t") and e[2] is not None and k[2:] in CHOICES}

    # ---- reading places
    def _paper(self, sk):
        """The number of this paper in the map, also when another device made it."""
        best = None
        for k, e in self.map.items():
            if k[:2] in ("p\t", "h\t", "e\t", "m\t") and e[2] and same_paper(e[2], sk):
                if best is None or k[2:] < best:                 # two devices may have started at the same moment
                    best = k[2:]
        if best is None:
            best = hashlib.sha256(json.dumps([sk["n"], sk["s"] or sk["i"]]).encode()).hexdigest()[:16]
        return best

    def set_place(self, sk, page, y, listening=False, weak=False):
        """page and the part of its height (0 to 1), or the character when listening. True when it is news.

        weak: where the paper stood before anything was read here; it never wins over a place that is known already.
        """
        if not self.want["places"] or not (sk.get("s") or sk.get("i")):
            return False
        k = ("h\t" if listening else "p\t") + self._paper(sk)
        old = self.map.get(k)
        if weak and old:
            return False
        y = int(y) if listening else round(min(1, max(0, float(y))), 3)
        if old and old[2] and old[2]["g"] == page and abs(old[2]["y"] - y) < (1 if listening else .02):
            return False
        v = dict(sk, g=int(page), y=y)
        if not _good(k, v):
            return False
        self._put(k, v, 1 if weak else None)
        return True

    def place(self, sk, listening=False):
        """dict(page, y, name, time, mine) or None: the newest place of this paper on any device."""
        pre = "h\t" if listening else "p\t"
        l = [e for k, e in self.map.items() if k.startswith(pre) and e[2] and same_paper(e[2], sk)]
        if not l or not self.want["places"]:
            return None
        e = max(l, key=lambda q: (q[0], q[1]))
        return dict(page=min(int(e[2]["g"]), sk["n"] - 1), y=e[2]["y"], name=self.names.get(e[1], "another device") if e[1] != self.dev else self.name, time=e[0], mine=e[1] == self.dev)

    # ---- what was heard
    def set_ears(self, sk, r, pages, read=False):
        """pages: {page: [[first, last], …]}; r: when it was marked as not heard the last time. True when it is news."""
        if not self.want["places"] or not (sk.get("s") or sk.get("i")):
            return False
        k = ("m\t" if read else "e\t") + self._paper(sk)
        old = self.map.get(k)
        v = dict(sk, r=int(r), p=pages)
        if old and old[2] and old[2]["r"] == v["r"] and old[2]["p"] == pages or not old and not pages or not _good(k, v):
            return False
        self._put(k, v)
        return True

    def ears(self, sk, read=False):
        """(when it was reset, pages) from any device, or None"""
        l = [e for k, e in self.map.items() if k.startswith("m\t" if read else "e\t") and e[2] and same_paper(e[2], sk)]
        if not l or not self.want["places"]:
            return None
        e = max(l, key=lambda q: (q[2]["r"], q[0], q[1]))
        return e[2]["r"], e[2]["p"]

    def _prune(self):
        now = self.now()
        for pre in ("e\t", "m\t"):
            for k in sorted((k for k in self.map if k.startswith(pre)), key=lambda k: self.map[k][0], reverse=True)[EARS:]:
                del self.map[k]
        for pre in ("p\t", "h\t"):
            l = sorted((k for k, e in self.map.items() if k.startswith(pre)), key=lambda k: self.map[k][0], reverse=True)
            for k in l[PLACES:]:
                del self.map[k]
        for k in [k for k, e in self.map.items() if e[2] is None and e[0] > BASE_CHECKED * 10 and now - e[0] > OLD]:
            del self.map[k]
        self.up &= set(self.map)

    def take(self):
        """Puts what arrived into the map; note() must have been called just before. -> the keys that changed"""
        ch = merge(self.map, self.inc)
        self.up -= {k for k in ch if self.map[k] is self.inc[k]}
        self.seen.update(self.inc_seen)
        self.names.update(self.inc_names)
        self.inc, self.inc_seen, self.inc_names = {}, {}, {}
        self._prune()
        if ch:
            self.news += 1
        return ch

    # ------------------------------------------------------------------ talking to Google; every yield is a request dictionary
    def _ask(self, method, url, body=None, kind="application/json", auth=True, again=True, raw=False):
        h = {"Accept": "application/json"}
        if auth:
            if not self.token or self.until < self.now_() + 60000:
                yield from self._refresh()
            h["Authorization"] = "Bearer " + self.token
        if body is not None:
            h["Content-Type"] = kind
        if method == "PATCH":                                    # not every phone can send this one by its name
            method, h["X-HTTP-Method-Override"] = "POST", "PATCH"
        r = yield dict(method=method, url=url, headers=h, body=body, raw=raw)
        self._answer = r
        code, text = int(r.get("status") or 0), r.get("body") or ""
        self._clock(r.get("date"))
        if code == 0:
            raise Trouble("There is no connection to Google Drive at the moment.", True)
        if code == 401 and auth and again:
            self.token = ""
            return (yield from self._ask(method, url, body, kind, auth, False, raw))
        return code, text

    def _clock(self, d):
        """A device with a wrong clock would win or lose every time, so Google's clock is used."""
        m = re.match(r"\w+, (\d+) (\w+) (\d+) (\d+):(\d+):(\d+) GMT", d or "")
        if m:
            try:
                mon = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split().index(m.group(2)) + 1
                o = calendar.timegm((int(m.group(3)), mon, int(m.group(1)), int(m.group(4)), int(m.group(5)), int(m.group(6)))) * 1000 - self.now_()
                self.off = o if abs(o) > 5000 else 0
            except ValueError:
                pass

    @staticmethod
    def _form(**k):
        from urllib.parse import urlencode
        return urlencode(k)

    def _refresh(self):
        if not self.on:
            raise SignIn("Connect Google Drive first.")
        s = self.secret
        r = yield from self._ask("POST", AUTH + "/token", self._form(client_id=s["id"], client_secret=s["key"], refresh_token=s["refresh"], grant_type="refresh_token"), "application/x-www-form-urlencoded", False)
        d = _json(r[1])
        if r[0] == 200 and d.get("access_token"):
            self.token, self.until = d["access_token"], self.now_() + int(d.get("expires_in", 3000)) * 1000
            if d.get("refresh_token"):
                s["refresh"] = d["refresh_token"]
            return
        if d.get("error") in ("invalid_grant", "invalid_client", "unauthorized_client", "deleted_client"):
            s.pop("refresh", None)
            raise SignIn("Google asks you to connect again. Nothing was lost.")
        raise Trouble("Google Drive does not answer at the moment.")

    def sign_in(self, setup):
        """Yields requests, dict(code=…, url=…) once for the user, and dict(wait=seconds). At the end the device is connected."""
        cid, sec = read_setup(setup) if isinstance(setup, str) else setup
        code, t = yield from self._ask("POST", AUTH + "/device/code", self._form(client_id=cid, scope=SCOPE), "application/x-www-form-urlencoded", False)
        d = _json(t)
        if code != 200 or not d.get("device_code"):
            e = d.get("error") if isinstance(d.get("error"), str) else ""
            raise Trouble({"invalid_client": "Google does not know this client file. Its type must be \u201cTVs and Limited Input devices\u201d.", "invalid_scope": "Google refused the permission that PaperGlide asks for. Please look for a newer version of PaperGlide.",
                           "org_internal": "This Google project works only inside its organization. Choose \u201cExternal\u201d as the audience."}.get(e, "Google did not start the sign-in (%s)." % (d.get("error_description") or e or code)))
        url = d.get("verification_url") or d.get("verification_uri") or "https://www.google.com/device"
        if not re.match(r"https://([\w-]+\.)*google\.com/", url):
            url = "https://www.google.com/device"
        end, wait = self.now_() + int(d.get("expires_in", 1800)) * 1000, max(1, int(d.get("interval", 5)))
        yield dict(code=str(d.get("user_code", "")), url=url)
        while self.now_() < end:
            yield dict(wait=wait)
            try:
                code, t = yield from self._ask("POST", AUTH + "/token", self._form(client_id=cid, client_secret=sec, device_code=d["device_code"], grant_type="urn:ietf:params:oauth:grant-type:device_code"), "application/x-www-form-urlencoded", False)
            except Trouble:
                continue                                         # a short gap in the connection does not end the sign-in
            a = _json(t)
            if code == 200 and a.get("access_token"):
                if not a.get("refresh_token"):
                    raise Trouble("Google did not give a lasting permission. Please try again.")
                if SCOPE not in str(a.get("scope", SCOPE)).split():
                    raise Trouble("The box for Google Drive was not ticked on Google's page. Please connect again and allow it.")
                self.secret = dict(id=cid, key=sec, refresh=a["refresh_token"])
                self.token, self.until = a["access_token"], self.now_() + int(a.get("expires_in", 3000)) * 1000
                self.seen, self.mine, self.up = {}, "", set(self.map)
                self.who, self.aud = "", dict(sent=[], got=[])
                return
            e = a.get("error")
            if e == "slow_down":
                wait += 5
            elif e == "access_denied":
                raise Trouble("The permission was not given on Google's page.")
            elif e == "expired_token":
                break
            elif e != "authorization_pending" and code < 500:
                raise Trouble("Google ended the sign-in (%s)." % (a.get("error_description") or e or code))
        raise Trouble("The code is no longer valid. Please connect again.")

    def _fail(self, code, t):
        d = _json(t).get("error") or {}
        why = " ".join(str(q.get("reason", "")) for q in d.get("errors", []) if isinstance(q, dict)) if isinstance(d, dict) else ""
        if "accessNotConfigured" in t or "SERVICE_DISABLED" in t:
            raise Trouble("The Google Drive API is not switched on yet in your Google project.")
        if "storageQuotaExceeded" in why:
            raise Trouble("Your Google Drive is full.")
        if code in (401,) or "insufficientPermissions" in why or "insufficientScopes" in why:
            raise SignIn("Google asks you to connect again. Nothing was lost.")
        raise Trouble("Google Drive does not answer at the moment (%s)." % code)

    WHAT = "id,name,mimeType,md5Checksum,size,createdTime"

    def _list(self):
        """(the files of the devices, PaperGlide's folders); Google shows PaperGlide nothing but what it made itself."""
        files, folders, tok = [], [], ""
        while True:
            code, t = yield from self._ask("GET", API + "/drive/v3/files?q=trashed%%3Dfalse&pageSize=200&fields=nextPageToken,files(%s)" % self.WHAT + ("&pageToken=" + tok if tok else ""))
            if code != 200:
                self._fail(code, t)
            d = _json(t)
            for f in d.get("files", []):
                if re.fullmatch(r"[\w-]{5,200}", f.get("id", "")):
                    if f.get("mimeType") == KIND and f.get("name") == FOLDER:
                        folders.append(f)
                    elif re.fullmatch(r"device-[0-9a-f]{12}\.json", f.get("name", "")):
                        files.append(f)
            tok = re.sub(r"[^\w~!.=-]", "", d.get("nextPageToken") or "")
            if not tok:
                return files, sorted(folders, key=lambda f: (f.get("createdTime", ""), f["id"]))

    def run(self):
        """One round: read what is new, then write what is new here.

        Yields requests, and dict(take=True) once when something arrived: the app then calls note() and take(), and shows the result.
        """
        self.inc, self.inc_seen, self.inc_names = {}, {}, {}
        files, folders = yield from self._list()
        if self.mine and all(f["id"] != self.mine for f in files):         # Google's list can be a little late with a new file
            code, t = yield from self._ask("GET", API + "/drive/v3/files/%s?fields=%s,trashed" % (self.mine, self.WHAT))
            d = _json(t)
            if code == 200 and not d.get("trashed") and d.get("id") == self.mine:
                files.append(d)
            elif code not in (200, 404):
                self._fail(code, t)
        newest = False
        own = "device-%s.json" % self.dev
        here = {f["id"]: f for f in files}
        if any(i not in here for i in self.seen):                # a file is gone: what it held is written again from here
            self.up = set(self.map)
            self.seen = {i: c for i, c in self.seen.items() if i in here}
        for f in sorted(files, key=lambda f: f["id"]):
            if self.seen.get(f["id"]) == f.get("md5Checksum") or int(f.get("size") or 0) > MAX_FILE:
                continue
            code, t = yield from self._ask("GET", API + "/drive/v3/files/%s?alt=media" % f["id"])
            if code == 404:
                continue
            if code != 200:
                self._fail(code, t)
            d = _json(t)
            if d.get("v") == FORMAT and isinstance(d.get("map"), dict):
                merge(self.inc, clean(d["map"]))
                if f["name"] != own and _text(d.get("name"), 60):
                    self.inc_names[f["name"][7:19]] = d["name"]
            elif isinstance(d.get("v"), int) and d["v"] > FORMAT:
                newest = True
            self.inc_seen[f["id"]] = f.get("md5Checksum")
        if self.inc_seen:
            yield dict(take=True)
            if self.inc_seen:
                self.take()
        mine = sorted((f for f in files if f["name"] == own), key=lambda f: (f.get("createdTime", ""), f["id"]))
        if self.up or not mine:
            sent = {k: self.map[k] for k in self.up}
            body = json.dumps(dict(v=FORMAT, name=self.name, map=self.map), ensure_ascii=False, separators=(",", ":"))
            if mine:
                code, t = yield from self._ask("PATCH", API + "/upload/drive/v3/files/%s?uploadType=media&fields=id,md5Checksum" % mine[0]["id"], body)
            else:
                if not folders:
                    code, t = yield from self._ask("POST", API + "/drive/v3/files?fields=id", json.dumps(dict(name=FOLDER, mimeType=KIND, description="PaperGlide keeps your words and reading places here, so that all your devices have the same ones.")))
                    if code not in (200, 201) or not _json(t).get("id"):
                        self._fail(code, t)
                    folders = [_json(t)]
                b = "pg" + "%016x" % random.getrandbits(64)
                body = "--%s\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n%s\r\n--%s\r\nContent-Type: application/json\r\n\r\n%s\r\n--%s--" % (
                    b, json.dumps(dict(name=own, parents=[folders[0]["id"]], mimeType="application/json")), b, body, b)
                code, t = yield from self._ask("POST", API + "/upload/drive/v3/files?uploadType=multipart&fields=id,md5Checksum", body, "multipart/related; boundary=" + b)
            if code not in (200, 201):
                self._fail(code, t)
            d = _json(t)
            if d.get("id"):
                self.mine = d["id"]
                self.seen[d["id"]] = d.get("md5Checksum")
            self.up -= {k for k, e in sent.items() if self.map.get(k) is e}     # what changed meanwhile goes up next time
        for f in mine[1:]:                                       # a second file from a broken connection
            code, t = yield from self._ask("DELETE", API + "/drive/v3/files/" + f["id"])
            self.seen.pop(f["id"], None)
        self.last = self.now()
        self.newer_format = newest

    newer_format = False

    # ------------------------------------------------------------------ the account and the sound of whole papers
    def account(self):
        """Learns which Google account it is; nothing depends on it."""
        code, t = yield from self._ask("GET", API + "/drive/v3/about?fields=user(emailAddress)")
        w = (_json(t).get("user") or {}).get("emailAddress") if code == 200 else ""
        self.who = w[:120] if isinstance(w, str) else ""

    def _sounds(self):
        out, tok = [], ""
        while True:
            code, t = yield from self._ask("GET", API + "/drive/v3/files?q=trashed%%3Dfalse&pageSize=200&fields=nextPageToken,files(%s)" % self.WHAT + ("&pageToken=" + tok if tok else ""))
            if code != 200:
                self._fail(code, t)
            d = _json(t)
            for f in d.get("files", []):
                m = AUDIO.fullmatch(f.get("name", ""))
                if m and re.fullmatch(r"[\w-]{5,200}", f.get("id", "")):
                    out.append(dict(f, paper=m[1], voice=m[2], which=m[4], size=int(f.get("size") or 0)))
            tok = re.sub(r"[^\w~!.=-]", "", d.get("nextPageToken") or "")
            if not tok:
                return sorted(out, key=lambda f: (f.get("createdTime", ""), f["id"]))

    def audio(self, papers, limit, drop=()):
        """Brings the sound of papers down and up. papers: [dict(id, voice, which, count, whole, send, pack, take)]. drop: papers whose sound is deleted.

        whole: every sentence is here. pack() gives the file, take(bytes) keeps what came. limit: megabytes in Google Drive."""
        self.audio_note = ""
        files = yield from self._sounds()
        for f in [f for f in files if f["paper"] in drop]:
            code, t = yield from self._ask("DELETE", API + "/drive/v3/files/" + f["id"])
            if code not in (200, 204, 404):
                self._fail(code, t)
            files.remove(f)
        self.audio_used = sum(f["size"] for f in files)
        for p in papers:
            there = [f for f in files if f["paper"] == p["id"] and f["voice"] == p["voice"]]
            for f in reversed(there):
                mark = f["id"] + str(f.get("md5Checksum", ""))[:8]
                if p["whole"]() or mark in self.aud["got"] or f["size"] > 400 << 20:
                    continue
                code, b = yield from self._ask("GET", API + "/drive/v3/files/%s?alt=media" % f["id"], raw=True)
                if code == 404:
                    continue
                if code != 200:
                    self._fail(code, b if isinstance(b, str) else "")
                try:
                    p["take"](b)
                except (ValueError, KeyError, TypeError, IndexError):
                    pass                                         # damaged: it is made here
                self.aud["got"] = (self.aud["got"] + [mark])[-600:]
                self.aud["sent"] = (self.aud["sent"] + [f["which"]])[-600:]          # when another device deletes it, it does not go up again from here
            if not p["send"] or not p["whole"]() or p["which"] in self.aud["sent"] or any(f["which"] == p["which"] for f in there):
                continue
            b = p["pack"]()
            if self.audio_used + len(b) - sum(f["size"] for f in there) > limit * 1e6:
                self.audio_note = "The space for audio in Google Drive is full. Delete the audio of a paper, or allow more space."
                continue
            _, folders = yield from self._list()
            if not folders:
                return                                           # the next round of the words makes it
            head = dict(name="audio-%s-%s-%d-%s.pga" % (p["id"], p["voice"], p["count"], p["which"]), parents=[folders[0]["id"]], mimeType="application/octet-stream")
            code, t = yield from self._ask("POST", API + "/upload/drive/v3/files?uploadType=resumable&fields=id,md5Checksum,size", json.dumps(head))
            to = str(self._answer.get("location") or "")
            if code not in (200, 201) or not re.match(r"https://([\w-]+\.)*googleapis\.com/", to):
                self._fail(code, t)
            code, t = yield from self._ask("PUT", to, b, "application/octet-stream")
            if code not in (200, 201):
                self._fail(code, t)
            self.aud["sent"] = (self.aud["sent"] + [p["which"]])[-600:]
            d = _json(t)
            if d.get("id"):
                self.aud["got"] = (self.aud["got"] + [d["id"] + str(d.get("md5Checksum", ""))[:8]])[-600:]
            self.audio_used += len(b)
            for f in there:                                      # the older sound of the same paper
                code, t = yield from self._ask("DELETE", API + "/drive/v3/files/" + f["id"])
                self.audio_used -= f["size"] if code in (200, 204, 404) else 0

    _answer = {}

    def erase(self):
        """Removes PaperGlide's files from Google Drive and ends the permission of all devices; the words on each device stay."""
        files, folders = yield from self._list()
        for f in (yield from self._sounds()) + files + folders:
            code, t = yield from self._ask("DELETE", API + "/drive/v3/files/" + f["id"])
            if code not in (200, 204, 404):
                self._fail(code, t)
        try:                                                     # Google takes the permission from all devices at once, so this is done only here
            yield from self._ask("POST", AUTH + "/revoke", self._form(token=self.secret["refresh"]), "application/x-www-form-urlencoded", False)
        except Trouble:
            pass
        self.forget()

    def forget(self):
        """Disconnects this device only. The keys of the Google project are kept, so that connecting again is quick."""
        self.secret = {k: v for k, v in self.secret.items() if k in ("id", "key")}
        self.token, self.until = "", 0
        self.seen, self.mine, self.up = {}, "", set(self.map)
        self.who, self.aud = "", dict(sent=[], got=[])


DEFAULT = {"voice": "af_heart", "voice_speed": 1.0, "read.citations": True, "read.abbreviations": True, "read.equations": "smart", "read.captions": "full", "read.references": False, "read.formulas": True}


def _entry(q):
    return [q["like"], q["sounds"], q["kind"], bool(q["checked"])]


def _json(t):
    try:
        d = json.loads(t)
        return d if isinstance(d, dict) else {}
    except (ValueError, TypeError):
        return {}
