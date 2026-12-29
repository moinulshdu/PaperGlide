"""Printing without a window: which pages, how they lie on the sheets, and a PDF of those sheets."""
from __future__ import annotations

import math
import re

import numpy as np

from . import saver
from . import textlayout as T

PAPERS = (("Letter", 612, 792), ("A4", 595.28, 841.89), ("Legal", 612, 1008), ("Tabloid", 792, 1224), ("A3", 841.89, 1190.55), ("A5", 419.53, 595.28))
GRID = {1: (1, 1), 2: (2, 1), 4: (2, 2), 6: (3, 2), 9: (3, 3)}
DEFAULT = dict(to="", sides="one", color=True, paper="Letter", turn="auto", per=1, size="fit", percent=100, markup=True, refs=True, trim=False, collate=True)
GAP = 10.0


def parse_pages(t, n):
    """"1-8, 11" -> [0..7, 10]; ValueError with a sentence when it cannot be read."""
    out = []
    for q in re.split(r"[,;\s]+", re.sub(r"\s*[-\u2013\u2212]\s*", "-", t.strip())):
        if not q:
            continue
        m = re.fullmatch(r"(\d+)?(-)?(\d+)?", q)
        if not m or not (m[1] or m[3]):
            raise ValueError("Write pages like 1-8, 11")
        a = int(m[1] or 1)
        b = int(m[3]) if m[3] else n if m[2] else a
        if a < 1 or b > n or a > b:
            raise ValueError("This PDF has the pages 1 to %d" % n)
        out += range(a - 1, b)
    if not out:
        raise ValueError("Write pages like 1-8, 11")
    return list(dict.fromkeys(out))


def reference_pages(e, did, index, n):
    """Pages that hold nothing but the list of references."""
    more = index.listed()
    rects = {}
    if len(more) > 7:
        for p, r in more.values():
            rects.setdefault(p, []).append(r)
    else:
        for r in index._all("refs"):
            if r[3] or r[1] >= n * .5:
                rects.setdefault(r[1], []).append(r[2])
    if not rects:
        return []
    out = []
    for p in sorted(rects):
        if len(rects[p]) < 6 or p < n * .3:
            continue
        pt = e.text(did, p)
        l = [q for q in T.lines_of(pt) if q.x1 - q.x0 > .12 * pt.w and pt.h * .07 < q.y0 < pt.h * .93 and len(re.findall(r"[A-Za-z]{2,}", pt.text[q.a:q.b])) > 3]
        inside = [k for k, q in enumerate(l) if any(r[0] - 4 <= (q.x0 + q.x1) / 2 <= r[2] + 60 and r[1] - 1 <= (q.y0 + q.y1) / 2 <= r[3] + 1 for r in rects[p])]
        if not inside:
            continue
        # In reading order: before the first entry stands the end of the last one from the page before, or other text; between entries stand entries.
        going = p - 1 in rects and len(rects[p - 1]) > 1
        head = re.search(r"^\W*(?:\d+\.?\s+)?(?:references|bibliography|literature cited|notes and references)\W*$", pt.text, re.I | re.M)
        if head and any(q.a < head.start() for q in l):          # the list begins here, below the end of the text
            continue
        if inside[0] <= (9 if going else 0) and len(l) - 1 - inside[-1] <= 5 and len(inside) > .72 * len(l):
            out.append(p)
    return out


def ink_box(im, w, h):
    """The part of a page that is printed, in page points. Small text that runs up the edge ("Downloaded via…") does not count."""
    a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 4].reshape(im.height(), im.width(), 4)[..., :3].min(2) < 205
    H, W = a.shape
    cols = a.any(0)
    if not cols.any():
        return None
    x = np.nonzero(cols)[0]
    cut = np.nonzero(np.diff(x) > max(2, .008 * W))[0]
    groups = [(int(q[0]), int(q[-1]) + 1) for q in np.split(x, cut + 1)]
    while len(groups) > 1 and groups[0][1] - groups[0][0] < .035 * W and groups[0][1] < .1 * W:
        groups.pop(0)
    while len(groups) > 1 and groups[-1][1] - groups[-1][0] < .035 * W and groups[-1][0] > .9 * W:
        groups.pop()
    x0, x1 = groups[0][0], groups[-1][1]
    y = np.nonzero(a[:, x0:x1].any(1))[0]
    return x0 * w / W, float(y[0]) * h / H, x1 * w / W, float(y[-1] + 1) * h / H


def common_crop(boxes, size, pad=7.0):
    """One crop for all pages, so that the letters stay equally large. boxes: [(x0, y0, x1, y1) or None]"""
    b = [q for q in boxes if q]
    w, h = size
    if not b:
        return 0.0, 0.0, w, h
    return max(0.0, min(q[0] for q in b) - pad), max(0.0, min(q[1] for q in b) - pad), min(w, max(q[2] for q in b) + pad), min(h, max(q[3] for q in b) + pad)


