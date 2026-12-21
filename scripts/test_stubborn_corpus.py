"""Quick check of the nine unique stubborn paths from CORPUS_STATUS.md."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core import default_registry  # noqa: E402

PATHS = [
    r"E:\Emulation\Atari_Hard_Drive\GFAGAMES\stf35\disks\stf35a.msa\GFADRAFT\DRAFTDXF.PRG",
    r"E:\Emulation\Atari_Hard_Drive\GFA_CODE\MUG UK\pvk2src\AUTO_PAK.PRG",
    r"E:\Emulation\Atari_Hard_Drive\[HD]\UV\UTOPOS\UUTOPOS\TRACK12.DAT",
    r"E:\Emulation\Atari_Hard_Drive\[HD]\D\DOODLEB\FILES\DBD",
    r"E:\Emulation\Atari_Hard_Drive\[HD]\R\RODLAND\FILES\RLD",
    r"E:\Emulation\Atari_Hard_Drive\[HD]\T\TURRIC2\FILES\TDA",
    r"E:\Emulation\Atari_Hard_Drive\[HD]\T\TURRICAN\FILES\TUR",
    r"E:\Emulation\Atari_Hard_Drive\[HD]\E\EXTERM2\FILES\E.ST",
    r"E:\Emulation\Atari_Hard_Drive\[HD]\O\ONSLAUG\FILES\ONI",
]


def ok_prg(data: bytes) -> bool:
    return len(data) >= 28 and data[:2] == b"\x60\x1a" and (
        28 + struct.unpack_from(">I", data, 2)[0] + struct.unpack_from(">I", data, 6)[0] <= len(data)
    )


def main() -> int:
    reg = default_registry()
    fails = 0
    for p in PATHS:
        data = Path(p).read_bytes()
        hit = reg.identify(data)[0]
        try:
            res = reg.unpack(data)
            if res.error:
                raise ValueError(res.error)
            good = ok_prg(res.data) if res.data[:2] == b"\x60\x1a" else bool(res.data)
            tag = "OK" if good else "odd"
        except Exception as exc:
            tag = "FAIL"
            fails += 1
            print(f"{tag}\t{hit.fmt.name}\t{Path(p).name}\t{exc}")
            continue
        print(f"{tag}\t{hit.fmt.name}\t{Path(p).name}\t{len(res.data)} bytes")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())