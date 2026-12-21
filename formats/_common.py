"""Helpers shared by several format plugins (not a format itself)."""

from __future__ import annotations


class BackwardBits:
    """The 68000 code's d7/a6 pair: bits are consumed MSB first from a bit
    buffer refilled backwards from the end of the packed data.  v3.1 keeps a
    16-bit buffer, v3.3 an 8-bit one; both end on a lone sentinel bit."""

    def __init__(self, data: bytes, start: int, end: int, width: int):
        self.d, self.pos, self.start = data, end, start
        self.width, self.mask, self.d7 = width, (1 << width) - 1, 0
        self.order = "little"

    def refill(self) -> None:
        n = self.width // 8
        self.pos -= n
        if self.pos < self.start:
            raise ValueError("packed stream ran past its start; data is corrupt")
        self.d7 = int.from_bytes(self.d[self.pos:self.pos + n], self.order)

    def bit(self) -> int:
        top = self.width - 1
        carry = self.d7 >> top
        self.d7 = (self.d7 << 1) & self.mask
        if self.d7 == 0:
            self.refill()
            new = self.d7 >> top
            self.d7 = ((self.d7 << 1) | carry) & self.mask
            carry = new
        return carry

    def bits(self, n: int) -> int:
        v = 0
        for _ in range(n):
            v = (v << 1) | self.bit()
        return v

    def byte(self) -> int:
        self.pos -= 1
        if self.pos < self.start:
            raise ValueError("packed stream ran past its start; data is corrupt")
        return self.d[self.pos]


def planar_block(out: bytearray, a1: int, length: int = 0x7D00) -> None:
    """The 'picture mode' pass used by Atomik/Ice: convert 32000 bytes at a1
    from interleaved nibbles to ST bit-planes (four words in, four planes out)."""
    end = a1 + length
    if end > len(out):
        raise ValueError("picture block runs past the output; data is corrupt")
    while end - a1 >= 8:              # a trailing partial group is left as it is
        d = [0, 0, 0, 0]
        for _ in range(4):
            w = (out[a1] << 8) | out[a1 + 1]
            a1 += 2
            for _ in range(4):
                for k in range(4):
                    d[k] = ((d[k] << 1) | (w >> 15)) & 0xFFFF
                    w = (w << 1) & 0xFFFF
        out[a1 - 8:a1] = b"".join(x.to_bytes(2, "big") for x in d)


def find_embedded(data: bytes, magic: bytes, fits) -> int:
    """Offset of a packed block inside a packed *program* (after its startup stub), or -1.
    `fits(offset)` says whether a header at that offset describes a block that runs
    exactly to the end of the file; the first marker (at 0) is tried first."""
    pos = data.find(magic)
    while pos >= 0:
        try:
            if fits(pos):
                return pos
        except Exception:
            pass
        pos = data.find(magic, pos + 1)
    return -1
