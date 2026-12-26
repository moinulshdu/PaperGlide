"""Equations in words. A PDF only knows where each sign stands, so the structure is read from the positions."""
from __future__ import annotations

import re

import numpy as np

from . import words as W

_CODE = {"\x00": "(", "\x01": ")", "\x02": "[", "\x03": "]", "\x10": "(", "\x11": ")", "\x12": "(", "\x13": ")", "\x14": "[", "\x15": "]", "\x1a": "{", "\x1b": "}",
         "¯": "", "ˆ": " hat ", "˜": " tilde ", "˙": " dot ", "⃗": " vector ", "|": "|", "∥": "|", "∣": "|"}
_BIG = {"X": "sum", "P": "sum", "∑": "sum", "Z": "int", "R": "int", "∫": "int", "Y": "prod", "Q": "prod", "∏": "prod", "p": "root", "q": "root", "√": "root", "s": "root", "r": "root"}
_FUNC = {"sin": "sine", "cos": "cosine", "tan": "tangent", "ln": "natural log", "log": "log", "exp": "exponential", "max": "maximum", "min": "minimum", "lim": "limit", "tanh": "hyperbolic tangent",
         "sinh": "hyperbolic sine", "cosh": "hyperbolic cosine", "det": "determinant", "arg": "argument", "mod": "modulo"}
_OPEN, _CLOSE = set("([{\u27e8"), set(")]}\u27e9")
_TALL = {"*": "\u27e8", "+": "\u27e9", "D": "\u27e8", "E": "\u27e9", "h": "[", "i": "]", "n": "{", "o": "}", "j": "|", "0": "(", "1": ")"}       # codes of TeX's font for large signs


class _C:
    __slots__ = ("c", "x0", "y0", "x1", "y1", "s", "big")

    def __init__(self, c, b, s):
        self.c, self.s = c, s
        self.x0, self.y0, self.x1, self.y1 = map(float, b)
        self.big = None

    @property
    def mid(self):
        return (self.y0 + self.y1) / 2


def _simple(t):
    return len(t.split()) <= 3 and "," not in t


def _power(t):
    t = t.strip()
    if t in ("2", "two"):
        return " squared"
    if t in ("3", "three"):
        return " cubed"
    if t in ("times", "star times"):
        return " star"
    if t in ("star", "prime", "double prime", "dagger", "plus", "minus", "hat"):
        return " " + t
    if not t:
        return ""
    return " to the " + t + ("" if _simple(t) else ",")


def _tokens(cs):
    """Neighbouring signs on one line -> words."""
    out, k = [], 0
    while k < len(cs):
        c = cs[k]
        if c.c.isdigit() or c.c == "." and k + 1 < len(cs) and cs[k + 1].c.isdigit():
            j = k
            while j < len(cs) and (cs[j].c.isdigit() or cs[j].c == "." and j + 1 < len(cs) and cs[j + 1].c.isdigit()) and (j == k or cs[j].x0 - cs[j - 1].x1 < .3 * c.s):
                j += 1
            out.append((W.number("".join(q.c for q in cs[k:j])), cs[k:j], "num"))
            k = j
            continue
        if c.c.isascii() and c.c.isalpha():
            j = k
            while j < len(cs) and cs[j].c.isascii() and cs[j].c.isalpha() and (j == k or cs[j].x0 - cs[j - 1].x1 < .12 * c.s):
                j += 1
            t = "".join(q.c for q in cs[k:j])
            for n in range(min(4, len(t)), 1, -1):
                if t[:n].lower() in _FUNC and (len(t) == n or t[n:n + 1].isupper() or n > 2):
                    out.append((_FUNC[t[:n].lower()], cs[k:k + n], "func"))
                    k += n
                    break
            else:
                if len(t) >= 3 and any(v in t.lower() for v in "aeiouy") and not t.isupper():
                    out.append((t, cs[k:j], "word"))
                    k = j
                else:
                    out.append((c.c.upper(), [c], "var"))
                    k += 1
            continue
        if c.c in W.GREEK:
            out.append((W.GREEK[c.c], [c], "var"))
        elif c.c in _OPEN or c.c in _CLOSE or c.c == "|":
            out.append((c.c, [c], "fence"))
        elif c.c in W.SYMBOL:
            if W.SYMBOL[c.c]:
                out.append((W.SYMBOL[c.c], [c], "var" if c.c in "ℏħℓ∞" else "op"))
        elif c.c in ",;:":
            out.append((",", [c], "op"))
        elif c.c in "/∕":
            out.append(("over", [c], "op"))
        elif c.c in "-–":
            out.append(("minus", [c], "op"))
        elif c.c == "*":
            out.append(("star", [c], "op"))
        elif c.c.strip() and c.c not in ".'":
            out.append((c.c.strip(), [c], "op"))
        k += 1
    return out


