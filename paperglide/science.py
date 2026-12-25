"""Turns a page of a paper into sentences that a voice can read the way a scientist would.

- citation numbers (raised, [14] or by author and year) are left out
- abbreviations are said in full, with the meaning that the paper itself gives them
- units, formulas, symbols, powers and figure references become words
- equations are read from their layout, headings and paragraphs get their pauses
"""
from __future__ import annotations

import re

import numpy as np

from . import mathspeak
from . import words as W
from .analysis import CAPTION, EQNUM, index_page, rows_of  # noqa: F401
from .textlayout import _AXIS, LIGATURES, body_size, lines_of, stacks_of

SUP0, SUP1, SUB0, SUB1 = "\ue000", "\ue001", "\ue002", "\ue003"
_SUPCHARS = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼", "0123456789+−="))
_SUBCHARS = dict(zip("₀₁₂₃₄₅₆₇₈₉₊₋", "0123456789+−"))
OPTIONS = dict(citations=True, abbreviations=True, equations="words", captions=True, references=False, formulas=True)
PAUSE = dict(sentence=.32, paragraph=.6, head=.55, equation=.45, caption=.6)

# abbreviations with one meaning everywhere; the paper's own definitions come first
KNOWN = {"XRD": "X-ray diffraction", "PXRD": "powder X-ray diffraction", "SAXS": "small-angle X-ray scattering", "WAXS": "wide-angle X-ray scattering", "XPS": "X-ray photoelectron spectroscopy",
         "TEM": "transmission electron microscopy", "SEM": "scanning electron microscopy", "STEM": "scanning transmission electron microscopy", "HRTEM": "high-resolution transmission electron microscopy",
         "TGA": "thermogravimetric analysis", "ITC": "isothermal titration calorimetry", "QD": "quantum dot", "FWHM": "full width at half maximum", "PLQY": "photoluminescence quantum yield", "FTIR": "Fourier-transform infrared",
         "DFT": "density functional theory", "LED": "L E D", "LEDs": "L E Ds", "UV": "U V", "IR": "infrared", "RT": "room temperature", "NMR": "N M R", "RMSD": "root-mean-square deviation", "RMS": "root mean square",
         "AFM": "atomic force microscopy", "STM": "scanning tunneling microscopy", "EXAFS": "extended X-ray absorption fine structure", "HPLC": "high-performance liquid chromatography"}
_PLAIN = [(r"e\.\s?g\.,?", "for example,"), (r"i\.\s?e\.,?", "that is,"), (r"et al\.?(?!\w)", "and coworkers"), (r"etc\.", "and so on"), (r"cf\.", "compare"), (r"vs\.?(?=\s)", "versus"), (r"ca\.(?=\s)", "about"),
          (r"approx\.", "approximately"), (r"resp\.", "respectively"), (r"a\.\s?u\.", "arbitrary units"), (r"w\.\s?r\.\s?t\.", "with respect to"), (r"i\.\s?d\.", "inner diameter"), (r"o\.\s?d\.", "outer diameter"),
          (r"Dr\.", "Doctor"), (r"Prof\.", "Professor"), (r"No\.(?=\s*\d)", "number"), (r"a\.\s?m\.", "A M"), (r"p\.\s?m\.", "P M")]
_REFS = [(r"(Supplementary\s+|Extended Data\s+)?(Figures?|Figs?\.?|FIGS?\.?)", "Figure"), (r"(Equations?|Eqs?\.?|Eqns?\.?)", "Equation"), (r"(Tables?|TABLES?)", "Table"), (r"(Schemes?)", "Scheme"),
         (r"(Sections?|Secs?\.?|§)", "Section"), (r"(References?|[Rr]efs?\.?)", "reference"), (r"(Charts?)", "Chart"), (r"(Chapters?|Chaps?\.?)", "Chapter"), (r"(Appendix|App\.)", "Appendix")]
_YEAR = r"(?:19|20)\d\d[a-z]?"
_NAME = r"(?:(?:de|van|von|der|den|la|le|di|el|al)\s+)?[A-Z][\w'\u2019\u00c0-\u017f-]+"
AUTHOR_YEAR = re.compile(r"\s?[(\[](?:(?:see|see also|e\.\s?g\.,?|cf\.|for example,?|reviewed in|and references therein)\s+)*"
                         + _NAME + r"(?:,?\s+(?:et al\.?|(?:and|&)\s+" + _NAME + r")|(?:,\s+" + _NAME + r")*(?:,?\s+(?:and|&)\s+" + _NAME + r")?)?,?\s+" + _YEAR + r"(?:[,;:\s]+[^()\[\]]{0,260}?)?[)\]]")
BRACKETS = re.compile(r"\s?\[\s*\d{1,3}[a-z]?(?:\s*[,;\u2013\u2212-]\s*\d{1,3}[a-z]?)*\s*\](?:\s*[,\u2013\u2212-]\s*\[\s*\d{1,3}\s*\])*")
PARENS = re.compile(r"\s\(\d{1,3}(?:\s*[,\u2013\u2212-]\s*\d{1,3})*\)(?=\s*[.,;:])")
REFS_HEAD = re.compile(r"^(?:section\s+)?(?:[\d.]+\s*)?(references|bibliography|literature cited|notes and references|references and notes)\W*$", re.I)
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+"
_UNIT = "|".join(sorted(map(re.escape, W.UNITS), key=len, reverse=True))
_U1 = r"(?:%s)(?:%s[\u2212\u2013-]?\d+%s)?" % (_UNIT, SUP0, SUP1)
UNIT_RUN = re.compile(r"(%s)(?:\s*([/\u00b7\u22c5 \u2009])\s*(%s))?(?:\s*([/\u00b7\u22c5 \u2009])\s*(%s))?(?![A-Za-z\u0370-\u03ff])" % (_U1, _U1, _U1))
QUANTITY = re.compile(r"(?P<pre>[~\u223c\u2248\u2212\u2013+\u00b1-]\s?)?(?P<n>%s)" % _NUM)
FORMULA = re.compile(r"(?:[A-Z][a-z]?(?:%s\d+%s|\d+)?){2,6}(?![a-z])" % (SUB0, SUB1))


