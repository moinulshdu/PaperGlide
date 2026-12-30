"""Turns a page of a paper into sentences that a voice can read the way a scientist would.

- citation numbers (raised, [14] or by author and year) are left out
- abbreviations are said in full, with the meaning that the paper itself gives them
- units, formulas, symbols, powers and figure references become words
- equations are read from their layout, headings and paragraphs get their pauses
"""
from __future__ import annotations

import re
import unicodedata

import numpy as np

from . import library, mathspeak
from . import words as W
from .analysis import BOX, CAPTION, EQNUM, LOOSE, index_page, rows_of, running_rows, starts_caption  # noqa: F401
from .textlayout import _AXIS, LIGATURES, body_size, lines_of, scanned, stacks_of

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
         "AFM": "atomic force microscopy", "STM": "scanning tunneling microscopy", "EXAFS": "extended X-ray absorption fine structure", "HPLC": "high-performance liquid chromatography", "fwhm": "full width at half maximum"}
_PLAIN = [(r"CC[- ]BY(?:-[A-Z]{2})*(?:[- ]?\d\.\d)?", "Creative Commons"), (r"and/or\b", "and or"), (r"core((?:/shell)+)\b", None), (r"core((?:/shell)+)s\b", None), (r"e\.\s?g\.,?", "for example,"), (r"i\.\s?e\.,?", "that is,"), (r"et al\.?(?!\w)", "and coworkers"), (r"etc\.", "and so on"), (r"cf\.", "compare"), (r"vs\.?(?=\s)", "versus"), (r"ca\.(?=\s)", "about"),
          (r"approx\.", "approximately"), (r"resp\.", "respectively"), (r"a\.\s?u\.", "arbitrary units"), (r"w\.\s?r\.\s?t\.", "with respect to"), (r"i\.\s?d\.", "inner diameter"), (r"o\.\s?d\.", "outer diameter"),
          (r"Dr\.", "Doctor"), (r"Prof\.", "Professor"), (r"No\.(?=\s*\d)", "number"), (r"[Cc]yt\.? c\b", "cytochrome C"), (r"equiv\b\.?", "equivalents"), (r"[Vv]an\s?['\u2019\u2018]?\s?t Hoff", "van tuh Hoff"), (r"br(?=, (?:s, )?\d+H\b)", "broad"), (r"s(?=, \d+H\b)", "singlet"), (r"d(?=, \d+H\b)", "doublet"), (r"t(?=, \d+H\b)", "triplet"), (r"q(?=, \d+H\b)", "quartet"), (r"m(?=, \d+H\b)", "multiplet"), (r"quint(?=, \d+H\b)", "quintet"), (r"H NMR\b", "proton N M R"), (r"P NMR\b", "phosphorus N M R"), (r"C NMR\b", "carbon N M R"), (r"H\ue000\+\ue001", "H plus "), (r"tech\.", "technical"), (r"g\.?\s?-?at(?:oms?)?\.", "gram atoms"), (r"m\.\s?p\.", "melting point"), (r"b\.\s?p\.", "boiling point"), (r"d\.c\.", "D C"), (r"a\.c\.", "A C"), (r"anhyd\.", "anhydrous"), (r"\(NH\ue002?4\ue003?\)(?:\ue002?\d\ue003?)?", "ammonium "), (r"e-mail\b", "e-mail"), (r"a\.\s?m\.", "A M"), (r"p\.\s?m\.", "P M")]
_REFS = [(r"(Supplementary\s+|Extended Data\s+)?(Figures?|Figs?\.?|FIGS?\.?)", "Figure"), (r"([Ee]quations?|[Ee]qs?\.?|[Ee]qns?\.?)", "Equation"), (r"(Tables?|TABLES?)", "Table"), (r"(Schemes?)", "Scheme"),
         (r"(Sections?|Secs?\.?|§)", "Section"), (r"(References?|[Rr]efs?\.?)", "reference"), (r"(Charts?)", "Chart"), (r"(Chapters?|Chaps?\.?)", "Chapter"), (r"(Appendix|App\.)", "Appendix")]
_YEAR = r"(?:19|20)\d\d[a-z]?"
_NAME = r"(?:(?:de|van|von|der|den|la|le|di|el|al)\s+)?[A-Z][\w'\u2019\u00c0-\u017f-]+"
AUTHOR_YEAR = re.compile(r"\s?[(\[](?:(?:see|see also|e\.\s?g\.,?|cf\.|for example,?|reviewed in|and references therein)\s+)*"
                         + _NAME + r"(?:,?\s+(?:et al\.?|(?:and|&)\s+" + _NAME + r")|(?:,\s+" + _NAME + r")*(?:,?\s+(?:and|&)\s+" + _NAME + r")?)?,?\s+" + _YEAR + r"(?:[,;:\s]+[^()\[\]]{0,260}?)?[)\]]")
BRACKETS = re.compile(r"\s?\[\s*\d{1,3}[a-z]?(?:\s*[,;\u2013\u2212-]\s*\d{1,3}[a-z]?)*\s*\](?:\s*[,\u2013\u2212-]\s*\[\s*\d{1,3}\s*\])*")
CONC = re.compile(r"\[((?:[A-Z][A-Za-z]{0,3}(?:%s[\da-z]{1,2}%s|%s\d?[+\u2212-]%s|\d)?){1,3})\](?:%s\s*(t|tot|total|b|bound|free|f|0|o|eq)\s*%s)?" % (SUB0, SUB1, SUP0, SUP1, SUB0, SUB1))
_CONC = {"t": "total", "tot": "total", "total": "total", "b": "bound", "bound": "bound", "free": "free", "f": "free", "0": "initial", "o": "initial", "eq": "equilibrium"}
PARENS = re.compile(r"\s\(\d{1,3}(?:\s*[,\u2013\u2212-]\s*\d{1,3})*\)(?=\s*[.,;:])")
_SEMI = re.compile(r"(I{1,3}|IV|VI{0,3})((?:[\u2212\u2013-](?:I{1,3}|IV|VI{0,3}))+)(?![\w\u2212\u2013-])")      # II-VI, III-V, I-III-VI
_ORBITAL = re.compile(r"([1-9])([SPDF])(?=[^\w\u2032']|$)")                               # the 1S and 1P levels
_ELEMENT = re.compile(r"(Si|Ge|Sn|Pb|Cd|Zn|Hg|Se|Te|Ag|Au|Cu|Pt|Pd|Ni|Fe|Mn|Ti|Zr|Cr|Cl|Br|Na|Li(?=[ -](?:ions?|metal|atoms?|salts?|batter|doped|rich|poor))|Cs|Rb|Mg|Ca|Sr|Ba|Al|Ga|Sb|Bi|Ir|Ru|Rh|Gd|Eu|Er|Yb|Nd)(?![\w(\[\u2019'\ue000\ue002])(?!\.\s?[A-Z]\.)")
_SHELL = re.compile(r"([1-7])([spdf])(?=[\s-]+(?:orbital|electron|state|band|level|character|derived|like|atomic|contribution|shell|lone)|[-\u2013](?:[1-7]?[spdf])\b)|([1-7])([pdf])(?![\w'\u2019])")
_MILLER = re.compile("[(\\[{\u27e8\u2329<](?:\\s?[-\u2212\u2013]?\\d[\u0305\u0304\u02c9\u00af]?){3}(?:\\s?[-\u2212\u2013]?\\d[\u0305\u0304\u02c9\u00af]?)?\\s?[)\\]}\u27e9\u232a>]")
_INDICES = re.compile(r"(?i)facet|crystal|surface|plane|reflection|lattice|slab")
_ISOTOPE = re.compile("(\\{)?\ue000(\\d{1,3})\ue001([A-Z][a-z]?)(?![a-z])(\\})?")
SELF = "\u2060"                                # stands after the letter a when it is a quantity, not the article
REFS_HEAD = re.compile(r"^(?:section\s+)?(?:(?:supporting|supplementary|additional|cited)\s+)?(?:[\d.]+\s*)?(references|bibliography|literature cited|notes and references|references and notes)\W*$", re.I)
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
    if re.fullmatch(r"[A-Z]\d+", short) and re.search(r"\d{3}|[,;]", long_) or len(re.findall(r"\d{3,}", long_)) > 1:
        return None                                  # a line of the references
    if long_.count("(") != long_.count(")") or long_.count("[") != long_.count("]"):
        return None                                  # only the end of a chemical name
    long_ = re.sub(r"[\u2010-\u2013\u2212]", "-", long_)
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
                   r"Published on Web|&copy;|10\.\d{4}/\S+ CCC|(?:orcid\.org|ORCID)\b|(?:Feature|Research|Review|Original|Full|Regular|Invited)\s+(?:Article|Paper|Letter)s?\s*$|(?:Article|Letter|Communication|Perspective|Review|Paper|Research)\s*$|Permission to make digital or hard copies)", re.I)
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
        self.boxed, self.gap = False, None

    def put(self, c, k):
        c = {"\u0131": "i", "\u00a8": "", "\u00b4": "", "\u0060": "", "\u02c6": "", "\u00b8": "", "\u02dc": "", "\u200b": "", "\u25a0": "", "\u25a1": "", "\u0305": " bar", "\u02b9": "\u2032", "\u02ba": "\u2033", "\x02": "-", "\ufffe": "-", "\u00ad": "-"}.get(c, c)
        if c and unicodedata.combining(c[0]):                  # an accent of its own: put it on the letter before, or leave it out
            one = unicodedata.normalize("NFC", self.s[-1] + c) if self.s else c
            if len(one) == 1:
                self.s[-1] = one
            return
        for q in c:
            self.s.append(q)
            self.m.append(k)

    @property
    def text(self):
        return "".join(self.s)


