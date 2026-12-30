"""The text of the in-app manual (Help menu). Also written to USER_MANUAL.md.

Simple markup: "# " page title, "## " heading, "- " bullet, lines starting with
four spaces are shown as code, **text** is bold.
"""

PAGES = [
    ("User Manual", """
# User Manual

PaperGlide reads, marks up and signs PDF files. On macOS, use Command (⌘) wherever this manual says Ctrl.

## 1. The window

- The tabs along the top are your open PDFs. You can show them as a list at the left or right instead, with full titles (View settings icon, then Open PDFs). The list button at the left of the toolbar shows or hides them.
- In the list, the file name is on top and the title below it. The last line shows the page, and with a percentage what you read (book), heard (headphones) and prepared as audio (sound wave). An orange dot means that changes are not saved yet.
- The toolbar has icons only. Point at an icon to see its name.
- On Windows and Linux, all menus are behind the Menu icon at the far left. On macOS they are in the menu bar at the top of the screen.
- Each view has its own page number, zoom buttons and Fit width, Fit page and Fit one column.
- PaperGlide remembers your open PDFs, the page you were on, the layout, the colors and the panel sizes.

## 2. Moving around

- Contents lists the sections and subsections. If the PDF has no contents of its own, PaperGlide looks for headings in the text. You can change the list or make your own (section 18).
- Page thumbnails shows every page as a small picture.
- Click a mention such as "Fig. 2", "Eq. (3)" or "Table 1" to jump there. Point at it for a moment to see a preview without leaving the page. A click on a citation such as "[12]" opens a card with the reference (section 20).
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
- **Copy as image** makes a picture of exactly the selected words and the equations between them. Words on the first and last line that you did not select are left out. When your selection touches a part of a fraction, a root, a sum or a bracket, the whole piece is included.
- The Snapshot icon opens a panel with the picture. Choose 300, 600 or 1200 dpi, a white or transparent background, and PNG, TIFF or PDF. PDF is vector and stays sharp at any size.
- Snapshot can also follow a rectangle or take a whole page.
- Double-click selects a word, triple-click a paragraph, Shift-click extends the selection.

## 5. Markup

- Highlight, underline, strike through or wavy underline: choose the tool and drag over words, or select words first and then click the tool.
- Text: click on the page and type. Click elsewhere to finish. Double-click the text later to change it. Drag a handle to change the box: the text wraps again and its size stays.
- Note: a sticky note with your comment.
- **Equation** (key Q): choose the Σ beside Text and Note, then click where it belongs. See below.
- Pen, box, ellipse, line and arrow. Hold Shift for straight lines.
- **The style bar** appears while you type, after you draw, and when you click any markup with the Select tool.
- In the bar for text: font, size, bold, italic, alignment, color and background. For the pen and shapes: color, thickness, solid, dashed or dotted, fill and opacity. A box can become an ellipse, a line an arrow, and a highlight an underline.
- What you chose last is the standard for the next one.
- Drag drawings, text and signatures to move them, or use the arrow keys. Drag a handle to resize.
- The Notes panel lists all markup and exports it to Word or Markdown with page numbers.
- Ctrl+Z undoes. After saving, earlier steps can no longer be undone.

Markup is saved inside the PDF as standard annotations, so other PDF readers show it too.

### Equations

Type the equation as LaTeX. The box shows it while you type.

- Click a sign instead of typing its name: structures, Greek letters, signs and chemistry.
- Tab goes to the next empty place, for example from the top of a fraction to the bottom. Enter inserts the equation, Shift+Enter starts a new line, Esc cancels.
- When something is missing, a line below says what, for example "A closing } is missing."
- Reactions and formulas go into `\\ce{ }`: `\\ce{H2O}`, `\\ce{Cd^2+ + S^2- -> CdS v}`, `\\ce{A <=>[\\Delta] B}`.
- Double-click the equation later to change it. Drag a corner to make it larger or smaller. Size, color and background are in the style bar.
- Right-click an equation to copy its LaTeX.

Equations stay sharp at any zoom, and other PDF readers show and print them. Only PaperGlide can edit them again.

## 6. Signature

Draw your signature, type your name, or upload a photo or scan of it. PaperGlide removes the paper from a photo. Click on the page to place it, then drag or resize it. Signatures you keep are stored only on your computer; right-click one to delete it.

This is a picture of your signature. It is not a certificate-based digital signature.

## 7. Forms

Click a field and type. Tab moves to the next field. Click boxes to tick them. Save the PDF to keep what you filled in.

## 8. Saving

- Ctrl+S saves into the same file. Save As makes a new one.
- **Rename or move a PDF:** click its name above the page, press F2, or right-click it in the list. Change the name, choose another folder under Where, or both. This is the same file in a new place, not a copy.
- Your page, heard and read marks, groups, prepared audio and unsaved markup stay with it. PaperGlide asks before it replaces another file.
- If Zotero, Mendeley or EndNote keeps the file, rename it there. Otherwise that program may not find it any more.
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
- **Sizes** shows a histogram with the average, the spread and a normal curve. Save it for Excel or as a picture.
- Copy results pastes into Excel.

## 14. Read a graph

- Tools › Read a Graph: drag a rectangle around the graph, with the numbers on its axes. Or right-click a figure and choose Read the Graph.
- PaperGlide reads the axis numbers, finds logarithmic scales, and traces every curve or group of points by its color. For a scanned graph it recognizes the numbers first, which takes a few seconds.
- **You have the last word.** The numbers that were read stand on rulers beside the graph. Red numbers and red points look doubtful. Click a number to change it; empty the box to remove it.
- Hold **Space** to see the graph alone.
- The tools: move points, add points, erase points, draw over a curve, find a curve by its color, and read only a part. Undo works for everything.
- A click beside a line puts the point in the middle of the line. With **Alt** it stays where you click.
- Click a point and use the **arrow keys** to move it in small steps, with Shift in larger ones. **Q** and **W** go to the point before and after, **Delete** removes it.
- **Read only a part:** drag a frame around it. With Shift, that part is left out. A click reads the whole graph again. In a figure with several graphs, frame one of them.
- **Straighten** turns a tilted scan by itself. For a photo, click the four corners of the plot.
- **Find error bars** appears for separate points. Drag an end to correct it.
- **Ignore grid lines** is on. Switch it off if a flat curve is missing.
- Change an axis to linear, logarithmic or 1/x at the right. If the axes cannot be read, choose **Set the axes by clicking** and type four values.
- For each curve you see the highest point, the width at half height and the area. Double-click a name to rename the curve.
- **Save** as Excel, CSV or text (.txt). Excel holds all curves on one sheet and the measurements on another. **My work** keeps the picture and everything you changed in one file; open it again with Tools › Open a Saved Graph, or drop it on the window.
- **Keep to compare** remembers a curve. **Tools › Compare Curves** shows curves from different papers in one plot: as they are, all with the highest point at 1, or stacked.

**Fit a curve**

- **Smooth:** for a curve without a known formula. The smooth curve is the standard one. It finds the best smoothness by itself, or you move the slider. An FFT filter suits dense, noisy data.
- **Formula:** line, polynomial, one to three exponential decays, power law, logarithm, S-curve, binding (Langmuir, Hill) and ITC with one kind of site.
- **Peaks:** Gauss, Lorentz or a mix, with position, height, width at half height and area.
- **Own:** type a formula such as a*exp(-x/b) + c. x is the axis; every other letter is a number to be found. If no fit is found, give start values such as a=1, b=20.
- **Points:** the fit lies on the original graph. Orange parts show where it leaves the printed line. Add, move or delete points there, or click **Add missing points**. New points always come from the printed line, never from the fit.
- **Compare fits** tries the usual ones and shows how well each one predicts points that it has not seen.
- **New points:** choose a step, a number of points, or type your own x values. **Add the fit to the curves** puts the fit into the graph window.
- Fitted points follow the fit. They are not new measurements, and no fit can bring back a peak where no point was read.
- Lines of the same color that nearly touch can still be mixed up. Draw over the wrong part to correct it.

Where one curve hides another, the hidden part cannot be read.

**Contour plots and heat maps**

- When the graph has a color bar, PaperGlide turns every color into a number. Include the color bar and its numbers in your rectangle.
- Move the mouse over the plot to see x, y and the value. In a plot with color steps you see the range of the step.
- Cut across, up, or along any line; the cut appears at the right. You can fit it, keep it to compare, or save it.
- **Save the whole plot as a table** gives a grid for Excel, or a list of x, y and value as CSV.
- If the plot or the color bar was not found, take the last two tools and drag over them. Right-click an axis or the bar to type a value.

## 15. Copy a table

Tools › Copy a Table: drag a rectangle around the table, check the cells, then copy for Excel. Always compare the numbers with the original.

## 16. Scanned pages

Tools › Recognize Text makes scanned pages searchable. It runs on your computer. Save the PDF to keep the text.

## 17. Read aloud

- Tools › Read Aloud reads from the page you are on. To start at a word, select it and choose Read aloud from here.
- It reads like a scientist: citation numbers are skipped, abbreviations are said in full as the paper defines them ("NCs" becomes "nanocrystals"), units, formulas and symbols become words, and equations are read from their layout.
- The buttons, from the left: previous section, previous sentence, pause, next sentence, next section, stop. Space also pauses.
- **Highlighter icon** (Ctrl+Shift+H): highlights the sentence you just heard, and reading goes on. Press again to remove it.
- **Person icon:** choose the wrong word of this sentence and type how it is said.
- **Sum icon:** reads the last equation slowly and exactly, part by part.
- **Moon icon:** stops after this section, or in 15, 30 or 60 minutes.
- Next to the settings you see the time left in this section and in the whole paper.
- **Lines in the margin** stand beside every sentence that you heard to its end. The small headphones sign shows where you stopped; click it to go on. Contents shows a percentage or a check mark for each section. The headphones button in the toolbar shows or hides the lines; listening is counted either way. Equations, figures, captions, headings and references get no line and do not count. To start fresh, right-click the paper in the list and choose **Mark as Not Heard**. The lines are never saved in the PDF and never printed.
- **What you read yourself:** switch on the book button in the toolbar, then select a word or a sentence. The whole sentence gets a violet line. Select it again to remove the mark, or press Ctrl+Z. Shift+click marks everything from the last mark to there. **Mark as Not Read** in the list starts fresh.
- Each paper remembers where you stopped listening. Press Read Aloud again and choose **Continue there**.
- Choose a voice by its name: 20 American and 8 British ones. Heart is the standard one. Set the speed next to it.
- **Equations:** short ones are read in full. Of long ones you hear what they give ("Equation 4 gives theta, the total fractional occupancy"), and an equation that cannot be read safely is announced. No equation is skipped in silence.
- **Figures:** the caption is read once, after the paragraph that mentions the figure first, panel by panel. The figure appears in the corner meanwhile. The picture itself is not described.
- The settings icon chooses what is read: citations, abbreviations, formulas, equations, figures and tables, and the authors, notes and references.
- Author names, addresses, footnotes and acknowledgments are left out. Turn on **Read Authors, Notes and References** in the settings to hear them.
- **Quick Listen** in the Tools menu reads only the abstract, the figure captions and the conclusions.
- **Listening List** in the Tools menu reads several papers one after the other.
- **Abbreviations and Your Own Words** lists what was found in the paper. Correct it, or add your own. Or select a word and choose **Say it like this**. Your words are kept for every paper.
- **Word Libraries** hold the pronunciations of a whole field. See the next section.
- **Save as Audio** makes an MP3 file with a chapter for each section. Send it to your phone and listen anywhere.

The voice runs on your computer and needs no internet.

**Saved audio**

- What was read once is kept, so it starts at once the next time, at any speed. One hour needs about 30 MB.
- **Tools › Saved Audio** prepares whole papers in advance. Switch on **Prepare my open PDFs automatically**, or right-click a paper and choose **Prepare Audio First**. One paper is finished before the next one begins. Drag papers to change the order.
- Automatic preparing waits for the charger. You can allow the battery and choose at which charge it stops.
- When the space is full, the audio of the papers that you opened longest ago is deleted first. It can always be made again.
- In the lists, headphones with a percentage mean how much you heard, a book how much you marked as read, and a sound wave how much is ready to listen. A check mark means all. The wave is orange while the paper is being prepared, and a star means that it comes first.

## 18. Word libraries

A word library is a list that tells Read Aloud how to say the terms of a field. Open it with Tools › Word Libraries. "Chemistry" comes with PaperGlide; its terms were not checked by ear yet.

**Make your own**

1. Choose Tools › Find Terms in My Papers and pick a folder of PDFs from your field. Ordinary PDFs are fine. PaperGlide lists only the terms that it is not sure of, the most used first, with the sentence they come from. Reference lists are left out.
2. Listen (Space). If it is wrong, change the text in "Say it like". Then tick it (Enter), or skip it (Delete).
3. Click **Save library** and give it a name. Read Aloud uses it at once, also for the plural.

You can stop at any time and go on later with **Go on with the last check**.

**How to write a sound**

- Write it as it sounds, with a hyphen between the parts and the loud part in capitals: LANG-myoor, ZWIT-er-eye-ON-ik, NIK-tide.
- Useful letters: ay (day), ee (see), igh or eye (high), oh (go), oo (moon), ow (cow), oy (boy), uh (about), ah (father), aw (law), er (paper), zh (vision).
- Ordinary words work too: for CsPbX3 write "cesium lead halide".
- If you know phonetic letters, write them between slashes: /ˈlæŋmjʊər/.

**Share it**

- The share icon saves a .pgwords file. Anyone with PaperGlide opens it with a double-click. It holds only the terms and their sounds, never your papers or sentences.
- It can also be saved as an Excel or CSV file, edited there, and brought back with the folder icon.
- **Look for new ones** shows the libraries that are published in PaperGlide's place on GitHub.

**Which one wins?** Your own words first, then what the paper itself says about its abbreviations, then the terms that you checked in a library, then the other terms from the top library to the bottom one.

## 19. Your own contents and bookmarks

- Click the pen at the top of the Contents panel. Double-click a title to rename it; the icons add, delete, move and change the level.
- Select words on the page and choose **Add to contents** in the ⋯ menu to make a section or a subsection.
- Ctrl+B adds a bookmark at the place you are reading.
- **Save contents in the PDF** keeps them in the file, so other PDF readers show them too.

## 20. Citations

Click a citation in the text, such as [12], [3-6] or a small raised number. A card shows the reference, and the page stays where it is:

- **Open online** opens the link or DOI in your browser. **Google Scholar** searches for the reference.
- **Open my copy** appears when PaperGlide knows a PDF of that paper on your computer.
- **Copy** copies the reference. **Go there** jumps to the reference list; the Back button returns.

To jump at once, hold Ctrl and click: the list opens in the other view.

Tools › Copy Citation makes a BibTeX entry. Look up online asks doi.org for the complete one.

## 21. All notes in one table

File › All Notes as One Table collects the highlights and notes of all open PDFs in one Excel or CSV file, with the paper, page, section, marked text and your note. This helps with a literature review.

## 22. Compare two versions of a PDF

Tools › Compare Two Versions shows two PDFs side by side. Changed words are yellow, added words green and removed words red. The arrows (F4 and Shift+F4) go from change to change, and the table icon saves the list for Excel. Only words are compared, not pictures.

## 23. Updates

Help › Check for Updates looks on GitHub for a newer version, shows what is new and installs it after you agree. It looks only when you click, unless you choose once a week. Your PDFs, tabs and settings stay.

**Going back:** Help › Go Back to an Earlier Version lists every published version. Choose one, and PaperGlide downloads it and starts again with it. Your PDFs, settings and words stay. Things that the earlier version does not know, such as word libraries, come back with the next update.

## 24. Sync your devices

Tools › Sync My Devices keeps your words, word libraries, reading places and voice choices the same on all your computers and phones. **Help › Sync Your Devices** shows the setup.

- A change goes up a few seconds after you make it. Your other devices get it within a minute, or when you open PaperGlide there.
- When you were further in a paper on another device, PaperGlide asks: **Continue there** or **Stay here**. It never jumps by itself. The paper must be on both devices; its file name does not matter.
- Without the internet you work as usual. Everything goes up later.
- The cloud icon at the top right shows that sync is on. A "!" in it means that something needs you: click it.
- If the same word was changed on two devices, the newest change wins. All other changes are joined.
- The lines beside what you heard are joined from all devices. The lines beside what you read travel between your computers.
- **Audio of my papers** can travel too. Choose **All prepared papers**, or **Papers I choose** and then right-click a paper: **Send Audio to My Devices**.

## 25. Print

Ctrl+P opens a window with a live preview. Turn the mouse wheel over it to see the other sheets.

- **Pages:** all, the page shown in the preview, odd, even, or some, for example 1-8, 11. **Skip the reference pages** leaves out pages that hold nothing but references.
- **Sides:** both sides if your printer can. **Both sides by hand** prints the front sides, waits until you turned the stack, and prints the back sides.
- **Paper:** size, portrait or landscape, color or black and white, 1, 2, 4, 6 or 9 pages on each side.
- **Cut off the wide white margins** prints the text larger.
- Print with or without your highlights, notes and drawings.
- **Save as PDF** is in the list of printers. The text in it can still be selected, except in black and white.
- **System window** opens the print window of your computer, for example for a special paper tray.

Your choices are remembered, except pages and copies.
"""),

    ("Quick Start", """
# Quick Start

- Drop a PDF into the window, or press Ctrl+O.
- Drag over words. Use the small bar to copy them as text or as an image.
- Click the Vertical split icon to read two places at once.
- Click "Fig. 2" or "Eq. (3)" in the text to jump there, then click **Back to page …** to return.
- Press H and drag to highlight. Press V to go back to selecting.
- Press Ctrl+Shift+R to listen. Citation numbers are skipped.
- Press Ctrl+S to save.

## Make it the default

Tools › Make PaperGlide the Default PDF Reader explains the one step your system asks for.
"""),

    ("Sync Your Devices", """
# Sync Your Devices

Your words, word libraries, reading places and voice choices travel through the folder **PaperGlide Sync** in your own Google Drive. It is free. You do not need the Google Drive app, and you share nothing with anybody.

## What you do once (about ten minutes)

Google wants to know which app asks for the folder. So you make a small Google project of your own. Use your private Google account; a university or work account can block this. Do it on a computer.

1. Open console.cloud.google.com/projectcreate, sign in, type **PaperGlide** as the project name and click **Create**. Wait a moment and check that PaperGlide is chosen at the top of the page.
2. Open console.cloud.google.com/apis/library/drive.googleapis.com and click **Enable**.
3. Open console.cloud.google.com/auth/overview and click **Get started**. App name: PaperGlide. Support email: yours. Audience: **External**. Contact: your email. Agree, and click **Create**.
4. Open console.cloud.google.com/auth/branding. Google wants a home page and a privacy page of your own before you can publish; a free GitHub Pages site is enough. First add the site under **Authorized domains**, then fill in **Application home page** and **Privacy policy link**. Leave the logo empty. Click **Save**.
5. Open console.cloud.google.com/auth/audience and click **Publish app**, then **Confirm**. It must say **In production**. Otherwise Google ends the connection every 7 days.
6. Open console.cloud.google.com/auth/clients and click **Create client**. Application type: **TVs and Limited Input devices**. This is the type that works the same way on computers and phones. Click **Create**.
7. Click **Download JSON** in the window that appears. Google shows it only this once. Keep the file private.

Google sometimes changes the words on its buttons. The places stay the same.

## Connect the first computer

1. In PaperGlide choose **Tools › Sync My Devices**.
2. Click **Choose Google's file** and pick the file you downloaded.
3. Click **Copy the code and open Google**. Paste the code, choose the same Google account and click **Allow**.
4. Return to PaperGlide. It says **Up to date**.

## Connect every other device

1. On the connected computer click **Copy the setup code**, and send it to yourself, for example by email.
2. On the other device open Sync. On a phone it is under **Settings › Sync my devices**. Paste the code.
3. Allow it on Google's page with the **same Google account**.

You do this once for each device.

## What is stored

- Terms and how they are said, your voice choices, and for each paper a page, a place on it and a few numbers that recognize the paper.
- Never your PDFs, their titles, highlights or passwords. Sentences only as sound, and only if you switch audio on.
- Which places of a paper you heard or read, as numbers.
- The audio of your papers, only if you switch it on: about 25 MB for 50 minutes. You choose how much space it may use. A person who can open your Google Drive could listen to it.
- Without audio, everything together stays under a few megabytes. At most 1,000 papers are remembered.

PaperGlide can see only the files that it made itself, not your other files in Google Drive. You can see the folder **PaperGlide Sync** in Google Drive; please leave its files as they are. If you delete the folder by accident, PaperGlide makes it again.

## Stop

- **Disconnect this computer** stops sync here. Your words stay.
- **Switch Google account** connects this computer with another account. See below.
- **Delete from Google Drive** removes the folder and disconnects all devices. The words on each device stay.

## Move to another Google account

1. On the computer open **Tools › Sync My Devices** and click **Switch Google account**. Read the window and click **Continue**.
2. Click **Copy the code and open Google**. Choose the **new** account. If the old one appears, click **Use another account**. Paste the code and allow the access.
3. PaperGlide asks whether to delete the folder in the old account. Choose **Keep it for now** while other devices still use it.
4. Do the same on your other computers. On a phone open **Settings › Sync my devices**, choose **Disconnect this phone**, and connect again with the new account. Your words, places and audio stay on each device.
5. When all devices are moved, delete the old folder **PaperGlide Sync** at drive.google.com.

You do not need a new Google project. The file or setup code from the first time works for any Google account, as long as the project says **In production**.

## If something does not work

- **"Google does not know this client file":** the type in step 6 was another one. Make a new client.
- **"The Google Drive API is not switched on":** do step 2 again, and wait a few minutes.
- **It asks to connect again every week:** step 5 is missing.
- **"Access blocked":** you used a university or work account, or step 5 is missing.
- **"Google hasn't verified this app":** it is your own project, so this is safe. Click **Advanced**, then go on.
"""),
    ("Keyboard Shortcuts", """
# Keyboard Shortcuts

On macOS, use Command (⌘) for Ctrl.

## Files

- **Ctrl+O** open, **Ctrl+S** save, **Ctrl+Shift+S** save as, **Ctrl+P** print
- **F2** rename or move the PDF
- **Ctrl+W** close, **Ctrl+Shift+T** reopen the last closed PDF
- **Ctrl+Tab** and **Ctrl+Shift+Tab** next and previous PDF (Control+Tab on macOS)

## Reading

- **Space** and **Shift+Space** one screen down and up
- **Left** and **Right** previous and next page
- **Home** first page, **End** last page, **Ctrl+G** go to a page (⌥⌘G on macOS)
- **Alt+Left** back to where you were, **Alt+Right** forward
- **Ctrl+1** one view, **Ctrl+2** vertical split, **Ctrl+3** horizontal split
- **Ctrl++** and **Ctrl+-** zoom, **Ctrl+0** fit width, **Ctrl+9** fit page, **C** fit one column
- **F6** contents, **F7** thumbnails, **F8** figures, **F9** notes, **Ctrl+L** list of open PDFs, **F11** full screen

## Tools

- **V** select, **S** snapshot, **H** highlight, **U** underline, **T** text, **N** note, **Q** equation, **P** pen, **E** eraser, **G** signature
- **Ctrl+C** copy text, **Ctrl+Shift+C** copy as image
- **Ctrl+F** find, **Ctrl+Shift+F** find in all open PDFs, **F3** next (⌘G on macOS)
- **Click** a citation for its reference card, **Ctrl+click** to open the list in the other view
- **Ctrl+M** measure (⇧⌘M on macOS), **Ctrl+Shift+R** read aloud, **Space** pause, **Ctrl+Shift+H** highlight what you just heard
- **F4** and **Shift+F4** next and previous change while comparing
- **Ctrl+B** add a bookmark
- **Arrow keys** move the selected markup, **Enter** edit the selected text or equation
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

Check that the right loudspeaker or headphones are chosen in the settings of your computer. If you run PaperGlide from its source code, it offers to download the natural voice once; without it, the voices of your computer are used (on Linux, install speech-dispatcher and espeak-ng).

## Read aloud says a word wrongly

Select the word, open the ⋯ menu and choose Say it like this. Use ordinary words, or write it as it sounds: LANG-myoor. To correct many words at once, use Tools › Word Libraries.

## The update did not work on a Mac

PaperGlide must be in the Applications folder to replace itself. Otherwise it opens the new disk image: drag PaperGlide into Applications and choose Replace.

## Saving does not work

The file may be read-only, or open in another program. Use File › Save As with another place.

## A PDF cannot be renamed or moved

Another program may have it open, or the folder may be protected. Close the other program and try again. Nothing was changed.

## Start again with the standard settings

Choose **Help › Reset All Settings**. Your PDFs, markup, sync, heard and read marks, words, signatures and saved audio stay.

## Something else

Tools › Open Settings Folder has a file named errors.log. Please send it with a short description to moinulshdu@gmail.com.
"""),

    ("Limitations", """
# Limitations

- Signatures are pictures, not certificate-based digital signatures. Saving a PDF that already has a digital signature makes that signature invalid.
- XFA forms (made with Adobe LiveCycle) and scripts inside PDFs do not run.
- Comments, text boxes and stamps made in other programs are shown but cannot be edited, except highlights, underlines, notes, boxes, ellipses and drawings.
- Contents, figures, tables and equations are found by looking at the page. Unusual layouts can give wrong or missing entries.
- Raised citation numbers are told from powers and formulas by their look. Now and then one is missed.
- Numbers from contour plots are only as fine as the color steps of the plot.
- Copied tables and traced graphs are estimates. Check them before you use the numbers. Bar charts and several black curves that cross need your help.
- Read Aloud decides from the layout what is a citation, an abbreviation or an equation. Unusual papers can fool it, and long equations are described, not read in full. The voices speak English.
- Measurements are as exact as the scale bar and the line you draw.
- Text recognition works best with printed English and Latin letters, not handwriting.
- An image saved as PDF (vector) looks exactly like your selection, but the rest of the page is only hidden, not deleted. Do not use it to hide confidential text.
- Merging, splitting, compressing and passwords are in the PDF Image Converter app.
"""),

    ("Privacy & Safety", """
# Privacy & Safety

- Your PDFs stay on your computer. PaperGlide has no account, no tracking and no advertising.
- PaperGlide uses the internet only when you ask it to: Look up online sends the DOI to doi.org, Search the web and web links open your browser, Check for Updates asks github.com for the newest version, Sync talks to your own Google Drive if you connect it, a citation card opens your browser only when you click Open online or Google Scholar, and Python Packages downloads packages when you confirm.
- Text recognition and reading aloud run on your computer. What is read is not sent anywhere.
- An update is installed only when its fingerprint matches the one published on GitHub.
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
- **Kokoro** is the natural voice (Apache licence). Its pronunciation comes from the dictionaries of Misaki and a small network of g2p_en (Apache licence).
- **libsndfile** writes MP3 files (LGPL licence).
- **NumPy** and **Pillow** handle positions and pictures.

## Why it stays smooth

- All PDF work runs on its own thread, so scrolling never waits for a page.
- Only the pages on screen and their neighbours are drawn. Work for pages you scrolled past is cancelled.
- All open PDFs share one limited store of drawn pages. PDFs you are not looking at take almost no memory.
"""),
]


def as_markdown():
    return "\n\n".join(t.strip("\n") for _, t in PAGES) + "\n"
