"""Fits for a curve: smoothing, known formulas, and a formula of your own. Only numbers, no window.

Smoothing works in the units of the paper (after the logarithm, when an axis is logarithmic), so it sees the curve as you see it.
Every fit gives a Fit with .y(x), .sd(x) or None, .params [(name, value, uncertainty)], .r2, .rms, .worst and .text.
"""
from __future__ import annotations

import ast
import math

import numpy as np

SMOOTH = (("spline", "Smooth curve (standard)"), ("local", "Moving average"), ("fft", "FFT filter"), ("join", "Join the points"))


# ------------------------------------------------------------------ scales
def there(v, s):
    v = np.asarray(v, float)
    with np.errstate(all="ignore"):
        return np.log10(np.where(v > 0, v, np.nan)) if s == "log" else 1 / np.where(v != 0, v, np.nan) if s == "inverse" else v


def back(v, s):
    v = np.asarray(v, float)
    with np.errstate(all="ignore"):
        return 10.0 ** np.clip(v, -300, 300) if s == "log" else 1 / np.where(v != 0, v, np.nan) if s == "inverse" else v


class Fit:
    params, text, note, at = (), "", "", None                    # at: where the slider stands, 0 close to 1 smooth

    def __init__(self, f, x, y, sd=None):
        self.f, self.sd = f, sd or (lambda v: None)
        with np.errstate(all="ignore"):
            g = self.y(x)
        e = y - g
        self.ok = bool(np.isfinite(e).all())
        t = float(((y - y.mean()) ** 2).sum())
        self.r2 = 1 - float((e ** 2).sum()) / t if t > 0 else 0.0
        self.rms = float(np.sqrt(np.mean(e ** 2)))
        k = int(np.abs(e).argmax()) if self.ok else 0
        self.worst = (float(x[k]), float(abs(e[k])))

    def y(self, x):
        with np.errstate(all="ignore"):
            return np.broadcast_to(np.asarray(self.f(np.asarray(x, float)), float), np.shape(x)).copy()


def clean(points):
    """Sorted, finite, one y for each x."""
    p = np.array([(float(a), float(b)) for a, b in points if math.isfinite(a) and math.isfinite(b)], float).reshape(-1, 2)
    if not len(p):
        return p[:, 0], p[:, 1]
    x, i = np.unique(p[:, 0], return_inverse=True)
    i = i.ravel()
    return x, np.bincount(i, p[:, 1]) / np.bincount(i)


def thin(x, y, n):
    """At most n points: neighbours are averaged."""
    if len(x) <= n:
        return x, y
    k = np.arange(len(x)) * n // len(x)
    c = np.bincount(k)
    return np.bincount(k, x) / c, np.bincount(k, y) / c


def _noise(x, y):
    """How far points lie off the line between their neighbours; a few sharp peaks do not matter."""
    if len(x) < 5:
        return 0.0
    a = (x[2:] - x[1:-1]) / (x[2:] - x[:-2])
    e = (y[1:-1] - a * y[:-2] - (1 - a) * y[2:]) / np.sqrt(1 + a * a + (1 - a) ** 2)
    return float(np.median(np.abs(e))) / .6745


