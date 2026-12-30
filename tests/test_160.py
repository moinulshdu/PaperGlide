"""Saved audio, heard lines, citations, plots of colors, peaks, printing, and sync of sound."""
import io
import json
import math
import os
import shutil
import sys
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
import tempfile  # noqa: E402

os.environ.setdefault("PAPERGLIDE_HOME", tempfile.mkdtemp(prefix="paperglide-home-"))

from fake_google import SETUP, Google  # noqa: E402

from paperglide import citecard, colorfield, graphread, papers, peakfit, plots, printing  # noqa: E402
from paperglide import sync as S  # noqa: E402
from paperglide.app import make_app  # noqa: E402
from paperglide.store import Store, decode, encode  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or make_app(["paperglide"])


def wait(f, s=20):
    t = time.time()
    while time.time() - t < s:
        app.processEvents()
        if f():
            return True
        time.sleep(.004)
    return False


@pytest.fixture()
def win(tmp_path):
    from paperglide.window import Window
    p = str(tmp_path / "A paper.pdf")
    shutil.copy(os.path.join(HERE, "science.pdf"), p)
    w = Window()
    w._no_fetch = True
    w.resize(1200, 800)
    w.show()
    w.open_files([p])
    assert wait(lambda: w.doc.ready and w.doc.index.done and w.doc.text(0) is not None and w.papers.pid(w.doc))
    yield w
    w._force = True
    w.close()


def test_spans():
    l = papers.add_span([], 10, 20)
    l = papers.add_span(l, 40, 50)
    assert papers.add_span(l, 19, 41) == [[10, 50]] and papers.covered(l, 0, 45) == 15
    assert papers.was_heard(l, 38, 52) and not papers.was_heard(l, 20, 40)
    assert papers.union({"0": [[1, 5]]}, {"0": [[4, 9]], "3": [[2, 4]]}) == {"0": [[1, 9]], "3": [[2, 4]]}
    assert papers.good_ears({"0": [[5, 1]]}) is None and papers.good_ears({"x": []}) is None


def test_store(tmp_path):
    st = Store(str(tmp_path / "audio"))
    if not st.usable:
        pytest.skip("no MP3 here")
    a = (np.sin(np.arange(24000) / 20) * .3).astype(np.float32)
    assert abs(len(decode(encode(a))) - len(a)) < 3000
    st.write("p" * 16, "0" * 24, encode(a))
    b = st.pack("p" * 16, ["0" * 24], dict(x=1))
    other = Store(str(tmp_path / "other"))
    other.unpack("p" * 16, b)
    assert set(other.names("p" * 16)) == {"0" * 24}
    for bad in (b"", b"PGA1", b[:50], b"x" * 500):
        with pytest.raises((ValueError, KeyError, IndexError, TypeError)):
            Store(str(tmp_path / "bad")).unpack("p" * 16, bad)


