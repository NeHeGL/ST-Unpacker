"""Pack-Ice -- format plugin.  Decompression code lifted unchanged from the
standalone unpacker; only the adapter at the bottom is new."""

from __future__ import annotations

import struct

from core import Format
from formats._lsdcodec import decode_chunk

ICE_SIGNATURES = (b"ICE!", b"Ice!", b"AU5!")   # AU5! = Automation Packer 5.01, an Ice 2.4 front end


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

def find_ice_signature(data: bytes) -> int:
    """Returns the byte offset of the header signature, or -1 if not found.

    A depacker stub holds the magic too, as the constant it compares against (the Automation 5.01 program
    stub does), so inside a program a hit just past the stub whose packed length reaches the end of the file wins."""
    hits = []
    for sig in ICE_SIGNATURES:
        i = data.find(sig)
        while i >= 0:
            hits.append(i)
            i = data.find(sig, i + 1)
    hits.sort()
    for i in hits if data[:2] == b"\x60\x1a" else ():
        if i + 8 <= len(data) and i < 0x1000:
            span = struct.unpack_from(">I", data, i + 4)[0]
            if span > 12 and len(data) - 0x40 <= i + span <= len(data):
                return i
    return hits[0] if hits else -1


def identify_ice(data: bytes) -> dict:
    offset = find_ice_signature(data)
    if offset == -1:
        raise ValueError("Not an Ice Packer file ('ICE!' / 'Ice!' signature not found)")
    span, unpacked_len = struct.unpack_from(">II", data, offset + 4)
    if offset + span > len(data):
        raise ValueError("Ice header span runs past end of file -- corrupt or not Ice-packed")
    return {
        "offset": offset,
        "span": span,
        "unpacked_len": unpacked_len,
    }


# ---------------------------------------------------------------------------
# Decompressor (direct port of ice_decrunch.c's bit-level algorithm,
# cross-checked against the real 68000 depacker's own disassembly)
# ---------------------------------------------------------------------------

class _BitState:
    """Backward bit reader.  'ICE!' (v2.3x/2.4) uses an 8-bit buffer, the older
    'Ice!' (v2.2 and before) a 32-bit one refilled four bytes at a time."""
    __slots__ = ("packed", "ppos", "bits", "n", "top", "mask")

    def __init__(self, packed: bytes, packed_end: int, width: int = 8):
        self.packed = packed
        self.n = width // 8
        self.top = width - 1
        self.mask = (1 << width) - 1
        self.ppos = packed_end - self.n
        self.bits = int.from_bytes(packed[self.ppos:self.ppos + self.n], "big")

    def get_bit(self) -> int:
        bit = (self.bits >> self.top) & 1
        self.bits = (self.bits << 1) & self.mask
        if self.bits == 0:
            self.ppos -= self.n
            self.bits = int.from_bytes(self.packed[self.ppos:self.ppos + self.n], "big")
            bit = (self.bits >> self.top) & 1
            self.bits = ((self.bits << 1) & self.mask) + 1
        return bit

    def get_bits(self, n: int) -> int:
        v = 0
        for _ in range(n):
            v = (v << 1) | self.get_bit()
        return v


def _get_depack_length(st: _BitState) -> int:
    bits_to_get = (0, 0, 1, 2, 10)
    number_to_add = (2, 3, 4, 6, 10)
    for i in range(4):
        if st.get_bit() == 0:
            break
    else:
        i = 4
    bits = bits_to_get[i]
    length = st.get_bits(bits) if bits > 0 else 0
    return length + number_to_add[i]


def _get_depack_offset(st: _BitState, length: int, old: bool = False) -> int:
    """`old` is the 'Ice!' (v2.2 and earlier) layout: every base is one higher
    and there is no negative-offset correction."""
    if length == 2:
        if st.get_bit():
            bits, add = 9, (0x40 if old else 0x3F)
        else:
            bits, add = 6, (0 if old else -1)
        return st.get_bits(bits) + add

    bits_to_get = (8, 5, 12)
    number_to_add = (32, 0, 288) if old else (31, -1, 287)
    for i in range(2):
        if st.get_bit() == 0:
            break
    else:
        i = 2
    offset = st.get_bits(bits_to_get[i]) + number_to_add[i]
    if offset < 0 and not old:
        offset -= length - 2
    return offset


def _get_direct_length(st: _BitState) -> int:
    bits_to_get = (1, 2, 2, 3, 8, 15)
    all_ones = (1, 3, 3, 7, 0xFF, 0x7FFF)
    number_to_add = (1, 2, 5, 8, 15, 270, 270)
    n = 0
    for i in range(6):
        n = st.get_bits(bits_to_get[i])
        if n != all_ones[i]:
            break
    else:
        i = 6
    return n + number_to_add[i]


