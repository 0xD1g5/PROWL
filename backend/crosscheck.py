"""Native-vs-track cross-check: how well each Kismet fix agrees with the trusted track.

XCK-01/XCK-03/XCK-04, D-641..D-652. For every ``kismet_device`` row this module measures
two separate figures against the independent ``gps_fix`` track: the spatial residual
(the smallest distance from the device's native peak position to any track fix within
WINDOW_S of the peak time) and the clock-offset sample (the matched fix's time minus the
peak time). Verdict, radius and outlier flag are computed at READ time from the locked
constants and never stored.

It writes ONLY ``position_check``, ``position_check_summary`` and ``crosscheck_schema``;
that is declared in ``tests/test_backend_queries.WRITE_CONFINED_CENSUS_SUBJECTS`` and the
write census proves no other table is touched. It never writes ``gps_fix`` (D-561).
Every statement is a string literal with bound parameters.

Things this module deliberately does not do:

* It issues no pragma statements (a pragma assignment counts as a census write).
* There is no SQLAlchemy model: the model set is pinned to the engine's tables.
* Its tables are never in ``cli.DELETE_ORDER`` (pinned to the engine schema); its own
  ``DELETE_ORDER`` is for the shared delete.
* It never imports ``cli``, ``backend.compare``, ``backend.queries`` or anything that
  pulls starlette.
"""

import bisect
import logging
import math
import sqlite3
import statistics

import prowl_collectors
from engine.interpolate import hav

# D-649/D-650 locked constants.
FLOOR_M = 1
OUTLIER_M = 10
AGREES_P95_M = 1
PARTLY_P95_M = 10
MIN_TESTED = 30
WINDOW_S = 30.0
SPEED_FLOOR_MS = 3.0
JOIN_S = 2.0
METHOD_VERSION = 1
# The side schema's own version row. Never PRAGMA user_version.
CROSSCHECK_SCHEMA_VERSION = 1

PLACEHOLDER_MACS = ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF")
STATUSES = (
    "tested",
    "no_fix",
    "no_fix_time",
    "no_track_near",
    "outside_track_window",
    "no_route",
)
ERR_BASIS_VALUES = ("tested", "session_p95", "floor_untested", "floor_no_route")
UNTESTED_REASONS = ("no_fix_time", "no_track_near", "outside_track_window")

_INT_LIMIT = 2**63

_LOG = logging.getLogger(__name__)


