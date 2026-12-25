"""Sync on the computer: when it runs, where its two small files are, and what the window shows of it. The rules are in sync.py."""
from __future__ import annotations

import base64
import json
import os
import platform
import re
import sys
import time

from PySide6.QtCore import QEventLoop, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication

from . import engine as E
from . import library, net, sync
from .settings import folder, write_atomic

EVERY = 60000                        # while the window is in use
QUIET = 300000                       # while it is in the background
WORDS, PLACES = 4000, 20000          # how long a change waits, so that several go up together


def device_name():
    n = ""
    if sys.platform == "darwin":
        try:
            import subprocess
            n = subprocess.run(["scutil", "--get", "ComputerName"], capture_output=True, text=True, timeout=3).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
    n = n or re.sub(r"\.(local|lan|home)$", "", platform.node() or "")
    return n[:40] or "My computer"


# ------------------------------------------------------------------ the key to Google Drive, readable for this user only
def _dpapi(b, lock):
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]
    a, o = Blob(len(b), ctypes.cast(ctypes.create_string_buffer(b, len(b)), ctypes.POINTER(ctypes.c_char))), Blob()
    f = ctypes.windll.crypt32.CryptProtectData if lock else ctypes.windll.crypt32.CryptUnprotectData
    if not f(ctypes.byref(a), None, None, None, None, 1, ctypes.byref(o)):
        raise OSError("the key could not be read")
    try:
        return ctypes.string_at(o.p, o.n)
    finally:
        ctypes.windll.kernel32.LocalFree(o.p)


def load_key():
    try:
        with open(os.path.join(folder(), "sync.key"), "rb") as fh:
            kind, _, t = fh.read().partition(b":")
        b = base64.b64decode(t)
        d = json.loads(_dpapi(b, False) if kind == b"windows" else b)
        return {k: v for k, v in d.items() if k in ("id", "key", "refresh") and isinstance(v, str)}
    except (OSError, ValueError, AttributeError):
        return {}


