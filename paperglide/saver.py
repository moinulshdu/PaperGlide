"""Reads and writes markup as standard PDF annotations, so other readers show it too."""
from __future__ import annotations

import io
import math
import os
import re
import tempfile
import zlib

import pikepdf
from pikepdf import Array, Dictionary, Name, Stream, String

KINDS = {"/Highlight": "highlight", "/Underline": "underline", "/Squiggly": "squiggly", "/StrikeOut": "strike",
         "/Ink": "ink", "/Square": "rect", "/Circle": "ellipse", "/Text": "note"}
OURS = {"/FreeText": "text", "/Line": "line", "/Stamp": "image"}
SUBTYPE = {v: k for k, v in {**KINDS, **OURS}.items()} | {"arrow": "/Line", "eq": "/Stamp"}


def page_matrix(page):
    """PDF position -> view points; also the size as shown."""
    box = [float(v) for v in (page.obj.get("/CropBox") or page.cropbox)]
    med = [float(v) for v in page.mediabox]
    x0, y0, x1, y1 = min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3])
    mx0, my0, mx1, my1 = min(med[0], med[2]), min(med[1], med[3]), max(med[0], med[2]), max(med[1], med[3])
    x0, y0, x1, y1 = max(x0, mx0), max(y0, my0), min(x1, mx1), min(y1, my1)
    if x1 <= x0 or y1 <= y0:
        x0, y0, x1, y1 = mx0, my0, mx1, my1
    w, h = x1 - x0, y1 - y0
    try:
        rot = int(_inherited(page.obj, "/Rotate", 0)) % 360
    except Exception:
        rot = 0
    if rot == 90:
        return (0, 1, 1, 0, -y0, -x0), h, w
    if rot == 180:
        return (-1, 0, 0, 1, x1, -y0), w, h
    if rot == 270:
        return (0, -1, -1, 0, y1, x1), h, w
    return (1, 0, 0, -1, -x0, y1), w, h


def _inherited(obj, key, default):
    seen = 0
    while obj is not None and seen < 30:
        if key in obj:
            return obj[key]
        obj = obj.get("/Parent")
        seen += 1
    return default


