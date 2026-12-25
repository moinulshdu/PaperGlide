# Changelog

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
