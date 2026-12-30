"""Draws markup on screen (the saved PDF gets the same shapes from saver.py)."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF

from . import equation, textbox

_png = {}


def image_of(a):
    k = a["id"], len(a["png"])
    if k not in _png:
        if len(_png) > 60:
            _png.clear()
        _png[k] = QImage.fromData(a["png"])
    return _png[k]


def smooth(pts):
    path = QPainterPath(pts[0])
    if len(pts) == 1:
        path.lineTo(pts[0] + QPointF(.1, 0))
    elif len(pts) == 2:
        path.lineTo(pts[1])
    else:
        for k in range(len(pts) - 1):
            p0, p1, p2, p3 = pts[max(0, k - 1)], pts[k], pts[k + 1], pts[min(len(pts) - 1, k + 2)]
            path.cubicTo(p1 + (p2 - p0) / 6, p2 - (p3 - p1) / 6, p2)
    return path


def bounds(a):
    """Box of a markup item in view points."""
    k = a["kind"]
    if "quads" in a:
        q = a["quads"]
        return min(r[0] for r in q), min(r[1] for r in q), max(r[2] for r in q), max(r[3] for r in q)
    if k == "ink":
        pts = [p for s in a["paths"] for p in s]
    elif k in ("line", "arrow"):
        pts = a["points"]
    else:
        return tuple(a["rect"])
    w = a.get("width", 1.5) / 2 + 1
    return min(p[0] for p in pts) - w, min(p[1] for p in pts) - w, max(p[0] for p in pts) + w, max(p[1] for p in pts) + w


def hits(a, x, y, tol=3.0):
    k = a["kind"]
    if "quads" in a:
        return any(r[0] - 1 <= x <= r[2] + 1 and r[1] - 1 <= y <= r[3] + 1 for r in a["quads"])
    b = bounds(a)
    if not (b[0] - tol <= x <= b[2] + tol and b[1] - tol <= y <= b[3] + tol):
        return False
    if k in ("line", "arrow", "ink"):
        t = tol + a.get("width", 1.5) / 2
        for s in ([a["points"]] if k != "ink" else a["paths"]):
            if len(s) == 1 and math.dist(s[0], (x, y)) < t + 1:
                return True
            for (x0, y0), (x1, y1) in zip(s, s[1:]):
                L = (x1 - x0) ** 2 + (y1 - y0) ** 2
                u = 0 if L == 0 else max(0, min(1, ((x - x0) * (x1 - x0) + (y - y0) * (y1 - y0)) / L))
                if math.hypot(x0 + u * (x1 - x0) - x, y0 + u * (y1 - y0) - y) < t:
                    return True
        return False
    if k in ("rect", "ellipse") and not a.get("fill"):
        t = tol + a.get("width", 1.5)
        if k == "rect":
            return not (b[0] + t < x < b[2] - t and b[1] + t < y < b[3] - t)
        rx, ry = max(1, (b[2] - b[0]) / 2), max(1, (b[3] - b[1]) / 2)
        d = math.hypot((x - (b[0] + b[2]) / 2) / rx, (y - (b[1] + b[3]) / 2) / ry)
        return abs(d - 1) * min(rx, ry) < t
    return True


def shift(a, dx, dy):
    k = a["kind"]
    if k == "ink":
        return dict(paths=[[(p[0] + dx, p[1] + dy) for p in s] for s in a["paths"]])
    if k in ("line", "arrow"):
        return dict(points=[(p[0] + dx, p[1] + dy) for p in a["points"]])
    r = a["rect"]
    return dict(rect=(r[0] + dx, r[1] + dy, r[2] + dx, r[3] + dy))


DASH = {"dash": (4.0, 3.0), "dot": (.01, 2.4)}                   # in line widths


def pen_of(a, c, w, cap):
    q = QPen(c, w, Qt.PenStyle.SolidLine, cap, Qt.PenJoinStyle.RoundJoin if cap == Qt.PenCapStyle.RoundCap else Qt.PenJoinStyle.MiterJoin)
    if a.get("dash") in DASH:
        q.setDashPattern(DASH[a["dash"]])
        q.setCapStyle(Qt.PenCapStyle.RoundCap if a["dash"] == "dot" else Qt.PenCapStyle.FlatCap)
    return q


def scaled(a, r):
    """A piece of markup in another rectangle."""
    if a["kind"] != "ink":
        return dict(rect=r)
    pts = [p for s in a["paths"] for p in s]
    x0, y0, x1, y1 = min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)
    w = a.get("width", 1.5) / 2 + 1
    kx, ky = max(.5, r[2] - r[0] - 2 * w) / max(.5, x1 - x0), max(.5, r[3] - r[1] - 2 * w) / max(.5, y1 - y0)
    return dict(paths=[[(r[0] + w + (x - x0) * kx, r[1] + w + (y - y0) * ky) for x, y in s] for s in a["paths"]])


def draw(p: QPainter, a, ox, oy, z, night=False):
    """ox, oy: page corner on screen; z: screen pixels per point."""
    P = lambda x, y: QPointF(ox + x * z, oy + y * z)
    R = lambda r: QRectF(P(r[0], r[1]), P(r[2], r[3]))
    k, c = a["kind"], QColor(a["color"])
    p.save()
    p.setOpacity(a.get("opacity", 1))
    if k == "highlight":
        if night:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
            c = QColor.fromHslF(max(0, c.hslHueF()), .75, .24)
        else:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)
        for q in a["quads"]:
            path.addRect(R(q))
        p.fillPath(path, c)
        p.restore()
        return
    if night and c.lightness() < 130 and k != "image":
        c = QColor.fromHslF(max(0, c.hslHueF()), min(.8, c.hslSaturationF()), .72)
    w = max(1.0, a.get("width", 1.5) * z)
    if k in ("underline", "strike", "squiggly"):
        p.setPen(QPen(c, max(1.2, .8 * a.get("width", 1.5) * z), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for q in a["quads"]:
            if k == "squiggly":
                n = max(2, int((q[2] - q[0]) / 2.2))
                p.drawPolyline(QPolygonF([P(q[0] + (q[2] - q[0]) * j / n, q[3] - (.4 if j % 2 else 1.9)) for j in range(n + 1)]))
            else:
                y = q[3] - (q[3] - q[1]) * (.06 if k == "underline" else .42)
                p.drawLine(P(q[0], y), P(q[2], y))
    elif k == "ink":
        p.setPen(pen_of(a, c, w, Qt.PenCapStyle.RoundCap))
        for s in a["paths"]:
            if s:
                p.drawPath(smooth([P(*q) for q in s]))
    elif k in ("rect", "ellipse"):
        p.setPen(pen_of(a, c, w, Qt.PenCapStyle.SquareCap))
        if a.get("fill"):
            p.setBrush(QColor(a["fill"]))
        (p.drawRect if k == "rect" else p.drawEllipse)(R(a["rect"]))
    elif k in ("line", "arrow"):
        p.setPen(pen_of(a, c, w, Qt.PenCapStyle.RoundCap))
        s, e = P(*a["points"][0]), P(*a["points"][1])
        p.drawLine(s, e)
        if k == "arrow":
            t, L = math.atan2(e.y() - s.y(), e.x() - s.x()), (5 + 3 * a.get("width", 1.5)) * z
            p.setPen(QPen(c, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPolyline(QPolygonF([e - QPointF(L * math.cos(t - .45), L * math.sin(t - .45)), e,
                                      e - QPointF(L * math.cos(t + .45), L * math.sin(t + .45))]))
    elif k == "note":
        r = R(a["rect"])
        p.setPen(QPen(QColor("#404a52"), max(1, .7 * z)))
        p.setBrush(QColor(a["color"]))
        p.drawRoundedRect(r, 2 * z, 2 * z)
        s = r.width()
        for t, u in ((.28, .78), (.5, .78), (.72, .55)):
            p.drawLine(QPointF(r.x() + s * .22, r.y() + s * t), QPointF(r.x() + s * u, r.y() + s * t))
    elif k == "text":
        textbox.paint(p, a, R(a["rect"]), z, a["color"] if a.get("fill") else c)
    elif k == "eq":
        r = R(a["rect"])
        equation.draw(p, a["tex"], a["size"], r.topLeft(), z, a["color"] if a.get("fill") else c, a.get("fill"))
    elif k == "image":
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        im = image_of(a)
        if night:
            r = R(a["rect"])
            p.setOpacity(.92)
            p.fillRect(r, QColor("#e8ecee"))
        p.drawImage(R(a["rect"]), im)
    p.restore()
