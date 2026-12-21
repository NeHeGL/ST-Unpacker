#!/bin/sh
# build.sh - builds ST Unpacker as a single executable on Linux or macOS: dist/st-unpack
# Needs Python 3.10+ with tkinter (Linux: install your distribution's python3-tk package).
# Not tested by the author on these systems; the Windows build is build.bat.
set -e
cd "$(dirname "$0")"
python3 -m pip install --quiet pyinstaller
python3 -m PyInstaller --noconfirm --clean st-unpack.spec
echo "Built: dist/st-unpack"
