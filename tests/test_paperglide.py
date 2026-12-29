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


def _page(win, name, k=0):
    from paperglide.analysis import index_page
    n = 900 + len(name)
    win.eng.register(n, os.path.join(HERE, name))
    pt = win.eng.call(lambda e, j: e.text(n, k))
    return n, pt, win.eng.call(lambda e, j: index_page(e, n, k, 1))


def test_whole_equation_in_picture(win):
    """A drag that ends too high or too low still copies the whole fraction."""
    _, pt, _ = _page(win, "equations.pdf")
    a = pt.text.find("E", pt.text.find("gap is"))
    shape = T.shape_of(pt, a, pt.text.find("1.8e") + 3)
    assert shape[0][0][2] > 408 and not shape[0][1]
    shape = T.shape_of(pt, a, pt.text.find("2R2", a) + 1)          # but not the terms that were not selected
    assert 288 < shape[0][0][2] < 297


def test_contents_are_saved(win, tmp_path):
    import pikepdf
    from paperglide import saver
    toc = [(0, "First", 0, 100.0), (1, "Inside", 0, 300.0), (0, "Last", 1, 50.0)]
    f = str(tmp_path / "toc.pdf")
    saver.write(os.path.join(HERE, "sample.pdf"), f, [], set(), toc=toc)
    win.eng.register(950, f)
    got = win.eng.call(lambda e, j: e.outline(950))
    assert [g[:3] for g in got] == [t[:3] for t in toc] and all(abs(g[3] - t[3]) < 1.5 for g, t in zip(got, toc))
    assert saver.moved_contents(toc, [(1, 0), (0, 0)]) == [(0, "First", 1, 100.0), (1, "Inside", 1, 300.0), (0, "Last", 0, 50.0)]
    with pikepdf.open(f) as pdf, pdf.open_outline() as ol:
        assert len(ol.root) == 2


def test_reads_like_a_scientist(win):
    from paperglide import science
    _, pt, ix = _page(win, "science.pdf")
    ab = science.find_abbreviations(pt.text)
    assert ab["NC"] == "nanocrystal" and ab["QY"] == "quantum yield"
    t = " ".join(i["say"] for i in science.page_items(science.Reader(ab), pt, ix))
    assert "nanocrystals have found use as fluorescent probes in neuroscience applications; one goal" in t          # citation 14,243 is skipped
    assert "fourteen thousand two hundred forty-three particles" in t                                                 # a real number is not
    for q in ("Figure three A", "three point two nanometer cadmium selenide nanocrystals", "times ten to the fifth", "twenty-five degrees Celsius", "titanium dioxide",
              "E G equals E bulk plus", "A nanocrystal of this size", "grams per cubic centimeter", "chloride ions"):
        assert q in t, (q, t)
    r = science.Reader(ab, {"NC": "tiny crystal"}, dict(citations=False))
    assert "tiny crystals" in science.polish("".join(x[0] for x in r.say("The NCs glow")))


def test_pronunciation():
    from paperglide.pronounce import Speller
    s = Speller()
    assert s.word("nanocrystals").endswith("z") and s.word("photoluminescence") and s.word("TEM").count(" ") == 2
    assert s.sounds("lead sulfide").startswith("l\u02c8\u025bd") and s.sounds("results lead to").count("l\u02c8id") == 1
    assert Speller(True).sounds("water") != s.sounds("water")


def test_graph_is_read(win):
    import numpy as np
    from PySide6.QtGui import QImage
    from paperglide import graphread as G
    n, pt, _ = _page(win, "graph.pdf")
    w, h = pt.w, pt.h
    im = win.eng.call(lambda e, j: e.render(n, 0, 3, (0, 0, w, h))).convertToFormat(QImage.Format.Format_RGB888)
    a = np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.bytesPerLine())[:, :im.width() * 3].reshape(im.height(), im.width(), 3)
    g = G.read_graph(a, G.words_from_page(pt, (0, 0, w, h), 3))
    peaks = {c["name"]: G.measure(G.data_of(c, g["x"], g["y"]))["peak_x"] for c in g["curves"]}
    assert set(peaks) == {"small", "medium", "large"} and abs(peaks["small"] - 480) < 1 and abs(peaks["medium"] - 540) < 1 and abs(peaks["large"] - 600) < 1
    assert G.value_of("10^\u22125") == 1e-5 and G.value_of("1,200") == 1200 and G.value_of("nm") is None
    x = G.Axis([(1, 100), (10, 200), (100, 300), (1000, 400), (50, 500)])
    assert x.scale == "log" and [m["ok"] for m in x.marks] == [True] * 4 + [False] and abs(x.value(250) - 31.6) < .1
    p = G.draw_over([[k, 5.0, False] for k in range(100)], [(20, 9), (30, 9)])
    assert all(q[1] == 9 for q in p if 20 <= q[0] <= 30) and p[0][1] == 5


def test_excel_file():
    import io
    import zipfile
    import xml.dom.minidom
    from paperglide import sheets
    z = zipfile.ZipFile(io.BytesIO(sheets.xlsx([("Data", [["a & b", "y"], [1.5, float("nan")]]), ("Data", [["x"]])])))
    for n in z.namelist():
        xml.dom.minidom.parseString(z.read(n))
    assert b"<v>1.5</v>" in z.read("xl/worksheets/sheet1.xml")