# ------------------------------------------------------------------ abbreviations
def find_abbreviations(text):
    """{"NC": "nanocrystal"} from places such as "nanocrystals (NCs)" (Schwartz and Hearst's method)."""
    out = {}
    text = re.sub(r"[\ue000-\ue003]", "", text)
    text = re.sub(r"(\w)[\x02\ufffe]\s*([a-z])", r"\1\2", text)
    text = re.sub(r"(\w)[-\u00ad\u2010\x02\ufffe]\s*[\r\n]+\s*([a-z])", r"\1\2", text)
    text = re.sub(r"\s+", " ", text)
    for m in re.finditer(r"\(([^()]{1,60})\)", text):
        inside = re.split(r"[;,]\s", m.group(1))[0].strip().strip("\"\u201c\u201d'")
        before = text[max(0, m.start() - 160):m.start()].rstrip(" \"\u201c\u201d")
        if re.fullmatch(r"[A-Za-z\u0370-\u03ff][\w\u0370-\u03ff.&/+-]{0,11}s?", inside) and re.search(r"[A-Z]", inside) and " " not in inside:
            short, long_ = inside, _long_form(inside, before)
        else:
            q = re.search(r"\b([A-Z][A-Za-z0-9&-]{1,9})$", before)          # "PL (photoluminescence)"
            short = q.group(1) if q else ""
            long_ = _long_form(short, inside, whole=True) if q and sum(c.isupper() for c in short) >= 2 else None
        if not long_:
            continue
        plural = short.endswith("s") and len(short) > 2 and short[:-1].isupper() or re.fullmatch(r"[A-Z]{2,}s", short)
        if plural:
            short, long_ = short[:-1], _singular(long_)
        if short not in out and W.compound(short) is None:
            out[short] = long_
    return out


def _singular(t):
    if t.endswith(("ss", "is", "us")):
        return t
    if t.endswith("ies"):
        return t[:-3] + "y"
    return t[:-2] if re.search(r"(sses|shes|ches|xes)$", t) else t[:-1] if t.endswith("s") else t


def _plural(t):
    if t.endswith("s") and not t.endswith("ss"):
        return t
    if re.search(r"[^aeiou]y$", t):
        return t[:-1] + "ies"
    return t + ("es" if re.search(r"(s|x|sh|ch)$", t) else "s")


def _long_form(short, before, whole=False):
    core = short[:-1] if len(short) > 2 and short.endswith("s") and short[:-1].isupper() else short
    letters = [c.lower() for c in core if c.isalnum()]
    if len(letters) < 2 or not any(c.isalpha() for c in letters):
        return None
    words = before.split(" ")
    text = " ".join(words[-min(len(core) + 5, 2 * len(core) + 1):]) if not whole else before
    k, i = len(letters) - 1, len(text) - 1
    while k >= 0:
        c = letters[k]
        while i >= 0 and (text[i].lower() != c or k == 0 and i > 0 and text[i - 1].isalnum()):
            i -= 1
        if i < 0:
            return None
        i -= 1
        k -= 1
    long_ = text[i + 1:].strip(" ,;:")
    if len(long_) <= len(core) + 1 or len(long_.split()) > len(core) + 4 or re.search(r"[.;:=()]\s", long_) or core.lower() in long_.lower().split() or not re.search(r"[a-z]{3}", long_):
        return None
    head = [w[0].lower() for w in re.split(r"[\s-]+", long_) if w]
    if sum(1 for c in letters if c in head) < min(2, len(letters)) and len(long_.split()) > 1:
        return None
    return long_ if long_.isupper() or re.match(r"[A-Z][a-z]+(?:-|\s[a-z])", long_) and long_.split()[0] in ("Fourier-transform", "Raman", "Bohr", "Fourier") else long_[0].lower() + long_[1:] if not re.match(r"[A-Z](?:-|[A-Z]|\b)", long_) else long_


# ------------------------------------------------------------------ the page as marked text
class _Block:
    def __init__(self, kind):
        self.kind, self.s, self.m, self.idx, self.num = kind, [], [], [], None

    def put(self, c, k):
        c = {"\u0131": "i", "\u00a8": "", "\u00b4": "", "\u0060": "", "\u02c6": "", "\u00b8": "", "\u02dc": "", "\x02": "-", "\ufffe": "-", "\u00ad": "-"}.get(c, c)
        for q in c:
            self.s.append(q)
            self.m.append(k)

    @property
    def text(self):
        return "".join(self.s)


def _levels(pt, a, b, ms):
    """0 normal, 1 raised, -1 lowered for the characters of a line."""
    ch, bx, sz = pt.chars, pt.box, pt.size
    idx = [k for k in range(a, b) if bx[k, 2] > bx[k, 0] and not ch[k].isspace()]
    full = [k for k in idx if sz[k] > .86 * ms]
    flat = [k for k in full if ch[k] in "abcdehiklmnorstuvwxzABCDEFGHIKLMNOPRSTUVWXYZ0123456789"]
    lev = {}
    if not flat:
        return {k: 0 for k in idx}
    base = float(np.median([bx[k, 3] for k in flat]))
    caps = [bx[k, 3] - bx[k, 1] for k in full if ch[k].isupper() or ch[k].isdigit()]
    cap = float(np.max(caps)) if caps else .7 * ms
    for k in idx:
        c, h = ch[k], bx[k, 3] - bx[k, 1]
        small = sz[k] <= .86 * ms or c.isdigit() and h < .8 * cap
        up = base - bx[k, 3]
        if small and (up > .16 * ms or c in ",.-\u2013\u2212+*" and (base - (bx[k, 1] + bx[k, 3]) / 2) > .38 * ms):
            lev[k] = 1
        elif small and (bx[k, 3] - base > .04 * ms and sz[k] <= .86 * ms or bx[k, 3] - base > .1 * ms):
            lev[k] = -1
        else:
            lev[k] = 0
    return lev


