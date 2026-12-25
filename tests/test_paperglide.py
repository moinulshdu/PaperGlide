"""Run: python -m pytest tests   (uses no screen)"""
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
sys.path.insert(0, os.path.dirname(HERE))
import tempfile  # noqa: E402

os.environ["PAPERGLIDE_HOME"] = tempfile.mkdtemp(prefix="paperglide-home-")

import pikepdf  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from paperglide import analysis, saver  # noqa: E402
from paperglide import textlayout as T  # noqa: E402
from paperglide.app import make_app  # noqa: E402

app = make_app(["paperglide"])


def wait(f, s=20):
    t = time.time()
    while time.time() - t < s:
        app.processEvents()
        if f():
            return True
        time.sleep(.004)
    return False


@pytest.fixture()
def pdf(tmp_path):
    p = str(tmp_path / "sample.pdf")
    shutil.copy(os.path.join(HERE, "sample.pdf"), p)
    return p


@pytest.fixture()
def win(pdf):
    from paperglide.window import Window
    w = Window()
    w.resize(1300, 850)
    w.show()
    w.open_files([pdf])
    assert wait(lambda: w.doc.ready and w.doc.index.done and w.doc.text(0) is not None)
    yield w
    w._force = True
    w.close()


def selection(pt):
    return pt.text.find("In the strong"), pt.text.find("effective masses,") + 17


def test_exact_selection_text(win):
    pt = win.doc.text(0)
    a, b = selection(pt)
    t = T.clean_text(pt, a, b)
    assert t.startswith("In the strong confinement limit, the first transition is E(R)")
    assert t.endswith("are the effective masses,")


def test_exact_selection_picture(win):
    """The words before the first and after the last selected word are not in the picture."""
    d, pt = win.doc, win.doc.text(0)
    a, b = selection(pt)
    shape = [(0, r, h) for r, h in T.shape_of(pt, a, b)]
    im = d.eng.call(win.compose(d, shape, 300, False))
    k = 300 / 72
    r = shape[0][1]
    before = pt.box[a - 12:a - 2]
    x, y = int((before[:, 0].min() - r[0]) * k), int((before[:, 1].min() - r[1]) * k)
    w = int((before[:, 2].max() - before[:, 0].min()) * k)
    assert all(im.pixelColor(i, j).lightness() > 250 for i in range(x, x + w, 3) for j in range(max(0, y), y + 28, 3))
    inside = pt.box[a:a + 6]
    x = int((inside[:, 0].min() - r[0]) * k)
    assert any(im.pixelColor(i, j).lightness() < 90 for i in range(x, x + 60) for j in range(max(0, y), y + 36))
    assert abs(im.dotsPerMeterX() - 300 / .0254) < 2


def test_contents_figures_equations(win):
    d = win.doc
    assert [t for _, t, _, _ in d.outline][:3] == ["Introduction", "Theory", "Effective mass model"]
    assert [(f[0], f[1]) for f in d.index.figures] == [("Figure", "1"), ("Table", "1")]
    assert [e[0] for e in d.index.equations] == ["1", "2"]
    assert "2.1 Effective mass model" in [h[1] for h in d.index.headings()]
    assert d.index.doi == "10.1234/sample.2026.001"


def test_table(win):
    f = next(f for f in win.doc.index.figures if f[0] == "Table")
    assert wait(lambda: win.doc.text(f[2]) is not None)
    assert T.table(win.doc.text(f[2]), f[3]) == [["Sample", "Radius (nm)", "Peak (nm)"], ["A", "1.2", "480"], ["B", "1.8", "530"], ["C large", "2.6", "590"]]


def test_back_returns_exactly(win):
    v = win.view
    v.jump(1, 200, record=False)
    y = v.verticalScrollBar().value()
    v.show_rect(0, (300, 400, 500, 440))
    assert v.verticalScrollBar().value() != y and v.back
    v.go_back()
    assert v.verticalScrollBar().value() == y and not v.back


