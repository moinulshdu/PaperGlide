"""Clicking a citation opens a small card with the reference, without leaving the page."""
from __future__ import annotations

import re
import urllib.parse

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import textlayout as T
from .analysis import DOI

UNIT = {"cm", "mm", "nm", "km", "um", "m", "s", "ms", "ns", "ps", "fs", "g", "kg", "mg", "l", "ml", "mol", "mmol", "h", "min", "k", "ev", "mev", "kev", "v", "a", "ma", "w", "mw", "j", "kj", "n", "pa", "kpa", "mpa",
        "gpa", "hz", "khz", "mhz", "ghz", "t", "c", "f", "torr", "bar", "kcal", "cal", "d", "r", "x", "y", "z", "chi", "log", "\u00e5", "\u03bcm", "\u00b5m", "\u03c7", "sin", "cos", "tan", "exp", "ln"}
GROUP = re.compile(r"\d{1,3}(?:\s*[-\u2013\u2212,]\s*\d{1,3})*")


def spread(t):
    """"3-5, 9" -> [3, 4, 5, 9]"""
    out = []
    for q in re.split(r"\s*,\s*", re.sub(r"[\u2013\u2212]", "-", t.strip(" []()"))):
        m = re.fullmatch(r"(\d{1,3})\s*-\s*(\d{1,3})", q)
        if m and 0 < int(m[2]) - int(m[1]) <= 40:
            out += range(int(m[1]), int(m[2]) + 1)
        elif q.isdigit():
            out.append(int(q))
    return list(dict.fromkeys(out))