def test_update_is_recognized():
    import json
    from paperglide import updates
    d = dict(tag_name="v99.0.0", body="Hello\n\n## What's new\n\n- One\n\n## Download\n\nx", html_url="https://evil.example/", assets=[
        dict(name="PaperGlide-99.0.0-Windows-Setup.exe", size=5, digest="sha256:" + "a" * 64, browser_download_url=updates.FROM + "v99.0.0/PaperGlide-99.0.0-Windows-Setup.exe"),
        dict(name="PaperGlide-99.0.0-Linux-amd64.deb", size=5, browser_download_url="https://evil.example/x.deb")])
    r = updates.read(json.dumps(d), "windows")
    assert r["notes"] == "- One" and r["sha256"] == "a" * 64 and r["page"] == updates.PAGE
    assert updates.read(json.dumps(d), "deb")["url"] == ""                       # only files of our own repository
    assert updates.read(json.dumps(dict(d, tag_name="v1.0.0")), "windows") is None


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


def test_letters_of_size_one(win, tmp_path):
    """Many journals write "size 1" and enlarge the letters with a matrix."""
    f = str(tmp_path / "one.pdf")
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(400, 400))
    pg = pdf.pages[0]
    pg.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)))
    pg.Contents = pdf.make_stream(b"BT /F1 1 Tf 11 0 0 11 40 300 Tm (Langmuir isotherms) Tj 7 0 0 7 140 297 Tm (max) Tj ET")
    pdf.save(f)
    win.eng.register(960, f)
    pt = win.eng.call(lambda e, j: e.text(960, 0))
    k = [i for i, c in enumerate(pt.chars) if not c.isspace()]
    assert abs(pt.size[k[0]] - 11) < .01 and abs(pt.size[k[-1]] - 7) < .01
    win.eng.call(lambda e, j: e.drop(960))


def _said(r, t):
    from paperglide import science
    return science.polish("".join(x[0] for x in r.say(t))).replace("\u2063", "")


def test_chemistry_words():
    from paperglide import science
    r = science.Reader()
    for a, b in (("sizes and/or shapes", "sizes and or shapes"), ("CdSe/CdS core/shell", "cadmium selenide, cadmium sulfide core-shell"), ("CsPbX\ue0023\ue003 films", "cesium lead halide films"),
                 ("Cd(oleate)\ue0022\ue003 salts", "cadmium oleate salts"), ("given by [L] here", "given by the concentration of L here"), ("less than 10 nJ of heat", "less than ten nanojoules of heat")):
        assert _said(r, a) == b, (a, _said(r, a))


def test_writing_sounds():
    from paperglide import library as L
    from paperglide.pronounce import Speller
    s = Speller()
    assert L.spelled("LANG-myoor") == "l\u02c8\u00e6\u014bmj\u028a\u0279" and L.respell("l\u02c8\u00e6\u014bmj\u02cc\u028a\u0279") == "LANG-myoor"
    assert L.is_spelling("ZWIT-er-eye-ON-ik") and not L.is_spelling("NMR-active") and not L.is_spelling("core-shell")
    assert L.spelled("LANG-myoor") in s.sounds(L.marked("the LANG-myoor isotherm"))
    good = 0
    words = [w for w in s.d if isinstance(s.d[w], str) and w.islower() and w.isalpha() and len(w) > 6][::97]
    flat = lambda p: "".join({"\u027e": "t", "\u1d7b": "\u026a", "\u028c": "\u0259", "\u025c": "\u0259", "\u1d4a": "\u0259"}.get(c, c) for c in p if c not in "\u02c8\u02cc")
    for w in words:
        good += flat(L.spelled(L.respell(s.d[w]))) == flat(s.d[w])
    assert good > .97 * len(words)


def test_library_files(tmp_path):
    from paperglide import library as L
    lib = L.Library("Nano", "Me", 3, "x", [L.term("Langmuir", "LANG-myoor", "l\u02c8\u00e6\u014bmj\u028a\u0279", "word", True), L.term("CsPbX\ue0023\ue003", "cesium lead halide"), L.term("OLA", "oleylamine", "", "short")])
    for e in (".pgwords", ".xlsx", ".csv"):
        q = L.load(lib.save(str(tmp_path / ("Nano" + e))))
        assert q.name == "Nano" and {t["term"]: (t["like"], t["sounds"], t["kind"], t["checked"]) for t in q.terms} == {t["term"]: (t["like"], t["sounds"], t["kind"], t["checked"]) for t in lib.terms}, e
    assert L.load(str(tmp_path / "Nano.pgwords")).version == 3
    for b in (b"", b"%PDF-1.7 \x00\x01", b"PK\x03\x04junk", b"PaperGlide word library, 9\n\nTerm\nx\n", b"hello"):
        with pytest.raises(ValueError):
            L.parse(b)
    q = L.parse("word;say\nadatom;AD-at-uhm\n".encode(), "Lab", ".csv")
    assert q.terms[0]["like"] == "AD-at-uhm"


