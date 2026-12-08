<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/prowl-logo-dark.svg">
  <img src="brand/prowl-logo.svg" alt="PROWL" width="200">
</picture>

# PROWL HTTP API reference

This is the hand-written reference for the HTTP API that `backend/app.py` serves. The API is
local and single-user: there is no authentication, and `prowl serve` binds to loopback by
default. Read the loopback warning in [the user guide](user-guide.md) before you change the
host the server listens on; this reference does not suggest exposing it.

**Every request must name a loopback host.** On loopback the server answers only requests whose
`Host` header is `127.0.0.1`, `localhost` or `[::1]` (any port). Anything else gets a plain-text
`400 Invalid host header` before any route runs. This stops a web page that points its own domain
at 127.0.0.1 (DNS rebinding) from reading the API. `prowl serve --host` with a non-loopback address
turns the check off, because the operator has then published the API on purpose.

There are 27 endpoints today. Each has exactly one entry below, headed by its method and path
in FastAPI's placeholder spelling (`{id}`, `{bssid}`). `tests/test_docs_drift.py` binds this
file to the application's route table in both directions: an endpoint the app serves and this
file omits fails, and so does an entry for an endpoint the app does not serve.

**`/openapi.json` is served but is not the reference.** FastAPI generates it in-process and it
works offline, but every route is registered with `response_model=None`, so it carries no
response schemas, and it cannot express this API's refusal semantics (which operand was refused,
what was accepted, who must act). `/docs` and `/redoc` are disabled on purpose, because they
load their assets from a public CDN and this tool must work with no network; both answer `404`.

## Conventions

**Refusals name the operand and never echo the value.** A refused request is answered with one
payload shape wherever the refusal comes from, the framework's own validation included:

```json
{
  "error": "unacceptable value for pqc",
  "tier": 2,
  "operand": "pqc",
  "accepted": ["broken_today", "quantum_vulnerable", "quantum_weakened", "pqc_safe", "unknown"]
}
```

`operand` says which parameter or body field was refused, `accepted` says what the route takes
(a list, or a sentence), and the caller's own value is never in the body. `tier` is the CLI
exit tier the failure corresponds to (`0` clean, `1` data-quality warnings, `2` usage or
structural failure), echoed as a field because the HTTP status code cannot be inverted back
into a tier. A body that is not valid for the model names operand `body` when it carries a key
the model does not allow.

**Status codes say who must act.**

| Status | When |
|--------|------|
| `200` | The request succeeded. For `POST /ingest` this includes tier 1: the rows landed and `warnings` is non-empty. |
| `201` | `POST /saved-queries` or `POST /reports` stored a new entry. |
| `204` | A `DELETE` removed an entry. The body is empty. |
| `400` | `POST /ingest` refused the caller's operand (named in the body). |
| `403` | A write came from a page that is not PROWL (see Writes from another page below). |
| `404` | The thing the path names does not exist (a session, network, saved query or report). An empty result is a `200`, never a `404`. |
| `409` | A conflict that retrying can clear: another ingest is in flight, or the database changed while a report ran. |
| `413` | The request body exceeded the size ceiling (`POST /ingest`). |
| `422` | A parameter or body field was refused. See the shape above. |
| `500` | The server's database or an unanticipated failure. A busy or locked database adds `"retryable": true`. |
| `507` | The server's disk is short of room (`POST /ingest` uploads). |

Every endpoint can answer `422` for a malformed path or query value and `500` for a structural
failure. The per-entry status lists below name the codes specific to that endpoint.

**Writes from another page.** Every `POST`, `PUT`, `PATCH` and `DELETE` refuses with `403` and
`{error, tier, operand: "origin"}` when the browser says the request came from a non-loopback
page: an `Origin` header that is not `127.0.0.1`, `localhost` or `::1` on any port, `Origin: null`,
or `Sec-Fetch-Site: cross-site`. The message is fixed: "this write came from a page that is not
PROWL; open PROWL at its own address and try again". Requests with no `Origin` header (the CLI,
scripts, `http.client`) are unaffected.

**The database path is resolved once, at startup**, by the same precedence the CLI uses
(`--db`, then `$PROWL_DB`, then `./prowl.db`). No endpoint accepts a database path.

**Responses over 500 bytes are gzipped** by the server. HTTP clients negotiate this on their
own; it matters only if you read the wire directly.

**Scope.** `GET /summary` is database-wide. `GET /networks/{bssid}` and `GET /query` read
across every session. Every other read is scoped to the one session its path names, and no
session figure is ever merged with a database total.

**Examples** in this file use invented values: `PROWL-DEMO-` network names, MAC addresses from
the documentation range, the session key `demo-harbor-loop-airodump-20260912-091400`, and `<lat>` / `<lon>`
for every coordinate. They are trimmed to the fields under discussion, and the `*_utc` timestamps of saved queries and reports are shown without the fractional seconds the server adds.

## Routes that serve the app

Three routes carry the browser application rather than the API. They are not API endpoints and
have no entry in the form below.

| Route | What it does |
|-------|--------------|
| `GET /` and `GET /app` | The single-page frontend's entry point (`index.html`, sent with `Cache-Control: no-store`). |
| `GET /app/{full_path:path}` | Every frontend deep link, plus the bundle's own files. A path that matches no file is answered with `index.html`, so a deep link survives a reload. |

The frontend lives under `/app` and the API does not, so `/sessions/{id}/map` is always the
GeoJSON route and `/app/sessions/1/map` is the frontend view. There is no catch-all at the
root, so a mistyped API path such as `/typo` answers a real JSON `404`.

If the bundle is not there, these routes answer `200` with a one-sentence page instead of a
blank screen. The wording differs because the remedies differ. A bundle directory that exists
but holds no build says:

> PROWL is running and the API is serving, but the frontend bundle at {path} has not been built yet. Build it with:  npm --prefix frontend run build

A bundle directory that is not there at all says:

> PROWL is running and the API is serving, but there is no frontend bundle directory at {path}. Nothing can be built into a directory that does not exist, so this is most likely a non-editable install, which carries no frontend tree at all. Point the server at an existing built bundle with --static-dir PATH.

`{path}` is the resolved directory, or `(no bundle directory was given to prowl serve)` when
none was supplied. The API keeps serving either way.

## Ingest

### `POST /ingest`

Ingest one session, from a folder the server can already see or from an upload, and return the
finished report. The request is synchronous: it blocks for the whole ingest, which on a real
drive is minutes. It mirrors `prowl ingest`; the same capture produces the same tier, warnings
and figures through either surface. The report carries a top-level `served` object
(`aps`, `placeholder_aps`, `placeholder_stations`): the networks the read layer shows, with the
null-BSSID pseudo-AP excluded, beside the engine's own row counts.

**Body** (`multipart/form-data`):

| Field | Type | Required | Meaning |
|-------|------|----------|---------|
| `name` | string | yes | The session name, validated the way the CLI validates it. |
| `folder` | string | one of | A server-side folder. It must resolve inside the capture root after symlinks are followed. Send an absolute path: a relative one is resolved from the server's working directory, not from the capture root, and is refused as outside the root. |
| `files` | file, repeatable | one of | The capture files to upload. |

Exactly one of `folder` and `files` is accepted. Both, or neither, is a `400` whose `operand` is
`folder+files:both-supplied` or `folder+files:neither-supplied`.

**The capture root** is `$PROWL_CAPTURE_ROOT`, or `./captures` when it is unset (a named
subdirectory, never the working directory itself). A `folder` outside it is refused naming the
folder operand, as is a folder under the root's `.staging` subtree.

**Uploads.** Each file is staged into `<capture-root>/.staging/<uuid>/`, ingested from there,
and the staging tree is removed whether the ingest succeeds, fails or is interrupted. A file is
accepted only if its name is a plain basename (no path separator, glob character or NUL), starts
with `{name}-`, and ends in one of 11 suffixes: `.meta`, `.sha256`, `.gpsjson` and `.kismet` (once per session), and `.cap`,
`.csv`, `.gps`, `_log.csv`, `.log.csv`, `_kismet.netxml`, `.kismet.netxml` (per increment, with
both filename variants because the collector and the integrity manifest spell two of them
differently). An upload holding both spellings of one increment's file is a `400` with operand
`upload filename`. Anything else is a `400` with operand `upload filename`, refused before the first byte is written. A `.kismet-journal`, `-wal` or `-shm` sidecar, or a `.kismet` that is not an SQLite database, is also a `400` with operand `upload filename`; a detected Kismet folder is ingested. A Kismet capture the reader refuses (missing tables or columns, a device record that is not JSON, or a file that changed while it was read) is a `400` with operand `collector` and nothing is written. Uploads use the
default interpolation thresholds and cannot replace a session that is already ingested: a
session already in the database is refused with a `409` before anything is written (see the
status table). Uploaded bytes are staged untouched.

**The size ceiling** defaults to 4 GiB and is set with `$PROWL_MAX_REQUEST_BYTES`. It is
enforced while the bytes arrive, so a request over it is a `413` naming the measured size. Before
anything is staged the server checks it has room on both the temporary-spool filesystem and the
capture root's.

**Response** (`200`), the ingest report:

| Field | Type | Meaning |
|-------|------|---------|
| `session_key` | string | The key the capture's own `.meta` declared. |
| `tier` | integer | `0` clean, `1` data-quality warnings. |
| `session` | object | This session's figures: `session_id`, `runs`, `stub_runs`, `files`, `files_verified`, `files_mismatch`, `gps_fixes`, `aps`, `self_aps`, `hidden_aps`, `security` (class to count), `clients`, `randomized_clients`, `clients_with_probes`, `sightings`, `positioned_track`, `pct_track`, `ap_estimates`, `has_track`, `track`, `interp`, `none`, `pct_interp`, `pct_none`. |
| `db_totals` | object | Database-wide figures: the interpolation block below plus `locally_admin_aps`, `top_vendors`, `vendor_resolved`, `vendor_locally_admin`, `vendor_unresolved`, `vendor_total`, and `native` / `pct_native` when the database holds Kismet native positions (absent otherwise). |
| `interpolation` | object | `interpolated` (boolean), then `gaps`, `gaps_used`, `skipped_len`, `skipped_speed`, `skipped_twisty`, `upgraded`, `sightings`, `track`, `interp`, `none`, `pct_track`, `pct_interp`, `pct_none`, `err_min_m`, `err_avg_m`, `err_max_m`, `ap_estimates`, `ap_estimates_track`, `ap_estimates_interp` (each integer or float, null when interpolation did not run). |
| `thresholds` | object | `max_gap` (seconds), `max_implied_mph`, `straight` (floats). |
| `warnings` | array of string | Empty at tier 0. |
| `beacons` | object or null | `parsed`, `plausible`, `implausible`, `no_beacon`, `multi_sample` (integers). |
| `kismet` | object or null | Required. Null for an airodump session; for a Kismet session, the disclosure block below. |

