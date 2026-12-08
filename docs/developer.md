<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/prowl-logo-dark.svg">
  <img src="brand/prowl-logo.svg" alt="PROWL" width="200">
</picture>

# PROWL developer guide

This page is for someone changing PROWL. It names the layers, the engine stages, the guardrails and
the test that enforces each, the interpolation gate, how to run the suite, and where a Kismet
collector would plug in. Every endpoint is in [api.md](api.md); operating the application is in
[user-guide.md](user-guide.md).

## Architecture

The code is three layers, and each one only calls downward.

| Layer | Where | Rule |
| ----- | ----- | ---- |
| Engine | `engine/` | Frozen. `engine/ingest.py`, `engine/interpolate.py`, `engine/oui.py` and `engine/schema.sql` are byte-pinned by `tests/test_engine_frozen.py`. Wrapped, never edited. |
| CLI and backend | `cli.py`, `prowl_guards.py`, `prowl_beacons.py`, `backend/` | Everything PROWL adds around the engine. |
| Frontend | `frontend/` | React + Vite, Leaflet + markercluster on CARTO Positron tiles, TanStack Table. Talks to the backend over HTTP only. |

**One pipeline.** `prowl ingest` and `POST /ingest` both go through `backend/ingest_service.py`
(which copies the step order of `cli.py::cmd_ingest`) and the shared validation in
`prowl_guards.py`. A guard added in one place therefore covers both entry points. Do not add a
second ingest path.

**Side tables parsed outside `engine/`.** The frozen engine does not know about these:

- Beacon timing: `prowl_beacons.py`, filled during ingest and re-runnable with
  `prowl backfill-beacons`.
- Post-quantum classification: `backend/pqc.py`.
- Geographic attribution (which state a position lies in): `backend/geo.py`, using the bundled
  boundary data in `backend/data/`, built by `scripts/build_state_boundaries.py`.

**The SQLAlchemy models are not a data path.** `backend/models.py` is a test-only mirror of
`engine/schema.sql`, kept honest by `tests/test_models_mirror_schema.py`. The schema file is the
definition of record; the API reads with raw `sqlite3` in `backend/queries.py`. Nothing reads
through the models.

**Demo data.** `scripts/make_demo_session.py` writes two invented session folders (a good drive and
a deliberately bad one) that the real `prowl ingest` accepts. It refuses to write into any tracked
path. It is how the docs and screenshots get data without touching a real capture.

## Engine pipeline stages

`engine/ingest.py::ingest_session` runs these in order, then the interpolation pass runs.

1. **Open and schema.** Connect, execute `schema.sql` (idempotent), load the offline OUI table.
2. **Session row.** Read the `.meta` file and insert the `session` row. A duplicate `session_key`
   fails here, before any file work.
3. **Integrity manifest.** Read the `.sha256` file into a filename-to-hash map.
4. **GPS track.** Load the `.gpsjson` track into `gps_fix` and set `has_track`.
5. **Runs.** Enumerate `-NN.cap` increments; a cap under 100 bytes is a stub (`is_stub=1`).
6. **Source files.** Register every session file and verify it against the manifest (both the
   `_kismet.netxml` / `_log.csv` and the `.kismet.netxml` / `.log.csv` spellings). The engine itself reads only the underscore spelling, so
   the CLI and the server hand it a temporary view of symlinks under underscore names when a session
   arrives dot-named (`cli.engine_view`), and refuse a session holding both spellings of one file.
7. **Per-run CSV.** For each non-stub run, read `ap`, `ap_session`, `client`, `client_session` and
   `probe`. Locally administered (randomized) MACs get a label, not a vendor lookup. Channel -1 or 0
   becomes NULL.
8. **Sightings.** Read each `_log.csv` line and position it from the nearest track fix within 2 s
   (`pos_source='track'`), otherwise leave it unpositioned (`'none'`). Airodump's own coordinates
   are never used.
9. **AP estimate.** Per access point, take the strongest track-positioned sighting
   (`est_method='strongest_sighting'`).
10. **Interpolation pass.** `engine/interpolate.py::interpolate`, below.

## Guardrails and the tests that enforce them

The guardrails are spec section 11. Citations are `tests/<file>.py::<test>`.

