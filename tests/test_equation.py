"""Equations typed as LaTeX, and giving a PDF another name or place."""
import os
import shutil

import pytest

from test_160 import HERE, app, wait, win  # noqa: F401

pytest.importorskip("ziamath")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from paperglide import equation as Q
from paperglide import filebox, saver
from paperglide.eqbox import EquationBox

GOOD = [r"E = E_g + \frac{\hbar^2\pi^2}{2R^2}\left(\frac{1}{m_e}+\frac{1}{m_h}\right)", r"$\sqrt[3]{x}$", r"\[ \sum_{i=1}^{N} x_i \]", r"\binom{n}{\frac{k}{2}}", r"\begin{aligned} a&=b\\ c&=d\end{aligned}",
        r"x < y", r"\underbrace{a+b}_{n}", r"\boxed{x}", r"25\,\degree \AA", r"\left.\frac{dy}{dx}\right|_{x=0}", r"100\%", r"\ce{H2O}", r"\ce{Cd^2+ + S^2- -> CdS(s) v}", r"\ce{CdSe + 2 OA- <=>[\Delta][k_2] X}",
        r"\ce{^{14}_6C + H3C-CH2-OH}", r"\ce{Cu(NO3)2.3H2O}", r"\ce{A ->[\text{heat, 5 min}] B}", r"K = \frac{[\ce{HL}]}{[\ce{H+}][\ce{L-}]}"]
BAD = {r"\frac{a": "}", r"a}": "{", r"x^2^3": "exponents", r"\foo x": "foo", "x & y": "&", "": "Type", r"\left( x": "right", "\\": "command", r"\ce{A ->[b}": "bracket", r"\begin{cases} a": "end"}


@pytest.mark.parametrize("t", GOOD)
def test_drawn(t):
    e = Q.make(t)
    assert e.w > 5 and e.h > 5 and e.shapes


@pytest.mark.parametrize("t", BAD)
def test_unfinished_gets_a_hint(t):
    with pytest.raises(Q.NotReady) as ex:
        Q.make(t)
    assert BAD[t] in str(ex.value), str(ex.value)


def test_every_button_works():
    for _, l in Q.SYMBOLS:
        for show, ins, tip in l:
            assert Q.make(show).shapes and tip


def test_reactions():
    c = Q.chemistry
    assert c("H2O") == r"\mathrm{H}_{2}\mathrm{O}" and c("2 H2").startswith("2") and "^{+}" in c("Na+ + e") and c("Na+ + e").count("+") == 2 and "2{-}" in c("SO4^2-")
    assert r"\longrightarrow" in c("A -> B") and r"\rightleftharpoons" in c("A <=> B")


def test_saved_and_read_again(tmp_path):
    src = os.path.join(HERE, "sample.pdf")
    t = r"\frac{a}{b} + \ce{H2O}"
    w, h = Q.size_of(t, 12)
    import pikepdf
    turned = str(tmp_path / "turned.pdf")
    with pikepdf.open(src) as p:
        p.pages[0].Rotate = 90
        p.save(turned)
    for s in (src, turned):
        a = dict(id="q", page=0, kind="eq", tex=t, size=12.0, color="#c2410c", fill="#fff3b8", rect=(60, 60, 60 + w, 60 + h))
        out = str(tmp_path / "o.pdf")
        for _ in range(2):
            saver.write(s, out, [a], {(0, a["origin"])} if a.get("origin") is not None else set())
            l, _ = saver.read_annotations(out)
            b = l[-1]
            assert len(l) == 1 and all(b[k] == a[k] for k in ("kind", "tex", "size", "color", "fill")) and b["note"] == "" and max(abs(x - y) for x, y in zip(a["rect"], b["rect"])) < .01
        import pypdfium2
        with open(out, "rb") as fh:                                       # Windows keeps an open file from being written
            im = pypdfium2.PdfDocument(fh.read())[0].render(scale=2).to_pil().convert("RGB")
        px = [im.getpixel((x, y)) for x in range(124, int(116 + 2 * w)) for y in range(124, int(116 + 2 * h))]
        assert any(r > 160 and g < 110 and b < 60 for r, g, b in px) and any(r > 240 and 225 < g < 250 and b < 200 for r, g, b in px)   # letters and fill, seen by another program


