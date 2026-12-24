#!/bin/sh
# build.sh - builds ST Unpacker as a single executable on Linux or macOS: dist/st-unpack
# Needs Python 3.10+ with tkinter (Debian/Ubuntu: apt install python3-tk python3-venv).
# Not tested by the author on these systems; the Windows build is build.bat.
set -e
cd "$(dirname "$0")"
# its own virtual environment: many system Pythons (Homebrew, Debian) refuse a plain pip install
python3 -m venv .venv-unix
.venv-unix/bin/python -m pip install --quiet pyinstaller
.venv-unix/bin/python -m PyInstaller --noconfirm --clean st-unpack.spec
echo "Built: dist/st-unpack"
