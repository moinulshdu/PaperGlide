"""A plot whose colors are the third value: finds the plot and its color bar, and turns every color back into a place on the bar.

Positions are pixels of the picture; boxes are (x0, y0, x1, y1), the last ones not included.
"""
from __future__ import annotations

import numpy as np

from . import graphread as G


class Pic:
    def __init__(self, a):
        self.a = a = np.asarray(a)[..., :3]
        self.H, self.W = a.shape[:2]
        self.hi, self.lo = a.max(2).astype(np.int16), a.min(2).astype(np.int16)
        self.dark = (self.hi < 150) & (self.hi - self.lo < 60)
        self.vivid = self.hi - self.lo >= 28


def _pass(m, r, grow):
    """The largest or the smallest of 2 r + 1 neighbours, both ways."""
    for ax in (1, 0):
        n = m.shape[ax]
        c = np.concatenate([np.zeros((m.shape[0], 1) if ax else (1, m.shape[1]), np.int32), np.cumsum(m, ax, dtype=np.int32)], ax)
        k = np.arange(n)
        a, b = np.maximum(0, k - r), np.minimum(n, k + r + 1)
        s = np.take(c, b, ax) - np.take(c, a, ax)
        m = s > 0 if grow else s == ((b - a) if ax else (b - a)[:, None])
    return m


def _label(m):
    """[(x0, y0, x1, y1, pixels)] of the areas that hang together."""
    H, W = m.shape
    p = np.zeros((H, W + 2), np.int8)
    p[:, 1:-1] = m
    d = np.diff(p, axis=1)
    ys, s = np.nonzero(d == 1)
    e = np.nonzero(d == -1)[1]
    n = len(ys)
    par = list(range(n))

    def root(k):
        while par[k] != k:
            par[k] = par[par[k]]
            k = par[k]
        return k
    first = np.searchsorted(ys, np.arange(H + 1))
    sl, el = s.tolist(), e.tolist()
    for y in range(1, H):
        i, i1, j, j1 = int(first[y - 1]), int(first[y]), int(first[y]), int(first[y + 1])
        while i < i1 and j < j1:
            if sl[i] < el[j] and sl[j] < el[i]:
                a, b = root(i), root(j)
                if a != b:
                    par[max(a, b)] = min(a, b)
            if el[i] < el[j]:
                i += 1
            else:
                j += 1
    if not n:
        return []
    r = np.array([root(k) for k in range(n)])
    u, inv = np.unique(r, return_inverse=True)
    out = np.zeros((len(u), 5), np.int64)
    out[:, :2] = 1 << 30
    np.minimum.at(out[:, 0], inv, s)
    np.minimum.at(out[:, 1], inv, ys)
    np.maximum.at(out[:, 2], inv, e)
    np.maximum.at(out[:, 3], inv, ys + 1)
    np.add.at(out[:, 4], inv, e - s)
    return [tuple(int(v) for v in q) for q in out]


def blobs(p, any_=False):
    """Colored areas; thin black lines between them do not cut them apart."""
    m = p.lo < 240 if any_ else p.vivid
    m = _pass(_pass(m, 3, True), 3, False)
    out = [list(q) for q in _label(m) if q[4] > 60]
    if any_:                                                     # marks and numbers that touch the bar are not a part of it
        ink = p.lo < 240
        for q in out:
            for turn in (0, 1):
                w, h = q[2] - q[0], q[3] - q[1]
                col = (h > w) == (turn == 0)
                full = (lambda k: ink[q[1]:q[3], k].mean() > .6) if col else (lambda k: ink[k, q[0]:q[2]].mean() > .6)
                a, b = (0, 2) if col else (1, 3)
                while q[b] - q[a] > 4 and not full(q[a]):
                    q[a] += 1
                while q[b] - q[a] > 4 and not full(q[b] - 1):
                    q[b] -= 1
            q[4] = min(q[4], (q[2] - q[0]) * (q[3] - q[1]))
    return sorted((tuple(q) for q in out), key=lambda q: -q[4])


