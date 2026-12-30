"""Signature, graph reader, table copy, measuring and citation windows."""
from __future__ import annotations

import csv
import io
import math

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QScrollArea, QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget)

from .paint import smooth
from .theme import THEMES
from .widgets import Swatches, segmented

INKS = ("#17386b", "#1b2430", "#1d5fb4", "#8a1c1c")
INK_NAMES = ("Dark blue", "Black", "Blue", "Red")


def png_bytes(img: QImage) -> bytes:
    ba = QByteArray()
    b = QBuffer(ba)
    b.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(b, "PNG")
    return bytes(ba)


def trim(img: QImage, pad=6):
    """Cut away the empty border of a transparent picture."""
    im = img.convertToFormat(QImage.Format.Format_RGBA8888)
    a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, 3:im.width() * 4:4]
    ys, xs = np.where(a > 8)
    if not len(xs):
        return None
    x0, y0 = max(0, xs.min() - pad), max(0, ys.min() - pad)
    x1, y1 = min(im.width(), xs.max() + pad + 1), min(im.height(), ys.max() + pad + 1)
    return im.copy(int(x0), int(y0), int(x1 - x0), int(y1 - y0))


def ink_only(img: QImage):
    """Remove the paper from a photo or scan of a signature."""
    im = img.convertToFormat(QImage.Format.Format_RGBA8888)
    if im.width() > 1400:
        im = im.scaledToWidth(1400, Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGBA8888)
    a = np.frombuffer(im.bits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 4].reshape(im.height(), im.width(), 4)
    if (a[..., 3] < 200).mean() > .05:
        return trim(im)                      # it already has a transparent background
    g = a[..., :3].astype(np.float32).mean(2)
    # paper brightness in blocks, so uneven light does not matter
    n = 24
    H, W = g.shape
    by, bx = max(1, H // n), max(1, W // n)
    small = np.array([[np.percentile(g[y:y + by, x:x + bx], 90) for x in range(0, W, bx)] for y in range(0, H, by)], np.float32)
    paper = np.repeat(np.repeat(small, by, 0), bx, 1)[:H, :W]
    d = (paper - g) / np.maximum(paper, 30)
    top = max(.25, float(np.percentile(d, 99.7)))
    al = np.clip((d - .18 * top) / (.5 * top), 0, 1)
    a[..., 3] = (al * 255).astype(np.uint8)
    dark = al > .4
    if dark.any():
        a[..., :3] = np.median(a[dark][:, :3], 0).astype(np.uint8)
    return trim(im)


class DrawPad(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.strokes, self.color = [], INKS[0]
        self.setMinimumSize(520, 190)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("Draw your signature here")

    def mousePressEvent(self, e):
        self.strokes.append([e.position()])
        self.update()

    def mouseMoveEvent(self, e):
        if self.strokes and (e.position() - self.strokes[-1][-1]).manhattanLength() > 3:
            self.strokes[-1].append(e.position())
            self.update()

    def mouseReleaseEvent(self, e):
        self.changed.emit()

    def _draw(self, p, k=1.0):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(k, k)
        p.setPen(QPen(QColor(self.color), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for s in self.strokes:
            p.drawPath(smooth(s))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(QColor("#aeb8bf"))
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 9, 9)
        p.setPen(QPen(QColor("#c9d1d6"), 1, Qt.PenStyle.DashLine))
        y = self.height() * .74
        p.drawLine(QPointF(24, y), QPointF(self.width() - 24, y))
        if not self.strokes:
            p.setPen(QColor("#56626d"))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Sign here with the mouse, trackpad or pen")
        self._draw(p)

    def image(self):
        if not self.strokes:
            return None
        im = QImage(self.width() * 3, self.height() * 3, QImage.Format.Format_ARGB32_Premultiplied)
        im.fill(0)
        p = QPainter(im)
        self._draw(p, 3)
        p.end()
        return trim(im)


SIGN_FONTS = tuple("PaperGlide Sign %d" % k for k in (1, 2, 3, 4))


def typed_signature(text, font, color, px=150):
    f = QFont(font)
    f.setPixelSize(px)
    m = QFontMetricsF(f)
    r = m.boundingRect(text)
    im = QImage(int(max(r.width(), m.horizontalAdvance(text)) + px * 1.2), int(m.height() * 1.6), QImage.Format.Format_ARGB32_Premultiplied)
    im.fill(0)
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QPointF(px * .6, m.ascent() + m.height() * .3), text)
    p.end()
    return trim(im)


class SignDialog(QDialog):
    """Draw, type or upload; signatures stay on this computer."""

    def __init__(self, parent, settings):
        super().__init__(parent)
        self.set = settings
        self.setWindowTitle("Add signature")
        self.result_png = None
        self.uploaded = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 20)
        lay.setSpacing(12)
        self.saved_row = QHBoxLayout()
        if settings["signatures"]:
            lay.addWidget(QLabel("Saved on this computer", objectName="head"))
            lay.addLayout(self.saved_row)
            self._saved()
        lay.addWidget(segmented([("draw", "Draw"), ("type", "Type"), ("upload", "Upload")], "draw", self._mode))
        self.stack = QStackedWidget()
        self.pad = DrawPad()
        self.stack.addWidget(self.pad)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.name = QLineEdit(placeholderText="Your name")
        self.name.setAccessibleName("Your name")
        v.addWidget(self.name)
        self.font_name = SIGN_FONTS[0]
        self.fonts = segmented([(f, "Name") for f in SIGN_FONTS], SIGN_FONTS[0], self._font)
        for f, b in self.fonts.buttons.items():
            b.setStyleSheet("font-family: '%s'; font-size: 26px;" % f)
            b.setFixedHeight(48)
            b.setAccessibleName("Style " + f[-1])
        v.addWidget(self.fonts)
        self.prev = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.prev.setMinimumHeight(96)
        self.prev.setStyleSheet("background: #ffffff; border: 1px solid #aeb8bf; border-radius: 9px;")
        v.addWidget(self.prev, 1)
        self.name.textChanged.connect(self._typed)
        self.stack.addWidget(w)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        b = QPushButton("Choose a picture of your signature\u2026")
        b.clicked.connect(self._upload)
        v.addWidget(b)
        self.up = QLabel("A photo or scan on white paper works well. The paper is removed for you.", alignment=Qt.AlignmentFlag.AlignCenter, wordWrap=True)
        self.up.setMinimumHeight(140)
        self.up.setStyleSheet("background: #ffffff; color: #4f5c67; border: 1px solid #aeb8bf; border-radius: 9px;")
        v.addWidget(self.up, 1)
        self.stack.addWidget(w)
        lay.addWidget(self.stack)
        row = QHBoxLayout()
        self.ink = Swatches(INKS, INK_NAMES, custom=False)
        self.ink.set(INKS[0])
        self.ink.picked.connect(self._ink)
        row.addWidget(self.ink)
        row.addStretch()
        b = QPushButton("Clear")
        b.clicked.connect(self._clear)
        row.addWidget(b)
        lay.addLayout(row)
        self.keep = QCheckBox("Keep this signature on this computer for next time")
        self.keep.setChecked(True)
        lay.addWidget(self.keep)
        row = QHBoxLayout()
        row.addStretch()
        b = QPushButton("Cancel")
        b.clicked.connect(self.reject)
        row.addWidget(b)
        self.ok = QPushButton("Place on page", objectName="primary")
        self.ok.clicked.connect(self._ok)
        self.ok.setDefault(True)
        row.addWidget(self.ok)
        lay.addLayout(row)

    def _saved(self):
        import base64
        while self.saved_row.count():
            x = self.saved_row.takeAt(0).widget()
            if x:
                x.deleteLater()
        for k, s in enumerate(self.set["signatures"][-4:]):
            png = base64.b64decode(s)
            im = QImage.fromData(png)
            b = QPushButton()
            b.setAccessibleName("Saved signature %d" % (k + 1))
            b.setToolTip("Click to use. Right-click to delete.")
            b.setFixedSize(124, 62)
            b.setStyleSheet("background: #ffffff; border: 1px solid #aeb8bf; border-radius: 9px;")
            from PySide6.QtGui import QIcon, QPixmap
            b.setIcon(QIcon(QPixmap.fromImage(im)))
            b.setIconSize(b.size() * .86)
            b.clicked.connect(lambda _=False, png=png: self._use(png))
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda _, s=s: (self.set["signatures"].remove(s), self._saved()))
            self.saved_row.addWidget(b)
        self.saved_row.addStretch()

    def _use(self, png):
        self.result_png = png
        self.accept()

    def _mode(self, k):
        self.stack.setCurrentIndex(("draw", "type", "upload").index(k))
        self.ink.setVisible(k != "upload")

    def _font(self, f):
        self.font_name = f
        self._typed()

    def _ink(self, c):
        self.pad.color = c
        self.pad.update()
        self._typed()

    def _typed(self):
        t = self.name.text().strip()
        from PySide6.QtGui import QPixmap
        im = typed_signature(t, self.font_name, self.ink.color) if t else None
        self.prev.setPixmap(QPixmap.fromImage(im.scaled(460, 84, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)) if im else QPixmap())

    def _upload(self):
        f, _ = QFileDialog.getOpenFileName(self, "Choose a picture", "", "Pictures (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp)")
        if f:
            im = QImage(f)
            im = ink_only(im) if not im.isNull() else None
            if im is None:
                self.up.setText("This picture could not be used. Try a clear photo on white paper.")
                return
            from PySide6.QtGui import QPixmap
            self.uploaded = im
            self.up.setPixmap(QPixmap.fromImage(im.scaled(460, 130, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)))

    def _clear(self):
        self.pad.strokes = []
        self.pad.update()
        self.name.clear()

    def _ok(self):
        k = self.stack.currentIndex()
        t = self.name.text().strip()
        im = self.pad.image() if k == 0 else (typed_signature(t, self.font_name, self.ink.color) if t else None) if k == 1 else self.uploaded
        if im is None:
            return
        self.result_png = png_bytes(im)
        if self.keep.isChecked():
            import base64
            s = base64.b64encode(self.result_png).decode()
            self.set["signatures"] = ([x for x in self.set["signatures"] if x != s] + [s])[-4:]
        self.accept()


