"""Plugin engine for the Atari Unpacker.

A format is one module in ``formats/`` that exposes a ``FORMAT`` object (or
a ``FORMATS`` list).  Nothing in this file or in the UI knows about any
particular packer: adding a format means adding a file, nothing else.

A format needs only:

    FORMAT = Format(
        name="UPX",                       # shown in the UI
        description="UPX (Atari TOS)",
        status="verified",                # verified | partial | untested
        detect=detect,                    # bytes -> dict | None
        unpack=unpack,                    # (bytes, info) -> bytes
    )

``detect`` returns None when the file is not this format, otherwise a dict
of facts to show the user (any keys; ``summary`` is the one-line version,
``unpacked_size`` is used for the size readout when known).  ``unpack``
returns the original file and raises ValueError with a readable message on
failure.  Both must be safe to call on arbitrary bytes.
"""

from __future__ import annotations

import importlib
import pkgutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

MAX_PASSES = 8          # a packed file can itself be packed; stop runaway loops


@dataclass(frozen=True)
class Format:
    name: str
    description: str
    detect: Callable[[bytes], "dict | None"]
    unpack: Callable[[bytes, dict], bytes]
    status: str = "verified"            # verified | partial | untested
    notes: str = ""
    priority: int = 50                  # lower is checked first


@dataclass
class Detection:
    fmt: Format
    info: dict

    @property
    def summary(self) -> str:
        return self.info.get("summary", self.fmt.name)


@dataclass
class Step:
    """One unpack pass: what was found and what it produced."""
    detection: Detection
    size_in: int
    size_out: int


@dataclass
class Result:
    data: bytes
    steps: list[Step] = field(default_factory=list)
    error: str = ""

    @property
    def packed(self) -> bool:
        return bool(self.steps)


class Registry:
    def __init__(self) -> None:
        self.formats: list[Format] = []
        self.load_errors: list[str] = []

    def add(self, fmt: Format) -> None:
        self.formats.append(fmt)
        self.formats.sort(key=lambda f: (f.priority, f.name))

    def load_plugins(self) -> "Registry":
        """Import every module in formats/; a broken plugin is reported, never fatal.
        Works from source and inside a PyInstaller build (the package path is a virtual folder there)."""
        try:
            pkg = importlib.import_module("formats")
            names = [m.name for m in pkgutil.iter_modules(pkg.__path__)]
        except Exception as exc:                  # noqa: BLE001
            self.load_errors.append(f"formats: {exc}")
            return self
        for name in names:
            if name.startswith("_"):
                continue
            try:
                m = importlib.import_module(f"formats.{name}")
                found = getattr(m, "FORMATS", None) or [getattr(m, "FORMAT")]
                for f in found:
                    self.add(f)
            except Exception as exc:              # noqa: BLE001 - plugin isolation
                self.load_errors.append(f"{name}: {exc}")
        return self

    # -- detection / unpacking ------------------------------------------

    def identify(self, data: bytes) -> list[Detection]:
        hits = []
        for f in self.formats:
            try:
                info = f.detect(data)
            except Exception:                 # noqa: BLE001 - never crash on a bad file
                info = None
            if info:
                hits.append(Detection(f, info))
        return hits

    def unpack(self, data: bytes, on_step: "Callable[[Step], None] | None" = None) -> Result:
        """Unpack until nothing recognises the result (handles nested packing)."""
        res = Result(data)
        for _ in range(MAX_PASSES):
            hits = self.identify(res.data)
            if not hits:
                break
            for det in hits:                  # first format that unpacks cleanly wins
                try:
                    out = det.fmt.unpack(res.data, det.info)
                except Exception as exc:      # noqa: BLE001
                    res.error = f"{det.fmt.name}: {exc}"
                    continue
                step = Step(det, len(res.data), len(out))
                res.steps.append(step)
                res.data = out
                res.error = ""
                if on_step:
                    on_step(step)
                break
            else:
                break                         # every candidate failed
        return res


def default_registry() -> Registry:
    return Registry().load_plugins()
