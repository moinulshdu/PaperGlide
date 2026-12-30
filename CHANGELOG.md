# Changelog

## 1.6.1 (December 2026)

**Markup**

- **One style bar for everything.** It appears while you type, right after you draw, and whenever you click a piece of markup later. What you chose last is the standard for the next one, also after a restart.
- **Text boxes:** Helvetica, Times, Courier or Inter, size, bold, italic, alignment, any color and a background. The standard is Helvetica 8 pt. Handles on all sides change the box: the text wraps again and its size stays.
- **Equations:** a new tool beside Text and Note (key Q). Type LaTeX and see the equation while you type, or click the signs. Chemistry works too: `\ce{Cd^2+ + S^2- -> CdS v}`. Double-click to change it later. It works offline, stays sharp at any zoom, and other PDF readers show it.
- **Pen, box, ellipse, line and arrow:** any color, thickness, solid, dashed or dotted, fill and opacity. Change a box into an ellipse or a line into an arrow, and resize everything by its handles.
- **Highlight, underline, strike through and wavy line** can be changed into each other after you made them.
- Arrow keys move the selected markup.
- Fixed: boxes and ellipses became a little larger each time a PDF was saved and opened again.

**Rename and move**

- **Click the name above the page** to give the PDF another name or put it into another folder. Also with F2 or a right-click in the list. Your page, marks, groups, audio and unsaved markup stay with it.

**Heard and read**

- **Two new buttons in the toolbar:** headphones for the lines beside what you heard (green), a book for what you read (violet). Both are off until you switch them on.
- **Mark what you read:** switch the book on and select a word or a sentence. Select it again to remove the mark. Shift+click marks everything from the last mark to there.
- The lines are straight now, one for each paragraph. Equations, figures, tables, captions, titles, headings, footnotes and references get no line and do not count in the percentages.
- Read marks travel through Google Drive between your computers. They are never written into your PDF.

**Read a Graph**

- **The numbers that PaperGlide read stand on rulers beside the graph.** Nothing covers the original any more. Hold Space to see the graph alone.
- **Fit Curve** replaces Fit Peaks. Smooth a curve (smooth curve, moving average, FFT filter), fit a formula (line, polynomial, exponential decays, power law, logarithm, S-curve, binding, ITC), fit peaks, or type your own formula. The fit lies on the original graph.
- **Evenly spaced points from a fit:** every so much, a number of points, or at your own x values, each with its uncertainty.
- **Add, move and delete points in the fit window.** Orange marks show where the fit leaves the printed line. **Add missing points** takes them from the printed line for you.
- **Better tracing:** black lines that cross are told apart, also solid, dashed and dotted ones. Curves no longer bend at the frame, and one curve is no longer listed twice.
- Clicks jump to the middle of a line or symbol. Arrow keys move a point in small steps.
- Read only a part of a graph, or leave a part out. Straighten tilted scans and photos. Find error bars.
- Save as Excel, CSV or **text (.txt)**, or keep your work in a file and go on later.

**Open PDFs**

- The file name stands on top, the title below it in up to two lines, then the page and what you read, heard and prepared. The numbers stay readable when the list is narrow.
- **A new button at the left of the toolbar** (Ctrl+L) shows or hides the list.

**Print window**

- The right side is no longer cut off on Windows. All dropdowns in PaperGlide have an arrow.
- "Page shown here" follows the preview, and the line below says which page or sheet you see.

**Settings**

- **Help › Reset All Settings** brings back every standard choice. Your PDFs, markup, Google Drive sync, heard and read marks, words, signatures and saved audio stay.

## 1.6.0 (December 2026)

**Read Aloud**

- **What you heard is marked.** A thin line in the margin stands beside every sentence that was read to its end. A small headphones sign shows where you stopped; click it to go on. Contents shows how much of each section you heard. Nothing is written into your PDF. Hide the lines with **View › Show What You Have Heard**.
- **Saved audio.** PaperGlide keeps the sound of a paper, so it starts at once the next time, at any speed. **Tools › Saved Audio** can prepare whole papers in advance, one after another, in the order you choose. Automatic preparing is off until you switch it on. It waits for the charger unless you allow the battery.
- Short first words such as "The", "In", "It" and "To" are no longer rushed.
- The highlight no longer covers the first letter of the next sentence.
- Bluetooth headphones no longer swallow the first word.

**Lists**