# ---------------------------------------------------------------- tables
def to_text(rows, sep="\t"):
    if sep == "\t":
        return "\n".join("\t".join(c.replace("\t", " ") for c in r) for r in rows)
    s = io.StringIO()
    csv.writer(s, lineterminator="\n").writerows(rows)
    return s.getvalue()


class TableDialog(QDialog):
    """Check the table, fix cells, then paste it into Excel."""

    def __init__(self, parent, rows, last_dir=""):
        super().__init__(parent)
        self.setWindowTitle("Copy table")
        self.resize(720, 460)
        self.last_dir = last_dir
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        n = max(len(r) for r in rows)
        note = QLabel("Check the cells before you use them. Double-click a cell to correct it. Right-click a column heading to join it with the next one.",
                      objectName="soft", wordWrap=True)
        lay.addWidget(note)
        t = self.t = QTableWidget(len(rows), n)
        t.setAccessibleName("Table")
        t.setHorizontalHeaderLabels([_col(k) for k in range(n)])
        for i, r in enumerate(rows):
            for j, c in enumerate(r):
                t.setItem(i, j, QTableWidgetItem(c))
        t.resizeColumnsToContents()
        h = t.horizontalHeader()
        h.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        h.customContextMenuRequested.connect(lambda p: self._join(h.logicalIndexAt(p)))
        lay.addWidget(t, 1)
        row = QHBoxLayout()
        self.msg = QLabel(objectName="soft")
        row.addWidget(self.msg, 1)
        b = QPushButton("Save as CSV\u2026")
        b.clicked.connect(self._save)
        row.addWidget(b)
        b = QPushButton("Copy for Excel", objectName="primary")
        b.clicked.connect(self._copy)
        row.addWidget(b)
        lay.addLayout(row)

    def rows(self):
        g = lambda i, j: self.t.item(i, j).text() if self.t.item(i, j) else ""
        return [[g(i, j) for j in range(self.t.columnCount())] for i in range(self.t.rowCount())]

    def _join(self, j):
        if 0 <= j < self.t.columnCount() - 1:
            for i, r in enumerate(self.rows()):
                self.t.setItem(i, j, QTableWidgetItem((r[j] + " " + r[j + 1]).strip()))
            self.t.removeColumn(j + 1)
            self.t.setHorizontalHeaderLabels([_col(k) for k in range(self.t.columnCount())])

    def _copy(self):
        QGuiApplication.clipboard().setText(to_text(self.rows()))
        self.msg.setText("Copied. Paste it into Excel or Google Sheets.")

    def _save(self):
        f, _ = QFileDialog.getSaveFileName(self, "Save table", self.last_dir + "/table.csv", "CSV (*.csv)")
        if f:
            with open(f, "w", encoding="utf-8-sig", newline="") as fh:
                fh.write(to_text(self.rows(), ","))
            self.msg.setText("Saved.")