def _fwd(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def _inv(m, x, y):
    det = m[0] * m[3] - m[1] * m[2]
    x, y = x - m[4], y - m[5]
    return (m[3] * x - m[2] * y) / det, (-m[1] * x + m[0] * y) / det


def _color(a, default):
    try:
        v = [float(q) for q in a.get("/C", [])]
    except Exception:
        return default
    if len(v) == 1:
        v = v * 3
    if len(v) == 4:
        c, m, y, k = v
        v = [(1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k)]
    return "#%02x%02x%02x" % tuple(round(max(0, min(1, q)) * 255) for q in v) if len(v) == 3 else default


def open_pdf(path, password=None):
    return pikepdf.open(path, password=password or "")


# ---------------------------------------------------------------- reading
def read_annotations(path, password=None):
    """(list of dicts for the app, {page: [array index]} to hide from PDFium's own drawing)."""
    items, strip = [], {}
    with open_pdf(path, password) as pdf:
        for i, page in enumerate(pdf.pages):
            try:
                annots = page.obj.get("/Annots")
            except Exception:
                continue
            if annots is None:
                continue
            m, w, h = None, 0, 0
            for k, a in enumerate(annots):
                try:
                    st = str(a.get("/Subtype", ""))
                    nm = str(a.get("/NM", ""))
                    mine = nm.startswith("PaperGlide")
                    kind = KINDS.get(st) or (OURS.get(st) if mine else None)
                    if kind is None or int(a.get("/F", 0)) & 2:
                        continue
                    if m is None:
                        m, w, h = page_matrix(page)
                    d = _read_one(a, kind, m, mine)
                    if d is None:
                        continue
                    d.update(page=i, origin=k, note=d.get("note") or str(a.get("/Contents", "")))
                    if kind == "text":
                        d["text"], d["note"] = d["note"], ""
                    elif d["kind"] == "eq":
                        d["note"] = ""
                    items.append(d)
                    strip.setdefault(i, []).append(k)
                except Exception:
                    continue
    return items, strip


def _read_one(a, kind, m, mine):
    r = [float(v) for v in a.Rect]
    p, q = _fwd(m, r[0], r[1]), _fwd(m, r[2], r[3])
    rect = (min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1]))
    d = dict(kind=kind, rect=rect, color=_color(a, "#ffd23f"), opacity=float(a.get("/CA", 1)), width=1.5)
    bs = a.get("/BS")
    if bs is not None and "/W" in bs:
        d["width"] = float(bs.W)
    elif "/Border" in a and len(a.Border) > 2:
        d["width"] = float(a.Border[2])
    if bs is not None and str(bs.get("/S", "")) == "/D":
        l = [float(v) for v in bs.get("/D", [3])]
        d["dash"] = "dot" if l and l[0] < max(.6, d["width"] * .8) else "dash"
    if kind in ("rect", "ellipse"):
        if len(a.get("/IC", [])):
            d["fill"] = _hex(a.IC)
        # the frame of the annotation is larger than the shape by the room for its line
        rd = [float(v) for v in a.get("/RD", [])] or ([d["width"] + 1] * 4 if mine else [0] * 4)
        x0, y0, x1, y1 = min(r[0], r[2]) + rd[0], min(r[1], r[3]) + rd[3], max(r[0], r[2]) - rd[2], max(r[1], r[3]) - rd[1]
        if x1 > x0 and y1 > y0:
            p, q = _fwd(m, x0, y0), _fwd(m, x1, y1)
            d["rect"] = (min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1]))
    if kind in ("highlight", "underline", "squiggly", "strike"):
        qp = [float(v) for v in a.get("/QuadPoints", [])]
        quads = []
        for j in range(0, len(qp) - 7, 8):
            pts = [_fwd(m, qp[j + n], qp[j + n + 1]) for n in range(0, 8, 2)]
            xs, ys = [t[0] for t in pts], [t[1] for t in pts]
            quads.append((min(xs), min(ys), max(xs), max(ys)))
        d["quads"] = quads or [rect]
        if "/PGText" in a:
            d["quote"] = str(a.PGText)
    elif kind == "ink":
        d["paths"] = [[_fwd(m, float(s[n]), float(s[n + 1])) for n in range(0, len(s) - 1, 2)] for s in a.get("/InkList", [])]
        if not any(d["paths"]):
            return None
    elif kind == "line":
        l = [float(v) for v in a.L]
        d["points"] = [_fwd(m, l[0], l[1]), _fwd(m, l[2], l[3])]
        if "/LE" in a and str(a.LE[1]) != "/None":
            d["kind"] = "arrow"
    elif kind == "text":
        da = str(a.get("/DA", ""))
        s = re.search(r"([\d.]+)\s+Tf", da)
        d["size"] = float(s.group(1)) if s else 12.0
        c = re.search(r"([\d.]+) ([\d.]+) ([\d.]+) rg", da)
        d["color"] = "#%02x%02x%02x" % tuple(round(float(v) * 255) for v in c.groups()) if c else "#1b2430"
        st = a.get("/PGStyle")
        if st is not None:
            d.update(font=str(st.get("/Font", "Inter")), bold=bool(st.get("/Bold", False)), italic=bool(st.get("/Italic", False)), fixed=bool(st.get("/Fixed", False)), tall=float(st.get("/Tall", 0)),
                     align=("left", "center", "right")[min(2, max(0, int(a.get("/Q", 0))))])
            if "/Fill" in st:
                d["fill"] = _hex(st.Fill)
    elif kind == "image" and "/PGTeX" in a:
        st = a.get("/PGStyle", {})
        d.update(kind="eq", tex=str(a.PGTeX)[:4000], size=float(st.get("/Size", 10)), note=" ")
        if "/Fill" in st:
            d["fill"] = _hex(st.Fill)
    elif kind == "image":
        img = a.get("/PGImage")
        if img is None:
            return None
        d["png"] = bytes(img.read_bytes())
    return d


def _hex(l):
    v = [float(x) for x in l]
    if len(v) == 1:
        v *= 3
    elif len(v) == 4:
        v = [(1 - x) * (1 - v[3]) for x in v[:3]]
    return "#%02x%02x%02x" % tuple(round(max(0, min(1, x)) * 255) for x in v)


