"""Lines, columns, exact selection and tables, worked out from character boxes."""
from __future__ import annotations

import re

import numpy as np

LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl",
             "\ufb05": "st", "\ufb06": "st", "\u00ad": "-", "\u0002": "-", "\ufffe": "-", "\u00a0": " ", "\ufffd": ""}


class Line:
    __slots__ = ("a", "b", "x0", "y0", "x1", "y1", "size", "bold")

    def __init__(self, a, b, rect, size, bold):
        self.a, self.b, self.size, self.bold = a, b, size, bold
        self.x0, self.y0, self.x1, self.y1 = rect

    @property
    def h(self):
        return self.y1 - self.y0


def lines_of(pt):
    """Split the page's characters into visual lines (in reading order)."""
    if pt.lines is not None:
        return pt.lines
    out = []
    ch, bx, lo, sz = pt.chars, pt.box, pt.loose, pt.size
    n = len(ch)
    start = None
    ly0 = ly1 = lx1 = 0.0

    def close(end):
        nonlocal start
        if start is None:
            return
        idx = [k for k in range(start, end) if bx[k, 2] > bx[k, 0] and not ch[k].isspace()]
        if idx:
            b, l, s = bx[idx], lo[idx], sz[idx]
            ms = float(np.median(s)) if len(s) else 0
            near = np.abs(s - ms) <= .15 * max(ms, 1)
            y0, y1 = b[:, 1].min(), b[:, 3].max()
            if near.any():                                 # even height along the line
                h = l[near]
                okh = (h[:, 3] - h[:, 1]) < 2.2 * max(ms, 4)
                if okh.any():
                    y0, y1 = min(y0, h[okh, 1].min()), max(y1, h[okh, 3].max())
            out.append(Line(start, end, (float(b[:, 0].min()), float(y0), float(b[:, 2].max()), float(y1)),
                            ms, bool(pt.bold[idx].mean() > .6)))
        start = None

    for k in range(n):
        c = ch[k]
        if c in "\r\n":
            close(k)
            continue
        x0, y0, x1, y1 = bx[k]
        if x1 <= x0 or c.isspace():
            continue
        if start is not None:
            ov = min(ly1, y1) - max(ly0, y0)
            hh = max(sz[k], 4)
            if ov < -.35 * hh or x0 < lx1 - 2.2 * hh or x0 > lx1 + 6 * hh:
                close(k)
        if start is None:
            start, ly0, ly1, lx1 = k, y0, y1, x1
        else:
            if y1 - y0 > 1.5:
                ly0, ly1 = min(ly0, y0) if y0 > ly0 - hh else y0, max(ly1, y1) if y1 < ly1 + hh else y1
            lx1 = max(lx1, x1)
    close(n)
    pt.lines = out
    return out


def hit(pt, x, y, nearest=True):
    """Insertion position (0..n) closest to a point, or None."""
    x, y = pt.point_in(x, y)
    best, where = None, None
    for ln in lines_of(pt):
        dy = max(ln.y0 - y, 0, y - ln.y1)
        dx = max(ln.x0 - x, 0, x - ln.x1)
        if not nearest and (dy > 2 or dx > 4):
            continue
        d = dy * 3 + dx
        if dy == 0:
            d = dx * .6
        if best is None or d < best:
            best, where = d, ln
    if where is None:
        return None
    last = where.a
    for k in range(where.a, where.b):
        x0, _, x1, _ = pt.box[k]
        if x1 <= x0:
            continue
        if x < (x0 + x1) / 2:
            return k if last == where.a or pt.chars[k - 1] != " " or x > pt.box[k][0] else k
        last = k + 1
    return last


def over_text(pt, x, y):
    x, y = pt.point_in(x, y)
    return any(ln.y0 - 1 <= y <= ln.y1 + 1 and ln.x0 - 2 <= x <= ln.x1 + 2 for ln in lines_of(pt))


def word_at(pt, k):
    n = len(pt.chars)
    if not n:
        return 0, 0
    k = min(max(k, 0), n - 1)
    if pt.chars[k].isspace() and k:
        k -= 1
    ok = lambda c: c.isalnum() or c in "_'\u2019-" or ord(c) > 0x2000 and not c.isspace()
    if not ok(pt.chars[k]):
        return k, k + 1
    a = b = k
    while a > 0 and ok(pt.chars[a - 1]):
        a -= 1
    while b < n and ok(pt.chars[b]):
        b += 1
    return a, b


def paragraph_at(pt, k):
    ls = lines_of(pt)
    i = next((i for i, l in enumerate(ls) if l.a <= k <= l.b), None)
    if i is None:
        return word_at(pt, k)

    def joined(u, v):
        gap = v.y0 - u.y1
        return -.6 * u.h < gap < .55 * u.h and abs(u.size - v.size) < 1.2 and min(u.x1, v.x1) > max(u.x0, v.x0)
    a = b = i
    while a > 0 and joined(ls[a - 1], ls[a]):
        a -= 1
    while b + 1 < len(ls) and joined(ls[b], ls[b + 1]):
        b += 1
    return ls[a].a, ls[b].b


