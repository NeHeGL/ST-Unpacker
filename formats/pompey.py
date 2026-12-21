"""Pompey Pirates Packer 1.9 (Dodgysoft) -- data files and self-extracting programs.

The packed block ends with a 12-byte trailer:

    packed_len(4)  unpacked_len(4)  "POPI"

``packed_len`` counts back from the end of the block to the start of the packed
data (the trailer included).  The data is read backwards from just before the
trailer and the output is built backwards from its end.  Bits are taken LSB
first from a byte that carries a marker bit above the data.  In a program, the
packed data is the original program file, header and relocation table
included; a plain file packs to the original file.

Written from the packer's own published depacker source and checked against
the 68000 routine in MUG U.K Multi-Depacker v2.0.  Programs packed by older
versions (1.7 and before) invert one code bit; both layouts are tried and the
one that uses the whole stream is taken.
"""

from __future__ import annotations

import struct

from core import Format

MAGIC = b"POPI"


class _Stream:
    def __init__(self, data: bytes, start: int, end: int, strict: bool = True):
        self.d, self.pos, self.start, self.strict = data, end, start, strict
        self.cur = 0
        while True:                            # skip leading zero bytes
            self.cur = self.byte()
            if self.cur:
                break

    def byte(self) -> int:
        self.pos -= 1
        if self.pos < self.start:
            if self.strict:
                raise ValueError("packed stream ran past its start; data is corrupt")
            return 0                            # (reference-testing mode: memory below the stream reads as zero)
        return self.d[self.pos]

    def bit(self) -> int:
        c = self.cur & 1
        self.cur >>= 1
        if self.cur == 0:                      # the marker bit was shifted out: reload with it as carry
            b = self.byte()
            self.cur = (c << 7) | (b >> 1)
            c = b & 1
        return c

    def bits(self, n: int) -> int:
        v = 0
        for _ in range(n):
            v = (v << 1) | self.bit()
        return v


def _leader(s: _Stream, d4: int):
    """Two bits choose a width of 4, 8, 12 or 16 bits.  Returns (special, value)."""
    d1 = (s.bits(2) + 1) * 4 - 1
    if ((d4 ^ d1) & 0xFF) == 0:
        return True, 0
    return False, s.bits(d1 + 1)


def _decode(data: bytes, start: int, end: int, ulen: int, strict: bool = True, old: bool = False) -> bytes:
    s = _Stream(data, start, end, strict)
    out = bytearray(ulen)
    o = ulen

    def at(i: int) -> int:
        if 0 <= i < ulen:
            return out[i]
        if i < 0 and not strict:
            return 0
        if strict:
            raise ValueError("match points outside the data; data is corrupt")
        return 0

    def put(b: int) -> None:
        nonlocal o
        o -= 1
        if o < 0:
            if strict:
                raise ValueError("output overrun; data is corrupt")
            return                              # (reference-testing mode: the original just writes below the buffer)
        out[o] = b & 0xFF

    def copy(count: int, offset: int) -> None:   # count bytes, `offset` above the write point
        for _ in range(count):
            put(at(o - 1 + offset))

    while o > 0:
        if not s.bit():                           # literal
            put(s.byte())
            continue
        if s.bit():                               # 11...
            if not s.bit():                       # 110: 3-byte match, or a zero byte
                special, v = _leader(s, 15)
                if special:
                    put(0)
                else:
                    copy(3, v)
            elif not s.bit():                     # 1110: one of the single bits 1,2,4,...,128
                put(1 << s.bits(3))
            elif s.bit() == (1 if old else 0):    # 1111 + bit: 5-byte match (the bit is inverted in v1.7 and earlier)
                copy(5, _leader(s, 0)[1])
            else:                                 # 4-byte match, or repeat the last byte
                special, v = _leader(s, 15)
                if special:
                    put(at(o))
                else:
                    copy(4, v)
            continue
        if s.bit():                               # 101: 2-byte match, 8-bit offset
            copy(2, s.byte())
            continue
        v = s.bits(2)                             # 100: variable-size match
        if v == 0:                                # a run of one byte
            n = _leader(s, 0)[1]
            copy(n + 1, 1)
        else:
            n = s.bits(2 * (v + 1))
            copy(n + 1, _leader(s, 0)[1])
    if strict and s.pos - start > 1:
        raise ValueError("stream not used up; wrong variant or corrupt data")
    return bytes(out)


def _candidates(data: bytes):
    ends = [len(data)]
    if data[:2] == b"\x60\x1a" and len(data) >= 28:
        text, dat, _bss, sym = struct.unpack_from(">4I", data, 2)
        for e in (28 + text + dat + sym, 28 + text + dat):
            if e not in ends and e <= len(data):
                ends.append(e)
    return ends


def _find(data: bytes):
    for end in _candidates(data):
        if end < 12 + 28 or data[end - 4:end] != MAGIC:
            continue
        plen, ulen = struct.unpack_from(">II", data, end - 12)
        if 12 < plen <= end and 0 < ulen < 0x4000000:
            return end, plen, ulen
    return None


def _detect(data: bytes):
    f = _find(data)
    if not f:
        return None
    end, plen, ulen = f
    prog = data[:2] == b"\x60\x1a" and end != len(data)
    return {"summary": "Pompey Packer" + (" (packed program)" if prog else ""), "unpacked_size": ulen,
            "packed_len": plen, "end": end, "program": prog}


def _unpack(data: bytes, info: dict) -> bytes:
    end, plen, ulen = info["end"], info["packed_len"], info["unpacked_size"]
    err = "not decodable"
    out = None
    for old in (False, True):                 # v1.9, then the older code layout
        try:
            out = _decode(data, end - plen, end - 12, ulen, old=old)
            break
        except ValueError as exc:
            err = str(exc)
    if out is None:
        raise ValueError(err)
    if info["program"]:
        if out[:2] != b"\x60\x1a":
            raise ValueError("unpacked data is not a TOS program")
    return out


FORMAT = Format(
    name="POMPEY",
    description="Pompey Pirates Packer 1.9",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="v1.9 and the older bit layout; 11 real programs and 2 data files; one older stub layout still fails",
    priority=40,
)
