"""Turns a page of a paper into sentences that a voice can read the way a scientist would.

- citation numbers (raised, [14] or by author and year) are left out
- abbreviations are said in full, with the meaning that the paper itself gives them
- units, formulas, symbols, powers and figure references become words
- equations are read from their layout, headings and paragraphs get their pauses
"""
from __future__ import annotations

import re

import numpy as np

from . import library, mathspeak
from . import words as W
from .analysis import CAPTION, EQNUM, index_page, rows_of, starts_caption  # noqa: F401
from .textlayout import _AXIS, LIGATURES, body_size, lines_of, stacks_of

SUP0, SUP1, SUB0, SUB1 = "\ue000", "\ue001", "\ue002", "\ue003"
_SUPCHARS = dict(zip("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼", "0123456789+−="))
_SUBCHARS = dict(zip("₀₁₂₃₄₅₆₇₈₉₊₋", "0123456789+−"))
OPTIONS = dict(citations=True, abbreviations=True, equations="smart", captions="full", references=False, formulas=True)
PAUSE = dict(sentence=.32, paragraph=.6, head=.55, equation=.45, caption=.6, long=2.0)

# abbreviations with one meaning everywhere; the paper's own definitions come first
KNOWN = {"XRD": "X-ray diffraction", "PXRD": "powder X-ray diffraction", "SAXS": "small-angle X-ray scattering", "WAXS": "wide-angle X-ray scattering", "XPS": "X-ray photoelectron spectroscopy",
         "TEM": "transmission electron microscopy", "SEM": "scanning electron microscopy", "STEM": "scanning transmission electron microscopy", "HRTEM": "high-resolution transmission electron microscopy",
         "TGA": "thermogravimetric analysis", "ITC": "isothermal titration calorimetry", "QD": "quantum dot", "FWHM": "full width at half maximum", "PLQY": "photoluminescence quantum yield", "FTIR": "Fourier-transform infrared",
         "DFT": "density functional theory", "LED": "L E D", "LEDs": "L E Ds", "UV": "U V", "IR": "infrared", "RT": "room temperature", "NMR": "N M R", "RMSD": "root-mean-square deviation", "RMS": "root mean square",
         "AFM": "atomic force microscopy", "STM": "scanning tunneling microscopy", "EXAFS": "extended X-ray absorption fine structure", "HPLC": "high-performance liquid chromatography"}
_PLAIN = [(r"CC[- ]BY(?:-[A-Z]{2})*(?:[- ]?\d\.\d)?", "Creative Commons"), (r"and/or\b", "and or"), (r"core((?:/shell)+)\b", None), (r"core((?:/shell)+)s\b", None), (r"e\.\s?g\.,?", "for example,"), (r"i\.\s?e\.,?", "that is,"), (r"et al\.?(?!\w)", "and coworkers"), (r"etc\.", "and so on"), (r"cf\.", "compare"), (r"vs\.?(?=\s)", "versus"), (r"ca\.(?=\s)", "about"),
          (r"approx\.", "approximately"), (r"resp\.", "respectively"), (r"a\.\s?u\.", "arbitrary units"), (r"w\.\s?r\.\s?t\.", "with respect to"), (r"i\.\s?d\.", "inner diameter"), (r"o\.\s?d\.", "outer diameter"),
          (r"Dr\.", "Doctor"), (r"Prof\.", "Professor"), (r"No\.(?=\s*\d)", "number"), (r"a\.\s?m\.", "A M"), (r"p\.\s?m\.", "P M")]
_REFS = [(r"(Supplementary\s+|Extended Data\s+)?(Figures?|Figs?\.?|FIGS?\.?)", "Figure"), (r"(Equations?|Eqs?\.?|Eqns?\.?)", "Equation"), (r"(Tables?|TABLES?)", "Table"), (r"(Schemes?)", "Scheme"),
         (r"(Sections?|Secs?\.?|§)", "Section"), (r"(References?|[Rr]efs?\.?)", "reference"), (r"(Charts?)", "Chart"), (r"(Chapters?|Chaps?\.?)", "Chapter"), (r"(Appendix|App\.)", "Appendix")]
_YEAR = r"(?:19|20)\d\d[a-z]?"
_NAME = r"(?:(?:de|van|von|der|den|la|le|di|el|al)\s+)?[A-Z][\w'\u2019\u00c0-\u017f-]+"
AUTHOR_YEAR = re.compile(r"\s?[(\[](?:(?:see|see also|e\.\s?g\.,?|cf\.|for example,?|reviewed in|and references therein)\s+)*"
                         + _NAME + r"(?:,?\s+(?:et al\.?|(?:and|&)\s+" + _NAME + r")|(?:,\s+" + _NAME + r")*(?:,?\s+(?:and|&)\s+" + _NAME + r")?)?,?\s+" + _YEAR + r"(?:[,;:\s]+[^()\[\]]{0,260}?)?[)\]]")
