"""Side panels: contents, thumbnails, notes, figures, search, open PDFs and the picture of a selection."""
from __future__ import annotations

import os
import re

from PySide6.QtCore import QMimeData, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPushButton,
                               QScrollArea, QStyle, QStyledItemDelegate, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import engine as E
from . import icons
from .theme import PAGE, THEMES
from .widgets import segmented, tool_button

ROLE = Qt.ItemDataRole.UserRole


class Panel(QFrame):
    closed = Signal()

    def __init__(self, title, settings, name="panel"):
        super().__init__(objectName=name)
        self.set = settings
        self.doc = None
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(12, 10, 10, 12)
        self.lay.setSpacing(8)
        self.head = QHBoxLayout()
        self.head.setContentsMargins(6, 0, 0, 0)
        self.head.setSpacing(2)
        self.title = QLabel(title, objectName="title")
        self.head.addWidget(self.title, 1)
        self.b_close = tool_button("x", "Close panel", settings["theme"], size=30, isize=18)
        self.b_close.clicked.connect(self.closed)
        self.head.addWidget(self.b_close)
        self.lay.addLayout(self.head)

    def add_head(self, b):
        self.head.insertWidget(self.head.count() - 1, b)

    @property
    def t(self):
        return THEMES[self.set["theme"]]


# ---------------------------------------------------------------- contents
class _Tree(QTreeWidget):
    """A tree without the block of color that Qt draws left of the selected row."""
    panel = None

    def drawBranches(self, p, r, ix):
        t = self.panel.t
        p.fillRect(r, QColor(t["panel"]))
        if self.model().hasChildren(ix):
            pm = icons.pixmap("down" if self.isExpanded(ix) else "right", t["soft"], 14)
            p.drawPixmap(QPointF(r.right() - 15, r.center().y() - 6), pm)


