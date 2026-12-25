#!/usr/bin/env bash
# Starts PaperGlide on Linux.
cd "$(dirname "$(readlink -f "$0")")"
for PY in python3 python; do
  if command -v "$PY" >/dev/null 2>&1 && "$PY" -c "import sys; sys.exit(sys.version_info < (3, 10))" >/dev/null 2>&1; then
    exec "$PY" PaperGlide.pyw "$@"
  fi
done
MSG="Python 3.10 or newer was not found. The PaperGlide AppImage needs no Python."
command -v zenity >/dev/null && zenity --error --text="$MSG" || echo "$MSG"
exit 1