def save_key(d):
    p = os.path.join(folder(), "sync.key")
    if not d:
        if os.path.exists(p):
            os.unlink(p)
        return
    b = json.dumps(d).encode()
    kind = b"file"
    if sys.platform.startswith("win"):
        try:
            b, kind = _dpapi(b, True), b"windows"               # locked with the user's Windows account
        except (OSError, AttributeError, ValueError):
            pass                                               # the file itself is in the user's own folder
    t = kind + b":" + base64.b64encode(b)
    fd = os.open(p + ".part", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(t)
    os.replace(p + ".part", p)


class Syncing(QObject):
    changed = Signal()               # the status is another one
    code = Signal(str, str)          # sign-in: what to type, and where

    def __init__(self, win):
        super().__init__(win)
        self.win, self.set = win, win.set
        self.path = os.path.join(folder(), "sync.json")
        try:
            with open(self.path, encoding="utf-8") as fh:
                st = json.load(fh)
        except (OSError, ValueError):
            st = None
        self.s = sync.Sync(st, load_key(), device_name())
        self.busy, self.error, self.need, self.signing = False, "", False, False
        self.rep, self.gen, self.tries = None, None, 0
        self.ask = net.ask                                     # the tests put their own Google here
        self.papers, self.base, self.shown = {}, {}, {}        # document -> how it is recognized; where it stood; what was offered
        self.trust = not getattr(self.set, "fresh", False)
        self.t = QTimer(self, singleShot=True)
        self.t.timeout.connect(self.round)
        self.at = 0.0
        self.move = QTimer(self, singleShot=True, interval=1200)
        self.move.timeout.connect(self.note_place)
        self._base_libs = None
        self.dirty_file = False
        QApplication.instance().applicationStateChanged.connect(self._state)
        if self.s.on:
            self.soon(1500)

    # ---- files
    def save(self):
        try:
            write_atomic(self.path, json.dumps(self.s.state(), ensure_ascii=False, separators=(",", ":")))
        except OSError:
            pass

    def built(self):
        if self._base_libs is None:
            self._base_libs = []
            if os.path.isdir(library.BUILT_IN):
                for f in sorted(os.listdir(library.BUILT_IN)):
                    if f.lower().endswith(".pgwords"):
                        self._base_libs.append(library.load(os.path.join(library.BUILT_IN, f)))
        return self._base_libs

    # ---- when
    @property
    def on(self):
        return self.s.on

    def soon(self, ms):
        """The next round in at most ms."""
        if not self.on:
            return
        end = time.monotonic() + ms / 1000
        if not self.t.isActive() or end < self.at:
            self.at = end
            self.t.start(ms)

    def _state(self, st):
        if self.on and st == Qt.ApplicationState.ApplicationActive and time.time() * 1000 - self.s.last > 15000:
            self.soon(400)
        elif self.on and st != Qt.ApplicationState.ApplicationActive and self.s.up:
            self.note_place()
            self.soon(500)                                     # perhaps the user goes on with the phone

    def editing(self):
        """A window with words is open; its list must not change under the user's hands."""
        for w in QApplication.topLevelWidgets():
            if w.isVisible() and (type(w).__name__ == "WordsDialog" or type(w).__name__ == "TermsWindow" and w.mode == "library"):
                return True
        return False

    # ---- one round
    def round(self):
        if not self.on or self.busy:
            return
        if self.editing():
            return self.soon(5000)
        self.note()
        if self.s.hole:
            self.show_all()
        self.save()
        self.busy = True
        self.changed.emit()
        self._drive(self.s.run(), self._end)

    def _end(self, err):
        self.busy = False
        if err is None:
            self.error, self.need, self.tries = "", False, 0
        elif isinstance(err, sync.SignIn):
            self.error, self.need = str(err), True
            save_key(self.s.secret)
            self.win.toast.say("Sync: " + self.error, 6000)
        elif isinstance(err, Later):
            self.soon(5000)
        else:
            self.error = str(err)
            self.tries += 1
        self.save()
        self.changed.emit()
        front = QApplication.applicationState() == Qt.ApplicationState.ApplicationActive
        if self.s.up and err is None:
            self.soon(WORDS)
        else:
            self.soon(min(600000, 15000 * 2 ** min(self.tries, 6)) if err is not None else EVERY if front else QUIET)
        self.offer()

    def _drive(self, gen, end):
        """Hands the requests of a generator to Google, one after the other, without ever stopping the window."""
        self.gen = gen

        def step(r=None):
            if self.gen is not gen:
                return
            self.rep = None
            try:
                while True:
                    q = gen.send(r)
                    r = None
                    if q.get("take"):
                        if self.editing():
                            raise Later()
                        self.note()
                        self.s.take()
                        self.show_all()
                        self.save()
                    elif "wait" in q:
                        return QTimer.singleShot(q["wait"] * 1000, step)
                    elif "code" in q:
                        self.code.emit(q["code"], q["url"])
                    else:
                        self.rep = self.ask(self, q, step)
                        return
            except StopIteration:
                self.gen = None
                end(None)
            except (sync.SignIn, sync.Trouble, Later) as ex:
                self.gen = None
                end(ex)
            except Exception as ex:                              # never stops PaperGlide itself
                import traceback
                traceback.print_exc()
                self.gen = None
                end(sync.Trouble("Something went wrong: %s" % ex))
        step()

    # ---- words and choices
    def note(self, sure=False):
        w = self.win
        c = {"voice": self.set["voice"], "voice_speed": self.set["voice_speed"]}
        c.update({"read." + k: self.set["read"].get(k) for k in sync.READ})
        r = self.s.note(self.set["say"], [lib for _, _, lib in w.shelf().all()], c, self.built(), sure, self.trust)
        self.trust = True
        return r

    def words_changed(self):
        """Called after the user changed words or libraries."""
        if self.on and self.note(sure=True):
            self.save()
            self.soon(WORDS)

    def removed(self, name):
        self.s.gone.add(name.lower())

    def show_all(self):
        """Puts what all devices agree on into the settings and the library files."""
        st, w = self.set, self.win
        words = False
        if self.s.want["words"]:
            say = self.s.say()
            if say != st["say"]:
                st["say"].clear()
                st["say"].update(say)
                words = True
            sh = w.shelf()
            have = {lib.name.lower(): (n, lib) for n, _, lib in sh.all()}
            e = lambda lib: {q["term"]: (q["like"], q["sounds"], q["kind"], bool(q["checked"])) for q in lib.terms}
            for low, lib in self.s.libraries(self.built()).items():
                n, old = have.get(low, (None, None))
                if old is not None and e(old) == e(lib):
                    continue
                lib.version = (old.version if old else 0) + 1
                if old is None:
                    sh.add(lib)
                else:                                          # its place in the list and whether it is used stay
                    os.makedirs(sh.folder, exist_ok=True)
                    lib.save(os.path.join(sh.folder, n))
                words = True
            built = {b.name.lower() for b in self.built()}
            for low in self.s.removed() - built:
                if low in have and sh.mine(have[low][0]):
                    sh.remove(have[low][0])
                    words = True
        if self.s.want["choices"]:
            for k, v in self.s.choices().items():
                d, q = (st["read"], k[5:]) if k.startswith("read.") else (st, k)
                if d.get(q) != v:
                    d[q] = v
                    words = True
        if words:
            w.words_from_sync()

    # ---- reading places
    def know(self, d):
        """How this paper is recognized on every device; asked for once, in the background."""
        if not self.on or d is None or not d.ready or d.id in self.papers:
            return
        self.papers[d.id] = None

        def done(j):
            if j.error is None and j.result:
                self.papers[d.id] = j.result
                self.first(d)
            else:
                self.papers.pop(d.id, None)
        n = d.n
        d.eng.submit(lambda e, j: sync.sketch([e.plain_text(d.id, i) for i in range(min(3, n))], n, e.ident(d.id)), E.P_INDEX, done)

    def _where(self, d):
        """(page, part of its height) of a paper that is on the screen"""
        w = self.win
        for q in (w.pane[w.active], w.pane[1 - w.active]):
            v = q.view
            if v.doc is d and d.ready:
                p, y = v.position()
                return p, min(1.0, max(0.0, y / max(1.0, float(d.sizes[p, 1]))))
        return None

    def first(self, d):
        a = self._where(d)
        if a is None:
            return
        self.base.setdefault(d.id, a)
        self.s.set_place(self.papers[d.id], a[0], a[1], weak=True)
        self.offer()

    def moved(self):
        if self.on:
            self.move.start()

    def note_place(self):
        """The place of the paper on the screen, when the user went there himself."""
        d = self.win.doc
        if not self.on or d is None or not d.ready:
            return
        sk = self.papers.get(d.id)
        if sk is None:
            return self.know(d)
        a = self._where(d)
        b = self.base.get(d.id)
        if a is None:
            return
        if b is None:
            self.base[d.id] = a
        elif (a[0] != b[0] or abs(a[1] - b[1]) > .03) and self.s.set_place(sk, *a):
            self.base[d.id] = a
            self.save()
            self.soon(PLACES)

    def offer(self):
        """Another device was further on: ask, never jump."""
        w, d = self.win, self.win.doc
        if not self.on or d is None or not d.ready:
            return
        sk = self.papers.get(d.id)
        if sk is None:
            return self.know(d)
        r, a = self.s.place(sk), self._where(d)
        if not r or r["mine"] or a is None or self.shown.get(d.id) == r["time"]:
            return
        k = self.s._paper(sk)
        if self.s.told.get(k) == r["time"]:
            return
        if a[0] == r["page"] and abs(a[1] - r["y"]) < .2:        # it is there already
            self.s.told[k] = r["time"]
            return
        if w.banner.isVisible() and getattr(w, "_sync_banner", None) is None:
            return                                             # another question is open
        self.shown[d.id] = r["time"]

        def told(go):
            w._sync_banner = None
            self.s.told[k] = r["time"]
            while len(self.s.told) > 300:
                self.s.told.pop(next(iter(self.s.told)))
            if go and w.doc is d:
                w.view.jump(r["page"], r["y"] * float(d.sizes[r["page"], 1]))        # the Back button leads to where you were
                self.base[d.id] = self._where(d)
            self.save()
        w.show_banner("You read this paper up to page %d on \u201c%s\u201d%s." % (r["page"] + 1, r["name"], _ago(self.s.now() - r["time"])), ("Continue there", lambda: told(True)), ("Stay here", lambda: told(False)))
        w._sync_banner = d

    def shown_doc(self, d):
        """Another paper came to the front."""
        w = self.win
        if getattr(w, "_sync_banner", None) not in (None, d):
            w._sync_banner = None
            w.banner.hide()
            self.shown.clear()
        if self.on and d is not None and d.ready:
            self.know(d) if self.papers.get(d.id) is None else self.offer()

    # ---- listening
    def heard(self, d=None, ended=False):
        d = d or self.win.doc
        sk = self.papers.get(d.id) if d is not None else None
        if not self.on or not sk:
            return
        at = [0, 0] if ended else self.set["listened"].get(d.path)
        if at and self.s.set_place(sk, at[0], at[1], listening=True):
            self.save()
            self.soon(PLACES)

    def listened(self, d):
        """None: nothing newer elsewhere. Else (page, character, device), or () when the paper was heard to the end there."""
        sk = self.papers.get(d.id) if d is not None else None
        r = self.s.place(sk, True) if self.on and sk else None
        if not r or r["mine"]:
            return None
        return (r["page"], int(r["y"]), r["name"]) if r["page"] or r["y"] else ()

    # ---- connecting
    def sign_in(self, setup=None):
        """setup: Google's file or a setup code; None: the ones that are known already."""
        s = self.s.secret
        self.stop()
        self.error, self.signing = "", True
        self.changed.emit()
        self._drive(self.s.sign_in(setup or (s["id"], s["key"])), self._signed)

    def _signed(self, err):
        self.signing = False
        self.error = str(err) if err is not None else ""
        if err is None:
            self.need = False
            save_key(self.s.secret)
            self.save()
            self.t.stop()
            self.soon(50)
        self.changed.emit()

    def keep_setup(self, t):
        cid, key = sync.read_setup(t)
        self.s.secret = dict(id=cid, key=key)
        save_key(self.s.secret)
        self.error, self.need = "", False
        self.changed.emit()

    def stop(self):
        """Ends what is going on; nothing is lost, it is done again later."""
        self.gen, self.busy, self.signing = None, False, False
        self.t.stop()
        if self.rep is not None and hasattr(self.rep, "abort"):
            try:
                self.rep.abort()
            except RuntimeError:
                pass
        self.rep = None

    def cancel(self):
        self.stop()
        self.changed.emit()

    def leave(self):
        self.stop()
        self.s.forget()
        self.error, self.need = "", False
        save_key(self.s.secret)
        self.save()
        self.changed.emit()

    def erase(self, done):
        self.stop()
        self.busy = True
        self.changed.emit()

        def end(err):
            self.busy = False
            self.error = str(err) if err is not None else ""
            save_key(self.s.secret)
            self.save()
            self.changed.emit()
            done(err)
        self._drive(self.s.erase(), end)

    def close(self, ms=4000):
        """The last changes go up while the window closes, for a few seconds at most."""
        if not self.on or getattr(self, "closed", False):
            return
        self.closed = True
        self.heard()
        self.move.stop()
        self.note_place()
        self.note()
        self.save()
        if not self.s.up or self.need or self.tries:
            return self.stop()
        if not self.busy:
            self.round()
        if self.busy:
            loop = QEventLoop()
            self.changed.connect(lambda: None if self.busy else loop.quit())
            QTimer.singleShot(ms, loop.quit)
            loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        self.stop()
        self.save()

    def status(self):
        if self.signing:
            return "Waiting for Google\u2026"
        if not self.on:
            return self.error or "Not connected"
        if self.error:
            return self.error
        if self.busy and not self.s.last:
            return "Bringing everything together\u2026"
        if self.busy:
            return "Syncing\u2026"
        return "Up to date" + (_ago(self.s.now() - self.s.last) if self.s.last else "")


class Later(Exception):
    """The user is changing words at this moment."""


def _ago(ms):
    m = ms / 60000
    if m < 1.5:
        return ", just now"
    if m < 90:
        return ", %d minutes ago" % round(m)
    if m < 36 * 60:
        return ", %d hours ago" % round(m / 60) if m >= 90 else ""
    return ", %d days ago" % round(m / 1440)