def test_markup_save_and_reload(win, pdf):
    d, v = win.doc, win.view
    pt = d.text(0)
    a, b = selection(pt)
    v.sel = ((0, a), (0, b))
    v.mark_selection("highlight", "#ffd23f")
    items = [dict(page=0, kind="ink", color="#1d5fb4", width=2, paths=[[(np.float64(100), 400), (140, 380), (180, 420)]]),
             dict(page=0, kind="arrow", color="#c2410c", width=2, points=[(60, 500), (260, 540)]),
             dict(page=0, kind="text", color="#0b5f66", size=14, rect=(60, 560, 280, 600), text="\u0127\u03c9 \u2192 text")]
    d.add(*items)
    assert d.dirty
    win.save()
    assert wait(lambda: not d.dirty and all(x.get("origin") is not None for x in d.annots))
    got, _ = saver.read_annotations(pdf)
    assert sorted(x["kind"] for x in got) == ["arrow", "highlight", "ink", "text"]
    assert next(x for x in got if x["kind"] == "text")["text"] == "\u0127\u03c9 \u2192 text"
    with pikepdf.open(pdf) as q:
        assert all("/AP" in x for x in q.pages[0].Annots if str(x.Subtype) != "/Link")


def test_undo_and_recovery(win):
    d = win.doc
    d.add(dict(page=0, kind="rect", color="#ff0000", rect=(300, 600, 400, 650)))
    d.write_recovery()
    r = d.recovery()
    assert r and len(r["annots"]) == 1
    d.undo()
    assert not d.annots and not d.dirty
    d.restore(json.loads(json.dumps(r)))
    assert d.annots[0]["rect"] == (300, 600, 400, 650)
    d.undo()


def test_page_changes_can_be_undone(win):
    d = win.doc
    win.reorder([(2, 0), (0, 90), (1, 0)])
    assert wait(lambda: d.version == 1 and d.sizes[1][0] > d.sizes[1][1])
    d.undo()
    assert wait(lambda: d.version == 2 and d.sizes[1][0] < d.sizes[1][1])
    assert not d.dirty


def test_split_and_settings(win, pdf):
    win.set_split("h")
    assert win.pane[1].view.doc is win.doc
    win.set_tabs("left")
    win.save_state()
    from paperglide.settings import Settings
    s = Settings()
    assert s["split"] == "h" and s["tabs"] == "left" and s["open"] == [win.doc.path]
    win.set_split("none")
    win.set_tabs("top")


def test_search_finds_broken_words(win):
    s = win.panels["search"]
    win.find("all")
    s.box.setText("vulputate")
    assert wait(lambda: len(s.flat) == 2 and "looking" not in s.info.text())      # one of them is split by a hyphen
    win.show_panel("search", False)


def test_graph_trace():
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QImage, QPainter, QPen
    from paperglide.dialogs import trace
    im = QImage(600, 400, QImage.Format.Format_RGB32)
    im.fill(QColor("white"))
    p = QPainter(im)
    p.setPen(QPen(QColor("#1d5fb4"), 3))
    f = lambda x: 200 - 120 * math.sin(x / 70)
    for x in range(20, 579):
        p.drawLine(QPointF(x, f(x)), QPointF(x + 1, f(x + 1)))
    p.end()
    got = trace(im, 300, f(300), (0, 0, 600, 400))
    assert len(got) > 540 and max(abs(y - f(x)) for x, y in got) < 4


def test_ocr_spaces():
    """Missing spaces are put back from the gaps in the picture."""
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    from paperglide.ocr import add_spaces
    im = QImage(1200, 60, QImage.Format.Format_Grayscale8)
    im.fill(QColor("white"))
    p = QPainter(im)
    f = QFont("Inter")
    f.setPixelSize(32)
    p.setFont(f)
    p.drawText(10, 42, "The first absorption peak moves to longer wavelength")
    p.end()
    a = np.frombuffer(im.constBits(), np.uint8).reshape(60, im.bytesPerLine())[:, :1200]
    assert add_spaces("Thefirst absorptionpeakmoves to longerwavelength", a) == "The first absorption peak moves to longer wavelength"


def test_mentions():
    class P:
        text = "as shown in Fig. 2 and Eq. (3), see Table 1 and [12]"
    assert [(k, n) for _, _, k, n in analysis.mentions(P)] == [("fig", "2"), ("eq", "3"), ("tab", "1"), ("ref", "12")]


def test_typing_on_the_page(win):
    v = win.view
    win.set_tool("text")
    v.jump(0, 0, record=False)
    QTest.mouseClick(v.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(int(v.page_x(0) + 80 * v.zoom), int(v.page_y(0) + 60 * v.zoom)))
    assert v._editor
    QTest.keyClicks(v._editor, "Hello")
    v._editor.commit()
    assert win.doc.annots[-1]["text"] == "Hello"
    win.doc.undo()
