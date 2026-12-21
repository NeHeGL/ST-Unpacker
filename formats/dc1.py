"""DuneGraph packed pictures (.DC1) -> uncompressed DuneGraph (.DG1).

Packed layout:

    "DGC"  mode(1)  0x0140 0x00C8  …header/palette…  [RLE from offset 0x40E]

mode 0 = already raw (1034-byte header + 64000 bitmap = 65034).
mode 1..3 = bitplane RLE into a zeroed 64000-byte screen; destination is the
same 65034-byte buffer with mode forced to 0.

Real ``.DC1`` streams often end before every screen byte is written; the
remaining bytes stay 0 (as the original depacker leaves them). On-disk ``.DG1`` files
from Dune Graph often use a ``DGU`` magic and are already pictures, so this
plugin only unpacks compressed ``DGC`` (mode 1..3).
"""

from __future__ import annotations

from core import Format

MAGIC = b"DGC"
HEADER_LEN = 1034
RLE_OFF = 0x40E
SCREEN = 64000
OUT_SIZE = HEADER_LEN + SCREEN  # 65034


def _depack(data: bytes) -> bytes:
    if len(data) < HEADER_LEN + 1 or data[:3] != MAGIC:
        raise ValueError("not a DuneGraph .DC1 file")
    mode = data[3]
    if mode > 3:
        raise ValueError("unsupported DuneGraph compression mode")

    # Screen starts cleared; short RLE streams leave the tail as zeros.
    out = bytearray(OUT_SIZE)
    out[:HEADER_LEN] = data[:HEADER_LEN]
    out[3] = 0  # uncompressed .DG1 (DGC mode 0)

    if mode == 0:
        if len(data) < OUT_SIZE:
            raise ValueError("truncated uncompressed DuneGraph file")
        out[HEADER_LEN:] = data[HEADER_LEN:OUT_SIZE]
        return bytes(out)

    if len(data) <= RLE_OFF:
        raise ValueError("truncated packed DuneGraph file")

    src = data
    sp = RLE_OFF
    value_bytes = 1 << (mode - 1)  # 1, 2, or 4
    entry_step = mode * 2          # 2, 4, or 6
    repeat = 0

    def read_run() -> None:
        nonlocal sp, repeat
        if mode == 1:
            if sp >= len(src):
                raise EOFError
            repeat = src[sp] + 1
        else:
            if sp + 1 >= len(src):
                raise EOFError
            repeat = ((src[sp] << 8) | src[sp + 1]) + 1
            repeat *= 2 if mode == 2 else 4
        sp += entry_step

    try:
        for bitplane in range(0, 16, 2):
            off = bitplane
            while True:
                for _ in range(2):
                    if repeat == 0:
                        read_run()
                    repeat -= 1
                    idx = -(((value_bytes - 1) & repeat) + 1)
                    out[HEADER_LEN + off] = src[sp + idx]
                    off += 1
                off += 14
                if off >= SCREEN:
                    break
    except EOFError:
        # Remainder of the zeroed screen is intentional (matches the original depacker).
        pass

    return bytes(out)


def _detect(data: bytes):
    if len(data) < HEADER_LEN + 8 or data[:3] != MAGIC:
        return None
    mode = data[3]
    if mode == 0 or mode > 3:
        return None
    if data[4:8] != b"\x01\x40\x00\xc8":
        return None
    try:
        out = _depack(data)
    except ValueError:
        return None
    if len(out) != OUT_SIZE:
        return None
    return {
        "summary": f"DuneGraph packed picture (mode {mode})",
        "unpacked_size": OUT_SIZE,
        "mode": mode,
        "out_ext": ".DG1",
    }


def _unpack(data: bytes, info: dict) -> bytes:
    return _depack(data)


FORMAT = Format(
    name="DC1",
    description="DuneGraph packed pictures (DC1)",
    detect=_detect,
    unpack=_unpack,
    status="verified",
    notes="checked on Artwork\\DuneGraph samples",
    priority=55,
)