def _picture_pass(out: bytearray) -> None:
    """Convert the last 32000 bytes from interleaved nibbles to ST bit-planes.
    The routine walks groups of four words from the end backwards."""
    if len(out) < 32000:
        raise ValueError("Picture flag set on a file shorter than a screen")
    for g in range(4000):
        base = len(out) - 8 * (g + 1)
        d = [0, 0, 0, 0]
        for k in (3, 2, 1, 0):
            w = (out[base + 2 * k] << 8) | out[base + 2 * k + 1]
            for _ in range(4):
                for p in range(4):
                    d[p] = ((d[p] << 1) | (w >> 15)) & 0xFFFF
                    w = (w << 1) & 0xFFFF
        out[base:base + 8] = b"".join(x.to_bytes(2, "big") for x in d)


def _get_direct_length_tbl(st: _BitState, stages) -> int:
    """Literal-run length from a stub-supplied table: ((bits, all_ones, add), ...), the last add also
    applies when every stage reads all ones."""
    n = 0
    for bits, ones, add in stages:
        n = st.get_bits(bits)
        if n != ones:
            return n + add
    return n + stages[-1][2]


def _decompress(packed: bytes, span: int, unpacked_len: int, width: int = 8,
                old: bool = False, strict: bool = False, direct=None) -> bytes:
    st = _BitState(packed, span, width)
    out = bytearray(unpacked_len)
    upos = unpacked_len

    while True:
        if st.get_bit():
            length = _get_direct_length(st) if direct is None else _get_direct_length_tbl(st, direct)
            st.ppos -= length
            upos -= length
            if upos < 0 or st.ppos < 0:
                raise ValueError("Decompression ran past buffer bounds (literal run) -- "
                                  "file may be corrupt or not really Ice-packed")
            out[upos:upos + length] = packed[st.ppos:st.ppos + length]

        if upos > 0:
            length = _get_depack_length(st)
            offset = _get_depack_offset(st, length, old)
            upos -= length
            if upos < 0:
                raise ValueError("Decompression ran past buffer bounds (back-reference) -- "
                                  "file may be corrupt or not really Ice-packed")
            src = upos + length + offset
            for k in range(length - 1, -1, -1):
                out[upos + k] = out[src + k]
        else:
            if strict and st.ppos != 12:
                raise ValueError("Ice stream did not end at its header")
            if st.get_bit():                    # picture flag: last 32000 bytes are chunky
                _picture_pass(out)
            return bytes(out)


# ---------------------------------------------------------------------------
# Main unpack logic
# ---------------------------------------------------------------------------

def unpack_ice(data: bytes) -> bytes:
    """Decompress an Ice Packer-compressed data blob (which may be embedded
    inside a larger file, e.g. a MUG U.K. Multi-Depacker-style container --
    only the bytes from the 'ICE!' signature onward are used).

    Returns the raw decompressed bytes.
    """
    info = identify_ice(data)
    offset, span, unpacked_len = info["offset"], info["span"], info["unpacked_len"]
    packed = data[offset:offset + span]
    if data[offset:offset + 4] == b"Ice!":
        # 'Ice!' covers three layouts (8-bit buffer like 'ICE!', or the old
        # 32-bit buffer); the right one is the one whose stream ends exactly
        # at the header.
        result, err = None, None
        for width, old in ((8, False), (32, True)):
            try:
                result = _decompress(packed, span, unpacked_len, width, old, strict=True)
                break
            except (ValueError, IndexError) as exc:
                err = exc
        if result is None:
            raise ValueError(f"Not a decodable Ice! stream ({err})")
    else:
        result = _decompress(packed, span, unpacked_len)
    if len(result) != unpacked_len:
        raise ValueError(f"Expected {unpacked_len} bytes, got {len(result)}")
    return result


def _detect(data: bytes):
    if len(data) >= 16 and data[-4:] == b"Ice!":            # Pack-Ice 1.13: 8-byte trailer
        n = struct.unpack_from(">I", data, len(data) - 8)[0]
        if 0 < n <= 0x400000:
            return {"summary": "Pack-Ice 1.13", "unpacked_size": n, "v113": True}
    try:
        i = identify_ice(data)
    except Exception:
        return None
    off = i["offset"]
    if off and not (data[:2] == b"\x60\x1a" and off + i["span"] >= len(data) - 0x40):
        return None        # a marker deep inside some other file (data, disk image, a GFA program's resources)
    i["summary"] = "Automation 5.01 (Ice 2.4 format)" if data[i["offset"]:i["offset"] + 4] == b"AU5!" else "Pack-Ice"
    i.setdefault("unpacked_size", i.get("unpacked_size") or i.get("unpacked_len") or i.get("u_file_size"))
    return i


FORMAT = Format(
    name='ICE',
    description='Pack-Ice 2.x / Automation 5.01',
    detect=_detect,
    unpack=lambda data, info: (bytes(decode_chunk(data, 0, len(data) - 8, info['unpacked_size'], width=32))
                               if info.get('v113') else unpack_ice(data)),
    status='verified',
    notes='ICE! (2.3x/2.4) and Ice! (2.2 and earlier) verified on 502 files; AU5! is the same stream as ICE!, checked against the original routine on 120 files; v1.13 checked on a single sample only',
    priority=40,
)
