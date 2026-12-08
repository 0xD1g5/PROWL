"""Capture-setup derivation: which bands and hop interval a drive used (plan 21-02).

SETUP-01/SETUP-02, D-523..D-530. This module owns the pure ``.meta`` -> setup parsers
and the ``session_setup`` side table. It writes ONLY ``session_setup`` and
``setup_schema``; that is declared in
``tests/test_backend_queries.WRITE_CONFINED_CENSUS_SUBJECTS`` and the write census proves
no other table is touched. Every statement is a string literal with bound parameters.

Things this module deliberately does not do:

* It issues no pragma statements (a pragma assignment counts as a census write).
* There is no SQLAlchemy model: the model set is pinned to the engine's tables.
* Its tables are never in ``cli.DELETE_ORDER`` (pinned to the engine schema) nor in
  ``prowl_beacons.DELETE_ORDER``; its own ``DELETE_ORDER`` is for the shared delete.
* It never imports ``backend.compare``, ``cli`` or anything that pulls starlette
  (``cli`` imports this module). ``backend.compare`` imports the band vocabulary from
  here, never the other way round.
* ``channels=`` cannot express 6 GHz unambiguously (channel numbers overlap 5 GHz).
  If a 6 GHz capture ever appears this derivation must be revisited.
"""

import os
import re
import sqlite3

from engine.ingest import parse_meta

# D-435 strictness: only these letters are understood, case is not folded.
BAND_LETTERS = {"a": "5", "b": "2.4", "g": "2.4"}

# D-523: the side schema's own version row. Never PRAGMA user_version.
SETUP_SCHEMA_VERSION = 1


class SetupSchemaError(Exception):
    """The database carries a ``setup_schema`` version this code does not know.

    Not a ``cli.CliError``: this module must not import ``cli``, because ``cli``
    imports this module. Callers map it at their own boundaries.
    """


# Module-level LITERAL tuple, the only reason a caller may interpolate these names
# into its SQL (T-02-16). Never in cli.DELETE_ORDER: that tuple is census-pinned to
# the ENGINE schema.
DELETE_ORDER = ("session_setup",)

_RATE_RE = re.compile(r"(?:^|-)(\d{1,4}(?:\.\d{1,3})?)/sec$")


def bands_from_band(text):
    """Bands a ``band=`` letter string vouches for; any doubt gives frozenset()."""
    if not text or not set(text) <= set(BAND_LETTERS):
        return frozenset()
    return frozenset(BAND_LETTERS[c] for c in text)


def bands_from_channels(text):
    """Bands a ``channels=`` list covers (1-14 -> 2.4, 32 and up -> 5), None if in doubt."""
    if not text or not isinstance(text, str):
        return None
    bands = set()
    for token in text.split(","):
        token = token.strip()
        if not token.isascii() or not token.isdigit() or len(token) > 3:
            return None
        n = int(token)
        if 1 <= n <= 14:
            bands.add("2.4")
        elif n >= 32:
            bands.add("5")
        else:
            return None
    return frozenset(bands) or None


def hop_ms_from_rate(text):
    """Hop interval in ms from a Kismet ``hop_rate`` like ``kismet-default-5/sec``."""
    if not text or not isinstance(text, str):
        return None
    m = _RATE_RE.search(text.strip())
    if m is None:
        return None
    rate = float(m.group(1))
    if rate <= 0:
        return None
    # WR-01: above 2000/sec the interval rounds to 0 ms. 0 is never a value (D-530)
    # and the hop_ms CHECK refuses it, which would drop the whole row, bands included.
    ms = round(1000 / rate)
    return ms if ms > 0 else None


def _positive_int(text):
    """A positive integer from digits-only text of at most 7 characters, else None."""
    if not isinstance(text, str):
        return None
    t = text.strip()
    if not t.isascii() or not t.isdigit() or len(t) > 7:
        return None
    n = int(t)
    return n if n > 0 else None