def _read(cs, depth=0):
    if not cs or depth > 6:
        return ""
    cs = sorted(cs, key=lambda c: (c.x0, c.y0))
    body = max(c.s for c in cs)
    ax = [c.mid for c in cs if c.c in "=+−<>≤≥≈≡∝±×→≠" and c.s > .85 * body]
    normal = [c for c in cs if c.s > .85 * body and not c.big]
    centre = (min(c.y0 for c in cs) + max(c.y1 for c in cs)) / 2
    axis = min(ax, key=lambda v: abs(v - centre)) if ax else None
    if axis is None:
        # a lone fraction has nothing on its middle line
        top, bot = min(c.y0 for c in cs), max(c.y1 for c in cs)
        mids = sorted(c.mid for c in normal) or [c.mid for c in cs]
        gap = max(((b - a, (a + b) / 2) for a, b in zip(mids, mids[1:])), default=(0, 0))
        axis = gap[1] if gap[0] > .85 * body and bot - top > 1.7 * body else float(np.median(mids))
    main, over, under = [], [], []
    for c in cs:
        tall = c.big and abs(c.mid - axis) < .55 * body or c.y1 - c.y0 > 1.45 * body and c.c in "()[]{}|\u27e8\u27e9"
        d = c.mid - axis
        if tall or abs(d) <= .3 * body and c.s > .8 * body or c.c in "=+−" and c.s > .85 * body and abs(d) < .5 * body:
            main.append(c)
        else:
            (under if d > 0 else over).append(c)

    def runs(q):
        out = []
        for c in sorted(q, key=lambda c: c.x0):
            gap = c.x0 - max(z.x1 for z in out[-1]) if out else 0
            if out and gap < .62 * body and not (gap > .12 * body and c.s > 1.2 * max(z.s for z in out[-1])) and not any(max(z.x1 for z in out[-1]) - .12 * body < m.x0 and m.x1 < c.x0 + .12 * body for m in main):
                out[-1].append(c)
            else:
                out.append([c])
        return out
    ups, downs = runs(over), runs(under)
    box = lambda r: (min(c.x0 for c in r), max(c.x1 for c in r))
    nodes = [[c.x0, c.x1, "main", c, None, None] for c in main]
    nodes.sort(key=lambda n: n[0])

    def left_of(x0):
        q = [n for n in nodes if n[2] == "main" and n[0] < x0 + .5]
        return max(q, key=lambda n: n[0]) if q else None

    def attached(r):
        """The sign that this small run belongs to, when it is an index or a power."""
        x0, x1 = box(r)
        n = left_of(x0)
        big = next((m for m in nodes if m[2] == "main" and (
            m[3].big == "int" and m[0] - .3 * body < x0 < m[1] + .9 * body or
            m[3].big in ("sum", "prod") and (m[0] - .7 * body < (x0 + x1) / 2 < m[1] + .7 * body or m[0] < x0 < m[1] + .35 * body))), None)
        if big:
            return big
        if n and max(c.s for c in r) < .84 * body and x0 - n[1] < (.4 if n[3].c in _CLOSE else .16) * body and (n[3].c not in "=+−×·<>≤≥≈/([{\u27e8," or n[3].big):
            return n
        return None
    free_up, free_down = [], []
    for r, slot, free in [(r, 4, free_up) for r in ups] + [(r, 5, free_down) for r in downs]:
        n = attached(r)
        if n and n[slot] is None:
            n[slot] = r
        else:
            free.append(r)
    for u in free_up:
        a0, a1 = box(u)
        mates = [d for d in free_down if min(a1, box(d)[1]) - max(a0, box(d)[0]) > .25 * min(a1 - a0, box(d)[1] - box(d)[0])]
        for d in mates:
            free_down.remove(d)
        low = [c for d in mates for c in d]
        x0, x1 = min(a0, *(c.x0 for c in low)) if low else a0, max(a1, *(c.x1 for c in low)) if low else a1
        nodes.append([x0, x1, "frac" if low else "row", u, low, None])
    for d in free_down:
        nodes.append([*box(d), "row", d, None, None])
    # two numerators over one denominator
    nodes.sort(key=lambda n: n[0])
    out, k, fences, bars = [], 0, [], 0

    def say(t):
        t = t.strip()
        if t:
            out.append(t)
    while k < len(nodes):
        n = nodes[k]
        if n[2] == "frac":
            m = k
            while m + 1 < len(nodes) and nodes[m + 1][2] == "frac" and nodes[m + 1][0] - nodes[m][1] > .45 * body:
                m += 1
            if m > k and k and nodes[k - 1][2] == "main" and nodes[k - 1][3].c in _OPEN and m + 1 < len(nodes) and nodes[m + 1][2] == "main" and nodes[m + 1][3].c in _CLOSE:
                while out and out[-1].strip(" ,") in ("open bracket",):
                    out.pop()
                fences.pop() if fences else None
                fences.append("skip")
                say("the matrix, first row " + ", ".join(_read(q[3], depth + 1) for q in nodes[k:m + 1]) + ", second row " + ", ".join(_read(q[4], depth + 1) for q in nodes[k:m + 1]) + ",")
                k = m + 1
                continue
            a, b = _read(n[3], depth + 1), _read(n[4], depth + 1)
            say("%s over %s" % (a, b) if _simple(a) and _simple(b) else "the fraction %s, all over %s," % (a.strip(" ,"), b.strip(" ,")))
            k += 1
            continue
        if n[2] == "row":
            say(_read(n[3], depth + 1))
            k += 1
            continue
        c = n[3]
        if c.big in ("sum", "prod", "int"):
            name = {"sum": "the sum", "prod": "the product", "int": "the integral"}[c.big]
            hi, lo = _read(n[4] or [], depth + 1), _read(n[5] or [], depth + 1)
            say(name + (" from %s to %s" % (lo, hi) if lo and hi else " over " + lo if lo else "") + " of")
            k += 1
            continue
        if c.big == "root":
            say("the square root of")
            k += 1
            continue
        # a stretch of signs without anything attached, up to and including the first with an index or power
        j = k
        while j + 1 < len(nodes) and nodes[j][4] is None and nodes[j][5] is None and nodes[j + 1][2] == "main" and not nodes[j + 1][3].big:
            j += 1
        toks = _tokens([q[3] for q in nodes[k:j + 1]])
        for i, (t, _, kind) in enumerate(toks):
            if kind == "fence":
                nxt = toks[i + 1][2] if i + 1 < len(toks) else ""
                prev = toks[i - 1] if i else None
                if t in _OPEN:
                    near = prev and prev[2] in ("var", "func") and i + 2 < len(toks) and nxt in ("var",) and toks[i + 2][0] in _CLOSE
                    near = (near or prev and prev[2] == "func") and t != "["
                    out.append("the average of" if t == "\u27e8" else "of" if near else ", open bracket,")
                    fences.append("near" if near or t == "\u27e8" else "")
                elif t in _CLOSE:
                    f = fences.pop() if fences else ""
                    out.append({"skip": "", "near": ","}.get(f, ", close bracket,"))
                elif any(q[3].c == "\u27e8" for q in nodes if q[2] == "main") and fences:
                    out.append(",")
                else:
                    bars += 1
                    out.append("the size of" if bars % 2 else ",")
            else:
                say(t)
        last = nodes[j]
        if last[5]:
            r = last[5]
            t = _read(r, depth + 1)
            plainword = "".join(q.c for q in sorted(r, key=lambda q: q.x0))
            say("sub " + " ".join(W.number(q) for q in plainword) if len(plainword) == 2 and plainword.isdigit() else plainword.lower() if len(plainword) > 2 and plainword.isalpha() and any(v in plainword.lower() for v in "aeiou") else "sub " + t if t else "")
        if last[4] and out:
            out[-1] = out[-1].rstrip(",") + _power(_read(last[4], depth + 1)) + ("," if out[-1].endswith(",") else "")
        k = j + 1
    return " ".join(out)