def blocks_of(pt, ix=None, furniture=(), known=None):
    """[_Block]: headings, paragraphs, captions and equations of a page in reading order."""
    out = []
    lines = lines_of(pt)
    if not lines:
        return out
    body = body_size(pt)
    caps = ix.caps if ix else []
    heads = ix.heads if ix else []
    eqs = ix.eqs if ix else []
    ch = pt.chars
    inside = lambda r, ln, pad=1: r[0] - pad <= (ln.x0 + ln.x1) / 2 <= r[2] + pad and r[1] - pad <= (ln.y0 + ln.y1) / 2 <= r[3] + pad
    # lines that belong to displayed equations
    group = {}
    for g, (idx, _, _) in enumerate(stacks_of(pt)):
        ls = [q for q in lines if q.a <= idx[-1] and q.b > idx[0] and any(q.a <= k < q.b for k in idx)]
        words = sum(len(re.findall(r"[A-Za-z]{4,}", "".join(ch[q.a:q.b]))) for q in ls if q.size > .86 * body)
        if words <= 2:
            for q in ls:
                group[q.a] = ("g", g)
    for n, _, r in eqs:
        for q in lines:
            if inside(r, q, 3) and len(re.findall(r"[A-Za-z]{4,}", "".join(ch[q.a:q.b]))) <= 2:
                group[q.a] = ("e", n)
    caption_end = None
    cur, prev = None, None                       # block, last full-size line
    for ln in lines:
        t = "".join(LIGATURES.get(c, c) for c in ch[ln.a:ln.b]).strip()
        if not t:
            continue
        n_words = len(re.findall(r"[A-Za-z]{2,}", t))
        if ln.y1 < pt.h * .035 or ln.y0 > pt.h * .965 or (ln.y0 < pt.h * .085 or ln.y1 > pt.h * .925) and (
                re.sub(r"\d+", "#", t) in furniture or re.fullmatch(r"[\divxlc\s/|\u2013-]+", t)):
            continue
        if ln.a not in group and n_words <= 1 and any(c in _AXIS for c in t) and len(t) < 90 and re.search(r"[=\u2248\u221d\u2264\u2265\u2192]", t) and \
                (prev is None or ln.y0 > prev.y1 - .3 * body or ln.y1 < prev.y0) and not (cur and cur.kind != "eq" and prev and ln.x0 - prev.x1 < 8 and abs(ln.y1 - prev.y1) < 4):
            group[ln.a] = ("l", round(ln.y1))
        cap = CAPTION.match(t)
        if ln.a in group and not cap:
            idx = [k for k in range(ln.a, ln.b) if pt.box[k, 2] > pt.box[k, 0]]
            if cur is not None and cur.kind == "eq" and (cur.num == group[ln.a] or cur.idx and ln.y0 < max(pt.box[k, 3] for k in cur.idx[-40:]) + .5 * body and ln.a - cur.idx[-1] < 8):
                cur.idx += idx
            else:
                if cur is not None and cur.kind == "text" and prev is not None and EQNUM.fullmatch(t):
                    continue
                cur = _Block("eq")
                cur.num, cur.idx = group[ln.a], idx
                out.append(cur)
            continue
        if not cap and any(inside(c[3], ln) for c in caps) and not (cur is not None and cur.kind == "caption" and ln.a - cur.m[-1] < 4 and abs(ln.size - caption_size) < .8):
            continue                               # words in figures and tables
        head = next((h for h in heads if abs(h[3] + 6 - ln.y0) < 3 and (t.startswith(h[1][:8]) or h[1].startswith(t[:8]) or t[:12] in h[1])), None)
        small = ln.size < .86 * (cur_size if cur is not None and cur.kind != "eq" else body)
        near = prev is not None and cur is not None and cur.kind != "eq" and ln.x0 - prev_x1 < .5 * body and ln.x0 > prev_x1 - 1.5 * body and ln.y0 < prev.y1 + .5 * body and ln.y1 > prev.y0 - .5 * body
        if small and near and len(t) < 16:         # an index or a power stored as its own line
            up = (ln.y0 + ln.y1) / 2 < (prev.y0 + prev.y1) / 2
            cur.put(SUP0 if up else SUB0, ln.a)
            for k in range(ln.a, ln.b):
                cur.put(LIGATURES.get(ch[k], ch[k]), k)
            cur.put(SUP1 if up else SUB1, ln.b - 1)
            prev_x1 = ln.x1
            continue
        kind = "caption" if cap else "head" if head and ln.size >= .95 * body else "text"
        if kind == "text":
            if cur is not None and cur.kind == "caption" and abs(ln.size - caption_size) < .8 and 0 <= ln.y0 - prev.y1 + .6 * body < 1.1 * body and ln.x0 < prev.x1:
                kind = "caption"
            elif ln.size < .82 * body or n_words == 0 and not (cur is not None and cur.kind == "text" and (near or near_line(prev, ln, body))):
                continue
        same_row = prev is not None and abs(ln.y1 - prev.y1) < .45 * body and ln.x0 >= prev_x1 - 2 and ln.x0 - prev_x1 < 4 * body
        new = cur is None or cur.kind != kind or not same_row and (
            kind == "head" and (ln.y0 - prev.y1 > .8 * body or ln.y0 < prev.y0) or
            abs(ln.size - cur_size) > 1.2 or cap is not None or
            kind == "text" and (0 < ln.y0 - prev.y1 and ln.y0 - prev.y1 > .95 * body or
                                ln.y0 > prev.y0 and ln.x0 - left > .8 * body and re.search(r"[.!?:\ue001\d\])]\s*$", cur.text) and ln.x0 - left < 4 * body))
        if new:
            cur = _Block(kind)
            out.append(cur)
            cur_size = ln.size
            left = ln.x0
            if cap:
                caption_size = ln.size
        elif not same_row:
            if kind == "text" and (ln.y0 < prev.y0 or ln.x0 < left):
                left = ln.x0
            txt = cur.text
            nxt = t[:1]
            if re.search(r"[A-Za-z]{2}[-\u00ad\u2010]$", txt) and nxt.islower():
                a_, b_ = re.search(r"([A-Za-z]+)[-\u00ad\u2010]$", txt).group(1), re.match(r"[a-z]+", t).group(0)
                whole = known is None or known(a_ + b_) or not (len(a_) > 3 and len(b_) > 3 and known(a_) and known(b_))
                if a_.lower() not in _PREFIX_KEEP and whole:
                    cur.s.pop()
                    cur.m.pop()
            elif not re.search(r"[-\u2013\u2014/]$", txt):
                cur.put(" ", ln.a)
        elif ln.x0 - prev_x1 > .16 * body:
            cur.put(" ", ln.a)
        lev = _levels(pt, ln.a, ln.b, ln.size)
        last = 0
        for k in range(ln.a, ln.b):
            c = ch[k]
            lv = lev.get(k, last if c.isspace() else 0)
            if c in _SUPCHARS:
                lv, c = 1, _SUPCHARS[c]
            elif c in _SUBCHARS:
                lv, c = -1, _SUBCHARS[c]
            if c.isspace():
                nk = next((j for j in range(k + 1, ln.b) if j in lev), None)
                lv = last if nk is not None and lev[nk] == last else 0
            if lv != last:
                if last:
                    cur.put(SUP1 if last > 0 else SUB1, k)
                if lv:
                    cur.put(SUP0 if lv > 0 else SUB0, k)
                last = lv
            cur.put(" " if c.isspace() else LIGATURES.get(c, c), k)
        if last:
            cur.put(SUP1 if last > 0 else SUB1, ln.b - 1)
        prev, prev_x1 = ln, ln.x1
    return [b for b in out if b.kind == "eq" or len(re.findall(r"[A-Za-z]{2,}", b.text)) >= (2 if b.kind == "text" else 1)]


