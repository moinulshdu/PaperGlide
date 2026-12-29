"""Plots inside PaperGlide: one that shows its numbers under the mouse, fitting peaks, comparing curves, particle sizes, and plots of colors."""
from __future__ import annotations

import csv
import io
import math
import os
import re
import time

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QTextBrowser,
                               QVBoxLayout, QWidget)

from . import colorfield as C
from . import graphread as G
from . import peakfit as F
from . import sheets
from .theme import THEMES
from .widgets import Toast, segmented, tool_button

PAINT = ("#e4572e", "#2f7fd0", "#2a9d6f", "#a24bb8", "#c98a00", "#0b8f97", "#d2335c", "#6b7a86")


def paint(i):
    return PAINT[i % len(PAINT)]


def g5(v):
    return "%.5g" % v


def pm(v, d):
    """560.03 ± 0.04, with as many digits as make sense"""
    if not d > 0 or not math.isfinite(d):
        return g5(v)
    if abs(v) >= 1e6 or v and abs(v) < 1e-4:
        return "%.4g \u00b1 %.1g" % (v, d)
    k = max(0, min(9, 1 - math.floor(math.log10(d))))
    return "%.*f \u00b1 %.*f" % (k, v, k, d)


def steps(a, b, log, want):
    """Round numbers for an axis: [(place, text or None)]"""
    if log and b - a > .9:
        every, out = max(1, math.ceil((b - a) / 8)), []
        for e in range(math.floor(a), math.ceil(b) + 1):
            for k in range(1, 10):
                v = e + math.log10(k)
                if a <= v <= b:
                    out.append((v, None if k > 1 or e % every else "%g" % 10 ** e if abs(e) < 4 else "10^%d" % e))
        return out
    if log:
        return [(math.log10(v), t) for v, t in steps(10 ** a, 10 ** b, False, want) if v > 0]
    raw = (b - a) / max(1, want)
    p = 10 ** math.floor(math.log10(raw))
    s = p * (1 if raw / p < 1.5 else 2 if raw / p < 3.5 else 5 if raw / p < 7.5 else 10)
    return [(k * s, "%.6g" % (0 if k == 0 else k * s)) for k in range(math.ceil(a / s - 1e-9), math.floor(b / s + 1e-9) + 1)]


