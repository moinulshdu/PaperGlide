"""Equations typed as LaTeX: read, measured, drawn on the screen and written into the PDF as sharp shapes. Works without the internet."""
from __future__ import annotations

import collections
import re
import xml.etree.ElementTree as ET

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QPainterPath, QPainterPathStroker, QTransform

PAD = 2.0
BASE = 40.0                                                      # size at which the shapes are made
KEEP = 300

# what the buttons insert: (shown, LaTeX, name); the selected text or the pointer goes to the first {}
SYMBOLS = (
    ("Structures", ((r"\frac{a}{b}", r"\frac{}{}", "Fraction"), ("x^{2}", "^{}", "Superscript"), ("x_{i}", "_{}", "Subscript"), (r"\sqrt{x}", r"\sqrt{}", "Square root"), (r"\sqrt[n]{x}", r"\sqrt[n]{}", "Root"),
                    (r"\int_a^b", r"\int_{}^{} \, dx", "Integral"), (r"\sum_i^n", r"\sum_{}^{}", "Sum"), (r"\left(x\right)", r"\left({}\right)", "Brackets that grow"), (r"\bar{x}", r"\bar{}", "Bar"),
                    (r"\vec{x}", r"\vec{}", "Vector"), (r"\hat{x}", r"\hat{}", "Hat"), (r"\frac{\partial f}{\partial x}", r"\frac{\partial {}}{\partial x}", "Partial derivative"),
                    (r"\begin{pmatrix}a&b\\c&d\end{pmatrix}", r"\begin{pmatrix} {} & b \\ c & d \end{pmatrix}", "Matrix"), (r"\begin{cases}a\\b\end{cases}", r"\begin{cases} {} & x>0 \\ 0 & x \le 0 \end{cases}", "Cases"),
                    (r"\mathrm{abc}", r"\mathrm{}", "Upright letters, for units and names"))),
    ("Greek", tuple(("\\" + k, "\\" + k + " ", k) for k in "alpha beta gamma delta epsilon varepsilon zeta eta theta kappa lambda mu nu xi pi rho sigma tau phi varphi chi psi omega Gamma Delta Theta Lambda Sigma Phi Psi Omega".split())),
    ("Signs", tuple((k, k + " ", n) for k, n in ((r"\pm", "Plus or minus"), (r"\times", "Times"), (r"\cdot", "Dot"), (r"\approx", "About equal"), (r"\neq", "Not equal"), (r"\equiv", "Identical"), (r"\leq", "Less or equal"),
              (r"\geq", "Greater or equal"), (r"\ll", "Much less"), (r"\gg", "Much greater"), (r"\propto", "Proportional"), (r"\sim", "Similar"), (r"\infty", "Infinity"), (r"\partial", "Partial"), (r"\nabla", "Nabla"),
              (r"\hbar", "h bar"), (r"\int", "Integral"), (r"\oint", "Closed integral"), (r"\sum", "Sum"), (r"\prod", "Product"), (r"\rightarrow", "Arrow"), (r"\leftrightarrow", "Double arrow"), (r"\Rightarrow", "Implies"),
              (r"\in", "Element of"), (r"\langle", "Left angle bracket"), (r"\rangle", "Right angle bracket"), (r"\degree", "Degree"), (r"\angstrom", "\u00c5ngstr\u00f6m")))),
    ("Chemistry", ((r"\ce{H2O}", r"\ce{}", "Formula or reaction, for example \\ce{CdSe + 2 OA- <=> X}"), (r"\ce{->}", " -> ", "Reaction arrow, inside \\ce{}"), (r"\ce{<=>}", " <=> ", "Equilibrium, inside \\ce{}"),
                   (r"\ce{->[\Delta]}", " ->[{}] ", "Arrow with text above, inside \\ce{}"), (r"\ce{Cd^2+}", "^{}", "Charge, for example Cd^2+"), (r"\ce{^{14}C}", "^{}", "Isotope, for example ^{14}C"),
                   (r"\Delta H", r"\Delta H ", "Enthalpy"), (r"\Delta G", r"\Delta G ", "Free energy"), (r"K_\mathrm{eq}", r"K_\mathrm{eq} ", "Equilibrium constant"), (r"\mathrm{pH}", r"\mathrm{pH} ", "pH"))),
)
_MORE = {r"\AA": "\u00c5", r"\angstrom": "\u00c5", r"\degree": r"{}^{\circ}", r"\celsius": r"{}^{\circ}\mathrm{C}", r"\dd": r"\mathrm{d}", r"\ohm": r"\Omega", r"\micro": r"\mu", r"\dfrac": r"\frac", r"\tfrac": r"\frac", r"\lt": "<", r"\gt": ">"}


