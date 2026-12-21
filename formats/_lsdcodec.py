"""The backward byte-oriented codec shared by LSD!, Automation chunks and the
Atari RNC variant (MUG U.K Multi-Depacker routines).

An 8-bit bit buffer is refilled backwards from the end of the packed data; the
output is written backwards from its end.  Each round is a literal run (coded
through a small table) followed by a match (length and offset tables).
"""

from __future__ import annotations

from formats._common import BackwardBits

# literal-run: bits per step / base added, indexed from 3 down to 0
_LIT_BITS = (10, 3, 2, 2)
_LIT_ADD = (14, 7, 4, 1)
# match length: index = 4 - (number of leading ones, max 4)
_LEN_BITS = (10, 2, 1, 0, 0)
_LEN_ADD = (10, 6, 4, 3, 2)
# match offset: index by leading ones (2 -> 0 ones, 1 -> 1, 0 -> 2)
_OFF_BITS = (12, 5, 8)
_OFF_ADD = (0x120, 0x0000, 0x0020)


def _s16(v: int) -> int:
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def decode_chunk(data: bytes, low: int, high: int, ulen: int, flag_word: int = 0,
                 width: int = 8) -> bytearray:
    """Decode one chunk.  `low` is where the stream starts, `high` the first
    byte after it.  `flag_word` (bit 15 set) means one extra pad byte at the end."""
    pos = high - 2
    if flag_word & 0x8000:
        pos -= 1
    if width == 32:                     # Pack-Ice 1.13: big-endian longs, no flag word
        pos = high
    r = BackwardBits(data, low, pos, width)
    if width == 32:
        r.order = "big"
    r.refill()
    out = bytearray(ulen)
    o = ulen

    def bits(n: int) -> int:
        return r.bits(n)

    while True:
        if r.bit():
            # ---- literal run -------------------------------------------------
            if not r.bit():
                n = 0
            else:
                d3 = 3
                while True:
                    n = bits(_LIT_BITS[d3])
                    if d3 == 0 or n != (1 << _LIT_BITS[d3]) - 1:
                        break
                    d3 -= 1
                n += _LIT_ADD[d3]
            n += 1
            if n > o:
                raise ValueError("literal run past the output; data is corrupt")
            for _ in range(n):
                o -= 1
                out[o] = r.byte()
            if o <= 0:
                return out
        if r.pos <= low:
            return out                      # stream used up
        # ---- match ---------------------------------------------------------------
        ones = 0
        while ones < 4 and r.bit():
            ones += 1
        idx = 4 - ones
        length = (bits(_LEN_BITS[idx]) if _LEN_BITS[idx] else 0) + _LEN_ADD[idx]
        if length == 2:
            if r.bit():
                off = bits(9) + 0x40
            else:
                off = bits(6)
        else:
            ones = 0
            while ones < 2 and r.bit():
                ones += 1
            k = 2 - ones
            off = bits(_OFF_BITS[k]) + _OFF_ADD[k]
        src = o + _s16(off) + length
        if src > ulen:
            raise ValueError("back reference out of range; data is corrupt")
        for _ in range(min(length, o)):      # the original may run past the start; that spill is dropped
            src -= 1
            o -= 1
            out[o] = out[src]
        if o <= 0:
            return out
