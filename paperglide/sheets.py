"""Small writers for tables: CSV, text for Excel, and .xlsx without another package."""
import io
import zipfile
from xml.sax.saxutils import escape


def _col(n):
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def xlsx(sheets):
    """sheets: [(name, rows)]; numbers stay numbers. -> bytes"""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        n = len(sheets)
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" '
                   'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" '
                   'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (k + 1) for k in range(n)) + "</Types>")
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        used, names = set(), []
        for name, _ in sheets:
            t = "".join(c for c in name if c not in "[]:*?/\\")[:28] or "Sheet"
            q, k = t, 2
            while q.lower() in used:
                q, k = "%s %d" % (t, k), k + 1
            used.add(q.lower())
            names.append(q)
        z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(q, {'"': "&quot;"}), k + 1, k + 1) for k, q in enumerate(names)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (k + 1, k + 1) for k in range(n))
                   + '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>' % (n + 1))
        z.writestr("xl/styles.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
                   '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders>'
                   '<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="2"><xf/><xf fontId="1" applyFont="1"/></cellXfs></styleSheet>')
        for k, (_, rows) in enumerate(sheets):
            out = []
            for r, row in enumerate(rows):
                cells = []
                for c, v in enumerate(row):
                    ref = "%s%d" % (_col(c), r + 1)
                    if isinstance(v, (int, float)) and v == v and abs(v) != float("inf"):
                        cells.append('<c r="%s"><v>%.12g</v></c>' % (ref, v))
                    elif v not in (None, ""):
                        t = "".join(ch for ch in str(v) if ch >= " " or ch in "\t\n")
                        cells.append('<c r="%s" t="inlineStr"%s><is><t xml:space="preserve">%s</t></is></c>' % (ref, ' s="1"' if r == 0 else "", escape(t)))
                out.append('<row r="%d">%s</row>' % (r + 1, "".join(cells)))
            w = max([len(r) for r in rows] + [1])
            z.writestr("xl/worksheets/sheet%d.xml" % (k + 1), '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                       '<cols><col min="1" max="%d" width="16" customWidth="1"/></cols><sheetData>%s</sheetData></worksheet>' % (w, "".join(out)))
    return b.getvalue()


def graph_tables(g, measures):
    """Rows for the data of all curves side by side, and for their measurements.

    g: [(name, [(x, y)])]; measures: [dict]; -> (data rows, measurement rows)
    """
    head, n = [], max([len(d) for _, d in g] + [0])
    for name, d in g:
        head += [name + " x", name + " y"] + ([name + " y low", name + " y high"] if d and len(d[0]) > 2 else [])
    rows = [head]
    for k in range(n):
        r = []
        for _, d in g:
            r += list(d[k]) if k < len(d) else [""] * (len(d[0]) if d else 2)
        rows.append(r)
    m = [["Curve", "Points", "Highest point x", "Highest point y", "Width at half height", "Area under the curve", "Lowest y"]]
    for (name, _), q in zip(g, measures):
        m.append([name, q.get("points", 0)] + [q.get(k, "") for k in ("peak_x", "peak_y", "width", "area", "low")])
    return rows, m