class NotReady(ValueError):
    """The equation cannot be drawn yet; the text says why."""


# ------------------------------------------------------------------ \ce{...}
_ARROWS = {"<=>>": r"\rightleftharpoons", "<<=>": r"\rightleftharpoons", "<=>": r"\rightleftharpoons", "<->": r"\leftrightarrow", "->": r"\longrightarrow", "<-": r"\longleftarrow"}


def _group(s, i, a="{", b="}"):
    """s[i] is an opening bracket -> (what is inside, the place after its end)"""
    n = 0
    for k in range(i, len(s)):
        n += (s[k] == a) - (s[k] == b)
        if n == 0:
            return s[i + 1:k], k + 1
    raise NotReady("A bracket is still open.")


def chemistry(s):
    """The inside of \\ce{...} as ordinary LaTeX: formulas, charges, isotopes, coefficients, states and arrows."""
    out, i, n = [], 0, len(s)
    bare = solid = False                                         # directly after an element, a digit or a bracket
    while i < n:
        c = s[i]
        if c in "v^" and (i == 0 or s[i - 1] == " ") and (i + 1 == n or s[i + 1] == " "):                           # a solid falls down, a gas goes up
            out.append(r"\downarrow " if c == "v" else r"\uparrow ")
            i, solid = i + 1, False
            continue
        a = next((k for k in _ARROWS if s.startswith(k, i)), None)
        if a:
            i += len(a)
            text = []
            while i < n and s[i] == "[" and len(text) < 2:
                t, i = _group(s, i, "[", "]")
                text.append(chemistry(t))
            r = _ARROWS[a]
            if text and text[0]:
                r = r"\overset{%s}{%s}" % (text[0], r)
            if len(text) > 1 and text[1]:
                r = r"\underset{%s}{%s}" % (text[1], r)
            out.append(r" \;%s\; " % r)
            solid = False
        elif c == "$":
            k = s.find("$", i + 1)
            if k < 0:
                raise NotReady("A $ is still open.")
            out.append(s[i + 1:k] + (r"\," if s[k + 1:k + 2] == " " else ""))
            i, solid = k + 1, True
        elif c == "\\":
            m = re.match(r"\\([A-Za-z]+|.)\s*", s[i:])
            if not m:
                raise NotReady("Type a command after \\.")
            i += m.end()
            t = m.group(0).rstrip()
            while i < n and s[i] == "{":                         # what belongs to a command is ordinary LaTeX
                q, i = _group(s, i)
                t += "{%s}" % q
            out.append(t + " ")
            solid = True
        elif c in "^_":
            i += 1
            if i >= n:
                raise NotReady("Type something after %s." % c)
            if s[i] == "{":
                t, i = _group(s, i)
            else:
                m = re.match(r"\d*[+\-\u2212]|\d+|.", s[i:])
                t, i = m.group(0), i + m.end()
            out.append(("" if solid or bare else "{}") + "%s{\\mathrm{%s}}" % (c, t.replace("-", "{-}").replace("\u2212", "{-}")))
            bare = not solid                                     # ^{14}_{6}C: both before the element
            continue
        elif c.isdigit():
            m = re.match(r"\d+(?:[./]\d+)?", s[i:])
            t = m.group(0)
            if solid:
                t = re.match(r"\d+", t).group(0)
                out.append("_{%s}" % t)
            else:                                                # how many of them
                f = re.fullmatch(r"(\d+)/(\d+)", t)
                out.append((r"\frac{%s}{%s}" % f.groups() if f else t) + r"\,")
            i += len(t)
        elif c.isalpha():
            m = re.match(r"[^\W\d_]+", s[i:])
            out.append(r"\mathrm{%s}" % m.group(0))
            i, solid = i + m.end(), True
        elif c in "+-\u2212":
            nx = s[i + 1:i + 2]
            if solid and (not nx or nx in " )],+-" or nx == "\\"):   # OA-, Na+: a charge
                m = re.match(r"[+\-\u2212]+", s[i:])
                out.append("^{%s}" % "".join("+" if q == "+" else "{-}" for q in m.group(0)))
                i += m.end()
            elif solid and c != "+" and nx.strip():              # CH3-CH3: a bond
                out.append(r"\text{-}")
                i, solid = i + 1, False
            else:
                out.append(" + " if c == "+" else " - ")
                i, solid = i + 1, False
        elif c in "([":
            m = re.match(r"\((?:s|l|g|aq|solv|cr|am)\)", s[i:])
            if m and solid:                                      # the state of matter
                out.append(r"\mathrm{(%s)}" % m.group(0)[1:-1])
                i, solid = i + m.end(), True
            else:
                out.append(c)
                i, solid = i + 1, False
        elif c in ")]":
            out.append(c)
            i, solid = i + 1, True
        elif c == "{":
            t, i = _group(s, i)
            out.append("{%s}" % chemistry(t))
            solid = True
        elif c in "=#":
            out.append("{=}" if c == "=" else r"{\equiv}")
            i, solid = i + 1, False
        elif c in ".*\u00b7":
            out.append(r"\cdot ")
            i, solid = i + 1, False
        elif c.isspace():
            i, solid = i + 1, False
        else:
            out.append(c)
            i, solid = i + 1, False
        bare = False
    return "".join(out)