# ---------------------------------------------------------------- writing
def _border(a, w):
    """(the /BS entry, the operator for the line)"""
    from .paint import DASH
    if a.get("dash") in DASH:
        on, off = (round(max(.01, v * w), 3) for v in DASH[a["dash"]])
        return Dictionary(W=w, S=Name.D, D=Array([on, off])), "[%.3f %.3f] 0 d %d J" % (on, off, 1 if a["dash"] == "dot" else 0)
    return Dictionary(W=w, S=Name.S), ""


def _rgb(c):
    c = c.lstrip("#")
    return [round(int(c[k:k + 2], 16) / 255, 4) for k in (0, 2, 4)]


def _f(*v):
    return " ".join("%.3f" % q for q in v)


def _curve(pts):
    """A smooth line through hand-drawn points."""
    s = [_f(*pts[0]) + " m"]
    if len(pts) == 1:
        s.append(_f(pts[0][0] + .1, pts[0][1]) + " l")
    elif len(pts) == 2:
        s.append(_f(*pts[1]) + " l")
    else:
        for k in range(len(pts) - 1):
            p0, p1, p2, p3 = pts[max(0, k - 1)], pts[k], pts[k + 1], pts[min(len(pts) - 1, k + 2)]
            c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
            c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
            s.append(_f(*c1, *c2, *p2) + " c")
    return "\n".join(s)