BRACKETS = re.compile(r"\s?\[\s*\d{1,3}[a-z]?(?:\s*[,;\u2013\u2212-]\s*\d{1,3}[a-z]?)*\s*\](?:\s*[,\u2013\u2212-]\s*\[\s*\d{1,3}\s*\])*")
CONC = re.compile(r"\[((?:[A-Z][A-Za-z]{0,3}(?:%s[\da-z]{1,2}%s|%s\d?[+\u2212-]%s|\d)?){1,3})\](?:%s\s*(t|tot|total|b|bound|free|f|0|o|eq)\s*%s)?" % (SUB0, SUB1, SUP0, SUP1, SUB0, SUB1))
_CONC = {"t": "total", "tot": "total", "total": "total", "b": "bound", "bound": "bound", "free": "free", "f": "free", "0": "initial", "o": "initial", "eq": "equilibrium"}
PARENS = re.compile(r"\s\(\d{1,3}(?:\s*[,\u2013\u2212-]\s*\d{1,3})*\)(?=\s*[.,;:])")
REFS_HEAD = re.compile(r"^(?:section\s+)?(?:[\d.]+\s*)?(references|bibliography|literature cited|notes and references|references and notes)\W*$", re.I)
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+"
_UNIT = "|".join(sorted(map(re.escape, W.UNITS), key=len, reverse=True))
_U1 = r"(?:%s)(?:%s[\u2212\u2013-]?\d+%s)?" % (_UNIT, SUP0, SUP1)
UNIT_RUN = re.compile(r"(%s)(?:\s*([/\u00b7\u22c5 \u2009])\s*(%s))?(?:\s*([/\u00b7\u22c5 \u2009])\s*(%s))?(?![A-Za-z\u0370-\u03ff\ue002])" % (_U1, _U1, _U1))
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


LEVELS_ = re.compile("[\ue000-\ue003]")
# what publishers print around the page
STAMP = re.compile(r"(?:Published (?:on|online)\b|Downloaded (?:by|from|on|via) |View (?:Article|Journal) |This journal is \u00a9|(?:Open Access )?Article (?:Online|licensed under|history)|See https?://pubs\.|Cite (?:This|this)\b.{0,3}:|Read Online\b|ACCESS\s*\|?$|Metrics & More|"
                   r"This article is licensed|See the Terms and Conditions|Creative Commons |Copyright\b|\u00a9|\(c\) (?:19|20)\d\d|All rights reserved|Authorized licensed use|Contents lists? available|journal homepage|Journal homepage|"
                   r"(?:Received|Revised|Accepted|Published|Available online)\b[: ].{0,40}\b(?:19|20)\d\d|(?:\*\s*)?(?:E-?mail|Corresponding authors?)\b|\S*\s?To whom correspondence|\S{0,2}\s?Electronic supplementary information|DOI\s*:|doi\.org/|https?://\S+\s*$|"
                   r"(?:Feature|Research|Review|Original|Full|Regular|Invited)\s+(?:Article|Paper|Letter)s?\s*$|(?:Article|Letter|Communication|Perspective|Review|Paper|Research)\s*$|Permission to make digital or hard copies)", re.I)
# at the upper or lower edge of a page: journal, year, volume, page numbers, web addresses
EDGE = re.compile(r"\||\u00a9|https?:|www\.|\bdoi\b|\bISSN\b|\bVol(?:\.|ume)|\bNo\. ?\d|\b(?:19|20)\d\d, ?\d+|\d+ ?\((?:19|20)\d\d\)|^\s*(?:Page )?\d+(?: of \d+)?\s*$|\bet al\.?\s*(?:\d+)?\s*$|^\s*\S+-\d+\s*$", re.I)
# thanks to other publishers under figures
CREDIT = re.compile(r"\s*(?:\(?[A-Za-z]\)?(?:\s*(?:,|and|-|\u2013)\s*\(?[A-Za-z]\)?)*\s*[:,.]?\s*)?(?:(?:Adapted|Reprinted|Reproduced)(?: and \w+)?\s+(?:in part )?(?:with|from|under|by)\b|(?:Adapted|Modified|Redrawn|Taken|Used)(?: and \w+)?\s+(?:with permission|from refs?\b))"
                    r"|\s*(?:Copyright\b|\u00a9)|.*\b(?:with|by) (?:the )?(?:kind )?permission (?:from|of)\b|.*\b(?:adapted|reprinted|reproduced) from refs?\b", re.I)