def _col(k):
    s = ""
    k += 1
    while k:
        k, r = divmod(k - 1, 26)
        s = chr(65 + r) + s
    return s


# ---------------------------------------------------------------- updates
class UpdateDialog(QDialog):
    """A newer version: what is new, and the choice."""

    def __init__(self, parent, rel, now, weekly):
        super().__init__(parent)
        self.setWindowTitle("Update")
        self.choice = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(10)
        lay.addWidget(QLabel("PaperGlide %s is ready" % rel["version"], objectName="title"))
        size = "  Download: %d MB." % round(rel["size"] / 1e6) if rel["size"] else ""
        lay.addWidget(QLabel("You have %s.%s" % (now, size), objectName="soft"))
        lay.addWidget(QLabel("What is new", objectName="head"))
        t = QTextBrowser()
        t.setAccessibleName("What is new")
        t.setMarkdown(rel["notes"] or "See the release page.")
        t.setOpenExternalLinks(True)
        t.setMinimumSize(470, 230)
        lay.addWidget(t, 1)
        self.weekly = QCheckBox("Look for updates once a week")
        self.weekly.setChecked(weekly)
        lay.addWidget(self.weekly)
        row = QHBoxLayout()
        for n, k in (("Later", "later"), ("Skip this version", "skip")):
            b = QPushButton(n)
            b.clicked.connect(lambda _=False, k=k: self._done(k))
            row.addWidget(b)
        row.addStretch()
        b = QPushButton("Update now" if rel["url"] else "Open the download page", objectName="primary", default=True)
        b.clicked.connect(lambda: self._done("now"))
        row.addWidget(b)
        lay.addLayout(row)

    def _done(self, k):
        self.choice = k
        self.accept()


