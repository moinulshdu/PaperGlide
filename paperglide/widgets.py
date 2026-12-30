"""Small building blocks of the window."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox,
                               QTabBar, QToolButton, QVBoxLayout, QWidget)

from . import icons
from .theme import THEMES

SWATCHES = ("#ffd23f", "#8fdba3", "#8cc6f5", "#f59ec0", "#c2410c", "#1d5fb4", "#0b5f66", "#1b2430")
SWATCH_NAMES = ("Yellow", "Green", "Light blue", "Pink", "Orange red", "Blue", "Teal", "Black")


def tool_button(name, tip, theme, check=False, size=38, obj="", isize=20):
    b = QToolButton()
    b.setProperty("ic", name)
    b.setProperty("isize", isize)
    b.setObjectName(obj)
    b.setToolTip(tip)
    b.setAccessibleName(tip.split(" (")[0])
    b.setCheckable(check)
    b.setFixedSize(size, size)
    b.setIconSize(QSize(isize, isize))
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    paint_button(b, theme)
    return b


def paint_button(b, theme):
    t = THEMES[theme]
    n = b.property("ic")
    if n:
        on = {"tool": t["accentink"], "segb": t["accent"]}.get(b.objectName(), t["onink"])
        b.setIcon(icons.icon(n, b.property("fg") or t["icon"], b.property("fg") or on, b.property("isize") or 20))


def repaint_icons(root, theme):
    for b in root.findChildren(QToolButton):
        paint_button(b, theme)


class Swatch(QToolButton):
    def __init__(self, color, name, parent=None):
        super().__init__(parent)
        self.color = color
        self.setCheckable(True)
        self.setFixedSize(30, 30)
        self.setToolTip(name)
        self.setAccessibleName(name)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        ink = self.palette().color(self.foregroundRole())
        r = QRectF(self.rect()).adjusted(4, 4, -4, -4)
        p.setPen(QPen(QColor("#8a969f"), 1))
        p.setBrush(QColor(self.color))
        p.drawEllipse(r)
        if self.isChecked() or self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(ink, 2.2))
            p.drawEllipse(r.adjusted(-2.5, -2.5, 2.5, 2.5))


class Swatches(QWidget):
    picked = Signal(str)

    def __init__(self, colors=SWATCHES, names=SWATCH_NAMES, custom=True):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        self.items = []
        for c, n in zip(colors, names):
            s = Swatch(c, n)
            s.clicked.connect(lambda _=False, c=c: self._pick(c))
            lay.addWidget(s)
            self.items.append(s)
        if custom:
            b = self.extra = QToolButton(text="+", toolTip="Another color")
            b.setFixedSize(28, 28)
            b.setAccessibleName("Another color")
            b.clicked.connect(self._other)
            lay.addWidget(b)
        self.color = colors[0]

    def set(self, c):
        self.color = c
        for s in self.items:
            s.setChecked(s.color.lower() == c.lower())

    def _pick(self, c):
        self.set(c)
        self.picked.emit(c)

    def _other(self):
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor(self.color), self.window(), "Choose a color")
        if c.isValid():
            self._pick(c.name())


class Toast(QLabel):
    """A short message at the bottom of the window."""

    def __init__(self, parent):
        super().__init__(parent, objectName="toast")
        self.setWordWrap(True)
        self.hide()
        self._t = QTimer(self, singleShot=True)
        self._t.timeout.connect(self.hide)

    def say(self, text, ms=3200):
        self.setText(text)
        w = min(520, self.parent().width() - 60)
        fm = QFontMetrics(self.font())
        need = fm.boundingRect(QRect(0, 0, w - 34, 400), int(Qt.TextFlag.TextWordWrap), text)
        self.resize(min(w, need.width() + 40), need.height() + 26)
        self.move((self.parent().width() - self.width()) // 2, self.parent().height() - self.height() - 34)
        self.show()
        self.raise_()
        self._t.start(ms + 25 * len(text))


class Preview(QFrame):
    clicked = Signal()

    def __init__(self, parent, img, caption, theme):
        super().__init__(parent, objectName="popup")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        cap = QLabel(caption, objectName="soft")
        lay.addWidget(cap)
        pic = QLabel()
        pic.setPixmap(QPixmap.fromImage(img))
        lay.addWidget(pic)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.adjustSize()

    def mouseReleaseEvent(self, e):
        self.clicked.emit()


class SelectionBar(QFrame):
    """The small bar that appears next to selected text."""
    act = Signal(str)

    def __init__(self, parent):
        super().__init__(parent, objectName="selbar")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(5, 5, 5, 5)
        lay.setSpacing(2)
        for k, n in (("copy", "Copy text"), ("image", "Copy as image"), ("save", "Save image"), ("highlight", "Highlight"), ("underline", "Underline")):
            b = QToolButton(text=n)
            b.setAccessibleName(n)
            b.clicked.connect(lambda _=False, k=k: self.act.emit(k))
            lay.addWidget(b)
        b = QToolButton()
        b.setText("\u22ef")
        b.setToolTip("More")
        b.setAccessibleName("More")
        m = QMenu(b)
        for k, n in (("strike", "Strike through"), ("squiggly", "Wavy underline"), ("note", "Highlight and add a note"), (None, None),
                     ("toc", "Add to contents"), ("toc1", "Add to contents as a subsection"), (None, None),
                     ("lines", "Copy text with line breaks"), ("speak", "Read aloud from here"), ("sayas", "Say it like this\u2026"), ("find", "Find in all open PDFs"), ("web", "Search the web")):
            if k is None:
                m.addSeparator()
            else:
                m.addAction(n, lambda k=k: self.act.emit(k))
        b.setMenu(m)
        b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        lay.addWidget(b)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.hide()


class AnnotBar(QFrame):
    """The look, the note and the bin for one piece of markup."""
    style = Signal(str, object)
    remove = Signal()
    note = Signal(str)

    def __init__(self, parent, theme):
        super().__init__(parent, objectName="popup")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(8)
        from .stylebar import StyleBar
        self.look = StyleBar(theme, 2, True)
        self.look.changed.connect(self.style)
        self.look.remove.connect(self.remove)
        lay.addWidget(self.look)
        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText("Add a note")
        self.edit.setAccessibleName("Note")
        self.edit.setFixedHeight(74)
        lay.addWidget(self.edit)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.aid = None
        self.hide()

    def load(self, a):
        self.look.load(a["kind"], a)
        if self.aid == a["id"] and a["id"]:
            self.edit.setVisible(a["kind"] not in ("text", "image", "eq"))
            return self._fit()
        self.flush()
        self.aid = a["id"]
        self.edit.setVisible(a["kind"] not in ("text", "image", "eq"))
        self.edit.setPlainText(a.get("note", ""))
        self._old = a.get("note", "")
        self._fit()

    def _fit(self):
        self.layout().activate()
        self.look.adjustSize()
        self.adjustSize()

    def mousePressEvent(self, e):                                # a click between two buttons is not a click on the page
        e.accept()

    def mouseReleaseEvent(self, e):
        e.accept()

    def flush(self):
        if self.aid and self.edit.toPlainText() != self._old:
            self._old = self.edit.toPlainText()
            self.note.emit(self._old)
        self.aid = None

    def focusNextPrevChild(self, n):
        return super().focusNextPrevChild(n)


class TabStrip(QTabBar):
    """Open PDFs along the top."""

    def __init__(self, theme):
        super().__init__()
        self.theme = theme
        self.setMovable(True)
        self.setTabsClosable(False)
        self.setExpanding(False)
        self.setUsesScrollButtons(True)
        self.setElideMode(Qt.TextElideMode.ElideRight)
        self.setDrawBase(False)
        self.setMouseTracking(True)
        self.setAccessibleName("Open PDFs")
        self._hover = -1
        self.dirty = set()

    def tabSizeHint(self, i):
        fm = QFontMetrics(self.font())
        return QSize(max(110, min(250, fm.horizontalAdvance(self.tabText(i)) + 58)), 40)

    def minimumTabSizeHint(self, i):
        return QSize(96, 40)

    def _x(self, i):
        r = self.tabRect(i)
        return QRect(r.right() - 32, r.center().y() - 10, 22, 22)

    def mouseMoveEvent(self, e):
        h = self.tabAt(e.position().toPoint())
        if h != self._hover:
            self._hover = h
            self.update()
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        self._hover = -1
        self.update()

    def mousePressEvent(self, e):
        i = self.tabAt(e.position().toPoint())
        self._press = i if i >= 0 and (e.button() == Qt.MouseButton.MiddleButton or
                                       e.button() == Qt.MouseButton.LeftButton and self._x(i).contains(e.position().toPoint())) else -1
        if self._press < 0:
            super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        i = self.tabAt(e.position().toPoint())
        if getattr(self, "_press", -1) >= 0:
            if i == self._press:
                self.tabCloseRequested.emit(i)
            self._press = -1
            return
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = THEMES[self.theme]
        for i in range(self.count()):
            r = self.tabRect(i)
            if not r.intersects(e.rect()):
                continue
            cur = i == self.currentIndex()
            q = QRectF(r).adjusted(3, 4, -3, -1)
            if cur or i == self._hover:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(t["bg"] if cur else t["hover"]))
                p.drawRoundedRect(q, 10, 10)
            f = self.font()
            f.setBold(cur)
            p.setFont(f)
            p.setPen(QColor(t["ink"] if cur else t["soft"]))
            tr = QRectF(q).adjusted(13, 0, -32, 0)
            p.drawText(tr, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       QFontMetrics(f).elidedText(self.tabText(i), Qt.TextElideMode.ElideRight, int(tr.width())))
            x = QRectF(self._x(i))
            if self.tabData(i) in self.dirty and i != self._hover:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(t["accent"]))
                p.drawEllipse(x.center(), 4, 4)
            else:
                p.drawPixmap(x.topLeft() + QPointF(3, 3), icons.pixmap("x", t["soft"], 16))
            if self.hasFocus() and cur:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(QColor(t["accent"]), 2))
                p.drawRoundedRect(q.adjusted(1, 1, -1, -1), 9, 9)


class _Name(QLabel):
    """The name of the PDF above the page: a click opens the panel to rename or move it."""
    clicked = Signal()

    def __init__(self, theme):
        super().__init__(objectName="head")
        self.theme, self.over = theme, False
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName("Name of the PDF. Press Enter to rename or move it.")

    def _wide(self):
        f = self.font()
        f.setWeight(f.Weight.DemiBold)
        return QFontMetrics(f).horizontalAdvance(self.text()) if self.text() else 0

    def _on(self, e):
        return bool(self.text()) and e.position().x() < self._wide() + 24

    def mouseMoveEvent(self, e):
        o = self._on(e)
        if o != self.over:
            self.over = o
            self.setCursor(Qt.CursorShape.PointingHandCursor if o else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, e):
        self.over = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._on(e):
            return self.clicked.emit()
        super().mousePressEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self.text():
            return self.clicked.emit()
        super().keyPressEvent(e)

    def paintEvent(self, e):
        t = THEMES[self.theme]
        if self.text() and (self.over or self.hasFocus()):
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t["hover"]))
            p.drawRoundedRect(QRectF(-6, 4, self._wide() + 32, self.height() - 8), 7, 7)
            p.end()
        super().paintEvent(e)
        if self.text():
            p = QPainter(self)
            p.drawPixmap(QPointF(self._wide() + 5, self.height() / 2 - 6), icons.pixmap("chev", t["ink"] if self.over else t["soft"], 13))
            p.end()


class PaneHead(QFrame):
    """Title, page and zoom above each view."""
    goPage = Signal(int)
    zoom = Signal(object)
    close = Signal()
    named = Signal()

    def __init__(self, theme):
        super().__init__(objectName="panehead")
        self.setFixedHeight(40)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 3, 6, 0)
        lay.setSpacing(5)
        self.title = _Name(theme)
        self.title.clicked.connect(self.named)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addWidget(self.title, 1)
        self.page = QLineEdit()
        self.page.setFixedWidth(46)
        self.page.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page.setToolTip("Type a page number (Ctrl+G)")
        self.page.setAccessibleName("Page number")
        self.page.returnPressed.connect(self._go)
        self.of = QLabel(objectName="soft")
        lay.addWidget(self.page)
        lay.addWidget(self.of)
        lay.addSpacing(8)
        S = 30
        self.b_out = tool_button("minus", "Zoom out (Ctrl+-)", theme, size=S, isize=16)
        self.b_pct = QToolButton(text="100%", toolTip="Zoom")
        self.b_pct.setFixedSize(52, S)
        self.b_pct.setAccessibleName("Zoom level")
        self.b_in = tool_button("plus", "Zoom in (Ctrl++)", theme, size=S, isize=16)
        self.b_w = tool_button("fitw", "Fit width", theme, size=S, isize=18)
        self.b_p = tool_button("fitp", "Fit page", theme, size=S, isize=18)
        self.b_c = tool_button("fitc", "Fit one column (C)", theme, size=S, isize=18)
        m = QMenu(self.b_pct)
        for z in (50, 75, 100, 125, 150, 200, 300, 400):
            m.addAction("%d%%" % z, lambda z=z: self.zoom.emit(z / 100))
        self.b_pct.setMenu(m)
        self.b_pct.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.b_out.clicked.connect(lambda: self.zoom.emit("out"))
        self.b_in.clicked.connect(lambda: self.zoom.emit("in"))
        self.b_w.clicked.connect(lambda: self.zoom.emit("width"))
        self.b_p.clicked.connect(lambda: self.zoom.emit("page"))
        self.b_c.clicked.connect(lambda: self.zoom.emit("column"))
        self.b_x = tool_button("x", "Close this view", theme, size=S, isize=18)
        self.b_x.clicked.connect(self.close)
        for b in (self.b_out, self.b_pct, self.b_in, self.b_w, self.b_p, self.b_c, self.b_x):
            lay.addWidget(b)
        self.n = 0

    def resizeEvent(self, e):
        w = self.width()
        self.b_p.setVisible(w > 470)
        self.b_c.setVisible(w > 430)
        self.b_out.setVisible(w > 400)
        self.b_in.setVisible(w > 400)
        self.title.setVisible(w > 300)
        self._elide()

    def _go(self):
        try:
            self.goPage.emit(max(1, min(self.n, int(self.page.text()))) - 1)
        except ValueError:
            pass

    def show_page(self, i, n):
        self.n = n
        self.page.setText(str(i + 1) if n else "")
        self.of.setText("of %d" % n if n else "")

    def set_title(self, t):
        self._t = t
        self.title.setToolTip(t + "\nClick to rename or move the file" if t else "")
        self._elide()

    def _elide(self):
        f = self.title.font()
        f.setWeight(f.Weight.DemiBold)
        self.title.setText(QFontMetrics(f).elidedText(getattr(self, "_t", ""), Qt.TextElideMode.ElideRight, max(20, self.title.width() - 26)))

    def showEvent(self, e):
        QTimer.singleShot(0, self._elide)


class ToolRow(QFrame):
    """The top bar: its buttons move closer together before anything is squeezed or cut off."""

    def event(self, e):
        r = super().event(e)
        if e.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest, QEvent.Type.Show):
            self.fit()
        return r

    def fit(self):
        lay = self.layout()
        if lay is None:
            return
        n = other = gaps = 0
        l = []
        for k in range(lay.count()):
            w = lay.itemAt(k).widget()
            if w is None or w.isHidden():
                continue
            gaps += 1
            if isinstance(w, QToolButton):
                l.append(w)
            else:
                other += w.sizeHint().width() if w.minimumWidth() == 0 else w.minimumWidth()
        if not l:
            return
        room = self.width() - lay.contentsMargins().left() - lay.contentsMargins().right() - other
        sp = 3 if room - (gaps + 2) * 3 >= 32 * len(l) else 0
        n = max(26, min(38, (room - (gaps + 2) * sp) // len(l)))
        if lay.spacing() != sp:
            lay.setSpacing(sp)
        for w in l:
            if w.width() != n or w.maximumWidth() != n:
                w.setFixedWidth(n)


def segmented(items, current, fn, theme=None):
    """A row of joined choices; items are (key, label)."""
    from PySide6.QtWidgets import QButtonGroup
    f = QFrame(objectName="seg")
    lay = QHBoxLayout(f)
    lay.setContentsMargins(3, 3, 3, 3)
    lay.setSpacing(3)
    g = QButtonGroup(f)
    f.buttons = {}
    for k, n in items:
        b = QToolButton(text=n, objectName="segb", checkable=True)
        b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        b.setFixedHeight(32)
        b.setAccessibleName(n)
        b.setChecked(k == current)
        b.clicked.connect(lambda _=False, k=k: fn(k))
        g.addButton(b)
        lay.addWidget(b)
        f.buttons[k] = b
    return f
