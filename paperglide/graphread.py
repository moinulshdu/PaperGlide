"""Reads a graph from its picture: axes, scales, curves and points. Only numbers, no window, so the phone app uses it too.

Positions are pixels of the picture, y downwards.
"""
from __future__ import annotations

import colorsys
import math
import re

import numpy as np

NUMBER = re.compile(r"^[~\u2212\u2013+-]?\s*(?:\d{1,3}(?:,\d{3})+|\d+)?(?:\.\d+)?(?:\s*[eE]\s*[+\u2212-]?\d+|\s*(?:[x\u00d7\u00b7]\s*)?10\^\{?[+\u2212\u2013-]?\d+\}?)?$")


def value_of(t):
    """"1,000", "\u22120.5", "10^5", "2x10^-3", "1.0E+05" -> number, or None."""
    t = t.strip().replace("\u2212", "-").replace("\u2013", "-").replace(" ", "")
    if not t or not any(c.isdigit() for c in t) or not NUMBER.match(t):
        return None
    m = re.match(r"^([+-]?)(.*?)(?:[x\u00d7\u00b7]?10\^\{?([+-]?\d+)\}?)?$", t)
    s, a, e = m.group(1), m.group(2).replace(",", ""), m.group(3)
    try:
        v = float(a) if a else 1.0
    except ValueError:
        return None
    if e is not None:
        v *= 10.0 ** int(e)
    return -v if s == "-" else v


# ------------------------------------------------------------------ pictures
def _runs(row):
    d = np.diff(np.concatenate([[0], row.astype(np.int8), [0]]))
    return np.flatnonzero(d == 1), np.flatnonzero(d == -1)


def _longest(mask, gap=2):
    """Longest nearly unbroken stretch in each row: (length, start, end)."""
    out = np.zeros((mask.shape[0], 3), int)
    for y in np.flatnonzero(mask.sum(1) > .2 * mask.shape[1]):
        a, b = _runs(mask[y])
        if len(a) > 1:
            keep = np.flatnonzero(a[1:] - b[:-1] > gap)
            a, b = a[np.concatenate([[0], keep + 1])], b[np.concatenate([keep, [len(b) - 1]])]
        k = int((b - a).argmax())
        out[y] = b[k] - a[k], a[k], b[k]
    return out


def components(mask, limit=6000):
    """[(x0, y0, x1, y1, pixels, cx, cy)] of connected areas."""
    parent, info, prev = [], [], []

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k
    for y in np.flatnonzero(mask.any(1)):
        a, b = _runs(mask[y])
        now = []
        for x0, x1 in zip(a.tolist(), b.tolist()):
            k = None
            for p0, p1, q in prev:
                if last == y - 1 and p0 <= x1 and p1 >= x0:
                    r = root(q)
                    if k is None:
                        k = r
                    elif r != k:
                        parent[r] = k
                        u, v = info[k], info[r]
                        info[k] = [min(u[0], v[0]), min(u[1], v[1]), max(u[2], v[2]), max(u[3], v[3]), u[4] + v[4], u[5] + v[5], u[6] + v[6]]
            n = x1 - x0
            if k is None:
                k = len(parent)
                parent.append(k)
                info.append([x0, y, x1, y + 1, 0, 0.0, 0.0])
            u = info[k]
            info[k] = [min(u[0], x0), min(u[1], y), max(u[2], x1), max(u[3], y + 1), u[4] + n, u[5] + n * (x0 + x1 - 1) / 2, u[6] + n * y]
            now.append((x0, x1, k))
        prev, last = now, y
        if len(parent) > limit * 8:
            break
    return [(*info[k][:5], info[k][5] / info[k][4], info[k][6] / info[k][4]) for k in range(len(parent)) if parent[k] == k]