def test_library_order(tmp_path):
    from paperglide import library as L, science
    from paperglide.pronounce import Speller
    order = []
    sh = L.Shelf(str(tmp_path), order)
    assert sh.names() == ["Chemistry.pgwords"] and len(sh.get("Chemistry.pgwords").terms) > 250
    sh.add(L.Library("Mine", terms=[L.term("OLA", "oleylamine"), L.term("Langmuir", "", "l\u02c8a"), L.term("PL", "library meaning")]))
    assert [q[0] for q in order] == ["Mine.pgwords", "Chemistry.pgwords"]
    w = sh.words({"QD": "dot"})
    assert w.sounds["langmuir"] == "l\u02c8a"
    r = science.Reader({"PL": "photoluminescence"}, w)
    assert _said(r, "the OLA and QDs of PL") == "the oleylamine and dots of photoluminescence"       # library, own words, and the paper before the library
    s = Speller()
    s.use(w.sounds)
    assert s.word("Langmuirs") == "l\u02c8az" and s.word("Langmuir's") == "l\u02c8az"
    sh.move("Mine.pgwords", 1)
    assert sh.words({}).sounds["langmuir"] != "l\u02c8a"
    sh.remove("Mine.pgwords")
    assert sh.names() == ["Chemistry.pgwords"]


def test_find_terms(win):
    import threading
    from paperglide import collect, library, speech
    out = {}
    paths = [os.path.join(HERE, "science.pdf"), os.path.join(HERE, "sample.pdf")]
    t = threading.Thread(target=lambda: out.update(f=collect.look(win.eng, paths, speech._voice.speller(), library.Words({"NC": "nanocrystal"}), lambda *a: None, lambda: False)))
    t.start()
    t.join(60)
    assert out["f"].papers == 2
    assert all(q["term"] and q["like"] and q["where"] and q["papers"] for q in out["f"].rows())
    f = collect.Found(speech._voice.speller())
    f.add(["The zorbium and two zorbiums obey the Krastopol isotherm in PQX and Cd\ue0025\ue003Zz2 units. Zorbium is new."], "")
    r = {q["term"]: q for q in f.rows()}
    assert r["zorbium"]["uses"] == 3 and r["Krastopol"]["group"] == "word" and r["PQX"]["group"] == "short" and "nanocrystal" not in r


def test_library_windows(win, monkeypatch):
    from paperglide import library as L, wordwindows as Q
    rows = [dict(term="Langmuir", like="LANG-myoor", sounds="", kind="word", group="word", papers=3, uses=5, where="the Langmuir isotherm", state="")]
    g = win._terms(rows, "")
    g._key("ok")
    assert rows[0]["state"] == "done" and not g.m.rows
    g._show("done")
    g.m.setData(g.m.index(0, Q.LIKE), "LANG-myoor-uh")
    assert rows[0]["sounds"].endswith("\u0259")
    monkeypatch.setattr(Q.SaveLibrary, "exec", lambda s: 1)
    g.save()
    names = [lib.name for _, _, lib in win.shelf().all()]
    assert "Nanocrystals" in names and win.words().sounds["langmuir"].endswith("\u0259")
    lw = win.libraries()
    lw.edit("Chemistry.pgwords")
    lw._g._key("ok")
    lw._g.save()
    assert win.shelf().mine("Chemistry.pgwords") and win.shelf().get("Chemistry.pgwords").version == 2
    for n in ("Chemistry.pgwords", "Nanocrystals.pgwords"):
        win.shelf().remove(n)
    lw.close()
    g.reject()


def test_only_our_libraries():
    import json
    from paperglide import updates
    raw = "https://raw.githubusercontent.com/%s/main/libraries/" % updates.REPO
    b = json.dumps([dict(name="A.pgwords", size=10, download_url=raw + "A.pgwords"), dict(name="README.md", size=10, download_url=raw + "README.md"), dict(name="B.pgwords", size=10, download_url="https://evil.example/B.pgwords")])
    assert updates.libraries(b) == [(raw + "A.pgwords", "A")]


