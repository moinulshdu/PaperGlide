"""Typed text on a page: the same layout on screen and in the saved PDF."""
from __future__ import annotations

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import QAbstractTextDocumentLayout, QColor, QFont, QPageSize, QPainter, QPalette, QPdfWriter, QTextDocument, QTextOption

PAD = 2.0


def document(text, size, width=None):
    """A text document measured in points (1 unit = 1/72 inch)."""
    doc = QTextDocument()
    f = QFont("Inter")
    f.setPixelSize(100)
    f.setPointSizeF(size)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    doc.setDefaultFont(f)
    doc.setDocumentMargin(PAD)
    doc.setUseDesignMetrics(True)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapMode.WordWrap if width else QTextOption.WrapMode.NoWrap)
    doc.setDefaultTextOption(opt)
    doc.setPlainText(text)
    return doc


def _device(dpi):
    """A paint device where one point is one unit."""
    from PySide6.QtGui import QImage
    im = QImage(4, 4, QImage.Format.Format_ARGB32_Premultiplied)
    im.setDotsPerMeterX(round(dpi / .0254))
    im.setDotsPerMeterY(round(dpi / .0254))
    return im


_DEV = None


def layout(text, size, width=None):
    global _DEV
    if _DEV is None:
        _DEV = _device(72)
    doc = document(text, size, width)
    doc.documentLayout().setPaintDevice(_DEV)
    doc.setTextWidth(width if width else -1)
    return doc


def measure(text, size, width=None):
    s = layout(text, size, width).size()
    return max(12.0, s.width()), max(size * 1.2, s.height())


def paint(p: QPainter, a, rect: QRectF, scale, color=None):
    """Draw at rect.topLeft with scale pixels per point."""
    doc = layout(a["text"], a.get("size", 12), a["rect"][2] - a["rect"][0] + .5)
    p.save()
    p.translate(rect.topLeft())
    p.scale(scale, scale)
    ctx = QAbstractTextDocumentLayout.PaintContext()
    ctx.palette.setColor(QPalette.ColorRole.Text, QColor(color or a["color"]))
    doc.documentLayout().draw(p, ctx)
    p.restore()


def text_pdf(a, W, H) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    w = QPdfWriter(buf)
    w.setResolution(720)
    w.setPageSize(QPageSize(QSizeF(W, H), QPageSize.Unit.Point, "", QPageSize.SizeMatchPolicy.ExactMatch))
    w.setPageMargins(QMarginsF(0, 0, 0, 0))
    p = QPainter(w)
    paint(p, a, QRectF(0, 0, W * 10, H * 10), 10)
    p.end()
    buf.close()
    return bytes(ba)
