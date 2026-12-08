# PROWL brand assets

This directory holds the PROWL brand SVGs. They are the repository's source of truth for the brand.

## The files

| File | What it is |
|------|------------|
| `prowl-logo.svg` | Full logo, light variant |
| `prowl-logo-dark.svg` | Full logo, dark variant |
| `prowl-logo-descriptor.svg` | Logo with descriptor line, light variant |
| `prowl-logo-descriptor-dark.svg` | Logo with descriptor line, dark variant |
| `prowl-mark.svg` | The mark alone, light variant |
| `prowl-mark-dark.svg` | The mark alone, dark variant |
| `prowl-favicon.svg` | Favicon, light variant |
| `prowl-favicon-dark.svg` | Favicon, dark variant |

Where they are used:

- The descriptor lockup sits at the top of `README.md`.
- The plain logo sits at the top of each docs page.
- `frontend/src/components/Wordmark.tsx` copies the geometry of `prowl-logo.svg`.
- `frontend/public/favicon.svg` is derived from `prowl-favicon.svg`.
- The app icon is built from `prowl-mark-dark.svg` (`scripts/build_app.sh`).

## Provenance

These began as byte copies of the 8 Logos assets in the PROWL design-system artifact, id 68EBfYrvGqb7PbcWC7sN7V.
`SHA256SUMS` in this directory pins their bytes, and `tests/test_brand_sources.py` enforces it.

## The P reshape (quick 261012-0tv)

At the operator's decision (todo 2026-10-11, Option 1) the P's geometry was reshaped so the bowl
closes at 55% of cap height (was 73%). That covers the 60 trail fixes, the track path, the sighting
point, the error ring, the hollow airodump point and the favicon P. The operator approved the
rendered shape on 2026-10-12. `scripts/build_brand_mark.py` generates this geometry and
`tests/test_brand_sources.py` ties the files to it. Everything else remains the artifact export.

## Don't redraw

Don't redraw. `build_logo.py`, the script that generated these, is lost, so these files are the source.
Do not edit, re-export or optimise them. Apart from the P geometry above, a change comes from a new artifact export, copied
byte-for-byte, with `SHA256SUMS` and the test's pin dict updated together.

## Favicon divergence

`frontend/public/favicon.svg` is `prowl-favicon.svg` plus exactly three insertions:

1. one `<style>` line that switches to the dark look under `prefers-color-scheme: dark`,
2. one background `<rect class="bg">`, hidden in light mode,
3. ` class="p"` on the P path.

Removing them reproduces `prowl-favicon.svg` byte-for-byte. `tests/test_brand_favicon.py` checks this.

## The descriptor

The text in the descriptor lockups is live SVG `<text>` in a monospace stack with `textLength`. It is
used only in README and docs, never in the app, which bundles its two font families locally. The separator character in
that text is U+00B7. It is not typed anywhere in this README.
