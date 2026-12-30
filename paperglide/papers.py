"""What PaperGlide remembers of each paper: which sentences were heard, and how much of its sound is ready. And the worker that prepares the sound.

Nothing of this is written into the PDF. Files: folder/papers/index.json, folder/papers/<paper>.json (heard) and <paper>.script.json (the sentences).
"""
from __future__ import annotations

import bisect
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

from PySide6.QtCore import QObject, QTimer, Signal

from . import engine as E
from . import science
from . import sync
from . import textlayout as T
from .analysis import DocIndex
from .settings import folder, write_atomic
from .store import MB_HOUR, Store

RULES = 2                            # goes up when the reading rules change, so that the lists of sentences are made again
KEPT = 1500                          # papers in the list
MOST = 150                           # longer documents are only prepared when asked


def seconds(say):
    return (len(say) + 5) / 15.2


# ------------------------------------------------------------------ spans of characters: [[a, b], …], sorted, apart from each other
def add_span(l, a, b):
    out = []
    for x, y in l:
        if y < a - 2 or x > b + 2:
            out.append([x, y])
        else:
            a, b = min(a, x), max(b, y)
    bisect.insort(out, [a, b])
    return out


def covered(l, a, b):
    return sum(max(0, min(b, y) - max(a, x)) for x, y in l)


def was_heard(l, a, b):
    return b > a and covered(l, a, b) * 2 >= b - a


def union(p, q):
    """Two dictionaries page -> spans."""
    out = {k: [list(s) for s in v] for k, v in p.items()}
    for k, v in q.items():
        for a, b in v:
            out[k] = add_span(out.get(k, []), a, b)
    return out


def good_ears(v):
    """Checks what came from another device -> {page: spans} or None."""
    if not isinstance(v, dict) or len(v) > 20000:
        return None
    out = {}
    for k, l in v.items():
        if not (isinstance(k, str) and k.isdigit()) or not isinstance(l, list) or len(l) > 5000:
            return None
        for s in l:
            if not (isinstance(s, list) and len(s) == 2 and all(isinstance(x, int) and 0 <= x < 1 << 31 for x in s) and s[0] < s[1]):
                return None
        out[k] = [list(s) for s in l]
    return out


def _record(d, p=None):
    d = d if isinstance(d, dict) else {}
    return dict(r=d["r"] if isinstance(d.get("r"), int) else 0, p=(good_ears(d.get("p")) if p is None else p) or {}, h=d["h"] if isinstance(d.get("h"), dict) else {},
                x=d["x"] if isinstance(d.get("x"), dict) else {})


def _hash(t):
    return hashlib.blake2b(t.encode("utf-8", "replace"), digest_size=8).hexdigest() if len(t.strip()) > 20 else ""


def cut(spans, flow):
    """The parts of the spans that lie in sentences of normal text."""
    out = []
    for a, b in spans:
        for x, y in flow:
            if min(b, y) - max(a, x) > 1:
                out = add_span(out, max(a, x), min(b, y))
    return out


