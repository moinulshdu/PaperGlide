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


def _edge(dark, box, side, sign):
    """Pixels from the middle of the axis line to its rim, on one side."""
    x0, y0, x1, y1 = box
    H, W = dark.shape
    n = 0
    for d in range(1, 13):
        if side == "x":
            row = dark[y1 + sign * d, max(0, x0):x1 + 1] if 0 <= y1 + sign * d < H else None
        else:
            row = dark[max(0, y0):y1 + 1, x0 + sign * d] if 0 <= x0 + sign * d < W else None
        if row is None or not len(row) or float(row.mean()) < .6:
            break
        n = d
    return n


def _marks(a, box, side):
    """The little marks on an axis: [(position, length)]."""
    x0, y0, x1, y1 = box
    dark = a.max(2) < 170
    H, W = dark.shape
    n = W if side == "x" else H
    out = np.zeros(n, bool)
    lo, hi = (x0, x1) if side == "x" else (y0, y1)
    rim = {}
    for sign in (1, -1):
        e = rim[sign] = _edge(dark, box, side, sign)
        for d in (e + 4, e + 5):
            k = (y1 if side == "x" else x0) + sign * d
            q = (y1 if side == "x" else x0) + sign * (e + 3)
            if 0 <= k < (H if side == "x" else W) and 0 <= q < (H if side == "x" else W):
                m = (dark[k] & dark[q]) if side == "x" else (dark[:, k] & dark[:, q])
                if float(m[max(0, lo):hi + 1].mean()) < .5:      # not where the plot itself is dark
                    out |= m
    out[:max(0, lo - 4)] = False
    out[hi + 5:] = False
    s, e = _runs(out)
    most = int(.05 * max(H, W)) + 6
    wide = max(9, int(.011 * max(H, W)))
    res = []
    for p, q in zip(s.tolist(), e.tolist()):
        if q - p > wide:
            continue
        t = (p + q - 1) / 2
        k = int(t)
        best = 0
        for sign in (1, -1):
            m = 0
            for d in range(rim[sign] + 2, rim[sign] + most):
                if side == "x":
                    y = y1 + sign * d
                    if not (0 <= y < H and dark[y, k]):
                        break
                else:
                    x = x0 + sign * d
                    if not (0 <= x < W and dark[k, x]):
                        break
                m += 1
            if m < most - 3:                           # a grid line or a curve is no mark
                best = max(best, m)
        res.append((t, best))
    return res


def _nearest(p, ticks, tol):
    """The mark that belongs to a number: a long one if there is one."""
    near = [t for t in ticks if abs(t[0] - p) < tol]
    if not near:
        return p
    top = max(t[1] for t in near)
    return min([t for t in near if t[1] >= .8 * top], key=lambda t: abs(t[0] - p))[0]


def _is_log(ticks, p, q):
    """Are the marks between two positions those of one decade?"""
    if abs(q - p) < 18:
        return False
    tol = max(1.6, .012 * abs(q - p))
    n = 0
    for k in range(2, 10):
        at = p + (q - p) * math.log10(k)
        if any(abs(t[0] - at) < tol for t in ticks):
            n += 1
    lin = 0
    for k in range(1, 10):
        at = p + (q - p) * k / 10
        if any(abs(t[0] - at) < tol for t in ticks):
            lin += 1
    return n >= 6 and n > lin


def _powers(nums, ticks):
    """"102", "101", "100" beside a logarithmic axis are 10^2, 10^1, 10^0: a small raised digit was read as a normal one."""
    p = []
    for n in nums:
        m = re.match("^10([-\u2212\u2013]?\\d)$", n[0].replace(" ", ""))
        if m:
            p.append((int(m.group(1).replace("\u2212", "-").replace("\u2013", "-")), n))
    if len(p) < 2:
        return nums
    p.sort(key=lambda t: t[0])
    for k in range(1, len(p)):
        if p[k][0] - p[k - 1][0] == 1 and _is_log(ticks, p[k - 1][1][1], p[k][1][1]):
            for e, n in p:
                n[2] = 10.0 ** e
            break
    return nums