class Contents(Panel):
    go = Signal(int, float)
    addHere = Signal()
    saveDoc = Signal()
    _filling = False
    _focus = None
    heard = None                         # (document, rows) -> how much of each section was heard

    def __init__(self, settings):
        super().__init__("Contents", settings)
        self.tree = _Tree(headerHidden=True, columnCount=2, indentation=16)
        self.tree.panel = self
        self.tree.setAccessibleName("Contents")
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, self.tree.header().ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, self.tree.header().ResizeMode.ResizeToContents)
        self.tree.header().setMinimumSectionSize(20)
        self.tree.setItemDelegate(PageDelegate(self))
        self.tree.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree.itemClicked.connect(self._click)
        self.tree.itemActivated.connect(self._click)
        self.note = QLabel(objectName="soft", wordWrap=True)
        self.lay.addWidget(self.tree, 1)
        self.lay.addWidget(self.note)
        self.items = []
        self._sig = None
        self.edit = False
        th = settings["theme"]
        self.b_edit = tool_button("pen", "Edit the contents", th, True, 30, isize=17)
        self.b_edit.toggled.connect(self.set_edit)
        self.add_head(self.b_edit)
        self.bar = QFrame()
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(1)
        self.btn = {}
        for k, ic, tip in (("add", "plus", "Add the place you are reading"), ("less", "less", "One level up"), ("inside", "inside", "One level down, as a subsection"),
                           ("above", "above", "Move up"), ("below", "below", "Move down"), ("trash", "trash", "Delete from the contents")):
            b = tool_button(ic, tip, th, size=34, isize=18)
            b.clicked.connect(lambda _=False, k=k: self.change(k))
            row.addWidget(b)
            self.btn[k] = b
        row.addStretch()
        self.lay.insertWidget(1, self.bar)
        self.b_save = QPushButton("Save contents in the PDF", objectName="primary")
        self.b_save.clicked.connect(self.saveDoc)
        self.lay.addWidget(self.b_save)
        self.bar.hide()
        self.b_save.hide()
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.itemChanged.connect(self._renamed)

    # ---- changing the contents
    def set_edit(self, on):
        self.edit = on
        if self.b_edit.isChecked() != on:
            self.b_edit.setChecked(on)
        self.bar.setVisible(on)
        self.b_save.setVisible(on)
        self._sig = None
        self.fill()

    def _index_of(self, it):
        return next((k for k, r in enumerate(self.items) if r[2] is it), None) if it else None

    def _branch(self, rows, k):
        """The item with everything below it."""
        e = k + 1
        while e < len(rows) and rows[e][0] > rows[k][0]:
            e += 1
        return e

    def add_entry(self, title, page, y, level=0):
        """Puts a new entry where it belongs in reading order."""
        d = self.doc
        rows = d.contents()
        k = len(rows)
        while k and (rows[k - 1][2], rows[k - 1][3]) > (page, y):
            k -= 1
        rows.insert(k, (level, title, page, y))
        d.set_contents(rows)
        self._focus = k
        self._sig = None
        self.fill()

    def change(self, k):
        d = self.doc
        if not d or not d.ready:
            return
        if k == "add":
            return self.addHere.emit()
        i = self._index_of(self.tree.currentItem())
        if i is None:
            return
        rows = d.contents()
        e = self._branch(rows, i)
        part = rows[i:e]
        if k == "trash":
            up = [(max(rows[i][0], r[0] - 1), *r[1:]) for r in part[1:]]
            rows[i:e] = up
            i = min(i, len(rows) - 1)
        elif k in ("less", "inside"):
            s = -1 if k == "less" else 1
            if s < 0 and rows[i][0] == 0 or s > 0 and (i == 0 or rows[i][0] > rows[i - 1][0]):
                return
            rows[i:e] = [(r[0] + s, *r[1:]) for r in part]
        elif k == "above":
            j = i - 1
            while j >= 0 and rows[j][0] > rows[i][0]:
                j -= 1
            if j < 0 or rows[j][0] < rows[i][0]:
                return
            rows[j:e] = part + rows[j:i]
            i = j
        elif k == "below":
            if e >= len(rows) or rows[e][0] < rows[i][0]:
                return
            f = self._branch(rows, e)
            rows[i:f] = rows[e:f] + part
            i += f - e
        d.set_contents(rows)
        self._focus = i
        self._sig = None
        self.fill()

    def _renamed(self, it, col):
        i = self._index_of(it)
        if col or i is None or self._filling:
            return
        rows = self.doc.contents()
        t = " ".join(it.text(0).split())
        if t and t != rows[i][1]:
            rows[i] = (rows[i][0], t, *rows[i][2:])
            self._focus = i
            self._sig = None
            QTimer.singleShot(0, lambda: (self.doc.set_contents(rows), self.fill()))

    def rename(self):
        it = self.tree.currentItem()
        if it:
            if not self.edit:
                i = self._index_of(it)
                self.set_edit(True)
                it = self.items[i][2]
                self.tree.setCurrentItem(it)
            self.tree.editItem(it, 0)

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        m = QMenu(self)
        if it:
            self.tree.setCurrentItem(it)
            m.addAction("Rename", self.rename)
            for k, n in (("less", "One Level Up"), ("inside", "One Level Down"), ("above", "Move Up"), ("below", "Move Down"), ("trash", "Delete")):
                m.addAction(n, lambda k=k: self.change(k))
            m.addSeparator()
        m.addAction("Add the Place You Are Reading", self.addHere)
        m.addAction("Edit the Contents", lambda: self.set_edit(True))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def set_document(self, doc):
        if doc is not self.doc and self.edit:
            self.set_edit(False)
        self.doc = doc
        self._sig = None
        self._focus = None
        self.fill()

    def _share(self, it, title, page, f):
        """How much of a section was read and heard stands below its title."""
        say = lambda x: "" if x is None or x <= .004 else "\u2713" if x > .97 else "%d %%" % max(1, int(x * 100))
        read, heard = map(say, f or (None, None))
        it.setText(1, str(page + 1))
        it.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        it.setData(1, ROLE + 5, [(k, n) for k, n in (("book", read), ("phones", heard)) if n])
        it.setToolTip(0, "\n".join([title] + [(w if n == "\u2713" else "%s %s" % (n, w.lower())) for w, n in (("Read", read), ("Heard", heard)) if n]))

    def fill(self):
        d = self.doc
        rows = []
        if d and d.ready and d.outline is not None:
            rows = d.contents()
        elif d and d.ready and d.toc is not None:
            rows = d.contents()
        share = self.heard(d, rows) if rows and self.heard and not self.edit else []
        sig = (d.id if d else 0, tuple(rows), tuple(share))
        busy = bool(d and d.ready and not rows and not d.index.done)
        self.note.setText("" if rows else "Looking for headings\u2026" if busy else "No sections were found in this PDF. Click the pen above to make your own contents." if d and d.ready else "")
        if rows and self.edit:
            self.note.setText({"found": "This PDF has no contents of its own. These headings were found in the text. ", "file": "", "own": ""}[d.contents_source()]
                              + "Double-click a title to rename it. Select text on the page and choose Add to contents.")
        self.note.setVisible(not rows or self.edit)
        if sig == self._sig:
            return
        if self._sig and sig[:2] == self._sig[:2] and len(self.items) == len(rows):        # only the numbers are others
            self._sig = sig
            for k, q in enumerate(self.items):
                self._share(q[2], rows[k][1], rows[k][2], share[k] if k < len(share) else None)
            return
        self._sig = sig
        self._filling = True
        keep = self._focus if self._focus is not None else None
        self._focus = None
        self.tree.clear()
        self.items = []
        stack = []
        for level, title, page, y in rows:
            it = QTreeWidgetItem([title, str(page + 1)])
            self._share(it, title, page, share[len(self.items)] if len(self.items) < len(share) else None)
            it.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            it.setData(0, ROLE, (page, y))
            it.setForeground(1, QColor(self.t["soft"]))
            if self.edit:
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsEditable)
            while stack and stack[-1][0] >= level:
                stack.pop()
            (stack[-1][1].addChild if stack else self.tree.addTopLevelItem)(it)
            stack.append((level, it))
            self.items.append((page, y, it))
        self.tree.expandAll() if self.edit else self.tree.expandToDepth(1 if len(rows) < 250 else 0)
        self._filling = False
        if keep is not None and 0 <= keep < len(self.items):
            self.tree.setCurrentItem(self.items[keep][2])
            self.tree.scrollToItem(self.items[keep][2])

    def _click(self, it, _=0):
        self.go.emit(*it.data(0, ROLE))

    def follow(self, page, y):
        """Mark the section that is being read."""
        if self.edit:
            return                          # the marked row is the one being changed
        cur = self._at(page, y)
        if cur is not None and cur is not self.tree.currentItem():
            self.tree.blockSignals(True)
            self.tree.setCurrentItem(cur)
            self.tree.blockSignals(False)

    def _at(self, page, y):
        """The section at a position; on a page with two columns the left one counts."""
        cur, last = None, -1.0
        for p, yy, it in self.items:
            if (p, yy) > (page, y + 140) or (p == page and yy < last - 5):
                break
            if p == page:
                last = yy
            cur = it
        return cur

    def section(self, page, y):
        path, last = [], self._at(page, y)
        while last is not None:
            path.insert(0, last.text(0))
            last = last.parent()
        return " \u203a ".join(path)


# ---------------------------------------------------------------- pictures in lists
class PicStore:
    """Small pictures made in the background; keeps the most recent ones."""

    def __init__(self, eng, update):
        self.eng, self.update = eng, update
        self.d, self.jobs = {}, {}

    def get(self, key, fn, prio=E.P_THUMB):
        im = self.d.get(key)
        if im is None and key not in self.jobs:
            def done(j):
                self.jobs.pop(key, None)
                if j.result is not None:
                    if len(self.d) > 260:
                        for k in list(self.d)[:80]:
                            del self.d[k]
                    self.d[key] = j.result
                    self.update()
            self.jobs[key] = self.eng.submit(fn, prio, done)
            if len(self.jobs) > 24:                    # scrolled past: forget the oldest requests
                k = next(iter(self.jobs))
                self.jobs.pop(k).cancel()
        return im

    def clear(self):
        for j in self.jobs.values():
            j.cancel()
        self.jobs.clear()
        self.d.clear()


