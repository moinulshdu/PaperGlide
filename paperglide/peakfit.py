"""Peaks: finds them and fits their position, height and width by least squares."""
from __future__ import annotations

import math

import numpy as np

LN2 = math.log(2)
SHAPES = ("gauss", "lorentz", "mixed")


def shape(p, s, x):
    """p: dict(at, high, wide, part); wide: full width at half height, part: Lorentz share"""
    u = (np.asarray(x, float) - p["at"]) / p["wide"]
    g, l = np.exp(-4 * LN2 * u * u), 1 / (1 + 4 * u * u)
    return p["high"] * (g if s == "gauss" else l if s == "lorentz" else p["part"] * l + (1 - p["part"]) * g)


def area(p, s):
    g, l = p["high"] * p["wide"] * math.sqrt(math.pi / (4 * LN2)), p["high"] * p["wide"] * math.pi / 2
    return g if s == "gauss" else l if s == "lorentz" else p["part"] * l + (1 - p["part"]) * g


def value(r, s, x):
    x = np.asarray(x, float)
    return r["b0"] + r["b1"] * x + sum(shape(p, s, x) for p in r["peaks"])


def _smooth(y, r):
    w = 1 - np.abs(np.arange(-r, r + 1)) / (r + 1.0)
    return np.convolve(y, w, "same") / np.convolve(np.ones(len(y)), w, "same")


def _width(x, y, k, base):
    half = base + (y[k] - base) / 2
    i = j = k
    while i > 0 and y[i] > half:
        i -= 1
    while j < len(x) - 1 and y[j] > half:
        j += 1
    a, b = x[k] - x[i], x[j] - x[k]
    if y[i] > half:
        a = b
    if y[j] > half:
        b = a
    w = min(a, b) * 2
    return w if w > 0 else (x[-1] - x[0]) / 10


