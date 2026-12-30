"""Typed text on a page: the same layout on screen and in the saved PDF."""
from __future__ import annotations

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import QAbstractTextDocumentLayout, QColor, QFont, QPageSize, QPainter, QPalette, QPdfWriter, QTextDocument, QTextOption

PAD = 2.0
# name in the lists: (font that comes with PaperGlide and has the same letter widths, names in a PDF: plain, bold, italic, both)
FONTS = {"Helvetica": ("Liberation Sans", ("Helv", "HeBo", "HeOb", "HeBO")), "Times": ("Liberation Serif", ("TiRo", "TiBo", "TiIt", "TiBI")),
         "Courier": ("Liberation Mono", ("Cour", "CoBo", "CoOb", "CoBO")), "Inter": ("Inter", ("Helv", "HeBo", "HeOb", "HeBO"))}
ALIGN = {"left": Qt.AlignmentFlag.AlignLeft, "center": Qt.AlignmentFlag.AlignHCenter, "right": Qt.AlignmentFlag.AlignRight}
STYLE = ("font", "bold", "italic", "align", "size")


def family(name):
    return FONTS.get(name, FONTS["Inter"])[0]


def style(a):
    """What decides the shape of the letters. Text from before 1.6.1 has no font: it was Inter."""
    return dict(font=a.get("font") or "Inter", bold=bool(a.get("bold")), italic=bool(a.get("italic")), align=a.get("align") or "left", size=float(a.get("size", 12)))


def pdf_font(a):
    s = style(a)
    return FONTS.get(s["font"], FONTS["Inter"])[1][s["bold"] + 2 * s["italic"]]


def qfont(s):
    f = QFont(family(s["font"]))
    f.setBold(s["bold"])
    f.setItalic(s["italic"])
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def document(text, s, width=None):
    """A text document measured in points (1 unit = 1/72 inch). s: what style() gives."""
    doc = QTextDocument()
    f = qfont(s)
    f.setPixelSize(100)
    f.setPointSizeF(s["size"])
    doc.setDefaultFont(f)
    doc.setDocumentMargin(PAD)
    doc.setUseDesignMetrics(True)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere if width else QTextOption.WrapMode.NoWrap)
    opt.setAlignment(ALIGN.get(s["align"], ALIGN["left"]))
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


def layout(text, s, width=None):
    global _DEV
    if _DEV is None:
        _DEV = _device(72)
    doc = document(text, s, width)
    doc.documentLayout().setPaintDevice(_DEV)
    doc.setTextWidth(width if width else -1)
    return doc


def measure(text, a, width=None):
    """-> (width, height) of the text of a box; a: the box or its style"""
    s = style(a)
    z = layout(text, s, width).size()
    return max(12.0, z.width()), max(s["size"] * 1.2, z.height())


def fitted(a, **kw):
    """The rectangle of a text box after a change: as wide as it was, and high enough for its text."""
    b = dict(a, **kw)
    x0, y0, x1, _ = b["rect"]
    w = x1 - x0
    if not b.get("fixed"):                                       # never made wider or narrower by hand: as wide as its longest line
        w = measure(b["text"], b)[0] + 1
        if b.get("room"):
            w = min(w, b["room"])
    return (x0, y0, x0 + w, y0 + max(measure(b["text"], b, w)[1], b.get("tall") or 0))


def paint(p: QPainter, a, rect: QRectF, scale, color=None):
    """Draw at rect.topLeft with scale pixels per point."""
    if a.get("fill"):
        p.fillRect(rect, QColor(a["fill"]))
    doc = layout(a["text"], style(a), a["rect"][2] - a["rect"][0] + .5)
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
