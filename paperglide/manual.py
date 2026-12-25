"""The text of the in-app manual (Help menu). Also written to USER_MANUAL.md.

Simple markup: "# " page title, "## " heading, "- " bullet, lines starting with
four spaces are shown as code, **text** is bold.
"""

PAGES = [
    ("User Manual", """
# User Manual

PaperGlide reads, marks up and signs PDF files. On macOS, use Command (⌘) wherever this manual says Ctrl.

## 1. The window

- The tabs along the top are your open PDFs. You can show them as a list at the left or right instead, with full titles (View settings icon, then Open PDFs).
- The toolbar has icons only. Point at an icon to see its name.
- On Windows and Linux, all menus are behind the Menu icon at the far left. On macOS they are in the menu bar at the top of the screen.
- Each view has its own page number, zoom buttons and Fit width, Fit page and Fit one column.
- PaperGlide remembers your open PDFs, the page you were on, the layout, the colors and the panel sizes.

## 2. Moving around

- Contents lists the sections and subsections. If the PDF has no contents of its own, PaperGlide looks for headings in the text.
- Page thumbnails shows every page as a small picture.
- Click a mention such as "Fig. 2", "Eq. (3)", "Table 1" or "[12]" to jump there. Point at it for a moment to see a preview without leaving the page.
- After a jump, **Back to page …** returns you to exactly where you were. **Top** goes to the first page.
- Hold Ctrl and click a link to open its target in the other view.
- Turn the mouse wheel with Ctrl held down, or pinch on a trackpad, to zoom.

## 3. Split view

- Vertical split puts two views side by side. Horizontal split puts one above the other. Drag the space between them to change their sizes.
- Both views can show different parts of the same PDF, or two different PDFs. Click a view first; the tabs and tools then work on it.
- The chain icon scrolls both views together, which helps when you compare two versions.

## 4. Copying exactly what you select

- Select from any word to any other word, also starting and ending in the middle of a line. A small bar offers Copy text, Copy as image, Save image, Highlight and Underline.
- **Copy text** joins the lines of a paragraph and mends words split by a hyphen. The ⋯ menu can keep the line breaks.
- **Copy as image** makes a picture of exactly the selected words and the equations between them. Words on the first and last line that you did not select are left out.
- The Snapshot icon opens a panel with the picture. Choose 300, 600 or 1200 dpi, a white or transparent background, and PNG, TIFF or PDF. PDF is vector and stays sharp at any size.
- Snapshot can also follow a rectangle or take a whole page.
- Double-click selects a word, triple-click a paragraph, Shift-click extends the selection.

## 5. Markup

- Highlight, underline, strike through or wavy underline: choose the tool and drag over words, or select words first and then click the tool.
- Text: click on the page and type. Click elsewhere to finish. Double-click the text later to change it.
- Note: a sticky note with your comment.
- Pen, box, ellipse, line and arrow. Hold Shift for straight lines.
- With the Select tool, click any markup to change its color, add a note or delete it. Drag drawings, text and signatures to move them, or drag a corner to resize.
- The Notes panel lists all markup and exports it to Word or Markdown with page numbers.
- Ctrl+Z undoes. After saving, earlier steps can no longer be undone.

Markup is saved inside the PDF as standard annotations, so other PDF readers show it too.

## 6. Signature

Draw your signature, type your name, or upload a photo or scan of it. PaperGlide removes the paper from a photo. Click on the page to place it, then drag or resize it. Signatures you keep are stored only on your computer; right-click one to delete it.

This is a picture of your signature. It is not a certificate-based digital signature.

## 7. Forms

Click a field and type. Tab moves to the next field. Click boxes to tick them. Save the PDF to keep what you filled in.

## 8. Saving

- Ctrl+S saves into the same file. Save As makes a new one.
- If PaperGlide or the computer stops unexpectedly, it offers to bring back your unsaved markup the next time you open that PDF.
- If another program replaces the file (for example when LaTeX makes it again), PaperGlide loads the new version and stays on the same page.

## 9. Finding words

- Ctrl+F searches this PDF. Ctrl+Shift+F searches all open PDFs.
- Results are grouped by PDF. F3 goes to the next one.

## 10. Figures and equations

This panel collects figures, tables and numbered equations. Click one to go there. Right-click to copy or save it, or save all as images. Photos are saved at their own resolution.

## 11. Groups of PDFs

Right-click a tab, then Group, to put PDFs in a named group such as "Thesis chapter 2". File › Open Group opens them all again later. Closing a PDF does not remove it from its group.

## 12. Changing pages

In the thumbnails, select pages and drag them to a new place, rotate or delete them. Right-click for more: insert another PDF, or save pages as a new PDF. Your file changes only when you save.

## 13. Measure

- Tools › Measure › Set Scale: draw a line along the scale bar of a microscope picture and type its length.
- Then draw lines across particles. PaperGlide shows each length, the average and the standard deviation.
- Copy results pastes into Excel.

## 14. Read a graph

- Tools › Read a Graph: drag a rectangle around the graph.
- Click two known points on each axis and type their values. Tick the box for a logarithmic axis.
- Click on a curve to trace it by its color, or click single points. Copy the data or save it as CSV.

## 15. Copy a table

Tools › Copy a Table: drag a rectangle around the table, check the cells, then copy for Excel. Always compare the numbers with the original.

## 16. Scanned pages

Tools › Recognize Text makes scanned pages searchable. It runs on your computer. Save the PDF to keep the text.

## 17. Read aloud and citations

- Tools › Read Aloud uses your computer's own voice and marks the sentence being read.
- Tools › Copy Citation makes a BibTeX entry. Look up online asks doi.org for the complete one.
"""),

    ("Quick Start", """
# Quick Start

- Drop a PDF into the window, or press Ctrl+O.
- Drag over words. Use the small bar to copy them as text or as an image.
- Click the Vertical split icon to read two places at once.
- Click "Fig. 2" or "Eq. (3)" in the text to jump there, then click **Back to page …** to return.
- Press H and drag to highlight. Press V to go back to selecting.
- Press Ctrl+S to save.

## Make it the default

Tools › Make PaperGlide the Default PDF Reader explains the one step your system asks for.
"""),

    ("Keyboard Shortcuts", """
# Keyboard Shortcuts

On macOS, use Command (⌘) for Ctrl.

## Files

- **Ctrl+O** open, **Ctrl+S** save, **Ctrl+Shift+S** save as, **Ctrl+P** print
- **Ctrl+W** close, **Ctrl+Shift+T** reopen the last closed PDF
- **Ctrl+Tab** and **Ctrl+Shift+Tab** next and previous PDF (Control+Tab on macOS)

## Reading

- **Space** and **Shift+Space** one screen down and up
- **Left** and **Right** previous and next page
- **Home** first page, **End** last page, **Ctrl+G** go to a page (⌥⌘G on macOS)
- **Alt+Left** back to where you were, **Alt+Right** forward
- **Ctrl+1** one view, **Ctrl+2** vertical split, **Ctrl+3** horizontal split
- **Ctrl++** and **Ctrl+-** zoom, **Ctrl+0** fit width, **Ctrl+9** fit page, **C** fit one column
- **F6** contents, **F7** thumbnails, **F8** figures, **F9** notes, **F11** full screen

## Tools

- **V** select, **S** snapshot, **H** highlight, **U** underline, **T** text, **N** note, **P** pen, **E** eraser, **G** signature
- **Ctrl+C** copy text, **Ctrl+Shift+C** copy as image
- **Ctrl+F** find, **Ctrl+Shift+F** find in all open PDFs, **F3** next (⌘G on macOS)
- **Ctrl+M** measure (⇧⌘M on macOS), **Ctrl+Shift+R** read aloud
- **Delete** remove the selected markup, **Esc** back to selecting
"""),

    ("Troubleshooting", """
# Troubleshooting

## Windows says "Windows protected your PC"

The installer is not signed with a paid certificate. Click **More info**, then **Run anyway**. This appears only once.

## macOS says the app cannot be opened

Click **Done**. Open **System Settings › Privacy & Security**, scroll down and click **Open Anyway** next to PaperGlide. This appears only once.

## I cannot select text

The page is probably a scan, which is a picture of text. Use Tools › Recognize Text in Scanned Pages.

## Copied equations look scrambled

PDF files store equations as single signs without their layout. Use Copy as image instead.

## A figure is missing in the Figures panel

The panel looks for captions such as "Figure 2". Unusual layouts can be missed. Use Snapshot with the rectangle.

## Read aloud is silent

It uses the voices of your computer. On Linux, install speech-dispatcher and espeak-ng.

## Saving does not work

The file may be read-only, or open in another program. Use File › Save As with another place.

## Something else

Tools › Open Settings Folder has a file named errors.log. Please send it with a short description to moinulshdu@gmail.com.
"""),

    ("Limitations", """
# Limitations

- Signatures are pictures, not certificate-based digital signatures. Saving a PDF that already has a digital signature makes that signature invalid.
- XFA forms (made with Adobe LiveCycle) and scripts inside PDFs do not run.
- Comments, text boxes and stamps made in other programs are shown but cannot be edited, except highlights, underlines, notes, boxes, ellipses and drawings.
- Contents, figures, tables and equations are found by looking at the page. Unusual layouts can give wrong or missing entries.
- Copied tables and traced graphs are estimates. Check them before you use the numbers.
- Measurements are as exact as the scale bar and the line you draw.
- Text recognition works best with printed English and Latin letters, not handwriting.
- An image saved as PDF (vector) looks exactly like your selection, but the rest of the page is only hidden, not deleted. Do not use it to hide confidential text.
- Merging, splitting, compressing and passwords are in the PDF Image Converter app.
"""),

    ("Privacy & Safety", """
# Privacy & Safety

- Your PDFs stay on your computer. PaperGlide has no account, no tracking and no advertising.
- PaperGlide uses the internet only when you ask it to: Look up online sends the DOI to doi.org, Search the web and web links open your browser, and Python Packages downloads packages when you confirm.
- Text recognition and reading aloud run on your computer. Your system's voices may have their own settings.
- Scripts inside PDFs never run. Only web and email links are opened, never programs.
- Saving writes a complete new file first and then replaces the old one, so a power cut does not damage your PDF.
- The settings folder keeps your settings, recent files, kept signatures and unsaved markup. Deleting the folder removes them.
"""),

    ("How It Is Built", """
# How It Is Built

PaperGlide is written in Python.

- **Qt for Python (PySide6)** draws the window (LGPL licence).
- **PDFium**, the PDF engine of the Chrome browser, draws pages and reads text (BSD and Apache licences), through pypdfium2.
- **pikepdf** and qpdf write markup and page changes into the PDF (MPL 2.0 and Apache licences).
- **RapidOCR** and ONNX Runtime recognize text (Apache and MIT licences).
- **NumPy** and **Pillow** handle positions and pictures.

## Why it stays smooth

- All PDF work runs on its own thread, so scrolling never waits for a page.
- Only the pages on screen and their neighbours are drawn. Work for pages you scrolled past is cancelled.
- All open PDFs share one limited store of drawn pages. PDFs you are not looking at take almost no memory.
"""),
]


def as_markdown():
    return "\n\n".join(t.strip("\n") for _, t in PAGES) + "\n"
