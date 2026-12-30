<p align="center"><img src="paperglide/assets/icon.png" width="128" alt="PaperGlide icon"></p>

# PaperGlide

A fast, clean PDF reader for Windows, macOS and Linux. It stays smooth with 50 PDFs open, and copies exactly what you select, equations included, as text or as a sharp picture.

![PaperGlide with a paper in vertical split view](docs/screenshots/split.png)

## Download

Get the installer from the [latest release](../../releases/latest). No Python is needed.

| System | File |
|---|---|
| Windows 10 or 11 | `PaperGlide-…-Windows-Setup.exe` |
| Mac with Apple chip (M1 or newer) | `PaperGlide-…-macOS-AppleSilicon.dmg` |
| Mac with Intel chip | `PaperGlide-…-macOS-Intel.dmg` |
| Linux, any | `PaperGlide-…-Linux-x86_64.AppImage` |
| Ubuntu 24.04 or newer | `PaperGlide-…-Linux-amd64.deb` |

macOS 15 or newer is needed. The installers are not signed with a paid certificate, so the first start shows a warning:

- **Windows:** click **More info**, then **Run anyway**.
- **macOS:** drag PaperGlide into Applications and open it. Click **Done** on the warning, then open **System Settings › Privacy & Security** and click **Open Anyway**.
- **Linux AppImage:** right-click the file, open **Properties**, allow it to run as a program, then double-click it.

## What it does

- **Exact selection.** Start and end anywhere in a line. Copy as text, or as an image at 300, 600 or 1200 dpi, or as a vector PDF.
- **Split view**, side by side or one above the other, with the same PDF or two different ones.
- **Jump and come back.** Click "Fig. 2" or "Eq. (3)" to go there, or point at it for a preview. **Back to page …** returns to the exact spot.
- **Markup:** highlight, underline, strike through, text, notes, equations (LaTeX), pen, shapes, signatures and forms, saved as standard PDF annotations.
- **Many PDFs:** tabs at the top, left or right, named groups, and search in all open PDFs.
- **Read Aloud for science.** A natural voice that skips citation numbers, says abbreviations in full, and reads units, formulas and equations in words. Long equations are described, figures appear while their captions are read, and a paper goes on where you stopped. Save a paper as an MP3 for your phone.
- **You see what you heard:** a thin line beside each paragraph, and a percentage for each section and paper. You can mark what you read yourself, too. Whole papers can be prepared in advance, so listening starts at once.
- **Citations as cards:** click [12] or a raised number and read the reference without leaving the page. Open it online, in Google Scholar, or as your own PDF.
- **Quick listen and listening list.** Hear only abstract, captions and conclusions, or several papers in a row.
- **Word libraries.** Let it look through your papers for the terms it is not sure of, correct them by ear, and share the list as one small file.
- **Contents for every PDF:** make your own sections and bookmarks and save them in the file.
- **Graph reader:** axes and curves are read automatically, you correct what is wrong, and the data goes to Excel, CSV or text files. Contour plots and heat maps with a color bar too. Smooth or fit curves on top of the original graph, get evenly spaced points, and compare curves from different papers.
- **Research tools:** figure and equation list, measuring from a scale bar with a size histogram, table copy, notes to Word, BibTeX.
- **Compare two versions** of a PDF word by word, and collect the notes of many papers in one Excel table.
- **Print window** with a live preview: several pages on a side, both sides, cut-off margins, without the reference pages, or as a PDF.
- **Comfort:** night and sepia colors, updates from the Help menu, text recognition for scans, and everything is as you left it next time.

![Read Aloud follows the text and skips the citation numbers](docs/screenshots/read-aloud.png)

![The terms of your papers, to listen to and correct](docs/screenshots/terms.png)

![Two versions of a PDF compared word by word](docs/screenshots/compare.png)

![The graph reader with three curves](docs/screenshots/graph.png)

![A selection with an equation in the Snapshot panel](docs/screenshots/snapshot.png)

![Open PDFs in a side list with groups, night colors](docs/screenshots/night.png)

The complete guide is in [USER_MANUAL.md](USER_MANUAL.md) and in the app's Help menu.

## Run it from the source code

You need Python 3.10 or newer (3.12 for text recognition). Then double-click:

- Windows: `Start PaperGlide (Windows).bat`
- macOS: `Start PaperGlide (macOS).command`
- Linux: `start_paperglide.sh`

The first start asks before it installs the Python packages.

## Privacy

Your PDFs stay on your computer. There is no account and no tracking. The internet is used only when you ask for it, for example to look up a DOI or to check for updates.

## Make the installers

See [docs/GITHUB_GUIDE.md](docs/GITHUB_GUIDE.md). GitHub builds all of them; no Terminal is needed.

## Credits

The idea, features and design of PaperGlide are by moinulshdu (moinulshdu@gmail.com), who directed its development step by step. The code and documentation were written with the help of Claude, an AI assistant made by Anthropic (model: Claude Opus 5.6), December 2026.

PaperGlide uses Qt for Python, PDFium, pikepdf, RapidOCR, ONNX Runtime, the Kokoro voice and more. Their licences are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

MIT. See [LICENSE](LICENSE). If PaperGlide helps your work, a kind acknowledgment would be warmly appreciated.
