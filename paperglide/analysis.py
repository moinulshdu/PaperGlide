"""Finds headings, figures, tables, equations and references in a paper."""
from __future__ import annotations

import re

import numpy as np

from .textlayout import LIGATURES, body_size, lines_of, scanned

CAPTION = re.compile(r"^\s*(Supplementary\s+|Extended Data\s+)?(Figure|Fig\.?|FIG\.?|FIGURE|Scheme|SCHEME|Chart|Table|TABLE|TAB\.?)\s*"
                     r"(S?\d+|[IVX]+)\s*([.:|\u2013\u2014-]|\s+[A-Z(]|$)")
EQNUM = re.compile(r"\(\s*((?:[A-Z]\.?|S)?\d{1,3}(?:\.\d{1,3})?[a-z]?)\s*\)\s*$")
MENTION = re.compile(r"(?P<fig>\b(?:Figures?|Figs?\.?|FIGS?\.?|Schemes?|Charts?)\s*(?P<fn>S?\d+))"
                     r"|(?P<tab>\bTables?\s*(?P<tn>S?\d+|[IVX]+\b))"
                     r"|(?P<eq>\b(?:Equations?|Eqs?\.?|Eqns?\.?)\s*\(?\s*(?P<en>S?\d{1,3}(?:\.\d+)?[a-z]?)\)?)"
                     r"|(?P<ref>\[(?P<rn>\d{1,3})(?:\s*[,\u2013-]\s*\d{1,3})*\])", re.S)
NUMBERED = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3}|[IVX]{1,5}|[A-H])[.)]?\s+[A-Z\u0391-\u03a9]")
BOX = re.compile(r"^\s*(?:Box|BOX)\s+\d+\b")
KNOWN = re.compile(r"^(abstract|introduction|background|theory|methods?|materials and methods|experimental( section| details)?|"
                   r"results( and discussion)?|discussion|conclusions?|summary|acknowledge?ments?|references|bibliography|"
                   r"supporting information|appendix.*)\s*$", re.I)
DOI = re.compile(r"\b10\.\d{4,9}/[^\s\"<>{}|\\^\[\]`]+", re.I)


LOOSE = re.compile(r"^\s*(Supplementary\s+)?(Figure|Fig\.?|FIG\.?|FIGURE|Scheme|Chart|Table|TABLE)\s+(S?\d+)(\s+)(?=\S+\s+\S)")          # "Figure 4 n:m ratio for", in letters of another size


def starts_caption(t, before, x0, y0, size, body=None):
    """"Fig. 4. Among several ..." can also be a line inside a paragraph. before: (x0, y1, size, text) of the line above."""
    m = CAPTION.match(t) or (LOOSE.match(t) if body and size < body - .4 else None)
    if m and before is not None:
        bx, by, bs, bt = before
        if body and abs(size - body) < .3 and abs(bs - size) < .3 and abs(bx - x0) < 22 and -.3 * size < y0 - by < .8 * size and not (m.lastindex > 3 and m.group(4).strip()[:1] in tuple(".:|\u2013\u2014-")):
            return None                                  # "Figure 2 (bottom panel) demonstrates" begins a sentence
        if abs(bx - x0) < 12 and abs(bs - size) < .4 and -.3 * size < y0 - by < .7 * size and not re.search(r"[.!?:]\W*\d*\s*$", bt):
            return None
    return m


class PageIndex:
    """What was found on one page (light enough to keep for every page)."""
    __slots__ = ("page", "heads", "caps", "eqs", "refs", "doi", "body", "first", "boxes", "maybe")

    def __init__(self, page):
        self.page, self.heads, self.caps, self.eqs, self.refs, self.maybe = page, [], [], [], [], []
        self.doi, self.body, self.first, self.boxes = None, 10.0, "", []


def _t(pt, ln):
    return "".join(LIGATURES.get(c, c) for c in pt.chars[ln.a:ln.b]).strip().lstrip("\u25a0\u25a1\u25cf\u25aa\u25b6\u25bc ")


