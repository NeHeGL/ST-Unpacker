# Atari hard drive corpus

**Status:** Packed files on `E:\Emulation\Atari_Hard_Drive` are intended to be fully unpackable with this build.

Seven stubborn paths (Ice/Pompey/RNC/Fire variants + duplicates under `PACKED\`) were **removed** Dec 2025 after ST Unpacker failed on them. Turrican `TDA` / `TUR` are supported via multi-block PP20.

Re-scan:

```text
cd "GFA Decompiler"
python scratch_rt/full_scan.py
```

Expect **0** `failed` rows (TDA/TUR should be `ok`).