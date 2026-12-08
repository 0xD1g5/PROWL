"""The session admin store (plan 17-04, SESS-06, D-397): labels, and tombstones for 17-08.

This module writes ONLY ``session_label`` and ``session_tombstone``. That is declared in
``tests/test_backend_queries.WRITE_CONFINED_CENSUS_SUBJECTS`` and the write census proves
no other table is touched. Every statement is a string literal with bound parameters.

Things this module deliberately does not do:

* It issues no pragma statements (a pragma assignment counts as a census write).
* There is no SQLAlchemy model: the model set is pinned to the engine's tables.
* Neither table is in ``cli.DELETE_ORDER`` (pinned to the engine schema) nor in
  ``prowl_beacons.DELETE_ORDER``, which is exactly why a label survives
  ``prowl ingest --replace`` of the same session (D-397).
* Both tables are created lazily inside the first write's own transaction, never at
  startup; reading on a database without them writes nothing.
* Labels are keyed by ``session_key`` so they can never attach to a reused numeric id.
* The shared delete and snapshots are reached only through ``cli`` (plan 17-08), never
  by renaming files itself (D-401). ``session.name`` and ``session_key`` are never written.
"""

import contextlib
import datetime
import json
import logging
import os

import cli
from backend import limits, queries, query, reports, saved_queries
from backend.capture_text import escape_capture
from backend.db import ingest_lock
from backend.ingest_service import IngestInFlightError
from backend.saved_queries import validate_name

_LOG = logging.getLogger(__name__)


class SessionNotLive(Exception):
    """The (id, session_key) pair a write carried is not a live session."""

    status_code = 409
    operand = "session_key"

    def __init__(self, session_id, sent_key):
        super().__init__(
            f'Session {int(session_id)} is no longer "{escape_capture(sent_key)}".'
            " Reload the session list and select again."
        )


def _utc_now_iso():
    return (
        datetime.datetime.now(datetime.UTC)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _has_label_table(con):
    return bool(
        con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'session_label'"
        ).fetchone()[0]
    )


@contextlib.contextmanager
def _write_unit(con):
    """One transaction holding the lazy CREATEs and the write that follows them.

    Same shape as ``saved_queries._write_unit``: BEGIN IMMEDIATE (or a SAVEPOINT when
    the caller already holds a transaction), roll back and re-raise on any failure.
    The tombstone table has no foreign key: the same id can be tombstoned twice.
    """
    nested = con.in_transaction
    if nested:
        con.execute("SAVEPOINT session_admin_write")
    else:
        con.execute("BEGIN IMMEDIATE")
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS session_label ("
            " session_key TEXT PRIMARY KEY,"
            " label TEXT NOT NULL,"
            " updated_utc TEXT NOT NULL)"
        )
        con.execute(
            "CREATE TABLE IF NOT EXISTS session_tombstone ("
            " tombstone_id INTEGER PRIMARY KEY,"
            " id INTEGER NOT NULL,"
            " session_key TEXT NOT NULL,"
            " label TEXT NOT NULL,"
            " deleted_utc TEXT NOT NULL)"
        )
        con.execute(
            "CREATE INDEX IF NOT EXISTS session_tombstone_id ON session_tombstone(id)"
        )
        con.execute(
            "CREATE INDEX IF NOT EXISTS session_tombstone_key ON session_tombstone(session_key)"
        )
        yield
    except BaseException:
        if con.in_transaction:
            if nested:
                con.execute("ROLLBACK TO SAVEPOINT session_admin_write")
                con.execute("RELEASE SAVEPOINT session_admin_write")
            else:
                con.execute("ROLLBACK")
        raise
    if nested:
        con.execute("RELEASE SAVEPOINT session_admin_write")
    else:
        con.execute("COMMIT")


def _live_pair(con, session_id, session_key):
    live = queries.live_sessions_by_id(con, [session_id]).get(session_id)
    if live is None or live["session_key"] != session_key:
        raise SessionNotLive(session_id, session_key)
    return live