# ---- the notes and references at the foot of a column, and lists of references
_REF_START = re.compile(r"^\s*[\[(]?\d{1,3}(?:[\])]{1,2}|\.)\s*(?:\([a-z]\)\s*)?(?:(?:For|See|see|In)\b.{0,60}?)?[A-Z\u00c0-\u00de]")
_FOOT_START = re.compile(r"^\W{0,3}\s*(?:Authors? to whom|To whom correspondence|Address correspondence|Corresponding authors?\b|Correspondence (?:to|and)|Present address)|^\s*(?:[*\u2020\u2021\u00a7\u00b6#]|\d)\s?(?:Department|Laboratory|Institute?|Present|Center|School|Faculty)\b", re.I)
_INITIAL = re.compile(r"\b[A-Z]\.")
_VOLUME = re.compile(r"\d+\s*,\s*[A-Z]?\d+(?:[-\u2013]\d+)?\.?\s*\(?(?:18|19|20)\d\d|\b(?:18|19|20)\d\d\s*[,;]\s*\d+")


def _like_reference(t):
    return _VOLUME.search(t) is not None and (_INITIAL.search(t) is not None or "bid" in t) or len(_INITIAL.findall(t)) > 1 and re.search(r"\b(?:18|19|20)\d\d\b|\bet al\b", t) is not None


def _reference_block(t):
    """A piece of the reference list: names with initials, volumes and years, and hardly a word that makes a sentence."""
    t = LEVELS_.sub("", t)
    w = re.findall(r"[A-Za-z\u00c0-\u017f]{2,}", t)
    few = len(re.findall(r"\b(?:the|is|are|was|were|we|that|this|by|with|which|from|have|has|be|of|in|to|as|for|on)\b", t)) < .13 * len(w)
    names = len(re.findall(r"\b[A-Z]\.\s?(?:-?[A-Z]\.\s?)*(?:[Vv][ao]n |[Dd]e )?[A-Z][a-z\u00c0-\u017f]+|\b[A-Z][a-z\u00c0-\u017f]+,\s(?:[A-Z]\.\s?)+", t))
    return few and len(w) > 4 and (names > 2 and sum(q[0].isupper() for q in w) > .7 * len(w) or names > 1 and _VOLUME.search(t) is not None or names > 0 and len(w) < 60 and _VOLUME.search(t) is not None and re.search(r"(?:Phys|Rev|Lett|Chem|Soc|Mater|Nano|Sci|Appl|Opt|Acta|Struct|Cryst)\b\.?", t) is not None)


def _notes(pt, lines, ch):
    """The first characters of the lines that are references, below the text or as a list."""
    text = ["".join(ch[q.a:q.b]) for q in lines]
    body = body_size(pt)
    found, was = set(), False
    columns, cur = [], []
    for k, q in enumerate(lines):                    # runs of lines that go down the same column
        if cur and (q.y0 < lines[cur[-1]].y0 - 4 or abs(q.x0 - lines[cur[0]].x0) > .3 * pt.w):
            columns.append(cur)
            cur = []
        cur.append(k)
    for col in columns + [cur]:
        first = None
        for j, k in enumerate(col):
            if lines[k].y0 > .6 * pt.h and _FOOT_START.match(text[k]) and all(lines[m].size < 1.02 * body for m in col[j:]):
                first = j
                break
            if _REF_START.match(text[k]) and _like_reference(" ".join(text[m] for m in col[j:j + 4])):
                first = j
                break
        if first is None:
            was = False
            continue
        if was and first < 14 and _like_reference(" ".join(text[m] for m in col[:first + 1])) or first < 4 and _like_reference(" ".join(text[m] for m in col[:first + 1])):
            first = 0
        found |= {lines[k].a for k in col[first:]}
        was = True
    return found


_PLACE = re.compile(r"\b(?:Universit\w+|Department|Dept|Institut\w*|Laborator\w+|School|Cent(?:er|re)|College|Faculty|Division|Drive|Street|Road|Avenue|Box \d+|USA|U\.S\.A|United States|Germany|China|Netherlands|Switzerland|Belgium|France|Japan|Korea|Spain|Italy|United Kingdom|Present Address)\b|[\w.+-]+@[\w-]+\.\w+|orcid", re.I)


def _byline(t):
    """Names and addresses: nearly every word has a capital, and no sentence is made."""
    t = LEVELS_.sub("", t)
    w = re.findall(r"[A-Za-z\u00c0-\u017f][\w\u00c0-\u017f'\u2019-]*", t)
    if len(w) < 3 or len(t) > 2500:
        return False
    caps = sum(q[0].isupper() for q in w) / len(w)
    if caps > .8 and len(w) < 60 and re.search(r"[a-z][*\u2217\u2020\u2021]|\b[A-Z]\.\s?(?:[A-Z]\.\s?)*[A-Z][a-z]", t) and re.search(r"\band\b|,|&", t):
        return True
    return caps > .5 and (_PLACE.search(t) is not None or len(re.findall(r"\band\b|,|;|&", t)) > 1 and not re.search(r"\b(?:of|the|for|in|from|with|on|to)\b", t) or re.match(r"\W*[Bb][Yy]\s+[A-Z]", t) is not None)


