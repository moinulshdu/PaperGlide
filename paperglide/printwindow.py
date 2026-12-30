"""The print window: every choice shows at once how the sheets will look."""
from __future__ import annotations

import os
import shutil
import tempfile

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPen
from PySide6.QtPrintSupport import QPrintDialog, QPrinter, QPrinterInfo
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressDialog, QPushButton, QScrollArea, QSpinBox,
                               QVBoxLayout, QWidget)

from . import engine as E
from . import printing as P
from .theme import THEMES
from .widgets import Toast, segmented, tool_button

PDF = "Save as PDF"


class _Sheet(QWidget):
    turned = Signal(int)

    def __init__(self, w):
        super().__init__()
        self.w = w
        self.setMinimumSize(420, 420)
        self.setAccessibleName("Preview")

    def wheelEvent(self, e):
        self.turned.emit(-1 if e.angleDelta().y() > 0 else 1)

    def paintEvent(self, e):
        p = QPainter(self)
        t = THEMES[self.w.set["theme"]]
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(t["canvas"]))
        l = self.w.layout_
        if not l:
            p.setPen(QColor(t["soft"]))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.w.problem or "Preparing the preview\u2026")
            return
        w, h, cells = l[self.w.k]
        k = min((self.width() - 44) / w, (self.height() - 44) / h)
        x0, y0 = (self.width() - w * k) / 2, (self.height() - h * k) / 2
        r = QRectF(x0, y0, w * k, h * k)
        p.fillRect(r.translated(3, 4), QColor(0, 0, 0, 40))
        p.fillRect(r, QColor("#ffffff"))
        p.save()
        p.setClipRect(r)
        for i, crop, (x, y, cw, ch) in cells:
            q = QRectF(x0 + x * k, y0 + y * k, cw * k, ch * k)
            im = self.w.picture(i, crop, q.width() * self.devicePixelRatioF())
            if im is None:
                p.setPen(QPen(QColor(150, 160, 168), 1, Qt.PenStyle.DashLine))
                p.drawRect(q)
                p.drawText(q, Qt.AlignmentFlag.AlignCenter, "Page %d" % (i + 1))
            else:
                p.drawImage(q, im)
        p.restore()


