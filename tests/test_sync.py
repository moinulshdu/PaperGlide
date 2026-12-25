"""Words, reading places and choices on several devices that meet in Google Drive, with everything that can go wrong on the way."""
import copy
import itertools
import json
import os
import random
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
from fake_google import CLIENT, SETUP, Google  # noqa: E402

from paperglide import library as L  # noqa: E402
from paperglide import sync as S  # noqa: E402

L.VOCAB = L.VOCAB or set("abcdefghijklmnopqrstuvwxyzæɑɔəɛɜɪʊʌAIOQWYˈˌŋʃʒθðɡɹʤʧ ")
CLOCK = [1_800_000_000_000]
BASE = lambda: [L.Library("Chemistry", "PaperGlide", 1, "", [L.term("Langmuir", "LANG-myoor", "", "word"), L.term("ligand", "LIG-und", "", "word"), L.term("CdSe", "cadmium selenide", "", "formula")])]


class Device:
    """What an app does around Sync."""

    def __init__(self, g, name, skew=0):
        self.g, self.name, self.skew = g, name, skew
        self.say, self.libs, self.choices = {}, {}, dict(S.DEFAULT)
        self.keep = self.key = None
        self.start()

    def start(self):
        self.s = S.Sync(json.loads(self.keep) if self.keep else None, self.key, self.name, lambda: CLOCK[0] + self.skew)

    def restart(self):
        self.save()
        self.start()

    def save(self):
        self.keep, self.key = json.dumps(self.s.state()), copy.deepcopy(self.s.secret)

    def all_libs(self):
        d = {b.name.lower(): b for b in BASE()}
        d.update(self.libs)
        return list(d.values())

    def note(self, **k):
        self.s.note(self.say, self.all_libs(), self.choices, BASE(), **k)

    def show(self):
        if self.s.want["words"]:
            self.say = self.s.say()
            self.libs.update(self.s.libraries(BASE()))
            for n in self.s.removed():
                self.libs.pop(n, None)
        if self.s.want["choices"]:
            self.choices.update(self.s.choices())

    def drive(self, gen, inside=None):
        r = None
        for _ in range(3000):
            try:
                q = gen.send(r)
            except StopIteration:
                return
            r = None
            if "url" in q and "method" in q:
                if inside:
                    inside(q)
                r = self.g.handle(q)
            elif q.get("take"):
                self.note()
                self.s.take()
                self.show()
                self.save()
            elif "wait" in q:
                CLOCK[0] += q["wait"] * 1000
        raise AssertionError("it never ends")

    def connect(self):
        self.drive(self.s.sign_in(SETUP))
        return self.sync()

    def sync(self, inside=None, **k):
        CLOCK[0] += 1000
        self.note(**k)
        if self.s.hole and k.get("trust", True):
            self.show()
        self.drive(self.s.run(), inside)
        self.save()
        return self

    def terms(self, lib):
        q = next((q for q in self.all_libs() if q.name.lower() == lib), None)
        return None if q is None else {t["term"]: (t["like"], t["checked"]) for t in q.terms}


@pytest.fixture
def two():
    CLOCK[0] = 1_800_000_000_000
    g = Google()
    g.skew = 0
    import fake_google
    old = fake_google.time.time
    fake_google.time.time = lambda: CLOCK[0] / 1000
    yield g, Device(g, "MacBook").connect(), Device(g, "Windows").connect()
    fake_google.time.time = old