# ------------------------------------------------------------------ smoothing
class _Spline:
    """All natural smoothing splines through the same points; one number says how smooth."""

    def __init__(self, x, y):
        self.x, self.v = x, y
        n = len(x)
        h = np.diff(x)
        Q, R = np.zeros((n, n - 2)), np.zeros((n - 2, n - 2))
        for j in range(n - 2):
            Q[j, j], Q[j + 1, j], Q[j + 2, j] = 1 / h[j], -1 / h[j] - 1 / h[j + 1], 1 / h[j + 1]
            R[j, j] = (h[j] + h[j + 1]) / 3
            if j:
                R[j, j - 1] = R[j - 1, j] = h[j] / 6
        self.G = np.linalg.solve(R, Q.T)                         # second derivatives from the values
        K = Q @ self.G
        d, self.U = np.linalg.eigh((K + K.T) / 2)
        d[:2] = 0
        self.d = np.maximum(0, d)
        self.c = self.U.T @ y
        hi, lo = float(self.d[-1]), max(float(self.d[2]) if n > 2 else 1.0, 1e-300)
        self.range = math.log10(.003 / hi), max(math.log10(30 / lo), math.log10(.003 / hi) + 1)

    def at(self, k):
        """k: 0 through the points, 1 nearly straight -> (values, share of its own value in each)"""
        s = 1 / (1 + 10 ** (self.range[0] + k * (self.range[1] - self.range[0])) * self.d)
        return self.U @ (s * self.c), (self.U ** 2) @ s, s

    def best(self, floor):
        noise = _noise(self.x, self.v)
        cap, far = max(1.3 * noise, floor), max(5 * noise, 3 * floor)
        good, free = None, 0.0
        for k in np.linspace(0, 1, 61):
            g, h, _ = self.at(k)
            r = self.v - g
            # smoother than this leaves the points: a sharp peak must not be cut
            if k and (np.sqrt(np.mean(r * r)) > cap or np.abs(r).max() > far):
                break
            e = float(np.mean((r / np.maximum(1e-6, 1 - h)) ** 2))
            if good is None or e < good[0]:
                good = (e, float(k))
            if np.sqrt(np.mean(r * r)) < .7 * floor and np.abs(r).max() < 2 * floor:
                free = float(k)                                  # as smooth as the width of a pixel allows, at no cost
        return max(good[1], free)


def _spline_value(x, g, m, t):
    """Cubic pieces with values g and second derivatives m; straight beyond the ends."""
    t = np.asarray(t, float)
    k = np.clip(np.searchsorted(x, t) - 1, 0, len(x) - 2)
    h = x[k + 1] - x[k]
    a, b = (x[k + 1] - t) / h, (t - x[k]) / h
    v = a * g[k] + b * g[k + 1] + ((a ** 3 - a) * m[k] + (b ** 3 - b) * m[k + 1]) * h * h / 6
    s0 = (g[1] - g[0]) / (x[1] - x[0]) - (x[1] - x[0]) * m[1] / 6
    s1 = (g[-1] - g[-2]) / (x[-1] - x[-2]) + (x[-1] - x[-2]) * m[-2] / 6
    return np.where(t < x[0], g[0] + s0 * (t - x[0]), np.where(t > x[-1], g[-1] + s1 * (t - x[-1]), v))


def _local(x, y, t, n):
    """A straight line through the n nearest points, near ones count more."""
    t = np.atleast_1d(np.asarray(t, float))
    out = np.empty(len(t))
    for i, q in enumerate(t):
        d = np.abs(x - q)
        w = d[np.argpartition(d, min(n, len(x)) - 1)[:n]].max() * 1.0001 + 1e-300
        c = np.maximum(0, 1 - (d / w) ** 3) ** 3
        s = c.sum()
        if s <= 0:
            out[i] = y[d.argmin()]
            continue
        mx, my = (c @ x) / s, (c @ y) / s
        v = c @ (x - mx) ** 2
        out[i] = my + ((c @ ((x - mx) * (y - my))) / v * (q - mx) if v > 1e-12 * s else 0)
    return out


def _fft(x, y, cut, n=1024):
    g = np.linspace(x[0], x[-1], n)
    v = np.interp(g, x, y)
    l = v[0] + (v[-1] - v[0]) * np.linspace(0, 1, n)
    F = np.fft.rfft(np.r_[v - l, -(v - l)[::-1]])
    k = np.arange(len(F))
    F *= 1 / (1 + (k / cut) ** 8)                                # a soft edge, so that nothing rings
    return g, np.fft.irfft(F, 2 * n)[:n] + l