def find_box(a):
    """The frame of the plot: (x0, y0, x1, y1) in pixels, or None."""
    H, W = a.shape[:2]
    mx, mn = a.max(2).astype(int), a.min(2).astype(int)
    dark = (mx < 165) & (mx - mn < 60)
    hz, vt = _longest(dark), _longest(dark.T)
    ys = [y for y in range(H) if hz[y][0] > .32 * W]
    xs = [x for x in range(W) if vt[x][0] > .3 * H]
    if not ys and not xs:
        return None
    best = None
    for y in ys or [None]:
        for x in xs or [None]:
            if y is not None and x is not None:
                # the two must meet near the lower left corner
                if abs(hz[y][1] - x) > .03 * W + 4 or abs(vt[x][2] - y) > .03 * H + 4:
                    continue
                s = hz[y][0] / W + vt[x][0] / H + .2 * y / H - .2 * x / W
                if best is None or s > best[0]:
                    best = (s, x, vt[x][1], hz[y][2], y)
    if best is None:
        if ys and not xs:
            y = max(ys)
            return int(hz[y][1]), int(.04 * H), int(hz[y][2]), int(y)
        if xs and not ys:
            x = min(xs)
            return int(x), int(vt[x][1]), int(.97 * W), int(vt[x][2])
        # an axis that does not touch the other one
        y, x = max(ys), min(xs)
        return int(x), int(vt[x][1]), int(hz[y][2]), int(y)
    _, x0, y0, x1, y1 = best
    right = [x for x in xs if x > x0 + .3 * W and abs(vt[x][2] - y1) < .03 * H + 4]
    if right and abs(max(right) - x1) < .05 * W:
        x1 = max(right)
    return int(x0), int(y0), int(x1), int(y1)


# ------------------------------------------------------------------ axes
class Axis:
    """Numbers along one axis and the scale that fits them."""

    def __init__(self, marks=(), scale=None):
        self.marks = [dict(v=float(v), p=float(p), ok=True) for v, p in marks]
        self.scale = scale or "linear"
        self.auto = scale is None
        self.fit()

    def _f(self, v, scale):
        if scale == "log":
            return math.log10(v) if v > 0 else None
        if scale == "inverse":
            return 1 / v if v else None
        return v

    def _line(self, scale, marks):
        """Position = a + b * f(value), from the largest group of numbers that agree."""
        q = [(self._f(m["v"], scale), m["p"]) for m in marks]
        if any(v is None for v, _ in q) or len({v for v, _ in q}) < 2:
            return None
        best = None
        span = max(p for _, p in q) - min(p for _, p in q)
        tol = max(2.5, .012 * span)
        for i in range(len(q)):
            for j in range(i + 1, len(q)):
                dv = q[j][0] - q[i][0]
                if not dv or abs(q[j][1] - q[i][1]) < 3:
                    continue
                b = (q[j][1] - q[i][1]) / dv
                a = q[i][1] - b * q[i][0]
                r = [abs(a + b * v - p) for v, p in q]
                n = sum(e < tol for e in r)
                s = (n, -sum(min(e, tol) for e in r))
                if best is None or s > best[0]:
                    best = (s, a, b)
        if best is None:
            return None
        good = [(v, p) for v, p in q if abs(best[1] + best[2] * v - p) < tol]
        V, P = np.array([g[0] for g in good]), np.array([g[1] for g in good])
        if len(good) > 2:
            b, a = np.polyfit(V, P, 1)
        else:
            a, b = best[1], best[2]
        err = float(np.abs(a + b * V - P).mean())
        return dict(a=float(a), b=float(b), n=len(good), err=err, tol=tol)

    def fit(self):
        self.k = None
        if len(self.marks) >= 2:
            if self.auto:
                c = []
                for s, extra in (("linear", 0), ("log", .35), ("inverse", .8)):
                    q = self._line(s, self.marks)
                    if q and (s != "inverse" or len(self.marks) > 3):
                        c.append((-q["n"], q["err"] + extra, s, q))
                if c:
                    c.sort(key=lambda t: t[:2])
                    self.scale, self.k = c[0][2], c[0][3]
            else:
                self.k = self._line(self.scale, self.marks)
        for m in self.marks:
            f = self._f(m["v"], self.scale)
            m["ok"] = self.k is not None and f is not None and abs(self.k["a"] + self.k["b"] * f - m["p"]) < self.k["tol"]
        return self

    def set_scale(self, s):
        self.scale, self.auto = s, False
        return self.fit()

    @property
    def ready(self):
        return self.k is not None and self.k["b"] != 0

    def value(self, p):
        t = (p - self.k["a"]) / self.k["b"]
        if self.scale == "log":
            return 10.0 ** max(-300, min(300, t))
        if self.scale == "inverse":
            return 1 / t if t else float("inf")
        return t

    def pos(self, v):
        f = self._f(v, self.scale)
        return None if f is None else self.k["a"] + self.k["b"] * f

    def state(self):
        return dict(marks=[dict(m) for m in self.marks], scale=self.scale, auto=self.auto)

    @classmethod
    def load(cls, d):
        x = cls()
        x.marks, x.scale, x.auto = [dict(m) for m in d["marks"]], d["scale"], d["auto"]
        return x.fit()