def sel_rects(pt, a, b):
    """One rectangle per line for characters a..b."""
    out = []
    for ln in lines_of(pt):
        s, e = max(a, ln.a), min(b, ln.b)
        if s >= e:
            continue
        idx = [k for k in range(s, e) if pt.box[k, 2] > pt.box[k, 0]]
        if not idx:
            continue
        out.append((float(pt.box[idx, 0].min()), ln.y0, float(pt.box[idx, 2].max()), ln.y1))
    return [pt.rect_out(r) for r in _merge_bands(out)]


def _merge_bands(rects):
    """Pieces of an equation become one band; ordinary lines stay separate."""
    out = []
    for r in rects:
        r = list(r)
        while True:
            for q in out[-12:]:
                ov = min(q[3], r[3]) - max(q[1], r[1])
                gap = max(q[0], r[0]) - min(q[2], r[2])
                if ov > .3 * min(q[3] - q[1], r[3] - r[1]) and gap < 60:
                    r = [min(q[0], r[0]), min(q[1], r[1]), max(q[2], r[2]), max(q[3], r[3])]
                    out.remove(q)
                    break
            else:
                break
        out.append(r)
    return [tuple(float(v) for v in r) for r in out]


_CONTROL = {"\x00": "(", "\x01": ")", "\x10": "(", "\x11": ")", "\x12": "(", "\x13": ")", "\x14": "[", "\x15": "]",
            "\x1a": "{", "\x1b": "}"}                       # big brackets of TeX's maths font


def clean_text(pt, a, b, join=True):
    """Selected words. Lines of a paragraph are joined and split words mended."""
    parts, prev = [], None
    body = body_size(pt)
    for ln in lines_of(pt):
        s, e = max(a, ln.a), min(b, ln.b)
        if s >= e:
            continue
        t = "".join(LIGATURES.get(c, _CONTROL.get(c, c)) for c in pt.chars[s:e]).strip("\r\n").rstrip()
        t = t.replace("\u00afh", "\u0127")
        if not t.strip():
            continue
        if prev is None:
            parts.append(t)
        elif not join:
            parts.append("\n" + t)
        else:
            p = parts[-1]
            ended = re.search(r"[.!?:]['\u201d)\]]?$", p)
            starts = re.match(r"[A-Z0-9\u2022\u2013(\[]", t)
            head = abs(ln.size - prev.size) > 1.4 and max(ln.size, prev.size) > body + 1
            gap = ln.y0 - prev.y1
            if re.match(r"[\u2022\u25aa\u25cf\u2023]", t) or head or (
                    ended and starts and (gap > .7 * prev.h or ln.x0 > prev.x0 + .8 * ln.size and gap > -prev.h)):
                parts.append("\n\n" + t if head or gap > .7 * prev.h else "\n" + t)
            elif re.search(r"[A-Za-z]-$", p) and t[:1].islower():
                parts[-1] = p[:-1]
                parts.append(t)
            else:
                parts.append(("" if p.endswith(" ") else " ") + t)
        prev = ln
    return re.sub(r"[ \t]{2,}", " ", "".join(parts))


# ------------------------------------------------------------------ exact picture of a selection
def shape_of(pt, a, b, pad=2.0):
    """The selected region as blocks for a picture that follows the text.

    Each block is (rect, holes): everything inside rect is kept, including
    fraction bars, roots and brackets, except the holes, which cover words on
    the first and last lines (or in a neighbouring column) that were not selected.
    """
    runs = []
    for ln in lines_of(pt):
        s, e = max(a, ln.a), min(b, ln.b)
        idx = [k for k in range(s, e) if pt.box[k, 2] > pt.box[k, 0] and not pt.chars[k].isspace()]
        if idx:
            bb = pt.box[idx]
            runs.append([float(bb[:, 0].min()), min(ln.y0, float(bb[:, 1].min())), float(bb[:, 2].max()),
                         max(ln.y1, float(bb[:, 3].max())), ln, len(idx)])
    if not runs:
        return []
    groups, cur = [], [runs[0]]
    for r in runs[1:]:
        ytop, ybot = min(q[1] for q in cur), max(q[3] for q in cur)
        left, right = min(q[0] for q in cur), max(q[2] for q in cur)
        up = r[3] < ybot - 4 * (r[4].size or 10) and (r[0] > right - 2 or r[2] < left + 2)
        if up:
            groups.append(cur)
            cur = [r]
        else:
            cur.append(r)
    groups.append(cur)
    out = []
    ch, bx = pt.chars, pt.box
    for g in groups:
        x0, y0 = min(r[0] for r in g), min(r[1] for r in g)
        x1, y1 = max(r[2] for r in g), max(r[3] for r in g)
        # the full column width is kept when the selection runs over several lines
        rect = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
        first, last = g[0], g[-1]
        inner0, inner1 = first[3] - 1, last[1] + 1
        holes = []
        for ln in lines_of(pt):
            if ln.y1 < rect[1] or ln.y0 > rect[3] or ln.x1 < rect[0] or ln.x0 > rect[2]:
                continue
            for s, e in ((ln.a, min(ln.b, a)), (max(ln.a, b), ln.b)):
                idx = [k for k in range(s, e) if bx[k, 2] > bx[k, 0] and not ch[k].isspace()]
                if not idx:
                    continue
                q = bx[idx]
                h = (float(q[:, 0].min()), float(q[:, 1].min()), float(q[:, 2].max()), float(q[:, 3].max()))
                if h[1] > inner0 and h[3] < inner1 and x0 - 1 <= h[0] and h[2] <= x1 + 1:
                    continue            # part of an equation in between, stored out of order
                hx1 = h[2] + .4
                nxt = [float(r[0]) for r in g if r[0] >= h[2] - 1 and r[1] < h[3] and r[3] > h[1]]
                if nxt:
                    hx1 = min(max(hx1, min(nxt) - 1.2), min(nxt))
                holes.append((h[0] - 1.2, h[1] - .8, hx1, h[3] + .8))
        out.append((pt.rect_out(rect), [pt.rect_out(h) for h in holes]))
    return out


