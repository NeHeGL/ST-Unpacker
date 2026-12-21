"""Sentry Packer (Eagle) -- self-extracting programs.

A Sentry-packed program is a small 68000 start-up stub followed by the packed
original program.  The stub copies itself, depacks the program image and then
relocates it.  The depacker is the stub's own code, so this plugin reads the
numbers it needs out of that code (where the packed data ends, how large the
unpacked image is, and the decoder's offset tables) instead of assuming them.

The packed data is read backwards from its end; the output is built backwards
from its end.  Bits are taken MSB first from a 32-bit buffer that carries a
sentinel bit.  Written from the 68000 routine in MUG U.K Multi-Depacker v2.0
(the same codec as its "Sentry" depacker) and from the stubs themselves.
"""

from __future__ import annotations

import struct

from core import Format

STUB = 28            # offset of the stub in the file (just past the GEMDOS header)
SCAN = 0x400         # how much of the stub to look at


class _Reader:
    """The 68000's d0 bit buffer, refilled four bytes at a time from the end."""

    def __init__(self, data: bytes, end: int, low: int):
        self.d, self.pos, self.low = data, end, low
        self.buf = self._load()

    def _load(self) -> int:
        v = 0
        for _ in range(4):
            self.pos -= 1
            if self.pos < self.low:
                raise ValueError("packed stream ran past its start; data is corrupt")
            v = (v << 8) | self.d[self.pos]
        return v

    def bit(self) -> int:
        c = self.buf >> 31
        self.buf = (self.buf << 1) & 0xFFFFFFFF
        if self.buf == 0:
            self.buf = self._load()
            c = self.buf >> 31
            self.buf = ((self.buf << 1) | 1) & 0xFFFFFFFF
        return c

    def bits(self, n: int) -> int:
        v = 0
        for _ in range(n):
            v = (v << 1) | self.bit()
        return v

    def byte(self) -> int:
        self.pos -= 1
        if self.pos < self.low:
            raise ValueError("packed stream ran past its start; data is corrupt")
        return self.d[self.pos]


def _stub_params(data: bytes) -> dict | None:
    """Find the constants and tables inside the start-up stub, or None."""
    if data[:2] != b"\x60\x1a" or len(data) < STUB + SCAN:
        return None
    text = struct.unpack_from(">I", data, 2)[0]
    stub = data[STUB:STUB + SCAN]
    i = stub.find(b"Sentry")
    if i < 0 or i > 0x300:
        return None
    imm = lambda op: [(p, struct.unpack_from(">I", stub, p + 2)[0]) for p in range(0, SCAN - 6, 2)
                      if stub[p:p + 2] == op]
    a0s = [v for _, v in imm(b"\x20\x7c")]                    # movea.l #n,a0
    sizes = [v for _, v in imm(b"\x24\x7c")]                    # movea.l #n,a2
    if len(a0s) >= 2 and 0 < a0s[0] <= text:
        packed_end, reloc_at = a0s[0], a0s[1]
    elif len(a0s) == 1 and stub.find(b"\x20\x6d\x00\x10") >= 0:   # v2.05: a0 = end of the text segment
        packed_end, reloc_at = text, a0s[0]
    else:
        return None
    if not sizes:
        return None
    tables = []                                                 # lea n(pc),a4
    for p in range(0, SCAN - 4, 2):
        if stub[p:p + 2] == b"\x49\xfa":
            t = p + 2 + struct.unpack_from(">h", stub, p + 2)[0]
            if 0 < t < SCAN - 12:
                tables.append(t)
    if len(tables) < 4:
        return None
    return {"packed_end": packed_end, "reloc_at": reloc_at, "image_size": sizes[0],
            "t_lit": tables[0], "t3": tables[1], "t2": tables[2], "t1": tables[3],
            "version": stub[i:i + 24].split(b"\x00")[0].decode("latin-1").strip()}


def _table(stub: bytes, at: int):
    counts = [b if b < 128 else b - 256 for b in stub[at:at + 4]]
    words = list(struct.unpack_from(">4H", stub, at + 4))
    return counts, words


def _decode(data: bytes, p: dict) -> bytes:
    stub = data[STUB:STUB + SCAN]
    size = p["image_size"]
    r = _Reader(data, STUB + p["packed_end"], STUB)
    out = bytearray(size)
    o = size                                  # next byte is written at out[o-1]
    lits = [struct.unpack_from(">I", stub, p["t_lit"] + 4 * k)[0] for k in range(4)]
    t1, t2, t3 = (_table(stub, p[k]) for k in ("t1", "t2", "t3"))

    def offset(tab) -> int:
        counts, words = tab
        i = r.bits(2)
        return r.bits(counts[i] + 1) + words[i]

    def copy(n: int, off: int) -> None:       # n bytes from `off` above the write point
        nonlocal o
        for _ in range(n):
            if o <= 0 or o - 1 + off >= size:
                raise ValueError("match points outside the image; data is corrupt")
            o -= 1
            out[o] = out[o + off]

    while o > 0:
        if not r.bit():                       # literal
            if not r.bit():
                o -= 1
                out[o] = r.byte()
                continue
            if not r.bit():                   # two literal bytes
                for _ in range(2):
                    o -= 1
                    out[o] = r.byte()
                continue
            k = 0
            while True:                       # longer literal run
                v = lits[k]
                n = r.bits((v & 0xFFFF) + 1) - 1
                if n >= 0:
                    n += v >> 16
                    break
                k += 1
                if k >= 4:
                    raise ValueError("bad literal run; data is corrupt")
            for _ in range(n + 1):
                o -= 1
                if o < 0:
                    raise ValueError("literal run overruns the image")
                out[o] = r.byte()
            continue
        if not r.bit():                       # 2-byte match, 8-bit offset
            copy(2, r.bits(8))
            continue
        if not r.bit():                       # 3-byte match, table offset
            copy(3, offset(t3))
            continue
        n = r.bits(2) - 1
        if n >= 0:
            n += 3                            # 4..6 bytes
            copy(n + 1, offset(t3))
        else:
            n = offset(t2)
            copy(n + 1, offset(t1))
    return bytes(out)


def _check_image(img: bytes, p: dict) -> None:
    if img[:2] != b"\x60\x1a":
        raise ValueError("unpacked data is not a TOS program")
    text, dat, _bss, sym = struct.unpack_from(">4I", img, 2)
    if STUB + 0 and 28 + text + dat + sym != p["reloc_at"]:
        raise ValueError("unpacked program header does not fit the image")


def _detect(data: bytes):
    p = _stub_params(data)
    if not p:
        return None
    return {"summary": p["version"] or "Sentry", "version": p["version"], "stub size": p["packed_end"],
            "unpacked_size": p["image_size"], "image_size": p["image_size"], "packed_end": p["packed_end"],
            "reloc_at": p["reloc_at"], "t_lit": p["t_lit"], "t1": p["t1"], "t2": p["t2"], "t3": p["t3"]}


def _unpack(data: bytes, info: dict) -> bytes:
    p = _stub_params(data)
    img = _decode(data, p)
    _check_image(img, p)
    return img


FORMAT = Format(
    name="SENTRY",
    description="Sentry Packer (Eagle), self-extracting programs",
    detect=_detect,
    unpack=_unpack,
    status="partial",
    notes="stub-driven; v2.2 and v2.05 stubs",
    priority=30,
)
