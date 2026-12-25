# Make the .exe and .dmg with GitHub

GitHub builds every installer on its own computers. You only need GitHub Desktop and a web browser. No Terminal, no Python.

## Part 1. Put PaperGlide on GitHub (once)

1. Unzip `PaperGlide.zip`. Move the whole **PaperGlide** folder to `Documents/GitHub`. Use this folder as it is; do not copy files out of it, because it contains a hidden folder named `.github` that makes the installers.
2. Open **GitHub Desktop** and choose **File › Add Local Repository…**. Select the PaperGlide folder.
3. It says that this is not a Git repository. Click **create a repository**.
4. Set **Git ignore** to None and **License** to None, because both are already there. Leave **Initialize with a README** unticked. Click **Create Repository**.
5. Click **Publish repository**. Keep the name **PaperGlide**. Untick **Keep this code private**. Click **Publish Repository**.

A public repository builds for free. A private one uses your monthly free minutes, and Mac minutes count more.

**Check:** on the GitHub page of the repository you should see a folder named `.github`. If it is missing, the hidden folder was left behind. In Finder press Command+Shift+. to see it.

## Part 2. Try the build first (recommended)

1. On the GitHub page, open the **Actions** tab. If GitHub asks, click the button that enables workflows.
2. Click **Build installers** at the left, then **Run workflow**, then the green **Run workflow** button.
3. Wait until all four jobs have a green check: Windows, Mac with Apple chip, Mac with Intel chip, Linux.
4. Open the finished run and scroll down to **Artifacts**. Download the one for your computer, unzip it, install PaperGlide and try it.

## Part 3. Make the release

1. On the GitHub page, click **Releases** at the right, then **Draft a new release** (or **Create a new release**).
2. Click **Choose a tag** (or **Select tag**), type `v1.3.0` and click **Create new tag**. The tag must be `v` followed by the version, or the build stops with a message.
3. Title: `PaperGlide 1.3.0`. Paste the text for 1.3.0 from `CHANGELOG.md` as the description.
4. Click **Publish release**.
5. The build starts by itself. When it has finished, the release page has these files:

   - `PaperGlide-1.3.0-Windows-Setup.exe`
   - `PaperGlide-1.3.0-macOS-AppleSilicon.dmg`
   - `PaperGlide-1.3.0-macOS-Intel.dmg`
   - `PaperGlide-1.3.0-Linux-x86_64.AppImage`
   - `PaperGlide-1.3.0-Linux-amd64.deb`

The link for your website is `https://github.com/moinulshdu/PaperGlide/releases/latest`.

## Part 4. If a job has a red cross

1. Open the run in **Actions** and click the red job.
2. Open the step with the red cross and copy its last 30 lines or so.
3. Send them to Claude in this project.

If a download failed or a server was busy, click **Re-run jobs › Re-run failed jobs**. The other installers are not affected by one that fails.

## Later versions

1. Change `__version__` in `paperglide/__init__.py` (for example `1.3.1`) and add a section to `CHANGELOG.md`.
2. In GitHub Desktop, write a summary, click **Commit to main**, then **Push origin**.
3. Do Part 3 again with the new tag, for example `v1.3.1`.

Installing a new version replaces the old one and keeps all settings.

## Earlier versions

Do not delete old releases. **Help › Go Back to an Earlier Version** in PaperGlide lists every release that is on this page, and installs the one you choose. Drafts and pre-releases are not shown.

If a new version turns out to be bad, open its release on GitHub, click the pencil, tick **Set as a pre-release** and click **Update release**. PaperGlide then stops offering it, and new visitors get the version before it.

To get the old source code back, open **History** in GitHub Desktop, right-click the commit of the new version and choose **Revert Changes in Commit**, then push.

## Publish a word library

A library in the folder `libraries` appears in PaperGlide for everyone, under **Tools › Word Libraries › Look for new ones**. No new version of the app is needed.

1. In PaperGlide, open **Tools › Word Libraries** and click the share icon next to the library. Save the `.pgwords` file.
2. On your repository page, open the folder `libraries` and click **Add file › Upload files**. Drop the file there and click **Commit changes**.
3. To update it later, upload the new file with the same name. PaperGlide offers the update when the version in the file is higher; it goes up each time you save the library.

Other people can send you their file in an issue, or as a pull request. Look through it in PaperGlide before you add it.

## The first-start warning

Windows and macOS warn about apps without a paid signature. The README explains the two clicks. To remove the warning you would need an Apple Developer membership (about 99 US dollars a year) and a Windows code-signing certificate from another company.
