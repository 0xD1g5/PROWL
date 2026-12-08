<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/prowl-logo-dark.svg">
  <img src="brand/prowl-logo.svg" alt="PROWL" width="200">
</picture>

# PROWL user guide

This guide is for the operator who drove the route. PROWL takes a wireless survey session (a set of
airodump-ng increments plus an independent `gpspipe -w` GPS track) and turns it into a queryable,
mapped, vendor-tagged picture of the RF landscape along the drive. It shows three core views: a
session list, a network table and a route map, with PQC posture, query and report pages beside them.

The core value: every network on the map is positioned from the independent GPS track, never from
airodump's own coordinates, and every estimated position is visibly flagged with its tier and error
radius.

Sibling pages: [field workflow](field-workflow.md) (what a session folder must contain),
[troubleshooting](troubleshooting.md) (symptoms and fixes), [developer guide](developer.md) and the
[HTTP API reference](api.md).

## Installing PROWL

Prerequisites: `python3.14` on your PATH and Node with npm. The package itself requires Python 3.11
or newer, but `make setup` provisions a 3.14 virtual environment. Do not use the system interpreter.

From a fresh clone:

    make setup
    npm --prefix frontend ci
    npm --prefix frontend run build

`make setup` creates `.venv` and installs the project, including the `prowl` console script
(`.venv/bin/prowl`). The build writes the bundle to `frontend/dist`.

