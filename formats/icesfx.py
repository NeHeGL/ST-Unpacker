"""Pack-Ice self-extracting programs (the stub that starts ``60 08 "Pack-Ice"``).

The packed program is stored after a small 68000 stub that carries the numbers
the normal Ice file header would hold: where the packed data ends, and how big
the unpacked program image is.  The stub then runs the ordinary Ice decoder
(the older 32-bit-buffer layout), so this plugin reads those numbers out of the
stub and hands the data to the same decoder as the plain ``ICE!`` files.
"""

from __future__ import annotations

import struct

from core import Format
from formats.ice import _decompress

STUB = 28
SCAN = 0x40          # the start-up code that sets the registers up is at the very top


def _params(data: bytes) -> dict | None:
    if data[:2] != b"\x60\x1a" or data[STUB:STUB + 2] != b"\x60\x08" or data[STUB + 2:STUB + 10] != b"Pack-Ice":
        return None
    text = struct.unpack_from(">I", data, 2)[0]
    stub = data[STUB:STUB + SCAN]
    end = out_len = a4 = None
    for p in range(10, SCAN - 6, 2):
        op = stub[p:p + 2]
        if op == b"\x49\xfa" and a4 is None:                    # lea d16(pc),a4
            a4 = p + 2 + struct.unpack_from(">h", stub, p + 2)[0]
        elif op == b"\xdb\xfc" and end is None:                 # adda.l #n,a5
            end = struct.unpack_from(">I", stub, p + 2)[0]
        elif op == b"\x2e\x3c" and out_len is None:             # move.l #n,d7
            out_len = struct.unpack_from(">I", stub, p + 2)[0]
    if a4 is None or end is None or not out_len:
        return None
    end += a4
    if not 0 < end <= text or not 28 <= out_len < 0x4000000:
        return None
    return {"packed_end": end, "image_size": out_len}


def _image_ok(img: bytes) -> bool:
    if img[:2] != b"\x60\x1a" or len(img) < 28:
        return False
    text, dat, _bss, sym = struct.unpack_from(">4I", img, 2)
    return 28 + text + dat + sym <= len(img)


def _detect(data: bytes):
    p = _params(data)
    if not p:
        return None
    return {"summary": "Pack-Ice (self-extracting)", "unpacked_size": p["image_size"], **p}


def _unpack(data: bytes, info: dict) -> bytes:
    p = _params(data)
    packed = data[STUB:STUB + p["packed_end"]]
    for width, old in ((32, True), (8, False), (32, False)):
        try:
            img = _decompress(packed, len(packed), p["image_size"], width, old)
        except (ValueError, IndexError):
            continue
        if _image_ok(img):
            return img
    raise ValueError("could not decode the packed program; the stub may be a variant not seen before")


FORMAT = Format(
    name="ICE_SFX",
    description="Pack-Ice 2.x self-extracting programs",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="stub-driven; uses the 32-bit-buffer Ice decoder",
    priority=29,
)