def raised(pt):
    """[(first, end, text)] of small raised numbers that look like citations. Units, formulas, exponents and isotopes are left out."""
    out = []
    n = len(pt.chars)
    for ln in T.lines_of(pt):
        if ln.size <= 0:
            continue
        big = [k for k in range(ln.a, ln.b) if pt.box[k, 2] > pt.box[k, 0] and pt.size[k] > .85 * ln.size and pt.chars[k].isalpha()]
        if len(big) < 3:
            continue
        base = float(sorted(pt.box[k, 3] for k in big)[len(big) // 2])
        up = lambda k: pt.chars[k] in "0123456789,-\u2013\u2212 " and (pt.chars[k] == " " or pt.size[k] < .82 * ln.size and pt.box[k, 3] < base - .18 * ln.size)
        k = ln.a
        while k < ln.b:
            if not (pt.chars[k].isdigit() and up(k)):
                k += 1
                continue
            a = k
            while k < ln.b and up(k):
                k += 1
            b = k
            while b > a and pt.chars[b - 1] in " ,-\u2013\u2212":
                b -= 1
            t = pt.text[a:b]
            if not GROUP.fullmatch(t):
                continue
            before = re.search(r"[^\s]*$", pt.text[max(0, a - 24):a])[0]
            after = pt.text[b:b + 1] if b < n else ""
            if not before or after in "+\u207a" and after or after.isalpha() and after.islower() is False:
                continue
            w = re.sub(r"^[^\w\u00b5\u03bc\u00c5]+", "", before)
            last = before[-1]
            if last in ".,;:)]\"\u201d\u2019'":                         # behind a full stop or a bracket: always a citation, unless it is a formula
                if last in ")]" and re.search(r"[A-Z][a-z]?\d*[)\]]$", before) and len(t) == 1:
                    continue
            elif not last.isalpha() or w.lower() in UNIT or len(w) < 3 or re.search(r"\d", w) or re.fullmatch(r"(?:[A-Z][a-z]?)+", w) and len(w) <= 4:
                continue
            out.append((a, b, t))
    return out


def citations(pt):
    """[(first, end, [numbers])] of a page: [12], [3-6] and raised numbers"""
    out = [(m.start(), m.end(), spread(m[0])) for m in re.finditer(r"\[\s*\d{1,3}(?:\s*[-\u2013\u2212,]\s*\d{1,3})*\s*\]", pt.text)]
    return out + [(a, b, spread(t)) for a, b, t in raised(pt)]


def text_in(pt, rect):
    x0, y0, x1, y1 = pt.rect_in(tuple(rect))
    mx, my = (pt.box[:, 0] + pt.box[:, 2]) / 2, (pt.box[:, 1] + pt.box[:, 3]) / 2
    k = ((pt.box[:, 2] > pt.box[:, 0]) & (x0 <= mx) & (mx <= x1) & (y0 <= my) & (my <= y1)).nonzero()[0]
    return T.clean_text(pt, int(k.min()), int(k.max()) + 1) if len(k) else ""


def plain(t):
    return re.sub(r"[^a-z]", "", (t or "").lower())


def look_up(e, did, found):
    """On the engine thread. found: [(number, page, rect)] -> [dict(num, page, rect, text, url)]"""
    out = []
    for num, page, rect in found:
        t = " ".join(text_in(e.text(did, page), rect).split())
        m = re.search(r"\s[\[(]?%d[\])]?\.?\s+(?=[A-Z])" % (int(num) + 1), t)     # the box may hold the beginning of the next one
        if m and m.start() > 25 and (m[0].strip()[0] in "[(" or t.lstrip()[:1].isdigit()):
            t = t[:m.start()]
        url = ""
        for l in e.links(did, page):
            if l[4] == "uri" and str(l[5]).lower().startswith(("http://", "https://")) and rect[0] <= (l[0] + l[2]) / 2 <= rect[2] and rect[1] <= (l[1] + l[3]) / 2 <= rect[3]:
                if not url or "doi.org" in l[5]:
                    url = l[5]
        m = DOI.search(t)
        if m and "doi.org" not in url:
            url = "https://doi.org/" + urllib.parse.quote(m[0].rstrip(".,;)]"), safe="/().;:-_")
        out.append(dict(num=num, page=page, rect=rect, text=re.sub(r"^\W*\d{1,3}\W*\s*", "", t), url=url))
    return out


class CiteCard(QFrame):
    def __init__(self, win, view, refs, at):
        super().__init__(win, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint, objectName="popup")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAccessibleName("Reference")
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        inner = QWidget()
        inner.setObjectName("cards")
        v = QVBoxLayout(inner)
        v.setContentsMargins(14, 10, 14, 12)
        v.setSpacing(8)
        W = 470
        for k, r in enumerate(refs):
            if k:
                line = QFrame()
                line.setFixedHeight(1)
                line.setStyleSheet("background: rgba(130,145,155,.4);")
                v.addWidget(line)
            v.addWidget(QLabel("Reference %s" % r["num"], objectName="head"))
            q = QLabel(r["text"] or "The text of this reference could not be read.", wordWrap=True)
            q.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            q.setFixedWidth(W)
            v.addWidget(q)
            row = QHBoxLayout()
            row.setSpacing(6)
            mine = self._mine(r["text"])

            def b(text, fn, tip="", main=False):
                x = QPushButton(text, objectName="primary" if main else "")
                x.setToolTip(tip)
                x.setStyleSheet("padding: 5px 9px;")
                x.clicked.connect(lambda _=False: (self.close(), fn()))
                row.addWidget(x)
            if mine:
                b("Open my copy", lambda p=mine: win.open_files([p]), mine, True)
            if r["url"]:
                b("Open online", lambda u=r["url"]: win.open_link(u), r["url"])
            if r["text"]:
                b("Google Scholar", lambda t=r["text"]: win.open_link("https://scholar.google.com/scholar?q=" + urllib.parse.quote(t[:220])), "Searches for this reference in your browser")
                b("Copy", lambda t=r["text"]: (QGuiApplication.clipboard().setText(t), win.toast.say("The reference is copied.")))
            b("Go there", lambda r=r: view.show_rect(r["page"], r["rect"]), "Jumps to the reference list. The Back button returns to this place.")
            row.addStretch()
            v.addLayout(row)
        inner.adjustSize()
        s = QScrollArea(widgetResizable=True)
        s.setFrameShape(QFrame.Shape.NoFrame)
        s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        s.setWidget(inner)
        s.setStyleSheet("QScrollArea, #cards { background: transparent; }")
        lay.addWidget(s)
        scr = (QApplication.screenAt(at) or QGuiApplication.primaryScreen()).availableGeometry()
        h = min(inner.sizeHint().height() + 12, int(scr.height() * .55))
        self.setFixedSize(max(W + 46, inner.sizeHint().width() + 24), h)
        x = min(max(scr.left() + 6, at.x() - self.width() // 2), scr.right() - self.width() - 6)
        y = at.y() + 18 if at.y() + 18 + h < scr.bottom() else max(scr.top() + 6, at.y() - h - 14)
        self.move(QPoint(int(x), int(y)))

    def _mine(self, text):
        """The same paper among the PDFs that PaperGlide knows."""
        import os
        t = plain(text)
        for r in self.win.papers.recs.values():
            n = plain(r.get("title"))
            if len(n) >= 20 and n in t and os.path.isfile(r.get("path", "")) and not (self.win.doc and os.path.normcase(r["path"]) == os.path.normcase(self.win.doc.path)):
                return r["path"]
        return None