CONC = re.compile(r",?\s*open bracket, ([A-Z](?: (?:[A-Z]|sub [\w]+|[A-Z][a-z]))*), close bracket(?:,? sub (T|B|zero|eq|total|free|bound)\b)?,?")


def _concentration(m):
    """[L] in chemistry."""
    k = {"T": "total ", "B": "bound ", "zero": "initial ", "eq": "equilibrium ", None: ""}.get(m.group(2), (m.group(2) or "") + " ")
    return " the %sconcentration of %s" % (k, m.group(1))


def speak(pt, idx):
    """Words for the signs idx of a page, or None when they cannot be read with confidence."""
    idx = [k for k in idx if pt.box[k, 2] > pt.box[k, 0] and not pt.chars[k].isspace()]
    if not idx or len(idx) > 260:
        return None
    body = float(np.max(pt.size[idx]))
    cs, bad, struck = [], 0, False
    for k in idx:
        raw = pt.chars[k]
        c = _CODE.get(raw, raw)
        h = float(pt.box[k, 3] - pt.box[k, 1])
        if h > 1.5 * (float(pt.size[k]) or body) and raw in _TALL:
            c = _TALL[raw]
        if raw == "\u0338":
            struck = True
            continue
        if struck:
            c, struck = {"=": "\u2260"}.get(c, c), False
        q = _C(c, pt.box[k], float(pt.size[k]) or body)
        if raw in _BIG and h > (.93 if raw in "XZYPRQpqsr" else .7) * q.s:
            q.big = _BIG[raw]
        if c == "\ufffd" or len(c) == 1 and ord(c) < 32 or c and 0xE000 <= ord(c[0]) <= 0xF8FF:
            bad += 1
            continue
        if raw == "h" and cs and pt.chars[k - 1] == "¯":
            q.c = "ħ"
        if c:
            cs.append(q)
    if bad > max(1, .12 * len(idx)) or not cs:
        return None
    t = _read(cs)
    t = " ".join(t.split())
    for a, b in ((" ,", ","), (",,", ","), (", ,", ","), ("of ,", "of"), (", of", " of"), (", equals", " equals"), (", plus", " plus"), (", minus", " minus"), (", over", " over")):
        while a in t:
            t = t.replace(a, b)
    t = t.replace("equals, open", "equals open")
    t = CONC.sub(_concentration, t)
    t = re.sub(r",?\s*open bracket, [a-z]+(?:-[a-z]+)?(?: [A-H])?, close bracket(?=(?:,|\s)*(?:open bracket|$))", "", t)      # equation numbers (1a)
    t = re.sub(r"\s+,", ",", " ".join(t.split())).strip(" ,")
    return t or None