def _build(pdf, page, a, m, when):
    inv = lambda x, y: _inv(m, x, y)
    kind = a["kind"]
    col, op, w = _rgb(a["color"]), float(a.get("opacity", 1)), float(a.get("width", 1.5))
    d = Dictionary(Type=Name.Annot, Subtype=Name(SUBTYPE[kind]), NM=String("PaperGlide-" + a["id"]), F=4,
                   C=Array(col), CA=op, M=String(when), Contents=String(a.get("note", "")))
    if page is not None:
        d.P = page.obj
    ops, res = [], Dictionary()
    pad = w + 1
    pts = []
    if kind in ("highlight", "underline", "squiggly", "strike"):
        qp = []
        for x0, y0, x1, y1 in a["quads"]:
            tl, tr, bl, br = inv(x0, y0), inv(x1, y0), inv(x0, y1), inv(x1, y1)
            qp += [*tl, *tr, *bl, *br]
            pts += [tl, tr, bl, br]
            if kind == "highlight":
                ops.append("%s m %s l %s l %s l f" % (_f(*tl), _f(*tr), _f(*br), _f(*bl)))
            elif kind == "squiggly":
                n = max(2, int((x1 - x0) / 2.2))
                z = [inv(x0 + (x1 - x0) * k / n, y1 - (.4 if k % 2 else 1.9)) for k in range(n + 1)]
                ops.append(_f(*z[0]) + " m " + " ".join(_f(*q) + " l" for q in z[1:]) + " S")
            else:
                y = y1 - (y1 - y0) * (.06 if kind == "underline" else .42)
                ops.append("%s m %s l S" % (_f(*inv(x0, y)), _f(*inv(x1, y))))
        d.QuadPoints = Array([round(v, 3) for v in qp])
        if a.get("quote"):
            d.PGText = String(a["quote"][:4000])
        pre = _f(*col) + (" rg" if kind == "highlight" else " RG %.2f w 1 J" % max(.8, w * .8))
        gs = Dictionary(Type=Name.ExtGState, ca=op, CA=op)
        if kind == "highlight":
            gs.BM = Name.Multiply
        res.ExtGState = Dictionary(G0=gs)
        ops = ["/G0 gs", pre] + ops
        pad = 1.5
    elif kind == "ink":
        paths = [[inv(*p) for p in s] for s in a["paths"] if s]
        pts = [p for s in paths for p in s]
        d.InkList = Array([Array([round(v, 3) for p in s for v in p]) for s in paths])
        d.BS, dash = _border(a, w)
        ops = [_f(*col) + " RG %.2f w 1 J 1 j " % w + dash] + [_curve(s) + " S" for s in paths]
    elif kind in ("rect", "ellipse"):
        x0, y0, x1, y1 = a["rect"]
        p, q = inv(x0, y0), inv(x1, y1)
        X0, Y0, X1, Y1 = min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])
        pts = [(X0, Y0), (X1, Y1)]
        d.BS, dash = _border(a, w)
        d.RD = Array([pad] * 4)
        pre = _f(*col) + " RG %.2f w " % w + dash
        do = "S"
        if a.get("fill"):
            f = _rgb(a["fill"])
            d.IC = Array(f)
            pre, do = _f(*f) + " rg " + pre, "B"
        if kind == "rect":
            ops = [pre, _f(X0, Y0, X1 - X0, Y1 - Y0) + " re " + do]
        else:
            cx, cy, rx, ry, k = (X0 + X1) / 2, (Y0 + Y1) / 2, (X1 - X0) / 2, (Y1 - Y0) / 2, .5523
            ops = [pre, _f(cx + rx, cy) + " m",
                   _f(cx + rx, cy + k * ry, cx + k * rx, cy + ry, cx, cy + ry) + " c",
                   _f(cx - k * rx, cy + ry, cx - rx, cy + k * ry, cx - rx, cy) + " c",
                   _f(cx - rx, cy - k * ry, cx - k * rx, cy - ry, cx, cy - ry) + " c",
                   _f(cx + k * rx, cy - ry, cx + rx, cy - k * ry, cx + rx, cy) + " c h " + do]
    elif kind in ("line", "arrow"):
        p, q = inv(*a["points"][0]), inv(*a["points"][1])
        d.L = Array([round(v, 3) for v in (*p, *q)])
        d.LE = Array([Name("/None"), Name("/OpenArrow" if kind == "arrow" else "/None")])
        d.BS, dash = _border(a, w)
        ops = [_f(*col) + " RG %.2f w 1 J 1 j " % w + dash, _f(*p) + " m " + _f(*q) + " l S"]
        pts = [p, q]
        if kind == "arrow":
            t, L = math.atan2(q[1] - p[1], q[0] - p[0]), 5 + 3 * w
            h1 = (q[0] - L * math.cos(t - .45), q[1] - L * math.sin(t - .45))
            h2 = (q[0] - L * math.cos(t + .45), q[1] - L * math.sin(t + .45))
            ops.append("[] 0 d 1 J " + _f(*h1) + " m " + _f(*q) + " l " + _f(*h2) + " l S")
            pts += [h1, h2]
    elif kind == "note":
        x0, y0, x1, y1 = a["rect"]
        p, q = inv(x0, y0), inv(x1, y1)
        X0, Y0, X1, Y1 = min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])
        pts, pad = [(X0, Y0), (X1, Y1)], 0
        d.Name = Name.Comment
        s = min(X1 - X0, Y1 - Y0)
        ops = [_f(*col) + " rg .25 .3 .35 RG .7 w", _f(X0 + .5, Y0 + .5, s - 1, s - 1) + " re B",
               "1 w " + " ".join("%s m %s l S" % (_f(X0 + s * .22, Y0 + s * t), _f(X0 + s * u, Y0 + s * t))
                                 for t, u in ((.72, .78), (.5, .78), (.28, .55)))]
    elif kind in ("text", "image", "eq"):
        # drawn upright as the page is shown, whatever the page's own rotation
        x0, y0, x1, y1 = a["rect"]
        corners = [inv(x0, y0), inv(x1, y0), inv(x1, y1), inv(x0, y1)]
        X0, Y0 = min(p[0] for p in corners), min(p[1] for p in corners)
        X1, Y1 = max(p[0] for p in corners), max(p[1] for p in corners)
        pts, pad = [(X0, Y0), (X1, Y1)], 0
        o, ex, ey = inv(x0, y1), inv(x0 + 1, y1), inv(x0, y1 - 1)
        cm = (ex[0] - o[0], ex[1] - o[1], ey[0] - o[0], ey[1] - o[1], o[0], o[1])
        W, H = x1 - x0, y1 - y0
        if kind == "image":
            d.PGImage = pdf.make_indirect(Stream(pdf, a["png"]))
            res.XObject = Dictionary(I0=_image(pdf, a["png"]))
            ops = ["q", _f(*cm) + " cm", _f(W, 0, 0, H, 0, 0) + " cm /I0 Do Q"]
        elif kind == "eq":
            from . import equation
            d.PGTeX = String(a["tex"])
            d.Contents = String(a["tex"])                        # other programs can at least show and copy the LaTeX
            d.PGStyle = Dictionary(Size=round(float(a["size"]), 3))
            if a.get("fill"):
                d.PGStyle.Fill = Array(_rgb(a["fill"]))
            ops = ["q", _f(*cm) + " cm"] + equation.pdf_ops(a, W, H) + ["Q"]
        else:
            size = a.get("size", 12)
            d.Contents = String(a["text"])
            from .textbox import pdf_font
            d.DA = String(_f(*col) + " rg /%s %.1f Tf" % (pdf_font(a), size))
            d.Q = {"center": 1, "right": 2}.get(a.get("align"), 0)
            d.PGStyle = Dictionary(Font=String(a.get("font") or "Inter"), Bold=bool(a.get("bold")), Italic=bool(a.get("italic")), Fixed=bool(a.get("fixed")), Tall=round(float(a.get("tall") or 0), 2))
            if a.get("fill"):
                d.PGStyle.Fill = Array(_rgb(a["fill"]))
            del d["/C"]
            res.XObject = Dictionary(T0=_text_form(pdf, a, W, H))
            ops = ["q", _f(*cm) + " cm /T0 Do Q"]
    if op < 1 and "/ExtGState" not in res and kind != "note":
        res.ExtGState = Dictionary(G0=Dictionary(ca=op, CA=op))
        ops.insert(0, "/G0 gs")
    X0, Y0 = min(p[0] for p in pts) - pad, min(p[1] for p in pts) - pad
    X1, Y1 = max(p[0] for p in pts) + pad, max(p[1] for p in pts) + pad
    d.Rect = Array([round(v, 3) for v in (X0, Y0, X1, Y1)])
    ap = Stream(pdf, "\n".join(ops).encode("latin-1"))
    ap.Type, ap.Subtype, ap.BBox, ap.Resources = Name.XObject, Name.Form, d.Rect, res
    if kind == "highlight":
        ap.Group = Dictionary(S=Name.Transparency)
    d.AP = Dictionary(N=pdf.make_indirect(ap))
    return pdf.make_indirect(d)


