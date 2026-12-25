"""The windows for word libraries: checking terms, and the list of libraries."""
from __future__ import annotations

import json
import os
import re
import threading

from PySide6.QtCore import QAbstractTableModel, QEvent, QModelIndex, QObject, QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QScrollArea, QStyle, QStyledItemDelegate, QTableView, QToolTip, QVBoxLayout, QWidget)

from . import icons, library
from .settings import folder, write_atomic
from .theme import THEMES
from .widgets import Toast, tool_button

FILES = "Word libraries (*.pgwords *.xlsx *.csv *.txt);;All files (*)"
SAVE_AS = "PaperGlide library (*.pgwords);;Excel (*.xlsx);;CSV (*.csv)"
GROUPS = {"collect": (("word", "Unsure words"), ("formula", "Formulas"), ("short", "Abbreviations"), ("name", "Names"), ("done", "Done"), ("skip", "Skipped")),
          "library": (("all", "All"), ("open", "Not checked"), ("done", "Checked"))}
TERM, WHERE, LIKE, PAPERS, PLAY, OK, SKIP = range(7)


class Listen(QObject):
    """Plays one word."""
    failed = Signal(str)
    _made = Signal(object, int)

    def __init__(self, parent, settings):
        super().__init__(parent)
        self.set, self.sp, self.n, self.tts = settings, None, 0, None
        self.t = QTimer(self, interval=30)
        self.t.timeout.connect(self._feed)
        self._made.connect(self._play)

    def play(self, text, sounds=""):
        from . import speech
        from . import voice as V
        self.n += 1
        n = self.n
        if not V.available():
            try:
                from PySide6.QtTextToSpeech import QTextToSpeech
                self.tts = self.tts or QTextToSpeech(self)
                self.tts.say(text.replace(library.MARK, "").replace("-", ""))
            except Exception:
                self.failed.emit("The natural voice is not here yet. Start Read Aloud once to get it.")
            return
        v = self.set["voice"]
        if sounds and v[0] == "b":
            sounds = speech._voice.speller(True)._to_british(sounds)

        def run():
            try:
                a = speech._voice.make(text, v, .95, sounds)
            except Exception as ex:
                a = str(ex)
            try:
                self._made.emit(a, n)
            except RuntimeError:
                pass                                           # the window was closed
        threading.Thread(target=run, daemon=True).start()

    def _play(self, a, n):
        if n != self.n:
            return
        if isinstance(a, str):
            return self.failed.emit("This could not be played: %s" % a)
        from . import speech
        self.stop()
        try:
            self.sp = speech.Speaker(self)
        except Exception:
            self.sp = None
            return self.failed.emit("No loudspeaker or headphones were found.")
        import numpy as np
        self.long = len(a) / speech.V.RATE
        self.sp.add(np.concatenate([a, np.zeros(9000, np.float32)]))
        self.t.start()

    def _feed(self):
        if self.sp is None or self.sp.feed() >= self.long + .3:
            self.stop()

    def stop(self):
        self.t.stop()
        if self.sp is not None:
            self.sp.close()
            self.sp = None


class _Model(QAbstractTableModel):
    edited = Signal(object)

    def __init__(self, mode):
        super().__init__()
        self.mode, self.rows = mode, []

    def show(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, _=QModelIndex()):
        return len(self.rows)

    def columnCount(self, _=QModelIndex()):
        return 7

    def headerData(self, k, o, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and o == Qt.Orientation.Horizontal:
            return ("Term", "Where it appears" if self.mode == "collect" else "Type", "Say it like", "Papers" if self.mode == "collect" else "", "", "", "")[k]
        return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter) if role == Qt.ItemDataRole.TextAlignmentRole else None

    def flags(self, i):
        f = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        return f | Qt.ItemFlag.ItemIsEditable if i.column() == LIKE else f

    def data(self, i, role=Qt.ItemDataRole.DisplayRole):
        q = self.rows[i.row()]
        c = i.column()
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return (q["term"], q["where"] if self.mode == "collect" else {"word": "word", "formula": "formula", "short": "abbreviation", "phrase": "words"}[q["kind"]], q["like"],
                    str(q["papers"]) if self.mode == "collect" else "", "", "", "")[c]
        if role == Qt.ItemDataRole.ToolTipRole:
            return {TERM: q["term"], WHERE: q["where"], LIKE: "Click to change. Write it as it sounds, the loud part in capitals: LANG-myoor. Ordinary words work too." + ("\nExact sounds: " + q["sounds"] if q["sounds"] else ""),
                    PLAY: "Listen (Space)", OK: "Correct (Enter)" if q["state"] != "done" else "Not checked yet", SKIP: "Skip (Delete)" if self.mode == "collect" and q["state"] != "skip" else
                    "Back to the list" if self.mode == "collect" else "Remove (Delete)"}.get(c)
        if role == Qt.ItemDataRole.AccessibleTextRole and c >= PLAY:
            return ("Listen to ", "Correct: ", "Skip ")[c - PLAY] + q["term"]
        return None

    def setData(self, i, v, role=Qt.ItemDataRole.EditRole):
        q = self.rows[i.row()]
        v = " ".join(str(v).split())[:240]
        if i.column() != LIKE or not v or v == q["like"]:
            return False
        q["like"] = v
        self.edited.emit(q)
        self.dataChanged.emit(self.index(i.row(), 0), self.index(i.row(), 6))
        return True


