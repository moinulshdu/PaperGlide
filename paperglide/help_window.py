"""Help window (manual pages), Python Packages and About."""
from __future__ import annotations

import html
import re
import sys

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QTextBrowser, QVBoxLayout)

from . import (APP_NAME, __ai_assistance__, __author__, __concept__, __date__, __email__, __license_note__, __version__, acknowledgment, bootstrap)
from .manual import PAGES, as_markdown
from .theme import THEMES


def to_html(text, t):
    out, ul = [], False
    fmt = lambda s: re.sub(r"(console\.cloud\.google\.com/[\w./-]*\w)", r"<a href='https://\1' style='color:%s'>\1</a>" % t["accent"], re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(s)))
    for line in text.strip("\n").splitlines():
        li = line.startswith("- ")
        if ul and not li:
            out.append("</ul>")
            ul = False
        if line.startswith("# "):
            out.append("<h1 style='font-size:22px;color:%s'>%s</h1>" % (t["ink"], fmt(line[2:])))
        elif line.startswith("## "):
            out.append("<h2 style='font-size:16px;color:%s;margin-top:18px'>%s</h2>" % (t["accent"], fmt(line[3:])))
        elif li:
            if not ul:
                out.append("<ul style='margin-left:-18px'>")
                ul = True
            out.append("<li style='margin-bottom:5px'>%s</li>" % fmt(line[2:]))
        elif line.startswith("    "):
            out.append("<pre>%s</pre>" % html.escape(line[4:]))
        elif line.strip():
            out.append("<p style='line-height:140%%'>%s</p>" % fmt(line))
    return "<div style='font-size:14px;line-height:138%%;color:%s'>%s</div>" % (t["ink"], "".join(out) + ("</ul>" if ul else ""))


class HelpWindow(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle(APP_NAME + " \u2013 Help")
        self.resize(900, 660)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 14)
        row = QHBoxLayout()
        self.list = QListWidget()
        self.list.setAccessibleName("Help pages")
        self.list.setFixedWidth(200)
        self.list.addItems([n for n, _ in PAGES])
        self.list.currentRowChanged.connect(self._show)
        row.addWidget(self.list)
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self.text.document().setDocumentMargin(14)
        row.addWidget(self.text, 1)
        lay.addLayout(row, 1)
        row = QHBoxLayout()
        b = QPushButton("Save Manual as File\u2026")
        b.clicked.connect(self._save)
        row.addWidget(b)
        row.addStretch()
        b = QPushButton("Close")
        b.clicked.connect(self.close)
        row.addWidget(b)
        lay.addLayout(row)

    def show_page(self, i):
        self.list.setCurrentRow(i)
        self._show(i)
        self.show()
        self.raise_()
        self.activateWindow()

    def _show(self, i):
        self.text.setHtml(to_html(PAGES[i][1], THEMES[self.win.set["theme"]]))

    def _save(self):
        p, _ = QFileDialog.getSaveFileName(self, "Save manual", APP_NAME + " - User Manual.md", "Markdown (*.md)")
        if p:
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(as_markdown())


class _Pip(QThread):
    done = Signal(bool, str)

    def __init__(self, names, parent):
        super().__init__(parent)
        self.names = names

    def run(self):
        self.done.emit(*bootstrap.pip_install(self.names))


class PackagesWindow(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle("Python Packages")
        self.resize(760, 400)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        self.frozen = getattr(sys, "frozen", False)
        lay.addWidget(QLabel("This installed version has everything built in. Nothing needs to be added." if self.frozen else
                             "Python %s\n%s" % (sys.version.split()[0], sys.executable), objectName="soft"))
        self.t = QTableWidget(0, 4)
        self.t.setHorizontalHeaderLabels(["Package", "Status", "Version", "Used for"])
        self.t.verticalHeader().hide()
        self.t.horizontalHeader().setStretchLastSection(True)
        self.t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.t, 1)
        self.note = QLabel(objectName="soft", wordWrap=True)
        lay.addWidget(self.note)
        row = QHBoxLayout()
        self.b = QPushButton("Install Missing Packages\u2026")
        self.b.clicked.connect(self._install)
        self.b.setVisible(not self.frozen)
        row.addWidget(self.b)
        row.addStretch()
        b = QPushButton("Close")
        b.clicked.connect(self.close)
        row.addWidget(b)
        lay.addLayout(row)
        self._fill()

    def _fill(self):
        rep = bootstrap.status_report()
        self.t.setRowCount(len(rep))
        for i, (p, ok, v) in enumerate(rep):
            for j, x in enumerate((p.pip_name, ("Installed" if ok else "Missing") + ("" if p.required else " (optional)"), v, p.purpose)):
                self.t.setItem(i, j, QTableWidgetItem(x))
        self.t.resizeColumnsToContents()
        m = bootstrap.missing()
        self.b.setEnabled(bool(m))
        self.note.setText("" if self.frozen else "Missing packages can be installed here. An internet connection is needed." if m else
                          "Everything PaperGlide can use is installed." if all(r[1] for r in rep) else
                          "Text recognition needs Python 3.12 or older, or the installed version of PaperGlide.")

    def _install(self):
        m = bootstrap.missing()
        if QMessageBox.question(self, "Install packages", "Install these packages from the official Python Package Index?\n\n" +
                                "\n".join("\u2022 %s \u2013 %s" % (p.pip_name, p.purpose) for p in m)) == QMessageBox.StandardButton.Yes:
            self.b.setEnabled(False)
            self.note.setText("Installing\u2026 This can take a few minutes.")
            self.th = _Pip([p.pip_name for p in m], self)
            self.th.done.connect(self._done)
            self.th.start()

    def _done(self, ok, log):
        self._fill()
        self.note.setText("Installed." if ok else "The installation did not succeed: " + log[-300:])

    def closeEvent(self, e):
        if getattr(self, "th", None) and self.th.isRunning():
            e.ignore()


class AboutWindow(QDialog):
    def __init__(self, win):
        super().__init__(win)
        from .window import asset
        self.setWindowTitle("About " + APP_NAME)
        self.setFixedWidth(520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 20)
        lay.setSpacing(10)
        pic = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        pm = QPixmap(asset("icon.png")).scaled(192, 192, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        pm.setDevicePixelRatio(2)
        pic.setPixmap(pm)
        lay.addWidget(pic)
        n = QLabel(APP_NAME, alignment=Qt.AlignmentFlag.AlignCenter)
        n.setStyleSheet("font-size: 24px; font-weight: 600;")
        lay.addWidget(n)
        lay.addWidget(QLabel("Version %s, %s" % (__version__, __date__), objectName="soft", alignment=Qt.AlignmentFlag.AlignCenter))
        for t in (__concept__, __ai_assistance__, __license_note__, "Developer: %s, %s" % (__author__, __email__)):
            lay.addWidget(QLabel(t, wordWrap=True))
        row = QHBoxLayout()
        b = QPushButton("Copy Acknowledgment")
        b.clicked.connect(lambda: (QGuiApplication.clipboard().setText(acknowledgment()), b.setText("Copied")))
        row.addWidget(b)
        b2 = QPushButton("Open-Source Licences")
        b2.clicked.connect(lambda: win.help(next(i for i, p in enumerate(PAGES) if p[0] == "How It Is Built")))
        row.addWidget(b2)
        row.addStretch()
        c = QPushButton("Close", objectName="primary")
        c.clicked.connect(self.close)
        row.addWidget(c)
        lay.addLayout(row)