BACK_HEAD = re.compile(r"^\W*(?:\d{1,2}[.)]?\s+)?(?:acknowledge?ments?|author(?:s\W?|)\s+(?:information|contributions?)|associated content|corresponding authors?|(?:competing|conflicts? of)\s+(?:financial\s+)?interests?|conflict of interest|additional information|"
                       r"(?:data|code)(?: and code)? availability|credit author\w*(?: statement)?.*|funding(?: sources?| information)?|notes|orcid|supporting information(?: available)?|supplementary (?:information|material)|electronic supplementary material|reprints and permissions?)\W*$", re.I)
_BACK_RUN = re.compile(r"\s*(?:Acknowledge?ments?\s*[.:\u2014-]|Supporting Information Available\s*[:.]|Electronic Supplementary Material\s*[:.]|(?:Author|Competing)\s+(?:Contributions?|Information|Interests?)\s*[:.]?\s+[A-Z]|Corresponding Authors?\b|\*?\w{0,2}\s*Supporting Information\s+(?:The|Additional|This)\b)")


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
    if scanned(pt):                                  # in a scan only numbers and charges can be raised or lowered
        for k in idx:
            if lev[k] and not (ch[k].isdigit() or ch[k] in "+\u2212-,"):
                lev[k] = 0
        run = []
        for k in idx + [None]:
            if k is not None and lev[k]:
                run.append(k)
                continue
            if run and (len(run) > 5 or run[0] == idx[0] or not ch[run[0] - 1].isalpha() and ch[run[0] - 1] not in ".,)]\"" or not any(ch[q].isdigit() or ch[q] in "+\u2212" for q in run)):
                for q in run:
                    lev[q] = 0
            run = []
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
    # long lines of the ordinary size below each other are a paragraph, also where a figure was thought to be
    rows = [[q.x0, q.y0, q.x1, q.y1, "".join(ch[q.a:q.b]), q.size, q.bold, q] for q in lines]
    running, running_t = running_rows(rows, body, pt.w), running_rows(rows, body, pt.w, 4)
    rough = scanned(pt)
    boxes = ix.boxes if ix else []
    if boxes:                                        # a text in a frame is read after the page around it, its title first
        in_box = lambda q: any(inside(r, q) for r in boxes)
        title = [q for q in lines if in_box(q) and BOX.match("".join(ch[q.a:q.b]))]
        lines = [q for q in lines if not in_box(q)] + title + [q for q in lines if in_box(q) and q not in title]
    notes = _notes(pt, lines, ch)
    if rough:                                        # formulas that the scanner made into letters
        for q in lines:
            t = "".join(ch[q.a:q.b]).strip()
            if q.a not in group and q.a not in notes and len(re.findall(r"[A-Za-z]{4,}", t)) == 0 and len(re.findall(r"[a-z]{3,}", t)) <= 1 and re.search(r"[=+\[\](){}|\\/<>~^]|\d", t) and q.x1 - q.x0 < .4 * pt.w and not re.fullmatch(r"[\d\s.,-]*", t) and \
                    not any(o is not q and o.x1 - o.x0 > .25 * pt.w and (o.y0 < q.y1 - 2 and o.y1 > q.y0 + 2 or 0 <= q.y0 - o.y0 < 1.35 * body and abs(o.x0 - q.x0) < 6) for o in lines):
                group[q.a] = ("s", round(q.y1))
    caption_end = None
    cur, prev = None, None                       # block, last full-size line
    capblk = capbox = capline = None             # the caption that is being read, and its place
    for ln in lines:
        t = "".join(LIGATURES.get(c, c) for c in ch[ln.a:ln.b]).strip()
        if not t:
            continue
        n_words = len(re.findall(r"[A-Za-z]{2,}", t))
        if re.search(r"(?:\. ?){6,}", t):               # a line of a table of contents
            continue
        if ln.a in notes:
            if cur is None or cur.kind != "ref":
                cur = _Block("ref")
                out.append(cur)
            cur.put(" ", ln.a)
            for k in range(ln.a, ln.b):
                cur.put(" " if ch[k].isspace() else LIGATURES.get(ch[k], ch[k]), k)
            prev, prev_x1, cur_size, left = ln, ln.x1, ln.size, ln.x0
            continue
        if cur is not None and cur.kind == "ref":
            cur, prev = None, None
        if BOX.match(t) and any(inside(r, ln) for r in boxes):
            cur = _Block("head")
            cur.boxed = True
            out.append(cur)
            for k in range(ln.a, ln.b):
                cur.put(". " if ch[k] == "|" else LIGATURES.get(ch[k], ch[k]), k)
            prev, prev_x1, cur_size, left = ln, ln.x1, ln.size, ln.x0
            continue
        if ix is not None and ix.page == 0 and re.match(r"\W{0,2}(?:Received|Submitted|Dated|\(?Dated)\b[^.]{4,90}(?:18|19|20)\d\d\W*$", t) and cur is not None and cur.kind == "text":
            cur = None                                 # the abstract begins below it
            continue
        if STAMP.match(t) and not (t[0].islower() and not re.match(r"http|doi|www|orcid|published online \d", t)) or ln.y1 - ln.y0 > 2.5 * max(ln.x1 - ln.x0, ln.size) and len(t) > 6 or (ln.x1 < pt.w * .035 or ln.x0 > pt.w * .965):      # stamps and text that runs up the side
            continue
        if (ln.y0 < pt.h * .085 or ln.y1 > pt.h * .925) and n_words <= 16 and EDGE.search(t) and not any(
                q is not ln and abs(q.x0 - ln.x0) < 3 and abs(q.size - ln.size) < .6 and .3 * ln.size < abs(q.y0 - ln.y0) < 1.7 * ln.size for q in lines):    # not a line of a paragraph
            continue
        if ix is not None and ix.page > 0 and ln.y1 < pt.h * .095 and n_words <= 14 and not t[0].islower() and not re.search(r"[.!?,;:]$", t) and not starts_caption(t, None, 0, 0, 0) and not re.match(r"\W*\d+\.", t) and \
                all(abs(q.y0 - ln.y0) < 6 or q.y0 > ln.y1 + .55 * body or q.x1 < ln.x0 and q.x1 - q.x0 < 40 for q in lines if q.y1 < pt.h * .16 and q.y0 > ln.y0 - 6) and not any(abs(h[3] + 6 - ln.y0) < 3 for h in heads):      # the running title of a scan, spelt differently on every page
            continue
        if ln.y1 < pt.h * .035 or ln.y0 > pt.h * .965 or (ln.y0 < pt.h * .085 or ln.y1 > pt.h * .925) and (
                re.sub(r"\d+", "#", t) in furniture or re.fullmatch(r"[\divxlc\s/|\u2013-]+", t)):
            continue
        if ln.a not in group and n_words <= 1 and any(c in _AXIS for c in t) and len(t) < 90 and re.search(r"[=\u2248\u221d\u2264\u2265\u2192]", t) and \
                (prev is None or ln.y0 > prev.y1 - .3 * body or ln.y1 < prev.y0) and not (cur and cur.kind != "eq" and prev and ln.x0 - prev.x1 < 8 and abs(ln.y1 - prev.y1) < 4):
            group[ln.a] = ("l", round(ln.y1))
        near_up = prev if prev is not None and cur is not None and cur.kind == "text" else None
        cap = starts_caption(t, near_up and (near_up.x0, near_up.y1, near_up.size, cur.text), ln.x0, ln.y0, ln.size, body)
        if not cap and capblk is not None and capline is not None and abs(caption_size - body) < .5 and ln.y0 > capline.y0 + 2 and len(capblk.s) > 40 and re.search(r"[.!?]\W*$", capblk.text) and (
                ln.y0 - capline.y1 > .75 * body or capline.x1 < capbox[2] - 1.5 * body and ln.x0 - capbox[0] > .6 * body and re.match(r"\W*[A-Z]", t) or
                capline.x1 < capbox[2] - 1.5 * body and abs(capline.x0 - capbox[0]) < 3 and re.match(r"[a-z]", t)):
            if cur is capblk:                          # the caption is over: the text goes on below it in letters of the same size
                cur = None
            capblk = None
        if not cap and capblk is not None and abs(ln.size - caption_size) < (.8 if abs(ln.size - body) > .4 else .5) and capbox[1] - 3 <= ln.y0 < capbox[3] + .95 * ln.size and ln.y1 > capbox[1] and capbox[0] - 5 <= ln.x0 <= capbox[2] + 9 and (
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
        if not cap and not more and any(inside(c[3], ln) and ln.a not in (running_t if c[0] == "Table" else running) and not (ix.page == 0 and ln.size > 1.12 * body and n_words > 4) for c in caps) and not (cur is not None and cur.kind == "caption" and ln.a - cur.m[-1] < 4 and abs(ln.size - caption_size) < .8):
            continue                               # words in figures and tables
        t_ = t.lstrip("\u25a0\u25a1\u25cf\u25aa\u25b6\u25bc ")
        head = next((h for h in heads if abs(h[3] + 6 - ln.y0) < 3 and (t_.startswith(h[1][:8]) or h[1].startswith(t[:8]) or t_[:12] in h[1])), None)
        if head is None and not cap and not more and n_words <= 12 and re.match(r"[A-Z\d][^=<>]*[a-z)\d]$", t_) and ln.x1 - ln.x0 < .8 * body * 50 and (cur is None or cur.kind != "eq" and finished(cur.text)) and \
                (prev is None or ln.y0 - prev.y1 > .35 * body or ln.y0 < prev.y0) and "(" not in t_[:2] and re.search(r"[A-Za-z]{4}", t_):
            nx = next((q for q in lines if q.a >= ln.b), None)      # a small title that no rule of the page made bold or large
            if nx is not None and abs(nx.size - body) < .6 and nx.x0 - ln.x0 < 2 * body and abs(ln.size - body) < 1.5 and 0 <= nx.y0 - ln.y1 + .5 * body < 1.6 * body and nx.x1 - ln.x1 > 6 * body and re.match(r"\W{0,2}[A-Z\d]", "".join(ch[nx.a:nx.b]).strip()):
                head = True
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
        kind = "caption" if cap else "head" if head and ln.size >= (.85 if _shouted(t) else .95) * body else "text"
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
        if kind == "text" and cur is not None and cur.kind == "text" and not same_row and 1.5 * body < ln.y0 - prev.y1 < 13 * body and abs(ln.x0 - left) < 2.2 * body and prev.x1 - prev.x0 < .62 * pt.w and \
                (not finished(cur.text) or cur.text.rstrip()[-1:] == ":") and len(cur.text) > (30 if ix is None or ix.page else 140) and not any(min(c[3][3], ln.y0) - max(c[3][1], prev.y1) > .4 * (ln.y0 - prev.y1) and c[3][0] < ln.x0 + 40 < c[3][2] for c in caps):
            hole = _Block("eq")                       # white between two lines of a sentence: a formula that has no letters
            hole.num, hole.gap = None, (float(prev.x0), float(prev.y1) + 1, float(max(prev.x1, ln.x1)), float(ln.y0) - 1, ln.a)
            out.append(hole)
            new = True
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
                if a_.isupper() and len(a_) > 1 or known is not None and len(a_) == 3 and len(b_) > 3 and known(a_) and known(b_) and not known(a_ + b_):
                    whole = False                      # "TEM-" + "based", "wet-" + "chemistry"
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
    for b in out:
        if b.kind == "text" and _reference_block(b.text):
            b.kind = "ref"
    out = _numbered(pt, out, lines, group)
    if boxes:
        for b in out:
            if b.m and any(r[0] <= pt.box[b.m[0], 0] <= r[2] and r[1] <= pt.box[b.m[0], 1] <= r[3] for r in boxes):
                b.boxed = True
    return [b for b in out if b.kind in ("eq", "ref") or len(re.findall(r"[A-Za-z]{2,}", b.text)) >= (2 if b.kind == "text" else 1)]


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
        self.scan, self._seen_words = False, {}     # does the text come from a scanner?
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
            if start and not maths:
                m = _SEMI.match(rest)
                if m and len(re.sub(r"[^IV]", "", m.group(0))) > 2:
                    put("-".join(W.number(str(_roman(x))) for x in re.findall(r"[IV]+", m.group(0))), p, p + m.end() - 1)
                    p += m.end()
                    continue
                m = _SHELL.match(rest)
                if m:
                    put(W.number(m.group(1) or m.group(3)) + " " + (m.group(2) or m.group(4)).upper(), p, p + 1)
                    p += 2
                    continue
                m = _ORBITAL.match(rest)
                if m:
                    put(W.number(m.group(1)) + " " + m.group(2), p, p + 1)
                    p += 2
                    continue
                if c == "a" and (re.match(r"a\s?[=<>\u2248\u221d\u2264\u2265\u226a\u226b\u223c]", rest) or re.search(r"\b(?:radius|diameter|length|constant|parameter|size|distance|edge)\s*,?\s$", s[:p]) and re.match(r"a(?:[,.;)]|\s(?:using|and|is|are|was|of|as|by)\b)", rest)):
                    put("A" + SELF, p, p)
                    p += 1
                    continue
            # ---- your own pronunciation
            m = self._own_word(s, p) if start else None
            if m:
                put(m[0], p, m[1])
                p = m[1]
                continue
            # ---- raised signs
            if not maths:
                m = _ISOTOPE.match(rest) if not (prev.isalnum() or prev in ".,)]\u201d" + SUP1 + SUB1) or prev == "}" else None
                if m and (m.group(3) in W.ELEMENTS):
                    el = "proton" if m.group(2) == "1" and m.group(3) == "H" else "deuterium" if m.group(2) == "2" and m.group(3) == "H" else W.ELEMENTS[m.group(3)] + " " + W.number(m.group(2))
                    put(el + ("-decoupled " if m.group(1) and m.group(4) else " " if m.group(4) or rest[m.end():m.end() + 1] == SUP0 else ""), p, p + m.end() - 1)
                    p += m.end()
                    continue
                m = re.match(r"\s?\((I{1,3}|IV|VI{0,3})(?:[/,]\s?(I{1,3}|IV|VI{0,3}))?\)", rest) if re.search(r"(?:[A-Z][a-z]?|[a-z]{3})$", s[:p]) else None
                if m and (re.search(r"(?i)(?:%s)$" % "|".join(W.ELEMENTS.values()), s[max(0, p - 20):p]) or re.search(r"(?<![A-Za-z])(?:%s)$" % "|".join(W.ELEMENTS), s[:p])):
                    put(" " + " ".join(W.number(str(_roman(x))) for x in m.groups() if x), p, p + m.end() - 1)
                    p += m.end()
                    continue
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
            m = _MILLER.match(rest) if c in "([{\u27e8\u2329<" and not maths else None
            if m and (c in "{\u27e8\u2329" or re.match(r"[\s-]*(?:(?:and|or|,|/)\s*[({\[]?[\d\u0305\u0304\u02c9 -]+[)}\]][\s-]*)*(?:\w+[- ](?:rich|terminated|like|type)[\s-]*)?(?:facet|surface|plane|face|reflection|direction|terminat|oriented|peak|crystal|lattice|texture|slab|Miller|side|diffraction)", rest[m.end():]) or
                      re.search(r"(?:facets?|surfaces?|planes?|faces?|reflections?|direction|the|and|or|%s)\s*[,/]?\s*$" % "|".join(W.ELEMENTS), s[max(0, p - 16):p]) and _INDICES.search(s)):
                bits = []
                for q in re.finditer(r"([-\u2212\u2013])?\s?(\d)\s?([\u0305\u0304\u02c9\u00af])?", m.group(0)):
                    bits.append(W.number(q.group(2)) + (" bar" if q.group(1) or q.group(3) else ""))
                put(" " + " ".join(bits) + " ", p, p + m.end() - 1)
                p += m.end()
                continue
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
            if c in "x\u00d7" and not maths and re.search(r"\d\s?$", s[:p]) and re.match(r"[x\u00d7]\s?\d{3}(?!\d*\s*\ue000)", rest) and re.search(r"\d{3}\s?$", s[:p]):     # 1024 x 1024 pixels
                put(" by ", p, p)
                p += 1
                continue
            if c == "\u00d7" and not maths and re.search(r"\d\s?(?:[numck]?m|\u00c5|\u00b0)\s*$", s[max(0, p - 12):p]) and re.match(r"\u00d7\s*[\d.]+\s?(?:[numck]?m|\u00c5|\u00b0)", rest):      # 2 nm x 4 nm
                put(" by ", p, p)
                p += 1
                continue
            m = re.match(r"d(\ue0002\ue001)?([A-Z])/d([A-Z])(\ue0002\ue001)?(?![\w])", rest) if c == "d" and start else None
            if m:                                      # dI/dV
                put(" D " + ("squared " if m.group(1) else "") + m.group(2) + " by D " + m.group(3) + (" squared" if m.group(4) else "") + " ", p, p + m.end() - 1)
                p += m.end()
                continue
            m = re.match(r"\((?:\d{1,3})(?:\s?[,\u2013-]\s?\d{1,3})+\)", rest) if c == "(" and not maths and opt["citations"] else None
            if m and re.search(r"[a-z][a-z)][.,]?\s$", s[:p]) and not re.search(r"(?i)\b(?:eqs?|equations?|figs?|figures?|steps?|reactions?|and|or|to|of|in|with|by|from|using|facets?|surfaces?|tables?|compounds?|samples?|curves?|entry|entries|numbers?|between|planes?|schemes?|parts?|cases?)\.?\s$", s[max(0, p - 14):p]):
                nn = [int(x) for x in re.findall(r"\d+", m.group(0))]
                if nn == sorted(set(nn)):              # (3, 4): the papers in the list at the end
                    p += m.end()
                    continue
            if c == ":" and re.match(r":\s?[A-Z][a-z]?(?![\w])", rest) and re.search(r"(?<![A-Za-z])[A-Z][a-z]?$", s[:p]):       # Cd:Se
                put(" to ", p, p)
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
            if c == "/" and not maths and re.search(r"(?<![\d.,])1$", s[:p]) and re.match(r"/\s?[A-Za-z\u0370-\u03ff]{1,2}(?=[\ue000\ue002\s,.;)]|$)", rest):      # 1/a2
                put(" over ", p, p)
                p += 1
                if rest[1:2] == "a":
                    put("A" + SELF, p, p)
                    p += 1
                continue
            if c.isdigit() and opt["citations"] and not maths and re.search(r"[a-z)\u201d][a-z)\u201d][.,]$", s[:p]) and not re.search(r"\b(?:[Ff]igs?|[Ee]qs?|[Nn]o|[Rr]efs?|ca|vs|[Vv]ol|pp?|[Ss]ec|approx|et al)\.$", s[:p]) and re.match(r"\d{1,4}(?:[\u2019'\u2018,.\u2013-]+\d{1,3})*(?=\s|$)", rest):
                p += re.match(r"\d{1,4}(?:[\u2019'\u2018,.\u2013-]+\d{1,3})*", rest).end()
                continue
            if start and not maths and c.isalpha():
                m = re.match(r"[A-Za-z]?[a-z]{10,}(?![\w-])", rest)
                parts = self._unglue(m.group(0)) if m else None
                if parts:                                  # a scan that lost its spaces
                    i = p
                    for w in parts:
                        put(("" if i == p else " ") + w, i, i + len(w) - 1)
                        i += len(w)
                    p = i
                    continue
            if start:
                got = self._references(rest) or self._plain(rest) or self._quantity(s, p) or self._chemical(rest) or self._abbreviation(rest) or self._letter(rest, maths)
                if got:
                    t, k = got
                    if k > 1 and re.match(r"\.\s[a-z]", rest[k:]) and re.search(r"(?:^|[^a-z])(?:m[Ll]|[cnmk]?m|hr|min|sec|g|mg|cc)$", rest[:k]):      # "5 ml. of", an old way to print it
                        k += 1
                    put(t, p, p + k - 1)
                    p += k
                    continue
            elif c.isdigit():
                m = re.match(r"\d+(?:\.\d+)?", rest)
                put(" " + W.number(m.group(0)) + (" " if re.match(r"[A-Z](?![a-z])", rest[m.end():]) else ""), p, p + m.end() - 1)
                p += m.end()
                continue
            # ---- signs
            if c in "-\u2212\u2013" and prev == SUB1 and re.match(r"[1-9][SPD](?![a-z])", rest[1:]):       # the 1S3/2-1Se transition
                put(", ", p, p)
                p += 1
                continue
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
            elif c == "\u2212":                       # some journals print it in place of a hyphen: electron-hole
                if maths:
                    t = " minus "
                elif re.search(r"[A-Za-z]{2}$|%s$" % SUB1, s[:p]) and re.match(r"[A-Za-z]{2}|\d-", rest[1:]) and not re.match(r"[A-Z]?[a-z]?\s?[=/]", rest[1:]):
                    t = "-"
                elif re.search(r"\d[a-z]?$", s[:p]) and re.match(r"[A-Z]{1,2}\d", rest[1:]):               # Figures S1-S3
                    t = " to "
                elif re.search(r"[A-Za-z]{3}$", s[:p]) and rest[1:2] == " " or (prev in " (,/" or not s[:p]) and FORMULA.match(rest[1:]):     # -CH2-, a bond and not a minus
                    t = " "
                else:
                    t = " minus "
                put(t, p, p)
            elif "\ue004" <= c <= "\uf8ff":         # a sign without a meaning of its own, nearly always a long dash
                put(", ", p, p)
            elif c == "/" and not maths and re.search(r"[A-Za-z]{2}\s?$", s[:p]) and re.match(r"/\s?(?:nm|cm|mm|mL|\u00b5L|\u03bcL|particle|QD|NC)(?![a-z])", rest):
                put(" per ", p, p)
            elif c == "/":
                put(" " if rest[1:2] == " " or prev == " " else " or " if re.search(r"\band$", s[:p]) else " to " if re.search(r"\d$", s[:p]) else ", ", p, p)
            elif c in "([{":
                put(", ", p, p)
            elif c in ")]}":
                put(", " if re.match(r"\s*[\w\u0370-\u03ff]", rest[1:]) else "", p, p)
            elif c in "\"\u201c\u201d\u2018\u00ab\u00bb*_^\\|":
                put(" " if c == "|" else "", p, p)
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
        m = re.search(r"([1357])\s?/\s?2(?!\d)", t)
        if m:                                          # 1S3/2
            return " ".join(q for q in (self._bits(t[:m.start()].strip(" ,")) if t[:m.start()].strip(" ,") else "", {"1": "one half", "3": "three halves", "5": "five halves", "7": "seven halves"}[m.group(1)], self._bits(t[m.end():].strip(" ,")) if t[m.end():].strip(" ,") else "") if q)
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
        if len(w) > 1 and w[-1] in ".,":                     # "in 1974." with a citation behind it
            w = w[-1]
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
            if len(w) == 1 and (w.isalpha() and w not in "aI" or re.search(r"/\s?a$", before)) and single or w in W.UNITS and single and re.search(r"(?:\d|per|/|\b(?:%s))\s*%s$" % (_UNIT, re.escape(w)), before):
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
        m = re.fullmatch(r"([1-9])\s*[/\u2044]\s*([2-9])", t)
        if m:                                          # x1/2
            return " to the " + {"12": "one half", "13": "one third", "23": "two thirds", "14": "one quarter", "34": "three quarters", "32": "three halves"}.get(m.group(1) + m.group(2), W.number(m.group(1)) + " over " + W.number(m.group(2))) + " "
        if t.isalpha() and len(t) > 1:                 # a name that stands high, not a power
            return ", " + (self._expand(t) or (t.lower() if len(t) > 2 and re.search("[aeiou]", t.lower()) else self._bits(t))) + ", "
        if re.fullmatch(r"[1-3]D", t):
            return ", " + W.number(t[0]) + " D, "
        if len(re.sub(r"\W", "", t)) > 2 and re.fullmatch(r"[A-Za-z]+\W{1,2}[A-Za-z0-9]+", t):       # "2D,crit"
            return ", " + ", ".join(re.findall(r"\w+", t)) + ", "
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
                return sup + name + ("s" if many and name != "Appendix" else "") + " " + re.sub(r"\bA\b", "A" + SELF, t), k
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

    def _unglue(self, w):
        """["prolate", "particles"] from "prolateparticles", when nothing else can be meant."""
        if w in self._seen_words:
            return self._seen_words[w]
        out = None
        if self.scan and self.known_word("nanometer") and not self.known_word(w) and not re.search(r"(?:ine|ate|ides?|yl|enes?|anes?|ones?|oxy|ols?|ic|acid|graphy|scop[yei]\w*|meters?|metry|ization|cryst\w*)$", w):
            small = {"of", "in", "to", "is", "as", "by", "at", "on", "an", "or", "be", "a", "the", "and", "for", "are", "was", "with", "from", "that", "this", "into", "were", "not", "has", "its"}
            best = {0: []}
            for j in range(1, len(w) + 1):
                for i in range(max(0, j - 18), j):
                    q = w[i:j].lower()
                    if i in best and (q in small or len(q) > 3 and self.known_word(q)) and (j not in best or len(best[i]) + 1 < len(best[j])):
                        best[j] = best[i] + [w[i:j]]
            q = best.get(len(w))
            if q and len(q) > 1 and (sum(len(x) >= 6 for x in q) >= 2 or any(x in small and len(x) > 1 for x in q[1:-1])):
                out = q
        self._seen_words[w] = out
        return out

    def _quantity(self, s, p):
        r = s[p:]
        m = QUANTITY.match(r)
        if not m:
            m = UNIT_RUN.match(r)                      # "in nm" or "cm-1" without a number
            if m and (m.group(1)[:3] not in W.ONLY_AFTER_NUMBER and re.match(r"[a-z\u00b5\u03bc][A-Za-z]|\u00c5|\u00b0C|MHz|GHz|THz", m.group(0)) and m.group(1) not in W.ONLY_AFTER_NUMBER | {"min", "bar", "cal"} or SUP0 in m.group(0) and re.match(r"(?:%s)%s" % (_UNIT, SUP0), r) or m.group(2) == "/" and len(m.group(0)) > 3
                      or re.fullmatch(r"(?:nm|cm|mm|\u00b5m|eV|K|\u00b0C|Hz|V|mV|mA)", m.group(0)) and re.search(r"(?:\(|\bin|/|per|\b(?:one|two|three|four|five|six|ten|few|several|a))[\s-]*$", s[:p])):
                if re.fullmatch(r"[A-Z]%s.*%s" % (SUP0, SUP1), m.group(0)) and not re.search(r"(?:\(|\bin|/|per)\s*$", s[:p]):
                    return None                        # "versus T-1" is the temperature
                t = self._units(m, not re.search(r"(?:/|\bper|\bone|\ba)[\s-]*$", s[:p]))
                if t.startswith("inverse ") and re.search(r"[a-z]{3,}\s+$", s[:p]) and not re.search(r"\b(?:in|the|of|to|and|or|with|as)\s+$", s[:p]):
                    t = "per " + self._units(m, False)[8:]                       # "eight atoms nm-2"
                return t, m.end()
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
        if re.match(r"\s?C(?![\w\ue000\ue002/])", r[k:]) and num.isdigit() and int(num) >= 40:             # "at 700 C"
            return t + " degrees Celsius", k + re.match(r"\s?C", r[k:]).end()
        q = re.match(r"\s*%s\s*[\u25e6o\u00b0]\s*%s\s?([CF])\b" % (SUP0, SUP1), r[k:])
        if q:
            return t + " degrees " + {"C": "Celsius", "F": "Fahrenheit"}[q.group(1)], k + q.end()
        q = re.match(r"\s?(?:\u00d7\s?)?g(?![\w])", r[k:]) if len(num.replace(",", "")) >= 4 or "\u00d7" in r[k:k + 3] else None
        if q and re.search(r"(?i)centrifug|spun|\brpm\b|pellet", s):                           # 8586 g is a force here
            return t + " G", k + q.end()
        q = re.match(r"([A-Z]{1,2})(?![\w])", r[k:])
        if q and re.search(r"[A-Z]{2,}[-\u2010]$", s[:p]):                                       # USM-1300S, an instrument
            return t + " " + " ".join(q.group(1)), k + q.end()
        q = re.match(r"[\s-]?A(?![\w])", r[k:])
        if q and re.search(r"(?i)diameter|crystallit|nanocryst|lattice|spacing|radius|\bsizes?\b|thick|resolution|bond length|wave ?length|cluster|optical density|amorphous carbon", s) and not re.search(r"(?i)current|volt|ampere|electrode", s):
            hy = r[k:k + 1] == "-" or re.match(r"\s+(?:in )?(?:diam|crystal|nano|cluster|particle|sample|radius|spacing|resolution|thick)", r[k + q.end():]) is not None and not re.match(r"\s+in", r[k + q.end():])
            return t + (" angstrom" if hy or one else " angstroms"), k + q.end()                    # scanners print A for the angstrom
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
        return t + (" " if r[k:k + 1].isalpha() else ""), k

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
                    out = "per " + name + W.unit_word(u, False) if len(parts) == 1 and pw in ("2", "3") else ("inverse " if len(parts) == 1 else "per ") + name + W.unit_word(u, many and len(parts) == 1)
                else:
                    out += " per " + name + W.unit_word(u, False)
            else:
                out += (" " if out else "") + name + W.unit_word(u, many and not out.strip() and not any(not q[1] for q in parts[i + 1:]) or many and i > 0 and not any(not q[1] for q in parts[i + 1:]) and not neg)
        return out

    def _chemical(self, r):
        if not self.opt["formulas"]:
            return None
        m = re.match(r"(N|O|H|Cl|Br|I)%s2%s(?=[\s-]*(?:atmosphere|gas|flow|flush|bubbl|purge|glove|adsorption|filled|overpressure|and vacuum|stream|\((?:l|g)\)|[,.;)]|and\b|was\b|for \d|$))" % (SUB0, SUB1), r)
        if m:
            return {"N": "nitrogen", "O": "oxygen", "H": "hydrogen", "Cl": "chlorine", "Br": "bromine", "I": "iodine"}[m.group(1)], m.end()
        m = re.match(r"([A-Z][a-z]?)%s(\d*[+\u2212\u2013-])%s" % (SUP0, SUP1), r)
        if m and m.group(1) in W.ELEMENTS:
            el = m.group(1)
            if m.group(2)[-1] != "+" and el in W.IDE:
                return W.IDE[el], m.end()
            return W.ELEMENTS[el] + self._raised("Cd", m.group(2)).rstrip(), m.end()
        m = re.match(r"([A-Z][a-z]?)\(([a-z]{3,16}(?:ate|ide|ine|thiol))\)(?:%s?\d%s?)?(?![\w(])" % (SUB0, SUB1), r)
        if m and m.group(1) in W.ELEMENTS:             # Cd(oleate)2
            return W.ELEMENTS[m.group(1)] + " " + m.group(2), m.end()
        m = re.match(r"([A-Z][a-z]?)\(OH\)(?:%s?\d%s?)?(?![\w(])" % (SUB0, SUB1), r)
        if m and m.group(1) in W.ELEMENTS:
            return W.ELEMENTS[m.group(1)] + " hydroxide", m.end()
        m = re.match(r"([A-Z][a-z]?)\(CH%s?3%s?\)%s?([23])%s?(?![\w(])" % (SUB0, SUB1, SUB0, SUB1), r) or re.match(r"Me%s?([23])%s?([A-Z][a-z])(?![\w(])" % (SUB0, SUB1), r)
        if m:
            el, k = (m.group(1), m.group(2)) if m.group(2).isdigit() else (m.group(2), m.group(1))
            if el in W.ELEMENTS:
                return {"2": "dimethyl ", "3": "trimethyl "}[k] + W.ELEMENTS[el], m.end()
        m = _ELEMENT.match(r)
        if m and m.group(1) in W.ELEMENTS and m.group(1) not in self.paper and m.group(1) not in KNOWN:
            q = re.match(r"\u2212(?![\w])", r[m.end():])
            if q and m.group(1) in W.IDE:                    # Br-
                return W.IDE[m.group(1)], m.end() + 1
            return W.ELEMENTS[m.group(1)], m.end()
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
        m2 = re.match(r"(Cd|Pb|Zn|Hg|Mn|Cu|Ag|Se|Te|Hf|Zr|Ga)(?=%s[a-z])" % SUB0, r)
        if m2 and m2.end() <= m.end():
            return W.ELEMENTS[m2.group(1)], m2.end()
        parts = re.findall(r"([A-Z][a-z]?)(\d*)", t)
        if re.search(r"\d", t) and re.search(SUB0, raw) and all(a in W.ELEMENTS for a, _ in parts):
            if max(int(b or 0) for _, b in parts) > 12 and all(a in ("Cd", "Zn", "Pb", "Hg", "Cu", "Ag", "Au", "In", "Ga", "S", "Se", "Te", "P", "As", "Cl", "Br", "I", "O") for a, _ in parts):
                return ", ".join(W.ELEMENTS[a] + (" " + W.number(b) if b else "") for a, b in parts), m.end()       # Cd68Se55Cl26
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
            if w + "s" in d and len(w) > 1:
                return _singular(d[w + "s"])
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
        elif re.match(r"[b-hj-z](?![\w'\u2019-]|\.\w)", r):
            return r[0].upper(), 1
        return None


_AFTER_PLURAL = re.compile(r"(?:each|at|and|has|have|had|can|could|may|will|would|appears?|confirms?|indicates?|shows?|corresponds?|suggests?|reveals?|remains?|gives?|yields?|does|do|did|must|should|might|not|only|also|or|for|in|is|are|was|were|with|to|of|after|under|from|by|on|as|than|per|away|apart|long|wide|thick|tall|deep|high|above|below|before|between|while|when|where|which|that|then|using|because|but|if|"
                           r"over|within|without|during|until|it|the|a|an|this|these|we|has|have|had|can|could|may|will|would|respectively|due|via|versus|vs|upon|since|so|both|corresponding|depending|along|across|into|through)$")


def _roman(x):
    v, out = dict(I=1, V=5, X=10), 0
    for a, b in zip(x, x[1:] + "I"):
        out += -v[a] if v[a] < v[b] and b != x[-1:] + "I" else v[a]
    return max(1, out)


_TWICE = re.compile(r"\b((?:[A-Za-z][\w-]* ){0,3}[A-Za-z][\w-]{4,}), \1(?:, (?=[a-z])|(?=[,. ]|$))")
_COUNTING = set("zero three seven eight thirty forty fifty sixty seventy eighty ninety eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty hundred thousand point".split())


def polish(t):
    t = re.sub(r"[\ue000-\ue003]", "", t)
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"(?<!sub )(?<!anel )(?<!anels )\b([Aa])n? (?=\u2063?([\w-]+))", lambda m: _article(m.group(1), m.group(2), m.group(0)), t)
    t = re.sub(r"\b([Ff]or|[Oo]f|[Aa]t|[Ww]ith|[Tt]o|[Uu]nder|[Ww]hen|than|as|[Bb]elow|[Aa]bove|[Uu]ntil) ((?:values of |sizes? |diameters? )?[A-Z](?: sub \w+)?) is (less than|greater than|at most|at least|much less|much greater)", lambda m: m.group(0) if m.group(1).lower() in ("when", "until") else m.group(1) + " " + m.group(2) + " " + m.group(3), t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r"\bequals, (?=[a-z])", "equals ", t)
    t = _TWICE.sub(lambda m: m.group(0) if m.group(1).split()[-1].lower() in _COUNTING else m.group(1) + (" " if m.group(0).endswith(" ") else ""), t)       # "indium chloride (InCl3)"
    t = re.sub(r"(?<=[a-z])-?(\d{1,2})-?(?=en[e-])|(?<=[a-z]-)(\d{1,2})(?=-)|(?<=[a-z]-)(\d)(?=-?[a-z]{3})", lambda m: ("-%s-" if m.group(1) else "%s") % W.number(m.group(1) or m.group(2) or m.group(3)), t)      # undec-10-ene
    t = re.sub(r"([,;:])(?:\s*[,;:])+", r"\1", t)
    t = re.sub(r"[,;:]\s*([.!?])", r"\1", t)
    t = re.sub(r"([.!?])(?:\s*[.,;:])+", r"\1", t)
    t = re.sub(r"^[\s,;:.)]+", "", t).replace(SELF, "")
    return re.sub(r"\s+", " ", t).strip()


