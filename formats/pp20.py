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
# Largest packed PP20 block seen in Turrican archives (~15 KiB); cap searches.
_MAX_PACKED = 192 * 1024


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


def _span_at(data: bytes, off: int, hi_cap: int) -> int | None:
    """Exclusive end offset of a PP20 block that starts at `off`, or None."""
    lo = off + 16
    cap = min(len(data), off + _MAX_PACKED, hi_cap)
    if lo > cap:
        return None

    def ok(end: int) -> bool:
        try:
            _decode(data[off:end])
        except (ValueError, IndexError, struct.error):
            return False
        return True

    if not ok(cap):
        return None
    hi = cap
    while lo < hi:
        mid = (lo + hi) // 2
        if ok(mid):
            hi = mid
        else:
            lo = mid + 1
    return lo if ok(lo) else None


def _blocks(data: bytes) -> list[bytes]:
    """One block, or many at arbitrary offsets (Turrican-style archives).

    Each ``PP20`` marker is tried in file order; markers inside an already
    decoded block are skipped.  Game files often pad or prefix blocks, so
    contiguous back-to-back splitting alone is not enough."""
    if data[:4] != MAGIC:
        raise ValueError("not a PP20 block")
    spans: list[tuple[int, int]] = []
    covered: list[tuple[int, int]] = []
    magics = [i for i in range(0, len(data) - 8) if data[i:i + 4] == MAGIC]
    for i, off in enumerate(magics):
        if any(s <= off < e for s, e in covered):
            continue
        nxt = magics[i + 1] if i + 1 < len(magics) else len(data)
        end = _span_at(data, off, nxt)
        if end is None:
            continue
        spans.append((off, end))
        covered.append((off, end))
    if not spans:
        return [data]
    return [data[s:e] for s, e in spans]


def _embedded(data: bytes):
    """A PP20 block inside an executable (depacker stub in front, at most a few
    zero bytes of relocation data behind).  The stream must be used up exactly,
    which makes a false hit on a stray 'PP20' very unlikely."""
    if data[:2] != b"\x60\x1a":
        return None
    i = data.find(MAGIC, 1)
    while i >= 0:
        for cut in range(0, 17):
            end = len(data) - cut
            if cut and any(data[end:]):
                break
            try:
                out = _decode(data[i:end])
            except (ValueError, IndexError):
                continue
            return i, end, len(out)
        i = data.find(MAGIC, i + 1)
    return None


def _detect(data: bytes):
    if data[:4] != MAGIC or len(data) < 16:
        hit = _embedded(data)
        if hit is None:
            return None
        return {"summary": "Power Packer 2.0 (packed program)", "unpacked_size": hit[2],
                "offset": hit[0], "end": hit[1]}
    return {"summary": "Power Packer 2.0", "unpacked_size": int.from_bytes(data[-4:-1], "big"),
            "offset_bits": list(data[4:8])}


def _unpack(data: bytes, info: dict) -> bytes:
    if "end" in info:
        return _decode(data[info["offset"]:info["end"]])
    try:
        return _decode(data)
    except ValueError as exc:
        if "not used up exactly" not in str(exc):
            raise
    return b"".join(_decode(p) for p in _blocks(data))


FORMAT = Format(
    name="PP20",
    description="Power Packer 2.0",
    detect=_detect,
    unpack=_unpack,
    status="verified",
    notes="Turrican TDA/TUR-style archives: every PP20 marker is located and decoded; output is all blocks concatenated",
    priority=40,
)
