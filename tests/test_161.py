"""Editing the look of markup, heard and read lines, the list, printing and the reset."""
import os

import pytest

from test_160 import HERE, app, wait, win  # noqa: F401

from paperglide import papers, saver, settings, textbox

LOOKS = [
    dict(kind="text", rect=(60, 60, 240, 100), text="Check this", size=8, font="Times", bold=True, italic=True, align="right", fixed=True, tall=0.0, fill="#fff3b8", color="#c2410c"),
    dict(kind="rect", rect=(60, 120, 160, 180), color="#1d5fb4", width=3.0, dash="dash", fill="#d9ebfb", opacity=.5),
    dict(kind="ellipse", rect=(60, 200, 160, 260), color="#1d5fb4", width=1.0, dash="dot"),
    dict(kind="arrow", points=[(60, 300), (160, 320)], color="#1d5fb4", width=2.0, dash="dash"),
    dict(kind="ink", paths=[[(60, 340), (90, 350), (120, 340)]], color="#1d5fb4", width=4.0, dash="dot", opacity=.6),
]


@pytest.mark.parametrize("a", LOOKS, ids=lambda a: a["kind"])
def test_look_is_saved(a, tmp_path):
    src = os.path.join(HERE, "sample.pdf")
    for turn in range(3):                                        # nothing grows or changes, however often it is saved
        out = str(tmp_path / ("%d.pdf" % turn))
        saver.write(src, out, [dict(dict(opacity=1.0, note="", origin=None, id="a", width=1.5), page=0, **a)] if turn == 0 else [dict(q, origin=None) for q in l], set() if turn == 0 else {(0, q["origin"]) for q in l})
        l, _ = saver.read_annotations(out)
        l = [dict(q, id="a") for q in l if q["kind"] == a["kind"]]
        assert len(l) == 1
        for k, v in a.items():
            if k in ("rect",):
                assert max(abs(x - y) for x, y in zip(l[0][k], v)) < .1, k
            elif k not in ("points", "paths"):
                assert l[0][k] == v, k
        src = out


def test_text_wraps_in_its_width():
    a = dict(textbox.style({}), size=12, fixed=True)
    text = "A sentence that is a good deal longer than the narrow box it stands in"
    assert textbox.measure(text, a, 120)[1] > textbox.measure(text, a, 400)[1]


def test_side_lines_skip_other_text(win):
    pt = win.doc.text(0)
    assert papers.side_lines(pt, [(0, len(pt.text))], []) == []
    assert papers.cut([(0, 50)], [(10, 20), (30, 80)]) == [[10, 20], [30, 50]] or [tuple(q) for q in papers.cut([(0, 50)], [(10, 20), (30, 80)])] == [(10, 20), (30, 50)]


def test_read_marks(win):
    win.reset_settings(ask=False)
    P, d = win.papers, win.doc
    pid = P.pid(d)
    assert not win.set["show_read"] and not win.set["show_heard"]
    win.show_marks("show_read", True)
    P.worker.count(pid)
    assert wait(lambda: P.script(pid).get("l"))
    a, b = P.flow(d, 0)[0]
    heard = P.heard_share(pid)
    was = P.mark_read(d, {0: (a + 3, a + 8)})
    assert P.read_spans(d, 0) and P.read_share(pid) > 0 and P.heard_share(pid) == heard
    win.view.grab()
    P.put_read(was)
    assert not P.read_spans(d, 0)
    P.mark_read(d, {0: (a + 3, a + 8)})
    P.mark_read(d, {0: (a + 3, a + 8)})                          # a second time takes it away
    assert not P.read_spans(d, 0)


def test_last_look_is_the_next_standard(win):
    win.set_tool("rect")
    win.restyle("width", 4)
    win.restyle("dash", "dot")
    assert win.set["styles"]["shape"]["width"] == 4 and win.set["styles"]["shape"]["dash"] == "dot"
    assert win.set["styles"]["text"]["size"] == 8 and win.set["styles"]["text"]["font"] == "Helvetica"


def test_list_button_and_small_window(win):
    win.reset_settings(ask=False)
    win.show_list(False)
    assert not win.strip.isVisible()
    win.show_list(True)
    assert win.strip.isVisible()
    win.set_tabs("left")
    win.b_sync.show()
    win.show_list(False)
    assert not win.side.isVisible() and not win.b_list.isChecked()
    win.show_list(True)
    assert win.side.isVisible()
    win.resize(800, 600)
    app.processEvents(), app.processEvents()
    assert all(b.width() == 33 for b in win.split_btn.values())
    assert win.b_view.geometry().right() < win.bar.width()
    assert win.split_btn["h"].parentWidget().geometry().right() < win.b_ear.geometry().left()


def test_reset_keeps_what_belongs_to_you(win):
    win.set["signatures"] = [["x", "y"]]
    win.set["theme"] = "night"
    win.set["styles"]["text"]["size"] = 20
    n = len(win.docs)
    win.reset_settings(ask=False)
    assert win.set["theme"] == settings.DEFAULTS["theme"] and win.set["styles"]["text"]["size"] == 8
    assert win.set["signatures"] == [["x", "y"]] and len(win.docs) == n
    win.set["signatures"] = []


def test_print_names_the_page(win):
    from paperglide.printwindow import PrintWindow
    p = PrintWindow(win, win.doc)
    p.show()
    assert wait(lambda: p.count.text())
    assert "Page 1 of" in p.count.text() and p.which.itemText(1) == "Page shown here (1)"
    p.close()
