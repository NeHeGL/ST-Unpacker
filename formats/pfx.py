"""PFX / PFXPAK (Fritze, Quester) -- format plugin.  Decompression code lifted unchanged from the
standalone unpacker; only the adapter at the bottom is new."""

from __future__ import annotations

import re
import struct

from core import Format

RING_PREFILL = 4078          # LZSS ring-buffer prefix: 4078 spaces
RING_SIZE    = 4096          # ring modulus (12-bit address space)
MIN_MATCH    = 3             # minimum back-reference copy length
PFX_BANNER_RE = re.compile(rb"LArc's PFX ([0-9.]+[A-Za-z]?)")


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

def _identify_embedded_lz5(packed: bytes):
    """A stub with no banner whose own text segment carries an LHarc -lz5-
    header followed by the stream (PFX 1.6): the size fields in that header
    must account for the rest of the file."""
    i = packed.find(b"-lz5-", 28, 4000)
    if i < 0 or i < 30:
        return None
    hdr = i - 2
    start = hdr + 2 + packed[hdr]
    csize, osize = struct.unpack_from("<II", packed, i + 5)
    if not (0 < csize and 0 < osize <= 0x1000000 and len(packed) - 16 <= start + csize <= len(packed)):
        return None
    return {"version": "1.6", "stub_size": start, "unpacked_size": osize,
            "lz5_start": start, "lz5_csize": csize}


def identify_pfx(packed: bytes) -> dict:
    if packed[:2] != b"\x60\x1a":
        raise ValueError("Not a TOS executable ($601A missing)")
    text_len = struct.unpack_from(">I", packed, 2)[0]
    stub = packed[28:28 + text_len]
    m = PFX_BANNER_RE.search(stub)
    if m is None:
        emb = _identify_embedded_lz5(packed)
        if emb is not None:
            return emb
        raise ValueError("Not a PFX-packed program (banner not found in stub)")
    data_len = struct.unpack_from(">I", packed, 6)[0]
    data_seg = packed[28 + text_len:28 + text_len + data_len]
    if b"-lz5-" not in data_seg[:10]:
        raise ValueError("Not a PFX-packed program (-lz5- not at start of data segment)")
    info = {
        "version": m.group(1).decode("ascii", errors="replace"),
        "stub_size": text_len,
    }
    if len(data_seg) >= 15:                      # the original size is in the archive header (little endian)
        info["unpacked_size"] = struct.unpack_from("<I", data_seg, 11)[0]
    return info


# ---------------------------------------------------------------------------
# Decompressor  (XPFX.S  LBCC subroutine, direct translation)
# ---------------------------------------------------------------------------

def _sx16(v: int) -> int:
    """Sign-extend 16-bit to Python int."""
    return v if v < 0x8000 else v - 0x10000


def _decompress(bitstream: bytes, d4: int) -> bytearray:
    """LZSS decompressor from XPFX LBCC.

    d4  = number of bytes to output (archive_output_size).
    Returns 4078-byte prefill + d4 decompressed bytes.
    """
    out = bytearray(b"\x20" * RING_PREFILL)   # ring prefill
    d5  = RING_PREFILL - 1                     # ring position counter (0x0FED)
    src = 0
    d6  = 0
    d7  = -1                                   # bit counter; -1 = need new control byte

    while d4 > 0 and src < len(bitstream):
        if d7 < 0:
            d6 = bitstream[src]; src += 1; d7 = 7
        bit = d6 & 1; d6 >>= 1; d7 -= 1

        if bit:
            # Literal byte
            out.append(bitstream[src]); src += 1
            d5 += 1; d4 -= 1
        else:
            # Back reference: 2 input bytes consumed, peek 1 extra (not consumed)
            if src + 1 >= len(bitstream):
                break
            b0 = bitstream[src]
            b1 = bitstream[src + 1]
            b3 = bitstream[src + 3] if src + 3 < len(bitstream) else 0

            # Decode ring position (movep.w 1(a4); lsr.w #4; move.b (a4)+)
            d0  = ((b1 << 8) | b3) >> 4
            d0  = (d0 & 0xFF00) | (b0 & 0xFF)   # replace low byte with b0
            d0  = (d0 - d5) & 0xFFFF
            d0  = (-_sx16(d0)) & 0xFFFF
            d0 &= 0x0FFF
            d0  = (-_sx16(d0)) & 0xFFFF
            pos  = len(out) + _sx16(d0) - 1

            length = (b1 & 0x0F) + MIN_MATCH    # and.b (a4)+; addq #2
            src += 2

            for _ in range(length):
                if d4 <= 0:
                    break
                byte = out[pos] if 0 <= pos < len(out) else 0x20
                out.append(byte); pos += 1
                d5 += 1; d4 -= 1

    if d4 != 0:
        raise ValueError(
            f"Decompressor finished with d4={d4} (expected 0); "
            "compressed data may be truncated or format not recognised"
        )
    return out


