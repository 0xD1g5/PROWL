<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/prowl-logo-dark.svg">
  <img src="brand/prowl-logo.svg" alt="PROWL" width="200">
</picture>

# Troubleshooting: find the symptom you see

Each heading below is a symptom as you meet it. Every entry has three parts: **You see** (the exact
text, so you can search this page for it), **Why** (the cause), and **What to do**. Quoted messages are
copied from the app; a `<placeholder>` stands for a value PROWL fills in.

Sibling pages: the [user guide](user-guide.md), the [field workflow](field-workflow.md) and the
[HTTP API reference](api.md).

## The session card shows a cross and `k/n verified`

**You see**

- A cross on the session card's integrity badge, reading `k/n verified` with `k` smaller than `n`.
- The command line prints this warning:

> `<n> file(s) failed integrity verification`

- The report's files line carries a non-zero mismatch count: `files: <n> verified <n> mismatch <n>`.

**Why.** A file listed in the `.sha256` manifest no longer hashes to the recorded value. It was
altered, truncated or copied badly after the collector wrote the manifest.

**What to do.** Copy the folder again from the collector and re-ingest. To check by hand, run
`shasum -a 256 -c <name>-<stamp>.sha256` from inside the folder. Expect two `FAILED open or read`
lines even for a healthy folder; they are the dot and underscore filename variants, not corruption.
The [field workflow](field-workflow.md) page explains this in its bad-session section. Any other
`FAILED` line is a real mismatch.

## The session has no GPS track

**You see**

- The session card shows `no GPS track` in place of a percent located.
- The map shows this heading:

> `No GPS track was recorded for this session`

- The command line prints:

> `no GPS track ingested -- nothing can be positioned from the track`

- When you pick files to upload, the pre-check shows:

> `This may not be a complete session`

**Why.** The folder, or the files you selected, contain no `.gpsjson`. A track file that exists but holds no fix is a different case, covered in the next section.
PROWL positions only from the track, so nothing can be placed.

**What to do.** Find the `gpspipe` output from the drive, put it in the session folder with the
other files, and re-ingest with `prowl ingest <folder> --replace`. An upload cannot replace a session
that is already ingested, so use the command line. See the [field workflow](field-workflow.md).

## The GPS track has no fixes

**You see**

- The command line prints:

> `GPS track file has no position fixes -- the receiver never got a lock, so nothing can be positioned from the track`

**Why.** The `.gpsjson` is there, but gpsd never reported a 2D or 3D fix during the drive. PROWL has
no position to use, so every sighting is unpositioned.

**What to do.** Check that the receiver had sky view and waited for a lock before driving. If a usable
track from the drive exists elsewhere, replace the file and re-ingest with
`prowl ingest <folder> --replace`.

## Some APs are not on the map

Work through these four causes.

### The network is unpositioned

**You see** a legend row of this form, under the count:

> `networks have no position (not on the map)`

**Why.** The network was never sighted within 2.0 seconds of a track fix, or it was only sighted in a
gap the interpolation pass refused to cross. Such a network is counted in the legend but never placed;
PROWL does not guess.

**What to do.** The network table still lists every network heard. If many are unplaced, see the
entry on refused gaps below.

### The network is ambiguous

**You see**

> `networks not placed because their position error is ambiguous`

**Why.** The network has an interpolated position whose error radius cannot be derived uniquely, so
PROWL leaves it off the map rather than guess a radius.

**What to do.** Nothing in the app changes this; read it in the network table.

### Hide my own APs is on

**You see** the checkbox labelled `Hide my own APs` ticked on the map.

**Why.** It removes the access points the collector recorded as its own kit. The setting travels in
the address on links between the table and the map.

**What to do.** Untick it to show them.

### Filters

Table filters do not travel to the map, so a filtered table and an unfiltered map can disagree. The
map's lens (the **Colour by** control) colours networks; it never hides any. Only `Hide my own APs`
removes anything.

## A gap in the track was not interpolated

**You see** a split track on the map, with this legend row:

> `GPS track, <n> <segment or segments>, not joined across gaps`

and a count in the legend of sightings that could not be placed:

> `sightings could not be placed`

**Why.** The interpolation pass refuses a gap if any of three tests fails, checked in this order:

1. **too-long**: the gap is longer than `--max-gap` (default 120.0 seconds).
2. **gps-jump**: the implied speed is above `--max-implied-mph` (default 90.0).
3. **too-twisty**: the path length before the gap, divided by the straight-line chord, is above
   `--straight` (default 1.6).

Sightings before the first fix or after the last are never located.

The app does not name a refused gap anywhere in its screens. To see which tests refused gaps, read
the command line report's gaps line:

> `gaps: <n> total, <n> interpolated, skipped: <a> too-long / <b> gps-jump / <c> too-twisty`

or, for an upload, the `interpolation` block of the response (see the POST /ingest entry in the
[HTTP API reference](api.md#post-ingest)).

**What to do.** Re-ingest with explicit thresholds:

    prowl ingest <folder> --replace --max-gap <seconds> --max-implied-mph <mph> --straight <ratio>

The pass is database-wide, and PROWL says so when it re-runs:

> `the interpolation pass re-walked <n> other track-bearing session(s) already in <path> at these thresholds; their positions may have changed`

Loosening a threshold widens error radii. It never invents a fix.

## The map has no street tiles

The map still draws your positions on a plain background. Three causes:

**No key at build time.** You see:

> `Base map tiles are not configured, so the map is drawn on a plain background. Positions come from the GPS track and are unaffected. To show street tiles, set VITE_CARTO_API_KEY in frontend/.env.local and rebuild, as the README describes.`

![The route map built without a key: the not-configured notice above a plain background, with the track and markers still drawn](screenshots/map-no-tiles.png)

Follow the key setup in the [README](../README.md#map-tiles). The key belongs in `frontend/.env.local`,
which is gitignored; never commit it.

**The key was added after the build.** The key is baked into the bundle when it is built, so adding
it later changes nothing until you rebuild:

    npm --prefix frontend run build

**No network.** You see:

> `Base map tiles could not be loaded. They need a network connection. Positions come from the GPS track and are unaffected.`

Tiles are the only part of PROWL that needs a network. Positions are unaffected.

## Almost nothing is on the map although the session has a GPS track

**Why.** The capture's UTC offset was wrong. PROWL derives it from the `.meta` (the local stamp in the
file name against `start=` in UTC). If it could not, it used the fallback UTC-4, and a capture taken at
another offset is shifted against the UTC track so the 2.0 second join finds almost no fix. See the
[field workflow](field-workflow.md).

**What to do.** Check `tz_offset_min` in `GET /sessions`, or the ingest's warnings (stderr on the CLI,
`warnings` in the `POST /ingest` response). Fix the `.meta` so its stamp and `start=` agree, then
re-ingest with `--replace`.

## Ingest says the session is already in the database

**You see**

> `session '<key>' is already in <path> -- pass --replace to overwrite it`

**Why.** A session with the same key was ingested before. PROWL refuses to overwrite silently.

**What to do.** Re-run with `--replace`. Before it deletes anything PROWL saves a snapshot named
`<db>.prowl-bak-<stamp>`. If the database path came from `$PROWL_DB`, it refuses until you confirm it:

> `--replace resolved its target from $PROWL_DB (<path>); pass --db explicitly to confirm that is the database you mean to overwrite`

Pass `--db <path>`. See the [user guide](user-guide.md).

**From the browser or the API** the same refusal arrives as a `409` reading:

> `session '<key>' is already in this server's database; the API does not replace a session`

**What to do.** Delete the session from the session list and upload the folder again, or quit PROWL first and
run `prowl ingest <folder> --db <db> --replace` (running `--replace` while PROWL serves the database is
refused; see the next entry). Nothing was written and the next ingest is not affected.

## Delete says an ingest is running

**You see**

> `An ingest is running. Wait for it to finish, then delete again.`

**Why.** A delete and an ingest never run together. Nothing was snapshotted or deleted.

**What to do.** Wait for the running ingest to finish, then delete again.

## Delete says `cannot delete:`

**You see** an error starting `cannot delete:` naming a beacon schema version.

**Why.** The database carries a beacon schema this PROWL does not know, usually because a newer PROWL wrote it. Nothing was deleted.

**What to do.** Update PROWL, then delete again.

## Ingest `--replace` says PROWL is serving the database

**You see**

> `Quit PROWL first, or re-run with --force.`

The line before it names the database, the process id and the address, for example `PROWL is serving prowl.db (pid 1234 at http://127.0.0.1:8000/).`

**Why.** `--replace` rewrites rows, and on a failed re-ingest restores the whole file, under a server that may be reading it. PROWL records a running server in a `<db>.prowl-serve` file beside the database. The refusal also applies when the server is still starting or not answering on its address: a live process counts as serving. A file left by a process that has since died is removed automatically and does not block.

**What to do.** Quit PROWL (the app, or stop `prowl serve`) and run the command again. If you are sure nothing is reading the database, re-run with `--force`. A server on a different database never blocks.

## Restore refuses: PROWL is serving the database

**You see**

> `Quit PROWL first.`

The sentence before it names the database, the process id and the address, for example `PROWL is serving prowl.db (pid 1234 at http://127.0.0.1:8000/).`

**Why.** `prowl restore` swaps the whole database file, which a running server may be reading. There is no override. A server that is still starting, or not answering on its address, counts as serving while its process lives.

**What to do.** Quit PROWL (the app, or stop `prowl serve`) and run `prowl restore` again.

## Restore says there are no snapshots

**You see**

> `no snapshots of <path> to restore`

**Why.** Snapshots are written beside the database before a `--replace`, a delete from the session list or a restore, and only the newest 5 are kept. This database has none, or `--db` names a different file than the one you meant.

**What to do.** Run `prowl restore --list --db <path>` to see what is kept. Check the path in the message is the database you meant.

## An upload is refused

**You see** one of these:

> `upload filename '<name>' does not begin with the session name '<session>' followed by '-'`

> `upload filename '<name>' ends with no accepted suffix`

> `upload carries <n> files, above the <max> this route accepts`

> `another ingest or a session delete is in progress on this server; the request to ingest session '<name>' was declined rather than queued -- retry it once that finishes`

**Why.** Every uploaded file must start with `<name>-`, end with an allowed suffix, and the count is
capped. The last message means another ingest or a session delete is running; the request is declined, not queued.

**What to do.** Upload only the files the collector wrote for one session, or ingest the folder in
place from the command line. For the busy message, wait for the running ingest and try again.

## Ingest refuses a session that carries both spellings of one file

**You see**

> `increment <rk> carries both <rk><dot> and <rk><under>; keep the one the collector wrote and remove the other`

Here `<dot>` is `.log.csv` or `.kismet.netxml` and `<under>` is its underscore spelling.

**Why.** The folder (or upload) holds two copies of one increment's log or netxml file, one with the
dot spelling and one with the underscore spelling. PROWL cannot tell which is the record, so it refuses
before anything is written (exit 2 on the command line, `400` over HTTP, operand `session files` or
`upload filename`). An existing session is never deleted by a refused `--replace`.

**What to do.** Keep the one the collector wrote and remove the other, then ingest again.

## The session has a track and a log, but no sighting was read

**You see** a data-quality warning:

> `the session has a GPS track and its sightings log has rows, but no sighting was read; check the per-increment file names`

**Why.** The sightings log was not read, usually because a file is misnamed. PROWL accepts either
spelling of the log and netxml files, so look for a name that matches neither.

**What to do.** Check the per-increment file names against [the folder contents](field-workflow.md),
fix them, and re-ingest with `--replace`.

## The browser shows a not-built page, or `prowl serve` refuses to start

**You see** one of these:

> `PROWL is running and the API is serving, but the frontend bundle at <path> has not been built yet. Build it with:  npm --prefix frontend run build`

> `PROWL is running and the API is serving, but there is no frontend bundle directory at <path>. Nothing can be built into a directory that does not exist, so this is most likely a non-editable install, which carries no frontend tree at all. Point the server at an existing built bundle with --static-dir PATH.`

**Why.** The API is up but there is no built app to serve, or the directory is missing (typically a
non-editable install, which carries no frontend tree).

**What to do.** Run `npm --prefix frontend run build`, or point the server at an existing built bundle
with `--static-dir <path>`. Keep the server on its default loopback address; the [user guide](user-guide.md)
explains why not to bind it wider.

## PROWL.app: the drive is not connected

**You see**

> The drive holding PROWL is not connected

**Why.** The app points at a checkout on an external volume, and that volume is not mounted.

**What to do.** Connect the drive, then open PROWL again.

## PROWL.app: the Python environment is missing

**You see**

> PROWL's Python environment is missing

**Why.** The checkout has no `.venv/bin/prowl`, so there is nothing to launch.

**What to do.** Run `make setup` in `<repo>`, then open PROWL again.

## PROWL.app: the bundle is incomplete

**You see**

> This copy of PROWL.app is incomplete

**Why.** The bundle is missing a file it needs, usually because it was copied partially or built with an older script.

**What to do.** Rebuild it with `make app` in `<repo>` and replace the old copy.

## PROWL.app: macOS is blocking access to files

**You see** one of these:

> macOS is blocking PROWL from its drive

> macOS is blocking access to a file PROWL needs

**Why.** macOS privacy controls have not allowed PROWL to read the volume or the file. This is common after a rebuild, because macOS treats the rebuilt bundle as a new app.

**What to do.** Open System Settings > Privacy & Security > Files and Folders and allow PROWL. Full Disk Access is the alternative. Then open PROWL again.

## PROWL.app: PROWL cannot read a file it needs

**You see**

> PROWL cannot read a file it needs

**Why.** The file exists but its permissions or ownership do not let your user read it.

**What to do.** Check the ownership and mode of `<path>` (the dialog names it) and fix them, then open PROWL again.

## PROWL.app: the frontend is not built

**You see**

> The PROWL app is not built

**Why.** There is no built frontend bundle in the checkout.

**What to do.** Run `npm --prefix frontend ci`, then `npm --prefix frontend run build`, and open PROWL again.

## PROWL.app: the uploads folder is missing

**You see**

> The uploads folder is missing

**Why.** Browser uploads land in `<repo>/captures`, and that folder does not exist.

**What to do.** Run `mkdir <repo>/captures`, then open PROWL again.

## PROWL.app: no usable database

**You see** one of these:

> Choose a PROWL database

> Database not found

> Not a PROWL database

**Why.** The app opens the database you picked, then the remembered one, then `<repo>/prowl.db` if it is a PROWL database. A PROWL database opens read-only and has a session table. The empty 4 KB `prowl.db` in a fresh clone is not one, so first run shows "Not a PROWL database", and so does a file that is not an SQLite database at all. A remembered file that was moved or deleted shows "Database not found". The app never creates a database.

**What to do.** Use Choose Database... to pick an existing one. To make one, run `prowl ingest --db <path> <folder>`, then pick it.

## PROWL.app: PROWL could not open this database

**You see**

> PROWL could not open this database

**Why.** The file is an SQLite database, but PROWL could not read it: it is at an unknown schema revision, it is corrupt, another program holds a lock on it, or the disk returned an error. The dialog names the reason SQLite gave.

**What to do.** Choose Show Logs and read the last lines of `prowl.log` for the reason. Pick a different database, or re-ingest into a fresh one with `prowl ingest --db <path> <folder>`.

## PROWL.app: another program is using the port

**You see**

> Another program is using PROWL's port

**Why.** Something else is listening on the remembered port (8000 by default).

**What to do.** Find it with `lsof -nP -iTCP:<port> -sTCP:LISTEN` and quit it, or choose Use Another Port... to take the first free port in 8001-8009. A new port is a new browser origin, so browser-saved settings (probe disclosure, columns, map) do not carry over.

## PROWL.app: PROWL is already running on another database

**You see**

> PROWL is already running on another database

**Why.** A PROWL server you did not start with this app is serving a different database. The app never stops a server it did not start.

**What to do.** Quit that server, or use another port, then open PROWL again.

## PROWL.app: PROWL did not start

**You see**

> PROWL did not start

**Why.** The server exited or never reported ready. If the message says PROWL could not write its log file, the Logs folder for PROWL (`~/Library/Logs/PROWL`) is not a folder you can write to, so there is no `prowl.log` to read.

**What to do.** Choose Show Logs and read the end of `prowl.log` (in the Logs folder for PROWL) for the cause. If the log file could not be written, check the folder with `ls -ld ~/Library/Logs/PROWL`, fix its owner or permissions (or move aside a file of that name), then open PROWL again.

## PROWL.app: the server stopped unexpectedly

**You see**

> PROWL's server stopped unexpectedly

**Why.** The server the app started exited while the app was running. The alert shows its last log line.

**What to do.** Choose Show Logs, fix the cause, and open PROWL again.

## PROWL.app: attached to a server it did not start

**You see**

> PROWL is attached to a server it did not start

**Why.** Choose Database... was used while the app is attached to a server started elsewhere. The app will not switch a server it does not own.

**What to do.** Quit that server first, then use Choose Database....