def plain(tex):
    """What a person may type, as the LaTeX that the engine reads."""
    t = tex.strip()
    for a, b in (("$$", "$$"), (r"\[", r"\]"), (r"\(", r"\)"), ("$", "$")):
        if t.startswith(a) and t.endswith(b) and len(t) >= len(a) + len(b):
            t = t[len(a):-len(b)].strip()
            break
    for a in ("equation", "displaymath", "equation*"):
        m = re.fullmatch(r"\\begin\{%s\}(.*)\\end\{%s\}" % (re.escape(a), re.escape(a)), t, re.S)
        t = m.group(1).strip() if m else t
    t = re.sub(r"(?<!\\)%.*", "", t)
    out, i = [], 0
    while True:
        k = t.find(r"\ce{", i)
        if k < 0:
            break
        out.append(t[i:k])
        s, i = _group(t, k + 3)
        out.append("{%s}" % chemistry(s))
    t = "".join(out) + t[i:]
    return re.sub(r"\\[A-Za-z]+", lambda m: _MORE[m.group(0)] + " " if m.group(0) in _MORE else m.group(0), t)


# ------------------------------------------------------------------ shapes
Shape = collections.namedtuple("Shape", "cmds color")            # cmds: ("M", x, y), ("L", ..), ("C", 6 numbers), ("Z",)
Eq = collections.namedtuple("Eq", "w h shapes")                  # at size BASE, y downwards, from the upper left corner
_known = collections.OrderedDict()
_NUM = re.compile(r"[MLQCZHV]|-?\d*\.?\d+(?:e-?\d+)?")