# ---------------------------------------------------------------- reading aloud
class WordsDialog(QDialog):
    """What the abbreviations of a paper mean, and how you want words to be said."""

    def __init__(self, parent, found, own):
        super().__init__(parent)
        self.setWindowTitle("Abbreviations and your own words")
        self.resize(560, 560)
        self.found = dict(found)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)
        lay.addWidget(QLabel("When this is printed, the voice says:", objectName="head"))
        lay.addWidget(QLabel("The first rows were found in this paper. Change what is wrong, or add your own words. Your changes are kept for every paper.", objectName="soft", wordWrap=True))
        self.t = QTableWidget(0, 2)
        self.t.setAccessibleName("Words")
        self.t.setHorizontalHeaderLabels(["Printed", "Say"])
        self.t.verticalHeader().hide()
        self.t.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.t.setColumnWidth(0, 150)
        for k in sorted(self.found, key=str.lower):
            self._row(k, own.get(k, self.found[k]))
        for k in sorted(own, key=str.lower):
            if k not in self.found:
                self._row(k, own[k])
        lay.addWidget(self.t, 1)
        row = QHBoxLayout()
        b = QPushButton("Add a word")
        b.clicked.connect(self._add)
        row.addWidget(b)
        b = QPushButton("Remove")
        b.setToolTip("Removes your own word, or goes back to the meaning found in the paper")
        b.clicked.connect(self._remove)
        row.addWidget(b)
        row.addStretch()
        b = QPushButton("Cancel")
        b.clicked.connect(self.reject)
        row.addWidget(b)
        b = QPushButton("Use these", objectName="primary", default=True)
        b.clicked.connect(self.accept)
        row.addWidget(b)
        lay.addLayout(row)

    def _row(self, k, v):
        n = self.t.rowCount()
        self.t.insertRow(n)
        self.t.setItem(n, 0, QTableWidgetItem(k))
        self.t.setItem(n, 1, QTableWidgetItem(v))

    def _add(self):
        self._row("", "")
        n = self.t.rowCount() - 1
        self.t.scrollToBottom()
        self.t.setCurrentCell(n, 0)
        self.t.editItem(self.t.item(n, 0))

    def _remove(self):
        n = self.t.currentRow()
        if n >= 0:
            k = self.t.item(n, 0).text()
            if k in self.found:
                self.t.item(n, 1).setText(self.found[k])
            else:
                self.t.removeRow(n)

    def result_words(self):
        out = {}
        for n in range(self.t.rowCount()):
            k, v = self.t.item(n, 0).text().strip(), self.t.item(n, 1).text().strip()
            if k and v != self.found.get(k):
                out[k] = v or " ".join(k)
        return out