class Plot(QWidget):
    """lines: [dict(name, color, kind: line/thin/points/bars, pts: [(x, y)] or [(from, to, y)])]"""

    def __init__(self, theme, xname="", yname=""):
        super().__init__()
        self.t = THEMES[theme]
        self.lines, self.logx, self.logy, self.zero = [], False, False, False
        self.xname, self.yname = xname, yname
        self.at = None
        self.setMouseTracking(True)
        self.setMinimumSize(380, 260)
        self.setAccessibleName("Plot")

    def show_lines(self, l):
        self.lines, self.at = l, None
        self.update()

    def _ranges(self):
        xs, ys = [], []
        for l in self.lines:
            bar = l["kind"] == "bars"
            for p in l["pts"]:
                xs += [p[0], p[1]] if bar else [p[0]]
                ys.append(p[2] if bar else p[1])

        def span(v, log):
            v = np.array(v, float)
            with np.errstate(all="ignore"):
                v = np.log10(v) if log else v
            v = v[np.isfinite(v)]
            if not len(v):
                return 0.0, 1.0
            a, b = float(v.min()), float(v.max())
            return (a, b) if b > a else (a - .5, b + .5)
        x0, x1 = span(xs, self.logx)
        y0, y1 = span(ys, self.logy)
        m, n = (x1 - x0) * .02, (y1 - y0) * .06
        self.r = (x0 - m, x1 + m, min(0.0, y0) if self.zero and not self.logy else y0 - n, y1 + n)

    def place(self, x, y):
        if self.logx:
            x = math.log10(x) if x > 0 else math.nan
        if self.logy:
            y = math.log10(y) if y > 0 else math.nan
        x0, x1, y0, y1 = self.r
        q = self.box
        return q.left() + (x - x0) / (x1 - x0) * q.width(), q.bottom() - (y - y0) / (y1 - y0) * q.height()

    def paintEvent(self, e):
        p = QPainter(self)
        self.draw(p, self.width(), self.height(), self.t)

    def draw(self, p, W, H, t):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(QRectF(0, 0, W, H), QColor(t["panel"]))
        self._ranges()
        x0, x1, y0, y1 = self.r
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        fm = p.fontMetrics()
        ink, soft = QColor(t["ink"]), QColor(t["soft"])
        ys = steps(y0, y1, self.logy, 6)
        wide = max([10] + [fm.horizontalAdvance(s) for _, s in ys if s])
        left, low = wide + 16 + (20 if self.yname else 0), 24 + (20 if self.xname else 0)
        keys, lx, row = [], left, 0
        if len(self.lines) > 1:
            for l in self.lines:
                n = l.get("name") or ""
                if n:
                    n = fm.elidedText(n, Qt.TextElideMode.ElideRight, 260)
                    w = fm.horizontalAdvance(n) + 34
                    if lx + w > W - 6 and lx > left:
                        lx, row = left, row + 18
                    keys.append((n, lx, row, l["color"]))
                    lx += w
        top = 12 + (row + 20 if keys else 0)
        self.box = QRectF(left, top, max(20, W - left - 14), max(20, H - top - low))
        q = self.box
        for n, x, r, c in keys:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(c))
            p.drawRoundedRect(QRectF(x, 8 + r + 6, 14, 4), 2, 2)
            p.setPen(soft)
            p.drawText(QPointF(x + 19, 8 + r + 12), n)
        grid = QColor(soft)
        grid.setAlpha(50)
        for v, s in ys:
            y = q.bottom() - (v - y0) / (y1 - y0) * q.height()
            if s:
                p.setPen(QPen(grid, 1))
                p.drawLine(QPointF(q.left(), y), QPointF(q.right(), y))
                p.setPen(soft)
                p.drawText(QRectF(0, y - 9, left - 9, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, s)
            p.setPen(QPen(ink, 1))
            p.drawLine(QPointF(q.left() - (5 if s else 3), y), QPointF(q.left(), y))
        free = -99
        for v, s in steps(x0, x1, self.logx, int(max(2, min(10, q.width() / 72)))):
            x = q.left() + (v - x0) / (x1 - x0) * q.width()
            if s:
                p.setPen(QPen(grid, 1))
                p.drawLine(QPointF(x, q.top()), QPointF(x, q.bottom()))
                w = fm.horizontalAdvance(s)
                if x - w / 2 > free + 5:
                    p.setPen(soft)
                    p.drawText(QPointF(min(x - w / 2, W - w - 2), q.bottom() + 19), s)
                    free = x + w / 2
            p.setPen(QPen(ink, 1))
            p.drawLine(QPointF(x, q.bottom()), QPointF(x, q.bottom() + (5 if s else 3)))
        f.setPixelSize(13)
        f.setWeight(QFont.Weight.Medium)
        p.setFont(f)
        p.setPen(ink)
        if self.xname:
            p.drawText(QRectF(q.left(), H - 21, q.width(), 19), Qt.AlignmentFlag.AlignCenter, self.xname)
        if self.yname:
            p.save()
            p.translate(3, q.center().y())
            p.rotate(-90)
            p.drawText(QRectF(-q.height() / 2 - 20, 0, q.height() + 40, 19), Qt.AlignmentFlag.AlignCenter, self.yname)
            p.restore()
        p.save()
        p.setClipRect(q.adjusted(-4, -4, 4, 4))
        for l in self.lines:
            c, k = QColor(l["color"]), l["kind"]
            if k == "bars":
                fill = QColor(c)
                fill.setAlpha(170)
                p.setPen(QPen(c, 1))
                p.setBrush(fill)
                for a, b, y in l["pts"]:
                    (xa, yy), (xb, _) = self.place(a, y), self.place(b, y)
                    if math.isfinite(yy) and y:
                        p.drawRect(QRectF(xa + .7, yy, max(1, xb - xa - 1.4), max(0, q.bottom() - yy)))
                continue
            z = [self.place(*r[:2]) for r in l["pts"]]
            if k == "points":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(c)
                for x, y in z:
                    if math.isfinite(x + y):
                        p.drawEllipse(QPointF(x, y), 2.6, 2.6)
                continue
            path, pen = QPainterPath(), False
            for x, y in z:
                if not math.isfinite(x + y):
                    pen = False
                elif pen:
                    path.lineTo(x, y)
                else:
                    path.moveTo(x, y)
                    pen = True
            q2 = QPen(c, 1.3 if k == "thin" else 2)
            q2.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            if k == "thin":
                q2.setDashPattern([4, 3])
            p.setPen(q2)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        p.restore()
        p.setPen(QPen(ink, 1.2))
        p.drawLine(q.topLeft(), q.bottomLeft())
        p.drawLine(q.bottomLeft(), q.bottomRight())
        if self.at:
            x, y, text, col = self.at
            zx, zy = self.place(x, y)
            p.setPen(QPen(soft, .8))
            p.drawLine(QPointF(zx, q.top()), QPointF(zx, q.bottom()))
            p.drawLine(QPointF(q.left(), zy), QPointF(q.right(), zy))
            p.setPen(QPen(QColor(col), 2.4))
            p.setBrush(QColor(t["panel"]))
            p.drawEllipse(QPointF(zx, zy), 5, 5)
            f.setPixelSize(13)
            p.setFont(f)
            r = QRectF(p.fontMetrics().boundingRect(0, 0, 400, 100, Qt.AlignmentFlag.AlignLeft, text)).adjusted(-8, -5, 8, 5)
            r.moveTo(max(2, min(W - r.width() - 2, zx + 12)), zy - r.height() - 12 if zy - r.height() - 12 > 2 else zy + 14)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(24, 32, 38, 228))
            p.drawRoundedRect(r, 7, 7)
            p.setPen(QColor("#ffffff"))
            p.drawText(r.adjusted(8, 5, -4, -5), Qt.AlignmentFlag.AlignLeft, text)

    def mouseMoveEvent(self, e):
        q, best, self.at = e.position(), 1e9, None
        if not hasattr(self, "box"):
            return
        for l in self.lines:
            if l["kind"] == "thin":
                continue
            bar = l["kind"] == "bars"
            for p in l["pts"]:
                x, y = ((p[0] + p[1]) / 2, p[2]) if bar else p[:2]
                zx, zy = self.place(x, y)
                if not math.isfinite(zx + zy):
                    continue
                d = abs(zx - q.x()) + 12 if bar else abs(zx - q.x()) * 2.5 + abs(zy - q.y()) * .5
                if d < best:
                    best = d
                    n = (l.get("name") or "")[:40] + "\n" if len(self.lines) > 1 else ""
                    self.at = (x, y, "%.4g to %.4g\n%.4g" % p[:3] if bar else "%sx = %s\ny = %s" % (n, g5(x), g5(y)), l["color"])
        self.update()

    def leaveEvent(self, e):
        self.at = None
        self.update()

    def picture(self):
        """The plot on white, large enough for a slide."""
        k = 3
        im = QImage(self.width() * k, self.height() * k, QImage.Format.Format_RGB32)
        im.fill(QColor("#ffffff"))
        at, self.at = self.at, None
        p = QPainter(im)
        p.scale(k, k)
        self.draw(p, self.width(), self.height(), dict(self.t, panel="#ffffff", ink="#17242c", soft="#55636d"))
        p.end()
        self.at = at
        return im


# ------------------------------------------------------------------ saving
def safe_name(t):
    return re.sub(r"[\\/:*?\"<>|\n]+", " ", t or "").strip()[:90] or "Numbers"


def write_tables(path, tables):
    if path.lower().endswith(".csv"):
        b = io.StringIO()
        csv.writer(b).writerows([["%.8g" % v if isinstance(v, float) else v for v in r] for r in tables[0][1]])
        data = b.getvalue().encode("utf-8-sig")
    else:
        data = sheets.xlsx(tables)
    with open(path, "wb") as fh:
        fh.write(data)


