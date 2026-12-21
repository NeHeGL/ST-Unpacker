"""Rob Northen Compression, method 1 ("RNC\\x01", 18-byte header) -- format plugin.

Header (big-endian):  "RNC" 01 | unpacked_len(4) | packed_len(4) | unpacked_crc(2) |
packed_crc(2) | leeway(1) | chunks(1).  The stream is 16-bit little-endian words read
LSB first, with raw (literal) bytes interleaved straight from the byte stream.
Each chunk carries three canonical Huffman tables (literals, distances, lengths) and
a sub-chunk count; a chunk is a literal run, then (distance, length) matches each
followed by another literal run.

Literal bytes are XOR-ed with the low byte of a 16-bit key that rotates right by one
bit after every non-empty literal run ("encrypted" RNC).  The key is not stored in
the file: games pass their own (Pushover $1984, others 0 or $04D2).  It is recovered
by trying the known keys, then by solving for it from the header's CRC.

Verified against Pushover's own 68000 depacker (run in an emulator while developing)
and against the header CRC of every sample.
"""

from __future__ import annotations

import struct

from core import Format

MAGIC = b"RNC\x01"
KNOWN_KEYS = (0x1984, 0x0000, 0x04D2)


def _crc_table() -> list[int]:
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ 0xA001 if c & 1 else c >> 1
        t.append(c)
    return t


_T = _crc_table()


def crc16(data) -> int:
    crc = 0
    for b in data:
        crc = (crc >> 8) ^ _T[(crc ^ b) & 0xFF]
    return crc


class _Bits:
    """LSB-first bits from little-endian words; words are loaded only when needed."""
    __slots__ = ("d", "p", "content", "n")

    def __init__(self, d: bytes, p: int):
        self.d, self.p, self.content, self.n = d, p, 0, 0

    def byte(self) -> int:
        v = self.d[self.p]
        self.p += 1
        return v

    def bits(self, count: int) -> int:
        ret = pos = 0
        while count:
            if not self.n:
                self.content = self.d[self.p] | (self.d[self.p + 1] << 8)
                self.p += 2
                self.n = 16
            m = min(count, self.n)
            ret |= (self.content & ((1 << m) - 1)) << pos
            self.content >>= m
            self.n -= m
            count -= m
            pos += m
        return ret


def _table(r: _Bits):
    n = r.bits(5)
    if not n:
        return None
    lens = [r.bits(4) for _ in range(n)]
    used = [x for x in lens if x]
    if not used:
        raise ValueError("RNC: empty Huffman table")
    mx, mn = max(used), min(used)
    codes, code = {}, 0
    for depth in range(mn, mx + 1):
        for i, ln in enumerate(lens):
            if ln == depth:
                codes[(depth, code >> (mx - depth))] = i
                code += 1 << (mx - depth)
    return codes


def _symbol(r: _Bits, table) -> int:
    if table is None:
        raise ValueError("RNC: symbol needed from an empty table")
    code = 0
    for ln in range(1, 17):
        code = (code << 1) | r.bits(1)
        i = table.get((ln, code))
        if i is not None:
            return i if i < 2 else (1 << (i - 1)) | r.bits(i - 1)
    raise ValueError("RNC: bad Huffman code; data is corrupt or not standard RNC1")


def _decode(data: bytes, ulen: int, key: int | None, prov: list | None = None) -> bytearray:
    """key=None decodes without the XOR (and records, in prov, which literal run
    every output byte came from)."""
    d = data + bytes(8)                    # the original tolerates a read past the end
    r = _Bits(d, 18)
    r.bits(2)
    out = bytearray()
    run = 0

    def literals():
        nonlocal run, key
        n = _symbol(r, lit) if lit else 0
        if len(out) + n > ulen + 0x10000:
            raise ValueError("RNC: output overrun; data is corrupt")
        if key is None:
            for _ in range(n):
                out.append(r.byte())
                prov.append(run)
        else:
            kb = key & 0xFF
            for _ in range(n):
                out.append(r.byte() ^ kb)
        if n:
            run += 1
            if key is not None:
                key = ((key >> 1) | ((key & 1) << 15)) & 0xFFFF

    while len(out) < ulen:
        lit, dist, ln = _table(r), _table(r), _table(r)
        count = r.bits(16)
        for _ in range(1, count):
            literals()
            pos = _symbol(r, dist) + 1
            length = _symbol(r, ln) + 2
            if pos > len(out) or len(out) + length > ulen + 0x10000:
                raise ValueError("RNC: match out of range; data is corrupt")
            for _ in range(length):
                out.append(out[-pos])
                if prov is not None:
                    prov.append(prov[-pos])
        literals()
    return out


def _solve_key(base: bytes, prov: list, runs: int, target: int) -> int | None:
    """crc16 is linear, so crc(base ^ mask(key)) == stored  <=>  crc(mask) == crc(base) ^ stored.
    Per-run impulse responses let every 16-bit key be tested in `runs` XORs."""
    n = len(base)
    imp = [_T[1 << b] for b in range(8)]
    V = [[0] * 8 for _ in range(runs)]
    for i in range(n - 1, -1, -1):
        row = V[prov[i]]
        for b in range(8):
            row[b] ^= imp[b]
            v = imp[b]
            imp[b] = (v >> 8) ^ _T[v & 0xFF]
    W = []
    for r in range(runs):
        w = [0] * 256
        for x in range(1, 256):
            w[x] = w[x & (x - 1)] ^ V[r][(x & -x).bit_length() - 1]
        W.append(w)
    goal = crc16(base) ^ target
    for key in range(65536):
        k, acc = key, 0
        for r in range(runs):
            acc ^= W[r][k & 0xFF]
            k = (k >> 1) | ((k & 1) << 15)
        if acc == goal:
            return key
    return None


def _detect(data: bytes):
    if data[:4] != MAGIC or len(data) < 19:
        return None
    ulen, plen, ucrc, pcrc, leeway, chunks = struct.unpack_from(">IIHHBB", data, 4)
    if not ulen or plen + 18 > len(data):
        return None
    return {"summary": "RNC method 1", "unpacked_size": ulen, "packed_len": plen,
            "chunks": chunks, "unpacked_crc": ucrc,
            "packed_crc_ok": crc16(data[18:18 + plen]) == pcrc}


def _unpack(data: bytes, info: dict) -> bytes:
    ulen, want = info["unpacked_size"], info["unpacked_crc"]
    for key in KNOWN_KEYS:
        try:
            out = _decode(data, ulen, key)
        except (ValueError, IndexError):
            continue
        if len(out) >= ulen and crc16(out[:ulen]) == want:
            return bytes(out[:ulen])
    prov: list = []
    try:
        base = _decode(data, ulen, None, prov)
    except (ValueError, IndexError) as exc:
        raise ValueError(f"RNC data does not decode as standard method 1 ({exc})")
    if len(base) < ulen:
        raise ValueError("RNC data ended early")
    base = bytes(base[:ulen])
    key = _solve_key(base, prov[:ulen], (max(prov) + 1) if prov else 0, want)
    if key is None:
        raise ValueError("RNC: no key makes the CRC match; file may be damaged")
    # apply the recovered key through a normal decode (simplest and exact)
    return bytes(_decode(data, ulen, key)[:ulen])


FORMAT = Format(
    name="RNC",
    description="Rob Northen Compression, method 1",
    detect=_detect,
    unpack=_unpack,
    status="verified",
    notes="XOR key recovered from the header CRC; method 2 and the 12-byte 'old' layout not supported",
    priority=60,
)