def _digits(ax, ticks, lo, hi):
    """On a logarithmic axis a single "4" can mean 0.4 or 40, and decades without a readable number are added."""
    if ax.scale != "log" or not ax.ready:
        return ax
    for m in ax.marks:
        if not m["ok"] and 1 <= m["v"] <= 9 and m["v"] == int(m["v"]):
            t = (m["p"] - ax.k["a"]) / ax.k["b"] - math.log10(m["v"])
            if abs(t - round(t)) * abs(ax.k["b"]) < ax.k["tol"]:
                m["v"] = m["v"] * 10.0 ** int(round(t))
    ax.fit()
    if len([m for m in ax.marks if m["ok"]]) < 2 or not ax.ready:
        return ax
    a, b = (lo - ax.k["a"]) / ax.k["b"], (hi - ax.k["a"]) / ax.k["b"]
    for e in range(int(math.ceil(min(a, b) - .02)), int(math.floor(max(a, b) + .02)) + 1):
        at = ax.k["a"] + ax.k["b"] * e
        near = [t for t in ticks if abs(t[0] - at) < max(2.5, .02 * abs(ax.k["b"]))]
        if near and not any(abs(m["p"] - at) < max(6, .05 * abs(ax.k["b"])) for m in ax.marks) and len(ax.marks) < 12:
            ax.marks.append(dict(v=10.0 ** e, p=float(min(near, key=lambda t: abs(t[0] - at))[0]), ok=True))
    ax.marks.sort(key=lambda m: m["p"])
    return ax.fit()


def find_axes(a, box, words):
    """Two Axis objects from the numbers around the plot, and the titles. words: [(text, x0, y0, x1, y1)]."""
    x0, y0, x1, y1 = box
    H, W = a.shape[:2]
    nums = [(value_of(t), (p + r) / 2, (q + s) / 2, p, q, r, s, t) for t, p, q, r, s in words]
    nums = [n for n in nums if n[0] is not None]
    tx, ty = _marks(a, box, "x"), _marks(a, box, "y")
    every = [n for n in nums if n[4] > y1 - 3 and x0 - .08 * W < n[1] < x1 + .08 * W]
    below = every
    left = [n for n in nums if n[5] < x0 + 4 and y0 - .06 * H < n[2] < y1 + .06 * H]
    if below:                                          # only the row of numbers next to the axis
        top = min(n[4] for n in below)
        h = float(np.median([n[6] - n[4] for n in below]))
        below = [n for n in below if n[4] < top + .8 * h + 2]
        long = max([t[1] for t in tx] + [0])
        if long and len(below) < len(every):           # a decade can stand a line lower, under its long mark
            for n in every:
                if n not in below and n[0] > 0 and n[4] < top + 2.4 * h + 2 and math.log10(n[0]) == round(math.log10(n[0])) and any(t[1] >= .8 * long and abs(t[0] - n[1]) < .5 * h for t in tx):
                    below.append(n)
    if left:
        edge = max(n[5] for n in left)
        w = max(n[5] - n[3] for n in left)
        left = [n for n in left if n[5] > edge - max(1.0 * w, 14)]
    hx = float(np.median([n[6] - n[4] for n in below])) if below else 10
    hy = float(np.median([n[6] - n[4] for n in left])) if left else hx
    qx = _powers([[n[7], _nearest(n[1], tx, .55 * hx), n[0]] for n in below], tx)
    qy = _powers([[n[7], _nearest(n[2], ty, .55 * hy), n[0]] for n in left], ty)
    ax = _digits(Axis(sorted([(n[2], n[1]) for n in qx], key=lambda t: t[1])), tx, x0 - 3, x1 + 3)
    ay = _digits(Axis(sorted([(n[2], n[1]) for n in qy], key=lambda t: t[1])), ty, y0 - 3, y1 + 3)
    used = max([n[6] for n in below] + [y1])
    title = " ".join(t for t, p, q, r, s in sorted(words, key=lambda w: (round(w[2] / 6), w[1])) if q > used - 2 and value_of(t) is None and s < used + 4.5 * hx)
    ytitle = " ".join(t for t, p, q, r, s in words if r < min([n[3] for n in left] + [x0]) and value_of(t) is None and s - q > 1.5 * (r - p))
    return ax, ay, title.strip()[:60], ytitle.strip()[:60]


def on_lines(a, box):
    """The same box with its left and lower side on the black lines of the frame, if there are any."""
    x0, y0, x1, y1 = box
    dark = a.max(2) < 170
    H, W = dark.shape
    best = [0, x0, 0, y1]
    for d in range(-6, 7):
        if 0 <= x0 + d < W:
            v = float(dark[max(0, y0):y1, x0 + d].mean())
            if v > max(.6, best[0]):
                best[0], best[1] = v, x0 + d
        if 0 <= y1 + d < H:
            v = float(dark[y1 + d, max(0, x0):x1].mean())
            if v > max(.6, best[2]):
                best[2], best[3] = v, y1 + d
    return best[1], y0, x1, best[3]


