"""UPX (Atari TOS) -- format plugin.  Decompression code lifted unchanged from the
standalone unpacker; only the adapter at the bottom is new."""

from __future__ import annotations

import itertools
import lzma
import struct
import zlib

from core import Format

UPX_MAGIC = b"UPX!"
HEADER_SIZE = 32
FORMAT_ATARI_TOS = 0x81
METHODS = {3: "NRV2B-8", 9: "NRV2E-8", 14: "LZMA"}


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

def identify_upx(packed: bytes) -> dict:
    if packed[:2] != b"\x60\x1a":
        raise ValueError("Not a TOS executable ($601A missing)")
    # the header lives in the stub, well inside the text segment
    text_len = struct.unpack_from(">I", packed, 2)[0]
    area = packed[28:28 + text_len + 64]
    pos = area.find(UPX_MAGIC)
    while pos >= 0:
        if pos + HEADER_SIZE <= len(area) and area[pos + 5] == FORMAT_ATARI_TOS:
            break
        pos = area.find(UPX_MAGIC, pos + 1)
    if pos < 0:
        raise ValueError("Not a UPX-packed Atari program (UPX! header not found)")
    h = area[pos:pos + HEADER_SIZE]
    version, fmt, method, level = h[4:8]
    u_len, c_len, u_adler, c_adler, u_file_size = struct.unpack_from(">5I", h, 8)
    if not (0 < c_len <= len(packed) and 0 < u_len < 0x4000000 and u_file_size >= u_len):
        raise ValueError("Not a UPX-packed Atari program (the UPX! marker is not a real header)")
    unsupported = "" if method in METHODS and not (method == 14 and h[28]) else \
        f"This file uses UPX compression method {method}, which this program cannot unpack yet."
    return {
        "unsupported": unsupported,
        "version": version, "format": fmt, "method": method, "level": level,
        "method_name": METHODS.get(method, f"method {method}"),
        "u_len": u_len, "c_len": c_len, "u_file_size": u_file_size,
        "u_adler": u_adler, "c_adler": c_adler,
        "filter": h[28],
        "data_offset": 28 + pos + HEADER_SIZE,
        "stub_size": text_len,
    }


# ---------------------------------------------------------------------------
# Decompressors (UCL NRV2B / NRV2E, 8-bit bit-buffer variants)
# ---------------------------------------------------------------------------

class _Bits:
    """UCL's getbit_8: a byte-wise bit buffer that refills from the stream."""
    __slots__ = ("src", "i", "bb")

    def __init__(self, src: bytes, start: int):
        self.src, self.i, self.bb = src, start, 0

    def bit(self) -> int:
        if self.bb & 0x7F:
            self.bb = (self.bb * 2) & 0x1FF
        else:
            self.bb = self.src[self.i] * 2 + 1
            self.i += 1
        return (self.bb >> 8) & 1

    def byte(self) -> int:
        b = self.src[self.i]
        self.i += 1
        return b


def _copy(out: bytearray, off: int, length: int) -> None:
    if off > len(out):
        raise ValueError("Back reference before start of output; data is corrupt")
    for _ in range(length):
        out.append(out[-off])


def _nrv2b(src: bytes, start: int, limit: int) -> bytearray:
    s = _Bits(src, start)
    out = bytearray()
    last = 1
    while len(out) <= limit:
        while s.bit():
            out.append(s.byte())
        off = 1
        while True:
            off = off * 2 + s.bit()
            if s.bit():
                break
        if off == 2:
            off = last
        else:
            off = (off - 3) * 256 + s.byte()
            if off == 0xFFFFFFFF:
                return out
            off += 1
            last = off
        ln = s.bit() * 2 + s.bit()
        if ln == 0:
            ln = 1
            while True:
                ln = ln * 2 + s.bit()
                if s.bit():
                    break
            ln += 2
        ln += off > 0xD00
        _copy(out, off, ln + 1)
    raise ValueError("Decompressed past the expected size; data is corrupt")