def _num_ok(v):
    """True for a non-bool int within the SQLite integer range or a finite float."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    if isinstance(v, int):
        return -_INT_LIMIT < v < _INT_LIMIT
    return math.isfinite(v)


def check_device(track_ts, fixes, peak_lat, peak_lon, peak_t, has_track):
    """The measurement columns of one ``position_check`` row (status precedence D-641).

    ``track_ts`` is the sorted list of fix times; ``fixes`` the parallel list of
    ``(t, lat, lon, speed_ms)``. Status precedence: no_fix > no_route > no_fix_time >
    outside_track_window / no_track_near > tested.
    """
    out = {
        "status": None,
        "native_t": None,
        "native_lat": None,
        "native_lon": None,
        "track_t": None,
        "track_lat": None,
        "track_lon": None,
        "track_speed_ms": None,
        "residual_m": None,
        "offset_s": None,
        "timejoin_dt_s": None,
        "timejoin_m": None,
    }
    if not _num_ok(peak_lat) or not _num_ok(peak_lon):
        out["status"] = "no_fix"
        return out
    out["native_lat"], out["native_lon"] = float(peak_lat), float(peak_lon)
    if not has_track:
        out["status"] = "no_route"
        return out
    if not _num_ok(peak_t):
        out["status"] = "no_fix_time"
        return out
    peak_t = float(peak_t)
    out["native_t"] = peak_t
    if (
        not track_ts
        or peak_t < track_ts[0] - WINDOW_S
        or peak_t > track_ts[-1] + WINDOW_S
    ):
        out["status"] = "outside_track_window"
        return out
    lo = bisect.bisect_left(track_ts, peak_t - WINDOW_S)
    hi = bisect.bisect_right(track_ts, peak_t + WINDOW_S)
    if lo >= hi:
        out["status"] = "no_track_near"
        return out
    # Ties pick the earliest fix: min over (distance, index).
    best = min(
        range(lo, hi),
        key=lambda j: (hav(peak_lat, peak_lon, fixes[j][1], fixes[j][2]), j),
    )
    t, lat, lon, speed = fixes[best]
    out["status"] = "tested"
    out["track_t"], out["track_lat"], out["track_lon"] = t, lat, lon
    out["track_speed_ms"] = speed
    out["residual_m"] = hav(peak_lat, peak_lon, lat, lon)
    out["offset_s"] = t - peak_t
    # Time-join: the nearest fix in time, if within JOIN_S.
    i = bisect.bisect_left(track_ts, peak_t)
    cands = [j for j in (i - 1, i) if 0 <= j < len(track_ts)]
    if cands:
        j = min(cands, key=lambda j: (abs(track_ts[j] - peak_t), j))
        dt = abs(track_ts[j] - peak_t)
        if dt <= JOIN_S:
            out["timejoin_dt_s"] = dt
            out["timejoin_m"] = hav(peak_lat, peak_lon, fixes[j][1], fixes[j][2])
    return out


def _pct(xs, p):
    """Percentile ``p`` (1..99) of ``xs`` over inclusive percentile cuts; None if empty."""
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    if len(xs) == 1:
        return xs[0]
    return statistics.quantiles(xs, n=100, method="inclusive")[p - 1]


def summarise(rows):
    """The ``position_check_summary`` column dict from per-device row dicts (D-652).

    AP figures exclude the two placeholder BSSIDs (compared upper-cased); client figures
    are separate. Offset statistics use only tested fixes whose matched track point is
    moving faster than SPEED_FLOOR_MS.
    """
    aps = [
        r
        for r in rows
        if r["subject_kind"] == "ap" and str(r["mac"]).upper() not in PLACEHOLDER_MACS
    ]
    clients = [r for r in rows if r["subject_kind"] == "client"]

    def count(group, status):
        return sum(1 for r in group if r["status"] == status)

    def residuals(group):
        return [r["residual_m"] for r in group if r["status"] == "tested"]

    def offsets(group):
        return [
            r["offset_s"]
            for r in group
            if r["status"] == "tested"
            and r["offset_s"] is not None
            and r.get("track_speed_ms") is not None
            and r["track_speed_ms"] > SPEED_FLOOR_MS
        ]

    ap_res = residuals(aps)
    ap_off = offsets(aps)
    joins = [
        r for r in aps if r["status"] == "tested" and r.get("timejoin_m") is not None
    ]
    join_m = [r["timejoin_m"] for r in joins]
    cl_res = residuals(clients)
    cl_off = offsets(clients)
    return {
        "method_version": METHOD_VERSION,
        "window_s": WINDOW_S,
        "speed_floor_ms": SPEED_FLOOR_MS,
        "join_s": JOIN_S,
        "ap_tested": count(aps, "tested"),
        "ap_no_fix": count(aps, "no_fix"),
        "ap_no_fix_time": count(aps, "no_fix_time"),
        "ap_no_track_near": count(aps, "no_track_near"),
        "ap_outside_window": count(aps, "outside_track_window"),
        "ap_no_route": count(aps, "no_route"),
        "ap_residual_p50_m": _pct(ap_res, 50),
        "ap_residual_p95_m": _pct(ap_res, 95),
        "ap_residual_max_m": max(ap_res) if ap_res else None,
        "ap_offset_n": len(ap_off),
        "ap_offset_p5_s": _pct(ap_off, 5),
        "ap_offset_p50_s": _pct(ap_off, 50),
        "ap_offset_p95_s": _pct(ap_off, 95),
        "ap_offset_at_edge": sum(1 for x in ap_off if abs(x) >= WINDOW_S - 1),
        "ap_timejoin_n": len(join_m),
        "ap_timejoin_p50_m": _pct(join_m, 50),
        "ap_timejoin_p95_m": _pct(join_m, 95),
        "ap_timejoin_max_m": max(join_m) if join_m else None,
        "client_tested": count(clients, "tested"),
        "client_no_fix": count(clients, "no_fix"),
        "client_untested_other": sum(
            1 for r in clients if r["status"] not in ("tested", "no_fix")
        ),
        "client_offset_n": len(cl_off),
        "client_residual_p50_m": _pct(cl_res, 50),
        "client_residual_p95_m": _pct(cl_res, 95),
        "client_residual_max_m": max(cl_res) if cl_res else None,
        "client_offset_p50_s": _pct(cl_off, 50),
    }


def verdict(summary):
    """'too_few' | 'agrees' | 'partly' | 'disagrees' from the AP residual p95 (D-650)."""
    if not summary or (summary.get("ap_tested") or 0) < MIN_TESTED:
        return "too_few"
    p95 = summary.get("ap_residual_p95_m")
    if p95 is None:
        return "too_few"
    if p95 <= AGREES_P95_M:
        return "agrees"
    if p95 <= PARTLY_P95_M:
        return "partly"
    return "disagrees"


def native_radius(status, residual_m, summary):
    """``(radius_m, basis)`` for one Kismet-placed fix (D-641/D-642)."""
    if status == "no_fix":
        return (None, None)
    if status == "tested" and residual_m is not None:
        return (max(FLOOR_M, residual_m), "tested")
    if status == "no_route":
        return (FLOOR_M, "floor_no_route")
    if summary and (summary.get("ap_tested") or 0) >= 1:
        p95 = summary.get("ap_residual_p95_m")
        if p95 is not None:
            return (max(FLOOR_M, p95), "session_p95")
    return (FLOOR_M, "floor_untested")


def is_outlier(row):
    """True only for a tested fix more than OUTLIER_M from the track."""
    return (
        row.get("status") == "tested"
        and row.get("residual_m") is not None
        and row["residual_m"] > OUTLIER_M
    )


def offset_too_large(summary):
    """A clamped offset is never presented (research Pitfall 1)."""
    if not summary or not (summary.get("ap_offset_n") or 0) > 0:
        return False
    p50 = summary.get("ap_offset_p50_s")
    return p50 is not None and abs(p50) >= WINDOW_S - 1


class CrosscheckSchemaError(Exception):
    """The database carries a ``crosscheck_schema`` version this code does not know.

    Not a ``cli.CliError``: this module must not import ``cli``. Callers map it at
    their own boundaries.
    """


# Module-level LITERAL tuple, the only reason a caller may interpolate these names into
# its SQL (T-02-16). Never in cli.DELETE_ORDER: that tuple is census-pinned to the
# ENGINE schema.
DELETE_ORDER = ("position_check", "position_check_summary")

_SUMMARY_COLUMNS = (
    "method_version",
    "window_s",
    "speed_floor_ms",
    "join_s",
    "ap_tested",
    "ap_no_fix",
    "ap_no_fix_time",
    "ap_no_track_near",
    "ap_outside_window",
    "ap_no_route",
    "ap_residual_p50_m",
    "ap_residual_p95_m",
    "ap_residual_max_m",
    "ap_offset_n",
    "ap_offset_p5_s",
    "ap_offset_p50_s",
    "ap_offset_p95_s",
    "ap_offset_at_edge",
    "ap_timejoin_n",
    "ap_timejoin_p50_m",
    "ap_timejoin_p95_m",
    "ap_timejoin_max_m",
    "client_tested",
    "client_no_fix",
    "client_untested_other",
    "client_offset_n",
    "client_residual_p50_m",
    "client_residual_p95_m",
    "client_residual_max_m",
    "client_offset_p50_s",
)


def _table_names(con, names):
    """Which of ``names`` exist as tables (a plain read, filtered in Python)."""
    held = {
        r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    return held & set(names)


def _has_session_table(con):
    return bool(
        con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'session'"
        ).fetchone()[0]
    )


def _read_versions(con):
    return [r[0] for r in con.execute("SELECT version FROM crosscheck_schema")]


def _kismet_session_ids(con):
    """Ids of Kismet-family sessions, by the one family predicate (as queries does)."""
    if not _has_session_table(con):
        return []
    ids = {sid for (sid,) in con.execute("SELECT id FROM session")}
    names = _table_names(con, ("source_file", "run"))
    if "source_file" not in names:
        return []
    with_runs = (
        {r[0] for r in con.execute("SELECT DISTINCT session_id FROM run")}
        if "run" in names
        else set()
    )
    found = set()
    for sid, filename, kind in con.execute(
        "SELECT session_id, filename, kind FROM source_file"
    ):
        if sid in ids and prowl_collectors.is_kismet_session_file(
            filename, kind, sid in with_runs
        ):
            found.add(sid)
    return sorted(found)


def _create_schema(con, backfill):
    con.execute(
        "CREATE TABLE IF NOT EXISTS crosscheck_schema (version INTEGER NOT NULL)"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS position_check ("
        " session_id INTEGER NOT NULL REFERENCES session(id),"
        " mac TEXT NOT NULL,"
        " subject_kind TEXT NOT NULL CHECK (subject_kind IN ('ap','client')),"
        " status TEXT NOT NULL CHECK (status IN ('tested','no_fix','no_fix_time',"
        "'no_track_near','outside_track_window','no_route')),"
        " native_t REAL, native_lat REAL, native_lon REAL,"
        " track_t REAL, track_lat REAL, track_lon REAL, track_speed_ms REAL,"
        " residual_m REAL, offset_s REAL, timejoin_dt_s REAL, timejoin_m REAL,"
        " PRIMARY KEY (session_id, mac))"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS position_check_summary ("
        " session_id INTEGER PRIMARY KEY REFERENCES session(id),"
        " method_version INTEGER NOT NULL, window_s REAL NOT NULL,"
        " speed_floor_ms REAL NOT NULL, join_s REAL NOT NULL,"
        " ap_tested INTEGER NOT NULL, ap_no_fix INTEGER NOT NULL,"
        " ap_no_fix_time INTEGER NOT NULL, ap_no_track_near INTEGER NOT NULL,"
        " ap_outside_window INTEGER NOT NULL, ap_no_route INTEGER NOT NULL,"
        " ap_residual_p50_m REAL, ap_residual_p95_m REAL, ap_residual_max_m REAL,"
        " ap_offset_n INTEGER NOT NULL,"
        " ap_offset_p5_s REAL, ap_offset_p50_s REAL, ap_offset_p95_s REAL,"
        " ap_offset_at_edge INTEGER NOT NULL, ap_timejoin_n INTEGER NOT NULL,"
        " ap_timejoin_p50_m REAL, ap_timejoin_p95_m REAL, ap_timejoin_max_m REAL,"
        " client_tested INTEGER NOT NULL, client_no_fix INTEGER NOT NULL,"
        " client_untested_other INTEGER NOT NULL, client_offset_n INTEGER NOT NULL,"
        " client_residual_p50_m REAL, client_residual_p95_m REAL,"
        " client_residual_max_m REAL, client_offset_p50_s REAL)"
    )
    versions = _read_versions(con)
    held = con.execute("SELECT count(*) FROM position_check_summary").fetchone()[0]
    if not versions and not held:
        con.execute(
            "INSERT INTO crosscheck_schema(version) VALUES (?)",
            (CROSSCHECK_SCHEMA_VERSION,),
        )
    elif versions != [CROSSCHECK_SCHEMA_VERSION]:
        raise CrosscheckSchemaError(
            "crosscheck_schema holds a version this code does not know"
            " (it knows only version 1)"
        )
    # No early return after the stamp: the backfill runs on the fresh-stamp path and on
    # the already-stamped path alike.
    if backfill and _has_session_table(con):
        _backfill(con)


def _load_inputs(con, session_id):
    """``(has_track, track_ts, fixes, devices)`` for one session, from database rows."""
    held = con.execute(
        "SELECT has_track FROM session WHERE id = ?", (session_id,)
    ).fetchone()
    has_track = bool(held[0]) if held is not None else False
    fixes = []
    for t, lat, lon, speed in con.execute(
        "SELECT t_utc, lat, lon, speed_ms FROM gps_fix WHERE session_id = ?"
        " ORDER BY t_utc",
        (session_id,),
    ):
        if _num_ok(t) and _num_ok(lat) and _num_ok(lon):
            fixes.append(
                (float(t), float(lat), float(lon), speed if _num_ok(speed) else None)
            )
    devices = []
    if _table_names(con, ("kismet_device",)):
        devices = con.execute(
            "SELECT mac, kind, peak_lat, peak_lon, peak_t FROM kismet_device"
            " WHERE session_id = ? ORDER BY mac",
            (session_id,),
        ).fetchall()
    return has_track, [f[0] for f in fixes], fixes, devices


def _compute_and_store(con, session_id):
    """Recompute one session: DELETE then INSERT its rows, UPSERT its summary."""
    has_track, track_ts, fixes, devices = _load_inputs(con, session_id)
    rows = []
    for mac, kind, plat, plon, pt in devices:
        row = check_device(track_ts, fixes, plat, plon, pt, has_track)
        row["mac"] = mac
        row["subject_kind"] = kind
        rows.append(row)
    summary = summarise(rows)
    con.execute("DELETE FROM position_check WHERE session_id = ?", (session_id,))
    con.executemany(
        "INSERT INTO position_check(session_id, mac, subject_kind, status, native_t,"
        " native_lat, native_lon, track_t, track_lat, track_lon, track_speed_ms,"
        " residual_m, offset_s, timejoin_dt_s, timejoin_m)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                session_id,
                r["mac"],
                r["subject_kind"],
                r["status"],
                r["native_t"],
                r["native_lat"],
                r["native_lon"],
                r["track_t"],
                r["track_lat"],
                r["track_lon"],
                r["track_speed_ms"],
                r["residual_m"],
                r["offset_s"],
                r["timejoin_dt_s"],
                r["timejoin_m"],
            )
            for r in rows
        ],
    )
    con.execute(
        "INSERT INTO position_check_summary(session_id, method_version, window_s,"
        " speed_floor_ms, join_s, ap_tested, ap_no_fix, ap_no_fix_time,"
        " ap_no_track_near, ap_outside_window, ap_no_route, ap_residual_p50_m,"
        " ap_residual_p95_m, ap_residual_max_m, ap_offset_n, ap_offset_p5_s,"
        " ap_offset_p50_s, ap_offset_p95_s, ap_offset_at_edge, ap_timejoin_n,"
        " ap_timejoin_p50_m, ap_timejoin_p95_m, ap_timejoin_max_m, client_tested,"
        " client_no_fix, client_untested_other, client_offset_n,"
        " client_residual_p50_m, client_residual_p95_m, client_residual_max_m,"
        " client_offset_p50_s) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
        " ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT(session_id) DO UPDATE SET"
        " method_version = excluded.method_version, window_s = excluded.window_s,"
        " speed_floor_ms = excluded.speed_floor_ms, join_s = excluded.join_s,"
        " ap_tested = excluded.ap_tested, ap_no_fix = excluded.ap_no_fix,"
        " ap_no_fix_time = excluded.ap_no_fix_time,"
        " ap_no_track_near = excluded.ap_no_track_near,"
        " ap_outside_window = excluded.ap_outside_window,"
        " ap_no_route = excluded.ap_no_route,"
        " ap_residual_p50_m = excluded.ap_residual_p50_m,"
        " ap_residual_p95_m = excluded.ap_residual_p95_m,"
        " ap_residual_max_m = excluded.ap_residual_max_m,"
        " ap_offset_n = excluded.ap_offset_n, ap_offset_p5_s = excluded.ap_offset_p5_s,"
        " ap_offset_p50_s = excluded.ap_offset_p50_s,"
        " ap_offset_p95_s = excluded.ap_offset_p95_s,"
        " ap_offset_at_edge = excluded.ap_offset_at_edge,"
        " ap_timejoin_n = excluded.ap_timejoin_n,"
        " ap_timejoin_p50_m = excluded.ap_timejoin_p50_m,"
        " ap_timejoin_p95_m = excluded.ap_timejoin_p95_m,"
        " ap_timejoin_max_m = excluded.ap_timejoin_max_m,"
        " client_tested = excluded.client_tested,"
        " client_no_fix = excluded.client_no_fix,"
        " client_untested_other = excluded.client_untested_other,"
        " client_offset_n = excluded.client_offset_n,"
        " client_residual_p50_m = excluded.client_residual_p50_m,"
        " client_residual_p95_m = excluded.client_residual_p95_m,"
        " client_residual_max_m = excluded.client_residual_max_m,"
        " client_offset_p50_s = excluded.client_offset_p50_s",
        (session_id, *(summary[c] for c in _SUMMARY_COLUMNS)),
    )
    return summary


def _backfill(con):
    """A current summary for every Kismet-family session lacking one (recompute on <)."""
    for sid in _kismet_session_ids(con):
        current = con.execute(
            "SELECT method_version FROM position_check_summary WHERE session_id = ?",
            (sid,),
        ).fetchone()
        if current is None or current[0] is None or current[0] < METHOD_VERSION:
            _compute_and_store(con, sid)


def backfill_pending(con):
    """Whether ``ensure_schema`` has anything to do, by plain reads only.

    True when a Kismet-family session has no current summary, or when the side tables
    exist with a version row this code does not hold exactly (so ``ensure_schema``
    raises). False means a call would write nothing, so a caller can skip its write lock.
    """
    kismet = _kismet_session_ids(con)
    names = _table_names(con, ("crosscheck_schema", "position_check_summary"))
    if len(names) < 2:
        return bool(kismet)
    if _read_versions(con) != [CROSSCHECK_SCHEMA_VERSION]:
        return True
    for sid in kismet:
        current = con.execute(
            "SELECT method_version FROM position_check_summary WHERE session_id = ?",
            (sid,),
        ).fetchone()
        if current is None or current[0] is None or current[0] < METHOD_VERSION:
            return True
    return False


def ensure_schema(con, *, backfill=True):
    """Create the side tables, check their version row, backfill missing summaries.

    The DDL, the stamp and the backfill commit or roll back as ONE unit (a SAVEPOINT
    when the caller holds a transaction, else BEGIN IMMEDIATE). It never issues a
    pragma and adds no SQLAlchemy model.
    """
    nested = con.in_transaction
    if nested:
        con.execute("SAVEPOINT ensure_crosscheck_schema")
    else:
        con.execute("BEGIN IMMEDIATE")
    try:
        _create_schema(con, backfill)
    except BaseException:
        if con.in_transaction:
            if nested:
                con.execute("ROLLBACK TO SAVEPOINT ensure_crosscheck_schema")
                con.execute("RELEASE SAVEPOINT ensure_crosscheck_schema")
            else:
                con.execute("ROLLBACK")
        raise
    if nested:
        con.execute("RELEASE SAVEPOINT ensure_crosscheck_schema")
    else:
        con.execute("COMMIT")


def write_session_crosscheck(db, session_id):
    """Recompute and store one session's cross-check from database rows alone.

    Never raises on an ``Exception``: a failure becomes a warning (and a server log line)
    that names the exception type only (never a MAC or coordinate), so a committed ingest
    is not lost. It runs after the engine commit and outside the callers' CR-03 ``try``,
    so the broad handler is deliberate (26 review WR-03): an escape here would turn a
    good ingest into a traceback. The ROLLBACK and the close are guarded too, because a
    connection in a failed state can raise from either. ``KeyboardInterrupt`` and
    ``SystemExit`` still propagate.
    """
    con = None
    try:
        con = sqlite3.connect(db, isolation_level=None)
        ensure_schema(con, backfill=False)
        con.execute("BEGIN IMMEDIATE")
        summary = _compute_and_store(con, session_id)
        con.execute("COMMIT")
    # BLE001 is silenced on purpose: logging.exception / exc_info would print the message
    # and a traceback, and this module logs the exception TYPE only (never a MAC or a
    # coordinate). Side data must never fail a committed ingest (26 review WR-03).
    except Exception as e:  # noqa: BLE001
        if con is not None:
            try:
                if con.in_transaction:
                    con.execute("ROLLBACK")
            except sqlite3.Error:
                pass  # the failure is already being reported; SQLite discards the rest
        kind = type(e).__name__
        _LOG.warning("the track cross-check was not recorded: %s", kind)
        return {
            "summary": None,
            "warnings": [
                (
                    f"the track cross-check was not recorded ({kind});"
                    " the session reads not computed until PROWL restarts"
                )
            ],
        }
    finally:
        if con is not None:
            try:
                con.close()
            except sqlite3.Error:
                pass
    return {"summary": summary, "warnings": []}


def read_summary(con, session_id):
    """The stored summary as a dict, or None (SELECT only; the caller probed the table)."""
    cur = con.execute(
        "SELECT * FROM position_check_summary WHERE session_id = ?", (session_id,)
    )
    row = cur.fetchone()
    if row is None:
        return None
    return dict(zip([d[0] for d in cur.description], row, strict=True))


def ap_offset_no_speed(con, session_id):
    """Tested APs whose matched track point carries no speed (SELECT only; 26 review WR-02).

    ``summarise`` leaves these out of the offset sample exactly as it leaves out the slow
    ones, but they say nothing about how fast the car was going: the track recorder logged
    no speed. The card names the two exclusions apart. Placeholders are excluded by the
    same upper-cased rule as ``summarise``; the caller probed the table.
    """
    return sum(
        1
        for (mac,) in con.execute(
            "SELECT mac FROM position_check WHERE session_id = ? AND subject_kind = 'ap'"
            " AND status = 'tested' AND track_speed_ms IS NULL",
            (session_id,),
        )
        if str(mac).upper() not in PLACEHOLDER_MACS
    )


def read_rows(con, session_id):
    """Stored per-device rows as dicts keyed by MAC (SELECT only)."""
    cur = con.execute(
        "SELECT * FROM position_check WHERE session_id = ? ORDER BY mac", (session_id,)
    )
    cols = [d[0] for d in cur.description]
    return {r[1]: dict(zip(cols, r, strict=True)) for r in cur.fetchall()}
