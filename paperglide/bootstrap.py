"""Finds missing Python packages and installs them, only with the user's permission.

Must not import third-party packages at the top: it runs before they are installed.
"""
from __future__ import annotations

import importlib
import importlib.util
import subprocess
import sys
import threading

APP = "PaperGlide"


class Package:
    def __init__(self, pip_name, import_name, required, purpose, marker=True):
        self.pip_name, self.import_name, self.required, self.purpose = pip_name, import_name, required, purpose
        self.wanted = marker


PACKAGES = [
    Package("PySide6", "PySide6", True, "the window and menus"),
    Package("pypdfium2", "pypdfium2", True, "drawing pages and reading their text"),
    Package("pikepdf", "pikepdf", True, "saving markup, forms and page changes"),
    Package("numpy", "numpy", True, "fast calculations with positions and pictures"),
    Package("Pillow", "PIL", True, "signatures and icons"),
    Package("ziamath", "ziamath", False, "typing equations"),
    Package("onnxruntime", "onnxruntime", False, "the natural voice"),
    Package("soundfile", "soundfile", False, "saving a paper as an MP3 file"),
    Package("rapidocr-onnxruntime", "rapidocr_onnxruntime", False, "recognizing text in scanned pages",
            sys.version_info < (3, 13)),
]
if sys.platform == "darwin":
    PACKAGES.append(Package("pyobjc-framework-Cocoa", "Foundation", False, "showing the name PaperGlide in the macOS menu bar"))


def is_installed(p):
    try:
        return importlib.util.find_spec(p.import_name) is not None
    except (ImportError, ValueError):
        return False


def version_of(p):
    try:
        from importlib import metadata
        return metadata.version(p.pip_name)
    except Exception:
        return "built in" if getattr(sys, "frozen", False) else "-"


def status_report():
    out = []
    for p in PACKAGES:
        ok = is_installed(p)
        out.append((p, ok, version_of(p) if ok else "-"))
    return out


def missing(required=None):
    return [p for p in PACKAGES if (required is None or p.required == required) and not is_installed(p) and p.wanted]


def pip_install(names):
    """Install with pip; retries as a personal install when the normal one is not allowed."""
    base = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--only-binary", "pikepdf"]
    flags = 0x08000000 if sys.platform.startswith("win") else 0
    last = ""
    for extra in ([], ["--user"], ["--user", "--break-system-packages"]):
        try:
            r = subprocess.run(base + extra + list(names), capture_output=True, text=True, creationflags=flags)
        except Exception as ex:
            return False, str(ex)
        if r.returncode == 0:
            try:
                import site
                site.addsitedir(site.getusersitepackages())
            except Exception:
                pass
            importlib.invalidate_caches()
            return True, r.stdout[-1500:]
        last = (r.stderr or r.stdout)[-1500:]
    return False, last


def ensure_required():
    """Before the window opens: offers to install what is missing. False if the app cannot start."""
    if sys.version_info < (3, 10):
        _tell("PaperGlide needs Python 3.10 or newer. This is Python %s.\n\nInstall a newer one from python.org, or use the PaperGlide installer, "
              "which needs no Python." % sys.version.split()[0])
        return False
    req = missing(True)
    if not req:
        return True
    extra = missing(False)
    lines = "\n".join("  \u2022 %s \u2013 %s" % (p.pip_name, p.purpose) for p in req + extra)
    if not _ask("PaperGlide needs these Python packages:\n\n%s\n\nInstall them now? This downloads about 300 MB from the official Python Package Index "
                "and can take a few minutes." % lines):
        return False
    ok, log = _progress([p.pip_name for p in req])
    if ok and extra:
        pip_install([p.pip_name for p in extra])         # optional: the app also starts without it
    if not ok or missing(True):
        _tell("The installation did not succeed.\n\nYou can use the PaperGlide installer instead, which needs no Python.\n\n%s" % log[-600:])
        return False
    return True


def _tk():
    import tkinter as tk
    r = tk.Tk()
    r.withdraw()
    return r


def _ask(text):
    try:
        from tkinter import messagebox
        r = _tk()
        a = messagebox.askyesno(APP, text, parent=r)
        r.destroy()
        return a
    except Exception:
        try:
            return input(text + "\n\nType y and press Enter to install: ").strip().lower().startswith("y")
        except (EOFError, OSError):
            return False


def _tell(text):
    try:
        from tkinter import messagebox
        r = _tk()
        messagebox.showinfo(APP, text, parent=r)
        r.destroy()
    except Exception:
        print(text)


def _progress(names):
    res = {}
    th = threading.Thread(target=lambda: res.update(r=pip_install(names)), daemon=True)
    th.start()
    try:
        from tkinter import ttk
        import tkinter as tk
        w = tk.Tk()
        w.title(APP)
        w.resizable(False, False)
        f = ttk.Frame(w, padding=18)
        f.pack()
        ttk.Label(f, text="Installing the packages\u2026\nThis can take a few minutes. Please wait.").pack(anchor="w")
        b = ttk.Progressbar(f, mode="indeterminate", length=340)
        b.pack(pady=(12, 0))
        b.start(12)
        w.protocol("WM_DELETE_WINDOW", lambda: None)

        def poll():
            w.after(150, poll) if th.is_alive() else w.destroy()
        poll()
        w.mainloop()
    except Exception:
        print("Installing", ", ".join(names), "...")
    th.join()
    return res.get("r", (False, ""))
