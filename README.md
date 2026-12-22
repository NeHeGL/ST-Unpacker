# ST Unpacker

![ST Unpacker](app_image.jpg)

Unpacks Atari ST programs and data files packed with common crunchers. Drop files on the window (or press
**Add files**), check what was detected, press **Unpack**. Results are saved as a new file next to each
original (or in a folder you choose); the original is never changed or overwritten.

## Using it

- **Drag and drop** files or whole folders onto the window. A folder adds only the files that are actually packed.
- Every file is identified the moment it is added: the **Detected** column names the packer, **Size** is the file's
  current size, and **Unpacked** shows the size the file's header announces (`≈`) until the real result is written.
- Pick a row to see the details on the right: the format, the size it will unpack to, and where the result went.
- **Supported formats** lists every packer this program understands and what is not supported yet.

Run `st-unpack` with no arguments for the window (Windows: `st-unpack.exe`, or `start_app.bat` from the source), or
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

## Supported formats

- UPX (Atari TOS)
- PFX / PFXPAK (Fritze, Quester)
- Pack-Fire (Axe of Delight)
- Atomik Cruncher 3.1 / 3.3
- Atomik Cruncher 3.5
- LSD! packer
- Pack-Ice 2.x / Automation 5.01
- Pack-Ice 2.x self-extracting programs
- Sentry Packer (self-extracting programs)
- Atomik Cruncher 3.1 / 3.3 / 3.5 self-extracting programs
- JAM Packer 4.0 self-extracting programs (LZH and LZW)
- Pompey Pirates Packer 1.9
- Vic2 / Vice
- Jek Packer / TXIC
- Turbo Packer
- Gremlin Packer
- Degas Elite compressed pictures (PC1 / PC2 / PC3)
- DuneGraph packed pictures (DC1 → DG1)
- Spectrum 512 compressed pictures (SPC)
- JAM Packer 4.0 data files
- Power Packer 2.0
- Speed Packer v3
- Rob Northen Compression, method 1

The **Supported formats** button in the window shows the same list, plus the packers that are not supported yet.
Every format was written from the original depacker and compared with it on real files wherever a real file existed;
`SAMPLES_WANTED.md` lists the formats and variants no sample could be found for.

A packed Atari ST file that is not listed, or a listed one that will not unpack? Please get in touch, ideally with the
file: [github.com/NeHeGL](https://github.com/NeHeGL) or [nehe.me](https://nehe.me).

## Adding a format

Add one file to `formats/` that defines `FORMAT = Format(...)` (see `core.py`): a `detect(bytes)` that returns
None or a dict of facts, and an `unpack(bytes, info)` that returns the original file. Nothing else changes; the
window and command line pick it up automatically. Shared helpers live in `formats/_common.py` (backward bit reader,
bit-plane pass) and `formats/_lsdcodec.py`.


## Building the program

One standalone executable per system, built with PyInstaller (the program itself has no other dependencies):

- **Windows:** run `build.bat` (Python 3.13+ on the PATH) -> `dist\st-unpack.exe`.
- **Linux / macOS:** run `sh build.sh` (Python 3.10+ with tkinter; on Linux install `python3-tk`) -> `dist/st-unpack`.

The GitHub "Release" workflow builds all three. The icon is made by `make_icon.py`. The Linux and macOS builds have not
yet been run by the author; reports are welcome.

## Background, and a note on the RG site

I built this tool to deal with packed files I had downloaded from the net. It covers about 20 different pack formats.
While trying to fix two that were still giving me trouble, I found the
[RG site](https://rg.atari.org/tools/rg-pack/index.html). No code was copied from it. I referenced the site to work
out and resolve the errors I still had, and the unpackers here are my own code.

Having seen it, I can only say their work is amazing. Their tool unpacks more than 170 pack formats, many times what
this project handles, and the site also holds a full history of the packers used on the Atari. If you have any interest
in Atari packers, I highly recommend you visit their site. It is well worth your time.
