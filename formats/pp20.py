"""Power Packer 2.0 ("PP20") -- format plugin.

Ported from the 68000 depacker (MUG U.K Multi-Depacker v2.0, "Powerpacker").
Layout:  "PP20"  offset-width table (4 bytes)  packed data ...  unpacked_len(3) skip_bits(1)

The data is read backwards from the end as 32-bit words, bits taken from the low
end; the output is written backwards from its end.  A 0 bit starts a literal run
(2-bit groups give the count, 8-bit bytes follow); a 1 bit starts a match whose
offset width comes from the 4-byte table.
"""

from __future__ import annotations

import struct

from core import Format

MAGIC = b"PP20"


class _Bits:
    def __init__(self, data: bytes, end: int, start: int):
        self.d, self.a0, self.low, self.d5 = data, end, start, 1

    def _long(self) -> int:
        self.a0 -= 4
        if self.a0 < self.low:
            raise ValueError("PP20 stream ran past its start; data is corrupt")
        return struct.unpack_from(">I", self.d, self.a0)[0]

    def bit(self) -> int:
        c = self.d5 & 1
        self.d5 >>= 1
        if self.d5 == 0:
            new = self._long()
            self.d5 = (new >> 1) | (c << 31)
            c = new & 1
        return c

    def bits(self, n: int) -> int:
        v = 0
        for _ in range(n):
            v = (v << 1) | self.bit()
        return v


def _decode(block: bytes) -> bytes:
    """Decode one PP20 block (the whole of `block`); the stream must be used up exactly."""
    ulen, skip, table = int.from_bytes(block[-4:-1], "big"), block[-1], block[4:8]
    if not ulen or skip > 31 or len(block) < 16:
        raise ValueError("not a PP20 block")
    r = _Bits(block, len(block) - 4, 8)
    if skip:
        r.bit()                              # loads the first word
        r.d5 >>= skip - 1                    # then drops the unused low bits
    out = bytearray(ulen)
    o = ulen
    while True:
        if not r.bit():                      # literal run
            n = 0
            while True:
                g = r.bits(2)
                n += g
                if g != 3:
                    break
            if n + 1 > o:
                raise ValueError("PP20 literal run past the output; data is corrupt")
            for _ in range(n + 1):
                o -= 1
                out[o] = r.bits(8)
            if o == 0:
                break
        idx = r.bits(2)
        if idx != 3:
            off = r.bits(table[idx])
            count = idx + 2
        else:
            width = table[3] if r.bit() else 7
            off = r.bits(width)
            n = 3
            while True:
                g = r.bits(3)
                n += g
                if g != 7:
                    break
            count = n + 2
        if count > o or o + off > ulen - 1:
            raise ValueError("PP20 match out of range; data is corrupt")
        for _ in range(count):
            out[o - 1] = out[o + off]
            o -= 1
        if o == 0:
            break
    if r.a0 != 8:
        raise ValueError("PP20 stream was not used up exactly")
    return bytes(out)


def _blocks(data: bytes) -> list[bytes]:
    """A file is one block, or several back to back (each starts with the magic).
    A marker only counts as a boundary if the block before it decodes cleanly."""
    parts, start = [], 0
    cuts = [i for i in range(8, len(data) - 8) if data[i:i + 4] == MAGIC]
    for cut in cuts:
        for pad in range(4):                 # blocks may be padded to a 2- or 4-byte boundary
            try:
                _decode(data[start:cut - pad])
            except (ValueError, IndexError, struct.error):
                continue
            parts.append(data[start:cut - pad])
            start = cut
            break
    tail = data[start:]
    for pad in range(4):
        try:
            _decode(tail[:len(tail) - pad])
        except (ValueError, IndexError, struct.error):
            continue
        parts.append(tail[:len(tail) - pad])
        break
    else:
        parts.append(tail)                   # let _decode report the real problem
    return parts


def _detect(data: bytes):
    if data[:4] != MAGIC or len(data) < 16:
        return None
    return {"summary": "Power Packer 2.0", "unpacked_size": int.from_bytes(data[-4:-1], "big"),
            "offset_bits": list(data[4:8])}


def _unpack(data: bytes, info: dict) -> bytes:
    return b"".join(_decode(p) for p in _blocks(data))


FORMAT = Format(
    name="PP20",
    description="Power Packer 2.0",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="7 blocks of one real file match the original routine; no plain single-block sample, and archives that interleave blocks with other data are not split",
    priority=40,
)
