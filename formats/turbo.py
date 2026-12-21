"""Turbo Packer (Wolfgang Meyerle) -- "TPWM" files.

    "TPWM"  unpacked_len(4)  data...

Plain LZSS read forwards.  A tag byte supplies eight flags, most significant bit
first: 0 = copy one literal byte, 1 = a 2-byte match token ``hhhh llll  oooooooo``
with a 12-bit offset ``hhhh:oooooooo`` back from the output and a length of
``llll`` + 3.

"""

from __future__ import annotations

import struct

from core import Format

MAGICS = (b"TPWM", b"tpwm")


def _detect(data: bytes):
    if len(data) < 10 or data[:4] not in MAGICS:
        return None
    ulen = struct.unpack_from(">I", data, 4)[0]
    if not 0 < ulen < 0x4000000:
        return None
    return {"summary": "Turbo Packer", "unpacked_size": ulen}


def _unpack(data: bytes, info: dict) -> bytes:
    ulen = info["unpacked_size"]
    out = bytearray()
    p, n = 8, len(data)
    try:
        while len(out) < ulen:
            tag = data[p]
            p += 1
            for _ in range(8):
                if len(out) >= ulen:
                    break
                if tag & 0x80:
                    b1, b2 = data[p], data[p + 1]
                    p += 2
                    off = ((b1 & 0xF0) << 4) | b2
                    if off == 0 or off > len(out):
                        raise ValueError("match points outside the data; data is corrupt")
                    for _ in range((b1 & 0x0F) + 3):
                        out.append(out[-off])
                else:
                    out.append(data[p])
                    p += 1
                tag = (tag << 1) & 0xFF
    except IndexError:
        raise ValueError("packed data ended early; data is corrupt") from None
    return bytes(out[:ulen])


FORMAT = Format(
    name="TURBO",
    description="Turbo Packer (TPWM)",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="from the published description; checked on real files",
    priority=47,
)