def side_lines(pt, spans, flow, away=0):
    """Straight lines beside the paragraphs, as rectangles on the page. flow: the sentences of normal text; away: 1 for the second kind of line."""
    if pt is None or not spans or not flow:
        return []
    spans = cut(spans, flow)
    lines = [q for q in T.lines_of(pt) if q.x1 > q.x0 and q.b > q.a]
    if not spans or not lines:
        return []
    body = [q for q in lines if covered(flow, q.a, q.b) * 2 >= q.b - q.a]
    # columns: long lines of normal text that begin at the same place
    cols = []                                                    # [x0, x1, how many]
    for q in sorted(body, key=lambda q: -(q.x1 - q.x0)):
        if q.x1 - q.x0 < 14 * max(4.0, q.size) and cols:
            continue
        c = next((c for c in cols if min(c[1], q.x1) - max(c[0], q.x0) > .5 * (q.x1 - q.x0)), None)
        if c is None:
            cols.append([q.x0, q.x1, [q.x0]])
        else:
            c[2].append(q.x0)
    for c in cols:                                               # an indented first line does not move the line; one that sticks out does not either
        l = sorted(c[2])
        c[0] = l[len(l) // 4]
    col = lambda q: next((k for k, c in enumerate(cols) if c[0] - 14 <= (q.x0 + q.x1) / 2 <= c[1] + 14), None)
    out = []
    for k, c in enumerate(cols):
        mine = [q for q in lines if col(q) == k]
        inside = set(map(id, body))
        got = sorted((q for q in mine if id(q) in inside and covered(spans, q.a, q.b) >= max(1, .3 * (q.b - q.a))), key=lambda q: q.y0)
        # lines that were left out; pieces of a formula inside a line of text do not count
        rows = [q for q in body if col(q) == k and q.x1 - q.x0 > .25 * (c[1] - c[0])]
        stop = [q for q in mine if (id(q) not in inside or covered(spans, q.a, q.b) < .3 * (q.b - q.a)) and not any(min(q.y1, r.y1) - max(q.y0, r.y0) > .35 * (q.y1 - q.y0) for r in rows if r is not q and id(r) in inside)]
        cur = None
        for q in got:
            near = cur and q.y0 - cur[1] < 1.15 * max(5.0, q.size)
            if near and not any(cur[1] - 2 < (r.y0 + r.y1) / 2 < q.y0 + 2 for r in stop):
                cur[1] = max(cur[1], q.y1)
            else:
                if cur and q.y1 <= cur[1]:
                    continue
                cur = [q.y0, q.y1]
                out.append((c[0], cur))
    x = 5.2 + 3.6 * away
    return [pt.rect_out((max(.6, x0 - x - 1.8), y0 + .6, max(2.4, x0 - x), y1 - .6)) for x0, (y0, y1) in out if y1 - y0 > 4]


def places_of(e, did, rows):
    """Where the sections of the contents begin: [(level, title, page, y)] -> [(page, first character, title, level)]. The height alone is not enough in two columns."""
    flat = lambda t: "".join(c for c in t.lower() if c.isalnum())
    out = []
    for level, title, page, y in rows:
        at = 0
        try:
            pt = e.text(did, page)
            l = T.lines_of(pt)
            t = flat(title)[:24]
            hits = [q for k, q in enumerate(l) if len(t) > 2 and (lambda s: s and (s.startswith(t) or t.startswith(s) and len(s) > 5) or t in s)(flat(pt.text[q.a:(l[k + 1].b if k + 1 < len(l) else q.b)])[:len(t) + 12])]
            q = min(hits, key=lambda q: abs(q.y0 - y)) if hits else next((q for q in l if q.y1 > y + 2), None)
            at = q.a if q is not None else 0
        except Exception:
            pass
        out.append((page, at, title, level))
    return out


# ------------------------------------------------------------------ is the computer plugged in?
def power():
    """(plugged in, percent or None). A computer without a battery is always plugged in."""
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class S(ctypes.Structure):
                _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte), ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]
            s = S()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)) and not s.flag & 128:
                return s.ac != 0, s.percent if s.percent <= 100 else None
        elif sys.platform == "darwin":
            t = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=4).stdout
            import re
            m = re.search(r"(\d+)%", t)
            return "Battery Power" not in t, int(m.group(1)) if m else None
        else:
            root = "/sys/class/power_supply"
            read = lambda *p: open(os.path.join(root, *p)).read().strip()
            for d in sorted(os.listdir(root)):
                if read(d, "type") == "Battery" and os.path.exists(os.path.join(root, d, "capacity")):
                    return read(d, "status") != "Discharging", int(read(d, "capacity"))
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    return True, None


