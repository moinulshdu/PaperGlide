"""Everything the app remembers, in one small JSON file."""
import json
import os
import sys
import tempfile

DEFAULTS = {
    "tabs": "top", "split": "none", "split_default": "v", "theme": "light", "left": "", "right": "",
    "dpi": 600, "bg": "white", "fmt": "png", "zoom": "auto", "geometry": "", "recent": [], "open": [],
    "active": 0, "groups": {}, "group_order": [], "collapsed": [], "positions": {}, "signatures": [],
    "colors": {"highlight": "#ffd23f", "line": "#c2410c", "note": "#ffd23f"},
    "styles": {"text": {"font": "Helvetica", "size": 8.0, "bold": False, "italic": False, "align": "left", "color": "#1b2430", "fill": ""},
               "pen": {"color": "#1d5fb4", "width": 2.0, "dash": "solid", "opacity": 1.0},
               "shape": {"color": "#c2410c", "width": 2.0, "dash": "solid", "fill": "", "opacity": 1.0}, "mark": {"opacity": 1.0}, "image": {"opacity": 1.0}, "eq": {"size": 10.0, "color": "#1b2430", "fill": ""}},
    "author": "", "restore": True, "linked": False, "side_width": 300,
    "panel_width": 280, "right_width": 330, "last_dir": "", "voice": "af_heart", "voice_speed": 1.0, "say": {},
    "read": {"citations": True, "abbreviations": True, "equations": "smart", "captions": "full", "references": False, "formulas": True},
    "check_updates": False, "last_check": 0, "skip_version": "", "markup": "underline", "shape": "rect",
    "snap": "text", "sash": 0.5, "figdpi": 600, "libraries": [], "listened": {}, "queue": [], "queue_quick": False, "version": "",
    "auto_prepare": False, "auto_battery": False, "auto_limit": 50, "keep_sound": 1000, "prepare_first": [], "prepare_order": [], "prepare_now": "", "show_heard": False, "show_read": False, "side_hidden": False,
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
            self._before_161(saved)
            for k, v in saved.items():
                if k in DEFAULTS and (isinstance(v, type(DEFAULTS[k])) or isinstance(DEFAULTS[k], (int, float)) and isinstance(v, (int, float))
                                      or k == "zoom"):
                    if k == "styles":
                        for g, d in v.items():
                            if g in self[k] and isinstance(d, dict):
                                self[k][g].update({n: x for n, x in d.items() if n in self[k][g] and isinstance(x, (int, float) if isinstance(self[k][g][n], float) else type(self[k][g][n]))})
                    elif isinstance(v, dict) and k in ("colors", "read"):
                        self[k].update(v)
                    else:
                        self[k] = v
        except (OSError, ValueError):
            pass
        self._migrate()

    @staticmethod
    def _before_161(saved):
        """Text, pen and shapes had one color and one size each. The lines for what was heard are off at first now."""
        if "styles" in saved or not saved:
            return
        c = saved.get("colors") if isinstance(saved.get("colors"), dict) else {}
        w = saved.get("pen_width") if isinstance(saved.get("pen_width"), (int, float)) else 2.0
        text = lambda k, d: c[k] if isinstance(c.get(k), str) else d
        saved["styles"] = {"text": {"color": text("text", "#1b2430")}, "pen": {"color": text("pen", "#1d5fb4"), "width": w}, "shape": {"color": text("line", "#c2410c"), "width": w}}
        saved["show_heard"] = False

    KEEP = ("recent", "open", "active", "groups", "group_order", "collapsed", "positions", "signatures", "author", "last_dir", "say", "libraries", "listened", "queue", "version", "curves",
            "prepare_first", "prepare_order", "geometry", "audio_sync", "audio_drive", "keep_sound", "last_check", "skip_version")

    def reset(self):
        """Every choice is as on the first day. What belongs to the person or to the papers stays (KEEP), and so do sync and saved audio, which have files of their own."""
        for k, v in json.loads(json.dumps(DEFAULTS)).items():
            if k not in self.KEEP:
                self[k] = v
        self.save()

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
