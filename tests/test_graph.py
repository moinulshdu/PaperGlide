"""Reading a graph: tracing, rulers, fits, new points, straightening and saved work."""
import math
import os

import numpy as np
import pytest

from test_160 import app, wait, win  # noqa: F401

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtTest import QTest

from paperglide import curvefit as C
from paperglide import graphread as G
from paperglide.fitwindow import FitDialog
from paperglide.graphdialog import Canvas, GraphDialog

X = np.linspace(0, 2, 600)
BOX = (100, 40, 800, 540)                                        # x from 0 to 2, y from 0 to 1
WORDS = [("%g" % v, 100 + 350 * v - 10, 550, 100 + 350 * v + 10, 566) for v in (0, .5, 1, 1.5, 2)] + [("%g" % v, 60, 540 - 500 * v - 8, 88, 540 - 500 * v + 8) for v in (0, .5, 1)]
px = lambda x, y: (100 + 350 * x, 540 - 500 * y)
step = C.itc


def draw(curves, bars=None):
    im = QImage(860, 600, QImage.Format.Format_RGB888)
    im.fill(QColor("#ffffff"))
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#111111"), 2))
    p.drawRect(100, 40, 700, 500)
    for v in (0, .5, 1, 1.5, 2):
        p.drawLine(QPointF(px(v, 0)[0], 540), QPointF(px(v, 0)[0], 548))
    for v in (0, .5, 1):
        p.drawLine(QPointF(92, px(0, v)[1]), QPointF(100, px(0, v)[1]))
    for y, style, color in curves:
        if style == "dots":
            p.setBrush(QColor(color))
            for k in range(20, 600, 60):
                q = QPointF(*px(X[k], y[k]))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(q, 6, 6)
                if bars:
                    p.setPen(QPen(QColor(color), 2))
                    p.drawLine(q - QPointF(0, 500 * bars), q + QPointF(0, 500 * bars))
            continue
        q = QPen(QColor(color), 2.4)
        if style == "dash":
            q.setDashPattern([4, 2.5])
        p.setPen(q)
        p.setBrush(Qt.BrushStyle.NoBrush)
        t = QPainterPath(QPointF(*px(X[0], y[0])))
        for a, b in zip(X[1:], y[1:]):
            t.lineTo(*px(a, b))
        p.drawPath(t)
    p.end()
    return im


def pixels(im):
    return np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 3].reshape(im.height(), im.width(), 3).copy()


def share(g, y):
    """How much of a true curve was followed by the best traced one."""
    best = 0
    for c in g["curves"]:
        d = np.array(G.data_of(c, g["x"], g["y"]))
        best = max(best, float(np.mean(np.abs(d[:, 1] - np.interp(d[:, 0], X, y)) < .015)) if len(d) > 100 else 0)
    return best


ONE, STEEP, LOW = step(X, (1, 1, 5)), step(X, (.95, 1, 300)), step(X, (1, 1, .5))
PEAK = .1 + .8 * np.exp(-((X - 1.2) / .08) ** 2) + .3 * np.exp(-X / .4)


def test_black_lines_that_cross():
    for styles in (("line", "dash", "dash"), ("line", "line", "line")):
        a = pixels(draw([(ONE, styles[0], "#111111"), (STEEP, styles[1], "#111111"), (LOW, styles[2], "#111111")]))
        g = G.read_graph(a, WORDS)
        assert len(g["curves"]) == 3 and all(share(g, y) > .95 for y in (ONE, STEEP, LOW)), styles


def test_no_double_curves_and_no_hooks():
    g = G.read_graph(pixels(draw([(ONE, "line", "#111111"), (LOW, "line", "#2b5fa8"), (STEEP, "dash", "#b03a2e")])), WORDS)
    assert len(g["curves"]) == 3
    for c in g["curves"]:
        y = [p[1] for p in c["points"]]
        assert abs(y[0] - y[3]) < 12 and abs(y[-1] - y[-4]) < 12


def test_spikes_stay():
    y = .1 + .7 / (1 + ((X - 1) / .004) ** 2)
    c = max(G.read_graph(pixels(draw([(y, "line", "#111111")])), WORDS)["curves"], key=lambda c: len(c["points"]))
    assert min(p[1] for p in c["points"]) < px(0, .6)[1]


def test_error_bars():
    a = pixels(draw([(ONE, "dots", "#111111")], .06))
    g = G.read_graph(a, WORDS)
    c = g["curves"][0]
    assert len(g["curves"]) == 1 and c["kind"] == "points" and len(c["points"]) == 10
    c["points"], n = G.error_bars(a, c["color"], c["points"])
    d, b = G.data_of(c, g["x"], g["y"]), G.bars_of(c, g["x"], g["y"])
    assert n == 10 and all(abs(v[1] - e[0] - .06) < .008 and abs(e[1] - v[1] - .06) < .008 for v, e in zip(d, b))


