"""One open PDF: its markup, undo history, saving, and what was found in it."""
from __future__ import annotations

import base64
import collections
import hashlib
import itertools
import json
import os
import shutil
import tempfile
import uuid

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal

from . import engine as E
from . import filebox, saver
from .analysis import DocIndex, index_page
from .settings import folder, write_atomic

_ids = itertools.count(1)


def plain(v):
    """Ordinary Python numbers only, so markup can always be written to a file."""
    if isinstance(v, np.generic):
        return v.item()
    if isinstance(v, float):
        return float(v)
    if isinstance(v, (list, tuple)):
        return type(v)(plain(x) for x in v)
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    return v


class ImageCache:
    """Drawn pages of all PDFs together, limited to a fixed amount of memory."""

    def __init__(self, limit=300 * 1024 * 1024):
        self.limit, self.used = limit, 0
        self.d = collections.OrderedDict()

    def get(self, key):
        im = self.d.get(key)
        if im is not None:
            self.d.move_to_end(key)
        return im

    def put(self, key, im):
        old = self.d.pop(key, None)
        if old is not None:
            self.used -= old.sizeInBytes()
        self.d[key] = im
        self.used += im.sizeInBytes()
        while self.used > self.limit and len(self.d) > 1:
            _, o = self.d.popitem(last=False)
            self.used -= o.sizeInBytes()

    def drop(self, pred):
        for k in [k for k in self.d if pred(k)]:
            self.used -= self.d.pop(k).sizeInBytes()

    def best(self, doc, page, night, scale):
        """Closest drawn version of a page, to show until the sharp one is ready."""
        hit = None
        for k in self.d:
            if k[0] == doc and k[1] == page and k[3] == night and k[4] is None:
                if hit is None or abs(k[2] - scale) < abs(hit[2] - scale):
                    hit = k
        return self.d[hit] if hit else None


