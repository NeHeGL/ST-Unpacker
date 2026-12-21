"""JAM Packer 4.0 (LZH and LZW methods) -- plain files and self-extracting programs.

A JAM-packed program is a start-up stub followed by an ``LZH!`` block:

    "LZH!"  unpacked_len(4)  packed_len(4)  packed data...

The data is an adaptive-Huffman LZ77 stream (the same scheme as the well-known
LZHUF).  JAM reads it backwards from its end, taking bits MSB first from each
byte, and builds the output backwards from its end.  A literal/length symbol of
256 or more is a match: its length is symbol - 253 and the distance follows.
The window starts out as 61 spaces just above the output.

The "LZW!" method is a plain LZSS: a flag byte (bits LSB first, 1 = literal)
then literals or 2-byte matches with a 12-bit ring position and a 4-bit
length (+3).  The ring counter starts at $FED and the window starts out as
spaces.  For it, ``packed_len`` counts the 12-byte header as well.
"""

from __future__ import annotations

import struct

from core import Format

MAGIC = b"LZH!"
MAGIC_LZW = b"LZW!"
N_CHAR, T = 314, 627
R = T - 1
MAX_FREQ = 0x8000
SPACES = 61            # blank window above the end of the output

_LENS = ((3, 32), (4, 48), (5, 64), (6, 48), (7, 48), (8, 16))


