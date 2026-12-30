"""Rename or move the PDF that is open: the small panel under its name, and the careful move itself."""
from __future__ import annotations

import errno
import os
import re
import shutil
import sys
import tempfile

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtWidgets import QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

RESERVED = {"con", "prn", "aux", "nul", *("com%d" % k for k in range(1, 10)), *("lpt%d" % k for k in range(1, 10))}


class Kept(OSError):
    """The file is at its new place, but the old one could not be removed."""


def same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def wrong(name, folder=""):
    """What is wrong with a file name (without .pdf), or nothing. The rules of Windows hold everywhere, so that the file can travel."""
    n = name.strip()
    if not n:
        return "Type a name."
    bad = sorted(set(re.findall(r'[\\/:*?"<>|\x00-\x1f]', n)))
    if bad:
        return "A name cannot contain  %s" % "  ".join("a line break" if ord(c) < 32 else c for c in bad)
    if n.startswith(".") or n.endswith("."):
        return "A name cannot begin or end with a dot."
    if n.split(".")[0].strip().lower() in RESERVED:
        return "Windows does not allow this name."
    if len((n + ".pdf").encode("utf-8")) > 250 or sys.platform.startswith("win") and len(os.path.join(folder, n)) > 250:
        return "This name is too long."
    return ""


def library_of(path):
    """The reference manager that keeps this file in its own folder, or nothing."""
    p = [q.lower() for q in re.split(r"[\\/]", path)]
    if "storage" in p and any("zotero" in q for q in p):
        return "Zotero"
    if any("mendeley" in q for q in p):
        return "Mendeley"
    if any(q.endswith(".data") for q in p) and "pdf" in p:
        return "EndNote"
    return ""


def move(src, dst, replace=False):
    """Renames or moves a file. Nothing is lost when it fails in the middle, and nothing is replaced unasked."""
    if not os.path.isfile(src):
        raise FileNotFoundError(errno.ENOENT, "The file is not there any more", src)
    if not same(src, dst) and os.path.exists(dst) and not replace:
        raise FileExistsError(errno.EEXIST, "There is a file with this name already", dst)
    try:
        return os.replace(src, dst)
    except OSError as ex:
        if ex.errno != errno.EXDEV and getattr(ex, "winerror", 0) != 17:
            raise
    fd, tmp = tempfile.mkstemp(prefix=".paperglide-", suffix=".part", dir=os.path.dirname(dst))      # another disk: copy, check, then remove
    os.close(fd)
    try:
        shutil.copy2(src, tmp)
        if os.path.getsize(tmp) != os.path.getsize(src):
            raise OSError("The copy is not complete")
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    try:
        os.unlink(src)
    except OSError as ex:
        raise Kept(str(ex)) from ex


def short(folder):
    """A folder as one reads it: its name, and where it is."""
    home = os.path.expanduser("~")
    f = os.path.normpath(folder)
    up = os.path.dirname(f)
    where = "~" + up[len(home):] if up == home or up.startswith(home + os.sep) else up
    return os.path.basename(f) or f, "" if up == f else where


class FileBox(QFrame):
    """Name and place of one PDF."""

    def __init__(self, win, d, parent):
        super().__init__(parent, objectName="popup")
        self.win, self.d = win, d
        self.folder = os.path.dirname(d.path)
        self.setFixedWidth(max(290, min(440, parent.width() - 16)))
        self.setCursor(Qt.CursorShape.ArrowCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(9)
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(8)
        g.setColumnStretch(1, 1)
        self.name = QLineEdit(d.name)
        self.name.setAccessibleName("File name")
        self.name.returnPressed.connect(self.apply)
        self.name.textChanged.connect(self.check)
        g.addWidget(QLabel("Name"), 0, 0)
        g.addWidget(self.name, 0, 1)
        g.addWidget(QLabel(".pdf", objectName="soft"), 0, 2)
        self.where = QComboBox()
        self.where.setAccessibleName("Folder")
        self.where.setMinimumContentsLength(10)
        self.where.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        g.addWidget(QLabel("Where"), 1, 0)
        g.addWidget(self.where, 1, 1, 1, 2)
        lay.addLayout(g)
        self._folders()
        self.where.activated.connect(self._chosen)
        self.hint = QLabel(objectName="soft", wordWrap=True)
        lay.addWidget(self.hint)
        r = QHBoxLayout()
        r.addStretch()
        b = QPushButton("Cancel")
        b.clicked.connect(self.close_)
        r.addWidget(b)
        self.b_ok = QPushButton("Rename", objectName="primary")
        self.b_ok.clicked.connect(self.apply)
        r.addWidget(self.b_ok)
        lay.addLayout(r)
        self.done = False
        self.check()

    def _folders(self):
        S = QStandardPaths
        l = [self.folder] + [os.path.dirname(p) for p in self.win.set["recent"]]
        l = [f for k, f in enumerate(l) if f and os.path.isdir(f) and not any(same(f, q) for q in l[:k])][:7]
        l += [f for f in (S.writableLocation(k) for k in (S.StandardLocation.DocumentsLocation, S.StandardLocation.DownloadLocation, S.StandardLocation.DesktopLocation))
              if f and os.path.isdir(f) and not any(same(f, q) for q in l)]
        self.where.clear()
        for f in l:
            a, b = short(f)
            self.where.addItem(a + ("   \u2013   " + b if b else ""), f)
            self.where.setItemData(self.where.count() - 1, f, Qt.ItemDataRole.ToolTipRole)
        self.where.insertSeparator(self.where.count())
        self.where.addItem("Another folder\u2026", None)
        self.where.setCurrentIndex(0)
        self.where.setToolTip(self.folder)

    def _chosen(self, i):
        f = self.where.itemData(i)
        if f is None:
            f = QFileDialog.getExistingDirectory(self.win, "Move \u201c%s\u201d to" % self.d.name, self.folder)
            if self.done:
                return
            if f:
                f = os.path.normpath(f)
                a, b = short(f)
                self.where.insertItem(0, a + ("   \u2013   " + b if b else ""), f)
                self.where.setCurrentIndex(0)
            else:
                self.where.setCurrentIndex(max(0, self.where.findData(self.folder)))
                return
        self.folder = f
        self.where.setToolTip(f)
        self.check()

    def typed(self):
        n = self.name.text().strip()
        return n[:-4].rstrip() if n.lower().endswith(".pdf") else n

    def target(self):
        return os.path.join(self.folder, self.typed() + ".pdf")

    def check(self, *_):
        n, old = self.typed(), self.d.path
        moved, renamed = not same(self.folder, os.path.dirname(old)), n != self.d.name
        t = wrong(n, self.folder)
        self.b_ok.setText("Rename and Move" if moved and renamed else "Move" if moved else "Rename")
        self.b_ok.setEnabled(not t and (moved or renamed))
        if not t and (moved or renamed) and os.path.exists(self.target()) and not same(self.target(), old):
            t = "There is a file with this name in that folder already. You will be asked before it is replaced."
        lib = library_of(old)
        if not t and lib:
            t = "%s keeps this file in its own folder. If you rename or move it here, %s may not find it any more." % (lib, lib)
        self.hint.setText(t)
        self.hint.setVisible(bool(t))
        self.adjustSize()

    def apply(self):
        if self.b_ok.isEnabled():
            self.win.move_file(self.d, self.target(), self.close_)

    def close_(self):
        if not self.done:
            self.done = True
            self.hide()
            self.deleteLater()
            self.win._filebox = None
            self.win.view.setFocus()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            return self.close_()
        super().keyPressEvent(e)

    def mousePressEvent(self, e):
        e.accept()