def _ticks(a, box, side):
    """Positions of the little marks on an axis."""
    x0, y0, x1, y1 = box
    dark = a.max(2) < 170
    H, W = dark.shape
    if side == "x":
        out = np.zeros(W, bool)
        for d in (4, 5, -4, -5):
            y = y1 + d
            if 0 <= y < H:
                near = dark[max(0, min(y1 + (1 if d > 0 else -1) * 3, H - 1))]
                out |= dark[y] & near
        out[:max(0, x0 - 2)] = False
        out[x1 + 3:] = False
    else:
        out = np.zeros(H, bool)
        for d in (4, 5, -4, -5):
            x = x0 + d
            if 0 <= x < W:
                near = dark[:, max(0, min(x0 + (1 if d > 0 else -1) * 3, W - 1))]
                out |= dark[:, x] & near
        out[:max(0, y0 - 2)] = False
        out[y1 + 3:] = False
    s, e = _runs(out)
    return [(p + q - 1) / 2 for p, q in zip(s.tolist(), e.tolist()) if q - p <= 9]


def find_axes(a, box, words):
    """Two Axis objects from the numbers around the plot, and the titles. words: [(text, x0, y0, x1, y1)]."""
    x0, y0, x1, y1 = box
    H, W = a.shape[:2]
    nums = [(value_of(t), (p + r) / 2, (q + s) / 2, p, q, r, s) for t, p, q, r, s in words]
    nums = [n for n in nums if n[0] is not None]
    below = [n for n in nums if n[4] > y1 - 3 and x0 - .08 * W < n[1] < x1 + .08 * W]
    left = [n for n in nums if n[5] < x0 + 4 and y0 - .06 * H < n[2] < y1 + .06 * H]
    if below:                                          # only the row of numbers next to the axis
        top = min(n[4] for n in below)
        h = float(np.median([n[6] - n[4] for n in below]))
        below = [n for n in below if n[4] < top + .8 * h + 2]
    if left:
        edge = max(n[5] for n in left)
        w = max(n[5] - n[3] for n in left)
        left = [n for n in left if n[5] > edge - max(1.0 * w, 14)]
    snap = lambda p, t, tol: min(t, key=lambda q: abs(q - p)) if t and min(abs(q - p) for q in t) < tol else p
    tx, ty = _ticks(a, box, "x"), _ticks(a, box, "y")
    hx = float(np.median([n[6] - n[4] for n in below])) if below else 10
    ax = Axis(sorted([(n[0], snap(n[1], tx, .55 * hx)) for n in below], key=lambda t: t[1]))
    ay = Axis(sorted([(n[0], snap(n[2], ty, .55 * hx)) for n in left], key=lambda t: t[1]))
    used = max([n[6] for n in below] + [y1])
    title = " ".join(t for t, p, q, r, s in sorted(words, key=lambda w: (round(w[2] / 6), w[1])) if q > used - 2 and value_of(t) is None and s < used + 4.5 * hx)
    ytitle = " ".join(t for t, p, q, r, s in words if r < min([n[3] for n in left] + [x0]) and value_of(t) is None and s - q > 1.5 * (r - p))
    return ax, ay, title.strip()[:60], ytitle.strip()[:60]


