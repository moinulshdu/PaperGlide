"""Word libraries: how terms are said, as text that people can read, write and share (.pgwords, .xlsx, .csv)."""
from __future__ import annotations

import csv
import io
import os
import re
import zipfile

MARK = "\u2063"                      # stands before a word that is written as it sounds: LANG-myoor
FIRST = "PaperGlide word library, 1"
KINDS = ("word", "formula", "short", "phrase")
HEAD = ("Term", "Say it like", "Exact sounds", "Type", "Checked")
MAX_BYTES, MAX_TERMS = 24 << 20, 200000
VOCAB = None                         # letters the voice knows; None: ask the voice module
LEVELS = re.compile("[\ue000-\ue003]")

# ------------------------------------------------------------------ sounds <-> letters
_V = {"æ": "a", "A": "ay", "ɑ": "ah", "ɔ": "aw", "ə": "uh", "ɛ": "eh", "ɜ": "ur", "ɪ": "ih", "ᵻ": "ih", "i": "ee", "O": "oh", "Q": "oh", "u": "oo", "ʊ": "uu", "ʌ": "uh", "I": "eye", "W": "ow", "Y": "oy", "ɒ": "ah", "a": "ah", "ᵊ": "uh"}
_K = {"ʤ": "j", "ʧ": "ch", "ʃ": "sh", "ʒ": "zh", "θ": "th", "ð": "dh", "ŋ": "ng", "ɡ": "g", "j": "y", "ɾ": "t", "ɹ": "r", "T": "t", "ʔ": "t"}
_K.update({c: c for c in "bdfhklmnpstvwz"})
_ONSET = set("b d f h k l m n p s t v w z ʤ ʧ ʃ θ ð ɡ j ɹ ɾ bl bɹ dɹ fl fɹ ɡl ɡɹ kl kɹ kw pl pɹ sk sl sm sn sp st sw tɹ tw θɹ ʃɹ spl spɹ stɹ skɹ skw bj kj fj mj pj hj vj sf dw".split()) | {""}
_R = {"ɑ": "ar", "ɔ": "or", "ə": "er", "ɜ": "ur", "ɛ": "air", "ɪ": "eer", "i": "eer", "ʊ": "oor", "u": "oor", "I": "eyer", "W": "our"}


def syllables(ph):
    """[(stress 0, 1 or 2, onset, vowel, coda)] of one word in Misaki's letters."""
    ph = re.sub(r"[ː\u0303]", "", ph)
    parts, stress, cons = [], 0, ""
    for c in ph:
        if c in "ˈˌ":
            stress = 1 if c == "ˈ" else 2
        elif c in _V:
            parts.append([stress, cons, c, ""])
            stress, cons = 0, ""
        elif c in _K:
            cons += c
    if not parts:
        return []
    parts[-1][3] = cons
    for a, b in zip(parts, parts[1:]):
        q = b[1]
        k = 0
        while q[k:] not in _ONSET:
            k += 1
        if k == 0 and q and (a[0] and a[2] in "æɛɪʌʊ" or q[0] == "ɹ" and a[2] in _R and a[2] not in "I"):      # a short stressed vowel keeps a consonant: LANG, KEM
            k = 1
        a[3], b[1] = q[:k], q[k:]
    return [tuple(p) for p in parts]


def respell(ph):
    """'lˈæŋmjˌʊɹ' -> 'LANG-myoor'. Several words stay several words."""
    out = []
    for w in ph.split():
        sy = syllables(w)
        q = []
        main = max([n for n, y in enumerate(sy) if y[0] == 1] or [len(sy)])
        for n, (st, on, v, co) in enumerate(sy):
            st = st if n <= main else 0                            # after the main stress a weaker one is not written: NIK-tide
            a = "".join(_K[c] for c in on)
            b = "".join(_K[c] for c in co)
            e = _V[v]
            if co[:1] == "ɹ" and v in _R:
                e, b = _R[v], b[1:]
            elif v == "I":
                e = "i" + b + "e" if len(b) == 1 and b in "dtkmnlpvz" else "eye" if not a else "y" if not b and st else "igh"
                if e.endswith("e") and len(e) == 3 and e != "eye":
                    b = ""
            elif v in "ɪᵻɛ" and b:
                e = "i" if v in "ɪᵻ" else "e"
            elif v == "O" and not b and a and not st:
                e = "oh"
            elif v == "ɑ" and b and b[0] not in "rh":
                e = "o"
            t = a + e + b
            q.append(t.upper() if st else t)
        if len(q) == 1:
            q = [q[0].upper()]
        out.append("-".join(q))
    return " ".join(out)


