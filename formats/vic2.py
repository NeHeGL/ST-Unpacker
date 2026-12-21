"""Vic2 / Vice -- static Huffman + run-length data packer.

    "Vic2"  unpacked_len(4)  packed_len(4)  tree(1024)  bit stream

The tree is 512 words.  A word with bit 15 set is a leaf holding a byte;
otherwise it is twice the index of the left child, and the right child is 256
entries further on.  Decoding starts at node 255.  Bits come from the stream
32 at a time (big-endian), least significant bit first.  The first symbol is
the run-length marker; after the marker, a count of 0 means "the marker byte
itself" and any other count is followed by a value that is repeated count + 3
times.  ("Vice" is the same coder with a 4-byte header and, instead of a
length, count bytes: 1..127 literals, 128+n repeats one byte n times, 0 ends.)

"""

from __future__ import annotations

import struct

from core import Format

TREE = 1024


class _Huff:
    def __init__(self, data: bytes, table: int, payload: int):
        self.tree = struct.unpack_from(">512H", data, table)
        self.d, self.pos = data, payload
        self.cur, self.left = 0, 0

    def _bit(self) -> int:
        if self.left == 0:
            if self.pos + 4 > len(self.d):
                raise ValueError("bit stream ended early; data is corrupt")
            self.cur = int.from_bytes(self.d[self.pos:self.pos + 4], "big")
            self.pos += 4
            self.left = 32
        self.left -= 1
        b = self.cur & 1
        self.cur >>= 1
        return b

    def sym(self) -> int:
        node = 255
        while True:
            e = self.tree[node]
            if e & 0x8000:
                return e & 0xFF
            node = (e >> 1) + (256 if self._bit() else 0)
            if node > 511:
                raise ValueError("bad Huffman tree; data is corrupt")


def _unpack_vic2(data: bytes, ulen: int) -> bytes:
    h = _Huff(data, 12, 12 + TREE)
    out = bytearray()
    marker = h.sym()
    while len(out) < ulen:
        c = h.sym()
        if c != marker:
            out.append(c)
            continue
        n = h.sym()
        if n == 0:
            out.append(marker)
        else:
            v = h.sym()
            out += bytes([v]) * (n + 3)
    return bytes(out[:ulen])


def _unpack_vice(data: bytes) -> bytes:
    h = _Huff(data, 4, 4 + TREE)
    out = bytearray()
    while True:
        n = h.sym()
        if n == 0:
            return bytes(out)
        if n & 0x80:
            n &= 0x7F
            if n:
                out += bytes([h.sym()]) * n
        else:
            for _ in range(n):
                out.append(h.sym())


def _detect(data: bytes):
    if data[:4] == b"Vic2" and len(data) > 12 + TREE:
        ulen = struct.unpack_from(">I", data, 4)[0]
        if 0 < ulen < 0x4000000:
            return {"summary": "Vic2", "unpacked_size": ulen, "variant": "Vic2"}
    if data[:4] == b"Vice" and len(data) > 4 + TREE:
        return {"summary": "Vice", "variant": "Vice"}
    return None


def _unpack(data: bytes, info: dict) -> bytes:
    if info["variant"] == "Vic2":
        out = _unpack_vic2(data, info["unpacked_size"])
        if len(out) != info["unpacked_size"]:
            raise ValueError("unpacked size does not match the header")
        return out
    return _unpack_vice(data)


FORMAT = Format(
    name="VIC2",
    description="Vic2 / Vice (Huffman + run-length)",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="Vic2 checked on real files; the Vice header variant has no sample",
    priority=45,
)
