"""Spelling to sounds for the offline voice.

The dictionaries come from Misaki (Apache License 2.0, github.com/hexgrad/misaki) and the rules for
endings follow its method. Unknown words go to a small network from g2p_en (Apache License 2.0).
"""
from __future__ import annotations

import gzip
import json
import os
import re

import numpy as np

from . import library

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "voice")
VOWELS = set("AIOQWYaiuæɑɒɔəɛɜɪʊʌᵻ")
_TAUS = set("AIOWYiuæɑəɛɪɹʊʌ")
_ARPA = dict(p.split(":") for p in "AA:ɑ AE:æ AH:ʌ AO:ɔ AW:W AY:I B:b CH:ʧ D:d DH:ð EH:ɛ ER:ɜɹ EY:A F:f G:ɡ HH:h IH:ɪ IY:i JH:ʤ K:k L:l M:m N:n NG:ŋ OW:O OY:Y P:p R:ɹ S:s SH:ʃ T:t TH:θ UH:ʊ UW:u V:v W:w Y:j Z:z ZH:ʒ".split())
_GB = {"O": "Q", "ɑ": "ɑː", "ɔ": "ɔː", "i": "iː", "u": "uː", "ɜɹ": "ɜː", "ɾ": "t", "ᵻ": "ɪ"}
# words of science that dictionaries miss or that need the scientific sound
SCIENCE = {"nanocrystal": "nˈænOkɹˌɪstᵊl", "nanocrystalline": "nˌænOkɹˈɪstələn", "nanoparticle": "nˈænOpˌɑɹɾəkᵊl", "nanometer": "nˈænəmˌiɾəɹ", "micrometer": "mˈIkɹOmˌiɾəɹ", "picometer": "pˈIkOmˌiɾəɹ", "angstrom": "ˈæŋstɹəm",
           "selenide": "sˈɛlənˌId", "telluride": "tˈɛljəɹˌId", "chalcogenide": "kˈælkəʤənˌId", "photoluminescence": "fˌOɾOlˌuməɾnˈɛsᵊns", "luminescence": "lˌuməɾnˈɛsᵊns", "perovskite": "pəɹˈɑvskˌIt", "wurtzite": "wˈɜɹtsˌIt",
           "exciton": "ˈɛksətˌɑn", "excitonic": "ˌɛksətˈɑnɪk", "excitons": "ˈɛksətˌɑnz", "phonon": "fˈOnˌɑn", "polariton": "pOlˈæɹətˌɑn", "ligand": "lˈɪɡᵊnd", "ligands": "lˈɪɡᵊndz", "colloid": "kˈɑlˌYd", "colloidal": "kəlˈYdᵊl",
           "epitaxial": "ˌɛpətˈæksiəl", "stoichiometry": "stˌYkiˈɑmətɹi", "stoichiometric": "stˌYkiəmˈɛtɹɪk", "arsenide": "ˈɑɹsənˌId", "phosphide": "fˈɑsfˌId", "anion": "ˈænˌIən", "anions": "ˈænˌIənz", "cation": "kˈætˌIən", "cations": "kˈætˌIənz",
           "oleate": "ˈOliˌAt", "oleic": "Olˈiɪk", "phosphonate": "fˈɑsfənˌAt", "carboxylate": "kɑɹbˈɑksəlˌAt", "thiolate": "θˈIəlˌAt", "oleylamine": "ˌOlilˈæmin", "octadecene": "ˌɑktədˈɛsin", "trioctylphosphine": "tɹIˌɑktəlfˈɑsfin",
           "tau": "tˈW", "xi": "zˈI", "chi": "kˈI", "psi": "sˈI", "phi": "fˈI", "nu": "nˈu", "mu": "mjˈu", "eta": "ˈAɾə", "theta": "θˈAɾə", "zeta": "zˈAɾə", "beta": "bˈAɾə", "h-bar": "ˈAʧ bˌɑɹ", "kelvin": "kˈɛlvən",
           "photocatalytic": "fˌOɾOkˌæɾəlˈɪɾɪk", "bandgap": "bˈændɡˌæp", "heterostructure": "hˈɛɾəɹOstɹˌʌkʧəɹ", "isotherm": "ˈIsəθˌɜɹm", "calorimetry": "kˌæləɹˈɪmətɹi", "titration": "tItɹˈAʃən", "diffractogram": "dəfɹˈæktəɡɹˌæm",
           "decyl": "dˈɛsəl", "octadecyl": "ˌɑktədˈɛsəl", "hexadecyl": "hˌɛksədˈɛsəl", "octyl": "ˈɑktəl", "hexyl": "hˈɛksəl", "phosphonic": "fɑsfˈɑnɪk", "phosphine": "fˈɑsfˌin", "amine": "əmˈin", "amines": "əmˈinz", "carboxylic": "kˌɑɹbɑksˈɪlɪk",
           "alkyl": "ˈælkəl", "aryl": "ˈæɹəl", "thiol": "θˈIˌɔl", "thiols": "θˈIˌɔlz", "naive": "nIˈiv",
           "microscopy": "mIkɹˈɑskəpi", "spectroscopy": "spɛktɹˈɑskəpi", "spectroscopic": "spˌɛktɹəskˈɑpɪk", "lead": "lˈɛd"}