def copy_table(rows):
    QGuiApplication.clipboard().setText("\n".join("\t".join("%.8g" % v if isinstance(v, float) else str(v) for v in r) for r in rows))


class _Window(QDialog):
    """A plot with something beside it, and the buttons to take the numbers along."""

    def __init__(self, parent, win, title, size=(980, 660)):
        super().__init__(parent)
        self.win, self.set, self.theme = win, win.set, win.set["theme"]
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(*size)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(16)
        self.left, w = QVBoxLayout(), QWidget()
        lay.addLayout(self.left, 1)
        w.setFixedWidth(330)
        self.side = QVBoxLayout(w)
        self.side.setContentsMargins(0, 0, 0, 0)
        self.side.setSpacing(9)
        lay.addWidget(w)
        self.toast = Toast(self)
        self.name = title

    def buttons(self):
        r = QHBoxLayout()
        b = QPushButton("Save\u2026", objectName="primary")
        b.setToolTip("As an Excel file, a CSV file, or a picture of the plot")
        b.clicked.connect(self.save)
        r.addWidget(b, 1)
        b = QPushButton("Copy")
        b.setToolTip("Copy the numbers; paste them into Excel")
        b.clicked.connect(lambda: (copy_table(self.tables()[0][1]), self.toast.say("Copied. Paste it into Excel.")))
        r.addWidget(b)
        b = QPushButton("Copy picture")
        b.clicked.connect(lambda: (QGuiApplication.clipboard().setImage(self.plot.picture()), self.toast.say("The picture is copied.")))
        r.addWidget(b)
        self.side.addLayout(r)

    def save(self, path=None):
        t = self.tables()
        if not t or len(t[0][1]) < 2:
            return self.toast.say("There are no numbers yet.")
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Save", os.path.join(self.win._dir(), safe_name(self.name) + ".xlsx"), "Excel file (*.xlsx);;CSV file (*.csv);;Picture (*.png)")
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".xlsx"
        try:
            if path.lower().endswith(".png"):
                if not self.plot.picture().save(path):
                    raise OSError("the picture could not be written")
            else:
                write_tables(path, t)
            self.toast.say("Saved.")
        except OSError as ex:
            self.toast.say("The file could not be saved: %s" % ex, 6000)


# ------------------------------------------------------------------ fitting peaks
class FitDialog(_Window):
    def __init__(self, parent, win, name, points, xname="", yname=""):
        super().__init__(parent, win, "Fit the peaks")
        self.curve, self.pts = name, sorted((float(a), float(b)) for a, b in points if math.isfinite(a) and math.isfinite(b))
        self.name = name + " peaks"
        self.shape, self.base, self.r = "gauss", 1, None
        self.plot = Plot(self.theme, xname, yname)
        self.left.addWidget(self.plot)
        s = self.side
        s.addWidget(QLabel(name, objectName="head", wordWrap=True))
        s.addWidget(segmented([("gauss", "Gauss"), ("lorentz", "Lorentz"), ("mixed", "Mixed")], "gauss", lambda k: self.go(shape=k), self.theme))
        s.addWidget(segmented([(0, "No base"), (1, "Flat"), (2, "Sloped")], 1, lambda k: self.go(base=k), self.theme))
        r = QHBoxLayout()
        r.addWidget(QLabel("Number of peaks"))
        r.addStretch()
        self.n = QSpinBox(minimum=1, maximum=8)
        self.n.setAccessibleName("Number of peaks")
        r.addWidget(self.n)
        s.addLayout(r)
        self.out = QTextBrowser()
        s.addWidget(self.out, 1)
        self.buttons()
        self.go(count=0)
        self.n.valueChanged.connect(lambda k: self.go(count=k))

    def go(self, count=None, shape=None, base=None):
        self.shape, self.base = shape or self.shape, self.base if base is None else base
        r = self.r = F.fit(self.pts, self.n.value() if count is None else count, self.shape, self.base)
        data = dict(name=self.curve, color=paint(1), kind="points", pts=self.pts)
        if not r:
            self.plot.show_lines([data])
            return self.out.setHtml("<b>No fit was found.</b> Try another shape or another number of peaks.")
        self.n.blockSignals(True)
        self.n.setValue(len(r["peaks"]))
        self.n.blockSignals(False)
        x = np.linspace(self.pts[0][0], self.pts[-1][0], 500)
        self.x, self.sum = x, F.value(r, self.shape, x)
        self.each = [r["b0"] + r["b1"] * x + F.shape(p, self.shape, x) for p in r["peaks"]]
        l = [data]
        if len(self.each) > 1:
            l += [dict(name="Peak %d" % (k + 1), color=paint(k + 2), kind="thin", pts=list(zip(x.tolist(), y.tolist()))) for k, y in enumerate(self.each)]
        self.plot.show_lines(l + [dict(name="Fit", color=paint(0), kind="line", pts=list(zip(x.tolist(), self.sum.tolist())))])
        h = []
        for k, p in enumerate(r["peaks"]):
            h.append("<p><b style='color:%s'>Peak %d at %s</b><br>width at half height %s<br>height %s<br>area %s%s</p>" % (
                paint(k + 2) if len(self.each) > 1 else paint(0), k + 1, pm(p["at"], p["d_at"]), pm(p["wide"], p["d_wide"]), pm(p["high"], p["d_high"]), g5(p["area"]),
                "<br>Lorentz share %.0f %%" % (p["part"] * 100) if self.shape == "mixed" else ""))
        b = "" if not self.base else "<br>Base line %s%s" % (g5(r["b0"]), " + %s \u00b7 x" % g5(r["b1"]) if self.base > 1 else "")
        self.out.setHtml("".join(h) + "<p>R\u00b2 = %.5f%s</p><p>\u00b1 is the uncertainty of the fit alone, not of reading the graph.</p>" % (r["r2"], b))

    def tables(self):
        if not self.r:
            return []
        a = [["Peak", "Position", "\u00b1 position", "Height", "\u00b1 height", "Width at half height", "\u00b1 width", "Area", "Lorentz share"]]
        for k, p in enumerate(self.r["peaks"]):
            a.append([k + 1, p["at"], p["d_at"], p["high"], p["d_high"], p["wide"], p["d_wide"], p["area"], p["part"] if self.shape == "mixed" else float(self.shape == "lorentz")])
        c = [["x", "fit"] + ["peak %d" % (k + 1) for k in range(len(self.each))]] + [[float(v) for v in q] for q in zip(self.x, self.sum, *self.each)]
        return [("Peaks", a), ("Fitted curve", c), ("Data", [["x", "y"]] + [list(q) for q in self.pts])]


