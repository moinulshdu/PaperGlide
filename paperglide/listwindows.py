"""Small windows with lists: the listening list, choosing two PDFs, and earlier versions."""
from __future__ import annotations

import os

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QStyledItemDelegate, QTextBrowser, QVBoxLayout)

from .theme import THEMES
from .widgets import tool_button


class PaperRow(QStyledItemDelegate):
    """Title, file name, and how much was heard and is ready."""

    def __init__(self, win, parent):
        super().__init__(parent)
        self.win = win

    def initStyleOption(self, o, ix):
        super().initStyleOption(o, ix)
        o.text = ""

    def sizeHint(self, o, ix):
        return QSize(100, 48)

    def paint(self, p, o, ix):
        super().paint(p, o, ix)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_paper(p, self.win, ix.data(Qt.ItemDataRole.UserRole), QRectF(o.rect).adjusted(34, 0, -8, 0), QFont(o.font))
        p.restore()


def paint_paper(p, win, path, r, f):
    from .audiowindow import numbers, paint_numbers
    t, P = THEMES[win.set["theme"]], win.papers
    title, name = win.names_of(path)
    pid = win.pid_of(path)
    f.setPixelSize(12)
    p.setFont(f)
    w = paint_numbers(p, 0, r.center().y(), numbers(P, pid), t, pid in P.worker.first, r.right()) if pid else 0
    two = title and title != name
    W = r.width() - w - 12
    if two:
        p.setPen(QColor(t["soft"]))
        p.drawText(QRectF(r.x(), r.center().y() + 1, W, 18), Qt.AlignmentFlag.AlignVCenter, QFontMetrics(f).elidedText(name, Qt.TextElideMode.ElideMiddle, int(W)))
    f.setPixelSize(13)
    p.setFont(f)
    p.setPen(QColor(t["ink"]))
    p.drawText(QRectF(r.x(), r.center().y() - (18 if two else 10), W, 18 if two else 20), Qt.AlignmentFlag.AlignVCenter, QFontMetrics(f).elidedText(title or name, Qt.TextElideMode.ElideRight, int(W)))


class RecentButton(QPushButton):
    """A PDF on the start page."""

    def __init__(self, win, path):
        super().__init__("")
        self.win, self.path = win, path
        title, name = win.names_of(path)
        self.setAccessibleName(title or name)
        self.setToolTip(((title + "\n") if title and title != name else "") + path)
        self.setFixedSize(500, 48)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_paper(p, self.win, self.path, QRectF(self.rect()).adjusted(16, 0, -14, 0), QFont(self.font()))


def _button(text, fn, primary=False):
    b = QPushButton(text, objectName="primary" if primary else "")
    b.setAutoDefault(primary)
    b.clicked.connect(lambda *_: fn())
    return b


def _frame(g, title, text, w=480):
    g.setWindowTitle(title)
    lay = QVBoxLayout(g)
    lay.setContentsMargins(22, 20, 22, 18)
    lay.setSpacing(12)
    lay.addWidget(QLabel(title, objectName="title"))
    q = QLabel(text, objectName="soft", wordWrap=True)
    q.setMinimumWidth(w)
    lay.addWidget(q)
    return lay