def rows_of(pt):
    """Lines merged across small gaps, so "2.1   Heading" is one row."""
    out = []
    for ln in lines_of(pt):
        t = _t(pt, ln)
        if not t:
            continue
        if out:
            p = out[-1]
            if min(p[3], ln.y1) - max(p[1], ln.y0) > .6 * min(p[3] - p[1], ln.h) and -1 <= ln.x0 - p[2] < 3.2 * max(ln.size, 6):
                p[2], p[1], p[3] = max(p[2], ln.x1), min(p[1], ln.y0), max(p[3], ln.y1)
                p[4] += " " + t
                continue
        out.append([ln.x0, ln.y0, ln.x1, ln.y1, t, ln.size, ln.bold, ln])
    return out


BARE = re.compile(r"^\s*(\d{1,3})\s*(?=[A-Z\u00c0-\u00dd(][\w.\u2019'-]*[\s.])")


def index_page(eng, docid, i, count):
    pt = eng.text(docid, i)
    ix = PageIndex(i)
    if not len(pt.chars) or pt.turn:
        return ix
    body = ix.body = body_size(pt)
    rows = rows_of(pt)
    text = "".join(LIGATURES.get(c, c) for c in pt.chars)
    if i < 3:
        m = DOI.search(text)
        if m:
            ix.doi = m.group(0).rstrip(".,;)")
    if i == 0:
        big = sorted(rows, key=lambda r: -r[5])
        if big and big[0][5] > body * 1.15:
            top = big[0][5]
            ix.first = " ".join(r[4] for r in rows if abs(r[5] - top) < .6)[:220]
    graphics = None
    in_refs = False
    rough = scanned(pt)
    at = []
    for k, r in enumerate(rows):
        x0, y0, x1, y1, t, size, bold, ln = r
        short = len(t) < 110 and not t.endswith((",", ";"))
        # headings
        if short and pt.h * .04 < y0 < pt.h * .95 and re.search(r"[A-Za-z]{3}", t):
            num = NUMBERED.match(t)
            larger, known = size > body * (1.25 if rough else 1.12), KNOWN.match(re.sub(r"^[\dIVX.]+\s+", "", t))
            before = rows[k - 1] if k else None
            # "2.1. Binding motifs" in letters of the ordinary size, often italic: a short line of its own
            plain = num and "." in num.group(1) and num.group(1)[0].isdigit() and size > .93 * body and len(t) < 90 and x1 - x0 < pt.w * (.44 if before is not None and y0 - before[3] > .7 * body else .345) and not re.search(r"[.,;:]$|\d\s*%", t) and \
                re.search(r"[a-z]{3}", t) and (before is None or before[3] < y0 - .25 * body or before[1] > y0 or re.search(r"[.!?\])\d]$", before[4]))
            nx = rows[k + 1] if k + 1 < len(rows) else None
            if not num and nx and abs(nx[5] - size) < .3 and -.3 * size < nx[1] - y1 < .8 * size and abs(nx[0] - x0) < 14 and len(t) > 45 and nx[4][:1].islower():
                larger = False                               # the first line of a paragraph
            if not num and before and len(t) > 45 and abs(before[5] - size) < .3 and -.3 * size < y0 - before[3] < .8 * size and abs(before[0] - x0) < 14 and k - 1 not in at:
                larger = False                               # its last line
            # "FURTHER DEVELOPMENTS" in capitals, a little larger than the text: a title of its own
            letters = re.findall(r"[A-Za-z]", t)
            if not in_refs and i > 0 - (y0 > .2 * pt.h) and re.match(r"(?:[IVX]{1,4}|[A-Z])\.\s+[A-Z][A-Z ,:/-]{3,}[A-Z]$", t) and x1 - x0 < .45 * pt.w and size > .85 * body:
                known = larger = True                        # "II. EXPERIMENT" in letters of the size of the text
                num = num or re.match(r"(\S+)\.", t)
            capitals = len(letters) > 5 and sum(c.isupper() for c in letters) > .82 * len(letters) and (body * 1.03 < size < body * 1.6 or bold and size > .95 * body) and re.search(r"[A-Z]{4}", t) is not None and not re.search(r"\d", t) and \
                x1 - x0 < pt.w * .62 and (len(re.findall(r"[A-Za-z]{2,}", t)) > 1 or len(letters) > 8 or k - 1 in at) and i > 0
            if in_refs and num:
                larger = bold = plain = False
            if capitals or plain or (num and (larger or bold)) or (larger and size < body * 2.6 and i > 0 and len(t) > 3) or (known and (bold or larger or t.isupper())):
                if not CAPTION.match(t) and not re.search(r"[=<>\u222b\u2211]", t):
                    level = num.group(1).count(".") if num and num.group(1)[0].isdigit() else 0
                    ix.heads.append((level, t, i, max(0.0, y0 - 6), size))
                    at.append(k)
            if re.match(r"^(\d+\.?\s+)?(references|bibliography|literature cited|notes and references)\W*$", t, re.I):
                in_refs = True
        # captions
        q = rows[k - 1] if k else None
        if BOX.match(t):                                    # "Box 1 | Title" in a frame or on a tint
            if graphics is None:
                graphics = eng.graphics(docid, i)
            around = [b for b in graphics if b[0] - 1 <= x0 and b[1] - 1 <= y0 and b[2] + 1 >= x1 and b[3] + 1 >= y1 and .04 * pt.w * pt.h < (b[2] - b[0]) * (b[3] - b[1]) < .93 * pt.w * pt.h]
            if around:
                ix.boxes.append(tuple(float(v) for v in max(around, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))[:4]))
        m = starts_caption(t, q and (q[0], q[3], q[5], q[4]), x0, y0, size, body)
        if m:
            nxt = rows[k + 1] if k + 1 < len(rows) else None
            end = y1
            j = k + 1
            while j < len(rows) and rows[j][1] - end < .5 * size and rows[j][1] > y0 and abs(rows[j][5] - size) < .8 and rows[j][0] < x1 + 40:
                end, x1, x0 = rows[j][3], max(x1, rows[j][2]), min(x0, rows[j][0])
                j += 1
            if graphics is None:
                graphics = eng.graphics(docid, i)
            kind = "Table" if m.group(2).lower().startswith("tab") else (
                "Scheme" if m.group(2).lower().startswith("sch") else "Chart" if m.group(2).lower().startswith("cha") else "Figure")
            rect, px = _figure_rect(pt, rows, graphics, (x0, y0, x1, end), kind, body)
            if rect:
                ix.caps.append((kind, m.group(3), i, rect, " ".join(q[4] for q in rows[k:j])[:400], px))
        # equations
        m = EQNUM.search(t)
        if m and not CAPTION.match(t):
            r2 = _equation_rect(pt, rows, k, body)
            if r2:
                ix.eqs.append((m.group(1), i, r2))
        # references
        m = re.match(r"^\s*(?:\[(\d{1,3})\]|\((\d{1,3})\)|(\d{1,3})[.)])\s*\S", t)
        if m and (in_refs or m.group(1) or i > count * .55):
            y = y1
            j = k + 1
            while j < len(rows) and rows[j][1] - y < .8 * size and rows[j][1] > y0 and not re.match(r"^\s*[\[(]?\d{1,3}[\]).]", rows[j][4]) and j - k < 8:
                y, x1 = rows[j][3], max(x1, rows[j][2])
                j += 1
            ix.refs.append((next(g for g in m.groups() if g), i, (x0 - 3, y0 - 3, x1 + 3, y + 3), in_refs))
        # "17 A. Author" or a small raised 17 before the author: only a list when 1, 2, 3, ... follow each other (DocIndex.listed)
        m = BARE.match(t)
        if m:
            y, x2 = y1, x1
            j = k + 1
            while j < len(rows) and rows[j][1] - y < .8 * size and rows[j][1] > y0 and not BARE.match(rows[j][4]) and abs(rows[j][0] - x0) < 40 and j - k < 14:
                y, x2 = rows[j][3], max(x2, rows[j][2])
                j += 1
            ix.maybe.append((int(m[1]), i, (x0 - 3, y0 - 3, x2 + 3, y + 3)))
    # four or more lines in a row are a paragraph: on a page full of references the text around them looks large
    drop = set()
    for n in range(len(at)):
        m = n
        while m + 1 < len(at) and at[m + 1] == at[m] + 1 and abs(ix.heads[m + 1][4] - ix.heads[n][4]) < .3 and not NUMBERED.match(ix.heads[m + 1][1]):
            m += 1
        if m - n >= 3:
            drop |= set(range(n, m + 1))
    # a line that starts inside a sentence, or is a sentence of its own, is not a heading
    keep = []
    for n, h in enumerate(ix.heads):
        second = keep and keep[-1] == n - 1 and at[n] == at[n - 1] + 1 and abs(h[4] - ix.heads[n - 1][4]) < .3       # a title of two lines
        if n not in drop and (NUMBERED.match(h[1]) or second or not (h[1][0].islower() or h[1].endswith(".") and len(h[1]) > 40)):
            keep.append(n)
    ix.heads = [ix.heads[n] for n in keep]
    return ix