def _path(d, tr):
    t, i, out, op = _NUM.findall(d), 0, [], "M"
    x = y = 0.0

    def pt(a, b):
        return tr[0] * a + tr[2] * b + tr[4], tr[1] * a + tr[3] * b + tr[5]
    need = dict(M=2, L=2, Q=4, C=6, H=1, V=1)
    while i < len(t):
        if t[i].isalpha():
            op = t[i]
            i += 1
            if op == "Z":
                out.append(("Z",))
                continue
        v = [float(q) for q in t[i:i + need[op]]]
        i += need[op]
        if op == "Q":                                            # PDF knows only curves with two control points
            (cx, cy), (nx, ny) = v[:2], v[2:]
            out.append(("C", *pt(x + 2 / 3 * (cx - x), y + 2 / 3 * (cy - y)), *pt(nx + 2 / 3 * (cx - nx), ny + 2 / 3 * (cy - ny)), *pt(nx, ny)))
            x, y = nx, ny
        elif op == "C":
            out.append(("C", *pt(*v[:2]), *pt(*v[2:4]), *pt(*v[4:])))
            x, y = v[4:]
        else:
            x, y = (v[0], y) if op == "H" else (x, v[0]) if op == "V" else v
            out.append(("M" if op == "M" else "L", *pt(x, y)))
            op = "L" if op == "M" else op
    return tuple(out)


def _color(c):
    if not c or c in ("black", "currentColor", "none"):
        return ""
    q = QColor(c)
    return q.name() if q.isValid() and q.name() != "#000000" else ""


def _shapes(e, tr, out):
    for q in e:
        tag = q.tag.rsplit("}", 1)[-1]
        t = tr
        for name, v in re.findall(r"(\w+)\(([^)]*)\)", q.get("transform", "")):
            v = [float(x) for x in re.split(r"[ ,]+", v.strip())]
            m = {"translate": lambda: (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0), "scale": lambda: (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0), "matrix": lambda: tuple(v)}.get(name)
            if m:
                m = m()
                t = (t[0] * m[0] + t[2] * m[1], t[1] * m[0] + t[3] * m[1], t[0] * m[2] + t[2] * m[3], t[1] * m[2] + t[3] * m[3], t[0] * m[4] + t[2] * m[5] + t[4], t[1] * m[4] + t[3] * m[5] + t[5])
        if tag == "g" or tag == "svg":
            _shapes(q, t, out)
        elif tag == "path" and q.get("fill") != "none":
            out.append(Shape(_path(q.get("d", ""), t), _color(q.get("fill"))))
        elif tag in ("rect", "path", "line", "polyline"):
            g = lambda k, d=0.0: float(re.sub(r"[a-z%]+$", "", q.get(k, "") or str(d)))
            if tag == "rect":
                x, y, w, h = g("x"), g("y"), g("width"), g("height")
                d = "M %r %r L %r %r L %r %r L %r %r Z" % (x, y, x + w, y, x + w, y + h, x, y + h)
                if q.get("fill", "black") != "none":
                    out.append(Shape(_path(d, t), _color(q.get("fill"))))
            elif tag == "line":
                d = "M %r %r L %r %r" % (g("x1"), g("y1"), g("x2"), g("y2"))
            else:
                d = q.get("d") or "M " + (q.get("points") or "")
            s = q.get("stroke", "none" if q.get("fill", "black") != "none" else "black")
            if s != "none" and g("stroke-width", 1):             # a line becomes a thin shape
                k = QPainterPathStroker()
                k.setWidth(g("stroke-width", 1) * abs(t[0]))
                o, c = k.createStroke(_qpath(_path(d, t))).simplified(), []
                j = 0
                while j < o.elementCount():
                    a = o.elementAt(j)
                    if a.type == QPainterPath.ElementType.CurveToElement:
                        u, w_ = o.elementAt(j + 1), o.elementAt(j + 2)
                        c.append(("C", a.x, a.y, u.x, u.y, w_.x, w_.y))
                        j += 3
                        continue
                    c.append(("M" if a.type == QPainterPath.ElementType.MoveToElement else "L", a.x, a.y))
                    j += 1
                out.append(Shape(tuple(c) + (("Z",),), _color(s)))