_PREFIX_KEEP = {"well", "self", "non", "high", "low", "long", "short", "two", "three", "one", "size", "time", "room", "ligand", "charge", "band", "single", "wide", "small", "half", "full", "light", "ray"}


def near_line(p, q, body):
    return p is not None and 0 <= q.y0 - p.y1 + .6 * body < 1.3 * body and q.x0 < p.x1


# ------------------------------------------------------------------ words for the voice
class Reader:
    """Knows the paper: its abbreviations, the running headers and the choices of the listener."""

    def __init__(self, abbreviations=None, own=None, options=None, furniture=(), known_word=None):
        self.paper = dict(abbreviations or {})
        self.own = dict(own or {})                  # {"word as printed": "say it like this"}
        for k in [k for k in self.own if k in self.paper]:
            self.paper[k] = self.own.pop(k)         # so that "NCs" follows a changed "NC"
        self.opt = dict(OPTIONS, **(options or {}))
        self.furniture = set(furniture)
        self.known_word = known_word or (lambda w: False)

    # ---- one stretch of marked text -> [(spoken, first, last position)]
    def say(self, s, maths=False):
        out, p, n = [], 0, len(s)
        opt = self.opt

        def put(t, a, b):
            if t:
                out.append((t, a, b))

        def before():
            return s[:p]
        while p < n:
            c = s[p]
            rest = s[p:]
            prev = s[p - 1] if p else " "
            start = not (prev.isalnum() or prev in SUP1 + SUB1 or prev in "'\u2019" and p > 1 and s[p - 2].isalnum())
            # ---- your own pronunciation
            m = self._own_word(s, p) if start else None
            if m:
                put(m[0], p, m[1])
                p = m[1]
                continue
            # ---- raised signs
            if c == SUP0:
                e = s.find(SUP1, p)
                e = n if e < 0 else e
                t = s[p + 1:e].strip()
                put(self._raised(s[:p], t), p, e)
                p = min(n, e + 1)
                continue
            if c == SUB0:
                e = s.find(SUB1, p)
                e = n if e < 0 else e
                t = s[p + 1:e].strip()
                if t:
                    put(" " + ("" if len(t) > 2 and t.isalpha() and not t.isupper() else "sub ") + self._bits(t) + " ", p, e)
                p = min(n, e + 1)
                continue
            # ---- citations
            if opt["citations"] and (c in "[(" or c == " "):
                m = BRACKETS.match(rest)
                if m and not re.search(r"(?:[Rr]efs?\.?|[Rr]eferences?|[Ee]qs?\.?|[Ee]quations?)\s*$", s[:p]) and not maths:
                    p += m.end()
                    continue
                m = AUTHOR_YEAR.match(rest) or (PARENS.match(rest) if s[p - 1:p].isalnum() and not maths else None)
                if m:
                    p += m.end()
                    continue
            # ---- the place where an abbreviation is explained
            if opt["abbreviations"] and c in " (":
                m = re.match(r"\s?\(\s*([\w\u0370-\u03ff&/+-]{2,12})\s*\)", rest)
                if m:
                    a = m.group(1)
                    b = a[:-1] if a.endswith("s") and a[:-1] in self.paper else a
                    if b in self.paper:
                        tail = re.sub(r"[\ue000-\ue003]", "", s[max(0, p - 200):p]).rstrip().lower()
                        if tail.endswith((self.paper[b].lower(), _plural(self.paper[b]).lower())) or _singular(tail.split(" ")[-1] if tail else "") == _singular(self.paper[b].split(" ")[-1].lower()):
                            p += m.end()
                            continue
            if start:
                got = self._references(rest) or self._plain(rest) or self._quantity(s, p) or self._chemical(rest) or self._abbreviation(rest) or self._letter(rest, maths)
                if got:
                    t, k = got
                    put(t, p, p + k - 1)
                    p += k
                    continue
            elif c.isdigit():
                m = re.match(r"\d+(?:\.\d+)?", rest)
                put(" " + W.number(m.group(0)), p, p + m.end() - 1)
                p += m.end()
                continue
            # ---- signs
            if c in W.GREEK:
                put(" " + W.GREEK[c] + " ", p, p)
            elif c in "-\u2010\u2011":
                nxt = rest[1:2]
                put("-" if prev.isalnum() and nxt.isalnum() else " minus " if nxt.isdigit() and not prev.isalnum() else " ", p, p)
            elif c == "\u2013":
                nxt = rest[1:2]
                put("-" if prev.isalpha() and nxt.isalpha() else ", " if prev == " " or nxt == " " else " to ", p, p)
            elif c == "\u2014":
                put(", ", p, p)
            elif c == "\u2212":
                put(" minus ", p, p)
            elif c == "/":
                put(" " if rest[1:2] == " " or prev == " " else " or " if re.search(r"\band$", s[:p]) else " to " if re.search(r"\d$", s[:p]) else ", ", p, p)
            elif c in "([{":
                put(", ", p, p)
            elif c in ")]}":
                put(", " if re.match(r"\s*[\w\u0370-\u03ff]", rest[1:]) else "", p, p)
            elif c in "\"\u201c\u201d\u2018\u00ab\u00bb*_^\\|":
                put("" if c not in "*^" else "", p, p)
            elif c in W.SYMBOL:
                put(" " + W.SYMBOL[c] + " ", p, p)
            elif c == "@":
                put(" at ", p, p)
            elif c == "#":
                put(" number ", p, p)
            else:
                put(c, p, p)
            p += 1
        return out

    def _own_word(self, s, p):
        for k in sorted(self.own, key=len, reverse=True):
            if k and s.startswith(k, p) and not (k[-1].isalnum() and s[p + len(k):p + len(k) + 1].isalnum()):
                return self.own[k], p + len(k)
        return None

    def _bits(self, t):
        """The words of an index: "0" zero, "bulk" bulk, "ij" I J."""
        if t.isdigit():
            return " ".join(W.number(c) for c in t) if len(t) == 2 else W.number(t)
        if t.isalpha() and len(t) > 2 and t.isascii() and not t.isupper():
            return t
        return " ".join(W.GREEK.get(c) or W.SYMBOL.get(c) or (W.number(c) if c.isdigit() else c.upper() if c.isalpha() else ",") for c in t if not c.isspace() and c not in SUP0 + SUP1 + SUB0 + SUB1)

    def _raised(self, before, t):
        """A citation (nothing is said), a power or a charge."""
        if not t:
            return ""
        w = re.search(r"([A-Za-z\u0370-\u03ff\u00c5\u00b0\u2126]+|\d[\d.,]*|[)\]}\u201d\"'.,;:!?]|%s|.)\s*$" % SUB1, before)
        w = w.group(1) if w else ""
        numbers = re.fullmatch(r"[\d\s,;\u2013\u2212-]+[a-z]?(?:[,\u2013-]\s*\d+[a-z]?)*", t) is not None
        minus = re.match(r"[\u2212\u2013-]\s*(\d+)$", t)
        if re.fullmatch(r"(st|nd|rd|th)", t):
            return t
        if t in ("\u25e6", "\u00b0", "o", "\u25cb") and w[:1].isdigit():
            return " degrees "
        if numbers and not minus:
            single = t.isdigit() and int(t) < 10
            if w == "10" or w[:1].isdigit() and not re.search(r"\b(?:19|20)\d\d$", w) and not re.search(r"[,;\u2013]", t):
                return self._power(t)
            if len(w) == 1 and (w.isalpha() and w not in "aI") and single or w in W.UNITS and single and re.search(r"(?:\d|per|/|\b(?:%s))\s*%s$" % (_UNIT, re.escape(w)), before):
                return self._power(t)
            if w in (")", "]", "}") and t in ("2", "3") and re.search(r"[=+\u2212\u221a/]\s*[^()]*\([^()]*\)$|\([^()]*[+\u2212/][^()]*\)$", before):
                return self._power(t)
            if w == SUB1 and single:
                return self._power(t)
            return "" if self.opt["citations"] else ", " + ", ".join(W.number(x) if x.isdigit() else x for x in re.findall(r"\d+", t)) + ", "
        if minus and (w in W.UNITS or len(w) == 1 or w[:1].isdigit() or w == SUB1):
            return " to the minus " + W.number(minus.group(1)) + " "
        m = re.fullmatch(r"(\d*)([+\u2212\u2013-])", t)
        if m:                                          # Cd2+
            return " " + (W.number(m.group(1)) + " " if m.group(1) else "") + ("plus" if m.group(2) == "+" else "minus") + " "
        if t in ("*", "\u2217", "\u2020", "\u2021", "\u00a7", "\u22a5", "\u2225", "#") or re.fullmatch(r"[a-z](,[a-z\u2217*\u2020])*", t) and len(w) > 1:
            return "" if len(w) > 1 else " star "
        if t in ("\u2032", "'"):
            return " prime "
        if t in ("\u00ae", "\u2122", "TM"):
            return ""
        return " to the " + self._bits(t) + " "

    @staticmethod
    def _power(t):
        t = t.strip()
        return {"2": " squared ", "3": " cubed "}.get(t) or " to the %s " % (W.ordinal(int(t)) if t.isdigit() and int(t) < 100 else t)

    def _references(self, r):
        for pat, name in _REFS:
            m = re.match(pat + r"\s*(?P<open>[(\[]?)\s*(?P<n>[A-Z]?\d{1,3}(?:\.\d{1,3})*[a-z]?|[IVX]+\b)(?P<z>[)\]]?)(?:\s*(?P<sub>\([a-z]\)))?", r)
            if m:
                k = m.end()
                nums = [m.group("n")]
                joins = []
                while True:
                    q = re.match(r"\s*(,\s*and|and|,|\u2013|-|&|to)\s*[(\[]?\s*((?:[A-Z]?\d{1,3}(?:\.\d{1,3})*)?[a-z]?)[)\]]?(?![\w%])", r[k:])
                    if not q or not q.group(2) or re.match(r"\s*(?:%s)\b" % _UNIT, r[k + q.end():]):
                        break
                    joins.append({",": ", ", "\u2013": " to ", "-": " to ", "&": " and ", "to": " to "}.get(q.group(1), " and "))
                    nums.append(q.group(2))
                    k += q.end()
                    if len(nums) > 6:
                        break

                def one(x):
                    return " ".join(W.number(p) if re.fullmatch(r"\d+(\.\d+)?", p) else p.upper() for p in re.findall(r"\d+(?:\.\d+)?|[A-Za-z]", x)) if not re.fullmatch(r"[IVX]+", x) else W.number(str(_roman(x)))
                t = one(nums[0]) + (" " + m.group("sub")[1].upper() if m.group("sub") else "")
                for j, x in zip(joins, nums[1:]):
                    t += j + one(x)
                many = any(re.search(r"\d", x) for x in nums[1:])
                sup = "Supplementary " if m.group(0).startswith("Supp") else ""
                return sup + name + ("s" if many and name != "Appendix" else "") + " " + t, k
        return None

    @staticmethod
    def _plain(r):
        for pat, t in _PLAIN:
            m = re.match(pat, r)
            if m:
                return t, m.end()
        m = re.match(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", r)
        if m:
            return "an e-mail address", m.end()
        m = re.match(r"(?:https?://|www\.|doi:\s*|DOI:?\s*10\.|10\.\d{4,}/)\S+", r)
        if m:
            return "link", m.end()
        return None

    def _quantity(self, s, p):
        r = s[p:]
        m = QUANTITY.match(r)
        if not m:
            m = UNIT_RUN.match(r)                      # "in nm" or "cm-1" without a number
            if m and (m.group(1)[:3] not in W.ONLY_AFTER_NUMBER and re.match(r"[a-z\u00b5\u03bc][A-Za-z]|\u00c5|\u00b0C|MHz|GHz|THz", m.group(0)) and m.group(1) not in W.ONLY_AFTER_NUMBER | {"min", "bar", "cal"} or SUP0 in m.group(0) and re.match(r"(?:%s)%s" % (_UNIT, SUP0), r) or m.group(2) == "/" and len(m.group(0)) > 3
                      or re.fullmatch(r"(?:nm|cm|mm|\u00b5m|eV|K|\u00b0C|Hz|V|mV|mA)", m.group(0)) and re.search(r"(?:\(|\bin|/|per)\s*$", s[:p])):
                return self._units(m, True), m.end()
            return None
        pre = (m.group("pre") or "").strip()
        num = m.group("n")
        k = m.end()
        lead = {"~": "about ", "\u223c": "about ", "\u2248": "about ", "\u2212": "minus ", "\u2013": "minus ", "-": "minus ", "+": "plus ", "\u00b1": "plus or minus "}.get(pre, "")
        year = re.fullmatch(r"(?:1[6-9]|20)\d\d", num) and not re.match(r"\s*(?:%s)(?![A-Za-z])" % _UNIT, r[k:]) and re.search(r"(?:\b(?:[Ii]n|[Ss]ince|[Uu]ntil|[Bb]y|from|of|to|and|year|early|late|[A-Z][a-z]+)\s+|\()$", s[:p]) is not None
        if re.match(r"(?:st|nd|rd|th)\b", r[k:]) and num.isdigit():
            return lead + W.ordinal(int(num)), k + 2
        q = re.match(r"s\b", r[k:])
        if q and year is not None and re.fullmatch(r"\d\d\d0", num):       # 1980s
            return re.sub(r"y$", "ies", W.number(num, True)) + ("" if W.number(num, True).endswith("y") else "s"), k + 1
        t = lead + W.number(num, bool(year))
        one = num in ("1", "0.1") and False or num == "1"
        # "2 x 10^5", "+- 0.2", "5-10", "3 x 4"
        while True:
            q = re.match(r"\s*[\u00d7x*\u00b7\u22c5]\s*10\s*%s([\u2212\u2013-]?\d+)%s" % (SUP0, SUP1), r[k:])
            if q:
                e = q.group(1).replace("\u2212", "-").replace("\u2013", "-")
                t += " times ten to the " + ("minus " + W.number(e[1:]) if e.startswith("-") else W.ordinal(int(e)))
                k += q.end()
                one = False
                continue
            q = re.match(r"%s([\u2212\u2013-]?\d+)%s" % (SUP0, SUP1), r[k:]) if num == "10" else None
            if q and " to the " not in t:
                e = q.group(1).replace("\u2212", "-").replace("\u2013", "-")
                t += " to the " + ("minus " + W.number(e[1:]) if e.startswith("-") else W.ordinal(int(e)))
                k += q.end()
                continue
            q = re.match(r"\s*(\u00b1|\u2013|\u2212|-|\u00d7|:|to|and|or)\s*(%s)(?![\d\w-]*[A-Za-z]{3})" % _NUM, r[k:])
            if q and q.group(1) in "\u00b1\u2013\u2212-\u00d7:" and not (q.group(1) in "-\u2212" and re.match(r"\s", r[k:k + 1])):
                w = {"\u00b1": " plus or minus ", "\u00d7": " by ", ":": " to "}.get(q.group(1), " to ")
                t += w + W.number(q.group(2), bool(year) and len(q.group(2)) == 4)
                k += q.end()
                one = False
                continue
            break
        q = re.match(r"\s?%", r[k:])
        if q:
            return t + " percent", k + q.end()
        q = re.match(r"\s*([\u00b0\u25e6\u02da\u00ba])\s?([CF])\b", r[k:])
        if q:
            return t + (" degree " if one else " degrees ") + {"C": "Celsius", "F": "Fahrenheit"}[q.group(2)], k + q.end()
        q = re.match(r"\s*%s\s*[\u25e6o\u00b0]\s*%s\s?([CF])\b" % (SUP0, SUP1), r[k:])
        if q:
            return t + " degrees " + {"C": "Celsius", "F": "Fahrenheit"}[q.group(1)], k + q.end()
        q = re.match(r"[\s\u2009-]?", r[k:])
        u = UNIT_RUN.match(r[k + q.end():]) if q else None
        if u and not (u.group(1) in ("A", "h", "d", "T", "S", "C", "F", "N", "m", "s") and u.group(0) == u.group(1) and q.end() == 0 and r[k - 1:k].isdigit() and len(num) == 1 and not re.match(r"\W|$", r[k + 1:k + 2])):
            hy = r[k:k + 1] == "-"
            nx = re.match(r"\s+([A-Za-z]+)", r[k + q.end() + u.end():])
            noun = nx and not _AFTER_PLURAL.match(nx.group(1)) and not nx.group(1).endswith("ly")      # "3.2 nm particles", but "3.2 nm in size"
            return t + (" " if not hy else "-") + self._units(u, not one and not hy and not noun), k + q.end() + u.end()
        q = re.match(r"([a-z])(?![\w])", r[k:])
        if q:                                          # 3a
            return t + " " + q.group(1).upper(), k + 1
        return t, k

    @staticmethod
    def _units(m, many):
        parts = []
        g = m.groups()
        for i in (0, 2, 4):
            if g[i] is None:
                break
            q = re.match(r"(%s)(?:%s([\u2212\u2013-]?)(\d+)%s)?$" % (_UNIT, SUP0, SUP1), g[i])
            u, neg, pw = q.group(1), bool(q.group(2)) != (i > 0 and g[i - 1] == "/"), q.group(3)
            parts.append((u, neg and (pw is not None or i > 0), pw))
        out = ""
        for i, (u, neg, pw) in enumerate(parts):
            if pw == "1":
                pw = None
            name = {"2": "square ", "3": "cubic "}.get(pw, "")
            if neg:
                if i == 0:
                    out = ("inverse " if len(parts) == 1 else "per ") + name + W.unit_word(u, many and len(parts) == 1)
                else:
                    out += " per " + name + W.unit_word(u, False)
            else:
                out += (" " if out else "") + name + W.unit_word(u, many and not out.strip() and not any(not q[1] for q in parts[i + 1:]) or many and i > 0 and not any(not q[1] for q in parts[i + 1:]) and not neg)
        return out

    def _chemical(self, r):
        if not self.opt["formulas"]:
            return None
        m = re.match(r"([A-Z][a-z]?)%s(\d*[+\u2212\u2013-])%s" % (SUP0, SUP1), r)
        if m and m.group(1) in W.ELEMENTS:
            el = m.group(1)
            if m.group(2)[-1] != "+" and el in W.IDE:
                return W.IDE[el], m.end()
            return W.ELEMENTS[el] + self._raised("Cd", m.group(2)).rstrip(), m.end()
        m = FORMULA.match(r)
        if not m:
            return None
        raw = m.group(0)
        t = re.sub(r"[\ue000-\ue003]", "", raw)
        if t in self.paper or t in KNOWN or self.known_word(t) and not re.search(r"\d", t):
            return None
        w = W.compound(t)
        if w:
            return w, m.end()
        parts = re.findall(r"([A-Z][a-z]?)(\d*)", t)
        if re.search(r"\d", t) and re.search(SUB0, raw) and all(a in W.ELEMENTS for a, _ in parts):
            return " ".join(" ".join(a.upper()) + (" " + W.number(b) if b else "") for a, b in parts), m.end()
        return None

    def _abbreviation(self, r):
        m = re.match(r"[A-Za-z\u0370-\u03ff][\w\u0370-\u03ff&]*(?:[/-][A-Z][\w]*)*", r)
        if not m:
            return None
        q = re.match(r"UV[-\u2010\u2011\u2013/]\s?[Vv]is(?:ible)?\b", r)
        if q:
            return "U V visible", q.end()
        w = m.group(0)
        for cand in (w, re.split(r"[/-]", w)[0]):
            q = self._expand(cand)
            if q:
                return q, len(cand)
        if re.fullmatch(r"[A-Z]{2,6}s", cand):
            return " ".join(cand[:-1]) + "'s", len(cand)
        return None

    def _expand(self, w):
        if not self.opt["abbreviations"]:
            return None
        for d in (self.paper, KNOWN):
            if w in d:
                return d[w]
            if w.endswith("s") and w[:-1] in d and len(w) > 2:
                return _plural(d[w[:-1]])
        return None

    @staticmethod
    def _letter(r, maths):
        """Single letters are names of quantities: R, E(k)."""
        m = re.match(r"([A-Za-z])(?=\s?[=<>\u2248\u221d\u2264\u2265\u00d7+\u2212/]|[\ue000\ue002])", r)
        if m and not (m.group(1) in "aA" and r[1:2] == " " and not maths):
            return m.group(1).upper(), 1
        m = re.match(r"([A-Za-z])\(([A-Za-z\u0370-\u03ff])\)", r)
        if m:
            return "%s of %s" % (m.group(1).upper(), W.GREEK.get(m.group(2), m.group(2).upper())), m.end()
        if maths:
            m = re.match(r"(sin|cos|tan|exp|ln|log)\b", r)
            if m:
                return mathspeak._FUNC[m.group(1)], m.end()
            m = re.match(r"[A-Za-z](?![a-z]{2})", r)
            if m:
                return " " + m.group(0).upper() + " ", 1
        elif re.match(r"[b-hj-z](?![\w'\u2019.-])", r):
            return r[0].upper(), 1
        return None


_AFTER_PLURAL = re.compile(r"(?:at|and|or|for|in|is|are|was|were|with|to|of|after|under|from|by|on|as|than|per|away|apart|long|wide|thick|tall|deep|high|above|below|before|between|while|when|where|which|that|then|using|because|but|if|"
                           r"over|within|without|during|until|it|the|a|an|this|these|we|has|have|had|can|could|may|will|would|respectively|due|via|versus|vs|upon|since|so|both|corresponding|depending|along|across|into|through)$")


def _roman(x):
    v, out = dict(I=1, V=5, X=10), 0
    for a, b in zip(x, x[1:] + "I"):
        out += -v[a] if v[a] < v[b] and b != x[-1:] + "I" else v[a]
    return max(1, out)


def polish(t):
    t = re.sub(r"[\ue000-\ue003]", "", t)
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\b([Aa])n? (?=([\w-]+))", lambda m: _article(m.group(1), m.group(2), m.group(0)), t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([,;:])(?:\s*[,;:])+", r"\1", t)
    t = re.sub(r"[,;:]\s*([.!?])", r"\1", t)
    t = re.sub(r"([.!?])(?:\s*[.,;:])+", r"\1", t)
    t = re.sub(r"^[\s,;:.)]+", "", t)
    return re.sub(r"\s+", " ", t).strip()