# ------------------------------------------------------------------ curves of several papers
def keep_curve(win, parent, name, paper, points, sx="linear", sy="linear", dots=False, xname="", yname="", ask=True):
    pts = sorted([float("%.8g" % a), float("%.8g" % b)] for a, b in points if math.isfinite(a) and math.isfinite(b))
    if not pts:
        return False
    if ask:
        name, ok = QInputDialog.getText(parent, "Keep this curve", "A name that you recognize later:", QLineEdit.EchoMode.Normal, "%s, %s" % (name, paper[:40]))
        if not ok or not name.strip():
            return False
    if len(pts) > 4000:
        pts = pts[::len(pts) // 4000 + 1]
    win.set["curves"] = (win.set["curves"] + [dict(name=name.strip(), paper=paper, pts=pts, dots=bool(dots), on=True, sx=sx, sy=sy, x=xname, y=yname, id="%x" % int(time.time() * 1000))])[-60:]
    win.set.save()
    return True


class CompareWindow(_Window):
    """Curves that were kept, from any paper, in one plot."""

    def __init__(self, win):
        super().__init__(win, win, "Compare curves", (1080, 680))
        self.way = "asis"
        self.plot = Plot(self.theme)
        self.left.addWidget(self.plot)
        s = self.side
        s.addWidget(QLabel("Curves", objectName="head"))
        self.l = QListWidget()
        self.l.setAccessibleName("Kept curves")
        self.l.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.l.customContextMenuRequested.connect(self._menu)
        self.l.itemChanged.connect(self._changed)
        s.addWidget(self.l, 1)
        r = QHBoxLayout()
        for ic, tip, fn in (("peak", "Fit the peaks of the chosen curve", self.fit), ("trash", "Delete the chosen curve", self.drop)):
            b = tool_button(ic, tip, self.theme)
            b.clicked.connect(lambda _=False, fn=fn: fn())
            r.addWidget(b)
        r.addWidget(QLabel("Double-click a name to change it.", objectName="soft"))
        r.addStretch()
        s.addLayout(r)
        s.addWidget(segmented([("asis", "As they are"), ("top", "Highest = 1"), ("stack", "Stacked")], "asis", self._way, self.theme))
        have = self.set["curves"]
        self.plot.logx = any(c["sx"] == "log" for c in have if c["on"])
        self.plot.logy = any(c["sy"] == "log" for c in have if c["on"])
        r = QHBoxLayout()
        for a, n in (("logx", "x"), ("logy", "y")):
            r.addWidget(segmented([(False, n + " linear"), (True, "Log")], getattr(self.plot, a), lambda k, a=a: (setattr(self.plot, a, k), self.plot.update()), self.theme))
        s.addLayout(r)
        self.buttons()
        self.fill()

    def fill(self):
        self.l.blockSignals(True)
        k = self.l.currentRow()
        self.l.clear()
        for i, c in enumerate(self.set["curves"]):
            pm_ = QPixmap(28, 28)
            pm_.fill(QColor(paint(i)))
            pm_.setDevicePixelRatio(2)
            it = QListWidgetItem(QIcon(pm_), c["name"])
            it.setToolTip("%s\n%d points" % (c["paper"], len(c["pts"])))
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEditable)
            it.setCheckState(Qt.CheckState.Checked if c["on"] else Qt.CheckState.Unchecked)
            self.l.addItem(it)
        self.l.setCurrentRow(max(0, min(k, self.l.count() - 1)))
        self.l.blockSignals(False)
        self.show_()

    def _changed(self, it):
        c = self.set["curves"][self.l.row(it)]
        c["on"], c["name"] = it.checkState() == Qt.CheckState.Checked, it.text().strip() or c["name"]
        self.set.save()
        self.show_()

    def _way(self, k):
        self.way = k
        self.show_()

    def show_(self):
        out, up = [], 0.0
        for i, c in enumerate(self.set["curves"]):
            if not c["on"]:
                continue
            y = np.array([p[1] for p in c["pts"]])
            if self.way != "asis":
                lo, hi = (float(y.min()), float(y.max())) if self.way == "stack" else (0.0, float(y.max()))
                y = (y - lo) / ((hi - lo) or 1)
                if self.way == "stack":
                    y = y + up
                    up += 1.05
            out.append(dict(name=c["name"], color=paint(i), kind="points" if c["dots"] else "line", pts=list(zip([p[0] for p in c["pts"]], y.tolist()))))
        on = [c for c in self.set["curves"] if c["on"]]
        same = lambda k: next(iter({c.get(k, "") for c in on}), "") if len({c.get(k, "") for c in on}) == 1 else ""
        self.plot.xname, self.plot.yname = same("x"), same("y") if self.way == "asis" else "Highest = 1" if self.way == "top" else ""
        self.shown = out
        self.plot.show_lines(out)

    def _menu(self, pos):
        it = self.l.itemAt(pos)
        if it is None:
            return
        self.l.setCurrentItem(it)
        m = QMenu(self)
        m.addAction("Rename", lambda: self.l.editItem(it))
        m.addAction("Fit the Peaks", self.fit)
        m.addAction("Delete", self.drop)
        m.exec(self.l.viewport().mapToGlobal(pos))

    def fit(self):
        k = self.l.currentRow()
        if k >= 0:
            c = self.set["curves"][k]
            if len(c["pts"]) < 8:
                return self.toast.say("This curve has too few points for a fit.")
            self._fit = FitDialog(self, self.win, c["name"], c["pts"], c.get("x", ""), c.get("y", ""))
            self._fit.show()

    def drop(self):
        k = self.l.currentRow()
        if k >= 0:
            del self.set["curves"][k]
            self.set.save()
            self.fill()

    def tables(self):
        n = max([len(c["pts"]) for c in self.shown] + [0])
        head = [t for c in self.shown for t in (c["name"] + " x", c["name"] + " y")]
        return [("Curves", [head] + [[v for c in self.shown for v in (c["pts"][i] if i < len(c["pts"]) else ("", ""))] for i in range(n)])] if n else []