On a Kismet ingest `beacons` is null and means not applicable (beacon parsing does not run), and interpolation is not run either.

**The `kismet` block** (a Kismet session only). Counts and escaped labels, never a MAC, ESSID or coordinate.

| Field | Type | Meaning |
|-------|------|---------|
| `kismet_version` | string | The Kismet version that wrote the capture. |
| `db_version` | integer | The capture's database version. |
| `devices` | integer | All devices in the capture. |
| `aps`, `clients` | integer | Devices ingested as access points and as clients. |
| `not_ingested` | integer | Devices not ingested (the remainder). `aps + clients + not_ingested = devices`. |
| `located_aps`, `located_clients` | integer | Ingested devices placed at their strongest-signal fix. |
| `not_located` | integer | Ingested devices with no fix. |
| `sightings` | integer | Sightings written; `sightings_ap` and `sightings_client` split them by source. |
| `sightings_unlocated_devices` | integer | Sightings from devices that have no fix. |
| `packets` | integer | All packets in the capture. |
| `packets_not_ingested` | integer | Packets from remainder devices. |
| `packets_no_device` | integer | Packets whose source has no device record; `macs_no_device` counts those sources. |
| `packets_zero_mac` | integer | Packets from the all-zero source. |
| `packets_no_position` | integer | Packets with no usable position. |
| `types` | array | One row per Kismet type: `{kismet_type, destination, reason, warn, devices, located, packets}`. `kismet_type` is escaped capture text; `reason` is null for ingested types; `warn` is true for a type PROWL does not map. |
| `interpolation`, `beacons` | string | Fixed notes that the two passes did not run. |

```json
{
  "session_key": "demo-harbor-loop-airodump-20260912-091400",
  "tier": 0,
  "session": {
    "session_id": 1, "aps": 13, "clients": 4, "sightings": 261,
    "positioned_track": 245, "pct_track": 93.9, "has_track": true,
    "track": 245, "interp": 5, "none": 11
  },
  "db_totals": { "interpolated": true, "gaps": 3, "gaps_used": 1, "ap_estimates": 32 },
  "interpolation": { "interpolated": true, "gaps": 3, "gaps_used": 1, "pct_track": 93.9 },
  "thresholds": { "max_gap": 120.0, "max_implied_mph": 90.0, "straight": 1.6 },
  "warnings": [],
  "beacons": { "parsed": 33, "plausible": 33, "implausible": 0, "no_beacon": 4, "multi_sample": 0 }
}
```

**Status codes.**

| Status | Body |
|--------|------|
| `200` | The report above, at tier 0 or tier 1. Tier 1 is deliberately not a `4xx`: a `4xx` would suggest nothing landed, or invite a retry into the duplicate-session refusal. |
| `400` | `{error, tier, operand}`, plus `session_key` when the failure knew one. A glob metacharacter in the folder, a folder outside the capture root, an upload name or suffix outside the allowlist, both or neither of `folder` and `files`, or an identity the check refused. |
| `409` | `{error, tier, name}` where the error reads "another ingest or a session delete is in progress on this server; the request to ingest session '<name>' was declined rather than queued -- retry it once that finishes". The request is declined and never queued, because SQLite's five-second busy timeout inside the frozen engine cannot be raised from here. |
| `409` | `{error, tier, session_key}`: the session is already in the database (a repeat of a folder or an upload). The error says to delete the session from the session list and upload it again, or to quit PROWL and re-ingest with `prowl ingest --replace`. The two `409`s are told apart by the body: this one carries `session_key`, the in-flight one carries `name`. |
| `409` | `{error, tier, session_key}`: the capture is a duplicate by content (`DuplicateCaptureError`). The `session_key` is ANOTHER session that already holds the same `.kismet` content, not the key of the request, which is what tells it apart from the already-in-the-database `409` above. Nothing is written. |
| `413` | `{detail, measured_bytes, max_bytes}`. |
| `500` | The server's database: an unknown schema revision, a locked or corrupt file. |
| `507` | `{error, tier, path, needed_bytes, free_bytes}`, naming which filesystem was short and by how much. Not `413`, because sending less is not the remedy for a full disk. |

**A session already in the database is refused, not overwritten.** Like the CLI, the server checks
for the session before it calls the engine, inside the ingest lock; a repeat by folder or by upload
answers `409` with `{error, tier, session_key}` and writes nothing. The first copy is untouched and
the next ingest is not affected. The API has no replace: to re-ingest the session, run
`prowl ingest <folder> --db <this database> --replace` on the machine that holds the database.

## What the upload route's identity check does — and does not — prove

Both ingest routes run the same identity check before the engine is called: the capture's own
`.meta` declares a `session_id`, that declaration becomes `session.session_key`, and the check
refuses the ingest when the declared id does not belong to the name being ingested. **It does
not prove the same thing on the two routes, and it must not be described as though it did.**

On the **CLI**, the folder's `.meta` and the session name are two *independent* sources — the
collector wrote the `.meta`, the operator typed the name — so the check genuinely **arbitrates
between them**, and refuses a mislabeled capture folder against what the operator meant.

On the **upload route**, the `.meta` bytes and the declared name arrive in the same request from
the same caller. The check therefore proves only that **what that caller sent is internally
consistent with itself**, and nothing more. It does not establish that the caller was entitled
to that session identity, and it is **not** an intent check on this route. A caller who sends a
`.meta` and a name that agree passes it, whatever identity they chose.

**What was given up, and why.** A `session_key` authored by the server — from the declared name
plus the server's own UTC stamp, with the uploaded `session_id` ignored — could not be chosen by
the caller and would be trustworthy end to end. That guarantee was given up deliberately.
`ingest_session` takes no `session_key` parameter: the frozen engine derives the key internally
from the staged folder's own `.meta`, so server-authoring it is reachable only by rewriting that
staged `.meta` — and the `.meta` is itself one of the manifest's recorded source files, so a
rewritten one fails its own hash and the integrity badge would read short on the upload route
alone. It would also make the upload route's result differ from the folder route's, which this
phase's third success criterion forbids. Uploaded bytes are therefore staged untouched.

This paragraph is one of three places the same limitation is recorded — the others are the
docstring on `backend/ingest_service.py`'s converged ingest function and the phase's security
record — kept deliberately in step, and none of the three may read as broader than the guarantee.

## Sessions

### `GET /sessions`

Every session's card, in ingest order. A fresh database answers `[]`. Every figure on a card is
scoped to that session. The response carries no field naming the route a session was ingested
through, by design: the two routes produce identical rows.

**Parameters:** none.

**Response** (`200`): an array of session cards.

| Field | Type | Meaning |
|-------|------|---------|
| `session_id` | integer | The database id used in the other paths. |
| `session_key` | string | The key from the capture's `.meta`. |
| `name` | string | The display name: the operator's label when one is set (`PATCH /sessions/{id}`), else the engine's session name. The same display name is served wherever a session name appears (`session_name` on observations and query rows, the query fields list, the posture payload and report scopes), and the query builder's `session` sort follows it. |
| `session_label` | string or null | The operator's label, or null when none is set. Lets a card tell a labelled session from an unlabelled one. |
| `collector`, `start_utc`, `end_utc`, `ingested_utc`, `local_start` | string or null | Collector name and times (UTC with a trailing `Z`; `local_start` is the local wall-clock start). |
| `tz_offset_min` | integer or null | The capture's UTC offset in minutes, derived from the `.meta` stamp and `start=`; -240 (UTC-4) when it cannot be read, and the ingest's `warnings` then carries the notice (tier 1). |
| `has_track` | boolean | Whether the session has a GPS track. |
| `duration_s`, `distance_driven_m` | number or null | Route duration and distance. |
| `gps_gaps`, `airodump_restarts` | integer or null | Track gaps and capture restarts. |
| `aps`, `aps_5ghz`, `clients`, `gps_fixes` | integer | Counts for this session. `aps` is networks shown: the null-BSSID pseudo-AP is excluded. |
| `placeholder_aps` | integer | Placeholder BSSIDs (a null BSSID such as `00:00:00:00:00:00`) in this session, excluded from `aps`. |
| `placeholder_stations` | integer | Stations filed under those placeholders. They still count in `clients`. |
| `placeholder_bssids` | array of string | The placeholder BSSIDs this session holds as an AP row or files stations under, sorted, for linking to `GET /networks/{bssid}`. |
| `integrity` | object | `by_integrity` (state to count), `verified`, `verifiable`, `files`. |
| `positioning` | object | `session_id`, `has_track`, `sightings`, `track`, `interp`, `none`, `located`, `pct_track`, `pct_interp`, `pct_none`, `percent_located`. |

```json
[
  {
    "session_id": 1,
    "session_key": "demo-harbor-loop-airodump-20260912-091400",
    "name": "demo-harbor-loop-airodump", "session_label": null,
    "has_track": true,
    "aps": 13, "aps_5ghz": 13, "clients": 4, "gps_fixes": 664,
    "placeholder_aps": 0, "placeholder_stations": 0, "placeholder_bssids": [],
    "integrity": { "by_integrity": { "verified": 7, "not_listed": 1 }, "verified": 7, "verifiable": 7, "files": 8 },
    "positioning": { "sightings": 261, "track": 245, "interp": 5, "none": 11, "located": 250, "percent_located": 95.8 }
  }
]
```