def _sizes(rows, body, w):
    """The size of the text on this page, and a larger one when part of the page (an experimental section) is set smaller."""
    seen = {}
    for r in rows:
        if body + .5 < r[5] < 1.2 * body and r[2] - r[0] > .27 * w and len(re.findall(r"[a-z]{2,}", r[4])) > 4:
            seen[round(r[5], 1)] = seen.get(round(r[5], 1), 0) + 1
    return [body] + [s for s, n in seen.items() if n > 5]


def running_rows(rows, body, w, more=2):
    """The first characters of rows that belong to a paragraph: long rows of the ordinary size with others right above or below."""
    sizes = _sizes(rows, body, w)
    fits = lambda r, d: any(abs(r[5] - s) < d for s in sizes)
    long = [r for r in rows if fits(r, .6) and r[2] - r[0] > .27 * w and len(re.findall(r"[A-Za-z]{2,}", r[4])) > 3]
    got = [r for r in long if sum(1 for o in long if o is not r and abs(o[0] - r[0]) < 14 and abs(o[1] - r[1]) < (1.5 * more + .3) * body) >= more]
    # the short last line of a paragraph, and one sentence that stands alone
    last = [r for r in rows if fits(r, .6) and re.search(r"[a-z)][.:]\W*\d*\s*$", r[4]) and any(abs(o[0] - r[0]) < 3 and 0 < r[1] - o[1] < 1.55 * body for o in got)]
    alone = [r for r in rows if more == 2 and abs(r[5] - body) < .3 and re.match(r"[A-Z][a-z]*\s.*[a-z]\.?\s*$", r[4]) and len(re.findall(r"\b(?:the|is|are|was|in|of|by|as|to)\b", r[4])) > 2 and r[2] - r[0] > .27 * w]
    return {r[7].a for r in got + last + alone}