def _image(pdf, png):
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    rgb, al = im.convert("RGB"), im.getchannel("A")
    mk = lambda data, cs, **k: Stream(pdf, zlib.compress(data), Type=Name.XObject, Subtype=Name.Image, Width=im.width,
                                      Height=im.height, BitsPerComponent=8, ColorSpace=cs, Filter=Name.FlateDecode, **k)
    sm = pdf.make_indirect(mk(al.tobytes(), Name.DeviceGray))
    return pdf.make_indirect(mk(rgb.tobytes(), Name.DeviceRGB, SMask=sm))


def _text_form(pdf, a, W, H):
    """Typed text as a small vector drawing (made by Qt), so every alphabet works in every reader."""
    from .textbox import text_pdf
    src = pikepdf.open(io.BytesIO(text_pdf(a, W, H)))
    form = pdf.copy_foreign(src.pages[0].as_form_xobject())
    box = [float(v) for v in form.BBox]
    form.Matrix = Array([round(W / max(.01, box[2] - box[0]), 6), 0, 0, round(H / max(.01, box[3] - box[1]), 6), 0, 0])
    return form


def write(src, dst, annots, touched, fields=(), password=None, order=None, ocr=None, title=None, toc=None):
    """Write src with the app's markup to dst.

    annots:  every annotation dict of the document
    touched: {(page, origin index)} of annotations from the file that were changed or deleted
    order:   new page list [(old index, extra rotation)] or None
    """
    from datetime import datetime
    when = datetime.now().astimezone().strftime("D:%Y%m%d%H%M%S%z")
    when = when[:-2] + "'" + when[-2:] + "'"
    with open_pdf(src, password) as pdf:
        _write_fields(pdf, fields)
        by_page = {}
        for a in annots:
            if a.get("origin") is None:
                by_page.setdefault(a["page"], []).append(a)
        gone = {}
        for p, k in touched:
            gone.setdefault(p, set()).add(k)
        for i in sorted(set(by_page) | set(gone)):
            page = pdf.pages[i]
            m, _, _ = page_matrix(page)
            old = page.obj.get("/Annots")
            keep, removed = [], []
            for k, x in enumerate(old if old is not None else []):
                (removed if k in gone.get(i, ()) else keep).append(x)
            ids = {x.objgen for x in removed if x.is_indirect}
            keep = [x for x in keep if not (x.get("/Subtype") == "/Popup" and "/Parent" in x and x.Parent.objgen in ids)]
            keep += [_build(pdf, page, a, m, when) for a in by_page.get(i, [])]
            page.obj.Annots = pdf.make_indirect(Array(keep))
        for i, items in (ocr or {}).items():
            _write_ocr(pdf, pdf.pages[i], items)
        if order is not None:
            pages = [pdf.pages[k] for k, _ in order]
            uses = {}
            for k, _ in order:
                uses[k] = uses.get(k, 0) + 1
            rot = [(int(_inherited(p.obj, "/Rotate", 0)) + r) % 360 for p, (_, r) in zip(pages, order)]
            keep = set()
            n = len(pdf.pages)
            for p, r in zip(pages, rot):
                pdf.pages.append(p)
                pdf.pages[-1].obj.Rotate = r
                keep.add(id(p))
            del pdf.pages[0:n]
        if toc is not None:
            write_contents(pdf, toc)
        enc = False
        if pdf.is_encrypted:
            enc = True
        fd, tmp = tempfile.mkstemp(prefix=".paperglide-", suffix=".pdf", dir=os.path.dirname(os.path.abspath(dst)))
        os.close(fd)
        try:
            pdf.save(tmp, encryption=True if enc else False)
        except Exception:
            os.unlink(tmp)
            raise
    try:
        if os.path.exists(dst):
            try:
                os.chmod(tmp, os.stat(dst).st_mode & 0o777)
            except OSError:
                pass
        else:
            um = os.umask(0)
            os.umask(um)
            os.chmod(tmp, 0o666 & ~um)
        os.replace(tmp, dst)
    except OSError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def write_contents(pdf, toc):
    """toc: [(level, title, page, y in view points)], the bookmarks that every reader shows as contents."""
    from pikepdf import OutlineItem, PageLocation
    with pdf.open_outline(max_depth=30) as ol:
        ol.root.clear()
        stack, ms = [], {}
        for level, title, page, y in toc:
            if not 0 <= page < len(pdf.pages):
                continue
            if page not in ms:
                ms[page] = page_matrix(pdf.pages[page])[0]
            x0, y0 = _inv(ms[page], 0, max(0.0, float(y)))
            it = OutlineItem(title, page, PageLocation.XYZ, left=round(float(x0), 2), top=round(float(y0), 2))
            while stack and stack[-1][0] >= level:
                stack.pop()
            (stack[-1][1].children if stack else ol.root).append(it)
            stack.append((level, it))