def test_typing_an_equation(win):
    v, d = win.view, win.doc
    win.reset_settings(ask=False)
    win.set_tool("eq")
    at = lambda x, y: v.screen_rect(0, (x, y, x + 1, y + 1)).topLeft().toPoint()
    click = lambda x, y: QTest.mouseClick(v.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(x, y))
    click(100, 60)
    b = v._editor
    assert isinstance(b, EquationBox)
    b.insert(r"\frac{}{}")
    QTest.keyClicks(b.edit, "a+b")
    QTest.keyClick(b.edit, Qt.Key.Key_Tab)
    QTest.keyClicks(b.edit, "c")
    assert b.text() == r"\frac{a+b}{c}"
    win.grab()
    QTest.keyClick(b.edit, Qt.Key.Key_Return)
    a = d.annots[-1]
    assert a["kind"] == "eq" and a["tex"] == r"\frac{a+b}{c}" and win.tool == "select" and v.active_annot == a["id"] and v._editor is None
    w = a["rect"][2] - a["rect"][0]
    win.restyle("size", 20)
    a = d.annots[-1]
    assert a["size"] == 20 and abs((a["rect"][2] - a["rect"][0] - 4) / (w - 4) - 2) < .01 and win.set["styles"]["eq"]["size"] == 20
    win.restyle("edit", True)
    b = v._editor
    b.edit.setPlainText(r"\frac{a")
    click(200, 300)
    assert v._editor is b and d.annots[-1]["tex"] == r"\frac{a+b}{c}"      # it stays open until it is complete
    b.cancel()
    assert d.annots[-1]["tex"] == r"\frac{a+b}{c}" and v._editor is None
    n = len(d.annots)
    win.set_tool("eq")
    click(100, 200)
    v._editor.edit.setPlainText(r"\sqrt{x")
    win.set_tool("select")
    assert len(d.annots) == n and v._editor is None
    win.set_tool("eq")
    click(100, 200)
    assert v._editor.text() == r"\sqrt{x"                                 # nothing that was typed is lost
    v._editor.cancel()
    win.undo()


def test_names():
    assert not filebox.wrong("Murray 1993 \u2013 CdSe") and all(filebox.wrong(n) for n in ("", "a/b", "a:b", "con", "x.", ".x", "a" * 300, "a\nb"))
    assert filebox.library_of("/home/x/Zotero/storage/AB/p.pdf") == "Zotero" and not filebox.library_of("/home/x/Papers/p.pdf")


def test_move_keeps_the_file(tmp_path, monkeypatch):
    a, b, c = (str(tmp_path / n) for n in ("a.pdf", "b.pdf", "c.pdf"))
    open(a, "wb").write(b"one"), open(b, "wb").write(b"two")
    with pytest.raises(FileExistsError):
        filebox.move(a, b)
    assert open(a, "rb").read() == b"one" and open(b, "rb").read() == b"two"
    import errno
    real = os.replace

    def other_disk(x, y):
        if x == a:
            raise OSError(errno.EXDEV, "another disk")
        return real(x, y)
    monkeypatch.setattr(os, "replace", other_disk)
    filebox.move(a, c)
    assert open(c, "rb").read() == b"one" and not os.path.exists(a) and sorted(os.listdir(tmp_path)) == ["b.pdf", "c.pdf"]


def test_everything_follows_the_new_name(win, tmp_path):
    d, s = win.doc, win.set
    old, pid = d.path, win.papers.pid(d)
    s["listened"][old] = [0, 9, ""]
    s["groups"]["Mine"], s["queue"] = [old], [old]
    d.add(dict(page=0, kind="note", color="#ffd23f", rect=(50, 50, 68, 68)))
    d.write_recovery()
    before = d._rec_path()
    win.rename_doc()
    b = win._filebox
    b.name.setText("New name.pdf")
    b.apply()
    new = os.path.join(os.path.dirname(old), "New name.pdf")
    assert wait(lambda: d.path == new and not d.moving)
    assert os.path.isfile(new) and not os.path.exists(old) and win._filebox is None
    assert s["listened"][new] == [0, 9, ""] and old not in s["listened"] and s["groups"]["Mine"] == [new] and s["queue"] == [new] and new in s["open"] and old not in s["recent"]
    assert win.papers.recs[pid]["path"] == new and win.tabs.tabText(0) == "New name" and win.pane[0].head._t == "New name"
    assert d.dirty and not os.path.exists(before) and os.path.exists(d._rec_path()) and not d.file_changed()
    win.save()
    win.move_file(d, str(tmp_path / "third.pdf"))                         # while it is being saved
    assert wait(lambda: d.path.endswith("third.pdf") and not d.dirty and not d.saving)
    assert len(saver.read_annotations(d.path)[0]) == 1 and win.eng.call(lambda e, j: e.render(d.id, 0, 1).width()) > 100
    shutil.copy(os.path.join(HERE, "sample.pdf"), tmp_path / "taken.pdf")
    win.move_file(d, str(tmp_path / "taken.pdf"), ask=False)
    assert d.path.endswith("third.pdf") and os.path.getsize(tmp_path / "taken.pdf") == os.path.getsize(os.path.join(HERE, "sample.pdf"))
    s["groups"].pop("Mine")
    s["queue"] = []


