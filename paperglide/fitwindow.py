"""Fit a curve: smooth it, find the numbers of a formula or of peaks, and get evenly spaced points.

Opened from a graph, the fit lies on the original picture, and points can be added, moved and deleted there.
"""
from __future__ import annotations

import html
import math

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QScrollArea, QSlider, QSpinBox,
                               QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget)

from . import curvefit as C
from . import graphread as G
from . import peakfit as F
from .graphdialog import Canvas
from .plots import Plot, _Window, g5, paint, pm
from .widgets import segmented, tool_button

NEW_NOTE = "Fitted points follow the fit. They are not new measurements."


class FitDialog(_Window):
    """graph: the GraphDialog whose chosen curve is fitted; None: only the numbers are known."""

    def __init__(self, parent, win, name, points, xname="", yname="", graph=None):
        super().__init__(parent, win, "Fit a curve", (1200, 800))
        s = self.screen().availableGeometry()
        self.resize(min(1200, s.width() - 40), min(800, s.height() - 60))
        self.g, self.curve, self.name = graph, name, name + " fit"
        self.pts = [(float(a), float(b)) for a, b in points]
        self.mode, self.r, self.each, self.line, self._key, self.added = "smooth", None, [], None, None, 0
        self.t_fit = QTimer(self, singleShot=True, interval=40)
        self.t_fit.timeout.connect(self.go)
        self._left(xname, yname)
        self._right()
        self.follow()
        if graph is not None:
            self._view("graph")

    # ------------------------------------------------------------ the window
    def _left(self, xname, yname):
        if self.g is not None:
            row = QHBoxLayout()
            row.setSpacing(3)
            self.tb = {}
            for k, ic, tip in (("move", "move", "Move points: drag, or click one and use the arrow keys"), ("add", "addpt", "Add points: click beside the line, the point jumps to its middle"),
                               ("erase", "erase", "Delete points: drag over them")):
                b = tool_button(ic, tip, self.theme, True, 38, "tool", 20)
                b.clicked.connect(lambda _=False, k=k: self._tool(k))
                row.addWidget(b)
                self.tb[k] = b
            row.addSpacing(10)
            for k, tip, f in (("undo", "Undo (Ctrl+Z)", self.g.undo), ("redo", "Redo (Ctrl+Y)", self.g.redo)):
                b = tool_button(k, tip, self.theme)
                b.setShortcut("Ctrl+Z" if k == "undo" else "Ctrl+Y")
                b.setToolTip(tip)
                b.clicked.connect(f)
                row.addWidget(b)
                self.tb[k] = b
            row.addStretch()
            self.views = segmented([("graph", "On the graph"), ("plot", "Plain plot")], "graph", self._view, self.theme)
            self.views.setFixedWidth(240)
            row.addWidget(self.views)
            self.left.addLayout(row)
            self.tell = QLabel(objectName="banner", wordWrap=True)
            self.tell.setMargin(10)
            self.left.addWidget(self.tell)
            self.cv = Canvas(self.g.img, self.theme)
            self.cv.solid = True
            self.cv.before.connect(self.g._keep)
            self.cv.changed.connect(self._edited)
            self.cv.mark.connect(lambda *a: self.toast.say("Change the numbers of the axes in the graph window."))
            self.area = QScrollArea()
            self.area.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.area.setWidget(self.cv)
            self.left.addWidget(self.area, 1)
        self.plain = QWidget()
        v = QVBoxLayout(self.plain)
        v.setContentsMargins(0, 0, 0, 0)
        self.plot = Plot(self.theme, xname, yname)
        v.addWidget(self.plot, 4)
        v.addWidget(QLabel("Distance of the points from the fit", objectName="soft"))
        self.rest = Plot(self.theme)
        self.rest.setMinimumHeight(110)
        v.addWidget(self.rest, 1)
        self.left.addWidget(self.plain, 1)

    def _right(self):
        s = self.side
        s.setSpacing(8)
        self.head = QLabel(self.curve, objectName="head", wordWrap=True)
        s.addWidget(self.head)
        self.modes = segmented([("smooth", "Smooth"), ("formula", "Formula"), ("peaks", "Peaks"), ("own", "Own")], "smooth", self._mode, self.theme)
        s.addWidget(self.modes)
        self.pages = []

        def page():
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(8)
            w.setVisible(not self.pages)
            self.pages.append(w)
            s.addWidget(w)
            return v
        # smooth
        v = page()
        self.how = QComboBox()
        self.how.setAccessibleName("Kind of smoothing")
        for k, n in C.SMOOTH:
            self.how.addItem(n, k)
        self.how.currentIndexChanged.connect(lambda: self.go())
        v.addWidget(self.how)
        r = QHBoxLayout()
        self.slide = QSlider(Qt.Orientation.Horizontal, minimum=0, maximum=60)
        self.slide.setAccessibleName("How smooth")
        self.slide.valueChanged.connect(self._slid)
        r.addWidget(QLabel("Closer"))
        r.addWidget(self.slide, 1)
        r.addWidget(QLabel("Smoother"))
        v.addLayout(r)
        self.auto = QCheckBox("Find the best smoothness by itself")
        self.auto.setChecked(True)
        self.auto.toggled.connect(lambda: self.go())
        v.addWidget(self.auto)
        # formulas
        v = page()
        self.which = QComboBox()
        self.which.setAccessibleName("Formula")
        for k, q in C.FORMULAS.items():
            self.which.addItem(q["name"], k)
        self.which.currentIndexChanged.connect(lambda: self.go())
        v.addWidget(self.which)
        r = QHBoxLayout()
        self.l_deg = QLabel("Highest power of x")
        self.deg = QSpinBox(minimum=2, maximum=9, value=3)
        self.deg.valueChanged.connect(lambda: self.go())
        r.addWidget(self.l_deg)
        r.addStretch()
        r.addWidget(self.deg)
        v.addLayout(r)
        # peaks
        v = page()
        self.shape, self.base = "gauss", 1
        v.addWidget(segmented([("gauss", "Gauss"), ("lorentz", "Lorentz"), ("mixed", "Mixed")], "gauss", lambda k: (setattr(self, "shape", k), self.go()), self.theme))
        v.addWidget(segmented([(0, "No base"), (1, "Flat"), (2, "Sloped")], 1, lambda k: (setattr(self, "base", k), self.go()), self.theme))
        r = QHBoxLayout()
        r.addWidget(QLabel("Number of peaks"))
        r.addStretch()
        self.n = QSpinBox(minimum=1, maximum=8)
        self.n.setAccessibleName("Number of peaks")
        self.n.valueChanged.connect(lambda: self.go())
        r.addWidget(self.n)
        v.addLayout(r)
        self._many = False                                       # the number of peaks was counted once
        # own
        v = page()
        self.own = QLineEdit(placeholderText="a*exp(-x/b) + c")
        self.own.setAccessibleName("Your formula")
        self.own.returnPressed.connect(lambda: self.go())
        v.addWidget(self.own)
        self.start = QLineEdit(placeholderText="Start values, if needed: a=1, b=20")
        self.start.setAccessibleName("Start values")
        self.start.returnPressed.connect(lambda: self.go())
        v.addWidget(self.start)
        b = QPushButton("Fit")
        b.clicked.connect(lambda: self.go())
        v.addWidget(b)

        self.out = QTextBrowser()
        self.out.setOpenLinks(False)
        self.out.setMinimumHeight(96)
        self.out.anchorClicked.connect(lambda u: self._use(u.toString()))
        s.addWidget(self.out, 3)
        r = QHBoxLayout()
        r.setSpacing(6)
        self.b_all = QPushButton("Compare fits")
        self.b_all.setToolTip("Tries the usual ones and shows how well each one predicts points that it has not seen")
        self.b_all.clicked.connect(self.compare)
        r.addWidget(self.b_all)
        if self.g is not None:
            self.b_add = QPushButton("Add missing points")
            self.b_add.setToolTip("Takes points from the printed line where the fit leaves it")
            self.b_add.clicked.connect(self.fill)
            r.addWidget(self.b_add)
        s.addLayout(r)
        s.addWidget(QLabel("New points", objectName="head"))
        self.by = "every"
        s.addWidget(segmented([("every", "Every"), ("count", "How many"), ("own", "My x values")], "every", self._by, self.theme))
        self.e_from, self.e_to, self.e_step, self.e_own = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit(placeholderText="400, 410, 425.5")
        r = QHBoxLayout()
        r.setSpacing(6)
        self.l_from, self.l_to, self.l_step = QLabel("From"), QLabel("to"), QLabel("every")
        for l, e, n in ((self.l_from, self.e_from, "From"), (self.l_to, self.e_to, "To"), (self.l_step, self.e_step, "Step or number")):
            e.setAccessibleName(n)
            r.addWidget(l)
            r.addWidget(e, 1)
        r.addWidget(self.e_own, 1)
        self.e_own.setAccessibleName("Your x values")
        for e in (self.e_from, self.e_to, self.e_step, self.e_own):
            e.textEdited.connect(lambda: self.fresh())
        self.e_own.hide()
        s.addLayout(r)
        self.t = QTableWidget(0, 3)
        self.t.setAccessibleName("Fitted points")
        self.t.setHorizontalHeaderLabels(["x", "fit", "\u00b1"])
        self.t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.t.verticalHeader().hide()
        self.t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.t.setMinimumHeight(96)
        s.addWidget(self.t, 2)
        self.info = QLabel(NEW_NOTE, objectName="soft", wordWrap=True)
        s.addWidget(self.info)
        if self.g is not None:
            b = QPushButton("Add the fit to the curves")
            b.setToolTip("The fitted points become a curve of their own in the graph window")
            b.clicked.connect(self._to_graph)
            s.addWidget(b)
        self.buttons()

    # ------------------------------------------------------------ choices
    def _view(self, k):
        on = k == "graph"
        self.views.buttons[k].setChecked(True)
        self.area.setVisible(on), self.tell.setVisible(on)
        self.plain.setVisible(not on)
        for q in ("move", "add", "erase"):
            self.tb[q].setEnabled(on)
        if on:
            self._tool(self.cv.tool)
            QTimer.singleShot(0, self._zoom)

    def _zoom(self):
        v, im = self.area.viewport(), self.g.img
        self.cv.zoom(min((v.width() - 4 - Canvas.LEFT) / im.width(), (v.height() - 4 - Canvas.LOW) / im.height()))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.g is not None and self.area.isVisible():
            self._zoom()

    def _tool(self, k):
        self.cv.tool = k
        for n in ("move", "add", "erase"):
            self.tb[n].setChecked(n == k)
        self.cv.update()

    def _mode(self, k):
        self.mode = k
        i = ("smooth", "formula", "peaks", "own").index(k)
        self.modes.buttons[k].setChecked(True)
        for q, w in enumerate(self.pages):
            w.setVisible(q == i)
        self.go()

    def _slid(self):
        self.auto.blockSignals(True)
        self.auto.setChecked(False)
        self.auto.blockSignals(False)
        self.t_fit.start()

    def _by(self, k):
        self.by = k
        own = k == "own"
        for w in (self.l_from, self.e_from, self.l_to, self.e_to, self.l_step, self.e_step):
            w.setVisible(not own)
        self.e_own.setVisible(own)
        self.l_step.setText("points" if k == "count" else "every")
        self._range()
        self.fresh()

    def _use(self, link):
        """A line of the comparison was clicked."""
        m, _, k = link.partition(":")
        for box in (self.how, self.which):
            box.blockSignals(True)
        self.deg.blockSignals(True)
        if m == "smooth":
            self.how.setCurrentIndex(self.how.findData(k))
        elif m == "formula":
            k, _, n = k.partition("/")
            self.which.setCurrentIndex(self.which.findData(k))
            if n:
                self.deg.setValue(int(n))
        for box in (self.how, self.which, self.deg):
            box.blockSignals(False)
        self._mode(m)

    # ------------------------------------------------------------ the points
    def follow(self):
        """The curve in the graph window changed, or another one was chosen."""
        g = self.g
        if g is not None:
            c = g.cv.curve()
            self.pts = [p for p in g.data()] if c else []
            self.curve = c["name"] if c else ""
            self.name = self.curve + " fit"
            self.head.setText(self.curve)
            if self.cv.im is not g.img:
                self.cv.set_image(g.img)
                self.line = None
            self.cv.curves, self.cv.cur, self.cv.axes, self.cv.box = g.curves, g.cv.cur, (g.x, g.y), g.box
            if self.cv.sel is not None and (not c or self.cv.sel >= len(c["points"])):
                self.cv.sel = None
            self.plot.logx, self.plot.logy = g.x.scale == "log", g.y.scale == "log"
            self.rest.logx = self.plot.logx
            for q, l in (("undo", g._undo), ("redo", g._redo)):
                self.tb[q].setEnabled(bool(l))
            key = (g.img.cacheKey(), c["color"] if c else "", self.curve)
            if key != self._key:
                self._key, self.line, self._many, self.added = key, None, False, 0
                self.e_from.clear()
            self._find_line()
        self.pts = sorted(p for p in self.pts if math.isfinite(p[0]) and math.isfinite(p[1]))
        self._range()
        self.go()

    def _edited(self):
        self.g._refresh()                                        # it calls follow()

    def _find_line(self):
        """The printed line under the points, to see where the fit leaves it."""
        c = self.g.cv.curve()
        if not c or len(c["points"]) < 3:
            self.line = None
            return
        if self.line is not None:
            lx, ly = self.line
            q = [abs(float(np.interp(p[0], lx, ly)) - p[1]) < 14 for p in c["points"] if lx[0] <= p[0] <= lx[-1]]
            if q and sum(q) >= .6 * len(q):
                return
        self.line = None
        p = c["points"][::max(1, len(c["points"]) // 60)]
        l = G.printed_line(self.g.a, self.g.box, p, self.g.words, self.g.areas)
        if l:
            self.line = np.array([q[0] for q in l], float), np.array([q[1] for q in l], float)

    def _scales(self):
        return (self.g.x.scale, self.g.y.scale) if self.g is not None else ("log" if self.plot.logx else "linear", "log" if self.plot.logy else "linear")

    def _dot(self):
        """One pixel of the picture, in the units of the y axis."""
        return abs(1 / self.g.y.k["b"]) if self.g is not None and self.g.y.ready else 0.0

    # ------------------------------------------------------------ the fit
    def _make(self, points, quiet=False):
        """The chosen fit through these points, or None with a reason in self.why."""
        self.why = ""
        sx, sy = self._scales()
        n = len({p[0] for p in points})
        if self.mode == "smooth":
            r = C.smooth(points, self.how.currentData(), None if self.auto.isChecked() else self.slide.value() / 60, sx, sy, self._dot())
            self.why = "" if r else "A fit needs at least 4 points."
            return r
        if self.mode == "formula":
            k = self.which.currentData()
            r = C.formula(points, k, self.deg.value(), sy)
            q = C.FORMULAS[k]
            self.why = "" if r else "This formula needs x values above 0." if "need" in q and n > 2 and not q["need"](np.array([p[0] for p in points]), None) else "This formula does not suit these points, or there are too few of them."
            return r
        if self.mode == "peaks":
            return self._peaks(points)
        if not self.own.text().strip():
            self.why = "Type a formula. x is the axis; every other letter is a number to be found, for example a*exp(-x/b) + c. You can use exp, ln, log, sqrt, sin, cos, tan and ^."
            return None
        try:
            v = {}
            for t in self.start.text().replace(";", ",").split(","):
                if t.strip():
                    a, _, b = t.partition("=")
                    v[a.strip()] = float(b)
        except ValueError:
            self.why = "Write the start values like this: a=1, b=20"
            return None
        try:
            return C.own(points, self.own.text(), v, sy)
        except ValueError as ex:
            self.why = str(ex)
            return None

    def _peaks(self, points):
        r = F.fit(points, self.n.value() if self._many else 0, self.shape, self.base)
        if not r:
            self.why = "No peaks were found. Try another number of peaks, or use at least 8 points."
            return None
        if not self._many:
            self._many = True
            self.n.blockSignals(True)
            self.n.setValue(len(r["peaks"]))
            self.n.blockSignals(False)
        x, y = C.clean(points)
        f = C.Fit(lambda t: F.value(r, self.shape, t), x, y)
        f.peaks, f.text = r, "Sum of peaks"
        for k, p in enumerate(r["peaks"]):
            n = " %d" % (k + 1) if len(r["peaks"]) > 1 else ""
            f.params = list(f.params) + [("Position" + n, p["at"], p["d_at"]), ("Height" + n, p["high"], p["d_high"]), ("Width at half height" + n, p["wide"], p["d_wide"]), ("Area" + n, p["area"], math.nan)]
            if self.shape == "mixed":
                f.params.append(("Lorentz share" + n, p["part"], p["d_part"]))
        if self.base:
            f.params.append(("Base line", r["b0"], math.nan))
        if self.base > 1:
            f.params.append(("Slope of the base line", r["b1"], math.nan))
        return f

    def go(self):
        poly = self.which.currentData() == "poly"
        self.deg.setVisible(poly), self.l_deg.setVisible(poly)
        self.slide.setEnabled(self.how.currentData() != "join"), self.auto.setEnabled(self.how.currentData() != "join")
        self.r = self._make(self.pts)
        if self.r is not None and not self.r.ok:
            self.r, self.why = None, "No fit was found for these points."
        if self.r and self.mode == "smooth" and self.auto.isChecked():
            self.slide.blockSignals(True)
            self.slide.setValue(int(round((self.r.at or 0) * 60)))
            self.slide.blockSignals(False)
        self._show()
        self.fresh()

    def _grid(self, n=500):
        """x values close enough for a smooth line, even on the paper."""
        sx = self._scales()[0]
        a, b = C.there([self.pts[0][0], self.pts[-1][0]], sx)
        return C.back(np.linspace(a, b, n), sx)

    def _show(self):
        r = self.r
        data = dict(name="Points" if self.g is None else "Points (%d)" % len(self.pts), color=paint(1), kind="points", pts=self.pts)
        self.over, self.away = None, None
        if not r:
            self.plot.show_lines([data])
            self.rest.show_lines([])
            self.out.setHtml("<p>%s</p>" % html.escape(self.why))
        else:
            x = self._grid()
            y = r.y(x)
            l = [data]
            pk = getattr(r, "peaks", None)
            if pk and len(pk["peaks"]) > 1:
                l += [dict(name="Peak %d" % (k + 1), color=paint(k + 2), kind="thin", pts=list(zip(x.tolist(), (pk["b0"] + pk["b1"] * x + F.shape(p, self.shape, x)).tolist()))) for k, p in enumerate(pk["peaks"])]
            self.plot.show_lines(l + [dict(name="Fit", color="#0b7a55", kind="line", pts=list(zip(x.tolist(), y.tolist())))])
            px, py = np.array(self.pts).T
            e = py - r.y(px)
            self.rest.show_lines([dict(name="", color="#9aa6ae", kind="thin", pts=[(self.pts[0][0], 0.0), (self.pts[-1][0], 0.0)]), dict(name="", color=paint(1), kind="points", pts=list(zip(px.tolist(), e.tolist())))])
            self.out.setHtml(self._words(r))
        if self.g is not None:
            self._on_graph()

    def _words(self, r):
        h = []
        if self.mode != "smooth":
            h.append("<p><b>%s</b></p>" % html.escape(r.text))
        if r.params:
            h.append("<table cellspacing='0' cellpadding='2'>" + "".join("<tr><td>%s&nbsp;&nbsp;</td><td>%s</td></tr>" % (html.escape(n), g5(v) if not math.isfinite(d) or not d else pm(v, d)) for n, v, d in r.params) + "</table>")
            if any(math.isfinite(d) and v and abs(d) > abs(v) for _, v, d in r.params):
                h.append("<p>Some numbers are hardly known: these points do not settle them. Try a simpler formula.</p>")
        h.append("<p>R\u00b2 = %.5f<br>Typical distance from the points: %s<br>Largest: %s at x = %s</p>" % (r.r2, g5(r.rms), g5(r.worst[1]), g5(r.worst[0])))
        if r.params:
            h.append("<p>\u00b1 is the uncertainty of the fit alone, not of reading the graph.</p>")
        return "".join(h)

    # ------------------------------------------------------------ on the graph
    def _on_graph(self):
        g, r, cv = self.g, self.r, self.cv
        cv.over, cv.warn = [], []
        sx, sy = g.x, g.y
        bad = False
        if r and sx.ready and sy.ready:
            c = g.cv.curve()
            a, b = min(p[0] for p in c["points"]), max(p[0] for p in c["points"])
            px = np.linspace(a, b, max(80, int(b - a)))
            py = self._place(r.y(self._value(px)))
            q = []
            for u, v in zip(px.tolist(), py.tolist()):
                if math.isfinite(v) and -2000 < v < 12000:
                    q.append((u, v))
                else:
                    cv.over += [q] if len(q) > 1 else []
                    q = []
            cv.over += [q] if len(q) > 1 else []
            if self.line is not None:
                lx, ly = self.line
                k = (lx >= a) & (lx <= b)
                lx, ly = lx[k], ly[k]
                if len(lx) > 5:
                    d = np.abs(self._place(r.y(self._value(lx))) - ly)
                    d = np.where(np.isfinite(d), d, 1e4)
                    lean = np.gradient(ly, lx) if (np.diff(lx) > 0).all() else np.zeros(len(lx))
                    lean = np.convolve(np.pad(lean, 3, "edge"), np.ones(7) / 7, "valid")
                    d /= np.sqrt(1 + lean ** 2)                  # the shortest way to a steep line, not straight up
                    lim = max(4.0, .010 * (g.box[3] - g.box[1]))
                    off = d > lim
                    s, e = G._runs(off)
                    for u, v in zip(s, e):
                        if v - u > 2:
                            cv.warn.append(list(zip(lx[u:v].tolist(), ly[u:v].tolist())))
                    self.away = (lx, ly, d, lim)
                    bad = bool(cv.warn)
        cv.update()
        crowded = bad and self._where() is None
        self.b_add.setEnabled(bad and not crowded and self.mode == "smooth")
        n = len(self.pts)
        if not r:
            t, k = ("Add at least %d points on the line." % max(4, n + 1) if n < 4 else self.why), 1
        elif bad and crowded and self.mode == "smooth":
            t, k = "The fit cuts off the orange part although there are points. Move the slider to \u201cCloser\u201d.", 1
        elif bad and self.mode == "smooth":
            t, k = "Too few points in the orange part: the fit leaves the printed line. Click beside the line to add some.", 1
        elif bad:
            t, k = "The fit leaves the printed line in the orange part. Another formula may suit it better.", 1
        elif self.line is not None:
            t, k = "The fit follows the printed line everywhere.", 0
        else:
            t, k = "There is no printed line under these points, so only the points are compared. You can still add or delete points.", 0
        if self.added:
            t += " %d point%s added." % (self.added, " was" if self.added == 1 else "s were")
        self.tell.setText(t)
        self.tell.setStyleSheet("background: %s; color: #17242c; border-radius: 10px;" % ("#fdeedd" if k else "#e3f3ec"))

    def _value(self, px):
        a = self.g.x
        return C.back((np.asarray(px, float) - a.k["a"]) / a.k["b"], a.scale)

    def _place(self, y):
        a = self.g.y
        return a.k["a"] + a.k["b"] * C.there(y, a.scale)

    def _where(self):
        """The place on the printed line where a point is missing most, away from the points that are there."""
        if self.away is None:
            return None
        lx, ly, d, lim = self.away
        p = np.array([(q[0], q[1]) for q in self.g.cv.curve()["points"]])
        near = np.min(np.hypot(lx[:, None] - p[None, :, 0], ly[:, None] - p[None, :, 1]), 1)
        q = np.where(near > 6, d, 0)
        k = int(q.argmax())
        return (float(lx[k]), float(ly[k])) if q[k] > lim else None

    def fill(self):
        """Adds points from the printed line until the fit follows it."""
        c = self.g.cv.curve()
        if not c or self._where() is None:
            return
        self.g._keep()
        n = 0
        while n < 40:
            at = self._where()
            if at is None:
                break
            c["points"] = sorted(c["points"] + [[at[0], at[1], False]], key=lambda q: q[0])
            n += 1
            self.pts = sorted(self.g.data())
            self.r = self._make(self.pts)
            if not self.r:
                break
            self._on_graph()
        self.added += n
        self.cv.sel = None
        self.g._refresh()

    def _to_graph(self):
        """The fit as a curve of its own, one point per pixel column."""
        if not self.r:
            return
        g, c = self.g, self.g.cv.curve()
        l = [[u, v, False] for part in self.cv.over or [] for u, v in part]
        if not l:
            return
        g._keep()
        g._new(dict(name=self.curve + " (fit)", color="#0b7a55", kind="line", points=l))
        i = g.curves.index(c)
        g.cv.cur = i
        g._sync()
        self.toast.say("The fit is now a curve in the graph window.")

    # ------------------------------------------------------------ comparing
    def compare(self):
        if len(self.pts) < 8:
            return self.toast.say("Comparing needs at least 8 points.")
        self.setCursor(Qt.CursorShape.WaitCursor)
        sx, sy = self._scales()
        rows = []
        for link, name, f in [("smooth:" + k, n.replace(" (standard)", ""), lambda p, k=k: C.smooth(p, k, None, sx, sy, self._dot())) for k, n in C.SMOOTH[:3]] + \
                [("formula:poly/%d" % n, "Polynomial, x^%d" % n, lambda p, n=n: C.formula(p, "poly", n, sy)) for n in (2, 3, 6)] + \
                [("formula:" + k, C.FORMULAS[k]["name"], lambda p, k=k: C.formula(p, k, 3, sy)) for k in ("line", "exp1", "exp2", "power", "scurve", "bind", "itc")]:
            try:
                r = f(self.pts)
                e = C.left_out(self.pts, f) if r and r.ok else math.inf
            except (ValueError, np.linalg.LinAlgError, FloatingPointError):
                e = math.inf
            if math.isfinite(e):
                rows.append((e, r.r2, link, name))
        self.unsetCursor()
        rows.sort()
        self.out.setHtml("<p><b>Error at points that a fit has not seen</b><br>Small is good. Click a name to use it.</p><table cellspacing='0' cellpadding='3'>" + "".join(
            "<tr><td><a href='%s'>%s</a>&nbsp;&nbsp;</td><td>%s</td></tr>" % (l, html.escape(n), "%.3g" % e) for e, _, l, n in rows) + "</table>")
        self.rows = rows

    # ------------------------------------------------------------ new points
    def _range(self):
        if not self.pts:
            return
        a, b = self.pts[0][0], self.pts[-1][0]
        step = C.round_step(b - a) if b > a else 1.0
        if not self.e_from.text().strip() or not self.e_from.isModified() and not self.e_to.isModified():
            self.e_from.setText("%.10g" % (math.ceil(a / step - 1e-9) * step))
            self.e_to.setText("%.10g" % (math.floor(b / step + 1e-9) * step))
        if not self.e_step.isModified() or not self.e_step.text().strip() or (self.by == "count") != getattr(self, "_was_count", False):
            self.e_step.setText("200" if self.by == "count" else "%.10g" % step)
            self.e_step.setModified(False)
        self._was_count = self.by == "count"

    def wanted(self):
        """The x values that are asked for, or a sentence that says what is wrong."""
        num = lambda e: G.value_of(e.text()) if G.value_of(e.text()) is not None else float(e.text().replace(",", "."))
        try:
            if self.by == "own":
                t = self.e_own.text().replace(";", " ").replace(", ", " ").replace("\t", " ").replace("\n", " ")
                x = [float(q) for p in t.split() for q in p.split(",") if q]
                return np.array(x) if x else "Type the x values that you need, for example 400, 410, 425.5"
            a, b, s = num(self.e_from), num(self.e_to), num(self.e_step)
        except ValueError:
            return "One of these is not a number."
        if not all(math.isfinite(v) for v in (a, b, s)) or b <= a or s <= 0:
            return "\u201cFrom\u201d must be smaller than \u201cto\u201d, and the step larger than 0."
        if self.by == "count":
            n = int(s)
            if n < 2 or n > 100000:
                return "Between 2 and 100,000 points are possible."
            sx = self._scales()[0]
            q = C.there([a, b], sx)
            return C.back(np.linspace(q[0], q[1], n), sx) if np.isfinite(q).all() else "This axis has no such numbers."
        return C.even(a, b, s) if (b - a) / s <= 100000 else "This step gives more than 100,000 points."

    def fresh(self):
        """The table of new points."""
        x = self.wanted() if self.r else ""
        self.new = []
        if isinstance(x, str):
            self.t.setRowCount(0)
            return self.info.setText(x or NEW_NOTE)
        y, e = self.r.y(x), self.r.sd(x)
        lo, hi = self.pts[0][0], self.pts[-1][0]
        eps = 1e-9 * (hi - lo)
        out = (x < lo - eps) | (x > hi + eps)
        if self.mode == "smooth":                                # smoothing knows nothing beyond the points
            y = np.where(out, np.nan, y)
        self.new = [[float(a), float(b) if math.isfinite(b) else "", float(c) if e is not None and math.isfinite(c) and math.isfinite(b) else ""] for a, b, c in zip(x, y, e if e is not None else x)]
        show = self.new[:400]
        self.t.setUpdatesEnabled(False)
        self.t.setRowCount(len(show))
        for i, r in enumerate(show):
            for j, v in enumerate(r):
                self.t.setItem(i, j, QTableWidgetItem("\u2013" if v == "" else "%.3g" % v if j == 2 else "%.7g" % v if j == 0 else "%.6g" % v))
        self.t.setUpdatesEnabled(True)
        n = int(out.sum())
        self.info.setText("%d new points. %s" % (len(x), NEW_NOTE) + ("" if not n else " %d of them %s outside your points%s." % (n, "lies" if n == 1 else "lie", " and stay empty" if self.mode == "smooth" else ": there the formula is a guess")))

    def tables(self):
        if not self.r or not self.new:
            return []
        px, py = np.array(self.pts).T
        f = self.r.y(px)
        a = [["x", "fit", "\u00b1"]] + self.new
        b = [["x", "y (read)", "fit", "difference"]] + [[float(q) for q in v] for v in zip(px, py, f, py - f)]
        c = [["Fit", self.r.text], ["Curve", self.curve]] + [["", ""]] + [["Number", "Value", "\u00b1"]] * bool(self.r.params) + [[n, v, d if math.isfinite(d) else ""] for n, v, d in self.r.params]
        c += [["R\u00b2", self.r.r2], ["Typical distance from the points", self.r.rms], ["Largest distance", self.r.worst[1]], ["at x", self.r.worst[0]], ["Note", NEW_NOTE]]
        return [("Fitted points", a), ("Points and fit", b), ("Result", c)]
