"""Everything the app remembers, in one small JSON file."""
import json
import os
import sys
import tempfile

DEFAULTS = {
    "tabs": "top", "split": "none", "split_default": "v", "theme": "light", "left": "", "right": "",
    "dpi": 600, "bg": "white", "fmt": "png", "zoom": "auto", "geometry": "", "recent": [], "open": [],
    "active": 0, "groups": {}, "group_order": [], "collapsed": [], "positions": {}, "signatures": [],
    "colors": {"highlight": "#ffd23f", "line": "#c2410c", "text": "#1b2430", "pen": "#1d5fb4", "note": "#ffd23f"},
    "pen_width": 2.0, "text_size": 12.0, "author": "", "restore": True, "linked": False, "side_width": 300,
    "panel_width": 280, "right_width": 330, "last_dir": "", "voice": "af_heart", "voice_speed": 1.0, "say": {},
    "read": {"citations": True, "abbreviations": True, "equations": "smart", "captions": "full", "references": False, "formulas": True},
    "check_updates": False, "last_check": 0, "skip_version": "", "markup": "underline", "shape": "rect",
    "snap": "text", "sash": 0.5, "figdpi": 600, "libraries": [], "listened": {}, "queue": [], "queue_quick": False, "version": "",
    "auto_prepare": False, "auto_battery": False, "auto_limit": 50, "keep_sound": 1000, "prepare_first": [], "prepare_order": [], "prepare_now": "", "show_heard": True,
    "audio_sync": "off", "audio_drive": 1000, "print": {}, "curves": [],
}


def folder():
    if os.environ.get("PAPERGLIDE_HOME"):
        d = os.environ["PAPERGLIDE_HOME"]
    elif sys.platform.startswith("win"):
        d = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "PaperGlide")
    elif sys.platform == "darwin":
        d = os.path.expanduser("~/Library/Application Support/PaperGlide")
    else:
        d = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "paperglide")
    os.makedirs(d, exist_ok=True)
    return d


def kept_copy():
    return os.path.join(folder(), "settings before going back.json")


def write_atomic(path, text):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


class Settings(dict):
    def __init__(self):
        super().__init__(json.loads(json.dumps(DEFAULTS)))
        self.path = os.path.join(folder(), "settings.json")
        self.fresh = True                                      # nothing could be read: a first start, or a damaged file
        try:
            with open(self.path, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.fresh = not saved
            for k, v in saved.items():
                if k in DEFAULTS and (isinstance(v, type(DEFAULTS[k])) or isinstance(DEFAULTS[k], (int, float)) and isinstance(v, (int, float))
                                      or k == "zoom"):
                    if isinstance(v, dict) and k in ("colors", "read"):
                        self[k].update(v)
                    else:
                        self[k] = v
        except (OSError, ValueError):
            pass
        self._migrate()

    def _migrate(self):
        """Brings the settings of an earlier version up to date, and what it did not know back from the copy made before going back."""
        r = self["read"]
        if isinstance(r.get("captions"), bool):
            r["captions"] = "full" if r["captions"] else "none"
        if not self["version"]:                                # written by 1.2 or earlier
            r["equations"] = {"words": "smart", "skip": "announce"}.get(r["equations"], r["equations"])
            try:
                with open(kept_copy(), encoding="utf-8") as fh:
                    old = json.load(fh)
                for k in ("libraries", "listened", "queue", "queue_quick"):
                    if type(old.get(k)) is type(DEFAULTS[k]) and not self[k]:
                        self[k] = old[k]
            except (OSError, ValueError, AttributeError):
                pass
        from . import __version__
        self["version"] = __version__

    def save(self):
        try:
            write_atomic(self.path, json.dumps(self, indent=1))
        except OSError:
            pass