def bar_axis(a, bar, up, words):
    """The numbers beside a color bar: (Axis, the words that were used)."""
    x0, y0, x1, y1 = bar
    H, W = a.shape[:2]
    sides = [[], []]                                   # after the bar (right, below) and before it
    factor, used = 1.0, []
    for w in words:
        t, p, q, r, s = w
        v = value_of(t)
        h = s - q
        if v is None:
            continue
        if up and p < x1 + .06 * W and r > x0 - .02 * W and (s < y0 - .1 * h or q > y1 + .6 * h) and ("^" in t or "e" in t.lower()) and abs(y0 - s) < 3 * h + 4:
            factor = v                                 # "x10^-3" over the bar
            used.append(w)
            continue
        c = (q + s) / 2 if up else (p + r) / 2
        if not ((y0 if up else x0) - .8 * h < c < (y1 if up else x1) + .8 * h):
            continue
        if up:
            d = [p - x1, x0 - r]
        else:
            d = [q - y1, y0 - s]
        for k in (0, 1):
            if -.3 * h < d[k] < (.12 * W if up else .12 * H) + h:
                sides[k].append((v, c, h, d[k], w))
    k = 0 if len(sides[0]) >= 2 or len(sides[0]) >= len(sides[1]) else 1
    best = sides[k]
    if len(best) > 2:                                  # one column of numbers, not the title behind it
        near = min(n[3] for n in best)
        best = [n for n in best if n[3] < near + 1.6 * n[2]]
    box = ((x1 if k == 0 else x0), y0, W, y1) if up else (x0, 0, x1, (y1 if k == 0 else y0))
    box = on_lines(a, box)
    ticks = _marks(a, box, "y" if up else "x")
    m = [[n[4][0], _nearest(n[1], ticks, .6 * n[2]), n[0]] for n in best]
    ax = Axis(sorted([(q[2] * factor, q[1]) for q in _powers(m, ticks)], key=lambda t: t[1]))
    lo, hi = (y0, y1) if up else (x0, x1)
    return _digits(ax, ticks, lo - 3, hi + 3), used + [n[4] for n in best]