def _wide(rows, body, x0, x1):
    """Rows of running text inside a column."""
    w = x1 - x0
    sizes = _sizes(rows, body, w)
    return [r for r in rows if any(abs(r[5] - s) < .9 for s in sizes) and r[2] - r[0] > .72 * w and len(r[4]) > w / body * 1.1]


def _figure_rect(pt, rows, graphics, cap, kind, body):
    cx0, cy0, cx1, cy1 = cap
    mid = pt.w / 2
    # is the caption in one column of a two-column page, or across the page?
    if cx1 < mid + 12 and cx0 < mid - 40:
        lim = (0, mid + 4)
    elif cx0 > mid - 12:
        lim = (mid - 4, pt.w)
    else:
        lim = (0, pt.w)
    two = any(r[2] < mid + 6 and r[2] - r[0] > .3 * pt.w for r in rows) and any(r[0] > mid - 6 and r[2] - r[0] > .3 * pt.w for r in rows)
    if not two:
        lim = (0, pt.w)
    top0 = min([b[1] for b in graphics if b[3] < cy0 + 2 and b[3] - b[1] > 8 and (b[2] - b[0] < pt.w * .98 or b[3] - b[1] < pt.h * .9)] + [pt.h * .05])
    # page headers, page numbers and text that runs up the side are not part of a figure
    rows = [r for r in rows if not (r[3] - r[1] > 2.5 * max(r[2] - r[0], r[5]) and len(r[4]) > 5 or r[2] < pt.w * .035 or r[0] > pt.w * .965 or r[1] < pt.h * .085 and r[3] < min(cy0 - 40, top0) and 5 < len(r[4]) < 90)]
    text_w = [r for r in rows if r[0] >= lim[0] - 2 and r[2] <= lim[1] + 2]
    col0 = min([r[0] for r in text_w] + [cx0])
    col1 = max([r[2] for r in text_w] + [cx1])
    solid = _wide(text_w, body, col0, col1)
    solid += [r for r in text_w if r[5] > body * 1.12 and NUMBERED.match(r[4]) and not re.search(r"\d\s+\d", r[4])]
    run = running_rows(rows, body, pt.w, 4 if kind == "Table" else 2)          # text in columns above or below something that is as wide as the page
    solid += [r for r in text_w if r[7].a in run and r not in solid]
    solid = [r for r in solid if not (r[1] >= cy0 - 1 and r[3] <= cy1 + 1)]
    g = [b for b in graphics if b[2] - b[0] < pt.w * .98 or b[3] - b[1] < pt.h * .9]
    g = [b for b in g if not (b[3] < pt.h * .07 and b[3] - b[1] < 20 and cy0 > pt.h * .12)]           # the bar and the label at the head of the page
    g = [b for b in g if (b[0] + b[2]) / 2 >= lim[0] and (b[0] + b[2]) / 2 <= lim[1]]
    if lim != (0, pt.w):
        # a rule across the page, or something that lies behind the paragraphs of the other column, is not part of a figure in this one
        other = [r for r in rows if (r[0] + r[2]) / 2 < lim[0] or (r[0] + r[2]) / 2 > lim[1]]
        beside = lambda b: sum(1 for r in other if abs(r[5] - body) < .9 and r[2] - r[0] > .28 * pt.w and len(re.findall(r"[A-Za-z]{2,}", r[4])) > 3 and r[1] > b[1] - 2 and r[3] < b[3] + 2)
        g = [b for b in g if b[0] >= lim[0] - 14 and b[2] <= lim[1] + 14 or b[3] - b[1] > 6 and beside(b) < 3]

    def collect(y0, y1):
        y0, y1 = max(0, y0), min(pt.h, y1)
        if y1 - y0 < 14:
            return None
        gi = [b for b in g if b[1] >= y0 - 6 and b[3] <= y1 + 6]
        ti = [r for r in rows if r[1] >= y0 - 1 and r[3] <= y1 + 1 and r[0] >= lim[0] - 2 and r[2] <= lim[1] + 8]
        if kind != "Table" and not gi:
            return None
        items = [b[:4] for b in gi] + [r[:4] for r in ti]
        if not items:
            return None
        x0, x1 = min(b[0] for b in items), max(b[2] for b in items)
        yy0, yy1 = min(b[1] for b in items), max(b[3] for b in items)
        if (x1 - x0) * (yy1 - yy0) < 900:
            return None
        big = max((b for b in gi if b[4] and b[5]), key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), default=None)
        px = 0
        if big and (big[2] - big[0]) * (big[3] - big[1]) > .6 * (x1 - x0) * (yy1 - yy0):
            px = big[5] / max(1.0, big[2] - big[0]) * 72          # the picture's own resolution in dpi
        return (max(0, x0 - 4), max(y0 if y0 > cy0 else 0, yy0 - 4), min(pt.w, x1 + 4), min(pt.h, yy1 + 4)), px

    above = max([r[3] for r in solid if r[3] <= cy0 + 1] + [c for c in [pt.h * .03]])
    below = min([r[1] for r in solid if r[1] >= cy1 - 1] + [pt.h * .95])
    order = [(cy1 + .5, below), (above, cy0 - .5)] if kind == "Table" else [(above, cy0 - .5), (cy1 + .5, below)]
    for y0, y1 in order:
        got = collect(y0, y1)
        if got:
            return got
    return None, 0