def hills(x, y0, least=.02):
    """Hills that rise clearly over the valleys beside them, the highest first."""
    n, out = len(x), []
    if n < 7:
        return out
    y = _smooth(y0, max(1, n // 150))
    lo, hi = y.min(), y.max()
    if hi <= lo:
        return out
    for i in range(1, n - 1):
        if not (y[i] > y[i - 1] and y[i] >= y[i + 1]):
            continue
        j = i
        while j < n - 1 and y[j + 1] == y[i]:
            j += 1
        if j < n - 1 and y[j + 1] > y[i]:
            continue
        l = np.nonzero(y[:i] > y[i])[0]
        r = np.nonzero(y[i + 1:] > y[i])[0]
        l, r = y[(l[-1] + 1 if len(l) else 0):i + 1].min(), y[i:(i + 1 + r[0] if len(r) else n)].min()
        up = y[i] - max(l, r)
        if up >= least * (hi - lo):
            out.append(dict(at=float(x[(i + j) // 2]), high=float(y[i] - lo), wide=float(_width(x, y, i, max(lo, y[i] - 2 * up))), part=.5))
    return sorted(out, key=lambda p: -p["high"])


def run(x0, y0, peaks, s, base):
    """base: 0 none, 1 flat, 2 sloped. Works in units of the data's own ranges (Levenberg-Marquardt). None: no fit."""
    n, per, np_ = len(x0), 4 if s == "mixed" else 3, len(peaks)
    m = np_ * per + base
    if n <= m or not np_:
        return None
    xa, xs, ya = x0[0], x0[-1] - x0[0], y0.min()
    ys = y0.max() - ya
    if xs <= 0 or ys <= 0:
        return None
    if not base:
        ya = 0.0
    x, y = (x0 - xa) / xs, (y0 - ya) / ys
    v = []
    for q in peaks:
        v += [(q["at"] - xa) / xs, max(.02, q["high"] / ys), math.log(max(.004, min(1.5, q["wide"] / xs)))] + ([0.0] if s == "mixed" else [])
    v = np.array(v + [0.0] * base)

    def get(v, k):
        return dict(at=v[k * per], high=v[k * per + 1], wide=math.exp(v[k * per + 2]), part=1 / (1 + math.exp(-v[k * per + 3])) if s == "mixed" else 0.0)

    def rest(v):
        f = sum(shape(get(v, k), s, x) for k in range(np_))
        if base:
            f = f + v[np_ * per]
        if base > 1:
            f = f + v[np_ * per + 1] * x
        return y - f

    def jac(v, r):
        J = np.empty((n, m))
        for k in range(m):
            h = 1e-6 * max(1.0, abs(v[k]))
            u = v.copy()
            u[k] += h
            J[:, k] = (r - rest(u)) / h
        return J.T @ J, J.T @ r
    r = rest(v)
    e, lam = float(r @ r), 1e-3
    most = np.array(([.2, 1, 1.2, 1.2][:per]) * np_ + [np.inf] * base)
    lo = np.array(([-.5, 0, -6.5, -6][:per]) * np_ + [-np.inf] * base)
    hi = np.array(([1.5, np.inf, 1.4, 6][:per]) * np_ + [np.inf] * base)
    for _ in range(120):
        H, g = jac(v, r)
        was, better = e, False
        for _ in range(12):
            try:
                d = np.linalg.solve(H + np.diag(lam * np.maximum(1e-9, np.diag(H))), g)
            except np.linalg.LinAlgError:
                lam *= 10
                continue
            u = np.clip(v + np.clip(d, -most, most), lo, hi)
            q = rest(u)
            f = float(q @ q)
            if f < e:
                v, e, r, lam, better = u, f, q, max(1e-9, lam / 6), True
                break
            lam *= 5
        if not better or was - e < 1e-10 * was:
            break
    H, g = jac(v, r)
    var = e / max(1, n - m)
    try:
        inv = np.diag(np.linalg.inv(H + np.diag(1e-12 + 1e-10 * np.diag(H)))) * var
    except np.linalg.LinAlgError:
        inv = np.zeros(m)
    err = np.sqrt(np.maximum(0, inv))
    out = []
    for k in range(np_):
        q = get(v, k)
        q.update(d_at=err[k * per] * xs, d_high=err[k * per + 1] * ys, d_wide=err[k * per + 2] * q["wide"] * xs, d_part=err[k * per + 3] * q["part"] * (1 - q["part"]) if s == "mixed" else 0.0)
        q.update(at=xa + q["at"] * xs, high=q["high"] * ys, wide=q["wide"] * xs)
        q["area"] = area(q, s)
        out.append({a: float(b) for a, b in q.items()})
    c0, c1 = (v[np_ * per] if base else 0.0), (v[np_ * per + 1] if base > 1 else 0.0)
    b1 = c1 * ys / xs
    t = float(((y - y.mean()) ** 2).sum())
    r = dict(peaks=sorted(out, key=lambda p: p["at"]), b0=float(ya + c0 * ys - b1 * xa), b1=float(b1), r2=1 - e / t if t > 0 else 0.0)
    return r if all(math.isfinite(q["at"] + q["high"] + q["wide"]) for q in out) else None


def fit(points, count=0, s="gauss", base=1):
    """points: [(x, y)]. count 0: as many peaks as are seen; more than that: the next one starts where the fit is worst. None: no fit."""
    p = np.array(sorted((float(a), float(b)) for a, b in points if math.isfinite(a) and math.isfinite(b)))
    if len(p) < 8:
        return None
    if len(p) > 500:
        p = p[np.arange(500) * (len(p) - 1) // 499]
    x, y = p[:, 0], p[:, 1]
    h = hills(x, y)
    if not h:
        k, lo = int(y.argmax()), y.min()
        h = [dict(at=float(x[k]), high=float(y[k] - lo), wide=float(_width(x, y, k, lo)), part=.5)]
    count = count or min(6, len(h))
    r = run(x, y, h[:count], s, base)
    while r and len(r["peaks"]) < count:
        d = _smooth(y - value(r, s, x), max(2, len(x) // 60))
        tops = sorted((i for i in range(1, len(x) - 1) if d[i] > d[i - 1] and d[i] >= d[i + 1] and d[i] > 0), key=lambda i: -d[i])[:4] or [int(d.argmax())]
        best = None
        for t in tops:
            w = sum(q["wide"] for q in r["peaks"]) / len(r["peaks"])
            z = run(x, y, r["peaks"] + [dict(at=float(x[t]), high=max(float(d[t]) * 2, .1 * r["peaks"][0]["high"]), wide=w * .6, part=.5)], s, base)
            if z and (best is None or z["r2"] > best["r2"]):
                best = z
        if not best:
            break
        r = best
    return r