# ------------------------------------------------------------------ particle sizes
def sizes(v):
    """What is said about a list of lengths."""
    a = np.array(v, float)
    m, s = float(a.mean()), float(a.std(ddof=1)) if len(a) > 1 else 0.0
    return dict(n=len(a), mean=m, sd=s, cv=100 * s / m if m else 0.0, median=float(np.median(a)), low=float(a.min()), high=float(a.max()))


def bins(v, n=0):
    """[(from, to, count)] with round borders. n 0: a good number of them."""
    a = np.array(v, float)
    lo, hi = float(a.min()), float(a.max())
    if hi <= lo:
        return [(lo - .5, lo + .5, len(a))]
    if not n:
        q = np.subtract(*np.percentile(a, [75, 25]))
        w = 2 * q / len(a) ** (1 / 3)
        n = int(max(4, min(24, math.ceil((hi - lo) / w)))) if w > 0 else 6
    raw = (hi - lo) / n
    p = 10 ** math.floor(math.log10(raw))
    w = min((k * p for k in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10)), key=lambda q: abs(q - raw))
    a0 = math.floor(lo / w + 1e-9) * w
    k = np.floor((a - a0) / w + 1e-9).astype(int)
    c = np.bincount(k)
    return [(a0 + i * w, a0 + (i + 1) * w, int(q)) for i, q in enumerate(c)]


class SizesWindow(_Window):
    """A histogram of the distances that were measured on a paper."""

    def __init__(self, win, name, values, unit):
        super().__init__(win, win, "Particle sizes", (900, 580))
        self.name, self.v, self.unit = name + " sizes", list(values), unit
        self.plot = Plot(self.theme, "Size (%s)" % unit, "Number of particles")
        self.plot.zero = True
        self.left.addWidget(self.plot)
        s = self.side
        s.addWidget(QLabel(name, objectName="head", wordWrap=True))
        r = QHBoxLayout()
        r.addWidget(QLabel("Number of bars"))
        r.addStretch()
        self.n = QSpinBox(minimum=0, maximum=40, specialValueText="Automatic")
        self.n.setAccessibleName("Number of bars")
        self.n.valueChanged.connect(lambda _: self.go())
        r.addWidget(self.n)
        s.addLayout(r)
        self.out = QTextBrowser()
        s.addWidget(self.out, 1)
        self.buttons()
        self.go()

    def go(self):
        b, q = bins(self.v, self.n.value()), sizes(self.v)
        self.b = b
        l = [dict(name="Particles", color=paint(5), kind="bars", pts=b)]
        if q["sd"] > 0 and q["n"] > 4:
            x = np.linspace(min(b[0][0], q["mean"] - 3 * q["sd"]), max(b[-1][1], q["mean"] + 3 * q["sd"]), 200)
            y = q["n"] * (b[0][1] - b[0][0]) * np.exp(-((x - q["mean"]) / q["sd"]) ** 2 / 2) / (q["sd"] * math.sqrt(2 * math.pi))
            l.append(dict(name="Normal distribution", color=paint(0), kind="line", pts=list(zip(x.tolist(), y.tolist()))))
        self.plot.show_lines(l)
        u = self.unit
        self.out.setHtml("<p><b>%s %s</b><br>average \u00b1 standard deviation</p><p>%d particles<br>Spread %.1f %%<br>Median %s %s<br>Smallest %s, largest %s %s</p>%s" % (
            pm(q["mean"], q["sd"]), u, q["n"], q["cv"], "%.4g" % q["median"], u, "%.4g" % q["low"], "%.4g" % q["high"], u,
            "<p>Measure 100 or more particles for a size that others can trust.</p>" if q["n"] < 50 else ""))

    def tables(self):
        q = sizes(self.v)
        return [("Sizes", [["Number", "Size (%s)" % self.unit]] + [[k + 1, float(v)] for k, v in enumerate(self.v)]),
                ("Histogram", [["From", "To", "Particles"]] + [[float(a), float(b), n] for a, b, n in self.b]),
                ("Summary", [["Particles", q["n"]], ["Average", q["mean"]], ["Standard deviation", q["sd"]], ["Spread in %", q["cv"]], ["Median", q["median"]], ["Smallest", q["low"]], ["Largest", q["high"]], ["Unit", self.unit]])]


