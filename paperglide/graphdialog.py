"""The window for reading a graph: the app proposes, you have the last word."""
from __future__ import annotations

import copy
import csv
import io
import json
import os
import re
import threading
import zipfile

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractSpinBox, QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPushButton,
                               QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import graphread as G
from . import sheets
from .theme import THEMES
from .widgets import segmented, tool_button

TOOLS = (("move", "move", "Move points: drag a point, or click it and use the arrow keys (Q and W: the point before and after)"), ("add", "addpt", "Add points: click beside the line, the point jumps to its middle (with Alt it stays where you click)"), ("erase", "erase", "Erase points: drag over them"),
         ("draw", "pen", "Draw over: your stroke replaces that part of the curve"), ("pick", "pick", "Find a curve by its color: click on it"),
         ("area", "area", "Read only a part: drag a frame. With Shift, leave that part out."))
COLORS = ("#c0166a", "#1d5fb4", "#2f7d32", "#c2410c", "#6d28d9", "#0b5f66")


def fmt(v):
    return "%.5g" % v


class Canvas(QWidget):
    """The picture with everything that was found on top of it. The numbers that were read stand on rulers beside it, never on it.

    All places are pixels of the picture times the zoom; the left ruler shifts them by LEFT."""
    LEFT, LOW = 62, 32
    changed = Signal()                  # after a change by hand
    before = Signal()                   # just before one, for undo
    picked = Signal(float, float)
    mark = Signal(str, int)             # an axis number was clicked
    clicked = Signal(float, float)
    framed = Signal(object)             # (x0, y0, x1, y1, read) was drawn, or None for a click

    def __init__(self, img, theme):
        super().__init__()
        self.im, self.k, self.t = img, 1.0, THEMES[theme]
        self.curves, self.cur, self.axes, self.box = [], 0, None, (0, 0, 1, 1)
        self.tool, self.at, self.drag, self.stroke = "move", None, None, []
        self.steps = {}                 # X1, X2, Y1, Y2 while the axes are set by hand, 1 to 4 for the corners
        self.areas, self.frame = [], None
        self.sel, self.nudged = None, False
        self.bare = False               # Space is held: the picture alone
        self.over, self.warn, self.solid = None, [], False       # a fit, the parts where it leaves the printed line, and points as dots
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAccessibleName("Graph")
        self.setCursor(Qt.CursorShape.CrossCursor)

    def zoom(self, k):
        self.k = max(.15, min(8, k))
        self.setFixedSize(int(self.im.width() * self.k) + self.LEFT, int(self.im.height() * self.k) + self.LOW)
        self.update()

    def set_image(self, im):
        self.im = im
        self.zoom(self.k)

    def curve(self):
        return self.curves[self.cur] if 0 <= self.cur < len(self.curves) else None

    def handles(self, c):
        """Indexes of the points that can be grabbed: all of a few, some of many, and the doubtful ones."""
        p = c["points"]
        n = max(1, round(len(p) / max(12, min(70, self.width() / 14))))
        return [i for i in range(len(p)) if i % n == 0 or p[i][2] or i == len(p) - 1 or i == self.sel]

    def _near(self, pos, r=11):
        c = self.curve()
        if not c:
            return None
        best = min(((abs(c["points"][i][0] * self.k - pos.x()) + abs(c["points"][i][1] * self.k - pos.y()), i) for i in self.handles(c)), default=None)
        return best[1] if best and best[0] < r else None

    def _near_end(self, pos, r=9):
        """The end of an error bar under the pointer: (point, 3 upper or 4 lower)."""
        c = self.curve()
        best = min(((abs(p[0] * self.k - pos.x()) + abs(p[e] * self.k - pos.y()), i, e) for i, p in enumerate(c["points"]) if len(p) > 4 for e in (3, 4)), default=None) if c else None
        return best[1:] if best and best[0] < r else None

    def chips(self):
        """[(which axis, index, rectangle, text, ok)] for the numbers on the rulers."""
        if not self.axes:
            return []
        out, k = [], self.k
        fm = QFontMetrics(self._font())
        for a, ax in (("x", self.axes[0]), ("y", self.axes[1])):
            for i, m in enumerate(ax.marks):
                t = fmt(m["v"])
                w = 10 + fm.horizontalAdvance(t)
                r = QRectF(m["p"] * k - w / 2, self.im.height() * k + 9, w, 20) if a == "x" else QRectF(-10 - w, m["p"] * k - 10, w, 20)
                out.append((a, i, r, t, m["ok"]))
        return out

    def _font(self):
        f = QFont(self.font())
        f.setPixelSize(13)
        return f

    def _pos(self, e):
        return e.position() - QPointF(self.LEFT, 0)

    # ---- mouse
    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self.setFocus()
        pos = self.at = self._pos(e)
        x, y = pos.x() / self.k, pos.y() / self.k
        alt = bool(e.modifiers() & Qt.KeyboardModifier.AltModifier)
        if self.tool in ("axes", "corners"):
            return self.clicked.emit(x, y)
        for a, i, r, _, _ in self.chips():
            if r.adjusted(-3, -3, 3, 3).contains(pos):
                return self.mark.emit(a, i)
        if not (0 <= x < self.im.width() and 0 <= y < self.im.height()):
            return
        if self.tool == "pick":
            return self.picked.emit(x, y)
        if self.tool == "area":
            self.frame = [x, y, x, y, not e.modifiers() & Qt.KeyboardModifier.ShiftModifier]
            return self.update()
        c = self.curve()
        if not c:
            return
        self.nudged = False
        if self.tool == "move":
            q = self._near_end(pos)
            i = self._near(pos)
            self.sel = i
            if i is not None:
                self.before.emit()
                hs = self.handles(c)
                dense = c["kind"] == "line" and len(hs) < len(c["points"])
                reach = 0
                if dense:
                    n = hs.index(i)
                    q = c["points"]
                    reach = max(q[hs[min(n + 1, len(hs) - 1)]][0] - q[i][0], q[i][0] - q[hs[max(0, n - 1)]][0], 1)
                self.drag = (i, reach, [list(p) for p in c["points"]])
            elif q:
                self.before.emit()
                self.drag = ("end", *q)
        elif self.tool == "add":
            self.before.emit()
            if not alt:                 # to the middle of the line or symbol next to the click
                x, y = G.snap(self.pixels(), x, y, max(3, 9 / self.k), c["color"], c["kind"] == "points" and not self.solid)
            p = [x, y, False]
            c["points"] = sorted(c["points"] + [p], key=lambda p: p[0])
            self.sel = next(i for i, q in enumerate(c["points"]) if q is p)
            self.changed.emit()
        elif self.tool == "erase":
            self.before.emit()
            self.sel = None
            self.drag = "erase"
            self._erase(x, y)
        elif self.tool == "draw":
            self.before.emit()
            self.sel = None
            self.stroke = [(x, y)]
        self.update()

    def pixels(self):
        im = self.im
        if getattr(self, "_px", (None,))[0] is not im:
            self._px = im, np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 3].reshape(im.height(), im.width(), 3).copy()
        return self._px[1]

    def mouseMoveEvent(self, e):
        self.at = self._pos(e)
        x, y = self.at.x() / self.k, self.at.y() / self.k
        if self.frame:
            self.frame[2:4] = [min(max(0, x), self.im.width()), min(max(0, y), self.im.height())]
        elif self.drag == "erase":
            self._erase(x, y)
        elif self.drag and self.drag[0] == "end":
            self.curve()["points"][self.drag[1]][self.drag[2]] = y
        elif self.drag:
            i, reach, start = self.drag
            self.curve()["points"] = l = G.move_point(start, i, x, y, reach)
            if reach <= 0:
                self.sel = min(range(len(l)), key=lambda k: abs(l[k][0] - x) + abs(l[k][1] - y))
        elif self.stroke:
            self.stroke.append((x, y))
        self.update()

    def mouseReleaseEvent(self, e):
        if self.frame:
            f, self.frame = self.frame, None
            big = abs(f[2] - f[0]) * self.k > 6 and abs(f[3] - f[1]) * self.k > 6
            self.framed.emit((min(f[0], f[2]), min(f[1], f[3]), max(f[0], f[2]), max(f[1], f[3]), f[4]) if big else None)
        elif self.stroke:
            c = self.curve()
            if len(self.stroke) > 3:
                c["points"] = G.draw_over(c["points"], self.stroke)
            self.stroke = []
            self.changed.emit()
        elif self.drag:
            self.changed.emit()
        self.drag = None
        self.update()

    def _erase(self, x, y):
        c, r = self.curve(), 10 / self.k
        c["points"] = [p for p in c["points"] if (p[0] - x) ** 2 + (p[1] - y) ** 2 > r * r]

    def enterEvent(self, e):
        w = self.window().focusWidget()
        if not isinstance(w, (QLineEdit, QAbstractSpinBox)):
            self.setFocus()

    def leaveEvent(self, e):
        self.at = None
        self.bare = False
        self.update()

    # ---- keys
    def keyPressEvent(self, e):
        K, c = Qt.Key, self.curve()
        k = e.key()
        if k == K.Key_Space:
            self.bare = True
            return self.update()
        step = {K.Key_Left: (-1, 0), K.Key_Right: (1, 0), K.Key_Up: (0, -1), K.Key_Down: (0, 1)}.get(k)
        if c and c["points"] and k in (K.Key_Q, K.Key_W):
            hs = self.handles(c)
            i = hs.index(self.sel) if self.sel in hs else -1
            self.sel, self.nudged = hs[(i + (1 if k == K.Key_W else -1)) % len(hs)], False
            return self.update()
        if c and self.sel is not None and self.sel < len(c["points"]):
            if step:
                if not self.nudged:
                    self.before.emit()
                    self.nudged = True
                n = (5 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1) / max(1, self.k)
                p = c["points"][self.sel]
                p[0], p[1], p[2] = p[0] + step[0] * n, p[1] + step[1] * n, False
                c["points"].sort(key=lambda q: q[0])
                self.sel = next(i for i, q in enumerate(c["points"]) if q is p)
                self.changed.emit()
                return self.update()
            if k in (K.Key_Delete, K.Key_Backspace):
                self.before.emit()
                del c["points"][self.sel]
                self.sel = None
                self.changed.emit()
                return self.update()
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key.Key_Space and not e.isAutoRepeat():
            self.bare = False
            return self.update()
        super().keyReleaseEvent(e)

    # ---- drawing
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.Antialiasing)
        p.setFont(self._font())
        k, W, H = self.k, self.im.width() * self.k, self.im.height() * self.k
        p.translate(self.LEFT, 0)
        p.drawImage(QRectF(0, 0, W, H), self.im)
        if self.tool not in ("axes", "corners") and self.axes:
            self._rulers(p, W, H)
        if self.bare:
            return
        p.save()
        p.setClipRect(QRectF(0, 0, W, H))
        for q in self.areas + ([self.frame] if self.frame else []):
            r = QRectF(q[0] * k, q[1] * k, (q[2] - q[0]) * k, (q[3] - q[1]) * k).normalized()
            p.setPen(QPen(QColor("#0b5f66" if q[4] else "#b3261e"), 1.6, Qt.PenStyle.DashLine))
            p.setBrush(QColor(255, 255, 255, 0) if q[4] else QColor(120, 128, 134, 70))
            p.drawRect(r)
        for l in self.warn:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(234, 120, 30, 110), 13, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(self._path(l))
        for n, c in sorted(enumerate(self.curves), key=lambda q: q[0] == self.cur):
            on = n == self.cur
            if self.over is not None and not on:
                continue
            col = QColor(c["show"])
            if c["kind"] == "line" and len(c["points"]) > 1 and self.over is None:
                soft = QColor(col)                              # so soft that the printed line stays visible in it
                soft.setAlpha(150 if on else 75)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(soft, 4.4 if on else 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawPath(self._path(c["points"]))
            if on or c["kind"] == "points":
                self._points(p, c, col, on)
        if self.over:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#0b7a55"), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            for l in self.over:
                p.drawPath(self._path(l))
            if self.solid and self.curve():
                self._points(p, self.curve(), QColor("#1d5fb4"), True)
        for n, (x, y) in self.steps.items():
            c = QColor("#1d5fb4" if n[0] == "X" else "#c2410c")
            q = QPointF(x * k, y * k)
            p.setPen(QPen(c, 2))
            p.drawLine(q - QPointF(9, 0), q + QPointF(9, 0))
            p.drawLine(q - QPointF(0, 9), q + QPointF(0, 9))
            p.drawText(q + QPointF(8, -8), n)
        if self.stroke:
            p.setPen(QPen(QColor("#0b5f66"), 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(self._path(self.stroke))
        if self.at is not None and self.tool == "erase":
            p.setPen(QPen(QColor("#33404b"), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(self.at, 10, 10)
        p.restore()
        if self.at is not None and 0 <= self.at.x() <= W and 0 <= self.at.y() <= H:
            self._magnifier(p)

    def _path(self, l):
        k = self.k
        path = QPainterPath(QPointF(l[0][0] * k, l[0][1] * k))
        for q in l[1:]:
            path.lineTo(q[0] * k, q[1] * k)
        return path

    def _points(self, p, c, col, on):
        """Separate points are open rings around the printed symbol; the ones on a line appear near the pointer."""
        k, near = self.k, 80
        dots = c["kind"] == "points"
        all_ = self.solid and len(c["points"]) <= 160
        for i in (range(len(c["points"])) if dots or all_ else self.handles(c)):
            q = c["points"][i]
            x, y, bad = q[0] * k, q[1] * k, q[2]
            if len(q) > 4:
                p.setPen(QPen(col, 1.4))
                p.drawLine(QPointF(x, q[3] * k), QPointF(x, q[4] * k))
                for v in (q[3] * k, q[4] * k):
                    p.drawLine(QPointF(x - 5, v), QPointF(x + 5, v))
            if not (dots or bad or all_ or i == self.sel) and (self.at is None or abs(self.at.x() - x) > near or abs(self.at.y() - y) > near):
                continue
            if on and i == self.sel:
                p.setPen(QPen(QColor("#c2410c"), 2))
                p.setBrush(QColor(255, 255, 255, 210))
                p.drawEllipse(QPointF(x, y), 5.4, 5.4)
            elif bad:
                p.setPen(QPen(QColor("#b3261e"), 1.8))
                p.setBrush(QColor(255, 211, 207, 200))
                p.drawEllipse(QPointF(x, y), 5, 5)
            elif self.solid:
                p.setPen(QPen(QColor("#ffffff"), 1))
                p.setBrush(col)
                p.drawEllipse(QPointF(x, y), 3.8, 3.8)
            else:
                p.setPen(QPen(col, 1.7 if on else 1.2))
                p.setBrush(Qt.BrushStyle.NoBrush if dots else QColor(255, 255, 255, 225))
                p.drawEllipse(QPointF(x, y), *((max(5.0, 4.5 * k),) * 2 if dots else (3.3, 3.3)))

    def _rulers(self, p, W, H):
        t = self.t
        night = QColor(t["panel"]).lightness() < 128
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1f3a3c" if night else "#e2f2f2"))
        p.drawRoundedRect(QRectF(-self.LEFT, 0, self.LEFT - 6, H), 7, 7)
        p.drawRoundedRect(QRectF(0, H + 5, W, self.LOW - 6), 7, 7)
        ink = QColor("#a9dcdc" if night else "#0b4a50")
        last = {"x": -1e9, "y": None}
        for a, i, r, s, ok in self.chips():
            at = self.axes[0 if a == "x" else 1].marks[i]["p"] * self.k
            c = ink if ok else QColor("#ff8a80" if night else "#b3261e")
            p.setPen(QPen(c, 1.5))
            if a == "x":
                p.drawLine(QPointF(at, H + 5), QPointF(at, H + 9))
            else:
                p.drawLine(QPointF(-11, at), QPointF(-6, at))
            over = self.at is not None and r.adjusted(-3, -3, 3, 3).contains(self.at)
            if a == "x" and r.left() < last["x"] and ok and not over:
                continue                                        # its mark is there; the numbers beside it say enough
            if a == "x":
                last["x"] = r.right()
            if not ok or over:
                p.setPen(QPen(c, 1.6))
                p.setBrush(QColor("#ffffff"))
                p.drawRoundedRect(r, 5, 5)
                c = QColor("#17242c") if ok else QColor("#b3261e")
            p.setPen(c)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, s)

    def _magnifier(self, p):
        k, R = self.k, 54
        m = max(4 * k, 4)
        c = QPointF(self.at)
        v = self.visibleRegion().boundingRect().translated(-self.LEFT, 0)
        o = QPointF(v.right() - R - 12, v.top() + R + 12)
        if (c - o).manhattanLength() < R * 2.2:
            o = QPointF(max(0, v.left()) + R + 12, v.top() + R + 12)
        clip = QPainterPath()
        clip.addEllipse(o, R, R)
        p.save()
        p.setClipPath(clip)
        full = QRectF(o.x() - R, o.y() - R, 2 * R, 2 * R)
        p.fillRect(full, QColor("#ffffff"))
        s = R / m
        p.drawImage(full, self.im, QRectF(c.x() / k - s, c.y() / k - s, 2 * s, 2 * s))
        q = self.curve()
        if q:
            p.setPen(QPen(QColor("#b3261e"), 1.4))
            for t in q["points"]:
                z = QPointF(o.x() + (t[0] - c.x() / k) * m, o.y() + (t[1] - c.y() / k) * m)
                if abs(z.x() - o.x()) < R and abs(z.y() - o.y()) < R:
                    p.drawEllipse(z, 1.6, 1.6)
        p.setPen(QPen(QColor("#0b5f66"), 1))
        p.drawLine(o - QPointF(R, 0), o + QPointF(R, 0))
        p.drawLine(o - QPointF(0, R), o + QPointF(0, R))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#33404b"), 1.5))
        p.drawEllipse(o, R, R)


class GraphDialog(QDialog):
    STEPS = [("X1", "Click a known point on the x axis"), ("X2", "Click a second known point on the x axis"),
             ("Y1", "Click a known point on the y axis"), ("Y2", "Click a second known point on the y axis")]
    _words = Signal(object)

    def __init__(self, parent, img: QImage, theme, last_dir="", words=(), can_ocr=False, paper="", as_field=None, work=None):
        super().__init__(parent)
        self.paper, self.as_field = paper, as_field                  # as_field(words): shows the picture as a plot of colors
        self.setWindowTitle("Read a graph")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1180, 760)
        self.last_dir, self.theme = last_dir, theme
        self.img = img.convertToFormat(QImage.Format.Format_RGB888)
        im = self.img
        self.a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 3].reshape(im.height(), im.width(), 3).copy()
        self._undo, self._redo = [], []
        self.areas, self.grid, self._fd = [], True, None
        self._build(theme)
        self.words = list(words)
        if work:
            self._load(work)
        else:
            self._read()
        self._first = True
        if not (self.x.ready and self.y.ready) and can_ocr:
            self._say("Looking for the numbers on the axes\u2026")
            self._words.connect(self._got_words)

            def go():
                try:
                    from . import ocr
                    self._words.emit(ocr.words_in(self.a))
                except Exception:
                    try:
                        self._words.emit(None)
                    except RuntimeError:
                        pass
            threading.Thread(target=go, daemon=True).start()

    def _read(self):
        g = G.read_graph(self.a, self.words, self.areas, self.grid)
        self.box, self.x, self.y = g["box"], g["x"], g["y"]
        self.xtitle, self.ytitle = g["xtitle"], g["ytitle"]
        self.curves = []
        self._others = [c["color"] for c in g["curves"] if QColor(c["color"]).saturation() >= 60]
        for c in g["curves"]:
            self._new(c)
        self._others = ()
        self.cv.cur = 0
        self._sync()

    def _got_words(self, w):
        if w and not self._undo:
            self.words = w
            self._read()
        self._refresh()

    def _new(self, c):
        q = QColor(c["color"])
        # shown in a strong color that differs from the printed line, so mistakes are easy to see
        if q.lightness() < 40 or q.saturation() < 60:
            other = [QColor(k["show"]) for k in self.curves] + [QColor(k) for k in getattr(self, "_others", ())]
            far = lambda k: min([abs(QColor(k).red() - o.red()) + abs(QColor(k).green() - o.green()) + abs(QColor(k).blue() - o.blue()) for o in other], default=999)
            i = len(self.curves)
            c["show"] = max((COLORS[(i + n) % len(COLORS)] for n in range(len(COLORS))), key=lambda k: min(far(k), 160))
        else:
            c["show"] = c["color"]
        c["ok"] = False
        self.curves.append(c)

    def _read_curves(self):
        """After a change of the area: the same axes, the curves again."""
        g = G.read_graph(self.a, self.words, self.areas, self.grid)
        if not (self.x.ready and self.y.ready):
            self.box, self.x, self.y = g["box"], g["x"], g["y"]
        self.curves = []
        self._others = [c["color"] for c in g["curves"] if QColor(c["color"]).saturation() >= 60]
        for c in g["curves"]:
            self._new(c)
        self._others = ()
        self.cv.cur, self.cv.sel = 0, None
        self._sync()

    def _framed(self, f):
        if f is None and not self.areas:
            return self._say("Drag a frame around the part that you want to read. With Shift, that part is left out.")
        self._keep()
        self.areas = [] if f is None else self.areas + [f]
        self._read_curves()
        self._say("The whole graph is read again." if f is None else "Only the framed part was read." if f[4] else "The gray part was left out.")

    def _grid(self, on):
        if on != self.grid:
            self._keep()
            self.grid = on
            self._read_curves()

    def _bars(self):
        c = self.cv.curve()
        if not c or not c["points"]:
            return
        p, n = G.error_bars(self.a, c["color"], c["points"])
        if not n:
            return self._say("No error bars were found on these points.", True)
        self._keep()
        c["points"] = p
        self._sync()
        self._say("%d of %d points have an error bar. Drag an end to correct it." % (n, len(p)))

    # ---- scans that lie askew
    def _turn(self):
        s = G.tilt(self.a)
        if not s:
            return self._say("The graph is straight already.")
        self._new_picture(*G.turned(self.a, s), "Turned by %.1f\u00b0." % abs(np.degrees(np.arctan(s))))

    def _corners(self):
        self.cv.steps = {}
        self.hand.hide()
        self._tool("corners")

    def _new_picture(self, a, M, text):
        self._keep()
        self.a = a
        self.img = QImage(a.tobytes(), a.shape[1], a.shape[0], 3 * a.shape[1], QImage.Format.Format_RGB888).copy()
        self.words = G.moved_words(self.words, M)
        self.areas = []
        self.cv.sel = None
        self._read()
        self._say(text + " The graph was read again.")

    # ---- the window
    def _build(self, theme):
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 16)
        lay.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(3)
        self.tb = {}
        for k, ic, tip in TOOLS:
            b = tool_button(ic, tip, theme, True, 38, "tool", 20)
            b.clicked.connect(lambda _=False, k=k: self._tool(k))
            row.addWidget(b)
            self.tb[k] = b
        self.b_turn = tool_button("straight", "Straighten a scan or a photo", theme, size=38)
        self.b_turn.setPopupMode(self.b_turn.ToolButtonPopupMode.InstantPopup)
        m = QMenu(self.b_turn)
        m.addAction("Straighten by itself", self._turn)
        m.addAction("Click the four corners of the plot\u2026", self._corners)
        self.b_turn.setMenu(m)
        self.b_turn.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        row.addWidget(self.b_turn)
        row.addStretch()
        self.b_field = QPushButton("The colors are values")
        self.b_field.setToolTip("Contour plots and heat maps with a color bar")
        self.b_field.clicked.connect(lambda: (self.close(), self.as_field(self.words)))
        self.b_field.setVisible(self.as_field is not None)
        row.addWidget(self.b_field)
        for n, ic, tip, f in (("undo", "undo", "Undo (Ctrl+Z)", self.undo), ("redo", "redo", "Redo (Ctrl+Y)", self.redo), ("out", "minus", "Zoom out", lambda: self.cv.zoom(self.cv.k / 1.25)),
                              ("in", "plus", "Zoom in", lambda: self.cv.zoom(self.cv.k * 1.25))):
            b = tool_button(ic, tip, theme, size=38)
            b.clicked.connect(f)
            row.addWidget(b)
            self.tb[n] = b
        left.addLayout(row)
        self.tell = QLabel(objectName="banner", wordWrap=True)
        self.tell.setMargin(10)
        left.addWidget(self.tell)
        self.cv = Canvas(self.img, theme)
        self.cv.before.connect(self._keep)
        self.cv.changed.connect(self._touched)
        self.cv.picked.connect(self._pick)
        self.cv.mark.connect(self._edit_mark)
        self.cv.clicked.connect(self._step_click)
        self.cv.framed.connect(self._framed)
        self.area = QScrollArea()
        self.area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.area.setWidget(self.cv)
        left.addWidget(self.area, 1)
        lay.addLayout(left, 1)
        w = QWidget()
        w.setFixedWidth(316)
        r = QVBoxLayout(w)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(8)
        lay.addWidget(w)
        r.addWidget(QLabel("Axes", objectName="head"))
        self.sx = segmented([("linear", "x linear"), ("log", "Log"), ("inverse", "1/x")], "linear", lambda k: self._scale("x", k))
        self.sy = segmented([("linear", "y linear"), ("log", "Log")], "linear", lambda k: self._scale("y", k))
        r.addWidget(self.sx)
        r.addWidget(self.sy)
        self.b_axes = QPushButton("Set the axes by clicking")
        self.b_axes.clicked.connect(self._by_hand)
        r.addWidget(self.b_axes)
        self.hand = QFrame()
        hl = QHBoxLayout(self.hand)
        hl.setContentsMargins(0, 0, 0, 0)
        self.val = {}
        for n, _ in self.STEPS:
            q = QLineEdit(placeholderText=n)
            q.setAccessibleName("Value at " + n)
            q.textChanged.connect(self._hand_values)
            hl.addWidget(q)
            self.val[n] = q
        self.hand.hide()
        r.addWidget(self.hand)
        r.addWidget(QLabel("Curves", objectName="head"))
        self.list = QListWidget()
        self.list.setAccessibleName("Curves")
        self.list.setMaximumHeight(150)
        self.list.currentRowChanged.connect(self._choose)
        self.list.itemChanged.connect(self._renamed)
        r.addWidget(self.list)
        row = QHBoxLayout()
        row.setSpacing(6)
        for n, tip, f in (("Add", "A new, empty curve", self._add), ("Remove", "Remove this curve", self._remove), ("Trace again", "Forget the changes to this curve and read it again", self._again)):
            b = QPushButton(n)
            b.setToolTip(tip)
            b.clicked.connect(f)
            row.addWidget(b)
        r.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.c_grid = QCheckBox("Ignore grid lines")
        self.c_grid.setToolTip("Lines across the whole plot are not read as curves")
        self.c_grid.setChecked(True)
        self.c_grid.toggled.connect(self._grid)
        row.addWidget(self.c_grid, 1)
        self.b_bars = QPushButton("Find error bars")
        self.b_bars.setToolTip("Reads the ends of the vertical bars of these points")
        self.b_bars.clicked.connect(self._bars)
        row.addWidget(self.b_bars)
        r.addLayout(row)
        self.info = QLabel(objectName="soft", wordWrap=True)
        r.addWidget(self.info)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.b_fit = QPushButton("Fit curve\u2026")
        self.b_fit.setToolTip("Smooth it, fit a formula or peaks, and get evenly spaced points")
        self.b_fit.clicked.connect(self._fit_curve)
        self.b_keep = QPushButton("Keep to compare")
        self.b_keep.setToolTip("Keeps this curve. Curves of different papers meet in Tools \u203a Compare Curves.")
        self.b_keep.clicked.connect(self._keep_curve)
        row.addWidget(self.b_fit)
        row.addWidget(self.b_keep)
        r.addLayout(row)
        self.t = QTableWidget(0, 2)
        self.t.setAccessibleName("Data points")
        self.t.setHorizontalHeaderLabels(["x", "y"])
        self.t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        r.addWidget(self.t, 1)
        row = QHBoxLayout()
        self.b_x = QPushButton("Save\u2026", objectName="primary")
        m = QMenu(self.b_x)
        for t, k in (("Excel (.xlsx)", "xlsx"), ("CSV (.csv)", "csv"), ("Text (.txt)", "txt")):
            m.addAction(t, lambda k=k: self._save(k))
        m.addSeparator()
        m.addAction("My work, to go on later (.pgraph)", self._save_work)
        self.b_x.setMenu(m)
        self.b_x.setStyleSheet("QPushButton::menu-indicator { image: none; }")
        self.b_copy = QPushButton("Copy")
        self.b_copy.setToolTip("Copy all curves; paste them into Excel")
        self.b_copy.clicked.connect(self._copy)
        row.addWidget(self.b_x, 1)
        row.addWidget(self.b_copy)
        r.addLayout(row)
        QShortcut(QKeySequence.StandardKey.Undo, self, self.undo)
        QShortcut(QKeySequence("Ctrl+Y"), self, self.redo)
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self, self.redo)
        self._tool("move")

    def showEvent(self, e):
        super().showEvent(e)
        if self._first:
            self._first = False
            QTimer.singleShot(0, self._fit)

    def _fit(self):
        v = self.area.viewport()
        self.cv.zoom(min((v.width() - 4 - Canvas.LEFT) / self.img.width(), (v.height() - 4 - Canvas.LOW) / self.img.height()))

    def _tool(self, k):
        self.cv.tool = k
        for n in [t[0] for t in TOOLS]:
            self.tb[n].setChecked(n == k)
        self.cv.update()
        if hasattr(self, "curves"):
            self._refresh()

    def _say(self, t, bad=False):
        self.tell.setText(t)
        self.tell.setStyleSheet("background: %s; color: #17242c; border-radius: 10px;" % ("#fdeceb" if bad else "#e3f3ec"))

    # ---- undo
    def _state(self):
        return copy.deepcopy((self.curves, self.cv.cur, self.x.state(), self.y.state(), self.box, self.areas, self.grid)) + (self.img, self.a, self.words)

    def _keep(self):
        self._undo.append(self._state())
        del self._undo[:-60]
        self._redo.clear()

    def _back(self, s):
        self.curves, self.cv.cur = s[0], s[1]
        self.x, self.y = G.Axis.load(s[2]), G.Axis.load(s[3])
        self.box, self.areas, self.grid, self.img, self.a, self.words = s[4:]
        self.cv.sel = None
        self._sync()

    def undo(self):
        if self._undo:
            self._redo.append(self._state())
            self._back(self._undo.pop())

    def redo(self):
        if self._redo:
            self._undo.append(self._state())
            self._back(self._redo.pop())

    # ---- axes
    def _scale(self, a, k):
        self._keep()
        (self.x if a == "x" else self.y).set_scale(k)
        self._sync()

    def _edit_mark(self, a, i):
        ax = self.x if a == "x" else self.y
        r = next(q[2] for q in self.cv.chips() if q[0] == a and q[1] == i)
        e = QLineEdit(fmt(ax.marks[i]["v"]), self.cv)
        e.setAccessibleName("Number on the axis")
        w = int(max(74, r.width() + 20))
        e.setGeometry(max(0, min(self.cv.width() - w, int(r.center().x()) + Canvas.LEFT - w // 2)), max(0, min(self.cv.height() - 32, int(r.y()) - 6)), w, 32)
        e.setStyleSheet("padding: 0 6px;")
        e.selectAll()
        e.show()
        e.setFocus()
        done = []

        def fin():
            if done:
                return
            done.append(1)
            t = e.text().strip()
            e.hide()
            e.deleteLater()
            v = G.value_of(t) if t else None
            if t and v is None:
                try:
                    v = float(t.replace(",", "."))
                except ValueError:
                    return self._say("\u201c%s\u201d is not a number." % t, True)
            if v is None or v != ax.marks[i]["v"]:
                self._keep()
                if v is None:
                    del ax.marks[i]                  # an empty box removes the number
                else:
                    ax.marks[i]["v"] = v
                ax.fit()
                self._sync()
        e.returnPressed.connect(fin)
        e.editingFinished.connect(fin)
        self._editor = e

    def _by_hand(self):
        if self.cv.tool == "axes":
            self.hand.hide()
            self.cv.steps = {}
            return self._tool("move")
        self.cv.steps = {}
        for e in self.val.values():
            e.blockSignals(True)
            e.clear()
            e.blockSignals(False)
        self.hand.show()
        self._tool("axes")

    def _next_step(self):
        return next((s for s in self.STEPS if s[0] not in self.cv.steps), None)

    def _step_click(self, x, y):
        if self.cv.tool == "corners":
            st = self.cv.steps
            st[str(len(st) + 1)] = (x, y)
            self.cv.update()
            if len(st) == 4:
                self.cv.steps = {}
                try:
                    new = G.squared(self.a, list(st.values()))
                except ValueError as ex:
                    self._tool("move")
                    return self._say(str(ex), True)
                self._tool("move")
                self._new_picture(*new, "Straightened.")
            else:
                self._refresh()
            return
        s = self._next_step()
        if s:
            self.cv.steps[s[0]] = (x, y)
            self.val[s[0]].setFocus()
        self.cv.update()
        self._hand_values()

    def _hand_values(self):
        v = {k: G.value_of(e.text()) for k, e in self.val.items()}
        m = self.cv.steps
        if len(m) == 4 and all(q is not None for q in v.values()) and v["X1"] != v["X2"] and v["Y1"] != v["Y2"]:
            if m["X1"][0] != m["X2"][0] and m["Y1"][1] != m["Y2"][1]:
                self._keep()
                sx, sy = self.x.scale, self.y.scale
                self.x = G.Axis([(v["X1"], m["X1"][0]), (v["X2"], m["X2"][0])], sx)
                self.y = G.Axis([(v["Y1"], m["Y1"][1]), (v["Y2"], m["Y2"][1])], sy)
                self.box = (int(min(m["X1"][0], m["X2"][0], m["Y1"][0])), int(min(m["Y1"][1], m["Y2"][1])), int(max(m["X1"][0], m["X2"][0])), int(max(m["Y1"][1], m["Y2"][1], m["X1"][1])))
                self.hand.hide()
                self.cv.steps = {}
                x0, y0, x1, y1 = self.box                       # what lies beside the plot was never data
                for c in self.curves:
                    c["points"] = [p for p in c["points"] if x0 - 2 <= p[0] <= x1 + 2 and y0 - 4 <= p[1] <= y1 + 4]
                self._sync()
                return self._tool("pick" if not self.curves else "move")
        self._refresh()

    # ---- curves
    def _pick(self, x, y):
        box = self.box if self.box[0] <= x <= self.box[2] and self.box[1] <= y <= self.box[3] else (0, 0, self.img.width(), self.img.height())
        c = G.pick(self.a, box, x, y, self.words, self.areas)
        if not c:
            return self._say("There is only paper here. Click right on the curve.", True)
        self._keep()
        c["name"] = "Curve %d" % (len(self.curves) + 1)
        self._new(c)
        self.cv.cur = len(self.curves) - 1
        self._sync()
        self._tool("move")

    def _add(self):
        self._keep()
        self._new(dict(name="Curve %d" % (len(self.curves) + 1), color="#000000", kind="points", points=[]))
        self.cv.cur = len(self.curves) - 1
        self._sync()
        self._tool("add")

    def _remove(self):
        if self.cv.curve():
            self._keep()
            del self.curves[self.cv.cur]
            self.cv.cur = max(0, min(self.cv.cur, len(self.curves) - 1))
            self._sync()

    def _again(self):
        c = self.cv.curve()
        if not c or not c["points"]:
            return
        p = c["points"][len(c["points"]) // 2]
        n = G.pick(self.a, self.box, p[0], p[1], self.words, self.areas)
        if n is None:
            return self._say("The line could not be found again here. Use the color picker and click on it.", True)
        self._keep()
        c.update(points=n["points"], kind=n["kind"], ok=False)
        self._sync()

    def _choose(self, i):
        if i >= 0 and i != self.cv.cur:
            self.cv.cur, self.cv.sel = i, None
            self.cv.update()
            self._refresh()

    def _renamed(self, it):
        i = self.list.row(it)
        t = it.text().strip()
        if 0 <= i < len(self.curves) and t and t != self.curves[i]["name"]:
            self._keep()
            self.curves[i]["name"] = t
            self._refresh()

    def _fit_curve(self):
        from .fitwindow import FitDialog
        if self._fd is not None:
            self._fd.close()
        self._fd = FitDialog(self, self.parent(), self.cv.curve()["name"], self.data(), self.xtitle or "x", self.ytitle or "y", self)
        self._fd.show()

    def _keep_curve(self):
        from .plots import keep_curve
        c = self.cv.curve()
        if keep_curve(self.parent(), self, c["name"], self.paper, self.data(), self.x.scale, self.y.scale, c["kind"] == "points", self.xtitle, self.ytitle):
            self._say("Kept. See Tools \u203a Compare Curves.")

    def _touched(self):
        self._refresh()

    # ---- showing
    def _sync(self):
        cv = self.cv
        cv.curves, cv.axes, cv.box, cv.areas = self.curves, (self.x, self.y), self.box, self.areas
        if cv.im is not self.img:
            cv.set_image(self.img)
        self.c_grid.blockSignals(True)
        self.c_grid.setChecked(self.grid)
        self.c_grid.blockSignals(False)
        for s, a in ((self.sx, self.x), (self.sy, self.y)):
            if a.scale in s.buttons:
                s.buttons[a.scale].setChecked(True)
        self.list.blockSignals(True)
        self.list.clear()
        for c in self.curves:
            pm = QPixmap(28, 28)
            pm.fill(QColor(c["show"]))
            pm.setDevicePixelRatio(2)
            it = QListWidgetItem(QIcon(pm), c["name"])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsEditable)
            it.setToolTip("Double-click to rename")
            self.list.addItem(it)
        self.list.setCurrentRow(cv.cur)
        self.list.blockSignals(False)
        self._refresh()

    def data(self, i=None):
        c = self.cv.curve() if i is None else self.curves[i]
        return G.data_of(c, self.x, self.y) if c else []

    def _refresh(self):
        ready = self.x.ready and self.y.ready
        bad = sum(p[2] for c in self.curves for p in c["points"])
        off = sum(not m["ok"] for a in (self.x, self.y) for m in a.marks) if ready else 0
        n = len(self.curves)
        many = lambda k, w: "%d %s%s" % (k, w, "" if k == 1 else "s")
        if self.cv.tool == "corners":
            self._say("Click the four corners of the plot, in any order. %d of 4." % len(self.cv.steps))
        elif self.cv.tool == "axes":
            s = self._next_step()
            self._say(s[1] + ", then type its value." if s else "Type the four values.")
        elif not ready:
            self._say("The numbers on the axes could not be read. Click \u201cSet the axes by clicking\u201d.", True)
        elif not n:
            self._say("The axes were read, but no curve was found. Take the color picker and click on a curve.", True)
        elif bad or off:
            q = [many(bad, "point")] * bool(bad) + [many(off, "axis number")] * bool(off)
            self._say(" and ".join(q) + (" looks" if bad + off == 1 else " look") + " doubtful. Check the red ones.", True)
        else:
            self._say({"move": "%s found. Drag a point to correct it, or click a number on a ruler. Hold Space to see the graph alone." % many(n, "curve"), "add": "Click beside the line; the point jumps to its middle. With Alt it stays where you click.",
                       "area": "Drag a frame around the part to read. With Shift, that part is left out. A click reads the whole graph again.",
                       "erase": "Drag over the points that are wrong.", "draw": "Draw along the curve. Your stroke replaces that part.", "pick": "Click on a curve to read it by its color."}[self.cv.tool])
        c = self.cv.curve()
        d = self.data()
        self.t.setUpdatesEnabled(False)
        show = d if len(d) <= 800 else d[::len(d) // 800 + 1]
        self.t.setRowCount(len(show))
        for i, r in enumerate(show):
            for j, v in enumerate(r):
                self.t.setItem(i, j, QTableWidgetItem("%.6g" % v))
        self.t.setUpdatesEnabled(True)
        if c and d:
            m = G.measure(d, c["kind"])
            t = "%d points" % m["points"]
            if "peak_x" in m:
                t += "\nHighest point: x = %s, y = %s" % (fmt(m["peak_x"]), fmt(m["peak_y"]))
            if "width" in m:
                t += "\nWidth at half height: " + fmt(m["width"])
            if "area" in m and c["kind"] == "line":
                t += "\nArea under the curve: " + fmt(m["area"])
            self.info.setText(t)
        else:
            self.info.setText("")
        some = ready and any(c["points"] for c in self.curves)
        self.b_copy.setEnabled(some)
        for q in self.b_x.menu().actions()[:3]:
            q.setEnabled(some)
        self.b_x.setEnabled(bool(self.curves) or ready)
        self.b_bars.setVisible(bool(c and c["kind"] == "points" and c["points"]))
        self.b_fit.setEnabled(ready and bool(c))
        self.b_keep.setEnabled(ready and bool(d))
        self.tb["undo"].setEnabled(bool(self._undo))
        self.tb["redo"].setEnabled(bool(self._redo))
        self.cv.update()
        if self._fd is not None and self._fd.isVisible():
            self._fd.follow()

    # ---- results
    def tables(self):
        l = [(c, self.data(i), G.bars_of(c, self.x, self.y)) for i, c in enumerate(self.curves) if c["points"]]
        g = [(c["name"], [q + (b[k] or ("", "")) for k, q in enumerate(d)] if b else d) for c, d, b in l]
        return sheets.graph_tables(g, [G.measure(d, c["kind"]) for c, d, _ in l])

    @staticmethod
    def _text(rows, sep="\t"):
        b = io.StringIO()
        csv.writer(b, delimiter=sep, lineterminator="\n").writerows([["%.8g" % v if isinstance(v, float) else v for v in r] for r in rows])
        return b.getvalue()

    def _copy(self):
        QGuiApplication.clipboard().setText(self._text(self.tables()[0]))
        self._say("Copied. Paste it into Excel.")

    def _save(self, kind, path=None):
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Save the data", self.last_dir + "/graph data." + kind, {"xlsx": "Excel (*.xlsx)", "csv": "CSV (*.csv)", "txt": "Text (*.txt)"}[kind])
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += "." + kind
        data, m = self.tables()
        try:
            if kind == "xlsx":
                with open(path, "wb") as fh:
                    fh.write(sheets.xlsx([("Data", data), ("Measurements", m)]))
            else:
                with open(path, "w", encoding="utf-8-sig" if kind == "csv" else "utf-8", newline="") as fh:
                    fh.write(self._text(data, "," if kind == "csv" else "\t"))
        except OSError as ex:
            return self._say("The file could not be saved: %s" % ex, True)
        self._say("Saved.")

    # ---- work to go on with later
    def _save_work(self, path=None):
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Save my work", self.last_dir + "/" + ("".join(c for c in self.paper if c not in '\\/:*?"<>|')[:60] or "graph") + ".pgraph", "PaperGlide graph (*.pgraph)")
        if not path:
            return
        if not path.lower().endswith(".pgraph"):
            path += ".pgraph"
        b = QByteArray()
        q = QBuffer(b)
        q.open(QIODevice.OpenModeFlag.WriteOnly)
        self.img.save(q, "PNG")
        d = dict(version=1, paper=self.paper, x=self.x.state(), y=self.y.state(), box=[int(v) for v in self.box], areas=self.areas, grid=self.grid, cur=self.cv.cur,
                 xtitle=self.xtitle, ytitle=self.ytitle, words=[list(w) for w in self.words], curves=self.curves)
        try:
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("graph.png", bytes(b.data()))
                z.writestr("work.json", json.dumps(d, default=float))
        except OSError as ex:
            return self._say("The file could not be saved: %s" % ex, True)
        self._say("Saved. Open it again with Tools \u203a Open a Saved Graph.")

    @staticmethod
    def read_work(path):
        """(picture, work) of a .pgraph file. Raises ValueError when it is not one."""
        try:
            with zipfile.ZipFile(path) as z:
                if any(z.getinfo(n).file_size > 200_000_000 for n in ("graph.png", "work.json")):
                    raise ValueError
                im, d = QImage.fromData(z.read("graph.png"), "PNG"), json.loads(z.read("work.json"))
            if im.isNull() or im.width() * im.height() > 60_000_000:
                raise ValueError
            pts = lambda l: [[float(p[0]), float(p[1]), bool(p[2])] + [float(v) for v in p[3:5]] * (len(p) > 4) for p in l]
            color = lambda c, other: c if isinstance(c, str) and re.fullmatch("#[0-9a-f]{6}", c) else other
            axis = lambda q: dict(marks=[dict(v=float(m["v"]), p=float(m["p"]), ok=bool(m["ok"])) for m in q["marks"]], scale=q["scale"] if q["scale"] in ("linear", "log", "inverse") else "linear", auto=bool(q["auto"]))
            w = dict(x=axis(d["x"]), y=axis(d["y"]), box=tuple(int(v) for v in d["box"][:4]), areas=[tuple(float(v) for v in q[:4]) + (bool(q[4]),) for q in d["areas"]], grid=bool(d["grid"]), cur=int(d["cur"]),
                     paper=str(d["paper"])[:300], xtitle=str(d["xtitle"])[:100], ytitle=str(d["ytitle"])[:100], words=[(str(q[0]), *(float(v) for v in q[1:5])) for q in d["words"]],
                     curves=[dict(name=str(c["name"])[:200], color=color(c["color"], "#000000"), show=color(c["show"], COLORS[0]), kind="points" if c["kind"] == "points" else "line", points=pts(c["points"]), ok=False) for c in d["curves"]])
            if len(w["box"]) != 4:
                raise ValueError
        except (OSError, KeyError, ValueError, TypeError, IndexError, zipfile.BadZipFile, AttributeError) as ex:
            raise ValueError("This is not a graph that was saved by PaperGlide.") from ex
        return im, w

    def _load(self, w):
        self.box, self.areas, self.grid, self.words, self.curves = w["box"], w["areas"], w["grid"], w["words"], w["curves"]
        self.x, self.y = G.Axis.load(w["x"]), G.Axis.load(w["y"])
        self.xtitle, self.ytitle, self.paper = w["xtitle"], w["ytitle"], w["paper"]
        self.cv.cur = max(0, min(w["cur"], len(self.curves) - 1))
        self._sync()