- Two small signs with a percentage: headphones for heard, an arrow for ready to listen. The arrow is orange while a paper is being prepared.
- The file name stands below the title in the side list, Recent and the Listening List.

**Citations**

- Click [12], [3-6] or a raised citation number: a card shows the reference while the page stays where it is. From there you can open it online, search Google Scholar, open your own copy, copy it, or go to the list. It also works in papers without built-in links. Nothing goes online until you click.

**Graphs**

- **Contour plots and heat maps:** with a color bar, every color becomes a number. Look up values, cut through the plot in any direction, and save everything for Excel.
- **Fit peaks:** position, height, width and area with their uncertainties (Gauss, Lorentz or mixed).
- **Compare Curves:** keep curves from different papers and show them in one plot.
- **Particle Sizes:** a histogram of your measurements, with average and spread.
- The numbers on the axes are matched with the right marks, also on logarithmic axes.

**Printing**

- A new print window with a live preview: chosen pages, both sides, copies, black and white, 1 to 9 pages on a side, cut-off margins, with or without your markup, without the reference pages, or saved as a PDF.

**Sync**

- The audio of your papers can travel through your own Google Drive, so a paper is prepared only once. It is off until you switch it on. The lines beside what you heard travel too.
- **Switch Google account** moves sync to another account. If you cancel, the old one stays.

## 1.5.0 (December 2026)

Read Aloud was checked on 22 chemistry and physics papers (258 pages): modern journals, supporting information and old scans.

**What is read, and in which order**

- Text beside, above and below wide figures and tables, text in a larger size than the rest of the page, and single lines between figures are no longer skipped. A caption no longer takes in the paragraph below it.
- Author names, addresses, footnotes, acknowledgments, notes and the reference list are left out, so sentences are not interrupted. To hear them, turn on **Read Authors, Notes and References** in the settings of Read Aloud.
- Boxes such as "Box 1" are read after the text around them.
- Small titles inside the text, and headings such as "II. EXPERIMENT", get their pause.
- An equation that is stored as a picture is announced.

**How it is said**

- Signs of older journals (Physical Review, Academic Press, Springer, Elsevier, Nature Communications) that came out as wrong letters: =, -, about, brackets, Greek letters.
- Crystal faces: (100) is "one zero zero" and {111} is "one one one".
- NMR: 1H is "proton", {1H}31P is "proton-decoupled phosphorus thirty-one", (t, 6H) is "triplet, six H".
- Orbitals (4p, 5s), oxidation states such as Pb(II), powers such as 1/2, "per square nanometer", centrifuge speeds in G, microliters, picoamperes, dI/dV, Cd:Se, Figures S1-S3 and many more.
- Abbreviations that a paper defines in the plural are also said in full in the singular, and a name is not said twice when its formula follows.
- Scanned papers: words without spaces between them are separated, A is read as angstrom for sizes, and citation numbers behind a word are left out.

## 1.4.3 (December 2026)

**Read Aloud**

- Fixed: when a figure stood in one column, the paragraph beside it in the other column could be skipped. A line across the top of the page made the figure look as wide as the page. The pictures in Figures and Equations are cut correctly in such papers too.
- Headings in capitals, as in ACS Nano, are recognized: they get their pause, and they appear in Contents for papers that have none.
- Better readings: "electron-hole" and "core-shell" also where the journal prints a minus sign, II-VI as "two-six", 1S as "one S", 1/a2 as "one over a squared", the letter a as a quantity, "eq 3", E(l, n), and the names of single elements such as Si, Cd and Pb.
- Citation numbers right behind a year or a figure number are left out.

(1.4.2 was a version for the iPhone only.)

## 1.4.1 (December 2026)

- **Sync connects again.** Google now refuses the hidden folder that 1.4.0 asked for ("Google did not allow the hidden folder"). PaperGlide uses a normal folder, **PaperGlide Sync**, in your Google Drive instead. It still sees only the files that it made itself.
- The guide **Sync Your Devices** now shows the page **Branding**, which Google wants before you can publish the project.

## 1.4.0 (December 2026)

### New

- **Sync My Devices.** Words, word libraries, reading and listening places, and voice choices are the same on all your computers and phones, through a hidden folder in your own Google Drive. Changes from several devices are joined, the newest one wins, and everything works without the internet and goes up later. PDFs are never uploaded.
- When you were further in a paper on another device, PaperGlide offers to continue there, also for listening.
- A term that you checked now wins over an unchecked one in a higher library.