def test_publisher_text_is_not_read(win, tmp_path):
    """Headers, footers, page numbers, side stamps and credits; a sentence goes on over the page break."""
    from paperglide import science
    from paperglide.analysis import index_page
    body = ["The nanocrystals were washed three times with a mixture of", "toluene and methanol before the titration was started at room", "temperature, and the isotherm was measured again in the year", "2015, 12 days later, with the same instrument and the same"]
    nxt = ["ligand solution as before. The second result agrees with the", "first one within the error of the measurement of the heat."]
    styles = [("J. Am. Chem. Soc. 2022, 144, 1234-1240", "https://doi.org/10.1021/jacs.2c01234", "1234"), ("Nature | Vol 600 | 2 December 2021 | 45", "www.nature.com/nature", "45"),
              ("A. Author et al. / Journal of Crystal Growth 410 (2015) 1-9", "Contents lists available at ScienceDirect", "3 of 9"), ("Chem. Commun., 2022, 58, 13037 | 13037", "This journal is \\251 The Royal Society of Chemistry 2022", "Page 7")]
    for n, (top, foot, num) in enumerate(styles):
        f = str(tmp_path / ("p%d.pdf" % n))
        pdf = pikepdf.new()
        for k, lines in enumerate((body, nxt)):
            pdf.add_blank_page(page_size=(500, 700))
            pg = pdf.pages[k]
            pg.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica, Encoding=pikepdf.Name.WinAnsiEncoding)))
            c = "BT /F1 8 Tf 60 672 Td (%s) Tj ET BT /F1 8 Tf 60 22 Td (%s) Tj ET BT /F1 8 Tf 400 22 Td (%s) Tj ET BT /F1 7 Tf 0 1 -1 0 12 200 Tm (Downloaded by University Library on 5/17/2023) Tj ET " % (top, foot, num)
            y0 = 200 if k == 0 else 640                # the paragraph ends at the bottom and goes on at the top
            for j, t in enumerate(lines):
                c += "BT /F1 11 Tf 60 %d Td (%s) Tj ET " % (y0 - 13 * j, t)
            if k == 1:
                c += "BT /F1 9 Tf 60 300 Td (Figure 3. Heat of each injection. Reprinted with permission from ref. 12.) Tj ET BT /F1 9 Tf 60 289 Td (Copyright 2020 American Chemical Society.) Tj ET"
            pg.Contents = pdf.make_stream(c.encode("latin-1"))
        pdf.save(f)
        d = 970 + n
        win.eng.register(d, f)
        got = win.eng.call(lambda e, j: [(e.text(d, i), index_page(e, d, i, 2)) for i in (0, 1)])
        r = science.Reader()
        said = [" ".join(q["say"] for q in science.page_items(r, *got[i], got[1] if i == 0 else None, got[0] if i else None)) for i in (0, 1)]
        t = " ".join(said)
        assert "twenty fifteen, twelve days later, with the same instrument and the same ligand solution as before." in said[0], (n, said)
        assert said[1].startswith("The second result") and "Heat of each injection." in said[1], (n, said)
        for bad in ("Soc", "Vol", "Crystal", "Royal", "doi", "link", "Downloaded", "Library", "permission", "opyright", "Contents", "Author", "Page", "Commun", "forty-five", "Nature"):
            assert bad not in t, (n, bad, t)
        win.eng.call(lambda e, j: e.drop(d))


def _reader(win, name, **kw):
    """(items of the first page, reader) the way Read Aloud makes them"""
    from paperglide import science
    from paperglide.analysis import index_page
    f = name if os.path.isabs(name) else os.path.join(HERE, name)
    win.eng.register(990, f)
    n = win.eng.call(lambda e, j: e.info(990))["pages"]
    keep = {}

    def get(i):
        if not 0 <= i < n:
            return None
        if i not in keep:
            keep[i] = win.eng.call(lambda e, j: (e.text(990, i), index_page(e, 990, i, n)))
        return keep[i]
    r = science.Reader({}, None, kw)
    r.fetch = get
    items = [science.page_items(r, *get(i), get(i + 1), get(i - 1)) for i in range(n)]
    win.eng.call(lambda e, j: e.drop(990))
    return items


def test_equations_like_a_person(win):
    from paperglide import mathspeak as M
    assert M.plain("K sub A one equals the fraction theta sub one, all over open bracket, one minus theta sub one, close bracket the concentration of L") == \
        "K A one equals theta one, over one minus theta one, times the concentration of L"
    assert M.plain("V equals open bracket, one plus X, close bracket squared") == "V equals one plus X, all squared"
    assert M.doubtful("equals two", 1) and M.doubtful("A equals", 1) and M.doubtful("A B C D E F G H equals two", 1) and not M.doubtful("A equals two", 1)
    assert M.parts("P equals the sum from I equals one to N of X plus the fraction one, all over two") == ["P", "equals the sum from I equals one to N of X", "plus the fraction one", "all over two"]
    said = [i["say"] for i in _reader(win, "equations.pdf")[0] if i["kind"] == "equation"]
    assert len(said) == 3 and all(s.startswith("Equation ") and "please look at the page" in s for s in said)
    said = [i["say"] for i in _reader(win, "equations.pdf", equations="announce")[0] if i["kind"] == "equation"]
    assert said == ["Equation one is shown on the page.", "Equation two is shown on the page.", "Equation three is shown on the page."]
    full = [i["say"] for i in _reader(win, "equations.pdf", equations="words")[0] if i["kind"] == "equation"]
    assert "open bracket" in full[0] and all(len(s) > 90 for s in full)