class Document(QObject):
    loaded = Signal()
    failed = Signal(str)
    needPassword = Signal(bool)
    changed = Signal()              # markup changed
    dirtyChanged = Signal()
    textReady = Signal(int)
    indexed = Signal(int)           # pages done so far
    titled = Signal()
    pagesChanged = Signal()         # page order, count or file content changed

    TEXT_CACHE = 60

    def __init__(self, eng, cache, path, parent=None):
        super().__init__(parent)
        self.eng, self.cache = eng, cache
        self.id = next(_ids)
        self.path = os.path.abspath(path)
        self.work = self.path             # the file being shown; a copy after pages were reordered
        self.password = None
        self.version = 0                  # goes up when page pictures must be drawn again
        self.n = 0
        self.sizes = np.zeros((0, 2))
        self.meta, self.annots, self.touched = {}, [], set()
        self.outline, self.index = None, DocIndex()
        self.toc = None                   # contents changed by the reader: [(level, title, page, y)]
        self.fields, self.field_edits = {}, {}
        self.ocr = {}
        self.texts, self._text_jobs = collections.OrderedDict(), {}
        self.links, self._link_jobs = {}, set()
        self.has_forms = False
        self.ready = self.loading = False
        self.error = ""
        self.group = ""
        self._undo, self._redo = [], []
        self._clean = 0
        self._step = 0
        self._tick = itertools.count(1)
        self._temps = []
        self._index_job = None
        self.saving = 0                   # how many times it is being written right now
        self.moving = False               # its file is being renamed
        self.stamp = self._stat()
        self.measure = {}                 # page -> (points per unit, unit)
        self.measures = []                # measured lines
        self._rec = QTimer(self, singleShot=True, interval=2500)
        self._rec.timeout.connect(self.write_recovery)

    # ------------------------------------------------------ names
    @property
    def name(self):
        return os.path.splitext(os.path.basename(self.path))[0]

    @property
    def title(self):
        t = (self.meta.get("Title") or "").strip()
        bad = not t or len(t) < 6 or t.lower().endswith((".doc", ".docx", ".dvi", ".tex", ".pdf", ".indd", ".qxd", ".ps")) or \
            t.lower().startswith(("microsoft word", "untitled", "(anonymous)", "anonymous", "doi:", "pii:"))
        return (self.index.title or self.name) if bad else t

    def _stat(self):
        try:
            s = os.stat(self.path)
            return s.st_mtime_ns, s.st_size
        except OSError:
            return None

    # ------------------------------------------------------ loading
    def load(self, password=None, prio=E.P_VISIBLE):
        if self.ready or self.loading:
            return
        self.loading = True
        self.password = password
        self.eng.register(self.id, self.work, password)
        first = []

        def work(e, j):
            e.drop(self.id, forget=False)
            info = e.info(self.id)
            try:
                items, strip = saver.read_annotations(self.work, password)
            except Exception:
                items, strip = [], {}
            e.set_strip(self.id, strip)
            return info, items

        def done(j):
            self.loading = False
            if j.error:
                if isinstance(j.error, E.PasswordNeeded):
                    self.needPassword.emit(password is not None)
                else:
                    self.error = "This file could not be opened. It may be damaged, moved or not a PDF."
                    self.failed.emit(self.error)
                return
            info, items = j.result
            self.n, self.sizes, self.meta, self.has_forms = info["pages"], info["sizes"], info["meta"], info["forms"]
            for d in items:
                d["id"] = uuid.uuid4().hex[:12]
            self.annots = items
            self.ready = True
            self.loaded.emit()
            self.titled.emit()
            if prio == E.P_VISIBLE:
                self.want_outline()
        self.eng.submit(work, prio, done)

    def first_page(self):
        """Only look at page 1, to learn the title."""
        if self.ready and 0 not in self.index.pages and self.n:
            self.eng.submit(lambda e, j: index_page(e, self.id, 0, self.n), E.P_INDEX,
                            lambda j: (self.index.add(j.result), self.titled.emit()) if j.result and 0 not in self.index.pages else None)

    def want_outline(self):
        if self.ready and self.outline is None:
            self.eng.submit(lambda e, j: e.outline(self.id), E.P_NEAR, self._got_outline)

    def _got_outline(self, j):
        self.outline = j.result or []
        self.indexed.emit(len(self.index.pages))

    # ------------------------------------------------------ contents
    def contents(self):
        """What the Contents panel shows: your own list, else the list in the file, else the headings found."""
        if self.toc is not None:
            return list(self.toc)
        own = [tuple(r) for r in self.outline or () if r[2] is not None and r[2] >= 0]
        return own or [tuple(r) for r in self.index.headings()]

    def contents_source(self):
        if self.toc is not None:
            return "own"
        return "file" if any(r[2] is not None and r[2] >= 0 for r in self.outline or ()) else "found"

    def set_contents(self, rows):
        rows = [(max(0, int(lv)), str(t).strip() or "Untitled", int(p), max(0.0, float(y))) for lv, t, p, y in rows]
        fixed, last = [], -1
        for lv, t, p, y in rows:                          # a level never skips one
            lv = min(lv, last + 1)
            fixed.append((lv, t, p, y))
            last = lv
        old = self.toc

        def do():
            self.toc = fixed
            self.indexed.emit(len(self.index.pages))

        def undo():
            self.toc = old
            self.indexed.emit(len(self.index.pages))
        self._push(do, undo)

    def start_index(self):
        """Look for headings, figures and equations, one page at a time, when nothing else is waiting."""
        if not self.ready or self._index_job or self.index.done:
            return
        todo = [i for i in range(min(self.n, 1500)) if i not in self.index.pages]
        if not todo:
            self.index.done = True
            self.indexed.emit(self.n)
            return
        i, ver = todo[0], self.version

        def done(j):
            self._index_job = None
            if ver != self.version:
                return self.start_index()
            if j.error is None:
                self.index.add(j.result)
            else:
                from .analysis import PageIndex
                self.index.add(PageIndex(i))
            if i == 0:
                self.titled.emit()
            k = len(self.index.pages)
            if k < 8 or k % 12 == 0:
                self.indexed.emit(k)
            self.start_index()
        self._index_job = self.eng.submit(lambda e, j: index_page(e, self.id, i, self.n), E.P_INDEX, done)

    def pause_index(self):
        if self._index_job:
            self._index_job.cancel()
            self._index_job = None

    def text(self, i, prio=E.P_TEXT):
        """Characters of page i if known; otherwise asks for them and returns None."""
        pt = self.texts.get(i)
        if pt is not None:
            self.texts.move_to_end(i)
            return pt
        if i not in self._text_jobs and 0 <= i < self.n:
            ver = self.version

            def done(j):
                self._text_jobs.pop(i, None)
                if j.error is None and ver == self.version:
                    self.texts[i] = j.result
                    while len(self.texts) > self.TEXT_CACHE:
                        self.texts.popitem(last=False)
                    self.textReady.emit(i)
            self._text_jobs[i] = self.eng.submit(lambda e, j: e.text(self.id, i), prio, done)
        return None

    def page_links(self, i):
        if i in self.links:
            return self.links[i]
        if i not in self._link_jobs and self.ready:
            self._link_jobs.add(i)

            def done(j):
                self._link_jobs.discard(i)
                self.links[i] = j.result or []
            self.eng.submit(lambda e, j: e.links(self.id, i), E.P_TEXT, done)
        return []

    def page_fields(self, i):
        if not self.has_forms:
            return []
        if i in self.fields:
            return self.fields[i]
        self.fields[i] = []
        self.eng.submit(lambda e, j: e.fields(self.id, i), E.P_TEXT, lambda j: (self.fields.__setitem__(i, j.result or []), self.changed.emit()))
        return []

    # ------------------------------------------------------ changing markup
    def _push(self, do, undo):
        do()
        self._undo.append((do, undo, self._step))
        self._step = next(self._tick)
        self._redo.clear()
        self._after()

    def _after(self):
        self.changed.emit()
        self.dirtyChanged.emit()
        self._rec.start()

    @property
    def dirty(self):
        return self._step != self._clean

    can_undo = property(lambda s: bool(s._undo))
    can_redo = property(lambda s: bool(s._redo))

    def undo(self):
        if self._undo:
            do, un, before = self._undo.pop()
            un()
            self._redo.append((do, un, self._step))
            self._step = before
            self._after()

    def redo(self):
        if self._redo:
            do, un, after = self._redo.pop()
            do()
            self._undo.append((do, un, self._step))
            self._step = after
            self._after()

    def add(self, *annots):
        for a in annots:
            a.setdefault("id", uuid.uuid4().hex[:12])
            a.setdefault("origin", None)
            a.setdefault("note", "")
            a.setdefault("opacity", 1.0)
            a.setdefault("width", 1.5)
        ids = {a["id"] for a in annots}
        items = [plain(a) for a in annots]

        def do():
            self.annots = self.annots + [dict(a) for a in items]

        def undo():
            self.annots = [a for a in self.annots if a["id"] not in ids]
        self._push(do, undo)
        return items

    def remove(self, *ids):
        old, t0 = self.annots, self.touched
        gone = {(a["page"], a["origin"]) for a in old if a["id"] in ids and a.get("origin") is not None}
        if not any(a["id"] in ids for a in old):
            return
        new, t1 = [a for a in old if a["id"] not in ids], t0 | gone
        self._swap(old, t0, new, t1)

    def modify(self, aid, **kw):
        kw = plain(kw)
        old, t0 = self.annots, self.touched
        a = self.get(aid)
        if a is None or all(a.get(k) == v for k, v in kw.items()):
            return
        b = dict(a, **kw)
        t1 = t0
        if a.get("origin") is not None:
            t1 = t0 | {(a["page"], a["origin"])}
            b["origin"] = None
        self._swap(old, t0, [b if x["id"] == aid else x for x in old], t1)

    def _swap(self, a0, t0, a1, t1):
        def do():
            self.annots, self.touched = a1, t1

        def undo():
            self.annots, self.touched = a0, t0
        self._push(do, undo)

    def get(self, aid):
        return next((a for a in self.annots if a["id"] == aid), None)

    def on_page(self, i):
        return [a for a in self.annots if a["page"] == i]

    # ------------------------------------------------------ forms
    def set_field(self, fld, value):
        i, key = fld["page"], (fld["page"], fld["index"])
        old = fld["value"] if isinstance(value, str) else None

        def send(v):
            def done(j):
                if j.error is None:
                    self.fields[i] = j.result
                    for f in j.result:
                        self.field_edits[f["page"], f["index"]] = f
                self.redraw_page(i)
                self.changed.emit()
            self.eng.submit(lambda e, j: e.form_set(self.id, i, fld["rect"], fld["type"], v), E.P_VISIBLE, done)
        if isinstance(value, str):
            self._push(lambda: send(value), lambda: send(old))
        else:
            before = next((f["index"] for f in self.fields.get(i, []) if f["name"] == fld["name"] and f["checked"]), None)
            other = next((f for f in self.fields.get(i, []) if f["index"] == before), None) if fld["type"] == 3 else None

            def back():
                if other and other["index"] != fld["index"]:
                    keep, fld2 = fld, other
                    self.eng.submit(lambda e, j: e.form_set(self.id, i, fld2["rect"], fld2["type"], value), E.P_VISIBLE,
                                    lambda j: (self.fields.__setitem__(i, j.result or []), self.redraw_page(i), self.changed.emit()))
                else:
                    send(value)
            self._push(lambda: send(value), back)
        self.field_edits.setdefault(key, fld)

    def _fields_out(self):
        """Field values in the form the writer wants."""
        out, radios = [], {}
        pages = {p for p, _ in self.field_edits}
        for p in pages:
            for f in self.fields.get(p, []):
                t = f["type"]
                if t == 6:
                    out.append(dict(name=f["name"], type="text", value=f["value"]))
                elif t == 2:
                    out.append(dict(name=f["name"], type="check", value=f["checked"]))
                elif t in (4, 5):
                    out.append(dict(name=f["name"], type="choice", value=f["value"]))
                elif t == 3:
                    k = radios.setdefault(f["name"], [0, None])
                    if f["checked"]:
                        k[1] = k[0]
                    k[0] += 1
        out += [dict(name=n, type="radio", value=k[1]) for n, k in radios.items() if k[1] is not None]
        return out

    # ------------------------------------------------------ saving
    def save_job(self, dst, done, order=None, ocr=False):
        """Writes on the engine thread; done(error or None)."""
        annots, touched, fields, src, pw = [dict(a) for a in self.annots], set(self.touched), self._fields_out(), self.work, self.password
        step = self._step
        items = dict(self.ocr) if self.ocr else None
        toc = self.toc
        if order is not None:
            old = toc if toc is not None else [r for r in self.outline or () if r[2] is not None and r[2] >= 0]
            toc = saver.moved_contents(old, order) if old else toc

        def work(e, j):
            same = os.path.abspath(dst) in (os.path.abspath(src), self.path)
            if same:
                e.drop(self.id, forget=False)
            saver.write(src, dst, annots, touched, fields, pw, order, items, toc=toc)

        def fin(j):
            self.saving -= 1
            if j.error is None and order is None:
                self._saved(dst, step)
            done(j.error)
        self.saving += 1
        self.eng.submit(work, -5, fin)

    def move_job(self, dst, replace, done):
        """Gives the file another name or place, between two other jobs. done(error or None)."""
        src, pw = self.path, self.password
        shown = self.work == src

        def work(e, j):
            if shown:
                e.drop(self.id, forget=False)                    # Windows cannot rename a file that is open
            try:
                filebox.move(src, dst, replace)
            except filebox.Kept as ex:
                if shown:
                    e.register(self.id, dst, pw)
                return ex
            if shown:
                e.register(self.id, dst, pw)

        def fin(j):
            self.moving = False
            if j.error is None:
                unsaved = os.path.exists(self._rec_path()) or self._rec.isActive()
                self.clear_recovery()
                self.path = dst
                if shown:
                    self.work = dst
                self.stamp = self._stat()
                if unsaved and self.dirty:
                    self.write_recovery()
            done(j.error or j.result)
        self.moving = True
        self.eng.submit(work, -5, fin)

    def _saved(self, dst, step):
        old_path = self.path
        self.clear_recovery()
        self.path = self.work = os.path.abspath(dst)
        self._clean = step
        self.stamp = self._stat()
        self.reread()
        if old_path != self.path:
            self.titled.emit()
        self.dirtyChanged.emit()

    def reread(self):
        """After saving: the file now holds the markup, so link it to what is shown."""
        keep = {a["id"]: a for a in self.annots}
        self.field_edits = {}
        pw = self.password

        def work(e, j):
            e.drop(self.id)
            e.register(self.id, self.path, pw)
            items, strip = saver.read_annotations(self.path, pw)
            e.set_strip(self.id, strip)
            import pikepdf
            names = {}
            with saver.open_pdf(self.path, pw) as pdf:
                for d in items:
                    a = pdf.pages[d["page"]].obj.Annots[d["origin"]]
                    names[d["page"], d["origin"]] = str(a.get("/NM", ""))
            return items, names

        step = self._step

        def done(j):
            if j.error or step != self._step:
                return
            items, names = j.result
            for d in items:
                nm = names.get((d["page"], d["origin"]), "")
                aid = nm[11:] if nm.startswith("PaperGlide-") else ""
                d["id"] = aid if aid in keep else uuid.uuid4().hex[:12]
                if aid in keep and keep[aid].get("quote"):
                    d["quote"] = keep[aid]["quote"]
            self.annots, self.touched = items, set()
            if self.toc is not None:
                self.outline, self.toc = list(self.toc), None
            self._undo, self._redo = [], []           # older steps refer to the previous file
            self.ocr = {}
            self.fields = {}
            self.changed.emit()
            self.dirtyChanged.emit()
        self.eng.submit(work, -5, done)

    # ------------------------------------------------------ page order
    def reorder(self, order, done=None):
        """order: [(page, extra rotation)]. Works on a copy; the original changes only when you save."""
        fd, tmp = tempfile.mkstemp(suffix=".pdf", prefix="pages-", dir=folder())
        os.close(fd)
        self._temps.append(tmp)
        state0 = (self.work, self.annots, self.touched, self._undo, self.field_edits, self.toc)

        def fin(err):
            if err:
                if done:
                    done(err)
                return
            new_state = (tmp, None, set(), [], {}, None)

            def go(st):
                self.work, self.toc = st[0], st[5]
                self._reload_from(st[0], st[1], st[2])
            self._undo = []
            self._push(lambda: go(new_state), lambda: (go(state0), setattr(self, "_undo", state0[3])))
            if done:
                done(None)
        self.save_job(tmp, fin, order=order)

    def _reload_from(self, path, annots=None, touched=None):
        """Show another version of the file, keeping the reading position."""
        self.pause_index()
        self.version += 1
        self.texts.clear()
        self._text_jobs.clear()
        self.links.clear()
        self._link_jobs.clear()
        self.fields, self.field_edits = {}, {}
        self.index, self.outline = DocIndex(), None
        pw = self.password

        def work(e, j):
            e.drop(self.id)
            e.register(self.id, path, pw)
            info = e.info(self.id)
            items, strip = saver.read_annotations(path, pw)
            e.set_strip(self.id, strip)
            return info, items, e.outline(self.id)

        def done(j):
            if j.error:
                self.failed.emit("The file could not be read again.")
                return
            info, items, self.outline = j.result
            self.n, self.sizes, self.meta, self.has_forms = info["pages"], info["sizes"], info["meta"], info["forms"]
            if annots is None:
                for d in items:
                    d["id"] = uuid.uuid4().hex[:12]
                self.annots, self.touched = items, set()
            else:
                self.annots, self.touched = annots, touched
            self.cache.drop(lambda k: k[0] == self.id)
            self.pagesChanged.emit()
            self.changed.emit()
            self.titled.emit()
        self.eng.submit(work, -5, done)

    def file_changed(self):
        """True when another program replaced the file on disk."""
        s = self._stat()
        return s is not None and s != self.stamp

    def refresh(self):
        self.stamp = self._stat()
        self.work, self.toc = self.path, None
        self._undo, self._redo, self._clean = [], [], self._step
        self.clear_recovery()
        self._reload_from(self.path)
        self.dirtyChanged.emit()

    def redraw_page(self, i):
        self.cache.drop(lambda k: k[0] == self.id and k[1] == i)

    # ------------------------------------------------------ safety copy after a crash
    def _rec_path(self):
        d = os.path.join(folder(), "recovery")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, hashlib.sha1(self.path.encode("utf-8", "replace")).hexdigest()[:16] + ".json")

    def write_recovery(self):
        if not self.dirty:
            return self.clear_recovery()
        if self.work != self.path and not os.path.exists(self.work):
            return
        items = []
        for a in self.annots:
            a = dict(a)
            if "png" in a:
                a["png"] = base64.b64encode(a["png"]).decode()
            items.append(a)
        data = dict(path=self.path, work=self.work, stamp=self.stamp, annots=items, touched=sorted(self.touched), toc=self.toc,
                    fields=[dict(f) for f in self.field_edits.values()])
        try:
            write_atomic(self._rec_path(), json.dumps(data))
        except OSError:
            pass

    def clear_recovery(self):
        self._rec.stop()
        try:
            os.unlink(self._rec_path())
        except OSError:
            pass

    def recovery(self):
        """Unsaved markup from a session that ended unexpectedly, or None."""
        try:
            with open(self._rec_path(), encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            return None
        if d.get("path") != self.path or tuple(d.get("stamp") or ()) != (self._stat() or ()):
            return None
        return d if d["work"] == self.path or os.path.exists(d["work"]) else None

    def restore(self, d):
        items = []
        for a in d["annots"]:
            if "png" in a:
                a["png"] = base64.b64decode(a["png"])
            for k in ("rect",):
                if k in a:
                    a[k] = tuple(a[k])
            if "quads" in a:
                a["quads"] = [tuple(q) for q in a["quads"]]
            items.append(a)
        touched = {tuple(t) for t in d["touched"]}
        old = (self.annots, self.touched, self.toc)
        toc = [tuple(r) for r in d["toc"]] if d.get("toc") is not None else None

        def do():
            self.toc = toc
            if d["work"] != self.path:
                self.work = d["work"]
                self._reload_from(self.work, items, touched)
            else:
                self.annots, self.touched = items, touched
                for f in d["fields"]:
                    if f["type"] in (6, 4, 5):
                        self.eng.submit(lambda e, j, f=f: e.form_set(self.id, f["page"], tuple(f["rect"]), f["type"], f["value"]), E.P_VISIBLE,
                                        lambda j, f=f: self._restored_field(f, j))
                    elif f["checked"]:
                        self.eng.submit(lambda e, j, f=f: self._check(e, f), E.P_VISIBLE, lambda j, f=f: self._restored_field(f, j))

        def undo():
            self.annots, self.touched, self.toc = old
        self._push(do, undo)

    def _check(self, e, f):
        now = next((x for x in e.fields(self.id, f["page"]) if x["index"] == f["index"]), None)
        if now and not now["checked"]:
            return e.form_set(self.id, f["page"], tuple(f["rect"]), f["type"], 1)
        return e.fields(self.id, f["page"])

    def _restored_field(self, f, j):
        if j.error is None:
            self.fields[f["page"]] = j.result
            for x in j.result:
                self.field_edits[x["page"], x["index"]] = x
            self.redraw_page(f["page"])
            self.changed.emit()

    def close(self, keep_recovery=False):
        self.pause_index()
        for j in self._text_jobs.values():
            j.cancel()
        if not keep_recovery:
            self.clear_recovery()
        self.cache.drop(lambda k: k[0] == self.id)
        self.eng.submit(lambda e, j: e.drop(self.id), E.P_NEAR)
        for t in self._temps:
            try:
                if not keep_recovery:
                    os.unlink(t)
            except OSError:
                pass


def copy_file(src, dst):
    shutil.copyfile(src, dst)