class _Paint(QStyledItemDelegate):
    def __init__(self, parent, theme, mode):
        super().__init__(parent)
        self.th, self.mode = THEMES[theme], mode

    def sizeHint(self, o, i):
        return QSize(60, 46)

    def createEditor(self, parent, o, i):
        e = QLineEdit(parent)
        e.setAccessibleName("Say it like")
        return e

    def updateEditorGeometry(self, e, o, i):
        e.setGeometry(o.rect.adjusted(3, 5, -7, -5))

    def paint(self, p, o, i):
        t, c, r = self.th, i.column(), o.rect
        q = i.model().rows[i.row()]
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = bool(o.state & QStyle.StateFlag.State_Selected)
        if on:
            p.fillRect(r, QColor(t["on"]))
        p.setPen(QColor(t["line"]))
        p.drawLine(r.bottomLeft(), r.bottomRight())
        ink, soft = QColor(t["ink"]), QColor(t["soft"])
        f = QFont(o.font)
        box = r.adjusted(8, 0, -8, 0)
        mid = int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        if c == TERM:
            f.setWeight(QFont.Weight.DemiBold)
            p.setFont(f)
            p.setPen(ink)
            p.drawText(box, mid, QFontMetrics(f).elidedText(q["term"], Qt.TextElideMode.ElideRight, box.width()))
        elif c == WHERE:
            f.setPixelSize(12)
            p.setPen(soft)
            p.setFont(f)
            self._sentence(p, f, box, i.data() or "", q["term"], soft, ink)
        elif c == LIKE:
            b = QRectF(r.adjusted(3, 6, -7, -7))
            p.setPen(QColor(t["accent"] if on else t["line"]))
            p.setBrush(QBrush(QColor(t["card"])))
            p.drawRoundedRect(b, 8, 8)
            p.setPen(ink)
            p.setFont(f)
            p.drawText(b.adjusted(10, 0, -8, 0), mid, QFontMetrics(f).elidedText(q["like"], Qt.TextElideMode.ElideRight, int(b.width()) - 18))
        elif c == PAPERS:
            p.setPen(soft)
            p.setFont(f)
            p.drawText(box, mid, i.data() or "")
        else:
            done = c == OK and q["state"] == "done"
            z = QRectF(r.center().x() - 16, r.center().y() - 16, 34, 34)
            hot = o.state & QStyle.StateFlag.State_MouseOver
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t["accent"] if done else t["hover"] if hot else t["field"]))
            p.drawRoundedRect(z, 9, 9)
            back = c == SKIP and self.mode == "collect" and q["state"] == "skip"
            n = ("play", "check", "undo" if back else "x" if self.mode == "collect" else "trash")[c - PLAY]
            icons.icon(n, t["accentink"] if done else t["accent"], None, 18).paint(p, z.adjusted(8, 8, -8, -8).toRect())
        p.restore()

    @staticmethod
    def _sentence(p, f, box, s, term, soft, ink):
        """The sentence, with the term in the middle and dark."""
        m = QFontMetrics(f)
        k = s.lower().find(term.lower())
        if k < 0:
            return p.drawText(box, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), m.elidedText(s, Qt.TextElideMode.ElideRight, box.width()))
        a, b, c = s[:k], s[k:k + len(term)], s[k + len(term):]
        g = QFont(f)
        g.setWeight(QFont.Weight.DemiBold)
        mb = QFontMetrics(g)
        room = box.width() - mb.horizontalAdvance(b)
        left = min(m.horizontalAdvance(a), max(room // 2, room - m.horizontalAdvance(c)))
        a = m.elidedText(a, Qt.TextElideMode.ElideLeft, max(0, left))
        x = box.left()
        for t, h, q, col in ((a, f, m, soft), (b, g, mb, ink), (None, f, m, soft)):
            if t is None:
                t = m.elidedText(c, Qt.TextElideMode.ElideRight, max(0, box.right() - x))
            p.setFont(h)
            p.setPen(col)
            w = q.horizontalAdvance(t)
            p.drawText(QRect(int(x), box.top(), w + 4, box.height()), int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), t)
            x += w


class _Table(QTableView):
    keyed = Signal(str)

    def keyPressEvent(self, e):
        k = {Qt.Key.Key_Space: "play", Qt.Key.Key_Return: "ok", Qt.Key.Key_Enter: "ok", Qt.Key.Key_Delete: "skip", Qt.Key.Key_Backspace: "skip", Qt.Key.Key_F2: "edit"}.get(e.key())
        if k and self.state() != QAbstractItemView.State.EditingState and self.currentIndex().isValid():
            return self.keyed.emit(k)
        super().keyPressEvent(e)


def _button(text, fn, primary=False):
    b = QPushButton(text, objectName="primary" if primary else "")
    b.setAutoDefault(False)
    b.clicked.connect(lambda *_: fn())
    return b


class TermsWindow(QDialog):
    """Listen, correct, tick. mode "collect": terms found in papers; "library": the terms of one library."""
    saved = Signal(object)                  # Library, or a dict for "My words"

    def __init__(self, parent, settings, rows, mode="collect", title="Terms to check", about="", lib=None, shelf=None, own=False):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.set, self.rows, self.mode, self.lib, self.shelf, self.own = settings, rows, mode, lib, shelf, own
        self.theme = settings["theme"]
        self.changed = False
        self.setWindowTitle(title)
        self.resize(1020, 660)
        self.listen = Listen(self, settings)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(10)
        row = QHBoxLayout()
        row.addWidget(QLabel(title, objectName="title"))
        row.addWidget(QLabel(about, objectName="soft"))
        row.addStretch()
        self.q = QLineEdit(placeholderText="Find a term", clearButtonEnabled=True)
        self.q.setFixedWidth(190)
        self.q.textChanged.connect(lambda _: self._show())
        row.addWidget(self.q)
        for ic, tip, fn in (("plus", "Add a term", self.add_term), ("open", "Bring in terms from a library, Excel or CSV file", self.bring), ("share", "Save a copy to share", self.share)):
            b = tool_button(ic, tip, self.theme)
            b.clicked.connect(lambda *_, fn=fn: fn())
            row.addWidget(b)
        lay.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.g = QButtonGroup(self)
        self.tab = {}
        for k, n in GROUPS[mode]:
            b = QPushButton(n, checkable=True)
            b.setAutoDefault(False)
            b.setProperty("name", n)
            b.clicked.connect(lambda *_, k=k: self._show(k))
            self.g.addButton(b)
            self.tab[k] = b
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        self.t = _Table()
        self.t.setAccessibleName(title)
        self.m = _Model(mode)
        self.m.edited.connect(self._edited)
        self.t.setModel(self.m)
        self.t.setItemDelegate(_Paint(self.t, self.theme, mode))
        self.t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.t.setShowGrid(False)
        self.t.setMouseTracking(True)
        self.t.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.t.verticalHeader().hide()
        self.t.verticalHeader().setDefaultSectionSize(46)
        h = self.t.horizontalHeader()
        h.setHighlightSections(False)
        h.setMinimumSectionSize(44)
        for c, w in ((TERM, 190), (WHERE, 330 if mode == "collect" else 120), (LIKE, 200), (PAPERS, 66 if mode == "collect" else 44), (PLAY, 44), (OK, 44), (SKIP, 48)):
            self.t.setColumnWidth(c, w)
        h.setSectionResizeMode(LIKE, QHeaderView.ResizeMode.Stretch)
        if mode != "collect":
            self.t.setColumnHidden(PAPERS, True)
        self.t.clicked.connect(self._click)
        self.t.keyed.connect(self._key)
        lay.addWidget(self.t, 1)
        self.none = QLabel("", objectName="soft", alignment=Qt.AlignmentFlag.AlignCenter, wordWrap=True)
        lay.addWidget(self.none)
        row = QHBoxLayout()
        row.addWidget(QLabel("Listen, correct it if needed, then tick. Write it as it sounds, the loud part in capitals: LANG-myoor." + (" Skip what you do not care about." if mode == "collect" else ""), objectName="soft", wordWrap=True), 1)
        row.addWidget(_button("Add a term", self.add_term))
        row.addWidget(_button("Save library" if not own else "Save", self.save, True))
        lay.addLayout(row)
        self.toast = Toast(self)
        self.listen.failed.connect(lambda m: self.toast.say(m, 5000))
        self._show(GROUPS[mode][0][0])
        self.t.setFocus()

    # ---- the list
    def _in(self, q, k):
        if self.mode == "library":
            return q["state"] != "gone" and (k == "all" or (q["state"] == "done") == (k == "done"))
        return q["state"] == k if k in ("done", "skip") else not q["state"] and q["group"] == k

    def _show(self, k=None, keep=None):
        self.k = k = k or self.k
        self.tab[k].setChecked(True)
        t = self.q.text().strip().lower()
        for n, b in self.tab.items():
            b.setText("%s  %d" % (b.property("name"), sum(self._in(q, n) for q in self.rows)))
        rows = [q for q in self.rows if self._in(q, k) and (not t or t in q["term"].lower() or t in q["like"].lower())]
        self.m.show(rows)
        self.none.setVisible(not rows)
        self.none.setText("No term contains \u201c%s\u201d here." % self.q.text() if t else "Nothing is left here." if self.rows else "No terms yet. Add one with the button below.")
        if rows:
            self._select(min(keep or 0, len(rows) - 1))

    def _select(self, n):
        self.t.setCurrentIndex(self.m.index(n, LIKE))
        self.t.scrollTo(self.m.index(n, LIKE))

    def _click(self, i):
        if i.column() == LIKE:
            self.t.edit(i)
        elif i.column() >= PLAY:
            self._key(("play", "ok", "skip")[i.column() - PLAY])

    def _key(self, k):
        i = self.t.currentIndex()
        if not i.isValid():
            return
        q = self.m.rows[i.row()]
        if k == "play":
            self.play(q)
        elif k == "edit":
            self.t.edit(self.m.index(i.row(), LIKE))
        else:
            self.changed = True
            if k == "ok":
                q["state"] = "" if q["state"] == "done" else "done"
            else:
                q["state"] = "gone" if self.mode == "library" else "" if q["state"] == "skip" else "skip"
            if self.mode == "library" and k == "ok" and self.k == "all":
                self._show(None, i.row() + (q["state"] == "done"))
            else:
                self._show(None, i.row())

    def _edited(self, q):
        self.changed = True
        q["sounds"] = sounds_of(q["term"], q["like"], q["kind"])

    def play(self, q):
        if q["sounds"] and q["kind"] == "word":
            self.listen.play(q["term"], q["sounds"])
        else:
            self.listen.play(library.marked(q["like"]))

    # ---- more terms
    def add_term(self):
        g = AddTerm(self, self.listen)
        if not g.exec():
            return
        q = row_of(g.term())
        q.update(state="done", group="word")
        self._put(q)
        self.changed = True
        self.q.clear()
        self._show("done")
        n = next((k for k, x in enumerate(self.m.rows) if x is q), 0)
        self._select(n)

    def _put(self, q):
        old = next((x for x in self.rows if x["term"] == q["term"] and x["state"] != "gone"), None)
        if old is not None:
            q.update({k: old[k] for k in ("where", "papers", "uses", "group") if old[k]})
            self.rows[self.rows.index(old)] = q
        else:
            self.rows.insert(0, q)
        return old

    def bring(self):
        p, _ = QFileDialog.getOpenFileName(self, "Bring in terms", self.set["last_dir"], FILES)
        if not p:
            return
        try:
            lib = library.load(p)
        except (OSError, ValueError) as ex:
            return self.toast.say("%s: %s." % (os.path.basename(p), ex), 6000)
        at = {q["term"]: k for k, q in enumerate(self.rows) if q["state"] != "gone"}
        n = 0
        for t in lib.terms:
            q = row_of(t)
            k = at.get(q["term"])
            if k is not None:
                q.update({f: self.rows[k][f] for f in ("where", "papers", "uses", "group") if self.rows[k][f]})
                self.rows[k] = q
            else:
                at[q["term"]] = len(self.rows)
                self.rows.append(q)
            if self.mode == "collect":
                q["state"] = "done"
            n += 1
        self.changed = True
        self._show()
        self.toast.say("%d terms were brought in from \u201c%s\u201d." % (n, lib.name))

    # ---- saving
    def terms(self):
        if self.mode == "collect":
            return [term_of(q) for q in self.rows if q["state"] == "done"]
        return [term_of(q) for q in self.rows if q["state"] != "gone"]

    def save(self):
        t = self.terms()
        if self.own:
            self.changed = False
            self.saved.emit({q["term"]: q["like"] for q in t})
            return self.accept()
        if not t:
            return self.toast.say("Tick the terms that are correct first. Only those go into the library.", 5000)
        if self.mode == "library":
            lib = self.lib
            lib.terms, lib.version = t, lib.version + 1
            self.changed = False
            self.saved.emit(lib)
            return self.accept()
        g = SaveLibrary(self, self.set, self.shelf, len(t))
        if not g.exec():
            return
        lib = g.library(t)
        self.changed = False
        self.saved.emit(lib)
        if g.copy.isChecked():
            share(self, self.set, lib)
        self.toast.say("\u201c%s\u201d is saved with %d terms. Read Aloud uses it from now on." % (lib.name, len(lib.terms)), 6000)

    def share(self):
        t = self.terms()
        if not t:
            return self.toast.say("There is nothing to share yet. Tick the terms that are correct first.", 5000)
        lib = self.lib or library.Library("My words" if self.own else "My library", self.set["author"])
        p = share(self, self.set, library.Library(lib.name, lib.author, lib.version, lib.about, t))
        if p:
            self.toast.say("Saved. Anyone can open \u201c%s\u201d with PaperGlide." % os.path.basename(p), 5000)

    def reject(self):
        self.listen.stop()
        if self.mode == "collect":
            keep_check(self.rows, self.windowTitle())
        elif self.changed:
            m = QMessageBox(self)
            m.setWindowTitle("Word library")
            m.setText("Keep your changes?")
            a = m.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
            b = m.addButton("Do not save", QMessageBox.ButtonRole.DestructiveRole)
            m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            m.exec()
            if m.clickedButton() is a:
                return self.save()
            if m.clickedButton() is not b:
                return None
        super().reject()

    def closeEvent(self, e):
        e.ignore()
        self.reject()


# ------------------------------------------------------------------ between rows, terms and files
def sounds_of(t, like, kind=""):
    """The exact sounds that belong to a text, for one word."""
    from . import speech
    if (kind or library.kind_of(t)) != "word" or " " in like:
        return ""
    if re.fullmatch(r"[/\[].+[/\]]", like):
        return library.clean_sounds(like)
    return library.clean_sounds(speech._voice.speller().sounds(library.marked(like)))


def row_of(t):
    like = t["like"] or library.respell(t["sounds"])
    return dict(term=t["term"], like=like, sounds=t["sounds"] or sounds_of(t["term"], like, t["kind"]), kind=t["kind"], group={"phrase": "word"}.get(t["kind"], t["kind"]), papers=0, uses=0, where="",
                state="done" if t["checked"] else "")


def term_of(q):
    like = q["like"]
    if re.fullmatch(r"[/\[].+[/\]]", like) and q["sounds"]:
        like = library.respell(q["sounds"])
    return library.term(q["term"], like, q["sounds"], q["kind"], q["state"] == "done")


def check_rows(found):
    return [dict(q, kind=library.kind_of(q["term"]) if q["group"] in ("word", "name") else q["group"], state="") for q in found]


_CHECK = "terms.json"


def keep_check(rows, _title=""):
    """The list stays on this computer, so that the work can go on another day."""
    try:
        write_atomic(os.path.join(folder(), _CHECK), json.dumps(rows, ensure_ascii=False))
    except OSError:
        pass


def last_check():
    try:
        with open(os.path.join(folder(), _CHECK), encoding="utf-8") as fh:
            r = json.load(fh)
        need = {"term", "like", "sounds", "kind", "group", "papers", "uses", "where", "state"}
        return [q for q in r if need <= set(q)]
    except (OSError, ValueError, TypeError):
        return []


def share(parent, settings, lib):
    start = os.path.join(settings["last_dir"] or os.path.expanduser("~"), library.file_name(lib.name))
    p, f = QFileDialog.getSaveFileName(parent, "Save a copy to share", start, SAVE_AS)
    if not p:
        return ""
    if not os.path.splitext(p)[1]:
        p += ".xlsx" if "xlsx" in f else ".csv" if "csv" in f else ".pgwords"
    try:
        lib.save(p)
    except OSError as ex:
        QMessageBox.warning(parent, "Word library", "The file could not be saved: %s" % ex)
        return ""
    settings["last_dir"] = os.path.dirname(p)
    return p


class AddTerm(QDialog):
    def __init__(self, parent, listen):
        super().__init__(parent)
        self.setWindowTitle("Add a term")
        self.setMinimumWidth(430)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)
        f = QFormLayout()
        f.setVerticalSpacing(10)
        self.a = QLineEdit(placeholderText="as it is printed, such as Langmuir or CsPbX3")
        self.b = QLineEdit(placeholderText="LANG-myoor, or ordinary words")
        f.addRow("Term", self.a)
        f.addRow("Say it like", self.b)
        lay.addLayout(f)
        lay.addWidget(QLabel("Write it as it sounds, the loud part in capitals. For a formula or an abbreviation, write the words: cesium lead halide.", objectName="soft", wordWrap=True))
        row = QHBoxLayout()

        def hear():
            t = self.term()
            if t["term"]:
                listen.play(t["term"] if t["sounds"] else library.marked(t["like"] or t["term"]), t["sounds"])
        row.addWidget(_button("Listen", hear))
        row.addStretch()
        row.addWidget(_button("Cancel", self.reject))
        self.ok = _button("Add", self.accept, True)
        self.ok.setDefault(True)
        self.ok.setEnabled(False)
        row.addWidget(self.ok)
        lay.addLayout(row)
        for e in (self.a, self.b):
            e.textChanged.connect(lambda _: self.ok.setEnabled(bool(self.a.text().strip() and self.b.text().strip())))

    def term(self):
        t = library.term(self.a.text(), self.b.text(), "", "", True)
        t["sounds"] = sounds_of(t["term"], t["like"] or t["term"], t["kind"]) if t["term"] else ""
        if re.fullmatch(r"[/\[].+[/\]]", t["like"]) and t["sounds"]:
            t["like"] = library.respell(t["sounds"])
        return t


