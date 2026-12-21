"""Pack-Ice self-extracting programs (a stub that starts ``60 08 "Pack-Ice"`` or
``60 18 "Pack-Ice by Axe/Delight"``).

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
SCAN = 0x60          # the start-up code that sets the registers up is at the very top


def _params(data: bytes) -> dict | None:
    if data[:2] != b"\x60\x1a" or data[STUB:STUB + 1] != b"\x60" or data[STUB + 2:STUB + 10] != b"Pack-Ice":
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
        elif op == b"\x2e\x3c" and out_len is None and stub[1] == 0x08:   # move.l #n,d7 (the short stub)
            out_len = struct.unpack_from(">I", stub, p + 2)[0]
    if a4 is None or end is None:
        return None
    end += a4
    if not 0 < end <= text:
        return None
    if not out_len:                          # the later stub keeps the size in the last longword of the data
        out_len = struct.unpack_from(">I", data, STUB + end - 4)[0]
        end -= 4
    if not 28 <= out_len < 0x4000000:
        return None
    return {"packed_end": end, "image_size": out_len}


def _literal_table(data: bytes):
    """The stub's own literal-run table as stages ((bits, all_ones, add), ...), or None to use the
    standard Ice table.  Each stage reads `bits` bits; unless they are all ones the run is value + add.
    The last stage is the fall-through when every earlier stage read all ones."""
    stub = data[STUB:STUB + 0x300]
    k = stub.find(b"\xd2\xa9")                       # add.l d16(a1),d1
    p = stub.find(b"\x43\xfa", 0xC0)                  # lea n(pc),a1 (the table)
    if k < 0 or p < 0:
        return None
    a1 = p + 2 + struct.unpack_from(">h", stub, p + 2)[0]
    disp = struct.unpack_from(">h", stub, k + 2)[0]
    if a1 < 20 or a1 + 8 > len(stub):
        return None
    stages = [(1, 1, 1)]
    for r in range(4):
        ones, low = struct.unpack_from(">HH", stub, a1 - 4 * (r + 1))
        add = struct.unpack_from(">I", stub, a1 - 4 * (r + 1) + disp)[0]
        stages.append((low + 1, ones, add + 1))
    fall = struct.unpack_from(">I", stub, a1 - 16 + disp)[0]
    stages.append((0, -1, fall + 1))
    return tuple(stages)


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
    tables = [None]
    table = _literal_table(data)
    if table:
        tables.insert(0, table)                # the stub's own table first; it differs between versions
    for direct, (width, old) in ((d, w) for d in tables for w in ((32, True), (8, False), (32, False))):
        try:
            img = _decompress(packed, len(packed), p["image_size"], width, old, direct=direct)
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
    priority=41,
)