def test_figures_are_read_once_and_in_place(win, tmp_path):
    """The caption follows the paragraph that mentions the figure, by panels, without the credit."""
    f = str(tmp_path / "fig.pdf")
    pdf = pikepdf.new()
    texts = [[(640, 11, "The heat was measured for each injection, as shown in Fig. 1, and the"), (627, 11, "result was the same for all of the samples that we have looked at."),
              (590, 11, "A second paragraph stands here, and it comes after the first figure."), (577, 11, "Fig. 1 is mentioned again, but its caption is not read a second time.")],
             [(300, 8, "Fig. 1 (A) Diagram of the instrument. (B-D) Heat of each injection at"), (290, 8, "room temperature giving 20 sites . Reprinted with permission from ref. 12."), (280, 8, "Copyright 2020 American Chemical Society."),
              (600, 11, "This page has some more text about the experiment and the result."), (587, 11, "Table 2 lists all of the numbers that were found in this study.")]]
    for lines in texts:
        pdf.add_blank_page(page_size=(500, 700))
        pg = pdf.pages[-1]
        pg.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)))
        pg.Contents = pdf.make_stream((" ".join("BT /F1 %d Tf 60 %d Td (%s) Tj ET" % (z, y, t.replace("(", "\\(").replace(")", "\\)")) for y, z, t in lines) + " 60 320 300 120 re S").encode())
    pdf.save(f)
    a, b = _reader(win, f)
    t = [i["say"] for i in a]
    k = next(k for k, s in enumerate(t) if s.startswith("Figure one."))
    assert t[k] == "Figure one. Panel A: Diagram of the instrument." and t[k + 1] == "Panels B to D: Heat of each injection at room temperature giving twenty sites. End of figure."
    assert t[k - 1].startswith("The heat was measured") and t[k + 2].startswith("A second paragraph") and a[k]["page"] == 1
    assert not any("Panel" in i["say"] or "ermission" in i["say"] for i in b)
    for how, want in (("name", "Figure one is on page two."), ("first", "Figure one. Panel A: Diagram of the instrument. End of figure.")):
        got = [i["say"] for i in _reader(win, f, captions=how)[0] if i["kind"] == "caption"]
        assert got == [want], got
    assert not any(i["kind"] == "caption" for p in _reader(win, f, captions="none") for i in p)


def test_not_every_fig_is_a_caption():
    from paperglide.analysis import starts_caption
    t = "Fig. 4. Among several ligands that were tried,"
    assert starts_caption(t, None, 50, 100, 9) and not starts_caption(t, (50, 98, 9, "as illustrated in"), 50, 100, 9) and starts_caption(t, (50, 98, 9, "The paragraph ends."), 50, 100, 9)


@pytest.fixture
def quiet(monkeypatch):
    import numpy as np
    from paperglide import speech, voice
    monkeypatch.setattr(voice, "available", lambda: True)
    monkeypatch.setattr(speech.V, "available", lambda: True)
    monkeypatch.setattr(speech._voice, "make", lambda t, v="", s=1.0, sounds="": np.zeros(int(24000 * len(t) / 15), np.float32) + .01)
    monkeypatch.setenv("PAPERGLIDE_SILENT", "30")


def _wait(f, s=30):
    from PySide6.QtWidgets import QApplication
    t = time.time()
    while not f():
        assert time.time() - t < s
        QApplication.processEvents()
        time.sleep(.004)


def test_listening_tools(win, quiet, tmp_path, monkeypatch):
    import shutil
    pace = lambda k: monkeypatch.setenv("PAPERGLIDE_SILENT", str(k))   # slow while we look, or a short heading is over before a slow computer sees it
    f = str(tmp_path / "heard.pdf")
    shutil.copyfile(os.path.join(HERE, "science.pdf"), f)
    d = win.open_files([f])
    _wait(lambda: d.ready and win.doc is d and d.index.done)
    win.set["listened"].clear()
    pace(3)
    win.read_aloud(0, 0)
    r = win.reader
    _wait(lambda: len(r.done) >= 2)
    n = len(d.annots)
    r.mark("#ffd23f")
    _wait(lambda: len(d.annots) == n + 1)
    assert d.annots[-1]["kind"] == "highlight" and d.annots[-1]["quote"]
    a, b = r.left()
    assert 0 <= a <= b < 900
    here = r._at()
    pace(1)
    r.section(1)
    _wait(lambda: win.reader.now is not None)
    assert win.reader.now["kind"] == "head" and win.reader._at() > here
    r.stop_in("section")
    pace(5)
    _wait(lambda: not r.on, 90)
    p, c, head = win.set["listened"][d.path]
    win.view.jump(0, 0)
    pace(1)
    win.read_aloud()                                           # the same page: it simply goes on
    _wait(lambda: win.reader.now is not None)
    assert win.reader.now["b"] > c and win.reader.now["say"].rstrip(".") == head
    win.reader.stop_in(0)
    pace(30)
    _wait(lambda: not win.reader.on)
    win.quick_listen()
    got = []
    win.reader.said.connect(got.append)
    _wait(lambda: not win.reader.on)
    assert got and len(got) < 12
    d.undo()


def test_section_end_when_the_voice_is_late(win, quiet):
    """The voice ran dry before a heading, so the heading is the first thing in the loudspeaker."""
    from paperglide.speech import Reader
    r = Reader(win.view, win.set, win.words())
    r.doc, said = win.doc, []
    r.heading = lambda it=None: (it or r.now)["t"]
    r.message.connect(said.append)
    q = lambda kind, t, a: dict(kind=kind, t=t, say=t + ".", page=0, a=a, b=a + 9, pause=0)
    old, head, text = q("text", "One", 0), q("head", "Two", 50), q("text", "Two", 60)
    for first, stops in ((head, True), (q("head", "One", 0), False)):
        r.on, r.now, r.done, r.plan, r.heard, r.limit = True, old, [old], [(5.0, first), (6.0, text)], 5.0, ("section", "One")
        r._timer()
        assert r.on is not stops and bool(said) is stops
        if stops:
            assert win.set["listened"].pop(win.doc.path) == [0, 50, "Two"]
        said.clear()


