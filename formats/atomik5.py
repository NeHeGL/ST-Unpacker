"""Atomik Cruncher 3.5 ("ATM5") -- format plugin.

Ported from the 68000 depacker (MUG U.K Multi-Depacker v2.0, "Atomik Packer
v3.5").  Layout:

    "ATM5"  unpacked_len(4)  packed_len(4)  packed data...

Read backwards from the end of the packed data; the output is written
backwards from its end.  The last byte is the number of picture blocks.  The
data is cut into blocks; each block starts with a header that can carry:
  * a table of 8 byte values (changes how match offsets are coded),
  * a table of 16 literal bytes (single-byte references),
  * a base length and the block's size.
Inside a block a 0 bit is a literal byte and a 1 bit starts a match.
"""

from __future__ import annotations

import struct

from core import Format
from formats._common import BackwardBits, find_embedded, planar_block

MAGIC = b"ATM5"
_OFF_WORDS = (0x0020, 0x0060, 0x0160, 0x0360, 0x0760, 0x0F60, 0x1F60)
_OFF_BITS = (0, 1, 3, 4, 5, 6, 7, 8)


def _s16(v: int) -> int:
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def _decompress(data: bytes, start: int, end: int, ulen: int, picture_byte: bool = True):
    """`picture_byte` is False for self-extracting programs, whose stream has no trailing picture count."""
    r = BackwardBits(data, start, end, 8)
    pictures = r.byte() if picture_byte else 0
    r.refill()
    out = bytearray(ulen)
    o = ulen

    def getbits(n: int) -> int:               # d6 = n - 1 in the original
        return r.bits(n)

    while True:
        # ---- block header ---------------------------------------------------
        f1 = bool(getbits(1))
        table1 = [0] * 8
        if f1:
            d0 = r.byte()
            table1[0] = d0
            d1 = 1
            for i in range(1, 8):
                if d1 == d0:
                    d1 += 2
                table1[i] = d1
                d1 += 2
        f2 = bool(getbits(1))
        table2 = [r.byte() for _ in range(16)] if f2 else []
        base = r.byte()                          # d3
        size = (r.byte() << 8) | r.byte()
        block_end = o - size
        if block_end < 0:
            raise ValueError("Atomik 3.5 block runs past the output; data is corrupt")

        # ---- block body -------------------------------------------------------
        while o != block_end:
            if not r.bit():                       # literal
                o -= 1
                out[o] = r.byte()
                continue
            # match length: unary zeros up to base+1, escapes beyond that
            z = 0
            while z <= base:
                if r.bit():
                    break
                z += 1
            if z <= base:
                n = z
            else:
                v = getbits(4)
                if v:
                    n = v
                else:
                    v = getbits(8)
                    n = v + 0x0F if v else getbits(14) + 0x10E
                n += base
            if n == 0:
                if not r.bit():
                    idx = getbits(2)
                else:                              # single-byte special forms
                    v = getbits(4)
                    if o >= ulen and not f2:
                        raise ValueError("Atomik 3.5 delta before any output; data is corrupt")
                    if f2:
                        byte = table2[v]
                    else:
                        d = v + 0xF0 if v & 8 else v
                        byte = (out[o] - d) & 0xFF
                    o -= 1
                    out[o] = byte
                    if o < block_end:
                        raise ValueError("Atomik 3.5 block overrun; data is corrupt")
                    continue
            else:
                idx = getbits(3)
            nb = _OFF_BITS[idx]
            if not f1:
                off = getbits(nb + 5)
            else:
                d5 = getbits(nb + 1)
                d1 = (d5 << 4) & 0xFFFF
                k = getbits(3)
                if k < 7:
                    d1 = (d1 & 0xFF00) | ((d1 & 0xFF) | table1[1 + k])
                    off = d1
                elif not r.bit():
                    d1 = (d1 & 0xFF00) | ((d1 & 0xFF) | table1[0])
                    off = d1
                else:
                    off = ((getbits(3) << 1) & 0xFFFF) | d1
            off &= 0xFFFF
            if idx:
                off = (off + _OFF_WORDS[idx - 1]) & 0xFFFF
            src = o + 1 + _s16(off)
            count = n + 2
            if src > ulen or src < 0 or count > o - 0:
                raise ValueError("Atomik 3.5 back reference out of range; data is corrupt")
            for _ in range(count):
                src -= 1
                o -= 1
                out[o] = out[src]
        # ---- finished? -----------------------------------------------------------
        if r.pos == start:
            break
    return out, pictures


def _fits(data: bytes):
    def f(i: int) -> bool:
        if i + 12 > len(data):
            return False
        ulen, plen = struct.unpack_from(">II", data, i + 4)
        return ulen > 0 and (i == 0 and i + 12 + plen <= len(data) or i + 12 + plen == len(data))
    return f


def _detect(data: bytes):
    i = find_embedded(data, MAGIC, _fits(data))
    if i < 0:
        return None
    ulen, plen = struct.unpack_from(">II", data, i + 4)
    return {"summary": "Atomik 3.5" + (" (packed program)" if i else ""), "unpacked_size": ulen,
            "packed_len": plen, "offset": i}


def _unpack(data: bytes, info: dict) -> bytes:
    i = info["offset"]
    out, pictures = _decompress(data, i + 12, i + 12 + info["packed_len"], info["unpacked_size"])
    p = len(out)
    for _ in range(pictures):
        p -= 4
        planar_block(out, struct.unpack_from(">I", out, p)[0])
    return bytes(out)


FORMAT = Format(
    name="ATOMIK5",
    description="Atomik Cruncher 3.5",
    detect=_detect,
    unpack=_unpack,
    status="verified",
    notes="verified byte-for-byte on 38 files",
    priority=36,
)
