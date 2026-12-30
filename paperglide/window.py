"""The main window."""
from __future__ import annotations

import html
import os
import re
import sys
import time
import traceback
import urllib.parse

from PySide6.QtCore import QByteArray, QMimeData, QPoint, QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QCursor, QDesktopServices, QGuiApplication, QImage, QKeySequence, QPainter, QPalette
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QProgressDialog, QPushButton, QSizePolicy, QSlider, QSplitter, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from . import APP_NAME, __version__, analysis, dialogs, equation, export, filebox, icons, ocr, paint, saver, textbox, textlayout
from . import engine as E
from .model import Document, ImageCache
from .papers import Papers, places_of
from .panels import KIND, Contents, Figures, Notes, Search, SideTabs, Snapshot, Thumbs
from .settings import Settings, folder
from .theme import THEMES, sheet
from .stylebar import GROUP, StyleBar
from .view import MARKS, SHAPES, PageView, TextEditor
from .filebox import FileBox
from .widgets import AnnotBar, PaneHead, SelectionBar, Swatches, TabStrip, Toast, ToolRow, paint_button, repaint_icons, segmented, tool_button

MAC = sys.platform == "darwin"


class Pane(QFrame):
    def __init__(self, win, k):
        super().__init__(objectName="pane")
        self.k = k
        lay = QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 1)
        lay.setSpacing(0)
        self.head = PaneHead(win.set["theme"])
        lay.addWidget(self.head)
        self.view = PageView(win.eng, win.cache, win.set)
        lay.addWidget(self.view, 1)
        v, h = self.view, self.head
        v.pageChanged.connect(lambda i: h.show_page(i, v.doc.n if v.doc else 0))
        v.zoomChanged.connect(lambda z: h.b_pct.setText("%d%%" % round(z * 100)))
        h.goPage.connect(lambda i: (v.jump(i, 0), v.setFocus()))
        h.zoom.connect(self._zoom)

    def _zoom(self, z):
        v = self.view
        v.set_zoom(v.zoom * 1.15) if z == "in" else v.set_zoom(v.zoom / 1.15) if z == "out" else v.set_fit(z) if isinstance(z, str) else v.set_zoom(z)


