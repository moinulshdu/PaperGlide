"""Looks through a folder of papers for the terms that PaperGlide is not sure how to say."""
from __future__ import annotations

import os
import re

from . import library, science
from . import words as W
from .analysis import index_page

GROUPS = ("word", "formula", "short", "name")
_ROMAN = re.compile(r"[IVXLC]+")
_EPONYM = re.compile(r"\s*(?:[-\u2013][A-Z][a-z]+\s*)?(?:isotherm|equation|model|theory|method|effect|constant|plot|analysis|law|function|radius|energy|shift|scattering|distribution|diagram|cell|refinement|transition|"
                     r"exciton|coefficient|parameter|approximation|splitting|broadening|spectroscop|transfer|recombination|process|ripening|mechanism|zone|lattice|factor|temperature|line|peak|image|filter|membrane|tube|apparatus|number|limit|state|gap|base|acid|test|slope|ligand|bath|layer|growth)")
_FORMULA = re.compile(r"(?:(?:[A-Z][a-z]?|\([A-Za-z]{1,12}\))(?:\ue002[\dxyn.\u2212-]{1,5}\ue003|\d{1,2})?){2,8}")
_ANY = set(W.ELEMENTS) | {"X", "M", "R", "L", "E", "A", "Me", "Et", "Ph", "Ac", "Bu", "Pr", "Cy", "Ln"}


def pdfs_in(folder, most=2000):
    out = []
    for d, sub, fs in os.walk(folder):
        sub[:] = sorted(q for q in sub if not q.startswith("."))
        out += [os.path.join(d, f) for f in sorted(fs) if f.lower().endswith(".pdf") and not f.startswith("._")]
        if len(out) >= most:
            break
    return out[:most]


class Found:
    """Terms of many papers. add() one paper after the other, then rows()."""

    def __init__(self, speller, words=None):
        self.sp, self.words = speller, words or library.Words()
        self.t = {}
        self.papers = 0
        self.lower = set()                       # words that were seen without a capital

    def _put(self, group, key, shown, sent, a, b, like=""):
        d = self.t.setdefault((group, key), dict(group=group, forms={}, papers=set(), uses=0, where="", likes={}))
        d["forms"][shown] = d["forms"].get(shown, 0) + 1
        d["papers"].add(self.papers)
        d["uses"] += 1
        if like:
            d["likes"][like] = d["likes"].get(like, 0) + 1
        if not d["where"] or len(d["where"]) < 45:
            d["where"] = _near(sent, a, b)

    def _covered(self, s, a):
        return self.words.own.at(s, a) is not None or self.words.said.at(s, a) is not None

    def add(self, blocks, plain):
        self.papers += 1
        ab = science.find_abbreviations(plain)
        for s in blocks:
            taken = []
            free = lambda a, b: not any(x < b and a < y for x, y in taken)
            for m in re.finditer(r"(?:https?://|www\.|doi:|DOI)\S+|\S+@\S+", s):
                taken.append(m.span())
            for m in _FORMULA.finditer(s):
                a, b = m.span()
                raw = m.group(0)
                t = science.library.LEVELS.sub("", raw)
                if a and (s[a - 1].isalnum() or s[a - 1] in "\ue001\ue003-") or s[b:b + 1].isalpha() or not free(a, b) or len(t) < 3:
                    continue
                parts = re.findall(r"\(?([A-Z][a-z]?)(?![a-z])", t)
                inside = re.findall(r"\(([A-Za-z]{3,12})\)", t)
                if not all(p in _ANY for p in parts) or len(parts) + len(inside) < 2 or t in ab or t in science.KNOWN or not (re.search(r"\d|\ue002", raw) or sum(len(p) > 1 for p in parts) and len(parts) > 1):
                    continue
                if not re.search(r"\d", t) and (self.sp.known(t) or t.isupper() or t[-1] == "s" and t[:-1].isupper()):
                    continue
                taken.append((a, b))
                if self._covered(s, a) or W.compound(t) or re.fullmatch(r"[A-Z][a-z]?\([a-z]{3,16}(?:ate|ide|ine|thiol)\)\d?", t):
                    continue
                self._put("formula", t, t, s, a, b, _formula(t))
            for m in re.finditer(r"(?<![\w.&/-])([A-Z][A-Z0-9]*[A-Z][A-Z0-9]*)(s?)(?![\w&])", s):
                a, b = m.span()
                w = m.group(1)
                if not free(a, b) or len(w) > 7 or _ROMAN.fullmatch(w) or re.search(r"\d{2}", w) or self._covered(s, a) or w in science.KNOWN:
                    continue
                taken.append((a, b))
                if w in ab:                                      # this paper explains it; useful where another one does not
                    self.t.setdefault(("short", w), dict(group="short", forms={}, papers=set(), uses=0, where="", likes={}))["likes"][ab[w]] = 1
                    continue
                if s[a - 2:a].strip()[-1:] == "." and len(w) < 3 or len(s) < 60 and s.isupper() or w.lower() in ("the", "and", "of", "for", "in") or len(w) > 4 and self.sp.known(w):
                    continue
                self._put("short", w, w, s, a, b)
            for m in re.finditer(r"(?<![\w\u2019'.@/\ue000\ue002])[A-Za-z\u00c0-\u017f][a-z\u00c0-\u017f]{3,}(?![\w@/]|\.\w)", s):
                a, b = m.span()
                w = m.group(0)
                if not free(a, b):
                    continue
                low = w.lower()
                if w[0].islower():
                    self.lower.add(low)
                if len(w) > 30 or self.sp.sure(w) or self._covered(s, a):
                    continue
                base = science._singular(low)
                key = base if base != low and (("word", base) in self.t or w[0].islower() and not low.endswith(("ous", "ss"))) else low
                name = w[0].isupper() and re.search(r"[a-z,;)\]]\s+$|^\s*$|[-\u2013]$", s[max(0, a - 6):a]) is not None or w[0].isupper()
                if name and not _EPONYM.match(s[b:b + 40]):
                    self._put("name", low, w, s, a, b)
                else:
                    self._put("word", key, w if key == low else w[:len(key)], s, a, b)

    def rows(self):
        """[dict(group, term, like, sounds, papers, uses, where)], the most used first."""
        out = {}
        for (g, k), d in self.t.items():
            if not d["papers"]:
                continue
            if g == "name" and (("word", k) in self.t or k in self.lower):
                g = "word"
            if g == "word" and k.endswith("s") and ("word", k[:-1]) in self.t and self.t[("word", k[:-1])] is not d:
                k = k[:-1]
            q = out.get((g, k))
            if q:                                              # the same word with and without a capital
                q["papers"] |= d["papers"]
                q["uses"] += d["uses"]
                for f, n in d["forms"].items():
                    q["forms"][f] = q["forms"].get(f, 0) + n
            else:
                out[g, k] = dict(d, group=g, papers=set(d["papers"]), forms=dict(d["forms"]))
        rows = []
        for (g, k), d in out.items():
            f = max(d["forms"], key=lambda q: (d["forms"][q], q))
            if g == "word":
                f = next((q for q in d["forms"] if q.islower()), f)
                f = f if len(f) == len(k) else k
            like = max(d["likes"], key=d["likes"].get) if d["likes"] else ""
            snd = self.sp.sounds(f) if g in ("word", "name") else ""
            if not like:
                like = library.respell(snd) if snd else " ".join(f) if g == "short" else ""
            rows.append(dict(group=g, term=f, like=like, sounds=snd, papers=len(d["papers"]), uses=d["uses"], where=d["where"]))
        rows.sort(key=lambda q: (-q["papers"], -q["uses"], q["term"].lower()))
        return rows