**Status codes:** `200`.

### `GET /sessions/{id}`

One session's detail.

| Parameter | In | Type | Default | Allowed |
|-----------|----|------|---------|---------|
| `id` | path | integer | required | A `session_id` from `GET /sessions`. |

**Response** (`200`):

| Field | Type | Meaning |
|-------|------|---------|
| `card` | object | The session card exactly as `GET /sessions` serves it. Session figures are nested here so they cannot be mistaken for database totals. |
| `session`, `db_totals`, `interpolation` | null | Always null on a plain read: no database-wide pass runs, and the API does not invent zeros for it. |
| `track_states` | object or null | The states the GPS track crossed, computed once per request. `kind`, `entries` (each `{code, name, near_boundary, outside}`), `fixes`, `near_boundary_fixes`, `outside_fixes`, `tolerance_m`. |

```json
{
  "card": { "session_id": 1, "session_key": "demo-harbor-loop-airodump-20260912-091400", "name": "demo-harbor-loop-airodump", "aps": 13 },
  "session": null,
  "db_totals": null,
  "interpolation": null,
  "track_states": {
    "kind": "states",
    "entries": [ { "code": "XX", "name": "Example State", "near_boundary": false, "outside": false } ],
    "fixes": 664, "near_boundary_fixes": 0, "outside_fixes": 0, "tolerance_m": 250
  }
}
```

**Status codes:** `200`; `404` with `{error, operand: "session_id", tier}`; `422` for a non-integer `id`.

### `PATCH /sessions/{id}`

Set or clear a session's display label. The label is stored in a PROWL side table keyed by
`session_key`, so `session_key` and the engine's `name` never change and the label survives
`prowl ingest --replace` of the same session. The side table is created by the first rename.

**Body** (strict; both fields required, no others): `{ "session_key": string, "label": string }`.
`session_key` must be the live key at that id, so a stale tab cannot rename a session that reused
its id. `label` of `""` clears the label; any other value is refused, never altered, when it is
whitespace-only, holds control or invisible characters, or is over 80 characters.

**Response** (`200`): `{ session_id, session_key, name, session_label }`, where `session_label` is
the stored label or `null` after a clear.

