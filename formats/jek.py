"""Jek Packer (Sharaz Jek, for Automation and Delight menu disks) and TXIC -- files that end with a trailer.

The container is read from its end, backwards:

    ... packed bit stream ...  initial_bits(4)  checksum_seed(4)  unpacked_len(4)  "JEK!"

Bits come LSB first from 32-bit words (taken from the end, each word read
big-endian); a word is refilled with a marker bit above it.  The output is
built backwards from its end.  Codes (the first bit(s) pick the kind):

    0 1            match of 2 bytes, 8-bit offset
    0 0            1..8 literals: 3-bit count - 1, then 8 bits per byte
    1 + tag(2)     0/1: match of 3/4 bytes, 9/10-bit offset
                   2:   match: 8-bit length - 1, 12-bit offset
                   3:   9..264 literals: 8-bit count - 9, then 8 bits per byte

The checksum seed is XORed with every stream word; a correct unpack ends with 0.
"""

from __future__ import annotations

import struct

from core import Format

MAGIC = b"JEK!"
MAGICS = (b"JEK!", b"TXIC")      # TXIC is the same coder under another name


class _Bits:
    """Bits LSB first from 32-bit words taken from the end; a refilled word gets a marker bit on top."""

    def __init__(self, data: bytes, pos: int):
        self.d, self.pos = data, pos
        self.check = struct.unpack_from(">I", data, pos)[0]        # the seed, then every word is XORed in
        self.cur = self._word()

    def _word(self) -> int:
        self.pos -= 4
        if self.pos < 0:
            raise ValueError("bit stream ran past its start; data is corrupt")
        w = struct.unpack_from(">I", self.d, self.pos)[0]
        self.check ^= w
        return w

    def bit(self) -> int:
        c = self.cur & 1
        self.cur >>= 1
        if self.cur == 0:
            w = self._word()
            c = w & 1
            self.cur = 0x80000000 | (w >> 1)
        return c

    def bits(self, n: int) -> int:
        v = 0
        for _ in range(n):
            v = (v << 1) | self.bit()
        return v


def _decode(data: bytes):
    n = len(data)
    ulen = struct.unpack_from(">I", data, n - 8)[0]
    r = _Bits(data, n - 12)                      # starts at the seed
    out = bytearray(ulen)
    o = ulen

    def literals(count: int) -> None:
        nonlocal o
        for _ in range(count):
            o -= 1
            if o < 0:
                raise ValueError("literal run overruns the output; data is corrupt")
            out[o] = r.bits(8)

    def match(count: int, off: int) -> None:
        nonlocal o
        for _ in range(count):
            o -= 1
            if o < 0 or o + off >= ulen:
                raise ValueError("match points outside the data; data is corrupt")
            out[o] = out[o + off]

    while o > 0:
        if not r.bit():
            if r.bit():
                match(2, r.bits(8))
            else:
                literals(r.bits(3) + 1)
            continue
        tag = r.bits(2)
        if tag < 2:
            match(tag + 3, r.bits(9 + tag))
        elif tag == 2:
            cnt = r.bits(8) + 1
            match(cnt, r.bits(12))
        else:
            literals(r.bits(8) + 9)
    return bytes(out), r.check


def _detect(data: bytes):
    if len(data) < 24 or data[-4:] not in MAGICS:
        return None
    ulen = struct.unpack_from(">I", data, len(data) - 8)[0]
    if not 0 < ulen < 0x4000000:
        return None
    return {"summary": "Jek Packer" if data[-4:] == MAGIC else "TXIC packer", "unpacked_size": ulen}


def _unpack(data: bytes, info: dict) -> bytes:
    out, check = _decode(data)
    info["checksum_left"] = check
    if check:
        raise ValueError("checksum does not come out right; a different version or corrupt data")
    return out


FORMAT = Format(
    name="JEK",
    description="Jek Packer (Sharaz Jek) / TXIC",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="version 2.0 layout",
    priority=46,
)
