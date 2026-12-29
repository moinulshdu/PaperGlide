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
        syncing.asked.connect(self._switched)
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
                self.who.setText("Google account: " + y.s.who if y.s.who else "")
                self.who.setVisible(bool(y.s.who))
                used = y.s.audio_used / 1e6
                self.aud.setText(y.audio_error or ("%d MB of audio are in Google Drive." % round(used) if used >= .5 else ""))
                self.aud.setVisible(bool(self.aud.text()))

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
        v.addWidget(self._soft(("Choose the NEW Google account in the browser. " if self.y.old else "Sign in with the same Google account on all your devices. ") +
                               "When Google asks for access, allow it, and tick the box for Google Drive if there is one. This window goes on by itself."))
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
        self.who = self._soft("")
        v.addWidget(self.who)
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
        for k, t in (("words", "My words and word libraries"), ("places", "Reading and listening places, and the lines beside what I heard"), ("choices", "Voice, speed and what is read")):
            c = QCheckBox(t)
            c.setChecked(y.s.want[k])

            def flip(on, k=k):
                y.s.switch(k, on)
                y.save()
                y.soon(300)
            c.toggled.connect(flip)
            q.addWidget(c)
        v.addWidget(f)
        f = QFrame(objectName="panel")
        q = QVBoxLayout(f)
        q.setContentsMargins(14, 12, 14, 12)
        q.setSpacing(8)
        st = self.win.set
        q.addWidget(QLabel("Audio of my papers", objectName="head"))
        q.addWidget(self._soft("A paper that is ready to listen on one device need not be prepared on the others. About 25 MB for 50 minutes. The PDF itself is not uploaded; it must be on both devices."))

        def pick(k, val):
            st[k] = val
            st.save()
            if k == "audio_sync" and val != "off" and not st["auto_prepare"] and not self.win.papers.worker.first:
                self.toast.say("Prepare papers in Tools \u203a Saved Audio; then they go to your other devices.", 6000)
            y.soon(300)
        from .widgets import segmented
        q.addWidget(segmented([("off", "Off"), ("chosen", "Papers I choose"), ("all", "All prepared papers")], st["audio_sync"], lambda k: pick("audio_sync", k), self.theme))
        q.addWidget(self._soft("To choose a paper, right-click it in the list of open PDFs: Send Audio to My Devices."))
        r = QHBoxLayout()
        r.addWidget(QLabel("Space in Google Drive"))
        r.addStretch()
        r.addWidget(segmented([(500, "500 MB"), (1000, "1 GB"), (3000, "3 GB"), (10000, "10 GB")], st["audio_drive"], lambda k: pick("audio_drive", k), self.theme))
        q.addLayout(r)
        self.aud = self._soft("")
        q.addWidget(self.aud)
        v.addWidget(f)
        v.addWidget(self._step("+", "Connect a phone or another computer", "Copy the setup code, send it to yourself, and paste it in PaperGlide there. Keep it to yourself; it does not contain your sign-in.", _button("Copy the setup code", self._give, True)))
        v.addLayout(self._row(_button("Switch Google account\u2026", self._switch), _button("Disconnect this computer", self._leave), None, _button("Delete from Google Drive\u2026", self._erase)))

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

    def _switch(self):
        """Another account: what will happen is said first."""
        y, mb = self.y, self.y.s.audio_used / 1e6
        m = QMessageBox(self)
        m.setWindowTitle("Switch Google account")
        m.setText("Connect this computer with another Google account?")
        m.setInformativeText("1. Google opens in your browser and asks for a short code. Choose the NEW account there. If the old one appears, click \u201cUse another account\u201d.\n"
                             "2. Everything on this computer goes to a new folder \u201cPaperGlide Sync\u201d in the new account.%s\n"
                             "3. Then switch your other devices in the same way.\n\n"
                             "Your words, places and audio on this computer stay. If you cancel, the old account stays connected." % (" About %d MB of audio go up again." % round(mb) if mb >= 1 and self.win.set["audio_sync"] != "off" else ""))
        a = m.addButton("Continue", QMessageBox.ButtonRole.AcceptRole)
        m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        m.exec()
        if m.clickedButton() is a:
            y.switch()

    def _switched(self, old, new):
        if not old:
            return self.toast.say("Connected with %s." % new if new else "Connected.", 5000)
        m = QMessageBox(self)
        m.setWindowTitle("Switch Google account")
        m.setText("This computer now uses %s." % new)
        m.setInformativeText("Delete the old folder \u201cPaperGlide Sync\u201d in %s?\n\nChoose \u201cKeep it for now\u201d while other devices still use the old account. You can delete the folder later on drive.google.com." % old)
        m.addButton("Keep it for now", QMessageBox.ButtonRole.RejectRole)
        a = m.addButton("Delete the old folder", QMessageBox.ButtonRole.DestructiveRole)
        m.exec()
        if m.clickedButton() is a:
            self.y.erase_old(lambda err: self.toast.say("The old folder was deleted." if err is None else str(err), 6000))
        else:
            self.y.old = None

    def _leave(self):
        if self._sure("Stop syncing on this computer?", "Your words and places stay here and on the other devices.", "Disconnect"):
            self.y.leave()

    def _erase(self):
        if self._sure("Delete the folder \u201cPaperGlide Sync\u201d in Google Drive?", "All devices are disconnected. The words on each device stay there. This cannot be undone.", "Delete"):
            self.y.erase(lambda err: self.toast.say("Deleted from Google Drive." if err is None else str(err), 5000))