def rename_session(db, session_id, session_key, label):
    """Set (or, for ``""``, clear) the display label of a live session.

    The label is validated FIRST and refused, never altered. The (id, key) pair is
    checked before and again inside the write unit. Returns the route's result dict.
    """
    if label != "":
        validate_name(label)
    with queries._open(db) as con:
        _live_pair(con, session_id, session_key)
        with _write_unit(con):
            live = _live_pair(con, session_id, session_key)
            if label == "":
                con.execute(
                    "DELETE FROM session_label WHERE session_key = :key",
                    {"key": session_key},
                )
            else:
                con.execute(
                    "INSERT INTO session_label (session_key, label, updated_utc)"
                    " VALUES (:key, :label, :now)"
                    " ON CONFLICT(session_key) DO UPDATE SET label = excluded.label,"
                    " updated_utc = excluded.updated_utc",
                    {"key": session_key, "label": label, "now": _utc_now_iso()},
                )
    return {
        "session_id": session_id,
        "session_key": session_key,
        "name": live["name"],
        "session_label": label or None,
    }


class DeleteWhileIngesting(IngestInFlightError):
    """An ingest holds the lock, so the delete is declined (D-402).

    Subclasses :class:`IngestInFlightError` so the registered handler emits the existing
    ``{error, tier, name}`` shape; only the sentence differs.
    """

    def __init__(self, subject):
        Exception.__init__(
            self, "An ingest is running. Wait for it to finish, then delete again."
        )
        self.name = subject


def _pair_verifier(pairs):
    """Build ``before(con)``: re-read every (id, key) pair inside the delete transaction.

    Runs under the ``BEGIN IMMEDIATE`` that ``cli.delete_session_rows`` opens, so the
    re-check and the delete see one state of the database. It covers a terminal
    ``prowl ingest --replace --force``, which the process-local INGEST_LOCK cannot see.
    """
    ids = json.dumps(sorted({int(i) for i, _key in pairs}))

    def before(con):
        live = dict(
            con.execute(
                "SELECT id, session_key FROM session WHERE id IN (SELECT value FROM json_each(?))",
                (ids,),
            ).fetchall()
        )
        for session_id, key in pairs:
            if live.get(session_id) != key:
                raise SessionNotLive(session_id, key)

    return before


def _tombstone_writer(rows, keys):
    """Build ``inside(con)``: one tombstone per session, and drop those keys' labels (D-422).

    No DDL here: the tables exist before the delete starts.
    """

    def inside(con):
        con.executemany(
            "INSERT INTO session_tombstone (id, session_key, label, deleted_utc)"
            " VALUES (?, ?, ?, ?)",
            rows,
        )
        if _has_label_table(con):
            con.execute(
                "DELETE FROM session_label WHERE session_key IN (SELECT value FROM json_each(?))",
                (json.dumps(keys),),
            )

    return inside