def _equation_rect(pt, rows, k, body):
    x0, y0, x1, y1, t, size, _, ln = rows[k]
    mid = pt.w / 2
    solo = EQNUM.fullmatch(t.strip()) is not None
    if not solo and (len(t) > 90 or not re.search(r"[=<>\u2248\u221d\u2264\u2265\u222b\u2211\u2192\u21cc+]", t)):
        return None
    lim = (0, mid + 4) if x1 < mid + 12 else ((mid - 4, pt.w) if x0 > mid + 20 or ln.x0 > mid - 4 else (0, pt.w))
    col = [r for r in rows if r[0] >= lim[0] - 2 and r[2] <= lim[1] + 12]
    if not col:
        return None
    cx0, cx1 = min(r[0] for r in col), max(r[2] for r in col)
    if x1 < cx1 - .18 * (cx1 - cx0):                # equation numbers sit at the right edge of the column
        return None
    words = lambda r: len(re.findall(r"[A-Za-z]{2,}", r[4])) >= 3 or (
        abs(r[5] - body) < .9 and r[0] < cx0 + 14 and re.fullmatch(r"[A-Za-z][A-Za-z ,.;:'()-]{3,}", r[4]))
    text = [r for r in col if words(r) and r is not rows[k]]
    cy = (y0 + y1) / 2
    top = max([r[3] for r in text if (r[1] + r[3]) / 2 < cy - 2] + [cy - 60])
    bot = min([r[1] for r in text if (r[1] + r[3]) / 2 > cy + 2] + [cy + 60])
    part = [r for r in col if (r[1] + r[3]) / 2 > top - 2 and (r[1] + r[3]) / 2 < bot + 2 and r not in text]
    # only what hangs together with the numbered line (not a page number further down)
    a, b, grown = y0, y1, True
    while grown:
        grown = False
        for r in part:
            if r[1] < b + .9 * body and r[3] > a - .9 * body and (r[1] < a - .1 or r[3] > b + .1):
                a, b, grown = min(a, r[1]), max(b, r[3]), True
    part = [r for r in part if r[1] >= a - .2 and r[3] <= b + .2]
    if not any(re.search(r"[=<>\u2248\u221d\u2264\u2265\u222b\u2211\u2192\u21cc]", r[4]) for r in part):
        return None
    a, b = min(r[1] for r in part), max(r[3] for r in part)
    return (max(0, min(r[0] for r in part) - 5), max(top - 1, a - 5), max(r[2] for r in part) + 3, min(bot + 1, b + 5))


