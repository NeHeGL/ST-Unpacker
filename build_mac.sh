#!/bin/sh
# build_mac.sh - builds ST Unpacker as a program on macOS: dist/st-unpack
# Needs Python 3.11+ (brew install python@3.12 python-tk@3.12).
# Not tested: the author has no Mac. The Windows build is build_windows.bat.
# its own virtual environment: many system Pythons (Homebrew, Debian) refuse a plain pip install
# macOS builds the same way as Linux, so this runs that script: one set of build steps for both.
exec sh "$(dirname "$0")/build_linux.sh"