class ThumbDelegate(QStyledItemDelegate):
    def __init__(self, panel):
        super().__init__(panel)
        self.p = panel

    def sizeHint(self, o, ix):
        d = self.p.doc
        w = self.p.thumb_w()
        s = d.sizes[ix.row()] if d and ix.row() < d.n else (612, 792)
        return QSize(w + 16, int(min(w * s[1] / s[0], w * 1.8)) + 36)

    def paint(self, p, o, ix):
        d, t = self.p.doc, self.p.t
        i = ix.row()
        if d is None or i >= d.n:
            return
        w = self.p.thumb_w()
        s = d.sizes[i]
        h = min(w * s[1] / s[0], w * 1.8)
        r = QRectF(o.rect.x() + (o.rect.width() - w) / 2, o.rect.y() + 8, w, h)
        dpr = self.p.devicePixelRatioF()
        night = self.p.set["theme"] == "night"
        sel, cur = o.state & QStyle.StateFlag.State_Selected, i == self.p.page
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(t["accent"] if sel or cur else t["line"]), 3 if cur else 2 if sel else 1))
        p.setBrush(PAGE["night" if night else "light"])
        p.drawRect(r.adjusted(-1, -1, 1, 1))
        sc = w * dpr / s[0]
        im = self.p.pics.get((d.id, d.version, i, round(sc, 3), night), lambda e, j: e.render(d.id, i, sc, job=j, night=night))
        if im is not None:
            p.drawImage(r, im)
        from . import paint
        p.save()
        p.setClipRect(r)
        for a in d.on_page(i):
            paint.draw(p, a, r.x(), r.y(), w / s[0], night)
        p.restore()
        p.setPen(QColor(t["accent"] if cur else t["soft"]))
        f = QFont(o.font)
        f.setBold(bool(cur))
        p.setFont(f)
        p.drawText(QRectF(o.rect.x(), r.bottom() + 3, o.rect.width(), 20), Qt.AlignmentFlag.AlignCenter, str(i + 1))


class Thumbs(Panel):
    go = Signal(int, float)
    reorder = Signal(list)
    insertPdf = Signal(int)
    extract = Signal(list)

    def __init__(self, settings, eng):
        super().__init__("Pages", settings)
        self.page = 0
        self.list = _ThumbList(self)
        self.list.setAccessibleName("Page thumbnails")
        self.pics = PicStore(eng, self.list.viewport().update)
        self.list.setItemDelegate(ThumbDelegate(self))
        self.list.itemClicked.connect(lambda it: self.go.emit(self.list.row(it), 0.0))
        self.list.itemActivated.connect(lambda it: self.go.emit(self.list.row(it), 0.0))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        for ic, tip, fn in (("rot", "Rotate the selected pages", lambda: self._rotate(90)), ("trash", "Delete the selected pages", self._delete)):
            b = tool_button(ic, tip, settings["theme"], size=30, isize=17)
            b.clicked.connect(fn)
            self.add_head(b)
        self.lay.addWidget(self.list, 1)

    def thumb_w(self):
        return max(70, min(190, self.list.viewport().width() - 40))

    def set_document(self, doc):
        self.doc = doc
        self.fill()

    def fill(self):
        self.pics.clear()
        self.list.clear()
        if self.doc and self.doc.ready:
            for i in range(self.doc.n):
                it = QListWidgetItem()
                it.setData(Qt.ItemDataRole.AccessibleTextRole, "Page %d" % (i + 1))
                self.list.addItem(it)

    def follow(self, page):
        if page != self.page:
            self.page = page
            if page < self.list.count():
                self.list.scrollToItem(self.list.item(page), QAbstractItemView.ScrollHint.EnsureVisible)
            self.list.viewport().update()

    def rows(self):
        r = sorted(self.list.row(i) for i in self.list.selectedItems())
        return r or ([self.page] if self.doc else [])

    def _order(self):
        return [(i, 0) for i in range(self.doc.n)]

    def _rotate(self, a):
        if self.doc and self.doc.ready:
            r = set(self.rows())
            self.reorder.emit([(i, a if i in r else 0) for i in range(self.doc.n)])

    def _delete(self):
        if self.doc and self.doc.ready:
            r = set(self.rows())
            if len(r) < self.doc.n:
                self.reorder.emit([(i, 0) for i in range(self.doc.n) if i not in r])

    def move_to(self, target):
        r = self.rows()
        rest = [i for i in range(self.doc.n) if i not in r]
        k = sum(1 for i in rest if i < target)
        new = rest[:k] + r + rest[k:]
        if new != list(range(self.doc.n)):
            self.reorder.emit([(i, 0) for i in new])

    def _menu(self, pos):
        if not self.doc or not self.doc.ready:
            return
        it = self.list.itemAt(pos)
        if it and not it.isSelected():
            self.list.setCurrentItem(it)
        r = self.rows()
        m = QMenu(self)
        m.addAction("Rotate right", lambda: self._rotate(90))
        m.addAction("Rotate left", lambda: self._rotate(270))
        m.addSeparator()
        m.addAction("Move earlier", lambda: self.move_to(max(0, r[0] - 1))).setEnabled(r[0] > 0)
        m.addAction("Move later", lambda: self.move_to(r[-1] + 2)).setEnabled(r[-1] < self.doc.n - 1)
        m.addAction("Insert pages from another PDF\u2026", lambda: self.insertPdf.emit(r[-1] + 1))
        m.addAction("Save selected pages as a new PDF\u2026", lambda: self.extract.emit(r))
        m.addSeparator()
        m.addAction("Delete", self._delete).setEnabled(len(r) < self.doc.n)
        m.exec(self.list.viewport().mapToGlobal(pos))