def _article(a, nxt, old):
    """"an NC" became "an nanocrystal"."""
    if len(nxt) == 1 or not nxt[0].isalpha() or old.lower() == "a " and nxt[0].lower() not in "aeiou":
        return old
    if old.strip().lower() not in ("a", "an") or not nxt[0].isascii():
        return old
    vowel = nxt[0].lower() in "aeiou" and not re.match(r"(?i)(uni|eu|one|use|usu|uti)", nxt) or re.match(r"(?i)(hour|honest)", nxt)
    if nxt.isupper():
        vowel = nxt[0] in "AEFHILMNORSX"
    return a + ("n " if vowel else " ")


# ------------------------------------------------------------------ sentences
_END = re.compile(r"[.!?](?=(?:[)\]\u201d\"]?)\s*(?:\ue000[\d\s,;\u2013\u2212-]+[a-z]?\ue001)?(?:\s*\[[\d\s,;\u2013-]+\])?(?:\s+[\"\u201c(\[]?[A-Z0-9\u0391-\u03a9\ue000]|\s*$))")
_NOT_END = re.compile(r"(?:\b(?:Fig|Figs|FIG|FIGS|Eq|Eqs|Eqn|Eqns|Ref|Refs|ref|refs|Sec|Secs|et al|al|i\.\s?e|e\.\s?g|vs|Dr|Prof|No|ca|cf|approx|resp|St|Mr|Ms|Inc|Ltd|Vol|vol|pp|p|Chem|Phys|Rev|Lett|Soc|Am|Nat|Sci|J)|\b[A-Z]|\ba\.\s?u|\bw\.\s?r)$")


