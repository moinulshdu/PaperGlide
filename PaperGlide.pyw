#!/usr/bin/env python3
"""PaperGlide - start file.

Checks that the required Python packages are installed (and asks before
installing anything), then opens the window. Double-click the launcher for
your system instead of this file:
  Windows: Start PaperGlide (Windows).bat
  macOS:   Start PaperGlide (macOS).command
  Linux:   start_paperglide.sh

The installed version (.exe, .dmg, AppImage or .deb) does not need any of this.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from paperglide import bootstrap  # noqa: E402  (imports no third-party packages)

if __name__ == "__main__":
    if "--ocr-worker" in sys.argv or "--selftest" in sys.argv or bootstrap.ensure_required():
        from paperglide.app import main
        sys.exit(main())
