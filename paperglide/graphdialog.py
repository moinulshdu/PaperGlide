"""The window for reading a graph: the app proposes, you have the last word."""
from __future__ import annotations

import copy
import csv
import io
import threading

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import graphread as G
from . import sheets
from .theme import THEMES
from .widgets import segmented, tool_button

TOOLS = (("move", "move", "Move points: drag a point"), ("add", "addpt", "Add points: click on the graph"), ("erase", "erase", "Erase points: drag over them"),
         ("draw", "pen", "Draw over: your stroke replaces that part of the curve"), ("pick", "pick", "Find a curve by its color: click on it"))
COLORS = ("#c0166a", "#1d5fb4", "#2f7d32", "#c2410c", "#6d28d9", "#0b5f66")


def fmt(v):
    return "%.5g" % v


class Canvas(QWidget):
    """The picture with everything that was found on top of it."""
    changed = Signal()                  # after a change by hand
    before = Signal()                   # just before one, for undo
    picked = Signal(float, float)
    mark = Signal(str, int)             # an axis number was clicked
    clicked = Signal(float, float)

    def __init__(self, img, theme):
        super().__init__()
        self.im, self.k, self.t = img, 1.0, THEMES[theme]
        self.curves, self.cur, self.axes, self.box = [], 0, None, (0, 0, 1, 1)
        self.tool, self.at, self.drag, self.stroke = "move", None, None, []
        self.steps = {}                 # X1, X2, Y1, Y2 while the axes are set by hand
        self.setMouseTracking(True)
        self.setAccessibleName("Graph")
        self.setCursor(Qt.CursorShape.CrossCursor)

    def zoom(self, k):
        self.k = max(.15, min(8, k))
        self.setFixedSize(int(self.im.width() * self.k), int(self.im.height() * self.k))
        self.update()

    def curve(self):
        return self.curves[self.cur] if 0 <= self.cur < len(self.curves) else None

    def handles(self, c):
        """Indexes of the points that can be grabbed: all of a few, some of many, and the doubtful ones."""
        p = c["points"]
        n = max(1, round(len(p) / max(12, min(70, self.width() / 14))))
        return [i for i in range(len(p)) if i % n == 0 or p[i][2] or i == len(p) - 1]

    def _near(self, pos, r=11):
        c = self.curve()
        if not c:
            return None
        best = min(((abs(c["points"][i][0] * self.k - pos.x()) + abs(c["points"][i][1] * self.k - pos.y()), i) for i in self.handles(c)), default=None)
        return best[1] if best and best[0] < r else None

    def chips(self):
        """[(which axis, index, rectangle, text, ok)] for the numbers on the axes."""
        if not self.axes:
            return []
        out, k = [], self.k
        x0, y0, x1, y1 = [v * k for v in self.box]
        for a, ax in (("x", self.axes[0]), ("y", self.axes[1])):
            for i, m in enumerate(ax.marks):
                t = fmt(m["v"])
                w = 14 + 7.4 * len(t)
                r = QRectF(m["p"] * k - w / 2, y1 + 6, w, 21) if a == "x" else QRectF(max(1, x0 - w - 6), m["p"] * k - 10, w, 21)
                out.append((a, i, r, t, m["ok"]))
        return out

    # ---- mouse
    def mousePressEvent(self, e):
        pos = e.position()
        x, y = pos.x() / self.k, pos.y() / self.k
        if self.tool == "axes":
            return self.clicked.emit(x, y)
        for a, i, r, _, _ in self.chips():
            if r.adjusted(-2, -2, 2, 2).contains(pos):
                return self.mark.emit(a, i)
        if self.tool == "pick":
            return self.picked.emit(x, y)
        c = self.curve()
        if not c:
            return
        if self.tool == "move":
            i = self._near(pos)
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
        elif self.tool == "add":
            self.before.emit()
            c["points"] = sorted(c["points"] + [[x, y, False]], key=lambda p: p[0])
            self.changed.emit()
        elif self.tool == "erase":
            self.before.emit()
            self.drag = "erase"
            self._erase(x, y)
        elif self.tool == "draw":
            self.before.emit()
            self.stroke = [(x, y)]
        self.update()

    def mouseMoveEvent(self, e):
        self.at = e.position()
        x, y = self.at.x() / self.k, self.at.y() / self.k
        if self.drag == "erase":
            self._erase(x, y)
        elif self.drag:
            i, reach, start = self.drag
            self.curve()["points"] = G.move_point(start, i, x, y, reach)
        elif self.stroke:
            self.stroke.append((x, y))
        self.update()

    def mouseReleaseEvent(self, e):
        if self.stroke:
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

    def leaveEvent(self, e):
        self.at = None
        self.update()

    # ---- drawing
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.Antialiasing)
        k = self.k
        p.drawImage(QRectF(self.rect()), self.im)
        p.fillRect(self.rect(), QColor(255, 255, 255, 70))
        if self.tool != "axes" and self.axes:
            p.setPen(QPen(QColor(11, 95, 102, 90), 1, Qt.PenStyle.DashLine))
            x0, y0, x1, y1 = [v * k for v in self.box]
            p.drawRect(QRectF(x0, y0, x1 - x0, y1 - y0))
        for n, c in enumerate(self.curves):
            on = n == self.cur
            col = QColor(c["show"])
            if c["kind"] == "line" and len(c["points"]) > 1:
                path = QPainterPath(QPointF(c["points"][0][0] * k, c["points"][0][1] * k))
                for q in c["points"][1:]:
                    path.lineTo(q[0] * k, q[1] * k)
                col.setAlpha(255 if on else 110)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(col, 2.2 if on else 1.4))
                p.drawPath(path)
            for i in (self.handles(c) if on else range(len(c["points"])) if c["kind"] == "points" else ()):
                q = c["points"][i]
                bad = q[2]
                p.setPen(QPen(QColor("#b3261e") if bad else col, 1.8))
                p.setBrush(QColor("#ffd3cf") if bad else QColor("#ffffff"))
                r = 5 if bad else 3.6
                p.drawEllipse(QPointF(q[0] * k, q[1] * k), r, r)
        f = p.font()
        f.setPixelSize(13)
        p.setFont(f)
        if self.tool != "axes":
            for _, _, r, t, ok in self.chips():
                p.setPen(QPen(QColor("#0b5f66" if ok else "#b3261e"), 1 if ok else 2.2))
                p.setBrush(QColor("#e2f2f2" if ok else "#ffffff"))
                p.drawRoundedRect(r, 5, 5)
                p.setPen(QColor("#17242c"))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, t)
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
            path = QPainterPath(QPointF(self.stroke[0][0] * k, self.stroke[0][1] * k))
            for x, y in self.stroke[1:]:
                path.lineTo(x * k, y * k)
            p.drawPath(path)
        if self.at is not None and self.tool == "erase":
            p.setPen(QPen(QColor("#33404b"), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(self.at, 10, 10)
        if self.at is not None:
            self._magnifier(p)

    def _magnifier(self, p):
        k, R = self.k, 54
        m = max(4 * k, 4)
        c = QPointF(self.at)
        v = self.visibleRegion().boundingRect()
        o = QPointF(v.right() - R - 12, v.top() + R + 12)
        if (c - o).manhattanLength() < R * 2.2:
            o = QPointF(v.left() + R + 12, v.top() + R + 12)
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
            for x, y, _ in q["points"]:
                z = QPointF(o.x() + (x - c.x() / k) * m, o.y() + (y - c.y() / k) * m)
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

    def __init__(self, parent, img: QImage, theme, last_dir="", words=(), can_ocr=False, paper="", as_field=None):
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
        self._build(theme)
        self.words = list(words)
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
        g = G.read_graph(self.a, self.words)
        self.box, self.x, self.y = g["box"], g["x"], g["y"]
        self.xtitle, self.ytitle = g["xtitle"], g["ytitle"]
        self.curves = []
        for c in g["curves"]:
            self._new(c)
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
        c["show"] = COLORS[len(self.curves) % len(COLORS)] if q.lightness() < 40 or q.saturation() < 60 else c["color"]
        c["ok"] = False
        self.curves.append(c)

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
        self.info = QLabel(objectName="soft", wordWrap=True)
        r.addWidget(self.info)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.b_fit = QPushButton("Fit peaks\u2026")
        self.b_fit.setToolTip("Position, height, width and area of the peaks of this curve")
        self.b_fit.clicked.connect(self._fit_peaks)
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
        self.b_x = QPushButton("Save for Excel\u2026", objectName="primary")
        self.b_x.clicked.connect(lambda: self._save("xlsx"))
        self.b_c = QPushButton("CSV\u2026")
        self.b_c.clicked.connect(lambda: self._save("csv"))
        self.b_copy = QPushButton("Copy")
        self.b_copy.setToolTip("Copy all curves; paste them into Excel")
        self.b_copy.clicked.connect(self._copy)
        row.addWidget(self.b_x, 1)
        row.addWidget(self.b_c)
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
        self.cv.zoom(min((v.width() - 4) / self.img.width(), (v.height() - 4) / self.img.height()))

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
        return copy.deepcopy((self.curves, self.cv.cur, self.x.state(), self.y.state()))

    def _keep(self):
        self._undo.append(self._state())
        del self._undo[:-60]
        self._redo.clear()

    def _back(self, s):
        self.curves, self.cv.cur = s[0], s[1]
        self.x, self.y = G.Axis.load(s[2]), G.Axis.load(s[3])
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
        e.setGeometry(int(r.x()) - 8, int(r.y()) - 5, int(max(74, r.width() + 20)), 32)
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
                self._sync()
                return self._tool("pick" if not self.curves else "move")
        self._refresh()

    # ---- curves
    def _pick(self, x, y):
        box = self.box if self.box[0] <= x <= self.box[2] and self.box[1] <= y <= self.box[3] else (0, 0, self.img.width(), self.img.height())
        c = G.pick(self.a, box, x, y, self.words)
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
        n = G.pick(self.a, self.box, p[0], p[1], self.words)
        if n is None:
            return self._say("The line could not be found again here. Use the color picker and click on it.", True)
        self._keep()
        c.update(points=n["points"], kind=n["kind"], ok=False)
        self._sync()

    def _choose(self, i):
        if i >= 0 and i != self.cv.cur:
            self.cv.cur = i
            self.cv.update()
            self._refresh()

    def _renamed(self, it):
        i = self.list.row(it)
        t = it.text().strip()
        if 0 <= i < len(self.curves) and t and t != self.curves[i]["name"]:
            self._keep()
            self.curves[i]["name"] = t
            self._refresh()

    def _fit_peaks(self):
        from .plots import FitDialog
        c = self.cv.curve()
        self._fd = FitDialog(self, self.parent(), c["name"], self.data(), self.xtitle or "x", self.ytitle or "y")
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
        cv.curves, cv.axes, cv.box = self.curves, (self.x, self.y), self.box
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
        if self.cv.tool == "axes":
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
            self._say({"move": "Both axes were read. %s found. Drag any point to correct it, or click an axis number to change it." % many(n, "curve"), "add": "Click where a point belongs.",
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
        for b in (self.b_x, self.b_c, self.b_copy):
            b.setEnabled(some)
        self.b_fit.setEnabled(ready and len(d) > 7)
        self.b_keep.setEnabled(ready and bool(d))
        self.tb["undo"].setEnabled(bool(self._undo))
        self.tb["redo"].setEnabled(bool(self._redo))
        self.cv.update()

    # ---- results
    def tables(self):
        g = [(c["name"], self.data(i)) for i, c in enumerate(self.curves) if c["points"]]
        return sheets.graph_tables(g, [G.measure(d, c["kind"]) for (_, d), c in zip(g, [c for c in self.curves if c["points"]])])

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
            path, _ = QFileDialog.getSaveFileName(self, "Save the data", self.last_dir + "/graph data." + kind, {"xlsx": "Excel (*.xlsx)", "csv": "CSV (*.csv)"}[kind])
        if not path:
            return
        data, m = self.tables()
        try:
            if kind == "xlsx":
                with open(path, "wb") as fh:
                    fh.write(sheets.xlsx([("Data", data), ("Measurements", m)]))
            else:
                with open(path, "w", encoding="utf-8-sig", newline="") as fh:
                    fh.write(self._text(data, ","))
        except OSError as ex:
            return self._say("The file could not be saved: %s" % ex, True)
        self._say("Saved.")