def _qpath(cmds):
    p = QPainterPath()
    from PySide6.QtCore import Qt
    p.setFillRule(Qt.FillRule.WindingFill)
    for c in cmds:
        if c[0] == "M":
            p.moveTo(c[1], c[2])
        elif c[0] == "L":
            p.lineTo(c[1], c[2])
        elif c[0] == "C":
            p.cubicTo(*c[1:])
        else:
            p.closeSubpath()
    return p


def available():
    import importlib.util
    return all(importlib.util.find_spec(n) for n in ("ziamath", "ziafont", "latex2mathml"))


def _open(t):
    """What is still open or missing, or nothing."""
    n = 0
    for k, c in enumerate(t):
        if c in "{}" and (k == 0 or t[k - 1] != "\\"):
            n += 1 if c == "{" else -1
            if n < 0:
                return "There is a } without a {."
    if n:
        return "%d closing } missing." % n if n > 1 else "A closing } is missing."
    if len(re.findall(r"\\left(?![a-zA-Z])", t)) != len(re.findall(r"\\right(?![a-zA-Z])", t)):
        return "Every \\left needs a \\right."
    if t.count(r"\begin") != t.count(r"\end"):
        return "Every \\begin needs an \\end."
    if t.endswith("\\") and not t.endswith("\\\\"):
        return "Type a command after \\."
    return ""


def _why(t, ex):
    """A sentence that helps, from what the person typed."""
    k = type(ex).__name__
    if "Superscript" in k or "Subscript" in k:
        return "There are two exponents or two indices in a row. Put them in {}."
    if "Denominator" in k or "Numerator" in k or "Token" in k:
        return "Something is still missing, for example the second {} of a fraction."
    if "&" in t and r"\begin" not in t:
        return "& is only for matrices and cases. For the sign itself, type \\&."
    return "This cannot be read as an equation yet."


def _mathml(t, convert):
    """LaTeX as a tree of MathML, with the small corrections that the drawing engine needs."""
    t = re.sub(r"\\tag\{([^{}]*)\}", r"\\qquad (\1)", t)
    t = re.sub(r"\\mathrm\{", r"\\mathrm {", t).replace("||", "\u2016")
    for a, b in (("{aligned}", "{align*}"), ("{align}", "{align*}"), ("{split}", "{align*}"), ("{gathered}", "{align*}"), ("{gather}", "{align*}")):
        t = t.replace("\\begin" + a, "\\begin" + b).replace("\\end" + a, "\\end" + b)
    while True:
        k = t.find("\\binom")
        if k < 0:
            break
        try:
            i = t.index("{", k)
            a, i = _group(t, i)
            b, i = _group(t, t.index("{", i))
        except ValueError:
            raise NotReady("\\binom needs two parts: \\binom{n}{k}") from None
        t = t[:k] + "\\left( {%s \\atop %s} \\right)" % (a, b) + t[i:]
    m = convert(t, display="block")
    x = re.search(r"\\[A-Za-z]+", m)
    if x:
        raise NotReady("%s is not known here." % x.group(0))
    m = re.sub(r">&#x0219([13]);", r' stretchy="false">&#x0219\1;', m)          # plain arrows do not grow
    m = re.sub(r"<mi>&#x027E([89]);", r'<mi stretchy="false">&#x027E\1;', m)
    m = m.replace('<mo stretchy="false">&#x0005E;', '<mo stretchy="false">&#710;').replace("<mo>&#x0005E;", "<mo>&#x00302;").replace("<mo>&#x0007E;", "<mo>&#x00303;")
    m = m.replace('columnspacing="0em 2em"', 'columnspacing="0em 0.3em"')
    return ET.fromstring(m)


