"""Signature, graph reader, table copy, measuring and citation windows."""
from __future__ import annotations

import csv
import io
import math

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QGuiApplication, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QScrollArea, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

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


# ---------------------------------------------------------------- graph reader
class GraphPic(QWidget):
    clicked = Signal(float, float)

    def __init__(self, img):
        super().__init__()
        self.im, self.k = img, 1.0
        self.marks, self.points = {}, []
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setAccessibleName("Graph")
        self.at = None

    def zoom(self, k):
        self.k = max(.15, min(6, k))
        self.setFixedSize(int(self.im.width() * self.k), int(self.im.height() * self.k))
        self.update()

    def mouseMoveEvent(self, e):
        self.at = e.position()
        self.update()

    def leaveEvent(self, e):
        self.at = None
        self.update()

    def mousePressEvent(self, e):
        self.clicked.emit(e.position().x() / self.k, e.position().y() / self.k)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(QRectF(self.rect()), self.im)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        k = self.k
        for n, (x, y) in self.marks.items():
            c = QColor("#1d5fb4" if n[0] == "X" else "#c2410c")
            p.setPen(QPen(c, 2))
            q = QPointF(x * k, y * k)
            p.drawLine(q - QPointF(9, 0), q + QPointF(9, 0))
            p.drawLine(q - QPointF(0, 9), q + QPointF(0, 9))
            p.drawText(q + QPointF(8, -8), n)
        p.setPen(QPen(QColor("#ffffff"), 1))
        p.setBrush(QColor("#c0166a"))
        for x, y in self.points:
            p.drawEllipse(QPointF(x * k, y * k), 3.6, 3.6)
        if self.at is not None:                       # magnifier
            R, m = 52, 4 * k if k < 1 else 3 * k
            c = QPointF(self.at)
            v = self.visibleRegion().boundingRect()
            o = QPointF(v.right() - R - 12, v.top() + R + 12)
            if (c - o).manhattanLength() < R * 1.8:
                o = QPointF(v.left() + R + 12, v.top() + R + 12)
            clip = QPainterPath()
            clip.addEllipse(o, R, R)
            p.save()
            p.setClipPath(clip)
            p.fillRect(QRectF(o.x() - R, o.y() - R, 2 * R, 2 * R), QColor("#ffffff"))
            s = R / m
            p.drawImage(QRectF(o.x() - R, o.y() - R, 2 * R, 2 * R), self.im, QRectF(c.x() / k - s, c.y() / k - s, 2 * s, 2 * s))
            p.setPen(QPen(QColor("#c0166a"), 1))
            p.drawLine(o - QPointF(R, 0), o + QPointF(R, 0))
            p.drawLine(o - QPointF(0, R), o + QPointF(0, R))
            p.restore()
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor("#33404b"), 1.5))
            p.drawEllipse(o, R, R)


def trace(img: QImage, x, y, box, tol=60):
    """Follow a curve by its color: [(x, y)] in picture pixels, one point per column."""
    im = img.convertToFormat(QImage.Format.Format_RGB32)
    a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 4].reshape(im.height(), im.width(), 4)[..., :3].astype(np.int16)
    x, y = int(x), int(y)
    H, W = a.shape[:2]
    # colour under the pointer: the least paper-like pixel close by
    y0, x0 = max(0, y - 5), max(0, x - 5)
    near = a[y0:y + 6, x0:x + 6].reshape(-1, 3)
    c = near[np.abs(near - 255).sum(1).argmax()]
    if np.abs(c - 255).sum() < 60:
        return []
    bx0, by0, bx1, by1 = [int(v) for v in box]
    m = np.abs(a - c).sum(2) < tol
    keep = np.zeros_like(m)
    keep[max(0, by0):min(H, by1), max(0, bx0):min(W, bx1)] = True
    m &= keep
    runs = []
    for col in range(m.shape[1]):
        q = np.flatnonzero(m[:, col])
        if len(q):
            cut = np.flatnonzero(np.diff(q) > 2)
            s = np.split(q, cut + 1)
            runs.append((col, [(float(r[0] + r[-1]) / 2, len(r)) for r in s]))
        else:
            runs.append((col, []))

    def walk(cols, yy):
        out, miss, slope = [], 0, 0.0
        for col in cols:
            opts = runs[col][1]
            best = min(opts, key=lambda r: max(0, abs(r[0] - (yy + slope)) - r[1] / 2), default=None)
            lim = 14 + 3 * miss
            if best is None or max(0, abs(best[0] - yy) - best[1] / 2) > lim:
                miss += 1
                if miss > W * .06:
                    break
                continue
            slope = .5 * slope + .5 * (best[0] - yy) / (miss + 1) if out else 0
            slope = max(-12, min(12, slope))
            yy, miss = best[0], 0
            out.append((col + .5, yy + .5))
        return out
    return walk(range(x, -1, -1), y)[::-1] + walk(range(x + 1, m.shape[1]), y)