def _tables():
    d_len, d_code = [], []
    code = 0
    for ln, count in _LENS:
        per = 1 << (8 - ln)
        for _ in range(count // per):
            d_len += [ln] * per
            d_code += [code] * per
            code += 1
    return d_code, d_len


D_CODE, D_LEN = _tables()


class _Huff:
    """The adaptive Huffman tree (frequency, parent and child tables)."""

    def __init__(self):
        self.freq = [1] * N_CHAR + [0] * (T + 1 - N_CHAR)
        self.son = [i + T for i in range(N_CHAR)] + [0] * (T - N_CHAR)
        self.prnt = [0] * (T + N_CHAR)
        for i in range(N_CHAR):
            self.prnt[i + T] = i
        i, j = 0, N_CHAR
        while j <= R:
            self.freq[j] = self.freq[i] + self.freq[i + 1]
            self.son[j] = i
            self.prnt[i] = self.prnt[i + 1] = j
            i += 2
            j += 1
        self.freq[T] = 0xFFFF
        self.prnt[R] = 0

    def _reconst(self) -> None:
        freq, son, prnt = self.freq, self.son, self.prnt
        j = 0
        for i in range(T):
            if son[i] >= T:
                freq[j] = (freq[i] + 1) >> 1
                son[j] = son[i]
                j += 1
        i, j = 0, N_CHAR
        while j < T:
            f = freq[j] = freq[i] + freq[i + 1]
            k = j - 1
            while f < freq[k]:
                k -= 1
            k += 1
            freq[k + 1:j + 1] = freq[k:j]
            freq[k] = f
            son[k + 1:j + 1] = son[k:j]
            son[k] = i
            i += 2
            j += 1
        for i in range(T):
            k = son[i]
            if k >= T:
                prnt[k] = i
            else:
                prnt[k] = prnt[k + 1] = i

    def update(self, c: int) -> None:
        freq, son, prnt = self.freq, self.son, self.prnt
        if freq[R] == MAX_FREQ:
            self._reconst()
        c = prnt[c + T]
        while True:
            freq[c] += 1
            k = freq[c]
            l = c + 1
            if k > freq[l]:
                l += 1
                while k > freq[l]:
                    l += 1
                l -= 1
                freq[c] = freq[l]
                freq[l] = k
                i = son[c]
                prnt[i] = l
                if i < T:
                    prnt[i + 1] = l
                j = son[l]
                son[l] = i
                prnt[j] = c
                if j < T:
                    prnt[j + 1] = c
                son[c] = j
                c = l
            c = prnt[c]
            if c == 0:
                break


class _Bits:
    """Bits MSB first from each byte, bytes taken from the end going down."""

    def __init__(self, data: bytes, start: int, end: int):
        self.d, self.pos, self.start, self.cnt, self.cur = data, end, start, 0, 0

    def bit(self) -> int:
        if self.cnt == 0:
            self.pos -= 1
            if self.pos < self.start:
                raise ValueError("packed stream ran past its start; data is corrupt")
            self.cur, self.cnt = self.d[self.pos], 8
        self.cnt -= 1
        return (self.cur >> self.cnt) & 1

    def bits(self, n: int) -> int:
        v = 0
        for _ in range(n):
            v = (v << 1) | self.bit()
        return v


def _decode(data: bytes, start: int, end: int, ulen: int) -> bytes:
    r = _Bits(data, start, end)
    h = _Huff()
    out = bytearray(ulen + SPACES)
    out[ulen:] = b" " * SPACES
    o = ulen
    while o > 0:
        c = h.son[R]
        while c < T:
            c = h.son[c + r.bit()]
        c -= T
        h.update(c)
        if c < 256:
            o -= 1
            out[o] = c
            continue
        i = r.bits(8)
        code, j = D_CODE[i] << 6, D_LEN[i] - 2
        for _ in range(j):
            i = (i << 1) | r.bit()
        dist = (code | (i & 0x3F)) + 1
        for _ in range(c - 253):
            o -= 1
            if o < 0 or o + dist >= len(out):
                raise ValueError("match points outside the data; data is corrupt")
            out[o] = out[o + dist]
    return bytes(out[:ulen])


def _decode_lzw(data: bytes, start: int, end: int, ulen: int) -> bytes:
    out = bytearray(ulen)
    o, p, ring = ulen, end, 0xFED
    flags, left = 0, 0

    def take() -> int:
        nonlocal p
        p -= 1
        if p < start:
            raise ValueError("packed stream ran past its start; data is corrupt")
        return data[p]

    def old(i: int) -> int:                   # window bytes above the output are spaces
        return out[i] if i < ulen else 0x20

    while o > 0:
        if left == 0:
            flags, left = take(), 8
        left -= 1
        lit, flags = flags & 1, flags >> 1
        if lit:
            o -= 1
            out[o] = take()
            ring += 1
            continue
        b1 = take()
        b2 = data[p - 1] if p - 1 >= start else 0
        pos = ((b2 & 0xF0) << 4) | b1
        n = (take() & 0x0F) + 3
        dist = (ring - pos) & 0xFFF
        for _ in range(n):
            if o <= 0:
                break
            o -= 1
            out[o] = old(o + 1 + dist)
        ring += n
    return bytes(out)


def _find(data: bytes):
    """Return (offset of the block, method) or (-1, None)."""
    for magic, kind, extra in ((MAGIC, "lzh", 12), (MAGIC_LZW, "lzw", 0)):      # a plain packed file
        if data[:4] == magic and len(data) >= 16:
            ulen, plen = struct.unpack_from(">II", data, 4)
            if 0 < ulen < 0x4000000 and plen > 12 and extra + plen <= len(data) and len(data) - (extra + plen) < 16:
                return 0, kind
    if data[:2] != b"\x60\x1a" or len(data) < 28 + 0x200:
        return -1, None
    stub = data[28:28 + 0x800]
    if b"JAM Packer" not in stub:
        return -1, None
    for magic, extra in ((MAGIC, 12), (MAGIC_LZW, 0)):
        i = stub.find(magic)
        while i >= 0:
            ulen, plen = struct.unpack_from(">II", stub, i + 4)
            end = 28 + i + extra + plen
            if 28 <= ulen < 0x4000000 and plen > 12 and end <= len(data) and len(data) - end < 0x4000:
                return 28 + i, ("lzh" if extra else "lzw")
            i = stub.find(magic, i + 1)
    return -1, None


def _detect(data: bytes):
    i, kind = _find(data)
    if i < 0:
        return None
    ulen, plen = struct.unpack_from(">II", data, i + 4)
    return {"summary": f"JAM Packer 4.0 ({kind.upper()}" + (", packed program)" if i else ")"), "unpacked_size": ulen,
            "packed_len": plen, "offset": i, "method": kind}


def _image_ok(img: bytes) -> bool:
    if img[:2] != b"\x60\x1a" or len(img) < 28:
        return False
    text, dat, _bss, sym = struct.unpack_from(">4I", img, 2)
    return 28 + text + dat + sym <= len(img)


def _unpack(data: bytes, info: dict) -> bytes:
    i = info["offset"]
    if info["method"] == "lzw":
        out = _decode_lzw(data, i + 12, i + info["packed_len"], info["unpacked_size"])
    else:
        out = _decode(data, i + 12, i + 12 + info["packed_len"], info["unpacked_size"])
    if i and not _image_ok(out):
        raise ValueError("unpacked data is not a TOS program")
    return out


FORMAT = Format(
    name="JAM",
    description="JAM Packer 4.0 (LZH / LZW)",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="adaptive-Huffman LZ77, read backwards; from the stub and the LZHUF scheme",
    priority=33,
)