_PV = [("eyer", "Iəɹ"), ("igh", "I"), ("eye", "I"), ("eer", "ɪɹ"), ("ear", "ɪɹ"), ("air", "ɛɹ"), ("oor", "ʊɹ"), ("our", "Wəɹ"), ("ore", "ɔɹ"), ("ar", "ɑɹ"), ("er", "əɹ"), ("ur", "əɹ"), ("ir", "əɹ"), ("or", "ɔɹ"),
       ("ay", "A"), ("ai", "A"), ("ey", "A"), ("ee", "i"), ("ea", "i"), ("ie", "i"), ("oo", "u"), ("ew", "u"), ("ue", "u"), ("oh", "O"), ("oa", "O"), ("ow", "W"), ("ou", "W"), ("oy", "Y"), ("oi", "Y"),
       ("aw", "ɔ"), ("au", "ɔ"), ("ah", "ɑ"), ("eh", "ɛ"), ("ih", "ɪ"), ("uh", "ə"), ("uu", "ʊ")]
_PK = [("tch", "ʧ"), ("ch", "ʧ"), ("sh", "ʃ"), ("zh", "ʒ"), ("th", "θ"), ("dh", "ð"), ("ng", "ŋ"), ("nk", "ŋk"), ("ck", "k"), ("ph", "f"), ("qu", "kw"), ("wh", "w"), ("x", "ks"), ("q", "k"), ("g", "ɡ"), ("r", "ɹ"), ("j", "ʤ"), ("y", "j"), ("c", "k")]
_LONG = {"a": "A", "e": "i", "i": "I", "o": "O", "u": "u", "y": "I"}


def _syllable(t, stress, last):
    """One written syllable -> (sounds, had a vowel)."""
    s, out, seen = t.lower(), "", False
    k = 0
    while k < len(s):
        r = s[k:]
        if not seen:
            m = re.match(r"([aeiouy])([bcdfgklmnpstvz]|th|ch|sh)e$", r)
            if m and (k or m.group(1) != "y"):                    # tide, ate, ene
                b = {"c": "s", "g": "ʤ"}.get(m.group(2)) or next((p for q, p in _PK if q == m.group(2)), m.group(2))
                return out + stress + _LONG[m.group(1)] + b, True
            v = next(((q, p) for q, p in _PV if r.startswith(q)), None)
            if v:
                p = v[1]
                if stress:
                    p = {"əɹ": "ɜɹ", "ə": "ʌ"}.get(p, p)
                elif p == "ʌ":
                    p = "ə"
                out += stress + p
                k += len(v[0])
                seen = True
                continue
            c = s[k]
            if c in "aeiou" or c == "y" and (k == len(s) - 1 and k or k and not re.match(r"y[aeiou]", r)):
                end = k == len(s) - 1
                if end:
                    p = {"a": "ɑ" if stress else "ə", "e": "i", "i": "i", "o": "O", "u": "u", "y": "I" if stress or not last else "i"}[c]
                else:
                    p = {"a": "æ", "e": "ɛ", "i": "ɪ", "o": "ɑ", "u": "ʌ" if stress else "ə", "y": "ɪ"}[c]
                out += stress + p
                k += 1
                seen = True
                continue
        q = next(((a, b) for a, b in _PK if r.startswith(a)), None)
        if q:
            a, b = q
            if a == "c" and r[1:2] and r[1] in "eiy":
                b = "s"
            if not out.endswith(b) or len(b) > 1:
                out += b
            k += len(a)
            continue
        c = s[k]
        if c in "bdfhklmnpstvwz" and out[-1:] != c and not (c == "h" and seen):
            out += c
        k += 1
    if not seen and out:                                          # -tl, -zm
        out = out[:-1] + "ᵊ" + out[-1:] if len(out) > 1 else "ə" + out
    return out, seen