class GraphDialog(QDialog):
    STEPS = [("X1", "Click a known point on the x axis"), ("X2", "Click a second known point on the x axis"),
             ("Y1", "Click a known point on the y axis"), ("Y2", "Click a second known point on the y axis")]

    def __init__(self, parent, img, theme, last_dir=""):
        super().__init__(parent)
        self.setWindowTitle("Read a graph")
        self.resize(1080, 700)
        self.last_dir = last_dir
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(16)
        left = QVBoxLayout()
        self.tell = QLabel(objectName="head", wordWrap=True)
        left.addWidget(self.tell)
        self.pic = GraphPic(img)
        self.pic.clicked.connect(self._click)
        area = self.area = QScrollArea()
        area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        area.setWidget(self.pic)
        left.addWidget(area, 1)
        row = QHBoxLayout()
        for t, f in (("Zoom out", 1 / 1.25), ("Zoom in", 1.25)):
            b = QPushButton(t)
            b.clicked.connect(lambda _=False, f=f: self.pic.zoom(self.pic.k * f))
            row.addWidget(b)
        row.addStretch()
        left.addLayout(row)
        lay.addLayout(left, 1)
        right = QVBoxLayout()
        form = QFormLayout()
        self.val = {}
        for n, _ in self.STEPS:
            e = QLineEdit(placeholderText="value")
            e.setAccessibleName("Value at " + n)
            e.textChanged.connect(self._refresh)
            self.val[n] = e
            form.addRow("Value at " + n, e)
        right.addLayout(form)
        self.lx, self.ly = QCheckBox("x axis is logarithmic"), QCheckBox("y axis is logarithmic")
        for c in (self.lx, self.ly):
            c.toggled.connect(self._refresh)
            right.addWidget(c)
        b = QPushButton("Set the axes again")
        b.clicked.connect(self._again)
        right.addWidget(b)
        right.addSpacing(6)
        right.addWidget(QLabel("Data points", objectName="head"))
        self.mode = "trace"
        right.addWidget(segmented([("trace", "Trace a curve"), ("click", "Click points")], "trace", self._mode))
        self.t = QTableWidget(0, 2)
        self.t.setAccessibleName("Data points")
        self.t.setHorizontalHeaderLabels(["x", "y"])
        self.t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        right.addWidget(self.t, 1)
        row = QHBoxLayout()
        b = QPushButton("Undo point")
        b.clicked.connect(lambda: (self.pic.points.pop() if self.pic.points else None, self._refresh()))
        row.addWidget(b)
        b = QPushButton("Clear")
        b.clicked.connect(lambda: (self.pic.points.clear(), self._refresh()))
        row.addWidget(b)
        right.addLayout(row)
        self.b_copy = QPushButton("Copy for Excel")
        self.b_copy.clicked.connect(self._copy)
        self.b_save = QPushButton("Save as CSV\u2026", objectName="primary")
        self.b_save.clicked.connect(self._save)
        right.addWidget(self.b_copy)
        right.addWidget(self.b_save)
        w = QWidget()
        w.setLayout(right)
        right.setContentsMargins(0, 0, 0, 0)
        w.setFixedWidth(270)
        lay.addWidget(w)
        self._refresh()
        self._first = True

    def showEvent(self, e):
        super().showEvent(e)
        if self._first:
            self._first = False
            v = self.area.viewport()
            self.pic.zoom(min((v.width() - 4) / self.pic.im.width(), (v.height() - 4) / self.pic.im.height()))

    def _mode(self, k):
        self.mode = k
        self._refresh()

    def _step(self):
        return next((s for s in self.STEPS if s[0] not in self.pic.marks), None)

    def _again(self):
        self.pic.marks.clear()
        self.pic.points.clear()
        self._refresh()

    def _click(self, x, y):
        s = self._step()
        if s:
            self.pic.marks[s[0]] = (x, y)
            self.val[s[0]].setFocus()
        elif self.mode == "click":
            self.pic.points.append((x, y))
        else:
            m = self.pic.marks
            H, W = self.pic.im.height(), self.pic.im.width()
            ax = min(m["Y1"][0], m["Y2"][0])
            ay = max(m["X1"][1], m["X2"][1])
            box = (ax + 4 if ax < W * .5 else 0, 0, W, ay - 3 if ay > H * .5 else H)
            got = trace(self.pic.im, x, y, box)
            if len(got) < 5:
                self.tell.setText("No curve was found there. Click right on the curve, or use Click points.")
                return
            self.pic.points = got
        self._refresh()

    def convert(self):
        """Function from picture pixels to values, or None."""
        try:
            v = {k: float(e.text().replace(",", ".").replace("\u2212", "-")) for k, e in self.val.items()}
            m = self.pic.marks
            if self.lx.isChecked():
                v["X1"], v["X2"] = math.log10(v["X1"]), math.log10(v["X2"])
            if self.ly.isChecked():
                v["Y1"], v["Y2"] = math.log10(v["Y1"]), math.log10(v["Y2"])
            # both axes together, so a slightly turned scan is still right
            ux, uy = np.subtract(m["X2"], m["X1"]), np.subtract(m["Y2"], m["Y1"])
            A = np.array([ux, uy], float).T
            if abs(np.linalg.det(A)) < 1 or v["X1"] == v["X2"] or v["Y1"] == v["Y2"]:
                return None
            I = np.linalg.inv(A)
        except (ValueError, KeyError):
            return None

        def f(p):
            sx = (I @ np.subtract(p, m["X1"]))[0]
            sy = (I @ np.subtract(p, m["Y1"]))[1]
            x, y = v["X1"] + sx * (v["X2"] - v["X1"]), v["Y1"] + sy * (v["Y2"] - v["Y1"])
            return 10 ** x if self.lx.isChecked() else x, 10 ** y if self.ly.isChecked() else y
        return f

    def data(self):
        f = self.convert()
        return [f(p) for p in self.pic.points] if f else []

    def _refresh(self):
        s = self._step()
        f = self.convert()
        self.tell.setText(s[1] + ", then type its value." if s else "Type the four axis values." if not f else
                          "Click on a curve to trace it by its color." if self.mode == "trace" else "Click each data point.")
        d = self.data()
        self.t.setRowCount(len(d))
        for i, r in enumerate(d):
            for j, q in enumerate(r):
                self.t.setItem(i, j, QTableWidgetItem("%.6g" % q))
        self.b_copy.setEnabled(bool(d))
        self.b_save.setEnabled(bool(d))
        self.pic.update()

    def _rows(self):
        return [["x", "y"]] + [["%.8g" % q for q in r] for r in self.data()]

    def _copy(self):
        QGuiApplication.clipboard().setText(to_text(self._rows()))
        self.tell.setText("Copied %d points." % len(self.pic.points))

    def _save(self):
        f, _ = QFileDialog.getSaveFileName(self, "Save data", self.last_dir + "/graph data.csv", "CSV (*.csv)")
        if f:
            with open(f, "w", encoding="utf-8", newline="") as fh:
                fh.write(to_text(self._rows(), ","))
            self.tell.setText("Saved %d points." % len(self.pic.points))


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
