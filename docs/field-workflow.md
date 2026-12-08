<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/prowl-logo-dark.svg">
  <img src="brand/prowl-logo.svg" alt="PROWL" width="200">
</picture>

# Field workflow: what a capture session must contain

This page is for the operator who drove the route. It says what a session folder has to hold before
PROWL can place anything on a map, why the GPS track is a separate file, and what a folder that is
missing something looks like once it is inside PROWL.

Sibling pages: the [user guide](user-guide.md) (how positions and tiers look in the app) and the
[HTTP API reference](api.md) (the POST /ingest entry covers uploads).

## PROWL reads, it does not capture

PROWL analyses a folder after the drive. It never talks to a wireless card and it does not start
airodump-ng or `gpspipe`. The reference fixture the project was built against came from a separate
collector, `wardrive-startup v2.1`; any collector that writes the files below works the same way.

Provisioning the reference fixture for development stays in the README: see
[Fixtures](../README.md#fixtures).

## Why the GPS track must be independent

airodump-ng can write its own latitude and longitude, taken from gpsd. Those coordinates drift: they
lag the true position and are not a trustworthy record of where the car was. PROWL therefore never
uses them. Every sighting is positioned from a separate track recorded with `gpspipe -w`, running
alongside the capture.

- A sighting is joined to the nearest track fix, and only if that fix is within 2.0 seconds of it.
- A sighting with no fix that close is not given a guessed position by the engine; it starts with no
  position.
- A later pass may interpolate across a short, straight gap in the track. Those positions are
  flagged as estimates, with their tier and an error radius, never presented as measured. The
  [user guide](user-guide.md) shows how the tiers look.
- airodump's own latitude and longitude are read from the log file and then ignored.

If the track is missing, nothing can be positioned from it. That is the single most damaging thing
that can go wrong with a drive, so check for it before you leave the vehicle.

## What a session folder contains

All files share one session name, written `<name>` below. The stamp `YYYYmmdd-HHMMSS` is the moment
the collector started.

| File | Pattern on disk | What PROWL reads from it |
| ---- | --------------- | ------------------------ |
| Metadata | `<name>-YYYYmmdd-HHMMSS.meta` | `key=value` lines: `collector`, `host`, `kernel`, `interface`, `driver`, `band`, `dwell_ms`, `start`, `end`, `airodump_restarts`, `watchdog_events`, and `session_id` when present (it becomes the session key; otherwise the name is used). |
| Manifest | `<name>-<stamp>.sha256` | Lines of `<sha256>  <filename>`. It lists the increment files, using the dot variants of two names (see below), and never lists itself. |
| GPS track | `<name>-<stamp>.gpsjson` | The independent `gpspipe -w` output. Only `TPV` lines count, and only those with fix mode 2 or higher, a latitude, a longitude and an ISO time ending in `Z` (UTC). |
| Capture | `<name>-01.cap` to `<name>-99.cap` | Its size only. A very small `.cap` marks the increment a stub (below). |
| AP and client table | `<name>-NN.csv` | airodump's CSV: the access point section, then the station section. Times are local. |
| Sightings | `<name>-NN_log.csv` | One row per sighting, with a local time. airodump's own coordinates are read but never used for position. |
| Kismet export | `<name>-NN_kismet.netxml` | Registered and hashed; also feeds the beacon-timing side table. |
| GPS file | `<name>-NN.gps` | Registered and hashed only. |

Each `NN` is a two-digit increment number. airodump restarts (a watchdog, a card reset) start a new
increment, so a long drive normally holds several.

## Both filename variants

airodump writes `_log.csv` and `_kismet.netxml` (underscore). The collector's manifest lists the same
two files as `.log.csv` and `.kismet.netxml` (dot). A session may arrive with either spelling of the
log and netxml files (a copy made from the manifest's names often uses the dot spelling). PROWL
ingests either the same way on the command line, the folder route and upload, and records the files
under the underscore spelling; they still verify against the dot entries in the manifest. A session
that carries both spellings of one increment's file is refused before anything is written:

> `increment <rk> carries both <rk><dot> and <rk><under>; keep the one the collector wrote and remove the other`

Here `<dot>` is `.log.csv` or `.kismet.netxml` and `<under>` is its underscore spelling.

This is the "both filename variants" guardrail, and it is why a hand check with `shasum` shows two expected failures; see
[What a bad session looks like](#what-a-bad-session-looks-like).

## Stub increments

A `.cap` smaller than `CAP_STUB_BYTES` bytes (100, in `engine/ingest.py`) marks its increment as a
stub: the card was up but wrote essentially nothing. PROWL records the run as a stub and skips that
increment's CSV and log, so a stub contributes no networks and no sightings.

## Times: local CSV versus UTC track

The CSV and log files carry local wall-clock times. The GPS track is in UTC. To join them PROWL has to
convert the local times to UTC.

The collector names the `.meta` file with the local start time and writes `start=` in UTC. PROWL takes
the difference between the two, rounded to 15 minutes, as the capture's UTC offset. It converts every
CSV and log time with that offset and stores it as the session's `tz_offset_min`. A capture taken in
winter (UTC-5) or anywhere else joins the track the same way as one taken in summer.

When the offset cannot be read (no `.meta`, no `start=`, or a stamp and `start=` that disagree by more
than a minute) PROWL uses UTC-4 and says so with a data-quality warning. The CLI prints it on stderr
(so `--strict` exits 1), `POST /ingest` returns it in `warnings` at tier 1, and the server also logs it:

> `could not read the capture's UTC offset from`

followed by the session name, the reason, and the note that CSV times were read as UTC-4. In that case a
capture taken at another offset will not join the track. Fix the `.meta` and re-ingest with `--replace`.

## Known limits

An ESSID that contains a comma corrupts its own row in the sightings log, because the engine splits
each log line from the right. This is part of the open todo "Treat ESSID as untrusted at every
boundary".

## Uploading a folder

The web app can take a session by upload as well as by folder path. See the POST /ingest entry in the
[HTTP API reference](api.md#post-ingest) for the request itself. The upload route is stricter than the folder route:

- Only these names are accepted: the session files with suffixes `.meta`, `.sha256`, `.gpsjson` and `.kismet` (a native Kismet
  capture, exact suffix), and the increment files with suffixes `.cap`, `.csv`, `.gps`, `_log.csv`, `.log.csv`,
  `_kismet.netxml` and `.kismet.netxml`.
- Every name must start with `<name>-`, the session name.
- A `-journal`, `-wal` or `-shm` file beside a `.kismet` is refused, and a `.kismet` that is not an SQLite
  database is refused before anything is staged. A detected Kismet capture is ingested. One that is still
  being written, is damaged or is missing its device tables is refused, and nothing is written.
- The number of files is capped, and the cap is derived from the allowlist (4 session files plus 7
  suffixes across at most 99 increments), so it moves if the allowlist does.
- An upload uses the default interpolation thresholds and cannot replace a session that is already
  ingested. To replace, use the command line with `--replace`.

The upload screen also warns before sending; see below.

## What a bad session looks like

Three things go wrong most often. For each: what happened, what you see in PROWL, and how to check
by hand. In every case the session still lands in the database, because that is how a bad capture
stays diagnosable. A plain `prowl ingest` exits 0 and prints the warning; add `--strict` and any
warning makes it exit 1 (`EXIT_DATA_QUALITY`).

### No GPS track

What happened: there is no `.gpsjson` for the session, or no usable TPV line in it, so there is
nothing to position from.

What you see:

- The command line prints this warning:

> `no GPS track ingested -- nothing can be positioned from the track`

- The session card shows `no GPS track` with the crossed-circle glyph where the percent located would
  be, never `0%`.
- The map shows this heading:

> `No GPS track was recorded for this session`

- When you pick files to upload without a `.gpsjson`, the pre-check shows this heading and a
  paragraph beginning "No .gpsjson was selected.":

> `This may not be a complete session`

By hand: `ls <folder>/*.gpsjson`. If nothing is listed, the track was never written to this folder.

### Integrity mismatch

What happened: a file's SHA-256 does not match the value in the `.sha256` manifest, so it changed
after the collector wrote the manifest (a bad copy, a truncated transfer).

What you see:

- The command line prints this warning, with `<n>` the number of files:

> `<n> file(s) failed integrity verification`

- The report's files line carries the count: `files: <n> verified <n> mismatch <n>`.
- The session card badge reads `k/n verified` with a cross when some files failed to verify. The
  denominator counts only files the manifest listed.
- `7/7 verified · 1 not listed` (a warning mark) means every listed file verified but one file in the
  folder is not in the manifest. The manifest does not list itself, so one not-listed file is the
  normal case.
- `no manifest` means the folder has no `.sha256`, so nothing could be verified. That is a property of
  the capture, not a failure.

By hand, from inside the folder:

    cd <folder> && shasum -a 256 -c <name>-<stamp>.sha256

Expect exactly two `FAILED open or read` lines: the manifest lists `<name>-NN.log.csv` and
`<name>-NN.kismet.netxml`, while airodump wrote `<name>-NN_log.csv` and `<name>-NN_kismet.netxml`.
`shasum` looks for the dot names and cannot open them. PROWL itself verifies the underscore files
against those dot entries and reports them as verified, so those two lines are not corruption. Any
other `FAILED` line is.

### Stub increments

What happened: one or more increments have a `.cap` below `CAP_STUB_BYTES`, so their CSV and log were
skipped (see Stub increments above).

What you see: the report's runs line shows the stub count, as `runs: <n> stub: <n>`. When every
increment is a stub, the command line also prints:

> `every run is a stub .cap -- no capture data was read`

By hand: `ls -l <folder>/*.cap`. A stub is a `.cap` of under 100 bytes beside its larger siblings.

### Not a session at all

Two more messages mean the folder is not what you think it is.

- With a name given by `--name` but nothing in the folder matching it, the command line prints:

> `no session files matched in this folder -- check the folder path and --name; nothing from this capture was read`

- With no `--name` and no stamped `.meta` file in the folder, ingest stops with an error:

> `no <name>-YYYYmmdd-HHMMSS.meta found in '<folder>'; pass --name to name the session explicitly`

Check the folder path first, then the spelling of `--name`. If the folder holds more than one session,
ingest also stops and asks you to choose one with `--name`.