_PREFIX = ("nano", "micro", "photo", "electro", "hetero", "homo", "semi", "poly", "mono", "multi", "inter", "intra", "ultra", "super", "sub", "thermo", "spectro", "magneto", "bio", "chemo", "cyclo", "hydro", "iso", "pseudo", "anti",
           "over", "under", "non", "pre", "post", "re", "un", "co", "meta", "macro", "meso", "quasi", "tri", "tetra", "hexa", "trans", "auto", "piezo", "pyro", "cryo", "opto", "ferro")
_VERB_BEFORE = set("to will would can could may might must shall should we they i you do does did not cannot who and".split())
_NOUN_BEFORE = set("the a an this that these those of in on by for with its their our his her my your no any each every some from at as into per under after before".split())
WEAK = {"a": "ɐ", "an": "ɐn", "the": "ðə", "to": "tə", "of": "ʌv", "and": "ænd", "in": "ɪn", "is": "ɪz", "for": "fɔɹ", "at": "æt", "as": "æz"}


def stress(ps, primary=True):
    """Puts the mark before the first vowel when a word has none."""
    if "ˈ" in ps or "ˌ" in ps:
        return ps
    k = next((i for i, c in enumerate(ps) if c in VOWELS), None)
    return ps if k is None else ps[:k] + ("ˈ" if primary else "ˌ") + ps[k:]


class Net:
    """Letters to sounds for words in no dictionary."""

    def __init__(self, path):
        z = np.load(path)
        self.v = {k: z[k].astype(np.float32) for k in z.files}
        self.g = {c: i for i, c in enumerate(["<pad>", "<unk>", "</s>"] + list("abcdefghijklmnopqrstuvwxyz"))}
        self.p = ["<pad>", "<unk>", "<s>", "</s>"] + ("AA0 AA1 AA2 AE0 AE1 AE2 AH0 AH1 AH2 AO0 AO1 AO2 AW0 AW1 AW2 AY0 AY1 AY2 B CH D DH EH0 EH1 EH2 ER0 ER1 ER2 EY0 EY1 EY2 F G HH IH0 IH1 IH2 IY0 IY1 IY2 JH K L M N NG "
                                                      "OW0 OW1 OW2 OY0 OY1 OY2 P R S SH T TH UH0 UH1 UH2 UW UW0 UW1 UW2 V W Y Z ZH").split()

    def _cell(self, x, h, n):
        v = self.v
        a, b = x @ v[n + "_w_ih"].T + v[n + "_b_ih"], h @ v[n + "_w_hh"].T + v[n + "_b_hh"]
        k = len(h)
        gate = 1 / (1 + np.exp(-(a[:2 * k] + b[:2 * k])))
        r, z = gate[:k], gate[k:]
        return (1 - z) * np.tanh(a[2 * k:] + r * b[2 * k:]) + z * h

    def __call__(self, word):
        v = self.v
        x = v["enc_emb"][[self.g.get(c, 1) for c in word] + [2]]
        h = np.zeros(v["enc_w_hh"].shape[1], np.float32)
        for q in x:
            h = self._cell(q, h, "enc")
        dec, out = v["dec_emb"][2], []
        for _ in range(24):
            h = self._cell(dec, h, "dec")
            k = int((h @ v["fc_w"].T + v["fc_b"]).argmax())
            if k == 3:
                break
            out.append(self.p[k])
            dec = v["dec_emb"][k]
        return out


