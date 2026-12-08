# PROWL design fonts

This directory holds the two font families the PROWL design mockups use: Instrument Sans for UI text and JetBrains Mono for figures. They are pinned subset copies, and `tests/test_design_fonts.py` enforces the pins.

## The files

| Path | Family | Weight | Bytes |
|------|--------|--------|-------|
| `instrument-sans/instrument-sans-latin-400.woff2` | Instrument Sans | 400 | 16604 |
| `instrument-sans/instrument-sans-latin-600.woff2` | Instrument Sans | 600 | 17272 |
| `instrument-sans/OFL.txt` | Instrument Sans licence (SIL OFL 1.1) | n/a | 4403 |
| `jetbrains-mono/jetbrains-mono-latin-400.woff2` | JetBrains Mono | 400 | 15816 |
| `jetbrains-mono/jetbrains-mono-latin-600.woff2` | JetBrains Mono | 600 | 16136 |
| `jetbrains-mono/OFL.txt` | JetBrains Mono licence (SIL OFL 1.1) | n/a | 4399 |

The four woff2 files total 65828 bytes. `SHA256SUMS` pins all six files.

## Provenance

- Instrument Sans: `google/fonts`, path `ofl/instrumentsans`, at commit `0b58fb370093f9a9f4ff785d94405710b79de67c` (its upstream is `Instrument/instrument-sans`, commit `7fa22308`). The variable TTF `InstrumentSans[wdth,wght].ttf` has SHA256 `b24f1812584816958afcf22e22d08e44318c5e51651e25d2438efdde389b33b1`. `OFL.txt` is the copy from the same commit (SHA256 `9e27a72ed30eb49a08678f6a5d6ed98ec7ba5368f541637ee0683ec9134ef966`).
- JetBrains Mono: `JetBrains/JetBrainsMono`, tag `v2.304`. `fonts/ttf/JetBrainsMono-Regular.ttf` has SHA256 `a0bf60ef0f83c5ed4d7a75d45838548b1f6873372dfac88f71804491898d138f`; `fonts/ttf/JetBrainsMono-SemiBold.ttf` has SHA256 `1b3bfa1ed5665a4ce3f9feb68d2d4e40e70bf8b4b7d9a3edd418f321b4e166a0`. `OFL.txt` is the tag copy (SHA256 `30f0c136e3c88e422d0791acd97238870f9054a9729bc34cf2ff0d4ed8cac4ad`).
- The Regular and SemiBold TTFs in the Obsidian Pro kit were checked byte-equal to the v2.304 upstream files, and their name ID 5 reads "Version 2.304".
- The PROWL design system lives in the artifact, id 68EBfYrvGqb7PbcWC7sN7V.

## How they were built

Tooling ran in a throwaway virtual environment, never the repository one: `fonttools==4.68.0` and `brotli==1.2.1`. The build date is fixed with `SOURCE_DATE_EPOCH=1793232000` (2026-10-29T00:00:00Z), so a rebuild is byte-identical. Two full runs were compared and all four SHA256 values matched.

1. Instrument Sans: `python -m fontTools.varLib.instancer` at `wdth=100 wght=400` and at `wdth=100 wght=600` gives two static fonts.
2. Subsetting: `pyftsubset` (`python -m fontTools.subset`) with `--flavor=woff2` and `--name-IDs=1,2,3,4,5,6`, so name ID 0 (Copyright) is dropped and name IDs 1 to 6 are kept. fontTools also keeps the name IDs other tables point at; in Instrument Sans those are the STAT axis and style names (Width, Weight, Regular or SemiBold, Normal, Italic, Roman) at IDs 268 to 278.
   - Instrument Sans: `--unicodes=U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2190-2199,U+2212,U+2215,U+FEFF,U+FFFD` with `--layout-features=kern,liga,calt,tnum,case`.
   - JetBrains Mono: the same range plus U+2248, U+25C6, U+25B2, U+25BC, U+2713, U+2715, U+2298, U+2205, U+26A0, U+2218, U+0394 and U+00B1, with `--layout-features=kern,tnum,case,zero`.

The JetBrains Mono subset carries the app symbols Instrument Sans lacks. The upstream fonts hold URLs in name ID 0 (Copyright) and in name IDs above 6 (Instrument Sans in 13 and 14, JetBrains Mono in 11 to 14). The subset keeps none of those IDs, so no name record in the four woff2 files holds a URL. `tests/test_design_fonts.py` checks this on the decompressed WOFF2 tables, as ASCII and as UTF-16BE. The two `OFL.txt` files are the licence text, byte-identical to upstream, and they do contain URLs.

The first pinned copy kept name ID 0, so each woff2 carried a GitHub URL in its name table. The rebuild changed only the `name` table and the `head` checksum. The glyph set, the cmap and every other table are byte-identical to that first copy.

## Where they are used

The canvas mockups and the design system artifact were built with the first pinned copy, which has the same glyphs, cmap and outlines; they were not re-uploaded after the rebuild. Phase 29 copies these pinned bytes into `frontend/` by byte copy, with a byte-equality census. They are never fetched at build or run time. The exported HTML report names the families but embeds no font.

## Don't regenerate

Do not re-export or re-subset these files. A change is a new pinned copy, with `SHA256SUMS` and the pin dict in `tests/test_design_fonts.py` updated in the same commit.
