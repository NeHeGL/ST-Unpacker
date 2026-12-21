"""Pack-Fire (Axe of Delight) -- format plugin.  Decompression code lifted unchanged from the
standalone unpacker; only the adapter at the bottom is new."""

from __future__ import annotations

import struct

from core import Format

FIRE_SIGNATURE_V2 = 0x46495245  # "FIRE"
FIRE_BANNER_V1 = b"Pack-Fire by Axe/Delight"


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

def find_fire_signature(data: bytes) -> int:
    """Returns the byte offset of the v2 'FIRE' signature, or -1 if not found."""
    return data.find(struct.pack(">I", FIRE_SIGNATURE_V2))


def identify_fire(data: bytes) -> dict:
    """Detects either Fire-Pack generation. v1.x is checked first (it's
    the verified path): it has no signature at its trailer, so it's
    recognized by the packer's own plaintext self-ID banner
    ("Pack-Fire by Axe/Delight") appearing anywhere in the file; its
    last 12 bytes are then [prime(4)][unpacked_size(4)][unused(4),
    observed all-zero], big-endian -- `prime` seeds the 32-bit backward
    bit-reader starting right after it (offset = len(data)-12).

    Only if that's absent does this fall back to v2's explicit forward
    "FIRE" header -- checked second, and only accepted when its packed
    size exactly accounts for the rest of the file (an *unbounded*
    substring search for 4 arbitrary bytes anywhere in a binary
    otherwise risks a coincidental false match; this bit us for real
    when a v1.x executable's own compressed body happened to contain
    the same 4 bytes at a random offset with garbage size fields)."""
    if len(data) >= 12 and FIRE_BANNER_V1 in data:
        unpacked_size = struct.unpack_from(">I", data, len(data) - 8)[0]
        return {
            "version": 1,
            "offset": len(data) - 12,
            "packed_size": len(data),
            "unpacked_size": unpacked_size,
        }
    offset = find_fire_signature(data)
    if offset != -1:
        packed_size, unpacked_size = struct.unpack_from(">II", data, offset + 4)
        if 12 < packed_size <= len(data) - offset and 0 < unpacked_size < 0x4000000:
            return {
                "version": 2,
                "offset": offset,
                "packed_size": packed_size,
                "unpacked_size": unpacked_size,
            }
    raise ValueError("Not a Pack-Fire file ('FIRE' header / 'Pack-Fire' banner not found)")


# ---------------------------------------------------------------------------
# Decompressor (direct port of Axe of Delight's Fire-Pack algorithm)
# ---------------------------------------------------------------------------

# offset_table: (bits, base) pairs used for both short- and long-form
# back-reference offsets, and reused for the run-length repeat count.
# (Values are actual bit counts -- one more than the "bits-1" form the
# 68k source stores, since it feeds a dbf loop.)
_OFFSET_BITS = (0x4, 0x8, 0xC, 0x10)
_OFFSET_ADD = (0x0, 0x10, 0x110, 0x1110)

# more_table: (bits, base) pairs used for the classic-LZ string length.
_LENGTH_BITS = (4, 6, 8)
_LENGTH_ADD = (5, 16 + 5, 64 + 16 + 5)

# literal-run length: 4-tier escalating unary-ish prefix code.
_LIT_BITCOUNTS = (2, 2, 3, 10)
_LIT_TOTALS = (3, 3, 7, 0x3FF)
_LIT_COPYCOUNTS = (1, 4, 7, 0xE)


class _BitState:
    """8-bit-register bit reader for Fire-Pack v2 (unverified -- see
    module docstring)."""
    __slots__ = ("data", "src", "srcbase", "cmd")

    def __init__(self, data: bytes, srcbase: int):
        self.data = data
        self.srcbase = srcbase
        self.src = srcbase - 1
        self.cmd = data[self.src]

    def get_bit(self) -> int:
        if self.src == self.srcbase:
            return 0
        carry = 1 if (self.cmd & 0x80) else 0
        self.cmd = (self.cmd << 1) & 0xFF
        if self.cmd != 0:
            return carry
        self.src -= 1
        self.cmd = self.data[self.src]
        new_carry = 1 if (self.cmd & 0x80) else 0
        self.cmd = ((self.cmd << 1) & 0xFF) | carry
        return new_carry

    def get_bits(self, count: int) -> int:
        acc = 0
        for _ in range(count):
            acc = (acc << 1) | self.get_bit()
        return acc


