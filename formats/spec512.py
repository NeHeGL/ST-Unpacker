"""Spectrum 512 compressed pictures (.SPC) -> uncompressed Spectrum 512 (.SPU).

    "SP" 0 0  pixel_len(4)  pal_len(4)  pixel data  palette data

The pixels are 31,840 bytes in four interleaved bit-planes (7,960 bytes each, the
bytes of a plane filling every other word of the 8-byte plane group), coded with a
PackBits variant: control 0..127 = that many + 1 literal bytes, 128..255 repeat the
next byte (258 - control) times.  The palette part holds 597 palettes of 16 colours:
for each, a 16-bit mask (colours 0..15 from the lowest bit) and then one word for
every set bit; clear bits are black.  The result is the 51,104-byte .SPU image: a
160-byte blank leader, the screen, then the 597 palettes.

"""

from __future__ import annotations

import struct

from core import Format

MAGIC = b"SP\x00\x00"
PIXELS, PLANE_BYTES, PALETTES = 31840, 7960, 597


def _unpack(data: bytes, info: dict) -> bytes:
    plen, pal_len = struct.unpack_from(">II", data, 4)
    out = bytearray(51104)
    p, n = 12, 12 + plen
    plane = pos_in_plane = 0
    left = PIXELS

    def put(b: int) -> None:
        nonlocal plane, pos_in_plane
        out[160 + plane * 2 + (pos_in_plane >> 1) * 8 + (pos_in_plane & 1)] = b
        pos_in_plane += 1
        if pos_in_plane == PLANE_BYTES:
            plane += 1
            pos_in_plane = 0

    try:
        while left > 0:
            c = data[p]
            p += 1
            if c < 128:
                run = c + 1
                for _ in range(run):
                    put(data[p])
                    p += 1
            else:
                run = 258 - c
                v = data[p]
                p += 1
                for _ in range(run):
                    put(v)
            left -= run
        if p > n:
            raise ValueError("pixel data runs past its stated length")
        q = n
        o = 160 + PIXELS
        for _ in range(PALETTES):
            mask = (data[q] << 8) | data[q + 1]
            q += 2
            for slot in range(16):
                if mask & (1 << slot):
                    out[o:o + 2] = data[q:q + 2]
                    q += 2
                o += 2
    except IndexError:
        raise ValueError("packed data ended early; data is corrupt") from None
    return bytes(out)


def _detect(data: bytes):
    if len(data) < 16 or data[:4] != MAGIC:
        return None
    plen, pal_len = struct.unpack_from(">II", data, 4)
    if 12 + plen + pal_len != len(data) or plen == 0:
        return None
    return {"summary": "Spectrum 512 compressed picture", "unpacked_size": 51104, "out_ext": ".SPU"}


FORMAT = Format(
    name="SPEC512",
    description="Spectrum 512 compressed pictures (SPC)",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="from the published description; result is an uncompressed Spectrum 512 picture",
    priority=61,
)
