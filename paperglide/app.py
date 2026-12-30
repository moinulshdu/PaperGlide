"""Starts PaperGlide: fonts, icon, one window for all files, last session."""
from __future__ import annotations

import os
import sys
import traceback

from . import APP_ID, APP_NAME, __version__


def _name_process():
    """The app's own name and icon in the taskbar and the macOS menu bar, not Python's."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass
    elif sys.platform == "darwin" and not getattr(sys, "frozen", False):
        try:
            from Foundation import NSBundle
            info = NSBundle.mainBundle().localizedInfoDictionary() or NSBundle.mainBundle().infoDictionary()
            info["CFBundleName"] = APP_NAME
        except Exception:
            pass


def _log_errors():
    """Unexpected errors go to a small file in the settings folder, never to the internet."""
    from .settings import folder
    path = os.path.join(folder(), "errors.log")

    def hook(t, v, tb):
        text = "".join(traceback.format_exception(t, v, tb))
        try:
            if os.path.exists(path) and os.path.getsize(path) > 300000:
                os.unlink(path)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write("PaperGlide %s\n%s\n" % (__version__, text))
        except OSError:
            pass
        if sys.stderr:
            sys.stderr.write(text)
    sys.excepthook = hook
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")


def make_app(argv):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QFont, QFontDatabase, QIcon
    from PySide6.QtWidgets import QApplication

    class App(QApplication):
        """Receives files that Finder sends to the running app."""
        window = None
        waiting = []

        def event(self, e):
            if e.type() == QEvent.Type.FileOpen and e.file():
                if self.window:
                    self.window.open_files([e.file()])
                else:
                    self.waiting.append(e.file())
                return True
            return super().event(e)

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = App(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("paperglide")
    app.setStyle("Fusion")
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
    fonts = os.path.join(here, "fonts")
    for f in sorted(os.listdir(fonts)):
        if f.endswith((".otf", ".ttf")):
            QFontDatabase.addApplicationFont(os.path.join(fonts, f))
    f = QFont("Inter")
    f.setPixelSize(13)
    app.setFont(f)
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        app.setWindowIcon(QIcon(os.path.join(here, "icon.ico" if sys.platform.startswith("win") else "icon.png")))
    return app


def _socket_name():
    import getpass
    import hashlib
    from .settings import folder
    try:
        u = getpass.getuser()
    except Exception:
        u = "user"
    return "paperglide-" + hashlib.sha1((u + folder()).encode()).hexdigest()[:12]


def _hand_over(files):
    """If PaperGlide is already running, give it the files. True when it took them."""
    from PySide6.QtNetwork import QLocalSocket
    s = QLocalSocket()
    s.connectToServer(_socket_name())
    if not s.waitForConnected(300):
        return False
    s.write(("\n".join(files) + "\n\0").encode("utf-8"))
    s.waitForBytesWritten(1000)
    ok = s.waitForReadyRead(1500)
    s.disconnectFromServer()
    return ok


def _listen(app, win):
    from PySide6.QtCore import Qt
    from PySide6.QtNetwork import QLocalServer
    srv = QLocalServer(app)
    srv.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not srv.listen(_socket_name()):
        QLocalServer.removeServer(_socket_name())
        srv.listen(_socket_name())

    def new():
        c = srv.nextPendingConnection()
        buf = bytearray()

        def read():
            buf.extend(bytes(c.readAll()))
            if buf.endswith(b"\0"):
                c.write(b"ok")
                c.flush()
                files = [x for x in buf[:-1].decode("utf-8", "replace").split("\n") if x]
                win.open_files(files)
                win.setWindowState(win.windowState() & ~Qt.WindowState.WindowMinimized)
                win.show()
                win.raise_()
                win.activateWindow()
        c.readyRead.connect(read)
        c.disconnected.connect(c.deleteLater)
    srv.newConnection.connect(new)
    return srv


def selftest(out=None):
    """Used by the installer builds: opens, marks up, saves and reads a PDF, then reports."""
    import tempfile
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    lines, bad = [], 0

    def step(name, fn):
        nonlocal bad
        try:
            r = fn()
            lines.append("ok    %s%s" % (name, " (%s)" % r if r else ""))
        except Exception as ex:
            bad += 1
            lines.append("FAIL  %s: %r" % (name, ex))
            lines.append(traceback.format_exc())
    d = tempfile.mkdtemp(prefix="paperglide-test-")
    os.environ["PAPERGLIDE_HOME"] = os.path.join(d, "home")
    app = make_app(["paperglide"])
    from PySide6.QtCore import QMarginsF
    from PySide6.QtGui import QPageSize, QPainter, QPdfWriter
    pdf = os.path.join(d, "sample.pdf")

    def make():
        w = QPdfWriter(pdf)
        w.setPageSize(QPageSize(QPageSize.PageSizeId.Letter))
        w.setPageMargins(QMarginsF(0, 0, 0, 0))
        p = QPainter(w)
        k = w.resolution() / 72
        p.scale(k, k)
        f = p.font()
        f.setPixelSize(20)
        p.setFont(f)
        p.drawText(72, 100, "The quick brown fox jumps over the lazy dog")
        w.newPage()
        p.drawText(72, 100, "Second page")
        p.end()
    step("make a PDF", make)
    from . import saver
    from .engine import Engine
    from .textlayout import clean_text, sel_rects
    e = Engine()
    e.register(1, pdf)
    step("open", lambda: "%d pages" % e.call(lambda e, j: e.info(1))["pages"])

    def text():
        pt = e.call(lambda e, j: e.text(1, 0))
        t = clean_text(pt, 0, len(pt.chars))
        assert "quick brown fox" in t, t
        return t
    step("read text", text)

    def draw():
        im = e.call(lambda e, j: e.render(1, 0, 2))
        assert im.width() == 1224 and any(im.pixelColor(x, 190).lightness() < 120 for x in range(140, 900))
    step("draw", draw)

    def mark():
        pt = e.call(lambda e, j: e.text(1, 0))
        dst = os.path.join(d, "marked.pdf")
        saver.write(pdf, dst, [dict(id="a", page=0, kind="highlight", color="#ffd23f", quads=sel_rects(pt, 4, 15)),
                               dict(id="b", page=0, kind="text", color="#0b5f66", size=12, rect=(72, 200, 260, 220), text="Typed \u0127\u03c9")], set())
        items, _ = saver.read_annotations(dst)
        assert [a["kind"] for a in items] == ["highlight", "text"], items
    step("mark up and save", mark)
    step("fonts and icon", lambda: _check_assets())

    def equations():
        from . import equation
        t = r"E = \frac{hc}{\lambda} \quad \ce{Cd^2+ + S^2- -> CdS}"
        w, h = equation.size_of(t, 12)
        dst = os.path.join(d, "equation.pdf")
        saver.write(pdf, dst, [dict(id="q", page=0, kind="eq", color="#1b2430", tex=t, size=12, rect=(72, 300, 72 + w, 300 + h))], set())
        items, _ = saver.read_annotations(dst)
        assert [(a["kind"], a["tex"]) for a in items] == [("eq", t)], items
        return "%.0f x %.0f points" % (w, h)
    step("equations", equations)

    def window():
        from .window import Window
        win = Window()
        win.show()
        win.open_files([pdf])
        import time
        t = time.time()
        while time.time() - t < 15 and not (win.doc and win.doc.ready and win.cache.d):
            app.processEvents()
        assert win.doc.ready and win.cache.d
        win._force = True
        win.close()
    step("window", window)

    def tts():
        from PySide6.QtTextToSpeech import QTextToSpeech
        return ", ".join(QTextToSpeech.availableEngines()) or "no engine on this machine"
    step("read-aloud module", tts)

    def ocr_():
        from . import ocr
        from PySide6.QtGui import QImage
        assert ocr.available(), "rapidocr is missing"
        f = os.path.join(d, "ocr")
        os.makedirs(f)
        im = e.call(lambda e, j: e.render(1, 0, 200 / 72))
        im.save(os.path.join(f, "0.png"))
        open(os.path.join(f, "end"), "w").close()
        ocr.worker(f)
        import json
        r = json.load(open(os.path.join(f, "0.json"), encoding="utf-8"))
        t = " ".join(x[0] for x in r)
        assert "quick" in t.lower(), r
        return t
    step("text recognition", ocr_)

    def natural():
        from . import science, voice
        if not voice.available():
            assert not getattr(sys, "frozen", False), "the natural voice is missing"
            return "not installed"
        r = science.Reader({"NC": "nanocrystal"})
        from . import collect, library, wordwindows  # noqa: F401
        assert len(library.Shelf("", []).words({}).sounds) > 200, "the Chemistry library is missing"
        t = science.polish("".join(q[0] for q in r.say("NCs are stable;\ue00014,243\ue001 they are 3 nm wide.")))
        assert t == "nanocrystals are stable; they are three nanometers wide.", t
        a = voice.Voice().make(t)
        assert len(a) > 2 * voice.RATE and abs(a).max() > .05
        import soundfile
        f = os.path.join(d, "a.mp3")
        soundfile.write(f, a, voice.RATE)
        return "%.1f s of speech, MP3 %d bytes" % (len(a) / voice.RATE, os.path.getsize(f))
    step("natural voice", natural)

    def loud():
        from PySide6.QtMultimedia import QMediaDevices
        return "%d loudspeaker(s)" % len(QMediaDevices.audioOutputs())
    step("sound module", loud)
    e.shutdown()
    lines.append("%d problem(s)" % bad)
    text_ = "\n".join(lines)
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text_ + "\n")
    print(text_)
    return bad


def _check_assets():
    from PySide6.QtGui import QFontDatabase
    fam = QFontDatabase.families()
    for f in ("Inter", *("PaperGlide Sign %d" % k for k in (1, 2, 3, 4))):
        assert f in fam, f + " is missing"
    from .window import asset
    assert os.path.exists(asset("icon.png"))


def main(argv=None):
    argv = list(sys.argv if argv is None else argv)
    if "--ocr-worker" in argv:
        from .ocr import worker
        return worker(argv[argv.index("--ocr-worker") + 1])
    _log_errors()
    if "--selftest" in argv:
        i = argv.index("--selftest")
        return 1 if selftest(argv[i + 1] if len(argv) > i + 1 else None) else 0
    sys.setswitchinterval(.002)
    _name_process()
    app = make_app(argv[:1])
    files = [os.path.abspath(a) for a in argv[1:] if not a.startswith("-") and os.path.isfile(a)]
    if _hand_over(files):
        return 0
    from .window import Window
    win = Window()
    app.window = win
    app._server = _listen(app, win)
    win.show()
    from PySide6.QtCore import QTimer
    QTimer.singleShot(8000, win._weekly)
    if win.set["restore"]:
        win.restore_session()
    win.open_files(files + app.waiting)
    return app.exec()
