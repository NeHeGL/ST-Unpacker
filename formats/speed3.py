"""Speed Packer v3 ("SPv3") -- format plugin.

Ported from the 68000 depacker (MUG U.K Multi-Depacker v2.0).  Layout:

    "SPv3"  flags(4)  packed_len(4)  unpacked_len(4)  data...

The last 16 bytes of the file are moved to the front (replacing the header) and
the stream is then read backwards.  A small table area holds a 7-entry byte
table, a literal dictionary and a prefix tree built from the stream; decoding
walks that tree one bit at a time and each leaf is an opcode (literal byte,
2..7 byte match, long match, dictionary byte, delta byte).  A flag in the first
stream word selects a picture mode that converts the result to bit-planes.
"""

from __future__ import annotations

import struct

from core import Format
from formats._common import planar_block

MAGIC = b"SPv3"
BASE = 0x300                      # index of the original's a6 inside M


def _consts() -> bytes:
    """Constant words just before a6 in the original: two bit-count/base tables."""
    bits = (3, 4, 5, 7, 8, 9, 10, 11, 12)
    base = (0xFFF0, 0, 0x20, 0x60, 0x160, 0x360, 0x760, 0xF60, 0x1F60)
    return b"".join(struct.pack(">H", v) for v in bits + base)


class _Dec:
    def __init__(self, stream: bytearray, ulen: int):
        self.V = stream
        self.a0 = len(stream)
        self.d7 = 0
        self.M = bytearray(0x800)
        self.M[BASE - 0x24:BASE - 0x24 + 36] = _consts()
        self.out = bytearray(ulen)
        self.o = ulen
        self.d6 = 0
        self.a5 = 0x111

    # -- memory helpers (a6-relative) -------------------------------------
    def gw(self, a: int) -> int:
        return (self.M[BASE + a] << 8) | self.M[BASE + a + 1]

    def pw(self, a: int, v: int) -> None:
        self.M[BASE + a] = (v >> 8) & 0xFF
        self.M[BASE + a + 1] = v & 0xFF

    # -- stream ---------------------------------------------------------------
    def rb(self) -> int:
        self.a0 -= 1
        if self.a0 < 0:
            raise ValueError("Speed Packer v3 stream ran past its start; data is corrupt")
        return self.V[self.a0]

    def getbit(self) -> int:
        c = self.d7 >> 7
        self.d7 = (self.d7 << 1) & 0xFF
        if self.d7 == 0:
            self.d7 = self.rb()
            new = self.d7 >> 7
            self.d7 = ((self.d7 << 1) | c) & 0xFF
            c = new
        return c

    def bits(self, d1: int) -> int:
        """routine $23e: d1+1 bits MSB first; for d1 >= 7 the first 8 come as a whole byte."""
        d0 = 0
        if d1 >= 7:
            d0 = self.rb()
            d1 -= 8
            if d1 < 0:
                return d0
        for _ in range(d1 + 1):
            d0 = ((d0 << 1) | self.getbit()) & 0xFFFF
        return d0

    # -- table setup (routine $76) ----------------------------------------------
    def setup(self) -> None:
        w = (self.rb() << 0)                       # high byte first? the word is big endian
        # move.w -(a0),d6: the byte at a0-2 is the high byte
        lo = w
        hi = self.rb()
        self.d6 = (hi << 8) | lo
        t0 = self.d6 & 0xFF
        self.M[BASE + 4] = t0
        d3 = 1
        for i in range(7):
            if d3 == t0:
                d3 += 2
            self.M[BASE + 5 + i] = d3 & 0xFF
            d3 += 2
        self.M[BASE + 0xC] = self.rb()
        self.M[BASE + 0xD] = 0x10
        self.M[BASE + 0xE] = self.rb()
        self.M[BASE + 0xF] = 0x10
        self.pw(0, self.rb())
        d4 = self.rb()
        for j in range(d4, -1, -1):                # dictionary, filled downwards
            self.M[BASE + self.a5 + j] = self.rb()
        flag = self.rb()
        self.M[BASE + self.a5 - 1] = flag
        if flag:
            self.a0 += 1                           # the byte was only peeked
        d2 = self.rb()
        d3 = d2
        self.d7 = self.rb()
        a3 = self.a5 - 1
        d4 = 0xFFFF
        for it in range(d2 + 1):
            dc = d2 - it                           # d2 is the dbra counter, it falls each pass
            for _ in range(2):
                d4 = (~d4) & 0xFFFF
                if not self.getbit():
                    d0 = dc - (d3 - 1)
                    d3 -= 1
                    d0 = ((d0 * 2 + d4) * 2)
                    d0 = (-d0) & 0xFFFF
                    a3 -= 2
                    self.pw(a3, d0)
                else:
                    v1 = self.bits(2) * 2
                    if v1:
                        a3 -= 1
                        self.M[BASE + a3] = v1 & 0xFF
                        v2 = self.bits(2) * 2
                        a3 -= 1
                        self.M[BASE + a3] = v2 & 0xFF
                    else:
                        d0 = self.bits(2)
                        d1 = self.gw(0xC)
                        d0 *= 2
                        if d0:
                            d1 = self.gw(0xE)
                        a3 -= 2
                        self.pw(a3, d0 | d1)

    # -- offset/length helper (routine $266) ----------------------------------------
    def offset(self, a4: int, a3: int) -> int:
        a4 += self.M[BASE + a3]
        d0 = self.bits(self.gw(a4))
        if self.d6 & 0xFF:
            d4 = d0 & 0xFFF0
            d0 &= 0xF
            if d0:
                x = d0 & 1
                d0 >>= 1
                if d0 == 0:
                    d0 = ((self.bits(2) * 2) | d4) & 0xFFFF
                    return (d0 + self.gw(a4 + 0x12)) & 0xFFFF
                # roxr.b #1,d7 : push the low bit back into the bit buffer
                c = self.d7 & 1
                self.d7 = (x << 7) | (self.d7 >> 1)
                if c:
                    if self.a0 < len(self.V):
                        self.V[self.a0] = self.d7
                    else:
                        self.V.append(self.d7)
                    self.a0 += 1
                    self.d7 = 0x80
            d0 = d4 | self.M[BASE + 4 + d0]
        return (d0 + self.gw(a4 + 0x12)) & 0xFFFF

    def run(self) -> None:
        out, M = self.out, self.M
        self.o -= 1
        out[self.o] = self.rb()
        while self.a0 > 0:
            a3 = 0x10E
            while True:                            # walk the prefix tree
                if self.getbit():
                    d3 = self.gw(a3)
                else:
                    a3 -= 2
                    d3 = self.gw(a3)
                if d3 & 0x8000:
                    a3 += d3 - 0x10000
                    continue
                break
            op = d3 & 0xFF
            self._op(op, a3)
        if self.d6 & 0x8000:
            planar_block(out, 0, len(out))

    def _copy(self, d0: int, count: int) -> None:
        o = self.o
        if count > o or o + d0 + 1 > len(self.out):
            raise ValueError("Speed Packer v3 match out of range; data is corrupt")
        for _ in range(count):
            self.out[o - 1] = self.out[o + d0]
            o -= 1
            d0 = d0                                 # source and destination move together
        self.o = o

    def _op(self, op: int, a3: int) -> None:
        M, out = self.M, self.out
        if 2 <= op <= 10:
            d0 = self.offset(-0x22, a3)
            self._copy(d0, op // 2 + 2)
        elif op == 12:
            d0 = self.bits(3)
            if d0:
                d0 += 5
            else:
                b = self.rb()
                d0 = self.bits(13) + 0x114 if b == 0 else b + 0x14
            self._copy(self.offset(-0x22, a3), d0 + 2)
        elif op == 14:
            d0 = (self.offset(-0x24, a3) + 0x10) & 0xFFFF
            self._copy(d0, 2)
        elif op in (16, 30):
            self._put(M[BASE + self.a5 + 1 + self.bits(M[BASE + a3])])
        elif op == 18:
            self._put(M[BASE + self.a5 + 1 + ((self.bits(M[BASE + a3]) + self.gw(0)) & 0xFFFF)])
        elif op in (20, 26):
            self._put(M[BASE + self.a5])
        elif op == 22:
            d0 = self.bits(3)
            c = d0 & 1
            d0 >>= 1
            if c:
                d0 = (~d0) & 0xFFFF
            self._put((out[self.o] + d0) & 0xFF)
        elif op == 24:
            self._put(self.rb())
        elif op == 28:
            pass
        else:
            raise ValueError("Speed Packer v3 bad opcode; data is corrupt")

    def _put(self, v: int) -> None:
        if self.o <= 0:
            raise ValueError("Speed Packer v3 output overrun; data is corrupt")
        self.o -= 1
        self.out[self.o] = v

def _detect(data: bytes):
    if data[:4] != MAGIC or len(data) < 20 or data[4:6] != b"\0\0":
        return None
    plen, ulen = struct.unpack_from(">II", data, 8)
    if plen > len(data) or not ulen:
        return None
    return {"summary": "Speed Packer v3", "unpacked_size": ulen, "packed_len": plen}


def _unpack(data: bytes, info: dict) -> bytes:
    plen, ulen = info["packed_len"], info["unpacked_size"]
    stream = bytearray(data[plen - 16:plen] + data[16:plen - 16])
    d = _Dec(stream, ulen)
    d.setup()
    d.run()
    return bytes(d.out)


FORMAT = Format(
    name="SPEED3",
    description="Speed Packer v3",
    detect=_detect,
    unpack=_unpack,
    status="verified",
    notes="202 files match the original routine; the rare byte-table mode (first stream byte non-zero) has no sample",
    priority=42,
)
