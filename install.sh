#!/bin/sh
# Installs Job Desk into this folder (macOS and Linux). Needs no administrator rights.
set -e
cd "$(dirname "$0")"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null || {
  echo "Job Desk needs Python 3.10 or newer: https://www.python.org/downloads/"; exit 1; }
echo "Setting up Job Desk. This can take a few minutes."
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install --quiet --disable-pip-version-check --upgrade .
echo "Done. Start it any time with: ./start.sh"
