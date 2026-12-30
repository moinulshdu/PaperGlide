"""The window "Saved Audio": which papers are ready to listen, in which order the others are prepared, and how much space it may use."""
from __future__ import annotations

import os

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QAbstractItemView, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMenu, QMessageBox, QStyle, QStyledItemDelegate, QVBoxLayout

from . import icons
from .theme import THEMES
from .widgets import Toast, segmented
from .wordwindows import _button

ID = Qt.ItemDataRole.UserRole


def percent(f):
    return "\u2713" if f >= 1 else "%d %%" % max(1, int(f * 100))


def numbers(papers, pid):
    """[(icon, text, meaning, at work)] for a paper: how much was read, heard, and is ready to listen. Nothing when there is nothing."""
    if not pid or pid not in papers.recs:
        return []
    out, h, r, w, b = [], papers.heard_share(pid), papers.ready(pid), papers.worker, papers.read_share(pid)
    if b > .004:
        out.append(("book", percent(b), "All read" if b >= 1 else "%s read" % percent(b), False))
    if h > .004:
        out.append(("phones", percent(h), "All heard" if h >= 1 else "%s heard" % percent(h), False))
    now = w.now == pid
    if r > .004 or now:
        out.append(("wave", percent(max(r, .001)) if r > .004 else "0 %", "Audio is prepared" if r >= 1 else "%s of the audio is prepared" % percent(max(r, .001)), now))
    return out


def width_of(fm, l, star=False, gap=10):
    return sum(20 + fm.horizontalAdvance(q[1]) + gap for q in l) + (18 if star else 0)


def tint(ic, now, t):
    night = t["bg"] == THEMES["night"]["bg"]
    return "#c2620c" if now and not night else "#f0a35e" if now else {"book": "#b296f0" if night else "#7a4fc9", "phones": "#5fc8c3" if night else "#12908a"}.get(ic, t["soft"])


def paint_numbers(p, x, y, l, t, star=False, right=None, gap=10):
    """Draws them from x on, or up to right; -> the width."""
    fm = p.fontMetrics()
    w = width_of(fm, l, star, gap)
    if right is not None:
        x = right - w
    for ic, text, _, now in l:
        c = tint(ic, now, t)
        p.drawPixmap(int(x), int(y - 8), icons.pixmap(ic, c, 16))
        p.setPen(QColor(c if now else t["soft"]))
        p.drawText(QRectF(x + 19, y - 10, 60, 20), Qt.AlignmentFlag.AlignVCenter, text)
        x += 20 + fm.horizontalAdvance(text) + gap
    if star:
        p.drawPixmap(int(x - 2), int(y - 8), icons.pixmap("star", "#c2620c", 16))
    return w


class _Rows(QStyledItemDelegate):
    def __init__(self, win):
        super().__init__(win)
        self.w = win

    def sizeHint(self, o, ix):
        return QSize(100, 30 if ix.data(ID) is None else 50)

    def paint(self, p, o, ix):
        t = THEMES[self.w.win.set["theme"]]
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(o.rect).adjusted(2, 1, -2, -1)
        pid = ix.data(ID)
        f = QFont(self.w.font())
        if pid is None:
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(t["ink"]))
            p.drawText(r.adjusted(6, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, ix.data(Qt.ItemDataRole.DisplayRole))
            return p.restore()
        if o.state & (QStyle.StateFlag.State_Selected | QStyle.StateFlag.State_MouseOver):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t["on"] if o.state & QStyle.StateFlag.State_Selected else t["hover"]))
            p.drawRoundedRect(r, 9, 9)
        P = self.w.p
        rec = P.recs.get(pid, {})
        f.setPixelSize(12)
        p.setFont(f)
        w = paint_numbers(p, 0, r.center().y(), numbers(P, pid), t, pid in P.worker.first, r.right() - 8)
        name, title = rec.get("name", ""), rec.get("title", "")
        two = title and title != name
        p.setPen(QColor(t["soft"]))
        if two:
            p.drawText(QRectF(r.x() + 10, r.y() + 25, r.width() - w - 30, 18), Qt.AlignmentFlag.AlignVCenter, QFontMetrics(f).elidedText(name, Qt.TextElideMode.ElideMiddle, int(r.width() - w - 32)))
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor(t["ink"]))
        p.drawText(QRectF(r.x() + 10, r.y() + (6 if two else 0), r.width() - w - 30, 18 if two else r.height()), Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(f).elidedText(title or name, Qt.TextElideMode.ElideRight, int(r.width() - w - 32)))
        p.restore()