# ------------------------------------------------------------------ like a person
_AFTER_OP = {"equals", "plus", "minus", "over", "of", "times", "to", "from", "than", "is", "open", "approximately", "about", "by", "log", "sine", "cosine", "tangent", "logarithm"}
_POWER = {"squared", "cubed", "to"}
_OPS = {"equals", "plus", "minus", "over", "times", "is", "to", "squared", "cubed", "from", "divided"}


def plain(t):
    """The exact words made shorter, the way one says a short formula: pauses in place of brackets, "times" where nothing is printed."""
    t = t.replace("all over", "over")
    t = re.sub(r"([\w,]) E to the", lambda m: m.group(0) if m.group(1) == "," else m.group(1) + " times E to the", t)
    t = re.sub(r"(^|equals |plus |minus |over |of |times |bracket, )the fraction ", r"\1", t).replace("the fraction ", "times ")
    t = re.sub(r"\bsub ((?:zero|one|two|three|four|five|six|seven|eight|nine|ten|[A-Za-z]+)\b)", r"\1", t)
    w, out = t.replace(",", " , ").split(), []
    prev = lambda: next((q for q in reversed(out) if q != ","), "")
    operand = lambda: prev() and prev() not in _AFTER_OP
    k = 0
    while k < len(w):
        q = w[k]
        if q == "open" and w[k + 1:k + 2] == ["bracket"]:
            j = next((x for x in range(k + 2, len(w)) if w[x] in ("open", "close")), len(w))
            inner = w[k + 2:j]
            names = [x for x in inner if x != ","]
            of = operand() and w[j:j + 1] == ["close"] and len(names) > 1 and inner.count(",") == len(names) - 1 and all(len(x) == 1 or x in W.GREEK.values() for x in names)
            if operand():
                out += ["of"] if of else [",", "times"]             # E(l, n) is a function
            k += 2
            while w[k:k + 1] == [","]:
                k += 1
            continue
        if q == "close" and w[k + 1:k + 2] == ["bracket"]:
            k += 2
            while w[k:k + 1] == [","]:
                k += 1
            nx = w[k] if k < len(w) else ""
            out.append(",")
            if nx in _POWER:
                out.append("all")
            elif nx and nx not in _OPS and nx not in ("open", "close"):
                out.append("times")
            continue
        if q == "the" and operand() and prev() != "all":
            out.append("times")
        out.append(q)
        k += 1
    t = " ".join(out)
    t = re.sub(r"(?:\s*,)+", ",", t)
    t = re.sub(r"\b(over|equals|plus|minus|times|of),", r"\1", t)
    t = re.sub(r"(?:times )+times", "times", t)
    return t.strip(" ,")


def doubtful(t, equals):
    """True when the words cannot be right: better to say nothing than something wrong."""
    w = t.replace(",", " ").split()
    if not w or w[0] in ("equals", "over", "times", "plus") or w[-1] in ("equals", "over", "of", "plus", "minus", "times", "sub", "the"):
        return True
    if t.count("open bracket") != t.count("close bracket") or re.search(r"\bequals (?:equals|all|over)\b", t.replace(",", "")):
        return True
    if re.search(r"(?:\b[A-Z]\b ?){7}", t) or t.count("equal") < equals:
        return True
    return False


def parts(t):
    """An exact reading in pieces, for reading it slowly."""
    q = re.split(r",?\s+(?=(?:equals|all over|plus the|minus the|over the)\b)", t)
    out = []
    for x in (x.strip(" ,") for x in q):
        if out and re.search(r"\bfrom [\w ]{1,12}$", out[-1]):        # "from i equals one" stays together
            out[-1] += " " + x
        elif x:
            out.append(x)
    return out