# ------------------------------------------------------------------ plots of colors
class _Map(QWidget):
    moved = Signal(object)              # (x, y) on the picture or None
    cut = Signal(object, object)        # two points
    framed = Signal(object)
    mark = Signal(str, int)

    def __init__(self, im, theme):
        super().__init__()
        self.im, self.k, self.t, self.d = im, 1.0, THEMES[theme], None
        self.tool, self.at, self.a, self.line = "look", None, None, None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("Plot of colors")

    def fit(self, w, h):
        self.k = max(.1, min(w / self.im.width(), h / self.im.height()))
        self.setFixedSize(int(self.im.width() * self.k), int(self.im.height() * self.k))

    def chips(self):
        if not self.d:
            return []
        out, k, d = [], self.k, self.d
        x0, y0, x1, y1 = [v * k for v in d["box"]]
        b = [v * k for v in d["bar"]]
        for a in "xyz":
            for i, m in enumerate(d[a].marks):
                t = "%.5g" % m["v"]
                w, p = 14 + 7.4 * len(t), m["p"] * k
                if a == "x":
                    r = QRectF(p - w / 2, y1 + 5, w, 20)
                elif a == "y":
                    r = QRectF(max(1, x0 - w - 5), p - 10, w, 20)
                else:
                    r = QRectF(min(self.width() - w - 1, b[2] + 4), p - 10, w, 20) if d["upright"] else QRectF(p - w / 2, min(self.height() - 21, b[3] + 4), w, 20)
                out.append((a, i, r, t, m["ok"]))
        return out

    def _in(self, q):
        b = self.d["box"]
        return min(b[2] - 1, max(b[0], q.x() / self.k)), min(b[3] - 1, max(b[1], q.y() / self.k))

    def mousePressEvent(self, e):
        q = e.position()
        if self.tool in ("plot", "bar"):
            self.a = (q.x() / self.k, q.y() / self.k)
            return
        for a, i, r, _, _ in self.chips():
            if r.contains(q):
                return self.mark.emit(a, i)
        if self.d and self.tool != "look":
            self.a = self._in(q)
            self._cut(q)

    def _cut(self, q):
        b, p = self.d["box"], self._in(q)
        self.line = ((b[0], p[1]), (b[2] - 1, p[1])) if self.tool == "across" else ((p[0], b[1]), (p[0], b[3] - 1)) if self.tool == "up" else (self.a, p)
        self.cut.emit(*self.line)
        self.update()

    def mouseMoveEvent(self, e):
        q = self.at = e.position()
        if self.a and self.tool in ("across", "up", "free"):
            self._cut(q)
        p = (q.x() / self.k, q.y() / self.k)
        b = self.d["box"] if self.d else None
        self.moved.emit(p if b and b[0] <= p[0] < b[2] and b[1] <= p[1] < b[3] else None)
        self.update()

    def mouseReleaseEvent(self, e):
        if self.a and self.tool in ("plot", "bar"):
            q = e.position()
            x, y = q.x() / self.k, q.y() / self.k
            b = [int(min(self.a[0], x)), int(min(self.a[1], y)), int(max(self.a[0], x)) + 1, int(max(self.a[1], y)) + 1]
            self.a = None
            self.framed.emit(b)
        self.a = None
        self.update()

    def leaveEvent(self, e):
        self.at = None
        self.moved.emit(None)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.Antialiasing)
        p.drawImage(QRectF(self.rect()), self.im)
        k = self.k
        if self.d:
            p.setPen(QPen(QColor("#0b5f66"), 1.6, Qt.PenStyle.DashLine))
            for b in (self.d["box"], self.d["bar"]):
                p.drawRect(QRectF(b[0] * k, b[1] * k, (b[2] - b[0]) * k, (b[3] - b[1]) * k))
            f = p.font()
            f.setPixelSize(12)
            p.setFont(f)
            for _, _, r, t, ok in self.chips():
                p.setPen(QPen(QColor("#0b5f66" if ok else "#b3261e"), 1 if ok else 2.2))
                p.setBrush(QColor("#e2f2f2" if ok else "#ffffff"))
                p.drawRoundedRect(r, 5, 5)
                p.setPen(QColor("#17242c"))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, t)
        if self.line and self.tool in ("across", "up", "free"):
            a, b = [QPointF(q[0] * k, q[1] * k) for q in self.line]
            p.setPen(QPen(QColor("#ffffff"), 4))
            p.drawLine(a, b)
            p.setPen(QPen(QColor("#17242c"), 1.8))
            p.drawLine(a, b)
        if self.at is not None and self.tool == "look" and self.d:
            for c, w in (("#ffffff", 3), ("#17242c", 1)):
                p.setPen(QPen(QColor(c), w))
                p.drawLine(QPointF(self.at.x(), 0), QPointF(self.at.x(), self.height()))
                p.drawLine(QPointF(0, self.at.y()), QPointF(self.width(), self.at.y()))
        if self.a and self.tool in ("plot", "bar") and self.at is not None:
            p.setPen(QPen(QColor("#c2410c"), 2))
            p.setBrush(QColor(194, 65, 12, 30))
            p.drawRect(QRectF(QPointF(self.a[0] * k, self.a[1] * k), self.at).normalized())