| Guardrail | Tests |
| --------- | ----- |
| Track-only positioning | `tests/test_guardrails.py::test_synthetic_positions_come_from_track`, `tests/real/test_ref_drive_regression.py::test_track_positioned`, `tests/real/test_ref_drive_regression.py::test_position_partition` |
| Flagged interpolation | `tests/real/test_ref_drive_regression.py::test_pos_source_domain_and_flagged_interp`, `tests/real/test_ref_drive_regression.py::test_interpolated`, `tests/real/test_ref_drive_regression.py::test_gaps` |
| Both filename variants | `tests/test_guardrails.py::test_both_filename_variants_verified`, `tests/real/test_ref_drive_regression.py::test_files_verified` |
| Stub skip | `tests/test_guardrails.py::test_stub_run_flagged_and_skipped`, `tests/real/test_guardrails_real.py::test_stub_threshold_boundary` |
| No vendor lookup on randomized MACs | `tests/test_guardrails.py::test_randomized_mac_gets_label_not_lookup`, `tests/real/test_guardrails_real.py::test_ref_locally_admin_ap_labelled` |
| Channel -1 becomes NULL | `tests/test_guardrails.py::test_parse_channel_boundaries`, `tests/real/test_guardrails_real.py::test_ref_null_channels` |
| Probes (see below) | `tests/real/test_api_network_detail_real.py::test_absent_reveal_probes_is_redacted`, `tests/real/test_api_network_detail_real.py::test_reveal_probes_never_returns_a_randomized_clients_names`, `tests/test_backend_report_export.py::test_no_report_module_reads_probes`, `tests/real/test_backend_report_export_real.py::test_ref_export_probe_text_is_only_the_provenance_redaction` |
| Local CSV time against UTC track | `tests/real/test_guardrails_real.py::test_local_csv_time_matches_utc_track`, `tests/real/test_guardrails_real.py::test_track_window_boundary_ref`, `tests/test_tz_offset.py`, `tests/real/test_tz_offset_real.py` |
| Engine untouched | `tests/test_engine_frozen.py::test_engine_stage_code_is_frozen`, `tests/test_engine_frozen.py::test_schema_accumulation_contract_is_intact` |

The ref-drive counts in `tests/real/test_ref_drive_regression.py` (for example `test_ap_count` and
`test_sighting_count`) are the regression gate: nothing about positioning is done unless they pass.

**Probes, as they behave now.** The spec originally said probes are redacted by default in the
views. That changed (D-318): the views reveal probed SSIDs by default behind one remembered global
control, but the API withholds them unless `reveal_probes` is sent, exports and reports never carry
them and record the redaction, and a randomized client's probes are always withheld.

## Capture text boundaries

ESSIDs, probed ESSIDs and session names come from radio range and capture files, so they are
untrusted wherever a person reads them. Storage is never altered (D-355): the database holds
what the capture held, and escaping happens only where capture text enters a human-readable
string.

**One vocabulary.** `backend/capture_text.py` (`escape_capture`) writes a control character as a
backslash plus `x` and two hex digits, a format, line-separator, paragraph-separator or lone
surrogate character as a backslash plus `u` and four hex digits, and doubles a literal
backslash. Its TypeScript twin is `frontend/src/format/captureText.ts` (`escapeCapture`,
`escapeCaptureParts`). Both use an explicit range table rather than a runtime category lookup,
because Python and Node ship different Unicode versions; `tests/test_capture_text.py` asserts the
table against `unicodedata`, and `frontend/src/test/capture-escape-golden.json` pins both
languages to the same code points.

**Escape exactly once**, at the point capture text enters a human-readable string. In JSX use
`<CaptureText>` (`frontend/src/components/CaptureText.tsx`); for attributes, options and
composed strings use `escapeCapture`. Do not escape twice and do not escape a value you then
store or compare.

**Messages (D-372).** Guard and CLI error messages escape capture operands with `escape_capture`
inside literal single quotes. `!r` survives only for operands in the non-capture allowlist
`REPR_OPERANDS_ALLOWED` in `tests/test_capture_log_sites.py`.

**Where each boundary is tested.**

- `tests/test_essid_boundaries.py` and `tests/real/test_essid_boundaries_real.py` hold the
  eleven-row inventory of surfaces a hostile name can reach (API, CSV, comparison CSV, report
  HTML, CLI, logs, and so on). The launcher row closes in Phase 16.