class SaveLibrary(QDialog):
    def __init__(self, parent, settings, shelf, n):
        super().__init__(parent)
        self.set, self.shelf = settings, shelf
        self.setWindowTitle("Save library")
        self.setMinimumWidth(430)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)
        lay.addWidget(QLabel("%d checked terms go into the library" % n, objectName="head"))
        f = QFormLayout()
        f.setVerticalSpacing(10)
        self.name = QComboBox(editable=True)
        self.name.addItems([lib.name for name, _, lib in shelf.all() if shelf.mine(name)] or ["Nanocrystals"])
        self.name.setMinimumWidth(250)
        self.author = QLineEdit(settings["author"], placeholderText="your name, so that others know who checked it")
        f.addRow("Name", self.name)
        f.addRow("Checked by", self.author)
        lay.addLayout(f)
        lay.addWidget(QLabel("Choose a library that you have already, and the terms are added to it.", objectName="soft", wordWrap=True))
        self.copy = QCheckBox("Also save a file that I can share")
        lay.addWidget(self.copy)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(_button("Cancel", self.reject))
        b = _button("Save library", self.accept, True)
        b.setDefault(True)
        row.addWidget(b)
        lay.addLayout(row)

    def library(self, terms):
        name = " ".join(self.name.currentText().split())[:60] or "My library"
        old = next((lib for n, _, lib in self.shelf.all() if self.shelf.mine(n) and lib.name.lower() == name.lower()), None)
        d = {q["term"]: q for q in (old.terms if old else ())}
        d.update({q["term"]: q for q in terms})
        if self.author.text().strip():
            self.set["author"] = self.author.text().strip()
        return library.Library(old.name if old else name, self.author.text().strip() or (old.author if old else ""), old.version + 1 if old else 1, old.about if old else "", d.values())