def moved_contents(toc, order):
    """The same contents after pages were moved, turned or deleted."""
    where = {}
    for new, (old, _) in enumerate(order):
        where.setdefault(old, new)
    return [(lv, t, where[p], y) for lv, t, p, y in toc if p in where]


def _write_fields(pdf, fields):
    if not fields:
        return
    from pikepdf.form import DefaultAppearanceStreamGenerator, Form
    form = Form(pdf, DefaultAppearanceStreamGenerator)
    for f in fields:
        try:
            fld = form[f["name"]]
        except KeyError:
            continue
        try:
            t = f["type"]
            if t == "text":
                fld.value = f["value"]
            elif t == "check":
                fld.checked = bool(f["value"])
            elif t == "radio":
                opt = fld.options[f["value"]]
                opt.select()
            elif t == "choice":
                fld.value = f["value"]
        except Exception:
            if f["type"] in ("text", "choice"):
                fld._field.set_value(f["value"]) if hasattr(fld, "_field") else None


def _write_ocr(pdf, page, items):
    """Recognised words as invisible text, so the saved PDF can be searched and copied from."""
    m, _, _ = page_matrix(page)
    font = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica, Encoding=Name.WinAnsiEncoding))
    from PIL import ImageFont  # noqa: F401  (kept with the other Pillow uses)
    s = ["q BT 3 Tr"]
    for text, x0, y0, x1, y1 in items:
        raw = text.encode("cp1252", "replace")
        if not raw.strip():
            continue
        h = max(2.0, (y1 - y0) * .8)
        width = sum(_HELV.get(chr(b), 556) for b in raw) / 1000 * h
        o, ex, ey = _inv(m, x0, y1 - (y1 - y0) * .2), _inv(m, x0 + 1, y1 - (y1 - y0) * .2), _inv(m, x0, y1 - (y1 - y0) * .2 - 1)
        sx = (x1 - x0) / max(.1, width)
        s.append("/PGOcr %.2f Tf %s Tm <%s> Tj" % (h, _f((ex[0] - o[0]) * sx, (ex[1] - o[1]) * sx, ey[0] - o[0], ey[1] - o[1], *o), raw.hex()))
    s.append("ET Q")
    page.contents_add(Stream(pdf, b"q"), prepend=True)
    page.contents_add(Stream(pdf, ("Q\n" + "\n".join(s)).encode("latin-1")))
    res = page.obj.get("/Resources")
    if res is None:
        res = _inherited(page.obj, "/Resources", None)
        res = Dictionary(res) if res is not None else Dictionary()
        page.obj.Resources = res
    if "/Font" not in res:
        res.Font = Dictionary()
    res.Font["/PGOcr"] = font


