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

Run `ST Unpacker.exe` (or `start_app.bat` from the source) for the window, or from a command prompt:

```
python st_unpacker.py FILE...              unpack
python st_unpacker.py FILE... --identify   show what was detected
python st_unpacker.py --formats            list supported formats
```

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
- Jek Packer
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

## Building the exe

Run `build.bat` (Python 3.13+ on the PATH). It creates a local `.venv`, installs PyInstaller and builds
`dist\ST Unpacker.exe`. The icon is made by `make_icon.py`.