class AudioDialog(QDialog):
    """Which pages go into the audio file."""

    def __init__(self, parent, doc, settings):
        super().__init__(parent)
        from . import voice
        self.setWindowTitle("Save as audio")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)
        lay.addWidget(QLabel("Listen to this paper on your phone", objectName="head"))
        q = QLabel("Citations are skipped and abbreviations are said in full, as in Read Aloud. Each section becomes a chapter.", objectName="soft", wordWrap=True)
        q.setMinimumWidth(400)
        lay.addWidget(q)
        form = QFormLayout()
        row = QHBoxLayout()
        self.a, self.b = QSpinBox(), QSpinBox()
        for w, v, n in ((self.a, 1, "First page"), (self.b, doc.n, "Last page")):
            w.setRange(1, max(1, doc.n))
            w.setValue(v)
            w.setAccessibleName(n)
            row.addWidget(w)
            if w is self.a:
                row.addWidget(QLabel("to"))
        row.addStretch()
        form.addRow("Pages", row)
        form.addRow("Voice", QLabel("%s, %s\u00d7" % (voice.NAMES.get(settings["voice"], "Heart"), "%g" % settings["voice_speed"])))
        lay.addLayout(form)
        self.quick = QCheckBox("Quick listen: only the abstract, the figure captions and the conclusions")
        self.quick.toggled.connect(lambda on: (self.a.setEnabled(not on), self.b.setEnabled(not on), self._refresh()))
        lay.addWidget(self.quick)
        self.tell = QLabel(objectName="soft", wordWrap=True)
        lay.addWidget(self.tell)
        self.speed = settings["voice_speed"]
        for w in (self.a, self.b):
            w.valueChanged.connect(self._refresh)
        row = QHBoxLayout()
        row.addStretch()
        b = QPushButton("Cancel")
        b.clicked.connect(self.reject)
        row.addWidget(b)
        b = QPushButton("Choose where to save\u2026", objectName="primary", default=True)
        b.clicked.connect(self.accept)
        row.addWidget(b)
        lay.addLayout(row)
        self._refresh()

    def _refresh(self):
        a, b = self.range()
        m = max(1, round((b - a) * 4 / self.speed))
        if self.quick.isChecked():
            return self.tell.setText("A quick listen is usually 5 to 15 minutes of audio.")
        self.tell.setText("A full page is usually 3 to 6 minutes of audio, so this is roughly %d minutes. Change the voice and speed while Read Aloud is running." % m)

    def range(self):
        a, b = sorted((self.a.value(), self.b.value()))
        return a - 1, b