def _article(a, nxt, old):
    """"an NC" became "an nanocrystal"."""
    if len(nxt) < 2 or not nxt[0].isalpha() or old.lower() == "a " and nxt[0].lower() not in "aeiou":
        return old
    if old.strip().lower() not in ("a", "an") or not nxt[0].isascii() or nxt.lower() in ("is", "and", "as", "in", "of", "or", "are", "at", "equals", "on", "increases", "if"):      # "where a is the radius"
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
def _main(reader, near):
    """The blocks of a neighbouring page that are read."""
    return _wanted(_ordered(blocks_of(*near, reader.furniture, reader.known_word), reader.opt), near[1], reader.opt, False)


def page_items(reader, pt, ix, following=None, preceding=None, in_references=False):
    """[dict(kind, a, b, say, pause)] for one page.

    following / preceding: (PageText, index) of the neighbouring pages: a sentence that runs
    over the page break is read whole, with the page on which it starts.
    An item can carry its own page (a caption that is read where the text mentions the figure).
    """
    page = ix.page if ix is not None else 0
    reader.scan = scanned(pt)
    raw = blocks_of(pt, ix, reader.furniture, reader.known_word)
    bl = _wanted(_ordered(raw, reader.opt), ix, reader.opt, in_references)
    cont = None
    first = next((b for b in bl if b.kind == "text" and not b.boxed), None)
    if preceding is not None and first is not None:
        last = next((b for b in reversed(_main(reader, preceding)) if b.kind == "text" and not b.boxed), None)
        if last is not None and _goes_on(last.text, first.text):
            cont = first                             # its first sentence was read with the page before
    lasttext = next((b for b in reversed(bl) if b.kind == "text" and not b.boxed), None)
    tail = ""
    if following is not None and lasttext is not None and not finished(lasttext.text):
        nx = next((b for b in _main(reader, following) if b.kind == "text" and not b.boxed), None)
        if nx is not None and _goes_on(lasttext.text, nx.text):
            sp = split_sentences(nx.text)
            tail = nx.text[:sp[0][1]] if sp else ""
            rest = [k for k in nx.m[:sp[0][1]]] if sp else []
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
            if re.search(r"\w@\w", part) or re.fullmatch(r"\s*(?:(?:https?://|doi)\S*\s*)?(?:OPEN(?: ACCESS)?)?\W*", LEVELS_.sub("", part)):
                continue
            if reader.opt["citations"]:
                part = _without_credit(re.sub(r"\[?S?\d{4}-\d{3}[\dXx]\(\d\d\)[\dA-Z-]+\]?", lambda m: " " * len(m.group(0)), part))
            if b.kind == "head" and _shouted(part):          # a heading in capitals is said as ordinary words
                part = re.sub(r"[A-Z]{2,}", lambda m: m.group(0) if m.group(0) in reader.paper or m.group(0) in KNOWN or re.match(r"s\b", part[m.end():]) else m.group(0).lower(), part)
                part = re.sub(r"(?<=[a-z\d] )A(?= [A-Za-z])", "a", part)
            t = polish("".join(x[0] for x in reader.say(part)))
            if len(re.findall(r"[A-Za-z]", t)) < 2:
                continue
            if b.kind == "head":
                t = re.sub(r"^((?:[A-Za-z-]+ point )*[a-z-]+)\s+(?=[A-Z])", lambda m: "Section " + m.group(1) + ". " if re.match(r"\s*\d", part) else m.group(0), t)
            if b.kind == "head":
                t = re.sub(r"^([IVX]+\. )([a-z])", lambda m: m.group(1) + m.group(2).upper(), t)
            if t[-1] not in ".!?,:;":
                t += "." if b.kind != "text" or n < len(spans) - 1 or finished(s) else ","
            ks = [k for k in b.m[a:e]]
            w = b.kind if b.kind != "text" else "paragraph" if n == len(spans) - 1 else "sentence"
            items.append(dict(kind=b.kind, a=min(ks), b=max(ks) + 1, say=t[0].upper() + t[1:], pause=PAUSE[w]))
            if b is lasttext and n == len(spans) - 1 and tail:
                items[-1]["on"] = [page + 1, min(rest), max(rest) + 1]        # where it goes on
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