def test_words_travel(two):
    g, a, b = two
    a.say["PL"] = "photoluminescence"
    a.libs["chemistry"] = BASE()[0]
    a.libs["chemistry"].terms[0] = L.term("Langmuir", "LANG-myoo-er", "", "word", True)
    a.libs["mine"] = L.Library("Mine", "Me", 1, "", [L.term("oleate", "OH-lee-ayt", "", "word", True)])
    a.sync(), b.sync()
    assert b.say == {"PL": "photoluminescence"} and b.terms("chemistry")["Langmuir"] == ("LANG-myoo-er", True) and b.terms("chemistry")["ligand"][1] is False
    assert b.terms("mine") == {"oleate": ("OH-lee-ayt", True)} and b.libs["mine"].author == "Me"
    # both work at the same time on the same library: nothing is lost
    a.libs["chemistry"].terms[1] = L.term("ligand", "LY-gand", "", "word", True)
    b.libs["chemistry"].terms[2] = L.term("CdSe", "cad see", "", "formula", True)
    a.sync(), b.sync(), a.sync()
    assert a.terms("chemistry") == b.terms("chemistry") == {"Langmuir": ("LANG-myoo-er", True), "ligand": ("LY-gand", True), "CdSe": ("cad see", True)}
    # removed here, removed there; nothing comes back
    del b.say["PL"]
    b.libs["chemistry"].terms.pop(1)
    b.libs.pop("mine")
    b.s.gone.add("mine")
    b.sync(), a.sync(), b.sync(), a.sync()
    assert a.say == b.say == {} and "ligand" not in a.terms("chemistry") and a.terms("mine") is None
    b.s.gone.add("chemistry")                                    # back to the one that comes with PaperGlide
    b.libs.pop("chemistry")
    b.sync(), a.sync()
    assert a.terms("chemistry") == {t["term"]: (t["like"], False) for t in BASE()[0].terms}


def test_nothing_is_sent_twice(two):
    g, a, b = two
    a.say["PL"] = "x"
    a.sync(), b.sync(), a.sync(), b.sync()
    g.log.clear()
    for _ in range(5):
        a.sync(), b.sync()
    assert [q[0] for q in g.log] == ["GET"] * 10                 # it only looks whether there is something new


def test_first_meeting(two):
    """Words from before the first sync are joined; what was checked wins, and an old copy never wins over a real change."""
    g, a, b = two
    a.say["PL"] = "changed later"
    a.sync()
    c = Device(g, "Phone")
    c.say = {"PL": "old way", "QY": "quantum yield"}
    c.libs["chemistry"] = BASE()[0]
    c.libs["chemistry"].terms[0] = L.term("Langmuir", "mine", "", "word", True)
    c.connect()
    b.sync(), a.sync()
    assert a.say == b.say == c.say == {"PL": "changed later", "QY": "quantum yield"} and a.terms("chemistry")["Langmuir"] == ("mine", True)
    d, e = Device(g, "Four"), Device(g, "Five")
    for q, ok in ((d, False), (e, True)):
        q.libs["mine"] = L.Library("Mine", "", 5 if q is d else 2, "", [L.term("oleate", "yes" if ok else "no", "", "word", ok)])
    e.connect(), d.connect(), e.sync()
    assert d.terms("mine") == e.terms("mine") == {"oleate": ("yes", True)}


def test_change_during_a_sync(two):
    """A word that arrives is never taken for a word that was deleted, and a change made meanwhile is kept."""
    g, a, b = two
    a.say.update(one="1", two="2")
    a.sync()

    def inside(q):
        b.say.setdefault("three", "3")
        b.note()                                                 # the user saves a word while the answer is on its way
    b.sync(inside)
    assert b.say == {"one": "1", "two": "2", "three": "3"}

    def later(q):
        if "upload" in q["url"]:
            b.say["four"] = "4"
            b.note()
    b.say["x"] = "x"
    b.sync(later)
    b.sync(), a.sync()
    assert a.say == b.say == {"one": "1", "two": "2", "three": "3", "four": "4", "x": "x"}


def test_offline_and_trouble(two):
    g, a, b = two
    for what in ("offline", "broken", "full"):
        setattr(g, what, True)
        a.say[what] = "kept"
        with pytest.raises(S.Trouble) as e:
            a.sync()
        assert e.value.offline is (what == "offline") and str(e.value)
        a.restart()
        setattr(g, what, False)
    a.sync(), b.sync()
    assert b.say == dict(offline="kept", broken="kept", full="kept")
    g.access.clear()                                             # the hour is over: a new token is fetched quietly
    a.say["y"] = "y"
    a.sync()
    g.refresh.clear()
    g.access.clear()
    a.say["z"] = "z"
    with pytest.raises(S.SignIn):
        a.sync()
    assert not a.s.on and a.say["z"] == "z"
    a.save()
    a.restart()
    a.connect(), b.connect()
    assert b.say == a.say and len(g.devices) == 2


