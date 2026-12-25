"""What changed between two versions of a PDF, word by word."""
from __future__ import annotations

import difflib
import re
import unicodedata

from . import science
from .textlayout import LIGATURES, lines_of, sel_rects

_SAME = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2010": "-", "\u2011": "-", "\u2212": "-", "\u2013": "-", "\u00a0": " "})
TOKEN = re.compile(r"[^\W_]+|[^\w\s]|_")


def words_of(pages):
    """pages: [PageText] -> ([word], [[(page, first, last character)]]), without running headers and page numbers."""
    furniture = set()
    for i in range(len(pages)):
        furniture |= science.furniture_of(pages[max(0, i - 2):i + 3])
    out, at = [], []
    open_word = False
    for i, pt in enumerate(pages):
        for ln in lines_of(pt):
            t = "".join(LIGATURES.get(c, c) if len(LIGATURES.get(c, c)) == 1 else c for c in pt.chars[ln.a:ln.b])
            s = t.strip()
            if not s or ln.y1 - ln.y0 > 2.5 * max(ln.x1 - ln.x0, ln.size) and len(s) > 4:
                continue
            if ln.y0 < pt.h * .085 or ln.y1 > pt.h * .925:
                if re.sub(r"\d+", "#", "".join(LIGATURES.get(c, c) for c in pt.chars[ln.a:ln.b]).strip()) in furniture or re.fullmatch(r"\W*(?:page\s*)?\d{1,4}(?:\s*(?:of|/)\s*\d+)?\W*", s, re.I):
                    continue
            if re.fullmatch(r"\d{1,4}", s) and ln.x1 < min(q.x0 for q in lines_of(pt) if q.x1 - q.x0 > 60) if any(q.x1 - q.x0 > 60 for q in lines_of(pt)) else False:
                continue                                       # line numbers of a manuscript
            for m in TOKEN.finditer(t.translate(_SAME).replace("\x02", "-").replace("\xad", "-").replace("\ufffe", "-")):
                w = unicodedata.normalize("NFKC", m.group(0))
                r = (i, ln.a + m.start(), ln.a + m.end())
                if open_word and w[0].isalpha():               # "nano-" and "crystal" on two lines
                    out[-2:] = [out[-2] + w]
                    at[-2:] = [at[-2] + at[-1] + [r]]
                    open_word = False
                    continue
                open_word = False
                out.append(w)
                at.append([r])
            if len(out) > 1 and out[-1] == "-" and out[-2].isalpha() and s[-1] in "-\x02\xad\u2010\ufffe":
                open_word = True
    return out, at


def _blocks(a, b, lo=0, hi=0, depth=0):
    """Matching stretches [(i, j, n)]: first by runs of words that occur once in both, then in the gaps between."""
    n = 5 if depth == 0 else 2
    if len(a) * len(b) < 250000 or depth > 2:
        m = difflib.SequenceMatcher(None, a, b, autojunk=len(a) * len(b) > 9000000)
        return [(lo + q.a, hi + q.b, q.size) for q in m.get_matching_blocks() if q.size]

    def once(x):
        d = {}
        for k in range(len(x) - n + 1):
            g = tuple(x[k:k + n])
            d[g] = -1 if g in d else k
        return {g: k for g, k in d.items() if k >= 0}
    da, db = once(a), once(b)
    pairs = sorted((k, db[g]) for g, k in da.items() if g in db)
    # the longest chain that goes forward in both
    import bisect
    tops, idx, back = [], [], [None] * len(pairs)
    for k, (_, j) in enumerate(pairs):
        p = bisect.bisect_left(tops, j)
        back[k] = idx[p - 1] if p else None
        if p == len(tops):
            tops.append(j)
            idx.append(k)
        else:
            tops[p], idx[p] = j, k
    chain, k = [], idx[-1] if idx else None
    while k is not None:
        chain.append(pairs[k])
        k = back[k]
    chain.reverse()
    if not chain:
        return _blocks(a, b, lo, hi, 3) if len(a) * len(b) < 9000000 else []
    out, i0, j0 = [], 0, 0
    for i, j in chain + [(len(a), len(b))]:
        if i < i0 or j < j0:
            continue
        end = i == len(a) and j == len(b)
        if (i, j) != (i0, j0):
            out += _blocks(a[i0:i], b[j0:j], lo + i0, hi + j0, depth + 1)
        if not end:
            e = 0
            while i + e < len(a) and j + e < len(b) and a[i + e] == b[j + e]:
                e += 1
            out.append((lo + i, hi + j, e))
            i0, j0 = i + e, j + e
    return out


def _show(w):
    t = " ".join(w)
    t = re.sub(r"\s+([,.;:!?)\]%])", r"\1", t)
    return re.sub(r"([(\[])\s+", r"\1", re.sub(r"\s*([-/'])\s*", r"\1", t))


def diff(old, new):
    """old, new: [PageText] -> [dict(kind, old, new, old_at, new_at)], kind: added, removed or changed."""
    (a, pa), (b, pb) = words_of(old), words_of(new)
    raw, i, j = [], 0, 0
    for x, y, n in _blocks(a, b) + [(len(a), len(b), 0)]:
        if x > i or y > j:
            raw.append([i, x, j, y])
        i, j = x + n, y + n
    out = []
    for r in raw:                                            # changes with one or two equal words between them are one change
        if out and r[0] - out[-1][1] <= 2 and r[2] - out[-1][3] <= 2:
            out[-1][1], out[-1][3] = r[1], r[3]
        else:
            out.append(r)
    res = []
    for i0, i1, j0, j1 in out:
        if "".join(a[i0:i1]).replace("-", "") == "".join(b[j0:j1]).replace("-", ""):
            continue                                         # only a line break or a hyphen moved
        near = lambda p, k: p[min(k, len(p) - 1)][0] if p else (0, 0, 0)
        res.append(dict(kind="added" if i0 == i1 else "removed" if j0 == j1 else "changed", old=_show(a[i0:i1]), new=_show(b[j0:j1]),
                        old_at=[r for q in pa[i0:i1] for r in q], new_at=[r for q in pb[j0:j1] for r in q],
                        old_page=near(pa, i0)[0], new_page=near(pb, j0)[0], before=_show(b[max(0, j0 - 6):j0]), old_near=near(pa, i0), new_near=near(pb, j0)))
    return res


def rects(pages, at):
    """{page: [rect]} for [(page, first, last character)]"""
    out, runs = {}, []
    for p, x, y in at:
        if runs and runs[-1][0] == p and 0 <= x - runs[-1][2] <= 3:
            runs[-1][2] = y
        else:
            runs.append([p, x, y])
    for p, x, y in runs:
        out.setdefault(p, []).extend(sel_rects(pages[p], x, y))
    return out


def rows(changes):
    n = {"added": "Added", "removed": "Removed", "changed": "Changed"}
    return [["No.", "Change", "Page in the old version", "Old text", "Page in the new version", "New text", "After the words"]] + [
        [k + 1, n[c["kind"]], c["old_page"] + 1, c["old"], c["new_page"] + 1, c["new"], c["before"]] for k, c in enumerate(changes)]