class _ThumbList(QListWidget):
    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalScrollBar().setSingleStep(40)
        self.setSpacing(0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.scheduleDelayedItemsLayout()

    def startDrag(self, actions):
        it = self.currentItem()
        if not it:
            return
        d = QDrag(self)
        m = QMimeData()
        m.setData("application/x-paperglide-pages", b"1")
        d.setMimeData(m)
        r = self.visualItemRect(it)
        pm = self.viewport().grab(r)
        d.setPixmap(pm.scaledToWidth(int(70 * pm.devicePixelRatio()), Qt.TransformationMode.SmoothTransformation))
        d.exec(Qt.DropAction.MoveAction)

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat("application/x-paperglide-pages"):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        super().dragMoveEvent(e)
        if e.mimeData().hasFormat("application/x-paperglide-pages"):
            e.acceptProposedAction()

    def dropEvent(self, e):
        y = e.position().toPoint()
        it = self.itemAt(y)
        k = self.count()
        if it:
            r = self.visualItemRect(it)
            k = self.row(it) + (1 if y.y() > r.center().y() else 0)
        e.setDropAction(Qt.DropAction.IgnoreAction)
        e.accept()
        QTimer.singleShot(0, lambda: self.panel.move_to(k))


# ---------------------------------------------------------------- cards of text (notes)
KIND = {"highlight": "Highlight", "underline": "Underline", "squiggly": "Wavy underline", "strike": "Strikethrough", "ink": "Drawing", "rect": "Box",
        "ellipse": "Ellipse", "line": "Line", "arrow": "Arrow", "note": "Note", "text": "Text", "image": "Signature or picture", "eq": "Equation"}


class NoteDelegate(QStyledItemDelegate):
    def __init__(self, panel):
        super().__init__(panel)
        self.p = panel

    def _parts(self, ix):
        return ix.data(ROLE)

    def sizeHint(self, o, ix):
        a = self._parts(ix)
        w = self.p.list.viewport().width() - 34
        fm = QFontMetrics(self.p.font())
        h = 0
        for key in ("quote", "note"):
            t = self._txt(a, key)
            if t:
                h += min(fm.boundingRect(QRect(0, 0, w, 9999), int(Qt.TextFlag.TextWordWrap), t).height(), fm.lineSpacing() * 6) + 4
        return QSize(w, h + 44)

    @staticmethod
    def _txt(a, k):
        if k == "quote":
            return (a.get("quote") or (a.get("text") if a["kind"] == "text" else a.get("tex") if a["kind"] == "eq" else "") or "").strip()
        return (a.get("note") or "").strip()

    def paint(self, p, o, ix):
        a, t = self._parts(ix), self.p.t
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(o.rect).adjusted(2, 3, -4, -5)
        sel = o.state & QStyle.StateFlag.State_Selected
        p.setPen(QPen(QColor(t["accent"] if sel else t["line"]), 1.5 if sel else 1))
        p.setBrush(QColor(t["card"]))
        p.drawRoundedRect(r, 9, 9)
        p.setPen(QPen(QColor("#8a969f"), .8))
        p.setBrush(QColor(a["color"]))
        p.drawEllipse(QRectF(r.x() + 12, r.y() + 12, 10, 10))
        f = QFont(self.p.font())
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(t["ink"]))
        p.drawText(QRectF(r.x() + 29, r.y() + 7, r.width() - 36, 20), Qt.AlignmentFlag.AlignVCenter, "%s, page %d" % (KIND[a["kind"]], a["page"] + 1))
        f.setBold(False)
        p.setFont(f)
        fm = QFontMetrics(f)
        y = r.y() + 30
        for key in ("quote", "note"):
            x = self._txt(a, key)
            if not x:
                continue
            w = int(r.width() - 24)
            h = min(fm.boundingRect(QRect(0, 0, w, 9999), int(Qt.TextFlag.TextWordWrap), x).height(), fm.lineSpacing() * 6)
            f.setItalic(key == "note" and bool(self._txt(a, "quote")))
            p.setFont(f)
            p.setPen(QColor(t["ink"] if key == "quote" else t["accent"]))
            p.drawText(QRectF(r.x() + 12, y, w, h), int(Qt.TextFlag.TextWordWrap), x)
            y += h + 4


class Notes(Panel):
    go = Signal(str)
    export = Signal(str)
    removed = Signal(list)

    def __init__(self, settings):
        super().__init__("Notes", settings)
        self.count = QLabel(objectName="soft")
        self.add_head(self.count)
        self.list = QListWidget()
        self.list.setAccessibleName("Notes and highlights")
        self.list.setItemDelegate(NoteDelegate(self))
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda it: self.go.emit(it.data(ROLE)["id"]))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.hint = QLabel("Highlights, notes and drawings of this PDF are listed here.", objectName="soft", wordWrap=True)
        self.lay.addWidget(self.hint)
        self.lay.addWidget(self.list, 1)
        b = self.b_word = QPushButton("Export notes to Word", objectName="primary")
        b.clicked.connect(lambda: self.export.emit("docx"))
        self.lay.addWidget(b)
        b = self.b_md = QPushButton("Export as Markdown")
        b.clicked.connect(lambda: self.export.emit("md"))
        self.lay.addWidget(b)

    def set_document(self, doc):
        self.doc = doc
        self.fill()

    def fill(self):
        from . import paint
        an = sorted(self.doc.annots, key=lambda a: (a["page"], round(paint.bounds(a)[1]))) if self.doc and self.doc.ready else []
        y = self.list.verticalScrollBar().value()
        self.list.clear()
        for a in an:
            it = QListWidgetItem()
            it.setData(ROLE, {k: v for k, v in a.items() if k != "png"})
            it.setData(Qt.ItemDataRole.AccessibleTextRole, "%s, page %d. %s %s" % (KIND[a["kind"]], a["page"] + 1, a.get("quote", ""), a.get("note", "")))
            self.list.addItem(it)
        self.list.verticalScrollBar().setValue(y)
        self.count.setText("%d in this file" % len(an) if an else "")
        self.hint.setVisible(not an)
        self.b_word.setEnabled(bool(an))
        self.b_md.setEnabled(bool(an))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.list.scheduleDelayedItemsLayout()

    def _menu(self, pos):
        ids = [i.data(ROLE)["id"] for i in self.list.selectedItems()]
        if ids:
            m = QMenu(self)
            m.addAction("Delete", lambda: self.removed.emit(ids))
            m.exec(self.list.viewport().mapToGlobal(pos))


# ---------------------------------------------------------------- figures and equations
class FigDelegate(QStyledItemDelegate):
    def __init__(self, panel):
        super().__init__(panel)
        self.p = panel

    def _size(self, r, w):
        k = min(w / (r[2] - r[0]), 190 / (r[3] - r[1]), 1.6)
        return (r[2] - r[0]) * k, (r[3] - r[1]) * k, k

    def sizeHint(self, o, ix):
        w = self.p.list.viewport().width() - 30
        _, h, _ = self._size(ix.data(ROLE)["rect"], w - 16)
        return QSize(w, int(h) + 56)

    def paint(self, p, o, ix):
        f, t, d = ix.data(ROLE), self.p.t, self.p.doc
        if d is None:
            return
        night = self.p.set["theme"] == "night"
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(o.rect).adjusted(3, 4, -5, -28)
        p.setPen(QPen(QColor(t["accent"] if o.state & QStyle.StateFlag.State_Selected else t["line"]), 1.5))
        p.setBrush(PAGE["night" if night else "light"])
        p.drawRoundedRect(r, 9, 9)
        w, h, k = self._size(f["rect"], r.width() - 16)
        dpr = self.p.devicePixelRatioF()
        rect, pg = f["rect"], f["page"]
        im = self.p.pics.get((d.id, d.version, pg, rect, round(k * dpr, 3), night), lambda e, j: e.render(d.id, pg, k * dpr, rect, job=j, night=night, annots=False))
        if im is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h), im)
        ft = QFont(self.p.font())
        ft.setBold(True)
        p.setFont(ft)
        p.setPen(QColor(t["ink"]))
        q = QRectF(r.x() + 2, r.bottom() + 3, r.width() - 4, 20)
        p.drawText(q, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f["name"])
        ft.setBold(False)
        p.setFont(ft)
        p.setPen(QColor(t["soft"]))
        p.drawText(q, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "Page %d" % (pg + 1))