def test_every_step_can_break(two):
    """The connection ends at any moment of a round; afterwards all devices still become equal."""
    g, a, b = two
    for cut in range(1, 6):
        a.say["a%d" % cut], b.say["b%d" % cut] = "1", "2"
        for d in (a, b):
            n = itertools.count(1)

            def inside(q):
                if next(n) == cut:
                    g.offline = True
            try:
                d.sync(inside)
            except S.Trouble:
                pass
            g.offline = False
            d.restart()
    a.sync(), b.sync(), a.sync(), b.sync()
    assert a.say == b.say and len(a.say) == 10


def test_wrong_clocks(two):
    g, a, b = two
    c = Device(g, "Wrong clock", skew=40 * 86400000).connect()
    c.say["w"] = "from the wrong clock"
    c.sync(), a.sync()
    a.say["w"] = "newer"
    a.sync(), c.sync(), b.sync()
    assert a.say["w"] == b.say["w"] == c.say["w"] == "newer"


def test_lost_and_damaged(two):
    g, a, b = two
    a.say = {"w%d" % k: "x" for k in range(40)}
    a.libs["mine"] = L.Library("Mine", "", 1, "", [L.term("oleate", "yes", "", "word", True)])
    a.sync(), b.sync()
    b.say = {}                                                   # the settings file was damaged
    b.libs.pop("mine")
    b.sync(), a.sync()
    assert len(a.say) == len(b.say) == 40 and b.terms("mine")
    b.say = {"w1": "x"}
    b.sync(trust=False)
    assert len(b.say) == 1 and len(b.s.say()) == 40
    b.show()
    b.say = {}
    b.sync(sure=True), a.sync()                                  # but the user may empty the list
    assert a.say == {}
    a.say["k"] = "v"
    a.sync(), b.sync()
    g.files.clear()                                              # the folder was deleted in Google Drive
    a.sync(), b.sync(), a.sync()
    c = Device(g, "New").connect()
    assert c.say == {"k": "v"} and c.terms("mine") and len(g.devices) == 3
    i = next(i for i, f in g.devices.items() if f["name"][7:19] == b.s.dev)
    for bad in ("", "[1]", '{"v":1,"map":[]}', '{"v":9,"map":{}}', json.dumps(dict(v=1, name="x" * 99, map={"w\tk": [2 ** 60, "z", "bad"], "w\tq": [5, "z", 7], "p\tz": [9 ** 15, "z", {"n": -1}], "o\tvoice": [9 ** 15, "z", "../../x"], "t\tmine\toleate": [9 ** 15, "z", ["", "", "word", True]]}))):
        g.files[i]["body"] = bad
        c.sync()
        assert c.say == {"k": "v"} and c.choices["voice"] == "af_heart" and c.terms("mine") == {"oleate": ("yes", True)}
    b.sync(), c.sync()
    g.files["zzzzz9"] = dict(g.files[i], t="999999999999")        # the answer to the first upload was lost, so there are two
    b.sync()
    assert "zzzzz9" not in g.files and len(g.devices) == 3


def test_the_folder_in_google_drive(two):
    g, a, b = two
    folders = lambda: [i for i, f in g.files.items() if f.get("folder") and not f.get("trash")]
    assert len(folders()) == 1 and g.files[folders()[0]]["name"] == "PaperGlide Sync" and len(g.devices) == 2
    g.files["other1"] = dict(name="notes.txt", body="x", t="0")   # nothing else is touched
    a.say["k"] = "v"
    a.sync()
    g.late = set(g.files)                                        # Google's list is late: no second file, no second folder
    a.say["l"] = "w"
    a.sync(), a.sync()
    g.late = set()
    b.sync()
    assert b.say == {"k": "v", "l": "w"} and len(g.devices) == 3 and len(folders()) == 1
    g.files[folders()[0]]["trash"] = True                        # the user moved the folder to the bin
    a.sync(), b.sync(), a.sync()
    assert len(folders()) == 1 and len(g.devices) == 3 and a.say == b.say == {"k": "v", "l": "w"}
    c = Device(g, "New").connect()
    assert c.say == a.say
    a.drive(a.s.erase())
    assert set(g.devices) == {"other1"} and not folders() and "other1" in g.files


