"""Atomik Cruncher 3.1 / 3.3 self-extracting programs.

The packed program sits after a small start-up stub, preceded by the same two
longwords the plain ``ATOM`` files carry (unpacked size, packed size), without
the magic.  The stub points at them with ``lea n(pc),a0 / move.l (a0)+,d0``,
so this plugin finds that instruction, reads the two sizes and runs the normal
Atomik decoder.  The result is the original program file (no picture pass).
"""

from __future__ import annotations

import struct

from core import Format
from formats.atomik import _decompress
from formats.atomik5 import _decompress as _decompress5

STUB = 28
SCAN = 0x80


def _params(data: bytes) -> dict | None:
    if data[:2] != b"\x60\x1a" or len(data) < STUB + 0x300:
        return None
    stub = data[STUB:]
    at = stub.find(b"ATOMIK", 0, 0x300)
    if at < 0:
        return None
    for p in range(0, SCAN, 2):
        if stub[p:p + 2] == b"\x41\xfa" and stub[p + 4:p + 6] == b"\x20\x18":      # lea n(pc),a0 / move.l (a0)+,d0
            hdr = p + 2 + struct.unpack_from(">h", stub, p + 2)[0]
            if not 0 < hdr < len(stub) - 8:
                return None
            ulen, plen = struct.unpack_from(">II", stub, hdr)
            if not 28 <= ulen < 0x4000000 or not 0 < plen <= len(stub) - hdr - 8:
                return None
            text = stub[at:at + 40].split(b"\x00")[0].decode("latin-1")
            return {"header_at": hdr, "packed_len": plen, "unpacked_size": ulen, "version": text.strip()}
    return None


def _image_ok(img: bytes) -> bool:
    if img[:2] != b"\x60\x1a" or len(img) < 28:
        return False
    text, dat, _bss, sym = struct.unpack_from(">4I", img, 2)
    return 28 + text + dat + sym <= len(img)


def _detect(data: bytes):
    p = _params(data)
    if not p:
        return None
    return {"summary": p["version"] or "Atomik (self-extracting)", **p}


def _unpack(data: bytes, info: dict) -> bytes:
    p = _params(data)
    start = STUB + p["header_at"] + 8
    end = start + p["packed_len"]
    err = "could not decode the packed program"
    order = ("atm5", "v33", "v31") if "3.5" in p["version"] else ("v33", "v31", "atm5")
    for which in order:
        try:
            if which == "atm5":
                out, _pictures = _decompress5(data, start, end, p["unpacked_size"], False)
            else:
                out = _decompress(data, start, end, p["unpacked_size"], which == "v33")
        except (ValueError, IndexError) as exc:
            err = str(exc)
            continue
        if _image_ok(bytes(out)):
            return bytes(out)
    raise ValueError(err)


FORMAT = Format(
    name="ATOMIK_SFX",
    description="Atomik Cruncher 3.1 / 3.3 self-extracting programs",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="stub-driven; uses the plain Atomik decoder",
    priority=34,
)
