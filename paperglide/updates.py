"""Check for Updates: looks at the releases of the GitHub repository and installs a newer one after you agree."""
from __future__ import annotations

import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

from . import __version__
from .settings import folder

REPO = "moinulshdu/PaperGlide"
API = "https://api.github.com/repos/%s/releases/latest" % REPO
PAGE = "https://github.com/%s/releases/latest" % REPO
FROM = "https://github.com/%s/releases/download/" % REPO


def number(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4])


def kind():
    """How this copy was installed: windows, mac, appimage, deb or source."""
    if not getattr(sys, "frozen", False):
        return "source"
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "mac"
    if os.environ.get("APPIMAGE"):
        return "appimage"
    return "deb" if os.path.abspath(sys.executable).startswith("/opt/paperglide/") else "source"


def _apple_chip():
    if platform.machine() == "arm64":
        return True
    try:
        return subprocess.run(["sysctl", "-n", "hw.optional.arm64"], capture_output=True, text=True, timeout=5).stdout.strip() == "1"
    except (OSError, subprocess.SubprocessError):
        return False


def read(body, how=None):
    """The newest release from GitHub's answer: dict(version, notes, page, file, size, sha256), or None when it is not newer."""
    d = json.loads(body)
    v = str(d.get("tag_name", "")).lstrip("vV")
    if not number(v) or number(v) <= number(__version__) or d.get("draft") or d.get("prerelease"):
        return None
    return _release(d, v, how)


ALL = "https://api.github.com/repos/%s/releases?per_page=40" % REPO


def versions(body, how=None):
    """Every published version, the newest first; the ones without a file for this computer are left out when it was installed."""
    out = []
    for d in json.loads(body):
        v = str(d.get("tag_name", "")).lstrip("vV")
        if number(v) and not d.get("draft") and not d.get("prerelease"):
            r = _release(d, v, how)
            r["date"] = str(d.get("published_at") or "")[:10]
            if r["url"] or r["how"] == "source":
                out.append(r)
    return sorted(out, key=lambda r: number(r["version"]), reverse=True)


def for_older(path):
    """Settings that an earlier version understands. What it does not know was copied before, and comes back with the next update."""
    try:
        with open(path, encoding="utf-8") as fh:
            s = json.load(fh)
        r = s.get("read", {})
        r["equations"] = "skip" if r.get("equations") == "announce" else "words"
        r["captions"] = r.get("captions") not in (False, "none")
        s.pop("version", None)
        s["skip_version"] = __version__                # it does not offer this version again by itself
        from .settings import write_atomic
        write_atomic(path, json.dumps(s, indent=1))
    except (OSError, ValueError, AttributeError):
        pass


def _release(d, v, how=None):
    how = how or kind()
    end = {"windows": "-Windows-Setup.exe", "mac": "-macOS-%s.dmg" % ("AppleSilicon" if how == "mac" and _apple_chip() else "Intel"), "appimage": "-Linux-x86_64.AppImage", "deb": "-Linux-amd64.deb"}.get(how)
    a = next((q for q in d.get("assets", []) if end and q.get("name", "").endswith(end) and q.get("browser_download_url", "").startswith(FROM)), None)
    sha = str((a or {}).get("digest") or "")
    return dict(version=v, notes=plain_notes(d.get("body") or ""), page=d.get("html_url") if str(d.get("html_url", "")).startswith("https://github.com/" + REPO) else PAGE, how=how,
                url=a["browser_download_url"] if a else "", file=re.sub(r"[^\w.-]", "_", a["name"]) if a else "", size=int(a["size"]) if a else 0, sha256=sha[7:] if sha.startswith("sha256:") else "")