class Window(QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.set = settings or Settings()
        self.eng = E.Engine()
        self.cache = ImageCache()
        self.docs = []
        self.tool = "select"
        self.shape = None                 # what the snapshot shows: [(page, rect, holes)]
        self.shape_doc = None
        self.snap_img = None
        self._closing = False
        self._filebox = None              # the panel to rename or move a PDF
        self._scale_text = "100 nm"
        self._net = None
        self._ocr = None
        self._search_jobs = []
        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)
        self.setMinimumSize(800, 480)
        self._build()
        self._menus()
        self.apply_theme()
        if not (self.set["geometry"] and self.restoreGeometry(QByteArray.fromBase64(self.set["geometry"].encode()))):
            a = QGuiApplication.primaryScreen().availableGeometry()
            self.resize(min(1400, int(a.width() * .92)), min(900, int(a.height() * .92)))
            self.move(a.center() - self.rect().center())
        self._layout_state()
        self.set_tool("select")
        self._poll = QTimer(self, interval=1500)
        self._poll.timeout.connect(self._check_files)
        self._poll.start()
        self._save_later = QTimer(self, singleShot=True, interval=1500)
        self._save_later.timeout.connect(self.save_state)
        self.say = self.toast.say
        from .syncing import Syncing
        self.reader = None
        self.papers = Papers(self)
        self.side.papers = self.papers
        self.panels["contents"].heard = self._sections_heard
        self._section_at, self._read_undo = {}, []
        self._fresh_t = QTimer(self, singleShot=True, interval=700)
        self._fresh_t.timeout.connect(self._show_papers)
        self.papers.changed.connect(self._paper_changed)
        self.papers.worker.state.connect(lambda: self._paper_changed(None))
        self.papers.known.connect(self._paper_known)
        self._show_ears()
        self.sync = Syncing(self)
        self.sync.changed.connect(self._sync_state)
        self._sync_state()

    # ================================================================ building the window
    def _build(self):
        s = self.set
        th = s["theme"]
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        col = QVBoxLayout(root)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        # tabs
        self.strip = QFrame(objectName="strip")
        row = QHBoxLayout(self.strip)
        row.setContentsMargins(10, 4, 10, 0)
        row.setSpacing(4)
        self.tabs = TabStrip(th)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.tabs.tabCloseRequested.connect(lambda i: self.close_doc(self._doc_id(self.tabs.tabData(i))))
        self.tabs.tabMoved.connect(self._tab_moved)
        self.tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.customContextMenuRequested.connect(self._tab_menu)
        row.addWidget(self.tabs, 0)
        b = tool_button("plus", "Open a PDF (Ctrl+O)", th, size=34)
        b.clicked.connect(self.open_dialog)
        row.addWidget(b)
        row.addStretch(1)
        self.strip.setFixedHeight(48)
        col.addWidget(self.strip)
        # toolbar
        bar = ToolRow(objectName="toolbar")
        bar.setFixedHeight(56)
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 0, 12, 0)
        row.setSpacing(3)
        self.b_menu = tool_button("menu", "Menu", th)
        self.b_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        row.addWidget(self.b_menu)
        self.b_menu.setVisible(not MAC)
        self.b_list = tool_button("list", "Show or hide the open PDFs (Ctrl+L)", th, True)
        self.b_list.setChecked(not s["side_hidden"])
        self.b_list.clicked.connect(self.show_list)
        row.addWidget(self.b_list)
        self.side_btn = {}
        for k, ic, tip in (("contents", "panel", "Contents"), ("thumbs", "grid", "Page thumbnails"), ("figures", "fig", "Figures and equations"),
                           ("notes", "notes", "Notes")):
            b = tool_button(ic, tip, th, True)
            b.clicked.connect(lambda on, k=k: self.show_panel(k, on))
            self.side_btn[k] = b
            row.addWidget(b)
        row.addWidget(self._sep())
        self.tool_btn = {}
        for k, ic, tip in (("select", "cursor", "Select (V)"), ("snap", "snap", "Snapshot: exact text or area as an image (S)"), ("highlight", "hl", "Highlight (H)"),
                           ("underline", "ul", "Underline, strike or wavy line (U)"), ("text", "text", "Add text, a note or an equation (T)"), ("pen", "pen", "Pen and shapes (P)"),
                           ("image", "sign", "Signature (G)")):
            b = tool_button(ic, tip, th, True, obj="tool")
            b.clicked.connect(lambda _=False, k=k: self.tool_clicked(k))
            self.tool_btn[k] = b
            row.addWidget(b)
        self.b_tools = tool_button("tools", "More tools", th)
        self.b_tools.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        row.addWidget(self.b_tools)
        row.addStretch(1)
        seg = QFrame(objectName="seg")
        seg.setFixedHeight(39)
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(3, 3, 3, 3)
        sl.setSpacing(2)
        self.split_btn = {}
        for k, ic, tip in (("none", "one", "One view"), ("v", "vs", "Vertical split, side by side"), ("h", "hs", "Horizontal split, one above the other")):
            b = tool_button(ic, tip, th, True, 33, "segb", 18)
            b.clicked.connect(lambda _=False, k=k: self.set_split(k))
            self.split_btn[k] = b
            sl.addWidget(b)
        row.addWidget(seg)
        self.b_link = tool_button("link", "Scroll both views together", th, True)
        self.b_link.setChecked(s["linked"])
        self.b_link.toggled.connect(lambda on: s.__setitem__("linked", on))
        row.addWidget(self.b_link)
        row.addStretch(1)
        self.b_ear = tool_button("phones", "Lines beside what you heard", th, True)
        self.b_read = tool_button("book", "Lines beside what you read: select a word or a sentence to mark it", th, True, obj="readb")
        for b, k in ((self.b_ear, "show_heard"), (self.b_read, "show_read")):
            b.setChecked(s[k])
            b.clicked.connect(lambda on, k=k: self.show_marks(k, on))
            row.addWidget(b)
        row.addWidget(self._sep())
        self.b_undo = tool_button("undo", "Undo (Ctrl+Z)", th)
        self.b_redo = tool_button("redo", "Redo (Ctrl+Shift+Z)", th)
        self.b_save = tool_button("save", "Save (Ctrl+S)", th)
        self.b_undo.clicked.connect(lambda: self.undo())
        self.b_redo.clicked.connect(lambda: self.doc and self.doc.redo())
        self.b_save.clicked.connect(lambda: self.save())
        for b in (self.b_undo, self.b_redo, self.b_save):
            row.addWidget(b)
        self.b_find = tool_button("search", "Find (Ctrl+F)", th, True)
        self.b_find.clicked.connect(lambda on: self.show_panel("search", on))
        self.side_btn["search"] = self.b_find
        row.addWidget(self.b_find)
        self.b_sync = tool_button("sync", "Sync", th)
        self.b_sync.clicked.connect(self.sync_window)
        self.b_sync.hide()
        row.addWidget(self.b_sync)
        self.b_view = tool_button("gear", "View settings", th, True)
        self.b_view.clicked.connect(self._view_popup)
        row.addWidget(self.b_view)
        col.addWidget(bar)
        self.bar = bar
        # options of the current tool
        self.options = QFrame(objectName="options")
        self.opt = QHBoxLayout(self.options)
        self.opt.setContentsMargins(16, 0, 16, 8)
        self.opt.setSpacing(6)
        self.options.hide()
        col.addWidget(self.options)
        # message bar
        self.banner = QFrame(objectName="banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(14, 6, 8, 6)
        self.banner_text = QLabel(wordWrap=True)
        bl.addWidget(self.banner_text, 1)
        self.banner_btns = QHBoxLayout()
        bl.addLayout(self.banner_btns)
        self.banner.hide()
        wrap = QVBoxLayout()
        wrap.setContentsMargins(12, 0, 12, 0)
        wrap.addWidget(self.banner)
        col.addLayout(wrap)
        # body
        self.body = QSplitter(Qt.Orientation.Horizontal)
        self.body.setHandleWidth(9)
        self.body.setChildrenCollapsible(False)
        self.body.setContentsMargins(12, 4, 12, 12)
        col.addWidget(self.body, 1)
        self.side = SideTabs(s)
        self.side.page_of = self.page_of
        self.side.picked.connect(self.activate)
        self.side.closeDoc.connect(self.close_doc)
        self.side.openPdf.connect(self.open_dialog)
        self.side.menuFor.connect(self.doc_menu)
        self.side.groupMenu.connect(self.group_menu)
        self.left = QStackedWidget()
        self.right = QStackedWidget()
        self.panels = dict(contents=Contents(s), thumbs=Thumbs(s, self.eng), search=Search(s), figures=Figures(s, self.eng), notes=Notes(s), snapshot=Snapshot(s))
        self.where = dict(contents="left", thumbs="left", search="left", figures="right", notes="right", snapshot="right")
        for k, w in self.panels.items():
            getattr(self, self.where[k]).addWidget(w)
            w.closed.connect(lambda k=k: self.show_panel(k, False))
        for w, lo in ((self.side, 262), (self.left, 200), (self.right, 250)):
            w.setMinimumWidth(lo)
        self.panes = QSplitter(Qt.Orientation.Horizontal)
        self.panes.setHandleWidth(9)
        self.panes.setChildrenCollapsible(False)
        self.pane = [Pane(self, 0), Pane(self, 1)]
        for q in self.pane:
            self.panes.addWidget(q)
            v = q.view
            v.activated.connect(lambda k=q.k: (self._filebox and self._filebox.close_(), self.focus_pane(k)))
            v.pageChanged.connect(lambda _i, k=q.k: self._page_changed(k))
            v.selectionDone.connect(lambda k=q.k: self._selected(k))
            v.annotPicked.connect(lambda a, k=q.k: self._annot_picked(k, a))
            v.rectPicked.connect(self._rect)
            v.lineDrawn.connect(self._line)
            v.openLink.connect(self.open_link)
            v.jumpOther.connect(self._jump_other)
            v.scrolledBy.connect(lambda d, k=q.k: self._linked(k, d))
            v.cited.connect(lambda refs, at, v=v: self.show_references(v, refs, at))
            v.goOn.connect(self.go_on_listening)
            v.readRange.connect(lambda v=v: self.mark_selected_read(v))
            v.editing.connect(lambda ed, k=q.k: self._typing(k, ed))
            v.toolDone.connect(lambda: self.set_tool("select"))
            v.message.connect(lambda m: self.toast.say(m))
            v.verticalScrollBar().valueChanged.connect(lambda _v, k=q.k: self._moved(k))
            q.head.close.connect(lambda k=q.k: self.close_pane(k))
            q.head.named.connect(lambda k=q.k: (self.focus_pane(k), self.rename_doc()))
            v.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            v.customContextMenuRequested.connect(lambda p, k=q.k: self._view_menu(k, p))
        self.active = 0
        self.empty = self._start_page()
        self.mid = QStackedWidget()
        self.mid.addWidget(self.empty)
        self.mid.addWidget(self.panes)
        self._place_side()
        self.toast = Toast(root)
        self.selbar = SelectionBar(self.pane[0].view.viewport())
        self.selbar.act.connect(self.selection_action)
        self.abar = AnnotBar(self.pane[0].view.viewport(), th)
        self.abar.style.connect(self.restyle)
        self.abar.remove.connect(self._bin)
        self.abar.note.connect(self._note_edited)
        # panels -> actions
        p = self.panels
        p["contents"].go.connect(lambda i, y: self.view.jump(i, max(0, y - 26)))
        p["contents"].addHere.connect(self.bookmark_here)
        p["contents"].saveDoc.connect(self.save)
        p["thumbs"].go.connect(lambda i, y: self.view.jump(i, y))
        p["thumbs"].reorder.connect(self.reorder)
        p["thumbs"].insertPdf.connect(self.insert_pdf)
        p["thumbs"].extract.connect(self.extract_pages)
        p["figures"].go.connect(lambda i, r: self.view.show_rect(i, r))
        p["figures"].copyFig.connect(self.copy_figure)
        p["figures"].saveFigs.connect(self.save_figures)
        p["notes"].go.connect(self._go_note)
        p["notes"].export.connect(self.export_notes)
        p["notes"].removed.connect(lambda ids: self.doc.remove(*ids))
        p["search"].run.connect(self.search)
        p["search"].go.connect(self._go_hit)
        p["snapshot"].copy.connect(self.copy_image)
        p["snapshot"].save.connect(self.save_image)
        p["snapshot"].copyText.connect(lambda: (QGuiApplication.clipboard().setText(p["snapshot"].text.toPlainText()), self.toast.say("Text copied.")))
        p["snapshot"].changed.connect(self._make_snapshot)

    def _sep(self):
        w = QFrame()
        w.setFixedSize(13, 22)
        w.setStyleSheet("border-left: 1px solid rgba(130,145,155,.5); margin-left: 6px;")
        return w

    def _start_page(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addStretch(2)
        pic = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        from PySide6.QtGui import QPixmap
        pm = QPixmap(asset("icon.png"))
        if not pm.isNull():
            pm = pm.scaled(224, 224, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            pm.setDevicePixelRatio(2)
            pic.setPixmap(pm)
        lay.addWidget(pic)
        t = QLabel("Open a PDF to start reading", alignment=Qt.AlignmentFlag.AlignCenter)
        t.setStyleSheet("font-size: 20px; font-weight: 600;")
        lay.addWidget(t)
        lay.addWidget(QLabel("You can also drop PDF files anywhere in this window.", objectName="soft", alignment=Qt.AlignmentFlag.AlignCenter))
        lay.addSpacing(10)
        row = QHBoxLayout()
        row.addStretch()
        b = QPushButton("Open PDF\u2026", objectName="primary")
        b.clicked.connect(self.open_dialog)
        row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        lay.addSpacing(18)
        self.recent_box = QVBoxLayout()
        lay.addLayout(self.recent_box)
        lay.addStretch(3)
        return w

    def _fill_recent(self):
        while self.recent_box.count():
            x = self.recent_box.takeAt(0).widget()
            if x:
                x.deleteLater()
        rec = [p for p in self.set["recent"] if os.path.exists(p)][:6]
        if rec:
            self.recent_box.addWidget(QLabel("Recent", objectName="soft", alignment=Qt.AlignmentFlag.AlignCenter))
        for p in rec:
            from .listwindows import RecentButton
            b = RecentButton(self, p)
            b.clicked.connect(lambda _=False, p=p: self.open_files([p]))
            self.recent_box.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)

    def _place_side(self):
        """Put the list of open PDFs at the top, left or right."""
        t = self.set["tabs"]
        order = [self.left, self.mid, self.right]
        if t == "left":
            order.insert(0, self.side)
        elif t == "right":
            order.append(self.side)
        else:
            self.side.setParent(None)
        for i, w in enumerate(order):
            if self.body.indexOf(w) != i:
                self.body.insertWidget(i, w)
        for i, w in enumerate(order):
            self.body.setStretchFactor(i, 1 if w is self.mid else 0)
        self.side.setVisible(t != "top" and bool(self.docs) and not self.set["side_hidden"])
        self.strip.setVisible(t == "top" and bool(self.docs) and not self.set["side_hidden"])

    def _sizes(self):
        """Give each panel its remembered width."""
        want = {self.side: self.set["side_width"], self.left: self.set["panel_width"], self.right: self.set["right_width"]}
        ws = [self.body.widget(i) for i in range(self.body.count())]
        used = sum(want[w] for w in ws if w in want and w.isVisibleTo(self.body))
        total = max(600, self.body.width() - 24)
        self.body.setSizes([want[w] if w in want else max(320, total - used) for w in ws])

    def _keep_sizes(self):
        for i, w in enumerate(self.body.sizes()):
            q = self.body.widget(i)
            if w > 60 and q.isVisible():
                for k, x in (("side_width", self.side), ("panel_width", self.left), ("right_width", self.right)):
                    if q is x:
                        self.set[k] = w

    def _layout_state(self):
        self.set_split(self.set["split"], first=True)
        for side in ("left", "right"):
            k = self.set[side]
            getattr(self, side).setVisible(False)
            if k in self.panels and self.where[k] == side and k not in ("snapshot", "search"):
                self.show_panel(k, True)
            else:
                self.set[side] = ""
        self._refresh()
        QTimer.singleShot(0, self._sizes)
        self.body.splitterMoved.connect(lambda *_: self._keep_sizes())
        self.panes.splitterMoved.connect(self._keep_sash)

    def _keep_sash(self, *_):
        a, b = self.panes.sizes()
        if a and b:
            self.set["sash"] = a / (a + b)

    # ================================================================ menus
    def _menus(self):
        mb = self.menuBar()
        self.acts = {}

        def act(menu, name, fn, key=None, check=None, k=None):
            a = QAction(name, self)
            if key:
                a.setShortcuts([QKeySequence(x) for x in (key if isinstance(key, (list, tuple)) else [key])])
            if check is not None:
                a.setCheckable(True)
                a.setChecked(check)
            a.triggered.connect(lambda on=False: fn(on) if check is not None else fn())
            menu.addAction(a)
            self.addAction(a)
            if k:
                self.acts[k] = a
            return a
        v = lambda: self.view
        f = mb.addMenu("&File")
        act(f, "Open\u2026", self.open_dialog, "Ctrl+O")
        self.m_recent = f.addMenu("Open Recent")
        self.m_recent.aboutToShow.connect(self._recent_menu)
        self.m_groups = f.addMenu("Open Group")
        self.m_groups.aboutToShow.connect(self._groups_menu)
        act(f, "Reopen Closed PDF", self.reopen, "Ctrl+Shift+T")
        f.addSeparator()
        act(f, "Save", self.save, "Ctrl+S")
        act(f, "Save As\u2026", self.save_as, "Ctrl+Shift+S")
        act(f, "Export Notes to Word\u2026", lambda: self.export_notes("docx"))
        act(f, "All Notes as One Table\u2026", self.export_table)
        act(f, "Print\u2026", self.print_doc, "Ctrl+P")
        f.addSeparator()
        act(f, "Rename or Move\u2026", lambda: self.rename_doc(), "F2")
        act(f, "Show File in Folder", self.reveal)
        act(f, "Close PDF", lambda: self.close_doc(self.doc), "Ctrl+W")
        a = act(f, "Quit", self.close, "Ctrl+Q")
        a.setMenuRole(QAction.MenuRole.QuitRole)
        e = mb.addMenu("&Edit")
        act(e, "Undo", self.undo, "Ctrl+Z", k="undo")
        act(e, "Redo", lambda: self.doc and self.doc.redo(), ["Ctrl+Shift+Z", "Ctrl+Y"], k="redo")
        e.addSeparator()
        act(e, "Copy Text", self.copy_text, "Ctrl+C")
        act(e, "Copy as Image", self.copy_selection_image, "Ctrl+Shift+C")
        act(e, "Select All", lambda: v().select_all(), "Ctrl+A")
        e.addSeparator()
        act(e, "Find\u2026", lambda: self.find("one"), "Ctrl+F")
        act(e, "Find in All Open PDFs\u2026", lambda: self.find("all"), "Ctrl+Shift+F")
        act(e, "Next Match", lambda: self.panels["search"].step(1), ["F3", "Ctrl+Return"] if not MAC else ["Ctrl+G"])
        act(e, "Previous Match", lambda: self.panels["search"].step(-1), "Shift+F3")
        w = mb.addMenu("&View")
        for k, n in (("contents", "Contents"), ("thumbs", "Page Thumbnails"), ("figures", "Figures and Equations"), ("notes", "Notes")):
            act(w, n, lambda on, k=k: self.show_panel(k, on), {"contents": "F6", "thumbs": "F7", "figures": "F8", "notes": "F9"}[k], False, "p_" + k)
        w.addSeparator()
        for k, n, key in (("none", "One View", "Ctrl+1"), ("v", "Vertical Split", "Ctrl+2"), ("h", "Horizontal Split", "Ctrl+3")):
            act(w, n, lambda k=k: self.set_split(k), key)
        w.addSeparator()
        act(w, "Show the Open PDFs", self.show_list, "Ctrl+L", not self.set["side_hidden"], "list")
        act(w, "Lines Beside What You Heard", lambda on: self.show_marks("show_heard", on), None, bool(self.set["show_heard"]), "show_heard")
        act(w, "Lines Beside What You Read", lambda on: self.show_marks("show_read", on), None, bool(self.set["show_read"]), "show_read")
        w.addSeparator()
        act(w, "Zoom In", lambda: v().set_zoom(v().zoom * 1.15), ["Ctrl++", "Ctrl+="])
        act(w, "Zoom Out", lambda: v().set_zoom(v().zoom / 1.15), "Ctrl+-")
        act(w, "Fit Width", lambda: v().set_fit("width"), "Ctrl+0")
        act(w, "Fit Page", lambda: v().set_fit("page"), "Ctrl+9")
        act(w, "Fit One Column", lambda: v().set_fit("column"), "Ctrl+8")
        w.addSeparator()
        act(w, "Edit Contents", lambda: (self.show_panel("contents"), self.panels["contents"].set_edit(True)))
        act(w, "Add a Bookmark Here", self.bookmark_here, "Ctrl+B")
        w.addSeparator()
        act(w, "Go to Page\u2026", self.goto_page, "Ctrl+G" if not MAC else "Ctrl+Alt+G")
        act(w, "Go to Top", lambda: v().jump(0, 0), "Ctrl+Home")
        act(w, "Back to Where You Were", lambda: v().go_back(), "Alt+Left")
        act(w, "Forward", lambda: v().go_forward(), "Alt+Right")
        w.addSeparator()
        act(w, "Next PDF", lambda: self.cycle(1), "Ctrl+Tab" if not MAC else "Meta+Tab")
        act(w, "Previous PDF", lambda: self.cycle(-1), "Ctrl+Shift+Tab" if not MAC else "Meta+Shift+Tab")
        w.addSeparator()
        m = w.addMenu("Open PDFs At")
        g = QActionGroup(self)
        for k, n in (("top", "Top"), ("left", "Left"), ("right", "Right")):
            g.addAction(act(m, n, lambda _on, k=k: self.set_tabs(k), None, self.set["tabs"] == k, "tabs_" + k))
        m = w.addMenu("Colors")
        g = QActionGroup(self)
        for k, n in (("light", "Light"), ("sepia", "Sepia"), ("night", "Night")):
            g.addAction(act(m, n, lambda _on, k=k: self.set_theme(k), None, self.set["theme"] == k, "theme_" + k))
        act(w, "Full Screen", self.full_screen, "F11" if not MAC else "Ctrl+Meta+F")
        t = mb.addMenu("&Tools")
        sub = t.addMenu("Measure")
        act(sub, "Set Scale from a Scale Bar", lambda: self.set_tool("scale"))
        act(sub, "Measure a Distance", lambda: self.set_tool("measure"), "Ctrl+M" if not MAC else "Ctrl+Shift+M")
        act(sub, "Particle Sizes\u2026", self.show_sizes)
        act(sub, "Copy Measurements", self.copy_measures)
        act(sub, "Clear Measurements", self.clear_measures)
        act(t, "Read a Graph", lambda: self.set_tool("graph"))
        act(t, "Open a Saved Graph\u2026", lambda: self.open_graph())
        act(t, "Compare Curves\u2026", self.compare_curves)
        act(t, "Copy a Table", lambda: self.set_tool("table"))
        act(t, "Copy Citation (BibTeX)\u2026", self.cite)
        act(t, "Compare Two Versions\u2026", self.compare_pdfs)
        act(t, "Next Change", lambda: self.go_change(self._cmp["now"] + 1) if getattr(self, "_cmp", None) else None, "F4")
        act(t, "Previous Change", lambda: self.go_change(self._cmp["now"] - 1) if getattr(self, "_cmp", None) else None, "Shift+F4")
        t.addSeparator()
        act(t, "Read Aloud", self.read_aloud, "Ctrl+Shift+R")
        act(t, "Quick Listen", self.quick_listen)
        act(t, "Listening List\u2026", self.listening_list)
        act(t, "Saved Audio\u2026", self.audio_window)
        act(t, "Highlight What You Just Heard", self.mark_heard, "Ctrl+Shift+H")
        act(t, "Save as Audio\u2026", self.save_audio)
        act(t, "Word Libraries\u2026", self.libraries)
        act(t, "Find Terms in My Papers\u2026", self.collect_terms)
        act(t, "Sync My Devices\u2026", self.sync_window)
        act(t, "Recognize Text in Scanned Pages (OCR)\u2026", self.run_ocr)
        t.addSeparator()
        act(t, "Create Desktop Shortcut", self.create_shortcut)
        act(t, "Make PaperGlide the Default PDF Reader\u2026", self.make_default)
        act(t, "Open Settings Folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(folder())))
        h = mb.addMenu("&Help")
        from .manual import PAGES
        for i, (n, _) in enumerate(PAGES):
            act(h, n, lambda i=i: self.help(i), "F1" if i == 0 else None)
        h.addSeparator()
        act(h, "Check for Updates\u2026", self.check_updates)
        act(h, "Go Back to an Earlier Version\u2026", self.earlier_versions)
        act(h, "Python Packages\u2026", self.packages)
        act(h, "Reset All Settings\u2026", self.reset_settings)
        h.addSeparator()
        a = act(h, "About " + APP_NAME, self.about)
        a.setMenuRole(QAction.MenuRole.AboutRole)
        mb.setVisible(MAC)
        big = QMenu(self)
        for a in mb.actions():
            big.addAction(a)
        self.b_menu.setMenu(big)
        self.b_tools.setMenu(self._tools_menu(t, sub))
        # single-letter tools work while reading, not while typing
        self.keys = dict(V="select", S="snap", H="highlight", U="underline", T="text", P="pen", G="image", N="note", Q="eq", E="erase", C="column")

    def _tools_menu(self, t, sub):
        m = QMenu(self)
        by = {a.text().rstrip("\u2026"): a for a in t.actions()}
        for l in (("Measure", "Read a Graph", "Open a Saved Graph\u2026", "Compare Curves", "Copy a Table"), ("Copy Citation (BibTeX)", "Compare Two Versions"), ("Read Aloud", "Quick Listen", "Listening List", "Saved Audio")):
            if m.actions():
                m.addSeparator()
            for n in l:
                if n in by:
                    m.addAction(by[n])
        return m

    def keyPressEvent(self, e):
        k = e.text().upper()
        if k == " " and getattr(self, "reader", None) and self.reader.on:
            return self._reader_toggle()
        if k in self.keys and not e.modifiers() & ~Qt.KeyboardModifier.ShiftModifier and self.doc:
            if self.keys[k] == "column":
                self.view.set_fit("column")
            else:
                self.tool_clicked(self.keys[k])
            return
        super().keyPressEvent(e)

    # ================================================================ look
    def set_theme(self, k):
        self.set["theme"] = k
        self.apply_theme()

    def apply_theme(self):
        k = self.set["theme"]
        t = THEMES[k]
        app = QApplication.instance()
        pal = QPalette()
        for r, c in ((QPalette.ColorRole.Window, "bg"), (QPalette.ColorRole.WindowText, "ink"), (QPalette.ColorRole.Base, "card"), (QPalette.ColorRole.Text, "ink"),
                     (QPalette.ColorRole.Button, "field"), (QPalette.ColorRole.ButtonText, "ink"), (QPalette.ColorRole.Highlight, "accent"),
                     (QPalette.ColorRole.HighlightedText, "accentink"), (QPalette.ColorRole.PlaceholderText, "soft"), (QPalette.ColorRole.Link, "accent"),
                     (QPalette.ColorRole.AlternateBase, "panel"), (QPalette.ColorRole.ToolTipBase, "ink"), (QPalette.ColorRole.ToolTipText, "bg")):
            pal.setColor(r, QColor(t[c]))
        app.setPalette(pal)
        app.setStyleSheet(sheet(t))
        repaint_icons(self, k)
        for q in getattr(self, "pane", ()):
            q.head.title.theme = k
        if hasattr(self, "abar"):
            self.abar.look.set_theme(k)
        if hasattr(self, "b_ear"):
            self._mark_buttons()
        self.tabs.theme = k
        self.tabs.update()
        for q in self.pane:
            q.view.apply_theme()
        for w in self.panels.values():
            if hasattr(w, "pics"):
                w.pics.clear()
            if hasattr(w, "_sig") and isinstance(w, Contents):
                w._sig = None
                w.fill()
        self.side.refresh()
        if "theme_" + k in getattr(self, "acts", {}):
            self.acts["theme_" + k].setChecked(True)
        self._save_soon()

    def _view_popup(self):
        old = getattr(self, "_pop", None)
        if old is not None:
            self._pop = None
            old.deleteLater()
            self.b_view.setChecked(False)
            return
        p = self._pop = QFrame(self.centralWidget(), objectName="popup")
        lay = QVBoxLayout(p)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)
        for title, items, cur, fn in (("Open PDFs", [("top", "Top"), ("left", "Left"), ("right", "Right")], self.set["tabs"], self.set_tabs),
                                      ("Split", [("v", "Vertical"), ("h", "Horizontal")], self.set["split_default"], lambda k: self.set_split(k)),
                                      ("Colors", [("light", "Light"), ("sepia", "Sepia"), ("night", "Night")], self.set["theme"], self.set_theme)):
            lay.addWidget(QLabel(title, objectName="head"))
            lay.addWidget(segmented(items, cur, fn))
        lay.addWidget(QLabel("Your choices are kept when you close and reopen the app.", objectName="soft", wordWrap=True))
        p.setFixedWidth(300)
        p.adjustSize()
        g = self.b_view.mapTo(self.centralWidget(), QPoint(self.b_view.width(), self.b_view.height() + 6))
        p.move(g.x() - 300, g.y())
        p.show()
        p.raise_()
        self.b_view.setChecked(True)
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, o, e):
        p = getattr(self, "_pop", None)
        if p is None:
            QApplication.instance().removeEventFilter(self)
        elif e.type() == e.Type.MouseButtonPress and isinstance(o, QWidget) and o.window() is self:
            if not (o is p or p.isAncestorOf(o) or o is self.b_view):
                self._view_popup()
        elif e.type() == e.Type.KeyPress and e.key() == Qt.Key.Key_Escape:
            self._view_popup()
            return True
        return False

    def set_tabs(self, k):
        self._keep_sizes()
        self.set["tabs"] = k
        self._place_side()
        self.acts["tabs_" + k].setChecked(True)
        QTimer.singleShot(0, self._sizes)
        self._save_soon()

    def full_screen(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    # ================================================================ panes
    @property
    def view(self):
        return self.pane[self.active].view

    @property
    def doc(self):
        return self.view.doc

    @property
    def other(self):
        return self.pane[1 - self.active].view

    def split_on(self):
        return self.set["split"] != "none"

    def focus_pane(self, k):
        if k == self.active or (k == 1 and not self.split_on()):
            return
        self.active = k
        self._active_changed()

    def _active_changed(self):
        for q in self.pane:
            on = self.split_on() and q.k == self.active
            if q.property("active") != on:
                q.setProperty("active", on)
                q.style().unpolish(q)
                q.style().polish(q)
        for bar in (self.selbar, self.abar):
            if bar is self.abar:
                self.abar.flush()
            bar.hide()
            bar.setParent(self.view.viewport())
        self._doc_shown()

    def set_split(self, k, first=False):
        was = self.set["split"]
        self.set["split"] = k
        if k != "none":
            self.set["split_default"] = k
            self.panes.setOrientation(Qt.Orientation.Horizontal if k == "v" else Qt.Orientation.Vertical)
        for q, b in self.split_btn.items():
            b.setChecked(q == k)
        self.pane[1].setVisible(k != "none")
        self.pane[0].setVisible(True)
        self.b_link.setVisible(k != "none")
        for q in self.pane:
            q.head.b_x.setVisible(k != "none")
        if k == "none":
            if self.active == 1:                      # keep what was being read
                d, st = self.view.doc, self.view.state() if self.view.doc and self.view.doc.ready else None
                self.active = 0
                v = self.pane[0].view
                if d is not None and st:
                    v.states[d.id] = st
                    if v.doc is d:
                        v.doc = None
                    v.set_document(d)
            self.pane[1].view.set_document(None)
        elif self.pane[1].view.doc is None and self.pane[0].view.doc is not None:
            a, b = self.pane[0].view, self.pane[1].view
            if a.doc.ready:
                b.states[a.doc.id] = dict(a.state(), back=[], fit="auto")
            b.set_document(a.doc)
        s = self.set["sash"]
        if k != "none":
            QTimer.singleShot(0, lambda: self.panes.setSizes([int(1000 * s), int(1000 * (1 - s))]))
        if not first:
            self._active_changed()
            self._save_soon()
            if was != k:
                for q in self.pane:
                    QTimer.singleShot(30, q.view.request)

    def close_pane(self, k):
        self.active = 1 - k
        self.set_split("none")

    def _linked(self, k, d):
        if self.b_link.isChecked() and self.split_on():
            o = self.pane[1 - k].view
            if o.doc:
                o.scroll_by(d * o.zoom / self.pane[k].view.zoom)

    def _jump_other(self, page, y):
        d = self.sender().doc if isinstance(self.sender(), PageView) else self.doc
        if not self.split_on():
            self.set_split(self.set["split_default"])
        o = self.pane[1 - self.active].view
        if o.doc is not d:
            o.set_document(d)
        QTimer.singleShot(0, lambda: o.jump(page, max(0, y - 40)))

    # ================================================================ open PDFs
    def _doc_id(self, i):
        return next((d for d in self.docs if d.id == i), None)

    def page_of(self, d):
        for q in (self.pane[self.active], self.pane[1 - self.active]):
            if q.view.doc is d and d.ready:
                return q.view.current()
        st = self.pane[0].view.states.get(d.id) or self.pane[1].view.states.get(d.id) or self.set["positions"].get(d.path) or {}
        return int(st.get("page", 0))

    def open_dialog(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "Open PDF", self._dir(), "PDF files (*.pdf);;All files (*)")
        self.open_files(fs)

    def _dir(self):
        return self.set["last_dir"] if os.path.isdir(self.set["last_dir"]) else os.path.expanduser("~")

    def open_files(self, paths, group="", activate=True, quiet=False):
        """Open files as tabs; a file that is already open is shown."""
        last = None
        for p in paths:
            p = os.path.abspath(p)
            if p.lower().endswith(".pgraph"):
                QTimer.singleShot(0, lambda p=p: self.open_graph(p))
                continue
            if p.lower().endswith(".pgwords"):
                QTimer.singleShot(0, lambda p=p: self.libraries(p))
                continue
            d = next((d for d in self.docs if os.path.normcase(d.path) == os.path.normcase(p)), None)
            if d is None:
                if not os.path.isfile(p):
                    if not quiet:
                        self.toast.say("\u201c%s\u201d was not found." % os.path.basename(p))
                    continue
                d = Document(self.eng, self.cache, p, self)
                d.group = group or next((g for g, ps in self.set["groups"].items() if p in ps), "")
                d.titled.connect(lambda d=d: self._retitle(d))
                d.dirtyChanged.connect(lambda d=d: self._dirty(d))
                d.changed.connect(lambda d=d: self._changed(d))
                d.indexed.connect(lambda _n, d=d: self._indexed(d))
                d.loaded.connect(lambda d=d: self._loaded(d))
                d.failed.connect(lambda m, d=d: self._failed(d, m))
                d.needPassword.connect(lambda again, d=d: self._password(d, again))
                d.pagesChanged.connect(lambda d=d: self._pages_changed(d))
                self.docs.append(d)
                i = self.tabs.blockSignals(True)
                k = self.tabs.addTab(d.name)
                self.tabs.setTabData(k, d.id)
                self.tabs.setTabToolTip(k, d.path)
                self.tabs.blockSignals(i)
                if not quiet:
                    self.set["last_dir"] = os.path.dirname(p)
                r = self.set["recent"]
                self.set["recent"] = ([p] + [x for x in r if x != p])[:24]
            last = d
        if last is not None:
            self._docs_changed()
            if activate:
                self.activate(last)
            QTimer.singleShot(300, self._warm)
        return last

    def _warm(self):
        """Learn the titles of PDFs that are open but not shown yet, a few at a time."""
        todo = [d for d in self.docs if not d.ready and not d.loading and not d.error]
        for d in todo[:4]:
            d.load(prio=E.P_INDEX)
        if todo and not self._closing:
            QTimer.singleShot(120, self._warm)

    def activate(self, d, pane=None):
        if d is None:
            return
        v = self.pane[self.active if pane is None else pane].view
        if v.doc is not d:
            self.sync.note_place()
            if v.doc is not None:
                v.doc.pause_index()
            v.set_document(d)
        self.mid.setCurrentWidget(self.panes)
        self._doc_shown()

    def _doc_shown(self):
        d = self.doc
        if self._filebox is not None and self._filebox.d is not d:
            self._filebox.close_()
        i = next((i for i in range(self.tabs.count()) if d and self.tabs.tabData(i) == d.id), -1)
        b = self.tabs.blockSignals(True)
        self.tabs.setCurrentIndex(i)
        self.tabs.blockSignals(b)
        for q in self.pane:
            x = q.view.doc
            q.head.set_title(x.name if x else "")
            q.head.show_page(q.view.current() if x and x.ready else 0, x.n if x else 0)
        self.side.show_current(d)
        for k in ("contents", "thumbs", "figures", "notes"):
            p = self.panels[k]
            if p.isVisibleTo(self) and p.doc is not d:
                p.set_document(d)
            elif not p.isVisibleTo(self):
                p.doc = None
        if d and d.ready:
            d.want_outline()
            d.start_index()
        self._refresh()
        self._page_changed(self.active)
        if d:
            if d.file_changed():
                self._check_files()
            self.view.setFocus()
        self.setWindowTitle(("%s \u2013 " % d.name if d else "") + APP_NAME)
        self.selbar.hide()
        self._save_soon()
        self.sync.shown_doc(d)

    def _docs_changed(self):
        self.side.set_docs(self.docs, self.doc)
        on = bool(self.docs)
        self.strip.setVisible(on and self.set["tabs"] == "top" and not self.set["side_hidden"])
        self.side.setVisible(on and self.set["tabs"] != "top" and not self.set["side_hidden"])
        self.mid.setCurrentWidget(self.panes if on else self.empty)
        if not on:
            self._fill_recent()
        QTimer.singleShot(0, self._sizes)
        self._save_soon()

    def _tab_changed(self, i):
        if i >= 0:
            self.activate(self._doc_id(self.tabs.tabData(i)))

    def _tab_moved(self, a, b):
        self.docs = [self._doc_id(self.tabs.tabData(i)) for i in range(self.tabs.count())]
        self.side.set_docs(self.docs, self.doc)
        self._save_soon()

    def cycle(self, k):
        if len(self.docs) > 1 and self.doc in self.docs:
            self.activate(self.docs[(self.docs.index(self.doc) + k) % len(self.docs)])

    def _loaded(self, d):
        if d in [q.view.doc for q in self.pane]:
            self._doc_shown()
            r = d.recovery()
            if r:
                self._offer_recovery(d, r)
        else:
            d.first_page()
        self.papers.know(d)
        self.side.refresh()

    def _failed(self, d, msg):
        if d is self.doc:
            self.toast.say(msg, 5000)
        d.error = msg
        for q in self.pane:
            q.view.viewport().update()

    def _password(self, d, again):
        if d is not self.doc:
            d.error = "This PDF needs a password. Click here to enter it."
            return
        t, ok = QInputDialog.getText(self, "Password", ("That password did not work. Try again.\n\n" if again else "") +
                                     "\u201c%s\u201d is protected. Enter its password:" % d.name, QLineEdit.EchoMode.Password)
        if ok:
            d.error = ""
            d.load(t)
        else:
            self.close_doc(d)

    def _retitle(self, d):
        for i in range(self.tabs.count()):
            if self.tabs.tabData(i) == d.id:
                self.tabs.setTabText(i, d.name)
                self.tabs.setTabToolTip(i, d.title + "\n" + d.path)
        for q in self.pane:
            if q.view.doc is d:
                q.head.set_title(d.name)
        self.side.fill()
        self.side.show_current(self.doc)
        if d is self.doc:
            self.setWindowTitle("%s \u2013 %s" % (d.name, APP_NAME))

    def _dirty(self, d):
        (self.tabs.dirty.add if d.dirty else self.tabs.dirty.discard)(d.id)
        self.tabs.update()
        self.side.refresh()
        self._refresh()

    def _changed(self, d):
        if d is self.doc:
            if self.panels["notes"].isVisibleTo(self):
                self.panels["notes"].fill()
            if self.panels["thumbs"].isVisibleTo(self):
                self.panels["thumbs"].list.viewport().update()
            if self.abar.isVisible() and d.get(self.abar.aid) is not None:
                self.abar.look.load(d.get(self.abar.aid)["kind"], d.get(self.abar.aid))
            if self.abar.isVisible() and self.abar.aid and d.get(self.abar.aid) is None:
                self.abar.aid = None
                self.abar.hide()

    def _pages_changed(self, d):
        for q in self.pane:
            if q.view.doc is d:
                q.head.show_page(q.view.current(), d.n)
        if d is self.doc:
            self.panels["thumbs"].set_document(d)
            self.panels["figures"].pics.clear()
            self.panels["contents"].set_document(d)
            self.panels["figures"].set_document(d)
        d.start_index()
        self._section_at.pop(d.id, None)
        self.papers.pages_changed(d)

    def _indexed(self, d):
        if d is self.doc:
            for k in ("contents", "figures"):
                if self.panels[k].isVisibleTo(self):
                    self.panels[k].fill()
            self._page_changed(self.active)

    def _refresh(self):
        d = self.doc
        on = bool(d and d.ready)
        for b in list(self.side_btn.values()) + list(self.tool_btn.values()) + [self.b_tools, *self.split_btn.values()]:
            b.setEnabled(on)
        self.b_undo.setEnabled(on and (d.can_undo or any(x[0] is d for x in self._read_undo)))
        self.b_redo.setEnabled(on and d.can_redo)
        self.b_save.setEnabled(on and d.dirty)

    def _page_changed(self, k):
        if k != self.active or not self.doc or not self.doc.ready:
            return
        i = self.view.current()
        self.panels["thumbs"].follow(i)
        p, y = self.view.position()
        self.panels["contents"].follow(p, y)
        self.side.tree.viewport().update()
        self._save_soon()

    def _moved(self, k):
        if k == self.active:
            if self.selbar.isVisible():
                self._place_selbar()
            c = self.panels["contents"]
            if c.isVisible() and self.doc and self.doc.ready:
                c.follow(*self.view.position())
            if hasattr(self, "sync"):
                self.sync.moved()

    # ================================================================ closing, saving
    def close_doc(self, d, ask=True):
        if d is None:
            return False
        if d.moving:
            self.toast.say("The file is still being moved. One moment, please.")
            return False
        for q in self.pane:
            if q.view.doc is d and q.view._editor:
                q.view._editor.commit()
        if ask and d.dirty:
            r = self._ask_save(d)
            if r is None:
                return False
            if r:
                self.save(d, then=lambda: self.close_doc(d, False))
                return False
        self._remember(d)
        if d is self.doc:
            self.sync.note_place()
        i = self.docs.index(d)
        self.docs.remove(d)
        self._closed = (getattr(self, "_closed", []) + [d.path])[-20:]
        b = self.tabs.blockSignals(True)
        for k in range(self.tabs.count()):
            if self.tabs.tabData(k) == d.id:
                self.tabs.removeTab(k)
                break
        self.tabs.blockSignals(b)
        nxt = self.docs[min(i, len(self.docs) - 1)] if self.docs else None
        for q in self.pane:
            if q.view.doc is d:
                q.view.set_document(nxt if q.k == self.active or self.split_on() else None)
            q.view.states.pop(d.id, None)
        for p in self.panels.values():
            if p.doc is d:
                p.set_document(None)
        if self.shape_doc is d:
            self.shape = self.shape_doc = None
            self.panels["snapshot"].show_result(None, "")
        d.close()
        self._docs_changed()
        self._doc_shown()
        self.papers.closed(d)
        self.papers.worker.poke()
        d.deleteLater()
        return True

    def _ask_save(self, d):
        m = QMessageBox(self)
        m.setWindowTitle(APP_NAME)
        m.setText("Save your changes to \u201c%s\u201d?" % d.name)
        m.setInformativeText("Your markup is lost if you don't save it.")
        a = m.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        b = m.addButton("Don't save", QMessageBox.ButtonRole.DestructiveRole)
        m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        m.setDefaultButton(a)
        m.exec()
        return True if m.clickedButton() is a else False if m.clickedButton() is b else None

    def reopen(self):
        c = getattr(self, "_closed", [])
        if c:
            self.open_files([c.pop()])

    def _commit(self):
        for q in self.pane:
            if q.view._editor:
                q.view._editor.commit()
        if self.abar.isVisible():
            aid = self.abar.aid
            self.abar.flush()
            self.abar.aid = aid

    def save(self, d=None, then=None):
        d = d or self.doc
        if d is None or not d.ready:
            return
        self._commit()
        if not d.dirty:
            return then and then()
        self._write(d, d.path, then)

    def save_as(self, path=None):
        d = self.doc
        if d is None or not d.ready:
            return
        self._commit()
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Save as", d.path, "PDF files (*.pdf)")
        if path:
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            self._write(d, path)

    def _write(self, d, path, then=None):
        if d.moving:
            was = d.path
            return QTimer.singleShot(120, lambda: self._write(d, d.path if path == was else path, then))
        def done(err):
            if err:
                traceback.print_exception(err)
                self._message("\u201c%s\u201d could not be saved." % os.path.basename(path),
                              "The file or its folder may be read-only, or another program may be using it. Your changes are still here. "
                              "Try File \u203a Save As with another place.\n\n(%s)" % err)
                return
            self.toast.say("Saved.")
            for q in self.pane:
                if q.view.doc is d:
                    q.view.redraw()
            if path not in self.set["recent"]:
                self.set["recent"] = [path] + self.set["recent"][:23]
            if then:
                then()
        d.save_job(path, done)

    # ---------------------------------------------------------------- the file itself: another name, another folder
    def rename_doc(self, d=None):
        """Opens the panel under the name above the page."""
        d = d or self.doc
        if d is None or not d.ready:
            return
        if self._filebox is not None:
            again = self._filebox.d is d
            self._filebox.close_()
            if again:
                return
        self._commit()
        self.selbar.hide()
        c = self.centralWidget()
        b = self._filebox = FileBox(self, d, c)
        q = next((q for q in (self.pane[self.active], self.pane[1 - self.active]) if q.view.doc is d and q.isVisible()), None)
        at = q.head.mapTo(c, QPoint(6, q.head.height() + 2)) if q else self.panes.mapTo(c, QPoint(20, 44)) if self.panes.isVisible() else QPoint(40, 100)
        b.adjustSize()
        b.move(max(8, min(at.x(), c.width() - b.width() - 8)), at.y())
        b.show()
        b.raise_()
        b.name.setFocus()
        b.name.selectAll()

    def move_file(self, d, new, then=None, ask=True):
        """The PDF gets another name or folder; its places, marks, groups, audio and unsaved markup go with it."""
        new, old = os.path.abspath(new), d.path
        if new == old or d.moving:
            return
        if d.saving:                                             # first the one, then the other
            return QTimer.singleShot(120, lambda: d in self.docs and self.move_file(d, new, then, ask))
        other = next((q for q in self.docs if q is not d and os.path.normcase(q.path) == os.path.normcase(new)), None)
        if other:
            return self.toast.say("\u201c%s\u201d is open in another tab. Close it first." % os.path.basename(new), 5000)
        replace = False
        if os.path.exists(new) and not filebox.same(new, old):
            if ask:
                m = QMessageBox(QMessageBox.Icon.Warning, APP_NAME, "Replace \u201c%s\u201d?" % os.path.basename(new), QMessageBox.StandardButton.NoButton, self)
                m.setInformativeText("There is a file with this name in \u201c%s\u201d already. If you replace it, that file is lost." % os.path.basename(os.path.dirname(new)))
                yes = m.addButton("Replace", QMessageBox.ButtonRole.DestructiveRole)
                m.setDefaultButton(m.addButton(QMessageBox.StandardButton.Cancel))
                m.exec()
                if m.clickedButton() is not yes:
                    return
                replace = True
            else:
                return self.toast.say("There is a file with this name already.", 5000)

        def fin(ex):
            kept = isinstance(ex, filebox.Kept)
            if ex is not None and not kept:
                return self._message("\u201c%s\u201d could not be renamed or moved." % os.path.basename(old),
                                     "Nothing was changed. The file or the folder may be protected, or another program may be using the file.\n\n(%s)" % ex)
            self._file_moved(d, old, new)
            if then:
                then()
            if kept:
                return self._message("The file is at its new place, but the old one could not be removed.", "You can delete it yourself:\n%s" % old)
            a, b = os.path.dirname(old), os.path.dirname(new)
            self.toast.say("Renamed." if filebox.same(a, b) else "Moved to \u201c%s\u201d." % (os.path.basename(b) or b))
        d.move_job(new, replace, fin)

    def _file_moved(self, d, old, new):
        """Everything that remembers a PDF by its file name learns the new one."""
        s, was = self.set, os.path.normcase(old)
        name = lambda p: new if os.path.normcase(p) == was else p

        def once(l):
            out = []
            for p in map(name, l):
                if p not in out:
                    out.append(p)
            return out
        for k in ("recent", "open", "queue"):
            s[k] = once(s[k])
        for k in ("positions", "listened"):
            for p in [p for p in s[k] if os.path.normcase(p) == was]:
                s[k][new] = s[k].pop(p)
        for g, l in s["groups"].items():
            s["groups"][g] = once(l)
        self._closed = [name(p) for p in getattr(self, "_closed", [])]
        for pid, r in self.papers.recs.items():
            if os.path.normcase(r.get("path", "")) == was:
                r.update(path=new, name=d.name, title=d.title)
                self.papers.changed.emit(pid)
        self.papers.soon()
        d.titled.emit()
        self.save_state()

    def _message(self, text, more=""):
        m = QMessageBox(self)
        m.setWindowTitle(APP_NAME)
        m.setText(text)
        m.setInformativeText(more)
        m.exec()

    def _remember(self, d):
        for q in (self.pane[self.active], self.pane[1 - self.active]):
            if q.view.doc is d and d.ready:
                st = q.view.state()
                break
        else:
            st = self.pane[0].view.states.get(d.id) or self.pane[1].view.states.get(d.id)
        if st:
            pos = self.set["positions"]
            pos.pop(d.path, None)
            pos[d.path] = dict(st, back=[])
            while len(pos) > 400:
                del pos[next(iter(pos))]

    def _save_soon(self):
        if not self._closing and hasattr(self, "_save_later"):
            self._save_later.start()

    def save_state(self):
        for d in self.docs:
            self._remember(d)
        self._keep_sizes()
        s = self.set
        s["open"] = [d.path for d in self.docs]
        s["active"] = self.docs.index(self.doc) if self.doc in self.docs else 0
        s["geometry"] = bytes(self.saveGeometry().toBase64()).decode()
        s.save()

    def restore_session(self):
        ps = [p for p in self.set["open"] if os.path.isfile(p)]
        a = self.set["open"][self.set["active"]] if self.set["active"] < len(self.set["open"]) else None
        if ps:
            self.open_files(ps, activate=False, quiet=True)
            self.activate(next((d for d in self.docs if d.path == a), self.docs[0]))
            if self.split_on() and self.pane[1].view.doc is None:
                self.set_split(self.set["split"])
        self._docs_changed()

    def closeEvent(self, e):
        self._commit()
        if any(d.moving for d in self.docs):
            self.toast.say("A file is still being moved. One moment, please.")
            return e.ignore()
        dirty = [d for d in self.docs if d.dirty]
        if dirty and not getattr(self, "_force", False):
            if len(dirty) == 1:
                r = self._ask_save(dirty[0])
            else:
                m = QMessageBox(self)
                m.setWindowTitle(APP_NAME)
                m.setText("Save your changes to %d PDFs?" % len(dirty))
                m.setInformativeText(", ".join(d.name for d in dirty[:6]) + ("\u2026" if len(dirty) > 6 else ""))
                a = m.addButton("Save all", QMessageBox.ButtonRole.AcceptRole)
                b = m.addButton("Don't save", QMessageBox.ButtonRole.DestructiveRole)
                m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
                m.exec()
                r = True if m.clickedButton() is a else False if m.clickedButton() is b else None
            if r is None:
                self._after_close = None
                return e.ignore()
            if r:
                left = list(dirty)

                def nxt():
                    if left:
                        self.save(left.pop(0), then=nxt)
                    else:
                        self._force = True
                        self.close()
                nxt()
                return e.ignore()
        self.save_state()
        self._closing = True
        self._poll.stop()
        self._save_later.stop()
        if getattr(self, "reader", None):
            self.reader.stop()
        if self._ocr:
            self._ocr.cancel()
        self.papers.worker.close()
        self.papers.save()
        self.papers.store.flush()
        if self.sync.on:
            self.hide()
            self.sync.close()
            self.set.save()
        for d in self.docs:
            d.close()
        self.eng.shutdown()
        e.accept()
        last = getattr(self, "_after_close", None)
        if last:
            self._after_close = None
            before = getattr(self, "_before_older", None)
            if before:
                before()
            last()

    # ---------------------------------------------------------------- files that change on disk
    def _check_files(self):
        for d in {q.view.doc for q in self.pane if q.view.doc}:
            if not d.ready or not d.file_changed():
                continue
            now = d._stat()
            if getattr(d, "_seen", None) != now or now[1] == 0:      # still being written
                d._seen = now
                continue
            if d.dirty:
                if not self.banner.isVisible():
                    self.show_banner("\u201c%s\u201d was changed by another program, and you have markup that is not saved." % d.name,
                                     ("Load the new file", lambda d=d: d.refresh()), ("Keep mine", lambda d=d: setattr(d, "stamp", d._stat())))
            else:
                d.refresh()
                self.toast.say("The file changed on disk, so it was loaded again.")

    def show_banner(self, text, *buttons):
        while self.banner_btns.count():
            self.banner_btns.takeAt(0).widget().deleteLater()
        self.banner_text.setText(text)
        for n, fn in buttons:
            b = QPushButton(n)
            b.clicked.connect(lambda _=False, fn=fn: (self.banner.hide(), fn()))
            self.banner_btns.addWidget(b)
        self.banner.show()

    def _offer_recovery(self, d, r):
        self.show_banner("PaperGlide closed unexpectedly last time. Unsaved markup for \u201c%s\u201d was kept." % d.name,
                         ("Bring it back", lambda: d.restore(r)), ("Discard", d.clear_recovery))

    # ================================================================ panels
    def show_panel(self, k, on=True):
        side = self.where[k]
        st = getattr(self, side)
        self._keep_sizes()
        if on:
            st.setCurrentWidget(self.panels[k])
            st.setVisible(True)
            self.set[side] = k
            p = self.panels[k]
            if k not in ("snapshot", "search") and p.doc is not self.doc:
                p.set_document(self.doc)
            elif k == "figures":
                p.fill()
            if self.doc and self.doc.ready:
                self._page_changed(self.active)
        elif self.set[side] == k or st.currentWidget() is self.panels[k]:
            st.setVisible(False)
            self.set[side] = ""
            self.panels[k].doc = None
            if k == "search":
                for q in self.pane:
                    q.view.set_search(None)
        for n, b in self.side_btn.items():
            b.setChecked(self.set[self.where[n]] == n)
        for n in ("contents", "thumbs", "figures", "notes"):
            if "p_" + n in getattr(self, "acts", {}):
                self.acts["p_" + n].setChecked(self.set[self.where[n]] == n)
        if k == "search" and on:
            self.panels[k].box.setFocus()
            self.panels[k].box.selectAll()
        QTimer.singleShot(0, self._sizes)
        self._save_soon()

    # ================================================================ tools
    def tool_clicked(self, k):
        if not self.doc or not self.doc.ready:
            return
        s = self.set
        if k == "image":
            return self.sign()
        if k == "snap":
            k = {"text": "snap", "rect": "snaprect", "page": "snappage"}[s["snap"]]
        elif k == "underline":
            k = s["markup"]
        if k in MARKS and self.view.has_selection() and self.tool == "select":
            return self.view.mark_selection(k, s["colors"]["highlight" if k == "highlight" else "line"])      # act on what is selected
        self.set_tool(k)
        if k == "snap" and self.view.has_selection():
            self._selected(self.active)

    def set_tool(self, k):
        self._commit()
        self.tool = k
        group = {"snaprect": "snap", "snappage": "snap", "squiggly": "underline", "strike": "underline", "note": "text", "eq": "text", "erase": "pen",
                 **{x: "pen" for x in SHAPES}}.get(k, k)
        for n, b in self.tool_btn.items():
            b.setChecked(n == group)
        for q in self.pane:
            q.view.set_tool(k)
        self.selbar.hide()
        self._options(k, group)

    def _options(self, k, group):
        while self.opt.count():
            w = self.opt.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        th = self.set["theme"]

        def modes(items, on):
            f = QFrame(objectName="seg")
            f.setFixedHeight(37)
            l = QHBoxLayout(f)
            l.setContentsMargins(3, 3, 3, 3)
            l.setSpacing(2)
            for key, ic, tip in items:
                b = tool_button(ic, tip, th, True, 31, "segb", 18)
                b.setChecked(key == k)
                b.clicked.connect(lambda _=False, key=key: on(key))
                l.addWidget(b)
            self.opt.addWidget(f)

        self.opt_look = None

        def look():
            b = self.opt_look = StyleBar(th, 1, False, False)
            b.load(k, self._next_look(k))
            b.changed.connect(self.restyle)
            self.opt.addWidget(b)

        def note(t):
            self.opt.addWidget(QLabel(t, objectName="soft"))
        if group == "snap":
            modes([("snap", "snap", "Follow the text"), ("snaprect", "snaprect", "Rectangle"), ("snappage", "snappage", "Whole page")],
                  lambda x: (self.set.__setitem__("snap", {"snap": "text", "snaprect": "rect", "snappage": "page"}[x]), self.set_tool(x)))
            note({"snap": "Select from any word to any other word, equations included.", "snaprect": "Drag a rectangle around anything.",
                  "snappage": "Click a page."}[k])
        elif group == "highlight":
            look()
            note("Drag over words to highlight them.")
        elif group == "underline":
            modes([("underline", "ul", "Underline"), ("strike", "strike", "Strike through"), ("squiggly", "squig", "Wavy underline")],
                  lambda x: (self.set.__setitem__("markup", x), self.set_tool(x)))
            look()
        elif group == "text":
            modes([("text", "text", "Text on the page"), ("note", "note", "Sticky note (N)"), ("eq", "eq", "Equation, typed as LaTeX (Q)")], self.set_tool)
            look()
            if k == "eq":
                note("Click where the equation belongs.")
        elif group == "pen":
            modes([("pen", "pen", "Pen"), ("rect", "rect", "Box"), ("ellipse", "ellipse", "Ellipse"), ("line", "line", "Line"), ("arrow", "arrow", "Arrow"),
                   ("erase", "erase", "Eraser (E)")], self.set_tool)
            if k != "erase":
                look()
            else:
                note("Click or drag over drawings and markup to remove them.")
        elif k == "image":
            note("Click on the page to place it. Then drag to move it, or drag a corner to resize it.")
        elif k in ("scale", "measure"):
            modes([("scale", "ruler", "Set the scale from a scale bar"), ("measure", "line", "Measure a distance")], self.set_tool)
            note("Draw a line along the scale bar. Hold Shift for a straight line." if k == "scale" else self._measure_note())
            for n, fn in (("Sizes\u2026", self.show_sizes), ("Copy results", self.copy_measures), ("Clear", self.clear_measures)):
                b = QPushButton(n)
                b.clicked.connect(fn)
                self.opt.addWidget(b)
        elif k == "graph":
            note("Drag a rectangle around the whole graph, axis numbers included.")
        elif k == "table":
            note("Drag a rectangle around the table.")
        self.opt.addStretch(1)
        if k != "select":
            b = QPushButton("Done")
            b.setToolTip("Back to selecting (Esc)")
            b.clicked.connect(lambda: self.set_tool("select"))
            self.opt.addWidget(b)
        self.options.setVisible(k != "select")

    def _slider(self, name, lo, hi, val, per, fn):
        w = QWidget()
        l = QHBoxLayout(w)
        l.setContentsMargins(8, 0, 0, 0)
        l.addWidget(QLabel(name, objectName="soft"))
        s = QSlider(Qt.Orientation.Horizontal)
        s.setAccessibleName(name)
        s.setRange(int(lo * per), int(hi * per))
        s.setValue(int(val * per))
        s.setFixedWidth(120)
        t = QLabel("%g" % val)
        t.setFixedWidth(30)
        s.valueChanged.connect(lambda v: (fn(v / per), t.setText("%g" % (v / per))))
        l.addWidget(s)
        l.addWidget(t)
        return w

    # ================================================================ selecting
    def _selected(self, k):
        v = self.pane[k].view
        self.active = k if self.split_on() else 0
        if not v.has_selection():
            return self.selbar.hide()
        if v.tool == "snap":
            v.selected_shape(lambda sh: self._snap(v.doc, sh))
            v.selected_text(lambda t: self.panels["snapshot"].text.setPlainText(t))
            self.show_panel("snapshot")
            return
        self._place_selbar()

    def _place_selbar(self):
        v = self.view
        s = v.ordered()
        pt = v.doc.texts.get(s[1][0]) if s else None
        q = v.selection_on(s[1][0], pt) if pt else None
        r = textlayout.sel_rects(pt, *q) if q else []
        if not r:
            return self.selbar.hide()
        b = v.screen_rect(s[1][0], r[-1])
        self.selbar.setParent(v.viewport())
        self.selbar.adjustSize()
        w, h = self.selbar.width(), self.selbar.height()
        x = max(6, min(b.right() - w * .6, v.viewport().width() - w - 6))
        y = b.bottom() + 10
        if y + h > v.viewport().height() - 4:
            y = max(6, min(b.top() - h - 10, v.viewport().height() - h - 64))
        self.selbar.move(int(x), int(y))
        self.selbar.show()
        self.selbar.raise_()

    def selection_action(self, k):
        v, c = self.view, self.set["colors"]
        if k == "copy":
            self.copy_text()
        elif k == "lines":
            v.selected_text(lambda t: (QGuiApplication.clipboard().setText(t), self.toast.say("Text copied with its line breaks.")), join=False)
        elif k == "image":
            self.copy_selection_image()
        elif k == "save":
            v.selected_shape(lambda sh: self._snap(v.doc, sh, then=self.save_image))
        elif k in MARKS:
            v.mark_selection(k, c["highlight" if k == "highlight" else "line"])
        elif k == "note":
            n = len(v.doc.annots)
            v.mark_selection("highlight", c["highlight"])
            QTimer.singleShot(0, lambda: v.pick(v.doc.annots[-1]["id"]) if len(v.doc.annots) > n else None)
            QTimer.singleShot(30, lambda: self.abar.edit.setFocus())
        elif k in ("toc", "toc1"):
            self.add_to_contents(k == "toc1")
        elif k == "sayas":
            v.selected_text(self.say_like)
        elif k == "speak":
            s = v.ordered()
            self.read_aloud(s[0][0], s[0][1])
        elif k in ("find", "web"):
            def go(t):
                t = " ".join(t.split())[:200]
                if k == "web":
                    QDesktopServices.openUrl(QUrl("https://www.google.com/search?q=" + urllib.parse.quote(t)))
                else:
                    self.panels["search"].box.setText(t)
                    self.find("all")
            v.selected_text(go)
        self.selbar.hide()

    def add_to_contents(self, sub=False):
        """The selected words become a section of the contents."""
        v, d = self.view, self.doc
        s = v.ordered()

        def go(t):
            t = " ".join(t.split())[:160]
            pt = d.text(s[0][0])
            r = textlayout.sel_rects(pt, s[0][1], min(len(pt.chars), s[0][1] + 3)) if pt else []
            if t:
                self.show_panel("contents")
                self.panels["contents"].add_entry(t, s[0][0], r[0][1] - 4 if r else 0.0, 1 if sub else 0)
                self.toast.say("Added to the contents. Save the PDF to keep it.")
        v.selected_text(go)

    def bookmark_here(self):
        """A place without a heading: the name can be typed at once."""
        if not self.doc or not self.doc.ready:
            return
        p, y = self.view.position()
        self.show_panel("contents")
        c = self.panels["contents"]
        c.add_entry("Bookmark, page %d" % (p + 1), p, y)
        QTimer.singleShot(60, c.rename)

    def copy_text(self):
        w = QApplication.focusWidget()
        if isinstance(w, QLineEdit) or hasattr(w, "toPlainText"):
            return w.copy()
        v = self.view
        if v.has_selection():
            v.selected_text(lambda t: (QGuiApplication.clipboard().setText(t), self.toast.say("Text copied.", 1400)))
        elif v.active_annot and self.doc.get(v.active_annot):
            a = self.doc.get(v.active_annot)
            t = a.get("quote") or a.get("text") or a.get("tex") or a.get("note")
            if t:
                QGuiApplication.clipboard().setText(t)
                self.toast.say("Text copied.", 1400)

    def copy_selection_image(self):
        v = self.view
        if v.has_selection():
            v.selected_shape(lambda sh: self._snap(v.doc, sh, then=self.copy_image))

    # ---------------------------------------------------------------- pictures
    def _snap(self, doc, shape, then=None):
        """Remember an area [(page, rect, holes)] and draw it."""
        if shape:
            self.shape, self.shape_doc = shape, doc
            self._make_snapshot(then)

    def compose(self, doc, shape, dpi, clear):
        """Function for the engine: the exact area as one picture."""
        did = doc.id
        w = max(r[2] - r[0] for _, r, _ in shape)
        h = sum(r[3] - r[1] for _, r, _ in shape)
        k = min(dpi / 72, (160e6 / (w * h)) ** .5, 30000 / max(w, h))

        def work(e, j):
            parts = []
            for page, r, holes in shape:
                im = e.render(did, page, k, r, transparent=clear, annots=False)
                if holes:
                    q = QPainter(im)
                    q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
                    for a in holes:
                        q.fillRect(QRectF((a[0] - r[0]) * k, (a[1] - r[1]) * k, (a[2] - a[0]) * k, (a[3] - a[1]) * k).toAlignedRect(),
                                   QColor(255, 255, 255, 0 if clear else 255))
                    q.end()
                parts.append(im)
            out = parts[0]
            if len(parts) > 1:
                gap = int(4 * k)
                out = QImage(max(p.width() for p in parts), sum(p.height() for p in parts) + gap * (len(parts) - 1), parts[0].format())
                out.fill(QColor(255, 255, 255, 0 if clear else 255))
                q = QPainter(out)
                y = 0
                for p in parts:
                    q.drawImage(0, y, p)
                    y += p.height() + gap
                q.end()
            m = round(k * 72 / .0254)
            out.setDotsPerMeterX(m)
            out.setDotsPerMeterY(m)
            return out
        return work

    def _make_snapshot(self, then=None):
        if not self.shape or self.shape_doc not in self.docs:
            return
        p = self.panels["snapshot"]
        s = self.set

        def done(j):
            if j.error:
                return self.toast.say("The picture could not be made: %s" % j.error)
            self.snap_img = im = j.result
            t = p.text.toPlainText()
            p.show_result(im, t, "%d \u00d7 %d pixels at %d dpi" % (im.width(), im.height(), round(im.dotsPerMeterX() * .0254)))
            if then:
                then()
        self.eng.submit(self.compose(self.shape_doc, self.shape, s["dpi"], s["bg"] == "clear"), E.P_VISIBLE, done)

    def to_clipboard(self, im):
        m = QMimeData()
        m.setImageData(im)
        m.setData("image/png", QByteArray(dialogs.png_bytes(im)))
        QGuiApplication.clipboard().setMimeData(m)

    def copy_image(self):
        if self.snap_img is not None:
            self.to_clipboard(self.snap_img)
            self.toast.say("Image copied: %d \u00d7 %d pixels." % (self.snap_img.width(), self.snap_img.height()), 1800)

    def save_image(self, path=None):
        if not self.shape:
            return
        ext = {"png": "png", "tiff": "tif", "pdf": "pdf"}
        f = self.set["fmt"]
        flt = {"png": "PNG picture (*.png)", "tiff": "TIFF picture (*.tif *.tiff)", "pdf": "PDF, sharp at any size (*.pdf)"}
        if path is None:
            name = "%s p%d.%s" % (self.shape_doc.name, self.shape[0][0] + 1, ext[f])
            path, sel = QFileDialog.getSaveFileName(self, "Save image", os.path.join(self._dir(), name), ";;".join(flt.values()), flt[f])
            if not path:
                return
            if not os.path.splitext(path)[1]:
                path += "." + ext[next((k for k, v in flt.items() if v == sel), f)]
        self.set["last_dir"] = os.path.dirname(path)
        self._save_shape(self.shape_doc, self.shape, path, lambda err: self.toast.say("Could not save the image: %s" % err if err else "Image saved."))

    def _save_shape(self, doc, shape, path, done, dpi=None):
        if path.lower().endswith(".pdf"):
            src, pw = doc.work, doc.password
            pg = shape[0][0]
            blocks = [(r, h) for p, r, h in shape if p == pg]
            job = lambda e, j: saver.vector_crop(src, path, pg, blocks, pw)
        else:
            make = self.compose(doc, shape, dpi or self.set["dpi"], self.set["bg"] == "clear")

            def job(e, j):
                im = make(e, j)
                if not im.save(path):
                    raise OSError("the picture could not be written")
        self.eng.submit(job, E.P_VISIBLE, lambda j: done(j.error))

    def _rect(self, tool, page, r):
        d = self.sender().doc if isinstance(self.sender(), PageView) else self.doc
        rect_ = r
        if tool == "snaprect":
            self.panels["snapshot"].text.setPlainText("")
            self.show_panel("snapshot")

            def text(tx):
                pt = tx[page]
                r_page, r = rect_, tx[page].rect_in(rect_)
                idx = [i for i in range(len(pt.chars)) if pt.box[i][2] > pt.box[i][0] and r[0] <= (pt.box[i][0] + pt.box[i][2]) / 2 <= r[2]
                       and r[1] <= (pt.box[i][1] + pt.box[i][3]) / 2 <= r[3]]
                out = []
                for ln in textlayout.lines_of(pt):
                    q = [i for i in idx if ln.a <= i < ln.b]
                    if q:
                        out.append(textlayout.clean_text(pt, q[0], q[-1] + 1))
                self.panels["snapshot"].text.setPlainText("\n".join(out))
                self._snap(d, [(page, r_page, [])])
            self.view.with_texts([page], text)
        elif tool == "table":
            def go(tx):
                rows = textlayout.table(tx[page], r)
                if not rows:
                    return self.toast.say("No text was found in this area. For a scanned page, use Tools \u203a Recognize Text first.")
                dialogs.TableDialog(self, rows, self._dir()).exec()
                self.set_tool("select")
            self.view.with_texts([page], go)
        elif tool == "graph":
            self.read_graph(d, page, r)

    def read_graph(self, d, page, r):
        """Opens the graph reader for a part of a page."""
        from . import graphdialog, graphread
        k = min(4.0, 2200 / max(r[2] - r[0], r[3] - r[1]))
        r = tuple(float(v) for v in r)

        def job(e, j):
            im, words = e.render(d.id, page, k, r, annots=False), graphread.words_from_page(e.text(d.id, page), r, k)
            from . import colorfield
            try:
                f = colorfield.field(_pixels(im), words)
            except Exception:                                        # then it is read as curves
                f = None
            return im, words, f

        def got(j):
            if j.error or j.result is None:
                return self.toast.say("The graph could not be read.")
            im, words, f = j.result
            self.set_tool("select")

            def curves():
                self.graph = graphdialog.GraphDialog(self, im, self.set["theme"], self._dir(), words, ocr.available(), d.name, lambda w: colors(w, None))
                self.graph.open()

            def colors(words, f):
                from . import colorfield
                from .plots import FieldDialog
                a = _pixels(im)
                f = f or colorfield.field(a, words)
                self.graph = FieldDialog(self, im, a, words, f, d.name, curves)
                self.graph.open()
            colors(words, f) if f and f["x"].ready and f["y"].ready else curves() if not f else self._color_words(im, words, f, colors)
        self.eng.submit(job, E.P_VISIBLE, got)

    def open_graph(self, path=None):
        """A graph that was saved in the middle of the work."""
        from . import graphdialog
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open a saved graph", self._dir(), "PaperGlide graph (*.pgraph)")
        if not path:
            return
        try:
            im, w = graphdialog.GraphDialog.read_work(path)
        except ValueError as ex:
            return self.toast.say(str(ex))
        self.graph = graphdialog.GraphDialog(self, im, self.set["theme"], os.path.dirname(os.path.abspath(path)), paper=w["paper"], work=w)
        self.graph.open()

    def _color_words(self, im, words, f, show):
        """The numbers are part of the picture: they are recognized first."""
        if not ocr.available() or len(words) > 3:
            return show(words, f)
        self.toast.say("Recognizing the numbers\u2026")
        self.eng.submit(lambda e, j: ocr.words_in(_pixels(im)), E.P_VISIBLE, lambda j: show(j.result or words, None if j.result else f))

    def compare_curves(self):
        from .plots import CompareWindow
        if not self.set["curves"]:
            return self._message("No curves are kept yet.", "Open a graph with Tools \u203a Read a Graph and click \u201cKeep to compare\u201d. Curves from different papers can then be shown together here.")
        self._cw = CompareWindow(self)
        self._cw.show()

    def show_sizes(self):
        """A histogram of what was measured."""
        from .plots import SizesWindow
        v = self._values() if self.doc else []
        same = [x[1] for x in v if x[2] == v[-1][2]] if v else []
        if len(same) < 2:
            return self.toast.say("Measure at least two particles first (Tools \u203a Measure).")
        self._sw = SizesWindow(self, self.doc.name, same, v[-1][2])
        self._sw.show()

    # ---------------------------------------------------------------- measuring
    def _line(self, tool, page, a, b):
        import math
        d = self.sender().doc if isinstance(self.sender(), PageView) else self.doc
        if tool == "scale":
            g = dialogs.ScaleDialog(self, self._scale_text)
            if g.exec():
                self.apply_scale(d, page, a, b, g.value, g.unit, g.all.isChecked())
        else:
            d.measures.append(dict(page=page, a=a, b=b))
            self._options("measure", "measure")
            self.view.viewport().update()

    def apply_scale(self, d, page, a, b, value, unit, everywhere=False):
        import math
        self._scale_text = "%g %s" % (value, unit)
        if everywhere:
            d.measure.clear()
        d.measure["all" if everywhere else page] = (math.dist(a, b) / value, unit)
        self.set_tool("measure")

    def _values(self):
        import math
        d = self.doc
        out = []
        for m in d.measures:
            sc = d.measure.get(m["page"]) or d.measure.get("all")
            L = math.dist(m["a"], m["b"])
            out.append((m["page"] + 1, L / sc[0] if sc else L / 72 * 25.4, sc[1] if sc else "mm on the page"))
        return out

    def _measure_note(self):
        v = self._values() if self.doc else []
        same = [x for x in v if x[2] == v[-1][2]] if v else []
        if not v:
            return "Draw a line across a particle." if self.doc and self.doc.measure else "Set the scale first, then draw lines across particles."
        q = [x[1] for x in same]
        mean = sum(q) / len(q)
        sd = (sum((x - mean) ** 2 for x in q) / (len(q) - 1)) ** .5 if len(q) > 1 else 0
        return "%d measured: average %.4g %s" % (len(q), mean, same[0][2]) + (", standard deviation %.3g" % sd if len(q) > 1 else "")

    def copy_measures(self):
        v = self._values() if self.doc else []
        if v:
            QGuiApplication.clipboard().setText("page\tlength\tunit\n" + "\n".join("%d\t%.6g\t%s" % x for x in v))
            self.toast.say("%d measurements copied. Paste them into Excel." % len(v))

    def clear_measures(self):
        if self.doc:
            self.doc.measures.clear()
            self.view.viewport().update()
            if self.tool in ("measure", "scale"):
                self._options(self.tool, self.tool)

    # ---------------------------------------------------------------- signature
    def sign(self):
        g = dialogs.SignDialog(self, self.set)
        if g.exec() and g.result_png:
            self.place_image(g.result_png)
        else:
            self.set_tool(self.tool if self.tool != "image" else "select")

    def place_image(self, png):
        im = QImage.fromData(png)
        for q in self.pane:
            q.view.pending_image = (png, im.height() / max(1, im.width()))
        self.set_tool("image")

    # ---------------------------------------------------------------- one piece of markup
    def _annot_picked(self, k, aid):
        v = self.pane[k].view
        if k != self.active:
            return
        a = v.doc.get(aid) if aid and v.doc else None
        if self._typed() is not None:
            return
        if not a or v.tool != "select" and v.tool not in SHAPES or (v.drag and v.drag[0] == "move" and v.drag[4]):
            if self.abar.isVisible():
                self.abar.flush()
                self.abar.hide()
            return
        if v.drag and v.drag[4]:
            return
        self.abar.setParent(v.viewport())
        self.abar.load(v.doc.get(aid))
        self._place_abar(v, v.screen_rect(a["page"], paint.bounds(a)))

    def _place_abar(self, v, b):
        w, h = self.abar.width(), self.abar.height()
        x = max(6, min(b.center().x() - w / 2, v.viewport().width() - w - 6))
        y = b.bottom() + 12
        if y + h > v.viewport().height() - 6:
            y = b.top() - h - 12
        if y < 6:
            y = max(6, min(v.viewport().height() - h - 6, b.bottom() + 12))
        self.abar.move(int(x), int(y))
        self.abar.show()
        self.abar.raise_()

    # ---- the look of markup: one way for what is typed, selected, or made next
    def _typed(self):
        """The box that is being typed in, or None."""
        ed = self.view._editor
        return ed if isinstance(ed, TextEditor) and not ed.done else None

    def _typing(self, k, ed):
        if k != self.active:
            return
        if ed is None:
            if self.abar.isVisible() and not self.abar.aid:
                self.abar.hide()
            return
        v = self.pane[k].view
        a = ed.look()
        g = QRectF(ed.geometry())
        if not self.abar.isVisible() or self.abar.aid or self.abar.parent() is not v.viewport():
            self.abar.flush()
            self.abar.setParent(v.viewport())
        self.abar.load(dict(a, id=None))
        self._place_abar(v, g)

    def restyle(self, k, x):
        """A choice in the bar beside a piece of markup or in the row below the tools. It counts for this piece and for the next ones."""
        S, ed = self.set["styles"], self._typed()
        a = self.doc.get(self.view.active_annot) if self.doc and self.view.active_annot else None
        kind = "text" if ed else a["kind"] if a else self.tool
        group = GROUP.get(kind)
        if group is None:
            return
        if k != "kind":
            if group == "mark" and k == "color":
                self.set["colors"]["highlight" if kind == "highlight" else "line"] = x
            elif group == "note":
                self.set["colors"]["note"] = x
            elif k in S.get(group, {}):
                S[group][k] = float(x) if isinstance(S[group][k], float) else x
        elif not ed and not a:
            return self.set_tool(x)
        if k == "edit":
            return self.view.edit_text(a, (a["page"], *a["rect"][:2])) if a else None
        if ed:
            ed.set_style(k, x)
        elif a:
            kw = {k: x}
            if a["kind"] == "eq" and k == "size":
                kw["rect"] = equation.fitted(a, size=float(x))
            if a["kind"] == "text" and k in textbox.STYLE:
                kw["rect"] = tuple(map(float, textbox.fitted(dict(a, **kw))))
            self.doc.modify(a["id"], **kw)
            self.view._reposition()
        if getattr(self, "opt_look", None) is not None and GROUP.get(self.tool) == group:
            self.opt_look.load(self.tool, self._next_look(self.tool))
        self._save_soon()

    def _next_look(self, k):
        """How the next piece of this kind will look."""
        g, c = GROUP[k], self.set["colors"]
        if g == "mark":
            return dict(self.set["styles"]["mark"], color=c["highlight" if k == "highlight" else "line"])
        return dict(color=c["note"]) if g == "note" else dict(self.set["styles"][g])

    def _bin(self):
        ed = self._typed()
        if ed:
            tool = self.view.tool
            ed.drop()
            return self.set_tool("select") if tool == "text" else None
        if self.doc:
            self.doc.remove(self.abar.aid)

    def _note_edited(self, t):
        if self.doc and self.doc.get(self.abar.aid):
            self.doc.modify(self.abar.aid, note=t)

    def _go_note(self, aid):
        a = self.doc.get(aid)
        if a:
            self.view.show_rect(a["page"], paint.bounds(a))
            self.view.pick(aid)

    # ================================================================ menus on the page and tabs
    def _view_menu(self, k, pos):
        self.focus_pane(k)
        v = self.view
        if not self.doc or not self.doc.ready:
            return
        m = QMenu(self)
        h = v.to_page(QPointF(pos))
        a = v._annot_at(h) if v.on_page(h) else None
        if v.has_selection():
            for key, n in (("copy", "Copy Text"), ("image", "Copy as Image"), ("save", "Save as Image\u2026"), (None, None), ("highlight", "Highlight"),
                           ("underline", "Underline"), ("strike", "Strike Through"), ("note", "Highlight and Add a Note"), (None, None),
                           ("toc", "Add to Contents"), ("toc1", "Add to Contents as a Subsection"), (None, None), ("speak", "Read Aloud from Here"), ("sayas", "Say It Like This\u2026"),
                           ("find", "Find in All Open PDFs"), ("web", "Search the Web")):
                m.addSeparator() if key is None else m.addAction(n, lambda key=key: self.selection_action(key))
        elif a:
            typed = a["kind"] in ("text", "eq")
            m.addAction("Edit" if typed else "Color and Note", lambda: v.edit_text(a, h) if typed else v.pick(a["id"]))
            if a["kind"] == "eq":
                m.addAction("Copy LaTeX", lambda: QGuiApplication.clipboard().setText(a["tex"]))
            m.addAction("Delete", lambda: self.doc.remove(a["id"]))
        else:
            m.addAction("Copy This Page as Image", lambda: self._snap(self.doc, [(h[0], (0, 0, *map(float, self.doc.sizes[h[0]])), [])], self.copy_image))
            m.addAction("Fit One Column", lambda: v.fit_column(h[1]))
            fig = next((f for f in self.doc.index.figures if f[2] == h[0] and f[3][0] <= h[1] <= f[3][2] and f[3][1] <= h[2] <= f[3][3]), None)
            if fig:
                g = dict(name="%s %s" % fig[:2], page=fig[2], rect=tuple(fig[3]), px=fig[5])
                m.addAction("Copy %s as Image" % g["name"], lambda: self.copy_figure(g))
                if fig[0] == "Figure":
                    m.addAction("Read the Graph in %s" % g["name"], lambda: self.read_graph(self.doc, g["page"], g["rect"]))
            m.addSeparator()
            m.addAction("Add a Bookmark Here", self.bookmark_here)
            m.addAction("Back to Where You Were", v.go_back).setEnabled(bool(v.back))
            m.addAction("Go to Top", lambda: v.jump(0, 0))
        m.exec(v.mapToGlobal(pos))

    def _tab_menu(self, pos):
        i = self.tabs.tabAt(pos)
        if i >= 0:
            self.doc_menu(self._doc_id(self.tabs.tabData(i)), self.tabs.mapToGlobal(pos))

    def doc_menu(self, d, at):
        m = QMenu(self)
        m.addAction("Open in Split View", lambda: self.open_split(d))
        g = m.addMenu("Group")
        for n in self.set["group_order"]:
            x = g.addAction(n, lambda n=n: self.set_group([d], n))
            x.setCheckable(True)
            x.setChecked(d.group == n)
        if self.set["group_order"]:
            g.addSeparator()
        g.addAction("New Group\u2026", lambda: self.new_group([d]))
        if d.group:
            g.addAction("Remove from \u201c%s\u201d" % d.group, lambda: self.set_group([d], ""))
        m.addSeparator()
        pid = self.papers.pid(d)
        if pid:
            P, W = self.papers, self.papers.worker
            if not P.whole(pid):
                m.addAction("Do Not Prepare Audio First" if pid in W.first else "Prepare Audio First", lambda: self.prepare_first(pid, pid not in W.first))
            if self.sync.on and self.set["audio_sync"] == "chosen":
                a = m.addAction("Send Audio to My Devices")
                a.setCheckable(True)
                a.setChecked(bool(P.recs[pid].get("send")))
                a.toggled.connect(lambda on: self.send_audio(pid, on))
            if P.heard_share(pid):
                m.addAction("Mark as Not Heard", lambda: self.mark_unheard(pid))
            if P.read_share(pid):
                m.addAction("Mark as Not Read", lambda: self.mark_unheard(pid, True, True))
            if P.store.names(pid):
                m.addAction("Delete Saved Audio", lambda: self.forget_audio(pid))
            m.addSeparator()
        m.addAction("Rename or Move\u2026", lambda: self.rename_doc(d))
        m.addAction("Copy File Path", lambda: QGuiApplication.clipboard().setText(d.path))
        m.addAction("Show File in Folder", lambda: self.reveal(d))
        m.addSeparator()
        m.addAction("Close", lambda: self.close_doc(d))
        m.addAction("Close the Others", lambda: [self.close_doc(x) for x in list(self.docs) if x is not d])
        m.exec(at)

    def open_split(self, d):
        if not self.split_on():
            self.set_split(self.set["split_default"])
        self.activate(d, 1 - self.active)
        self.focus_pane(1 - self.active)

    # ---------------------------------------------------------------- groups
    def new_group(self, docs, name=None):
        if name is None:
            name, ok = QInputDialog.getText(self, "New group", "Name of the group:")
            if not ok:
                return
        name = name.strip()
        if name:
            if name not in self.set["group_order"]:
                self.set["group_order"].append(name)
            self.set["groups"].setdefault(name, [])
            self.set_group(docs, name)

    def set_group(self, docs, name):
        for d in docs:
            for g in self.set["groups"].values():
                if d.path in g:
                    g.remove(d.path)
            d.group = name
            if name:
                self.set["groups"].setdefault(name, []).append(d.path)
        self.side.fill()
        self._save_soon()
        if name and self.set["tabs"] == "top":
            self.toast.say("Added to \u201c%s\u201d. Reopen it any time with File \u203a Open Group." % name)

    def group_menu(self, g, at):
        m = QMenu(self)
        m.addAction("Rename\u2026", lambda: self.rename_group(g))
        m.addAction("Close These PDFs (the group is kept)", lambda: [self.close_doc(d) for d in list(self.docs) if d.group == g])
        m.addAction("Delete the Group (the PDFs stay)", lambda: self.delete_group(g))
        m.exec(at)

    def rename_group(self, g, name=None):
        if name is None:
            name, ok = QInputDialog.getText(self, "Rename group", "Name of the group:", text=g)
            if not ok:
                return
        name = name.strip()
        s = self.set
        if name and name != g and name not in s["groups"]:
            s["groups"][name] = s["groups"].pop(g, [])
            s["group_order"][s["group_order"].index(g)] = name
            for d in self.docs:
                if d.group == g:
                    d.group = name
            self.side.fill()
            self._save_soon()

    def delete_group(self, g):
        self.set["groups"].pop(g, None)
        self.set["group_order"].remove(g)
        for d in self.docs:
            if d.group == g:
                d.group = ""
        self.side.fill()
        self._save_soon()

    def _groups_menu(self):
        m = self.m_groups
        m.clear()
        for g in self.set["group_order"]:
            n = len(self.set["groups"].get(g, []))
            m.addAction("%s  (%d)" % (g, n), lambda g=g: self.open_files(self.set["groups"].get(g, []), g))
        if not self.set["group_order"]:
            m.addAction("Right-click a tab to make a group").setEnabled(False)

    def _recent_menu(self):
        self.m_recent.clear()
        for p in [p for p in self.set["recent"] if os.path.exists(p)][:15]:
            title, name = self.names_of(p)
            self.m_recent.addAction((name if not title or title == name else "%s  \u2013  %s" % (name[:50], title[:70])).replace("&", "&&"), lambda p=p: self.open_files([p]))
        self.m_recent.addSeparator()
        self.m_recent.addAction("Clear List", lambda: self.set.__setitem__("recent", []))

    # ================================================================ finding
    def find(self, scope):
        p = self.panels["search"]
        p.set_scope(scope)
        self.show_panel("search")
        if p.box.text():
            p.start()

    @staticmethod
    def pattern(q, case=False, whole=False):
        """Finds words also when a line break or a hyphen splits them."""
        lig = {"f": "(?:f|\ufb00)"}
        out = []
        for w in q.split():
            s = ""
            i = 0
            while i < len(w):
                for a, b in (("ffi", "\ufb03"), ("ffl", "\ufb04"), ("ff", "\ufb00"), ("fi", "\ufb01"), ("fl", "\ufb02")):
                    if w[i:i + len(a)].lower() == a:
                        s += "(?:%s|%s)" % (a, b)
                        i += len(a)
                        break
                else:
                    c = w[i]
                    s += "['\u2019\u2018]" if c in "'\u2019" else '["\u201c\u201d]' if c == '"' else "[-\u2010\u2011\u2012\u2013\u2212\ufffe\u0002]" if c == "-" else re.escape(c)
                    i += 1
                if i < len(w) and w[i - 1].isalpha() and w[i].isalpha():
                    s += "(?:[-\u00ad\ufffe\u0002](?:\r?\n)?)?"
            out.append(s)
        rx = r"[\s\ufffd]+".join(out)
        if whole:
            rx = r"(?<!\w)" + rx + r"(?!\w)"
        return re.compile(rx, 0 if case else re.I)

    def search(self, q, everywhere, case, whole):
        for j in self._search_jobs:
            j.cancel()
        self._search_jobs = []
        p = self.panels["search"]
        if len(q) < 2:
            p.info.setText("")
            for q_ in self.pane:
                q_.view.set_search(None)
            return
        rx = self.pattern(q, case, whole)
        for x in self.pane:
            x.view.set_search(rx)
        docs = [d for d in ([self.doc] + [d for d in self.docs if d is not self.doc] if everywhere else [self.doc]) if d and d.ready]
        total = sum(d.n for d in docs)
        st = dict(pages=0, hits=0, docs=0)

        def snip(text, m):
            a, b = m.span()
            f = lambda s: html.escape(re.sub(r"(?:-\r?\n|[\ufffe\u0002](?:\r?\n)?)(?=[a-z])", "", s).replace("\r", "").replace("\n", " ").replace("\ufffe", "-").replace("\x02", "-"))
            l, r = text[max(0, a - 42):a], text[b:b + 60]
            l = l[l.find(" ") + 1:] if a > 42 and " " in l else l
            r = r[:r.rfind(" ")] if len(r) == 60 and " " in r else r
            return "%s<span style='background:%s;color:#1b2430'>%s</span>%s" % (f(l), "#ffe27a", f(text[a:b]), f(r))

        def done(j, d, last):
            for page, hits in j.result or []:
                if st["hits"] < 1000:
                    p.add(d, page, hits[:200])
                st["hits"] += len(hits)
            st["pages"] += j.count
            n = st["hits"]
            t = "Nothing found" if not n else "1 match found" if n == 1 else "%d matches found" % n + (", the first 1000 are listed" if n > 1000 else "")
            p.info.setText(t if st["pages"] >= total else t + ", still looking\u2026")
            if st["pages"] >= total and not n and any(d.ready and d.texts and all(not x.text.strip() for x in d.texts.values()) for d in docs):
                p.info.setText("Nothing found. This looks like a scan: use Tools \u203a Recognize Text first.")
        p.info.setText("Looking\u2026")
        for d in docs:
            for a in range(0, d.n, 10):
                rng = range(a, min(d.n, a + 10))

                def work(e, j, d=d, rng=rng):
                    out = []
                    for i in rng:
                        if j.cancelled:
                            return None
                        t = e.plain_text(d.id, i)
                        hits = [(k, 0, snip(t, m)) for k, m in enumerate(rx.finditer(t))]
                        if hits:
                            out.append((i, hits))
                    return out
                j = _CountJob(work, len(rng))
                j.done = lambda j, d=d, rng=rng: done(j, d, rng)
                self._search_jobs.append(j)
                self._submit(j, E.P_TEXT + 1)

    def _submit(self, job, prio):
        import heapq
        with self.eng._cv:
            heapq.heappush(self.eng._heap, (prio, next(self.eng._count), job))
            self.eng._cv.notify()

    def _go_hit(self, did, page, nth, _b):
        d = self._doc_id(did)
        if d is None:
            return
        self.activate(d)
        self.view.show_hit(page, nth)

    def goto_page(self):
        h = self.pane[self.active].head
        h.page.setFocus()
        h.page.selectAll()

    # ================================================================ research tools
    def copy_figure(self, f):
        d = self.doc
        dpi = self.fig_dpi(f)
        self.eng.submit(self.compose(d, [(f["page"], f["rect"], [])], dpi, False), E.P_VISIBLE,
                        lambda j: (self.to_clipboard(j.result), self.toast.say("%s copied: %d \u00d7 %d pixels." % (f["name"], j.result.width(), j.result.height()))) if j.result else None)

    def fig_dpi(self, f):
        """A photo is saved at its own resolution; drawings at the chosen one."""
        return max(150, min(2400, f["px"])) if f.get("px") else self.set["dpi"]

    def save_figures(self, figs, where=None):
        if not figs:
            return
        d = self.doc
        if where is None:
            if len(figs) == 1:
                where, _ = QFileDialog.getSaveFileName(self, "Save image", os.path.join(self._dir(), "%s %s.png" % (d.name, figs[0]["name"])),
                                                       "PNG picture (*.png);;TIFF picture (*.tif);;PDF, sharp at any size (*.pdf)")
            else:
                where = QFileDialog.getExistingDirectory(self, "Choose a folder for %d images" % len(figs), self._dir())
        if not where:
            return
        self.set["last_dir"] = where if os.path.isdir(where) else os.path.dirname(where)
        left = [len(figs), 0]

        def done(err):
            left[0] -= 1
            left[1] += bool(err)
            if not left[0]:
                self.toast.say("%d could not be saved." % left[1] if left[1] else "%d image%s saved." % (len(figs), "s" if len(figs) > 1 else ""))
        for f in figs:
            p = os.path.join(where, re.sub(r'[\\/:*?"<>|]', " ", "%s %s.png" % (d.name, f["name"]))) if os.path.isdir(where) else where
            self._save_shape(d, [(f["page"], f["rect"], [])], p, done, self.fig_dpi(f))

    def export_notes(self, kind, path=None):
        d = self.doc
        if not d or not d.annots:
            return self.toast.say("There are no notes in this PDF yet.")
        self._commit()
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Export notes", os.path.join(self._dir(), d.name + " notes." + kind),
                                                  "Word document (*.docx)" if kind == "docx" else "Markdown (*.md)")
        if path:
            try:
                getattr(export, "docx" if kind == "docx" else "markdown")(d, path, d.title)
                self.toast.say("Notes exported.")
            except OSError as ex:
                self._message("The notes could not be saved.", str(ex))

    def export_table(self, path=None):
        """The highlights and notes of all open PDFs in one Excel file."""
        self._commit()
        docs = [d for d in self.docs if d.ready]
        waiting = [d for d in self.docs if not d.ready and not d.error]
        with_notes = [d for d in docs if d.annots]
        if waiting:                                            # PDFs that were not looked at yet are opened first
            for d in self.docs:
                if not d.ready:
                    d.load()
            self._table_wait = getattr(self, "_table_wait", 0) + 1
            if self._table_wait < 60:
                if self._table_wait == 1:
                    self.toast.say("Reading the notes of %d PDFs\u2026" % len(self.docs), 4000)
                return QTimer.singleShot(250, lambda: self.export_table(path))
        self._table_wait = 0
        if not with_notes:
            return self.toast.say("There are no highlights or notes in the open PDFs yet.")
        if path is None:
            path, f = QFileDialog.getSaveFileName(self, "Save all notes as a table", os.path.join(self._dir(), "Notes from %d papers.xlsx" % len(with_notes)), "Excel (*.xlsx);;CSV (*.csv)")
            if path and not os.path.splitext(path)[1]:
                path += ".csv" if "csv" in f else ".xlsx"
        if not path:
            return
        from . import sheets
        t = export.table(with_notes)
        try:
            if path.lower().endswith(".csv"):
                import csv
                with open(path, "w", encoding="utf-8-sig", newline="") as fh:
                    csv.writer(fh).writerows(t[0][1])
            else:
                with open(path, "wb") as fh:
                    fh.write(sheets.xlsx(t))
        except OSError as ex:
            return self._message("The table could not be saved.", str(ex))
        self.toast.say("%d notes from %d papers are in the table." % (len(t[0][1]) - 1, len(with_notes)), 5000)

    # ================================================================ two versions of a PDF
    def compare_pdfs(self):
        from .listwindows import PairDialog
        g = PairDialog(self, [d.path for d in self.docs], self.doc.path if self.doc else "")
        self._pair = g
        g.accepted.connect(lambda: self.compare(*g.pair()))
        g.open()

    def compare(self, old, new):
        """Colors what changed between two PDFs, side by side."""
        if getattr(self, "reader", None) is not None and self.reader.on:
            self.reader.stop()
        self.end_compare()
        self.open_files([old, new], activate=False)
        a, b = (next(d for d in self.docs if os.path.normcase(d.path) == os.path.normcase(p)) for p in (old, new))
        for d in (a, b):
            if not d.ready:
                d.load()
        res = {}

        def work(say, stop):
            from . import compare
            pages = []
            t0 = time.time()
            while not (a.ready and b.ready):
                if stop() or time.time() - t0 > 60:
                    raise RuntimeError("one of the PDFs could not be opened")
                time.sleep(.05)
            for d in (a, b):
                l = []
                for i in range(d.n):
                    j = self.eng.submit(lambda e, j, i=i: e.text(d.id, i), E.P_NEAR)
                    while not j.notify.wait(.1):
                        if stop():
                            return
                    if j.error:
                        raise j.error
                    l.append(j.result)
                    say(len(pages) * a.n + i, a.n + b.n + 1, d.name[:60])
                pages.append(l)
            if min(sum(len(p.chars) for p in l) for l in pages) < 20:
                raise RuntimeError("one of the PDFs has no text; use Recognize Text first")
            say(a.n + b.n, a.n + b.n + 1, "Comparing the words\u2026")
            res["c"] = compare.diff(*pages)
            for c in res["c"]:
                c["old_rects"], c["new_rects"] = compare.rects(pages[0], c["old_at"]), compare.rects(pages[1], c["new_at"])
                for k, p, l in (("old", c["old_near"], pages[0]), ("new", c["new_near"], pages[1])):
                    box = l[p[0]].box[min(p[1], len(l[p[0]].box) - 1)] if len(l[p[0]].chars) else (0, 0, 0, 0)
                    c[k + "_y"] = (p[0], float(box[1]))

        def fin(err):
            if err:
                return self._message("The two PDFs could not be compared.", err[:1].upper() + err[1:] + ".")
            self._compared(a, b, res["c"])
        self._background("Comparing two PDFs\u2026", work, fin)

    def _compared(self, a, b, changes):
        if not changes:
            return self._message("The text of the two PDFs is the same.", "Pictures and the layout were not compared.")
        if self.set["split"] == "none":
            self.set_split(self.set["split_default"])
        self.active = 0
        self.activate(a, 0)
        self.activate(b, 1)
        for v, k in ((self.pane[0].view, "old"), (self.pane[1].view, "new")):
            m = {}
            for n, c in enumerate(changes):
                for p, rs in c[k + "_rects"].items():
                    m.setdefault(p, []).append((rs, c["kind"], n))
            v.changes, v.change_now = m, -1
            v.viewport().update()
        self._cmp = dict(a=a, b=b, c=changes, now=-1, linked=self.b_link.isChecked())
        self.b_link.setChecked(False)
        self._compare_bar()
        QTimer.singleShot(250, lambda: self.go_change(0))

    def _compare_bar(self):
        th, c = self.set["theme"], self._cmp
        self._options("select", "")
        while self.opt.count():
            w = self.opt.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()

        def button(ic, tip, fn):
            b = tool_button(ic, tip, th, size=34)
            b.clicked.connect(lambda *_: fn())
            self.opt.addWidget(b)
            return b
        button("prev", "Previous change (Shift+F4)", lambda: self.go_change(self._cmp["now"] - 1))
        button("next", "Next change (F4)", lambda: self.go_change(self._cmp["now"] + 1))
        n = {k: sum(q["kind"] == k for q in c["c"]) for k in ("changed", "added", "removed")}
        for k, col in (("changed", "#ffe3a3"), ("added", "#c3efcf"), ("removed", "#ffc9c2")):
            l = QLabel(" %d %s " % (n[k], k))
            l.setStyleSheet("background: %s; color: #1b2430; border-radius: 6px; padding: 3px 5px;" % col)
            self.opt.addWidget(l)
        b = button("table", "Save the list of changes for Excel", self.save_changes)
        b = button("x", "End the comparison", self.end_compare)
        t = QLabel(objectName="soft", textFormat=Qt.TextFormat.PlainText)
        t.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.opt.addWidget(t, 1)
        c["label"] = t
        self.options.show()
        del b

    def go_change(self, k):
        c = getattr(self, "_cmp", None)
        if not c:
            return
        k = c["now"] = k % len(c["c"])
        q = c["c"][k]
        for v, d, w in ((self.pane[0].view, c["a"], "old"), (self.pane[1].view, c["b"], "new")):
            if v.doc is not d:
                self.activate(d, 0 if w == "old" else 1)
            v.change_now = k
            rs = q[w + "_rects"]
            p, y = (min(rs), min(r[1] for r in rs[min(rs)])) if rs else q[w + "_y"]
            if v.doc is d and d.ready:
                v.smooth_to(v.tops[p] + y * v.zoom - v.viewport().height() * .35)
            v.viewport().update()
        f = lambda t: t if len(t) < 90 else t[:88] + "\u2026"
        t = {"added": "Added: \u201c%s\u201d" % f(q["new"]), "removed": "Removed: \u201c%s\u201d" % f(q["old"]), "changed": "\u201c%s\u201d became \u201c%s\u201d" % (f(q["old"]), f(q["new"]))}[q["kind"]]
        try:
            c["label"].setText("%d of %d   %s" % (k + 1, len(c["c"]), t))
            c["label"].setToolTip(t)
        except RuntimeError:                                   # another tool took the bar
            self._compare_bar()
            c["label"].setText("%d of %d   %s" % (k + 1, len(c["c"]), t))

    def save_changes(self, path=None):
        c = getattr(self, "_cmp", None)
        if not c:
            return
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Save the list of changes", os.path.join(self._dir(), "Changes in %s.xlsx" % c["b"].name), "Excel (*.xlsx)")
        if path:
            from . import compare, sheets
            try:
                with open(path if path.lower().endswith(".xlsx") else path + ".xlsx", "wb") as fh:
                    fh.write(sheets.xlsx([("Changes", compare.rows(c["c"]))]))
                self.toast.say("The list of changes is saved.")
            except OSError as ex:
                self._message("The list could not be saved.", str(ex))

    def end_compare(self):
        c, self._cmp = getattr(self, "_cmp", None), None
        for q in self.pane:
            q.view.changes, q.view.change_now = None, -1
            q.view.viewport().update()
        if c:
            self.b_link.setChecked(c["linked"])
            self.set_tool(self.tool)

    # ================================================================ earlier versions
    def earlier_versions(self):
        from . import net, updates
        self.toast.say("Looking for the published versions\u2026")

        def got(body, err):
            try:
                rels = updates.versions(body) if not err else []
            except (ValueError, KeyError, TypeError, AttributeError):
                rels, err = [], "the answer could not be read"
            if err and err != "404":
                return self.toast.say("GitHub could not be reached: %s" % err, 6000)
            if not [r for r in rels if r["version"] != __version__]:
                return self.toast.say("No other version is published for this computer.", 5000)
            from .listwindows import VersionsDialog
            self._versions = g = VersionsDialog(self, rels, __version__)
            g.accepted.connect(lambda: self._go_back(g.chosen()))
            g.open()
        net.text(self, updates.ALL, got)

    def _go_back(self, rel):
        import shutil
        from . import updates
        from .settings import kept_copy
        older = updates.number(rel["version"]) < updates.number("1.3.0")
        self.set.save()
        try:
            shutil.copyfile(self.set.path, kept_copy())
        except OSError:
            pass
        self._before_older = (lambda: updates.for_older(self.set.path)) if older and rel["url"] else None
        self._update_now(rel)

    def cite(self):
        d = self.doc
        if d and d.ready:
            bib = analysis.bibtex_offline(d.meta, d.index.doi, d.title)
            dialogs.CiteDialog(self, bib, d.index.doi, self.fetch_bibtex).exec()

    def fetch_bibtex(self, doi, done):
        from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
        self._net = self._net or QNetworkAccessManager(self)
        r = QNetworkRequest(QUrl("https://doi.org/" + urllib.parse.quote(doi, safe="/().;:-_")))
        r.setRawHeader(b"Accept", b"application/x-bibtex")
        r.setTransferTimeout(12000)
        r.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
        rep = self._net.get(r)

        def fin():
            t = bytes(rep.readAll()).decode("utf-8", "replace").strip()
            ok = rep.error() == QNetworkReply.NetworkError.NoError and t.startswith("@")
            if ok and t.count("\n") < 2:
                t = re.sub(r",\s*(?=\w+\s*=\s*[{\"\w])", ",\n  ", t)
            done(t if ok else "", "" if ok else rep.errorString() if rep.error() != QNetworkReply.NetworkError.NoError else "no citation was returned")
            rep.deleteLater()
        rep.finished.connect(fin)

    def open_link(self, u):
        q = QUrl(u)
        if q.scheme().lower() in ("http", "https", "mailto"):
            QDesktopServices.openUrl(q)
        else:
            self.toast.say("For your safety, only web and email links are opened.")

    # ================================================================ updates
    def check_updates(self, quiet=False):
        """Asks GitHub for the newest release. quiet: the weekly look, which only speaks up when there is something."""
        from . import net, updates
        if not quiet:
            self.toast.say("Looking for a newer version\u2026")

        def got(body, err):
            if err == "404":
                rel, err = None, ""
            elif not err:
                try:
                    rel = updates.read(body)
                except (ValueError, KeyError, TypeError):
                    rel, err = None, "the answer could not be read"
            if err:
                return None if quiet else self.toast.say("GitHub could not be reached: %s" % err, 6000)
            self.set["last_check"] = int(time.time())
            if rel is None:
                return None if quiet else self.toast.say("You have the newest version, %s." % __version__, 5000)
            if quiet and rel["version"] == self.set["skip_version"]:
                return
            self._offer(rel)
        net.text(self, updates.API, got)

    def _weekly(self):
        if self.set["check_updates"] and time.time() - self.set["last_check"] > 7 * 86400:
            self.check_updates(True)

    def _offer(self, rel):
        g = dialogs.UpdateDialog(self, rel, __version__, bool(self.set["check_updates"]))
        self._update = g

        def fin():
            self.set["check_updates"] = g.weekly.isChecked()
            self.set["skip_version"] = rel["version"] if g.choice == "skip" else ""
            if g.choice == "now":
                self._update_now(rel)
        g.accepted.connect(fin)
        g.open()

    def _update_now(self, rel):
        from . import net, updates
        if not rel["url"]:
            return QDesktopServices.openUrl(QUrl(rel["page"]))
        path = updates.target(rel)
        out = {}

        def work(say, stop):
            net.download(rel["url"], path, rel["size"], rel["sha256"], lambda n, t: say(n // 1000, max(1, t // 1000), "%d of %d MB" % (n // 1000000, t // 1000000)), stop)
            say(1, 1, "Preparing the update\u2026")
            out["last"] = updates.prepare(rel, path)

        def done(err):
            if err == "not movable" or err.startswith("open the file"):
                QDesktopServices.openUrl(QUrl.fromLocalFile(path))
                return self._message("The new version was downloaded.", "Close PaperGlide, then drag the new PaperGlide into Applications and choose Replace." if MAC else
                                     "Install the file that opens now: %s" % path)
            if err:
                return self._message("The update could not be made.", "%s. Nothing was changed. You can also get it from the release page: %s" % (err[:1].upper() + err[1:], rel["page"]))
            self.set["restore"], self._was_restore = True, self.set["restore"]
            self._after_close = out["last"]
            self.close()
        self._background("Downloading PaperGlide %s\u2026" % rel["version"], work, done)

    def read_aloud(self, page=None, char=0, quick=False):
        from .speech import Reader
        from . import voice
        r = getattr(self, "reader", None)
        if r is not None and r.on and page is None:
            return r.stop()
        if r is not None:
            r.stop()
        if not voice.available() and voice.can_run() and not getattr(self, "_no_fetch", False) and not getattr(sys, "frozen", False):
            return self._fetch_voice(lambda: self.read_aloud(page, char, quick))
        at, where = self.set["listened"].get(self.doc.path) if self.doc else None, ""
        far = self.sync.listened(self.doc) if self.doc else None
        if far is not None:                                              # you went on listening on another device
            at, where = ([far[0], far[1], ""], " on \u201c%s\u201d" % far[2]) if far else (None, "")
        self.reader = r = Reader(self.view, self.set, self.words())
        r.papers = self.papers
        r.played.connect(lambda it, d=self.doc: self.papers.played(d, it))
        self.papers.worker.count(self.papers.pid(self.doc))
        r.message.connect(lambda m: self.toast.say(m, 5000))
        r.marked.connect(self.toast.say)
        r.figure.connect(self._figure_card)
        r.finished.connect(self._paper_done)
        r.stateChanged.connect(self._reading)
        r.stateChanged.connect(lambda on, d=self.doc: None if on else self.sync.heard(d))
        r.said.connect(lambda _t, d=self.doc: self._heard_some(d))
        if page is None and not quick and at and 0 <= at[0] < (self.doc.n if self.doc else 0):
            if at[0] == self.view.current() or self._go_on_listening:
                page, char = at[0], at[1]                              # you are still there: it simply goes on
            else:
                self.show_banner("You stopped listening %s." % ("at \u201c%s\u201d, page %d" % (at[2][:60], at[0] + 1) if at[2] else "on page %d%s" % (at[0] + 1, where)),
                                 ("Continue there", lambda: self.reader._go(at[0], at[1]) if self.reader.on and self.reader.r is not None else self.read_aloud(at[0], at[1])), ("Stay here", lambda: None))
        self._go_on_listening = False
        r.start(page, char, quick)

    _go_on_listening = False

    # ================================================================ what was heard, and the saved audio
    def pid_of(self, path):
        q = os.path.normcase(path)
        return next((k for k, r in self.papers.recs.items() if os.path.normcase(r.get("path", "")) == q), None)

    def names_of(self, path):
        """(title, file name) of a PDF that was open once"""
        r = self.papers.recs.get(self.pid_of(path) or "", {})
        return r.get("title", ""), os.path.splitext(os.path.basename(path))[0]

    def _show_ears(self):
        on = bool(self.set["show_heard"])
        for q in self.pane:
            q.view.ears = self.papers.spans if on else None
            q.view.reads = self.papers.read_spans if self.set["show_read"] else None
            q.view.flow = self.papers.flow
            q.view.stopped = self._stopped
            q.view.viewport().update()

    def show_marks(self, k, on):
        """The two switches in the top bar: headphones and book."""
        self.set[k] = bool(on)
        b = self.b_ear if k == "show_heard" else self.b_read
        b.setChecked(bool(on))
        self.acts[k].setChecked(bool(on))
        self._mark_buttons()
        self._show_ears()
        if on and k == "show_read":
            self.toast.say("Select a word or a sentence: PaperGlide marks it as read. Select it again to take the mark away. Shift+click marks everything up to there.", 7000)
        self._save_soon()

    def _mark_buttons(self):
        night = self.set["theme"] == "night"
        for b, c in ((self.b_ear, "#5fc8c3" if night else "#0f7f79"), (self.b_read, "#b9a0f2" if night else "#7a4fc9")):
            b.setProperty("fg", c if b.isChecked() else None)
            paint_button(b, self.set["theme"])

    def mark_selected_read(self, v):
        """The sentences of the selection get the line for what was read."""
        d, P = v.doc, self.papers
        if not self.set["show_read"] or d is None or not v.has_selection() or not P.pid(d):
            return
        s, keep = v.ordered(), v.shifted
        pages = list(range(s[0][0], s[1][0] + 1))[:60]
        parts = {i: (s[0][1] if i == s[0][0] else 0, s[1][1] if i == s[1][0] else 1 << 30) for i in pages}
        wait = {i for i in pages if not P.flow(d, i)}

        def go():
            was = P.mark_read(d, parts, keep)
            if was is None:
                return self.toast.say("Only normal text is marked: no titles, headings, equations, figures or captions.", 3500)
            v.last_read = (d.id, s[0][0], s[0][1])
            self._read_undo = (self._read_undo + [(d, len(d._undo), was)])[-60:]
            self.sync.push_ears(P.pid(d))
            self._refresh()
        if not wait:
            return go()
        for i in list(wait):
            P.look_at(d, i, lambda l, i=i: (wait.discard(i), go() if not wait and not self._closing else None))

    def undo(self):
        d = self.doc
        if d is None:
            return
        k = next((k for k in range(len(self._read_undo) - 1, -1, -1) if self._read_undo[k][0] is d), None)
        if k is not None and len(d._undo) <= self._read_undo[k][1]:
            self.papers.put_read(self._read_undo.pop(k)[2])
            self.sync.push_ears(self.papers.pid(d))
            return self._refresh()
        d.undo()

    def show_list(self, on=None):
        """Shows or hides the open PDFs, at the side or along the top."""
        on = bool(self.set["side_hidden"]) if on is None else bool(on)
        self._keep_sizes()
        self.set["side_hidden"] = not on
        self.b_list.setChecked(on)
        self.acts["list"].setChecked(on)
        self._place_side()
        QTimer.singleShot(0, self._sizes)
        self._save_soon()

    def reset_settings(self, ask=True):
        """Everything looks and works as on the first day; papers, marks, words, sync and audio stay."""
        if ask:
            from .dialogs import ResetDialog
            if not ResetDialog(self).exec():
                return
        self._commit()
        if self.reader is not None and self.reader.on:
            self.reader.stop()
        self.set_tool("select")
        self.set.reset()
        for k in list(self.side_btn):
            self.show_panel(k, False)
        self.apply_theme()
        self.set_split("none")
        self.b_link.setChecked(False)
        for k in ("show_heard", "show_read"):
            self.show_marks(k, False)
        self.set["side_hidden"] = False
        self.set_tabs(self.set["tabs"])
        self.b_list.setChecked(True)
        self.acts["list"].setChecked(True)
        for q in self.pane:
            q.view.set_fit("width")
        self.papers.worker.look()
        self._show_papers()
        self.save_state()
        self.toast.say("All settings are back to standard.")

    def _stopped(self, d):
        r = self.reader
        at = self.set["listened"].get(d.path)
        if not at or r is not None and r.on and r.doc is d:
            return None
        return at[0], at[1]

    def go_on_listening(self):
        self._go_on_listening = True
        self.read_aloud()

    def _paper_known(self, d):
        self.sync.take_ears(d)
        pid = self.papers.pid(d)
        if self.papers.heard_share(pid) or self.papers.read_share(pid) or self.papers.recs[pid].get("send"):
            self.papers.worker.count(pid)

    def _paper_changed(self, pid):
        if self.doc is not None and self.papers.pid(self.doc) == pid:
            for q in self.pane:
                q.view.viewport().update()
        if not self._fresh_t.isActive():
            self._fresh_t.start()

    def _show_papers(self):
        self.side.refresh()
        c = self.panels["contents"]
        if c.isVisibleTo(self) and not c.edit:
            c.fill()

    def _sections_heard(self, d, rows):
        """How much of each section of the contents was heard."""
        pid = self.papers.pid(d)
        if not pid or not self.papers.heard_of(pid)["p"] and not self.papers.read_of(pid)["p"]:
            return []
        key = tuple(rows)
        at = self._section_at.get(d.id)
        if at is None or at[0] != key:
            self._section_at[d.id] = (key, None)

            def got(j):
                if j.result and self._section_at.get(d.id, (None,))[0] == key:
                    self._section_at[d.id] = (key, j.result)
                    self._paper_changed(pid)
            self.eng.submit(lambda e, j: places_of(e, d.id, key), E.P_INDEX, got)
            return []
        return list(zip(self.papers.by_section(pid, at[1], True), self.papers.by_section(pid, at[1]))) if at[1] else []

    def mark_unheard(self, pid, ask=True, read=False):
        if ask:
            m = QMessageBox(self)
            m.setWindowTitle(APP_NAME)
            m.setText("Mark this paper as not %s?" % ("read" if read else "heard"))
            m.setInformativeText("The lines beside the text and the percentage go away%s." % (", also on your other devices" if self.sync.on else ""))
            a = m.addButton("Mark as not %s" % ("read" if read else "heard"), QMessageBox.ButtonRole.AcceptRole)
            m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            m.exec()
            if m.clickedButton() is not a:
                return
        if read:
            self.papers.unread(pid)
            self._read_undo = [x for x in self._read_undo if self.papers.pid(x[0]) != pid]
        else:
            self.set["listened"].pop(self.papers.recs.get(pid, {}).get("path", ""), None)
            self.papers.unhear(pid)
        self.sync.push_ears(pid)

    def prepare_first(self, pid, on=True):
        from . import voice
        if on and not voice.available():
            if voice.can_run() and not getattr(sys, "frozen", False):
                return self._fetch_voice(lambda: self.prepare_first(pid))
            return self.toast.say("Preparing audio needs the natural voice.")
        self.papers.worker.prepare_first(pid, on)
        self.toast.say("The audio of this paper is prepared now. The orange arrow shows how much is ready." if on else "This paper waits for its turn again.", 5000)

    def send_audio(self, pid, on):
        self.papers.recs[pid]["send"] = bool(on)
        self.papers.soon()
        if on and not self.papers.whole(pid):
            self.prepare_first(pid)
        elif on:
            self.sync.soon(500)

    def forget_audio(self, pid):
        """Deletes the sound of a paper here, and in Google Drive when you say so."""
        P = self.papers
        r = P.recs.get(pid, {})
        if self.sync.on and self.set["audio_sync"] != "off" and P.ready(pid) > .98 and (r.get("send") or self.set["audio_sync"] == "all"):
            m = QMessageBox(self)
            m.setWindowTitle("Saved audio")
            m.setText("Delete the audio in Google Drive too?")
            m.setInformativeText("Your other devices keep what they have already.")
            a = m.addButton("Here and in Google Drive", QMessageBox.ButtonRole.DestructiveRole)
            b = m.addButton("Only here", QMessageBox.ButtonRole.AcceptRole)
            m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            m.exec()
            if m.clickedButton() is a:
                self.sync.drop.add(self.sync.s._paper(r["sk"]))
                self.sync.soon(500)
            elif m.clickedButton() is not b:
                return
        r["noauto"] = True                                       # it is not made again by itself
        r.pop("send", None)
        if pid in P.worker.first:
            P.worker.first.remove(pid)
        P.store.forget(pid)
        P.soon()
        P.worker.look()
        P.changed.emit(pid)

    def audio_window(self):
        from . import voice
        from .audiowindow import AudioWindow
        if not voice.available() and voice.can_run() and not getattr(sys, "frozen", False):
            return self._fetch_voice(self.audio_window)
        g = getattr(self, "_audiow", None)
        if g is None or not g.isVisible():
            self._audiow = g = AudioWindow(self)
            g.show()
        g.raise_()
        g.activateWindow()
        return g

    def show_references(self, v, refs, at):
        """A small card with the references of a citation; the page stays where it is."""
        from .citecard import CiteCard, look_up
        d = v.doc

        def got(j):
            if j.error or not j.result or v.doc is not d:
                return v.show_rect(refs[0][1], refs[0][2])
            self._card_refs = g = CiteCard(self, v, j.result, at)
            g.show()
        self.eng.submit(lambda e, j: look_up(e, d.id, refs[:20]), E.P_VISIBLE, got)

    def _heard_some(self, d):
        """Now and then while it reads, so that the phone can go on even when this computer is switched off."""
        import time
        if time.monotonic() - getattr(self, "_heard_at", 0) > 30:
            self._heard_at = time.monotonic()
            self.sync.heard(d)

    def mark_heard(self):
        r = getattr(self, "reader", None)
        if r is not None and r.on:
            r.mark(self.set["colors"]["highlight"])
        else:
            self.toast.say("Start Read Aloud first.")

    def quick_listen(self):
        """Only the abstract, the figure captions and the conclusions."""
        r = getattr(self, "reader", None)
        if r is not None and r.on:
            r.stop()
        if self.doc and self.doc.ready:
            self.read_aloud(quick=True)

    def _figure_card(self, f):
        """Shows the figure in a corner while its caption is read."""
        c, self._card = getattr(self, "_card", None), None
        if c is not None:
            try:
                c.hide()
                c.deleteLater()
            except RuntimeError:
                pass
        self._card_now = f
        r = getattr(self, "reader", None)
        if f is None or r is None or r.view.doc is not r.doc:
            return
        v, (page, rect, name) = r.view, f
        vw, vh, dpr = v.viewport().width(), v.viewport().height(), v.devicePixelRatioF()
        s = min(2.0, min(620, vw * .62) / max(1, rect[2] - rect[0]), max(150, vh * .52) / max(1, rect[3] - rect[1]))
        did, night = r.doc.id, v.night

        def done(j):
            if j.result is None or self._card_now != f or r.view.doc is not r.doc:
                return
            from .widgets import Preview
            j.result.setDevicePixelRatio(dpr)
            self._card = p = Preview(v.viewport(), j.result, "%s, page %d. Click to go there." % (name, page + 1), v.theme)
            p.clicked.connect(lambda: v.show_rect(page, rect))
            p.move(vw - p.width() - 18, max(6, vh - p.height() - 76))
            p.show()
        self.eng.submit(lambda e, j: e.render(did, page, s * dpr, rect, job=j, night=night), E.P_VISIBLE, done)

    def _paper_done(self):
        """The next paper of the listening list."""
        self.sync.heard(self.reader.doc, ended=True)
        q = self.set["queue"]
        if not getattr(self, "_queue_on", False) or not self.doc:
            return
        here = os.path.normcase(self.reader.doc.path)
        k = next((k for k, p in enumerate(q) if os.path.normcase(p) == here), None)
        rest = q[k + 1:] if k is not None else []
        nxt = next((p for p in rest if os.path.isfile(p)), None)
        if nxt is None:
            self._queue_on = False
            return self.toast.say("The listening list is finished.", 5000)
        self._listen_to(nxt)

    def _listen_to(self, path, start=False):
        self._queue_on = True
        if getattr(self, "reader", None) is not None:
            self.reader.stop(quiet=True)
            self._reading(False)
        d = self.open_files([path])
        if d is None:
            return
        if not start:
            self.toast.say("Next paper: %s" % d.name[:80], 5000)
        quick = bool(self.set["queue_quick"])

        def go(n=0):
            if self.doc is not d or n > 300:
                return
            if not d.ready or self.view.doc is not d:
                return QTimer.singleShot(100, lambda: go(n + 1))
            at = self.set["listened"].get(d.path)
            self.read_aloud(*((at[0], at[1]) if at and not quick else (0, 0)), quick=quick)
        go()

    def listening_list(self):
        from .listwindows import QueueDialog
        g = QueueDialog(self, self.set["queue"], [d.path for d in self.docs], self.set["queue_quick"])
        self._queue = g

        def ok():
            self.set["queue"], self.set["queue_quick"] = g.paths(), g.quick.isChecked()
            self.set.save()
            if g.play and self.set["queue"]:
                self._listen_to(g.play, True)
        g.accepted.connect(ok)
        g.open()

    def fix_word(self):
        """The words of the sentence that was just heard: pick the one that was wrong."""
        r = getattr(self, "reader", None)
        it = r.last() if r is not None and r.on else None
        if it is None:
            return
        if not r.paused:
            self._reader_toggle()

        def go(j):
            t = j.result.text[it["a"]:it["b"]] if j.result is not None else ""
            seen, l = set(), []
            for w in re.findall(r"[A-Za-z\u00c0-\u017f][\w\u00c0-\u017f'\u2019()+/-]*[\w)+]", re.sub(r"[-\u00ad\x02]\s*[\r\n]+\s*", "", t)):
                if w.count("(") != w.count(")"):
                    w = w.strip("()")
                if len(w) > 2 and w not in seen:
                    seen.add(w)
                    l.append(w)
            from . import speech
            sure = speech._voice.speller().sure
            l.sort(key=lambda w: w.islower() and sure(w))                # names, formulas and rare words first
            if not l:
                return
            m = QMenu(self)
            m.addSection("Which word was wrong?")
            for w in l[:26]:
                m.addAction(w, lambda w=w: self.say_like(w))
            m.addSeparator()
            m.addAction("Another word\u2026", lambda: self.say_like(QInputDialog.getText(self, "Say it like this", "Word as it is printed:")[0]))
            b = getattr(self, "_fix_button", None)
            try:
                m.popup(b.mapToGlobal(b.rect().bottomLeft()))
            except (AttributeError, RuntimeError):
                m.popup(QCursor.pos())
            self._fix_menu = m
        r.doc.eng.submit(lambda e, j: e.text(r.doc.id, it["page"]), E.P_TEXT, go)

    def _fetch_voice(self, then):
        """Started from the source code: the natural voice is downloaded once."""
        m = QMessageBox(self)
        m.setWindowTitle("Natural voice")
        m.setText("Download the natural voice?")
        m.setInformativeText("It is 325 MB and is needed only once. After that it works without the internet. The installed version of PaperGlide has it built in.")
        a = m.addButton("Download", QMessageBox.ButtonRole.AcceptRole)
        b = m.addButton("Use the computer's voice", QMessageBox.ButtonRole.ActionRole)
        m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        m.exec()
        c = m.clickedButton()
        if c is b:
            self._no_fetch = True
            return then()
        if c is not a:
            return
        from . import voice
        self._background("Downloading the natural voice\u2026", lambda say, stop: voice.fetch(None, lambda f: say(int(f * 100), 100, ""), stop),
                         lambda err: self.toast.say("The voice could not be downloaded: %s" % err, 6000) if err else then())

    def _background(self, title, work, done):
        """Runs work(say(value, total, text), stop()) in a thread, with a progress window."""
        import threading
        g = QProgressDialog(title, "Stop", 0, 100, self)
        g.setWindowTitle(APP_NAME)
        g.setMinimumDuration(0)
        g.setMinimumWidth(380)
        g.setAutoClose(False)
        g.setAutoReset(False)
        st = dict(v=0, n=100, t="", stop=False, end=None)

        def say(v, n, t):
            st.update(v=v, n=n, t=t)

        def run():
            try:
                work(say, lambda: st["stop"])
                st["end"] = "stopped" if st["stop"] else ""
            except Exception as ex:
                st["end"] = "stopped" if st["stop"] else str(ex) or ex.__class__.__name__
        g.canceled.connect(lambda: st.update(stop=True))
        threading.Thread(target=run, daemon=True).start()
        t = QTimer(g, interval=80)

        def tick():
            if st["end"] is not None:
                t.stop()
                g.reset()
                g.deleteLater()
                return done(st["end"]) if st["end"] != "stopped" else None
            g.setMaximum(max(1, st["n"]))
            g.setValue(min(st["v"], st["n"] - 1))
            if st["t"]:
                g.setLabelText(title + "\n" + st["t"])
        t.timeout.connect(tick)
        t.start()
        return st

    def _reading(self, on):
        if not on:
            if getattr(self, "_reading_on", False):
                self._reading_on = False
                self.set_tool(self.tool)
            return
        self._reading_on = True
        self._options("select", "")
        while self.opt.count():
            w = self.opt.takeAt(0).widget()
            if w:
                w.deleteLater()
        from . import voice
        r, th = self.reader, self.set["theme"]

        def button(ic, tip, fn):
            b = tool_button(ic, tip, th, size=34)
            b.clicked.connect(fn)
            self.opt.addWidget(b)
            return b
        button("secprev", "Previous section", lambda: r.section(-1))
        button("prev", "Previous sentence", lambda: r.skip_by(-1))
        b_play = button("pause", "Pause or continue (Space)", lambda: None)

        def toggle():
            r.pause()
            b_play.setProperty("ic", "play" if r.paused else "pause")
            paint_button(b_play, self.set["theme"])
        b_play.clicked.disconnect()
        b_play.clicked.connect(toggle)
        self._reader_toggle = toggle
        button("next", "Next sentence", lambda: r.skip_by(1))
        button("secnext", "Next section", lambda: r.section(1))
        button("stop", "Stop reading", r.stop)
        button("hl", "Highlight the sentence you just heard (Ctrl+Shift+H)", self.mark_heard)
        self._fix_button = button("voice", "Correct a word of this sentence", self.fix_word)
        b_eq = button("sum", "Read the last equation slowly, part by part", r.slowly)
        b_eq.setEnabled(False)
        b_moon = button("moon", "Stop by itself", lambda: None)
        m = QMenu(b_moon)
        for n, v in (("After This Section", "section"), ("In 15 Minutes", 15), ("In 30 Minutes", 30), ("In 60 Minutes", 60), ("Do Not Stop", None)):
            m.addAction(n, lambda n=n, v=v: (r.stop_in(v), self.toast.say("Read Aloud goes on." if v is None else "Read Aloud stops %s." % n.lower())))
        b_moon.setMenu(m)
        b_moon.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        b_moon.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        wait = QTimer(b_play, singleShot=True, interval=450)
        wait.timeout.connect(r.renew)
        self.opt.addWidget(self._slider("Speed", .6, 2, self.set["voice_speed"], 20, lambda v: (self.set.__setitem__("voice_speed", v), wait.start())))
        if r.natural:
            b = QToolButton(text=voice.NAMES.get(self.set["voice"], "Heart"))
            b.setToolTip("Voice")
            b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            m = QMenu(b)
            last = ""
            for k, n in voice.NAMES.items():
                if voice.group_of(k) != last:
                    last = voice.group_of(k)
                    m.addSection(last)
                a = m.addAction(n, lambda k=k, n=n: (self.set.__setitem__("voice", k), b.setText(n), r.renew()))
                a.setCheckable(True)
                a.setChecked(k == self.set["voice"])
            m.aboutToShow.connect(lambda: [a.setChecked(a.text() == b.text()) for a in m.actions()])
            b.setMenu(m)
            self.opt.addWidget(b)
        b = tool_button("gear", "What is read, and how", th, size=34)
        b.setMenu(self._reading_menu())
        b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        b.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        self.opt.addWidget(b)
        left = QLabel(objectName="soft")
        self.opt.addWidget(left)
        self._left_label = left

        def tick():
            a, b = r.left()
            f = lambda s: "%d h %02d min" % (s // 3600, s % 3600 // 60) if s >= 5400 else "%d min" % max(1, round(s / 60))
            left.setText("Quick listen" if r.quick else "" if b is None else "%s left in this section, %s in all" % (f(a), f(b)))
            left.setMinimumWidth(left.sizeHint().width())
            lim = r.limit
            b_moon.setToolTip("Stop by itself" if not lim else "Stops after this section" if lim[0] == "section" else "Stops in %s" % f(max(0, lim[0])))
        r.said.connect(lambda _: (tick(), b_eq.setEnabled(r.last("equation") is not None or bool(r.now and r.now.get("full")))))
        t = QLabel(objectName="soft")
        t.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        t.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.opt.addWidget(t, 1)
        r.said.connect(lambda x: (t.setText(x), t.setToolTip(x)))
        r.busy.connect(lambda on: t.setText("Preparing the voice\u2026") if on else None)
        t.setText("Preparing the voice\u2026")
        self.options.show()

    def _reading_menu(self):
        o = self.set["read"]
        m = QMenu(self)

        def flip(k, v):
            o[k] = v
            r = getattr(self, "reader", None)
            if r is not None:
                r.rescript()
        for k, n in (("citations", "Skip Citations"), ("abbreviations", "Say Abbreviations in Full"), ("formulas", "Say Formulas as Names"), ("references", "Read Authors, Notes and References")):
            a = m.addAction(n)
            a.setCheckable(True)
            a.setChecked(bool(o[k]))
            a.toggled.connect(lambda on, k=k: flip(k, on))
        for k, title, l in (("equations", "Equations", (("smart", "Short Ones in Full, Long Ones Described"), ("words", "Always in Full"), ("announce", "Only Announced"))),
                            ("captions", "Figures and Tables", (("full", "Whole Caption"), ("first", "First Sentence of the Caption"), ("name", "Only the Number"), ("none", "Nothing")))):
            q = m.addMenu(title)
            g = QActionGroup(q)
            for v, n in l:
                a = q.addAction(n)
                a.setCheckable(True)
                a.setChecked(o[k] == v)
                g.addAction(a)
                a.triggered.connect(lambda _=False, k=k, v=v: flip(k, v))
        m.addSeparator()
        m.addAction("Abbreviations and Your Own Words\u2026", self.edit_words)
        m.addAction("Word Libraries\u2026", self.libraries)
        m.addAction("Save as Audio\u2026", self.save_audio)
        return m

    # ================================================================ word libraries
    def shelf(self):
        from . import library
        if getattr(self, "_shelf", None) is None:
            self._shelf = library.Shelf(os.path.join(folder(), "libraries"), self.set["libraries"])
        return self._shelf

    def words(self):
        """All that Read Aloud knows about words: your own, then the libraries in their order."""
        from . import speech
        w = self.shelf().words(self.set["say"])
        speech._voice.use(w.sounds)
        return w

    def _words_changed(self):
        self.set.save()
        self.sync.words_changed()
        r = getattr(self, "reader", None)
        if r is not None:
            r.words = self.words()
            r.rescript()

    def words_from_sync(self):
        """Another device brought words or choices: they are used from the next page on, without stopping the voice."""
        self.set.save()
        w = self.words()
        r = getattr(self, "reader", None)
        if r is not None:
            r.words = w
        g = getattr(self, "_libs", None)
        if g is not None and g.isVisible():
            g.fill()

    def _sync_state(self):
        y = self.sync
        self.b_sync.setVisible(y.on or y.need)
        bad = bool(y.error)
        if self.b_sync.property("ic") != ("syncbad" if bad else "sync"):
            from .widgets import paint_button
            self.b_sync.setProperty("ic", "syncbad" if bad else "sync")
            paint_button(self.b_sync, self.set["theme"])
        self.b_sync.setToolTip("Sync: " + y.status())

    def sync_window(self):
        from .syncwindow import SyncWindow
        g = getattr(self, "_syncw", None)
        if g is None or not g.isVisible():
            self._syncw = g = SyncWindow(self, self.sync)
            g.show()
        g.raise_()
        g.activateWindow()
        return g

    def libraries(self, path=""):
        from .wordwindows import LibrariesWindow
        g = getattr(self, "_libs", None)
        if g is None or not g.isVisible():
            self._libs = g = LibrariesWindow(self, self.set, self.shelf())
            g.changed.connect(self._words_changed)
            g.collect.connect(self.collect_terms)
            g.show()
        g.raise_()
        g.activateWindow()
        if path:
            QTimer.singleShot(0, lambda: g.open_file(path))
        return g

    def collect_terms(self):
        """Looks through a folder of papers for terms that the voice is not sure of."""
        from . import collect, speech, wordwindows
        d, pdfs = wordwindows.ask_folder(self._libs if getattr(self, "_libs", None) and self._libs.isVisible() else self, self.set)
        if not d:
            return
        if not pdfs:
            return self._message("There are no PDFs in this folder.", d)
        self._collect(pdfs, os.path.basename(d) or d)

    def _collect(self, pdfs, name):
        from . import collect, speech, wordwindows
        w = self.words()
        res = {}

        def work(say, stop):
            f = collect.look(self.eng, pdfs, speech._voice.speller(), w, lambda k, n, t: say(k, n, "Paper %d of %d: %s" % (k + 1, n, t)), stop)
            if f is not None:
                res["rows"], res["n"], res["bad"] = wordwindows.check_rows(f.rows()), f.papers, f.bad

        def fin(err):
            if err:
                return self._message("The papers could not be read.", err)
            if not res["n"]:
                return self._message("No text was found in these PDFs.", "Scanned papers need Tools \u203a Recognize Text first.")
            g = self._terms(res["rows"], "from %d paper%s in \u201c%s\u201d" % (res["n"], "" if res["n"] == 1 else "s", name))
            wordwindows.keep_check(res["rows"])
            if res["bad"]:
                g.toast.say("%d PDF%s had no readable text and %s left out." % (len(res["bad"]), "" if len(res["bad"]) == 1 else "s", "was" if len(res["bad"]) == 1 else "were"), 6000)
        self._background("Looking for terms\u2026", work, fin)

    def _terms(self, rows, about):
        from .wordwindows import TermsWindow
        self._check = g = TermsWindow(self, self.set, rows, "collect", "Terms to check", about, shelf=self.shelf())

        def saved(lib):
            self.shelf().add(lib)
            self._words_changed()
            if getattr(self, "_libs", None) is not None and self._libs.isVisible():
                self._libs.fill()
        g.saved.connect(saved)
        g.show()
        return g

    def say_like(self, word=""):
        """Your own way of saying a word, kept for every paper."""
        word = " ".join(word.split())[:60]
        t, ok = QInputDialog.getText(self, "Say it like this", "When \u201c%s\u201d is printed, say it like this.\nUse ordinary words, or write it as it sounds: LANG-myoor." % word, text=self.set["say"].get(word, ""))
        if ok and word:
            if t.strip():
                self.set["say"][word] = t.strip()
            else:
                self.set["say"].pop(word, None)
            self._words_changed()
            if not (getattr(self, "reader", None) and self.reader.on):
                self.toast.say("Read Aloud will say it like this in every paper.")

    def edit_words(self):
        d = self.doc
        if not d or not d.ready:
            return
        from . import speech
        d.eng.submit(lambda e, j: speech.prepare(e, d, {}, {}).paper, E.P_VISIBLE, lambda j: self._words_dialog(j.result or {}))

    def _words_dialog(self, found):
        g = dialogs.WordsDialog(self, found, self.set["say"])
        self._words = g

        def ok():
            self.set["say"].clear()
            self.set["say"].update(g.result_words())
            self._words_changed()
        g.accepted.connect(ok)
        g.open()

    def save_audio(self):
        d = self.doc
        from . import voice
        if not d or not d.ready:
            return
        if not voice.available():
            if voice.can_run() and not getattr(sys, "frozen", False):
                return self._fetch_voice(self.save_audio)
            return self._message("Save as Audio needs the natural voice.", "Open Help \u203a Python Packages and install onnxruntime. The installed version of PaperGlide has it built in.")
        g = dialogs.AudioDialog(self, d, self.set)
        if not g.exec():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save as audio", os.path.join(self._dir(), d.name + ".mp3"), "MP3 audio (*.mp3);;WAV audio (*.wav)")
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".mp3"
        self.set["last_dir"] = os.path.dirname(path)
        a, b = g.range()
        self._audio(d, range(a, b), path, quick=g.quick.isChecked())

    def _audio(self, d, pages, path, done=None, quick=False):
        from .audiofile import Job
        from . import speech  # noqa: F401
        import threading
        end = threading.Event()
        res = []

        def work(say, stop):
            t0 = time.time()

            def progress(k, n, sec):
                left = (time.time() - t0) / max(1, k) * (n - k)
                say(k, n, "%d min %02d s of audio made. About %s left." % (sec // 60, sec % 60, "%d min" % round(left / 60) if left > 90 else "%d s" % max(1, left)))
            j = Job(d, pages, path, self.set["voice"], self.set["voice_speed"], dict(self.set["read"]), self.words(), progress, lambda e: (res.append(e), end.set()), quick,
                    (self.papers.store, self.papers.pid(d)) if self.papers.pid(d) else None)
            while not end.wait(.2):
                if stop():
                    j.cancelled = True
            if res[0]:
                raise RuntimeError(res[0])

        def fin(err):
            self.toast.say("The audio file could not be made: %s" % err if err else "Audio saved. Send it to your phone and listen anywhere.", 6000)
            if done:
                done(err)
        self._background("Reading \u201c%s\u201d into an audio file\u2026" % d.name[:60], work, fin)

    def run_ocr(self, pages=None):
        d = self.doc
        if not d or not d.ready or self._ocr:
            return
        if not ocr.available():
            return self._message("Text recognition needs one more package.", "Open Help \u203a Python Packages and install rapidocr-onnxruntime. The installed version of PaperGlide has it built in.")
        if pages is None:
            m = QMessageBox(self)
            m.setWindowTitle("Recognize text")
            m.setText("Make scanned pages searchable and copyable.")
            m.setInformativeText("This runs on your computer; nothing is sent anywhere. It takes about a second or more for each page. Printed English and Latin letters work best. "
                                 "Save the PDF afterwards to keep the text.")
            a = m.addButton("All %d pages" % d.n, QMessageBox.ButtonRole.AcceptRole)
            b = m.addButton("Only this page", QMessageBox.ButtonRole.ActionRole)
            m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            m.exec()
            c = m.clickedButton()
            if c not in (a, b):
                return
            pages = [self.view.current()] if c is b else range(d.n)
        self._ocr = o = ocr.Recognizer(d, pages, self)
        g = QProgressDialog("Recognizing text\u2026", "Stop", 0, len(o.pages), self)
        g.setWindowTitle(APP_NAME)
        g.setMinimumDuration(0)
        g.setAutoClose(False)
        g.setAutoReset(False)
        g.setValue(0)
        o.progress.connect(lambda k, n: g.setValue(k))

        def fin(err):
            self._ocr = None
            g.reset()
            g.deleteLater()
            for q in self.pane:
                q.view.viewport().update()
                if q.view.doc is d:
                    q.view.request()
            self.toast.say("Text recognition stopped: %s" % err if err else "The text can now be selected and searched. Save the PDF to keep it.", 5000)
        o.finished.connect(fin)
        g.canceled.connect(o.cancel)

    # ================================================================ pages
    def reorder(self, order):
        d = self.doc
        if d and d.ready:
            self._commit()
            n = d.n - len(order)
            d.reorder(order, lambda err: self.toast.say("The pages could not be changed: %s" % err if err else
                                                         ("%d page%s deleted. " % (n, "s" if n > 1 else "") if n > 0 else "Pages changed. ") + "Undo with Ctrl+Z."))

    def insert_pdf(self, at, path=None):
        d = self.doc
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Insert pages from", self._dir(), "PDF files (*.pdf)")
        if not path or not d:
            return
        import pikepdf
        import tempfile
        fd, tmp = tempfile.mkstemp(suffix=".pdf", prefix="insert-", dir=folder())
        os.close(fd)

        def fin(err):
            if err:
                return self.toast.say("The pages could not be inserted: %s" % err)
            fd2, out = tempfile.mkstemp(suffix=".pdf", prefix="pages-", dir=folder())
            os.close(fd2)

            def work(e, j):
                with pikepdf.open(tmp) as a, pikepdf.open(path) as b:
                    n = len(a.pages)
                    if hasattr(a, "add_pages_from"):
                        a.add_pages_from(b)                      # keeps form fields working
                    else:
                        a.pages.extend(b.pages)
                    for k in range(len(a.pages) - n):
                        p = a.pages[n + k]
                        del a.pages[n + k]
                        a.pages.insert(at + k, p)
                    a.save(out)
                os.unlink(tmp)

            def done(j):
                if j.error:
                    return self.toast.say("The pages could not be inserted. The other PDF may be protected.")
                d._temps.append(out)
                st = (d.work, d.annots, d.touched)

                def go(w, a=None, t=None):
                    d.work = w
                    d._reload_from(w, a, t)
                d._undo = []
                d._push(lambda: go(out), lambda: go(*st))
                self.toast.say("Pages inserted. Undo with Ctrl+Z.")
            self.eng.submit(work, E.P_VISIBLE, done)
        d.save_job(tmp, fin, order=[(i, 0) for i in range(d.n)])

    def extract_pages(self, rows, path=None):
        d = self.doc
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Save pages", os.path.join(self._dir(), "%s p%d.pdf" % (d.name, rows[0] + 1)), "PDF files (*.pdf)")
        if path and os.path.normcase(os.path.abspath(path)) != os.path.normcase(d.path):
            d.save_job(path, lambda err: self.toast.say("The pages could not be saved: %s" % err if err else "Pages saved."), order=[(i, 0) for i in rows])

    # ================================================================ print, drop, help
    def print_doc(self):
        d = self.doc
        if not d or not d.ready:
            return
        from .printwindow import PrintWindow
        self._commit()
        self._printw = PrintWindow(self, d)
        self._printw.open()

    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith((".pdf", ".pgwords", ".pgraph")) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.open_files([u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile().lower().endswith((".pdf", ".pgwords", ".pgraph"))])

    def reveal(self, d=None):
        d = d or self.doc
        if not d:
            return
        import subprocess
        try:
            if sys.platform.startswith("win"):
                subprocess.Popen('explorer /select,"%s"' % os.path.normpath(d.path))
            elif MAC:
                subprocess.Popen(["open", "-R", d.path])
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(d.path)))
        except OSError:
            pass

    def help(self, i=0):
        from .help_window import HelpWindow
        if getattr(self, "_help", None) is None:
            self._help = HelpWindow(self)
        self._help.show_page(i)

    def packages(self):
        from .help_window import PackagesWindow
        PackagesWindow(self).exec()

    def about(self):
        from .help_window import AboutWindow
        AboutWindow(self).exec()

    def create_shortcut(self):
        from .shortcuts import create_shortcut
        try:
            self._message("Shortcut created.", create_shortcut())
        except Exception as ex:
            self._message("The shortcut could not be created.", str(ex))

    def make_default(self):
        from .shortcuts import default_help
        t = default_help()
        self._message("Make PaperGlide the default PDF reader", t)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if getattr(self, "_pop", None):
            self._view_popup()
        self.toast.hide()


class _CountJob(E.Job):
    __slots__ = ("count",)

    def __init__(self, fn, count):
        super().__init__(fn)
        self.count = count


def _pixels(im):
    import numpy as np
    im = im.convertToFormat(QImage.Format.Format_RGB888)
    return np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 3].reshape(im.height(), im.width(), 3).copy()


def asset(name):
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", name)