def derive_setup(meta):
    """Capture bands and hop interval, each with its source, from a parsed ``.meta``."""
    band = meta.get("band") or ""
    channels = meta.get("channels") or ""
    if band:
        source, bands = "band", bands_from_band(band)
    elif channels:
        parsed = bands_from_channels(channels)
        if parsed is None:
            source, bands = "unknown", frozenset()
        else:
            source, bands = "channels", parsed
    else:
        source, bands = "unknown", frozenset()

    hop_ms, hop_source = None, None
    for key in ("hop_ms", "dwell_ms"):
        value = _positive_int(meta.get(key))
        if value is not None:
            hop_ms, hop_source = value, key
            break
    else:
        rate = hop_ms_from_rate(meta.get("hop_rate"))
        if rate is not None:
            hop_ms, hop_source = rate, "hop_rate"

    return {
        "capture_bands": ",".join(sorted(bands)) or None,
        "bands_source": source,
        "hop_ms": hop_ms,
        "hop_source": hop_source,
    }


def _read_versions(con):
    return [r[0] for r in con.execute("SELECT version FROM setup_schema")]


def _has_session_table(con):
    return bool(
        con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'session'"
        ).fetchone()[0]
    )


def _create_setup_schema(con, backfill):
    con.execute("CREATE TABLE IF NOT EXISTS setup_schema (version INTEGER NOT NULL)")
    con.execute(
        "CREATE TABLE IF NOT EXISTS session_setup ("
        " session_id INTEGER PRIMARY KEY REFERENCES session(id),"
        " capture_bands TEXT,"
        " bands_source TEXT NOT NULL CHECK (bands_source IN ('band', 'channels', 'unknown')),"
        " hop_ms INTEGER CHECK (hop_ms IS NULL OR hop_ms > 0),"
        " hop_source TEXT CHECK (hop_source IS NULL OR hop_source IN"
        " ('hop_ms', 'dwell_ms', 'hop_rate')))"
    )
    versions = _read_versions(con)
    held = con.execute("SELECT count(*) FROM session_setup").fetchone()[0]
    if not versions and not held:
        con.execute(
            "INSERT INTO setup_schema(version) VALUES (?)", (SETUP_SCHEMA_VERSION,)
        )
    elif versions != [SETUP_SCHEMA_VERSION]:
        raise SetupSchemaError(
            "setup_schema holds a version this code does not know"
            " (it knows only version 1)"
        )
    # No early return after the stamp: the backfill runs on the fresh-stamp path and
    # on the already-stamped path alike (orchestrator finding 6).
    if backfill and _has_session_table(con):
        _backfill(con)


def _meta_from_session_row(band, dwell):
    """The ``.meta`` keys the engine kept on the session row (``band``, ``dwell_ms``)."""
    return {"band": band or "", "dwell_ms": str(dwell or 0)}


def _backfill(con):
    """D-525: a row for every session lacking one, from session.band and dwell_ms."""
    pending = con.execute(
        "SELECT s.id, s.band, s.dwell_ms FROM session s"
        " WHERE NOT EXISTS (SELECT 1 FROM session_setup u WHERE u.session_id = s.id)"
    ).fetchall()
    rows = []
    for sid, band, dwell in pending:
        d = derive_setup(_meta_from_session_row(band, dwell))
        rows.append(
            (sid, d["capture_bands"], d["bands_source"], d["hop_ms"], d["hop_source"])
        )
    if rows:
        con.executemany(
            "INSERT INTO session_setup(session_id, capture_bands, bands_source, hop_ms,"
            " hop_source) VALUES (?, ?, ?, ?, ?)",
            rows,
        )


def backfill_pending(con):
    """WR-03: whether ``ensure_schema`` has anything to do, by plain reads only.

    True when either setup table is missing, when ``setup_schema`` does not hold
    exactly the known version (so ``ensure_schema`` stamps it or raises
    ``SetupSchemaError``), or when some session has no ``session_setup`` row. False
    means a call would write nothing, so a caller can skip its write lock.
    """
    names = {
        r[0]
        for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name IN ('setup_schema', 'session_setup', 'session')"
        )
    }
    if not {"setup_schema", "session_setup"} <= names:
        return True
    if _read_versions(con) != [SETUP_SCHEMA_VERSION]:
        return True
    if "session" not in names:
        return False
    return bool(
        con.execute(
            "SELECT EXISTS (SELECT 1 FROM session s WHERE NOT EXISTS"
            " (SELECT 1 FROM session_setup u WHERE u.session_id = s.id))"
        ).fetchone()[0]
    )