The map's street tiles need a free CARTO key, set before the build as `VITE_CARTO_API_KEY` in
`frontend/.env.local`. The key setup is described in the README under
[Map tiles](../README.md#map-tiles). Everything except the tiles works offline; without a key the map
still draws the track and every marker on a plain background.

## Serving the app

The frontend is a built bundle, not a dev server. One command serves it beside the API on one port:

    .venv/bin/prowl serve

then open `http://127.0.0.1:8000/app`. `serve` takes no positional argument and five long options:

| Option | Falls back to | What it selects |
|--------|---------------|-----------------|
| `--db` | `$PROWL_DB`, then `./prowl.db` | The database to read. |
| `--host` | default `127.0.0.1` | The interface to bind. |
| `--port` | default `8000` | The TCP port to bind. |
| `--static-dir` | `$PROWL_STATIC_DIR`, then `frontend/dist` in the repository | The built bundle to serve. |
| `--capture-root` | `$PROWL_CAPTURE_ROOT`, then `./captures` | The directory server-side capture folders resolve under. |

A wheel or `pipx` install carries no frontend tree, so there `--static-dir` is the only way to point
the server at a bundle.

**Loopback is the default, on purpose.** `prowl serve` binds `127.0.0.1`. PROWL has no authentication
of any kind (single machine, single user), so the loopback default is the only thing standing between
the app and the network. Binding another interface with `--host` publishes an unauthenticated
read-and-ingest surface, including every capture in the database, to every host that can reach that
interface. Change it only when you mean to. On loopback the server also refuses any request whose
`Host` header is not `127.0.0.1`, `localhost` or `[::1]`, so a web page cannot reach it by pointing
its own domain at 127.0.0.1. Binding another interface turns that check off.

**Writes need a loopback address.** Renaming, deleting, uploading and saving work only when PROWL
is opened at a loopback address (`http://127.0.0.1:<port>/app/` or `localhost`). A server started with
`prowl serve --host <LAN address>` can be read from another machine, but writes from that page are
refused.

If the page says the bundle has not been built, or that there is no frontend bundle directory, see
[troubleshooting](troubleshooting.md). The API keeps serving either way.

`serve` reports failures through the same exit codes as `ingest` (see [Exit codes](#exit-codes)): a
port already in use or a database at an unknown schema revision exits 2.

## The PROWL app

PROWL.app is a small macOS launcher for the local server. It starts `prowl launch` on this checkout,
opens the browser at the app, and stops the server when you quit. It needs no network.

### Building the app

Prerequisites: `make setup`, the frontend build (`npm --prefix frontend ci`, then
`npm --prefix frontend run build`), and the Command Line Tools (`xcode-select --install`).

```
make app
```

The result is `build/app/PROWL.app`, ad-hoc signed and not notarized. Drag it to Applications, and to the
Dock if you want it there. The bundle points at this checkout with absolute paths, so run `make app` again
after moving the checkout. The built app is gitignored.

### First run

An app you built locally opens directly. A copy that came from elsewhere (AirDrop, a download, another Mac)
is quarantined and macOS refuses it. Open System Settings > Privacy & Security, scroll to the message about
PROWL, click "Open Anyway" and confirm. The Control-click > Open bypass no longer works since macOS Sequoia.
Alternatively clear the flag on your own copy:

```
xattr -dr com.apple.quarantine /Applications/PROWL.app
```

These steps are for your own bundle only; do not disable Gatekeeper globally. If the checkout is on an
external volume, macOS may ask once whether PROWL may access files on that volume; allow it. If you denied
it, re-enable PROWL under System Settings > Privacy & Security > Files and Folders. After a rebuild macOS may
ask again. Each launcher dialog is explained in [troubleshooting](troubleshooting.md).

### Which database it opens

In order: the database you picked, the remembered one, then `<repo>/prowl.db` if it is a PROWL database.
A PROWL database opens read-only and contains a session table. The empty `prowl.db` in a fresh clone is
not one, so first run shows "Not a PROWL database" and offers Choose Database.... The app never creates a
database; make one with `prowl ingest --db <path> <folder>`. Your choice is remembered in
`~/Library/Application Support/PROWL/launcher.json`. Uploads land in `<repo>/captures`.

### Menus and quitting

The PROWL menu has About PROWL and Quit PROWL (Cmd-Q). The File menu has Open PROWL in Browser (Cmd-O),
Choose Database..., Show Logs, and the Database: and URL: lines. Clicking the Dock icon, or opening the
app again, reopens the page. Quit stops the server the app started and leaves no listener; if the app is
force-quit, its server stops itself within about a second.

If a PROWL server was already running on the same database (started elsewhere), the app attaches to it and
shows "Server started elsewhere (pid N): Quit leaves it running". Quit then leaves that server alone, and
Choose Database... is refused until you quit that server.

### Port

The URL is always `http://127.0.0.1:<port>/app/`. The port defaults to 8000 and is remembered. When another
program holds it, the dialog offers Use Another Port... with the first free port in 8001-8009. Browser-saved
settings (probe disclosure, columns, map) do not carry over to a new port. There is no other port setting.

### Logs

`~/Library/Logs/PROWL/prowl.log`, rotated at about 1 MB with three backups, with no per-request access
lines. Names are escaped like every other log. `prowl serve` from a terminal keeps its access log. Show Logs
in the File menu opens the folder.

### `prowl launch`

PROWL.app runs `.venv/bin/prowl launch` with absolute paths. From a terminal, `prowl serve` is the usual
command. `launch` binds `127.0.0.1` only, never reads `$PROWL_DB` or the working directory, and takes
four long options:

| Option | Falls back to | What it selects |
|--------|---------------|-----------------|
| `--db` | The remembered database, then `prowl.db` in the repository | The database to open. |
| `--port` | The remembered port, then `8000` | The loopback TCP port (1024 to 65535). |
| `--static-dir` | `frontend/dist` in the repository | The built frontend bundle. |
| `--capture-root` | `captures` in the repository | The folder browser uploads land in. |

It prints one JSON object per line on stdout:

- `ready`: an owned server is up (url, db, port, pid). Emitted only after `/health` reports this process.
- `attached`: a server on the same database was already running and is reused.
- `dialog`: something needs the operator (title, body, buttons, actions).

The exit code is 0 after a normal stop or an attach, and 2 after a dialog. Logs go to
`~/Library/Logs/PROWL/prowl.log`.

## Configuration

| Variable | Default | Purpose |
|----------|---------|---------|
| `PROWL_DB` | `./prowl.db` | Database path when `--db` is not given. |
| `PROWL_CAPTURE_ROOT` | `./captures` (gitignored) | Directory server-side capture folders resolve under, and where uploads are staged. |
| `PROWL_STATIC_DIR` | `frontend/dist` | Built frontend bundle served by `prowl serve`. |
| `PROWL_MAX_REQUEST_BYTES` | 4 GiB | Largest request body the API accepts, in bytes; must be a positive integer. |
| `VITE_CARTO_API_KEY` | none | Build-time CARTO tile key, read from `frontend/.env.local` when you run the frontend build. |

## Where everything is

The header carries four links: `Sessions`, `PQC posture`, `Query` and `Reports`. Every page lives under
the `/app` prefix; the root path `/` and `/app` both lead to the session list, and an unknown path under
`/app` redirects to `/app/sessions`.

| Page | What it shows | Section |
|------|---------------|---------|
| `/app/sessions` | One card per ingested session, and the upload control. | [The session list](#the-session-list) |
| `/app/sessions/:id/networks` | The network table for one session. | [The network table](#the-network-table) |
| `/app/sessions/:id/map` | The route map for one session. | [The route map](#the-route-map) |
| `/app/compare` | One table comparing 2 to 8 drives, keyed by their session keys. | [Comparing drives](#comparing-drives) |
| `/app/compare/map` | The same comparison on one map. | [Comparing drives](#comparing-drives) |
| `/app/pqc` | PQC posture landing, across sessions. | [PQC posture](#pqc-posture) |
| `/app/sessions/:id/pqc` | PQC posture for one session. | [PQC posture](#pqc-posture) |
| `/app/query` | The query builder. | [The query builder](#the-query-builder) |
| `/app/reports` | Saved reports. | [Reports](#reports) |
| `/app/reports/new` | Start a new report. | [Reports](#reports) |
| `/app/reports/:id/edit` | Edit a saved report. | [Reports](#reports) |
| `/app/reports/:id` | Run a saved report. | [Reports](#reports) |
| `/app/networks/:bssid` | The null-BSSID pseudo-AP: why it is not a network, and the stations filed under it. | [The null-BSSID pseudo-AP](#the-null-bssid-pseudo-ap) |

## Ingesting a session with the CLI

One session folder is one ingest:

    .venv/bin/prowl ingest <folder>

The session name is derived from the stamped `<name>-YYYYmmdd-HHMMSS.meta` file in the folder. A
folder with no such file needs `--name`, and a folder holding more than one session needs `--name` to
pick one. Options:

| Option | What it does |
|--------|--------------|
| `--name` | States the session name instead of deriving it from the `.meta` file. |
| `--db` | Chooses the database; see [Where the database lives](#where-the-database-lives). |
| `--replace` | Replaces an existing session with the same key; see [Re-ingesting a session](#re-ingesting-a-session). |
| `--force` | With `--replace`: proceed even when PROWL is serving the same database. Has no effect without `--replace`. |
| `--strict` | Promotes data-quality warnings to exit code 1, so CI and scripts can demand a clean capture. Without it a warned session still exits 0 and the warnings go to stderr. |
| `--no-interpolate` | Ingests and stops: every sighting is positioned from the GPS track alone and no estimated positions are written. |
| `--json` | Prints one JSON object on stdout instead of the human report. |
| `--max-gap` | Gaps longer than this many seconds are never interpolated. |
| `--max-implied-mph` | Chord distance over time above this is a GPS jump, not driving. |
| `--straight` | Pre-gap path length over chord; higher means too twisty to trust. |

The three thresholds form the interpolation safety gate. Their defaults are printed by
`prowl ingest --help`, which is the one place to look for them. For refusals, see
[troubleshooting](troubleshooting.md).

The human report prints a SESSION line, a thresholds line, and the files and gaps lines. With `--json`,
success prints an object carrying `session_key`, `session`, `db_totals` and `thresholds`; failure prints
an object carrying `error`, plus `session_key` when the failure was diagnosed against a named session.
Scripts should read that rather than scrape the report.

Before writing anything, `prowl ingest` also refuses a folder that is not readable, a folder path with a
glob metacharacter (`*`, `?` or `[`) in any component, and a folder whose `.meta` declares a
`session_id` that does not belong to the name being ingested. Fix a mislabeled folder by correcting the
`session_id=` line in its `.meta`; `--name` is not the remedy.

### Backfilling beacon data

A session ingested before beacon parsing existed, or one whose beacon parse failed, shows `not parsed`
in the network detail. `prowl backfill-beacons` fills it in from the session's original folder:

    .venv/bin/prowl backfill-beacons <folder> --db <path>

Options: `--name` (as for ingest), `--db` (as for ingest) and `--json` (one object carrying
`session_key`, `beacons` and `anchors`; a failure carries `error` and `session_key`). The session must
already be in the database: backfill never creates one. It reads a file only when the file can be
anchored to the session, by a hash stored at an earlier parse or by the folder's own `.sha256`
manifest; anything else is refused and nothing is written. Only that session's beacon rows are
replaced, so running it again is harmless. There is no `--replace` or `--strict`. A session uploaded
through the browser has no folder of its own, so backfilling it needs the original capture folder.

### Re-ingesting a session

Ingesting a session that is already in the database is refused:

    session '<key>' is already in <db> -- pass --replace to overwrite it

A different session ingested into the same database accumulates into it, which is why one database can
hold a whole survey. To replace a session, opt in:

    .venv/bin/prowl ingest <folder> --db <path> --replace

This deletes the session's rows in every session-scoped table, sweeps the access-point and client
identity rows no longer referenced by any session, and re-ingests. It is irreversible apart from the
snapshot below, and it asks for no confirmation.

- Before deleting, `--replace` writes a snapshot of the database beside it, named
  `<db>.prowl-bak-<UTC stamp>`, and prints the path to stderr. PROWL keeps the newest 5 snapshots
  beside the database and removes older ones; a snapshot still holds everything that was replaced or
  deleted until it is pruned. Snapshots are gitignored. If the re-ingest fails after the delete, the
  snapshot is restored automatically and the error says the previous session has been restored.
- When the target database was resolved from `$PROWL_DB` rather than an explicit `--db`, `--replace`
  refuses:

      --replace resolved its target from $PROWL_DB (<path>); pass --db explicitly to confirm that is the database you mean to overwrite

- `--replace` refuses (exit 2) while PROWL (the app or `prowl serve`) is serving the same database. The
  message names the process and address, and ends with: quit PROWL first, or pass `--force` if you are
  sure. A server on a different database does not block. While it runs, PROWL keeps a `<db>.prowl-serve`
  file beside the database holding only the process id and port; it is removed when the server stops, and
  a leftover from a crashed server is cleaned up automatically once its process is gone.
- Interpolation is database-wide and only ever upgrades rows with no position yet, so a replace at new
  thresholds re-walks the other track-bearing sessions in the database. The command warns on stderr (an ingest of a
  second track-bearing session prints the same warning):

      WARNING: the interpolation pass re-walked <n> other track-bearing session(s) already in <db> at these thresholds; their positions may have changed

- Uploads through the browser cannot replace a session. A repeat does not land; the server refuses it with
  a `409` that names the session's key and points to `prowl ingest --replace` (see the [HTTP API
  reference](api.md#post-ingest)).

### Restoring a snapshot

PROWL writes a snapshot of the database beside it, named `<db>.prowl-bak-<UTC stamp>`, before every
`--replace`, before every delete from the session list, and before every restore. It keeps the newest 5
and removes older ones. `prowl restore` is the one way to put a snapshot back; the HTTP API never
restores.

    .venv/bin/prowl restore --list --db <path>
    .venv/bin/prowl restore --latest --db <path>
    .venv/bin/prowl restore <snapshot-file> --db <path>

| Option | Meaning |
|--------|---------|
| `--list` | Print the kept snapshots, newest first, with the UTC time of each and the sessions it holds (your label when you set one). Listing opens the snapshots read-only and works while PROWL is running. |
| `--latest` | Restore the newest kept snapshot. |
| `--db` | The database whose snapshots to use. Falls back to `$PROWL_DB`, then `./prowl.db`; a restore whose target came only from `$PROWL_DB` is refused, so pass `--db` explicitly. |

Give exactly one of `--list`, `--latest` or a snapshot file. An explicit file must sit in the same folder as
the database and carry its snapshot name.

- Run it with PROWL stopped. It refuses (exit 2) while the app or `prowl serve` is serving the database,
  and there is no override. The message ends: `Quit PROWL first.`
- It checks the chosen snapshot before changing anything (readable, a session table, a known schema
  version) and refuses a snapshot that fails.
- It takes a snapshot of the current database first, so a restore can itself be undone with another
  `prowl restore --latest`. The chosen snapshot is consumed by the restore.
- It prints the database it acted on, as a full path.

Deleting a session never touches the capture files on disk. The live database zeroes the space a delete
frees, but each kept snapshot still holds the deleted data until it is pruned, and there is no automatic
compaction. Delete the snapshot files by hand if you need the data gone sooner.

### Checking for empty Kismet sessions

Version 1.1 ingested a Kismet folder as an empty airodump session: a session with the `.kismet` file listed
and no run, no networks and no sightings. `prowl doctor` finds them. This version ingests a Kismet folder
properly on every supported entry point. A capture whose suffix is not all lowercase, such as `.KISMET` or
`.Kismet`, is refused, with a message asking you to rename it to `.kismet`. `prowl doctor` matches the
suffix in any case.

Supported entry points: `prowl ingest`, the folder route, the browser upload and PROWL.app (which uses the
same upload). All of them ingest a Kismet folder. Running the frozen engine directly with
`python -m engine.ingest` is not a supported entry point: it does not run the collector check, it can still
create an empty Kismet session, and `prowl doctor` will list it.

    .venv/bin/prowl doctor --db <path>

| Option | Meaning |
|--------|---------|
| `--db` | The database to check. Falls back to `$PROWL_DB`, then `./prowl.db`. |
| `--json` | Print one JSON object, `{db, kismet_phantoms: [{session_id, session_key, name, label, files}]}`, instead of the human report. |

- It exits 0 whether or not it finds any, and 2 for a missing or non-PROWL database. It never creates a
  database and leaves the database file unchanged. On a database in WAL mode, which is every database
  `prowl serve` has opened, SQLite may leave an empty `-wal` file and a `-shm` file beside it, as any
  read does.
- Each session is shown by its engine name and, when you set one, its label, with its session key. Names and
  labels are shown escaped.
- To clear one now, use Delete in the session list (PROWL snapshots the database first). To re-ingest it,
  run `prowl ingest <folder> --db <db> --replace` on its capture folder; PROWL snapshots the database first.

### Kismet captures

A Kismet capture folder holds one `.kismet` file per session, with a `.gpsjson` track, a `.meta` and a
`.sha256` beside it. `prowl ingest <folder>` ingests it the same way it ingests an airodump folder.

- **Positions.** Each device is placed at the fix where its signal was strongest. These positions are native
  to Kismet and are flagged as such (`native`). A device with no fix is not located. PROWL never uses
  Kismet's averaged location.
- **Route.** The route on the map is drawn from the `.gpsjson` track.
- **Not ingested.** Only access points and clients are ingested. The rest is disclosed per Kismet type, with
  a reason, and the totals add up. For example: `not ingested: 752 Bridged (wired, never transmitted), 187
  Device (unclassified); 4,571 APs + 1,104 clients + 939 not ingested = 6,614 devices`. Packets whose
  source is not an ingested access point or client are counted and disclosed too; they are not sightings.
- **`--strict`.** It exits 1 only for a Kismet type PROWL does not know, or another unexpected device.
  Bridged and Device devices never trigger it.
- **Duplicates.** The same capture arriving again is refused, under any folder name, session name or
  `.meta`. The refusal names the existing session and the `--replace` remedy, and nothing is written.
- **Replacing.** `--replace` works as for airodump (snapshot first, refused while PROWL is serving unless
  `--force`, command line only). It cannot switch a session between collectors: delete the session, then
  ingest.
- **A bare `.kismet`.** With no `.meta`, give the session a name with `--name`, as for airodump.
- **Not run for Kismet.** Interpolation and beacon parsing do not run, so a Kismet session has no
  interpolated positions and no beacon data.

### Exit codes

| Constant | Exit code | Meaning |
|----------|-----------|---------|
| `EXIT_OK` | 0 | The session landed. |
| `EXIT_DATA_QUALITY` | 1 | The session landed and at least one data-quality warning fired. Only `--strict` produces this. |
| `EXIT_USAGE` | 2 | Structural failure: nothing usable was produced (a refused duplicate, an unreadable folder, an unknown schema revision, a locked or corrupt database). |

Errors print to stderr as `prowl: <message>`. With `--json` a failure prints an object with `error` and,
when a session is named, `session_key`. `backfill-beacons` and `doctor` exit 0 or 2.

### Where the database lives

The database path resolves by precedence: an explicit `--db`, then the `PROWL_DB` environment variable,
then `./prowl.db` in the working directory. `prowl serve` resolves it the same way, so whatever a
scripted ingest writes is what the server reads. Files ending `*.db` are gitignored. One database can
hold many sessions.

## Walkthrough: from a fresh clone to every view

This walkthrough uses the harbor-loop drive, a synthetic session the repository generates: every
value in it is invented, and no capture data ever goes on a code host. Generate it once from the
repository root, into a directory git ignores:

    .venv/bin/python scripts/make_demo_session.py demo-session

The figures quoted below are the ones `tests/test_demo_session.py` pins for that drive. Any other
complete session folder works the same way; see the [field workflow](field-workflow.md) for what one
must contain.

1. **Install.** Follow [Installing PROWL](#installing-prowl).
2. **Ingest by the CLI.**

       .venv/bin/prowl ingest demo-session/demo-harbor-loop-airodump --db harbor-loop.db

   The session name `demo-harbor-loop-airodump` is derived from the stamped `.meta`. What you should
   see: `APs (engine rows): 13` and `networks shown: 13`, then 9 clients, 2184 sightings of which
   1968 are positioned from the GPS track (90.1%), 7 files verified against the manifest with none
   mismatched, and 1213 GPS fixes. The interpolation pass adds 83 estimated positions (error radius
   16 to 24 m), flagged as such. With `--json`, the same figures sit under a top-level `served` key.
   A capture whose engine rows include the null-BSSID pseudo-AP shows the two figures apart: the
   engine counts the pseudo-AP as a row, PROWL does not count it as a network, and the report reads
   `networks shown: <n> (1 null-BSSID pseudo-AP excluded · …)`. That session's card carries the note
   `1 null-BSSID pseudo-AP excluded`, linking to the pseudo-AP page; the network table's pager reads
   `of <n> · 1 null-BSSID pseudo-AP excluded`; and a report's summary clause states the same exclusion.

3. **Serve.** Run `.venv/bin/prowl serve --db harbor-loop.db` and open `http://127.0.0.1:8000/app/sessions`.
   The session appears as a card.
4. **Ingest by browser upload.** One database refuses a second copy of the same session and uploads
   cannot replace, so use a second database. Stop the server and run
   `.venv/bin/prowl serve --db upload.db`. On the session list, click `Upload session`, choose the
   session folder (or use `Pick a folder instead` or `Pick different files`), confirm the
   `Session name`, and click `Upload session` again to send. While it runs you see `Uploading — <sent> of <total> (<pct>%)`, with `Cancel upload`
   offered until the last byte is sent, then `Ingesting — this can take several minutes`. On success
   the page says `Ingested — <key> is in the session list below.` and the card appears.
5. **Reach every view.** From the session card, `View networks` opens [the network
   table](#the-network-table) and `View map` opens [the route map](#the-route-map). From the header,
   `PQC posture` opens [PQC posture](#pqc-posture), `Query` opens [the query
   builder](#the-query-builder) and `Reports` opens [Reports](#reports). The session list itself is
   described in [The session list](#the-session-list).

## The session list

Every screenshot in this guide shows a synthetic demo session, not a real capture; see the
[screenshot manifest](screenshots/MANIFEST.md), which also lists the dark-theme twin of each shot.

![The session list: the summary strip, then the newest card, the broken drive, with its failed-integrity badge and the no-GPS-track sub-line](screenshots/session-list.png)

![The lower part of the session list: the Kismet session's card, with its integrity badge, alerts count and agreement with the track recorder, above the airodump session's card](screenshots/session-list-lower.png)

`/app/sessions` shows one card per ingested session, the newest first, with the upload control above
them. A card carries:

- the session name, the collector and when and how long the drive ran, with distance when one was
  computed (a figure that could not be computed shows a dash with the reason on hover);
- the counts: `APs`, `5 GHz`, `Clients`, `Restarts`, `GPS gaps` and `% located`, the share of
  sightings that have a position, measured from the GPS track or interpolated across a gap (the summary
  strip above the cards splits the two);
- an integrity badge for the session's source files, in four states: `7/7 verified` (every file that
  could be checked matched the `.sha256` manifest), `7/7 verified · 1 not listed` (all matched, but a
  file on disk is not named in the manifest), a mismatch such as `6/7 verified` (a file failed its
  hash, so do not trust it), and `no manifest` (the folder had no `.sha256`, so nothing could be
  verified; this is a property of the capture, not a failure);
- when the session has no GPS track, a sub-line reading `⊘ no GPS track`. Such a session ingests, but
  PROWL places networks only from a GPS track, so nothing in it can be drawn on a map.

Each card has `View networks` (the network table) and `View map` (the route map).

### Renaming a session

`Rename` on a card lets you give a session a label of your own. The label shows everywhere the session
name did: the card, the network table, the route map, PQC posture, the query builder, saved queries and
reports. The original `session_key` stays visible under the label on the card, and as a tooltip where the
label is shown elsewhere, so you can always tell which capture it is. Leave the label empty to go back to
the original name. Text that cannot be shown safely (blank, over the length limit, or holding control
characters) is refused with a message, never silently changed. The label belongs to the session key, so it
survives `prowl ingest --replace`; the original engine name is never altered.

### Deleting sessions

`Delete` on a card removes that session. `Select several` lets you tick more than one card and delete
them together in a single dialog. Before you confirm, the dialog shows what the delete will do: how many
networks and clients are removed and how many are kept because another session also saw them, and the
reports and saved queries that will refuse to run afterwards because they name a deleted session.

- One snapshot of the database is taken before each delete, and the newest 5 are kept; see [Restoring a
  snapshot](#restoring-a-snapshot) to put one back.
- The capture files on disk are never touched.
- The live database zeroes the space a delete frees, but snapshots still hold the deleted data until they
  are pruned. Delete the snapshot files by hand if you need the data gone sooner.
- A delete is refused while an upload is ingesting; try again when it finishes.
- A saved link to a deleted session opens a `Session deleted` page that names the restore command. A link
  made before a delete, whose id now belongs to a different session, shows a short notice instead of
  guessing which session you meant.

### Uploading a session

`Upload session` ingests a session from the browser. Choose the session folder, or use `Pick a folder
instead` (when you started with files) or `Pick different files` (to change the selection). A pre-check
runs before anything is sent and warns about a folder that looks incomplete; see the [field
workflow](field-workflow.md) for what a folder must contain. Confirm the `Session name`, click `Upload session` again to send, then watch the
progress; `Cancel upload` is offered until the last byte is sent. An upload always runs at the default
interpolation thresholds and cannot replace a session already in the database: a repeat does not land and is refused, naming the session's key and the CLI's `--replace` remedy. To
change thresholds or replace a session, use the CLI (see [Re-ingesting a
session](#re-ingesting-a-session)).

## The network table

![The top of the Kismet session's network table sorted by security class: the filter bar, then the Enterprise and Open rows with the PQC column](screenshots/network-table.png)

![The same table scrolled down: the Unknown, WEP, WPA and WPA2 rows below the Open rows, each with its PQC verdict](screenshots/network-table-lower.png)

`/app/sessions/:id/networks` lists every access point heard in the session, one row each, with its
vendor, security, band, channel, signal, PQC verdict and location tier.

### The filter bar

The controls, in order:

| Control | What it does |
|---------|--------------|
| `Search` | Free-text match on the network name, BSSID and vendor. |
| `Security` | One security class, or `All security classes`. |
| `PQC` | One PQC bucket, or `All PQC buckets`. |
| `Band` | One band, or `All bands`. |
| `Hide my own APs` | Hides the collector's own access points; see [Hiding your own APs](#hiding-your-own-aps). |
| `Show probed SSIDs` | The global probe disclosure switch; see [Probed SSIDs and what is disclosed](#probed-ssids-and-what-is-disclosed). |

Once any filter differs from its default a `Filtered by:` line states the filters applied, with
`Clear filters` to reset them. A filter that matches nothing shows an empty state that offers the same reset.

### Sorting, paging and columns

Click a column header to sort by it; click again to reverse. The pager below the table has `Rows per
page` and the page controls. The `Columns` picker (`Show columns` opens it) shows or hides columns; when
some are hidden its label reads `Columns · N hidden`, and `Show all columns` restores them.
`Reset table settings` clears a table state the page could not use (for example a hand-edited address).

The table state lives in the address, so a view can be bookmarked or shared:

| Parameter | Meaning |
|-----------|---------|
| `q` | The search text. |
| `security`, `pqc`, `band` | The three selector filters. |
| `hide_self` | Present when `Hide my own APs` is on. |
| `sort`, `dir` | The sort column and its direction. |
| `page` | The page number. |
| `size` | Rows per page. This is the UI's name; the API calls the same thing `limit`. |
| `hide` | The hidden columns. |

### Names with hidden or control characters

A network name is whatever the access point broadcast, and a broadcast can contain characters you
cannot see or that change how text is drawn. PROWL never draws those raw. It shows each one as a
small muted token of visible text: a backslash followed by `x` and two hex digits for a control
character (for example `x1b`), or a backslash followed by `u` and four hex digits for an invisible
or direction-changing character (for example `u202e`, which is U+202E, right-to-left override).
Hover tooltips, the CSV export, the report file, the server log and the command line show the
same tokens, so a name reads the same everywhere.

If a name has a reversed-looking tail after the `u202e` token, that is the spoof being revealed,
not a bug. U+202E tells a display to run everything after it backwards, which is how a hostile
name can pass for a harmless one; PROWL shows the token and the characters in their stored order
so you can see what is really there.

The stored name is never changed; only what you read is escaped. Costs you may notice:

- A name that really contains a backslash shows it doubled, so a token is never ambiguous.
- Emoji joined with U+200D (zero-width joiner) and some Persian and Indic names that use U+200C
  show a token where the joiner is, because a joiner can be hidden between ordinary letters.
- Hangul filler characters (U+115F, U+1160, U+3164, U+FFA0) render blank and are not flagged.

### Reading a row

![An expanded row scrolled up under the table header: BSSID, location tier, post-quantum verdict, and the two associated clients, one with its probed SSID](screenshots/network-detail.png)

The PQC column shows one of five buckets: `Broken today`, `Quantum-vulnerable`, `Quantum-weakened`,
`PQC-safe` or `Unknown`; see [PQC posture](#pqc-posture) for what they mean. A signal of -1 dBm is
airodump's way of saying it took no reading; the table shows "no reading" rather than a number and
sorts those rows last.

Expand a row to open its detail panel: the clients seen with that network, the probes (subject to the
disclosure switch), its uptime, and its position with the location tier (see [Reading position
tiers](#reading-position-tiers)). If the detail cannot be loaded the panel offers `Try again`.

## The route map

![The Kismet session's route map at fit zoom with the whole drive to the left of the expanded legend, clustered network markers, CARTO attribution at the bottom right](screenshots/route-map.png)

`/app/sessions/:id/map` draws the drive and every positioned network on it.

- **The track.** The GPS track is drawn as separate segments and is never joined across a gap, so a
  stretch with no fixes shows as a break rather than a straight line. The legend says how many
  segments there are: "GPS track, N segments, not joined across gaps".
- **Markers and clusters.** Zoomed out, nearby networks merge into numbered clusters. Click or tap one
  to zoom in. A dashed cluster outline means at least one position inside it is estimated; solid
  means every position was measured. Networks placed at exactly the same position show as one marker;
  click it to list them all. Markers respond to click or tap only; the network table lists every
  network the map does.
- **`Colour by`.** Four lenses: `Security` (the default), `Band`, `Vendor` and `Signal`. A lens only
  colours; it never filters. A security cluster takes the most severe class inside it, never the most
  common. The lens is the `lens` address parameter; the default is omitted.
- **`Legend`.** The toggle shows the legend: the lens key, then one row per position state, each with
  its count: measured; interpolated across a GPS gap, drawn with its error radius; networks with no
  position (not on the map); sightings that could not be placed; networks not placed because their
  position error is ambiguous; and the GPS track row.
- **Popups.** Click a marker for the network's details, including its location tier, and
  `View in network table` to jump to its row.
- **`Hide my own APs`** works on the map as it does in the table.
- **Tiles.** Street tiles need the CARTO key from [Installing PROWL](#installing-prowl). Without one,
  or when the tiles cannot be fetched, the map says so and carries on with a plain background;
  positions are unaffected. See [troubleshooting](troubleshooting.md). Tiles are the one thing that
  needs a network; they are fetched from CARTO, which can see the area you are viewing.

On a phone-width screen the page stacks: the navigation, the links and the `Colour by` and `Hide my own APs`
controls take the top of the screen, the map fills the width below them, and the legend starts collapsed
to a `Legend` button at the map's top right instead of covering the track.

![The route map at 375 by 667: stacked controls above the map, the legend collapsed to a button at its top right](screenshots/route-map-phone.png)

### Reading position tiers

![The map zoomed in on an interpolated network: a dashed ring with its grey error-radius circle beside a measured marker, and the legend scrolled to its tier rows](screenshots/map-tiers.png)

Every network on the map has a tier, and the tier is visible on the map and in the table and detail
panel alike:

| | On the map | In the table and detail panel |
|-|-----------|-------------------------------|
| `measured` | A solid dot. Placed at its strongest sighting from a GPS track fix. | The tier reads `measured`. |
| `interpolated ±Nm` | A dashed ring in the warning colour, with a faint circle at the error radius. Placed across a GPS gap by gated interpolation. | The tier reads `interpolated ±Nm`, the same figure as the map. |

The radius is `pos_err_m = max(15, chord/2)` metres: half the straight-line distance (the chord)
across the gap, and never less than 15 m. It means the network was somewhere inside that circle.

Some networks have no position and are never placed: a network never sighted near a GPS fix, or heard
only inside a gap the safety gate refused to bridge. They are counted in the legend and still listed in
the table. Networks whose estimated position has an ambiguous error radius are counted, not placed,
rather than drawn with a guessed radius.

The core rule underneath all of it: no position ever comes from airodump's own latitude and longitude.
Every position is derived from the independent GPS track. See the [field workflow](field-workflow.md)
for how that track is recorded.

## Comparing drives

Use `Select several` on the session list, tick 2 to 8 drives and press `Compare`. The comparison
opens at `/app/compare`, and its address carries the session keys, so a copied link reopens the same
comparison. `/app/compare/map` shows the same drives on one map; the two views link to each other.
There is no header link: you always arrive from the session list.

- **The baseline.** The earliest drive is always the baseline and is labelled as such. To change the
  baseline, choose a different set of drives.
- **Statuses.** Each network gets one status against the baseline: `gone` (in the baseline, not seen
  later where a later track passed), `new` (not in the baseline, where the baseline's track passed),
  `changed` (its security class changed between drives), `not re-surveyed` (in the baseline, but no
  later drive checked its position), `first observed` (not in the baseline, but the baseline did not
  check its position) and `persisting` (seen in the baseline and again later). Every headline count
  states what it is counted out of.
- **Randomized.** `Hide` (the default), `Include` and `Only` control networks using randomized
  addresses. `Only` lists just the randomized networks.
- **Reading the table.** A `Seen in` column shows one mark per drive: a tick where the drive saw the
  network and a dot where it did not. Expand a row for per-drive detail, what varies across drives and
  where its position came from.
- **On the map.** Status badges mark networks that are not persisting (no badge means persisting).
  `Not re-surveyed` is hidden by default, with its count in the legend. A `±N` pill on a cluster means
  that many new, gone or changed networks sit inside it. Each drive's track is drawn dashed, and choosing a drive in the legend highlights that track.
- **Comparability warnings.** When drives differ in ways that affect the comparison (for example a
  different band, or a drive with no GPS track), the page explains it. These are explanations, never
  blocks.
- **Coverage radius.** A control above the warnings sets how close another drive's GPS track must
  have passed for a network to be called gone or new. The stops run from 50 to 300 m and the default
  is 150 m. When you change it the counts recompute and stay dimmed with `Recomputing at 200 m…` (the
  figure being the radius you asked for) until the new answer arrives, and the radius in use is
  always stated beside the control. `Reset to default` returns to 150 m. The radius is carried
  between the table and the map, but it is never remembered: a new comparison always opens at 150 m.
  A hand-edited address with a value inside the range that is not a stop shows as a custom stop; a
  value outside the range is refused, with an offer to `Use the default radius`.
- **Security changes.** Press `changed` in the headline and the table filters to the networks whose
  security changed. It adds a `Security change` column and lists downgrades first, worst destination
  first. The direction is written in words with an arrow (`Downgrade`, `Upgrade`, `Same tier`), never
  by colour. The headline states how many of the changed networks were downgrades, and the filtered
  view is shareable by link.
- **Export CSV.** `Export CSV` sits in the table toolbar only. It exports every row of the current
  filtered and sorted view, not just the page on screen. The columns are the visible columns, then
  evidence columns: status, security from and to, direction, randomized, one column per drive with
  either seen or a coverage reason, the row's coverage reason, the radius, whether it is the default
  radius and the baseline key. The filename names the number of drives and the radius. The file holds
  no probe data, and hostile text is neutralised so a spreadsheet will not run it as a formula.
- **Stale links.** A link that includes a deleted drive is refused with the drive named, and offers to
  compare the remaining drives. A link naming a drive that never existed says the drive was not found.

## Probed SSIDs and what is disclosed

A client's probe requests name networks its owner has joined before. A list of them can identify homes,
workplaces and habits, so probes are the most sensitive field PROWL holds.

- The views reveal probed SSIDs by default. One global switch, `Show probed SSIDs` in the filter bar,
  hides them everywhere in the app. Your choice is remembered in the browser under the key
  `prowl.probeDisclosure`; if the browser refuses storage, the default (revealed) applies.
- Exports and reports never carry probes, whatever the switch says, and they record that redaction
  state: a report's provenance reads "Probed SSIDs: redacted".
- A randomized client's probes are withheld by the server and never listed, whatever the switch says.

The original build spec asked for probes to be redacted by default; the shipped app reveals them in the
views and redacts them in everything that leaves the app. Screens are not safe to share with the
switch on.

## Hiding your own APs

`Hide my own APs` hides the access points the collector recorded as its own kit: those whose network
names are in the allowlist seeded in `engine/schema.sql`. It is off by default so the first view is not
silently incomplete. When the APs are shown their rows and popups still carry a self tag.

The setting travels in the address as `hide_self` on links between views (table to map, map to table,
and the PQC pages), so a view you jump to keeps it. Table filters (`q`, `security`, `pqc`, `band`) do
not travel to the map, and the map `lens` never travels to the table.

## PQC posture

![The top of the PQC posture page: the header, the explanatory notes, including the Kismet-session one, and the start of the post-quantum bucket card](screenshots/pqc-posture.png)

![The PQC posture page scrolled down: the bucket card with its proportion bar and the table of access points per bucket, then the start of the key-establishment and downgrade-surface cards](screenshots/pqc-posture-lower.png)

`PQC posture` in the header opens `/app/pqc`, which goes to the newest session's posture page; with no
sessions it says so and links to the session list. `/app/sessions/:id/pqc` is the page for one
session.

The page assesses the session's access points for exposure to a quantum-capable attacker, in cards, one
per bucket: `Broken today`, `Quantum-vulnerable`, `Quantum-weakened`, `PQC-safe` and `Unknown`. Each
card states its count, and a percentage the server computes against the denominator the card names.
Percentages are not adjusted to add up to 100. The page also lists the advertised exposure (what the
networks announce) and the captured key-exchange material, and says how the verdicts were reached. If
the session's beacon frames were never parsed, every verdict comes from less evidence and the page
says so; `prowl backfill-beacons` fixes that (see [Backfilling beacon
data](#backfilling-beacon-data)).

Each count links into the network table filtered to that bucket (`View network table`), and the page
links to `View route map`. `hide_self` applies here too, and the cards then exclude your own APs.

## The query builder

![The query builder with a security and SSID condition](screenshots/query-builder.png)

![The query builder scrolled down to the results table of matching networks](screenshots/query-builder-lower.png)

`Query` in the header opens `/app/query`, which finds networks across every session by field, operator
and value.

- `Add condition` adds a row (field, operator, value) and `Add group` adds a group of conditions.
  Each group has an all/any switch for how its conditions combine, and a top-level switch combines the
  groups. Time conditions are written in your local time zone and shown with the offset.
- `Run query` runs it and shows the matches in a table with a pager. `Clear query` empties the builder.
- The query and the results table are in the address: `q` (the query), `sort`, `dir`, `page`, `size`
  and `hide`, so a result can be bookmarked.
- `Save query` opens a name field, and `Save named query` stores it. `Saved queries` lists what you
  have saved; click one to load it, `Rename` to rename it and `Delete query` to remove it.
- `Export CSV` downloads the current matches. Exports never carry probed SSIDs.

## Reports

![A report run: the scope picker, the Updated and Computed lines and the start of the session summary section](screenshots/report-run.png)

![The same report scrolled down: the end of the saved-query section, with its pager, and the start of the PQC posture section](screenshots/report-run-lower.png)

`Reports` in the header opens `/app/reports`, the list of saved reports.

- `New report` opens the editor. A report is a name and an ordered list of sections: `Add text` (free
  text), `Add saved query` (a saved query's results), `Add PQC posture`, `Add session summary` and `Add cross-session comparison`.
  `Move up`, `Move down` and `Remove section` rearrange them. `Save report` saves.
- `Run report` (or opening a report from the list) runs it over a scope: one session, or all of them.
  `Compare with a second scope` adds a second scope, and the sections that support it then show both
  scopes with a change column. The scope is in the address as `scope` and `compare_to`.
- **Cross-session comparison section.** This section compares the drives in the run's scope, with the
  earliest as the baseline. It needs 2 to 8 drives; with any other number it says why in one
  sentence. It uses the coverage radius saved with the report and states it, shows both headline
  strips with their denominators, and lists up to 200 security changes, followed by an `And N more`
  line when there are more. When the run has a `compare_to` scope the section ignores it and says so
  in one line, while the other sections keep their change columns. The exported HTML carries the
  section as text, with no probe data.
- `Export HTML` downloads the run as a single HTML file. It carries no probed SSIDs and records the
  redaction state in its provenance block.
- `Edit report` reopens the editor from the list or from a run, and `Delete report` removes a report
  after a confirmation. `← Back to reports` returns to the list.

A saved query that no longer exists is reported in its section, not silently skipped.

## The null-BSSID pseudo-AP

airodump-ng sometimes writes a null BSSID (`00:00:00:00:00:00`, or `FF:FF:FF:FF:FF:FF`) into its
access-point list. It is not a network: no access point is behind it. PROWL leaves it out of every
network count and list, in the network table, the session cards, the map, PQC posture, queries and
reports.

When a session holds one, its card carries a note, such as `1 null-BSSID pseudo-AP excluded`, and the note
links to `/app/networks/:bssid`. That page explains the pseudo-AP and lists the stations airodump-ng filed
under it, one table per session, captioned `not associated (null BSSID)`. Those stations still count as
clients. Their probed SSIDs follow the `Show probed SSIDs` switch described in
[Probed SSIDs and what is disclosed](#probed-ssids-and-what-is-disclosed).

Typing a real network's BSSID into that address shows `Not a null-BSSID pseudo-AP`; open a network from
its session's network table instead.