# ------------------------------------------------------------------ the page as marked text
class _Block:
    def __init__(self, kind):
        self.kind, self.s, self.m, self.idx, self.num = kind, [], [], [], None
        self.number, self.numidx = "", []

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
        every = sum(len(re.findall(r"[A-Za-z]{4,}", "".join(ch[q.a:q.b]))) for q in ls)
        if words <= 2 and every <= 5:
            for q in ls:
                group[q.a] = ("g", g)
    for n, _, r in eqs:
        for q in lines:
            if inside(r, q, 3) and len(re.findall(r"[A-Za-z]{4,}", "".join(ch[q.a:q.b]))) <= 2:
                group[q.a] = ("e", n)
    caption_end = None
    cur, prev = None, None                       # block, last full-size line
    capblk = capbox = capline = None             # the caption that is being read, and its place
    for ln in lines:
        t = "".join(LIGATURES.get(c, c) for c in ch[ln.a:ln.b]).strip()
        if not t:
            continue
        n_words = len(re.findall(r"[A-Za-z]{2,}", t))
        if STAMP.match(t) and not (t[0].islower() and not t.startswith(("http", "doi", "www"))) or ln.y1 - ln.y0 > 2.5 * max(ln.x1 - ln.x0, ln.size) and len(t) > 6 or (ln.x1 < pt.w * .035 or ln.x0 > pt.w * .965):      # stamps and text that runs up the side
            continue
        if (ln.y0 < pt.h * .085 or ln.y1 > pt.h * .925) and n_words <= 16 and EDGE.search(t) and not any(
                q is not ln and abs(q.x0 - ln.x0) < 3 and abs(q.size - ln.size) < .6 and .3 * ln.size < abs(q.y0 - ln.y0) < 1.7 * ln.size for q in lines):    # not a line of a paragraph
            continue
        if ln.y1 < pt.h * .035 or ln.y0 > pt.h * .965 or (ln.y0 < pt.h * .085 or ln.y1 > pt.h * .925) and (
                re.sub(r"\d+", "#", t) in furniture or re.fullmatch(r"[\divxlc\s/|\u2013-]+", t)):
            continue
        if ln.a not in group and n_words <= 1 and any(c in _AXIS for c in t) and len(t) < 90 and re.search(r"[=\u2248\u221d\u2264\u2265\u2192]", t) and \
                (prev is None or ln.y0 > prev.y1 - .3 * body or ln.y1 < prev.y0) and not (cur and cur.kind != "eq" and prev and ln.x0 - prev.x1 < 8 and abs(ln.y1 - prev.y1) < 4):
            group[ln.a] = ("l", round(ln.y1))
        near_up = prev if prev is not None and cur is not None and cur.kind == "text" else None
        cap = starts_caption(t, near_up and (near_up.x0, near_up.y1, near_up.size, cur.text), ln.x0, ln.y0, ln.size)
        if not cap and capblk is not None and abs(ln.size - caption_size) < .5 and capbox[1] - 3 <= ln.y0 < capbox[3] + .95 * ln.size and ln.y1 > capbox[1] and capbox[0] - 5 <= ln.x0 <= capbox[2] + 9 and (
                abs(ln.size - body) > .4 or cur is capblk):
            if cur is not capblk:
                cur, prev, prev_x1 = capblk, capline, capline.x1
                cur_size, left = caption_size, capbox[0]
            group.pop(ln.a, None)
            more = True
        else:
            more = False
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
        if not cap and not more and any(inside(c[3], ln) for c in caps) and not (cur is not None and cur.kind == "caption" and ln.a - cur.m[-1] < 4 and abs(ln.size - caption_size) < .8):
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
            if more or cur is not None and cur.kind == "caption" and abs(ln.size - caption_size) < .8 and 0 <= ln.y0 - prev.y1 + .6 * body < 1.1 * body and ln.x0 < prev.x1:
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
                caption_size, capblk, capbox = ln.size, cur, [ln.x0, ln.y0, ln.x1, ln.y1]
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
        if cur is capblk:
            capbox = [min(capbox[0], ln.x0), min(capbox[1], ln.y0), max(capbox[2], ln.x1), max(capbox[3], ln.y1)]
            capline = ln
    out = _numbered(pt, out, lines, group)
    return [b for b in out if b.kind == "eq" or len(re.findall(r"[A-Za-z]{2,}", b.text)) >= (2 if b.kind == "text" else 1)]


