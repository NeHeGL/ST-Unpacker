#!/bin/sh
# build_linux.sh - builds ST Unpacker as a single executable on Linux: dist/st-unpack
# Needs Python 3.10+ with tkinter (Debian/Ubuntu: apt install python3-tk python3-venv).
# Not tested by the author on these systems; the Windows build is build_windows.bat.
set -e
cd "$(dirname "$0")"
# missing system packages are installed with apt (Ubuntu, Debian, Mint); sudo asks for your password
if command -v apt-get >/dev/null 2>&1; then
    need=""
    "${PYTHON:-python3}" -c "import ensurepip" 2>/dev/null || need="$need python3-venv"
    "${PYTHON:-python3}" -c "import tkinter" 2>/dev/null || need="$need python3-tk"
    command -v objdump >/dev/null 2>&1 || need="$need binutils"
    if [ -n "$need" ]; then
        echo "Installing:$need"
        sudo apt-get install -y $need || echo "Could not install. Run: sudo apt update && sudo apt install$need"
    fi
fi
# its own virtual environment: many system Pythons (Homebrew, Debian) refuse a plain pip install
PY=.venv-unix/bin/python
# a half-made environment (no pip) is rebuilt
"$PY" -m pip --version >/dev/null 2>&1 || { rm -rf .venv-unix; "${PYTHON:-python3}" -m venv .venv-unix; }
"$PY" -m pip install --quiet --upgrade pip
"$PY" -m pip install --quiet pyinstaller
"$PY" -m PyInstaller --noconfirm --clean st-unpack.spec
echo "Built: dist/st-unpack"