# ------------------------------------------------------------------ the list of libraries
class LibrariesWindow(QDialog):
    changed = Signal()
    collect = Signal()

    def __init__(self, parent, settings, shelf):
        super().__init__(parent)
        self.set, self.shelf, self.online = settings, shelf, []
        self.theme = settings["theme"]
        self.setWindowTitle("Word libraries")
        self.resize(760, 600)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(10)
        row = QHBoxLayout()
        row.addWidget(QLabel("Word libraries", objectName="title"))
        row.addStretch()
        row.addWidget(_button("Open a library file", self.open_file))
        self.look = _button("Look for new ones", self.look_online)
        self.look.setToolTip("Lists the libraries in PaperGlide's place on GitHub")
        row.addWidget(self.look)
        lay.addLayout(row)
        lay.addWidget(QLabel("They tell Read Aloud how to say the terms of your field. When two libraries disagree, a term that was checked wins, then the higher library.", objectName="soft", wordWrap=True))
        a = QScrollArea(widgetResizable=True)
        a.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        w = QWidget()
        self.list = QVBoxLayout(w)
        self.list.setContentsMargins(0, 4, 0, 4)
        self.list.setSpacing(8)
        a.setWidget(w)
        lay.addWidget(a, 1)
        row = QHBoxLayout()
        self.more = _button("Go on with the last check", self.go_on)
        row.addWidget(self.more)
        row.addStretch()
        b = _button("Find terms in my papers\u2026", self.collect.emit, True)
        b.setToolTip("Looks through a folder of PDFs for terms that the voice is not sure of")
        row.addWidget(b)
        lay.addLayout(row)
        self.toast = Toast(self)
        self.fill()

    def fill(self):
        while self.list.count():
            w = self.list.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        self.more.setVisible(os.path.isfile(os.path.join(folder(), _CHECK)))
        n = len(self.set["say"])
        self._card("My words", "%d term%s, only yours" % (n, "" if n == 1 else "s"), None, [("pen", "Change", self.edit_own), ("share", "Save a copy to share", self.share_own)])
        have = self.shelf.all()
        for k, (name, on, lib) in enumerate(have):
            mine, base = self.shelf.mine(name), os.path.isfile(os.path.join(library.BUILT_IN, name))
            t = sum(q["checked"] for q in lib.terms)
            d = "%s, %s" % (_count(lib), "all checked" if t == len(lib.terms) else "%s checked" % format(t, ",") if t else "not checked by a person yet")
            d += (", by %s" % lib.author if lib.author and lib.author != "PaperGlide" else "") + (", version %d" % lib.version if mine else ", comes with PaperGlide")
            b = []
            if k:
                b.append(("above", "Move up", lambda name=name: self._move(name, -1)))
            b += [("pen", "Look at the terms and change them", lambda name=name: self.edit(name)), ("share", "Save a copy to share", lambda lib=lib: self._share(lib))]
            if mine:
                b.append(("undo" if base else "trash", "Back to the one that comes with PaperGlide" if base else "Remove", lambda name=name: self.remove(name)))
            self._card(lib.name, d, on, b, lambda v, name=name: self._switch(name, v), lib.about)
        by = {lib.name.lower(): lib for _, _, lib in have}
        for lib in self.online:
            old = by.get(lib.name.lower())
            if old and old.version >= lib.version:
                continue
            self._card(lib.name, "%s%s, version %d" % (_count(lib), ", by " + lib.author if lib.author else "", lib.version), None,
                       [("", "Update" if old else "Add", lambda lib=lib: self._take(lib))], None, lib.about)
        self.list.addStretch()

    def _card(self, name, about, on, buttons, switch=None, tip=""):
        w = QFrame(objectName="panel")
        w.setToolTip(tip)
        r = QHBoxLayout(w)
        r.setContentsMargins(14, 11, 12, 11)
        r.setSpacing(8)
        if on is not None:
            c = QCheckBox()
            c.setAccessibleName("Use " + name)
            c.setToolTip("Use this library")
            c.setChecked(on)
            c.toggled.connect(switch)
            r.addWidget(c)
        v = QVBoxLayout()
        v.setSpacing(2)
        v.addWidget(QLabel(name, objectName="head", textFormat=Qt.TextFormat.PlainText))
        v.addWidget(QLabel(about, objectName="soft", wordWrap=True, textFormat=Qt.TextFormat.PlainText))
        r.addLayout(v, 1)
        for ic, tp, fn in buttons:
            if ic:
                b = tool_button(ic, tp, self.theme)
                b.setAccessibleName("%s: %s" % (tp, name))
                b.clicked.connect(lambda *_, fn=fn: fn())
            else:
                b = _button(tp, fn, True)
            r.addWidget(b)
        self.list.addWidget(w)

    # ---- what the buttons do
    def _done(self):
        self.changed.emit()
        QTimer.singleShot(0, self.fill)

    def _switch(self, name, on):
        self.shelf.switch(name, on)
        self.changed.emit()

    def _move(self, name, by):
        self.shelf.move(name, by)
        self._done()

    def _take(self, lib):
        self.shelf.add(lib)
        self._done()
        self.toast.say("\u201c%s\u201d is added. Read Aloud uses it from now on." % lib.name, 5000)

    def _share(self, lib):
        p = share(self, self.set, lib)
        if p:
            self.toast.say("Saved. Anyone can open \u201c%s\u201d with PaperGlide." % os.path.basename(p), 5000)

    def share_own(self):
        if not self.set["say"]:
            return self.toast.say("You have no words of your own yet.")
        self._share(library.Library("My words", self.set["author"], 1, "", [term_of(q) for q in self._own_rows()]))

    def _own_rows(self):
        return [row_of(library.term(k, v, sounds_of(k, v), "", True)) for k, v in sorted(self.set["say"].items(), key=lambda q: q[0].lower())]

    def remove(self, name):
        lib = self.shelf.get(name)
        m = QMessageBox(self)
        m.setWindowTitle("Word libraries")
        m.setText("Remove \u201c%s\u201d from this computer?" % (lib.name if lib else name))
        m.setInformativeText("Save a copy first if you want to keep it.")
        a = m.addButton("Remove", QMessageBox.ButtonRole.DestructiveRole)
        m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        m.exec()
        if m.clickedButton() is a:
            if lib and hasattr(self.parent(), "sync"):
                self.parent().sync.removed(lib.name)
            self.shelf.remove(name)
            self._done()

    def edit_own(self):
        g = TermsWindow(self, self.set, self._own_rows(), "library", "My words", "they win over every library", shelf=self.shelf, own=True)

        def ok(d):
            self.set["say"].clear()
            self.set["say"].update(d)
            self._done()
        g.saved.connect(ok)
        self._g = g
        g.open()

    def edit(self, name):
        lib = self.shelf.get(name)
        if lib is None:
            return
        lib = library.Library(lib.name, lib.author, lib.version, lib.about, [dict(q) for q in lib.terms])
        g = TermsWindow(self, self.set, [row_of(q) for q in lib.terms], "library", lib.name, "by " + lib.author if lib.author else "", lib, self.shelf)

        def ok(lib):
            if lib.author == "PaperGlide" and self.set["author"]:
                lib.author = self.set["author"]
            self.shelf.add(lib)
            self._done()
            self.toast.say("\u201c%s\u201d is saved as version %d." % (lib.name, lib.version))
        g.saved.connect(ok)
        self._g = g
        g.open()

    def open_file(self, path=""):
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open a library file", self.set["last_dir"], FILES)
        if not path:
            return
        self.set["last_dir"] = os.path.dirname(path)
        try:
            lib = library.load(path)
        except (OSError, ValueError) as ex:
            return self.toast.say("\u201c%s\u201d could not be opened: %s." % (os.path.basename(path), ex), 7000)
        old = next((x for _, _, x in self.shelf.all() if x.name.lower() == lib.name.lower()), None)
        m = QMessageBox(self)
        m.setWindowTitle("Word libraries")
        m.setTextFormat(Qt.TextFormat.PlainText)
        m.setText(("Replace \u201c%s\u201d with this file?" if old else "Add \u201c%s\u201d?") % lib.name)
        m.setInformativeText("%s%s, version %d.%s" % (_count(lib), " by " + lib.author if lib.author else "", lib.version, " You have version %d with %s terms." % (old.version, format(len(old.terms), ",")) if old else
                             " Read Aloud will use them in every paper."))
        a = m.addButton("Replace" if old else "Add", QMessageBox.ButtonRole.AcceptRole)
        m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        m.exec()
        if m.clickedButton() is a:
            self._take(lib)

    def go_on(self):
        self.parent()._terms(last_check(), "from your last look")

    # ---- the libraries on GitHub
    def look_online(self):
        from . import net, updates
        self.look.setEnabled(False)
        self.toast.say("Looking for libraries\u2026")
        got, todo = [], []

        def fin(err=""):
            self.look.setEnabled(True)
            self.online = got
            self.fill()
            by = {lib.name.lower(): lib.version for _, _, lib in self.shelf.all()}
            new = [q for q in got if by.get(q.name.lower(), -1) < q.version]
            self.toast.say("GitHub could not be reached: %s" % err if err else "%d new librar%s." % (len(new), "y is at the end of the list" if len(new) == 1 else "ies are at the end of the list") if new
                           else "There are no new libraries at the moment.", 5000)

        def nxt():
            if not todo:
                return fin()
            url, name = todo.pop(0)

            def one(body, err):
                if not err:
                    try:
                        got.append(library.parse(body.encode("utf-8"), name))
                    except ValueError:
                        pass
                nxt()
            net.text(self, url, one, 30000)

        def listed(body, err):
            if err == "404":
                return fin()
            if err:
                return fin(err)
            try:
                todo.extend(updates.libraries(body))
            except (ValueError, TypeError, KeyError):
                return fin("the answer could not be read")
            nxt()
        net.text(self, updates.LIBRARIES, listed)


def _count(lib):
    n = len(lib.terms)
    return "%s term%s" % (format(n, ","), "" if n == 1 else "s")


def ask_folder(parent, settings):
    """What to look through: a folder of papers. -> (folder, [pdf])"""
    from .collect import pdfs_in
    m = QMessageBox(parent)
    m.setWindowTitle("Find terms in my papers")
    m.setText("Choose a folder with papers from your field.")
    m.setInformativeText("PaperGlide reads the PDFs in it and lists only the terms that it is not sure how to say, the most used first. The papers stay as they are, and nothing leaves your computer.")
    a = m.addButton("Choose a folder\u2026", QMessageBox.ButtonRole.AcceptRole)
    m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
    m.exec()
    if m.clickedButton() is not a:
        return "", []
    d = QFileDialog.getExistingDirectory(parent, "Folder with papers", settings["last_dir"])
    return d, pdfs_in(d) if d else []