def split_sentences(s):
    out, a = [], 0
    for m in _END.finditer(s):
        if _NOT_END.search(s[a:m.start()]) and s[m.start()] == ".":
            continue
        e = m.end()
        q = re.match(r"[)\]\u201d\"]?\s*(?:\ue000[\d\s,;\u2013\u2212-]+[a-z]?\ue001)?(?:\s*\[[\d\s,;\u2013-]+\])?", s[e:])
        e += q.end() if q else 0
        out.append((a, e))
        a = e
    if s[a:].strip():
        out.append((a, len(s)))
    return out


def finished(s):
    """Does this paragraph end with a whole sentence?"""
    t = re.sub(r"(?:\ue000[^\ue001]*\ue001|\[[\d\s,;\u2013-]+\]|[)\]\u201d\"\s])+$", "", s)
    return t[-1:] in ".!?:" and not _NOT_END.search(t[:-1])


# ------------------------------------------------------------------ the page as items for the player
def page_items(reader, pt, ix, following=None, preceding=None, in_references=False):
    """[dict(kind, a, b, say, pause)] for one page.

    following / preceding: (PageText, index) of the neighbouring pages: a sentence that runs
    over the page break is read whole, with the page on which it starts.
    """
    bl = _ordered(blocks_of(pt, ix, reader.furniture, reader.known_word), reader.opt)
    bl = _wanted(bl, ix, reader.opt, in_references)
    cont = None
    first = next((b for b in bl if b.kind == "text"), None)
    if preceding is not None and first is not None and _begins_inside(first.text):
        last = next((b for b in reversed(_ordered(blocks_of(*preceding, reader.furniture, reader.known_word), reader.opt)) if b.kind == "text"), None)
        if last is not None and not finished(last.text):
            cont = first                             # its first sentence was read with the page before
    lasttext = next((b for b in reversed(bl) if b.kind == "text"), None)
    tail = ""
    if following is not None and lasttext is not None and not finished(lasttext.text):
        nx = next((b for b in _ordered(blocks_of(*following, reader.furniture, reader.known_word), reader.opt) if b.kind == "text"), None)
        if nx is not None and _begins_inside(nx.text):
            sp = split_sentences(nx.text)
            tail = nx.text[:sp[0][1]] if sp else ""
    items = []
    for b in bl:
        if b.kind == "eq":
            _equation(reader, pt, b, items)
            continue
        s = b.text
        spans = split_sentences(s) if b.kind != "head" else [(0, len(s))]
        if b is cont and spans:
            spans = spans[1:]
        for n, (a, e) in enumerate(spans):
            if not s[a:e].strip():
                continue
            part = s[a:e]
            if b is lasttext and n == len(spans) - 1 and tail:
                part = part.rstrip()
                part = part[:-1] + tail if re.search(r"[a-z]-$", part) and tail[:1].islower() else part + " " + tail
            if re.search(r"\w@\w", part):
                continue
            t = polish("".join(x[0] for x in reader.say(part)))
            if len(re.findall(r"[A-Za-z]", t)) < 2:
                continue
            if b.kind == "head":
                t = re.sub(r"^((?:[A-Za-z-]+ point )*[a-z-]+)\s+(?=[A-Z])", lambda m: "Section " + m.group(1) + ". " if re.match(r"\s*\d", part) else m.group(0), t)
            if t[-1] not in ".!?,:;":
                t += "." if b.kind != "text" or n < len(spans) - 1 or finished(s) else ","
            ks = [k for k in b.m[a:e]]
            w = b.kind if b.kind != "text" else "paragraph" if n == len(spans) - 1 else "sentence"
            items.append(dict(kind=b.kind, a=min(ks), b=max(ks) + 1, say=t[0].upper() + t[1:], pause=PAUSE[w]))
    return items