def is_spelling(t):
    """Is this one word written as it sounds? LANG-myoor, ZWIT-er-eye-ON-ik, TOWK"""
    if re.fullmatch(r"[A-Za-z]+(?:-[A-Za-z]+)+", t):
        p = t.split("-")
        return any(x.isupper() and re.search("[AEIOUY]", x) for x in p) and all(x.isupper() or x.islower() for x in p) and \
            all(re.search(r"[aeiouy]", x, re.I) or len(x) < 4 for x in p) and any(x.islower() for x in p)
    return re.fullmatch(r"[A-Z]{4,}", t) is not None and re.search(r"[AEIOUY]", t) is not None


def spelled(t):
    """'LANG-myoor' -> 'lˈæŋmjʊɹ'"""
    p = [x for x in t.split("-") if x]
    up = [k for k, x in enumerate(p) if x.isupper()] or [0]
    out = ""
    for k, x in enumerate(p):
        out += _syllable(x, "ˈ" if k == up[-1] else "ˌ" if k in up else "", k == len(p) - 1)[0]
    return out


def marked(t):
    """Puts MARK before every word of t that is written as it sounds."""
    return re.sub(r"(?<![\w\u2063-])[A-Za-z]+(?:-[A-Za-z]+)*(?![\w-])", lambda m: MARK + m.group(0) if is_spelling(m.group(0)) else m.group(0), t)


_IPA = [("eɪ", "A"), ("aɪ", "I"), ("oʊ", "O"), ("əʊ", "Q"), ("aʊ", "W"), ("ɔɪ", "Y"), ("dʒ", "ʤ"), ("tʃ", "ʧ"), ("d͡ʒ", "ʤ"), ("t͡ʃ", "ʧ"), ("g", "ɡ"), ("r", "ɹ"), ("ɝ", "ɜɹ"), ("ɚ", "əɹ"), ("ɫ", "l"), ("e", "ɛ"), (".", ""), ("'", "ˈ"), ("ˌ ", "ˌ")]


def clean_sounds(ph, vocab=None):
    """Exact sounds from a file: only letters that the voice knows. Ordinary IPA between slashes is understood too."""
    ph = " ".join((ph or "").split())[:300]
    if len(ph) > 1 and ph[0] in "/[" and ph[-1] in "/]":
        ph = ph[1:-1]
        for a, b in _IPA:
            ph = ph.replace(a, b)
        ph = re.sub(r"([ˈˌ])([^aeiouæɑɔəɛɜɪᵻʊʌAIOQWY\s]+)", r"\2\1", ph)       # the mark stands before the vowel
    vocab = vocab or VOCAB
    if vocab is None:
        from .voice import VOCAB as vocab
    return "".join(c for c in ph if c in vocab)


# ------------------------------------------------------------------ one term, one library
def kind_of(term):
    t = LEVELS.sub("", term)
    if " " in t or "\u2013" in t:
        return "phrase"
    if re.fullmatch(r"[A-Za-z\u00c0-\u017f][a-z\u00c0-\u017f]+(?:[-'\u2019][A-Za-z\u00c0-\u017f]?[a-z\u00c0-\u017f]*)*", t) and len(t) > 2:
        return "word"
    if re.fullmatch(r"[A-Z]{2,}s?|[A-Z]{2,}[-/][A-Z]+", t):
        return "short"
    return "formula" if re.search(r"[A-Z]", t) else "phrase"


def term(t, like="", sounds="", kind="", checked=False):
    t, like = (" ".join(LEVELS.sub("", x or "").replace(MARK, "").split()) for x in (t, like))
    t = "".join(c for c in t if c.isprintable())[:80]
    return dict(term=t, like="".join(c for c in like if c.isprintable())[:240], sounds=sounds or "", kind=kind if kind in KINDS else kind_of(t), checked=bool(checked))


