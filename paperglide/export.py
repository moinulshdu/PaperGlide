"""Notes as a Word document or Markdown."""
import datetime
import zipfile
from xml.sax.saxutils import escape

from .panels import KIND

_CT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
       '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
       '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
       '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
_REL = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/%s" Target="%s"/></Relationships>')
_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def _style(i, n, size, bold=False, color="1B2430", before=0, after=120, based="Normal", extra="", ppr=""):
    return ('<w:style w:type="paragraph" w:styleId="%s"%s><w:name w:val="%s"/>%s<w:qFormat/><w:pPr><w:spacing w:before="%d" w:after="%d" w:line="276" w:lineRule="auto"/>%s</w:pPr>'
            '<w:rPr>%s%s<w:color w:val="%s"/><w:sz w:val="%d"/><w:szCs w:val="%d"/></w:rPr></w:style>'
            % (i, ' w:default="1"' if i == "Normal" else "", n, '<w:basedOn w:val="%s"/>' % based if i != "Normal" else "", before, after, ppr,
               '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>' if i == "Normal" else "", "<w:b/>" if bold else extra, color, size * 2, size * 2))


def _rows(doc):
    from . import paint
    for a in sorted(doc.annots, key=lambda a: (a["page"], round(paint.bounds(a)[1]))):
        yield a["page"] + 1, KIND[a["kind"]], (a.get("quote") or (a.get("text") if a["kind"] == "text" else a.get("tex") if a["kind"] == "eq" else "") or "").strip(), (a.get("note") or "").strip(), a["color"]


def table(docs):
    """One table with the notes of several PDFs: [(sheet name, rows)]."""
    out = [["Paper", "File", "Page", "Kind", "Marked text", "Your note", "Color", "Section", "DOI"]]
    count = [["Paper", "File", "Highlights and notes"]]
    names = {"#ffd23f": "yellow", "#8fdba3": "green", "#8cc6f5": "light blue", "#f59ec0": "pink", "#c2410c": "orange red", "#1d5fb4": "blue", "#0b5f66": "teal", "#1b2430": "black"}
    for d in docs:
        heads, n = sorted((r[2], r[3], r[1]) for r in d.contents()), 0
        for pg, kind, quote, note, color in _rows(d):
            if not quote and not note:
                continue
            sec = next((t for p, y, t in reversed(heads) if p < pg - 1), "")
            out.append([d.title, d.name + ".pdf", pg, kind, quote, note, names.get(color.lower(), color), sec, d.index.doi or ""])
            n += 1
        count.append([d.title, d.name + ".pdf", n])
    return [("Notes", out), ("Papers", count)]


def docx(doc, path, title):
    run = lambda t, pr="": "<w:r>%s%s</w:r>" % ("<w:rPr>%s</w:rPr>" % pr if pr else "",
                                               "<w:br/>".join('<w:t xml:space="preserve">%s</w:t>' % escape("".join(c for c in x if c >= " ")) for x in t.split("\n")))
    par = lambda st, *r: '<w:p><w:pPr><w:pStyle w:val="%s"/></w:pPr>%s</w:p>' % (st, "".join(r))
    body = [par("Title", run(title)), par("Meta", run("Notes from %s, exported %s" % (doc.name + ".pdf", datetime.date.today().strftime("%d %B %Y"))))]
    last = None
    for pg, kind, quote, note, color in _rows(doc):
        if pg != last:
            body.append(par("Heading1", run("Page %d" % pg)))
            last = pg
        if quote:
            shade = '<w:shd w:val="clear" w:color="auto" w:fill="%s"/>' % color.lstrip("#").upper() if kind == "Highlight" else "<w:u w:val=\"single\"/>" if "nderline" in kind else ""
            body.append(par("Normal", run(quote, shade)))
        if note:
            body.append(par("Note", run("Note: ", "<w:b/>"), run(note)))
        if not quote and not note:
            body.append(par("Normal", run(kind)))
    xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document %s><w:body>%s<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
           '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>' % (_W, "".join(body)))
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles %s>%s</w:styles>' % (_W, "".join([
        _style("Normal", "Normal", 11), _style("Title", "Title", 20, True, after=60), _style("Meta", "Meta", 10, color="4F5C67", after=240),
        _style("Heading1", "heading 1", 13, True, "0B5F66", 280, 80, ppr='<w:outlineLvl w:val="0"/>'),
        _style("Note", "Note", 11, color="33404B", ppr='<w:ind w:left="360"/>')])))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CT)
        z.writestr("_rels/.rels", _REL % ("officeDocument", "word/document.xml"))
        z.writestr("word/document.xml", xml)
        z.writestr("word/styles.xml", styles)
        z.writestr("word/_rels/document.xml.rels", _REL % ("styles", "styles.xml"))


def markdown(doc, path, title):
    out, last = ["# " + title, "", "Notes from %s.pdf" % doc.name, ""], None
    for pg, kind, quote, note, _ in _rows(doc):
        if pg != last:
            out += ["## Page %d" % pg, ""]
            last = pg
        if quote:
            out += ["> " + quote.replace("\n", "\n> "), ""]
        if note:
            out += ["**Note:** " + note, ""]
        if not quote and not note:
            out += ["*%s*" % kind, ""]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out))
