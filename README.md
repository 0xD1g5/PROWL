<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/prowl-logo-descriptor-dark.svg">
  <img src="docs/brand/prowl-logo-descriptor.svg" alt="PROWL" width="360">
</picture>

# PROWL
Passive Reconnaissance Of Wireless Landscape.

## What PROWL is

PROWL is a local-first, single-user application that ingests wireless survey (war-driving)
capture sessions and turns them into a queryable, mapped, vendor-tagged picture of the RF
landscape along a drive. A session is a set of airodump-ng increments (or a Kismet log) plus an
independent `gpspipe -w` GPS track. PROWL positions every sighting from that track, deduplicates
networks and clients across sessions, resolves vendors offline, and presents a session list, a
network table and a route map, with PQC posture, query and report pages beside them. It runs on one
machine, with no account and no server to deploy.

It is for the operator who drove the route and needs to review, filter and hand off what was seen.

## Positions come from the GPS track

**Core value:** every network on the map is positioned from the trusted GPS track, never from
airodump's own coordinates, and every estimated position is visibly flagged with its tier and error
radius. If the map lies about where something was, nothing else matters.

The ingest engine in `engine/` is a validated pipeline that PROWL wraps with a CLI, a FastAPI
backend and a React frontend. The build contract is maintained privately; comments in the code that
cite "spec §N" refer to it.

## Quick start with the demo

The repository holds no capture data. It generates a synthetic drive, the harbor loop, in which
every value is invented, so you can see every view without a capture of your own.

Prerequisites: Python 3.11 or newer, and Node with npm on your `PATH`. `make setup` looks for
`python3.14`; if you have another version, name it:

    make setup PY=python3.12         # venv, editable install, git hooks
    npm --prefix frontend ci         # once; needs the network
    npm --prefix frontend run build  # writes frontend/dist
    .venv/bin/python scripts/make_demo_session.py demo-session
    .venv/bin/prowl ingest demo-session/demo-harbor-loop-airodump --db demo-session/docs.db --strict
    .venv/bin/prowl ingest demo-session/demo-harbor-loop-kismet --db demo-session/docs.db --strict
    .venv/bin/prowl serve --db demo-session/docs.db   # then open http://127.0.0.1:8000/app

`demo-session/` is gitignored; the generator refuses to write anywhere git does not ignore. The CLI,
its options and exit codes, and the server are documented in the user guide. To use your own
capture, run `.venv/bin/prowl ingest <session-folder>` instead.

## Screenshots

Every screenshot is of the synthetic harbor-loop demo. Each has a dark twin, named with a `-dark`
suffix, in `docs/screenshots/`.

![The session list](docs/screenshots/session-list.png)

![The network table, sorted by security class](docs/screenshots/network-table.png)

![The route map with clustered network markers](docs/screenshots/route-map.png)

![An interpolated position: a dashed ring and its error-radius circle beside a measured marker](docs/screenshots/map-tiers.png)

## Documentation

- [docs/user-guide.md](docs/user-guide.md) -- installing, the CLI, and every view in the app.
- [docs/field-workflow.md](docs/field-workflow.md) -- from a drive to a reviewed, handed-off session.
- [docs/developer.md](docs/developer.md) -- layout, tests, the regression gate and how to work on PROWL.
- [docs/api.md](docs/api.md) -- the HTTP API reference.
- [docs/troubleshooting.md](docs/troubleshooting.md) -- symptoms and their fixes.
- [ETHICS.md](ETHICS.md) -- what PROWL does and does not do, and what it leaves to you.

## Licence

PROWL is free software under the GNU General Public License, version 3 or (at your option) any
later version: SPDX `GPL-3.0-or-later`. The full text is in [LICENSE](LICENSE). Third-party
material that keeps its own terms is listed in [NOTICE](NOTICE).

## The PROWL name and mark

The code is under the licence above, and so are the brand files in `docs/brand/`. The PROWL name
and mark are not licensed for use as another project's branding: a fork is welcome to the code and
should carry its own name and logo.

## Ethics

PROWL reads capture files you already have and never transmits. Follow the law where you survey,
and treat probed network names as sensitive. See [ETHICS.md](ETHICS.md).

## Developing

See [docs/developer.md](docs/developer.md) for the layout, the guardrails and the tests that
enforce them, and how to work on PROWL.

## Fixtures

Real captures hold live BSSIDs, client MAC addresses and the GPS track of an actual route, and that
data does not belong on a code host. The maintainer's private repository keeps its real captures in
`fixtures/` and the tests that read them in `tests/real/`. Both are gitignored or left out of what
is published, so a clone of the published repository has neither: it carries only invented demo
data, and its `make test` runs without them.

In a clone that does have `fixtures/` and `tests/real/`, three local files are read, each gitignored
and each with a committed example holding invented values:

| Local file (gitignored) | Committed example | What it holds |
|---|---|---|
| `self_aps.txt` | `self_aps.txt.example` | your own access points' network names, added to the self-AP allowlist at ingest |
| `tests/real/drives.local.toml` | `tests/real/drives.local.example.toml` | the real drives' folder names, stamps and pinned figures |
| `publish_denylist.local.toml` | `publish_denylist.example.toml` | strings the publish scan must never find in a tracked file |

Without the real fixtures, a private clone's `make test` fails rather than passing vacuously, since
the ref-drive count regression is the project's regression gate. This section states no counts:
every phase adds tests, so a figure here would go stale with nothing to catch it. Run `make test`
for the number. The developer guide has the details.

### The push guard

`scripts/hooks/pre-push` is the standing backstop against a capture reaching a remote. For each ref
you push it refuses:

1. **Path** -- any `fixtures/` entry in the ref's tree, and any `*.kismet` or `*.pcapng` file.
2. **Content** -- MAC-shaped literals and coordinates with six or more decimal places (and a
   pair of decimals with a negative second number) in tracked files, filtered by a short list of
   documentation values.

Install it with:

    make hooks

`make setup` runs this for you. **Git hooks are per-clone and never travel with a fetch or clone**,
so every new working copy must install it again.

Push `main` by name: `git push origin main`. Never use `--no-verify`, `--all`, `--tags` or
`--mirror`: the last three push refs you did not name, and the first skips the hook.

**The hook inspects only the pushed commit's own tree, not its ancestors.** It stops the next push
from adding more; it is not a defence against content already in history.

**Guard 2 keys on SHAPE, and a network name has none.** A MAC address has a shape and a coordinate
has a shape, which is why a pattern can find them. A network name, a place name or a date is an
arbitrary string, so an ESSID copied by hand into a tracked file passes the hook in silence. Review
of every new and changed tracked file is the only control for that class, so never write such a
value down. Select it by rule at run time and bind it as a query parameter instead.

## Map tiles

Base map tiles are fetched from CARTO, which can see the area of the map you are viewing.

Map tiles need a free CARTO API key. Put it in frontend/.env.local as VITE_CARTO_API_KEY and rebuild. The file is gitignored. Without a key the map still draws the track and every marker on a plain background.

The key travels in every tile request, so it is never committed: the tile template in `frontend/src/map/tiles.ts` carries a `{key}` placeholder, and the built bundle under `frontend/dist/`, which embeds the key, is gitignored as well.
