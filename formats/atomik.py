"""Atomik Cruncher 3.1 / 3.3 ("ATOM") -- format plugin.

Ported from the 68000 depacker (MUG U.K Multi-Depacker v2.0, routine
"Atomik Packer v3.1/v3.3").  Layout:

    "ATOM"  unpacked_len(4)  packed_len(4)  packed data...

The data is read backwards from its end through a 16-bit bit buffer and the
output is written backwards from its end.  Each round is a literal run
followed by a match (offset from tables, length from a unary prefix).  After
the data, an optional picture pass converts 32000-byte blocks from chunky
nibbles to ST bit-planes; the block offsets are stored at the tail of the
output.
"""

from __future__ import annotations

import struct

from core import Format
from formats._common import BackwardBits as _Reader, find_embedded, planar_block

MAGIC = b"ATOM"

# match offset tables: (base words, extra-bit counts); first for length > 0
# (index 0..7), second for the zero-length-prefix case.
_OFF_A = ((0x0020, 0x0060, 0x0160, 0x0360, 0x0760, 0x0F60, 0x1F60), (4, 5, 7, 8, 9, 10, 11, 12))
_OFF_B = ((0x0020, 0x0060, 0x00E0, 0x01E0, 0x03E0, 0x05E0, 0x07E0), (4, 5, 6, 7, 8, 8, 8, 8))


# v3.3 only: a 3-bit zero-length match code of 7 emits one of these bytes
_CONST_BYTES = (0x60, 0x20, 0x10, 0x08)


def _decompress(packed: bytes, start: int, end: int, ulen: int, v33: bool) -> bytearray:
    r = _Reader(packed, start, end, 8 if v33 else 16)
    r.refill()
    sentinel = 0x80 if v33 else 0x8000
    out = bytearray(ulen)
    o = ulen                                   # write position (moves down)
    while True:
        # ---- literal run: unary count of ones (max 12) --------------------
        ones = 0
        while ones < 12 and r.bit():
            ones += 1
        if ones == 12:
            v = r.bits(8)
            if v:
                n = v + 11
            else:
                hi = r.bits(3)
                n = ((hi << 16) | r.bits(16)) + 11
        else:
            n = ones
        if n > o:
            raise ValueError("Atomik literal run past the output; data is corrupt")
        for _ in range(n):
            o -= 1
            out[o] = r.byte()
        # ---- end of stream? --------------------------------------------
        if r.pos == start and r.d7 == sentinel:
            break
        # ---- match ----------------------------------------------------------
        ones = 0
        while ones < 7 and r.bit():
            ones += 1
        if ones == 7:
            v = r.bits(4)
            if v:
                length = v + 6
            else:
                v = r.bits(8)
                if v:
                    length = v + 0x15
                else:
                    length = r.bits(14) + 0x114
        else:
            length = ones
        table = _OFF_A if length else _OFF_B
        idx = r.bits(3)
        if v33 and not length and idx >= 5:
            # short forms: repeat a recent byte, or emit a constant byte
            if idx == 7:
                byte = _CONST_BYTES[r.bits(2)]
            else:
                at = o + (0 if idx == 5 else 4) + r.bits(2)
                if at >= ulen:
                    raise ValueError("Atomik back reference out of range; data is corrupt")
                byte = out[at]
            if o < 1:
                raise ValueError("Atomik output overrun; data is corrupt")
            o -= 1
            out[o] = byte
            continue
        off = r.bits(table[1][idx] + 1)
        if idx:
            off += table[0][idx - 1]
        src = o + off + 1
        if length + 2 > o or src > ulen:
            raise ValueError("Atomik back reference out of range; data is corrupt")
        for _ in range(length + 2):
            src -= 1
            o -= 1
            out[o] = out[src]
    return out


def _picture_pass(out: bytearray) -> None:
    """Chunky nibbles -> bit-planes for the blocks listed at the tail."""
    n = struct.unpack_from(">H", out, len(out) - 2)[0]
    out[len(out) - 2:] = b"\x00\x00"
    p = len(out) - 2
    for _ in range(n):
        p -= 4
        off = struct.unpack_from(">I", out, p)[0]
        out[p:p + 4] = b"\x00\x00\x00\x00"
        planar_block(out, off)


def _fits(data: bytes):
    def f(i: int) -> bool:
        if i + 12 > len(data):
            return False
        ulen, plen = struct.unpack_from(">II", data, i + 4)
        return ulen > 0 and (i + 12 + plen == len(data) or (i == 0 and i + 12 + plen <= len(data)))
    return f


def _detect(data: bytes):
    i = find_embedded(data, MAGIC, _fits(data))
    if i < 0:
        return None
    ulen, plen = struct.unpack_from(">II", data, i + 4)
    return {"summary": "Atomik 3.1/3.3" + (" (packed program)" if i else ""), "unpacked_size": ulen,
            "packed_len": plen, "offset": i}


def _unpack(data: bytes, info: dict) -> bytes:
    """The two layouts share a magic; whichever one decodes cleanly to the
    exact end marker is the right one."""
    err, i = "", info["offset"]
    for v33 in (True, False):
        try:
            out = _decompress(data, i + 12, i + 12 + info["packed_len"], info["unpacked_size"], v33)
        except (ValueError, IndexError) as exc:
            err = str(exc)
            continue
        _picture_pass(out)
        return bytes(out)
    raise ValueError(err or "Atomik data did not decode")


FORMAT = Format(
    name="ATOMIK",
    description="Atomik Cruncher 3.1 / 3.3",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="v3.3 verified on 81 files; v3.1 layout ported but no sample to test",
    priority=35,
)
