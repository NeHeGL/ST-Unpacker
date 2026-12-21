"""ByteKiller-style backward LZ, as written by LSD 1.5 and JAM 1.x data files.

The file is read from its end:

    packed longs ...  first_bit_buffer(4)  checksum_seed(4)  unpacked_len(4)  ["LSD!"]

LSD 1.5 adds the "LSD!" terminator; JAM 1.x has none, so those files are only
accepted when the whole stream decodes and its checksum comes out as zero.
"""

from __future__ import annotations

import struct

from core import Format

MAGIC = b"LSD!"


def _decode(data: bytes, end: int, ulen: int) -> bytes:
    pos = end - 12                      # end points just past unpacked_len
    if pos < 0:
        raise ValueError("file too short")
    acc = int.from_bytes(data[pos + 4 - 4:pos + 4], "big")
    check = struct.unpack_from(">I", data, pos + 4)[0] ^ acc

    def bit() -> int:
        nonlocal acc, pos, check
        b = acc & 1
        acc >>= 1
        if not acc:
            pos -= 4
            if pos < 0:
                raise ValueError("packed stream ran past its start")
            acc = int.from_bytes(data[pos:pos + 4], "big")
            check ^= acc
            b = acc & 1
            acc = (acc >> 1) | 0x80000000
        return b

    def bits(n: int) -> int:
        v = 0
        for _ in range(n):
            v = (v << 1) | bit()
        return v

    out = bytearray(ulen)
    o = ulen
    while o > 0:
        literals = length = offset = 0
        if not bit():
            if not bit():
                literals = bits(3) + 1
            else:
                length, offset = 2, bits(8)
        else:
            tag = bits(2)
            if tag < 2:
                offset, length = bits(9 + tag), 3 + tag
            elif tag == 2:
                length = bits(8) + 1
                offset = bits(12)
            else:
                literals = bits(8) + 9
        if literals:
            if literals > o:
                raise ValueError("literal run past the output")
            for _ in range(literals):
                o -= 1
                out[o] = bits(8)
        else:
            if length > o or offset == 0 or o - 1 + offset >= ulen:
                raise ValueError("back reference out of range")
            for _ in range(length):
                o -= 1
                out[o] = out[o + offset]
    if check:
        raise ValueError("checksum mismatch")
    return bytes(out)


def _detect(data: bytes):
    if len(data) < 16:
        return None
    end = len(data) - 4 if data[-4:] == MAGIC else len(data)
    if end % 4:
        return None
    ulen = struct.unpack_from(">I", data, end - 4)[0]
    # without a terminator, only try files whose length field is believable
    if not 0 < ulen <= 0x400000 or (end == len(data) and not len(data) // 2 <= ulen <= len(data) * 20):
        return None
    try:
        _decode(data, end, ulen)
    except (ValueError, IndexError):
        return None
    return {"summary": "ByteKiller style (" + ("LSD 1.5" if end != len(data) else "JAM 1.x") + ")",
            "unpacked_size": ulen, "end": end}


FORMAT = Format(
    name="BYTEKILLER",
    description="LSD 1.5 / JAM 1.x data (ByteKiller style)",
    detect=_detect,
    unpack=lambda data, info: _decode(data, info["end"], info["unpacked_size"]),
    status="partial",
    notes="checked on test samples only",
    priority=90,
)
