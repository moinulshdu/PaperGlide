"""The window "Sync My Devices"."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QVBoxLayout, QWidget

from . import sync
from .widgets import Toast, tool_button
from .wordwindows import _button


class SyncWindow(QDialog):
    def __init__(self, win, syncing):
        super().__init__(win)
        self.win, self.y = win, syncing
        self.theme = win.set["theme"]
        self.setWindowTitle("Sync my devices")
        self.setMinimumWidth(560)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(24, 20, 24, 20)
        self.lay.setSpacing(0)
        self.box, self.view, self.shown_code = None, "", None
        self.toast = Toast(self)
        syncing.changed.connect(self.show_state)
        syncing.code.connect(self._code)
        self.t = QTimer(self, interval=20000)
        self.t.timeout.connect(self.show_state)
        self.t.start()
        self.show_state()

    # ---- parts
    def _page(self, name):
        if self.box is not None:
            self.box.hide()
            self.lay.removeWidget(self.box)
            self.box.deleteLater()
        self.view, self.box = name, QWidget()
        v = QVBoxLayout(self.box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.lay.addWidget(self.box)
        return v

    @staticmethod
    def _soft(t):
        return QLabel(t, objectName="soft", wordWrap=True)

    def _row(self, *ws):
        r = QHBoxLayout()
        r.setSpacing(8)
        for w in ws:
            r.addStretch() if w is None else r.addWidget(w)
        return r

    def _step(self, n, title, text, *buttons):
        f = QFrame(objectName="panel")
        r = QHBoxLayout(f)
        r.setContentsMargins(14, 12, 14, 12)
        r.setSpacing(12)
        q = QLabel(str(n), objectName="title", alignment=Qt.AlignmentFlag.AlignTop)
        r.addWidget(q)
        v = QVBoxLayout()
        v.setSpacing(4)
        v.addWidget(QLabel(title, objectName="head"))
        v.addWidget(self._soft(text))
        v.addSpacing(4)
        v.addLayout(self._row(*buttons, None))
        r.addLayout(v, 1)
        return f

    def show_state(self):
        y = self.y
        want = "code" if y.signing else "on" if y.on else "ready" if y.s.secret.get("id") else "setup"
        if want != self.view:
            {"code": self._codeview, "on": self._on, "ready": self._ready, "setup": self._setup}[want]()
            QTimer.singleShot(0, self.adjustSize)
        if getattr(self, "st", None) is not None and self.view in ("on", "ready", "setup"):
            t = y.status() if self.view == "on" else y.error
            self.st.setText(t)
            self.st.setVisible(bool(t))
            if self.view == "on":
                others = sorted(n for d, n in y.s.names.items() if d != y.s.dev)
                self.others.setText("Together with: " + ", ".join(others) if others else "No other device has joined yet. Connect the next one with the setup code below.")
                self.now.setEnabled(not y.busy)

    # ---- not set up
    def _setup(self):
        v = self._page("setup")
        v.addWidget(QLabel("Sync my devices", objectName="title"))
        v.addWidget(self._soft("Your words, reading places and voice choices become the same on all your computers and phones. They go through a folder in your own Google Drive. Your PDFs are never uploaded."))
        v.addWidget(self._step(1, "Is another device connected already?", "Open Sync there, copy its setup code, and paste it here.", _button("Paste the setup code\u2026", self._paste)))
        v.addWidget(self._step(2, "Is this the first one?", "Make a free Google project once. It takes about ten minutes, and the guide shows every click. At the end you download a small file from Google.",
                               _button("Show me how", self._how), _button("Choose Google\u2019s file\u2026", self._file, True)))
        self.st = QLabel(objectName="head", wordWrap=True)
        v.addWidget(self.st)

    def _how(self):
        from .manual import PAGES
        self.win.help(next(i for i, (n, _) in enumerate(PAGES) if n == "Sync Your Devices"))

    def _file(self):
        d = os.path.join(os.path.expanduser("~"), "Downloads")
        p, _ = QFileDialog.getOpenFileName(self, "Google\u2019s client file", d if os.path.isdir(d) else "", "Google\u2019s file (*.json);;All files (*)")
        if p:
            try:
                with open(p, encoding="utf-8") as fh:
                    self.use(fh.read(20000))
            except (OSError, UnicodeDecodeError):
                self.use("")

    def _paste(self):
        c = QGuiApplication.clipboard().text().strip()
        t, ok = QInputDialog.getText(self, "Setup code", "Paste the setup code of the other device. It begins with PG4-", text=c if c.startswith("PG4-") else "")
        if ok and t.strip():
            self.use(t)

    def use(self, t):
        try:
            self.y.keep_setup(t)
        except ValueError as ex:
            return self.toast.say(str(ex)[:1].upper() + str(ex)[1:] + ".", 5000)
        self.y.sign_in()

    # ---- the code
    def _ready(self):
        v = self._page("ready")
        v.addWidget(QLabel("Connect Google Drive", objectName="title"))
        v.addWidget(self._soft("Google opens in your browser and asks for a short code. PaperGlide may use only the files it makes itself, in the folder \u201cPaperGlide Sync\u201d. It cannot see your other files."))
        self.st = QLabel(objectName="head", wordWrap=True)
        v.addWidget(self.st)
        v.addLayout(self._row(_button("Use another setup\u2026", self._again), None, _button("Connect Google Drive", self.y.sign_in, True)))

    def _again(self):
        self.y.s.secret = {}
        from .syncing import save_key
        save_key({})
        self.y.error = ""
        self.show_state()

    def _code(self, code, url):
        self.shown_code = code, url
        if self.view != "code":
            self.show_state()
        self.big.setText(code)
        self.go.setEnabled(True)

    def _open(self):
        code, url = self.shown_code
        QGuiApplication.clipboard().setText(code)
        QDesktopServices.openUrl(QUrl(url))
        self.toast.say("The code is copied. Paste it on Google\u2019s page.", 5000)

    def _codeview(self):
        v = self._page("code")
        v.addWidget(QLabel("Type this code on Google\u2019s page", objectName="title"))
        self.big = QLabel("\u2026", alignment=Qt.AlignmentFlag.AlignCenter)
        self.big.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.big.setStyleSheet("font-size: 32px; font-weight: 700; letter-spacing: 3px; padding: 18px;")
        v.addWidget(self.big)
        v.addWidget(self._soft("Sign in with the same Google account on all your devices, and allow the access. This window goes on by itself."))
        self.go = _button("Copy the code and open Google", self._open, True)
        self.go.setEnabled(False)
        v.addLayout(self._row(_button("Cancel", self.y.cancel), None, self.go))

    # ---- connected
    def _on(self):
        y = self.y
        v = self._page("on")
        v.addWidget(QLabel("Sync my devices", objectName="title"))
        self.st = QLabel(objectName="head", wordWrap=True)
        self.now = tool_button("rot", "Sync now", self.theme)
        self.now.clicked.connect(y.round)
        v.addLayout(self._row(self.st, None, self.now))
        self.others = self._soft("")
        v.addWidget(self.others)
        name = QLineEdit(y.s.name)
        name.setMaxLength(40)
        name.setAccessibleName("Name of this computer")
        name.setFixedWidth(240)

        def named():
            t = " ".join(name.text().split())
            if t and t != y.s.name:
                y.s.name = t
                y.s.up |= set(list(y.s.map)[:1])
                y.save()
                y.soon(1000)
        name.editingFinished.connect(named)
        v.addLayout(self._row(QLabel("This computer is called"), name, None))
        f = QFrame(objectName="panel")
        q = QVBoxLayout(f)
        q.setContentsMargins(14, 12, 14, 12)
        q.setSpacing(9)
        for k, t in (("words", "My words and word libraries"), ("places", "Reading and listening places"), ("choices", "Voice, speed and what is read")):
            c = QCheckBox(t)
            c.setChecked(y.s.want[k])

            def flip(on, k=k):
                y.s.switch(k, on)
                y.save()
                y.soon(300)
            c.toggled.connect(flip)
            q.addWidget(c)
        v.addWidget(f)
        v.addWidget(self._step("+", "Connect a phone or another computer", "Copy the setup code, send it to yourself, and paste it in PaperGlide there. Keep it to yourself; it does not contain your sign-in.", _button("Copy the setup code", self._give, True)))
        v.addLayout(self._row(_button("Disconnect this computer", self._leave), None, _button("Delete from Google Drive\u2026", self._erase)))

    def _give(self):
        s = self.y.s.secret
        QGuiApplication.clipboard().setText(sync.setup_code(s["id"], s["key"]))
        self.toast.say("The setup code is copied.", 3500)

    def _sure(self, text, more, yes):
        m = QMessageBox(self)
        m.setWindowTitle("Sync my devices")
        m.setText(text)
        m.setInformativeText(more)
        a = m.addButton(yes, QMessageBox.ButtonRole.DestructiveRole)
        m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        m.exec()
        return m.clickedButton() is a

    def _leave(self):
        if self._sure("Stop syncing on this computer?", "Your words and places stay here and on the other devices.", "Disconnect"):
            self.y.leave()

    def _erase(self):
        if self._sure("Delete the folder \u201cPaperGlide Sync\u201d in Google Drive?", "All devices are disconnected. The words on each device stay there. This cannot be undone.", "Delete"):
            self.y.erase(lambda err: self.toast.say("Deleted from Google Drive." if err is None else str(err), 5000))