- `tests/test_capture_log_sites.py` is the AST census of log, print and report-builder sites.
- `frontend/src/test/captureTextCensus.test.ts` is the frontend census of rendering sites.
- `tests/test_no_live_control_characters.py` fails if any tracked file holds a live control or
  format character.

**Never type a hostile character.** Tools have turned typed escape text into live code points.
Build hostile characters with `chr()` in Python and `String.fromCodePoint` in TypeScript, and
name them as U+XXXX in docs. Plant hostile fixtures by rule, never by value, and never plant
`Station MAC`, a carriage return, a leading-space quoted cell, or a payload that starts with the
text of a backslash followed by `x00`; those break the airodump parser rather than the boundary
under test.

**Accepted residual.** `python -m engine.ingest` prints the session name raw. The engine is
frozen, so this stays; use the CLI (`cli.py`) for escaped output.

**Out of scope.** Hangul filler characters (category Lo) render blank and are not escaped.

## The interpolation gate

`engine/interpolate.py` upgrades unpositioned sightings that fall inside a gap in the GPS track. A
gap is two consecutive fixes more than 3 s apart. A gap is used only if all three tests pass, checked
in this order:

| Order | Test | Flag | Default | Counted as |
| ----- | ---- | ---- | ------- | ---------- |
| 1 | Gap duration at most the limit | `--max-gap S` | 120 s | too-long |
| 2 | Chord distance over gap time at most the limit | `--max-implied-mph MPH` | 90 mph | gps-jump |
| 3 | Path length over the preceding gap-length window divided by chord at most the limit | `--straight R` | 1.6 | too-twisty |

Both endpoints of a gap are real track fixes by construction, so nothing is extrapolated past the
ends of the track. Upgraded rows get `pos_source='interp'` and `pos_err_m = max(15, chord/2)`
metres, so the UI can draw them as estimates. Access point estimates prefer track sightings over
interpolated ones, then the strongest power: `est_method` is `strongest_sighting` or
`strongest_interp`. The pass is database-wide, not per session: it processes every session with a
track and its totals cover the whole database.

## Running the engine directly

From the repo root, with the session folder provisioned out of band:

    .venv/bin/python -m engine.ingest <db> <folder> <name>
    .venv/bin/python -m engine.interpolate <db> [--max-gap S] [--max-implied-mph N] [--straight R]

These are diagnostic entry points. The module form refuses a glob metacharacter in the folder or
name, and applies the finite-and-positive rule to the three thresholds, but it does not reconcile
the identity a folder declares against the name you pass. For a folder you did not author, use
`prowl ingest`, which also runs the interpolation pass for you. The CLI additionally floors
`--straight` at 1.0; the module form does not.

## Running the tests

    make setup    # needs python3.14 on PATH; creates .venv, installs .[dev], installs the hook
    make test     # the whole suite from .venv
    make test-timing  # the real three-drive timing arm, alone
    make lint     # ruff check; the three validated engine files are excluded by pyproject
    make hooks    # install the pre-push guard
    make help     # list the targets

`make setup` requires `python3.14` on `PATH`. The system interpreter must not be used.

## Fixtures and the private tests

Real captures hold live BSSIDs, client MAC addresses and a real GPS track, so they never go on a code
host. The maintainer's private repository keeps them in a gitignored `fixtures/` directory, and keeps the
tests that read them in `tests/real/`. The public export leaves `tests/real/` out (D-715), so a clone of
the published repository has neither, and its `make test` runs on invented data only.

