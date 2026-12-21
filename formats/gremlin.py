"""Gremlin Packer -- files that end with ``GUS*``.

    ... packed bit stream ...  initial_bits(4)  unpacked_len(4)  pad(4)  "GUS*"

A backward LZ77: the stream is read from the end in 32-bit words, bits taken most
significant first, and the output is built backwards from its end.  A word is
refilled with a marker bit below it.  Codes (first bits pick the kind):

    1 + tag(2)     0/1: match of 3/4 bytes, 9/10-bit offset
                   2:   match: 8-bit length - 1, 12-bit offset
                   3:   9..: 8-bit count + 9 literals
    0 1            1..8 literals: 3-bit count - 1
    0 0            match of 2 bytes, 8-bit offset

Literals are 8 bits each; an offset counts back from the byte last written.
"""

from __future__ import annotations

import struct

from core import Format

MAGIC = b"GUS*"


class _Bits:
    def __init__(self, data: bytes, pos: int):
        self.d, self.pos = data, pos
        self.cur = self._word()

    def _word(self) -> int:
        self.pos -= 4
        if self.pos < 0:
            raise ValueError("bit stream ran past its start; data is corrupt")
        return struct.unpack_from(">I", self.d, self.pos)[0]

    def bit(self) -> int:
        self.cur <<= 1
        c = self.cur >> 32
        self.cur &= 0xFFFFFFFF
        if self.cur == 0:                       # only the marker was left: refill with a marker below
            w = self._word()
            self.cur = ((w << 1) | 1) & 0xFFFFFFFF
            c = w >> 31
        return c

    def bits(self, n: int) -> int:
        v = 0
        for _ in range(n):
            v = (v << 1) | self.bit()
        return v


def _decode(data: bytes) -> bytes:
    n = len(data)
    ulen = struct.unpack_from(">I", data, n - 12)[0]
    r = _Bits(data, n - 12)
    out = bytearray(ulen)
    o = ulen

    def literals(count: int) -> None:
        nonlocal o
        for _ in range(count):
            o -= 1
            if o < 0:
                raise ValueError("literal run overruns the output; data is corrupt")
            out[o] = r.bits(8)

    def match(count: int, bits: int) -> None:
        nonlocal o
        off = r.bits(bits)
        for _ in range(count):
            o -= 1
            if o < 0 or o + 1 + off >= ulen:
                raise ValueError("match points outside the data; data is corrupt")
            out[o] = out[o + 1 + off]

    while o > 0:
        if r.bit():
            tag = r.bits(2)
            if tag < 2:
                match(tag + 3, 9 + tag)
            elif tag == 2:
                cnt = r.bits(8) + 1
                match(cnt, 12)
            else:
                literals(r.bits(8) + 9)
        elif r.bit():
            literals(r.bits(3) + 1)
        else:
            match(2, 8)
    return bytes(out)


def _detect(data: bytes):
    if len(data) < 16 or data[-4:] != MAGIC:
        return None
    ulen = struct.unpack_from(">I", data, len(data) - 12)[0]
    if not 0 < ulen < 0x4000000:
        return None
    return {"summary": "Gremlin Packer", "unpacked_size": ulen}


def _unpack(data: bytes, info: dict) -> bytes:
    return _decode(data)


FORMAT = Format(
    name="GREMLIN",
    description="Gremlin Packer (GUS*)",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="from the published description",
    priority=48,
)
