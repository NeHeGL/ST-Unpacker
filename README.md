# ST Unpacker

**Runs on Windows, Linux and macOS.** The release download is for Windows; on Linux and macOS, build from source with `build_linux.sh` or `build_mac.sh`. macOS is untested.

## Easy setup (from the source code)

Download the source (**Code**, then **Download ZIP**) and unzip it. Then:

- **Windows:** double-click `setup.bat`.
- **Linux and macOS:** run `sh setup.sh`.

A small window offers **Start app**, **Build single program**, **Add shortcuts** and **Install / repair**. It installs what is needed, and asks before installing Python or other tools.

![ST Unpacker](app_image.jpg)

Unpacks Atari ST programs and data files packed with common crunchers. Drop files on the window (or press
**Add files**), check what was detected, press **Unpack**. Results are saved as a new file next to each
original (or in a folder you choose); the original is never changed or overwritten.

## Using it

- **Drag and drop** files or whole folders onto the window. A folder adds only the files that are actually packed.
- Every file is identified the moment it is added: the **Detected** column names the packer, **Size** is the file's
  current size, and **Unpacked** shows the size the file's header announces (`≈`) until the real result is written.
- Pick a row to see the details on the right: the format, the size it will unpack to, and where the result went.
- **Supported formats** lists every packer this program understands.

Run `st-unpack` with no arguments for the window (Windows: `st-unpack.exe`, or `setup.bat` from the source), or
from a terminal -- the same program does both, on Windows, Linux and macOS:

```
st-unpack FILE                  unpack FILE to FILE-unpacked.ext
st-unpack FILE -o OUT           unpack FILE to OUT (a file name, or a folder)
st-unpack FILE... [-o FOLDER]   several files at once
st-unpack --identify FILE...    show what was detected
st-unpack --formats             list supported formats
```

An existing output file is never overwritten unless you add `--force`. From the source, use
`python st_unpacker.py ...` in place of `st-unpack`, or `pip install .` to get the `st-unpack` command.

Needs Python 3.10+ only (tkinter ships with it). No emulator and no other dependencies.

## What's New

### v2.0.0

- **Changed:** Linux and macOS are built from the source (`build_linux.sh`, `build_mac.sh`); releases hold the Windows download only. macOS is untested.
- The build scripts are now `build_windows.bat`, `build_linux.sh` and `build_mac.sh`.
- No changes to the program itself on Windows.

## New in 1.0.1

- Programs packed with **Automation 5.01** now unpack. The depacker stub carries the `AU5!` marker too, and it was
  being mistaken for the start of the packed data.
- Programs packed with **Automation 2.3r / 2.5r** (an `LSD!` block followed by the program's relocation table) are now
  recognised and unpacked.

## Supported formats

- UPX (Atari TOS)
- PFX / PFXPAK (Fritze, Quester)
- Pack-Fire (Axe of Delight)
- Sentry Packer (Eagle), self-extracting programs
- JAM Packer 4.0 (LZH / LZW)
- LSD 1.5 / JAM 1.x data (ByteKiller style)
- Atomik Cruncher 3.1 / 3.3, data and self-extracting programs
- Atomik Cruncher 3.5
- LSD! packer, including programs packed with Automation 2.3r / 2.5r
- Pack-Ice 2.x, data and self-extracting programs, including Automation 5.01 packed programs
- Pompey Pirates Packer 1.9
- Power Packer 2.0
- Speed Packer v3
- Fast Cruncher II
- NEWS-Packer 2.2
- Vic2 / Vice
- Jek Packer / TXIC
- Turbo Packer
- Gremlin Packer
- Rob Northen Compression, method 1
- Degas Elite compressed pictures (PC1 / PC2 / PC3)
- DuneGraph packed pictures (DC1 → DG1)
- Spectrum 512 compressed pictures (SPC / SPS)

The **Supported formats** button in the window shows the same list.
Every format was written from the original depacker and compared with it on real files wherever a real file existed.

## Adding a format

Add one file to `formats/` that defines `FORMAT = Format(...)` (see `core.py`): a `detect(bytes)` that returns
None or a dict of facts, and an `unpack(bytes, info)` that returns the original file. Nothing else changes; the
window and command line pick it up automatically. Shared helpers live in `formats/_common.py` (backward bit reader,
bit-plane pass) and `formats/_lsdcodec.py`.

## Building the program

One standalone executable per system, built with PyInstaller (the program itself has no other dependencies):

- **Windows:** run `build_windows.bat` (Python 3.13+ on the PATH) -> `dist\st-unpack.exe`.
- **Linux / macOS:** run `sh build_linux.sh` or `sh build_mac.sh` (Python 3.10+ with tkinter; on Debian/Ubuntu install `python3-tk` and `python3-venv`) -> `dist/st-unpack`.

On Ubuntu, Debian and Mint the Linux scripts install the system packages they need (`sudo` asks for your password).

PyInstaller cannot cross-compile, so run the script on the system you are building for.

Releases hold the Windows download only; on Linux or a Mac, build from the source with `sh build_linux.sh` or `sh build_mac.sh`. The GitHub
"Release" workflow builds the Windows download. The icon is made by `make_icon.py`. Windows, Linux and macOS build files are included, but only Windows has
been tested thoroughly; reports are welcome.

## Background, and a note on the RG site

I built this tool to deal with packed files I had downloaded from the net. It covers about 20 different pack formats.
While trying to fix two that were still giving me trouble, I found https://rg.atari.org/tools/rg-pack/index.html.

Having seen it, I can only say their work is amazing. Their tool unpacks more than 170 pack formats, many times what
this project handles, and the site also holds a full history of the packers used on the Atari. If you have any interest
in Atari packers, I highly recommend you visit their site. It is well worth your time.  Just amazing!