# ------------------------------------------------------------------ columns
def column_at(pt, x, y=None):
    """(x0, x1) of the text column under x, for "fit column"."""
    if pt.turn:
        return 0, pt.pw
    body = body_size(pt)
    ls = [l for l in lines_of(pt) if abs(l.size - body) < 1.6 and l.x1 - l.x0 > pt.w * .18]
    if len(ls) < 3:
        ls = lines_of(pt)
    if not ls:
        return 0, pt.w
    near = [l for l in ls if l.x0 - 12 <= x <= l.x1 + 12]
    if not near:
        near = [min(ls, key=lambda l: min(abs(l.x0 - x), abs(l.x1 - x)))]
    if y is not None:
        near.sort(key=lambda l: abs((l.y0 + l.y1) / 2 - y))
        near = near[:14]
    w = np.median([l.x1 - l.x0 for l in near])
    keep = [l for l in near if l.x1 - l.x0 < w * 1.25] or near
    return min(l.x0 for l in keep), max(l.x1 for l in keep)


def body_size(pt):
    if not len(pt.size):
        return 10.0
    s = pt.size[(pt.size > 0)]
    if not len(s):
        return 10.0
    v, c = np.unique(np.round(s, 1), return_counts=True)
    return float(v[c.argmax()])


# ------------------------------------------------------------------ tables
def table(pt, rect):
    """Rows of cells for the characters inside rect."""
    x0, y0, x1, y1 = pt.rect_in(rect)
    words, cur = [], None
    ch, bx = pt.chars, pt.box
    for k in range(len(ch)):
        b = bx[k]
        inside = b[2] > b[0] and x0 <= (b[0] + b[2]) / 2 <= x1 and y0 <= (b[1] + b[3]) / 2 <= y1
        if ch[k].isspace():
            if cur:
                cur[5] = True
            continue
        if not inside:
            cur = None
            continue
        c = LIGATURES.get(ch[k], ch[k])
        sz = max(pt.size[k], 4)
        if cur and b[0] - cur[2] < .75 * sz and b[0] > cur[2] - 1.5 * sz and min(cur[3], b[3]) - max(cur[1], b[1]) > -.2 * sz:
            cur[4] += (" " if cur[5] else "") + c
            cur[2], cur[1], cur[3], cur[5] = max(cur[2], b[2]), min(cur[1], b[1]), max(cur[3], b[3]), False
        else:
            cur = [b[0], b[1], b[2], b[3], c, False, sz]
            words.append(cur)
    if not words:
        return []
    words.sort(key=lambda w: (w[1] + w[3]) / 2)
    rows = [[words[0]]]
    for w in words[1:]:
        ref = rows[-1]
        cy = np.mean([(q[1] + q[3]) / 2 for q in ref])
        if abs((w[1] + w[3]) / 2 - cy) < .55 * w[6]:
            ref.append(w)
        else:
            rows.append([w])
    # column gaps: x positions that no cell covers, ignoring rows with a single wide cell
    multi = [r for r in rows if len(r) > 1] or rows
    span = np.zeros(int(x1 - x0) * 2 + 4)
    for r in multi:
        for w in r:
            span[max(0, int((w[0] - x0) * 2)):int((w[2] - x0) * 2) + 1] += 1
    limit = max(0, int(.08 * len(multi)))
    cuts, k = [], 0
    while k < len(span):
        if span[k] <= limit:
            j = k
            while j < len(span) and span[j] <= limit:
                j += 1
            if k > 0 and j < len(span) and j - k >= 5:
                cuts.append(x0 + (k + j) / 4)
            k = j
        else:
            k += 1
    out = []
    for r in rows:
        cells = [""] * (len(cuts) + 1)
        for w in sorted(r, key=lambda w: w[0]):
            c = int(np.searchsorted(cuts, (w[0] + w[2]) / 2))
            cells[c] = (cells[c] + " " + w[4]).strip()
        out.append(cells)
    return out
