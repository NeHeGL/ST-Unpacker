#!/usr/bin/env python3
"""ST Unpacker -- unpack Atari ST programs and data files packed with many crunchers.

    st-unpack FILE                    unpack FILE to FILE-unpacked.ext
    st-unpack FILE -o OUT             unpack FILE to OUT (a file name, or a folder)
    st-unpack FILE... [-o FOLDER]     several files at once
    st-unpack --identify FILE...      only report what was detected
    st-unpack --formats               list supported formats
    st-unpack                         open the window (also: --gui)

Formats are plugins in formats/; see core.py.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from core import default_registry   # noqa: E402

APP_NAME = "ST Unpacker"


def _fmt_size(n: int) -> str:
    return f"{n:,}"


def unpacked_name(path: Path, ext: str | None = None) -> str:
    """FILE.ext -> FILE-unpacked.ext (a file with no extension gets FILE-unpacked); a format may name its
    own extension (a compressed picture unpacks to an uncompressed one)."""
    if ext:
        ext = ext if path.suffix.isupper() or not path.suffix else ext.lower()
    return f"{path.stem}-unpacked{ext if ext else path.suffix}"


def run_cli(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="st-unpack", description="Unpack Atari ST programs and data files.",
                                 epilog="With no arguments the window opens.")
    ap.add_argument("files", nargs="*", type=Path, metavar="FILE")
    ap.add_argument("-o", "--output", type=Path, metavar="OUT",
                    help="output file name (one input), or a folder (any number); default: FILE-unpacked.ext "
                         "next to the input")
    ap.add_argument("--identify", action="store_true", help="only show what was detected")
    ap.add_argument("--formats", action="store_true", help="list supported formats")
    ap.add_argument("--gui", action="store_true", help="open the window")
    ap.add_argument("-f", "--force", action="store_true", help="overwrite an existing output file")
    ap.add_argument("-q", "--quiet", action="store_true", help="print nothing but errors")
    args = ap.parse_args(argv)
    reg = default_registry()

    if args.formats:
        for f in reg.formats:
            note = f"  ({f.notes})" if f.notes else ""
            print(f"{f.name:<10} {f.description}{note}")
        for e in reg.load_errors:
            print(f"! plugin failed to load: {e}", file=sys.stderr)
        return 0
    if args.gui or not args.files:
        if args.files or args.gui:
            return _run_gui(args.files)
        ap.print_help()
        return 1

    many = len(args.files) > 1
    out_dir = None
    if args.output and (many or args.output.is_dir() or str(args.output).endswith(("/", "\\"))):
        out_dir = args.output
    rc = 0
    for path in args.files:
        try:
            data = path.read_bytes()
        except OSError as e:
            print(f"{path}: {e.strerror or e}", file=sys.stderr)
            rc = 1
            continue
        if args.identify:
            hits = reg.identify(data)
            print(f"{path.name}: " + (", ".join(h.summary for h in hits) if hits else "not packed / unknown"))
            continue
        res = reg.unpack(data)
        if not res.steps:
            msg = f"{path.name}: nothing to unpack" + (f" ({res.error})" if res.error else "")
            print(msg, file=sys.stderr if res.error else sys.stdout)
            rc = rc or (2 if res.error else 0)
            continue
        if args.output and out_dir is None:
            out = args.output
        else:
            out = (out_dir or path.parent) / unpacked_name(path, res.steps[-1].detection.info.get("out_ext"))
        if out.exists() and not args.force and out.resolve() != path.resolve():
            print(f"{path.name}: {out} already exists (use --force to overwrite)", file=sys.stderr)
            rc = 1
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(res.data)
        if not args.quiet:
            chain = " -> ".join(s.detection.summary for s in res.steps)
            print(f"{path.name}: {chain}  {_fmt_size(len(data))} -> {_fmt_size(len(res.data))} bytes  => {out.name if out.parent.resolve() == path.parent.resolve() else out}")
        if res.error:
            print(f"  warning: {res.error}", file=sys.stderr)
    return rc


def _run_gui(files: list[Path] | None = None) -> int:
    try:
        from ui import run_gui
    except ImportError as e:
        print(f"The window needs tkinter ({e}). Use the command line: st-unpack FILE", file=sys.stderr)
        return 1
    run_gui(default_registry())
    return 0


def _attach_console_if_cli() -> None:
    """The exe is built windowed (no console flash on double-click); when started with arguments from a
    terminal, attach to that terminal so the command-line output is visible."""
    if sys.platform != "win32" or len(sys.argv) <= 1:
        return
    try:
        import ctypes
        if ctypes.windll.kernel32.AttachConsole(-1):
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace")
    except Exception:
        pass


def main() -> int:
    _attach_console_if_cli()
    if len(sys.argv) > 1:
        return run_cli(sys.argv[1:])
    return _run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
