"""LSD! packer -- format plugin.

Ported from the 68000 depacker (MUG U.K Multi-Depacker v2.0, routine at $40 of
the "chunked" block).  A file is one or more chunks:

    "LSD!"  unpacked_len(4)  packed_len(4)  packed data...

packed_len counts from its own position, so a chunk is packed_len + 4 bytes
long.  The data is decoded backwards (see _lsdcodec).  Chunks are
concatenated in order.
"""

from __future__ import annotations

import struct

from core import Format
from formats._common import find_embedded
from formats._lsdcodec import decode_chunk

MAGIC = b"LSD!"


def _chunks(data: bytes, start: int = 0):
    p = start
    while p + 12 <= len(data) and data[p:p + 4] == MAGIC:
        ulen, plen = struct.unpack_from(">II", data, p + 4)
        end = p + 4 + plen
        if plen < 8 or end > len(data) or ulen == 0:
            raise ValueError("LSD! chunk header does not fit the file")
        yield p, ulen, end
        p = end


def _fits(data: bytes):
    def f(i: int) -> bool:
        chunks = list(_chunks(data, i))
        if not chunks:
            return False
        tail = data[chunks[-1][2]:]
        # inside a program the block may be followed by an empty relocation table
        padded = data[:2] == b"\x60\x1a" and len(tail) <= 16 and not any(tail)
        # a program that keeps the block as its data segment has its stub's relocation table after it
        in_data = data[:2] == b"\x60\x1a" and i == 28 + int.from_bytes(data[2:6], "big") and len(tail) <= 64
        return not tail or padded or in_data or i == 0
    return f


def _detect(data: bytes):
    i = find_embedded(data, MAGIC, _fits(data))
    if i < 0:
        return None
    chunks = list(_chunks(data, i))
    return {"summary": "LSD!" + (f" ({len(chunks)} chunks)" if len(chunks) > 1 else "")
            + (" (packed program)" if i else ""),
            "unpacked_size": sum(c[1] for c in chunks), "chunks": len(chunks), "offset": i}


def _unpack(data: bytes, info: dict) -> bytes:
    out = bytearray()
    for p, ulen, end in _chunks(data, info["offset"]):
        flag = struct.unpack_from(">H", data, end - 2)[0]
        out += decode_chunk(data, p + 12, end, ulen, flag)
    return bytes(out)


FORMAT = Format(
    name="LSD",
    description="LSD! packer",
    detect=_detect,
    unpack=_unpack,
    status="verified",
    notes="verified byte-for-byte on 129 files",
    priority=38,
)
