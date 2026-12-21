"""Degas Elite compressed pictures (.PC1 / .PC2 / .PC3) -> uncompressed Degas (.PI1 / .PI2 / .PI3).

    word 0x8000 / 0x8001 / 0x8002   (low / medium / high resolution; bit 15 = compressed)
    palette (32 bytes)
    PackBits data

The picture is stored one bit-plane line at a time, each line PackBits coded: a
control byte 0..127 is followed by that many + 1 literal bytes, 129..255 repeats
the next byte (257 - control) times, and 128 does nothing.  The bytes of a plane
line fill every other word of the screen line.  The result is the 34-byte header
(resolution word and palette) followed by the 32,000-byte screen.

"""

from __future__ import annotations

from core import Format

# resolution word -> (planes, bytes per plane line, lines, uncompressed extension)
MODES = {0: (4, 40, 200, ".PI1"), 1: (2, 80, 200, ".PI2"), 2: (1, 80, 400, ".PI3")}


def _decode(data: bytes, mode: int) -> tuple[bytes, int]:
    planes, per_line, lines, _ext = MODES[mode]
    screen = bytearray(32000)
    p, n = 34, len(data)
    stride = planes * 2
    for y in range(lines):
        base = y * per_line * planes
        for pl in range(planes):
            x = 0
            while x < per_line:
                if p >= n:
                    raise ValueError("packed data ended early")
                c = data[p]
                p += 1
                if c < 128:
                    run, chunk = c + 1, data[p:p + c + 1]
                    p += c + 1
                    if len(chunk) != run:
                        raise ValueError("packed data ended early")
                elif c == 128:
                    continue
                else:
                    run = 257 - c
                    if p >= n:
                        raise ValueError("packed data ended early")
                    chunk = bytes([data[p]]) * run
                    p += 1
                if x + run > per_line:
                    raise ValueError("a run crosses the end of a plane line")
                for b in chunk:
                    screen[base + (x >> 1) * stride + pl * 2 + (x & 1)] = b
                    x += 1
    return bytes(screen), p


def _detect(data: bytes):
    if len(data) < 40 or data[0] != 0x80 or data[1] not in MODES:
        return None
    mode = data[1]
    try:
        _screen, used = _decode(data, mode)
    except ValueError:
        return None
    if len(data) - used > 160:                 # animation data may follow; more than that is not a picture
        return None
    return {"summary": "Degas Elite compressed picture", "unpacked_size": 34 + 32000, "mode": mode,
            "out_ext": MODES[mode][3]}


def _unpack(data: bytes, info: dict) -> bytes:
    screen, _ = _decode(data, info["mode"])
    return bytes([0, info["mode"]]) + data[2:34] + screen


FORMAT = Format(
    name="DEGAS",
    description="Degas Elite compressed pictures (PC1 / PC2 / PC3)",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="from the published description; result is an uncompressed Degas picture",
    priority=60,
)
