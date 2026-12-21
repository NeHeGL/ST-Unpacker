#!/usr/bin/env python3
"""ST Unpacker -- unpack Atari ST executables packed with many crunchers.

    st_unpacker.py FILE...            unpack each file (<name>_unpacked.prg)
    st_unpacker.py FILE... --identify only report what was detected
    st_unpacker.py --formats          list supported formats
    st_unpacker.py                    open the window (when PySimpleGUI exists)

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


def run_cli(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="st_unpacker", description=__doc__.split("\n")[0])
    ap.add_argument("files", nargs="*", type=Path)
    ap.add_argument("--identify", action="store_true", help="only show what was detected")
    ap.add_argument("--formats", action="store_true", help="list supported formats")
    ap.add_argument("-o", "--outdir", type=Path, help="write outputs here instead of beside the source")
    args = ap.parse_args(argv)
    reg = default_registry()

    if args.formats:
        for f in reg.formats:
            note = f"  ({f.notes})" if f.notes else ""
            print(f"{f.name:<6} {f.status:<9} {f.description}{note}")
        for e in reg.load_errors:
            print(f"! plugin failed to load: {e}", file=sys.stderr)
        return 0
    if not args.files:
        ap.print_help()
        return 1

    rc = 0
    for path in args.files:
        data = path.read_bytes()
        if args.identify:
            hits = reg.identify(data)
            print(f"{path.name}: " + (", ".join(h.summary for h in hits) if hits else "not packed / unknown"))
            continue
        res = reg.unpack(data)
        if not res.steps:
            print(f"{path.name}: nothing to do" + (f" ({res.error})" if res.error else ""))
            rc = rc or (2 if res.error else 0)
            continue
        out = (args.outdir or path.parent) / (path.stem + "_unpacked" + (path.suffix or ".prg"))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(res.data)
        chain = " -> ".join(s.detection.summary for s in res.steps)
        print(f"{path.name}: {chain}  {_fmt_size(len(data))} -> {_fmt_size(len(res.data))} bytes  => {out.name}")
        if res.error:
            print(f"  warning: {res.error}", file=sys.stderr)
    return rc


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
    try:
        from ui import run_gui
    except ImportError:
        print("Window needs PySimpleGUI (not installed). Use: st_unpacker.py FILE...", file=sys.stderr)
        return 1
    run_gui(default_registry())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
