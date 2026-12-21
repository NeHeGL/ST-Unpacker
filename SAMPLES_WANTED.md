# Sample files wanted

ST Unpacker was written from the original depackers and checked against them on every real file we had.
Anything below could not be checked, or could not be done, because there was no real packed file to try.
If you can find an example (any size, a few KB is fine), a copy of it is the most useful thing there is.

A scan of the whole Atari hard drive (76,430 files) found 1,435 files this program recognises. These are the gaps.

## Formats with no sample at all (not supported yet)

| Format | What to look for |
|---|---|
| **Automation Packer 2.31 / 2.4 / 2.51** | files or programs packed with the older Automation versions (5.01 is done) |
| **Automation 5.01 "chunked"** | `AU5!` files made in the multi-chunk mode |
| **JAM Packer** | JAM 2.4 / 3.0, the "Ice" and "V2" modes of 4.0, and archives that hold several `LZH!` blocks (e.g. `HOD` in the Holocaust game); single-block 4.0 files and self-extracting programs work |
| **Speed Packer v2** | files starting `SP20` |
| **Sentry data files** | plain (not self-extracting) files that end `Snt2`; self-extracting Sentry programs work |
| **Pawn (Ivory Dragon) packer** | files ending `PAWN` |
| **STCS, CHFI, IMP!** | any file packed with these (TXIC turned out to be the Jek coder and works) |
| **Pack-Ice 1.13** | the old version whose marker is at the *end* of the file |
| **Power Packer 3.0 / 4.0** | files starting `PP30` / `PP40` |
| **RNC "old" layout, RNC method 2** | RNC files with a 12-byte header, or `RNC` followed by 02 |

## Formats that work, but with a part nobody has seen

| Format | The gap |
|---|---|
| **Atomik 3.1** | only self-extracting programs (3 of them) have been seen; a plain `ATOM` data file in the 3.1 layout has not |
| **Power Packer 2.0** | the only samples are game archives with several blocks; a plain single `PP20` file has never been tried |
| **Speed Packer v3** | one rare mode (first stream byte not zero) has no sample |
| **Pompey Pirates Packer** | works on 11 real programs and 2 data files (v1.9 and an older bit layout); `AUTO_PAK.PRG` (from the MUG UK sources) uses an older stub layout that does not decode yet, so more old-version files would help |
| **Jek Packer** | only the `JEK!` picture files (11, all checksum-clean) have been seen; the older 1.x versions and Jek programs have not |
| **Vice (Vic2 variant)** | the 4-byte-header `Vice` form; every real file is `Vic2` |
| **Turbo Packer, Gremlin Packer** | Turbo works on 205 files and Gremlin on 18, all data files; a packed *program* from either has not been seen (the Gremlin files may also be only the tail of a larger container) |
| **PhotoChrome .PCS (compressed)** | the 262 `.PCH` files on the drive are the uncompressed form (same `$0140 $00C8` header); no compressed one has been seen, so no decoder was added |
| **Pack-Fire** | the plain `Fire` data-file header (v1.01) has no sample; v2 has just one |
| **UPX** | method NRV2D is not implemented and has no sample; LZMA works (one sample, `upx.ttp`), and more LZMA files would help |
| **Packed programs** | self-extracting programs from Automation, Speed Packer and the older JAM versions have not been seen; Ice, PFX, Pack-Fire, UPX, Sentry, Atomik and JAM 4.0 programs are handled |

## Files on the drive that fail

These are recognised as packed but do not decode. They are worth a look by someone who knows the game or tool.

| File | What happens |
|---|---|
| `GFAGAMES\stf35\...\GFADRAFT\DRAFTDXF.PRG` | a Pack-Ice program; neither this program nor the original Multi-Depacker routines decode it |
| `[HD]\UV\UTOPOS\UUTOPOS\TRACK12.DAT` | Pack-Ice data; same result |
| `[HD]\D\DOODLEB\FILES\DBD`, `[HD]\R\RODLAND\FILES\RLD` | RNC game archives (116 and 157 chunks); do not decode as standard RNC |
| `[HD]\T\TURRIC2\FILES\TDA`, `[HD]\T\TURRICAN\FILES\TUR` | Power Packer game archives; blocks are mixed with other data |
| `[HD]\E\EXTERM2\FILES\E.ST`, `[HD]\O\ONSLAUG\FILES\ONI` | Pack-Fire game archives |

Most of these are game data bundles holding several packed pieces, which one-block unpacking cannot open.

## Where to send them

See the note at the bottom of the **Supported formats** window.