def _wanted(bl, ix, opt, in_references):
    """Leaves out the reference list, and on the first page the names and addresses between title and abstract."""
    out = []
    refs = in_references and not opt["references"]
    for b in bl:
        if b.kind == "head":
            refs = not opt["references"] and REFS_HEAD.match(b.text.strip()) is not None
        if not refs:
            out.append(b)
    if ix is not None and ix.page == 0:
        a = next((k for k, b in enumerate(out) if b.kind in ("head", "text") and re.match(r"\s*(abstract|summary)\b", b.text, re.I)), None)
        if a:
            title = re.sub(r"\W+", "", (ix.first or "")).lower()
            keep = next((k for k in range(a) if out[k].kind in ("head", "text") and title and re.sub(r"\W+", "", re.sub("\ue000.*?\ue001", "", out[k].text)).lower()[:24] == title[:24]), None)
            if keep is not None:
                out[keep].kind = "head"
                out = [out[keep]] + out[a:]
    return out


def ends_in_references(ix, before=False):
    """Is the text at the end of this page part of the reference list?"""
    if not ix.heads:
        return before
    return any(REFS_HEAD.match(h[1].strip()) for h in ix.heads[-1:])


def _begins_inside(s):
    return s[:1].islower() or s[:1] in "([\u2212" or s[:1].isdigit()