def test_any_order_gives_the_same(two):
    g, a, b = two
    c = Device(g, "Third").connect()
    rnd = random.Random(4)
    devs = [a, b, c]
    for step in range(260):
        d = rnd.choice(devs)
        CLOCK[0] += rnd.choice((0, 1, 5000))
        w = "w%d" % rnd.randrange(8)
        k = rnd.random()
        if k < .35:
            d.say[w] = str(step)
        elif k < .45:
            d.say.pop(w, None)
        elif k < .6:
            d.choices["voice_speed"] = rnd.choice((1.0, 1.25, 1.5))
        elif k < .65:
            d.restart()
        d.note(sure=True)
        if rnd.random() < .5:
            g.offline = rnd.random() < .2
            try:
                d.sync(sure=True)
            except S.Trouble:
                pass
            g.offline = False
    for _ in range(2):
        for d in devs:
            d.sync()
    assert a.say == b.say == c.say and a.choices == b.choices == c.choices
    assert {k: e for k, e in a.s.map.items()} == b.s.map == c.s.map


W = "the synthesis of cadmium selenide quantum dots with oleate ligands was studied by titration calorimetry and the binding constant of each surface site was found from the heat of every injection while the temperature was held constant over the whole range of the experiment and compared with theory".split()


def test_places(two):
    g, a, b = two
    t = " ".join(W * 3)
    p = S.sketch([t], 12)
    q = S.sketch(["Downloaded from pubs.example.org on 3 May by a library " + t], 12)           # the same paper, stamped by the publisher
    other = S.sketch([" ".join(reversed(W)) * 3], 12)
    assert S.same_paper(p, q) and not S.same_paper(p, other) and not S.same_paper(p, dict(p, n=13)) and not any(w in json.dumps(p) for w in W if len(w) > 3)
    assert a.s.set_place(p, 6, .25) and not a.s.set_place(p, 6, .26) and a.s.set_place(p, 4, 812, listening=True)
    a.sync(), b.sync()
    r = b.s.place(q)
    assert (r["page"], r["y"], r["name"], r["mine"]) == (6, .25, "MacBook", False) and b.s.place(q, True)["y"] == 812 and b.s.place(other) is None
    CLOCK[0] += 5000
    b.s.set_place(q, 9, .5)
    b.sync(), a.sync()
    assert a.s.place(p)["page"] == 9 and a.s.place(p)["name"] == "Windows" and sum(k.startswith("p\t") for k in a.s.map) == 1
    assert not a.s.set_place(p, 1, .1, weak=True)
    scan = [S.sketch([""], 3, i) for i in (b"0123456789abcdef", b"0123456789abcdef", b"fedcba9876543210", b"")]
    assert S.same_paper(scan[0], scan[1]) and not S.same_paper(scan[0], scan[2]) and not S.same_paper(scan[3], scan[3]) and not a.s.set_place(scan[3], 1, 0)
    for k in range(S.PLACES + 40):
        CLOCK[0] += 1
        a.s.set_place(dict(n=5, s=[k * 100 + j for j in range(10)], i=""), 1, .5)
    a.sync(), b.sync()
    assert sum(k.startswith("p\t") for k in b.s.map) == S.PLACES and len(json.dumps(b.s.state())) < 600000
    g.log.clear()
    a.sync(), b.sync()
    assert all(m == "GET" for m, _, _ in g.log)


def test_choices_and_switches(two):
    g, a, b = two
    a.choices.update({"voice": "am_puck", "read.captions": "first"})
    a.sync(), b.sync()
    assert b.choices["voice"] == "am_puck" and b.choices["read.captions"] == "first"
    b.s.switch("choices", False), b.s.switch("words", False)
    b.say["here"] = "only here"
    a.say["there"] = "from there"
    a.choices["voice"] = "bf_emma"
    a.sync(), b.sync()
    assert b.choices["voice"] == "am_puck"
    a.choices["voice"] = "af_heart"                              # back to the standard one is a choice as well
    a.sync()
    b.sync()
    assert "there" not in b.say
    b.s.switch("choices", True), b.s.switch("words", True)
    b.sync(), a.sync()
    assert b.choices["voice"] == "af_heart" and a.say == b.say == {"here": "only here", "there": "from there"}
    c = Device(g, "Phone").connect()
    assert c.choices["voice"] == "af_heart"


def test_leaving(two):
    g, a, b = two
    a.say["k"] = "v"
    a.sync(), b.sync()
    b.s.forget()                                                 # only this device: Google would sign out all of them
    a.say["l"] = "w"
    a.sync()
    assert g.refresh and not b.s.on and b.s.secret["id"] == CLIENT
    b.drive(b.s.sign_in((b.s.secret["id"], b.s.secret["key"])))
    b.sync()
    assert b.say == {"k": "v", "l": "w"}
    a.drive(a.s.erase())
    assert not g.devices and not a.s.on and a.say
    with pytest.raises(S.SignIn):
        a.sync()