def _numbered(pt, blocks, lines, group):
    """One equation for each printed number: "(8a)" and "(8b)" below each other are two."""
    ch, bx = pt.chars, pt.box
    nums = []
    for ln in lines:
        t = "".join(ch[ln.a:ln.b])
        m = re.search(r"\(\s*([A-Z]?\d{1,3}(?:\.\d{1,3})?[a-z]?)\s*\)\s*$", t)
        if not m or not (ln.a in group or EQNUM.fullmatch(t.strip())):
            continue
        ks = [k for k in range(ln.a + m.start(), ln.b) if bx[k, 2] > bx[k, 0]]
        rest = [k for k in range(ln.a, ln.a + m.start()) if bx[k, 2] > bx[k, 0]]
        if ks and (not rest or bx[ks, 0].min() - bx[rest, 2].max() > 8):
            nums.append((m.group(1), ks, float(bx[ks, 0].min()), float((bx[ks, 1].min() + bx[ks, 3].max()) / 2), float(bx[ks, 3].max() - bx[ks, 1].min())))
    if not nums:
        return blocks
    out, used = [], set()
    for b in blocks:
        if b.kind != "eq" or not b.idx:
            out.append(b)
            continue
        idx = sorted(set(b.idx))
        y0, y1, x0 = float(bx[idx, 1].min()), float(bx[idx, 3].max()), float(bx[idx, 0].min())
        mine = [q for q in nums if q[0] not in used and y0 - 3 <= q[3] <= y1 + 3 and q[2] > x0]
        signs = [k for k in idx if not any(k in q[1] for q in nums)]
        if not mine or not signs:
            if signs:
                b.idx = signs
                out.append(b)
            continue
        have = {}
        for k in signs:
            x, y = float(bx[k, 0]), float((bx[k, 1] + bx[k, 3]) / 2)
            right = [q for q in mine if q[2] > x]
            if not right:
                continue
            col = min(q[2] for q in right)
            have.setdefault(min((q for q in right if q[2] < col + 25), key=lambda q: abs(q[3] - y))[0], []).append(k)
        for q in mine:
            if q[0] in have:
                used.add(q[0])
                e = _Block("eq")
                e.idx, e.number, e.numidx = have[q[0]], q[0], q[1]
                out.append(e)
    return out


_PREFIX_KEEP = {"well", "self", "non", "high", "low", "long", "short", "two", "three", "one", "size", "time", "room", "ligand", "charge", "band", "single", "wide", "small", "half", "full", "light", "ray"}


def near_line(p, q, body):
    return p is not None and 0 <= q.y0 - p.y1 + .6 * body < 1.3 * body and q.x0 < p.x1


# ------------------------------------------------------------------ words for the voice
class Reader:
    """Knows the paper: its abbreviations, the running headers and the choices of the listener."""

    def __init__(self, abbreviations=None, own=None, options=None, furniture=(), known_word=None):
        self.paper = dict(abbreviations or {})
        # own: {"word as printed": "say it like this"}, or all of the listener's words and libraries together
        self.words = own if isinstance(own, library.Words) else library.Words(own)
        for k in self.paper:
            if k in self.words.own.d:
                self.paper[k] = library.marked(self.words.own.d[k])       # so that "NCs" follows a changed "NC"
        self.opt = dict(OPTIONS, **(options or {}))
        self.furniture = set(furniture)
        self.known_word = known_word or (lambda w: False)
        self.fetch = None                           # page -> (PageText, index): lets a caption be read where the text first mentions it
        self.quick = False                          # only abstract, captions and conclusions
        self.part = "front"
        self._seen = {}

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
            start = not (prev.isalnum() or prev in SUP1 + SUB1 or prev in "'\u2019" and p > 1 and (s[p - 2].isalnum() or s[p - 2] in SUP1 + SUB1))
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
            if c == "\u2019" and "\u2019" in (prev, rest[1:2]) or c == "\u2018" and "\u2018" in (prev, rest[1:2]):       # double quotes made of two single ones
                p += 1
                continue
            if c == "[" and not maths:
                m = CONC.match(rest)
                if m:
                    x = "".join(q[0] for q in self.say(m.group(1), True)).strip()
                    k = " ".join((_CONC.get((m.group(2) or "").lower(), ""), "concentration of")).strip()
                    if re.search(r"concentrations?(?:\s+[\w-]+){0,3}\s*$", s[max(0, p - 60):p]) and not m.group(2):
                        k = ""
                    elif not re.search(r"\b(?:the|a|an|this|each|free|total|initial|bound|equilibrium)\s*$", s[max(0, p - 14):p]):
                        k = "the " + k
                    put(" " + k + " " + x + " ", p, p + m.end() - 1)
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
        """The listener's own words, then what this paper says about an abbreviation, then the libraries."""
        m = self.words.own.at(s, p)
        if m is None and self.words.said.d:
            m = self.words.said.at(s, p)
            if m:
                t = library.Finder.norm(s[p:m[1]])
                if t in self.paper or t[-1:] == "s" and t[:-1] in self.paper:
                    return None
        return (library.marked(m[0]), m[1]) if m else None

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
            m = re.match(pat + r"\s*(?P<open>[(\[]?)\s*(?P<n>[A-Z]?\d{1,3}(?:\.\d{1,3})*(?:[a-z]|[A-Z](?![A-Za-z]))?|[IVX]+\b)(?P<z>[)\]]?)(?:\s*(?P<sub>\([a-z]\)))?", r)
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
                return t or m.group(0).replace("/", "-"), m.end()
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
        q = re.match(r"D(?![\w])", r[k:])
        if q and num in ("0", "1", "2", "3", "4"):     # 2D
            return W.number(num) + " D", k + 1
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
        m = re.match(r"([A-Z][a-z]?)\(([a-z]{3,16}(?:ate|ide|ine|thiol))\)(?:%s?\d%s?)?(?![\w(])" % (SUB0, SUB1), r)
        if m and m.group(1) in W.ELEMENTS:             # Cd(oleate)2
            return W.ELEMENTS[m.group(1)] + " " + m.group(2), m.end()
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
    t = re.sub(r"(?<!sub )(?<!anel )(?<!anels )\b([Aa])n? (?=\u2063?([\w-]+))", lambda m: _article(m.group(1), m.group(2), m.group(0)), t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"([,;:])(?:\s*[,;:])+", r"\1", t)
    t = re.sub(r"[,;:]\s*([.!?])", r"\1", t)
    t = re.sub(r"([.!?])(?:\s*[.,;:])+", r"\1", t)
    t = re.sub(r"^[\s,;:.)]+", "", t)
    return re.sub(r"\s+", " ", t).strip()