def ensure_schema(con, *, backfill=True):
    """Create the setup side tables, check their version row, backfill missing rows.

    The DDL, the stamp and the backfill commit or roll back as ONE unit (a SAVEPOINT
    when the caller holds a transaction, else BEGIN IMMEDIATE). It never issues a
    pragma and adds no SQLAlchemy model.
    """
    nested = con.in_transaction
    if nested:
        con.execute("SAVEPOINT ensure_setup_schema")
    else:
        con.execute("BEGIN IMMEDIATE")
    try:
        _create_setup_schema(con, backfill)
    except BaseException:
        if con.in_transaction:
            if nested:
                con.execute("ROLLBACK TO SAVEPOINT ensure_setup_schema")
                con.execute("RELEASE SAVEPOINT ensure_setup_schema")
            else:
                con.execute("ROLLBACK")
        raise
    if nested:
        con.execute("RELEASE SAVEPOINT ensure_setup_schema")
    else:
        con.execute("COMMIT")


def write_session_setup(db, folder, name, session_id):
    """UPSERT one session's setup row from the ``.meta`` the engine read (D-536).

    Never raises on ``.meta`` data; database failures become warnings so a committed
    ingest is not lost (the session is backfilled from its session row on the next open).

    WR-02: when no ``.meta`` matches, or it cannot be read, the row is derived from the
    ``band`` and ``dwell_ms`` the engine stored on the session row, exactly as the
    backfill does, never from an empty mapping that would record ``unknown`` over them.
    """
    meta = {}
    # The FIRST match in directory order, unsorted: the same file cli.capture_tz_offset_min
    # (glob.glob, which scans in this order) hands the engine. No glob here: a backend
    # module may not reach a glob sink (tests/test_api_sessions.py, D-58), and a name is
    # matched literally rather than as a pattern.
    try:
        with os.scandir(folder) as entries:
            metafiles = [
                e.path
                for e in entries
                if e.name.startswith(f"{name}-") and e.name.endswith(".meta")
            ]
        if metafiles:
            meta = parse_meta(metafiles[0])
    except (OSError, UnicodeDecodeError):
        meta = {}
    con = None
    try:
        con = sqlite3.connect(db, isolation_level=None)
        ensure_schema(con)
        con.execute("BEGIN IMMEDIATE")
        if not meta:
            held = con.execute(
                "SELECT band, dwell_ms FROM session WHERE id = ?", (session_id,)
            ).fetchone()
            if held is not None:
                meta = _meta_from_session_row(held[0], held[1])
        values = derive_setup(meta)
        con.execute(
            "INSERT INTO session_setup(session_id, capture_bands, bands_source, hop_ms,"
            " hop_source) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(session_id) DO UPDATE SET capture_bands = excluded.capture_bands,"
            " bands_source = excluded.bands_source, hop_ms = excluded.hop_ms,"
            " hop_source = excluded.hop_source",
            (
                session_id,
                values["capture_bands"],
                values["bands_source"],
                values["hop_ms"],
                values["hop_source"],
            ),
        )
        con.execute("COMMIT")
    except (OSError, sqlite3.Error, SetupSchemaError) as e:
        if con is not None and con.in_transaction:
            con.execute("ROLLBACK")
        return {
            "row": None,
            "warnings": [
                (
                    f"capture setup was not recorded ({type(e).__name__}); the comparison"
                    " falls back to the session row for this drive's bands and hop interval"
                )
            ],
        }
    finally:
        if con is not None:
            con.close()
    return {"row": {"session_id": session_id, **values}, "warnings": []}