# ---------------------------------------------------------------- measuring
class ScaleDialog(QDialog):
    def __init__(self, parent, last="100 nm"):
        super().__init__(parent)
        self.setWindowTitle("Set the scale")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.addWidget(QLabel("How long is the line you drew in reality?", objectName="head"))
        row = QHBoxLayout()
        v, u = (last.split(" ", 1) + ["nm"])[:2]
        self.v, self.u = QLineEdit(v), QLineEdit(u)
        self.v.setAccessibleName("Length")
        self.u.setAccessibleName("Unit")
        self.v.selectAll()
        row.addWidget(self.v, 2)
        row.addWidget(self.u, 1)
        lay.addLayout(row)
        self.all = QCheckBox("Use this scale on every page")
        lay.addWidget(self.all)
        row = QHBoxLayout()
        row.addStretch()
        b = QPushButton("Cancel")
        b.clicked.connect(self.reject)
        row.addWidget(b)
        b = QPushButton("Set scale", objectName="primary", default=True)
        b.clicked.connect(self._ok)
        row.addWidget(b)
        lay.addLayout(row)

    def _ok(self):
        try:
            self.value = float(self.v.text().replace(",", "."))
            if self.value > 0:
                self.unit = self.u.text().strip() or "nm"
                self.accept()
        except ValueError:
            self.v.setFocus()


# ---------------------------------------------------------------- citation
class CiteDialog(QDialog):
    def __init__(self, parent, bib, doi, fetch):
        super().__init__(parent)
        self.setWindowTitle("Copy citation")
        self.resize(600, 380)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        self.info = QLabel(("DOI found: " + doi) if doi else "No DOI was found in this PDF. Type one if you know it.", objectName="soft", wordWrap=True)
        lay.addWidget(self.info)
        row = QHBoxLayout()
        self.doi = QLineEdit(doi or "", placeholderText="10.xxxx/\u2026")
        self.doi.setAccessibleName("DOI")
        row.addWidget(self.doi, 1)
        b = self.b = QPushButton("Look up online")
        b.setToolTip("Asks doi.org for the full citation. Only the DOI is sent.")
        b.clicked.connect(lambda: self._look(fetch))
        row.addWidget(b)
        lay.addLayout(row)
        self.t = QPlainTextEdit(bib)
        self.t.setAccessibleName("BibTeX")
        self.t.setStyleSheet("font-family: 'Consolas','Menlo','DejaVu Sans Mono',monospace;")
        lay.addWidget(self.t, 1)
        row = QHBoxLayout()
        row.addStretch()
        b = QPushButton("Close")
        b.clicked.connect(self.reject)
        row.addWidget(b)
        b = QPushButton("Copy BibTeX", objectName="primary")
        b.clicked.connect(self._copy)
        row.addWidget(b)
        lay.addLayout(row)

    def _look(self, fetch):
        d = self.doi.text().strip()
        if d:
            self.b.setEnabled(False)
            self.info.setText("Asking doi.org\u2026")
            fetch(d, self._got)

    def _got(self, text, err):
        self.b.setEnabled(True)
        if text:
            self.t.setPlainText(text)
            self.info.setText("Citation from doi.org.")
        else:
            self.info.setText("The lookup did not work (%s). The entry below was made from the PDF itself." % err)

    def _copy(self):
        QGuiApplication.clipboard().setText(self.t.toPlainText())
        self.info.setText("Copied.")


class ResetDialog(QDialog):
    """Says what goes back to standard and what stays."""

    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle("Reset all settings")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        lay.addWidget(QLabel("Reset all settings?", objectName="title"))
        lay.addWidget(QLabel("PaperGlide will look and work as it did on the first day.", objectName="soft"))
        row = QHBoxLayout()
        row.setSpacing(34)
        for head, items in (("Goes back to standard", ("Colors, pens and text boxes", "Voice, speed and reading rules", "Lists, views and night colors", "Print choices, automatic audio")),
                            ("Stays", ("Your PDFs and the markup in them", "Google Drive sync and its files", "Heard and read marks, and your places", "Your words, signatures and kept curves", "Saved audio"))):
            v = QVBoxLayout()
            v.setSpacing(6)
            v.addWidget(QLabel(head, objectName="head"))
            for t in items:
                v.addWidget(QLabel(("\u2713  " if head == "Stays" else "\u2022  ") + t))
            v.addStretch()
            row.addLayout(v)
        lay.addLayout(row)
        r = QHBoxLayout()
        r.addStretch()
        b = QPushButton("Cancel")
        b.clicked.connect(self.reject)
        r.addWidget(b)
        b = QPushButton("Reset settings", objectName="primary")
        b.clicked.connect(self.accept)
        r.addWidget(b)
        lay.addLayout(r)