def sheets(pages, crops, o, margin=12.0):
    """[(sheet width, sheet height, [(page, crop, (x, y, w, h), quarter turn)])] in points.

    crops: {page: (x0, y0, x1, y1)}. The sheet stands upright or lies; the printer turns it when it has to."""
    pw, ph = next((q[1], q[2]) for q in PAPERS if q[0] == o["paper"]) if any(q[0] == o["paper"] for q in PAPERS) else o["paper_size"]
    per = int(o["per"])
    c, r = GRID[per]
    out = []
    for k in range(0, len(pages), per):
        part = pages[k:k + per]
        size = lambda i: (crops[i][2] - crops[i][0], crops[i][3] - crops[i][1])

        def lay(w, h):
            cc, rr = (c, r) if (w > h) == (c > r) or c == r else (r, c)
            gap = GAP if per > 1 else 0
            cw, ch = (w - 2 * margin - gap * (cc - 1)) / cc, (h - 2 * margin - gap * (rr - 1)) / rr
            s = min(min(cw / size(i)[0], ch / size(i)[1]) for i in part)
            return s, cc, cw, ch
        up, side = (pw, ph), (ph, pw)
        w, h = up if o["turn"] == "portrait" else side if o["turn"] == "landscape" else max((up, side), key=lambda q: round(lay(*q)[0], 3))
        s, cc, cw, ch = lay(w, h)
        if per == 1 and o["size"] != "fit":
            s = 1.0 if o["size"] == "actual" else o["percent"] / 100
        cells = []
        for n, i in enumerate(part):
            a, b = size(i)
            x = margin + (n % cc) * (cw + GAP) + (cw - a * s) / 2
            y = margin + (n // cc) * (ch + GAP) + (ch - b * s) / 2
            cells.append((i, crops[i], (x, y, a * s, b * s)))
        out.append((w, h, cells))
    return out


def write_pdf(src, dst, layout, password=None):
    """The sheets as a PDF in which text stays text. src: the PDF as it is printed (markup included or not)."""
    import pikepdf
    with saver.open_pdf(src, password) as pdf, pikepdf.new() as out:
        try:
            pdf.generate_appearance_streams()
        except Exception:
            pass
        pdf.flatten_annotations("print")
        forms = {}
        for w, h, cells in layout:
            page = out.add_blank_page(page_size=(w, h))
            body, res = [], pikepdf.Dictionary()
            for i, crop, (x, y, cw, ch) in cells:
                p = pdf.pages[i]
                m, vw, vh = saver.page_matrix(p)                 # what is seen, in points from the upper left corner, comes from the page through this
                if i not in forms:
                    box = p.obj.get("/MediaBox")
                    mb = [float(v) for v in saver._inherited(p.obj, "/MediaBox", [0, 0, 612, 792])] if box is None else [float(v) for v in box]
                    q = p.as_form_xobject(handle_transformations=False)
                    q.BBox = pikepdf.Array([min(mb[0], mb[2]), min(mb[1], mb[3]), max(mb[0], mb[2]), max(mb[1], mb[3])])
                    if "/Matrix" in q:
                        del q["/Matrix"]
                    forms[i] = out.copy_foreign(q)
                name = "/P%d" % len(res)
                res[name] = forms[i]
                # page point -> seen point (y down) -> place on the sheet (y up)
                a = [saver._fwd(m, *v) for v in ((0, 0), (1, 0), (0, 1))]
                s = cw / (crop[2] - crop[0])
                f = lambda v: (x + (v[0] - crop[0]) * s, h - (y + (v[1] - crop[1]) * s))
                o_, ex, ey = (f(v) for v in a)
                t = (ex[0] - o_[0], ex[1] - o_[1], ey[0] - o_[0], ey[1] - o_[1], o_[0], o_[1])
                body.append("q %.4f %.4f %.4f %.4f re W n %s cm %s Do Q" % (x, h - y - ch, cw, ch, " ".join("%.6f" % v for v in t), name))
            page.obj.Resources = pikepdf.Dictionary(XObject=res)
            page.obj.Contents = out.make_stream("\n".join(body).encode())
        out.save(dst)


def copy_for_print(src, dst, annots, touched, fields, password, markup):
    """The PDF as it goes on paper: with the markup, or as it came."""
    import pikepdf
    if markup:
        return saver.write(src, dst, annots, touched, fields, password)
    saver.write(src, dst, [], set(), fields, password)
    with pikepdf.open(dst, password=password or "", allow_overwriting_input=True) as pdf:
        for p in pdf.pages:
            old = p.obj.get("/Annots")
            if old is not None:
                p.obj.Annots = pikepdf.Array([a for a in old if a.get("/Subtype") in ("/Widget", "/Link")])
        pdf.save(dst, encryption=bool(pdf.is_encrypted))


def back_order(n, turned):
    """The numbers of the back sides, in the order in which they are printed by hand."""
    l = list(range(1, n, 2)) if n % 2 == 0 else list(range(1, n, 2)) + [None]
    return l[::-1] if turned else l


def sheets_of_paper(n, sides):
    return n if sides == "one" else math.ceil(n / 2)