def test_listening_list(win, quiet, tmp_path):
    import shutil
    from paperglide.listwindows import QueueDialog
    fs = [str(tmp_path / n) for n in ("a one.pdf", "b two.pdf")]
    for f in fs:
        shutil.copyfile(os.path.join(HERE, "equations.pdf"), f)
    g = QueueDialog(win, fs, [], False)
    assert g.paths() == fs
    g.l.setCurrentRow(1)
    g._move(-1)
    assert g.paths() == fs[::-1]
    win.set["queue"], win.set["queue_quick"] = fs, False
    win._listen_to(fs[0], True)
    _wait(lambda: win.doc.path == fs[1] and win.reader.on and win.reader.now is not None, 40)
    _wait(lambda: not win.reader.on, 40)
    assert not win._queue_on
    win.set["queue"] = []


def test_compare_two_versions(win, tmp_path):
    from paperglide import compare
    names = []
    for n, words in enumerate(("The samples were heated to 280 degrees for five min- utes in air and then cooled down slowly.", "The samples were heated to 290 degrees for five minutes in air and then washed and cooled down slowly.")):
        f = str(tmp_path / ("v%d.pdf" % n))
        pdf = pikepdf.new()
        for p in range(2):
            pdf.add_blank_page(page_size=(500, 700))
            pg = pdf.pages[-1]
            pg.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)))
            w = words if p == 0 else "Nothing was changed on the second page of this short text."
            pg.Contents = pdf.make_stream(("BT /F1 9 Tf 60 500 Td (%s) Tj ET BT /F1 9 Tf 240 20 Td (%d) Tj ET" % (w, p + 1 + 4 * n)).encode())
        pdf.save(f)
        names.append(f)
    win.compare(*names)
    _wait(lambda: getattr(win, "_cmp", None))
    c = win._cmp["c"]
    assert [(q["kind"], q["old"], q["new"]) for q in c] == [("changed", "280", "290"), ("added", "", "washed and")]
    assert c[0]["old_rects"][0] and c[0]["new_rects"][0] and win.pane[0].view.changes and win.pane[1].view.doc.path == names[1]
    win.go_change(1)
    win.save_changes(str(tmp_path / "c.xlsx"))
    assert os.path.getsize(str(tmp_path / "c.xlsx")) > 800 and len(compare.rows(c)) == 3
    win.end_compare()
    assert win.pane[0].view.changes is None
    win.set_split("none")


def test_notes_table(win, tmp_path):
    import csv
    d = win.doc
    d.add(dict(page=0, kind="highlight", color="#ffd23f", quads=[(60, 190, 200, 201)], quote="heated", note="how fast?"))
    f = str(tmp_path / "t.csv")
    win.export_table(f)
    _wait(lambda: os.path.isfile(f))
    rows = list(csv.reader(open(f, encoding="utf-8-sig")))
    assert rows[0][:3] == ["Paper", "File", "Page"] and any(r[4] == "heated" and r[5] == "how fast?" and r[6] == "yellow" for r in rows[1:])
    win.export_table(str(tmp_path / "t.xlsx"))
    _wait(lambda: os.path.isfile(str(tmp_path / "t.xlsx")))
    d.undo()


def test_going_back(win, tmp_path, monkeypatch):
    import json
    from paperglide import settings, updates
    rel = lambda v, **k: dict(dict(tag_name="v" + v, body="x", html_url="https://evil.example", published_at="2026-01-02T00:00:00Z", assets=[
        dict(name="PaperGlide-%s-Windows-Setup.exe" % v, size=5, browser_download_url=updates.FROM + "v%s/PaperGlide-%s-Windows-Setup.exe" % (v, v))]), **k)
    b = json.dumps([rel("1.0.0"), rel("1.1.0"), rel("9.0.0", draft=True), rel("8.0.0", prerelease=True), rel("0.9", assets=[])])
    assert [r["version"] for r in updates.versions(b, "windows")] == ["1.1.0", "1.0.0"] and updates.versions(b, "mac") == []
    monkeypatch.setenv("PAPERGLIDE_HOME", str(tmp_path))
    s = settings.Settings()
    s["libraries"], s["voice"] = [["Mine.pgwords", True]], "af_bella"
    s["listened"] = {"a.pdf": [3, 5, "x"]}
    s.save()
    import shutil
    shutil.copyfile(s.path, settings.kept_copy())
    updates.for_older(s.path)
    old = json.load(open(s.path, encoding="utf-8"))
    assert old["read"]["equations"] == "words" and old["read"]["captions"] is True and "version" not in old
    for k in ("libraries", "listened", "queue"):              # an earlier version forgets what it does not know
        old.pop(k, None)
    json.dump(old, open(s.path, "w", encoding="utf-8"))
    t = settings.Settings()
    assert t["libraries"] == [["Mine.pgwords", True]] and t["listened"] and t["voice"] == "af_bella" and t["read"]["equations"] == "smart" and t["read"]["captions"] == "full"