class Figures(Panel):
    go = Signal(int, tuple)
    copyFig = Signal(dict)
    saveFigs = Signal(list)

    def __init__(self, settings, eng):
        super().__init__("Figures and equations", settings)
        self.list = QListWidget()
        self.list.setAccessibleName("Figures, tables and equations")
        self.pics = PicStore(eng, self.list.viewport().update)
        self.list.setItemDelegate(FigDelegate(self))
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda it: self.go.emit(it.data(ROLE)["page"], tuple(it.data(ROLE)["rect"])))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.hint = QLabel(objectName="soft", wordWrap=True)
        self.lay.addWidget(self.hint)
        self.lay.addWidget(self.list, 1)
        self.b = QPushButton("Save all as images", objectName="primary")
        self.b.clicked.connect(lambda: self.saveFigs.emit([self.list.item(i).data(ROLE) for i in range(self.list.count())]))
        self.lay.addWidget(self.b)
        self._sig = None

    def set_document(self, doc):
        self.doc = doc
        self._sig = None
        self.fill()

    def fill(self):
        d = self.doc
        rows = []
        if d and d.ready:
            for kind, num, page, rect, cap, px in d.index.figures:
                rows.append(dict(name="%s %s" % (kind, num), page=page, rect=tuple(rect), caption=cap, px=px))
            for num, page, rect in d.index.equations:
                rows.append(dict(name="Equation %s" % num, page=page, rect=tuple(rect), caption="", px=0))
        sig = (d.id if d else 0, d.version if d else 0, len(rows))
        self.hint.setText("" if rows else "Looking for figures\u2026" if d and d.ready and not d.index.done else "No figures or numbered equations were found." if d else "")
        self.hint.setVisible(not rows)
        self.b.setEnabled(bool(rows))
        if sig == self._sig:
            return
        self._sig = sig
        y = self.list.verticalScrollBar().value()
        self.list.clear()
        for r in rows:
            it = QListWidgetItem()
            it.setData(ROLE, r)
            it.setToolTip(r["caption"])
            it.setData(Qt.ItemDataRole.AccessibleTextRole, "%s, page %d" % (r["name"], r["page"] + 1))
            self.list.addItem(it)
        self.list.verticalScrollBar().setValue(y)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.list.scheduleDelayedItemsLayout()

    def _menu(self, pos):
        sel = [i.data(ROLE) for i in self.list.selectedItems()]
        if sel:
            m = QMenu(self)
            m.addAction("Copy as image", lambda: self.copyFig.emit(sel[0]))
            m.addAction("Save as image\u2026" if len(sel) == 1 else "Save %d images\u2026" % len(sel), lambda: self.saveFigs.emit(sel))
            m.exec(self.list.viewport().mapToGlobal(pos))