class _List(QListWidget):
    def __init__(self, win):
        super().__init__(win)
        self.w = win
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setItemDelegate(_Rows(win))
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: win.menu(self.itemAt(pos), self.viewport().mapToGlobal(pos)))

    def dropEvent(self, e):
        it = self.currentItem()
        super().dropEvent(e)
        self.w.moved(it.data(ID) if it is not None else None)


class AudioWindow(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win, self.p, self.set = win, win.papers, win.set
        self.setWindowTitle("Saved audio")
        self.resize(660, 700)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(10)
        lay.addWidget(QLabel("Saved audio", objectName="title"))
        self.now = QLabel(objectName="soft", wordWrap=True)
        lay.addWidget(self.now)
        self.l = _List(self)
        self.l.setAccessibleName("Papers and their saved audio")
        lay.addWidget(self.l, 1)
        lay.addWidget(QLabel("Drag a paper to change the order. Papers under \u201cFirst\u201d (star) are prepared at once, also without the charger. Right-click a paper for more.", objectName="soft", wordWrap=True))
        f = QFrame(objectName="panel")
        v = QVBoxLayout(f)
        v.setContentsMargins(16, 12, 16, 12)
        v.setSpacing(8)

        def check(text, key):
            c = QCheckBox(text)
            c.setChecked(bool(self.set[key]))
            c.toggled.connect(lambda on: self._set(key, on))
            v.addWidget(c)
            return c
        self.auto = check("Prepare my open PDFs automatically, one after another", "auto_prepare")
        self.bat = check("Also on battery", "auto_battery")

        def row(text, items, key, fn=None):
            h = QHBoxLayout()
            h.addWidget(QLabel(text))
            h.addStretch()
            h.addWidget(segmented(items, self.set[key], fn or (lambda k: self._set(key, k)), self.set["theme"]))
            v.addLayout(h)
        row("On battery, stop when it is below", [(30, "30 %"), (50, "50 %"), (70, "70 %")], "auto_limit")
        row("Space on this computer", [(500, "500 MB"), (1000, "1 GB"), (3000, "3 GB"), (10000, "10 GB")], "keep_sound", self._space)
        self.used = QLabel(objectName="soft", wordWrap=True)
        v.addWidget(self.used)
        lay.addWidget(f)
        h = QHBoxLayout()
        self.b_del = _button("Delete all saved audio\u2026", self.clear)
        h.addWidget(self.b_del)
        h.addStretch()
        h.addWidget(_button("Sync audio between my devices\u2026", win.sync_window))
        h.addWidget(_button("Close", self.accept, True))
        lay.addLayout(h)
        self.toast = Toast(self)
        self.busy = False
        self.p.changed.connect(self._later)
        self.p.worker.state.connect(self._later)
        self.t = QTimer(self, singleShot=True, interval=400)
        self.t.timeout.connect(self.fill)
        self.fill()

    def _later(self, *_):
        if self.isVisible() and not self.t.isActive():
            self.t.start()

    def _set(self, k, v):
        self.set[k] = v
        self.set.save()
        self.p.worker.look()
        self.fill()

    def _space(self, mb):
        have = self.p.store.bytes() / 1e6
        if have > mb:
            m = QMessageBox(self)
            m.setWindowTitle("Saved audio")
            m.setText("Use less space?")
            m.setInformativeText("%d MB are saved now. The audio of the papers that you opened longest ago will be deleted until it fits. It can be made again at any time." % have)
            a = m.addButton("Delete the oldest", QMessageBox.ButtonRole.AcceptRole)
            m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            m.exec()
            if m.clickedButton() is not a:
                return
        self.p.store.limit = float(mb)
        self.p.store.tidy()
        self._set("keep_sound", mb)
        self.p.changed.emit(None)

    # ---- the list
    def fill(self):
        if self.l.state() == QAbstractItemView.State.DraggingState:
            return self.t.start()
        P, W = self.p, self.p.worker
        y, cur = self.l.verticalScrollBar().value(), self.l.currentItem().data(ID) if self.l.currentItem() else None
        order = W.order()
        first = [q for q in order if q in W.first]
        rest = [q for q in order if q not in W.first]
        ready = sorted((k for k in P.store.papers() if k in P.recs and k not in order and P.store.names(k)), key=lambda k: -P.recs[k].get("opened", 0))
        self.l.clear()
        for name, l, move in (("First", first, True), ("Then" if self.set["auto_prepare"] else "Not prepared, because the automatic is off", rest, True), ("Ready or partly saved", ready, False)):
            h = QListWidgetItem(name + ("  (drag a paper here)" if name == "First" and not l else ""))
            h.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDropEnabled)
            if l or move:
                self.l.addItem(h)
            for pid in l:
                it = QListWidgetItem()
                it.setData(ID, pid)
                r = P.recs[pid]
                more = [q[2] for q in numbers(P, pid)]
                it.setToolTip("\n".join([r.get("title", ""), r.get("path", "")] + more))
                it.setData(Qt.ItemDataRole.AccessibleTextRole, ", ".join([r.get("title") or r.get("name", "")] + more))
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | (Qt.ItemFlag.ItemIsDragEnabled if move else Qt.ItemFlag.NoItemFlags))
                self.l.addItem(it)
                if pid == cur:
                    self.l.setCurrentItem(it)
        self.l.verticalScrollBar().setValue(y)
        if W.now and W.now in P.recs:
            left = P.length(W.now) * (1 - P.ready(W.now)) * (W.speed or 0) * (1 if W.star else 1.35)
            self.now.setText("Preparing \u201c%s\u201d%s." % ((P.recs[W.now].get("title") or P.recs[W.now].get("name", ""))[:90], ", about %d minutes left" % max(1, round(left / 60)) if left else ""))
        else:
            bad = next((v for v in W.bad.values()), "")
            self.now.setText(W.why or ("One paper could not be prepared: %s" % bad if bad else "") or "PaperGlide can make the sound of whole papers in advance. Then listening starts at once, and the computer has almost nothing to do.")
        have = P.store.bytes() / 1e6
        self.used.setText("%d MB are used now. One hour of listening needs about 30 MB; the audio of a paper is about %s." % (have, "20 to 30 MB"))
        self.b_del.setEnabled(have > 0)

    def moved(self, pid):
        """After a drag: what stands under which title now?"""
        parts, k = [[], [], []], -1
        for i in range(self.l.count()):
            q = self.l.item(i).data(ID)
            if q is None:
                k += 1
            elif 0 <= k < 3:
                parts[k].append(q)
        upto = parts[1].index(pid) if pid in parts[1] else -1
        done = set(parts[2])
        self.p.worker.place([q for q in parts[0] if q not in done], [q for q in parts[1] if q not in done], upto)
        QTimer.singleShot(0, self.fill)

    def menu(self, it, at):
        pid = it.data(ID) if it is not None else None
        if not pid:
            return
        P, W = self.p, self.p.worker
        m = QMenu(self)
        path = P.recs[pid].get("path", "")
        if os.path.isfile(path):
            m.addAction("Open", lambda: self.win.open_files([path]))
        if P.ready(pid) < 1:
            m.addAction("Do Not Prepare First" if pid in W.first else "Prepare First", lambda: (W.prepare_first(pid, pid not in W.first), self.fill()))
        if P.store.names(pid):
            m.addAction("Delete Saved Audio", lambda: self.win.forget_audio(pid))
        m.exec(at)

    def clear(self):
        m = QMessageBox(self)
        m.setWindowTitle("Saved audio")
        m.setText("Delete all saved audio on this computer?")
        m.setInformativeText("Automatic preparing is switched off too. The audio can be made again at any time. Audio in Google Drive stays.")
        a = m.addButton("Delete", QMessageBox.ButtonRole.DestructiveRole)
        m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        m.exec()
        if m.clickedButton() is a:
            self.auto.setChecked(False)
            self.set["prepare_first"] = []
            self.p.worker.look()
            for q in self.p.store.papers():
                self.p.store.forget(q)
            self.p.changed.emit(None)
            self.fill()