# ---------------------------------------------------------------------------
# Main unpack logic
# ---------------------------------------------------------------------------

def unpack_pfx(packed: bytes) -> bytes:
    """Decompress a PFX-packed TOS executable.

    Returns the raw original TOS file bytes (header + text + data + reloc).
    """
    info = identify_pfx(packed)
    if "lz5_start" in info:
        raw = _decompress(packed[info["lz5_start"]:info["lz5_start"] + info["lz5_csize"]], info["unpacked_size"])
        tos = bytes(raw[RING_PREFILL:RING_PREFILL + info["unpacked_size"]])
        if tos[:2] != b"\x60\x1a":
            raise ValueError("Decompressed content does not start with $601A")
        return tos
    text_len = info["stub_size"]
    data_len  = struct.unpack_from(">I", packed, 6)[0]
    data_seg  = packed[28 + text_len:28 + text_len + data_len]

    # LHarc block header is at data_seg[0]:
    #   data_seg[0]      = header_size_byte  (varies: 22 for no filename, more with name)
    #   data_seg[2..6]   = "-lz5-"
    #   data_seg[11..14] = archive_output_size (LE) = bytes to decompress
    header_size         = data_seg[0]
    archive_output_size = struct.unpack_from("<I", data_seg, 11)[0]

    # Bitstream: stub does  moveq #2,d0; add.b (a4),d0; adda d0,a4
    # i.e. a4 advances by  header_size + 2
    bitstream_start = header_size + 2
    if bitstream_start >= len(data_seg):
        raise ValueError("Bitstream start is past end of data segment")
    bitstream = data_seg[bitstream_start:]

    raw = _decompress(bitstream, archive_output_size)

    # Original TOS file starts at raw[RING_PREFILL:]
    tos_file = bytes(raw[RING_PREFILL:RING_PREFILL + archive_output_size])
    if len(tos_file) != archive_output_size:
        raise ValueError(
            f"Expected {archive_output_size} bytes of TOS content, "
            f"got {len(tos_file)}"
        )
    # Sanity check: should start with $601A
    if tos_file[:2] != b"\x60\x1a":
        raise ValueError(
            f"Decompressed content does not start with $601A "
            f"(got {tos_file[:2].hex()}); decompression may be wrong"
        )
    return tos_file


def _detect(data: bytes):
    try:
        i = identify_pfx(data)
    except Exception:
        return None
    i["summary"] = f"PFX {i['version']}"
    i.setdefault("unpacked_size", i.get("unpacked_size") or i.get("unpacked_len") or i.get("u_file_size"))
    return i


FORMAT = Format(
    name='PFX',
    description='PFX / PFXPAK (Fritze, Quester)',
    detect=_detect,
    unpack=lambda data, info: unpack_pfx(data),
    status='verified',
    notes='1.13P and 2.1P',
    priority=20,
)
