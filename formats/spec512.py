"""Spectrum 512 compressed pictures (.SPC) -> uncompressed Spectrum 512 (.SPU).

    "SP" 0 0  pixel_len(4)  pal_len(4)  pixel data  palette data

The pixels are 31,840 bytes in four interleaved bit-planes (7,960 bytes each, the
bytes of a plane filling every other word of the 8-byte plane group), coded with a
PackBits variant: control 0..127 = that many + 1 literal bytes, 128..255 repeat the
next byte (258 - control) times.  The palette part holds 597 palettes of 16 colours:
for each, a 16-bit mask (colours 0..15 from the lowest bit) and then one word for
every set bit; clear bits are black.  The result is the 51,104-byte .SPU image: a
160-byte blank leader, the screen, then the 597 palettes.

.SPS ("Smooshed") files share the header but nothing else.  Runs: control 0..127 =
repeat the next byte control+3 times, 128..255 = control-127 literal bytes.  The
low bit of the file's last byte picks the pixel order: clear = byte columns, 199
rows each, plane by plane; set = the same plane order as .SPC.  Palettes are a bit
stream (MSB first): a 14-bit colour mask for colours 1..14 (colour 0 first, colours
15 and above the mask are zero), then 9 bits (RRRGGGBBB) for every set bit.

"""

from __future__ import annotations

import struct

from core import Format

MAGIC = b"SP\x00\x00"
PIXELS, PLANE_BYTES, PALETTES = 31840, 7960, 597


def _unpack_spc(data: bytes) -> bytes:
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


def _unpack_sps(data: bytes) -> bytes:
    plen, pal_len = struct.unpack_from(">II", data, 4)
    pal_start, end = 12 + plen, 12 + plen + pal_len
    pix = bytearray()
    p = 12
    try:
        while len(pix) < PIXELS:
            c = data[p]
            p += 1
            if c < 128:
                pix += bytes((data[p],)) * (c + 3)
                p += 1
            else:
                run = c - 127
                if p + run > pal_start:
                    raise ValueError("pixel data runs past its stated length")
                pix += data[p:p + run]
                p += run
        out = bytearray(51104)
        if data[end - 1] & 1:                       # plane after plane
            for plane in range(4):
                for i in range(PLANE_BYTES):
                    out[160 + plane * 2 + (i >> 1) * 8 + (i & 1)] = pix[plane * PLANE_BYTES + i]
        else:                                       # column after column
            i = 0
            for plane in range(4):
                for x in range(40):
                    at = 160 + ((x & ~1) << 2) + plane * 2 + (x & 1)
                    out[at:at + 199 * 160:160] = pix[i:i + 199]
                    i += 199
        acc = have = 0
        p = pal_start

        def bits(n: int) -> int:
            nonlocal acc, have, p
            while have < n:
                if p >= end:
                    raise ValueError("palette data runs past its stated length")
                acc = ((acc << 8) | data[p]) & 0xFFFFFF
                p += 1
                have += 8
            have -= n
            return (acc >> have) & ((1 << n) - 1)

        o = 160 + PIXELS
        for _ in range(PALETTES):
            mask = bits(14) << 1
            for slot in range(15, -1, -1):
                if mask & (1 << slot):
                    v = bits(9)
                    out[o] = v >> 6
                    out[o + 1] = (v & 0x3F) + (v & 0x38)
                o += 2
    except IndexError:
        raise ValueError("packed data ended early; data is corrupt") from None
    return bytes(out)


def _unpack(data: bytes, info: dict) -> bytes:
    try:
        return _unpack_spc(data)
    except ValueError as spc:
        try:
            return _unpack_sps(data)
        except ValueError:
            raise spc from None


def _detect(data: bytes):
    if len(data) < 16 or data[:4] != MAGIC:
        return None
    plen, pal_len = struct.unpack_from(">II", data, 4)
    if 12 + plen + pal_len != len(data) or plen == 0:
        return None
    return {"summary": "Spectrum 512 compressed picture", "unpacked_size": 51104, "out_ext": ".SPU"}


FORMAT = Format(
    name="SPEC512",
    description="Spectrum 512 compressed pictures (SPC, SPS)",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="from the published description; result is an uncompressed Spectrum 512 picture",
    priority=61,
)