def _nrv2e(src: bytes, start: int, limit: int) -> bytearray:
    s = _Bits(src, start)
    out = bytearray()
    last = 1
    while len(out) <= limit:
        while s.bit():
            out.append(s.byte())
        off = 1
        while True:
            off = off * 2 + s.bit()
            if s.bit():
                break
            off = (off - 1) * 2 + s.bit()
        if off == 2:
            off = last
            ln = s.bit()
        else:
            off = (off - 3) * 256 + s.byte()
            if off == 0xFFFFFFFF:
                return out
            ln = (off ^ 0xFFFFFFFF) & 1
            off = (off >> 1) + 1
            last = off
        if ln:
            ln = 1 + s.bit()
        elif s.bit():
            ln = 3 + s.bit()
        else:
            ln = 1
            while True:
                ln = ln * 2 + s.bit()
                if s.bit():
                    break
            ln += 3
        ln += off > 0x500
        _copy(out, off, ln + 1)
    raise ValueError("Decompressed past the expected size; data is corrupt")


# ---------------------------------------------------------------------------
# Main unpack logic
# ---------------------------------------------------------------------------

def _lzma(packed: bytes, start: int, c_len: int, u_len: int, u_adler: int) -> bytes:
    """UPX's LZMA block: two header bytes, then a raw LZMA stream with no end marker.  The header packs the
    LZMA settings; they are tried in the order the header suggests and the stored Adler-32 picks the right one."""
    stream = packed[start:start + c_len]
    if len(stream) < 8:
        raise ValueError("UPX LZMA block is truncated")
    b0, b1 = stream[0], stream[1]
    dict_size = max(1 << 12, 1 << (u_len - 1).bit_length())
    guesses = [(b1 & 15, b1 >> 4, b0 & 7), (3, 0, 2), (0, 2, 2), (0, 0, 2), (3, 0, 0)]
    for lc, lp, pb in guesses + list(itertools.product(range(9), range(5), range(5))):
        if lc + lp > 4 and (lc, lp, pb) not in guesses:
            continue
        try:
            d = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=[
                {"id": lzma.FILTER_LZMA1, "dict_size": dict_size, "lc": lc, "lp": lp, "pb": pb}])
            out = d.decompress(stream[2:], max_length=u_len)
        except (lzma.LZMAError, ValueError, OverflowError):
            continue
        if len(out) == u_len and zlib.adler32(out) == u_adler:
            return out
    raise ValueError("UPX LZMA data did not decode (settings not recognised)")


def unpack_upx(packed: bytes) -> bytes:
    """Decompress a UPX-packed TOS executable; returns the original file."""
    info = identify_upx(packed)
    method = info["method"]
    if method == 3:
        raw = _nrv2b(packed, info["data_offset"], info["u_len"])
    elif method == 9:
        raw = _nrv2e(packed, info["data_offset"], info["u_len"])
    elif method == 14:
        if info["filter"]:
            raise ValueError(f"UPX filter {info['filter']:#x} is not supported yet")
        raw = _lzma(packed, info["data_offset"], info["c_len"], info["u_len"], info["u_adler"])
    else:
        raise ValueError(f"UPX {info['method_name']} is not supported yet")
    if len(raw) != info["u_len"]:
        raise ValueError(f"Expected {info['u_len']} bytes, got {len(raw)}")
    if zlib.adler32(bytes(raw)) != info["u_adler"]:
        raise ValueError("Checksum mismatch after decompression")
    header, body = bytes(raw[-28:]), bytes(raw[:-28])
    if header[:2] != b"\x60\x1a":
        raise ValueError("Restored header does not start with $601A")
    return header + body + _overlay(packed)


def _overlay(packed: bytes) -> bytes:
    """Data tacked on after the program (an overlay) is not compressed: it is simply whatever follows the
    packed program's own image and relocation table.  (The header's u_file_size field is not reliable for this.)"""
    text, data, _bss, sym = struct.unpack_from(">4I", packed, 2)
    pos = 28 + text + data + sym
    if pos + 4 > len(packed):
        return b""
    if struct.unpack_from(">I", packed, pos)[0] == 0:
        return packed[pos + 4:]
    end = pos + 4
    while end < len(packed) and packed[end] != 0:
        end += 1
    return packed[end + 1:]


def _detect(data: bytes):
    try:
        i = identify_upx(data)
    except Exception:
        return None
    i["summary"] = f"UPX {i['method_name']}"
    i.setdefault("unpacked_size", i.get("unpacked_size") or i.get("unpacked_len") or i.get("u_file_size"))
    return i


FORMAT = Format(
    name='UPX',
    description='UPX (Atari TOS)',
    detect=_detect,
    unpack=lambda data, info: unpack_upx(data),
    status='verified',
    notes='NRV2B-8, NRV2E-8 and LZMA; NRV2D not supported',
    priority=10,
)