### Fixed

- "Stop after this section" could miss the end of the section when the voice was late.
- The tests no longer depend on the speed of the computer, which stopped the Mac installers.

## 1.3.0 (December 2026)

### New

- **Equations are read like a person reads them.** Short ones in full, long ones by what they give, and one that cannot be read safely is announced. No equation is skipped in silence. A button reads the last one slowly, part by part.
- **Figures:** the caption is read once, after the paragraph that mentions the figure first, panel by panel, and the figure appears meanwhile. Choose whole caption, first sentence, only the number, or nothing.
- **Continue where you stopped,** jump from section to section, see the time that is left, and let it stop by itself.
- **Highlight while listening,** and correct a word of the sentence you just heard.
- **Quick Listen:** only the abstract, the figure captions and the conclusions.
- **Listening List:** several papers one after the other.
- **All Notes as One Table:** highlights and notes of all open PDFs in one Excel or CSV file.
- **Compare Two Versions** of a PDF, word by word.
- **Go Back to an Earlier Version** in the Help menu.

### Fixed

- Two equations below each other were mixed, and some lost their number.
- Captions stopped after a formula, and a line that starts with "Fig. 4" inside a paragraph was taken for a caption.
- Page headers and the text at the side of a page were part of a figure's picture.
- Paragraphs on pages with many small letters were taken for headings, and sentences were cut at the end of such pages.

## 1.2.0 (December 2026)

### New

- **Word libraries.** Choose a folder of papers, and PaperGlide lists the terms that it is not sure how to say, the most used first. Listen, correct them as text, tick them, and save them as a library that Read Aloud uses at once.
- Libraries are shared as a `.pgwords` file that opens with a double-click, or as Excel or CSV. Published ones are listed inside PaperGlide.
- A first Chemistry library with 257 terms comes with PaperGlide.
- "Say it like this" understands a word written as it sounds, such as LANG-myoor.

### Fixed

- In PDFs that store every letter with size 1 (many journals do), a copied equation was cut, words were split, and Read Aloud paused at the end of every line.
- Symbols from the special fonts of some publishers, such as Δ, θ and brackets, were taken for other signs.
- Read Aloud: "and/or", "core/shell", "CsPbX3", "Cd(oleate)2", concentrations in square brackets such as [L], "nJ" and "2D" are said correctly, longer equations are read, and longer paragraphs next to a reference list are no longer taken for headings.
- Read Aloud no longer reads journal names, page numbers, web addresses and download notes at the edges and sides of a page, or "Reprinted with permission" lines under figures. A sentence goes on over the page break without a stop.

## 1.1.0 (December 2026)

### New

- **Read Aloud understands papers.** Citation numbers are skipped, abbreviations are said in full as the paper defines them, units, formulas and symbols become words, equations are read from their layout, and headings and paragraphs get their pauses.
- **A natural voice** that works without the internet: 28 English voices, with Heart as the standard one. Previous, next, pause and speed.
- **Say it like this:** your own pronunciation for any word, kept for every paper.
- **Save as Audio:** a paper as an MP3 file with chapters, to listen on your phone.
- **Your own contents and bookmarks:** make, rename, reorder and save a contents list in PDFs that have none.
- **Read a Graph reads by itself:** axis numbers, logarithmic scales, all curves and points, also in scanned graphs. You can correct everything, with undo. It gives peak, width and area, and saves for Excel.
- **Check for Updates** in the Help menu.

### Fixed

- A copied picture of an equation could miss a part of a fraction, a root, a sum or a bracket.

### Changed

- The installers are larger, because the voice is built in.

## 1.0.0 (December 2026)

First version.

- Smooth reading with many PDFs open: tabs at the top, or a list with full titles at the left or right
- Vertical and horizontal split view, linked scrolling, Top and Back buttons
- Contents, page thumbnails, figures and equations, notes
- Exact selection copied as text or as a picture (PNG, TIFF, vector PDF), equations included
- Highlight, underline, strike through, wavy underline, text, notes, pen, shapes, signatures, forms
- Previews of figures, equations and references; search in all open PDFs; groups of PDFs
- Measure tool, graph reader, table copy, BibTeX citation, read aloud, text recognition
- Page rotate, delete, move, insert and extract
- Light, sepia and night colors
- Installers for Windows, macOS and Linux