def delete_sessions(db, pairs):
    """Delete one or many sessions through the shared engine delete (SESS-07, D-398).

    ``pairs`` is a list of ``(id, session_key)``. Cites D-398, D-401, D-402, D-408,
    D-411, D-422. The whole operation runs inside ``ingest_lock()``; a busy lock is
    refused before anything is snapshotted. Every pair is verified live, then one
    online snapshot is taken (``cli.backup_database``), then one transaction deletes
    every session and writes the tombstones. Older snapshots are pruned afterwards.

    Research Pitfall 9: INGEST_LOCK is process-local, so a terminal ``prowl ingest`` can
    still contend; BEGIN IMMEDIATE either waits for it or surfaces the existing retryable
    500 before anything is deleted, and the in-transaction ``_pair_verifier`` refuses 409
    if that writer changed which drive holds an id. The snapshot taken first stays and is
    pruned by retention. This module never swaps files itself (D-401). A symlinked
    ``db`` is resolved for the snapshot and prune only, so they sit beside the real
    file (WR-09).
    """
    real = os.path.realpath(db)
    ids = [int(i) for i, _key in pairs]
    keys = [key for _i, key in pairs]
    with ingest_lock() as acquired:
        if not acquired:
            subject = f"session {ids[0]}" if len(ids) == 1 else f"{len(ids)} sessions"
            raise DeleteWhileIngesting(subject)
        with queries._open(db) as con:
            live = queries.live_sessions_by_id(con, ids)
            for session_id, key in pairs:
                if session_id not in live or live[session_id]["session_key"] != key:
                    raise SessionNotLive(session_id, key)
            labels = queries.session_labels(con)
            now = _utc_now_iso()
            rows = [
                (
                    session_id,
                    key,
                    queries.display_name(labels, key, live[session_id]["name"]),
                    now,
                )
                for session_id, key in pairs
            ]
            with _write_unit(con):
                pass
        snapshot = cli.backup_database(real)
        cli.delete_session_rows(
            db,
            ids,
            before=_pair_verifier(pairs),
            inside=_tombstone_writer(rows, keys),
            verb="delete",
        )
        try:
            cli.prune_snapshots(real, limits.SNAPSHOTS_KEPT)
        except OSError as e:
            _LOG.warning("could not prune old snapshots: %s", escape_capture(str(e)))
    return {
        "deleted": [
            {"session_id": r[0], "session_key": r[1], "display_name": r[2]}
            for r in rows
        ],
        "snapshot": os.path.basename(snapshot) if snapshot else None,
        "snapshots_kept": limits.SNAPSHOTS_KEPT,
    }


def _references(db, keys):
    """Saved queries and reports that name any of ``keys``; listed only, never edited (D-400)."""
    keys = set(keys)
    hit_queries = {}
    for entry in saved_queries.list_saved(db):
        full = saved_queries.get_saved(db, entry["id"])
        try:
            tree = json.loads(full["query"])
            named = query.referenced_session_keys(tree)
        except (ValueError, TypeError, AttributeError, KeyError):
            continue
        if named & keys:
            hit_queries[full["id"]] = full["name"]
    hit_reports = []
    for entry in reports.list_reports(db):
        full = reports.get_report(db, entry["id"])
        definition = full["definition"] if full else None
        if not isinstance(definition, dict):
            continue
        scope = definition.get("default_scope")
        via = None
        listed = False
        if (
            isinstance(scope, dict)
            and scope.get("kind") == "sessions"
            and set(scope.get("sessions") or []) & keys
        ):
            listed = True
        else:
            for section in definition.get("sections") or []:
                if isinstance(section, dict) and section.get("type") == "query":
                    sid = section.get("saved_query_id")
                    if sid in hit_queries:
                        listed, via = True, hit_queries[sid]
                        break
        if listed:
            hit_reports.append({"id": full["id"], "name": full["name"], "via_saved_query": via})
    return {
        "reports": hit_reports,
        "saved_queries": [{"id": i, "name": n} for i, n in hit_queries.items()],
    }


def impact(db, pairs):
    """The read-only delete pre-check for a selection (SESS-08, SESS-11, D-417)."""
    ids = [int(i) for i, _key in pairs]
    with queries._open(db) as con:
        live = queries.live_sessions_by_id(con, ids)
        for session_id, key in pairs:
            if session_id not in live or live[session_id]["session_key"] != key:
                raise SessionNotLive(session_id, key)
        labels = queries.session_labels(con)
        counts = queries.session_impact(con, ids)
    sessions = [
        {
            "session_id": session_id,
            "session_key": key,
            "display_name": queries.display_name(labels, key, live[session_id]["name"]),
        }
        for session_id, key in pairs
    ]
    return {
        "sessions": sessions,
        **counts,
        "references": _references(db, [key for _i, key in pairs]),
        "snapshots_kept": limits.SNAPSHOTS_KEPT,
    }
