"""One row of choices for anything that is drawn or typed on a page: before it is made, while it is typed, and when it is selected later."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QButtonGroup, QComboBox, QFrame, QHBoxLayout, QMenu, QToolButton, QVBoxLayout, QWidget

from . import icons
from .textbox import FONTS
from .theme import THEMES
from .widgets import Swatches, tool_button

GROUP = {"text": "text", "ink": "pen", "pen": "pen", "rect": "shape", "ellipse": "shape", "line": "shape", "arrow": "shape", "highlight": "mark", "underline": "mark", "strike": "mark", "squiggly": "mark",
         "note": "note", "image": "image", "eq": "eq"}
SIZES = (6, 7, 8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 36, 48, 72)
WIDTHS = (.5, .75, 1, 1.5, 2, 3, 4, 6, 8, 12)
FILLS = (("No fill", ""), ("White", "#ffffff"), ("Light yellow", "#fff3b8"), ("Light green", "#d6f2dc"), ("Light blue", "#d9ebfb"), ("Light pink", "#fbdde9"), ("Light gray", "#e6eaed"))
KINDS = {"rect": (("rect", "rect", "Box"), ("ellipse", "ellipse", "Ellipse")), "line": (("line", "line", "Line"), ("arrow", "arrow", "Arrow")),
         "highlight": (("highlight", "hl", "Highlight"), ("underline", "ul", "Underline"), ("strike", "strike", "Strike through"), ("squiggly", "squig", "Wavy line"))}
KINDS["ellipse"], KINDS["arrow"] = KINDS["rect"], KINDS["line"]
KINDS["underline"] = KINDS["strike"] = KINDS["squiggly"] = KINDS["highlight"]


def _dash_icon(k, color):
    pm = QPixmap(88, 24)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    q = QPen(QColor(color), 4)
    if k != "solid":
        q.setDashPattern([4, 3] if k == "dash" else [.01, 2.4])
        q.setCapStyle(Qt.PenCapStyle.FlatCap if k == "dash" else Qt.PenCapStyle.RoundCap)
    p.setPen(q)
    p.drawLine(5, 12, 83, 12)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


class StyleBar(QWidget):
    changed = Signal(str, object)
    remove = Signal()

    def __init__(self, theme, rows=1, bin_=False, kinds=True):
        super().__init__()
        self.theme, self.rows, self.bin, self.kinds = theme, rows, bin_, kinds
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(7)
        self.sig, self.w, self.quiet = None, {}, False
        self.box = None

    def set_theme(self, theme):
        self.theme, self.sig = theme, None

    def load(self, kind, a):
        """Shows the choices for a kind of markup with the values of a."""
        g = GROUP[kind]
        sig = (g, kind in ("line", "arrow"), kind in ("rect", "ellipse"), self.theme)
        if sig != self.sig:
            self.sig = sig
            self._build(kind, g)
        self.quiet = True
        w = self.w
        if "font" in w:
            w["font"].setCurrentText(a.get("font") or "Inter")
            w["bold"].setChecked(bool(a.get("bold")))
            w["italic"].setChecked(bool(a.get("italic")))
            for k, b in w["align"].items():
                b.setChecked(k == (a.get("align") or "left"))
        if "size" in w:
            w["size"].setCurrentText("%g pt" % round(float(a.get("size", 12)), 1))
        if "width" in w:
            w["width"].setCurrentText("%g pt" % float(a.get("width", 1.5)))
            w["dash"].setCurrentIndex(max(0, w["dash"].findData(a.get("dash") or "solid")))
        if "opacity" in w:
            o = round(float(a.get("opacity", 1)) * 100)
            c = w["opacity"]
            if c.findData(o) < 0:
                c.addItem("%d %%" % o, o)
            c.setCurrentIndex(c.findData(o))
        if "color" in w:
            w["color"].set(a.get("color", "#000000"))
        if "fill" in w:
            self._fill_icon(a.get("fill") or "")
        for k, b in w.get("kind", {}).items():
            b.setChecked(k == kind)
        self.quiet = False

    def _send(self, k, v):
        if not self.quiet:
            self.changed.emit(k, v)

    def _build(self, kind, g):
        if self.box is not None:
            self.box.hide()
            self.box.setParent(None)
            self.box.deleteLater()
        self.box = QWidget()
        self.lay.addWidget(self.box)
        v = QVBoxLayout(self.box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(7)
        lines = []

        def row():
            r = QHBoxLayout()
            r.setSpacing(5)
            v.addLayout(r)
            lines.append(r)
            return r
        r, self.w, th = row(), {}, self.theme
        w = self.w

        def seg(items, key, exclusive=True):
            f = QFrame(objectName="seg")
            f.setFixedHeight(36)
            l = QHBoxLayout(f)
            l.setContentsMargins(3, 3, 3, 3)
            l.setSpacing(1)
            out, group = {}, QButtonGroup(f)
            for k, ic, tip in items:
                b = tool_button(ic, tip, th, True, 30, "segb", 18)
                b.clicked.connect(lambda _=False, k=k: self._send(key, k))
                group.addButton(b)
                l.addWidget(b)
                out[k] = b
            return f, out

        def combo(name, items, width, key, edit=False):
            c = QComboBox()
            c.setAccessibleName(name)
            c.setToolTip(name)
            for t, d in items:
                c.addItem(t, d)
            c.setFixedSize(width, 36)
            c.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
            if edit:                                             # any number can be typed
                c.setEditable(True)
                c.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
                c.setCompleter(None)
                c.lineEdit().setAccessibleName(name)
                lo, hi = edit

                def typed(_=None):
                    if self.quiet:
                        return
                    t = c.currentText().lower().replace("pt", "").replace(",", ".").strip()
                    try:
                        x = min(hi, max(lo, float(t)))
                    except ValueError:
                        return
                    self.quiet = True
                    c.setCurrentText("%g pt" % x)
                    self.quiet = False
                    self._send(key, x)
                c.activated.connect(typed)
                c.lineEdit().editingFinished.connect(lambda: typed() if c.lineEdit().isModified() else None)
            else:
                c.activated.connect(lambda _: self._send(key, c.currentData()))
            return c
        if g == "text":
            w["font"] = combo("Font", [(k, k) for k in FONTS], 124, "font")
            w["size"] = combo("Font size", [("%g pt" % s, s) for s in SIZES], 88, "size", (3, 300))
            r.addWidget(w["font"])
            r.addWidget(w["size"])
            for k, ic, tip in (("bold", "bold", "Bold"), ("italic", "italic", "Italic")):
                b = w[k] = tool_button(ic, tip, th, True, 34, "", 18)
                b.clicked.connect(lambda on, k=k: self._send(k, bool(on)))
                r.addWidget(b)
            f, w["align"] = seg((("left", "alignl", "Align left"), ("center", "alignc", "Center"), ("right", "alignr", "Align right")), "align")
            r.addWidget(f)
        if g == "eq":
            if self.kinds:
                b = w["edit"] = tool_button("edit", "Edit the equation (Enter)", th, size=34, isize=18)
                b.clicked.connect(lambda: self._send("edit", True))
                r.addWidget(b)
            w["size"] = combo("Size", [("%g pt" % s, s) for s in SIZES], 88, "size", (2, 300))
            r.addWidget(w["size"])
        if self.kinds and kind in KINDS:
            f, w["kind"] = seg(KINDS[kind], "kind")
            r.addWidget(f)
        if g != "image":
            w["color"] = Swatches(custom=True)
            w["color"].picked.connect(lambda c: self._send("color", c))
            if g == "text" and self.rows > 1:
                if self.bin:
                    r.addStretch()
                    r.addWidget(self._trash())
                r = row()
            r.addWidget(w["color"])
        if g in ("pen", "shape"):
            if self.rows > 1:
                if self.bin:
                    r.addStretch()
                    r.addWidget(self._trash())
                r = row()
            w["width"] = combo("Thickness", [("%g pt" % s, s) for s in WIDTHS], 90, "width", (.1, 60))
            r.addWidget(w["width"])
            c = w["dash"] = combo("Line style", [], 84, "dash")
            c.setIconSize(QSize(44, 12))
            for n, k in (("Solid", "solid"), ("Dashed", "dash"), ("Dotted", "dot")):
                c.addItem(_dash_icon(k, THEMES[th]["ink"]), "", k)
                c.setItemData(c.count() - 1, n, Qt.ItemDataRole.ToolTipRole)
                c.setItemData(c.count() - 1, n, Qt.ItemDataRole.AccessibleTextRole)
            r.addWidget(c)
        if g in ("text", "eq") or kind in ("rect", "ellipse"):
            b = w["fill"] = QToolButton()
            b.setFixedSize(46, 36)
            b.setToolTip("Fill")
            b.setAccessibleName("Fill")
            b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            m = QMenu(b)
            for n, c in FILLS:
                a = m.addAction(self._sample(c), n)
                a.triggered.connect(lambda _=False, c=c: self._fill(c))
            m.addSeparator()
            m.addAction("Another Color\u2026", self._other)
            b.setMenu(m)
            r.addWidget(b)
        if g in ("pen", "shape", "mark", "image"):
            w["opacity"] = combo("Opacity", [("%d %%" % p, p) for p in (100, 80, 60, 40, 20)], 84, "opacity")
            w["opacity"].activated.disconnect()
            w["opacity"].activated.connect(lambda _: self._send("opacity", w["opacity"].currentData() / 100))
            r.addWidget(w["opacity"])
        if self.bin and not (self.rows > 1 and g in ("text", "pen", "shape")):
            r.addStretch()
            r.addWidget(self._trash())
        elif self.rows > 1:
            r.addStretch()
        self.box.show()

    def _trash(self):
        b = tool_button("trash", "Delete (Del)", self.theme, size=34)
        b.clicked.connect(self.remove)
        return b

    @staticmethod
    def _sample(c, arrow=None):
        pm = QPixmap(64 if arrow else 36, 36)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#7b8790"), 2))
        p.setBrush(QColor(c) if c else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(3, 3, 30, 30, 7, 7)
        if not c:
            p.setPen(QPen(QColor("#c2410c"), 3))
            p.drawLine(8, 28, 28, 8)
        if arrow:
            p.setPen(QPen(QColor(arrow), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPolyline([p_ for p_ in (_pt(43, 15), _pt(50, 22), _pt(57, 15))])
        p.end()
        pm.setDevicePixelRatio(2)
        return QIcon(pm)

    def _fill_icon(self, c):
        self.fill = c
        b = self.w["fill"]
        b.setIcon(self._sample(c, THEMES[self.theme]["icon"]))
        b.setIconSize(QSize(32, 18))

    def _fill(self, c):
        self._fill_icon(c)
        self._send("fill", c)

    def _other(self):
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor(self.fill or "#ffffff"), self.window(), "Choose a fill color")
        if c.isValid():
            self._fill(c.name())


def _pt(x, y):
    from PySide6.QtCore import QPointF
    return QPointF(x, y)