class FieldDialog(QDialog):
    """Contour and heat maps: every color becomes a number."""

    def __init__(self, win, image, a, words, d, paper, curves=None):
        super().__init__(win)
        self.win, self.set, self.theme = win, win.set, win.set["theme"]
        self.im, self.a, self.words, self.d, self.paper, self.curves = image, a, words, d, paper, curves
        self.box = tuple(d["box"]) if d else None
        self.setWindowTitle("Read a plot of colors")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1200, 780)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 16)
        lay.setSpacing(16)
        left = QVBoxLayout()
        row = QHBoxLayout()
        row.setSpacing(3)
        self.tb = {}
        for k, ic, tip in (("look", "cursor", "Look: the numbers under the mouse"), ("across", "cutx", "Cut across: drag up and down"), ("up", "cuty", "Cut up: drag left and right"), ("free", "cutfree", "Cut along any line: drag"),
                           ("plot", "fig", "Show where the plot is: drag from corner to corner"), ("bar", "bar", "Show where the color bar is: drag from corner to corner")):
            b = tool_button(ic, tip, self.theme, True, 38, "tool", 20)
            b.clicked.connect(lambda _=False, k=k: self.tool(k))
            row.addWidget(b)
            self.tb[k] = b
        row.addStretch()
        b = QPushButton("Read it as curves")
        b.setToolTip("When the colors are not values")
        b.clicked.connect(self._curves)
        b.setVisible(curves is not None)
        row.addWidget(b)
        left.addLayout(row)
        self.tell = QLabel(objectName="banner", wordWrap=True)
        self.tell.setMargin(10)
        left.addWidget(self.tell)
        self.map = _Map(image, self.theme)
        self.map.d = d
        self.map.moved.connect(self._moved)
        self.map.cut.connect(self._cut)
        self.map.framed.connect(self._framed)
        self.map.mark.connect(self._edit)
        self.area = QScrollArea()
        self.area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.area.setWidget(self.map)
        left.addWidget(self.area, 1)
        lay.addLayout(left, 1)
        w = QWidget()
        w.setFixedWidth(400)
        s = QVBoxLayout(w)
        s.setContentsMargins(0, 0, 0, 0)
        s.setSpacing(8)
        lay.addWidget(w)
        self.say = QLabel(" ", objectName="title")
        self.say.setMinimumHeight(76)
        self.say.setWordWrap(True)
        s.addWidget(self.say)
        self.seg = {}
        for k, items in (("x", [("linear", "x linear"), ("log", "Log")]), ("y", [("linear", "y linear"), ("log", "Log")]), ("z", [("linear", "colors linear"), ("log", "Log")])):
            self.seg[k] = segmented(items, d[k].scale if d else "linear", lambda v, k=k: self._scale(k, v), self.theme)
            s.addWidget(self.seg[k])
        s.addWidget(QLabel("The cut", objectName="head"))
        self.plot = Plot(self.theme)
        self.plot.setMinimumSize(300, 230)
        s.addWidget(self.plot, 1)
        row = QHBoxLayout()
        for t, tip, fn in (("Save the cut\u2026", "Excel, CSV or picture", self._save_cut), ("Keep to compare", "For Tools, Compare Curves", self._keep), ("Fit peaks", "Position, height, width and area", self._fit_peaks)):
            b = QPushButton(t)
            b.setToolTip(tip)
            b.setStyleSheet("padding: 7px 9px;")
            b.clicked.connect(lambda _=False, fn=fn: fn())
            row.addWidget(b)
        s.addLayout(row)
        b = QPushButton("Save the whole plot as a table\u2026", objectName="primary")
        b.setToolTip("Every cell with its x, y and value, for Excel or CSV")
        b.clicked.connect(lambda: self.save_all())
        s.addWidget(b)
        self.toast = Toast(self)
        self.line = []
        self._first = True
        self.tool("look")
        if d:
            self._middle()

    def showEvent(self, e):
        super().showEvent(e)
        if self._first:
            self._first = False
            QTimer.singleShot(0, self._fit)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self._fit)

    def _fit(self):
        v = self.area.viewport()
        self.map.fit(v.width() - 6, v.height() - 6)

    def _curves(self):
        self.close()
        self.curves()

    def tool(self, k):
        self.map.tool = k
        for n, b in self.tb.items():
            b.setChecked(n == k)
        self.map.update()
        self._tell()

    def _tell(self):
        d, bad = self.d, False
        if self.map.tool == "plot":
            t = "Drag over the plot, from corner to corner."
        elif self.map.tool == "bar":
            t = "Drag over the color bar. A little too much around it does not matter."
        elif not d:
            t, bad = "The plot was not found by itself. Take the last two tools and show where the plot and its color bar are.", True
        else:
            miss = [n for k, n in (("x", "x axis"), ("y", "y axis"), ("z", "color bar")) if not d[k].ready]
            off = sum(not m["ok"] for k in "xyz" for m in d[k].marks)
            if miss:
                t, bad = "The numbers of the %s could not be read. Set two values with a right-click on it." % " and the ".join(miss), True
            elif off:
                t, bad = "%d number%s look%s doubtful. Click the red ones to correct them." % (off, "" if off == 1 else "s", "s" if off == 1 else ""), True
            else:
                t = {"look": "Move the mouse over the plot to see its numbers. Click a number on an axis to correct it.", "across": "Drag up or down: the cut on the right follows.", "up": "Drag left or right: the cut on the right follows.",
                     "free": "Drag from one point to another."}[self.map.tool]
        self.tell.setText(t)
        self.tell.setStyleSheet("background: %s; color: #17242c; border-radius: 10px;" % ("#fdeceb" if bad else "#e3f3ec"))

    # ---- numbers
    def value(self, x, y):
        """(x, y, z, None or (from, to)) at a pixel of the picture"""
        d = self.d
        b = d["box"]
        i, j = min(d["nx"] - 1, int((x - b[0]) / (b[2] - b[0]) * d["nx"])), min(d["ny"] - 1, int((y - b[1]) / (b[3] - b[1]) * d["ny"]))
        p = d["pos"][j, i]
        z = float(C.values(d["z"], p))
        r = C.step_range(d, p) if p >= 0 else None
        return float(C.values(d["x"], x)), float(C.values(d["y"], y)), z, tuple(sorted(float(C.values(d["z"], q)) for q in r)) if r else None

    def _moved(self, q):
        if not self.d or q is None:
            return self.say.setText(" ")
        x, y, z, r = self.value(*q)
        f = lambda v: g5(v) if math.isfinite(v) else "?"
        self.say.setText("x = %s     y = %s<br>%s" % (f(x), f(y), "no value here" if not math.isfinite(z) else "%s to %s" % (f(r[0]), f(r[1])) if r else "value = %s" % f(z)))

    def _middle(self):
        b = self.d["box"]
        y = (b[1] + b[3]) / 2
        self.map.line = ((b[0], y), (b[2] - 1, y))
        self._cut(*self.map.line)

    def _cut(self, a, b):
        d = self.d
        if not d:
            return
        n = 400
        if abs(a[1] - b[1]) < 1:
            n, way = d["nx"], "x"
        elif abs(a[0] - b[0]) < 1:
            n, way = d["ny"], "y"
        else:
            way = "s"
        t = (np.arange(n) + .5) / n
        px, py = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        q = d["box"]
        i = np.clip(((px - q[0]) / (q[2] - q[0]) * d["nx"]).astype(int), 0, d["nx"] - 1)
        j = np.clip(((py - q[1]) / (q[3] - q[1]) * d["ny"]).astype(int), 0, d["ny"] - 1)
        z = C.values(d["z"], d["pos"][j, i])
        x, y = C.values(d["x"], px), C.values(d["y"], py)
        s = x if way == "x" else y if way == "y" else t * 100
        self.way, self.line = way, [(float(u), float(v), float(w), float(k)) for u, v, w, k in zip(s, z, x, y) if math.isfinite(u) and math.isfinite(v)]
        self.where = "at y = %s" % g5(float(y[0])) if way == "x" else "at x = %s" % g5(float(x[0])) if way == "y" else "along a line"
        self.plot.xname = (d["xtitle"] or "x") if way == "x" else (d["ytitle"] or "y") if way == "y" else "% of the line"
        self.plot.logx = way != "s" and d[way].scale == "log"
        self.plot.logy = d["z"].scale == "log"
        self.plot.yname = "Value " + self.where
        self.plot.show_lines([dict(name="Cut", color=paint(0), kind="line", pts=[r[:2] for r in self.line])] if self.line else [])

    def _again(self):
        if self.d and self.map.line:
            self._cut(*self.map.line)
        self._tell()
        self.map.update()

    def _scale(self, k, v):
        if self.d:
            self.d[k].set_scale(v)
            self._again()

    def _edit(self, a, i):
        m = self.d[a].marks[i]
        t, ok = QInputDialog.getText(self, "Number on the axis", "What stands there? Leave it empty to remove this number.", QLineEdit.EchoMode.Normal, "%.6g" % m["v"])
        if not ok:
            return
        if not t.strip():
            del self.d[a].marks[i]
        else:
            v = G.value_of(t.strip())
            if v is None:
                return self.toast.say("\u201c%s\u201d is not a number." % t)
            m["v"] = v
        self.d[a].fit()
        self._again()

    def contextMenuEvent(self, e):
        """Two values by hand: right-click beside a mark of an axis."""
        q = self.map.mapFromGlobal(e.globalPos())
        if not self.d or not self.map.rect().contains(q):
            return
        x, y = q.x() / self.map.k, q.y() / self.map.k
        b, up = self.d["box"], self.d["upright"]
        m = QMenu(self)
        for k, n, p in (("x", "x Axis Here Is\u2026", x), ("y", "y Axis Here Is\u2026", y), ("z", "Color Bar Here Is\u2026", y if up else x)):
            m.addAction(n, lambda k=k, p=p: self._add(k, p))
        m.exec(e.globalPos())

    def _add(self, k, p):
        t, ok = QInputDialog.getText(self, "Number on the axis", "The value at this place:")
        v = G.value_of(t.strip()) if ok and t.strip() else None
        if v is None:
            return
        ax = self.d[k]
        l = [(m["v"], m["p"]) for m in ax.marks if abs(m["p"] - p) > 6] + [(v, float(p))]
        self.d[k] = G.Axis(sorted(l, key=lambda q: q[1]), ax.scale)
        self._again()

    def _framed(self, b):
        k = self.map.tool
        if b[2] - b[0] < 5 or b[3] - b[1] < 5:
            return
        if k == "plot":
            self.box = tuple(b)
            bar = self.d["bar"] if self.d else None
        else:
            bar = b
        if self.box is None:
            return self.tool("plot")
        if bar is None:
            return self.tool("bar")
        d = C.field(self.a, self.words, self.box, bar)
        if d is None:
            return self.toast.say("There is no color bar there. Try again.")
        if self.d:                                               # numbers that were read well before stay
            for q in ("x", "y") if k == "bar" else ("z",):
                if self.d[q].ready and not d[q].ready:
                    d[q] = self.d[q]
        self.d = self.map.d = d
        self.map.line = None
        self.tool("look")
        self._middle()

    # ---- taking it along
    def cut_tables(self):
        return [("Cut " + self.where[:20], [[self.plot.xname, "Value", "x", "y"]] + [list(r) for r in self.line])] if self.line else []

    def _save_cut(self, path=None):
        t = self.cut_tables()
        if not t:
            return self.toast.say("Make a cut first.")
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Save the cut", os.path.join(self.win._dir(), safe_name("%s cut %s" % (self.paper[:50], self.where)) + ".xlsx"), "Excel file (*.xlsx);;CSV file (*.csv);;Picture (*.png)")
        if path:
            self._write(path if os.path.splitext(path)[1] else path + ".xlsx", t)

    def _write(self, path, t):
        try:
            if path.lower().endswith(".png"):
                if not self.plot.picture().save(path):
                    raise OSError("the picture could not be written")
            else:
                write_tables(path, t)
            self.toast.say("Saved.")
        except OSError as ex:
            self.toast.say("The file could not be saved: %s" % ex, 6000)

    def _keep(self):
        if not self.line:
            return self.toast.say("Make a cut first.")
        if keep_curve(self.win, self, "Cut " + self.where, self.paper, [r[:2] for r in self.line], "log" if self.plot.logx else "linear", self.d["z"].scale, False, self.plot.xname):
            self.toast.say("Kept. See Tools \u203a Compare Curves.")

    def _fit_peaks(self):
        if len(self.line) < 8:
            return self.toast.say("This cut has too few points for a fit.")
        self._fd = FitDialog(self, self.win, "Cut " + self.where, [r[:2] for r in self.line], self.plot.xname, self.plot.yname)
        self._fd.show()

    def grid(self):
        d = self.d
        b = d["box"]
        x = C.values(d["x"], b[0] + (np.arange(d["nx"]) + .5) * (b[2] - b[0]) / d["nx"])
        y = C.values(d["y"], b[1] + (np.arange(d["ny"]) + .5) * (b[3] - b[1]) / d["ny"])
        return x, y, C.values(d["z"], d["pos"])

    def save_all(self, path=None):
        if not self.d or not all(self.d[k].ready for k in "xyz"):
            return self.toast.say("The numbers of the axes and of the color bar are needed first.")
        if not path:
            path, _ = QFileDialog.getSaveFileName(self, "Save the whole plot", os.path.join(self.win._dir(), safe_name(self.paper[:60] + " plot") + ".xlsx"), "Excel file (*.xlsx);;CSV file (*.csv)")
        if not path:
            return
        x, y, z = self.grid()
        n = lambda v: float("%.6g" % v) if math.isfinite(v) else ""
        grid = [["y \\ x"] + [n(v) for v in x]] + [[n(y[j])] + [n(v) for v in z[j]] for j in range(len(y))]
        if path.lower().endswith(".csv"):
            t = [("List", [["x", "y", "value"]] + [[n(x[i]), n(y[j]), n(z[j, i])] for j in range(len(y)) for i in range(len(x)) if math.isfinite(z[j, i])])]
        else:
            t = [("Grid", grid)] + ([(("Cut"), self.cut_tables()[0][1])] if self.line else [])
        self._write(path if os.path.splitext(path)[1] else path + ".xlsx", t)