class DocIndex:
    """The whole document: contents, figures, equations and references."""

    def __init__(self):
        self.pages = {}
        self.done = False

    def add(self, ix):
        self.pages[ix.page] = ix

    def _all(self, name):
        return [x for p in sorted(self.pages) for x in getattr(self.pages[p], name)]

    def listed(self):
        """References that begin with a bare number: {number: (page, rect)}. The longest row of 1, 2, 3, ... (one may be missing)."""
        if self._listed[0] != len(self.pages):
            l, best = self._all("maybe"), []
            for s in [k for k, q in enumerate(l) if q[0] == 1][:12]:
                c, now = [], 0
                for q in l[s:]:
                    if q[0] == now + 1 or q[0] == now + 2 and len(c) > 4:
                        c.append(q)
                        now = q[0]
                if len(c) > len(best):
                    best = c
            self._listed = (len(self.pages), {q[0]: (q[1], q[2]) for q in best})
        return self._listed[1]

    _listed = (-1, {})

    @property
    def figures(self):
        seen, out = set(), []
        for c in self._all("caps"):
            if (c[0], c[1]) not in seen:
                seen.add((c[0], c[1]))
                out.append(c)
        return out

    @property
    def equations(self):
        seen, out = set(), []
        for e in self._all("eqs"):
            if e[0] not in seen:
                seen.add(e[0])
                out.append(e)
        return out

    def headings(self):
        heads = self._all("heads")
        if not heads:
            return []
        counts = {}
        for h in heads:
            counts[h[1].lower()] = counts.get(h[1].lower(), 0) + 1
        heads = [h for h in heads if counts[h[1].lower()] < 3]              # running page headers
        if len(heads) > 400:
            heads = [h for h in heads if NUMBERED.match(h[1])]
        out = []
        for h in heads:                                                     # a title of two or three lines is one entry
            if out and out[-1][2] == h[2] and abs(out[-1][5] - h[4]) < .3 and 0 < h[3] - out[-1][4] < 1.7 * h[4] and not NUMBERED.match(h[1]) and not KNOWN.match(h[1]):
                out[-1][1] += " " + h[1]
                out[-1][4] = h[3]
            else:
                out.append([h[0], h[1], h[2], h[3], h[3], h[4]])
        return [tuple(h[:4]) for h in out]

    @property
    def doi(self):
        return next((p.doi for _, p in sorted(self.pages.items()) if p.doi), None)

    @property
    def title(self):
        return self.pages[0].first if 0 in self.pages else ""

    def find(self, kind, num):
        """(page, rect) of a mentioned item, or None."""
        num = num.strip()
        if kind == "fig":
            return next(((c[2], c[3]) for c in self.figures if c[0] != "Table" and c[1] == num), None)
        if kind == "tab":
            return next(((c[2], c[3]) for c in self.figures if c[0] == "Table" and c[1] == num), None)
        if kind == "eq":
            hit = next((e for e in self.equations if e[0] == num), None) or \
                next((e for e in self.equations if e[0].rstrip("abcdefg") == num.rstrip("abcdefg")), None)
            return (hit[1], hit[2]) if hit else None
        refs = [r for r in self._all("refs") if r[0] == num]
        more = self.listed()
        if len(more) > max(7, len({r[0] for r in self._all("refs")})) and not any(r[3] for r in refs) and str(num).isdigit():
            return more.get(int(num))
        refs.sort(key=lambda r: (not r[3], -r[1]))
        return (refs[0][1], refs[0][2]) if refs else None