def _shouted(t):
    c = re.findall(r"[A-Za-z]", t)
    return len(c) > 5 and sum(q.isupper() for q in c) > .8 * len(c)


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
        if t.rfind(SUB0, 0, m.start()) > t.rfind(SUB1, 0, m.start()):         # the index of 2P(h)
            return m.group(0)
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
            refs = not opt["references"] and bool(REFS_HEAD.match(b.text.strip()) or (ix is None or ix.page > 0) and BACK_HEAD.match(b.text.strip()))
        if refs or not opt["references"] and b.kind == "text" and (_BACK_RUN.match(b.text) or _byline(b.text) and not (ix is not None and ix.first and _same(ix.first, b.text)) and (ix is None or ix.page == 0 or _PLACE.search(b.text))):
            continue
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
    return any(REFS_HEAD.match(h[1].strip()) or ix.page > 0 and BACK_HEAD.match(h[1].strip()) for h in ix.heads[-1:])


def _goes_on(a, b):
    """Does the text b, at the top of the next page, continue a?"""
    if finished(a):
        return False
    return _begins_inside(b) or len(a) > 80 and re.search(r"[a-z,\u2013-]\s*$|\ue003\s*$", a) is not None and len(b) > 40


def _begins_inside(s):
    return s[:1].islower() or s[:1] in "([\u2212" or s[:1].isdigit()


def _ordered(bl, opt):
    """Captions wait until the paragraph around them has ended."""
    if not opt["references"]:
        bl = [b for b in bl if b.kind != "ref"]
    else:
        for b in bl:
            b.kind = "text" if b.kind == "ref" else b.kind
    out, wait = [], []
    for k, b in enumerate(bl):
        if b.kind == "caption":
            if opt["captions"] not in (False, "none"):
                wait.append(b)
            continue
        if b.kind == "text" and out and out[-1].kind == "text" and not finished(out[-1].text) and _begins_inside(b.text):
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
        if b.gap and reader.opt["equations"] != "skip":
            items.append(dict(kind="equation", a=b.gap[4], b=b.gap[4] + 1, say="An equation is shown here.", pause=PAUSE["equation"], full=None, box=b.gap[:4]))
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
    exact = mathspeak.speak(pt, idx) if idx and how not in ("announce", "skip") and not scanned(pt) else None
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