# ------------------------------------------------------------------ all papers
class Papers(QObject):
    changed = Signal(object)                                     # the paper whose numbers are others, or None
    known = Signal(object)                                       # a document was recognized
    _call = Signal(object)

    def __init__(self, win):
        super().__init__(win)
        self.win, self.set = win, win.set
        self.dir = os.path.join(folder(), "papers")
        os.makedirs(self.dir, exist_ok=True)
        self._call.connect(lambda f: f())
        try:
            with open(os.path.join(self.dir, "index.json"), encoding="utf-8") as fh:
                d = json.load(fh)
            self.recs = {k: v for k, v in d.items() if isinstance(v, dict) and isinstance(v.get("sk"), dict)}
        except (OSError, ValueError, AttributeError):
            self.recs = {}
        self.ears, self.scripts, self.share = {}, {}, {}
        self.flows, self.pages, self._readers = {}, {}, {}
        self.by_doc, self._asked = {}, set()
        self.store = Store()
        self.store.limit = float(self.set["keep_sound"])
        self.store.order = lambda pid: self.recs.get(pid, {}).get("opened", 0)
        self.t = QTimer(self, singleShot=True, interval=2500)
        self.t.timeout.connect(self.save)
        self.dirty = set()
        self.worker = Preparer(self)
        self.store.keep = lambda: [p for p in (self.worker.now, *self.by_doc.values()) if p]

    def main(self, f):
        """Runs f on the window's thread."""
        self._call.emit(f)

    # ---- which paper is it?
    def pid(self, d):
        return self.by_doc.get(d.id) if d is not None else None

    def rec(self, d):
        return self.recs.get(self.pid(d) or "")

    def know(self, d):
        """Recognizes a paper by its first pages, once, in the background."""
        if d is None or not d.ready or d.id in self.by_doc or d.id in self._asked:
            return
        self._asked.add(d.id)
        n = d.n

        def done(j):
            self._asked.discard(d.id)
            if j.error is None and j.result:
                self.take(d, j.result)
        d.eng.submit(lambda e, j: sync.sketch([e.plain_text(d.id, i) for i in range(min(3, n))], n, e.ident(d.id)), E.P_INDEX, done)

    def take(self, d, sk):
        pid = next((k for k, r in self.recs.items() if sync.same_paper(r["sk"], sk)), None)
        here = os.path.normcase(d.path)
        moved = False
        if pid is None:                                          # pages were added or deleted: the same file, almost the same words
            for k, r in self.recs.items():
                x, y = set(r["sk"].get("s") or ()), set(sk.get("s") or ())
                if os.path.normcase(r.get("path", "")) == here and x and y and len(x & y) >= .6 * min(len(x), len(y)):
                    pid, moved = k, True
                    r["sk"] = sk
                    self.scripts.pop(k, None)
                    break
        if pid is None:
            seed = [sk["n"], sk["s"] or sk["i"]] if sk.get("s") or sk.get("i") else [sk["n"], here]
            pid = hashlib.sha256(json.dumps(seed).encode()).hexdigest()[:16]
            self.recs[pid] = dict(sk=sk)
        r = self.recs[pid]
        r.update(path=d.path, name=d.name, title=d.title, pages=d.n, opened=int(time.time()))
        self.by_doc[d.id] = pid
        while len(self.recs) > KEPT:
            old = min((k for k in self.recs if k not in self.by_doc.values()), key=lambda k: self.recs[k].get("opened", 0), default=None)
            if old is None:
                break
            self.drop(old)
        self.soon()
        if moved:
            self.pages_changed(d)
        self.known.emit(d)
        self.changed.emit(pid)
        self.worker.poke()

    def drop(self, pid):
        self.recs.pop(pid, None)
        for q in (self.ears, self.scripts, self.share):
            q.pop(pid, None)
        self.store.forget(pid)
        for x in (".json", ".script.json"):
            try:
                os.unlink(os.path.join(self.dir, pid + x))
            except OSError:
                pass

    def closed(self, d):
        self.by_doc.pop(d.id, None)
        self._readers.pop(d.id, None)
        for k in [k for k in self.pages if k[0] == d.id]:
            del self.pages[k]

    # ---- files
    def soon(self, pid=None):
        if pid:
            self.dirty.add(pid)
        if not self.t.isActive():
            self.t.start()

    def _read(self, name):
        try:
            with open(os.path.join(self.dir, name), encoding="utf-8") as fh:
                d = json.load(fh)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self):
        try:
            write_atomic(os.path.join(self.dir, "index.json"), json.dumps(self.recs, ensure_ascii=False, separators=(",", ":")))
            for pid in list(self.dirty):
                if pid in self.ears:
                    write_atomic(os.path.join(self.dir, pid + ".json"), json.dumps(self.ears[pid], separators=(",", ":")))
                self.dirty.discard(pid)
        except OSError:
            pass

    # ---- what was heard
    def heard_of(self, pid):
        """{"r": when it was marked as not heard, "p": {page: spans}, "h": {page: what the page is recognized by}, "m": the same for reading}"""
        if pid not in self.ears:
            d = self._read(pid + ".json")
            p = good_ears(d.get("p"))
            self.ears[pid] = dict(_record(d, p), m=_record(d.get("m")))
        return self.ears[pid]

    def read_of(self, pid):
        """The same for what was read with the eyes."""
        return self.heard_of(pid)["m"]

    def spans(self, d, i):
        pid = self.pid(d)
        return self.heard_of(pid)["p"].get(str(i), ()) if pid else ()

    def read_spans(self, d, i):
        pid = self.pid(d)
        return self.read_of(pid)["p"].get(str(i), ()) if pid else ()

    def flow(self, d, i):
        """The sentences of normal text on a page [(a, b)], without titles, headings, equations, captions; None while they are looked for."""
        pid = self.pid(d)
        if not pid:
            return None
        s = self.script(pid)
        if s.get("l") and s.get("tag") == self.tag() and len(s["l"][0]) > 5:
            f = self.flows.get(pid)
            if f is None or f[0] is not s:
                m = {}
                for q in s["l"]:
                    if q[5]:
                        m.setdefault(q[0], []).append((q[1], q[2]))
                        if len(q) > 6:                           # it goes on at the next page
                            m.setdefault(q[6][0], []).append((q[6][1], q[6][2]))
                f = self.flows[pid] = (s, m)
            return f[1].get(i, [])
        f = self.pages.get((d.id, i))
        if f is not None:
            return f
        self.pages[d.id, i] = ()                                 # this page at once, the whole paper afterwards
        self.look_at(d, i, lambda l: self.changed.emit(pid))
        return None

    def look_at(self, d, i, done):
        """Finds the sentences of one page; done([(a, b)])"""
        from . import speech
        words, opt = self.win.words(), dict(self.set["read"])
        pid = self.pid(d)

        def work(e, j):
            r = self._readers.get(d.id)
            if r is None:
                r = self._readers[d.id] = speech.prepare(e, d, opt, words)
            c = {}
            l = [(int(q["on"][1]), int(q["on"][2])) for q in (speech.page_script(e, d, r, i - 1, c) if i else ()) if q.get("on") and q.get("plain")]
            return l + [(int(q["a"]), int(q["b"])) for q in speech.page_script(e, d, r, i, c) if q.get("plain") and q.get("page", i) == i]

        def got(j):
            self.pages[d.id, i] = j.result or []
            done(j.result or [])
            self.worker.count(pid)
        d.eng.submit(work, E.P_VISIBLE, got)

    def mark_read(self, d, parts, keep=False):
        """parts: {page: (a, b)} that was selected. The whole sentences are marked, or unmarked when all of them were marked. -> what to give to put_read to undo it, or None"""
        pid = self.pid(d)
        if not pid:
            return None
        m, hit = self.read_of(pid), []
        for i, (a, b) in parts.items():
            hit += [(i, x, y) for x, y in self.flow(d, i) or () if min(b, y) - max(a, x) >= min(2, y - x)]
        if not hit:
            return None
        was = (pid, m["r"], {k: [list(s) for s in v] for k, v in m["p"].items()})
        off = not keep and all(covered(m["p"].get(str(i), ()), x, y) >= .9 * (y - x) for i, x, y in hit)
        for i, x, y in hit:
            k = str(i)
            if off:
                m["p"][k] = [s for p, q in m["p"].get(k, []) for s in ([p, min(q, x)], [max(p, y), q]) if s[1] - s[0] > 2]
                if not m["p"][k]:
                    del m["p"][k]
            else:
                m["p"][k] = add_span(m["p"].get(k, []), x, y)
            pt = d.texts.get(i)
            if k not in m["h"] and pt is not None:
                m["h"][k] = _hash(pt.text)
        if off:
            m["r"] = int(time.time() * 1000)                     # so that other devices take it away too
        self._new(pid)
        return was

    def put_read(self, was):
        pid, _, p = was
        m = self.read_of(pid)
        m["p"], m["r"] = p, int(time.time() * 1000)
        self._new(pid)

    def played(self, d, it):
        """A sentence was played to its end."""
        pid = self.pid(d)
        if not pid or it.get("kind") == "slow" or it["b"] <= it["a"]:
            return
        e, k = self.heard_of(pid), str(it["page"])
        l = e["p"].get(k, [])
        if covered(l, it["a"], it["b"]) >= it["b"] - it["a"]:
            return
        for i, a, b in [(it["page"], it["a"], it["b"])] + ([it["on"]] if it.get("on") else []):
            k = str(i)
            e["p"][k] = add_span(e["p"].get(k, []), int(a), int(b))
            pt = d.texts.get(i)
            if k not in e["h"] and pt is not None:
                e["h"][k] = _hash(pt.text)
        self._new(pid)

    def _new(self, pid):
        self.share.pop(pid, None)
        self.share.pop((pid, "m"), None)
        r = self.recs.get(pid)
        if r is not None:
            r["heard"] = round(self.heard_share(pid), 4)
            r["read"] = round(self.read_share(pid), 4)
        self.soon(pid)
        self.changed.emit(pid)

    def unhear(self, pid):
        self.heard_of(pid).update(r=int(time.time() * 1000), p={}, h={}, x={})
        self._new(pid)

    def unread(self, pid):
        self.read_of(pid).update(r=int(time.time() * 1000), p={}, h={}, x={})
        self._new(pid)

    def merge(self, pid, r, p, read=False):
        """What was heard or read on another device. True when something is new here."""
        e = self.read_of(pid) if read else self.heard_of(pid)
        if r < e["r"]:
            return False
        q = p if r > e["r"] else union(e["p"], p)
        if q == e["p"] and r == e["r"]:
            return False
        e["p"], e["r"] = q, r
        self._new(pid)
        return True

    def pages_changed(self, d):
        """Pages were moved, added or deleted: what was heard goes with its page. Undo brings it back."""
        pid = self.pid(d)
        if not pid:
            return
        e = self.heard_of(pid)
        self.scripts.pop(pid, None)
        self.flows.pop(pid, None)
        self._readers.pop(d.id, None)
        for k in [k for k in self.pages if k[0] == d.id]:
            del self.pages[k]
        olds = []
        for q in (e, e["m"]):
            old = dict(q["x"])
            old.update({q["h"][k]: v for k, v in q["p"].items() if q["h"].get(k)})
            olds.append((q, old))
        if not any(o for _, o in olds):
            return
        n = d.n

        def done(j):
            if j.error is not None:
                return
            now = {h: i for i, h in reversed(list(enumerate(j.result))) if h}
            for q, old in olds:
                q["p"] = {str(now[h]): v for h, v in old.items() if h in now}
                q["h"] = {str(now[h]): h for h in old if h in now}
                q["x"] = {h: v for h, v in old.items() if h not in now}
            self._new(pid)
        d.eng.submit(lambda e_, j: [_hash(e_.text(d.id, i).text) for i in range(min(n, 2000))], E.P_INDEX, done)

    # ---- the sentences of the whole paper
    def tag(self):
        """What the sentences depend on, apart from the paper."""
        r = self.set["read"]
        opt = {k: r[k] for k in science.OPTIONS if k in r}
        libs = [(n, lib.version, len(lib.terms)) for n, on, lib in self.win.shelf().all() if on]
        return hashlib.sha256(json.dumps([RULES, opt, sorted(self.set["say"].items()), libs], sort_keys=True, default=str).encode()).hexdigest()[:12]

    def script(self, pid):
        """{"tag", "n", "l": [[page, a, b, seconds, at], …], "keys": {voice: [name of each sentence]}} or {}"""
        if pid not in self.scripts:
            d = self._read(pid + ".script.json")
            self.scripts[pid] = d if isinstance(d.get("l"), list) and isinstance(d.get("keys"), dict) else {}
        return self.scripts[pid]

    def put_script(self, pid, s):
        self.scripts[pid] = s
        self.share.pop(pid, None)
        self.share.pop((pid, "m"), None)
        try:
            write_atomic(os.path.join(self.dir, pid + ".script.json"), json.dumps(s, separators=(",", ":")))
        except OSError:
            pass

    # ---- numbers for the lists
    def heard_share(self, pid):
        if pid not in self.share:
            self.share[pid] = self._share(pid, self.heard_of(pid)["p"])
        return self.share[pid]

    def read_share(self, pid):
        if (pid, "m") not in self.share:
            self.share[pid, "m"] = self._share(pid, self.read_of(pid)["p"])
        return self.share[pid, "m"]

    @staticmethod
    def _plain(l):
        """Normal text only; titles, headings, captions and equations do not count."""
        q = [x for x in l or () if len(x) > 5 and x[5]]
        return q or l or []

    def _share(self, pid, p):
        if not p:
            return 0.0
        l = self._plain(self.script(pid).get("l"))
        if l:
            s = sum(q[3] for q in l if was_heard(p.get(str(q[0]), ()), q[1], q[2])) / max(1, sum(q[3] for q in l))
        else:                                                    # not counted yet: about 1.12 letters are said for each one, 270 seconds a page
            s = sum(b - a for v in p.values() for a, b in v) * 1.05 / 15.2 / max(270.0, 270.0 * self.recs.get(pid, {}).get("pages", 1))
        return 1.0 if s > .985 else s

    def ready(self, pid):
        """How much of the sound is kept, 0 to 1, for the chosen voice."""
        s = self.script(pid)
        k = s.get("keys", {}).get(self.set["voice"])
        if not k:
            return 0.0
        have = self.store.names(pid)
        l = s["l"]
        got = sum(q[3] for q, n in zip(l, k) if n in have)
        f = got / max(1e-9, sum(q[3] for q in l))
        return 1.0 if f > .985 and all(n in have for n in k) else min(f, .99)

    def whole(self, pid):
        """Is every sentence kept, for the words and choices of today?"""
        return self.script(pid).get("tag") == self.tag() and self.ready(pid) >= 1

    def length(self, pid):
        l = self.script(pid).get("l")
        return sum(q[3] for q in l) if l else 270.0 * self.recs.get(pid, {}).get("pages", 1)

    def by_section(self, pid, places, read=False):
        """places: [(page, first character, title, level)] in their order -> for each: 0 to 1, or None when it is not known."""
        l = self._plain(self.script(pid).get("l"))
        p = (self.read_of(pid) if read else self.heard_of(pid))["p"]
        if not l or not p:
            return [None] * len(places)
        q = [((x[0], x[1]), x[3], x[3] if was_heard(p.get(str(x[0]), ()), x[1], x[2]) else 0.0) for x in l]
        out = []
        for k, (pg, a, _, lv) in enumerate(places):
            end = next(((g, b) for g, b, _, v in places[k + 1:] if v <= lv and (g, b) > (pg, a)), (1 << 30, 0))
            part = [x for x in q if (pg, a) <= x[0] < end]
            t = sum(x[1] for x in part)
            out.append(sum(x[2] for x in part) / t if t else None)
        return out