def make(tex):
    """The shapes of an equation. Raises NotReady with a sentence for the person."""
    e = _known.get(tex)
    if e is not None:
        _known.move_to_end(tex)
        return e
    if not tex.strip():
        raise NotReady("Type an equation, for example E = \\frac{hc}{\\lambda}")
    if len(tex) > 4000:
        raise NotReady("This equation is too long.")
    try:
        t = _open(tex.strip())
        if t:
            raise NotReady(t)
        t = plain(tex)
        if not t:
            raise NotReady("Type an equation.")
        import ziamath
        from latex2mathml.converter import convert
        ziamath.config.svg2 = False
        root = ET.fromstring(ziamath.Math(_mathml(t, convert), size=BASE).svg())
        x, y, w, h = [float(v) for v in root.get("viewBox").split()]
        out = []
        _shapes(root, (1, 0, 0, 1, -x, -y), out)
    except NotReady:
        raise
    except ImportError as ex:
        raise NotReady("The part that draws equations is missing. Open Help \u203a Python Packages and install ziamath.") from ex
    except RecursionError as ex:
        raise NotReady("This equation has too many brackets inside each other.") from ex
    except Exception as ex:                                      # the engine has many kinds of errors for unfinished input
        raise NotReady(_why(tex.strip(), ex)) from ex
    if not out:
        raise NotReady("There is nothing to draw yet.")
    r = QRectF()
    for s in out:
        r = r.united(_qpath(s.cmds).boundingRect())
    tr = lambda c: (c[0], *(v - (r.x() if k % 2 == 0 else r.y()) for k, v in enumerate(c[1:])))
    e = _known[tex] = Eq(max(1.0, r.width()), max(1.0, r.height()), tuple(Shape(tuple(tr(c) for c in s.cmds), s.color) for s in out))
    while len(_known) > KEEP:
        _known.popitem(last=False)
    return e


def size_of(tex, size):
    """Width and height of its box in points."""
    e = make(tex)
    return e.w * size / BASE + 2 * PAD, e.h * size / BASE + 2 * PAD


def fitted(a, **kw):
    """The box after a change; its middle left stays where it is."""
    b = dict(a, **kw)
    w, h = size_of(b["tex"], b["size"])
    x0, y0, _, y1 = b["rect"]
    m = (y0 + y1) / 2
    return (float(x0), float(m - h / 2), float(x0 + w), float(m + h / 2))


def size_in(a, rect):
    """The letter size that fills another box."""
    e = make(a["tex"])
    return max(2.0, min(300.0, min((rect[2] - rect[0] - 2 * PAD) / e.w, (rect[3] - rect[1] - 2 * PAD) / e.h) * BASE))


def draw(p, tex, size, at: QPointF, z, color, fill=""):
    """Draws at (upper left corner of the box) with z pixels per point."""
    try:
        e = make(tex)
    except NotReady:
        return
    k = size / BASE * z
    if fill:
        p.fillRect(QRectF(at.x(), at.y(), e.w * k + 2 * PAD * z, e.h * k + 2 * PAD * z), QColor(fill))
    t = QTransform(k, 0, 0, k, at.x() + PAD * z, at.y() + PAD * z)
    for s in e.shapes:
        p.fillPath(t.map(_qpath(s.cmds)), QColor(s.color or color))


def pdf_ops(a, W, H):
    """Drawing operators in a box W x H with y upwards."""
    e = make(a["tex"])
    k = a["size"] / BASE
    rgb = lambda c: " ".join("%.4f" % (int(c[i:i + 2], 16) / 255) for i in (1, 3, 5)) + " rg"
    out = []
    if a.get("fill"):
        out += [rgb(a["fill"]), "0 0 %.3f %.3f re f" % (W, H)]
    xy = lambda v: " ".join("%.3f %.3f" % (PAD + v[i] * k, H - PAD - v[i + 1] * k) for i in range(0, len(v), 2))
    for s in e.shapes:
        out.append(rgb(s.color or a["color"]))
        out.append("\n".join("h" if c[0] == "Z" else xy(c[1:]) + {"M": " m", "L": " l", "C": " c"}[c[0]] for c in s.cmds) + " f")
    return out
