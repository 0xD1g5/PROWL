# Mockup manifest

These are the Phase 28 approved mockups that the Phase 29 build verifies against. Every image shows
only the invented drive set drawn for the design work, never a real capture. Every PNG was exported
at 2x its artboard size, and its metadata chunks are stripped by `scripts/strip_png_metadata.py`, so
only the drawing chunks (IHDR, PLTE, tRNS, IDAT, IEND) and the colour chunks sRGB, gAMA and cHRM can
remain; the stripper refuses a file with a non-sRGB ICC profile or a colour chunk of the wrong
length (sRGB 1 byte, gAMA 4 bytes, cHRM 32 bytes). The committed PNGs hold only IHDR, IDAT and
IEND: they carry no colour profile, so viewers draw them as sRGB.
`tests/test_design_mockups.py` checks this manifest against the files on disk: one row per PNG, both
themes for every screen, a phone row for every responsive screen, all nine foundations artboards,
every DES-02 state shown, exact 2x pixel sizes, allowlisted, correctly sized
chunks and the total below. The artboard sources are not committed.

Canvas: artifact, id GGZdQo5qJdCMLq9BHm5teX

Total: 17211882 bytes in 36 PNGs

| File | Screen | Theme | Artboard | DES-02 states | Approved |
|---|---|---|---|---|---|
| foundations-grounds-both.png | foundations | both | 1440x1600 | none | 2026-10-30 |
| foundations-accent-type-light.png | foundations | light | 1440x2400 | none | 2026-10-30 |
| foundations-accent-type-dark.png | foundations | dark | 1440x2400 | none | 2026-10-30 |
| foundations-chips-markers-light.png | foundations | light | 1440x2140 | native tier | 2026-10-30 |
| foundations-chips-markers-dark.png | foundations | dark | 1440x2140 | native tier | 2026-10-30 |
| foundations-header-light.png | foundations | light | 1440x420 | none | 2026-10-30 |
| foundations-header-dark.png | foundations | dark | 1440x420 | none | 2026-10-30 |
| foundations-header-light-phone.png | foundations | light | 390x844 | none | 2026-10-30 |
| foundations-header-dark-phone.png | foundations | dark | 390x844 | none | 2026-10-30 |
| session-list-light.png | session list | light | 1440x1412 | collector badge, remainder counts, cross-check readout, alerts, n/a field states | 2026-10-30 |
| session-list-dark.png | session list | dark | 1440x1412 | collector badge, remainder counts, cross-check readout, alerts, n/a field states | 2026-10-30 |
| session-list-light-phone.png | session list | light | 390x844 | collector badge, n/a field states | 2026-10-30 |
| network-table-light.png | network table | light | 1440x2012 | native tier, PMF, mobile flag, n/a field states | 2026-10-30 |
| network-table-dark.png | network table | dark | 1440x2012 | native tier, PMF, mobile flag, n/a field states | 2026-10-30 |
| network-table-light-phone.png | network table | light | 390x844 | none | 2026-10-30 |
| route-map-light.png | route map | light | 1440x1400 | native tier, cross-check readout, mobile flag, PMF | 2026-10-30 |
| route-map-dark.png | route map | dark | 1440x1400 | native tier, cross-check readout, mobile flag, PMF | 2026-10-30 |
| route-map-light-phone.png | route map | light | 390x844 | native tier | 2026-10-30 |
| posture-light.png | posture | light | 1440x3892 | PMF, n/a field states | 2026-10-30 |
| posture-dark.png | posture | dark | 1440x3892 | PMF, n/a field states | 2026-10-30 |
| posture-light-phone.png | posture | light | 390x844 | PMF | 2026-10-30 |
| query-builder-light.png | query builder | light | 1440x1792 | mobile flag, PMF | 2026-10-30 |
| query-builder-dark.png | query builder | dark | 1440x1792 | mobile flag, PMF | 2026-10-30 |
| query-builder-light-phone.png | query builder | light | 390x844 | mobile flag | 2026-10-30 |
| reports-light.png | reports | light | 1440x1338 | alerts, remainder counts | 2026-10-30 |
| reports-dark.png | reports | dark | 1440x1338 | alerts, remainder counts | 2026-10-30 |
| reports-light-phone.png | reports | light | 390x844 | none | 2026-10-30 |
| comparison-table-light.png | comparison table | light | 1440x2260 | mobile flag, PMF, n/a field states | 2026-10-30 |
| comparison-table-dark.png | comparison table | dark | 1440x2260 | mobile flag, PMF, n/a field states | 2026-10-30 |
| comparison-table-light-phone.png | comparison table | light | 390x844 | none | 2026-10-30 |
| comparison-map-light.png | comparison map | light | 1440x2232 | native tier | 2026-10-30 |
| comparison-map-dark.png | comparison map | dark | 1440x2232 | native tier | 2026-10-30 |
| comparison-map-light-phone.png | comparison map | light | 390x844 | none | 2026-10-30 |
| security-changes-light.png | security changes | light | 1440x1196 | none | 2026-10-30 |
| security-changes-dark.png | security changes | dark | 1440x1196 | none | 2026-10-30 |
| security-changes-light-phone.png | security changes | light | 390x844 | none | 2026-10-30 |