def _left_out(x, y, make, folds=8):
    """Typical error at points that the fit has not seen."""
    e, n = [], len(x)
    folds = min(folds, max(2, n // 3))
    for f in range(folds):
        t = np.arange(n) % folds == f
        t[0] = t[-1] = False
        if t.any() and (~t).sum() > 3:
            try:
                g = make(x[~t], y[~t])(x[t])
            except (np.linalg.LinAlgError, ValueError, FloatingPointError):
                return math.inf
            e += list(np.asarray(g) - y[t])
    e = np.array(e, float)
    return float(np.sqrt(np.mean(e ** 2))) if len(e) and np.isfinite(e).all() else math.inf


def smooth(points, how="spline", k=None, sx="linear", sy="linear", dot=0.0):
    """k: None chooses by itself, else 0 (close) to 1 (smooth). dot: the size of a pixel, in y after the logarithm."""
    x0, y0 = clean(points)
    x, y = there(x0, sx), there(y0, sy)
    q = np.isfinite(x) & np.isfinite(y)
    x, y, x0, y0 = x[q], y[q], x0[q], y0[q]
    if len(x) < 4:
        return None
    o = np.argsort(x)
    x, y = thin(x[o], y[o], 320)
    ax, bx, ay, by = x[0], x[-1] - x[0], y.min(), np.ptp(y) or 1.0
    if bx <= 0:
        return None
    u, v = (x - ax) / bx, (y - ay) / by
    floor = max(1.5 * dot / by, 1e-6)
    sd = None
    if how == "spline":
        s = _Spline(u, v)
        k = s.best(floor) if k is None else float(k)
        g, h, w = s.at(k)
        m = np.r_[0, s.G @ g, 0]
        f = lambda t: _spline_value(u, g, m, t)
        free = max(1.0, len(u) - float(h.sum()))
        var = max(float(((v - g) ** 2).sum()) / free, (dot / by) ** 2)  # nobody reads better than a pixel
        e = np.sqrt(np.maximum(0, (s.U ** 2) @ (w * w)) * var)
        sd = lambda t: np.interp(t, u, e)
    elif how == "local":
        sizes = np.unique(np.round(np.geomspace(3, max(4, len(u) * .8), 24)).astype(int))
        if k is None:
            e = [_left_out(u, v, lambda p, q, n=n: (lambda t: _local(p, q, t, n))) for n in sizes[:18]]
            k = int(np.argmin(e)) / max(1, len(sizes) - 1)
        n = int(sizes[int(round(k * (len(sizes) - 1)))])
        f = lambda t: _local(u, v, t, n)
    elif how == "fft":
        cuts = np.geomspace(max(12, len(u) * .9), 1.5, 30)
        if k is None:
            e = [_left_out(u, v, lambda p, q, c=c: (lambda t: np.interp(t, *_fft(p, q, c, 256)))) for c in cuts]
            k = int(np.argmin(e)) / 29
        g = _fft(u, v, float(cuts[int(round(k * 29))]))
        f = lambda t: np.interp(t, *g)
    else:
        k = 0.0
        f = lambda t: np.interp(t, u, v)

    def y_of(t):
        return back(ay + by * f((there(t, sx) - ax) / bx), sy)

    def sd_of(t):
        if sd is None:
            return None
        a, d = ay + by * f((there(t, sx) - ax) / bx), by * sd((there(t, sx) - ax) / bx)
        return np.abs(back(a + d, sy) - back(a - d, sy)) / 2
    r = Fit(y_of, x0, y0, sd_of)
    r.at, r.text, r.span = k, dict(SMOOTH)[how], (x0[0], x0[-1])
    return r


# ------------------------------------------------------------------ formulas
def least(f, x, y, starts, res=None, rounds=200):
    """Least squares for f(x, p) from several starting points -> (p, uncertainty, square sum) or None"""
    res = res or (lambda g: y - g)
    best = None
    for p0 in starts:
        p = np.array(p0, float)
        with np.errstate(all="ignore"):
            r = res(f(x, p))
            if not np.isfinite(r).all():
                continue
            e, lam = float(r @ r), 1e-2
            for _ in range(rounds):
                J = np.empty((len(x), len(p)))
                for k in range(len(p)):
                    h = 1e-6 * max(abs(p[k]), 1e-3 * abs(p0[k]) if p0[k] else 1e-6)
                    u = p.copy()
                    u[k] += h
                    J[:, k] = (r - res(f(x, u))) / h
                if not np.isfinite(J).all():
                    break
                w = np.maximum(1e-300, np.sqrt((J * J).sum(0)))   # every number counts the same, whatever its size
                A, g = (J / w).T @ (J / w), (J / w).T @ r
                was, better = e, False
                for _ in range(14):
                    try:
                        u = p + np.linalg.solve(A + lam * np.eye(len(p)), g) / w
                    except np.linalg.LinAlgError:
                        lam *= 10
                        continue
                    q = res(f(x, u))
                    if np.isfinite(q).all() and float(q @ q) < e:
                        p, r, e, lam, better = u, q, float(q @ q), max(1e-10, lam / 8), True
                        break
                    lam *= 6
                if not better or was - e <= 1e-12 * was:
                    break
        if best is None or e < best[2]:
            var = e / max(1, len(x) - len(p))
            try:
                with np.errstate(all="ignore"):
                    C = np.linalg.pinv(A, rcond=1e-13) * var
                    d = np.sqrt(np.maximum(0, np.diag(C))) / w
                    cov = C / np.outer(w, w)
            except (np.linalg.LinAlgError, UnboundLocalError):
                d, cov = np.full(len(p), np.nan), None
            best = (p, d, e, cov)
    return best


def itc(x, p):
    """Heat of one injection for one kind of site (Wiseman): height, sites n, c = n K M."""
    h, n, c = p
    if n <= 0 or c <= 0:
        return np.full(np.shape(x), np.nan)
    q, r = x / n, 1 / c
    return h * (.5 + (1 - q - r) / (2 * np.sqrt((1 + q + r) ** 2 - 4 * q)))


def _decay(n):
    def f(x, p):
        if any(p[2 * k + 1] <= 0 for k in range(n)):
            return np.full(np.shape(x), np.nan)
        return p[-1] + sum(p[2 * k] * np.exp(-(x - f.x0) / p[2 * k + 1]) for k in range(n))
    f.x0 = 0.0
    return f


def _span(x, y):
    return float(x[-1] - x[0]), float(np.ptp(y)) or 1.0


def _middle(x, y):
    """Where the curve is half way between its ends."""
    h = (y[0] + y[-1]) / 2
    k = np.flatnonzero(np.diff(np.sign(y - h)))
    return float(x[k[0]]) if len(k) else float((x[0] + x[-1]) / 2)


def _g_decay(n):
    def g(x, y):
        s, h = _span(x, y)
        a = float(y[0] - y[-1]) or h
        o = []
        for t in (.08, .25, .8):
            l = []
            for k in range(n):
                l += [a / n, s * t * 3.5 ** k]
            o.append(l + [float(y[-1])])
        return o
    return g


def _pos(x):
    return bool((x > 0).all())


FORMULAS = {
    "line": dict(name="Straight line", text="y = a + b\u00b7x", p=("a", "b"), f=lambda x, p: p[0] + p[1] * x, g=lambda x, y: [np.polyfit(x, y, 1)[::-1]]),
    "poly": dict(name="Polynomial", text="", p=(), f=None, g=None),
    "exp1": dict(name="Exponential decay", text="y = A\u00b7exp(\u2212x/\u03c4) + y0", p=("A", "\u03c4", "y0"), n=1),
    "exp2": dict(name="Two exponential decays", text="y = A1\u00b7exp(\u2212x/\u03c41) + A2\u00b7exp(\u2212x/\u03c42) + y0", p=("A1", "\u03c41", "A2", "\u03c42", "y0"), n=2),
    "exp3": dict(name="Three exponential decays", text="y = A1\u00b7exp(\u2212x/\u03c41) + A2\u00b7exp(\u2212x/\u03c42) + A3\u00b7exp(\u2212x/\u03c43) + y0",
                 p=("A1", "\u03c41", "A2", "\u03c42", "A3", "\u03c43", "y0"), n=3),
    "power": dict(name="Power law", text="y = a\u00b7x^b", p=("a", "b"), need=lambda x, y: _pos(x), f=lambda x, p: p[0] * np.where(x > 0, x, np.nan) ** p[1],
                  g=lambda x, y: [np.r_[np.exp(q[1]) * s, q[0]] for s in [np.sign(np.median(y)) or 1.0] for z in [y * s > 0] if z.sum() > 2 for q in [np.polyfit(np.log(x[z]), np.log(y[z] * s), 1)]] or [[1, 1]]),
    "log": dict(name="Logarithm", text="y = a + b\u00b7ln(x)", p=("a", "b"), need=lambda x, y: _pos(x), f=lambda x, p: p[0] + p[1] * np.log(np.where(x > 0, x, np.nan)),
                g=lambda x, y: [np.polyfit(np.log(x), y, 1)[::-1]]),
    "scurve": dict(name="S-curve", text="y = A2 + (A1 \u2212 A2) / (1 + exp((x \u2212 x0)/w))", p=("A1", "A2", "x0", "w"),
                   f=lambda x, p: p[1] + (p[0] - p[1]) / (1 + np.exp(np.clip((x - p[2]) / p[3], -500, 500))) if p[3] > 0 else np.full(np.shape(x), np.nan),
                   g=lambda x, y: [[y[0], y[-1], _middle(x, y), _span(x, y)[0] * t] for t in (.03, .1, .3)]),
    "bind": dict(name="Binding (Langmuir)", text="y = B\u00b7x / (K + x)", p=("B", "K"), f=lambda x, p: p[0] * x / (p[1] + x) if p[1] > 0 else np.full(np.shape(x), np.nan),
                 g=lambda x, y: [[y[np.abs(y).argmax()] * 1.2, max(1e-300, _span(x, y)[0] * t)] for t in (.05, .3, 1)]),
    "hill": dict(name="Binding (Hill)", text="y = B\u00b7x^n / (K^n + x^n)", p=("B", "K", "n"), need=lambda x, y: bool((x >= 0).all()),
                 f=lambda x, p: p[0] / (1 + (p[1] / np.where(x > 0, x, np.nan)) ** p[2]) if p[1] > 0 and p[2] > 0 and not (x == 0).any() else np.where(x > 0, p[0] / (1 + (p[1] / np.where(x > 0, x, 1)) ** p[2]), 0) if p[1] > 0 and p[2] > 0 else np.full(np.shape(x), np.nan),
                 g=lambda x, y: [[y[np.abs(y).argmax()] * 1.1, max(1e-300, _span(x, y)[0] * t), n] for t in (.1, .4) for n in (1, 2.5)]),
    "itc": dict(name="ITC, one kind of site", text="dQ/dX = \u0394H\u00b7[\u00bd + (1 \u2212 X/n \u2212 1/c) / (2\u00b7\u221a((1 + X/n + 1/c)\u00b2 \u2212 4X/n))]", p=("\u0394H", "n", "c"), f=itc,
                need=lambda x, y: bool((x >= 0).all()) and x[-1] > 0,
                g=lambda x, y: [[y[np.abs(y).argmax()], n, c] for n in (max(1e-9, _middle(x, y)), 1.0) for c in (2, 20, 200)]),
}


def _result(f, x, y, b, names, text, sy):
    p, d, e, cov = b

    def sd(t):
        if cov is None or not np.isfinite(cov).all():
            return None
        t = np.asarray(t, float)
        J = np.empty((len(t), len(p)))
        with np.errstate(all="ignore"):
            g = f(t, p)
            for k in range(len(p)):
                h = 1e-6 * max(abs(p[k]), 1e-9)
                u = p.copy()
                u[k] += h
                J[:, k] = (f(t, u) - g) / h
            v = np.sqrt(np.maximum(0, np.einsum("ij,jk,ik->i", J, cov, J)))
        return v if sy != "log" else None
    r = Fit(lambda t: f(np.asarray(t, float), p), x, y, sd)
    r.params, r.text = [(n, float(a), float(q)) for n, a, q in zip(names, p, d)], text
    return r if r.ok else None


def _way(y, sy):
    """On a logarithmic axis the distance on the paper counts, not the difference of the numbers."""
    if sy != "log" or not (y > 0).all():
        return None
    l = np.log10(y)

    def res(g):
        return l - np.log10(np.where(g > 0, g, np.nan))
    return res


def formula(points, how, degree=3, sy="linear"):
    """One of FORMULAS. None: it does not suit these points."""
    x, y = clean(points)
    q = FORMULAS[how]
    if len(x) < 3 or "need" in q and not q["need"](x, y):
        return None
    if how == "poly":
        n = int(degree)
        if len(x) < n + 2:
            return None
        m, s = (x[0] + x[-1]) / 2, (x[-1] - x[0]) / 2
        V = np.vander((x - m) / s, n + 1, increasing=True)
        c, *_ = np.linalg.lstsq(V, y, rcond=None)
        C = np.linalg.pinv(V.T @ V) * float(((y - V @ c) ** 2).sum()) / max(1, len(x) - n - 1)
        # the numbers belong to x itself, not to the shifted x of the calculation
        T = np.zeros((n + 1, n + 1))
        for j in range(n + 1):
            z = np.polynomial.polynomial.polypow([-m / s, 1 / s], j)
            T[:len(z), j] = z
        a, e = T @ c, np.sqrt(np.maximum(0, np.diag(T @ C @ T.T)))
        r = Fit(lambda t: np.vander((np.atleast_1d(t) - m) / s, n + 1, increasing=True) @ c, x, y,
                lambda t: np.sqrt(np.maximum(0, np.einsum("ij,jk,ik->i", *(lambda W: (W, C, W))(np.vander((np.atleast_1d(t) - m) / s, n + 1, increasing=True))))))
        r.params = [("a%d" % k, float(a[k]), float(e[k])) for k in range(n + 1)]
        r.text = "y = a0 + a1\u00b7x" + "".join(" + a%d\u00b7x^%d" % (k, k) for k in range(2, n + 1))
        return r
    x1, y1 = thin(x, y, 600)
    f, g = q.get("f"), q.get("g")
    if "n" in q:
        f, g = _decay(q["n"]), _g_decay(q["n"])
        f.x0 = 0.0 if x[0] >= 0 and x[0] < .5 * (x[-1] - x[0]) else float(x[0])
    if len(x1) <= len(q["p"]):
        return None
    res = _way(y1, sy)
    b = least(f, x1, y1, g(x1, y1), res)
    if not b:
        return None
    if q.get("n", 1) > 1:                                        # the fast one first
        p, d = b[0], b[1]
        o = sorted(range(q["n"]), key=lambda k: p[2 * k + 1])
        i = [j for k in o for j in (2 * k, 2 * k + 1)] + [len(p) - 1]
        b = (p[i], d[i], b[2], b[3][np.ix_(i, i)] if b[3] is not None else None)
    t = q["text"] if not getattr(f, "x0", 0) else q["text"].replace("\u2212x/", "\u2212(x \u2212 %.4g)/" % f.x0)
    return _result(f, x, y, b, q["p"], t, sy)


# ------------------------------------------------------------------ a formula of your own
CALLS = dict(exp=np.exp, ln=np.log, log=np.log10, log10=np.log10, sqrt=np.sqrt, sin=np.sin, cos=np.cos, tan=np.tan, arctan=np.arctan, atan=np.arctan, sinh=np.sinh, cosh=np.cosh, tanh=np.tanh, abs=np.abs)
FIXED = dict(pi=math.pi)
_OPS = {ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply, ast.Div: np.divide, ast.Pow: np.power}


class OwnFormula:
    """"a*exp(-x/b) + c": x is the axis, every other name is a number to be found. Nothing but arithmetic is ever run."""

    def __init__(self, text):
        t = text.strip()
        if "=" in t:
            t = t.split("=", 1)[1]
        t = t.replace("^", "**").replace("\u2212", "-").replace("\u00b7", "*").replace("\u00d7", "*").strip()
        if not t or len(t) > 300:
            raise ValueError("Type a formula, for example a*exp(-x/b) + c")
        try:
            self.tree = ast.parse(t, mode="eval").body
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            raise ValueError("This formula cannot be read. Write every multiplication with *, for example a*x + b.") from None
        self.names, self.has_x = [], False
        self._check(self.tree)
        if not self.has_x:
            raise ValueError("The formula needs an x.")
        if not self.names:
            raise ValueError("The formula needs at least one letter besides x, for example a*x.")
        if len(self.names) > 10:
            raise ValueError("At most 10 unknown numbers are possible.")

    def _check(self, n):
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            self._check(n.left), self._check(n.right)
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            self._check(n.operand)
        elif isinstance(n, ast.Constant) and type(n.value) in (int, float):
            if not abs(n.value) < 1e300:
                raise ValueError("A number in the formula is too large.")
        elif isinstance(n, ast.Name):
            if n.id == "x":
                self.has_x = True
            elif n.id in CALLS:
                raise ValueError("Write %s with brackets, for example %s(x)." % (n.id, n.id))
            elif n.id not in FIXED and n.id not in self.names:
                self.names.append(n.id)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.keywords and len(n.args) == 1:
            if n.func.id not in CALLS:
                raise ValueError("\u201c%s\u201d is not known. You can use: %s." % (n.func.id, ", ".join(CALLS)))
            self._check(n.args[0])
        else:
            raise ValueError("Only numbers, letters, + - * / ^ and functions such as exp(x) are possible.")

    def _run(self, n, v):
        if isinstance(n, ast.BinOp):
            return _OPS[type(n.op)](self._run(n.left, v), self._run(n.right, v))
        if isinstance(n, ast.UnaryOp):
            q = self._run(n.operand, v)
            return -q if isinstance(n.op, ast.USub) else q
        if isinstance(n, ast.Constant):
            return np.float64(n.value)
        if isinstance(n, ast.Name):
            return v[n.id]
        return CALLS[n.func.id](self._run(n.args[0], v))

    def __call__(self, x, p):
        with np.errstate(all="ignore"):
            r = self._run(self.tree, dict(FIXED, x=x, **{n: np.float64(q) for n, q in zip(self.names, p)}))
        return np.broadcast_to(np.asarray(r, float), np.shape(x))


def own(points, text, start=None, sy="linear"):
    """start: {name: number}. Raises ValueError with a sentence for the person."""
    f = OwnFormula(text)
    x, y = clean(points)
    if len(x) <= len(f.names):
        raise ValueError("There are fewer points than unknown numbers.")
    x1, y1 = thin(x, y, 600)
    start = start or {}
    s, h = _span(x, y)
    tries = [[float(start.get(n, 1.0)) for n in f.names]]
    if len(start) < len(f.names):                                # sizes that occur in the data are good guesses
        rng = np.random.default_rng(3)
        pool = [1.0, .1, 10.0, s, s / 5, h, float(np.median(x)), float(y[0]), float(y[-1]), -1.0, -h]
        cand = [[float(start[n]) if n in start else float(rng.choice(pool)) for n in f.names] for _ in range(300)]
        res = _way(y1, sy) or (lambda g: y1 - g)
        score = []
        for c in cand:
            with np.errstate(all="ignore"):
                r = res(f(x1, c))
                score.append(float(np.mean(r * r)) if np.isfinite(r).all() else math.inf)
        tries += [cand[k] for k in np.argsort(score)[:12] if math.isfinite(score[k])]
    b = least(f, x1, y1, tries, _way(y1, sy))
    r = b and _result(f, x, y, b, f.names, "y = " + ast.unparse(f.tree).replace(" ** ", "^").replace("**", "^").replace(" * ", "\u00b7"), sy)
    if not r:
        raise ValueError("No fit was found. Give starting values that are nearer to the answer.")
    return r


# ------------------------------------------------------------------ which one suits
def left_out(points, make, folds=6):
    """The typical error at points that a fit did not see: small is good, and it cannot be cheated with more freedom."""
    x, y = thin(*clean(points), 120)

    def m(a, b):
        r = make(list(zip(a, b)))
        if r is None:
            raise ValueError
        return r.y
    return _left_out(x, y, m, folds)


def round_step(span, want=200):
    """A plain step (1, 2 or 5 times a power of ten) that gives about so many points."""
    if not span or not math.isfinite(span):
        return 1.0
    e = 10.0 ** math.floor(math.log10(span / want))
    return min((e * k for k in (1, 2, 5, 10)), key=lambda s: abs(math.log(span / s / want)))


def even(a, b, step):
    """a, a+step, ... up to b, without rounding dust."""
    n = int(math.floor((b - a) / step + 1e-6)) + 1
    d = max(0, min(15, 2 - math.floor(math.log10(abs(step))))) if step else 0
    return np.round(a + step * np.arange(max(0, n)), d + 1)