def plain_notes(t):
    """The part of the release text that says what is new."""
    t = t.replace("\r", "")
    m = re.search(r"^#+\s*What.?s new.*?$(.*?)(?=^#+\s|\Z)", t, re.S | re.M | re.I)
    t = (m.group(1) if m else t).strip()
    t = re.sub(r"^\|.*\|\s*$", "", t, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", t)[:4000]


def target(rel):
    d = os.path.join(folder(), "updates")
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        if f != rel["file"]:
            try:
                os.unlink(os.path.join(d, f))
            except OSError:
                pass
    return os.path.join(d, rel["file"])


def _script(text):
    fd, p = tempfile.mkstemp(suffix=".sh", prefix="paperglide-update-")
    with os.fdopen(fd, "w") as fh:
        fh.write("#!/bin/sh\n" + text)
    os.chmod(p, 0o700)
    return p


def _spawn(cmd):
    kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    env = dict(os.environ)
    for k in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH"):       # these belong to the packed app
        o = env.pop(k + "_ORIG", None)
        env.pop(k, None)
        if o:
            env[k] = o
    if sys.platform.startswith("win"):
        subprocess.Popen(cmd, creationflags=0x00000008 | 0x00000200, env=env, **kw)
    else:
        subprocess.Popen(cmd, start_new_session=True, env=env, **kw)


WAIT = "n=0; while kill -0 %d 2>/dev/null && [ $n -lt 150 ]; do sleep 0.2; n=$((n+1)); done\n"


def prepare(rel, path):
    """Everything that can fail is done before the app closes. Returns the last step, to be run after closing."""
    how = rel["how"]
    if how == "windows":
        return lambda: _spawn([path, "/SILENT", "/NORESTART", "/CLOSEAPPLICATIONS", "/RELAUNCH=1"])
    if how == "appimage":
        app = os.environ["APPIMAGE"]
        new = app + ".new"
        shutil.copyfile(path, new)
        os.chmod(new, 0o755)
        s = _script(WAIT % os.getpid() + "mv -f %s %s && rm -f %s\nrm -f \"$0\"\nexec %s\n" % (shlex.quote(new), shlex.quote(app), shlex.quote(path), shlex.quote(app)))
        return lambda: _spawn(["/bin/sh", s])
    if how == "deb":
        ask = shutil.which("pkexec")
        if not ask:
            raise OSError("open the file %s to install it" % path)
        s = _script(WAIT % os.getpid() + "%s dpkg -i %s\nrm -f \"$0\"\nexec /opt/paperglide/PaperGlide\n" % (ask, shlex.quote(path)))
        return lambda: _spawn(["/bin/sh", s])
    if how == "mac":
        return _prepare_mac(path)
    raise OSError("this copy is updated by hand")


def bundle():
    p = os.path.abspath(sys.executable)
    k = p.find(".app/Contents/")
    return p[:k + 4] if k > 0 else None


def _prepare_mac(path):
    app = bundle()
    if not app or "/AppTranslocation/" in app or not os.access(os.path.dirname(app), os.W_OK) or not os.access(app, os.W_OK):
        raise OSError("not movable")
    mnt = tempfile.mkdtemp(prefix="paperglide-dmg-")
    run = lambda *c: subprocess.run(c, check=True, capture_output=True, timeout=300)
    new = app[:-4] + ".update.app"
    try:
        run("hdiutil", "attach", path, "-nobrowse", "-readonly", "-mountpoint", mnt)
        try:
            shutil.rmtree(new, ignore_errors=True)
            run("ditto", os.path.join(mnt, "PaperGlide.app"), new)
        finally:
            subprocess.run(["hdiutil", "detach", mnt, "-force"], capture_output=True, timeout=60)
        run("codesign", "--verify", "--deep", "--strict", new)
    except (OSError, subprocess.SubprocessError) as ex:
        shutil.rmtree(new, ignore_errors=True)
        raise OSError("not movable") from ex
    old = app[:-4] + ".old.app"
    q = shlex.quote
    s = _script(WAIT % os.getpid() + "rm -rf %s\nif mv %s %s && mv %s %s; then rm -rf %s; rm -f %s; else [ -d %s ] || mv %s %s; fi\nrm -f \"$0\"\nopen %s\n"
                % (q(old), q(app), q(old), q(new), q(app), q(old), q(path), q(app), q(old), q(app), q(app)))
    return lambda: _spawn(["/bin/sh", s])


# ------------------------------------------------------------------ word libraries: files in the folder "libraries" of the repository
LIBRARIES = "https://api.github.com/repos/%s/contents/libraries" % REPO
_RAW = "https://raw.githubusercontent.com/%s/" % REPO


def libraries(body):
    """[(address, name)] of the .pgwords files; only files of our own repository."""
    out = []
    for q in json.loads(body):
        u, n = q.get("download_url") or "", q.get("name") or ""
        if n.lower().endswith(".pgwords") and u.startswith(_RAW) and 0 < int(q.get("size") or 0) < 8 << 20:
            out.append((u, n[:-8]))
    return out[:60]