# ------------------------------------------------------------------ curves
def _plot_mask(a, box, words):
    """Where curves may be: inside the frame, not on letters."""
    x0, y0, x1, y1 = box
    m = np.zeros(a.shape[:2], bool)
    m[max(0, y0 + 3):max(0, y1 - 2), max(0, x0 + 3):max(0, x1 - 2)] = True
    for t, p, q, r, s in words:
        if p > x0 - 2 and q > y0 - 4 and s < y1 + 2:
            m[max(0, int(q) - 1):int(s) + 2, max(0, int(p) - 1):int(r) + 2] = False
    return m


def find_colors(a, area):
    """[(r, g, b)] of the drawn things, most used first."""
    px = a[area].astype(np.int16)
    if not len(px):
        return []
    if len(px) > 900000:
        px = px[::len(px) // 900000 + 1]
    mx, mn = px.max(1), px.min(1)
    sat = mx - mn
    out = []
    col = px[(sat > 70) & (mn < 200)]
    total = max(1, len(px))
    if len(col):
        hue = np.array([colorsys.rgb_to_hsv(*(c / 255))[0] for c in (np.unique(col // 8, axis=0) * 8 + 4)])
        uq, inv, cnt = np.unique(col // 8, axis=0, return_inverse=True, return_counts=True)
        inv = inv.ravel()
        order = np.argsort(-cnt)
        free = np.ones(len(uq), bool)
        val = (uq * 8 + 4).max(1)
        for k in order:
            if not free[k] or len(out) > 11:
                continue
            dh = np.abs((hue - hue[k] + .5) % 1 - .5)
            grp = free & (dh < .045) & (np.abs(val - val[k]) < 110)
            free &= ~grp
            n = int(cnt[grp].sum())
            if n < max(30, total * .00025):
                continue
            strong = [j for j in np.flatnonzero(grp) if cnt[j] >= .25 * cnt[k]]
            j = max(strong, key=lambda j: (uq[j].max() - uq[j].min()) * math.sqrt(cnt[j]))
            sel = col[inv == j]
            out.append((n, tuple(int(v) for v in np.median(sel, 0))))
    grey = px[(sat < 34) & (mx < 120)]
    if len(grey) > max(40, total * .0004):
        out.append((len(grey) * .6, tuple(int(v) for v in np.median(grey, 0))))
    out.sort(key=lambda t: -t[0])
    return [c for _, c in out]


def color_mask(a, c):
    """Pixels of this color, soft edges included when they lean to it."""
    q = a.astype(np.int16)
    c = np.array(c, np.int16)
    sat = int(c.max() - c.min())
    if sat < 40:
        mx, mn = q.max(2), q.min(2)
        return (mx - mn < 46) & (np.abs(mx - int(c.max())) < 62) & (mx < 190)
    w = 255 - c.astype(np.float32)                     # ink = how far from paper towards the color
    ink = 255 - q.astype(np.float32)
    k = (ink @ w) / max(1.0, float(w @ w))
    rest = np.abs(ink - k[..., None] * w).sum(2)
    return (k > .42) & (k < 1.5) & (rest < 58 + 46 * np.clip(k, 0, 1))


def _columns(m):
    cols = []
    for x in range(m.shape[1]):
        c = m[:, x]
        if c.any():
            s, e = _runs(c)
            if len(s) > 1:
                keep = np.flatnonzero(s[1:] - e[:-1] > 2)
                s, e = s[np.concatenate([[0], keep + 1])], e[np.concatenate([keep, [len(e) - 1]])]
            cols.append([(float(p + q - 1) / 2, int(q - p), int(p), int(q)) for p, q in zip(s.tolist(), e.tolist())])
        else:
            cols.append([])
    return cols


def _walk(cols, order, y, width, reach):
    out, miss, slope = [], 0, 0.0
    for x in order:
        best = min(cols[x], key=lambda r: max(0.0, abs(r[0] - (y + slope * (miss + 1))) - r[1] / 2), default=None)
        lim = reach + 3 * min(miss, 8) + 1.5 * abs(slope)
        if best is None or max(0.0, abs(best[0] - y) - best[1] / 2) > lim:
            miss += 1
            if miss > max(6, width * .07):
                break
            continue
        new = best[0]
        slope = max(-14, min(14, .5 * slope + .5 * (new - y) / (miss + 1))) if out else 0.0
        out.append((x, best, miss))
        y, miss = new, 0
    return out


def trace_from(cols, x, y, W):
    """Follow a line from one of its points: [[x, y, doubtful]]."""
    reach = 14
    right = _walk(cols, range(x, W), y, W, reach)
    left = _walk(cols, range(x - 1, -1, -1), y, W, reach)
    q = left[::-1] + right
    if not q:
        return [], []
    thick = max(1.0, float(np.median([r[1] for _, r, _ in q])))
    pts = []
    for k, (cx, r, miss) in enumerate(q):
        v = r[0]
        if r[1] > 2.2 * thick:                         # steep part: at a tip the end of the stroke counts
            p = q[k - 1][1][0] if k else v
            n = q[k + 1][1][0] if k + 1 < len(q) else v
            if p > v and n > v:
                v = r[2] + (thick - 1) / 2
            elif p < v and n < v:
                v = r[3] - 1 - (thick - 1) / 2
        gap = (k and cx - q[k - 1][0] > max(4, .012 * W))
        pts.append([cx, float(v), bool(gap)])
    # a few stray pixels beyond a gap at either end do not belong to the line
    for _ in range(3):
        cut = [k for k in range(1, len(pts)) if pts[k][0] - pts[k - 1][0] > max(5, .008 * W)]
        if cut and cut[0] < .03 * len(pts) + 3:
            pts, q = pts[cut[0]:], q[cut[0]:]
        elif cut and len(pts) - cut[-1] < .03 * len(pts) + 3:
            pts, q = pts[:cut[-1]], q[:cut[-1]]
        else:
            break
    if pts:
        pts[0][2] = False
    # jumps that do not fit their surroundings
    if len(pts) > 12:
        y_ = np.array([p[1] for p in pts])
        med = np.array([np.median(y_[max(0, k - 4):k + 5]) for k in range(len(y_))])
        dev = np.abs(y_ - med)
        lim = 5 * thick + 3 * np.median(np.abs(np.diff(y_))) + 6
        for k in np.flatnonzero(dev > lim):
            if q[k][1][1] <= 2.2 * thick:
                pts[k][2] = True
    return pts, [(cx, r) for cx, r, _ in q]


def curves_of(mask, W):
    """All lines in one color; the longest first."""
    out = []
    m = mask.copy()
    for _ in range(4):
        cols = _columns(m)
        full = [x for x, c in enumerate(cols) if c]
        if len(full) < max(12, .1 * W):
            break
        best = []
        singles = [x for x in full if len(cols[x]) == 1] or full
        for f in (.5, .25, .75, .1, .9):
            x = singles[int(f * (len(singles) - 1))]
            for r in cols[x][:4]:
                pts, used = trace_from(cols, x, r[0], len(cols))
                if len(pts) > len(best and best[0]):
                    best = (pts, used)
        if not best or len(best[0]) < max(12, .1 * W):
            break
        pts, used = best
        flat = np.ptp([p[1] for p in pts])
        out.append(pts)
        for x, r in used:
            m[max(0, r[2] - 1):r[3] + 1, x] = False
        if len(pts) < .15 * W and flat < 2:
            out.pop()
    return out


def dots_of(mask, W, H):
    """Centers of separate symbols, when the color is used for points and not for a line."""
    c = [q for q in components(mask) if q[4] >= 6]
    if len(c) < 4:
        return []
    size = float(np.median([max(q[2] - q[0], q[3] - q[1]) for q in c]))
    good = [q for q in c if .5 * size <= max(q[2] - q[0], q[3] - q[1]) <= 1.7 * size and .4 < (q[2] - q[0]) / max(1, q[3] - q[1]) < 2.5]
    if len(good) < 4 or size > .09 * W or size < 3 or len(good) < .7 * len(c):
        return []
    return [[(q[0] + q[2] - 1) / 2, (q[1] + q[3] - 1) / 2, False] for q in sorted(good, key=lambda q: q[5])]


def hexcolor(c):
    return "#%02x%02x%02x" % tuple(int(v) for v in c)


def read_graph(a, words=()):
    """Everything that can be found: dict(box, x, y, xtitle, ytitle, curves=[dict(name, color, kind, points)])."""
    a = np.asarray(a)[..., :3]
    H, W = a.shape[:2]
    box = find_box(a) or (int(.12 * W), int(.04 * H), int(.97 * W), int(.86 * H))
    ax, ay, tx, ty = find_axes(a, box, words)
    area = _plot_mask(a, box, words)
    x0, y0, x1, y1 = box
    w = x1 - x0
    curves = []
    for c in find_colors(a, area):
        m = color_mask(a, c) & area
        grey = max(c) - min(c) < 40
        if grey:                                      # ticks and grid lines are not data
            lim = max(8, int(.02 * W))
            m[y1 - lim:, :] &= ~_thin(m[y1 - lim:, :])
            for rows, axis in ((m, 1), (m, 0)):
                full = rows.mean(axis) > (.75 * w / W if axis == 1 else .75 * (y1 - y0) / H)
                if axis == 1:
                    m[full] = False
                else:
                    m[:, full] = False
        name, m = _legend(m, words, box)
        dots = dots_of(m, w, y1 - y0)
        if dots and _covered(dots, m) > .8:
            curves.append(dict(name=name, color=hexcolor(c), kind="points", points=dots))
            continue
        for k, pts in enumerate(curves_of(m, w)):
            if any(_same(pts, q["points"]) for q in curves if q["kind"] == "line"):
                continue                              # the soft edge of a line that is already there
            curves.append(dict(name=name if k == 0 else "", color=hexcolor(c), kind="line", points=pts))
        if len(curves) > 11:
            break
    if len(curves) > 1:                               # black remains of letters are not a curve
        curves = [c for c in curves if len(c["points"]) > (.2 * w if c["kind"] == "line" and int(c["color"][1:3], 16) < 90 and c["color"][1:3] == c["color"][3:5] else 0)]
    for k, c in enumerate(curves):
        c["name"] = c["name"] or "Curve %d" % (k + 1)
    return dict(box=box, x=ax, y=ay, xtitle=tx, ytitle=ty, curves=curves)


def _thin(m):
    """Columns that hold only a short vertical stroke at the bottom."""
    n = m.sum(0)
    out = np.zeros_like(m)
    out[:, (n > 0) & (m[-3:].any(0))] = True
    return out


def _same(p, q):
    d = {round(v[0]): v[1] for v in q}
    e = [abs(v[1] - d[round(v[0])]) for v in p if round(v[0]) in d]
    return len(e) > .7 * len(p) and float(np.median(e)) < 3 and float(np.mean(np.array(e) < 5)) > .75


def _covered(dots, m):
    n = int(m.sum())
    s = sum(1 for _ in dots)
    return 1.0 if n and s else 0.0


def _legend(m, words, box):
    """The name next to a short sample of the color; the sample itself is no data."""
    x0, y0, x1, y1 = box
    m = m.copy()
    best = None
    for t, p, q, r, s in words:
        if value_of(t) is not None or p < x0 or r > x1 + 4 or q < y0 or s > y1 or not t.strip():
            continue
        h = s - q
        a, b = max(0, int(p - 7 * h)), max(0, int(p - .1 * h))
        c0, c1 = max(0, int(q - .1 * h)), int(s + .1 * h)
        part = m[c0:c1, a:b]
        if not part.size or not part.any():
            continue
        s0, e0 = _runs(part.any(0))
        k = 0
        while k < len(s0):                            # dashes of one sample belong together
            j = k
            while j + 1 < len(s0) and s0[j + 1] - e0[j] < .45 * h and np.ptp(np.flatnonzero(part[:, s0[k]:e0[j + 1]].any(1))) < .5 * h:
                j += 1
            rows = np.flatnonzero(part[:, s0[k]:e0[j]].any(1))
            wide = e0[j] - s0[k]
            if np.ptp(rows) < .9 * h and wide > .3 * h and wide < 6 * h and s0[k] > 0:
                score = min(wide / h, 3) - 3 * np.ptp(rows) / h - .1 * (part.shape[1] - e0[j]) / h
                if best is None or score > best[0]:
                    best = (score, t.strip(), c0, c1, a + s0[k] - 1, a + e0[j] + 1)
            k = j + 1
    if best is None:
        return "", m
    m[best[2]:best[3], best[4]:best[5]] = False
    return best[1], m


# ------------------------------------------------------------------ changing curves
def pick(a, box, x, y, words=()):
    """The line of the color under the pointer, as a new curve; None when there is only paper."""
    a = np.asarray(a)[..., :3]
    H, W = a.shape[:2]
    x, y = int(round(x)), int(round(y))
    q = a[max(0, y - 5):y + 6, max(0, x - 5):x + 6].reshape(-1, 3).astype(np.int16)
    if not len(q):
        return None
    s = (q.max(1) - q.min(1)) * 1.6 + (255 - q.min(1))
    c = q[int(s.argmax())]
    if (255 - c).sum() < 60:
        return None
    m = color_mask(a, c)
    keep = np.zeros_like(m)
    x0, y0, x1, y1 = box
    keep[max(0, y0 + 2):max(0, y1 - 1), max(0, x0 + 2):max(0, x1 - 1)] = True
    m &= keep
    dots = dots_of(m, x1 - x0, y1 - y0)
    if dots:
        return dict(name="", color=hexcolor(c), kind="points", points=dots)
    cols = _columns(m)
    near = [(abs(xx - x) + max(0, abs(r[0] - y) - r[1] / 2), xx, r[0]) for xx in range(max(0, x - 6), min(W, x + 7)) for r in cols[xx]]
    if not near:
        return None
    _, xx, yy = min(near)
    pts, _ = trace_from(cols, xx, yy, W)
    return dict(name="", color=hexcolor(c), kind="line", points=pts) if len(pts) > 4 else None


def draw_over(points, path):
    """A freehand stroke replaces the part of a curve that it covers."""
    if len(path) < 2:
        return points
    path = sorted((float(x), float(y)) for x, y in path)
    x0, x1 = path[0][0], path[-1][0]
    xs = [p[0] for p in path]
    ys = [p[1] for p in path]
    step = max(1.0, (x1 - x0) / 400)
    new = [[float(x), float(np.interp(x, xs, ys)), False] for x in np.arange(x0, x1 + step / 2, step)]
    return sorted([p for p in points if p[0] < x0 or p[0] > x1] + new, key=lambda p: p[0])


def move_point(points, k, x, y, reach):
    """Drag one point; on a dense line the neighbours follow softly."""
    dx, dy = x - points[k][0], y - points[k][1]
    out = [list(p) for p in points]
    if reach <= 0:
        out[k] = [x, y, False]
    else:
        c = points[k][0]
        for p in out:
            f = 1 - abs(p[0] - c) / reach
            if f > 0:
                p[1] += dy * f
                p[2] = False
        out[k][1] = y
        del dx
    return sorted(out, key=lambda p: p[0])


# ------------------------------------------------------------------ results
def data_of(curve, ax, ay):
    if not (ax.ready and ay.ready):
        return []
    return [(float(ax.value(x)), float(ay.value(y))) for x, y, _ in curve["points"]]


def measure(d, kind="line"):
    """Peak, width and area of a curve in the units of the graph."""
    d = sorted((x, y) for x, y in d if math.isfinite(x) and math.isfinite(y))
    out = dict(points=len(d))
    if len(d) < 3:
        return out
    x, y = np.array([q[0] for q in d]), np.array([q[1] for q in d])
    k = int(y.argmax())
    inner = [i for i in range(2, len(y) - 2) if y[i] >= y[max(0, i - max(3, len(y) // 40)):i + max(4, len(y) // 40 + 1)].max() and y[i] - max(y[:i].min(), y[i:].min()) > .06 * np.ptp(y)]
    if inner and k in (0, 1, len(y) - 1, len(y) - 2):
        k = max(inner, key=lambda i: y[i])
    out.update(peak_x=float(x[k]), peak_y=float(y[k]), low=float(y.min()), high=float(y.max()), area=float(np.sum((y[1:] + y[:-1]) / 2 * np.diff(x))))
    base = 0.0 if y.min() >= -.02 * np.ptp(y) and y.min() < .25 * y[k] else float(y.min())
    half = base + (y[k] - base) / 2
    i = k
    while i > 0 and y[i] > half:
        i -= 1
    j = k
    while j < len(y) - 1 and y[j] > half:
        j += 1
    if y[i] <= half and y[j] <= half and kind == "line":
        f = lambda p, q: x[p] + (half - y[p]) / (y[q] - y[p]) * (x[q] - x[p]) if y[q] != y[p] else x[p]
        out["width"] = float(abs(f(j, j - 1) - f(i, i + 1)))
    return out


def words_from_page(pt, rect, scale):
    """Numbers and labels inside a rectangle of a PDF page, in pixels of its picture. Raised digits become 10^5."""
    from .science import _levels
    from .textlayout import LIGATURES, lines_of
    x0, y0, x1, y1 = pt.rect_in(rect)
    out = []
    last = None
    for ln in lines_of(pt):
        if ln.x1 < x0 or ln.x0 > x1 or ln.y1 < y0 or ln.y0 > y1:
            continue
        lev = _levels(pt, ln.a, ln.b, ln.size)
        word, bx = "", None

        def flush():
            nonlocal word, bx, last
            if word.strip():
                out.append([word.strip(), *bx, ln.size])
                last = out[-1]
            word, bx = "", None
        for k in range(ln.a, ln.b):
            c = pt.chars[k]
            b = pt.box[k]
            if c.isspace() or b[2] <= b[0]:
                nx = pt.box[k + 1] if k + 1 < ln.b else None
                if bx is not None and nx is not None and nx[0] - bx[2] < .55 * ln.size and not (value_of(word) is not None):
                    word += " "
                else:
                    flush()
                continue
            if not (x0 <= (b[0] + b[2]) / 2 <= x1 and y0 <= (b[1] + b[3]) / 2 <= y1):
                flush()
                continue
            if bx is not None and b[0] - bx[2] > .9 * ln.size:
                flush()
            if lev.get(k) == 1 and word.endswith("10"):
                word += "^"
            word += LIGATURES.get(c, c)
            bx = [float(b[0]), float(b[1]), float(b[2]), float(b[3])] if bx is None else [min(bx[0], b[0]), min(bx[1], b[1]), max(bx[2], b[2]), max(bx[3], b[3])]
        flush()
    # an exponent stored on its own line
    k = 1
    while k < len(out):
        p, q = out[k - 1], out[k]
        if p[0].endswith("10") and re.fullmatch(r"[+\u2212\u2013-]?\d+", q[0]) and q[5] < .9 * p[5] and -1 < q[1] - p[3] < 3 and q[4] < p[4] - .1 * p[5]:
            p[0] += "^" + q[0]
            p[3], p[2] = q[3], min(p[2], q[2])
            del out[k]
        else:
            k += 1
    res = []
    for t, a, b, c, d, _ in out:
        r = pt.rect_out((a, b, c, d))
        res.append((t, (r[0] - rect[0]) * scale, (r[1] - rect[1]) * scale, (r[2] - rect[0]) * scale, (r[3] - rect[1]) * scale))
    return res