class Library:
    def __init__(self, name="Library", author="", version=1, about="", terms=()):
        self.name, self.author, self.version, self.about = name, author, version, about
        self.terms = list(terms)
        self.file = ""

    def text(self):
        clean = lambda s: " ".join(str(s).split())
        out = [FIRST, "Name: " + clean(self.name), "Author: " + clean(self.author), "Version: %d" % self.version]
        if self.about:
            out.append("About: " + clean(self.about))
        out += ["", "\t".join(HEAD)]
        for q in sorted(self.terms, key=lambda q: q["term"].lower()):
            out.append("\t".join((clean(q["term"]), clean(q["like"]), clean(q["sounds"]), q["kind"], "yes" if q["checked"] else "no")))
        return "\n".join(out) + "\n"

    def rows(self):
        return [list(HEAD)] + [[q["term"], q["like"], q["sounds"], q["kind"], "yes" if q["checked"] else "no"] for q in sorted(self.terms, key=lambda q: q["term"].lower())]

    def save(self, path):
        e = os.path.splitext(path)[1].lower()
        if e == ".xlsx":
            from . import sheets
            b = sheets.xlsx([("Words", self.rows()), ("About", [["Name", self.name], ["Author", self.author], ["Version", self.version], ["About", self.about]])])
        elif e == ".csv":
            s = io.StringIO()
            csv.writer(s).writerows(self.rows())
            b = ("\ufeff" + s.getvalue()).encode("utf-8")
        else:
            b = self.text().encode("utf-8")
        tmp = path + ".part"
        with open(tmp, "wb") as fh:
            fh.write(b)
        os.replace(tmp, path)
        return path


_NAMES = {"term": "term", "word": "term", "printed": "term", "words": "term", "terms": "term", "say it like": "like", "say": "like", "say like": "like", "pronunciation": "like", "respelling": "like",
          "exact sounds": "sounds", "sounds": "sounds", "phonemes": "sounds", "ipa": "sounds", "type": "kind", "kind": "kind", "checked": "checked"}


def _from_rows(rows, lib):
    cols, seen = None, {}
    for r in rows:
        r = [str(c or "").strip() for c in r]
        if not any(r):
            continue
        if cols is None:
            low = [_NAMES.get(c.lower().strip(), "") for c in r]
            if "term" in low:
                cols = low
                continue
            cols = ["term", "like", "sounds", "kind", "checked"]
        d = dict(zip(cols, r))
        d.pop("", None)
        if not d.get("term"):
            continue
        snd = d.get("sounds", "")
        q = term(d["term"], d.get("like", ""), clean_sounds(snd), d.get("kind", "").lower(), d.get("checked", "").lower() in ("yes", "y", "true", "1", "x", "\u2713", "ja", "oui"))
        if q["term"] and (q["like"] or q["sounds"]):
            seen[q["term"]] = q
        if len(seen) > MAX_TERMS:
            raise ValueError("this file has more terms than a library can hold")
    lib.terms = list(seen.values())
    if not lib.terms:
        raise ValueError("no terms were found in this file")
    return lib