In a clone that does have them, the suite fails without `fixtures/` on purpose: the ref-drive counts are
the regression gate, and a suite that quietly skipped them would hide a positioning regression.
`PROWL_NO_REAL_FIXTURES=1` is the one opt-out. See
[the fixtures section of the README](../README.md#fixtures).

Three gitignored local files carry what must not be committed. Each has a committed example with
invented values; copy the example and edit the copy:

| Local file (gitignored) | Committed example | Read by |
|---|---|---|
| `self_aps.txt` | `self_aps.txt.example` | `cli.load_self_aps`: one network name per line, added to the self-AP allowlist at every ingest |
| `tests/real/drives.local.toml` | `tests/real/drives.local.example.toml` | `tests/real/drives.py`: each real drive's folder, session name, stamp, pinned figures and place words |
| `publish_denylist.local.toml` | `publish_denylist.example.toml` | `scripts/publish_scan.py` and the private censuses under `tests/real/`: strings no tracked file may contain |

A missing `drives.local.toml` fails `require_fixture` naming the path. A missing deny-list fails the
private censuses closed, never open. Never paste a value from these files into a tracked
file, a commit message or a planning record.

`make test-timing` runs `tests/real/test_real_compare_budget.py` on its own, with nothing else
running, because its wall-clock bars only hold standalone. `make test` leaves it out. It needs the
private `tests/real/` directory and the real fixtures, which the public tree does not have, so it
cannot run there.

When you mutate a file to prove a test catches it, set `PYTHONDONTWRITEBYTECODE=1` on the pytest
run, so stale bytecode cannot mask the mutation.

Frontend scripts, from the repo root:

    npm --prefix frontend ci
    npm --prefix frontend run typecheck
    npm --prefix frontend run build
    npm --prefix frontend test -- --run
    npm --prefix frontend run test:tz

Plain `npm --prefix frontend test` is vitest watch mode in a terminal; add `-- --run` for a single
run. There is no frontend lint script. `tests/test_frontend_is_offline.py` scans `frontend/src`, so a
frontend-only change still needs `make test`.

## The Kismet collector

The native Kismet collector is shipped. A Kismet capture is a single `.kismet` file, which is an SQLite
database.

**Do not confuse the two Kismet-named things.** The `*_kismet.netxml` files are airodump's own
`--output-format netxml` output: registered, hash-checked and read for beacon timing. They have nothing to
do with a native `.kismet` capture.

`engine/kismet.py` is staged as a reader and a writer, and a new file does not trip the byte pin, which
covers only the four frozen files.

- `open_readonly` is the one opener of a `.kismet` file.
- `read_capture` validates everything before any database access. It takes a stat before and after the
  read and refuses a file that changed while it was read.
- `write_capture` takes an injected connection and writes in one transaction.
- The side tables are `kismet_schema`, `kismet_capture`, `kismet_type_count` and `kismet_device`.
  `DELETE_ORDER` in `engine/kismet.py` names the ones a replace clears, children first.
- `cli.ingest_kismet_session` is the one owner of the connection. `prowl_collectors.read_kismet` is the one
  converter from the reader's refusals to the caller-facing error.
- It writes the same core tables the airodump path writes (`session` with its own `collector` value, `ap`,
  `ap_session`, `client`, `client_session`, `sighting`, `gps_fix`). Positioning stays track-only; no
  position is silently estimated.
- Positions are native: `pos_source` is `native` and `est_method` is `native_peak`. Never write them as
  `none`, because the interpolation pass would pick them up and overwrite them.
- The shared ingest path (`backend/ingest_service.py` and `cli.py`) selects the collector, so the CLI and
  HTTP stay one pipeline.
- The Kismet route skips the database-wide interpolation pass and the beacon parse. Other sessions are not
  re-walked, and the report says so.
- The SHA pin on `engine/kismet.py` is added after the count gate (plan 23-12), so later edits need an
  approved hash bump.

### PQC for Kismet (Phase 24)

`backend/pqc.py` is unchanged by Phase 23. Kismet's crypt string is stored whole in `privacy_raw`;
`cipher_raw` and `auth_raw` are NULL, because splitting the string would wrongly put about 200 WPA2 access
points in `broken_today`. PQC therefore reads `unknown` for Kismet access points until Phase 24 adds a
Kismet arm. `kismet_device.crypt_bitfield` is stored and is the evidence that arm should read.

| Kismet bit or token | pqc role |
|---|---|
| 0 / `Open` | path `open` (broken_today) |
| WEP bits / `WEP`, `WEP40`, `WEP104` | path `wep` (broken_today) |
| psk 38, psk_ft 40, psk_sha256 42, psk_sha384 56, psk_sha384_ft 55 / `-PSK` | AKM kind `psk` |
| 1x 37, 1x_ft 39, 1x_sha256 41, suiteb 47/48, 1x_ft_sha384 49, EAP methods 58-62 | `public_key`, 802.1X family |
| sae 44, sae_ft 45 / `-SAE` | `public_key`, SAE or FT-SAE (`sae_only`, or `sae_transition` with PSK) |
| owe 54 (the string says `-SAE`) | `public_key`, OWE; only the bitfield can say this |
| fils 50-53 / `-FILS` | `public_key`, FILS |
| tdls 43, ap_peer 46 | `unrecognised` (unknown) |
| wps 57 | not an AKM; ignore |
| pairwise tkip 25 | broken cipher, TKIP |
| pairwise wep40 23, wep104 24 | broken cipher, WEP-40 and WEP-104 |
| pairwise ccmp128 26, gcmp128 28 | 64 bits, CCMP-128 and GCMP-128 |
| pairwise ccmp256 30, gcmp256 29 | 128 bits, CCMP-256 and GCMP-256 |
| pairwise ocb 34 | WRAP (assumed) |
| pairwise bip 27, 31-33; all group bits 7-18 | group and management; ignore for the pairwise decision |
| string-only ciphers | ambiguous: the string merges pairwise and group, so a `TKIP` token cannot prove a pairwise offer; give `unknown` unless TKIP is the only cipher |

Reviewed differences for Phase 24 and 26: OWE is classed `wpa3` on the Kismet route (by bitfield), and the
frozen airodump engine labels SAE-only and OWE networks as transition, because it keys transition on the
privacy tokens and airodump prints `WPA2` for any RSN element. Both tools agree the AKM is SAE only, so
this is a known labelling difference, not a downgrade.

## The push guard

The README describes the guard, [the push guard](../README.md#the-push-guard); this is the working
detail. `scripts/hooks/pre-push` checks the tree of each ref being pushed and refuses it if it holds:

- any path under `fixtures/`;
- any `*.kismet` or `*.pcapng` file, at any depth and in any letter case;
- a MAC-shaped literal, or a coordinate with six or more decimal places or a pair of decimals with a
  negative second number, other than the enumerated documentation values in the hook's allowlist.

It reports `path:line` and never prints a matched value. It cannot see a network name, a place name or
a date, because those have no shape; review is the only control for them. It checks the pushed commit's
tree, not its ancestors.

- Install it with `make hooks`, on every clone: hooks do not travel with a fetch or clone.
  `make setup` runs it.
- Push `main` by name: `git push origin main`.
- Never use `--no-verify`, `--all`, `--tags` or `--mirror`.
- To try the hook without pushing, feed it a ref line on stdin:

      printf 'refs/heads/main %s refs/heads/main %s\n' "$(git rev-parse HEAD)" "$(printf '0%.0s' $(seq 1 40))" | sh scripts/hooks/pre-push; echo "exit=$?"

  Exit 0 means the pushed tree is clean.
- `scripts/publish_scan.py` holds the deny-list matcher the private censuses use; it reads
  `publish_denylist.local.toml`. The hook does not read it.

## Publishing the public tree

The public repository is rebuilt from this one, never edited by hand. `make export-public` makes
its next commit:

    make export-public EXPORT_DIR=../PROWL-public

- **What crosses.** Every path committed at `HEAD` minus the excluded set in
  `scripts/export_public.py` (`.planning/`, `.claude/`, the build spec, `tests/real/`, `fixtures/`,
  `captures/`, databases, undo snapshots, `demo-session/`, `build/`, caches and packaging
  metadata). `scripts/export_public.py --list` prints the set and writes nothing. A modified
  tracked file refuses the export.
- **First export.** `EXPORT_DIR` must not exist. The script creates it outside this repository,
  extracts the tree, scans it, runs `git init -b main` and makes the first commit.
- **Re-export.** On a clone made by an earlier export (no remote, or `origin` at the public
  repository) it removes every tracked path, extracts the new tree, scans it and makes exactly one
  new commit, so deleted files are deleted there too. A clean re-export with nothing changed makes
  no commit.
- **Scan gate.** `scripts/publish_scan.py` runs every arm (deny-list, MAC, coordinate, PNG, path)
  over exactly the paths about to be committed, with `publish_denylist.local.toml` plus the
  entries derived on this machine. Any hit refuses: no commit, and the clone's `HEAD` and tracked
  files are left as they were. The report names locations, never values.
- **Exact-path staging.** The script stages each exported path by name (plus `git add -u` on a
  re-export) and checks that the clone's `git ls-files` equals the export before it commits. It
  never stages the whole work tree, so `.venv/`, `.pytest-tmp/` and `frontend/node_modules` left by
  `make setup` and `make test` in the clone never ship. `publish_scan.py <clone>` scans exactly the
  clone's tracked files, the same set a push sends.
- **Identity.** The commit's author and committer are the GitHub login `0xD1g5` and that account's
  `users.noreply.github.com` address, looked up with `gh api user` and set in the clone's own git
  config. Any other name or email domain is refused. This repository's git config is never
  changed. The commit date is the export time.
- **After the commit** the script runs `make hooks` in the clone, so the exported pre-push guard is
  installed there.
- **Pushing.** The script never adds a remote and never pushes. From the clone, push `main` by name
  only (`git push origin main`), never with `--no-verify`, `--all`, `--tags` or `--mirror`.
- **Visibility.** The repository is created private. The operator flips it to public in the GitHub
  settings.

## Maintaining the docs

The screenshots in `docs/screenshots/` are of the synthetic harbor-loop demo, 15 views in two themes (30
PNGs), and each is recorded in [`docs/screenshots/MANIFEST.md`](screenshots/MANIFEST.md) with its theme,
route, query string, viewport, build, data and the commit it was taken at.

**Regenerate the demo session.** The data is invented, so no real capture ever appears in the docs. The
generator refuses to write into a tracked path; `demo-session/` is gitignored.

```
.venv/bin/python scripts/make_demo_session.py demo-session
```

The generator writes five outputs into `demo-session/`:

- `demo-harbor-loop-airodump/`: drive 1, an airodump-ng session with a GPS track (12 Sep 2026).
- `demo-harbor-loop-kismet/`: drive 2, a synthetic `.kismet` file that the real collector path reads (19 Sep 2026).
- `demo-harbor-loop-broken/`: the deliberately broken drive (no GPS track, one failed checksum), which
  keeps the failed-ingest card on the session list (26 Sep 2026).
- `paired.db`: the schema plus the demo-only allowlist row, for the two harbor drives (the mockup captures).
- `docs.db`: the same empty seed, for the two harbor drives plus the broken drive (the screenshots).

Ingest each drive into the database that holds it. The two harbor drives use the real strict ingest;
the broken drive is ingested without `--strict`:

```
.venv/bin/prowl ingest demo-session/demo-harbor-loop-airodump --db demo-session/paired.db --strict
.venv/bin/prowl ingest demo-session/demo-harbor-loop-kismet --db demo-session/paired.db --strict
.venv/bin/prowl ingest demo-session/demo-harbor-loop-airodump --db demo-session/docs.db --strict
.venv/bin/prowl ingest demo-session/demo-harbor-loop-kismet --db demo-session/docs.db --strict
.venv/bin/prowl ingest demo-session/demo-harbor-loop-broken --db demo-session/docs.db
```

Both seeded databases hold one demo-only allowlist row for the invented self AP, so ingesting into them
flags it; a fresh database would leave it unflagged. The self AP lives only in the broken drive (D-724),
so `paired.db` has no self AP and `docs.db` has exactly one self-AP session. The last ingest warns (no
GPS track, one failed checksum); that is what `demo-harbor-loop-broken` is for.

**Retake screenshots with `make screenshots`.** The tooling is committed, so every shot has one
reproducible provenance: `scripts/screenshots.py` (the orchestrator behind the make target),
`scripts/screenshot_server.py` (the clock-pinning launcher) and `scripts/take_screenshots.mjs` (the
browser driver, which reads the rows of the manifest). It needs Node 22 or later and Google Chrome, and
adds no dependency.

```
npm --prefix frontend run build
make screenshots                                  # every manifest row, into docs/screenshots/
make screenshots ONLY=session-list.png OUT=DIR    # one row, into a scratch directory
node scripts/take_screenshots.mjs --list          # dry run: one line per manifest row
```

What it does, in order: it runs the generator into `demo-session/` and ingests in the order above; it
sets `session.ingested_utc` on `docs.db` to `2026-09-26T15:30:00+00:00`; it refuses a `frontend/dist`
older than any file in `frontend/src`; it gives each server its own copy of `docs.db` (two servers on one
file report "database is locked"), starts the launcher on a free localhost port and checks that the served
`/app/` page names the built `index-*.js`; it creates the saved query and the report through
`POST /saved-queries` and `POST /reports`; it shoots every row; it stops each server by the PID it
recorded; and it runs `scripts/strip_png_metadata.py` on every PNG it wrote, then prints each name with
its new SHA-256 for the manifest. Update the row's SHA-256 cell from that list.

Build notes. Never shoot the dev server. The route map shots need a CARTO key in `frontend/.env.local`;
the two no-tiles shots (`map-no-tiles.png` and `map-no-tiles-dark.png`) need a bundle built with
`VITE_CARTO_API_KEY` empty, which `make screenshots` builds for them and replaces with the keyed build
afterwards. The scripts never print the key and you must not paste it. Each shot gets a fresh Chrome
profile made under the system temporary directory, outside the repository (the driver refuses a
`TMPDIR` inside it), and removed afterwards.

The launcher serves only `demo-session/docs.db` or a `demo-session/docs-<n>.db` copy of it and refuses
any other `--db`; no application, backend or CLI module imports it, and `prowl serve` never loads it.
`tests/test_screenshot_driver.py` pins all three.

**Both themes.** Every view is shot twice. The light shot is `<name>.png` and the dark twin is
`<name>-dark.png`, with the same route, query, viewport and scroll. The driver captures the dark twin with
`prefers-color-scheme: dark` emulation, through the browser's emulation controls, and never by seeding
the stored `prowl.theme` choice: the page must be what a visitor with a dark system setting sees.
Load the page after the emulation is set, so the first paint is already dark. The manifest's Theme
column says which theme each row is.

**Keep the set uniform.** Every shot is exactly 1280x800 (device scale factor 1), except the phone pair,
`route-map-phone.png` and `route-map-phone-dark.png`, at 375x667. Measure the page's scroll height first;
where content the guide describes falls below the fold, take a second shot named `<name>-lower.png`
(`<name>-lower-dark.png` in dark), scrolled to it, and record the scroll in its manifest row. Every date
and time must read the harbor-loop dates (drive 1 on 12 Sep 2026, drive 2 on 19 Sep 2026, the broken drive
on 26 Sep 2026, and the stored times on 26 Sep 2026):

- The driver sets the browser time zone to `Etc/GMT+4` (the demo's UTC-4 offset) through the browser's
  emulation controls, so local display does not depend on the machine.
- The ingest time of the three sessions is pinned on the scratch `docs.db` by `make screenshots`: it sets
  `session.ingested_utc` (text, the shape the engine writes) to `2026-09-26T15:30:00+00:00`.
- The launcher pins the clock: it replaces `backend.report_export._utc_now` and
  `backend.query_export._utc_now` with a function returning 2026-09-26T15:30:00Z, replaces
  `backend.reports._now` and `backend.saved_queries._now` with one returning that instant as epoch
  seconds, and then calls `cli.main(["serve", ...])`. This pins the report's Computed line, which is read
  from the server clock at request time, and the saved query's and report's stored times, so they need no
  `UPDATE`.

`tests/test_docs_drift.py` checks every manifest row's theme and viewport and each PNG's real pixel size.

**Before committing a PNG.** Add `hide_self=1` wherever the self AP's ESSID could show, so it never
appears. The PNG must carry no text metadata chunks (only IHDR, IDAT, IEND, sRGB, gAMA, pHYs, iCCP,
cHRM). View the image and read it for names: the pre-push hook scans text and cannot see inside
images. Map tiles show the place names of the invented area; check them too.

**What the tests bind.** Each list below is derived from the app at test time, never restated:

- `tests/test_docs_drift.py`: every CLI subcommand and long option is in the user guide; every endpoint has
  exactly one heading in the API reference and every heading is a real endpoint; every router page is in
  the user guide; every linked image exists and is a manifest row, every PNG and manifest row agree (30 rows, a
  light and a dark twin of each view with the same route, query and viewport, one phone shot per theme,
  `map-no-tiles` in both themes built with an empty key), each manifest route is a router route and each
  manifest commit resolves; every relative link and `#anchor`
  resolves; every quoted message in the troubleshooting and field-workflow pages is in the app source;
  and no capture-shaped value (the pre-push hook's own patterns) or self-AP name appears in the docs.
- `tests/test_readme_documents_the_cli.py`: the option floors and the exit-code table in the user guide,
  and the served paths in the API reference.
- `tests/test_map_tile_setup.py`: the map-tile setup the README describes.
- `tests/test_demo_session.py`: the demo generator's output and its refusal to write into a tracked path.

These check that an item is present, not that the prose beside it is right. Prose accuracy is checked by
walking the docs against the running app.

## Environment variables

The configuration table lives in the user guide, one home per fact: see [user-guide.md](user-guide.md#configuration).
