#!/bin/bash
# Starts PaperGlide on macOS. First time: see README (Gatekeeper).
cd "$(dirname "$0")"
for PY in "$HOME/anaconda3/bin/python3" "$HOME/opt/anaconda3/bin/python3" "/opt/anaconda3/bin/python3" \
          "$HOME/miniconda3/bin/python3" "/Library/Frameworks/Python.framework/Versions/Current/bin/python3" \
          "/opt/homebrew/bin/python3" "/usr/local/bin/python3" "$(command -v python3)"; do
  if [ -x "$PY" ] && "$PY" -c "import sys; sys.exit(sys.version_info < (3, 10))" >/dev/null 2>&1; then
    nohup "$PY" "PaperGlide.pyw" "$@" >/dev/null 2>&1 &
    # close this Terminal window
    osascript -e 'tell application "Terminal" to close (every window whose name contains "Start PaperGlide")' >/dev/null 2>&1 &
    exit 0
  fi
done
osascript -e 'display dialog "Python 3.10 or newer was not found.\n\nThe easiest way is the PaperGlide .dmg, which needs no Python. Or install Python 3 from python.org, then try again." buttons {"OK"} with icon caution'
