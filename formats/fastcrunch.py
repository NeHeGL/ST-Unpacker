"""Fast Cruncher II style packed programs (Huffman + run-length), as found on
the Antic / IFA / Shadow Software disks.

The depacker stub (2172 bytes of text) works in two passes over the program's
data segment:

1. A bit stream, most significant bit first, is Huffman-decoded with a tree
   stored in the stub: bit 0 = leaf followed by 8 literal bits, bit 1 = inner
   node followed by its left then right subtree.  Decoding walks the tree one
   bit at a time (0 = left, 1 = right) and stops when the stub's stored count
   of symbols has been produced.
2. The symbols are a run-length stream.  Three escape bytes live in the stub:
   escape 1 + byte + count = a run of that byte; escape 2 + count = a run of
   the stub's fill byte; escape 3 + length + repeats + block = a block of
   ``length`` bytes repeated ``repeats`` times.  Anything else is a literal.

The result is the original program file.  The stub's constants (unpacked
length, symbol count, escape bytes, tree) sit at fixed offsets in the text
segment, which is how the layout is recognised.
"""

from __future__ import annotations

import struct

from core import Format

STUB_TEXT = 2172
SIG_AT = 0x76A
SIG = bytes.fromhex("610000864a00670000444dfafe18")   # the tree reader's first instructions
ULEN_AT, SYMS_AT, ESC_AT, TREE_AT = 0x57A, 0x57E, 0x2ED, 0x594
MAX_NODES = 1200


class _Bits:
    def __init__(self, data: bytes, pos: int = 0):
        self.data, self.pos, self.n = data, pos, 7

    def bit(self) -> int:
        v = (self.data[self.pos] >> self.n) & 1 if self.pos < len(self.data) else 0
        self.n -= 1
        if self.n < 0:
            self.n, self.pos = 7, self.pos + 1
        return v

    def byte(self) -> int:
        v = 0
        for _ in range(8):
            v = (v << 1) | self.bit()
        return v


def _tree(bits: _Bits):
    count = [0]

    def node():
        count[0] += 1
        if count[0] > MAX_NODES:
            raise ValueError("Fast Cruncher tree is too large; not a valid stub")
        if bits.bit() == 0:
            return bits.byte()
        left = node()
        return (left, node())
    return node()


def _layout(data: bytes):
    if len(data) < 28 + STUB_TEXT + 16 or data[:2] != b"\x60\x1a":
        return None
    tl, dl = struct.unpack_from(">II", data, 2)
    if tl != STUB_TEXT or 28 + tl + dl > len(data):
        return None
    if data[28 + SIG_AT:28 + SIG_AT + len(SIG)] != SIG:
        return None
    return tl, dl


def _detect(data: bytes):
    lay = _layout(data)
    if lay is None:
        return None
    ulen = struct.unpack_from(">I", data, 28 + ULEN_AT)[0]
    return {"summary": "Fast Cruncher II (packed program)", "unpacked_size": ulen}


def _unpack(data: bytes, info: dict) -> bytes:
    lay = _layout(data)
    if lay is None:
        raise ValueError("not a Fast Cruncher II program")
    tl, dl = lay
    text = data[28:28 + tl]
    seg = data[28 + tl:28 + tl + dl]
    ulen = struct.unpack_from(">I", text, ULEN_AT)[0]
    nsym = struct.unpack_from(">I", text, SYMS_AT)[0]
    esc1, esc2, esc3 = text[ESC_AT], text[ESC_AT + 2], text[ESC_AT + 4]
    fill = text[ESC_AT + 6]
    tree = _tree(_Bits(text, TREE_AT))
    if not isinstance(tree, tuple):
        raise ValueError("Fast Cruncher tree is empty")
    src = _Bits(seg)
    syms = bytearray()
    end = dl + 2
    while src.pos < end and len(syms) < nsym:
        n = tree
        while isinstance(n, tuple):
            n = n[src.bit()]
        syms.append(n)
    if len(syms) != nsym:
        raise ValueError("Fast Cruncher bit stream ends early")
    out = bytearray()
    i, n = 0, len(syms)
    while i < n and len(out) < ulen:
        b = syms[i]
        if b == esc1 and i + 2 < n:
            out += bytes([syms[i + 1]]) * (syms[i + 2] or 65536)
            i += 3
        elif b == esc2 and i + 1 < n:
            out += bytes([fill]) * (syms[i + 1] or 65536)
            i += 2
        elif b == esc3 and i + 2 < n:
            ln, rep = syms[i + 1], syms[i + 2]
            out += syms[i + 3:i + 3 + ln] * rep
            i += 3 + ln
        else:
            out.append(b)
            i += 1
    if len(out) < ulen:
        raise ValueError("Fast Cruncher output is shorter than its recorded length")
    return bytes(out[:ulen])


FORMAT = Format(
    name="FASTCRUNCH",
    description="Fast Cruncher II (Huffman + run-length programs)",
    detect=_detect,
    unpack=_unpack,
    status="verified",
    notes="checked on the real programs that use it",
    priority=44,
)