def test_area_and_snap():
    a = pixels(draw([(ONE, "line", "#111111")]))
    x0, x1 = px(.5, 0)[0], px(1, 0)[0]
    g = G.read_graph(a, WORDS, [(x0, 0, x1, 600, True)])
    d = G.data_of(g["curves"][0], g["x"], g["y"])
    assert .49 < d[0][0] < .53 and .97 < d[-1][0] < 1.01
    g = G.read_graph(a, WORDS, [(x0, 0, x1, 600, False)])
    assert not any(.52 < q[0] < .98 for c in g["curves"] for q in G.data_of(c, g["x"], g["y"]))
    u, v = px(.7, float(np.interp(.7, X, ONE)))
    s = G.snap(a, u + 1, v + 6, 9, "#111111")
    assert abs(s[1] - v) < 1.6 and G.snap(a, u, v - 60, 9) == (u, v - 60)
    assert G.printed_line(a, BOX, [px(t, float(np.interp(t, X, ONE))) for t in (.2, .5, .9, 1.4)], WORDS)
    assert G.printed_line(a, BOX, [px(t, .95) for t in (.8, 1.1, 1.4, 1.7)], WORDS) is None


def test_straighten():
    a = pixels(draw([(ONE, "line", "#111111")]))
    t, M = G.turned(a, -.04)
    assert abs(G.tilt(t) - .04) < .003 and G.tilt(a) == 0
    b, N = G.turned(t, G.tilt(t))
    assert share(G.read_graph(b, G.moved_words(WORDS, N @ M)), ONE) > .95
    c = [(130, 30), (780, 60), (740, 580), (110, 550)]
    M = G._through([(100, 40), (800, 40), (800, 540), (100, 540)], c)
    q, N = G.squared(G.warp(a, M, 860, 600), [c[2], c[0], c[3], c[1]])
    assert share(G.read_graph(q, G.moved_words(WORDS, N @ M)), ONE) > .95
    with pytest.raises(ValueError):
        G.squared(a, [(1, 1), (2, 2), (3, 3), (4, 4)])


def test_smooth_keeps_peaks():
    r = np.random.default_rng(4)
    x = np.sort(np.r_[.01, 1.2, 1.99, r.uniform(.01, 1.99, 45)])
    y = np.interp(x, X, PEAK) + r.normal(0, .004, len(x))
    f = C.smooth(list(zip(x, y)), dot=.002)
    assert abs(f.y([1.2])[0] - PEAK.max()) < .03 and np.isfinite(f.sd(np.array([1.0]))).all()
    for how in ("local", "fft", "join"):
        assert C.smooth(list(zip(x, y)), how).ok
    assert C.smooth([(1, 1), (2, 2)]) is None


def test_formulas_find_their_numbers():
    x = np.linspace(.02, 4, 80)
    for how, f, want in (("exp1", 3 * np.exp(-x / .8) + .2, (3, .8, .2)), ("scurve", 1 / (1 + np.exp((x - 2) / .3)), (1, 0, 2, .3)), ("bind", 4 * x / (.5 + x), (4, .5)),
                         ("power", 2 * x ** -.5, (2, -.5)), ("log", 1 + 2 * np.log(x), (1, 2)), ("itc", C.itc(x, (-9, 1.1, 40)), (-9, 1.1, 40)), ("line", 1 - 2 * x, (1, -2))):
        r = C.formula(list(zip(x, f)), how)
        assert all(abs(p[1] - w) < 1e-3 * max(1, abs(w)) for p, w in zip(r.params, want)), how
    r = C.formula(list(zip(x + 300, 2 + x - 3 * x ** 2)), "poly", 2)
    assert r.r2 > .999999 and abs(r.params[2][1] + 3) < 1e-4
    assert C.formula([(-1, 1), (0, 2), (1, 3), (2, 4)], "log") is None


def test_own_formula():
    x = np.linspace(0, 50, 60)
    r = C.own(list(zip(x, 3 * np.exp(-x / 9) + .5)), "y = a*exp(-x/b) + c")
    assert [round(p[1], 3) for p in r.params] == [3, 9, .5]
    for bad in ("__import__('os').system('x')", "x.real*a", "a", "x", "a*x+", "(lambda: 1)()", "a*x if a else 1", "a*foo(x)", "9" * 299 + "*x*a*b*c", "exp"):
        with pytest.raises(ValueError):
            C.own(list(zip(x, x)), bad)


def test_even_points():
    assert C.even(400, 401, .1).tolist() == [400, 400.1, 400.2, 400.3, 400.4, 400.5, 400.6, 400.7, 400.8, 400.9, 401] and C.round_step(1.98) == .01


def open_graph(win, curves, bars=None):
    d = GraphDialog(win, draw(curves, bars), "light", str(win._dir()), WORDS, paper="Paper")
    d.show()
    app.processEvents(), app.processEvents()
    return d