def _formula(t):
    """A first proposal for a formula that has no simple name."""
    out = []
    for m in re.finditer(r"\(([A-Za-z]{3,12})\)|([A-Z][a-z]?|\()|(\d+(?:\.\d+)?)|([xyn])|([+\u2212-])|\)", t):
        a, el, num, var, sign = m.groups()
        if a:
            out.append(a)
        elif num:
            out.append(W.number(num))
        elif sign:
            out.append("plus" if sign == "+" else "minus")
        elif var:
            out.append(var.upper())
        elif el and el != "(":
            out.append(" ".join(el.upper()) if len(t) < 9 else W.ELEMENTS.get(el, " ".join(el.upper())))
    return " ".join(out)


def _near(s, a, b, width=62):
    s0 = lambda t: re.sub(r"\s+", " ", library.LEVELS.sub("", re.sub("\ue000[\\d,;\u2013\u2212 -]+\ue001", "", t)))
    x, y = max(0, a - width), min(len(s), b + width)
    if x:
        x = s.find(" ", x, a) + 1 or a
    if y < len(s):
        y = s.rfind(" ", b, y) if s.rfind(" ", b, y) > 0 else b
    return ("\u2026" if x else "") + s0(s[x:y]).strip() + ("\u2026" if y < len(s) else "")


def look(eng, paths, speller, words, say, stop):
    """In a background thread: say(done, all, text). -> Found, or None when stopped. The window stays usable, because pages are read one at a time."""
    from . import engine as E

    def ask(fn):
        j = eng.submit(fn, E.P_INDEX)
        while not j.notify.wait(.1):
            if stop():
                j.cancel()
                return None
        if j.error:
            raise j.error
        return j.result
    f = Found(speller, words)
    bad = []
    for k, p in enumerate(paths):
        if stop():
            return None
        say(k, len(paths), os.path.basename(p)[:60])
        d = "collect-%d" % k
        try:
            ask(lambda e, j: e.register(d, p))
            n = ask(lambda e, j: e.info(d))["pages"]
            parts, plain, st = [], [], dict(furniture=set(), refs=False, last=[])
            for i in range(min(n, 400)):
                r = ask(lambda e, j, i=i: _page(e, d, i, n, st, speller.known))
                if stop():
                    return None
                if r:
                    parts += r[0]
                    plain.append(r[1])
            if sum(len(q) for q in plain) < 200:
                bad.append((p, "no text"))                       # a scan without text recognition
                continue
            f.add(parts, "\n".join(plain))
        except Exception as ex:
            bad.append((p, str(ex)))
        finally:
            eng.submit(lambda e, j: e.drop(d), E.P_INDEX)
    f.bad = bad
    return f


def _page(e, d, i, n, st, known):
    try:
        pt = e.text(d, i)
        ix = index_page(e, d, i, n)
    except Exception:
        return None
    st["last"] = (st["last"] + [pt])[-3:]
    st["furniture"] |= science.furniture_of(st["last"])
    bl = science._wanted(science.blocks_of(pt, ix, st["furniture"], known), ix, dict(references=False), st["refs"])
    st["refs"] = science.ends_in_references(ix, st["refs"])
    return [b.text for b in bl if b.kind != "eq"], pt.text