def _median(v):
    """The middle one, the higher of two."""
    return np.sort(v, axis=0)[len(v) // 2]


def along(p, b, up):
    """The colors along the bar, one for each pixel of its length. Marks and lines on the bar are taken out."""
    x0, y0, x1, y1 = b
    w = x1 - x0 if up else y1 - y0
    c0 = w // 4
    c1 = max(c0 + 1, w - w // 4)
    s = p.a[y0:y1, x0 + c0:x0 + c1].transpose(1, 0, 2) if up else p.a[y0 + c0:y0 + c1, x0:x1]
    o = _median(s).astype(np.float32)
    n = len(o)
    r = max(2, min(4, n // 60))
    return np.stack([_median(o[max(0, k - r):k + r + 1]) for k in range(n)]) if n else o


def _gap(a, b):
    return np.sqrt(((np.asarray(a, np.float32) - np.asarray(b, np.float32)) ** 2).sum(-1))


def colors(l):
    n, c = 1, l[0]
    for q in l:
        if _gap(q, c) > 16:
            n, c = n + 1, q
    return n


def even(p, b, up):
    """The share of cross-sections that have one color."""
    x0, y0, x1, y1 = b
    n, w = (y1 - y0, x1 - x0) if up else (x1 - x0, y1 - y0)
    good = all_ = 0
    for k in range(n // 20, n - n // 20, max(1, n // 60)):
        c = []
        for j in range(3):
            q = w * (j + 1) // 4
            x, y = (x0 + q, y0 + k) if up else (x0 + k, y0 + q)
            if not (0 <= x < p.W and 0 <= y < p.H):
                return 0
            c.append(p.a[y, x].astype(np.float32))
        all_ += 1
        good += _gap(c[0], c[1]) < 22 and _gap(c[1], c[2]) < 22
    return good / all_ if all_ else 0


def tidy(p, b, up, grow):
    """The bar without its black outline; a white or black end is found through the outline that goes on beside it."""
    k0, k1, q0, q1 = (b[1], b[3], b[0], b[2]) if up else (b[0], b[2], b[1], b[3])
    dark = p.dark if up else p.dark.T                            # [along, across]
    lo = p.lo if up else p.lo.T
    K, Q = dark.shape
    if grow:
        most = (k1 - k0) * 2 // 3

        def side(k, q, s):
            return 0 <= k < K and any(0 <= q + s * d < Q and dark[k, q + s * d] for d in range(-2, 6))
        for s in (-1, 1):
            k, n = (k0 - 1 if s < 0 else k1), 0
            while n < most and side(k, q0, -1) and side(k, q1 - 1, 1):
                if dark[k, q0:q1].sum() > .8 * (q1 - q0) and not (side(k + 6 * s, q0, -1) and side(k + 6 * s, q1 - 1, 1)):
                    break
                k += s
                n += 1
            if n > 2:
                if s < 0:
                    k0 = k + 1
                else:
                    k1 = k

    def line(across, k):
        v = (dark[k, q0:q1] if 0 <= k < K else ()) if across else (dark[k0:k1, k] if 0 <= k < Q else ())
        return len(v) > 0 and v.mean() > .75

    def paper(across, k):
        v = (lo[k, q0:q1] if 0 <= k < K else ()) if across else (lo[k0:k1, k] if 0 <= k < Q else ())
        return len(v) > 0 and (v > 246).mean() > .75
    most = max(3, (q1 - q0) // 3)
    if not grow:                                                 # drawn by hand: first the paper around it, up to the outline
        def trim(k, s, across):
            lim = (k1 - k0) // 3 if across else (q1 - q0) * 2 // 5
            at, j, n = -1, k, 0
            while n < lim:
                if line(across, j):
                    at = j
                elif at >= 0:
                    break
                elif not paper(across, j):
                    at = j - s
                    break
                j += s
                n += 1
            return at + s if at >= 0 or n < lim else k
        q0 = trim(q0, 1, False)
        q1 = trim(q1 - 1, -1, False) + 1
        k0 = trim(k0, 1, True)
        k1 = trim(k1 - 1, -1, True) + 1
    for _ in range(most):
        if not line(False, q0):
            break
        q0 += 1
    for _ in range(most):
        if not line(False, q1 - 1):
            break
        q1 -= 1
    for _ in range(5):
        if not line(True, k0):
            break
        k0 += 1
    for _ in range(5):
        if not line(True, k1 - 1):
            break
        k1 -= 1
    return (q0, k0, q1, k1) if up else (k0, q0, k1, q1)


def find_bar(p, l, plot):
    """-> (bar, upright) or None"""
    best, got = 0, None
    pw, ph = plot[2] - plot[0], plot[3] - plot[1]
    for v in (True, False):
        c = []
        for b in l:
            w, h = b[2] - b[0], b[3] - b[1]
            out = b[0] >= plot[2] - 3 or b[2] <= plot[0] + 3 or b[1] >= plot[3] - 3 or b[3] <= plot[1] + 3
            t = w if v else h
            if out and b[4] >= .55 * w * h and 5 <= t <= .2 * max(pw, ph):
                c.append(b)
        for i, q in enumerate(c):                                # a white middle cuts the bar in two
            b = q[:4]
            for j, d in enumerate(c):
                if j == i:
                    continue
                s, t = (0, 1) if v else (1, 0)
                same = abs(d[s] - b[s]) < 5 and abs(d[s + 2] - b[s + 2]) < 5
                free = max(d[t], b[t]) - min(d[t + 2], b[t + 2])
                if same and free < .3 * (d[t + 2] - d[t] + b[t + 2] - b[t]):
                    b = (min(b[0], d[0]), min(b[1], d[1]), max(b[2], d[2]), max(b[3], d[3]))
            g = tidy(p, b, v, True)
            n, w = (g[3] - g[1], g[2] - g[0]) if v else (g[2] - g[0], g[3] - g[1])
            if w < 3 or n < 3 * w or n < .3 * (ph if v else pw):
                continue
            k, e = colors(along(p, g, v)), even(p, g, v)
            if k < 5 or e < .75:
                continue
            if e * min(k, 12) * n > best:
                best, got = e * min(k, 12) * n, (g, v)
    return got


def stairs(l, at0):
    """Does the bar go in steps? Then the edges between them, as places along it."""
    n, a, flat, slip, r = len(l), 0, 0, 0.0, []
    for k in range(1, n + 1):
        if k == n or _gap(l[k], l[a]) > 6:
            if k - a >= max(4, n // 50):
                r.append((a, k))
                flat += k - a
                slip += float(_gap(l[a + (k - a) // 4], l[k - 1 - (k - a) // 4]))
            a = k
    if not 2 <= len(r) <= 40 or flat < .75 * n or slip / len(r) > 1.6:
        return []
    return [float(at0)] + [at0 + (r[k - 1][1] + r[k][0]) / 2 for k in range(1, len(r))] + [float(at0 + n)]


def places(px, l, at0):
    """Colors [N, 3] -> places along the bar, or -1 when the bar has no such color."""
    key = (px[:, 0].astype(np.int64) << 16) | (px[:, 1].astype(np.int64) << 8) | px[:, 2]
    u, inv = np.unique(key, return_inverse=True)
    c = np.stack([u >> 16, u >> 8 & 255, u & 255], 1).astype(np.float32)
    n = len(l)
    a, d = l, np.zeros_like(l)
    d[:-1] = l[1:] - l[:-1]
    m = (d * d).sum(1)
    flat = m <= .01
    out = np.empty(len(c))
    for s in range(0, len(c), 4096):
        q = c[s:s + 4096]
        e = q[:, None, :] - a[None]
        d0 = np.sqrt((e * e).sum(2))
        f = np.clip((e * d[None]).sum(2) / np.where(flat, 1, m), 0, 1)
        f[:, flat] = 0
        z = e - f[..., None] * d[None]
        dd = np.sqrt((z * z).sum(2))
        dd = np.where(d0 <= dd, d0, dd)
        f = np.where(d0 <= dd, 0, f)
        k = d0.argmin(1)                                         # beside the nearest color of the bar only
        far = np.abs(np.arange(n)[None] - k[:, None]) > 5
        dd[far] = 1e9
        b = dd.argmin(1)
        r = np.arange(len(q))
        out[s:s + 4096] = np.where(dd[r, b] > 26, -1, at0 + b + f[r, b] + .5)
    return out[inv]


def _around(o, r):
    """The neighbours of each cell in one stack; outside: -1."""
    q = np.pad(o, r, constant_values=-1)
    H, W = o.shape
    return np.stack([q[y:y + H, x:x + W] for y in range(2 * r + 1) for x in range(2 * r + 1)])


def read(p, plot, bar, up, most=240):
    """-> dict(box, bar, upright, nx, ny, pos [ny, nx], steps, filled)"""
    l = along(p, bar, up)
    at0 = bar[1] if up else bar[0]
    b = (max(0, plot[0]), max(0, plot[1]), min(p.W, plot[2]), min(p.H, plot[3]))
    w, h = b[2] - b[0], b[3] - b[1]
    cell = max(2.0, max(w, h) / most)
    nx, ny = max(1, int(w / cell + .5)), max(1, int(h / cell + .5))
    v = places(p.a[b[1]:b[3], b[0]:b[2]].reshape(-1, 3), l, at0).reshape(h, w)
    ci = np.minimum(nx - 1, ((np.arange(w) + 1) * nx - 1) // w)
    cj = np.minimum(ny - 1, ((np.arange(h) + 1) * ny - 1) // h)
    cells = (cj[:, None] * nx + ci[None]).ravel()
    v = v.ravel()
    all_ = np.bincount(cells, minlength=nx * ny)
    ok = v >= 0
    o = np.lexsort((v[ok], cells[ok]))
    cs, vs = cells[ok][o], v[ok][o]
    cnt = np.bincount(cs, minlength=nx * ny)
    start = np.concatenate([[0], np.cumsum(cnt)[:-1]])
    pos = np.full(nx * ny, -1.0)
    good = (cnt > 0) & (cnt * 5 >= all_ * 2)
    pos[good] = vs[(start + cnt // 2)[good]]
    pos = pos.reshape(ny, nx)
    filled = float(good.mean())
    # A color between a black line and the area beside it can be on the bar too: single cells that fit neither side go.
    s = _around(pos, 2)
    n = (s >= 0).sum(0)
    s = np.sort(np.where(s < 0, np.inf, s), 0)
    med = np.take_along_axis(s, np.minimum(n // 2, 24)[None], 0)[0]
    odd = (pos >= 0) & (np.abs(pos - np.where(n > 0, med, 0)) > .06 * (bar[3] - bar[1] if up else bar[2] - bar[0]))
    pos = np.where(odd, np.where(n > 7, med, -1), pos)
    for _ in range(4):                                           # lines and small letters inside the plot are filled from beside
        s = _around(pos, 1)
        n = (s >= 0).sum(0)
        q = np.pad(pos >= 0, 5)
        H, W = pos.shape
        see = lambda dy, dx: np.any([q[5 + dy * k:5 + dy * k + H, 5 + dx * k:5 + dx * k + W] for k in range(1, 6)], 0)
        fill = (pos < 0) & (n >= 3) & (see(0, -1) & see(0, 1) | see(-1, 0) & see(1, 0))
        if not fill.any():
            break
        pos = np.where(fill, np.where(s >= 0, s, 0).sum(0) / np.maximum(1, n), pos)
    st = stairs(l, at0)
    if st:                                                       # one color stands for a range: its middle is shown
        e = np.array(st)
        k = np.clip(np.searchsorted(e, pos, "right") - 1, 0, len(e) - 2)
        pos = np.where(pos < 0, -1, (e[k] + e[k + 1]) / 2)
    return dict(box=b, bar=tuple(bar), upright=up, nx=nx, ny=ny, pos=pos, steps=st, filled=filled)


def find(p, frame):
    l = blobs(p)
    inked = 0
    if frame and frame[2] > frame[0] and frame[3] > frame[1]:
        q = (slice(max(0, frame[1] + 3), min(p.H, frame[3] - 2), 2), slice(max(0, frame[0] + 3), min(p.W, frame[2] - 2), 2))
        inked = float((p.vivid[q] | (p.lo[q] < 250)).mean()) if p.vivid[q].size else 0
    filled = inked > .5
    if not l and not filled:
        return None
    b = tuple(frame) if filled else l[0][:4]
    if not filled:
        w, h = b[2] - b[0], b[3] - b[1]
        if w < .22 * p.W or h < .22 * p.H or l[0][4] < .4 * w * h:
            return None
        for q in l:
            if q[4] > .1 * l[0][4] and q[0] >= b[0] - 4 and q[2] <= b[2] + 4 and q[3] > b[1] - 12 and q[1] < b[3] + 12:
                b = (b[0], min(b[1], q[1]), b[2], max(b[3], q[3]))
    got = find_bar(p, l, b) or find_bar(p, blobs(p, True), b)
    if not got and filled and l:                                 # the frame may hold the bar as well
        q = l[0]
        w, h = q[2] - q[0], q[3] - q[1]
        if w > .3 * (b[2] - b[0]) and q[2] < b[2] - .08 * (b[2] - b[0]) and q[4] > .5 * w * h:
            got = find_bar(p, [z for z in l if z[0] >= q[2] + 2 and z[2] <= b[2] + 3], q[:4])
            if got:
                b = q[:4]
    if not got:
        return None
    r = read(p, b, *got)
    return r if r["filled"] > .3 else None


def field(a, words=(), frame=None, bar=None, up=None):
    """Reads a picture as a plot of colors. None: there is no color bar. x, y and z are graphread.Axis; z belongs to places along the bar."""
    p = Pic(a)
    if bar is not None:
        f = (max(0, frame[0]), max(0, frame[1]), min(p.W, frame[2]), min(p.H, frame[3]))
        g = (max(0, bar[0]), max(0, bar[1]), min(p.W, bar[2]), min(p.H, bar[3]))
        if f[2] - f[0] < 4 or f[3] - f[1] < 4 or g[2] - g[0] < 3 or g[3] - g[1] < 3:
            return None
        up = g[3] - g[1] > g[2] - g[0] if up is None else up
        g = tidy(p, g, up, False)
        if g[2] - g[0] < 2 or g[3] - g[1] < 2:
            return None
        r = read(p, f, g, up)
    else:
        r = find(p, frame or G.find_box(p.a))
        if r is None:
            return None
    words = [tuple(w) for w in words]
    z, used = G.bar_axis(p.a, r["bar"], r["upright"], words)
    rest = [w for w in words if w not in used]
    x, y, xt, yt = G.find_axes(p.a, G.on_lines(p.a, r["box"]), rest)
    r.update(x=x, y=y, z=z, xtitle=xt, ytitle=yt)
    return r


def values(ax, pos):
    """Places -> values of an axis; nan where there is none."""
    pos = np.asarray(pos, float)
    if not ax.ready:
        return np.full(pos.shape, np.nan)
    with np.errstate(all="ignore"):
        t = (pos - ax.k["a"]) / ax.k["b"]
        v = 10.0 ** np.clip(t, -300, 300) if ax.scale == "log" else 1 / t if ax.scale == "inverse" else t
    return np.where(pos < 0, np.nan, v)


def step_range(r, pos):
    """When the bar goes in steps, a color is a range: (from, to) as places, or None"""
    s = r["steps"]
    for a, b in zip(s, s[1:]):
        if a <= pos <= b:
            return a, b
    return None