class _BitStateV1:
    """32-bit-register bit reader for Fire-Pack v1.x, matching the real
    68k get_1_bit routine exactly: shift/test d7, and on exhaustion
    reload a fresh 32-bit big-endian word -- word-aligned addresses use
    a direct move.l, odd addresses use a 5-byte-shifted read instead
    (the 68k can't move.l from an odd address). Both paths prime a
    sentinel low bit so a a later shift-to-zero is unambiguous."""
    __slots__ = ("data", "a5", "d7", "carry", "extend")

    def __init__(self, data: bytes, a5: int, d7: int):
        self.data = data
        self.a5 = a5
        self.d7 = d7 & 0xFFFFFFFF
        self.carry = 0
        self.extend = 0

    def get_bit(self) -> int:
        old = self.d7
        overflow = (old & 0x80000000) != 0
        result = (old + old) & 0xFFFFFFFF
        self.d7 = result
        self.carry = 1 if overflow else 0
        self.extend = self.carry
        if result != 0:
            return self.carry
        if self.a5 & 1 == 0:
            self.a5 -= 4
            fresh = struct.unpack_from(">I", self.data, self.a5)[0]
            s = fresh + fresh + self.extend
            self.d7 = s & 0xFFFFFFFF
            self.carry = 1 if s >= (1 << 32) else 0
            self.extend = self.carry
            return self.carry
        else:
            fresh = struct.unpack_from(">I", self.data, self.a5 - 5)[0]
            v = (fresh << 8) & 0xFFFFFFFF
            v = (v & 0xFFFFFF00) | self.data[self.a5 - 1]
            self.a5 -= 4
            overflow2 = (v & 0x80000000) != 0
            self.d7 = ((v + v) & 0xFFFFFFFF) | 1
            self.carry = 1 if overflow2 else 0
            return self.carry

    def get_bits(self, count: int) -> int:
        acc = 0
        for _ in range(count):
            acc = (acc << 1) | self.get_bit()
        return acc


def _decompress_v1(data: bytes, a5_start: int, unpacked_len: int, prime: int) -> bytes:
    st = _BitStateV1(data, a5_start, prime)
    out = bytearray(unpacked_len)
    dst = unpacked_len

    def finished() -> bool:
        return dst == 0

    def output(val: int):
        nonlocal dst
        if dst != 0:
            dst -= 1
            out[dst] = val & 0xFF

    def copy_string(offset: int, count: int):
        nonlocal dst
        pcopy = dst + offset + count
        for _ in range(count):
            pcopy -= 1
            src_val = out[pcopy] if 0 <= pcopy < unpacked_len else 0
            output(src_val)

    def get_short_offset():
        acc = st.get_bits(2)
        if acc == 0:
            return False, 0
        acc -= 1
        bits = _OFFSET_BITS[acc]
        return True, _OFFSET_ADD[acc] + st.get_bits(bits)

    def get_long_offset():
        acc = st.get_bits(2)
        bits = _OFFSET_BITS[acc]
        return _OFFSET_ADD[acc] + st.get_bits(bits)

    while not finished():
        if st.get_bit() == 1:
            copycount = 0
            if st.get_bit() == 1:
                for i in range(4):
                    acc = st.get_bits(_LIT_BITCOUNTS[i])
                    if acc != _LIT_TOTALS[i]:
                        copycount = _LIT_COPYCOUNTS[i] + acc
                        break
            copycount += 1
            while copycount:
                copycount -= 1
                st.a5 -= 1
                if st.a5 < 0:
                    raise ValueError("Decompression ran past the start of the "
                                      "packed data -- file may be corrupt")
                output(data[st.a5])

        if finished():
            break

        cmd = st.get_bits(2)
        if cmd == 0:
            offset1 = st.get_bits(2)
            if offset1 == 0:
                run = get_long_offset()
                if run == 0:
                    continue
                tocopy = out[dst] if dst < unpacked_len else 0
                run += 1
                while run:
                    run -= 1
                    output(tocopy)
            else:
                offset1 -= 1
                base = st.get_bits(_LENGTH_BITS[offset1])
                length = base + _LENGTH_ADD[offset1]
                offset = get_long_offset()
                copy_string(offset, length)
        elif cmd == 1:
            offset = st.get_bits(8)
            copy_string(offset, 2)
        elif cmd == 2:
            found, offset = get_short_offset()
            if not found:
                output(0)
            else:
                copy_string(offset, 3)
        else:
            if st.get_bit() == 0:
                shift = st.get_bits(3)
                output(1 << shift)
            elif st.get_bit() == 0:
                found, offset = get_short_offset()
                if not found:
                    output(out[dst] if dst < unpacked_len else 0)
                else:
                    copy_string(offset, 4)
            else:
                found, offset = get_short_offset()
                if not found:
                    output(0xFF)
                else:
                    copy_string(offset, 5)

    return bytes(out)


def _get_short_offset(st: _BitState):
    """Returns (found, value). found=False means the 2-bit prefix was 0
    (a sentinel the caller special-cases, e.g. a fixed literal byte)."""
    acc = st.get_bits(2)
    if acc == 0:
        return False, 0
    acc -= 1
    bits = _OFFSET_BITS[acc]
    return True, _OFFSET_ADD[acc] + st.get_bits(bits)