def _ordered(bl, opt):
    """Captions wait until the paragraph around them has ended."""
    out, wait = [], []
    for k, b in enumerate(bl):
        if b.kind == "caption":
            if opt["captions"]:
                wait.append(b)
            continue
        if b.kind == "text" and out and out[-1].kind == "text" and wait and not finished(out[-1].text) and _begins_inside(b.text):
            q = out[-1]
            if re.search(r"[a-z]-$", q.text) and b.text[:1].islower():
                q.s.pop()
                q.m.pop()
            else:
                q.put(" ", q.m[-1])
            q.s += b.s
            q.m += b.m
            continue
        if wait and (not out or finished(out[-1].text) if out and out[-1].kind == "text" else out and out[-1].kind == "eq"):
            out += wait
            wait = []
        elif wait and b.kind == "head":
            out += wait
            wait = []
        out.append(b)
    return out + wait


def _equation(reader, pt, b, items):
    idx = sorted(set(b.idx))
    if not idx:
        return
    x1 = float(pt.box[idx, 2].max())
    num, tail = "", []
    text = "".join(pt.chars[k] for k in idx)
    m = re.search(r"\(\s*([A-Z]?\d{1,3}(?:\.\d{1,3})?[a-z]?)\s*\)\s*$", text)
    if m:
        cut = [k for k in idx[len(idx) - (len(text) - m.start()):]]
        rest = idx[:len(idx) - len(cut)]
        if not rest or pt.box[cut, 0].min() - pt.box[rest, 2].max() > 8:
            num, tail = m.group(1), cut
            idx = rest
    del x1
    words = None
    if idx and reader.opt["equations"] == "words":
        words = mathspeak.speak(pt, idx)
        if words and len(words.split()) > 90:
            words = None
    if not words and not num:
        return
    n = ("Equation " + polish("".join(q[0] for q in reader.say(num))) + ". ") if num else ""
    say = n + (words[0].upper() + words[1:] + "." if words else "")
    every = idx + tail
    items.append(dict(kind="equation", a=min(every), b=max(every) + 1, say=say, pause=PAUSE["equation"]))


def furniture_of(pages):
    """Running headers and footers: the same short line at the edge of several pages. pages: [PageText]."""
    seen = {}
    for pt in pages:
        for t in edge_lines(pt):
            seen[t] = seen.get(t, 0) + 1
    return {t for t, n in seen.items() if n >= 2}


def edge_lines(pt):
    return {re.sub(r"\d+", "#", "".join(LIGATURES.get(c, c) for c in pt.chars[q.a:q.b]).strip()) for q in lines_of(pt) if q.y0 < pt.h * .085 or q.y1 > pt.h * .925}