# ------------------------------------------------------------------ the window of the computer
@pytest.fixture
def desk(tmp_path, monkeypatch, two):
    import shutil

    import test_paperglide as P
    from paperglide.window import Window
    from PySide6.QtCore import QTimer
    monkeypatch.setenv("PAPERGLIDE_HOME", str(tmp_path / "home"))
    g, a, _ = two
    monkeypatch.setattr(S.Sync, "now", lambda s: s.now_() + s.off)
    made = []

    def start(name="Lab PC"):
        w = Window()
        w.resize(1200, 800)
        w.show()
        y = w.sync
        y.s.now_ = lambda: CLOCK[0]
        y.s.name = name

        def ask(parent, q, done):
            QTimer.singleShot(0, lambda: done(g.handle(q)))
        y.ask = ask
        made.append(w)
        return w
    pdf = str(tmp_path / "paper.pdf")
    shutil.copyfile(os.path.join(HERE, "science.pdf"), pdf)
    yield g, a, start, pdf, P.wait
    for w in made:
        w._force = True
        w.close()


def rounds(w, wait):
    CLOCK[0] += 2000
    w.sync.round()
    assert wait(lambda: not w.sync.busy)
    assert not w.sync.error, w.sync.error


def test_the_window_syncs(desk):
    from PySide6.QtWidgets import QPushButton
    g, a, start, pdf, wait = desk
    a.say["PL"] = "photoluminescence"
    a.libs["chemistry"] = BASE()[0]
    a.libs["chemistry"].terms[0] = L.term("Langmuir", "LANG-myoo-er", "", "word", True)
    a.choices["voice"] = "am_puck"
    a.sync()
    w = start()
    w.set["say"]["QY"] = "quantum yield"
    assert not w.b_sync.isVisible()
    win = w.sync_window()
    assert win.view == "setup"
    codes = []
    w.sync.code.connect(lambda *c: codes.append(c))
    win.use(SETUP)
    assert wait(lambda: codes) and win.view == "code" and win.big.text() == "ABCD-EFGH" and codes[0][1] == "https://www.google.com/device"
    assert wait(lambda: w.sync.on and w.sync.s.last and not w.sync.busy, 30)
    assert win.view == "on" and w.b_sync.isVisible() and "Up to date" in win.st.text() and "MacBook" in win.others.text()
    assert w.set["say"] == {"PL": "photoluminescence", "QY": "quantum yield"} and w.set["voice"] == "am_puck"
    q = {t["term"]: t for t in w.shelf().get("Chemistry.pgwords").terms}
    assert q["Langmuir"]["like"] == "LANG-myoo-er" and q["Langmuir"]["checked"] and len(q) > 250          # the rest of the big library is still there
    a.sync()
    assert a.say["QY"] == "quantum yield"
    # the user corrects a word here; it is on its way without a click
    w.set["say"]["QD"] = "quantum dot"
    w._words_changed()
    assert w.sync.t.isActive() and w.sync.t.remainingTime() <= 6000
    rounds(w, wait), a.sync()
    assert a.say["QD"] == "quantum dot"
    # while a list of words is open, nothing changes under the user's hands
    a.say["new"] = "word"
    a.sync()
    w.libraries().edit("Chemistry.pgwords")
    w.sync.round()
    assert not w.sync.busy and "new" not in w.set["say"]
    w._libs._g.reject()
    w._libs.close()
    rounds(w, wait)
    assert w.set["say"]["new"] == "word"
    # the key is not in the ordinary files
    home = os.environ["PAPERGLIDE_HOME"]
    w.sync.save()
    key = w.sync.s.secret["refresh"]
    for f in ("sync.json", "settings.json"):
        if os.path.exists(os.path.join(home, f)):
            assert key not in open(os.path.join(home, f), encoding="utf-8").read()
    if not sys.platform.startswith("win"):
        assert os.stat(os.path.join(home, "sync.key")).st_mode & 0o77 == 0
    # no connection: a quiet sign, and it goes on by itself
    g.offline = True
    w.sync.round()
    assert wait(lambda: not w.sync.busy) and "connection" in w.b_sync.toolTip() and w.b_sync.property("ic") == "syncbad" and w.sync.t.isActive()
    g.offline = False
    rounds(w, wait)
    assert w.b_sync.property("ic") == "sync"
    # what is changed last goes up while the window closes, and the next start knows everything
    w.set["say"]["last"] = "one"
    w._words_changed()
    w.close()
    a.sync()
    assert a.say["last"] == "one"
    w2 = start()
    assert w2.sync.on and w2.set["say"] == a.say
    g.refresh.clear(), g.access.clear()
    w2.sync.round()
    assert wait(lambda: not w2.sync.busy) and w2.sync.need and not w2.sync.on and w2.b_sync.isVisible() and w2.sync_window().view == "ready"
    assert [b.text() for b in w2._syncw.findChildren(QPushButton) if b.isVisible()][-1] == "Connect Google Drive"
    w2._syncw.close()