class Speller:
    def __init__(self, british=False, folder=HERE):
        self.british = british
        with gzip.open(os.path.join(folder, "gb.json.gz" if british else "us.json.gz"), "rt", encoding="utf-8") as fh:
            self.d = json.load(fh)
        self.net = Net(os.path.join(folder, "letters.npz"))
        for w, p in SCIENCE.items():
            if w == "lead":
                continue
            self.d[w] = self._to_british(p) if british else p
        self.cache = {}
        self.mine = {}                                         # from the word libraries: {"langmuir": sounds}

    def use(self, sounds):
        """Exact sounds of the word libraries; they are asked first."""
        self.mine = {w: self._to_british(p) if self.british else p for w, p in sounds.items()}
        self.cache = {}

    @staticmethod
    def _to_british(p):
        p = p.replace("ɜɹ", "ɜː").replace("əɹ", "ə").replace("ɑɹ", "ɑː").replace("ɾn", "n").replace("ɾ", "t").replace("ɔɹ", "ɔː").replace("ᵻ", "ɪ").replace("O", "Q")
        return re.sub(r"([iu])(?!ː)", r"\1ː", p)

    def known(self, w):
        w = w.lower()
        return w in self.mine or w in self.d or w.endswith("s") and w[:-1] in self.d

    def sure(self, w):
        """Is the sound of w taken from a dictionary or a library, or built from a known word?"""
        lw = w.lower()
        return self.known(lw) or lw.capitalize() in self.d or bool(self._stem(lw, None))

    def _get(self, w, tag=None):
        if self.mine:
            p = self.mine.get(w.lower())
            if p:
                return p
        p = self.d.get(w)
        if p is None:
            p = self.d.get(w.lower()) or self.d.get(w.capitalize())
        if isinstance(p, dict):
            p = p.get(tag) or p.get({"VERB": "VB", "NOUN": "NN"}.get(tag, "")) or p["DEFAULT"]
        return p

    def letters(self, w):
        ps = [self._get(c.upper()) if c.isalpha() else None for c in w]
        ps = [stress(p.replace("ˈ", "").replace("ˌ", ""), False) for p in ps if p]
        if ps:
            ps[-1] = ps[-1].replace("ˌ", "ˈ")
        return " ".join(ps)

    def word(self, w, tag=None):
        key = (w, tag)
        if key not in self.cache:
            self.cache[key] = self._word(w, tag)
        return self.cache[key]

    def _word(self, w, tag):
        m = re.fullmatch(r"([A-Za-z]+)['\u2019]s", w)
        if m:
            return self._s(self.word(m.group(1), "NOUN"))
        w = w.replace("\u2019", "'")
        if len(w) == 1:
            return self._get(w.upper()) or ""
        if self.mine and w.lower() not in self.mine:            # "Langmuirs" follows "Langmuir"
            lw = w.lower()
            if lw.endswith("ies") and lw[:-3] + "y" in self.mine:
                return self._s(self.mine[lw[:-3] + "y"])
            if lw.endswith("s") and lw[:-1] in self.mine:
                return self._s(self.mine[lw[:-1]])
        if w.isupper() and w not in self.d and w.lower() not in self.mine and not (len(w) > 4 and w.lower() in self.d):
            return self.letters(w)
        p = self._get(w, tag)
        if p:
            return p
        lw = w.lower()
        if re.search(r"[a-z][A-Z]", w):                     # TraceMonkey, JavaScript
            return " ".join(self.word(q, None) for q in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", w))
        for f in (self._stem, self._compound):
            p = f(lw, tag)
            if p:
                return p
        return self._guess(lw)

    def _s(self, p):
        return p + ("s" if p[-1:] in "ptkfθ" else ("ɪ" if self.british else "ᵻ") + "z" if p[-1:] in "szʃʒʧʤ" else "z") if p else p

    def _stem(self, w, tag):
        g = lambda q: self._get(q, tag) if len(q) > 1 else None
        if w.endswith("s") and not w.endswith("ss"):
            p = g(w[:-1]) or (w.endswith("ies") and g(w[:-3] + "y")) or (w.endswith("es") and g(w[:-2])) or self._compound(w[:-1], tag)
            if p:
                return self._s(p)
        if w.endswith("ed") and len(w) > 4:
            p = g(w[:-1]) or g(w[:-2]) or (w[-3] == w[-4] and g(w[:-3])) or (w.endswith("ied") and g(w[:-3] + "y"))
            if p:
                e = p[-1]
                if e == "t" and not self.british and len(p) > 1 and p[-2] in _TAUS:
                    return p[:-1] + "ɾᵻd"
                return p + ("t" if e in "pkfθʃsʧ" else ("ɪd" if self.british else "ᵻd") if e in "td" else "d")
        if w.endswith("ing") and len(w) > 5:
            p = g(w[:-3] + "e") or g(w[:-3]) or (w[-4] == w[-5] and g(w[:-4]))
            if p:
                return p[:-1] + "ɾɪŋ" if p[-1] == "t" and not self.british and len(p) > 1 and p[-2] in _TAUS else p + "ɪŋ"
        if w.endswith("ly") and len(w) > 5:
            p = g(w[:-2]) or (w.endswith("ily") and g(w[:-3] + "y")) or (w.endswith("ally") and g(w[:-4]))
            if p:
                return p + ("li" if not p.endswith("l") else "i") + ("ː" if self.british else "")
        return None

    def _compound(self, w, tag):
        for pre in _PREFIX:
            r = w[len(pre):]
            if w.startswith(pre) and len(r) > 3:
                a, b = {"re": "ɹˌi", "de": "dˌi", "pre": "pɹˌi", "co": "kˌO"}.get(pre) or self.d.get(pre), self._get(r, tag) or self._stem_only(r, tag)
                a = a["DEFAULT"] if isinstance(a, dict) else a
                if b:
                    if not a:
                        a = self._guess(pre)
                    return a.replace("ˈ", "ˌ") + b
        for k in range(len(w) - 4, 3, -1):
            a, b = self.d.get(w[:k]), self.d.get(w[k:])
            if isinstance(a, str) and isinstance(b, str):
                return a + b.replace("ˈ", "ˌ") if w[k:] not in SCIENCE else a.replace("ˈ", "ˌ") + b
        return None

    def _stem_only(self, w, tag):
        g = lambda q: self._get(q, tag) if len(q) > 1 else None
        return self._s(g(w[:-1])) if w.endswith("s") and g(w[:-1]) else None

    def _guess(self, w):
        w = re.sub(r"[^a-z]", "", w)
        if not w:
            return ""
        out = ""
        for q in self.net(w):
            b, s = (q[:-1], q[-1]) if q[-1].isdigit() else (q, "")
            p = {"AH": "ə", "ER": "əɹ"}.get(b, _ARPA[b]) if s == "0" else _ARPA.get(b, "")
            out += {"1": "ˈ", "2": "ˌ"}.get(s, "") + p
        return self._to_british(stress(out)) if self.british else stress(out)

    # ---- a whole sentence
    def sounds(self, text):
        toks = re.findall(r"\u2063[A-Za-z]+(?:-[A-Za-z]+)*|[A-Za-z\u00c0-\u017f]+(?:['\u2019][A-Za-z]+)*|[;:,.!?\u2014\u2026]|[-\s]+|.", text)
        words = [k for k, t in enumerate(toks) if t[0].isalpha() or t[0] == library.MARK and len(t) > 1]
        out, prev = [], ""
        for k, t in enumerate(toks):
            if t[0] == library.MARK and len(t) > 1:                    # written as it sounds
                p = library.spelled(t[1:])
                out.append(self._to_british(p) if self.british else p)
                prev = t[1:].lower()
            elif t[0].isalpha():
                n = next((j for j in words if j > k), None)
                nxt = toks[n] if n is not None else ""
                joined = n is not None and not any(c in ";:,.!?" for c in "".join(toks[k + 1:n]))
                out.append(self._in_context(t, prev, nxt if joined else ""))
                prev = t.lower()
            elif t[0] in ";:,.!?\u2014\u2026":
                while out and out[-1] == " ":
                    out.pop()
                out.append(t[0])
                prev = ""
            elif out and out[-1] != " ":
                out.append(" ")
        return re.sub(r"\s+", " ", "".join(out)).strip()

    def _in_context(self, w, prev, nxt):
        lw = w.lower()
        import unicodedata
        if not w.isascii():
            w = "".join(c for c in unicodedata.normalize("NFD", w) if c.isascii())
            lw = w.lower()
        if lw in WEAK and nxt and not (len(w) == 1 and w.isupper() and (prev or not nxt[0].islower())):
            first = (library.spelled(nxt[1:]) if nxt[0] == library.MARK else self.word(nxt) or " ").lstrip("ˈˌ")[:1]
            if lw == "the":
                return "ði" if first in VOWELS else "ðə"
            if lw == "to":
                return "tʊ" if first in VOWELS else "tə"
            if lw in ("a", "an", "in"):
                return WEAK[lw]
            p = self._get(lw)
            return p or WEAK[lw]
        if lw == "lead":
            return "lˈɛd" if nxt.lower() in ("sulfide", "selenide", "telluride", "bromide", "iodide", "chloride", "halide", "halides", "oxide", "sulfate", "acetate", "oleate", "atoms", "ions", "two", "chalcogenide", "chalcogenides", "containing", "based", "free", "rich", "halogenide", "precursor", "precursors", "salt", "salts") or prev in ("cesium", "bismuth", "methylammonium", "toxic", "metallic", "elemental", "surface", "excess") or prev == "of" and nxt.lower() not in ("author", "authors", "compound", "compounds", "candidate", "candidates", "optimization", "time") else self._get("lead", "VERB") if prev in _VERB_BEFORE else "lˈid" if not self.british else "lˈiːd"
        if lw == "use" and prev and prev not in _VERB_BEFORE:
            return self._get("use", "NOUN")
        tag = "VERB" if prev in _VERB_BEFORE else "NOUN" if prev in _NOUN_BEFORE else None
        if lw == "used" and nxt.lower() == "to" and prev not in ("is", "are", "was", "were", "be", "been"):
            p = self.d.get("used")
            return p["VBD"] if isinstance(p, dict) and "VBD" in p else self.word(w, tag)
        return self.word(w, tag)