def _xlsx_rows(b):
    import xml.etree.ElementTree as X
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    out = []
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        def part(n):
            i = z.getinfo(n)
            if i.file_size > MAX_BYTES * 6:
                raise ValueError("this file is too large")
            d = z.read(n)
            if b"<!DOCTYPE" in d[:2000] or b"<!ENTITY" in d[:4000]:
                raise ValueError("this Excel file cannot be read")
            return X.fromstring(d)
        names = z.namelist()
        shared = ["".join(t.text or "" for t in si.iter(ns + "t")) for si in part("xl/sharedStrings.xml").iter(ns + "si")] if "xl/sharedStrings.xml" in names else []
        for n in sorted((q for q in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", q)), key=lambda q: int(re.search(r"\d+", q).group(0)))[:2]:
            rows = []
            for r in part(n).iter(ns + "row"):
                row = []
                for c in r.iter(ns + "c"):
                    m = re.match(r"([A-Z]+)", c.get("r") or "")
                    k = 0
                    for ch in m.group(1) if m else "":
                        k = k * 26 + ord(ch) - 64
                    k = min(k, 64) - 1 if m else len(row)
                    while len(row) <= k:
                        row.append("")
                    v = c.find(ns + "v")
                    if c.get("t") == "s" and v is not None:
                        t = shared[int(v.text)]
                    elif c.get("t") == "inlineStr":
                        t = "".join(q.text or "" for q in c.iter(ns + "t"))
                    else:
                        t = v.text if v is not None else ""
                    row[k] = t or ""
                rows.append(row)
            out.append(rows)
    return out


def parse(b, name="Library", ext=".pgwords"):
    """bytes of a .pgwords, .csv, .txt or .xlsx file -> Library; ValueError with a sentence when it is not one."""
    lib = Library(name)
    if len(b) > MAX_BYTES:
        raise ValueError("this file is too large for a word library")
    if b[:2] == b"PK":
        try:
            sh = _xlsx_rows(b)
        except (KeyError, zipfile.BadZipFile, IndexError, SyntaxError) as ex:
            raise ValueError("this Excel file cannot be read") from ex
        if len(sh) > 1:
            meta = {str(r[0]).lower(): str(r[1]) for r in sh[1] if len(r) > 1}
            _meta(lib, meta)
        return _from_rows(sh[0] if sh else [], lib)
    for enc in ("utf-8-sig", "utf-16" if b[:2] in (b"\xff\xfe", b"\xfe\xff") else "cp1252"):
        try:
            s = b.decode(enc)
            break
        except UnicodeDecodeError:
            s = None
    if s is None or "\0" in s:
        raise ValueError("this is not a word library")
    if s.startswith("PaperGlide word library"):
        v = re.match(r"PaperGlide word library,\s*(\d+)", s)
        if v and int(v.group(1)) > 1:
            raise ValueError("this library was made with a newer PaperGlide; please update")
        head, _, body = s.replace("\r\n", "\n").partition("\n\n")
        _meta(lib, {k.strip().lower(): v.strip() for k, _, v in (ln.partition(":") for ln in head.split("\n")[1:])})
        return _from_rows((ln.split("\t") for ln in body.split("\n")), lib)
    if ext == ".pgwords":
        raise ValueError("this is not a word library")
    one = s.split("\n", 1)[0]
    sep = max("\t;,", key=one.count)
    return _from_rows(csv.reader(io.StringIO(s, newline=""), delimiter=sep), lib)


def _meta(lib, m):
    lib.name = " ".join(m.get("name", "").split())[:60] or lib.name
    lib.author, lib.about = (" ".join(m.get(k, "").split())[:200] for k in ("author", "about"))
    v = re.match(r"\d{1,6}", m.get("version", ""))
    lib.version = int(v.group(0)) if v else 1


def load(path):
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError("this file is too large for a word library")
    with open(path, "rb") as fh:
        b = fh.read()
    stem, e = os.path.splitext(os.path.basename(path))
    lib = parse(b, stem, e.lower())
    lib.file = path
    return lib


def file_name(name):
    t = re.sub(r"[^\w .-]", "", name).strip(" .")[:60] or "Library"
    return t + ".pgwords"


# ------------------------------------------------------------------ all libraries together
class Words:
    """What the voice knows from the user's own words and the libraries, in their order."""

    def __init__(self, own=None, libraries=()):
        self.own = Finder(own or {})
        said, self.sounds = {}, {}
        libraries = list(libraries)
        for lib, sure in [(b, s) for s in (False, True) for b in reversed(libraries)]:      # what a person checked wins, then the higher library
            for q in lib.terms:
                if bool(q["checked"]) is not sure:
                    continue
                t = q["term"]
                low = t.lower()
                if q["kind"] == "word" and (q["sounds"] or not q["like"]) and re.fullmatch(r"[a-z\u00c0-\u017f]+", low):
                    if " " not in q["sounds"]:
                        self.sounds[low] = q["sounds"]
                        said.pop(t, None)
                        continue
                like = q["like"] or respell(q["sounds"])
                if q["kind"] == "word":
                    self.sounds.pop(low, None)
                if like:
                    said[t] = like
        self.said = Finder(said)

    def __len__(self):
        return len(self.sounds) + len(self.said.d)


class Finder:
    """Finds the longest known term at a place of the text; indices and line levels in the text do not matter."""

    def __init__(self, d):
        self.d, self.low = {}, {}
        for k, v in d.items():
            n = self.norm(k)
            if n and v:
                self.d[n] = v
                if n[1:].islower() and len(n) > 3:
                    self.low[n.lower()] = v
        self.starts, self.longest = {}, 0
        for k in list(self.d) + list(self.low):
            for c in {k[0], k[0].upper()} if k in self.low else {k[0]}:
                self.starts.setdefault(c, set()).add(len(k))
            self.longest = max(self.longest, len(k))
        self.starts = {c: sorted(v, reverse=True) for c, v in self.starts.items()}

    @staticmethod
    def norm(t):
        t = LEVELS.sub("", t)
        return " ".join(re.sub("[\u2212\u2013\u2010\u2011]", "-", t.replace("\u2019", "'")).split())

    def at(self, s, p):
        """(what to say, end in s) or None."""
        lens = self.starts.get(s[p:p + 1])
        if not lens:
            return None
        q, ends, k = [], [], p
        while k < len(s) and len(q) <= self.longest + 1:
            c = s[k]
            if not ("\ue000" <= c <= "\ue003"):
                c = "-" if c in "\u2212\u2013\u2010\u2011" else "'" if c == "\u2019" else c
                q.append(c)
                ends.append(k + 1)
            k += 1
        q = "".join(q)
        for n in lens:
            t = q[:n]
            v = self.d.get(t) or self.low.get(t.lower()) if len(t) == n else None
            if not v:
                continue
            e = ends[n - 1]
            if s[e:e + 1] in ("\ue001", "\ue003"):
                e += 1
            nx = s[e:e + 1]
            if s[e:e + 1] == "\ue002":                              # CdSe is not CdSe2
                continue
            if t[-1].isalnum() and nx.isalnum():
                if nx == "s" and not s[e + 1:e + 2].isalnum() and t[-1] != "s":
                    return _more(v), e + 1
                continue
            return v, e
        return None


def _more(t):
    from .science import _plural
    return _plural(t)


# ------------------------------------------------------------------ the libraries on this computer
BUILT_IN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "libraries")


class Shelf:
    """The libraries that were added. order: [[file name, switched on], ...], the highest first; it is kept in the settings."""

    def __init__(self, folder, order):
        self.folder, self.order = folder, order
        self._kept = {}

    def path(self, name):
        p = os.path.join(self.folder, name)
        return p if os.path.isfile(p) else os.path.join(BUILT_IN, name)

    def mine(self, name):
        return os.path.isfile(os.path.join(self.folder, name))

    def names(self):
        have = {}
        for d in (BUILT_IN, self.folder):
            if os.path.isdir(d):
                have.update({f: 1 for f in sorted(os.listdir(d)) if f.lower().endswith(".pgwords")})
        self.order[:] = [q for q in self.order if q[0] in have]
        known = {q[0] for q in self.order}
        for f in have:
            if f not in known:
                self.order.append([f, True])
        return [q[0] for q in self.order]

    def get(self, name):
        """The library, or None when its file is damaged."""
        p = self.path(name)
        try:
            t = (p, os.path.getmtime(p), os.path.getsize(p))
            if self._kept.get(name, (None,))[0] != t:
                self._kept[name] = (t, load(p))
            return self._kept[name][1]
        except (OSError, ValueError):
            return None

    def all(self):
        """[(file name, switched on, Library)]"""
        out = []
        for n in self.names():
            lib = self.get(n)
            if lib is not None:
                out.append((n, next(q[1] for q in self.order if q[0] == n), lib))
        return out

    def switch(self, name, on):
        for q in self.order:
            if q[0] == name:
                q[1] = bool(on)

    def move(self, name, by):
        k = next(i for i, q in enumerate(self.order) if q[0] == name)
        j = max(0, min(len(self.order) - 1, k + by))
        self.order.insert(j, self.order.pop(k))

    def add(self, lib, top=True):
        """Keeps a library; one with the same name is replaced. -> file name"""
        os.makedirs(self.folder, exist_ok=True)
        self.names()
        n = file_name(lib.name)
        n = next((q[0] for q in self.order if q[0].lower() == n.lower()), n)
        lib.save(os.path.join(self.folder, n))
        if not any(q[0] == n for q in self.order):
            self.order.insert(0 if top else len(self.order), [n, True])
        else:
            self.switch(n, True)
        return n

    def remove(self, name):
        p = os.path.join(self.folder, name)
        if os.path.isfile(p):
            os.unlink(p)
        self._kept.pop(name, None)
        self.order[:] = [q for q in self.order if q[0] != name]
        self.names()

    def words(self, own):
        return Words(own, [lib for _, on, lib in self.all() if on])