# ---------------------------------------------------------------- search
class ResultDelegate(QStyledItemDelegate):
    def __init__(self, panel):
        super().__init__(panel)
        self.p = panel

    def _doc(self, html, w):
        from PySide6.QtGui import QTextDocument
        d = QTextDocument()
        d.setDefaultFont(self.p.font())
        d.setDocumentMargin(0)
        d.setHtml(html)
        d.setTextWidth(w)
        return d

    def sizeHint(self, o, ix):
        v = ix.data(ROLE)
        if not v:
            return QSize(100, 32)
        n = QFontMetrics(self.p.font()).horizontalAdvance(re.sub("<[^>]+>", "", v["html"]))
        w = max(80, self.p.tree.viewport().width() - 40)
        return QSize(w, (1 + int(n / (w * .93))) * QFontMetrics(self.p.font()).lineSpacing() + 32)

    def paint(self, p, o, ix):
        v, t = ix.data(ROLE), self.p.t
        if not v:
            return super().paint(p, o, ix)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(o.rect).adjusted(2, 1, -4, -1)
        if o.state & (QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_MouseOver):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t["on"] if o.state & QStyle.StateFlag.State_Selected else t["hover"]))
            p.drawRoundedRect(r, 8, 8)
        d = self._doc("<span style='color:%s'>%s</span>" % (t["ink"], v["html"]), r.width() - 18)
        p.translate(r.x() + 9, r.y() + 6)
        p.setClipRect(QRectF(0, 0, r.width(), r.height() - 26))
        d.drawContents(p)
        p.setClipping(False)
        f = QFont(self.p.font())
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(QColor(t["soft"]))
        p.drawText(QRectF(0, r.height() - 26, r.width() - 18, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Page %d" % (v["page"] + 1))
        p.restore()


class Search(Panel):
    run = Signal(str, bool, bool, bool)
    go = Signal(int, int, int, int)           # document id, page, start, end

    def __init__(self, settings):
        super().__init__("Find", settings)
        self.box = QLineEdit(placeholderText="Words to find", clearButtonEnabled=True)
        self.box.setAccessibleName("Words to find")
        self.lay.addWidget(self.box)
        self.scope = "one"
        self.seg = segmented([("one", "This PDF"), ("all", "All open PDFs")], "one", self._scope)
        self.lay.addWidget(self.seg)
        from PySide6.QtWidgets import QCheckBox
        row = QHBoxLayout()
        self.case, self.whole = QCheckBox("Match case"), QCheckBox("Whole words")
        row.addWidget(self.case)
        row.addWidget(self.whole)
        row.addStretch()
        self.lay.addLayout(row)
        self.info = QLabel(objectName="soft", wordWrap=True)
        self.lay.addWidget(self.info)
        self.tree = QTreeWidget(headerHidden=True, indentation=0)
        self.tree.setAccessibleName("Results")
        self.tree.setItemDelegate(ResultDelegate(self))
        self.tree.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree.itemClicked.connect(self._click)
        self.tree.itemActivated.connect(self._click)
        self.lay.addWidget(self.tree, 1)
        self._wait = QTimer(self, singleShot=True, interval=280)
        self._wait.timeout.connect(self.start)
        self.box.textChanged.connect(lambda: self._wait.start())
        self.box.returnPressed.connect(lambda: self.step(1))
        self.case.toggled.connect(self.start)
        self.whole.toggled.connect(self.start)
        self.flat, self.pos, self.groups = [], -1, {}

    def _scope(self, k):
        self.scope = k
        self.start()

    def set_scope(self, k):
        self.seg.buttons[k].setChecked(True)
        self.scope = k

    def start(self):
        self._wait.stop()
        self.tree.clear()
        self.flat, self.pos, self.groups = [], -1, {}
        self.run.emit(self.box.text().strip(), self.scope == "all", self.case.isChecked(), self.whole.isChecked())

    def add(self, doc, page, hits):
        """hits: [(start, end, html)]"""
        g = self.groups.get(doc.id)
        if g is None:
            g = self.groups[doc.id] = QTreeWidgetItem([""])
            f = g.font(0)
            f.setBold(True)
            g.setFont(0, f)
            self.tree.addTopLevelItem(g)
            g.setExpanded(True)
            g.n = 0
        for a, b, html in hits:
            it = QTreeWidgetItem()
            v = dict(doc=doc.id, page=page, a=a, b=b, html=html)
            it.setData(0, ROLE, v)
            g.addChild(it)
            self.flat.append(it)
        g.n += len(hits)
        g.setText(0, "%s   %d" % (doc.name, g.n))

    def _click(self, it, _=0):
        v = it.data(0, ROLE)
        if v:
            self.pos = self.flat.index(it)
            self.go.emit(v["doc"], v["page"], v["a"], v["b"])

    def step(self, d):
        if self._wait.isActive() or (self.box.text().strip() and not self.flat):
            if self._wait.isActive():
                self.start()
            return
        if self.flat:
            self.pos = (self.pos + d) % len(self.flat)
            it = self.flat[self.pos]
            self.tree.setCurrentItem(it)
            self.tree.scrollToItem(it)
            self._click(it)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.tree.scheduleDelayedItemsLayout()


# ---------------------------------------------------------------- open PDFs at the side
GROUP_COLORS = ("#1d5fb4", "#c2410c", "#b7791f", "#0b7a55", "#8b4bb8", "#c0327a")


class PageDelegate(QStyledItemDelegate):
    """A section with its page number; what was read and heard stands on a line of its own below the title."""

    def __init__(self, panel):
        super().__init__(panel)
        self.p = panel

    def _list(self, ix):
        return [(k, n, "", False) for k, n in ix.siblingAtColumn(1).data(ROLE + 5) or ()]

    def sizeHint(self, o, ix):
        s = super().sizeHint(o, ix)
        return QSize(s.width(), s.height() + (18 if self._list(ix) else 0))

    def initStyleOption(self, o, ix):
        super().initStyleOption(o, ix)
        if self._list(ix):
            o.displayAlignment = (Qt.AlignmentFlag.AlignRight if ix.column() else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignTop

    def paint(self, p, o, ix):
        from .audiowindow import paint_numbers
        super().paint(p, o, ix)
        l = self._list(ix)
        if l and ix.column() == 0:
            p.save()
            f = QFont(o.font)
            f.setPixelSize(12)
            p.setFont(f)
            paint_numbers(p, o.rect.left() + 9, o.rect.bottom() - 12, l, THEMES[self.p.set["theme"]])
            p.restore()


class DocDelegate(QStyledItemDelegate):
    def __init__(self, panel):
        super().__init__(panel)
        self.p = panel

    def compact(self):
        return len(self.p.docs) > 14

    def _lines(self, title, w, f, most):
        fm = QFontMetrics(f)
        words, out, cur = title.split(), [], ""
        for i, x in enumerate(words):
            t = (cur + " " + x).strip()
            if fm.horizontalAdvance(t) <= w or not cur:
                cur = t
            else:
                out.append(cur)
                cur = x
                if len(out) == most - 1:
                    cur = " ".join(words[i:])
                    break
        out.append(cur)
        return [fm.elidedText(x, Qt.TextElideMode.ElideRight, int(w)) for x in out]

    def sizeHint(self, o, ix):
        v = ix.data(ROLE)
        if v is None:
            return QSize(100, 38)
        if self.compact():
            return QSize(100, 48 if v.name != v.title else 34)
        f = QFont(self.p.font())
        f.setBold(True)
        n = len(self._lines(v.title, self.p.tree.viewport().width() - 40, f, 2))
        return QSize(100, n * QFontMetrics(f).lineSpacing() + (58 if v.ready else 36))

    def paint(self, p, o, ix):
        v, t = ix.data(ROLE), self.p.t
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(o.rect).adjusted(2, 2, -4, -2)
        hov = o.state & QStyle.StateFlag.State_MouseOver
        if v is None:                                           # a group
            name, n, color, opened = ix.data(ROLE + 1)
            p.drawPixmap(QPointF(r.x() + 2, r.center().y() - 8), icons.pixmap("down" if opened else "right", t["icon"], 16))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(r.x() + 28, r.center().y()), 5, 5)
            f = QFont(self.p.font())
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(t["ink"]))
            p.drawText(r.adjusted(42, 0, -34, 0), Qt.AlignmentFlag.AlignVCenter, QFontMetrics(f).elidedText(name, Qt.TextElideMode.ElideRight, int(r.width() - 80)))
            f.setBold(False)
            p.setFont(f)
            p.setPen(QColor(t["soft"]))
            p.drawText(r.adjusted(0, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, str(n))
            p.restore()
            return
        cur = v is self.p.current
        if cur or hov:
            p.setPen(QPen(QColor(t["line"]), 1) if cur else Qt.PenStyle.NoPen)
            p.setBrush(QColor(t["card"] if cur else t["hover"]))
            p.drawRoundedRect(r, 11, 11)
        f = QFont(self.p.font())
        f.setBold(bool(cur))
        p.setFont(f)
        p.setPen(QColor(t["ink"]))
        page = self.p.page_of(v)
        small = QFont(f)
        small.setBold(False)
        small.setPixelSize(12)
        fs = QFontMetrics(small)
        x0, W = r.x() + 12, r.width() - 24
        close = 24 if hov or cur else 0
        soft, ink = QColor(t["soft"]), QColor(t["ink"])

        def name(y, right=0.0):
            """The file name without its ending, and a dot when the PDF is not saved."""
            w = W - right - (13 if v.dirty else 0)
            text = fs.elidedText(v.name, Qt.TextElideMode.ElideRight, int(w))
            p.setFont(small)
            p.setPen(soft)
            p.drawText(QRectF(x0, y, w, 17), Qt.AlignmentFlag.AlignVCenter, text)
            if v.dirty:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#c2410c" if t["bg"] != THEMES["night"]["bg"] else "#f0a35e"))
                p.drawEllipse(QPointF(x0 + fs.horizontalAdvance(text) + 9, y + 9), 3.5, 3.5)
        if self.compact():
            two = v.title != v.name
            name(r.y() + (3 if two else r.height() / 2 - 8.5), close + (0 if two else 40))
            p.setFont(small)
            num = "%d/%d" % (page + 1, v.n) if v.ready else ""
            w = self.p.numbers(p, v, 0, r.bottom() - 13 if two else r.center().y(), t, x0 + W - close * (not two), 6)
            if two:
                p.setFont(f)
                p.setPen(ink)
                p.drawText(QRectF(x0, r.y() + 21, W - w - 4, 18), Qt.AlignmentFlag.AlignVCenter, QFontMetrics(f).elidedText(v.title, Qt.TextElideMode.ElideRight, int(W - w - 6)))
            if not close and not w:
                p.setFont(small)
                p.setPen(soft)
                p.drawText(QRectF(x0, r.y() + (3 if two else r.height() / 2 - 8.5), W, 17), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, num)
        else:
            y = r.y() + 8
            name(y, close)
            y += 20
            p.setFont(f)
            p.setPen(ink)
            lh = QFontMetrics(f).lineSpacing()
            for x in self._lines(v.title, W, f, 2):
                p.drawText(QRectF(x0, y, W + 4, lh), Qt.AlignmentFlag.AlignVCenter, x)
                y += lh
            if v.ready:
                self.p.last_line(p, v, x0, y + 13, W, t, small, page)
        if close:
            p.drawPixmap(QPointF(r.right() - 25, r.y() + (8 if not self.compact() or v.title != v.name else r.height() / 2 - 8)), icons.pixmap("x", t["soft"], 16))
        p.restore()


class SideTabs(Panel):
    """Open PDFs as a list with full titles, optionally in named groups."""
    picked = Signal(object)
    closeDoc = Signal(object)
    menuFor = Signal(object, object)
    groupMenu = Signal(str, object)
    openPdf = Signal()
    papers = None                        # papers.Papers

    def last_line(self, p, d, x, y, W, t, f, page):
        """Page, how much was read and heard, and how much audio is prepared. When it is narrow, the words get shorter, so that nothing is lost."""
        from .audiowindow import numbers, paint_numbers, width_of
        P = self.papers
        pid = P.pid(d) if P else None
        l, star = numbers(P, pid) if pid else [], bool(pid and pid in P.worker.first)
        fm = QFontMetrics(f)
        a, b = page + 1, d.n
        for text, gap in (("Page %d of %d" % (a, b), 12), ("p. %d/%d" % (a, b), 10), ("p. %d/%d" % (a, b), 6), ("%d/%d" % (a, b), 6), ("%d/%d" % (a, b), 3)):
            w = fm.horizontalAdvance(text)
            if w + gap + width_of(fm, l, star, gap) - gap <= W:
                break
        p.setFont(f)
        p.setPen(QColor(t["soft"]))
        p.drawText(QRectF(x, y - 9, w + 4, 18), Qt.AlignmentFlag.AlignVCenter, text)
        paint_numbers(p, x + w + gap, y, l, t, star, None, gap)

    def numbers(self, p, d, x, y, t, right=None, gap=10):
        """How much was read, heard and is ready, as small signs."""
        from .audiowindow import numbers, paint_numbers
        P = self.papers
        pid = P.pid(d) if P else None
        return paint_numbers(p, x, y, numbers(P, pid), t, pid in P.worker.first, right, gap) if pid else 0

    def tip(self, d):
        from .audiowindow import numbers
        P = self.papers
        return "\n".join([d.title, d.path] + [q[2] for q in (numbers(P, P.pid(d)) if P else ())])

    def __init__(self, settings):
        super().__init__("Open PDFs", settings, "side")
        self.docs, self.current, self.page_of = [], None, lambda d: 0
        self.b_close.hide()
        b = tool_button("plus", "Open a PDF (Ctrl+O)", settings["theme"], size=32)
        b.clicked.connect(self.openPdf)
        self.add_head(b)
        self.find = QLineEdit(placeholderText="Type to find a PDF", clearButtonEnabled=True)
        self.find.setAccessibleName("Type to find a PDF")
        self.find.textChanged.connect(lambda: self.fill())
        self.find.returnPressed.connect(self._first)
        self.lay.addWidget(self.find)
        self.tree = QTreeWidget(headerHidden=True, indentation=0, mouseTracking=True)
        self.tree.setAccessibleName("Open PDFs")
        self.tree.setItemDelegate(DocDelegate(self))
        self.tree.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.viewport().installEventFilter(self)
        self.tree.itemActivated.connect(lambda it, _: self._pick(it))
        self.lay.addWidget(self.tree, 1)
        self.items = {}

    def color(self, g):
        o = self.set["group_order"]
        return GROUP_COLORS[o.index(g) % len(GROUP_COLORS)] if g in o else "#6b7883"

    def set_docs(self, docs, current):
        self.docs, self.current = docs, current
        self.fill()

    def fill(self):
        q = self.find.text().lower().split()
        self.find.setVisible(len(self.docs) > 6 or bool(q))
        self.title.setText("%d open PDFs" % len(self.docs) if len(self.docs) > 6 else "Open PDFs")
        show = [d for d in self.docs if all(w in (d.title + " " + d.path).lower() for w in q)]
        y = self.tree.verticalScrollBar().value()
        self.tree.clear()
        self.items = {}
        groups = [g for g in self.set["group_order"] if any(d.group == g for d in show)]
        for g in groups + [""]:
            ds = [d for d in show if d.group == g]
            if groups and ds:
                opened = g not in self.set["collapsed"] or bool(q)
                it = QTreeWidgetItem()
                it.setData(0, ROLE + 1, (g or "Not in a group", len(ds), self.color(g), opened))
                it.setData(0, ROLE + 2, g)
                self.tree.addTopLevelItem(it)
                if not opened:
                    continue
            for d in ds:
                it = QTreeWidgetItem()
                it.setData(0, ROLE, d)
                it.setToolTip(0, self.tip(d))
                it.setData(0, Qt.ItemDataRole.AccessibleTextRole, d.title)
                self.tree.addTopLevelItem(it)
                self.items[d.id] = it
        self.tree.verticalScrollBar().setValue(y)

    def refresh(self):
        for d in self.docs:
            if d.id in self.items:
                self.items[d.id].setToolTip(0, self.tip(d))
        self.tree.scheduleDelayedItemsLayout()
        self.tree.viewport().update()

    def show_current(self, d):
        self.current = d
        it = self.items.get(d.id) if d else None
        if it:
            self.tree.setCurrentItem(it)
            self.tree.scrollToItem(it)
        self.tree.viewport().update()

    def _first(self):
        for d in self.docs:
            if d.id in self.items:
                self.picked.emit(d)
                return self.find.clear()

    def _pick(self, it):
        d = it.data(0, ROLE)
        if d is not None:
            self.picked.emit(d)
        else:
            g = it.data(0, ROLE + 2)
            c = self.set["collapsed"]
            c.remove(g) if g in c else c.append(g)
            self.fill()

    def eventFilter(self, o, e):
        T = e.type()
        if T == e.Type.MouseButtonRelease and e.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            it = self.tree.itemAt(e.position().toPoint())
            if it:
                d = it.data(0, ROLE)
                r = self.tree.visualItemRect(it)
                p = e.position().toPoint()
                if d is not None and (e.button() == Qt.MouseButton.MiddleButton or (p.x() > r.right() - 36 and p.y() < r.y() + 34)):
                    self.closeDoc.emit(d)
                elif e.button() == Qt.MouseButton.LeftButton:
                    self._pick(it)
                return True
        return super().eventFilter(o, e)

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        if it:
            g = self.tree.viewport().mapToGlobal(pos)
            d = it.data(0, ROLE)
            if d is not None:
                self.menuFor.emit(d, g)
            elif it.data(0, ROLE + 2):
                self.groupMenu.emit(it.data(0, ROLE + 2), g)


# ---------------------------------------------------------------- picture of the selection
class Snapshot(Panel):
    copy = Signal()
    save = Signal()
    copyText = Signal()
    changed = Signal()

    def __init__(self, settings):
        super().__init__("Snapshot", settings)
        area = QScrollArea(widgetResizable=True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(2, 0, 6, 0)
        lay.setSpacing(8)
        area.setWidget(w)
        self.lay.addWidget(area, 1)
        lay.addWidget(QLabel("Image", objectName="head"))
        self.pic = _Pic()
        lay.addWidget(self.pic)
        self.size = QLabel(objectName="soft", wordWrap=True)
        lay.addWidget(self.size)
        for title, key, items in (("Sharpness", "dpi", [(300, "300 dpi"), (600, "600 dpi"), (1200, "1200 dpi")]),
                                  ("Background", "bg", [("white", "White"), ("clear", "Transparent")]),
                                  ("Save as", "fmt", [("png", "PNG"), ("tiff", "TIFF"), ("pdf", "PDF (vector)")])):
            lay.addWidget(QLabel(title, objectName="head"))
            lay.addWidget(segmented(items, settings[key], lambda v, key=key: self._set(key, v)))
        row = QHBoxLayout()
        self.b_copy = QPushButton("Copy image", objectName="primary")
        self.b_save = QPushButton("Save image\u2026")
        self.b_copy.clicked.connect(self.copy)
        self.b_save.clicked.connect(self.save)
        row.addWidget(self.b_copy)
        row.addWidget(self.b_save)
        lay.addLayout(row)
        lay.addSpacing(6)
        self.tl = QLabel("Text", objectName="head")
        lay.addWidget(self.tl)
        from PySide6.QtWidgets import QPlainTextEdit
        self.text = QPlainTextEdit(readOnly=False)
        self.text.setAccessibleName("Selected text")
        self.text.setMinimumHeight(130)
        lay.addWidget(self.text, 1)
        self.b_text = QPushButton("Copy text")
        self.b_text.clicked.connect(self.copyText)
        lay.addWidget(self.b_text)
        self.hint = QLabel("Equations lose their layout as text, so copy those as an image.", objectName="soft", wordWrap=True)
        lay.addWidget(self.hint)
        self.show_result(None, "")

    def _set(self, k, v):
        self.set[k] = v
        self.changed.emit()

    def show_result(self, img, text, note=""):
        self.pic.set(img, self.set["theme"])
        self.text.setPlainText(text)
        has = img is not None
        for b in (self.b_copy, self.b_save):
            b.setEnabled(has)
        for x in (self.tl, self.text, self.b_text, self.hint):
            x.setVisible(bool(text))
        self.size.setText(note if has else "Select text, or drag a rectangle, to make a picture of it.")

    def set_document(self, doc):
        self.doc = doc


class _Pic(QWidget):
    def __init__(self):
        super().__init__()
        self.im = self.small = None
        self.setMinimumHeight(110)

    def set(self, im, theme):
        self.im, self.theme, self.small = im, theme, None
        self._fit()
        self.update()

    def _fit(self):
        if self.im is not None and self.im.width():
            h = self.width() * self.im.height() / self.im.width()
            self.setFixedHeight(int(max(60, min(330, h + 16))))
        else:
            self.setFixedHeight(110)

    def resizeEvent(self, e):
        self._fit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        p.setPen(QColor("#d3dade"))
        p.setBrush(QColor("#ffffff"))
        p.drawRect(r)
        if self.im is not None and self.im.width():
            if self.im.hasAlphaChannel():
                for y in range(0, self.height(), 10):
                    for x in range((y // 10 % 2) * 10, self.width(), 20):
                        p.fillRect(QRectF(x, y, 10, 10).intersected(r.adjusted(1, 1, -1, -1)), QColor("#edf0f2"))
            k = min((r.width() - 14) / self.im.width(), (r.height() - 14) / self.im.height())
            w, h = self.im.width() * k, self.im.height() * k
            dpr = self.devicePixelRatioF()
            if self.small is None or abs(self.small.width() - w * dpr) > 1:
                self.small = self.im.scaled(max(1, round(w * dpr)), max(1, round(h * dpr)), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            p.drawImage(QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h), self.small)