def test_the_window_finds_the_place(desk):
    g, a, start, pdf, wait = desk
    w = start()
    w.sync.sign_in(SETUP)
    assert wait(lambda: w.sync.on and w.sync.s.last and not w.sync.busy, 30)
    d = w.open_files([pdf])
    assert wait(lambda: d.ready and w.sync.papers.get(d.id))
    sk = w.sync.papers[d.id]
    assert len(sk["s"]) == 10 and d.n >= 1 and not w.banner.isVisible()
    from PySide6.QtTest import QTest
    h = float(d.sizes[0, 1])
    w.view.goto(0, h * .4)
    w.sync.note_place()
    rounds(w, wait), a.sync()
    r = a.s.place(sk)
    assert r["page"] == w.view.position()[0] and abs(r["y"] - w.view.position()[1] / h) < .02 and r["name"] == "Lab PC"
    # further on another device: it asks, and does not jump by itself
    CLOCK[0] += 60000
    a.s.set_place(sk, 0, .05)
    a.sync(), rounds(w, wait)
    y0 = w.view.position()
    assert w.banner.isVisible() and "page 1 on \u201cMacBook\u201d" in w.banner_text.text() and w.view.position() == y0
    w.banner_btns.itemAt(0).widget().click()
    assert abs(w.view.position()[1] / h - .05) < .02 and not w.banner.isVisible()
    rounds(w, wait)
    assert not w.banner.isVisible()                               # it is asked once
    a.s.set_place(sk, 0, .5)
    a.sync(), rounds(w, wait)
    w.banner_btns.itemAt(1).widget().click()
    QTest.qWait(20)
    rounds(w, wait)
    assert not w.banner.isVisible() and abs(w.view.position()[1] / h - .05) < .02
    # listening goes on where the phone stopped
    a.s.set_place(sk, 0, 700, listening=True)
    a.sync(), rounds(w, wait)
    assert w.sync.listened(d) == (0, 700, "MacBook")
    w.set["listened"][d.path] = [0, 900, "x"]
    CLOCK[0] += 1000
    w.sync.heard(d)
    assert w.sync.listened(d) is None
    # saved with highlights and renamed, it is still the same paper
    d.add(dict(page=0, kind="highlight", color="#ffd23f", quads=[(60, 190, 200, 201)], quote="", note=""))
    p2 = pdf.replace("paper", "other name")
    w.save_as(p2)
    assert wait(lambda: os.path.isfile(p2) and not d.dirty)
    w.close_doc(d, ask=False)
    e = w.open_files([p2])
    assert wait(lambda: e.ready and (w.sync.papers.get(e.id) or w.sync.know(e)))
    assert S.same_paper(w.sync.papers[e.id], sk)


def test_setup_codes():
    c = S.read_setup(SETUP)
    assert S.read_setup(S.setup_code(*c)) == c and S.read_setup("  " + S.setup_code(*c)[:30] + "\n" + S.setup_code(*c)[30:] + " ") == c
    for bad in ("", "x", "{}", "PG4-", "PG4-!!", json.dumps(dict(client_id="evil.example", client_secret="x")), "[]"):
        with pytest.raises(ValueError):
            S.read_setup(bad)
    g = Google()
    d = Device(g, "x")
    with pytest.raises(S.Trouble, match="TVs"):
        d.drive(d.s.sign_in(json.dumps(dict(client_id="111111-zzz.apps.googleusercontent.com", client_secret="x"))))