def _article(a, nxt, old):
    """"an NC" became "an nanocrystal"."""
    if len(nxt) < 2 or not nxt[0].isalpha() or old.lower() == "a " and nxt[0].lower() not in "aeiou":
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
    An item can carry its own page (a caption that is read where the text mentions the figure).
    """
    page = ix.page if ix is not None else 0
    raw = blocks_of(pt, ix, reader.furniture, reader.known_word)
    bl = _wanted(_ordered(raw, reader.opt), ix, reader.opt, in_references)
    cont = None
    first = next((b for b in bl if b.kind == "text"), None)
    if preceding is not None and first is not None:
        last = next((b for b in reversed(_ordered(blocks_of(*preceding, reader.furniture, reader.known_word), reader.opt)) if b.kind == "text"), None)
        if last is not None and _goes_on(last.text, first.text):
            cont = first                             # its first sentence was read with the page before
    lasttext = next((b for b in reversed(bl) if b.kind == "text"), None)
    tail = ""
    if following is not None and lasttext is not None and not finished(lasttext.text):
        nx = next((b for b in _ordered(blocks_of(*following, reader.furniture, reader.known_word), reader.opt) if b.kind == "text"), None)
        if nx is not None and _goes_on(lasttext.text, nx.text):
            sp = split_sentences(nx.text)
            tail = nx.text[:sp[0][1]] if sp else ""
    items, done = [], set()
    first_head = page == 0
    for n_b, b in enumerate(bl):
        if b.kind == "eq":
            if reader.quick and reader.part not in ("abstract", "conclusions"):
                continue
            around = " ".join(q.text[-900:] for q in bl[max(0, n_b - 3):n_b] if q.kind == "text") + " " + " ".join(q.text[:500] for q in bl[n_b + 1:n_b + 3] if q.kind == "text")
            if preceding is not None and n_b < 2:
                around = "".join(q.text for q in blocks_of(*preceding, reader.furniture, reader.known_word) if q.kind == "text")[-900:] + " " + around
            _equation(reader, pt, b, items, around)
            continue
        if b.kind == "caption":
            key = _figure_key(b.text)
            if key and key not in done and _home(reader, key, page) in (None, page):
                done.add(key)
                items += _caption(reader, b, page)
            continue
        s = b.text
        if b.kind == "head":
            h = s.strip()
            reader.part = "abstract" if re.match(r"\W*(?:abstract|summary)\b", h, re.I) and page < 3 else "conclusions" if _CONCLUSIONS.match(h) else "front" if first_head and page == 0 and not re.match(r"\W*(?:\d|[IVX]+\b|introduction)", h, re.I) else ""
        spans = split_sentences(s) if b.kind != "head" else [(0, len(s))]
        if b is cont and spans:
            spans = spans[1:]
        keep = not reader.quick or reader.part in ("abstract", "conclusions") or reader.part == "front" and (len(s) > 300 or b.kind == "head" or ix is not None and ix.first and _same(ix.first, s))
        for n, (a, e) in enumerate(spans):
            if not s[a:e].strip() or not keep:
                continue
            part = s[a:e]
            if b is lasttext and n == len(spans) - 1 and tail:
                part = part.rstrip()
                part = part[:-1] + tail if re.search(r"[a-z]-$", part) and tail[:1].islower() else part + " " + tail
            if re.search(r"\w@\w", part):
                continue
            if reader.opt["citations"]:
                part = _without_credit(part)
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
        if b.kind == "text" and reader.fetch is not None:
            for key in _mentions(s):                 # the figure is read after the paragraph that mentions it first
                if key not in done:
                    at = _printed_on(reader, key, page)
                    if at is not None and _home(reader, key, at) == page:
                        done.add(key)
                        c = next((q for q in _blocks(reader, at) if q.kind == "caption" and _figure_key(q.text) == key), None)
                        if c is not None:
                            items += _caption(reader, c, at)
    return items


_CONCLUSIONS = re.compile(r"\W*(?:(?:\d{1,2}|[IVX]{1,5})[.)]?\s+)?(?:(?:summary|conclusions?|concluding remarks|outlook|perspectives?)(?:\s*(?:and|&|,)\s*(?:the\s+)?(?:[a-z]+\s+)?(?:outlook|conclusions?|perspectives?|future|summary)[\w ]*)?)\W*$", re.I)


def _same(a, b):
    f = lambda t: re.sub(r"\W+", "", LEVELS_.sub("", t)).lower()[:24]
    return f(a) == f(b)


def _without_credit(t):
    """Cuts "Adapted with permission from ..." off, and nothing before it."""
    if CREDIT.match(LEVELS_.sub("", t)):
        return ""
    m = CREDIT_IN.search(t)
    return t[:m.start()].rstrip(" ;,(") if m else t


CREDIT_IN = re.compile(r"(?:(?:Adapted|Reprinted|Reproduced|Modified|Used|Redrawn)(?: and \w+)?\s+(?:in part )?(?:with (?:the )?(?:kind )?permission|by permission|under|from refs?\b)|(?:Copyright|\u00a9)\s*(?:\u00a9\s*)?(?:19|20)\d\d\b)")


# ---- figures: read once, after the paragraph that mentions them first
def _figure_key(t):
    m = CAPTION.match(LEVELS_.sub("", t))
    if not m:
        return None
    k = m.group(2).lower().rstrip(".")
    return ("Supplementary " if m.group(1) else "") + ("Table" if k.startswith("tab") else "Scheme" if k.startswith("sch") else "Chart" if k.startswith("cha") else "Figure"), m.group(3)


_MENTION = re.compile(r"(Supplementary |Extended Data )?\b(Figures?|Figs?\.?|FIGS?\.?|Tables?|Schemes?|Charts?)\s*((?:S?\d+|[IVX]+\b)(?:\s*\(?[a-zA-Z]\)?(?![a-zA-Z]))?(?:\s*(?:,|and|&)\s*S?\d+(?:\s*\(?[a-zA-Z]\)?(?![a-zA-Z]))?)*)")


def _mentions(t):
    out = []
    for m in _MENTION.finditer(LEVELS_.sub("", t)):
        k = m.group(2).lower()
        k = "Table" if k.startswith("tab") else "Scheme" if k.startswith("sch") else "Chart" if k.startswith("cha") else "Figure"
        for n in re.findall(r"S?\d+|[IVX]+\b", m.group(3)):
            q = (("Supplementary " if m.group(1) else "") + k, n)
            if q not in out:
                out.append(q)
    return out


def _blocks(reader, page):
    """The untouched blocks of another page (kept, because several figures ask for them)."""
    key = (page, len(reader.furniture))
    if key not in reader._seen:
        got = reader.fetch(page) if reader.fetch else None
        reader._seen[key] = blocks_of(*got, reader.furniture, reader.known_word) if got else []
        while len(reader._seen) > 12:
            reader._seen.pop(next(iter(reader._seen)))
    return reader._seen[key]


def _printed_on(reader, key, page):
    return next((p for p in (page, page + 1, page - 1, page + 2) if any(b.kind == "caption" and _figure_key(b.text) == key for b in _blocks(reader, p))), None)


def _home(reader, key, printed):
    """The page whose text mentions the figure first, at most two pages before or one after its own; None: where it is printed."""
    if reader.fetch is None:
        return None
    for p in range(printed - 2, printed + 2):
        if any(b.kind == "text" and key in _mentions(b.text) for b in _blocks(reader, p)):
            return p
    return None


_PANEL = r"\(\s*([A-Za-z])\s*\)|\(\s*([A-Za-z])\s*[-\u2013]\s*([A-Za-z])\s*\)|\(\s*([A-Za-z])\s*(?:,|and)\s*([A-Za-z])\s*\)"


def _panels(t):
    """"(A) Diagram" -> "Panel A: Diagram", and inside a sentence "panel A"."""
    before = re.match(r"[\s\ue000-\ue003]*(?:%s)" % _PANEL, t) is not None       # "(A) one thing and (B) another"

    def one(m):
        a, b, c, d, e = m.groups()
        w = "anel " + a.upper() if a else "anels %s to %s" % (b.upper(), c.upper()) if b else "anels %s and %s" % (d.upper(), e.upper())
        if not re.sub("[\ue000-\ue003\\s]", "", t[:m.start()]) or re.search(r"[.;:]\s*$", t[:m.start()]):
            return "P" + w + ": "
        if before:
            return "p" + w + ": "
        if re.search(r"\b[Pp]anels?\s*$", t[:m.start()]):
            return w.split(" ", 1)[1]
        return ", p" + w + "," if re.match(r"\s*[a-z]", t[m.end():]) else ", p" + w
    return re.sub(_PANEL, one, t)


def _caption(reader, b, page):
    how = reader.opt["captions"]
    how = {True: "full", False: "none"}.get(how, how)
    s = b.text
    m = CAPTION.match(s)
    key = _figure_key(s)
    if how == "none" or not m or not key:
        return []
    name = key[0] + " " + " ".join(W.number(q) if q.isdigit() else q for q in re.findall(r"\d+|[A-Z]", key[1])) if not re.fullmatch(r"[IVX]+", key[1]) else key[0] + " " + W.number(str(_roman(key[1])))
    base = dict(kind="caption", page=page, fig=key, a=min(b.m), b=max(b.m) + 1, pause=PAUSE["caption"])
    if how == "name":
        return [dict(base, say="%s is on page %s." % (name, W.number(str(page + 1))))]
    end = m.end(3)
    while end < len(s) and s[end] in " .:|\u2013\u2014-\ue001\ue003":
        end += 1
    rest = s[end:]
    out = []
    for a, e in split_sentences(rest):
        part = _without_credit(rest[a:e]) if reader.opt["citations"] else rest[a:e]
        if not part.strip() or re.match(r"\s*From [A-Z][\w ,.&]+(?:19|20)\d\d", part) or re.search(r"\w@\w", part):
            continue
        t = polish("".join(x[0] for x in reader.say(_panels(part))))
        t = re.sub(r"\b([Pp]anels?) ([A-Z](?: (?:to|and) [A-Z])?)(?:\s*[:,])+\s*", lambda q: "%s %s%s " % (q.group(1), q.group(2), ":" if q.group(1)[0] == "P" or re.match(r"[Pp]anels? [A-Z](?: (?:to|and) [A-Z])?\s*:", q.group(0)) else ","), t)
        if len(re.findall(r"[A-Za-z]", t)) < 2:
            continue
        ks = b.m[end + a:end + e]
        if t[-1] not in ".!?":
            t = t.rstrip(",:; ") + "."
        out.append(dict(base, a=min(ks), b=max(ks) + 1, say=t[0].upper() + t[1:]))
        if how == "first" or key[0].endswith("Table") and len(out) >= 2:
            break
    if not out:
        return [dict(base, say=name + ".")]
    out[0]["say"] = name + ". " + out[0]["say"]
    out[0]["a"] = min(b.m)
    if not key[0].endswith("Table"):
        out[-1]["say"] += " End of figure."
    return out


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


def _goes_on(a, b):
    """Does the text b, at the top of the next page, continue a?"""
    if finished(a):
        return False
    return _begins_inside(b) or len(a) > 80 and re.search(r"[a-z,\u2013-]\s*$|\ue003\s*$", a) is not None and len(b) > 40


def _begins_inside(s):
    return s[:1].islower() or s[:1] in "([\u2212" or s[:1].isdigit()


def _ordered(bl, opt):
    """Captions wait until the paragraph around them has ended."""
    out, wait = [], []
    for k, b in enumerate(bl):
        if b.kind == "caption":
            if opt["captions"] not in (False, "none"):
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


def _equation(reader, pt, b, items, context=""):
    """Short equations are said, long ones are described by what they give, doubtful ones are only announced."""
    idx = sorted(set(b.idx))
    if not idx:
        return
    num, tail = b.number, list(b.numidx)
    if not num:
        text = "".join(pt.chars[k] for k in idx)
        m = re.search(r"\(\s*([A-Z]?\d{1,3}(?:\.\d{1,3})?[a-z]?)\s*\)\s*$", text)
        if m:
            cut = idx[len(idx) - (len(text) - m.start()):]
            rest = idx[:len(idx) - len(cut)]
            if not rest or pt.box[cut, 0].min() - pt.box[rest, 2].max() > 8:
                num, tail, idx = m.group(1), cut, rest
    signs = "".join(pt.chars[k] for k in idx)
    is_eq = len(idx) >= 4 and any(c in "=\u2248\u221d\u2264\u2265\u2192\u21cc\u2261\u223c" for c in signs) and not any(c in "\"'{};\\" for c in signs)
    if not num and not is_eq:
        return
    how = reader.opt["equations"]
    exact = mathspeak.speak(pt, idx) if idx and how not in ("announce", "skip") else None
    if exact and (mathspeak.doubtful(exact, signs.count("=")) or any(ord(mathspeak._CODE.get(c, c)[:1] or "x") < 32 for c in signs)):
        exact = None
    name = ("Equation " + polish("".join(q[0] for q in reader.say(num)))) if num else ""
    pause, full = PAUSE["equation"], None
    if exact:
        full = [((name + ". ") if name else "") + mathspeak.parts(exact)[0][:1].upper() + mathspeak.parts(exact)[0][1:] + ","] + [q + "," for q in mathspeak.parts(exact)[1:]]
        full[-1] = full[-1].rstrip(",") + "."
        full[0] = full[0][0].upper() + full[0][1:]
    if exact is None:
        say = (name + " is shown on the page.") if name else "An equation is shown here."
    elif how == "words":
        say = ((name + ". ") if name else "") + exact[0].upper() + exact[1:] + "."
    else:
        t = mathspeak.plain(exact)
        if len(t) <= SHORT:
            say = ((name + ". ") if name else "") + t[0].upper() + t[1:] + "."
        else:
            left = t.split(" equals ")[0].strip(" ,") if " equals " in t else ""
            what = _meaning(pt, idx, context) if left else ""
            if what:
                what = polish("".join(q[0] for q in reader.say(what)))
            if left and len(left.split()) <= 7:
                say = "%s gives %s. It is long, so please look at the page." % (name or "This equation", left + (", the " + what if what else ""))
            else:
                say = "%s is long, so please look at the page." % (name or "This equation")
            pause = PAUSE["long"]
    every = idx + tail
    items.append(dict(kind="equation", a=min(every), b=max(every) + 1, say=say, pause=pause, full=full, box=tuple(float(v) for v in (pt.box[every, 0].min(), pt.box[every, 1].min(), pt.box[every, 2].max(), pt.box[every, 3].max()))))


SHORT = 150                       # about ten seconds
_NOT_A_NAME = {"is", "are", "that", "which", "where", "when", "and", "as", "by", "for", "in", "on", "with", "to", "be", "can", "we", "given", "each", "same", "value", "values", "parameter", "quantity", "variable", "symbol", "equation", "expression"}


def _meaning(pt, idx, context):
    """"total fractional occupancy" for the sign before "=", from the sentences around the equation."""
    eq = [k for k in idx if pt.chars[k] == "="]
    if not eq:
        return ""
    x = min(float(pt.box[k, 0]) for k in eq)
    left = sorted((k for k in idx if float(pt.box[k, 2]) <= x + .5), key=lambda k: float(pt.box[k, 0]))
    sym = "".join(pt.chars[k] for k in left)
    if not 1 <= len(sym) <= 6:
        return ""
    t = re.sub(r"\s+", " ", re.sub("[\ue000-\ue003]", "", context))
    q = re.escape(sym)
    best = ""
    for m in re.finditer(r"\b(?:[Tt]he|[Aa]n?|[Oo]ur|[Tt]otal)\s+((?:[A-Za-z][\w-]*\s+){1,6})" + q + r"(?![\w\u0370-\u03ff])", t):
        w = m.group(1).split()
        if m.group(0).lower().startswith("total"):
            w = ["total"] + w
        for k in range(len(w) - 1, -1, -1):
            if w[k].lower() in ("the", "a", "an"):
                w = w[k + 1:]
                break
        if w and not any(v.lower() in _NOT_A_NAME for v in w):
            best = " ".join(w)
    if not best:
        m = re.search(r"(?<![\w\u0370-\u03ff])" + q + r"\s+(?:is|denotes|represents|describes)\s+the\s+((?:[A-Za-z][\w-]*\s?){1,6}?)(?=\s*(?:[,.;:(]|and\b|in\b|for\b|which\b|with\b|at\b))", t)
        best = m.group(1).strip() if m and not any(v.lower() in _NOT_A_NAME - {"is"} for v in m.group(1).split()) else ""
    return best


def furniture_of(pages):
    """Running headers and footers: the same short line at the edge of several pages. pages: [PageText]."""
    seen = {}
    for pt in pages:
        for t in edge_lines(pt):
            seen[t] = seen.get(t, 0) + 1
    return {t for t, n in seen.items() if n >= 2}


def edge_lines(pt):
    return {re.sub(r"\d+", "#", "".join(LIGATURES.get(c, c) for c in pt.chars[q.a:q.b]).strip()) for q in lines_of(pt) if q.y0 < pt.h * .085 or q.y1 > pt.h * .925}