class PrintWindow(QDialog):
    def __init__(self, win, d):
        super().__init__(win)
        self.win, self.d, self.set, self.eng = win, d, win.set, win.eng
        self.o = dict(P.DEFAULT)
        if win.locale().measurementSystem() == win.locale().MeasurementSystem.MetricSystem:
            self.o["paper"] = "A4"
        i = QPrinterInfo.defaultPrinter()
        size = i.defaultPageSize().name().split(" ")[0] if not i.isNull() else ""
        if any(q[0] == size for q in P.PAPERS):
            self.o["paper"] = size
        self.o.update({k: v for k, v in self.set["print"].items() if k in P.DEFAULT and type(v) is type(P.DEFAULT[k])})
        self.here = self.follow = max(0, win.view.current())     # the page that "Page shown here" means
        self.k, self.layout_, self.problem = 0, [], ""
        self.pics, self.asked, self.files, self.boxes = {}, set(), {}, {}
        self.ref = None
        self.dir = tempfile.mkdtemp(prefix="paperglide-print-")
        self.setWindowTitle("Print")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        a = (win.screen() or QApplication.primaryScreen()).availableGeometry()
        self.resize(min(1080, a.width() - 40), min(800, a.height() - 60))
        th = self.set["theme"]
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 10)
        self.sheet = _Sheet(self)
        self.sheet.turned.connect(self._turn)
        left.addWidget(self.sheet, 1)
        row = QHBoxLayout()
        row.addStretch()
        b = tool_button("prev", "Previous sheet", th)
        b.clicked.connect(lambda: self._turn(-1))
        row.addWidget(b)
        self.count = QLabel("")
        self.count.setMinimumWidth(230)
        self.count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.count)
        b = tool_button("next", "Next sheet", th)
        b.clicked.connect(lambda: self._turn(1))
        row.addWidget(b)
        row.addStretch()
        left.addLayout(row)
        lay.addLayout(left, 1)
        w = QWidget()
        s = QVBoxLayout(w)
        s.setContentsMargins(18, 16, 18, 12)
        s.setSpacing(7)
        box = QScrollArea(widgetResizable=True)
        box.setFrameShape(QFrame.Shape.NoFrame)
        box.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        box.setWidget(w)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 14)
        right.addWidget(box, 1)
        side = self.side_ = QWidget()
        side.setLayout(right)
        self.inner = w
        lay.addWidget(side)
        o = self.o

        def combo(name, items, now, fn):
            c = QComboBox()
            c.setAccessibleName(name)
            c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            c.setMinimumContentsLength(12)
            for t, v in items:
                c.addItem(t, v)
            c.setCurrentIndex(max(0, c.findData(now)))
            c.currentIndexChanged.connect(lambda _: fn(c.currentData()))
            r = QHBoxLayout()
            q = QLabel(name)
            q.setFixedWidth(118)
            r.addWidget(q)
            r.addWidget(c, 1)
            s.addLayout(r)
            return c
        names = [q for q in QPrinterInfo.availablePrinterNames()]
        first = o["to"] if o["to"] in names or o["to"] == PDF else QPrinterInfo.defaultPrinterName() or (names[0] if names else PDF)
        self.to = combo("Printer", [(n, n) for n in names] + [(PDF, PDF)], first, self._printer)
        s.addWidget(QLabel("Pages", objectName="head"))
        self.which = combo("Print", [("All pages", "all"), ("Page shown here (%d)" % (self.here + 1), "now"), ("Some pages", "some"), ("Odd pages", "odd"), ("Even pages", "even")], "all", lambda v: (self.range.setVisible(v == "some"), self.go()))
        self.range = QLineEdit(placeholderText="For example 1-8, 11")
        self.range.setAccessibleName("Pages to print")
        self.range.textChanged.connect(lambda _: self.go())
        self.range.hide()
        s.addWidget(self.range)

        def check(text, key, turn=False):
            c = QCheckBox(text)
            c.setChecked(o[key] != turn)
            c.toggled.connect(lambda on: self.change(key, on != turn))
            s.addWidget(c)
            return c
        self.c_refs = check("Skip the reference pages", "refs", True)
        self.c_refs.setToolTip("Only pages that hold nothing but references. Pages with normal text are printed.")
        r = QHBoxLayout()
        q = QLabel("Copies")
        q.setFixedWidth(118)
        r.addWidget(q)
        self.copies = QSpinBox(minimum=1, maximum=99)
        self.copies.setAccessibleName("Copies")
        self.copies.valueChanged.connect(lambda n: (self.c_sets.setEnabled(n > 1), self._count()))
        r.addWidget(self.copies)
        self.c_sets = QCheckBox("Sorted sets")
        self.c_sets.setToolTip("1, 2, 3, then 1, 2, 3 again")
        self.c_sets.setChecked(o["collate"])
        self.c_sets.setEnabled(False)
        self.c_sets.toggled.connect(lambda on: self.change("collate", on))
        r.addWidget(self.c_sets)
        r.addStretch()
        s.addLayout(r)
        s.addWidget(QLabel("Paper", objectName="head"))
        self.sides = combo("Sides", [("One side", "one")], "one", lambda v: self.change("sides", v))
        self.paper = combo("Paper size", [(q[0], q[0]) for q in P.PAPERS], o["paper"], lambda v: self.change("paper", v))
        s.addWidget(segmented([("auto", "Automatic"), ("portrait", "Portrait"), ("landscape", "Landscape")], o["turn"], lambda v: self.change("turn", v), th))
        self.color = segmented([(True, "Color"), (False, "Black and white")], o["color"], lambda v: self.change("color", v), th)
        s.addWidget(self.color)
        s.addWidget(QLabel("Pages on each side of the paper", objectName="head"))
        s.addWidget(segmented([(k, str(k)) for k in P.GRID], o["per"], lambda v: self.change("per", v), th))
        self.size_ = combo("Size", [("Fit to the paper", "fit"), ("Real size (100 %)", "actual"), ("Other", "percent")], o["size"], lambda v: self.change("size", v))
        self.pc = QSpinBox(minimum=20, maximum=300, suffix=" %", value=o["percent"])
        self.pc.setAccessibleName("Size in percent")
        self.pc.valueChanged.connect(lambda v: self.change("percent", v))
        s.addWidget(self.pc)
        self.c_trim = check("Cut off the wide white margins", "trim")
        self.c_trim.setToolTip("The text is printed larger. All pages are cut in the same way.")
        self.c_mark = check("Print my highlights, notes and drawings", "markup")
        s.addStretch()
        r = QHBoxLayout()
        r.setContentsMargins(18, 0, 18, 0)
        self.b_sys = QPushButton("System window\u2026")
        self.b_sys.setToolTip("The print window of your computer, with all settings of the printer. The pages look as in this preview.")
        self.b_sys.clicked.connect(self.system)
        self.b_sys.setEnabled(bool(names))
        r.addWidget(self.b_sys)
        r.addStretch()
        b = QPushButton("Cancel")
        b.clicked.connect(self.reject)
        r.addWidget(b)
        self.b_go = QPushButton("Print", objectName="primary")
        self.b_go.setDefault(True)
        self.b_go.clicked.connect(lambda: self.start())
        r.addWidget(self.b_go)
        right.addLayout(r)
        self.toast = Toast(self)
        self._printer(self.to.currentData())
        self.finished.connect(self._end)

    def showEvent(self, e):
        super().showEvent(e)
        self._room()

    def _room(self):
        """The column of choices is as wide as its widest row needs, whatever font the computer has."""
        self.inner.layout().activate()
        bar = self.style().pixelMetric(self.style().PixelMetric.PM_ScrollBarExtent)
        self.side_.setFixedWidth(max(400, self.inner.minimumSizeHint().width() + bar + 4))

    # ---- choices
    def change(self, k, v):
        self.o[k] = v
        self.go()

    def _printer(self, name):
        self.o["to"] = name
        pdf = name == PDF
        self.b_go.setText("Save as PDF\u2026" if pdf else "Print")
        i = None if pdf else QPrinterInfo.printerInfo(name)
        have = i.supportedDuplexModes() if i else []
        l = [("One side", "one")]
        if QPrinter.DuplexMode.DuplexLongSide in have or QPrinter.DuplexMode.DuplexAuto in have:
            l += [("Both sides, turn on the long edge", "long")]
        if QPrinter.DuplexMode.DuplexShortSide in have:
            l += [("Both sides, turn on the short edge", "short")]
        if not pdf:
            l += [("Both sides by hand", "hand")]
        now = self.set["print"].get("sides", "one") if self.o["sides"] == "one" else self.o["sides"]
        c = self.sides
        c.blockSignals(True)
        c.clear()
        for t, v in l:
            c.addItem(t, v)
        c.setCurrentIndex(max(0, c.findData(now)))
        c.blockSignals(False)
        self.o["sides"] = c.currentData()
        self.margin = 12.0
        if i:
            pr = QPrinter(i)
            m = pr.pageLayout().minimumMargins()
            u = pr.pageLayout().units()
            f = {QPageLayout.Unit.Millimeter: 72 / 25.4, QPageLayout.Unit.Inch: 72.0}.get(u, 1.0)
            self.margin = min(40.0, max(12.0, *(v * f for v in (m.left(), m.top(), m.right(), m.bottom()))))
        self.go()

    # ---- the file as it goes on paper
    def _file(self):
        """Id of the copy in the engine, or None while it is being made."""
        mark = bool(self.o["markup"])
        if mark in self.files:
            return self.files[mark]
        self.files[mark] = None
        from .model import _ids
        d, did, path = self.d, next(_ids), os.path.join(self.dir, "with.pdf" if mark else "without.pdf")
        args = [dict(a) for a in d.annots], set(d.touched), d._fields_out(), d.password
        src = d.work

        def got(j):
            if j.error:
                self.problem = "The pages could not be prepared: %s" % j.error
                return self.sheet.update()
            self.eng.register(did, path, d.password)
            self.files[mark] = did
            self.go()
        self.eng.submit(lambda e, j: P.copy_for_print(src, path, *args, mark), E.P_VISIBLE, got)
        return None

    def pages(self):
        n, w = self.d.n, self.which.currentData()
        l = list(range(n)) if w == "all" else [min(n - 1, self.here)] if w == "now" else P.parse_pages(self.range.text(), n) if w == "some" else list(range(0 if w == "odd" else 1, n, 2))
        if not self.o["refs"] and w != "now":
            if self.ref is None:
                self.ref = ()
                did, ix, n = self.d.id, self.d.index, self.d.n
                self.eng.submit(lambda e, j: P.reference_pages(e, did, ix, n), E.P_VISIBLE, lambda j: (setattr(self, "ref", tuple(j.result or ())), self.go()))
            l = [i for i in l if i not in self.ref]
        return l

    def go(self):
        """Lays the sheets again."""
        self.pc.setVisible(self.o["size"] == "percent" and self.o["per"] == 1)
        self.size_.setEnabled(self.o["per"] == 1)
        self.problem, self.layout_ = "", []
        did = self._file()
        try:
            pages = self.pages()
            if not pages:
                raise ValueError("There is no page to print with these choices.")
        except ValueError as ex:
            self.problem, did = str(ex), None
        if did is not None:
            size = {i: tuple(map(float, self.d.sizes[i])) for i in pages}
            crops = {i: (0.0, 0.0, *size[i]) for i in pages}
            if self.o["trim"]:
                todo = [i for i in pages if (did, i) not in self.boxes]
                if todo:
                    if ("box", did, tuple(todo)) not in self.asked:
                        self.asked.add(("box", did, tuple(todo)))

                        def got(j):
                            if j.result is not None:
                                self.boxes.update(j.result)
                                self.go()
                        self.eng.submit(lambda e, j: {(did, i): P.ink_box(e.render(did, i, .8), *size[i]) for i in todo}, E.P_VISIBLE, got)
                    self._count()
                    return self.sheet.update()
                same = {}
                for i in pages:
                    same.setdefault((round(size[i][0]), round(size[i][1])), []).append(i)
                for l in same.values():
                    c = P.common_crop([self.boxes[did, i] for i in l], size[l[0]])
                    crops.update({i: c for i in l})
            o = dict(self.o)
            self.layout_ = P.sheets(pages, crops, o, self.margin)
        if self.layout_:                                         # stay at the page that was shown
            self.k = next((k for k, q in enumerate(self.layout_) if any(c[0] >= self.follow for c in q[2])), len(self.layout_) - 1)
        self._count()
        self.sheet.update()

    def _count(self):
        n = len(self.layout_)
        s = P.sheets_of_paper(n, self.o["sides"]) * self.copies.value()
        if n:
            pages = [c[0] + 1 for c in self.layout_[self.k][2]]
            if self.which.currentData() != "now":
                self.here = pages[0] - 1
                self.which.setItemText(1, "Page shown here (%d)" % pages[0])
            row = pages == list(range(pages[0], pages[-1] + 1)) and len(pages) > 1
            t = ("Page %d of %d" % (pages[0], self.d.n) if self.o["per"] == 1 else
                 "Sheet side %d of %d (page%s %s)" % (self.k + 1, n, "" if len(pages) == 1 else "s", "%d\u2013%d" % (pages[0], pages[-1]) if row else ", ".join(map(str, pages))))
            self.count.setText("%s  \u00b7  %d sheet%s of paper" % (t, s, "" if s == 1 else "s"))
        else:
            self.count.setText("")
        self.b_go.setEnabled(bool(n))

    def _turn(self, by):
        if self.layout_:
            self.k = max(0, min(len(self.layout_) - 1, self.k + by))
            self.follow = self.layout_[self.k][2][0][0]
            self._count()
            self.sheet.update()

    def picture(self, i, crop, w):
        did = self._file()
        if did is None:
            return None
        s = max(.2, min(3.0, w / max(1, crop[2] - crop[0])))
        s = round(s * 8 + .49) / 8
        key = (did, i, crop, s, bool(self.o["color"]))
        if key in self.pics:
            return self.pics[key]
        if key not in self.asked:
            self.asked.add(key)

            def got(j):
                if j.result is not None:
                    if len(self.pics) > 60:
                        self.pics.clear()
                        self.asked = {q for q in self.asked if q[0] == "box"}
                    self.pics[key] = j.result
                    self.sheet.update()
            self.eng.submit(lambda e, j: self._gray(e.render(did, i, s, crop), key[4]), E.P_VISIBLE, got)
        return next((v for q, v in self.pics.items() if q[:3] == key[:3] and q[4] == key[4]), None)

    @staticmethod
    def _gray(im, color):
        return im if color else im.convertToFormat(QImage.Format.Format_Grayscale8)

    # ---- on paper
    def _keep(self):
        """The choices are the same next time; pages and copies start fresh."""
        self.set["print"] = {k: self.o[k] for k in P.DEFAULT}
        self.set.save()

    def start(self, path=None):
        if not self.layout_:
            return
        if self.o["to"] == PDF:
            if not path:
                path, _ = QFileDialog.getSaveFileName(self, "Save as PDF", os.path.join(self.win._dir(), self.d.name + " print.pdf"), "PDF files (*.pdf)")
            if not path:
                return
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            if os.path.normcase(os.path.abspath(path)) in {os.path.normcase(q.path) for q in self.win.docs}:
                return self.toast.say("This PDF is open. Choose another name.")
            self._keep()
            return self._pdf(path)
        i = QPrinterInfo.printerInfo(self.o["to"])
        if i.isNull():
            return self.toast.say("This printer is not there any more.")
        pr = QPrinter(i, QPrinter.PrinterMode.HighResolution)
        self._ready(pr)
        self._keep()
        s = self.o["sides"]
        if s != "hand":
            pr.setDuplex({"one": QPrinter.DuplexMode.DuplexNone, "long": QPrinter.DuplexMode.DuplexLongSide, "short": QPrinter.DuplexMode.DuplexShortSide}[s])
            return self._paint(pr, self.layout_, self.copies.value()) and self.accept()
        self.by_hand(pr)

    def by_hand(self, pr):
        l = self.layout_
        pr.setDuplex(QPrinter.DuplexMode.DuplexNone)
        if not self._paint(pr, l[::2], self.copies.value()):
            return
        if len(l) > 1:
            m = QMessageBox(self)
            m.setWindowTitle("Both sides by hand")
            m.setText("Put the printed sheets back into the printer.")
            m.setInformativeText("Wait until they are all printed. Turn the stack over and lay it into the paper tray, then click \u201cPrint the back sides\u201d.\n\n"
                                 "Printers differ. Try it once with two sheets; if the back sides come in the wrong order, tick the box.")
            c = QCheckBox("Print the back sides in reverse order")
            c.setChecked(bool(self.set["print"].get("reverse")))
            m.setCheckBox(c)
            a = m.addButton("Print the back sides", QMessageBox.ButtonRole.AcceptRole)
            m.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
            m.exec()
            if m.clickedButton() is not a:
                return self.accept()
            self.set["print"]["reverse"] = c.isChecked()
            self.set.save()
            q = QPrinter(QPrinterInfo.printerInfo(self.o["to"]), QPrinter.PrinterMode.HighResolution)
            self._ready(q)
            q.setDuplex(QPrinter.DuplexMode.DuplexNone)
            self._paint(q, [None if k is None else l[k] for k in P.back_order(len(l), c.isChecked())], self.copies.value())
        self.accept()

    def system(self):
        if not self.layout_:
            return
        i = QPrinterInfo.printerInfo(self.o["to"]) if self.o["to"] != PDF else QPrinterInfo.defaultPrinter()
        pr = QPrinter(i, QPrinter.PrinterMode.HighResolution) if not i.isNull() else QPrinter(QPrinter.PrinterMode.HighResolution)
        self._ready(pr)
        pr.setCopyCount(self.copies.value())
        pr.setCollateCopies(self.c_sets.isChecked())
        if self.o["sides"] in ("long", "short"):
            pr.setDuplex(QPrinter.DuplexMode.DuplexLongSide if self.o["sides"] == "long" else QPrinter.DuplexMode.DuplexShortSide)
        if QPrintDialog(pr, self).exec():
            self._keep()
            if self._paint(pr, self.layout_, 0):
                self.accept()

    def _ready(self, pr):
        pr.setDocName(self.d.name)
        w, h = next((q[1], q[2]) for q in P.PAPERS if q[0] == self.o["paper"])
        pr.setPageSize(QPageSize(QSizeF(w, h), QPageSize.Unit.Point, self.o["paper"], QPageSize.SizeMatchPolicy.FuzzyMatch))
        pr.setPageOrientation(QPageLayout.Orientation.Portrait)
        pr.setFullPage(True)
        pr.setPageMargins(QMarginsF(0, 0, 0, 0))
        pr.setColorMode(QPrinter.ColorMode.Color if self.o["color"] else QPrinter.ColorMode.GrayScale)

    def _paint(self, pr, l, copies):
        """copies 0: the printer or its driver makes them."""
        if copies > 1 and pr.supportsMultipleCopies():
            pr.setCopyCount(copies)
            pr.setCollateCopies(self.c_sets.isChecked())
            copies = 1
        if copies > 1:
            both = self.o["sides"] in ("long", "short")
            part = [l + [None] * (len(l) % 2)] if both else [l]
            l = [q for _ in range(copies) for q in part[0]] if self.c_sets.isChecked() or both else [q for q in l for _ in range(copies)]
        did = self._file()
        p = QPainter()
        if did is None or not p.begin(pr):
            self.toast.say("The printer could not be used.")
            return False
        g = QProgressDialog("Printing\u2026", "Stop", 0, len(l), self)
        g.setMinimumDuration(400)
        dpi = pr.resolution()
        page = pr.paperRect(QPrinter.Unit.DevicePixel)
        color, ok = bool(self.o["color"]), True
        for n, q in enumerate(l):
            g.setValue(n)
            QApplication.processEvents()
            if g.wasCanceled():
                pr.abort()
                ok = False
                break
            if n and not pr.newPage():
                ok = False
                break
            if q is None:
                continue
            w, h, cells = q
            p.save()
            u = dpi / 72
            if w > h:                                            # a lying sheet, on paper that goes through upright
                p.translate(page.width(), 0)
                p.rotate(90)
                u = min(page.height() / w, page.width() / h)
            else:
                u = min(page.width() / w, page.height() / h)
            p.setClipRect(QRectF(0, 0, w * u, h * u))
            for i, crop, (x, y, cw, ch) in cells:
                s = min(cw * u / (crop[2] - crop[0]), 400 / 72 * cw / (crop[2] - crop[0]), 5000 / max(crop[2] - crop[0], crop[3] - crop[1]))
                im = self.eng.call(lambda e, j: self._gray(e.render(did, i, s, crop), color), 120)
                p.drawImage(QRectF(x * u, y * u, cw * u, ch * u), im)
            p.restore()
        p.end()
        g.setValue(len(l))
        g.deleteLater()
        return ok

    def _pdf(self, path):
        l, copies = self.layout_, self.copies.value()
        if copies > 1:
            l = l * copies if self.c_sets.isChecked() else [q for q in l for _ in range(copies)]
        mark = bool(self.o["markup"])
        src, did = os.path.join(self.dir, "with.pdf" if mark else "without.pdf"), self._file()
        if not self.o["color"]:
            return self._gray_pdf(path, l)
        self.b_go.setEnabled(False)

        def end(j):
            self.b_go.setEnabled(True)
            if j.error:
                return self.toast.say("The PDF could not be saved: %s" % j.error, 6000)
            self.win.toast.say("Saved.")
            self.accept()

        def work(e, j):
            tmp = path + ".part"
            P.write_pdf(src, tmp, l, self.d.password)
            os.replace(tmp, path)
        self.eng.submit(work, E.P_VISIBLE, end)

    def _gray_pdf(self, path, l):
        """Black and white: the pages become pictures."""
        pr = QPrinter(QPrinter.PrinterMode.HighResolution)
        pr.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        pr.setOutputFileName(path)
        pr.setResolution(300)
        self._ready(pr)
        if self._paint(pr, l, 1):
            self.win.toast.say("Saved.")
            self.accept()

    def _end(self, *_):
        for did in self.files.values():
            if did is not None:
                self.eng.submit(lambda e, j, did=did: e.drop(did), E.P_VISIBLE)
        self.eng.submit(lambda e, j: shutil.rmtree(self.dir, ignore_errors=True), E.P_INDEX)
        self.files, self.layout_ = {True: None, False: None}, []