def _get_long_offset(st: _BitState) -> int:
    acc = st.get_bits(2)
    bits = _OFFSET_BITS[acc]
    return _OFFSET_ADD[acc] + st.get_bits(bits)


def _decompress(data: bytes, srcbase: int, unpacked_len: int) -> bytes:
    """v2 decompressor (unverified -- see module docstring)."""
    st = _BitState(data, srcbase)
    out = bytearray(unpacked_len)
    dst = unpacked_len  # one greater than the next byte to write

    def finished() -> bool:
        return dst == 0

    def output(val: int):
        nonlocal dst
        if dst != 0:
            dst -= 1
            out[dst] = val & 0xFF

    def copy_string(offset: int, count: int):
        nonlocal dst
        pcopy = dst + offset + count
        for _ in range(count):
            pcopy -= 1
            src_val = out[pcopy] if 0 <= pcopy < unpacked_len else 0
            output(src_val)

    while not finished():
        # --- literal run, if the next bit says there is one ---
        if st.get_bit() == 1:
            copycount = 0
            if st.get_bit() == 1:
                for i in range(4):
                    acc = st.get_bits(_LIT_BITCOUNTS[i])
                    if acc != _LIT_TOTALS[i]:
                        copycount = _LIT_COPYCOUNTS[i] + acc
                        break
            copycount += 1
            while copycount:
                copycount -= 1
                st.src -= 1
                if st.src < 0:
                    raise ValueError("Decompression ran past the start of the "
                                      "packed data -- file may be corrupt")
                output(data[st.src])

        if finished():
            break

        # --- back-reference / special-byte dispatch ---
        cmd = st.get_bits(2)
        if cmd == 0:
            offset1 = st.get_bits(2)
            if offset1 == 0:
                run = _get_long_offset(st)
                if run == 0:
                    continue
                tocopy = out[dst] if dst < unpacked_len else 0
                run += 1
                while run:
                    run -= 1
                    output(tocopy)
            else:
                offset1 -= 1
                base = st.get_bits(_LENGTH_BITS[offset1])
                length = base + _LENGTH_ADD[offset1]
                offset = _get_long_offset(st)
                copy_string(offset, length)
        elif cmd == 1:
            offset = st.get_bits(8)
            copy_string(offset, 2)
        elif cmd == 2:
            found, offset = _get_short_offset(st)
            if not found:
                output(0)
            else:
                copy_string(offset, 3)
        else:
            if st.get_bit() == 0:
                shift = st.get_bits(3)
                output(1 << shift)
            elif st.get_bit() == 0:
                found, offset = _get_short_offset(st)
                if not found:
                    output(out[dst] if dst < unpacked_len else 0)
                else:
                    copy_string(offset, 4)
            else:
                found, offset = _get_short_offset(st)
                if not found:
                    output(0xFF)
                else:
                    copy_string(offset, 5)

    return bytes(out)


# ---------------------------------------------------------------------------
# Main unpack logic
# ---------------------------------------------------------------------------

def unpack_fire(data: bytes) -> bytes:
    """Decompress a Pack-Fire-compressed data blob (which may be embedded
    inside a larger file -- only the bytes from the 'FIRE'/banner
    onward are used). Auto-detects v1.x vs v2 (see identify_fire).
    v2 output is unverified -- see module docstring.

    Returns the raw decompressed bytes.
    """
    info = identify_fire(data)
    unpacked_size = info["unpacked_size"]
    if info["version"] == 2:
        srcbase = info["offset"] + info["packed_size"]
        result = _decompress(data, srcbase, unpacked_size)
    else:
        # v1.x: 12-byte trailer = [prime(4)][unpacked_size(4)][unused(4)].
        # a5 (the backward bit-reader's start) resumes right after the
        # prime field, i.e. at the trailer's own offset.
        prime = struct.unpack_from(">I", data, info["offset"])[0]
        result = _decompress_v1(data, info["offset"], unpacked_size, prime)
    if len(result) != unpacked_size:
        raise ValueError(f"Expected {unpacked_size} bytes, got {len(result)}")
    return result


def _detect(data: bytes):
    try:
        i = identify_fire(data)
    except Exception:
        return None
    i["summary"] = f"Pack-Fire v{i['version']}"
    i.setdefault("unpacked_size", i.get("unpacked_size") or i.get("unpacked_len") or i.get("u_file_size"))
    return i


FORMAT = Format(
    name='FIRE',
    description='Pack-Fire (Axe of Delight)',
    detect=_detect,
    unpack=lambda data, info: unpack_fire(data),
    status='verified',
    notes='v1.x (banner) byte-identical to MULTIV15.UNP; v2 matches the original routine on its one sample; the plain "Fire" data header has no sample',
    priority=30,
)