# ------------------------------------------------------------------ curves
def inside(a, box):
    """The box without the lines of its frame, however thick they are: (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = box
    H, W = a.shape[:2]
    dark = a.max(2) < 215
    out = []
    for at, step, n, part in ((x0, 1, W, lambda k: dark[max(0, y0):y1 + 1, k]), (y0, 1, H, lambda k: dark[k, max(0, x0):x1 + 1]),
                              (x1, -1, W, lambda k: dark[max(0, y0):y1 + 1, k]), (y1, -1, H, lambda k: dark[k, max(0, x0):x1 + 1])):
        last = 2
        for d in range(-3, 13):
            k = at + step * d
            if 0 <= k < n and float(part(k).mean()) > .55:
                last = max(last, d + 1)
        out.append(at + step * last if step < 0 and part(at).size == x1 - x0 + 1 else at + step * (last + 1))
    return out[0], out[1], out[2], out[3]


def _plot_mask(a, box, words):
    """Where curves may be: inside the frame, not on letters."""
    x0, y0, x1, y1 = box
    m = np.zeros(a.shape[:2], bool)
    p0, q0, p1, q1 = inside(a, box)
    m[max(0, q0):max(0, q1 + 1), max(0, p0):max(0, p1 + 1)] = True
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
    own = q.max(2) - q.min(2)                          # the soft edge of a black line has no color of its own
    return (k > .42) & (k < 1.5) & (rest < 58 + 46 * np.clip(k, 0, 1)) & (own > .4 * np.clip(k, 0, 1) * sat)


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


def _heading(last, x):
    """Where a line goes on at x, from its last points: (y, slope)."""
    n = len(last)
    if n < 2:
        return last[-1][1], 0.0
    q = last[-14:]
    n = len(q)
    mx, my = sum(t[0] for t in q) / n, sum(t[1] for t in q) / n
    v = sum((t[0] - mx) ** 2 for t in q)
    s = sum((t[0] - mx) * (t[1] - my) for t in q) / v if v else 0.0
    if n < 6:
        s *= n / 8.0
    e = q[-3:]                                         # the direction of many points, the place of the last ones
    ox, oy = sum(t[0] for t in e) / len(e), sum(t[1] for t in e) / len(e)
    return max(last[-1][1] - 32, min(last[-1][1] + 32, oy + s * (x - ox))), s      # after a gap nothing is far away


def _walk(cols, order, y, width, reach, thick=3.0):
    """Follow a line column by column: through crossings straight on, over gaps in its own direction. -> [(x, run, gap before it)]"""
    out, last, clean, wait, miss, gaps, seen = [], [], [], [], 0, 0, 0
    most = max(24, int(.05 * width))
    pos = y

    way = -1 if len(order) > 1 and order[1] < order[0] else 1

    def another(ours, lo, hi, at):
        """Is there a second line beside ours that touches the tall part? Otherwise it is a spike or a step of our own."""
        for x in at:
            if 0 <= x < len(cols):
                for r in cols[x]:
                    if r[3] >= lo - 2 and r[2] <= hi + 2 and max(r[2] - ours, ours - r[3]) > thick:
                        return True
        return False

    def leaving(r, x, pickone):
        """The direction in which a line leaves the crossing."""
        q, l = r, []
        for k in range(1, 40):
            u = x + way * k
            if not 0 <= u < len(cols) or not cols[u]:
                break
            near = [t for t in cols[u] if abs(t[0] - q[0]) <= 4 + thick]
            if not near:
                break
            n = pickone(near, key=lambda t: t[0])       # the upper line stays the upper one, the lower one the lower
            q = n
            l.append((u, n[0]))
        return slope(l[4:]) if len(l) > 14 else None

    def slope(l):
        """dy/dx of up to 30 points."""
        l = l[-30:]
        mx, my = sum(q[0] for q in l) / len(l), sum(q[1] for q in l) / len(l)
        return sum((q[0] - mx) * (q[1] - my) for q in l) / sum((q[0] - mx) ** 2 for q in l)

    def flush():
        """No crossing after all: a steep part of the line itself."""
        nonlocal pos, miss
        for x, r, k in wait:
            out.append((x, r, k))
            last.append((x, r[0]))
            pos = r[0]
        wait.clear()
        miss = 0
    for x in order:
        runs = cols[x]
        p, s = _heading(last, x) if len(last) > 3 else (pos, 0.0)
        far = lambda r, q: max(0.0, abs(r[0] - q) - r[1] / 2)
        best = min(runs, key=lambda r: (far(r, p), abs(r[0] - p)), default=None)
        if best is not None:
            joined = miss == 0 and out and not wait and best[2] <= out[-1][1][3] + 1 and best[3] >= out[-1][1][2] - 1
            d = far(best, p)
            broken = seen > 25 and gaps > .12 * seen    # a dashed line: do not jump to a neighbour in a gap
            lim = 5 + .25 * miss + .6 * min(abs(s), 14) if broken and miss < most else reach + 3 * min(miss, 8) + 1.5 * min(abs(s), 14)
            if miss and not wait and far(best, pos) > 12 + 1.2 * miss + 1.5 * min(abs(s), 14):
                joined, d = False, 1e9                   # nothing jumps far across a gap
            if not joined and d > lim and not wait:
                best = None
        if best is None:
            if wait:
                flush()
            miss += 1
            seen += 1
            gaps += 1
            if miss > max(6, width * .07):
                break
            continue
        if len(clean) > 14 and abs(x - clean[-1][0]) > 6 and best[1] < 2.5 * thick and max(q[1][1] for q in out[-6:] + wait) < 4 * thick:
            # two lines ran into each other at a small angle and part again: each keeps its direction
            c = wait[-1][1][0] if wait else pos
            two = [r for r in runs if abs(r[0] - c) < 3 * thick + 3]
            two.sort(key=lambda r: r[0])
            u = [leaving(two[0], x, min), leaving(two[1], x, max)] if len(two) == 2 else [None]
            if None not in u and abs(u[0] - u[1]) > .03:
                t = slope(clean)
                best = two[0] if abs(u[0] - t) < abs(u[1] - t) else two[1]
                p = best[0]
                clean.append((x, p))
        if len(last) >= 8 and best[1] > 1.7 * thick * math.hypot(1, s) + abs(s) + 1.5 and len(wait) < (most if best[1] > 4 * thick else 3 * most):
            wait.append((x, best, miss))                # two lines meet here, or this one turns steep: the next columns tell
            miss = 0
            seen += 1
            continue
        if wait:
            x0, y0 = last[-1]
            lo, hi = min(q[1][2] for q in wait), max(q[1][3] for q in wait)
            f = wait[0][0]
            if abs(best[0] - p) <= 3 + .5 * thick + .15 * len(wait) + .5 * min(abs(s), 14) and (hi - lo < 4 * thick or another(y0, lo, hi, (f - way, f - 2 * way, f - 3 * way)) or another(best[0], lo, hi, (x, x + way, x + 2 * way))):
                for q, r, k in wait:
                    v = y0 + (best[0] - y0) * (q - x0) / (x - x0)
                    h = min(r[1], max(1, int(round(thick))))
                    out.append((q, (v, h, int(round(v - (h - 1) / 2)), int(round(v - (h - 1) / 2)) + h), k))
                    last.append((q, v))
                wait.clear()
            else:
                end = wait[-1][1]
                flush()
                touch = [r for r in runs if r[3] >= end[2] - 2 and r[2] <= end[3] + 2]
                if touch:                                # a step goes on at its other end, a spike comes back
                    best = max(touch, key=lambda r: abs(r[0] - y0)) if len(touch) == 1 or abs(p - y0) > .3 * (hi - lo) else min(touch, key=lambda r: abs(r[0] - p))
                else:
                    best = min(runs, key=lambda r: (far(r, pos), abs(r[0] - pos)))
                    if far(best, pos) > reach + 14:
                        miss += 1
                        continue
        out.append((x, best, miss))
        last.append((x, best[0]))
        del last[:-20]
        if best[1] <= 1.25 * thick * math.hypot(1, s) + abs(s) + .5:
            clean.append(last[-1])
            del clean[:-30]
        pos, miss = best[0], 0
        seen += 1
    if wait:
        flush()
    return out


def trace_from(cols, x, y, W):
    """Follow a line from one of its points: [[x, y, doubtful]]."""
    reach = 14
    high = [q[1] for c in cols[::3] for q in c]
    line = max(1.0, float(np.percentile(high, 35))) if high else 3.0
    right = _walk(cols, range(x, W), y, W, reach, line)
    left = _walk(cols, range(x - 1, -1, -1), y, W, reach, line)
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


def _box_all(m, k):
    """Where a square of k by k pixels fits into the drawn part; the place is its middle."""
    c = np.pad(m.astype(np.int32), ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    out = np.zeros_like(m)
    if min(m.shape) > k:
        r = k // 2
        out[r:r + m.shape[0] - k + 1, r:r + m.shape[1] - k + 1] = (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) == k * k
    return out


def _symbols(mask, W):
    """Symbols with thin strokes through them (error bars): the strokes vanish when the ink is worn off from all sides."""
    for k in (5, 7, 3):
        c = [q for q in components(_box_all(mask, k)) if q[4] >= 2]
        if len(c) < 3:
            continue
        w = [(q[2] - q[0] + k - 1, q[3] - q[1] + k - 1) for q in c]
        size = float(np.median([max(q) for q in w]))
        good = [q for q, v in zip(c, w) if .6 * size <= max(v) <= 1.5 * size and .55 < v[0] / v[1] < 1.8]
        if len(good) < 3 or len(good) < .75 * len(c) or not k + 1 < size < .08 * W:
            continue
        good.sort(key=lambda q: q[5])
        good = [q for i, q in enumerate(good) if not any(abs(q[5] - r[5]) < .6 * size and abs(q[6] - r[6]) < .6 * size and (r[4], -j) > (q[4], -i) for j, r in enumerate(good) if j != i)]
        own = [r for r in components(mask) if r[2] - r[0] <= 3 * size + 4]
        if sum(any(r[0] <= q[5] < r[2] and r[1] <= q[6] < r[3] for r in own) for q in good) < .8 * len(good):
            continue                                             # a thick line, not symbols that stand by themselves
        rest = mask.copy()
        for q in good:
            h = int(size / 2) + 2
            rest[max(0, int(q[6]) - h):int(q[6]) + h + 1, max(0, int(q[5]) - h):int(q[5]) + h + 1] = False
        if rest.any(0).mean() * mask.shape[1] < .35 * W:         # no line that joins them
            return [[(q[0] + q[2] - 1) / 2, (q[1] + q[3] - 1) / 2, False] for q in sorted(good, key=lambda q: q[5])]
    return []


def error_bars(a, color, points):
    """Adds the ends of the vertical error bar to each point: [x, y, doubtful, upper end, lower end]. -> (points, how many have one)"""
    a = np.asarray(a)[..., :3]
    m = color_mask(a, tuple(int(color[k:k + 2], 16) for k in (1, 3, 5)))
    H, W = m.shape
    out, n = [], 0
    for p in points:
        x, y = int(round(p[0])), int(round(p[1]))
        best = None
        for c in range(max(0, x - 2), min(W, x + 3)):
            ends = []
            for step in (-1, 1):
                k, miss, last = y, 0, y
                while 0 <= k < H and miss < 3:
                    if m[k, c]:
                        last, miss = k, 0
                    else:
                        miss += 1
                    k += step
                ends.append(last)
            if best is None or ends[1] - ends[0] > best[1] - best[0]:
                best = ends
        # the size of the symbol itself: how wide it is at its middle
        w = 0
        while w < 40 and x + w < W and m[min(H - 1, max(0, y)), x + w]:
            w += 1
        up, low = y - best[0], best[1] - y
        q = [p[0], p[1], p[2]]
        if max(up, low) > w + 3:
            q += [float(best[0]) if up > w + 2 else p[1], float(best[1]) if low > w + 2 else p[1]]
            n += 1
        out.append(q)
    return out, n


def dots_of(mask, W, H):
    """Centers of separate symbols, when the color is used for points and not for a line."""
    return _dots(mask, W, H) or _symbols(mask, W)


def _dots(mask, W, H):
    c = [q for q in components(mask) if q[4] >= 6]
    if len(c) < 4:
        return []
    size = float(np.median([max(q[2] - q[0], q[3] - q[1]) for q in c]))
    good = [q for q in c if .5 * size <= max(q[2] - q[0], q[3] - q[1]) <= 1.7 * size and .4 < (q[2] - q[0]) / max(1, q[3] - q[1]) < 2.5]
    if len(good) < 4 or size > .09 * W or size < 3 or len(good) < .7 * len(c):
        return []
    long = []
    for q in good[:80]:                                # the dashes of a line are longer than wide, in any direction
        yy, xx = np.nonzero(mask[q[1]:q[3], q[0]:q[2]])
        if len(xx) > 3:
            e = np.linalg.eigvalsh(np.cov(xx, yy) + np.eye(2) / 12)
            long.append(math.sqrt(e[1] / e[0]))
    if long and float(np.median(long)) > 1.65:
        return []
    if sum(q[4] for q in good) < .45 * int(mask.sum()):  # mostly lines: these are the dots of a dotted one, or a few symbols on it
        return []
    return [[(q[0] + q[2] - 1) / 2, (q[1] + q[3] - 1) / 2, False] for q in sorted(good, key=lambda q: q[5])]


def hexcolor(c):
    return "#%02x%02x%02x" % tuple(int(v) for v in c)


def only(m, areas):
    """Areas are [(x0, y0, x1, y1, read)]: inside the ones to read (all, if there are none), outside the ones to leave out."""
    if not areas:
        return m
    H, W = m.shape
    cut = lambda q: (slice(max(0, int(min(q[1], q[3]))), max(0, int(max(q[1], q[3])) + 1)), slice(max(0, int(min(q[0], q[2]))), max(0, int(max(q[0], q[2])) + 1)))
    k = np.zeros((H, W), bool)
    if any(q[4] for q in areas):
        for q in areas:
            if q[4]:
                k[cut(q)] = True
    else:
        k[:] = True
    for q in areas:
        if not q[4]:
            k[cut(q)] = False
    return m & k


def read_graph(a, words=(), areas=(), grid=True):
    """Everything that can be found: dict(box, x, y, xtitle, ytitle, curves=[dict(name, color, kind, points)]). grid: lines across the whole plot are not data."""
    a = np.asarray(a)[..., :3]
    H, W = a.shape[:2]
    box = find_box(a) or (int(.12 * W), int(.04 * H), int(.97 * W), int(.86 * H))
    ax, ay, tx, ty = find_axes(a, box, words)
    area = only(_plot_mask(a, box, words), areas)
    x0, y0, x1, y1 = box
    w = min(x1 - x0, max(20, int(area.any(0).sum()))) if areas else x1 - x0
    curves = []
    for c in find_colors(a, area):
        m = color_mask(a, c) & area
        grey = max(c) - min(c) < 40
        if grey:                                      # ticks and grid lines are not data
            lim = max(8, int(.02 * W))
            m[y1 - lim:, :] &= ~_thin(m[y1 - lim:, :])
            for rows, axis in ((m, 1), (m, 0)) if grid else ():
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
def pick(a, box, x, y, words=(), areas=()):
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
    p0, q0, p1, q1 = inside(a, box)
    keep[max(0, q0):max(0, q1 + 1), max(0, p0):max(0, p1 + 1)] = True
    m = only(m & keep, areas)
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


def snap(a, x, y, reach, color=None, dots=False):
    """The middle of the line or symbol next to a click: (x, y); the click itself when there is nothing near."""
    a = np.asarray(a)[..., :3]
    H, W = a.shape[:2]
    r = max(2, int(reach) + 1)
    X0, Y0 = max(0, int(x) - 3 * r), max(0, int(y) - 3 * r)
    w = a[Y0:int(y) + 3 * r + 1, X0:int(x) + 3 * r + 1]
    if not w.size:
        return x, y
    c = tuple(int(color[k:k + 2], 16) for k in (1, 3, 5)) if color else None
    m = color_mask(w, c) if c and c != (0, 0, 0) else w.min(2) < 150
    if not m.any() and c:
        m = w.min(2) < 150
    yy, xx = np.nonzero(m)
    if not len(xx):
        return x, y
    d = (xx + X0 - x) ** 2 + (yy + Y0 - y) ** 2
    k = int(d.argmin())
    if d[k] > reach * reach:
        return x, y
    px, py = int(xx[k]), int(yy[k])
    if dots:
        q = next((q for q in components(m) if q[0] <= px < q[2] and q[1] <= py < q[3] and max(q[2] - q[0], q[3] - q[1]) < 5 * r), None)
        if q:
            return (q[0] + q[2] - 1) / 2 + X0, (q[1] + q[3] - 1) / 2 + Y0

    def run(v, i):
        s = e = i
        while s > 0 and v[s - 1]:
            s -= 1
        while e < len(v) - 1 and v[e + 1]:
            e += 1
        return s, e
    q = min(max(0, int(round(x)) - X0), m.shape[1] - 1)          # stay below or above the click when the line passes there
    if m[:, q].any():
        t = np.flatnonzero(m[:, q])
        t = int(t[np.abs(t + Y0 - y).argmin()])
        if abs(t + Y0 - y) <= reach:
            px, py = q, t
    u, v = run(m[:, px], py), run(m[py], px)
    if u[1] - u[0] <= v[1] - v[0]:
        return (float(x) if px == q else float(px + X0)), (u[0] + u[1]) / 2 + Y0
    return (v[0] + v[1]) / 2 + X0, float(y) if abs(py + Y0 - y) <= 1 else float(py + Y0)


def printed_line(a, box, points, words=(), areas=()):
    """The line in the picture on which these points lie: [(x, y)] for every column, or None (separate symbols, or points beside a line)."""
    p = [(q[0], q[1]) for q in points]
    if len(p) < 3:
        return None
    best = None
    for k in sorted({int(f * (len(p) - 1)) for f in (.5, .25, .75, .1, .9)}):
        x, y = snap(a, p[k][0], p[k][1], 6)
        c = pick(a, box, x, y, words, areas)
        if not c or c["kind"] != "line" or len(c["points"]) < 12:
            continue
        lx, ly = np.array([q[0] for q in c["points"]]), np.array([q[1] for q in c["points"]])
        far = []
        for u, v in p:                                 # a steep line may pass beside a point
            n = np.abs(lx - u) < 7
            far.append(float(np.min(np.hypot(lx[n] - u, np.maximum(0, np.abs(ly[n] - v) - 1)))) if n.any() else 99.0)
        s = sum(f < 6 for f in far) / len(far)
        if s >= .7 and (best is None or s > best[0]):
            best = (s, list(zip(lx.tolist(), ly.tolist())))
            if s > .97:
                break
    return best and best[1]


# ------------------------------------------------------------------ scans that lie askew
def tilt(a):
    """How far the long lines of the picture lean: rise per pixel to the right (0: straight)."""
    a = np.asarray(a)[..., :3]
    dark = (a.max(2) < 150)
    H, W = dark.shape
    y, x = np.nonzero(dark)
    if len(x) < 200:
        return 0.0
    if len(x) > 200000:
        q = slice(None, None, len(x) // 200000 + 1)
        x, y = x[q], y[q]

    def peak(s, u, v, n):
        c = np.bincount(np.round(v - s * u).astype(int) + 2 * n, minlength=5 * n)
        return float(c.max())
    best = (peak(0, x, y, H + W) + peak(0, y, x, H + W), 0.0)
    straight = best[0]
    for step, around in ((.004, 27), (.0008, 6)):
        c = best[1]
        for k in range(-around, around + 1):
            s = c + k * step
            v = peak(s, x, y, H + W) + peak(-s, y, x, H + W)
            if v > best[0]:
                best = (v, s)
    return best[1] if best[0] > 1.08 * straight and abs(best[1]) > .001 else 0.0


def _through(src, dst):
    """The 3 x 3 matrix that takes four points to four others."""
    A, b = [], []
    for (x, y), (u, v) in zip(src, dst):
        A += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        b += [u, v]
    return np.append(np.linalg.solve(np.array(A, float), np.array(b, float)), 1).reshape(3, 3)


def warp(a, M, w, h):
    """The picture seen through M (old place to new place), on white."""
    a = np.asarray(a)[..., :3]
    H, W = a.shape[:2]
    I = np.linalg.inv(M)
    out = np.full((h, w, 3), 255, np.uint8)
    X = np.arange(w)
    for y0 in range(0, h, 256):
        Y = np.arange(y0, min(h, y0 + 256))[:, None]
        d = I[2, 0] * X + I[2, 1] * Y + I[2, 2]
        u, v = (I[0, 0] * X + I[0, 1] * Y + I[0, 2]) / d, (I[1, 0] * X + I[1, 1] * Y + I[1, 2]) / d
        ok = (u >= 0) & (v >= 0) & (u <= W - 1) & (v <= H - 1)
        u, v = np.clip(u, 0, W - 1.001), np.clip(v, 0, H - 1.001)
        i, j = u.astype(int), v.astype(int)
        f, g = (u - i)[..., None], (v - j)[..., None]
        q = (a[j, i] * (1 - f) + a[j, i + 1] * f) * (1 - g) + (a[j + 1, i] * (1 - f) + a[j + 1, i + 1] * f) * g
        out[y0:y0 + len(Y)][ok] = np.round(q[ok]).astype(np.uint8)
    return out


def turned(a, s):
    """The picture turned so that a line rising by s lies flat, and the matrix."""
    H, W = np.asarray(a).shape[:2]
    c, n = math.cos(math.atan(s)), math.sin(math.atan(s))
    M = np.array([[c, n, W / 2 - c * W / 2 - n * H / 2], [-n, c, H / 2 + n * W / 2 - c * H / 2], [0, 0, 1.0]])
    return warp(a, M, W, H), M


def squared(a, corners):
    """The picture with four clicked corners of the plot (any order) made into a rectangle, and the matrix."""
    H, W = np.asarray(a).shape[:2]
    q = sorted(corners, key=lambda p: p[1])
    (tl, tr), (bl, br) = sorted(q[:2]), sorted(q[2:])
    x0, x1, y0, y1 = (tl[0] + bl[0]) / 2, (tr[0] + br[0]) / 2, (tl[1] + tr[1]) / 2, (bl[1] + br[1]) / 2
    if x1 - x0 < 30 or y1 - y0 < 30:
        raise ValueError("The four corners are too close together.")
    try:
        M = _through((tl, tr, br, bl), ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
    except np.linalg.LinAlgError:
        raise ValueError("These four points are not the corners of a plot.") from None
    return warp(a, M, W, H), M


def moved_words(words, M):
    out = []
    for t, x0, y0, x1, y1 in words:
        p = [(M @ np.array([x, y, 1.0])) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        x, y = [v[0] / v[2] for v in p], [v[1] / v[2] for v in p]
        out.append((t, min(x), min(y), max(x), max(y)))
    return out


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
        out[k] = [x, y, False] + out[k][3:]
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
    return [(float(ax.value(p[0])), float(ay.value(p[1]))) for p in curve["points"]]


def bars_of(curve, ax, ay):
    """[(lower, upper)] of the error bars in the units of the graph, None for a point without one; empty when no point has one."""
    if not (ax.ready and ay.ready) or not any(len(p) > 4 for p in curve["points"]):
        return []
    return [tuple(sorted((float(ay.value(p[3])), float(ay.value(p[4]))))) if len(p) > 4 else None for p in curve["points"]]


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
    # digits that were drawn one by one
    k = 1
    while k < len(out):
        p, q = out[k - 1], out[k]
        if re.match("^[0-9.]+$", p[0]) and re.match("^[0-9.]+$", q[0]) and abs(p[5] - q[5]) < .06 * p[5] and abs(p[4] - q[4]) < .15 * p[5] and -.1 * p[5] < q[1] - p[3] < .2 * p[5]:
            p[0] += q[0]
            p[2], p[3], p[4] = min(p[2], q[2]), q[3], max(p[4], q[4])
            del out[k]
        else:
            k += 1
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