def test_window(win, tmp_path):
    d = open_graph(win, [(ONE, "line", "#111111"), (LOW, "dash", "#111111")])
    cv = d.cv
    assert len(d.curves) == 2 and d.curves[0]["show"] != d.curves[1]["show"]
    pic = cv.im.rect()
    for a, i, r, t, ok in cv.chips():                            # no number stands on the picture
        assert ok and (r.top() > pic.height() * cv.k if a == "x" else r.right() < 0)
    at = lambda x, y: QPoint(int(x * cv.k) + Canvas.LEFT, int(y * cv.k))
    d._add()
    u, v = px(.7, float(np.interp(.7, X, ONE)))
    QTest.mouseClick(cv, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(u, v + 5))
    p = cv.curve()["points"]
    assert len(p) == 1 and abs(p[0][1] - v) < 2
    was = p[0][1]
    d._tool("move")
    QTest.keyClick(cv, Qt.Key.Key_Up)
    assert cv.curve()["points"][0][1] < was
    QTest.keyClick(cv, Qt.Key.Key_Delete)
    assert not cv.curve()["points"]
    d.undo(), d.undo()
    assert abs(cv.curve()["points"][0][1] - was) < 1e-6
    d._framed((px(.5, 0)[0], 0, px(1, 0)[0], 600, True))
    assert d.areas and max(q[0] for i in range(len(d.curves)) for q in d.data(i)) < 1.02
    d.undo()
    assert not d.areas and len(d.curves) == 3
    for k in ("xlsx", "csv", "txt"):
        d._save(k, str(tmp_path / ("a." + k)))
    t = open(tmp_path / "a.txt").read().splitlines()
    assert "\t" in t[0] and len(t) > 100 and os.path.getsize(tmp_path / "a.xlsx") > 2000
    f = str(tmp_path / "w.pgraph")
    d._save_work(f)
    im, w = GraphDialog.read_work(f)
    e = GraphDialog(win, im, "light", paper=w["paper"], work=w)
    assert e.data(0) == d.data(0) and e.paper == "Paper" and len(e.curves) == 3
    e.close(), d.close()
    with pytest.raises(ValueError):
        GraphDialog.read_work(str(tmp_path / "a.txt"))
    win.open_graph(f)
    assert len(win.graph.curves) == 3
    win.graph.close()


def test_turn_and_bars_in_the_window(win):
    d = open_graph(win, [(ONE, "dots", "#111111")], .06)
    assert d.b_bars.isVisible()
    d._bars()
    assert len(d.tables()[0][0]) == 4 and len(d.tables()[0][1]) == 4
    a, M = G.turned(d.a, -.03)
    d._new_picture(a, M, "")
    d._turn()
    assert d.x.ready and abs(G.tilt(d.a)) < .003
    d.undo(), d.undo()
    assert d.cv.im is d.img and len(d.curves[0]["points"][0]) == 5
    d.close()


def test_fit_window(win, tmp_path):
    d = open_graph(win, [(PEAK, "line", "#111111")])
    d._add()
    xs = np.r_[np.linspace(.02, 1.05, 14), 1.12, 1.29, np.linspace(1.4, 1.98, 8)]    # no point at the top of the peak
    d.cv.curve()["points"] = [[*px(x, float(np.interp(x, X, PEAK))), False] for x in xs]
    d._refresh()
    d._fit_curve()
    f = d._fd
    app.processEvents()
    assert f.line is not None and f.b_add.isEnabled() and f.cv.warn
    off = abs(f.r.y([1.2])[0] - PEAK.max())
    f.fill()
    assert len(f.pts) > len(xs) and not f.cv.warn and abs(f.r.y([1.2])[0] - PEAK.max()) < min(.03, off)
    d.undo()
    assert len(f.pts) == len(xs)
    d.redo()
    err = [abs(b - np.interp(a, X, PEAK)) for a, b, _ in f.new]
    assert len(err) > 150 and max(err) < .04 and abs(f.new[1][0] - f.new[0][0] - .01) < 1e-9
    f._by("own")
    f.e_own.setText("0.5, 1.2 1.9")
    f.fresh()
    assert [round(q[0], 3) for q in f.new] == [.5, 1.2, 1.9]
    f._by("count")
    assert len(f.new) == 200
    for m in ("formula", "peaks", "own", "smooth"):
        f._mode(m)
        f.grab()
    f._view("plot"), f.grab(), f._view("graph")
    f.compare()
    assert f.rows and f.rows[0][2].startswith("smooth:")
    f._use("formula:poly/6")
    assert f.which.currentData() == "poly" and f.deg.value() == 6
    f._mode("smooth")
    for k in ("xlsx", "csv", "txt", "png"):
        f.save(str(tmp_path / ("f." + k)))
        assert os.path.getsize(tmp_path / ("f." + k)) > 500
    n = len(d.curves)
    f._to_graph()
    assert len(d.curves) == n + 1
    f.close(), d.close()


def test_fit_without_a_graph(win):
    x = np.linspace(0, 10, 100)
    f = FitDialog(win, win, "Cut", list(zip(x, np.exp(-((x - 4) / 1.2) ** 2))), "x", "y")
    f.show()
    f._mode("peaks")
    assert abs(f.r.params[0][1] - 4) < 1e-3 and math.isfinite(f.r.r2)
    f.grab(), f.close()