def test_no_paragraph_is_lost_beside_a_figure(win, tmp_path):
    """A rule across the page made the figure of one column look as wide as the page, and the lines beside it were skipped."""
    import pikepdf
    from paperglide import science
    from paperglide.analysis import index_page
    f = str(tmp_path / "beside.pdf")
    left = ["effective mass known for the bulk crystal. Only electron", "levels are resolved in the spectra. The spread of sizes was", "too large to resolve the structure of the hole levels here.",
            "It took nine more years for the structure to be revealed,", "which occurred when it was possible to narrow the sizes.", "The valence band consists of six subbands which change",
            "both the level structure and the optical selection rules.", "The complete description also takes other terms into account."] * 3
    with pikepdf.new() as pdf:
        pg = pdf.add_blank_page(page_size=(612, 792))
        pg.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica))))
        c = "0 0 1 rg 60 735 492 1.2 re f 0 g BT /F1 8 Tf 60 740 Td (Journal of Tests) Tj ET 0.6 g 330 560 200 150 re f 0 g "
        for j, t in enumerate(left):
            c += "BT /F1 9 Tf 60 %d Td (%s) Tj ET " % (715 - 12 * j, t)
        for j, t in enumerate(["Figure 6. Effects of the difference in constant and", "surrounding media on the potential of the charge."]):
            c += "BT /F1 8 Tf 316 %d Td (%s) Tj ET " % (540 - 10 * j, t)
        for j, t in enumerate(left[:12]):
            c += "BT /F1 9 Tf 316 %d Td (%s) Tj ET " % (500 - 12 * j, t)
        pg.Contents = pdf.make_stream(c.encode("latin-1"))
        pdf.save(f)
    win.eng.register(995, f)
    pt, ix = win.eng.call(lambda e, j: (e.text(995, 0), index_page(e, 995, 0, 1)))
    win.eng.call(lambda e, j: e.drop(995))
    assert len(ix.caps) == 1 and ix.caps[0][3][0] > 300, ix.caps
    t = " ".join(i["say"] for i in science.page_items(science.Reader(), pt, ix))
    assert t.count("the spread of sizes was too large".capitalize()) == 5 and "Effects of the difference" in t, t


def test_small_words_of_the_field():
    from paperglide import science
    r = science.Reader({"NC": "nanocrystal"})
    say = lambda t: science.polish("".join(x[0] for x in r.say(t)))
    U, D, u, d = science.SUP0, science.SUP1, science.SUB0, science.SUB1
    for a, b in (("the electron\u2212hole pair", "the electron-hole pair"), ("II\u2212VI and III\u2013V semiconductors", "two-six and three-five semiconductors"), ("the I\u2212V curve", "I minus V"),
                 ("the 1S and 1P levels", "the one S and one P levels"), ("theory in 1974." + U + "53" + D + " In", "nineteen seventy-four. In"), ("In the case a \u226b a" + u + "B" + d, "In the case A is much greater than A sub B"),
                 ("linear in 1/a" + U + "2" + D + " scale", "linear in one over A squared scale"), ("as predicted by eq 3.", "Equation three"), ("both particles\ue0d5electron and hole", "both particles, electron and hole"),
                 ("grown at 300 C using", "three hundred degrees Celsius using"), ("Figure 1A also shows", "Figure one A also shows"), ("porous Si films", "porous silicon films"), ("by Li and Reiss", "by Li and Reiss"),
                 ("Cd(OH)" + u + "2" + d + " shell", "cadmium hydroxide shell"), ("a crystal of a kind", "a crystal of a kind"), ("5 \u2212 3", "five minus three")):
        assert b in say(a), (a, say(a))