def mentions(pt):
    """[(start, end, kind, number)] for "Fig. 2", "Eq. (3)", "Table 1" and "[12]" on a page."""
    out = []
    for m in MENTION.finditer(pt.text):
        if CAPTION.match(pt.text[max(0, pt.text.rfind("\n", 0, m.start()) + 1):m.end() + 3]) and m.group("fig") is not None \
                and pt.text[max(0, m.start() - 1)] in "\r\n":
            continue
        for k, g in (("fig", "fn"), ("tab", "tn"), ("eq", "en"), ("ref", "rn")):
            if m.group(k):
                out.append((m.start(), m.end(), k, m.group(g)))
    return out


def bibtex_offline(meta, doi, title, year=None):
    """A BibTeX entry from what the PDF itself says."""
    authors = re.sub(r"\s*[;,]\s*(?=\S+\s)", " and ", meta.get("Author", "").strip())
    m = re.search(r"(19|20)\d\d", meta.get("CreationDate", ""))
    year = year or (m.group(0) if m else "")
    title = (meta.get("Title") or "").strip() or title or "Untitled"
    first = re.sub(r"\W", "", (authors.split(" and ")[0].split() or ["paper"])[-1]) or "paper"
    word = re.sub(r"\W", "", (title.split() or ["x"])[0])
    rows = [("title", title), ("author", authors), ("year", year), ("doi", doi or "")]
    return "@article{%s%s%s,\n%s\n}" % (first.lower(), year, word.lower(),
                                        ",\n".join("  %s = {%s}" % r for r in rows if r[1]))
