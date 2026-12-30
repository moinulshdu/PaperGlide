"""The page view: smooth scrolling, selecting, marking up and jumping."""
from __future__ import annotations

import math
import re

import numpy as np
from PySide6.QtCore import QElapsedTimer, QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetricsF, QKeySequence, QPainter, QPainterPath, QPen, QTextCursor, QTextOption
from PySide6.QtWidgets import (QAbstractScrollArea, QApplication, QComboBox, QFrame, QHBoxLayout, QLineEdit, QPlainTextEdit, QPushButton,
                               QTextEdit, QToolButton, QWidget)

from . import engine as E
from . import equation, icons, paint, textbox
from . import textlayout as T
from .analysis import mentions
from .eqbox import EquationBox
from .theme import PAGE, THEMES

GAP = 14
MAXPIX = 7_000_000                       # a page picture larger than this is drawn only where it is visible
MARKS = ("highlight", "underline", "squiggly", "strike")
SHAPES = ("rect", "ellipse", "line", "arrow")
DRAGS = SHAPES + ("measure", "scale")
RECTS = ("snaprect", "graph", "table")


class PageView(QAbstractScrollArea):
    pageChanged = Signal(int)
    zoomChanged = Signal(float)
    historyChanged = Signal()
    activated = Signal()
    selectionDone = Signal()             # text was selected with the mouse
    annotPicked = Signal(object)         # markup clicked (id or None)
    rectPicked = Signal(str, int, tuple)
    lineDrawn = Signal(str, int, tuple, tuple)
    openLink = Signal(str)
    jumpOther = Signal(int, float)       # Ctrl+click: open a target in the other view
    scrolledBy = Signal(float)
    toolDone = Signal()
    cited = Signal(object, object)       # [(number, page, rect)] of a citation that was clicked, and where on the screen
    editing = Signal(object)             # the TextEditor that is open, or None
    readRange = Signal()                 # Shift+click while marking what was read
    goOn = Signal()                      # the sign "you stopped here" was clicked
    message = Signal(str)

    def __init__(self, eng, cache, settings, parent=None):
        super().__init__(parent)
        self.eng, self.cache, self.set = eng, cache, settings
        self.doc = None
        self.zoom, self.fit = 1.0, settings.get("zoom", "auto")
        self.tops = np.zeros(1)
        self.tool = "select"
        self.sel = None                  # ((page, char), (page, char)) in reading order after a drag
        self.anchor = None
        self.active_annot = None
        self.drag = None
        self.search, self.search_now, self.search_rx = {}, None, None      # page -> [(a, b)]
        self.speak = None                # (page, a, b) being read aloud
        self.reads = None                # (document, page) -> what was read there; None: not shown
        self.flow = None                 # (document, page) -> the sentences of normal text
        self.last_read = None            # (document id, page, character) of the last mark
        self.ears = None                 # (document, page) -> what was heard there; None: not shown
        self.stopped = None              # document -> (page, character) where listening stopped, or None
        self._ear_cache = {}
        self.changes = None              # {page: [(rects, kind, number)]} while two versions are compared
        self.change_now = -1
        self.flash = None
        self.back, self.fwd = [], []
        self.pending_image = None        # signature waiting to be placed
        self.states = {}                 # document id -> reading position
        self._jobs = {}
        self._detail = None              # (key, QRectF in points, QImage) sharp part at high zoom
        self._detail_job = None
        self._last_page = -1
        self._editor = None
        self.unfinished = ""                                     # an equation that was not complete when its box was closed
        self._pop = None
        self._hover = None
        self._sync = False
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAcceptDrops(False)
        self.viewport().setMouseTracking(True)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.viewport().grabGesture(Qt.GestureType.PinchGesture)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("PDF pages")
        self.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.horizontalScrollBar().valueChanged.connect(lambda: self._scrolled())
        self._target = None
        self._clock = QElapsedTimer()
        self._anim = QTimer(self, interval=8, timerType=Qt.TimerType.PreciseTimer)
        self._anim.timeout.connect(self._animate)
        self._settle = QTimer(self, singleShot=True, interval=90)
        self._settle.timeout.connect(self.request)
        self._hover_timer = QTimer(self, singleShot=True, interval=380)
        self._hover_timer.timeout.connect(self._show_preview)
        self._auto = QTimer(self, interval=30)
        self._auto.timeout.connect(self._autoscroll)
        self.b_back = QPushButton(self.viewport(), objectName="back")
        self.b_top = QPushButton("Top", self.viewport(), objectName="float")
        self.b_top.setToolTip("Go to the first page (Home)")
        self.b_back.clicked.connect(self.go_back)
        self.b_top.clicked.connect(lambda: self.jump(0, 0))
        for b in (self.b_back, self.b_top):
            b.setCursor(Qt.CursorShape.ArrowCursor)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.hide()
        self.apply_theme()

    # ------------------------------------------------------------ look
    @property
    def theme(self):
        return self.set["theme"]

    @property
    def night(self):
        return self.set["theme"] == "night"

    def apply_theme(self):
        t = THEMES[self.theme]
        self.b_back.setIcon(icons.icon("back", t["accentink"]))
        self.b_top.setIcon(icons.icon("up", t["ink"]))
        self._detail = None
        self.viewport().update()
        self.request()

    # ------------------------------------------------------------ document
    def set_document(self, doc):
        if self._editor:
            self._editor.commit()
        if self.doc is not None:
            if self.doc.ready:
                self.states[self.doc.id] = self.state()
            try:
                self.doc.loaded.disconnect(self._loaded)
                self.doc.failed.disconnect(self._update)
                self.doc.changed.disconnect(self._update)
                self.doc.textReady.disconnect(self._text_ready)
                self.doc.pagesChanged.disconnect(self._pages_changed)
            except (RuntimeError, TypeError):
                pass
        self._stop_anim()
        self._cancel_jobs()
        self.hide_preview()
        self.doc = doc
        self.sel = self.anchor = self.drag = self.speak = self.flash = self._detail = None
        self.pick(None)
        self.search, self.search_now = {}, None
        self.back, self.fwd = [], []
        self._last_page = -1
        self._hover = None
        if doc is not None:
            doc.loaded.connect(self._loaded)
            doc.failed.connect(self._update)
            doc.changed.connect(self._update)
            doc.textReady.connect(self._text_ready)
            doc.pagesChanged.connect(self._pages_changed)
            if doc.ready:
                self._loaded()
            else:
                doc.load(doc.password)
        self._buttons()
        self.viewport().update()

    def state(self):
        p, y = self.position()
        return dict(page=p, y=y, zoom=self.zoom, fit=self.fit, x=self.horizontalScrollBar().value(), back=list(self.back))

    def _loaded(self):
        st = self.states.get(self.doc.id) or self.set["positions"].get(self.doc.path)
        self.layout_pages(False)
        if st:
            self.fit = st.get("fit") if st.get("fit") in ("auto", "width", "page", None) else "auto"
            self.zoom = float(st.get("zoom") or 1)
            self.back = [tuple(b) for b in st.get("back", [])]
            self._apply_fit()
            self.layout_pages(False)
            self.goto(min(int(st.get("page", 0)), self.doc.n - 1), float(st.get("y", 0)))
            self.horizontalScrollBar().setValue(int(st.get("x", 0)))
        else:
            self.fit = self.set["zoom"] if self.set["zoom"] in ("auto", "width", "page") else "auto"
            self._apply_fit()
            self.layout_pages(False)
            self.goto(0, 0)
        self._scrolled()
        self._buttons()

    def _pages_changed(self):
        p, y = self.position()
        self.sel = None
        self._detail = None
        self._cancel_jobs()
        self._apply_fit()
        self.layout_pages(False)
        self.goto(min(p, max(0, self.doc.n - 1)), y)
        self._last_page = -1
        self._scrolled()

    def _update(self, *_):
        if self.active_annot and self.doc and not self.doc.get(self.active_annot):
            self.pick(None)
        self.viewport().update()

    def _text_ready(self, i):
        if self.drag and self.drag[0] == "sel" and i == self.drag[1]:
            pass
        self.viewport().update()

    # ------------------------------------------------------------ geometry
    def layout_pages(self, keep=True):
        if self.doc is None or not self.doc.ready:
            for b in (self.verticalScrollBar(), self.horizontalScrollBar()):
                b.setRange(0, 0)
            return
        pos = self.position() if keep else None
        s = self.doc.sizes * self.zoom
        self.tops = np.concatenate([[GAP], GAP + np.cumsum(s[:, 1] + GAP)])
        vw, vh = self.viewport().width(), self.viewport().height()
        total, wide = self.tops[-1], s[:, 0].max() + 2 * GAP
        v, h = self.verticalScrollBar(), self.horizontalScrollBar()
        v.setRange(0, max(0, int(total - vh)))
        v.setPageStep(vh)
        v.setSingleStep(48)
        h.setRange(0, max(0, int(wide - vw)))
        h.setPageStep(vw)
        if pos:
            self.goto(*pos)

    def page_x(self, i):
        w = self.doc.sizes[i, 0] * self.zoom
        wide = self.doc.sizes[:, 0].max() * self.zoom + 2 * GAP
        vw = self.viewport().width()
        base = (max(wide, vw) - w) / 2
        return base - self.horizontalScrollBar().value()

    def page_y(self, i):
        return self.tops[i] - self.verticalScrollBar().value()

    def visible(self, margin=0):
        if self.doc is None or not self.doc.ready or not self.doc.n:
            return range(0)
        y = self.verticalScrollBar().value()
        a = int(np.searchsorted(self.tops, y - margin, "right")) - 1
        b = int(np.searchsorted(self.tops, y + self.viewport().height() + margin, "left"))
        return range(max(0, a), min(self.doc.n, max(b, 1)))

    def position(self):
        """(page, height in points) at the top of the window."""
        if self.doc is None or not self.doc.ready or not self.doc.n:
            return 0, 0.0
        y = self.verticalScrollBar().value() + GAP
        i = int(np.clip(np.searchsorted(self.tops, y, "right") - 1, 0, self.doc.n - 1))
        return i, float((y - self.tops[i]) / self.zoom)

    def current(self):
        """The page that fills most of the window."""
        vis = self.visible()
        if not len(vis):
            return 0
        h = self.viewport().height()
        return max(vis, key=lambda i: min(h, self.page_y(i) + self.doc.sizes[i, 1] * self.zoom) - max(0, self.page_y(i)))

    def goto(self, page, y=0.0):
        self._stop_anim()
        if self.doc and self.doc.ready and 0 <= page < self.doc.n:
            self.verticalScrollBar().setValue(int(round(self.tops[page] + y * self.zoom - GAP)))

    def to_page(self, pos):
        """Window position -> (page, x, y) in points (nearest page)."""
        if self.doc is None or not self.doc.ready or not self.doc.n:
            return None
        y = pos.y() + self.verticalScrollBar().value()
        i = int(np.clip(np.searchsorted(self.tops, y, "right") - 1, 0, self.doc.n - 1))
        if i + 1 < self.doc.n and y > self.tops[i] + self.doc.sizes[i, 1] * self.zoom + GAP / 2:
            i += 1
        return i, (pos.x() - self.page_x(i)) / self.zoom, (y - self.tops[i]) / self.zoom

    def on_page(self, hit):
        return hit is not None and 0 <= hit[1] <= self.doc.sizes[hit[0], 0] and 0 <= hit[2] <= self.doc.sizes[hit[0], 1]

    def screen_rect(self, i, r):
        x, y, z = self.page_x(i), self.page_y(i), self.zoom
        return QRectF(x + r[0] * z, y + r[1] * z, (r[2] - r[0]) * z, (r[3] - r[1]) * z)

    # ------------------------------------------------------------ zoom
    def set_zoom(self, z, at=None):
        if self.doc is None or not self.doc.ready:
            return
        z = float(np.clip(z, .1, 16))
        at = at if at is not None else QPointF(self.viewport().width() / 2, self.viewport().height() / 3)
        hit = self.to_page(at)
        self._stop_anim()
        self.zoom, self.fit = z, None
        self.layout_pages(False)
        if hit:
            i, x, y = hit
            self.verticalScrollBar().setValue(int(self.tops[i] + y * z - at.y()))
            wide = self.doc.sizes[:, 0].max() * z + 2 * GAP
            base = (max(wide, self.viewport().width()) - self.doc.sizes[i, 0] * z) / 2
            self.horizontalScrollBar().setValue(int(base + x * z - at.x()))
        self.zoomChanged.emit(z)
        self.viewport().update()
        self._settle.start()

    def set_fit(self, mode):
        if self.doc is None or not self.doc.ready:
            self.fit = mode
            return
        if mode == "column":
            return self.fit_column()
        pos = self.position()
        self.fit = mode
        if mode in ("width", "page"):
            self.set["zoom"] = mode
        self._apply_fit()
        self.layout_pages(False)
        self.goto(*pos) if mode == "width" else self.goto(self.current() if pos[1] > 5 else pos[0], 0)
        self.viewport().update()
        self._settle.start()

    def _apply_fit(self):
        if self.doc is None or not self.doc.ready or self.fit not in ("auto", "width", "page"):
            self.zoomChanged.emit(self.zoom)
            return
        vw = self.viewport().width() - 2 * GAP
        vh = self.viewport().height() - 2 * GAP
        w = np.sort(self.doc.sizes[:, 0])[int(.9 * (self.doc.n - 1))]
        z = vw / w
        if self.fit == "page":
            z = min(z, vh / self.doc.sizes[min(self.current(), self.doc.n - 1), 1])
        self.zoom = float(np.clip(z, .1, {"page": 6, "auto": 1.5}.get(self.fit, 4)))
        self.zoomChanged.emit(self.zoom)

    def fit_column(self, x=None):
        i = self.current()
        pt = self.doc.text(i, E.P_VISIBLE)
        if pt is None:
            QTimer.singleShot(60, lambda: self.fit_column(x))
            return
        at = self.to_page(QPointF(self.viewport().width() * .3, self.viewport().height() * .4))
        px = x if x is not None else (at[1] if at else pt.w * .3)
        y = at[2] if at and at[0] == i else pt.h * .4
        x0, x1 = T.column_at(pt, px, y)
        z = (self.viewport().width() - 26) / max(60, x1 - x0 + 8)
        pg, top = self.position()
        self.zoom, self.fit = float(np.clip(z, .2, 8)), None
        self.layout_pages(False)
        self.goto(pg, top)
        wide = self.doc.sizes[:, 0].max() * self.zoom + 2 * GAP
        base = (max(wide, self.viewport().width()) - self.doc.sizes[i, 0] * self.zoom) / 2
        self.horizontalScrollBar().setValue(int(base + (x0 - 4) * self.zoom - 10))
        self.zoomChanged.emit(self.zoom)
        self.viewport().update()
        self._settle.start()

    # ------------------------------------------------------------ jumps
    def jump(self, page, y=0.0, record=True, flash=None):
        """Go somewhere and remember where from."""
        if self.doc is None or not self.doc.ready:
            return
        page = max(0, min(page, self.doc.n - 1))
        here = self.position()
        if record:
            self.back.append((here[0], here[1], self.current()))
            self.back = self.back[-60:]
            self.fwd = []
        self.goto(page, max(0.0, y))
        if flash:
            self.flash = (page, flash)
            QTimer.singleShot(1500, self._unflash)
        self.hide_preview()
        self._buttons()
        self.historyChanged.emit()

    def _unflash(self):
        self.flash = None
        self.viewport().update()

    def set_search(self, rx):
        self.search_rx, self.search, self.search_now = rx, {}, None
        self.viewport().update()

    def show_hit(self, page, nth):
        """Scroll to the nth match on a page."""
        def go(tx):
            pt = tx[page]
            m = [q.span() for q in self.search_rx.finditer(pt.text)] if self.search_rx else []
            self.search[page] = m
            if m:
                k = min(nth, len(m) - 1)
                self.search_now = (page, k)
                r = T.sel_rects(pt, *m[k])
                if r:
                    q = self.screen_rect(page, r[0])
                    if q.top() < 30 or q.bottom() > self.viewport().height() - 70 or page not in self.visible():
                        self.show_rect(page, r[0], record=not self.back or self.back[-1][2] != self.current())
                        self.flash = None
            self.viewport().update()
        self.with_texts([page], go)

    def go_back(self):
        if self.back:
            p = self.position()
            self.fwd.append((p[0], p[1], self.current()))
            page, y, _ = self.back.pop()
            self.goto(page, y)
            self._buttons()
            self.historyChanged.emit()

    def go_forward(self):
        if self.fwd:
            p = self.position()
            self.back.append((p[0], p[1], self.current()))
            page, y, _ = self.fwd.pop()
            self.goto(page, y)
            self._buttons()
            self.historyChanged.emit()

    def show_rect(self, page, rect, record=True):
        """Bring a box into view, about a quarter from the top."""
        y = rect[1] - .22 * self.viewport().height() / self.zoom
        self.jump(page, y, record, flash=rect)
        if self.horizontalScrollBar().maximum():
            r = self.screen_rect(page, rect)
            if r.left() < 0 or r.right() > self.viewport().width():
                self.horizontalScrollBar().setValue(int(self.horizontalScrollBar().value() + r.left() - 30))

    def _buttons(self):
        on = self.doc is not None and self.doc.ready
        self.b_top.setVisible(on and self.verticalScrollBar().value() > 40)
        if on and self.back:
            self.b_back.setText("Back to page %d" % (self.back[-1][2] + 1))
            self.b_back.setToolTip("Return to where you were (Alt+Left)")
            self.b_back.setVisible(True)
        else:
            self.b_back.setVisible(False)
        w, h = self.viewport().width(), self.viewport().height()
        x = w - 16
        for b in (self.b_top, self.b_back):
            b.adjustSize()
            if not b.isHidden():
                x -= b.width()
                b.move(x, h - b.height() - 14)
                x -= 10
                b.raise_()

    # ------------------------------------------------------------ scrolling
    def _scrolled(self, *_):
        self.viewport().update()
        self._reposition()
        if self.doc is None or not self.doc.ready:
            return
        c = self.current()
        if c != self._last_page:
            self._last_page = c
            self.pageChanged.emit(c)
        self._buttons()
        self.request()

    def scroll_by(self, dy):
        v = self.verticalScrollBar()
        v.setValue(v.value() + round(dy))

    def _animate(self):
        v = self.verticalScrollBar()
        dt = min(.05, self._clock.restart() / 1000)
        d = self._target - self._pos
        self._pos += d * (1 - math.exp(-dt * 16))
        if abs(d) < .6:
            self._pos = self._target
            self._stop_anim()
        old = v.value()
        v.setValue(round(self._pos))
        if v.value() != old:
            self.scrolledBy.emit(v.value() - old)

    def _stop_anim(self):
        self._anim.stop()
        self._target = None

    def smooth_to(self, y):
        v = self.verticalScrollBar()
        y = max(0, min(v.maximum(), y))
        if self._target is None:
            self._pos = float(v.value())
            self._clock.start()
        self._target = float(y)
        self._anim.start()

    def wheelEvent(self, e):
        if self.doc is None:
            return
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            d = e.angleDelta().y() or e.pixelDelta().y()
            self.set_zoom(self.zoom * 1.0016 ** d, e.position())
            return
        px, an = e.pixelDelta(), e.angleDelta()
        if e.modifiers() & Qt.KeyboardModifier.ShiftModifier and not an.x():
            px, an = QPoint(px.y(), 0), QPoint(an.y(), 0)
        v = self.verticalScrollBar()
        if not px.isNull() and e.phase() != Qt.ScrollPhase.NoScrollPhase:       # trackpad: follow the fingers exactly
            self._stop_anim()
            old = v.value()
            v.setValue(old - px.y())
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - px.x())
            if v.value() != old:
                self.scrolledBy.emit(v.value() - old)
        else:
            if an.x():
                self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - an.x())
            if an.y():
                base = self._target if self._target is not None else v.value()
                self.smooth_to(base - an.y() / 120 * 110)
        self.hide_preview()
        e.accept()

    def viewportEvent(self, e):
        if e.type() == QEvent.Type.Gesture:
            g = e.gesture(Qt.GestureType.PinchGesture)
            if g:
                self.set_zoom(self.zoom * g.scaleFactor(), QPointF(self.viewport().mapFromGlobal(g.centerPoint().toPoint())))
                return True
        if e.type() == QEvent.Type.NativeGesture and e.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            self.set_zoom(self.zoom * (1 + e.value()), e.position())
            return True
        if e.type() == QEvent.Type.Leave:
            self._hover_timer.stop()
            QTimer.singleShot(250, self._leave)
        return super().viewportEvent(e)

    def _leave(self):
        if self._pop and not self._pop.underMouse() and not self.viewport().underMouse():
            self.hide_preview()

    def resizeEvent(self, e):
        if self.doc and self.doc.ready:
            pos = self.position()
            self._apply_fit()
            self.layout_pages(False)
            self.goto(*pos)
            self._scrolled()
            self._settle.start()
        self._buttons()

    # ------------------------------------------------------------ drawing pages
    def _scale(self, i):
        """(pixels per point, whole page?) for page i."""
        dpr = self.devicePixelRatioF()
        s = self.zoom * dpr
        w, h = self.doc.sizes[i]
        if w * h * s * s > MAXPIX:
            return math.sqrt(MAXPIX / (w * h)) * .6, False
        return s, True

    def _key(self, i, s):
        return self.doc.id, i, round(s, 4), self.night, None, self.doc.version

    def request(self):
        """Ask for pictures of the pages on screen, then of their neighbours."""
        if self.doc is None or not self.doc.ready or not self.isVisible():
            return
        vis = list(self.visible())
        if not vis:
            return
        near = [i for i in (vis[-1] + 1, vis[0] - 1, vis[-1] + 2) if 0 <= i < self.doc.n]
        want = {}
        for k, i in enumerate(vis + near):
            s, _ = self._scale(i)
            key = self._key(i, s)
            if self.cache.get(key) is None:
                want[key] = (i, s, E.P_VISIBLE if k < len(vis) else E.P_NEAR)
        for key in [k for k in self._jobs if k not in want]:
            self._jobs.pop(key)[0].cancel()
        for key, (i, s, pr) in want.items():
            old = self._jobs.get(key)
            if old and old[1] <= pr:
                continue
            if old:
                old[0].cancel()
            self._jobs[key] = (self._render(key, i, s, pr), pr)
        for i in vis:
            self.doc.text(i)
        # the sharp part of a page at high zoom
        sharp = [i for i in vis if not self._scale(i)[1]]
        if sharp:
            self._request_detail(sharp)
        else:
            self._detail = None

    def _render(self, key, i, s, prio):
        did, night = self.doc.id, self.night

        def done(j):
            self._jobs.pop(key, None)
            if j.result is not None:
                self.cache.put(key, j.result)
                self.viewport().update()
        return self.eng.submit(lambda e, j: e.render(did, i, s, job=j, night=night), prio, done)

    def _request_detail(self, pages):
        dpr = self.devicePixelRatioF()
        parts = []
        for i in pages:
            r = self.screen_rect(i, (0, 0, *self.doc.sizes[i]))
            v = r.intersected(QRectF(self.viewport().rect()).adjusted(-60, -200, 60, 200))
            if v.isEmpty():
                continue
            z = self.zoom
            clip = tuple(round(q * z * dpr) / (z * dpr) for q in ((v.left() - r.left()) / z, (v.top() - r.top()) / z,
                                                                 (v.right() - r.left()) / z, (v.bottom() - r.top()) / z))
            parts.append((i, clip))
        key = (self.doc.id, self.doc.version, round(self.zoom, 4), self.night)
        if self._detail and self._detail[0] == key and all(any(i == q[0] and self._covers(q[1], i) for q in self._detail[1]) for i, _ in parts):
            return
        if self._detail_job:
            self._detail_job.cancel()
        did, night, s = self.doc.id, self.night, self.zoom * dpr

        def work(e, j):
            out = []
            for i, c in parts:
                im = e.render(did, i, s, c, job=j, night=night)
                if im is None:
                    return None
                out.append((i, c, im))
            return out

        def done(j):
            self._detail_job = None
            if j.result:
                self._detail = (key, j.result)
                self.viewport().update()
        self._detail_job = self.eng.submit(work, E.P_VISIBLE + 1, done)

    def _covers(self, c, i):
        r = self.screen_rect(i, (0, 0, *self.doc.sizes[i])).intersected(QRectF(self.viewport().rect()))
        return r.isEmpty() or self.screen_rect(i, c).adjusted(-2, -2, 2, 2).contains(r)

    def _cancel_jobs(self):
        for j, _ in self._jobs.values():
            j.cancel()
        self._jobs.clear()
        if self._detail_job:
            self._detail_job.cancel()
            self._detail_job = None

    def redraw(self):
        self._detail = None
        self.request()
        self.viewport().update()

    def paintEvent(self, ev):
        p = QPainter(self.viewport())
        t = THEMES[self.theme]
        p.fillRect(ev.rect(), QColor(t["canvas"]))
        d = self.doc
        if d is None:
            return
        if not d.ready:
            p.setPen(QColor(t["soft"]))
            p.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, d.error or "Opening\u2026")
            return
        dpr = self.devicePixelRatioF()
        z = self.zoom
        area = QRectF(ev.rect())
        if self.doc.has_forms:
            for i in self.visible():
                if i not in d.fields:
                    d.page_fields(i)
        for i in self.visible():
            r = self.screen_rect(i, (0, 0, *d.sizes[i]))
            if not r.intersects(area):
                continue
            # whole pixels, so the picture is shown exactly as drawn
            r = QRectF(round(r.x() * dpr) / dpr, round(r.y() * dpr) / dpr, r.width(), r.height())
            p.fillRect(r.adjusted(-1, -1, 1, 1), QColor(t["line"]))
            s, whole = self._scale(i)
            im = self.cache.get(self._key(i, s))
            if im is not None and whole:
                p.drawImage(QRectF(r.x(), r.y(), im.width() / dpr, im.height() / dpr), im)
            else:
                im = im if im is not None else self.cache.best(d.id, i, self.night, s)
                if im is None:
                    p.fillRect(r, PAGE["night" if self.night else "light"])
                else:
                    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                    p.drawImage(r, im)
                if self._detail and self._detail[0] == (d.id, d.version, round(z, 4), self.night):
                    for q, c, im2 in self._detail[1]:
                        if q == i:
                            rr = QPointF(r.x() + c[0] * z, r.y() + c[1] * z)
                            p.drawImage(QRectF(rr.x(), rr.y(), im2.width() / dpr, im2.height() / dpr), im2)
            if self.theme == "sepia":
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
                p.fillRect(r, PAGE["sepia"])
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            p.save()
            p.setClipRect(r)
            self._overlays(p, i, r, t)
            p.restore()
        self._tool_overlay(p, t)

    def _overlays(self, p, i, r, t):
        d, z = self.doc, self.zoom
        B = lambda q: QRectF(r.x() + q[0] * z, r.y() + q[1] * z, (q[2] - q[0]) * z, (q[3] - q[1]) * z)
        mult = QPainter.CompositionMode.CompositionMode_Screen if self.night else QPainter.CompositionMode.CompositionMode_Multiply
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        items = d.on_page(i)
        for a in sorted(items, key=lambda a: a["kind"] != "highlight"):
            if self._editor and self._editor.aid == a["id"]:
                continue
            if self.drag and self.drag[0] == "move" and self.drag[1] == a["id"]:
                a = dict(a, **self.drag[4])
            paint.draw(p, a, r.x(), r.y(), z, self.night)
        if isinstance(self._editor, EquationBox) and self._editor.page == i:
            a = self._editor.item()                          # it grows on the page while one types
            if a:
                paint.draw(p, a, r.x(), r.y(), z, self.night)
        pt = d.texts.get(i)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        if pt is not None:
            if self.search_rx is not None:
                if i not in self.search:
                    self.search[i] = [m.span() for m in self.search_rx.finditer(pt.text)]
                p.setCompositionMode(mult)
                for k, (a, b) in enumerate(self.search[i]):
                    now = self.search_now == (i, k)
                    c = QColor("#7a4a00" if now else "#4a4000") if self.night else QColor("#ffb86b" if now else "#fff0a8")
                    for q in T.sel_rects(pt, a, b):
                        p.fillRect(B(q), c)
            if self.changes and i in self.changes:
                p.setCompositionMode(mult)
                for rs, kind, k in self.changes[i]:
                    c = {"added": ("#c3efcf", "#1f4d3a"), "removed": ("#ffc9c2", "#5c2620"), "changed": ("#ffe3a3", "#57430f")}[kind][self.night]
                    for q in rs:
                        p.fillRect(B(q), QColor(c))
                        if k == self.change_now:
                            p.fillRect(B((q[0], q[3], q[2], q[3] + 1.6)), QColor({"added": "#13754a", "removed": "#b42318", "changed": "#9a5b00"}[kind]))
            if self.ears is not None or self.reads is not None:
                self._draw_ears(p, i, pt, r, z)
            if self.speak and self.speak[0] == i:
                p.setCompositionMode(mult)
                box = self.speak[3] if len(self.speak) > 3 else None          # an equation is one piece
                for q in [(box[0] - 5, box[1] - 4, box[2] + 5, box[3] + 4)] if box else T.sel_rects(pt, self.speak[1], self.speak[2]):
                    p.fillRect(B(q), QColor("#1f4d3a" if self.night else "#c9f0d8"))
            s = self.selection_on(i, pt)
            if s:
                p.setCompositionMode(mult)
                path = QPainterPath()
                path.setFillRule(Qt.FillRule.WindingFill)
                for q in T.sel_rects(pt, *s):
                    path.addRect(B(q))
                p.fillPath(path, QColor("#24557f" if self.night else "#b9d9f7"))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.flash and self.flash[0] == i:
            p.setPen(QPen(QColor(t["accent"]), 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(B(self.flash[1]).adjusted(-4, -4, 4, 4), 6, 6)
        for m in d.measures:
            if m["page"] == i:
                self._draw_measure(p, m, r, t)
        a = d.get(self.active_annot) if self.active_annot else None
        if a and a["page"] == i:
            if self.drag and self.drag[0] == "move":
                a = dict(a, **self.drag[4])
            q = B(paint.bounds(a)).adjusted(-3, -3, 3, 3)
            p.setPen(QPen(QColor(t["accent"]), 1.5, Qt.PenStyle.SolidLine if a["kind"] in ("image", "text", "eq") else Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(q)
            p.setBrush(QColor(t["accent"]))
            p.setPen(Qt.PenStyle.NoPen)
            p.setPen(QPen(QColor(t["accent"]), 2))
            p.setBrush(QColor("#ffffff"))
            for hx, hy in self._handles(a, q):
                p.drawRect(QRectF(hx - 4, hy - 4, 8, 8))

    # ---- what was heard
    def _stop_rect(self, i, pt):
        """The small sign beside the line where listening stopped, in page points."""
        s = self.stopped(self.doc) if self.stopped and self.ears is not None else None
        if not s or s[0] != i:
            return None
        ln = next((q for q in T.lines_of(pt) if q.a <= s[1] < q.b), None) or next((q for q in T.lines_of(pt) if q.a >= s[1]), None)
        if ln is None:
            return None
        x, y = max(7.5, ln.x0 - 9), (ln.y0 + ln.y1) / 2
        return pt.rect_out((x - 6.5, y - 6.5, x + 6.5, y + 6.5))

    def _draw_ears(self, p, i, pt, r, z):
        from .papers import side_lines
        both = [f(self.doc, i) if f is not None else () for f in (self.ears, self.reads)]
        flow = self.flow(self.doc, i) if self.flow is not None and any(both) else None
        key = (self.doc.id, i, id(pt))
        sig = repr((both, flow and len(flow)))
        c = self._ear_cache.get(key)
        if c is None or c[0] != sig:
            if len(self._ear_cache) > 80:
                self._ear_cache.clear()
            c = self._ear_cache[key] = (sig, [side_lines(pt, l, flow, k) for k, l in enumerate(both)])
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        for l, color in zip(c[1], (QColor(95, 200, 195, 205), QColor(178, 150, 240, 215)) if self.night else (QColor(18, 144, 138, 185), QColor(122, 79, 201, 185))):
            p.setBrush(color)
            for q in l:
                p.drawRoundedRect(QRectF(r.x() + q[0] * z, r.y() + q[1] * z, max(1.6, (q[2] - q[0]) * z), max(1.6, (q[3] - q[1]) * z)), 1.2, 1.2)
        s = self._stop_rect(i, pt)
        if s:
            b = QRectF(r.x() + s[0] * z, r.y() + s[1] * z, (s[2] - s[0]) * z, (s[3] - s[1]) * z)
            if b.width() < 15:
                b = QRectF(b.center().x() - 7.5, b.center().y() - 7.5, 15, 15)
            p.setBrush(QColor("#0f766e"))
            p.drawEllipse(b)
            w = b.width() * .66
            p.drawPixmap(QRectF(b.center().x() - w / 2, b.center().y() - w / 2 - .3, w, w), icons.pixmap("phones", "#ffffff", 32), QRectF(0, 0, 64, 64))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)

    def on_stop(self, h):
        pt = self.doc.texts.get(h[0]) if self.doc is not None and self.on_page(h) else None
        s = self._stop_rect(h[0], pt) if pt is not None else None
        m = max(0, 9 / self.zoom - 6.5)
        return bool(s) and s[0] - m <= h[1] <= s[2] + m and s[1] - m <= h[2] <= s[3] + m

    @staticmethod
    def _corners(a, q):
        """Where the handles are, as shares of the box. A picture keeps its proportions, so it has corners only; so does a very small box."""
        l = [(0, 0), (1, 0), (0, 1), (1, 1)]
        if a["kind"] not in ("image", "eq"):
            l += ([(.5, 0), (.5, 1)] if q.width() > 44 else []) + ([(0, .5), (1, .5)] if q.height() > 44 or a["kind"] == "text" else [])
        return l

    def _handles(self, a, q):
        if a["kind"] in ("image", "eq", "rect", "ellipse", "text", "ink"):
            return [(q.left() + fx * q.width(), q.top() + fy * q.height()) for fx, fy in self._corners(a, q)]
        if a["kind"] in ("line", "arrow"):
            z, i = self.zoom, a["page"]
            return [(self.page_x(i) + x * z, self.page_y(i) + y * z) for x, y in a["points"]]
        return []

    def measure_text(self, page, a, b):
        L = math.dist(a, b)
        sc = self.doc.measure.get(page) or self.doc.measure.get("all")
        return "%.4g %s" % (L / sc[0], sc[1]) if sc else "%.1f mm on the page" % (L / 72 * 25.4)

    def _draw_measure(self, p, m, r, t):
        z = self.zoom
        a, b = (QPointF(r.x() + q[0] * z, r.y() + q[1] * z) for q in (m["a"], m["b"]))
        c = QColor("#ff8a5c" if self.night else "#c2410c")
        p.setPen(QPen(c, 2))
        p.drawLine(a, b)
        ang = math.atan2(b.y() - a.y(), b.x() - a.x()) + math.pi / 2
        dx = QPointF(6 * math.cos(ang), 6 * math.sin(ang))
        for q in (a, b):
            p.drawLine(q - dx, q + dx)
        self._label(p, (a + b) / 2 + QPointF(8, -8), self.measure_text(m["page"], m["a"], m["b"]))

    def _label(self, p, at, text):
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        w = QFontMetricsF(f).horizontalAdvance(text)
        q = QRectF(at.x(), at.y() - 20, w + 14, 20)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1b2430"))
        p.drawRoundedRect(q, 5, 5)
        p.setPen(QColor("#ffffff"))
        p.drawText(q, Qt.AlignmentFlag.AlignCenter, text)

    def _tool_overlay(self, p, t):
        g = self.drag
        if not g:
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if g[0] == "draw":
            a = self._drawing()
            if a:
                paint.draw(p, a, self.page_x(a["page"]), self.page_y(a["page"]), self.zoom, self.night)
        elif g[0] == "line":
            r = QRectF(self.page_x(g[1]), self.page_y(g[1]), 1, 1)
            self._draw_measure(p, dict(page=g[1], a=g[2], b=g[3]), r, t)
        elif g[0] == "rect":
            q = self.screen_rect(g[1], self._norm(g[2], g[3]))
            p.setPen(QPen(QColor(t["accent"]), 1.5, Qt.PenStyle.DashLine))
            c = QColor(t["accent"])
            c.setAlpha(28)
            p.setBrush(c)
            p.drawRect(q)

    @staticmethod
    def _norm(a, b):
        return min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])

    # ------------------------------------------------------------ selection
    def ordered(self):
        if not self.sel:
            return None
        a, b = self.sel
        return (a, b) if a <= b else (b, a)

    def selection_on(self, i, pt=None):
        s = self.ordered()
        if not s or not s[0][0] <= i <= s[1][0]:
            return None
        pt = pt or self.doc.texts.get(i)
        n = len(pt.chars) if pt else 0
        a = s[0][1] if i == s[0][0] else 0
        b = s[1][1] if i == s[1][0] else n
        return (a, b) if b > a else None

    def has_selection(self):
        s = self.ordered()
        return bool(s) and s[0] != s[1]

    def selected_pages(self):
        s = self.ordered()
        return range(s[0][0], s[1][0] + 1) if s and s[0] != s[1] else range(0)

    def with_texts(self, pages, fn):
        """Run fn({page: PageText}) when the characters of these pages are known."""
        have = {i: self.doc.text(i) for i in pages}
        if all(v is not None for v in have.values()):
            return fn(have)
        did = self.doc.id
        self.eng.submit(lambda e, j: {i: have[i] or e.text(did, i) for i in pages}, E.P_VISIBLE, lambda j: fn(j.result) if j.result else None)

    def selected_text(self, fn, join=True):
        s = self.ordered()

        def go(tx):
            out = []
            for i in sorted(tx):
                a = s[0][1] if i == s[0][0] else 0
                b = s[1][1] if i == s[1][0] else len(tx[i].chars)
                out.append(T.clean_text(tx[i], a, b, join))
            text = ""
            for q in out:
                if text and re.search(r"[A-Za-z]-$", text) and q[:1].islower():
                    text = text[:-1] + q
                else:
                    text += (" " if text and not re.search(r"[.!?:]$", text) else "\n" if text else "") + q
            fn(text)
        self.with_texts(self.selected_pages(), go)

    def selected_shape(self, fn):
        """fn([(page, rect, holes)]) for a picture that follows the selection."""
        s = self.ordered()

        def go(tx):
            out = []
            for i in sorted(tx):
                a = s[0][1] if i == s[0][0] else 0
                b = s[1][1] if i == s[1][0] else len(tx[i].chars)
                out += [(i, r, h) for r, h in T.shape_of(tx[i], a, b)]
            fn(out)
        self.with_texts(self.selected_pages(), go)

    def mark_selection(self, kind, color):
        if not self.has_selection():
            return
        s = self.ordered()

        def go(tx):
            new = []
            for i in sorted(tx):
                a = s[0][1] if i == s[0][0] else 0
                b = s[1][1] if i == s[1][0] else len(tx[i].chars)
                q = T.sel_rects(tx[i], a, b)
                if q:
                    new.append(dict(page=i, kind=kind, color=color, opacity=float(self.set["styles"]["mark"]["opacity"]), quads=q, quote=T.clean_text(tx[i], a, b)))
            if new:
                self.doc.add(*new)
            self.clear_selection()
        self.with_texts(self.selected_pages(), go)

    def clear_selection(self):
        self.sel = None
        self.viewport().update()

    def select_all(self):
        if not self.doc or not self.doc.ready:
            return
        last = self.doc.n - 1
        self.with_texts([last], lambda tx: (setattr(self, "sel", ((0, 0), (last, len(tx[last].chars)))), self.viewport().update()))

    # ------------------------------------------------------------ mouse
    def set_tool(self, tool):
        self.tool = tool
        self.drag = None
        if tool != "select":
            self.pick(None)
        self.hide_preview()
        c = {"select": Qt.CursorShape.ArrowCursor, "snap": Qt.CursorShape.IBeamCursor, "text": Qt.CursorShape.IBeamCursor,
             "erase": Qt.CursorShape.PointingHandCursor, "note": Qt.CursorShape.PointingHandCursor}.get(tool, Qt.CursorShape.CrossCursor)
        if tool in MARKS:
            c = Qt.CursorShape.IBeamCursor
        self.viewport().setCursor(c)
        self.viewport().update()

    def pick(self, aid):
        if aid != self.active_annot:
            self.active_annot = aid
            self.annotPicked.emit(aid)
            self.viewport().update()

    def _annot_at(self, h):
        for a in reversed(self.doc.on_page(h[0])):
            if a["kind"] not in MARKS and paint.hits(a, h[1], h[2], 4 / self.zoom):
                return a
        return next((a for a in reversed(self.doc.on_page(h[0])) if a["kind"] in MARKS and paint.hits(a, h[1], h[2])), None)

    def _drawing(self):
        _, page, pts = self.drag[:3]
        if self.tool == "pen":
            return dict(self.set["styles"]["pen"], id="tmp", page=page, kind="ink", paths=[pts])
        a = dict(self.set["styles"]["shape"], id="tmp", page=page, kind=self.tool)
        if self.tool in ("line", "arrow"):
            a.pop("fill", None)
        if self.tool in ("line", "arrow"):
            a["points"] = [pts[0], pts[-1]]
        else:
            a["rect"] = self._norm(pts[0], pts[-1])
        return a

    def mousePressEvent(self, e):
        self.activated.emit()
        self.setFocus()
        self.hide_preview()
        if isinstance(self._editor, EquationBox):
            self._editor.finish(True)                            # a click beside the box ends typing, when the equation is complete
            return
        if self._editor:
            typed = isinstance(self._editor, TextEditor)
            self._editor.commit()
            if typed and self.tool == "text":                    # a click beside the box ends typing
                self.toolDone.emit()
        if self.doc is None or not self.doc.ready:
            return
        if e.button() == Qt.MouseButton.BackButton:
            return self.go_back()
        if e.button() == Qt.MouseButton.ForwardButton:
            return self.go_forward()
        pos = e.position()
        h = self.to_page(pos)
        if e.button() == Qt.MouseButton.MiddleButton:
            self.drag = ("pan", pos, self.horizontalScrollBar().value(), self.verticalScrollBar().value())
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        t = self.tool
        if (t == "select" or t in SHAPES) and self.active_annot:
            a = self.doc.get(self.active_annot)
            if a and a["page"] == h[0]:
                q = QRectF(self.screen_rect(a["page"], paint.bounds(a))).adjusted(-3, -3, 3, 3)
                l = self._handles(a, q)
                near = min(range(len(l)), key=lambda k: math.dist(l[k], (pos.x(), pos.y())), default=None)
                if near is not None and math.dist(l[near], (pos.x(), pos.y())) < 11:
                    self.drag = ("move", a["id"], h, near if a["kind"] in ("line", "arrow") else self._corners(a, q)[near], {})
                    return
                if t in SHAPES and paint.hits(a, h[1], h[2], 4 / self.zoom):
                    self.drag = ("move", a["id"], h, None, {})
                    return
            if t in SHAPES:
                self.pick(None)
        if t in ("select", "snap") or t in MARKS:
            if t == "select" and self.on_page(h):
                a = self._annot_at(h)
                if a and a["kind"] not in MARKS:
                    self.pick(a["id"])
                    self.drag = ("move", a["id"], h, None, {})
                    self._reposition()
                    return
            self.pick(None)
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier and self.sel:
                k = self._char(h)
                if k is not None:
                    self.sel = (self.sel[0], (h[0], k))
                    self.drag = ("sel", h[0], pos, True)
                    self.viewport().update()
                return
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier and self.reads is not None and t == "select" and self.last_read and self.last_read[0] == self.doc.id:
                k = self._char(h)                                # everything from the last mark to here
                if k is not None:
                    self.sel = (self.last_read[1:], (h[0], k))
                    self.drag = ("sel", h[0], pos, True)
                    self.viewport().update()
                    return
            self.sel = None
            self.drag = ("sel", h[0], pos, False)
            k = self._char(h)
            if k is not None:
                self.sel = ((h[0], k), (h[0], k))
            self.viewport().update()
        elif t == "pen" or t in SHAPES:
            if self.on_page(h):
                self.drag = ("draw", h[0], [(h[1], h[2])])
        elif t in ("measure", "scale"):
            if self.on_page(h):
                self.drag = ("line", h[0], (h[1], h[2]), (h[1], h[2]))
        elif t in RECTS:
            if self.on_page(h):
                self.drag = ("rect", h[0], (h[1], h[2]), (h[1], h[2]))
        elif t == "snappage":
            self.rectPicked.emit("snaprect", h[0], (0, 0, *map(float, self.doc.sizes[h[0]])))
        elif t == "erase":
            self.drag = ("erase",)
            self._erase(h)
        elif t == "text" and self.on_page(h):
            a = next((a for a in reversed(self.doc.on_page(h[0])) if a["kind"] == "text" and paint.hits(a, h[1], h[2])), None)
            self.edit_text(a, h)
        elif t == "eq" and self.on_page(h):
            a = next((a for a in reversed(self.doc.on_page(h[0])) if a["kind"] == "eq" and paint.hits(a, h[1], h[2])), None)
            self.edit_text(a, h)
        elif t == "note" and self.on_page(h):
            w, hh = self.doc.sizes[h[0]]
            x, y = min(h[1], w - 18), min(h[2], hh - 18)
            new = self.doc.add(dict(page=h[0], kind="note", color=self.set["colors"]["note"], rect=(x, y, x + 18, y + 18)))
            self.toolDone.emit()
            self.pick(new[0]["id"])
        elif t == "image" and self.pending_image and self.on_page(h):
            png, ratio = self.pending_image
            pw, ph = map(float, self.doc.sizes[h[0]])
            w = min(170.0, pw * .4)
            hh = min(w * ratio, ph * .4)
            w = hh / ratio
            x, y = max(0, min(h[1] - w / 2, pw - w)), max(0, min(h[2] - hh / 2, ph - hh))
            new = self.doc.add(dict(page=h[0], kind="image", color="#000000", rect=(x, y, x + w, y + hh), png=png))
            self.pending_image = None
            self.toolDone.emit()
            self.pick(new[0]["id"])

    def _char(self, h):
        pt = self.doc.text(h[0], E.P_VISIBLE)
        return None if pt is None else T.hit(pt, h[1], h[2])

    def _erase(self, h):
        a = self._annot_at(h) if self.on_page(h) else None
        if a:
            self.doc.remove(a["id"])

    def mouseMoveEvent(self, e):
        if self.doc is None or not self.doc.ready:
            return
        pos, g = e.position(), self.drag
        h = self.to_page(pos)
        if not g:
            return self._hovering(pos, h)
        if g[0] == "pan":
            self.horizontalScrollBar().setValue(int(g[2] - (pos.x() - g[1].x())))
            self.verticalScrollBar().setValue(int(g[3] - (pos.y() - g[1].y())))
        elif g[0] == "sel":
            if not g[3] and (pos - g[2]).manhattanLength() < 4:
                return
            self.drag = ("sel", g[1], g[2], True)
            self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
            k = self._char(h)
            if k is not None:
                if self.sel is None:
                    s = self.to_page(g[2])
                    k0 = self._char(s)
                    if k0 is None:
                        return
                    self.sel = ((s[0], k0), (h[0], k))
                else:
                    self.sel = (self.sel[0], (h[0], k))
                self.viewport().update()
            if not self.viewport().rect().adjusted(0, 24, 0, -24).contains(pos.toPoint()):
                self._auto.start()
        elif g[0] == "draw":
            i = g[1]
            w, hh = self.doc.sizes[i]
            x = float(np.clip((pos.x() - self.page_x(i)) / self.zoom, 0, w))
            y = float(np.clip((pos.y() - self.page_y(i)) / self.zoom, 0, hh))
            if self.tool == "pen":
                if math.dist(g[2][-1], (x, y)) * self.zoom > 2:
                    g[2].append((x, y))
            else:
                if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    x, y = self._straight(g[2][0], x, y)
                del g[2][1:]
                g[2].append((x, y))
            self.viewport().update()
        elif g[0] in ("line", "rect"):
            i = g[1]
            w, hh = self.doc.sizes[i]
            x = float(np.clip((pos.x() - self.page_x(i)) / self.zoom, 0, w))
            y = float(np.clip((pos.y() - self.page_y(i)) / self.zoom, 0, hh))
            if g[0] == "line" and e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                x, y = self._straight(g[2], x, y, 90)
            self.drag = (g[0], i, g[2], (x, y))
            self.viewport().update()
        elif g[0] == "erase":
            self._erase(h)
        elif g[0] == "move":
            a = self.doc.get(g[1])
            if a is None:
                self.drag = None
                return
            x = (pos.x() - self.page_x(a["page"])) / self.zoom
            y = (pos.y() - self.page_y(a["page"])) / self.zoom
            dx, dy = x - g[2][1], y - g[2][2]
            if not g[4] and math.hypot(dx, dy) * self.zoom < 3:
                return
            if g[3] is not None and a["kind"] in ("line", "arrow") and e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                x, y = self._straight(a["points"][1 - g[3]], x, y)
            self.drag = (*g[:4], self._moved(a, g[3], dx, dy, x, y, bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)))
            self._reposition()
            self.viewport().update()

    @staticmethod
    def _straight(p, x, y, step=45):
        L, t = math.dist(p, (x, y)), math.degrees(math.atan2(y - p[1], x - p[0]))
        t = math.radians(round(t / step) * step)
        return p[0] + L * math.cos(t), p[1] + L * math.sin(t)

    def _moved(self, a, handle, dx, dy, x, y, keep=False):
        if handle is None:
            b = paint.bounds(a)
            w, h = self.doc.sizes[a["page"]]
            dx, dy = min(max(dx, -b[0]), w - b[2]), min(max(dy, -b[1]), h - b[3])
            return paint.shift(a, float(dx), float(dy))
        if a["kind"] in ("line", "arrow"):
            pts = list(a["points"])
            pts[handle] = (x, y)
            return dict(points=pts)
        fx, fy = handle
        x0, y0, x1, y1 = paint.bounds(a) if a["kind"] == "ink" else a["rect"]
        W, H = self.doc.sizes[a["page"]]
        nx0, ny0, nx1, ny1 = x0, y0, x1, y1
        least = 20 if a["kind"] == "text" else 5
        if fx == 0:
            nx0 = min(max(0, x0 + dx), x1 - least)
        elif fx == 1:
            nx1 = max(min(W, x1 + dx), x0 + least)
        if fy == 0:
            ny0 = min(max(0, y0 + dy), y1 - least)
        elif fy == 1:
            ny1 = max(min(H, y1 + dy), y0 + least)
        if a["kind"] == "text":                                  # the letters keep their size, the lines break anew
            b = dict(a, fixed=a.get("fixed") or fx != .5, rect=(nx0, ny0, nx1, ny1))
            if fy != .5:
                b["tall"] = float(ny1 - ny0)
            r = textbox.fitted(b)
            if fy == 0:                                          # the lower edge stays where it is
                r = (r[0], y1 - (r[3] - r[1]), r[2], y1)
            return dict(rect=tuple(map(float, r)), fixed=b["fixed"], tall=float(b.get("tall") or 0))
        if a["kind"] == "eq":                                    # larger or smaller letters; the opposite corner stays
            s = round(equation.size_in(a, (nx0, ny0, nx1, ny1)) * 4) / 4
            w, h = equation.size_of(a["tex"], s)
            x0, y0 = (x1 - w if fx == 0 else x0), (y1 - h if fy == 0 else y0)
            return dict(size=float(s), rect=(float(x0), float(y0), float(x0 + w), float(y0 + h)))
        if fx != .5 and fy != .5 and (a["kind"] == "image" or keep):          # a signature keeps its proportions, other things with Shift
            h = (nx1 - nx0) * (y1 - y0) / max(.1, x1 - x0)
            if fy == 0:
                ny0 = y1 - h
            else:
                ny1 = y0 + h
        r = tuple(map(float, (nx0, ny0, nx1, ny1)))
        return paint.scaled(a, r)

    def mouseReleaseEvent(self, e):
        self._auto.stop()
        g, self.drag = self.drag, None
        if not g or self.doc is None:
            return
        h = self.to_page(e.position())
        if g[0] == "sel":
            self.set_cursor_for(self.tool)
            if self.has_selection():
                if self.tool in MARKS:
                    self.mark_selection(self.tool, self.set["colors"]["highlight" if self.tool == "highlight" else "line"])
                else:
                    self.shifted = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                    self.selectionDone.emit()
                    if self.tool == "select":
                        self.readRange.emit()
            elif not g[3]:
                self.sel = None
                self._click(h, e.modifiers())
        elif g[0] == "draw":
            self.drag = g
            a = self._drawing()
            self.drag = None
            b = paint.bounds(a)
            if a["kind"] == "ink" or max(b[2] - b[0], b[3] - b[1]) > 5:
                a.pop("id")
                new = self.doc.add(a)
                if a["kind"] != "ink":                       # it can be changed at once
                    self.pick(new[0]["id"])
        elif g[0] == "line" and math.dist(g[2], g[3]) > 1:
            self.lineDrawn.emit(self.tool, g[1], g[2], g[3])
        elif g[0] == "rect":
            r = self._norm(g[2], g[3])
            if r[2] - r[0] > 4 and r[3] - r[1] > 4:
                self.rectPicked.emit(self.tool, g[1], r)
        elif g[0] == "move" and g[4]:
            self.doc.modify(g[1], **g[4])
            self._reposition()
        self.viewport().update()

    def set_cursor_for(self, tool):
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor if tool == "select" else Qt.CursorShape.IBeamCursor)

    def mouseDoubleClickEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self.doc is None or not self.doc.ready:
            return
        h = self.to_page(e.position())
        a = self._annot_at(h) if self.on_page(h) else None
        if a and (a["kind"] == "text" and self.tool in ("select", "text") or a["kind"] == "eq" and self.tool in ("select", "text", "eq")):
            return self.edit_text(a, h)
        if self.tool not in ("select", "snap") and self.tool not in MARKS:
            return self.mousePressEvent(e)
        pt = self.doc.text(h[0], E.P_VISIBLE)
        if pt is None or not T.over_text(pt, h[1], h[2]):
            return
        a, b = T.word_at(pt, max(0, T.hit(pt, h[1], h[2]) - (0 if self._left_half(pt, h) else 1)))
        self.sel = ((h[0], a), (h[0], b))
        self._triple = QElapsedTimer()
        self._triple.start()
        self.drag = ("sel", h[0], e.position(), True)
        self.viewport().update()

    def _left_half(self, pt, h):
        k = T.hit(pt, h[1], h[2])
        return k < len(pt.chars) and pt.box[k][0] <= pt.point_in(h[1], h[2])[0] <= pt.box[k][2] or k == 0

    def _click(self, h, mods):
        if not self.on_page(h):
            return
        f = next((f for f in self.doc.page_fields(h[0]) if f["rect"][0] <= h[1] <= f["rect"][2] and f["rect"][1] <= h[2] <= f["rect"][3]), None)
        if f and self.tool == "select":
            return self.edit_field(f)
        t = getattr(self, "_triple", None)
        pt = self.doc.texts.get(h[0])
        if t and t.isValid() and t.elapsed() < 420 and pt is not None and T.over_text(pt, h[1], h[2]):
            a, b = T.paragraph_at(pt, T.hit(pt, h[1], h[2]))
            self.sel = ((h[0], a), (h[0], b))
            self.viewport().update()
            self.shifted = True
            self.selectionDone.emit()
            self.readRange.emit()
            return
        if self.tool != "select":
            return
        if self.on_stop(h):
            return self.goOn.emit()
        link = self.link_at(h)
        if link:
            if len(link) > 4 and not mods & Qt.KeyboardModifier.ControlModifier:
                q = self.screen_rect(h[0], (h[1], h[2], h[1] + 1, h[2] + 1))
                return self.cited.emit(link[4], self.viewport().mapToGlobal(q.center().toPoint()))
            other = bool(mods & Qt.KeyboardModifier.ControlModifier)
            if link[0] == "uri":
                self.openLink.emit(link[1])
            elif other:
                self.jumpOther.emit(link[1], link[2][1] if link[2] else 0.0)
            elif link[2] and link[3]:
                self.show_rect(link[1], link[2])
            else:
                self.jump(link[1], max(0, (link[2][1] if link[2] else 0) - 30))
            return
        a = self._annot_at(h)
        self.pick(a["id"] if a else None)
        self._reposition()

    def link_at(self, h):
        """("page", page, rect, exact) | ("uri", address) for links and mentions like "Fig. 2"."""
        i, x, y = h
        pt = self.doc.texts.get(i)
        if pt is not None:
            if not hasattr(pt, "_words") or pt._words is None:
                pt._words = [(m, T.sel_rects(pt, m[0], m[1])) for m in mentions(pt)]
            for m, rects in pt._words:
                if any(r[0] - 1 <= x <= r[2] + 1 and r[1] <= y <= r[3] for r in rects):
                    if m[2] == "ref":
                        continue
                    t = self.doc.index.find(m[2], m[3])
                    if t and not (t[0] == i and t[1][0] <= x <= t[1][2] and t[1][1] <= y <= t[1][3]):
                        return "page", t[0], t[1], True
            if not hasattr(pt, "_cites") or pt._cites is None:
                from .citecard import citations
                pt._cites = [(m, T.sel_rects(pt, m[0], m[1])) for m in citations(pt)]
            for m, rects in pt._cites:
                if any(r[0] - 1.5 <= x <= r[2] + 1.5 and r[1] - 1.5 <= y <= r[3] + 1.5 for r in rects):
                    l = [(k, *t) for k, t in ((k, self.doc.index.find("ref", str(k))) for k in m[2]) if t]
                    if l and not any(q[1] == i and q[2][0] <= x <= q[2][2] and q[2][1] <= y <= q[2][3] for q in l):
                        return "page", l[0][1], l[0][2], True, l
        for x0, y0, x1, y1, kind, target in self.doc.page_links(i):
            if x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1:
                if kind == "uri":
                    return "uri", target
                p, ty = target
                eq = next((q for q in self.doc.index.equations if q[1] == p and q[2][1] - 30 < ty < q[2][3]), None)
                fg = next((q for q in self.doc.index.figures if q[2] == p and q[3][1] - 40 < ty < q[3][3] + 30), None)
                rf = next((q for q in self.doc.index._all("refs") if q[1] == p and q[2][1] - 14 < ty < q[2][3] - 4 and q[2][0] - 30 < 9999), None)
                refs = [q for q in self.doc.index._all("refs") if q[1] == p and abs(q[2][1] - ty) < 14]
                best = eq[2] if eq else fg[3] if fg else (min(refs, key=lambda q: abs(q[2][1] - ty))[2] if refs else rf[2] if rf else None)
                if best:
                    if not eq and not fg and refs:              # the publisher's own link: the number belongs to the entry it leads to
                        q = min(refs, key=lambda q: abs(q[2][1] - ty))
                        if not (p == i and q[2][0] <= x <= q[2][2] and q[2][1] <= y <= q[2][3]):
                            return "page", p, q[2], True, [(q[0], p, q[2])]
                    return "page", p, best, True
                return "page", p, (0, ty, float(self.doc.sizes[p, 0]), min(float(self.doc.sizes[p, 1]), ty + 130)), False
        return None

    # ------------------------------------------------------------ hover and previews
    def _hovering(self, pos, h):
        if self.tool == "select":
            cur = Qt.CursorShape.ArrowCursor
            link = None
            if self.on_page(h):
                pt = self.doc.texts.get(h[0])
                link = self.link_at(h)
                a = self._annot_at(h)
                fld = any(f["rect"][0] <= h[1] <= f["rect"][2] and f["rect"][1] <= h[2] <= f["rect"][3] for f in self.doc.page_fields(h[0]))
                if link or fld:
                    cur = Qt.CursorShape.PointingHandCursor
                elif a and a["kind"] not in MARKS:
                    cur = Qt.CursorShape.SizeAllCursor
                elif pt is not None and T.over_text(pt, h[1], h[2]):
                    cur = Qt.CursorShape.IBeamCursor
                tip = a["note"] if a and a.get("note") and a["id"] != self.active_annot else ""
                if self.viewport().toolTip() != tip:
                    self.viewport().setToolTip(tip)
            self.viewport().setCursor(cur)
            if link != self._hover:
                self._hover = link
                if self._pop and not (link and link[0] == "page"):
                    QTimer.singleShot(260, self._leave_pop)
                if link and link[0] == "page":
                    self._hover_pos = pos
                    self._hover_timer.start()
                else:
                    self._hover_timer.stop()

    def _leave_pop(self):
        if self._pop and not self._pop.underMouse() and not (self._hover and self._hover[0] == "page"):
            self.hide_preview()

    def _show_preview(self):
        """A small window with the figure, equation or reference a mention points to."""
        l = self._hover
        if not l or l[0] != "page" or self.doc is None:
            return
        page, r = l[1], l[2]
        vw, vh = self.viewport().width(), self.viewport().height()
        s = min(1.5, (min(560, vw - 60)) / (r[2] - r[0]), max(120, vh * .5) / (r[3] - r[1]))
        dpr, did, night, pos = self.devicePixelRatioF(), self.doc.id, self.night, self._hover_pos

        def done(j):
            if j.result is None or self._hover != l:
                return
            from .widgets import Preview
            self.hide_preview()
            im = j.result
            im.setDevicePixelRatio(dpr)
            self._pop = Preview(self.viewport(), im, "Page %d" % (page + 1), self.theme)
            self._pop.clicked.connect(lambda: self.show_rect(page, r) if l[3] else self.jump(page, r[1] - 20))
            w, hh = self._pop.width(), self._pop.height()
            x = min(max(8, pos.x() - w / 2), vw - w - 8)
            y = pos.y() + 20 if pos.y() + 20 + hh < vh else max(6, pos.y() - hh - 16)
            self._pop.move(int(x), int(y))
            self._pop.show()
        self.eng.submit(lambda e, j: e.render(did, page, s * dpr, r, job=j, night=night), E.P_VISIBLE, done)

    def hide_preview(self):
        self._hover_timer.stop()
        if self._pop:
            self._pop.hide()
            self._pop.deleteLater()
            self._pop = None

    def _autoscroll(self):
        if not self.drag or self.drag[0] != "sel":
            return self._auto.stop()
        pos = QPointF(self.viewport().mapFromGlobal(QCursor.pos()))
        h = self.viewport().height()
        d = pos.y() - 24 if pos.y() < 24 else pos.y() - (h - 24) if pos.y() > h - 24 else 0
        if d:
            self.scroll_by(d * .6)
            hit = self.to_page(QPointF(pos.x(), min(max(pos.y(), 2), h - 2)))
            k = self._char(hit)
            if k is not None and self.sel:
                self.sel = (self.sel[0], (hit[0], k))
        else:
            self._auto.stop()

    # ------------------------------------------------------------ typing on the page
    def _reposition(self):
        if self._editor:
            self._editor.place()
        self.annotPicked.emit(self.active_annot) if self.active_annot else None

    def edit_text(self, a, h):
        """Opens the box for a text or an equation; a: the one to change, or None for a new one."""
        self.pick(None)
        if a["kind"] == "eq" if a else self.tool == "eq":
            self._editor = EquationBox(self, a, h)
            self.viewport().update()
            return
        self._editor = TextEditor(self, a, h)
        self.viewport().update()
        self.editing.emit(self._editor)

    def edit_field(self, f):
        if f["readonly"]:
            return self.message.emit("This field is locked by the form.")
        t = f["type"]
        if t in (2, 3, 1):
            if t != 1:
                self.doc.set_field(f, 1)
            return
        if t in (4, 5, 6):
            self._editor = FieldEditor(self, f)

    def keyPressEvent(self, e):
        if self.doc is None:
            return super().keyPressEvent(e)
        k, v = e.key(), self.verticalScrollBar()
        K = Qt.Key
        if e.matches(QKeySequence.StandardKey.Copy):
            e.ignore()
            return
        a = self.doc.get(self.active_annot) if self.active_annot else None
        if a and a["kind"] not in MARKS and k in (K.Key_Left, K.Key_Right, K.Key_Up, K.Key_Down):
            s = 10 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            self.doc.modify(a["id"], **self._moved(a, None, s * ((k == K.Key_Right) - (k == K.Key_Left)), s * ((k == K.Key_Down) - (k == K.Key_Up)), 0, 0))
            self._reposition()
        elif a and a["kind"] in ("text", "eq") and k in (K.Key_Return, K.Key_Enter):
            self.edit_text(a, (a["page"], a["rect"][0], a["rect"][1]))
        elif k in (K.Key_Delete, K.Key_Backspace) and self.active_annot:
            self.doc.remove(self.active_annot)
        elif k == K.Key_Escape:
            if self.drag:
                self.drag = None
            elif self.has_selection() or self.active_annot:
                self.clear_selection()
                self.pick(None)
                self.selectionDone.emit()
            else:
                self.toolDone.emit()
            self.viewport().update()
        elif k in (K.Key_Down, K.Key_Up):
            self.smooth_to((self._target if self._target is not None else v.value()) + (70 if k == K.Key_Down else -70))
        elif k == K.Key_Space and self.speak is not None:
            e.ignore()                               # pauses Read Aloud
        elif k in (K.Key_Space, K.Key_PageDown, K.Key_PageUp):
            up = k == K.Key_PageUp or (k == K.Key_Space and e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self.smooth_to((self._target if self._target is not None else v.value()) + (-1 if up else 1) * (self.viewport().height() - 60))
        elif k in (K.Key_Right, K.Key_Left) and not self.horizontalScrollBar().maximum():
            self.jump(self.current() + (1 if k == K.Key_Right else -1), 0, record=False)
        elif k in (K.Key_Right, K.Key_Left):
            h = self.horizontalScrollBar()
            h.setValue(h.value() + (60 if k == K.Key_Right else -60))
        elif k == K.Key_Home:
            self.jump(0, 0)
        elif k == K.Key_End:
            self.jump(self.doc.n - 1, 0)
        else:
            super().keyPressEvent(e)


class _Grip(QWidget):
    """A handle of the box while one types in it."""

    def __init__(self, ed, fx, fy):
        super().__init__(ed.view.viewport())
        self.ed, self.fx, self.fy = ed, fx, fy
        self.setFixedSize(14, 14)
        C = Qt.CursorShape
        self.setCursor(C.SizeHorCursor if fy == .5 else C.SizeVerCursor if fx == .5 else C.SizeFDiagCursor if fx == fy else C.SizeBDiagCursor)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(QPen(QColor(THEMES[self.ed.view.theme]["accent"]), 2))
        p.setBrush(QColor("#ffffff"))
        p.drawRect(QRectF(3, 3, 8, 8))

    def mousePressEvent(self, e):
        self.at, self.r = e.globalPosition(), self.ed.rect_()

    def mouseMoveEvent(self, e):
        d, z = e.globalPosition() - self.at, self.ed.view.zoom
        self.ed.resized(self.r, self.fx, self.fy, d.x() / z, d.y() / z)

    def mouseReleaseEvent(self, e):
        self.ed.setFocus()


class TextEditor(QTextEdit):
    """Typing straight onto the page. The box looks as it will look later, and its style can be changed while typing."""

    def __init__(self, view, a, h):
        super().__init__(view.viewport())
        self.view, self.a = view, a
        self.aid = a["id"] if a else None
        self.page = h[0]
        W, H = map(float, view.doc.sizes[self.page])
        if a:
            self.s = {k: v for k, v in a.items() if k in ("font", "size", "bold", "italic", "align", "color", "fill", "fixed", "tall")}
            x, y = a["rect"][:2]
            self.wide = a["rect"][2] - a["rect"][0]
        else:
            self.s = dict(view.set["styles"]["text"], fixed=False, tall=0.0)
            x, y = min(h[1] - 2, W - 40), min(h[2] - self.s["size"] * .75, H - self.s["size"] * 1.6)
            self.wide = 0.0
        self.at = (max(0.0, float(x)), max(0.0, float(y)))
        self.done = False
        self.setAcceptRichText(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setPlainText(a["text"] if a else "")
        self.moveCursor(QTextCursor.MoveOperation.End)
        self.setAccessibleName("Text on the page")
        self.grips = [_Grip(self, fx, fy) for fx, fy in ((0, 0), (.5, 0), (1, 0), (0, .5), (1, .5), (0, 1), (.5, 1), (1, 1))]
        self.textChanged.connect(self.place)
        self.place()
        self.show()
        for g in self.grips:
            g.show()
        self.setFocus()

    def look(self):
        """The box as a piece of markup, as it is now."""
        return dict(self.s, id=self.aid, kind="text", page=self.page, text=self.toPlainText(), rect=self.rect_())

    def rect_(self):
        """Where the box is, in page points."""
        t = self.toPlainText() or "x"
        room = max(40.0, float(self.view.doc.sizes[self.page, 0]) - self.at[0])
        x, y = self.at
        if self.s.get("fixed"):
            w = self.wide
        else:
            w = min(room, textbox.measure(t, self.s)[0] + 1)
        h = max(textbox.measure(t, self.s, w)[1], self.s.get("tall") or 0)
        return tuple(map(float, (x, y, x + w, y + h)))

    def set_style(self, k, v):
        self.s[k] = v
        self.place()
        self.setFocus()

    def resized(self, r, fx, fy, dx, dy):
        x0, y0, x1, y1 = r
        W, H = map(float, self.view.doc.sizes[self.page])
        if fx != .5:
            x0, x1 = (min(max(0, x0 + dx), x1 - 20), x1) if fx == 0 else (x0, max(min(W, x1 + dx), x0 + 20))
            self.s["fixed"], self.wide = True, x1 - x0
        if fy != .5:
            y0, y1 = (min(max(0, y0 + dy), y1 - 8), y1) if fy == 0 else (y0, max(min(H, y1 + dy), y0 + 8))
            self.s["tall"] = y1 - y0
        self.at = (x0, y0)
        self.place()

    def place(self):
        if self.done:
            return
        v, s = self.view, textbox.style(self.s)
        z = v.zoom
        c, back = self.s["color"], self.s.get("fill")
        if v.night and not back and QColor(c).lightness() < 130:
            c = "#e6ebee"
        o = self.document().defaultTextOption()
        want = textbox.ALIGN[s["align"]]
        if o.alignment() != want:
            o.setAlignment(want)
            self.document().setDefaultTextOption(o)
        css = ("QTextEdit { background: %s; color: %s; border: 2px solid %s; border-radius: 0; padding: 0; font-family: \"%s\"; font-weight: %d; font-style: %s; font-size: %dpx; }"
               % (back or ("rgba(20,28,34,.9)" if v.night else "rgba(255,255,255,.9)"), c, THEMES[v.theme]["accent"], textbox.family(s["font"]), 700 if s["bold"] else 400,
                  "italic" if s["italic"] else "normal", max(3, round(s["size"] * z))))
        if css != getattr(self, "_css", ""):
            self._css = css
            self.setStyleSheet(css)
        if abs(self.document().documentMargin() - textbox.PAD * z) > .01:
            self.blockSignals(True)
            self.document().setDocumentMargin(textbox.PAD * z)
            self.blockSignals(False)
        r = self.rect_()
        w = (r[2] - r[0]) * z
        if not self.s.get("fixed"):                              # room for the next letter
            w = max(w + s["size"] * z * .9, 24)
        self.setGeometry(round(v.page_x(self.page) + r[0] * z) - 2, round(v.page_y(self.page) + r[1] * z) - 2, round(w) + 5, round((r[3] - r[1]) * z) + 6)
        g = self.geometry()
        for q in self.grips:
            q.move(round(g.x() + q.fx * (g.width() - 1)) - 7, round(g.y() + q.fy * (g.height() - 1)) - 7)
            q.raise_()
        v.editing.emit(self)

    def _end(self):
        self.done = True
        self.view._editor = None
        self.hide()
        self.deleteLater()
        for g in self.grips:
            g.hide()
            g.deleteLater()
        self.view.editing.emit(None)

    def commit(self):
        """-> the id of the box, or None"""
        if self.done:
            return None
        v, t = self.view, self.toPlainText().rstrip()
        r = None
        if t:
            if t != self.toPlainText():
                self.blockSignals(True)
                self.setPlainText(t)
                self.blockSignals(False)
            b = dict({k: x for k, x in self.look().items() if k not in ("id", "page", "kind")})
            b["rect"] = self.rect_()
        self._end()
        if t and self.a:
            if any(self.a.get(k) != x for k, x in b.items() if x or self.a.get(k)):
                v.doc.modify(self.aid, **b)
            r = self.aid
        elif t:
            r = v.doc.add(dict(b, page=self.page, kind="text"))[0]["id"]
        elif self.a:
            v.doc.remove(self.aid)
        v.viewport().update()
        return r

    def drop(self):
        """The bin while typing."""
        if not self.done:
            self._end()
            if self.a:
                self.view.doc.remove(self.aid)
            self.view.viewport().update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape or (e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and e.modifiers() & Qt.KeyboardModifier.ControlModifier):
            v, k = self.view, self.commit()
            if v.tool == "text":
                v.toolDone.emit()
            v.setFocus()
            if k:
                v.pick(k)                                        # it can be moved or changed at once
        else:
            super().keyPressEvent(e)


class FieldEditor:
    """A typing box or list placed exactly over a form field."""
    aid = None

    def __init__(self, view, f):
        self.view, self.f = view, f
        self.done = False
        par = view.viewport()
        if f["type"] in (4, 5):
            w = QComboBox(par)
            w.addItems(f["options"])
            if f["value"] in f["options"]:
                w.setCurrentIndex(f["options"].index(f["value"]))
            w.activated.connect(lambda _: self.commit())
        elif f["multiline"]:
            w = QPlainTextEdit(f["value"], par)
        else:
            w = QLineEdit(f["value"], par)
            w.selectAll()
            w.returnPressed.connect(self._next)
        w.setAccessibleName(f["name"])
        self.w = w
        w.installEventFilter(Tabber(self, w))
        self.place()
        w.show()
        w.setFocus()
        if f["type"] in (4, 5):
            QTimer.singleShot(0, w.showPopup)

    def place(self):
        r = self.view.screen_rect(self.f["page"], self.f["rect"])
        px = max(9, min(18, int(r.height() * .55))) if not self.f["multiline"] else max(9, int(10 * self.view.zoom))
        self.w.setStyleSheet("background: #ffffff; color: #1b2430; border: 2px solid #0b5f66; border-radius: 3px; padding: 0 3px; font-size: %dpx;" % px)
        self.w.setGeometry(r.adjusted(-2, -2, 2, 2).toRect())

    def value(self):
        w = self.w
        return w.currentText() if isinstance(w, QComboBox) else w.toPlainText() if isinstance(w, QPlainTextEdit) else w.text()

    def _next(self, step=1):
        v, f = self.view, self.f
        self.commit()
        fs = [q for q in v.doc.fields.get(f["page"], []) if q["type"] in (4, 6) and not q["readonly"]]
        k = next((n for n, q in enumerate(fs) if q["index"] == f["index"]), -1)
        if 0 <= k + step < len(fs):
            v._editor = FieldEditor(v, fs[k + step])

    def commit(self):
        if self.done:
            return
        self.done = True
        t = self.value()
        self.view._editor = None
        self.w.hide()
        self.w.deleteLater()
        if t != self.f["value"]:
            if self.f["type"] == 5 and t in self.f["options"]:
                self.view.doc.set_field(self.f, self.f["options"].index(t))
            else:
                self.view.doc.set_field(self.f, t)


from PySide6.QtCore import QObject  # noqa: E402


class Tabber(QObject):
    def __init__(self, ed, w):
        super().__init__(w)
        self.ed = ed

    def eventFilter(self, o, e):
        if e.type() == QEvent.Type.KeyPress:
            if e.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
                self.ed._next(1 if e.key() == Qt.Key.Key_Tab else -1)
                return True
            if e.key() == Qt.Key.Key_Escape:
                self.ed.done = True
                self.ed.view._editor = None
                o.hide()
                o.deleteLater()
                self.ed.view.setFocus()
                return True
        return False