def test_heard_in_the_window(win):
    w, d = win, win.doc
    pid = w.papers.pid(d)
    pt = d.text(0)
    w.papers.played(d, dict(page=0, a=5, b=len(pt.text) // 2, kind="text"))
    assert w.papers.heard_share(pid) > 0 and papers.side_lines(pt, w.papers.spans(d, 0), [(0, len(pt.text))])
    w.show_marks("show_heard", True)
    w.set["listened"][d.path] = [0, 60, ""]
    assert w._stopped(d) == (0, 60) and w.view._stop_rect(0, pt)
    w.view.grab()
    r = w.view._stop_rect(0, pt)
    assert w.view.on_stop((0, (r[0] + r[2]) / 2, (r[1] + r[3]) / 2)) and not w.view.on_stop((0, 300, 300))
    w.set["show_heard"] = False
    w._show_ears()
    assert w.view.ears is None and not w.view.on_stop((0, (r[0] + r[2]) / 2, (r[1] + r[3]) / 2))
    w.set["show_heard"] = True
    w._show_ears()
    w.papers.save()
    assert json.load(open(os.path.join(w.papers.dir, pid + ".json")))["p"]
    w.mark_unheard(pid, ask=False)
    assert w.papers.heard_share(pid) == 0 and d.path not in w.set["listened"] and not d.dirty


def test_heard_goes_with_its_page(win):
    w = win
    d = w.open_files([shutil.copy(os.path.join(HERE, "sample.pdf"), os.path.join(os.path.dirname(w.doc.path), "more.pdf"))])
    assert wait(lambda: d.ready and w.papers.pid(d)) and d.n > 1
    pid = w.papers.pid(d)
    assert wait(lambda: d.text(0) is not None)
    w.papers.played(d, dict(page=0, a=5, b=90, kind="text"))
    w.reorder([(i, 0) for i in list(range(1, d.n)) + [0]])
    assert wait(lambda: str(d.n - 1) in w.papers.heard_of(pid)["p"] and "0" not in w.papers.heard_of(pid)["p"])


def test_order_of_preparing(win):
    W, P = win.papers.worker, win.papers
    here = win.doc.path
    for k in "abc":
        P.recs[k * 16] = dict(sk=dict(n=1, s=[], i=k), path=here, name=k, title="", pages=3, opened=ord(k))
        P.by_doc[k] = k * 16
    own = P.pid(win.doc)
    P.recs[own]["noauto"] = True
    assert [q[0] for q in W.order()] == ["c", "b", "a"]
    win.set["prepare_now"] = "a" * 16                            # what was begun is finished first
    assert [q[0] for q in W.order()] == ["a", "c", "b"]
    win.set["prepare_first"] = ["b" * 16]
    assert [q[0] for q in W.order()] == ["b", "a", "c"]
    W.place(["c" * 16], ["b" * 16, "a" * 16], 1)
    assert [q[0] for q in W.order()] == ["c", "b", "a"]
    win.set["prepare_first"], win.set["prepare_order"] = [], []
    for k in "abc":
        P.by_doc.pop(k), P.recs.pop(k * 16)


def test_lists_and_windows(win):
    from paperglide.audiowindow import numbers, percent
    from paperglide.listwindows import QueueDialog
    w = win
    pid = w.papers.pid(w.doc)
    assert percent(1) == "\u2713" and percent(.351) == "35 %"
    w.papers.played(w.doc, dict(page=0, a=5, b=400, kind="text"))
    n = numbers(w.papers, pid)
    assert n[0][0] == "phones" and "heard" in n[0][2]
    assert w.names_of(w.doc.path)[1] == "A paper"
    for t in ("left", "top"):
        w.set_tabs(t)
        w.grab()
    q = QueueDialog(w, [w.doc.path], [], False)
    q.show(), q.grab(), q.close()


def test_citation_numbers():
    assert citecard.spread("[3\u20136, 9]") == [3, 4, 5, 6, 9] and citecard.spread("12") == [12] and citecard.spread("5-3") == []


def test_bare_reference_list():
    from paperglide.analysis import DocIndex, PageIndex
    ix = DocIndex()
    p = PageIndex(4)
    p.maybe = [(1, 4, (0, 0, 1, 1)), (7, 4, (0, 5, 1, 6))] + [(k, 4, (0, 10 * k, 90, 10 * k + 9)) for k in range(1, 31)]
    ix.add(p)
    assert len(ix.listed()) == 30 and ix.find("ref", "17") == (4, (0, 170, 90, 179))


def picture():
    """A plot of colors with a bar, drawn by hand: x 0 to 10, y 0 to 5, value x + 2 y from 0 to 20."""
    a = np.full((400, 620, 3), 255, np.uint8)
    lut = lambda t: np.stack([255 * t, 255 * (1 - abs(2 * t - 1)), 255 * (1 - t)], -1).round().astype(np.uint8)
    yy, xx = np.mgrid[0:300, 0:400]
    a[40:340, 80:480] = lut((xx / 400 * 10 + (1 - yy / 300) * 10) / 20)
    a[40:340, 520:545] = lut(1 - np.arange(300) / 300)[:, None]
    for x0, y0, x1, y1 in ((79, 39, 481, 341), (519, 39, 546, 341)):
        a[y0, x0:x1] = a[y1 - 1, x0:x1] = 0
        a[y0:y1, x0] = a[y0:y1, x1 - 1] = 0
    w = [("0", 76, 350, 84, 362), ("5", 276, 350, 284, 362), ("10", 472, 350, 488, 362), ("0", 60, 334, 68, 346), ("5", 60, 34, 68, 46), ("0", 552, 334, 560, 346), ("10", 552, 184, 568, 196), ("20", 552, 34, 568, 46)]
    return a, w


def test_plot_of_colors(win, tmp_path):
    a, words = picture()
    d = colorfield.field(a, words)
    assert d and d["upright"] and all(d[k].ready for k in "xyz")
    b = d["box"]
    x = colorfield.values(d["x"], b[0] + (np.arange(d["nx"]) + .5) * (b[2] - b[0]) / d["nx"])
    y = colorfield.values(d["y"], b[1] + (np.arange(d["ny"]) + .5) * (b[3] - b[1]) / d["ny"])
    z = colorfield.values(d["z"], d["pos"])
    X, Y = np.meshgrid(x, y)
    assert np.nanmax(np.abs(z - X - 2 * Y)) < .5 and np.isnan(z).mean() < .02
    assert colorfield.field(np.full((200, 300, 3), 255, np.uint8)) is None
    by_hand = colorfield.field(a, words, (80, 40, 480, 340), (514, 35, 551, 346))
    assert abs(by_hand["bar"][1] - 40) < 3 and by_hand["filled"] > .9
    from PySide6.QtGui import QImage
    im = QImage(a.tobytes(), 620, 400, 620 * 3, QImage.Format.Format_RGB888).copy()
    g = plots.FieldDialog(win, im, a, words, d, "A paper")
    g.show(), g.grab()
    assert g.way == "x" and len(g.line) > 200
    g.save_all(str(tmp_path / "a.csv")), g.save_all(str(tmp_path / "a.xlsx"))
    rows = open(tmp_path / "a.csv", encoding="utf-8-sig").read().split("\n")
    q = [float(v) for v in rows[5000].split(",")]
    assert abs(q[2] - q[0] - 2 * q[1]) < .5
    g.close()


def test_peaks():
    x = np.linspace(0, 100, 400)
    g = lambda c, w, h: h * np.exp(-4 * math.log(2) * ((x - c) / w) ** 2)
    r = peakfit.fit(list(zip(x, 2 + g(40, 12, 5) + g(62, 15, 2))))
    assert [round(p["at"]) for p in r["peaks"]] == [40, 62] and abs(r["peaks"][0]["wide"] - 12) < .1 and abs(r["b0"] - 2) < .05 and r["r2"] > .999
    l = 3 / (1 + 4 * ((x - 50) / 10) ** 2)
    r = peakfit.fit(list(zip(x, l)), 1, "lorentz", 0)
    assert abs(r["peaks"][0]["area"] - 3 * 10 * math.pi / 2) < .1
    assert peakfit.fit([(1, 2), (2, 3)]) is None and peakfit.fit([(k, 1) for k in range(30)]) is None


def test_curves_and_sizes(win, tmp_path):
    pts = [(k / 10, math.sin(k / 10)) for k in range(100)]
    assert plots.keep_curve(win, None, "A", "paper 1", pts, ask=False) and plots.keep_curve(win, None, "B", "paper 2", pts[:50], ask=False)
    w = plots.CompareWindow(win)
    w.show()
    for k in ("top", "stack", "asis"):
        w._way(k)
        w.grab()
    w.save(str(tmp_path / "c.xlsx")), w.save(str(tmp_path / "c.png"))
    assert os.path.getsize(tmp_path / "c.xlsx") > 1000 and len(w.tables()[0][1]) == 101
    w.l.setCurrentRow(0), w.drop()
    assert [c["name"] for c in win.set["curves"]] == ["B"]
    w.close()
    v = [1, 2, 2, 3, 3, 3, 4, 4, 5]
    assert sum(q[2] for q in plots.bins(v)) == 9 and plots.sizes(v)["mean"] == 3
    s = plots.SizesWindow(win, "A paper", v, "nm")
    s.show(), s.grab(), s.close()


def test_pages_to_print():
    assert printing.parse_pages("1-3, 5", 9) == [0, 1, 2, 4] and printing.parse_pages("7-", 9) == [6, 7, 8] and printing.parse_pages("-2 4", 9) == [0, 1, 3]
    for bad in ("", "x", "0", "3-1", "12"):
        with pytest.raises(ValueError):
            printing.parse_pages(bad, 9)
    o = dict(printing.DEFAULT)
    c = {i: (0, 0, 612, 792) for i in range(5)}
    for per, n in ((1, 5), (2, 3), (4, 2), (6, 1), (9, 1)):
        l = printing.sheets(list(range(5)), c, dict(o, per=per))
        assert len(l) == n
        for w, h, cells in l:
            for _, _, (x, y, cw, ch) in cells:
                assert x > 11 and y > 11 and x + cw < w - 11 and y + ch < h - 11 and abs(cw / ch - 612 / 792) < .001
    assert printing.sheets([0], c, dict(o, per=2))[0][0] == 792                    # two pages: the sheet lies
    assert printing.back_order(5, False) == [1, 3, None] and printing.back_order(4, True) == [3, 1]


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_print_as_pdf(win, tmp_path, turn):
    import pikepdf
    import pypdfium2
    src = str(tmp_path / "turned.pdf")
    with pikepdf.open(os.path.join(HERE, "science.pdf")) as p:
        for q in p.pages:
            q.obj.Rotate = turn
            q.obj.CropBox = pikepdf.Array([20, 30, 580, 760])
        p.save(src)
    w = win
    w.open_files([src])
    d = w.doc
    assert wait(lambda: d.ready and d.index.done and d.text(0) is not None)
    d.add(dict(page=0, kind="highlight", color="#ffd23f", quads=[(60, 190, 200, 230)], quote="", note=""))
    w.print_doc()
    g = w._printw
    assert wait(lambda: g.layout_)
    out = str(tmp_path / "out.pdf")
    g._pdf(out)
    assert wait(lambda: os.path.exists(out))
    a = d.eng.call(lambda e, j: e.render(g.files[True] or d.id, 0, 1.0) if False else e.render(d.id, 0, 1.0), 30)
    r = pypdfium2.PdfDocument(out)
    assert len(r) == d.n and r[0].get_textpage().get_text_range().strip()
    # the printed page looks like the page on the screen
    q = printing.sheets([0], {0: (0, 0, *map(float, d.sizes[0]))}, dict(g.o), g.margin)[0]
    x, y, cw, ch = q[2][0][2]
    im = np.asarray(r[0].render(scale=1).to_pil().convert("L").crop((int(x), int(y), int(x + cw), int(y + ch))).resize((a.width() // 4, a.height() // 4)), float)
    from paperglide.window import _pixels
    from PIL import Image
    b = np.asarray(Image.fromarray(_pixels(a)).convert("L").resize((a.width() // 4, a.height() // 4)), float)
    assert np.corrcoef(im.ravel(), b.ravel())[0, 1] > .6
    assert not d.path.endswith("out.pdf")
    d.undo()


def test_sound_and_lines_travel():
    g = Google()
    got = []

    def run(s, gen):
        r = None
        while True:
            try:
                q = gen.send(r)
            except StopIteration:
                return
            r = None
            if "method" in q:
                r = g.handle(q)
                r["body"] = r["body"] if isinstance(r["body"], (str, bytes)) else str(r["body"])
            elif q.get("take"):
                s.take()
    a, b = (S.Sync(None, None, n, lambda: 1_800_000_000_000) for n in ("A", "B"))
    for s in (a, b):
        run(s, s.sign_in(SETUP))
        run(s, s.run())
    run(a, a.account())
    assert a.who == "old@example.com"
    sk = dict(n=9, s=["%08x" % k for k in range(10)], i="z")
    assert a.set_ears(sk, 0, {"0": [[1, 90]]}) and not a.set_ears(sk, 0, {"0": [[1, 90]]})
    run(a, a.run()), run(b, b.run())
    assert b.ears(sk) == (0, {"0": [[1, 90]]})
    have = {"a": True, "b": False}
    p = lambda k: dict(id=a._paper(sk), voice="af_heart", which="0a1b2c3d", count=3, whole=lambda: have[k], send=True, pack=lambda: b"\x00\xffsound", take=lambda x: (got.append(x), have.__setitem__("b", True)))
    run(a, a.audio([p("a")], 100))
    assert len(g.sounds) == 1 and len(g.devices) == 2
    n = len(g.log)
    run(a, a.audio([p("a")], 100))
    assert len(g.log) == n + 1                                   # nothing new: only the list
    run(b, b.audio([p("b")], 100))
    assert got == [b"\x00\xffsound"] and len(g.sounds) == 1
    run(a, a.audio([dict(p("a"), which="11112222")], 0))         # no space: it says so and stays quiet
    assert "full" in a.audio_note and len(g.sounds) == 1
    run(a, a.audio([dict(p("a"), which="11112222")], 100))
    assert [f["name"][-12:-4] for f in g.sounds.values()] == ["11112222"]           # the older one is gone
    run(b, b.audio([], 100, (a._paper(sk),)))
    assert not g.sounds


def test_axis_marks():
    """A number belongs to its own mark, also when the plot is dark at the axis."""
    a, words = picture()
    x, y, _, _ = graphread.find_axes(a, (79, 39, 481, 340), words)
    assert x.ready and abs((480 - x.k["a"]) / x.k["b"] - 10) < .1