def test_a_made_up_article_is_read_in_order(win, tmp_path):
    """Names, addresses, a wide figure, running notes, small titles and the reference list: only the text is read, all of it, once."""
    import re
    import pikepdf
    from paperglide import science
    from paperglide.analysis import index_page
    f = str(tmp_path / "article.pdf")
    para = ["Small crystals glow in a colour that depends on their", "size, and chemists use this to follow their growth.", "The surface is covered by molecules that keep the grains", "apart, and those molecules can be replaced by others.",
            "We measured the heat of this replacement in toluene", "and compared it with a model that has two kinds of sites."]
    n = [0]

    def words(x, y, lines, size=9, font="F1", tag=None):
        out = ""
        for j, t in enumerate(lines):
            if tag and j == 0:
                n[0] += 1
                t = "Mark%s " % "ABCDEFGHIJKLMNOP"[n[0] - 1] + t[0].lower() + t[1:]
            out += "BT /%s %s Tf %d %d Td (%s) Tj ET " % (font, size, x, y - 1.33 * size * j, t.replace("(", "\\(").replace(")", "\\)"))
        return out
    with pikepdf.new() as pdf:
        fonts = pikepdf.Dictionary(**{k: pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name("/" + v))) for k, v in (("F1", "Helvetica"), ("F2", "Helvetica-Bold"))})
        for k in range(3):
            pg = pdf.add_blank_page(page_size=(612, 792))
            pg.Resources = pikepdf.Dictionary(Font=fonts)
            c = words(60, 760, ["Journal of Invented Tests 12, %d (2020)" % (k + 1)], 7)
            if k == 0:
                c += words(60, 720, ["Heat of Replacement on Small Crystals"], 17, "F2") + words(60, 695, ["Anna B. Smith, Carl D. Jones, and Eva F. Brown"], 10) + words(60, 680, ["Department of Chemistry, University of Nowhere, Germany"], 8)
                c += words(60, 650, para, tag=1) + words(60, 575, para, tag=1) + words(316, 650, para, tag=1)
            elif k == 1:
                c += "0.7 g 80 560 450 160 re f 0 g " + words(60, 545, ["Figure 1. A wide drawing that goes over both columns of the page."], 8)
                c += words(60, 520, para, tag=1) + words(60, 440, ["Model with two sites"]) + words(60, 425, para, tag=1) + words(316, 520, para, tag=1)
            else:
                c += words(60, 720, para, tag=1) + words(60, 640, ["REFERENCES"], 11, "F2") + words(60, 620, ["1. A. B. Smith and C. D. Jones, J. Invent. Chem. 12, 345 (2010).", "2. E. F. Brown, G. Green, and H. White, Rev. Test. 7, 89 (2011)."], 8)
                c += words(316, 720, ["3. K. L. Grey, M. N. Black, and O. P. Blue, Lett. Test. 3, 21 (1999).", "4. Q. R. Red, S. T. Pink, and U. V. Lilac, Test. Acta 9, 77 (2001)."], 8)
            pg.Contents = pdf.make_stream(c.encode("latin-1"))
        pdf.save(f)
    win.eng.register(996, f)
    got = [win.eng.call(lambda e, j, k=k: (e.text(996, k), index_page(e, 996, k, 3))) for k in range(3)]
    win.eng.call(lambda e, j: e.drop(996))
    fur = science.furniture_of([g[0] for g in got])
    items, refs = [], False
    for k, (pt, ix) in enumerate(got):
        refs = k > 0 and science.ends_in_references(got[k - 1][1], refs)
        items += science.page_items(science.Reader(furniture=fur), pt, ix, in_references=refs)
    t = " ".join(i["say"] for i in items)
    marks = re.findall(r"Mark ?([A-P])", t)
    assert marks == list("ABCDEFG"), t
    assert t.count("two kinds of sites") == 7 and t.count("A wide drawing") == 1, t
    for no in ("Smith", "Nowhere", "Invented", "Lilac", "Grey", "Rev."):
        assert no not in t, (no, t)
    assert any(i["say"] == "Model with two sites." for i in items), t


def test_chemistry_is_said_as_chemists_say_it():
    from paperglide import science
    say = lambda t, **k: science.polish("".join(x[0] for x in science.Reader(k or {"NC": "nanocrystal", "UDT": "undec-10-ene-1-thiol"}).say(t)))
    U, D, u, d = science.SUP0, science.SUP1, science.SUB0, science.SUB1
    for a, b in (("the (100) and (111) facets", "one zero zero and one one one facets"), ("polar {111} planes", "one one one planes"), ("as shown (1, 2). Then", "as shown. Then"),
                 (U + "1" + D + "H NMR and {" + U + "1" + D + "H}" + U + "31" + D + "P NMR", "proton N M R and proton-decoupled phosphorus thirty-one"), ("Hafnium(IV) oxide", "Hafnium four oxide"), ("the 5s orbital", "five S orbital"),
                 ("8 Pb atoms nm" + U + "\u22122" + D, "per square nanometer"), ("1.3 OA/nm" + U + "2" + D, "per square nanometer"), ("(x)" + U + "1/2" + D, "to the one half"), ("Figures S1\u2212S3", "S one to S three"),
                 ("under a N" + u + "2" + d + " atmosphere", "a nitrogen atmosphere"), ("Cd" + u + "68" + d + "Se" + u + "55" + d + "Cl" + u + "26" + d + " dots", "cadmium sixty-eight, selenium fifty-five"), ("Cd:Se ratio", "cadmium to selenium"),
                 ("spun at 8586 g in the centrifuge", "eighty-six G"), ("a mass of 1200 g", "hundred grams"), ("5 \u03bcl each", "five microliters each"), ("dI/dV spectra", "D I by D V"), ("20 pA", "twenty picoamperes"),
                 ("bulk crystals.17 The", "bulk crystals. The"), ("(t, 6H)", "triplet, six H"), ("the UDT ligand", "undec-ten-ene-one-thiol"), ("where a is the radius", "a is the radius"), ("35-A diameter crystallites", "thirty-five angstrom diameter"),
                 ("indium chloride (InCl" + u + "3" + d + ") reduces", "indium chloride reduces"), ("1S" + u + "3/2" + d + "-1S", "three halves, one S"), ("F200X operated", "F two hundred X"), ("the NC samples of 2 h and", "two hours and")):
        assert b.lower() in say(a).lower(), (a, say(a))