class QueueDialog(QDialog):
    """Papers that are read one after the other."""

    def __init__(self, parent, paths, open_paths, quick):
        super().__init__(parent)
        self.play = ""
        self.open_paths = open_paths
        lay = _frame(self, "Listening list", "These papers are read one after the other. Drag a paper to another place. Tick only what you want to hear.")
        self.resize(560, 500)
        th = parent.set["theme"]
        self.l = QListWidget()
        self.l.setAccessibleName("Listening list")
        self.l.setItemDelegate(PaperRow(parent, self))
        parent.papers.changed.connect(self.l.viewport().update)
        self.l.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        for p in paths:
            self._put(p, True)
        row = QHBoxLayout()
        for ic, tip, fn in (("plus", "Add PDFs from the computer", self._files), ("queue", "Add all open PDFs", self._open), ("above", "Move up", lambda: self._move(-1)), ("below", "Move down", lambda: self._move(1)),
                            ("trash", "Take off the list", self._drop)):
            b = tool_button(ic, tip, th)
            b.clicked.connect(lambda *_, fn=fn: fn())
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        lay.addWidget(self.l, 1)
        self.none = QLabel("The list is empty. Add PDFs with the icons above.", objectName="soft", alignment=Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.none)
        self.quick = QCheckBox("Quick listen: only abstract, figure captions and conclusions")
        self.quick.setChecked(quick)
        lay.addWidget(self.quick)
        row = QHBoxLayout()
        row.addWidget(_button("Keep the list", self.accept))
        row.addStretch()
        row.addWidget(_button("Cancel", self.reject))
        self.go = _button("Start listening", self._start, True)
        row.addWidget(self.go)
        lay.addLayout(row)
        if not paths:
            self._open()
        self._count()

    def _put(self, p, on=True):
        if any(os.path.normcase(self.l.item(k).data(Qt.ItemDataRole.UserRole)) == os.path.normcase(p) for k in range(self.l.count())) or not os.path.isfile(p):
            return
        i = QListWidgetItem(os.path.splitext(os.path.basename(p))[0])
        i.setData(Qt.ItemDataRole.UserRole, p)
        i.setToolTip(p)
        i.setFlags(i.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        i.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.l.addItem(i)

    def _count(self):
        self.none.setVisible(not self.l.count())
        self.go.setEnabled(self.l.count() > 0)

    def _files(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "Add PDFs", self.parent()._dir(), "PDF files (*.pdf)")
        for p in fs:
            self._put(os.path.abspath(p))
        self._count()

    def _open(self):
        for p in self.open_paths:
            self._put(p)
        self._count()

    def _move(self, by):
        k = self.l.currentRow()
        if 0 <= k and 0 <= k + by < self.l.count():
            self.l.insertItem(k + by, self.l.takeItem(k))
            self.l.setCurrentRow(k + by)

    def _drop(self):
        if self.l.currentRow() >= 0:
            self.l.takeItem(self.l.currentRow())
            self._count()

    def paths(self):
        return [self.l.item(k).data(Qt.ItemDataRole.UserRole) for k in range(self.l.count()) if self.l.item(k).checkState() == Qt.CheckState.Checked]

    def _start(self):
        p = self.paths()
        k = self.l.currentItem()
        here = k.data(Qt.ItemDataRole.UserRole) if k is not None else ""
        self.play = here if here in p else p[0] if p else ""
        self.accept()


class PairDialog(QDialog):
    """The old and the new version of a PDF."""

    def __init__(self, parent, docs, now):
        super().__init__(parent)
        lay = _frame(self, "Compare two versions", "The words that were added, removed or changed are colored on the pages. Pictures are not compared.")
        f = QFormLayout()
        f.setVerticalSpacing(10)
        self.a, self.b = QComboBox(), QComboBox()
        for c, n in ((self.a, "Old version"), (self.b, "New version")):
            for p in docs:
                c.addItem(os.path.basename(p), p)
            c.setMinimumWidth(330)
            c.setMaximumWidth(420)
            row = QHBoxLayout()
            row.addWidget(c, 1)
            b = tool_button("open", "Choose another PDF", parent.set["theme"])
            b.clicked.connect(lambda *_, c=c: self._pick(c))
            row.addWidget(b)
            f.addRow(n, row)
        if now in docs:
            self.b.setCurrentIndex(docs.index(now))
            rest = [p for p in docs if p != now]
            if rest:                                           # the open PDF with the most similar name; the older file is the old version
                import difflib
                near = max(rest, key=lambda p: difflib.SequenceMatcher(None, os.path.basename(p).lower(), os.path.basename(now).lower()).ratio())
                try:
                    old, new = sorted((near, now), key=lambda p: (os.path.getmtime(p), p))
                except OSError:
                    old, new = near, now
                self.a.setCurrentIndex(docs.index(old))
                self.b.setCurrentIndex(docs.index(new))
        lay.addLayout(f)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(_button("Cancel", self.reject))
        self.ok = _button("Compare", self.accept, True)
        row.addWidget(self.ok)
        lay.addLayout(row)
        for c in (self.a, self.b):
            c.currentIndexChanged.connect(self._check)
        self._check()

    def _pick(self, c):
        p, _ = QFileDialog.getOpenFileName(self, "Choose a PDF", self.parent()._dir(), "PDF files (*.pdf)")
        if p:
            p = os.path.abspath(p)
            for q in (self.a, self.b):
                if q.findData(p) < 0:
                    q.addItem(os.path.basename(p), p)
            c.setCurrentIndex(c.findData(p))

    def _check(self):
        self.ok.setEnabled(bool(self.a.currentData()) and bool(self.b.currentData()) and self.a.currentData() != self.b.currentData())

    def pair(self):
        return self.a.currentData(), self.b.currentData()


class VersionsDialog(QDialog):
    """Going back to an earlier version."""

    def __init__(self, parent, rels, now):
        super().__init__(parent)
        self.rels = rels
        lay = _frame(self, "Earlier versions", "You have version %s. Choose a version and PaperGlide downloads it and starts again with it. Your PDFs, settings and words stay. "
                     "Check for Updates brings the newest version back at any time." % now, 520)
        self.resize(580, 480)
        self.l = QListWidget()
        self.l.setAccessibleName("Versions")
        for r in rels:
            self.l.addItem("PaperGlide %s%s%s" % (r["version"], ", " + r["date"] if r.get("date") else "", "  (this one)" if r["version"] == now else ""))
        self.l.setMaximumHeight(150)
        lay.addWidget(self.l)
        self.t = QTextBrowser()
        lay.addWidget(self.t, 1)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(_button("Cancel", self.reject))
        self.ok = _button("Install this version", self.accept, True)
        row.addWidget(self.ok)
        lay.addLayout(row)
        self.now = now
        self.l.currentRowChanged.connect(self._pick)
        self.l.setCurrentRow(next((k for k, r in enumerate(rels) if r["version"] != now), 0))

    def _pick(self, k):
        r = self.rels[k] if 0 <= k < len(self.rels) else None
        self.t.setMarkdown(r["notes"] if r else "")
        self.ok.setEnabled(r is not None and r["version"] != self.now)

    def chosen(self):
        return self.rels[self.l.currentRow()]
