"""The box in which an equation is typed: LaTeX below, the finished equation above, symbols to click."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap, QTextCursor
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from . import equation as Q
from .theme import THEMES
from .widgets import segmented, tool_button

_icons = {}


def _sign(tex, color):
    """A symbol as the picture of a button."""
    if (tex, color) not in _icons:
        pm = QPixmap(96, 80)
        pm.fill(Qt.GlobalColor.transparent)
        try:
            e = Q.make(tex)
            s = min(15.0, 44 / e.w * Q.BASE, 36 / e.h * Q.BASE)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            w, h = Q.size_of(tex, s)
            Q.draw(p, tex, s, QPointF(48 - w, 40 - h), 2, color)
            p.end()
        except Q.NotReady:
            pass
        pm.setDevicePixelRatio(2)
        _icons[tex, color] = QIcon(pm)
    return _icons[tex, color]


class _Preview(QWidget):
    def __init__(self, box):
        super().__init__(box)
        self.b = box
        self.setMinimumHeight(76)
        self.setAccessibleName("Preview of the equation")

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        s, tex = self.b.s, self.b.good
        p.setPen(QColor(THEMES[self.b.view.theme]["line"]))
        p.setBrush(QColor(s.get("fill") or "#ffffff"))               # as on paper
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 10, 10)
        if not tex:
            return
        w, h = Q.size_of(tex, 20)
        z = min(1.0, (self.width() - 20) / w, (self.height() - 12) / h)
        if tex != self.b.text():                                     # the last one that could be drawn, while something is still missing
            p.setOpacity(.35)
        Q.draw(p, tex, 20, QPointF((self.width() - w * z) / 2, (self.height() - h * z) / 2), z, s["color"])


class _Edit(QPlainTextEdit):
    def __init__(self, box):
        super().__init__(box)
        self.b = box

    def keyPressEvent(self, e):
        k, m = e.key(), e.modifiers()
        if k == Qt.Key.Key_Escape:
            return self.b.cancel()
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not m & Qt.KeyboardModifier.ShiftModifier:
            return self.b.finish(True)
        if k == Qt.Key.Key_Tab and not m:
            return self.b.next_gap()
        super().keyPressEvent(e)


class EquationBox(QFrame):
    """Stands beside the place on the page. It counts as the editor of its view, like the box for text."""

    def __init__(self, view, a, h):
        super().__init__(view.viewport(), objectName="popup")
        from .stylebar import StyleBar
        self.view, self.a, self.aid, self.page = view, a, a["id"] if a else None, h[0]
        self.s = {k: a.get(k, v) for k, v in dict(size=10.0, color="#1b2430", fill="").items()} if a else dict(view.set["styles"]["eq"])
        self.at = (a["rect"][0], (a["rect"][1] + a["rect"][3]) / 2) if a else (float(h[1]), float(h[2]))
        self.done, self.good, self.why = False, "", ""
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setFixedWidth(max(300, min(470, view.viewport().width() - 16)))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        self.preview = _Preview(self)
        lay.addWidget(self.preview)
        self.edit = _Edit(self)
        self.edit.setAccessibleName("Equation in LaTeX")
        self.edit.setPlaceholderText("Type LaTeX, for example  E = \\frac{hc}{\\lambda}")
        f = QFont("Liberation Mono")
        f.setPixelSize(14)
        self.edit.setFont(f)
        self.edit.setStyleSheet("font-family: 'Liberation Mono'; font-size: 14px;")
        self.edit.setFixedHeight(64)
        lay.addWidget(self.edit)
        self.hint = QLabel(objectName="soft", wordWrap=True)
        self.hint.setMinimumHeight(18)
        lay.addWidget(self.hint)
        self.groups = segmented([(n, n) for n, _ in Q.SYMBOLS], Q.SYMBOLS[0][0], self._group, view.theme)
        lay.addWidget(self.groups)
        self.grid = QWidget()
        self.grid.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        g = QGridLayout(self.grid)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(3)
        lay.addWidget(self.grid)
        self.look = StyleBar(view.theme, 1, False, False)
        self.look.load("eq", self.s)
        self.look.changed.connect(self.set_style)
        lay.addWidget(self.look)
        r = QHBoxLayout()
        if a:
            b = tool_button("trash", "Delete the equation", view.theme, size=34)
            b.clicked.connect(self.drop)
            r.addWidget(b)
        r.addStretch()
        b = QPushButton("Cancel")
        b.clicked.connect(self.cancel)
        r.addWidget(b)
        self.b_ok = QPushButton("Done" if a else "Insert", objectName="primary")
        self.b_ok.setToolTip("Enter. Shift+Enter starts a new line.")
        self.b_ok.clicked.connect(lambda: self.finish(True))
        r.addWidget(self.b_ok)
        lay.addLayout(r)
        self.t = QTimer(self, singleShot=True, interval=70)
        self.t.timeout.connect(self.fresh)
        self.edit.textChanged.connect(self.t.start)
        self._group(Q.SYMBOLS[0][0])
        first = a["tex"] if a else view.unfinished
        view.unfinished = ""
        self.edit.setPlainText(first)
        self.edit.moveCursor(QTextCursor.MoveOperation.End)
        self.fresh()
        self.place()
        self.show()
        self.raise_()
        self.edit.setFocus()

    # ---- typing
    def text(self):
        return self.edit.toPlainText().strip()

    def fresh(self):
        self.t.stop()
        t = self.text()
        try:
            Q.make(t)
            self.good, self.why = t, ""
        except Q.NotReady as ex:
            self.why = str(ex)
            if not t:
                self.good = ""
        self.hint.setText(self.why if t or not Q.available() else "Enter inserts it, Tab goes to the next empty place, Esc cancels.")
        self.b_ok.setEnabled(not self.why)
        self.preview.update()
        self.view.viewport().update()
        a = self.item() if self.isVisible() else None
        if a and self.geometry().adjusted(0, -4, 0, 4).intersects(self.view.screen_rect(a["page"], a["rect"]).toRect()):
            self.place()                                             # the equation grew under the box: make room

    def _group(self, name):
        g = self.grid.layout()
        while g.count():
            w = g.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        n = max(6, (self.width() - 24) // 49)
        ink = THEMES[self.view.theme]["ink"]
        for i, (show, ins, tip) in enumerate(dict(Q.SYMBOLS)[name]):
            b = QToolButton()
            b.setIcon(_sign(show, ink))
            b.setIconSize(QSize(48, 40))
            b.setFixedSize(46, 38)
            b.setToolTip("%s\n%s" % (tip, ins.strip().replace("{}", "{ }")))
            b.setAccessibleName(tip)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, t=ins: self.insert(t))
            g.addWidget(b, i // n, i % n)
        g.setColumnStretch(n, 1)
        self.edit.setFocus()
        QTimer.singleShot(0, self.place)

    def insert(self, t):
        """Puts a symbol at the pointer. What was selected goes into its first empty place."""
        c = self.edit.textCursor()
        chosen = c.selectedText().replace("\u2029", "\n")
        k = t.find("{}")
        if chosen and k >= 0:
            t = t[:k + 1] + chosen + t[k + 1:]
            k += len(chosen)
            k2 = t.find("{}", k)
            k = k2 if k2 >= 0 else k
        elif chosen:
            t = chosen + t
            k = -1
        at = c.selectionStart()
        c.insertText(t)
        if k >= 0:
            c.setPosition(at + k + 1)
            self.edit.setTextCursor(c)
        self.edit.setFocus()

    def next_gap(self):
        """Tab: into the next empty {}, or out of the brackets."""
        c, t = self.edit.textCursor(), self.edit.toPlainText()
        k = t.find("{}", c.position())
        if k >= 0 and k + 1 != c.position():
            c.setPosition(k + 1)
        else:
            k = t.find("}", c.position())
            c.setPosition(k + 1 if k >= 0 else len(t))
        self.edit.setTextCursor(c)

    def set_style(self, k, x):
        self.s[k] = float(x) if k == "size" else x
        self.view.set["styles"]["eq"][k] = self.s[k]                 # and for the next one
        self.look.load("eq", self.s)
        self.preview.update()
        self.view.viewport().update()

    # ---- on the page
    def item(self):
        """The equation as it will stand on the page, or None."""
        if not self.good:
            return None
        w, h = Q.size_of(self.good, self.s["size"])
        W, H = map(float, self.view.doc.sizes[self.page])
        x, y = max(0.0, min(self.at[0], W - w)), max(0.0, min(self.at[1] - h / 2, H - h))
        return dict(id="tmp", kind="eq", page=self.page, tex=self.good, rect=(float(x), float(y), float(x + w), float(y + h)), **self.s)

    def place(self):
        if self.done:
            return
        v, z = self.view, self.view.zoom
        self.layout().activate()
        self.adjustSize()
        a = self.item()
        r = a["rect"] if a else (*self.at, *self.at)
        x, top, low = v.page_x(self.page) + r[0] * z, v.page_y(self.page) + r[1] * z, v.page_y(self.page) + r[3] * z
        W, H = v.viewport().width(), v.viewport().height()
        y = low + 14
        if y + self.height() > H - 6:
            y = top - self.height() - 14
        if y < 6:                                                    # no room above or below: beside it
            y = max(6, H - self.height() - 6)
            right = v.page_x(self.page) + r[2] * z + 16
            x = right if right + self.width() < W - 6 else x - self.width() - 16
        self.move(int(max(6, min(x, W - self.width() - 6))), int(y))

    # ---- ending
    def _end(self):
        self.done = True
        self.t.stop()
        self.view._editor = None
        self.hide()
        self.deleteLater()
        self.view.viewport().update()

    def finish(self, tell=False):
        """Enter, or a click beside the box. It stays open while the equation cannot be drawn."""
        self.fresh()
        if self.why and self.text():
            if tell:
                self.view.message.emit(self.why)
            self.edit.setFocus()
            return None
        r = self.commit()
        v = self.view
        if v.tool == "eq":
            v.toolDone.emit()
        v.setFocus()
        if r:
            v.pick(r)
        return r

    def commit(self):
        """Whatever happens next, the box closes now. An unfinished equation waits for the next box."""
        if self.done:
            return None
        self.fresh()
        v, t, a = self.view, self.text(), self.item()
        self._end()
        if not t:
            if self.a:
                v.doc.remove(self.aid)
            return None
        if self.why:
            v.unfinished = t
            v.message.emit("The equation is not finished. It is kept and opens again with the next equation.")
            return None
        a.pop("id"), a.pop("page"), a.pop("kind")
        if not self.a:
            return v.doc.add(dict(a, page=self.page, kind="eq"))[0]["id"]
        if any(self.a.get(k) != x for k, x in a.items() if k != "rect"):
            v.doc.modify(self.aid, **a)
        return self.aid

    def cancel(self):
        v = self.view
        self._end()
        if v.tool == "eq":
            v.toolDone.emit()
        v.setFocus()

    def drop(self):
        self._end()
        self.view.doc.remove(self.aid)

    # a click between two parts of the box is not a click on the page
    def mousePressEvent(self, e):
        e.accept()

    def mouseReleaseEvent(self, e):
        e.accept()

    def mouseDoubleClickEvent(self, e):
        e.accept()

    def wheelEvent(self, e):
        e.accept()