# ------------------------------------------------------------------ one paper after another
class Preparer(QObject):
    """Decides every few seconds which paper comes next; a thread makes its sentences. A paper that was begun stays until it is ready."""
    state = Signal()

    def __init__(self, papers):
        super().__init__(papers)
        self.p, self.set = papers, papers.set
        self.want = None                                         # (pid, path, tag, voice) for the thread
        self.now = None                                          # the paper that is being prepared
        self.why = ""
        self.made = 0.0                                          # share of the paper at work
        self.bad = {}                                            # papers that cannot be prepared -> why
        self.cv = threading.Condition()
        self.thread = None
        self.end = False
        self.star = False
        self.jobs = set()                                        # papers whose sentences are only counted
        self.t = QTimer(self, interval=4000)
        self.t.timeout.connect(self.look)
        self.t.start()
        self._power = (0.0, (True, None))
        self.speed = 0.0                                         # seconds of work for one second of sound

    # ---- the order (window's thread)
    @property
    def first(self):
        return self.set["prepare_first"]

    def order(self):
        """Papers that are not ready: starred, begun, placed by hand, then the last opened first."""
        P = self.p
        opened = set(P.by_doc.values())
        lst = {os.path.normcase(p) for p in self.set["queue"]}
        l = []
        for pid, r in P.recs.items():
            star = pid in self.first
            if pid in self.bad or not (star or pid in opened or os.path.normcase(r.get("path", "")) in lst):
                continue
            if not star and (r.get("noauto") or r.get("pages", 0) > MOST):
                continue
            if not os.path.isfile(r.get("path", "")) or P.whole(pid):
                continue
            l.append(pid)
        hand, begun = self.set["prepare_order"], self.set["prepare_now"]

        def rank(pid):
            if pid in self.first:
                return 0, self.first.index(pid), 0
            if pid == begun:
                return 1, 0, 0
            if pid in hand:
                return 2, hand.index(pid), 0
            return 3, 0, -P.recs[pid].get("opened", 0)
        return sorted(l, key=rank)

    def prepare_first(self, pid, on=True):
        f = self.first
        if pid in f:
            f.remove(pid)
        if on:
            f.insert(0, pid)
            self.bad.pop(pid, None)
            self.p.recs.get(pid, {}).pop("noauto", None)
        self.set.save()
        self.look()

    def place(self, first, rest, upto):
        """The order was changed by hand. upto: the last place in rest that was chosen."""
        self.set["prepare_first"] = list(first)
        was = self.set["prepare_order"]
        upto = max([upto] + [k for k, p in enumerate(rest) if p in was])
        self.set["prepare_order"] = list(rest[:upto + 1])
        if rest and rest[0] != self.set["prepare_now"]:
            self.set["prepare_now"] = ""
        self.set.save()
        self.look()

    def count(self, pid):
        """Only finds the sentences of a paper, so that its numbers are right."""
        if pid and self.p.script(pid).get("tag") != self.p.tag():
            self.jobs.add(pid)
            self.look()

    def poke(self):
        QTimer.singleShot(300, self.look)

    def look(self):
        if self.end:
            return
        from . import voice
        P, S = self.p, self.set
        auto = S["auto_prepare"]
        why, pick, star = "", None, False
        if S.get("_quiet"):
            return
        if auto or self.first:
            if not voice.available():
                why = "The natural voice is not installed."
            elif not P.store.usable:
                why = "This computer cannot make MP3 files."
            else:
                if time.monotonic() - self._power[0] > 25:
                    self._power = (time.monotonic(), power())
                plug, level = self._power[1]
                l = self.order()
                some = bool(l)
                if not auto or not plug and not S["auto_battery"]:
                    l = [q for q in l if q in self.first]
                if not l:
                    why = "Waits for the charger." if some and auto else "All papers are ready."
                elif not plug and level is not None and level < S["auto_limit"]:
                    why = "Waits for the charger: the battery is below %d %%." % S["auto_limit"]
                else:
                    used, most = P.store.bytes() / 1e6, float(S["keep_sound"])
                    for q in l:
                        need = 0 if q == self.now else P.length(q) * (1 - P.ready(q)) / 3600 * MB_HOUR
                        if used + need > most * .97 and q != self.now:
                            why = "No space: the limit for saved audio is reached."
                            continue
                        if not _room(P.store.root, need):
                            why = "No space: the disk is almost full."
                            continue
                        pick, why = q, ""
                        break
        if pick and not self.first.count(pick) and S["prepare_now"] != pick:
            S["prepare_now"] = pick
        star = pick in self.first
        r = P.recs.get(pick) if pick else None
        want = (pick, r["path"], P.tag(), S["voice"]) if r else None
        jobs = [(k, P.recs[k]["path"], P.tag(), S["voice"]) for k in self.jobs if k in P.recs]
        with self.cv:
            ch = want != self.want or star != self.star or why != self.why
            self.want, self.star, self.why, self.todo = want, star, why, jobs
            self.cv.notify_all()
        if (want or jobs) and (self.thread is None or not self.thread.is_alive()):
            self.words = P.win.words()
            self.opt = {k: S["read"][k] for k in science.OPTIONS if k in S["read"]}
            self.thread = threading.Thread(target=self._run, name="prepares", daemon=True)
            self.thread.start()
        elif want or jobs:
            self.words = P.win.words()
            self.opt = {k: S["read"][k] for k in science.OPTIONS if k in S["read"]}
        if ch:
            self.state.emit()

    todo = ()

    def next(self):
        l = self.order()
        return l[0] if l else None

    # ---- the thread
    def _ask(self, eng, fn, go):
        j = eng.submit(fn, E.P_INDEX)
        while not j.notify.wait(.2):
            if not go():
                j.cancel()
                raise InterruptedError
        if j.error:
            raise j.error
        return j.result

    def _run(self):
        while not self.end:
            with self.cv:
                job = next(iter(self.todo), None)
                want = self.want
                if job is None and want is None:
                    self.cv.wait(20)
                    if self.want is None and not self.todo:
                        return
                    continue
            try:
                if job is not None:
                    try:
                        self._script(*job, lambda: not self.end)
                    finally:
                        with self.cv:
                            self.todo = [q for q in self.todo if q[0] != job[0]]
                        self.p.main(lambda k=job[0]: (self.jobs.discard(k), self.p.changed.emit(k)))
                else:
                    self._paper(*want)
            except InterruptedError:
                pass
            except Exception as ex:
                if job is None:
                    text = str(ex) or ex.__class__.__name__
                    with self.cv:
                        if self.want == want:
                            self.want = None
                    self.p.main(lambda k=want[0], t=text: (self.bad.__setitem__(k, t), self.first.remove(k) if k in self.first else None, self.look()))
            self.now = None

    def _script(self, pid, path, tag, voice, go):
        """The sentences of a paper and their names -> [(say, pace)]"""
        from . import speech
        from .model import _ids
        win = self.p.win
        doc = next((d for d in list(win.docs) if d.ready and self.p.by_doc.get(d.id) == pid), None)
        own = None
        words, opt = self.words, dict(self.opt)
        if doc is None:
            own = SimpleNamespace(id=next(_ids), n=0, index=DocIndex(), eng=win.eng)
            win.eng.register(own.id, path, None)
            own.n = self._ask(win.eng, lambda e, j: e.info(own.id)["pages"], go)
            doc = own
        try:
            eng = win.eng
            r = self._ask(eng, lambda e, j: speech.prepare(e, doc, opt, words), go)
            items, cache = [], {}
            for i in range(doc.n):
                items += [dict(q, page=q.get("page", i), at=i) for q in self._ask(eng, lambda e, j, i=i: speech.page_script(e, doc, r, i, cache), go)]
        finally:
            if own is not None:
                win.eng.submit(lambda e, j: e.drop(own.id), E.P_INDEX)
        said = [(q["say"], pace(q)) for q in items]
        from . import voice as V
        keys = [speech._voice.key(s, voice, p) for s, p in said] if V.available() else []
        s = dict(tag=tag, n=doc.n, l=[[q["page"], int(q["a"]), int(q["b"]), round(seconds(q["say"]), 2), q["at"], int(bool(q.get("plain")))] + ([list(map(int, q["on"]))] if q.get("on") else []) for q in items], keys={voice: keys} if keys else {})
        self.p.main(lambda: (self.p.put_script(pid, s), self.p.changed.emit(pid)))
        return list(zip(said, keys, (q[3] for q in s["l"])))

    def _paper(self, pid, path, tag, voice):
        from . import speech
        want = (pid, path, tag, voice)
        go = lambda: not self.end and self.want == want
        self.now = pid
        self.p.main(self.state.emit)
        l = self._script(pid, path, tag, voice, go)
        if not l:
            raise ValueError("no text was found")
        store = self.p.store
        all_, done, told = sum(q[2] for q in l), 0.0, 0.0
        for (say, pc), k, sec in l:
            if k not in store.names(pid):
                while go():                                      # reading aloud comes first
                    r = getattr(self.p.win, "reader", None)
                    if r is None or not r.on or r.paused or not r.hungry():
                        break
                    time.sleep(.3)
                if not go():
                    raise InterruptedError
                t = time.monotonic()
                a = speech._voice.make(say, voice, pc)
                t = time.monotonic() - t
                if len(a) > 100:
                    store.write(pid, k, _encode(a))
                    self.speed = t / (len(a) / 24000) if not self.speed else .9 * self.speed + .1 * t / (len(a) / 24000)
                if not self.star:                                # a short rest after each sentence keeps the computer cool and quick
                    time.sleep(min(2.0, t * .35))
            done += sec
            self.made = done / all_
            if time.monotonic() - told > 2:
                told = time.monotonic()
                self.p.main(lambda: self.p.changed.emit(pid))
            if not go():
                raise InterruptedError
        with self.cv:
            if self.want == want:
                self.want = None

        def end():
            if pid in self.first:
                self.first.remove(pid)
            if self.set["prepare_now"] == pid:
                self.set["prepare_now"] = ""
            if not self.p.whole(pid) and self.p.script(pid).get("tag") == self.p.tag():
                self.bad[pid] = "Some sentences could not be made."
            for q in self.p.store.tidy():
                self.p.changed.emit(q)
            self.p.changed.emit(pid)
            self.p.win.sync.audio_ready(pid)
            self.look()
        self.p.main(end)

    def close(self):
        self.end = True
        self.t.stop()
        with self.cv:
            self.want, self.todo = None, []
            self.cv.notify_all()
        if self.thread is not None:
            self.thread.join(3)


def pace(it):
    """Headings and equations that are read slowly take a little more time."""
    return .94 if it["kind"] == "head" else .85 if it["kind"] == "slow" else 1.0


def _encode(a):
    from .store import encode
    return encode(a)


def _room(root, mb):
    import shutil
    try:
        return shutil.disk_usage(os.path.dirname(root)).free / 1e6 > mb + 1500
    except OSError:
        return True
