"""NEWS-Packer 2.2 (Ruddat / Meyerle, 1990) -- packed programs and data containers.

Two layouts share one codec:

* data container: ``"NeWs"`` + unpacked length (32-bit big endian) + stream;
* packed program: a depacker stub, then the unpacked length (32-bit big
  endian) and the stream.  The result is the original program file.

The stream is a forward LZSS: a flag byte read MSB first, a set bit meaning a
two-byte match -- low nibble of the first byte + 3 = length, its high nibble
and the second byte = a 12-bit distance back into the output -- and a clear
bit meaning one literal byte.
"""

from __future__ import annotations

from core import Format

MAGIC = b"NeWs"
MAX_STUB = 2048           # the stub is a few hundred bytes; the length follows it


def _decode(src: bytes, pos: int, ulen: int) -> tuple[bytearray, int]:
    out = bytearray()
    n = len(src)
    while len(out) < ulen:
        if pos >= n:
            raise ValueError("NEWS stream ends early")
        flags = src[pos]
        pos += 1
        for _ in range(8):
            if len(out) >= ulen:
                break
            if flags & 0x80:
                if pos + 2 > n:
                    raise ValueError("NEWS stream ends early")
                b0, b1 = src[pos], src[pos + 1]
                pos += 2
                dist = ((b0 << 4) & 0xF00) | b1
                if dist == 0 or dist > len(out):
                    raise ValueError("NEWS match points outside the output")
                for _ in range(min((b0 & 15) + 3, ulen - len(out))):
                    out.append(out[-dist])
            else:
                if pos >= n:
                    raise ValueError("NEWS stream ends early")
                out.append(src[pos])
                pos += 1
            flags = (flags << 1) & 0xFF
    return out, pos


def _find(data: bytes):
    """-> (stream offset, unpacked length) or None."""
    if data[:4] == MAGIC and len(data) > 8:
        return 8, int.from_bytes(data[4:8], "big")
    if data[:2] != b"\x60\x1a":
        return None
    # packed program: the length sits just before the stream, and the stream
    # unpacks to another program file
    for s in range(32, min(len(data) - 8, MAX_STUB), 2):
        ulen = int.from_bytes(data[s - 4:s], "big")
        if not 0x400 <= ulen <= 0x800000:
            continue
        try:
            out, end = _decode(data, s, ulen)
        except ValueError:
            continue
        if out[:2] == b"\x60\x1a" and len(data) - end <= 16:
            return s, ulen
    return None


def _detect(data: bytes):
    hit = _find(data)
    if hit is None:
        return None
    s, ulen = hit
    return {"summary": "NEWS-Packer 2.2" + (" (packed program)" if s != 8 else ""),
            "unpacked_size": ulen, "offset": s}


def _unpack(data: bytes, info: dict) -> bytes:
    out, end = _decode(data, info["offset"], info["unpacked_size"])
    if info["offset"] == 8 and len(data) != end:
        raise ValueError("NEWS container has bytes left over")
    return bytes(out)


FORMAT = Format(
    name="NEWS",
    description="NEWS-Packer 2.2 (programs and data)",
    detect=_detect,
    unpack=_unpack,
    status="verified",
    notes="checked on real packed programs",
    priority=45,
)