**Status codes:** `200`; `403` with operand `origin` (see [Writes from another page](#conventions)
above); `404` with `{error, operand: "session_id", tier}` for an id outside the database's range;
`409` with operand `session_key` when the key is not the live key at that id or the id is not a
session, with the message `Session N is no longer "<session_key>". Reload the session list and select
again.`; `422` with operand `name` for an unacceptable label, or for a malformed or repeated-key body.

### `POST /sessions/impact`

The delete pre-check for a selection. It is read-only: it writes nothing and takes no snapshot.

**Body** (strict; no other keys): the same as `POST /sessions/delete`, `{ "sessions": [ { "id": int, "session_key": string }, ... ] }`
with 1 to 256 entries and each `id` appearing once, every `session_key` the live key at its id.

**Response** (`200`): `{ sessions, networks, clients, references, snapshots_kept }`.

- `sessions`: `[ { session_id, session_key, display_name } ]`, the label when one is set.
- `networks` and `clients`: `{ total, removed, kept }` for the whole selection at once. `removed`
  means seen only in the selection, so the delete would remove it. `kept` means also seen in at
  least one session outside the selection. Networks exclude the null-BSSID pseudo-AP and the
  broadcast address; clients are not filtered.
- `references`: `{ reports: [ { id, name, via_saved_query } ], saved_queries: [ { id, name } ] }`.
  `saved_queries` names every saved query that names a selected session in any session condition
  (`is`, `is_not` or `any_of`). `reports` names every report whose default scope names a selected
  session, or that uses such a saved query; in that case `via_saved_query` is the saved query's
  name, otherwise `null`.
- `snapshots_kept`: how many snapshots a delete keeps.

Nothing is edited. Referencing reports and saved queries keep refusing until their scope is edited.

**Status codes:** `200`; `403` with operand `origin`; `404` with `{error, operand: "session_id", tier}`
for an id outside the database's range; `409` with operand `session_key` when a pair is stale;
`422` for an empty, oversized, repeated-id, extra-key or repeated-key body.

### `POST /sessions/delete`

Delete one or many sessions. A single delete is a batch of one: there is one delete route.

**Body** (strict; no other keys): `{ "sessions": [ { "id": int, "session_key": string }, ... ] }` with 1 to
256 entries and each `id` appearing once. Every `session_key` must be the live key at its id, so a
stale tab can never delete a session that reused an id.

**What it does.** Under the ingest lock it verifies every pair, takes one snapshot of the database
beside it (`<db>.prowl-bak-<stamp>`), then removes every selected session in one transaction through
the same delete as `prowl ingest --replace`. The surviving networks' first and last seen are
recomputed, a tombstone is written for each session so old links say "deleted", and the labels of
the deleted sessions are removed. Capture files are never touched. Older snapshots are pruned to the
newest 5. Any failure rolls the whole batch back.

**Response** (`200`): `{ deleted: [ { session_id, session_key, display_name } ], snapshot, snapshots_kept }`,
where `snapshot` is the snapshot's file name.

**Status codes:** `200`; `403` with operand `origin`; `404` with `{error, operand: "session_id", tier}`
for an id outside the database's range; `409` `{error, tier, name}` reading `An ingest is running. Wait
for it to finish, then delete again.`; `409` with operand `session_key` when a pair is stale (nothing is
deleted and no snapshot is taken); `422` for an empty, oversized, repeated-id, extra-key or repeated-key
body; `500` when the database carries a beacon schema this PROWL does not know, with an error starting
`cannot delete:` (nothing was deleted).

### `GET /sessions/{id}/networks`

One page of a session's network table, plus the count of rows the filters match. The server
filters, sorts and pages; the browser never does. The UI's `size` URL parameter maps to this
route's `limit`.

| Parameter | In | Type | Default | Allowed |
|-----------|----|------|---------|---------|
| `id` | path | integer | required | A `session_id`. |
| `q` | query | string | none | Substring over ESSID, BSSID and vendor. Matched literally (`_` and `%` mean themselves), with Python's case folding. |
| `security` | query | string | none | Exact match on the stored security class. An unmatched value is a `200` with `total: 0`. |
| `band` | query | string | none | Exact match on the stored band. An unmatched value is a `200` with `total: 0`. |
| `hide_self` | query | boolean | `false` | Hides the operator's own kit when true. Off by default so the first view is never silently incomplete. |
| `pqc` | query | string | none | One of `broken_today`, `quantum_vulnerable`, `quantum_weakened`, `pqc_safe`, `unknown`. Anything else, the empty string included, is a `422`. |
| `sort` | query | string | `bssid` | `band`, `best_power`, `bssid`, `channel`, `essid`, `first_seen`, `last_seen`, `pqc`, `pqc_bits`, `pqc_nist`, `security_class`, `state`, `vendor`. Unknown is a `422`. |
| `dir` | query | string | `asc` | `asc` or `desc`. |
| `limit` | query | integer | `50` | `1` to `200`. |
| `offset` | query | integer | `0` | `0` or greater. |

The refusals run in this order and before the database is touched: `pqc`, `sort`, `dir`,
`limit`, `offset`. Only then is the session looked up. Every ordering is tie-broken so a row
cannot repeat on one page and vanish from another.

**Response** (`200`):

| Field | Type | Meaning |
|-------|------|---------|
| `rows` | array | Network rows, below. |
| `total` | integer | Rows the filters match, not the rows returned. |
| `limit`, `offset` | integer | Echoed. |
| `pqc_safe_allowlist_size` | integer | Size of the server's PQC-safe allowlist. |

A row: `bssid`, `essid` (null if hidden), `hidden`, `is_self`, `locally_admin` (booleans);
`channel` (integer or null, where the capture's `-1` is null), `band`, `security_class`,
`vendor` (strings or null; a randomized address is never looked up), `best_power` (integer or
null), `first_seen_utc` and `last_seen_utc` (epoch seconds, number or null); `est_lat`,
`est_lon`, `est_method`, `err_m` (the position estimate from the trusted GPS track, null when
there is none; `err_m` is set for interpolated positions, which are estimates and are flagged as
such by `est_method`); `pqc` (the verdict: `bucket`, `bits`, `bits_exact`, `nist`, `source`,
`cause` and the raw cipher, authentication and element fields); and `geo` (the state
attribution: `kind`, `code`, `name`, `candidates`, `position_in`, `includes_outside`,
`radius_m`, `position_err_m`, `tolerance_m`, `cause`).

```json
{
  "rows": [
    {
      "bssid": "00:00:0C:11:22:33",
      "essid": "PROWL-DEMO-Quay",
      "hidden": false, "is_self": false, "locally_admin": false,
      "channel": 1, "band": "2.4", "security_class": "wpa2",
      "vendor": "Cisco Systems, Inc", "best_power": -45,
      "est_lat": "<lat>", "est_lon": "<lon>", "est_method": "strongest_sighting", "err_m": null,
      "pqc": { "bucket": "quantum_weakened", "bits": 64, "bits_exact": true, "nist": "L1", "cause": "grover" },
      "geo": { "kind": "state", "code": "XX", "name": "Example State", "radius_m": 250 }
    }
  ],
  "total": 37, "limit": 50, "offset": 0, "pqc_safe_allowlist_size": 0
}
```

**Status codes:**

| Status | When |
|--------|------|
| `200` | A page, possibly empty. A session whose filters match nothing is `200` with `rows: []` and `total: 0`. |
| `404` | No such session (`operand: "session_id"`). |
| `422` | A refused parameter, naming it. |
| `500` | **One access point with a degenerate error radius takes the whole table down.** The per-row radius is derived from the one sighting that placed the AP, and the server refuses rather than guess when that sighting cannot be identified uniquely. The derivation runs inside the loop over the page, so every page and every ordering of this route answers `500`. The map and the posture page omit such an AP and count it instead; this table still refuses wholesale. This was re-checked against `backend/queries.py` and still holds. |

### `GET /sessions/{id}/map`

One session's map as a single GeoJSON `FeatureCollection`: the driven track and one point per
positioned network. Every coordinate comes from the trusted GPS track estimates, never from
airodump's own position, and no coordinate is rounded on this path.

| Parameter | In | Type | Default | Allowed |
|-----------|----|------|---------|---------|
| `id` | path | integer | required | A `session_id`. |

**Response** (`200`): a raw object, not a modelled one.

| Member | Type | Meaning |
|--------|------|---------|
| `type` | string | `FeatureCollection`. |
| `features` | array | One `kind: "ap"` Point feature per positioned network, then exactly one `kind: "track"` feature. |
| `unlocated_sightings` | integer | Sightings the engine could not place. |
| `unpositioned_aps` | integer | Networks missing from the map for want of a position. |
| `ambiguous_aps` | integer | Networks whose interpolated position has no unique error radius. They are not placed. |
| `placeholder_aps` | integer | Placeholder BSSIDs (null-BSSID pseudo-APs) left off the map. They are not networks. |

The counts are separate scopes and neither is derivable from the other:
`len(AP features) + ambiguous_aps + unpositioned_aps + placeholder_aps` is the session's engine AP row count. They are
**foreign members** of the collection (RFC 7946 allows them and gives a `FeatureCollection` no
`properties` member to hold them), and **Leaflet drops foreign members**. Read the counts
off the parsed JSON before handing it to `L.geoJSON`.

Every coordinate pair is `[longitude, latitude]`. The server checks this with two arms: the RFC
7946 domain, and the session's own GPS bounding box. A pair that fails either makes the whole
response a `500`, because the server built something it cannot vouch for.

An AP feature's `properties` are `kind`, `bssid`, `essid`, `hidden`, `is_self`,
`security_class`, `band`, `best_power`, `vendor`, `locally_admin`, `est_method` and `err_m`. The
track feature's `properties` are `kind` and `segments`; its geometry is a `MultiLineString`
split at every GPS gap, or `null` when the session has no usable segment.

```json
{
  "type": "FeatureCollection",
  "features": [
    {
      "type": "Feature",
      "properties": {
        "kind": "ap", "bssid": "02:00:0C:11:22:33", "essid": "PROWL-DEMO-Pier",
        "hidden": false, "is_self": false, "security_class": "open", "band": "2.4",
        "best_power": -58, "vendor": "Cisco Systems, Inc", "locally_admin": false,
        "est_method": "strongest_sighting", "err_m": null
      },
      "geometry": { "type": "Point", "coordinates": ["<lon>", "<lat>"] }
    },
    {
      "type": "Feature",
      "properties": { "kind": "track", "segments": 4 },
      "geometry": { "type": "MultiLineString", "coordinates": [[["<lon>", "<lat>"], ["<lon>", "<lat>"]]] }
    }
  ],
  "unlocated_sightings": 11,
  "unpositioned_aps": 5,
  "ambiguous_aps": 0,
  "placeholder_aps": 1
}
```

`est_method` tells a measured position from an estimated one, and `err_m` is the error radius
of an interpolated one. The map flags every estimate with its tier and radius.

**Status codes:** `200`; `404` (`operand: "session_id"`); `500` for a coordinate that fails the order check.

### `GET /sessions/{id}/pqc`

One session's post-quantum posture. Every figure is computed on the server at read time by the
same classifiers the network table uses, and every percentage comes from the server with the
rounding rule stated in the payload.

| Parameter | In | Type | Default | Allowed |
|-----------|----|------|---------|---------|
| `id` | path | integer | required | A `session_id`. |

**Response** (`200`):

| Field | Type | Meaning |
|-------|------|---------|
| `session_id`, `name`, `local_start` | integer, string, string or null | The session. |
| `aps`, `self_aps` | integer | Counts. |
| `beacons` | string | Whether beacons were parsed. |
| `truncated`, `unread_caps` | boolean | A partially read capture sets `truncated`. |
| `rounding` | string | The rounding rule applied to every `pct`. A denominator of zero gives `null`, never `0.0`. |
| `wpa_without_cipher_is_broken` | boolean | The rule used for WPA with no cipher. |
| `pqc_safe_allowlist_size` | integer | |
| `card_order` | array of string | The order the page renders its cards in. |
| `buckets` | array | `{bucket, count, pct}` for the five buckets. |
| `key_establishment` | object | `rows` and `families`, each `{key, count, pct}`. |
| `downgrade` | object | `sae`, `sae_pct_of_all`, `rows` (`{key, count, pct_of_subset, pct_of_all}`). |
| `legacy_ciphers` | object | `rows` of `{key, count, pct}`. |
| `broken` | object | `total`, `pct_of_all`, `rows`. |
| `vendors` | object | `total`, `pct_of_all`, `named`, `other`, `unknown_vendor`, `locally_administered`. |
| `pmf` | object | `state` (`parsed` or `not_parsed`), `rsn`, `rsn_pct_of_all`, `rows`. |
| `states` | object | `track_states` and per-state `rows` with a bucket breakdown. |
| `captured` | object | `state` plus `eapol_key`, `eapol_other`, `sae_commit`, `sae_confirm`, each `{frames, bssids}`. |

A session whose captures were never read has its PMF and captured-frame blocks `not_parsed`
with every figure `null`: not parsed is never zero. One ambiguous radius costs one row, not the
page.

```json
{
  "session_id": 1, "name": "demo-harbor-loop-airodump", "aps": 13, "self_aps": 0,
  "beacons": "parsed", "truncated": false, "unread_caps": false,
  "buckets": [
    { "bucket": "broken_today", "count": 4, "pct": 30.8 },
    { "bucket": "quantum_vulnerable", "count": 3, "pct": 23.1 },
    { "bucket": "quantum_weakened", "count": 6, "pct": 46.2 },
    { "bucket": "pqc_safe", "count": 0, "pct": 0.0 },
    { "bucket": "unknown", "count": 0, "pct": 0.0 }
  ],
  "pmf": { "state": "parsed", "rsn": 10, "rsn_pct_of_all": 76.9 }
}
```

**Status codes:** `200`; `404` with the same body as `GET /sessions/{id}`; `422` for a non-integer `id`.

### `GET /sessions/{id}/link`

The stale-link resolver the app asks before it shows a session view. `k` is the `session_key`
every app link carries. Ids are reused after the newest session is deleted, so the key, not the
id, proves which drive a link means. It never writes.

**Query:** `k` (optional): the session key. Given once, valid text, at most 2048 bytes.

**Response** (`200`): `{ state, session, tombstone, db }`.

- `state` is exactly one of:
  - `live`: with `k`, that key is live at this id; without `k`, a session is live here and no
    session was ever deleted from this id.
  - `moved`: `k` is live at a different id (a re-ingest, or `--replace` that changed the id);
    `session` is the live session at its new id.
  - `deleted`: `k` is not live but was deleted (without `k`: nothing is live here and an id
    was deleted); `tombstone` is the latest one. `session` is always `null`: the payload never
    names the session that now holds the id.
  - `interstitial`: no `k` (a legacy bookmark), a session is live here and an earlier session
    was deleted from this id; `session` is the current holder and `tombstone` the latest for the id.
  - `mismatch`: `k` is a key this database does not know, at an id another session holds, for
    example after `prowl restore`. `session` and `tombstone` are both `null`; the app shows
    "not found" and never the session at that id.
  - `missing`: nothing is live at this id (an out-of-range id also answers `missing`).
- `session`: `{ session_id, session_key, display_name, ingested_utc }` or `null`.
- `tombstone`: `{ id, session_key, label, deleted_utc }` or `null`.
- `db`: the database realpath, so the deleted page can show the `prowl restore --latest --db` command.

**Status codes:** `200`; `422` with operand `k` for a repeated, oversized or non-text `k`.

## Networks

### `GET /networks/{bssid}`

One access point's detail across **every** session it was seen in. This is how you ask "where
else did I see this?"; it is the one route besides `/query` that reads across sessions. The
global facts come back under their own keys and each per-session figure sits inside an element
of `observations`, with its own tier, radius, security class, band and power.

| Parameter | In | Type | Default | Allowed |
|-----------|----|------|---------|---------|
| `bssid` | path | string | required | Six colon-separated hex octets, either case. Anything else is a `422`, not a `404`. |
| `reveal_probes` | query | boolean | `false` | `true`, `1`, `on`, `yes` ask for the probed network names. `false`, `0`, `off`, or absent keeps them redacted. A non-boolean is a `422`. |

Redaction is the default and `reveal_probes` is the one sanctioned way to turn it off. Even with
`reveal_probes=true`, a randomized client's probes are withheld: the flag does not reveal them.

**Response** (`200`):

| Field | Type | Meaning |
|-------|------|---------|
| `bssid` | string | |
| `locally_admin` | boolean | |
| `vendor` | string or null | |
| `first_seen_utc`, `last_seen_utc` | number or null | Epoch seconds. |
| `observations` | array | One entry per session the AP was seen in. |

An observation: `session_id`, `session_key`, `session_name`, `essid`, `hidden`, `is_self`,
`channel`, `band`, `security_class`, `best_power`, `first_seen_utc`, `last_seen_utc`, `est_lat`,
`est_lon`, `est_method`, `err_m` (all null when unpositioned), `probes_redacted` (boolean),
`clients` (each `{mac, randomized, vendor, best_power, packets, first_seen_utc, last_seen_utc,
probes}` where `probes` is `{redacted, probes, essids}` and `essids` is null while redacted),
`uptime` (`state`, `uptime_s`, `samples`, `verdict`, `siblings_agree`, `readings`, `bound_s`),
and `pqc` (the network-table verdict plus `akms`, `pairwise`, `legacy_ciphers`, `open_path`,
`broken_paths`, `disagreement`).

```json
{
  "bssid": "00:00:0C:11:22:33",
  "locally_admin": false,
  "vendor": "Cisco Systems, Inc",
  "observations": [
    {
      "session_id": 1, "session_key": "demo-harbor-loop-airodump-20260912-091400", "session_name": "demo-harbor-loop-airodump",
      "essid": "PROWL-DEMO-Quay", "channel": 1, "band": "2.4", "security_class": "wpa2",
      "est_lat": "<lat>", "est_lon": "<lon>", "est_method": "strongest_sighting", "err_m": null,
      "probes_redacted": true,
      "clients": [],
      "uptime": { "state": "estimate", "samples": 1, "verdict": "unverified", "readings": [] },
      "pqc": { "bucket": "quantum_weakened", "akms": [ { "selector": "00-0F-AC:2", "name": "PSK", "kind": "psk" } ] }
    }
  ]
}
```

**Placeholder variant.** A placeholder BSSID (`00:00:00:00:00:00` or `FF:FF:FF:FF:FF:FF`) is not a
network and answers a different `200` body, marked `"placeholder": true` (a real network's body
carries `"placeholder": false`). Every network-shaped field is absent: no vendor, security, PQC,
power, channel, band, ESSID, uptime or position. It carries one entry per session, listing the
stations airodump-ng filed under the placeholder. Probes follow the same redaction as every client
(`reveal_probes`, randomized clients withheld). A placeholder with no row in the database still
answers `200`, with `sessions: []`. Any other unknown BSSID is the usual `404`.

```json
{
  "bssid": "00:00:00:00:00:00",
  "placeholder": true,
  "sessions": [
    {
      "session_id": 1, "session_key": "demo-harbor-loop-airodump-20260912-091400", "session_name": "demo-harbor-loop-airodump",
      "probes_redacted": true,
      "stations": [ { "mac": "02:00:0C:11:22:33", "randomized": true, "vendor": null, "best_power": -70, "packets": 3, "probes": { "redacted": true, "probes": 1, "essids": null } } ]
    }
  ]
}
```

**Status codes:** `200`; `404` only when no such network exists and the BSSID is not a placeholder (`operand: "bssid"`); a network that exists but has no position answers `200` with the position fields null. `422` for a malformed `bssid` or a non-boolean `reveal_probes`. `500` if an error-radius candidate set for this one network is degenerate.

## Database summary

### `GET /summary`

The whole database's figures for the session list's metric row. **Database-wide**, unlike every
session-scoped read. `aps` and `clients` are distinct counts (`aps` excludes the null-BSSID placeholders, and no field was added to this response): the engine deduplicates across
sessions, so summing session cards would count an AP seen on three drives three times.

**Parameters:** none.

**Response** (`200`): `sessions`, `aps`, `clients`, `sightings`, `track`, `interp` (integers),
`gps_coverage`, `pct_track`, `pct_interp` (numbers), `sessions_without_track` (integer) and
`snapshots_kept` (integer). `snapshots_kept` is a setting rather than a figure: how many
pre-delete, pre-replace and pre-restore snapshots PROWL keeps beside this database (the newest N;
older ones are pruned). An empty database answers real zeros, never `null` and never a refusal.

```json
{
  "sessions": 1, "aps": 13, "clients": 4, "sightings": 261,
  "track": 245, "interp": 5, "gps_coverage": 95.8,
  "pct_track": 93.9, "pct_interp": 1.9, "sessions_without_track": 0,
  "snapshots_kept": 5
}
```

**Status codes:** `200`. There is no `404`: the request carries nothing it could be wrong about.

## Server identity

### `GET /health`

Identifies a running PROWL server for PROWL.app. The launcher reuses a server only when `app` is
`prowl` and `db` equals its own database's realpath; a different `version` still reuses.

**Parameters:** none.

**Response** (`200`): exactly four fields and no others: `app` (the literal string `prowl`),
`version` (the installed package version, or `unknown`), `db` (the realpath of the database the
server opened) and `pid` (the server's process id).

```json
{"app": "prowl", "version": "0.1.0", "db": "/path/to/prowl.db", "pid": 12345}
```

The route carries no capture-derived text and is served at the API root, not under `/app`.

**Status codes:** `200`.

## Queries

A query is a version 1 JSON tree: a top-level `match` of `all` or `any` over groups, each group a
`match` over conditions of `{field, op[, value]}`.

```json
{
  "v": 1,
  "match": "all",
  "groups": [
    { "match": "all", "conditions": [ { "field": "security", "op": "is", "value": "wpa2" } ] }
  ]
}
```

The tree is validated by the server against one allowlist, served by `GET /query/fields`. It is
read-only: no field, operator or value from a request ever becomes SQL text.

### `GET /query/fields`

The query builder's one server-side allowlist. The frontend keeps no second list.

**Parameters:** none.

**Response** (`200`):

| Field | Type | Meaning |
|-------|------|---------|
| `version` | integer | The query tree version, `1`. |
| `fields` | array | `{key, type, ops, values}` for each queryable field (`ssid`, `bssid`, `vendor`, `channel`, `power`, `band`, `security`, `pqc`, `state`, `tier`, `hidden`, `self`, `randomized`, `session`, `first_seen`, `last_seen`). `values` is the closed vocabulary for an enum and null otherwise. |
| `sessions` | array | The live sessions: `{session_key, name, local_start}`. |
| `deleted_sessions` | array | The latest tombstone `{session_key, label, deleted_utc}` of every deleted session key that is not live now (newest first), so a condition row can say "Session deleted". Empty when nothing was ever deleted; a re-ingested key is no longer listed. |
| `state_names` | object | State code to name. |
| `limits` | object | `max_groups`, `max_conditions`, `max_value_chars`, `max_query_bytes`, `max_name_chars`. |
| `columns` | array | Result columns: `{id, sortable}`. |
| `sort_keys` | array of string | |
| `default_sort`, `default_dir` | string | `best_power` and `desc`. |

```json
{
  "version": 1,
  "fields": [
    { "key": "band", "type": "enum", "ops": ["is", "is_not", "any_of"], "values": ["2.4", "5", "unknown"] },
    { "key": "hidden", "type": "boolean", "ops": ["is_true", "is_false"], "values": null }
  ],
  "sessions": [ { "session_key": "demo-harbor-loop-airodump-20260912-091400", "name": "demo-harbor-loop-airodump", "local_start": "2026-09-12T09:14:00" } ],
  "limits": { "max_name_chars": 80 },
  "columns": [ { "id": "essid", "sortable": true } ],
  "default_sort": "best_power",
  "default_dir": "desc"
}
```

**Status codes:** `200`.

### `GET /query`

One page of a query over every session. Each row is a network-table row plus the session it
came from.

| Parameter | In | Type | Default | Allowed |
|-----------|----|------|---------|---------|
| `q` | query | string | required | The v1 query tree as JSON text. Missing or empty is a `422`. |
| `sort` | query | string | `best_power` | `band`, `best_power`, `bssid`, `channel`, `essid`, `first_seen`, `last_seen`, `pqc`, `pqc_bits`, `pqc_nist`, `security_class`, `session`, `state`, `vendor`. |
| `dir` | query | string | `desc` | `asc` or `desc`. |
| `limit` | query | string | `50` | A plain integer from `1` to `200`. Read as text and never coerced, so `1.0` is refused. |
| `offset` | query | string | `0` | A plain integer from `0`. |

A parameter given twice is refused naming it, with `accepted: "one value"`. The refusal order is
`q`, `sort`, `dir`, `limit`, `offset`, then the tree itself; all before the database is touched.

**Response** (`200`):

| Field | Type | Meaning |
|-------|------|---------|
| `rows` | array | Network rows as in `GET /sessions/{id}/networks`, each with `session_id`, `session_key` and `session_name` added. |
| `total` | integer | Rows the query matches. |
| `scope_total` | integer | Rows in the whole scope before the query. |
| `limit`, `offset` | integer | Echoed. |

```json
{
  "rows": [
    { "bssid": "00:00:0C:11:22:33", "essid": "PROWL-DEMO-Quay", "security_class": "wpa2",
      "session_id": 1, "session_key": "demo-harbor-loop-airodump-20260912-091400", "session_name": "demo-harbor-loop-airodump" }
  ],
  "total": 22, "scope_total": 37, "limit": 50, "offset": 0
}
```

**Status codes:** `200`; `422` with `{error, tier, operand, accepted}`, where `operand` is the exact path of the refused node (for example `groups[0].conditions[0].field`) and the caller's value is never in the body; `500` as for the network table when an error radius is ambiguous.

### `GET /query/export`

The whole result of a query as a CSV download, validated exactly as `GET /query` validates it, so
a refused query is the same `422` and no file.

| Parameter | In | Type | Default | Allowed |
|-----------|----|------|---------|---------|
| `q` | query | string | required | The v1 query tree as JSON text. |
| `sort` | query | string | `best_power` | As `GET /query`. |
| `dir` | query | string | `desc` | `asc` or `desc`. |
| `hide` | query | string | none | A comma list of hideable result columns: `session`, `bssid`, `vendor`, `channel`, `band`, `security_class`, `pqc`, `pqc_bits`, `pqc_nist`, `state`, `tier`, `first_seen`, `last_seen`, `best_power`. Absent or empty hides nothing. A repeat or an unknown column is a `422`. |
| `name` | query | string | none | Names the file. At most 80 characters; sanitised for the filename. |

**Response** (`200`): `text/csv; charset=utf-8`, RFC 4180, with a UTF-8 byte-order mark and
`Content-Disposition: attachment; filename="<name>-YYYY-MM-DD.csv"` (the date is UTC). Text cells
are first escaped, then guarded. Escaping: a control character is written as visible text, a
backslash followed by `x` and two hex digits; a bidirectional or other invisible format character
is a backslash followed by `u` and four hex digits (a backslash followed by `U` and eight digits
above the basic plane); a literal backslash is doubled. Escaping runs before the guard, so a
leading control character cannot hide a trigger. Guard: a text cell that begins with `=`, `+`,
`-`, `@`, tab, carriage return, line feed, `|`, `%`, or the full-width forms U+FF1D, U+FF0B,
U+FF0D or U+FF20 is prefixed with `'` against spreadsheet formula injection. Numeric cells are
not guarded. This is the one place an ESSID is altered on export; the stored value is unchanged.
The export never carries probes and never writes a coordinate.

**Status codes:** `200`; `422` as for `GET /query`, plus `hide` and `name`.

## Saved queries

A saved query is a named query tree plus a view (`hide`, `sort`, `dir`). The store lives in the
same database. Listing writes nothing, even on a database that has never saved one.

### `GET /saved-queries`

Saved queries, newest first.

**Parameters:** none.

**Response** (`200`): an array of `{id, name, updated_utc}`.

```json
[ { "id": 1, "name": "WPA2 networks", "updated_utc": "2026-10-07T12:00:00Z" } ]
```

**Status codes:** `200`.

### `POST /saved-queries`

Save a new named query. A name that already exists is a `422`, never an overwrite.

**Body** (`application/json`, strict: extra keys are refused, and so is a key repeated at any depth):

| Field | Type | Meaning |
|-------|------|---------|
| `name` | string | 1 to 80 characters, not blank, no control or invisible characters. Unique case-insensitively. |
| `query` | string | The v1 query tree as JSON text. |
| `view` | object | `{hide: [string], sort: string, dir: string}`. |

**Response** (`201`): the saved-query detail, as `GET /saved-queries/{id}` serves it.

**Status codes:** `201`; `422` for a refused tree or body (operand `body` for an extra or repeated key), and for a duplicate name with `{error, tier, operand: "name", accepted, existing_id, existing_name}`.

### `GET /saved-queries/{id}`

One saved query, re-validated against the live sessions on every read. A stored query is never
silently fixed: one naming a deleted session is `valid: false`.

| Parameter | In | Type | Default | Allowed |
|-----------|----|------|---------|---------|
| `id` | path | integer | required | An id from `GET /saved-queries`. |

**Response** (`200`):

| Field | Type | Meaning |
|-------|------|---------|
| `id`, `name` | integer, string | |
| `query` | string | The canonical query JSON text. |
| `view` | object | `{hide, sort, dir}`. |
| `created_utc`, `updated_utc` | string | UTC with a trailing `Z`. |
| `valid` | boolean | Whether the query validates now. |
| `refusal` | object or null | `{error, operand, deleted}` when `valid` is false. When a deleted session is the cause, `error` reads `Its session "<label>" was deleted on <date> (UTC).` and `deleted` is `{session_key, label, deleted_utc}`; otherwise `deleted` is null. |

A delete never edits a saved query: the stored text is unchanged and only this read refuses.

```json
{
  "id": 1,
  "name": "WPA2 networks",
  "query": "{\"groups\":[{\"conditions\":[{\"field\":\"security\",\"op\":\"is\",\"value\":\"wpa2\"}],\"match\":\"all\"}],\"match\":\"all\",\"v\":1}",
  "view": { "hide": [], "sort": "best_power", "dir": "desc" },
  "created_utc": "2026-10-07T12:00:00Z",
  "updated_utc": "2026-10-07T12:00:00Z",
  "valid": true,
  "refusal": null
}
```

**Status codes:** `200`; `404` with `{error, operand: "saved_query_id", tier}` (an id past the largest SQLite integer is also this `404`); `422` for a non-integer `id`.

### `PUT /saved-queries/{id}`

The explicit overwrite: replace `query` and `view` of an existing entry. The name stays.

**Body** (strict JSON): `query` (string, the v1 tree as JSON text) and `view` (`{hide, sort, dir}`).

**Response** (`200`): the saved-query detail.

**Status codes:** `200`; `404` (`operand: "saved_query_id"`); `422` for a refused tree or body.

### `PATCH /saved-queries/{id}`

Rename an entry.

**Body** (strict JSON): `name` (string, the same rules as `POST`).

**Response** (`200`): the saved-query detail.

**Status codes:** `200`; `404` (`operand: "saved_query_id"`); `422` for a refused name, including the duplicate-name `422` when another entry holds it.

### `DELETE /saved-queries/{id}`

Delete an entry. This removes only the saved query. It never touches capture data.

**Response** (`204`): an empty body.

**Status codes:** `204`; `404` (`operand: "saved_query_id"`); `422` for a non-integer `id`.

## Reports

A report is a stored definition only: a name, an ordered list of typed sections and a default
scope. Nothing rendered is ever stored; a run is recomputed from the live database. Saved
queries, reports and sessions (`POST /sessions/delete`) are the only things any route deletes. Nothing deletes capture data.

A definition is JSON text of this shape:

```json
{
  "v": 1,
  "default_scope": { "kind": "sessions", "sessions": ["demo-harbor-loop-airodump-20260912-091400"] },
  "sections": [
    { "type": "text", "text": "Notes" },
    { "type": "query", "saved_query_id": 1, "heading": null },
    { "type": "pqc" },
    { "type": "summary" },
    { "type": "compare", "radius_m": 150 }
  ]
}
```

A scope is `{"kind": "sessions", "sessions": [session_key, ...]}` or
`{"kind": "dates", "from": "YYYY-MM-DD", "to": "YYYY-MM-DD"}`. A section is one of `text`,
`query`, `pqc`, `summary` or `compare`, with exactly the keys shown. A `compare` section is
`{"type": "compare", "radius_m": <integer 50..300>}`: `radius_m` is required, an out-of-range
value is refused and never altered or echoed, and the definition stores no session keys (the
drives are the run's scope). The limits are served by
`GET /reports/limits`.

### `GET /reports`

Saved report definitions, newest first.

**Parameters:** none.

**Response** (`200`): an array of `{id, name, sections, updated_utc}`.

```json
[ { "id": 1, "name": "Demo report", "sections": 4, "updated_utc": "2026-10-07T12:00:00Z" } ]
```

**Status codes:** `200`.

### `POST /reports`

Save a new named report. A duplicate name is a `422`, never an overwrite.

**Body** (strict JSON, extra and repeated keys refused):

| Field | Type | Meaning |
|-------|------|---------|
| `name` | string | The same rules as a saved-query name. |
| `definition` | string | The definition above, as JSON text. |

**Response** (`201`): the report detail, as `GET /reports/{id}` serves it.

**Status codes:** `201`; `422` for a refused definition (the operand is the path of the refused node, never the value) or a duplicate name with `existing_id` and `existing_name`.

### `GET /reports/limits`

The limits the report editor states, served from the backend so the editor holds no second copy.

**Parameters:** none.

**Response** (`200`): `{max_sections, max_text_chars, max_name_chars}`.

```json
{ "max_sections": 32, "max_text_chars": 4000, "max_name_chars": 80 }
```

**Status codes:** `200`.

### `GET /reports/{id}`

One report, re-validated against the live sessions on every read.

| Parameter | In | Type | Default | Allowed |
|-----------|----|------|---------|---------|
| `id` | path | integer | required | An id from `GET /reports`. |

**Response** (`200`): `id`, `name`, `definition` (the canonical JSON text), `created_utc`,
`updated_utc`, `valid` (boolean) and `refusal` (`{error, operand, deleted}` or null). A report
naming a since-deleted session is `valid: false`, never an error. When its default scope names a
deleted session, `error` reads `Report "<name>" can't run. Its session "<label>" was deleted on
<date> (UTC).` and `deleted` is `{session_key, label, deleted_utc}`; any other refusal has a null
`deleted`. A delete never edits a report.

```json
{
  "id": 1,
  "name": "Demo report",
  "definition": "{\"default_scope\":{...},\"sections\":[...],\"v\":1}",
  "created_utc": "2026-10-07T12:00:00Z",
  "updated_utc": "2026-10-07T12:00:00Z",
  "valid": true,
  "refusal": null
}
```

**Status codes:** `200`; `404` with `{error, operand: "report_id", tier}`; `422` for a non-integer `id`.

### `GET /reports/{id}/run`

Run a report and return the run model, recomputed from the live database and read-only.

| Parameter | In | Type | Default | Allowed |
|-----------|----|------|---------|---------|
| `id` | path | integer | required | A report id. |
| `scope` | query | string | the report's stored default scope | A scope as JSON text, at most 2048 bytes. |
| `compare_to` | query | string | none | A second scope as JSON text, at most 2048 bytes, to compare against. |

Each of `scope` and `compare_to` may appear at most once. A stored definition that no longer
validates is a `422`. The stored default scope's liveness is checked only when no `scope` is
given.

**Response** (`200`):

| Field | Type | Meaning |
|-------|------|---------|
| `report` | object | `{id, name, updated_utc, section_count}`. |
| `generated_utc` | string | |
| `scope` | object | `{kind, from, to, sessions, undatable}`; `sessions` and `undatable` hold `{session_key, name, local_start}`. |
| `compare_to` | object or null | The same shape. |
| `sections` | array | One per definition section: `index`, `type`, `heading`, `text`, `saved_query_id`, `saved_query`, then `a` and `b` sides (`status` of `ok`, `refused`, `no_sessions`, `empty_scope` or `no_match`, with `as_of`, `outside_scope`, `refusal`, `query`, `posture`, `summary`), `deltas`, `delta_note` and `parse_note`. `b`, `deltas`, `delta_note` and `parse_note` are null without `compare_to`. A section also carries `radius_m` (the pinned coverage radius of a `compare` section, null for every other type). |

```json
{
  "report": { "id": 1, "name": "Demo report", "updated_utc": "2026-10-07T12:00:00Z", "section_count": 4 },
  "generated_utc": "2026-10-07T12:00:05Z",
  "scope": { "kind": "sessions", "from": null, "to": null,
             "sessions": [ { "session_key": "demo-harbor-loop-airodump-20260912-091400", "name": "demo-harbor-loop-airodump", "local_start": "2026-09-12T09:14:00" } ],
             "undatable": [] },
  "compare_to": null,
  "sections": [ { "index": 1, "type": "text", "heading": null, "text": "Notes", "a": null, "b": null } ]
}
```

**Cross-session section.** A `compare` section ignores `compare_to`: it renders once from `scope`,
`b` and `deltas` stay null and `delta_note` is `"scope_only"` (other sections keep their A/B
deltas). Its side `a` carries `cross_session`, null on every other side:

| Field | Meaning |
|-------|---------|
| `sessions` | `[{session_key, label, role}]`, role `baseline` (earliest start) or `comparison`. |
| `coverage_radius_m`, `radius_is_default` | The pinned radius used and whether it is the default. |
| `headline`, `comparability` | The same objects `GET /compare/networks` serves for the same drives and radius. |
| `changes` | Security changes in the served order, each `{bssid, essid, hidden, security_from, security_to, security_direction}`, at most 200 (`MAX_REPORT_CHANGES`). |
| `changes_total`, `changes_more`, `capped` | The full count, how many are not listed (`changes_total` minus the listed count, computed by the server) and whether the list was cut. |
| `unavailable` | Null, or `{reason, drive_count, label, session_key}`. |

`unavailable.reason` is `drive_count` (fewer than 2 or more than 8 drives in scope; `drive_count`
is served, 0 included) or `unordered` (a drive has no start time; `label` and `session_key` name
it). The rest of the report still runs.

A report whose default scope names a deleted session is a `422` whose error is the sentence above
and whose body carries `deleted`. A query section whose saved query names a deleted session is not a
run failure: that section's side is `refused` with `refusal.kind` `invalid`, `refusal.error` reading
`Saved query "<name>" can't run. Its session "<label>" was deleted on <date> (UTC).` and
`refusal.deleted` set (null for every other section refusal).

**Status codes:** `200`; `404` (`operand: "report_id"`); `409` with `{error, operand: "report", tier}` where the error reads "the database changed while the report ran; run it again"; `422` for a stored definition that no longer validates, a refused `scope` or `compare_to` (operand `scope` or `compare_to`, with a path) or a repeated parameter.

### `GET /reports/{id}/export`

The same run model as one self-contained HTML file. It is built from the same code as the run, so
the page and the file cannot disagree. The file holds no script and no URL.

Parameters are those of `GET /reports/{id}/run` (`id`, `scope`, `compare_to`).

**Response** (`200`): `text/html; charset=utf-8`, with

- `Content-Disposition: attachment; filename="<name>-YYYY-MM-DD.html"` (the date is UTC),
- `X-Content-Type-Options: nosniff`,
- `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; sandbox`.

Capture-derived names in the file use the same escape as the CSV export (control and invisible
characters as visible escape text, backslashes doubled) and are wrapped for display; the stored
names are unchanged.

The file never carries probes. Its provenance block records the redaction state: probed network
names are stated as redacted, because no section in a report includes probes.

**Status codes:** as for the run: `200`, `404`, `409`, `422`. A refusal carries no file.

### `PUT /reports/{id}`

The explicit overwrite: replace the `definition` of an existing report. The name stays.

**Body** (strict JSON): `definition` (string, the definition as JSON text).

**Response** (`200`): the report detail.

**Status codes:** `200`; `404` (`operand: "report_id"`); `422` for a refused definition.

### `PATCH /reports/{id}`

Rename a report. A name another report holds is a refusal, never an overwrite.

**Body** (strict JSON): `name` (string).

**Response** (`200`): the report detail.

**Status codes:** `200`; `404` (`operand: "report_id"`); `422` for a refused name, including the duplicate-name `422` with `existing_id` and `existing_name`.

### `DELETE /reports/{id}`

Delete a report. This removes only the stored definition. It never touches capture data.

**Response** (`204`): an empty body.

**Status codes:** `204`; `404` (`operand: "report_id"`); `422` for a non-integer `id`.

## Compare

Cross-session comparison is read-only and keyed by `session_key`, never by `id`. The baseline is
the earliest selected drive by `start_utc`; every other drive is a comparison. One definition of
the statuses is shared by every compare route and by the reports.

### `GET /compare/networks`

One page of networks across 2 to 8 drives, one row per BSSID, each with a status and the
coverage evidence behind it.

| Parameter | In | Type | Default | Allowed |
|-----------|----|------|---------|---------|
| `scope` | query | string | required | A scope as JSON text, `{"kind": "sessions", "sessions": [...]}`, naming 2 to 8 drive keys. |
| `baseline` | query | string | the earliest drive | The key of the earliest selected drive; any other key is a `422`. |
| `radius_m` | query | integer text | `150` | `50` to `300`. Refused outside that range, never clamped; a value between the UI stops (for example `175`) is accepted as given. The default is a low-confidence guess, so the response always reports it. |
| `randomized` | query | string | `exclude` | `exclude`, `include` or `only`. |
| `hide_self` | query | boolean | `false` | Drops the operator's own kit before classification. |
| `status` | query | string | none | `persisting`, `changed`, `gone`, `not_re_surveyed`, `new` or `first_observed`. |
| `sort` | query | string | `bssid` | `bssid`, `essid`, `status`, `security_class`, `band`, `channel`, `best_power`, `seen_count` or `security_change`. `status` sorts by rank: gone, new, changed, not_re_surveyed, first_observed, persisting; ties break by BSSID ascending in both directions. `security_change` ascending puts downgrades first (worst destination, then biggest drop, then BSSID), then same-tier changes, then upgrades, each group by BSSID; `desc` reverses the groups; rows that are not `changed` always come last. |
| `dir` | query | string | `asc` | `asc` or `desc`. |
| `limit` | query | integer text | `50` | `1` to `200`. |
| `offset` | query | integer text | `0` | `0` or greater. |
| `bssid` | query | string | none | An exact match on one network, in six-octet colon form (either case). Refused `422` with operand `bssid` when malformed, and the value is never echoed. The headline is unaffected by it. |

Each parameter may appear at most once. The check runs first, over all eleven names.

A network is positioned from the drive's trusted GPS track, never from a single estimate averaged
across drives. A baseline network that no comparison drive re-surveyed is `gone` only when a
comparison drive's real track covered its position; otherwise it is `not_re_surveyed`. The
coverage corridor is the drive's driven steps widened by `radius_m`. A step joins two consecutive
fixes only when they are no more than 3 seconds apart (`GPS_GAP_S`) and the implied speed is within
the engine's 90 mph cap. A fix counts only as an endpoint of such a step, so a lone fix or a GPS
glitch the speed cap rejects covers nothing. The corridor is therefore the drawn track less any step
the speed cap rejects; a position near a rejected step or a gap is reported as `track_gap`.

Randomized (locally administered) addresses are a separate bucket. They are never counted in a
status headline. The bucket is present and identical under every `randomized` value, and the
default `exclude` hides their rows.

**Response** (`200`):

| Field | Type | Meaning |
|-------|------|---------|
| `rows` | array | `bssid`, `essid`, `hidden`, `channel`, `band`, `security_class`, `best_power`, `vendor` (the stored OUI vendor of the observation drive's row, copied and never looked up; null where the engine stored none, including every randomized address), `status`, `randomized`, `is_self`, `seen_in` (session keys, earliest first), `seen_count`, `varies` (any of `essid`, `channel`, `band`, `security_class`), `security_from`, `security_to`, `security_direction` (`downgrade`, `upgrade` or `same_tier` on a `changed` row, null on every other row), `gone_evidence`, `new_evidence`, `coverage` and `observation`. |
| `total` | integer | Rows after the filters, not the page length. |
| `limit`, `offset` | integer | The page asked for. |
| `headline` | object | `persisting`, `changed`, `gone`, `not_re_surveyed`, `new`, `first_observed`, each `{count, of, of_label}` (`changed` also carries `downgrades`, the downgrade subset of `changed` over the same pool and denominator; the UI never computes it); `union` `{count, of_label}`; `randomized` `{count, of, of_label, by_session}`; `security_explained` `{count, of, of_label, by_category}` (security differences explained by the collector and not compared; `by_category` always carries all five category codes); `self_excluded`. Always over the full union, not the page. |
| `comparability` | array | `{kind, session_keys, detail}`; `kind` is one of `coverage_radius`, `band_differs`, `no_track`, `no_route` (a Kismet drive with no GPS route), `setup_differs`, `bands_from_channels`, `bands_not_recorded`, `tz_default` or `collector_differs`. |
| `coverage_radius_m` | integer | The radius used. |
| `radius_is_default` | boolean | True when the radius was not chosen. |
| `sessions` | array | `{session_key, label, start_utc, role}`; `role` is `baseline` or `comparison`. |

`coverage` is null for `persisting` and `changed`. Otherwise it is `{reason, radius_m, tested_at,
by_session}`. `reason` is one of eight codes, best evidence first: `no_position`,
`position_uncertain`, `band_unknown`, then `covered`, or the best doubt across the drives
(`band_not_captured`, `track_gap`, `out_of_radius`, `no_track`). `observation` is the one drive's
estimate the row is drawn from: a track-tier estimate first, then the latest drive. It governs the
position, tier and `err_m` only. On a `changed` row, `security_class` is the latest drive's value,
which equals `security_to`. On a row whose security difference the collector explains (a
`security_class` entry in `not_comparable`), `security_class` is the class from the drive the
entry does not name, because the named drive holds the incomplete record. That entry also
carries `from_class` and `to_class`, the baseline side's and the comparison side's classes;
every other `not_comparable` entry carries both as null. `security_from`, `security_to` and
`security_direction` stay null on such a row, so it is never counted as a change or a
downgrade. A security class of `unknown` on either side is never a change: the row
is `persisting` with `security_class` in `varies`.

`tz_default` is derived by replaying the offset read from the stored `.meta` file name and the
drive's `start_utc`; it names a drive whose offset could not be read and fell back to the default.

```json
{
  "rows": [
    {
      "bssid": "00:00:0C:11:22:33", "essid": "demo-net", "hidden": false, "channel": 6,
      "band": "2.4", "security_class": "wpa2", "best_power": -60, "status": "gone",
      "randomized": false, "is_self": false,
      "seen_in": ["demo-harbor-loop-airodump-20260912-091400"], "seen_count": 1, "varies": [],
      "security_from": null, "security_to": null, "security_direction": null,
      "gone_evidence": ["demo-harbor-loop-kismet-20260919-092000"], "new_evidence": [],
      "coverage": { "reason": "covered", "radius_m": 150,
                    "tested_at": { "session_key": "demo-harbor-loop-airodump-20260912-091400", "est_method": "strongest_sighting", "err_m": null },
                    "by_session": { "demo-harbor-loop-kismet-20260919-092000": "covered" } },
      "observation": { "session_key": "demo-harbor-loop-airodump-20260912-091400", "est_lat": "<lat>", "est_lon": "<lon>",
                       "est_method": "strongest_sighting", "err_m": null }
    }
  ],
  "total": 1, "limit": 50, "offset": 0,
  "headline": {
    "persisting": { "count": 0, "of": 1, "of_label": "non-randomized networks in the baseline" },
    "changed": { "count": 0, "of": 1, "of_label": "non-randomized networks in the baseline", "downgrades": 0 },
    "gone": { "count": 1, "of": 1, "of_label": "non-randomized networks in the baseline" },
    "not_re_surveyed": { "count": 0, "of": 1, "of_label": "non-randomized networks in the baseline" },
    "new": { "count": 0, "of": 0, "of_label": "non-randomized networks seen only in comparison drives" },
    "first_observed": { "count": 0, "of": 0, "of_label": "non-randomized networks seen only in comparison drives" },
    "union": { "count": 1, "of_label": "distinct networks across the selected drives" },
    "randomized": { "count": 0, "of": 1, "of_label": "distinct networks across the selected drives", "by_session": {} },
    "self_excluded": false
  },
  "comparability": [ { "kind": "coverage_radius", "session_keys": ["demo-harbor-loop-airodump-20260912-091400", "demo-harbor-loop-kismet-20260919-092000"], "detail": "150 m (default)" } ],
  "coverage_radius_m": 150, "radius_is_default": true,
  "sessions": [
    { "session_key": "demo-harbor-loop-airodump-20260912-091400", "label": "demo-harbor-loop-airodump", "start_utc": "2026-09-12T13:14:00Z", "role": "baseline" },
    { "session_key": "demo-harbor-loop-kismet-20260919-092000", "label": "demo-harbor-loop-kismet", "start_utc": "2026-09-19T13:20:00Z", "role": "comparison" }
  ]
}
```

**Status codes:** `200`; `400` for a foreign `Host` header; `404` for an unknown key
(`operand` is `scope.sessions[i]`, and the key is never echoed); `422` for a repeated parameter,
an unknown `randomized`, `status`, `sort` or `dir` token, a `radius_m` outside `50` to `300` or not
plain integer text, a bad `limit` or `offset`, a refused `scope` (not kind `sessions`, or not 2 to
8 keys), a deleted drive (the body carries `deleted`), a drive with no start time (`operand`
`scope`), or a `baseline` that is not the earliest selected drive (`operand` `baseline`).

### `GET /compare/map`

The comparison as one GeoJSON `FeatureCollection`, never paged (the map needs every marker).

Parameters are those of `GET /compare/networks`, by reference, minus `status`, `sort`, `dir`,
`limit` and `offset`: `scope`, `baseline`, `radius_m`, `randomized` and `hide_self`. Both routes
share one request check and one classifier, so they refuse identically.

There is one `ap` feature per placeable BSSID, drawn at the one drive's estimate named by its
`observation`. The coordinates, `est_method` and `err_m` are copied unchanged from that drive's
own map data: no position is ever averaged across drives. `gone` and `not_re_surveyed` features
sit at the baseline estimate. `randomized` filters features as on the networks route, and the
headline bucket is unchanged.

| Feature property | Meaning |
|------------------|---------|
| `kind` | `ap` or `track`. |
| `bssid`, `essid`, `hidden`, `security_class`, `band`, `vendor`, `randomized`, `is_self` | As on the networks route. |
| `session_key` | The drive the position comes from. |
| `est_method`, `err_m` | The position tier and error radius. A track-tier point sits on a GPS fix of `session_key` and has a null `err_m`; an interpolated point is not on a fix and carries a non-null `err_m`. |
| `best_power` | The observation drive's own strongest signal for the BSSID, from the same map row as the coordinates; never a max or mean across drives (D-477). |
| `coverage`, `security_from`, `security_to`, `varies` | Copied verbatim from the classified networks row, never recomputed (D-441, D-477). |
| `security_direction` | Copied verbatim from the classified networks row (D-511): `downgrade`, `upgrade`, `same_tier` or null. |
| `status`, `seen_in` | As on the networks route. |

There is also one `track` feature per selected drive, `{kind, session_key, segments}`. Its geometry
is a `MultiLineString` of the drive's drawn track, or null exactly when `segments` is `0`.

Every feature is checked against the RFC 7946 coordinate domain and against the `gps_fix` bounds
of its own `session_key`, never a union box. A feature outside its own drive's bounds fails the
request through the same structural error as the single-session map.

Top-level members besides `features`:

| Field | Type | Meaning |
|-------|------|---------|
| `omitted` | object | Keyed by `session_key`: `{ambiguous, unpositioned, placeholder, unlocated_sightings}` from that drive's own map data. `ambiguous` counts only APs ambiguous in that drive that no selected drive can place; they are never drawn. |
| `ambiguous_placed_elsewhere` | object | Keyed by `session_key`: APs ambiguous in that drive that another drive places. They are drawn from that drive and are not omitted anywhere. A drive's `omitted.ambiguous`, `ambiguous_placed_elsewhere`, `unpositioned`, `placeholder` and its own placeable APs sum to its `ap_session` count. |
| `headline`, `comparability`, `coverage_radius_m`, `radius_is_default` | | As on the networks route. |
| `sessions` | array | Exactly the networks route's `{session_key, label, start_utc, role}`; no internal id. |

```json
{
  "type": "FeatureCollection",
  "features": [
    { "type": "Feature",
      "properties": { "kind": "ap", "bssid": "00:00:0C:11:22:33", "essid": "demo-net", "hidden": false,
                      "security_class": "wpa2", "band": "2.4", "vendor": null, "randomized": false,
                      "is_self": false, "session_key": "demo-harbor-loop-airodump-20260912-091400",
                      "est_method": "strongest_sighting", "err_m": null, "status": "gone",
                      "seen_in": ["demo-harbor-loop-airodump-20260912-091400"] },
      "geometry": { "type": "Point", "coordinates": ["<lon>", "<lat>"] } },
    { "type": "Feature",
      "properties": { "kind": "track", "session_key": "demo-harbor-loop-airodump-20260912-091400", "segments": 1 },
      "geometry": { "type": "MultiLineString", "coordinates": [ [ ["<lon>", "<lat>"], ["<lon>", "<lat>"] ] ] } },
    { "type": "Feature",
      "properties": { "kind": "track", "session_key": "demo-harbor-loop-kismet-20260919-092000", "segments": 0 },
      "geometry": null }
  ],
  "omitted": {
    "demo-harbor-loop-airodump-20260912-091400": { "ambiguous": 0, "unpositioned": 0, "placeholder": 0, "unlocated_sightings": 0 },
    "demo-harbor-loop-kismet-20260919-092000": { "ambiguous": 0, "unpositioned": 0, "placeholder": 0, "unlocated_sightings": 0 }
  },
  "ambiguous_placed_elsewhere": { "demo-harbor-loop-airodump-20260912-091400": 0, "demo-harbor-loop-kismet-20260919-092000": 0 },
  "sessions": [
    { "session_key": "demo-harbor-loop-airodump-20260912-091400", "label": "demo-harbor-loop-airodump", "start_utc": "2026-09-12T13:14:00Z", "role": "baseline" },
    { "session_key": "demo-harbor-loop-kismet-20260919-092000", "label": "demo-harbor-loop-kismet", "start_utc": "2026-09-19T13:20:00Z", "role": "comparison" }
  ]
}
```

**Status codes:** as for the networks route, plus `500` when a feature fails the per-drive
coordinate guard.
### `GET /compare/export`

The whole filtered and sorted comparison as a CSV download (CMP-08, CMP-10). The file is never
assembled in the browser.

Parameters are those of `GET /compare/networks` minus `limit` and `offset`, plus `hide`:
`scope`, `baseline`, `radius_m`, `randomized`, `hide_self`, `status`, `sort`, `dir`, `bssid` and
`hide`. `hide` is a comma list of the hideable display columns `essid`, `status`,
`security_class`, `band`, `channel`, `best_power`, `vendor` and `drives`. The empty string means
nothing hidden; a duplicate or unknown id is refused.

Refusal order, all the JSON `422` with no value echoed (never a CSV): a repeated parameter over
the ten names, then the `randomized`, `status`, `sort` and `dir` vocabularies, then the `bssid`
shape, then `hide`, then the shared request checks (`radius_m`, `scope`, an unknown key `404`,
a deleted drive).

Response: `text/csv; charset=utf-8`, RFC 4180 with CRLF line ends and a leading BOM. Every cell
and every header is neutralised by the same cell rule as `GET /query/export`, so a hostile ESSID
or drive label is inert in a spreadsheet. `Content-Disposition` is an attachment named
`compare-<n>-drives-r<radius>-YYYY-MM-DD.csv`.

Columns: the display columns in table order minus the hidden ones; then the evidence columns
`status`, `security_from`, `security_to`, `security_direction`, `security_not_compared`,
`security_not_compared_from`, `security_not_compared_to` and `randomized`; then one column
per drive headed `<letter> <label> [<session_key>]` holding `seen`, a coverage reason code or
blank; then `coverage_reason`, `coverage_radius_m`, `radius_is_default` and `baseline_key`. The
radius and baseline repeat on every row. There is no probe column and no probe text is ever
written. `security_not_compared` holds the reviewed category code when a security difference is
explained by the collector, otherwise blank. `security_not_compared_from` and
`security_not_compared_to` hold the two classes that disagreed on such a row, the baseline side's
then the comparison side's, otherwise blank; `security_from`, `security_to` and
`security_direction` stay blank on it.

There is no row cap: the file holds the whole filtered view, bounded by the 8-drive limit.

**Status codes:** `200`, `404` for an unknown drive key, `422` for a refused parameter.