_HELV = dict(zip("abcdefghijklmnopqrstuvwxyz", (556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556,
                                                556, 333, 500, 278, 556, 500, 722, 500, 500, 500)))
_HELV.update({" ": 278, ".": 278, ",": 278, "i": 222, "I": 278, "M": 833, "W": 944, "-": 333, "(": 333, ")": 333, ":": 278, "/": 278})
_HELV.update({c: 667 for c in "ABEKPSVXY"} | {c: 722 for c in "CDHNRU"} | {"F": 611, "G": 778, "J": 500, "L": 556, "O": 778,
                                                                       "Q": 778, "T": 611, "Z": 611})


def vector_crop(src, out, page_no, blocks, password=None):
    """The selected region as a vector PDF (sharp at any size)."""
    with open_pdf(src, password) as pdf, pikepdf.new() as new:
        page = pdf.pages[page_no]
        m, _, _ = page_matrix(page)
        if "/Annots" in page.obj:
            del page.obj["/Annots"]
        W = max(b[0][2] - b[0][0] for b in blocks)
        H = sum(b[0][3] - b[0][1] for b in blocks) + 4 * (len(blocks) - 1)
        form = new.copy_foreign(page.as_form_xobject(handle_transformations=False))
        ops, y = [], H
        for (x0, y0, x1, y1), holes in blocks:
            w, h = x1 - x0, y1 - y0
            # view -> output: x' = vx - x0, y' = y - (vy - y0)
            a, b, c, d, e, f = m
            cm = (a, -b, c, -d, e - x0, y - f + y0)
            clip = ["%s re" % _f(0, y - h, w, h)]
            clip += ["%s re" % _f(q[0] - x0, y - (q[3] - y0), q[2] - q[0], q[3] - q[1]) for q in holes]
            # even-odd clip with one hole at a time keeps overlapping holes correct
            s = ["q %s W n" % clip[0]] + ["%s %s W* n" % (_f(-10, y - h - 10, w + 20, h + 20) + " re", c1) for c1 in clip[1:]]
            ops += s + ["%s cm /P0 Do" % " ".join("%.5f" % v for v in cm), "Q"]
            y -= h + 4
        pg = pikepdf.Page(new.make_indirect(Dictionary(Type=Name.Page, MediaBox=Array([0, 0, round(W, 3), round(H, 3)]),
                          Resources=Dictionary(XObject=Dictionary(P0=form)), Contents=new.make_stream("\n".join(ops).encode()))))
        new.pages.append(pg)
        new.save(out)
