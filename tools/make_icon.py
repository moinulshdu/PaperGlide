"""Draws the PaperGlide icon in every size and format. Run: python tools/make_icon.py"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QByteArray, QRectF
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PIL import Image

app = QGuiApplication(sys.argv)
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "paperglide", "assets")
bar = lambda x, y, w, c="#B9C5CB", h=20: '<rect x="%d" y="%d" width="%d" height="%d" rx="%g" fill="%s"/>' % (x, y, w, h, h / 2, c)
INK = "#0B4F55"
BIG = ('<rect x="176" y="84" width="232" height="308" rx="26" fill="#7CC3C7"/><path d="M130 112h162l70 70v220a26 26 0 0 1-26 26H130a26 26 0 0 1-26-26V138a26 26 0 0 1 26-26z" fill="#fff"/>'
       '<path d="M292 112l70 70h-48a22 22 0 0 1-22-22z" fill="#C9E4E6"/>' + bar(138, 178, 110) + '<path d="M236 222h100v92h-70v46H130v-92h106z" fill="#FFD23F"/>' + bar(138, 235, 82) +
       bar(250, 235, 72, INK) + bar(138, 281, 184, INK) + bar(138, 327, 114, INK) + bar(282, 327, 40) + bar(138, 380, 130))
SMALL = ('<path d="M120 84h190l92 92v232a28 28 0 0 1-28 28H120a28 28 0 0 1-28-28V112a28 28 0 0 1 28-28z" fill="#fff"/><path d="M250 180h112v72h-50v84H132v-84h118z" fill="#FFC21A"/>' +
         bar(132, 196, 86, "#6B8790", 42) + bar(132, 366, 160, "#6B8790", 34))


def svg(small=False):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#17868D"/>'
            '<stop offset="1" stop-color="#084A52"/></linearGradient></defs><rect x="24" y="24" width="464" height="464" rx="108" fill="url(#g)"/>%s</svg>' % (SMALL if small else BIG))


def draw(px):
    im = QImage(px, px, QImage.Format.Format_RGBA8888)
    im.fill(0)
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg(px <= 40).encode())).render(p, QRectF(0, 0, px, px))
    p.end()
    return Image.frombytes("RGBA", (px, px), bytes(im.constBits())).copy()


pics = {s: draw(s) for s in (16, 20, 24, 32, 40, 48, 64, 96, 128, 256, 512, 1024)}
open(os.path.join(OUT, "icon.svg"), "w").write(svg())
pics[1024].save(os.path.join(OUT, "icon.png"))
ico = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
pics[256].save(os.path.join(OUT, "icon.ico"), sizes=[(s, s) for s in ico], append_images=[pics[s] for s in ico[:-1]])
pics[1024].save(os.path.join(OUT, "icon.icns"), append_images=[pics[s] for s in (32, 64, 128, 256, 512)])
print("icons written to", OUT)
