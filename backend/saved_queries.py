"""The saved-query store (D-261, D-262, R-10.1-8): named queries in one side table.

This is the ONLY write path phase 10.1 adds, and it writes ONLY ``saved_query``. That
is declared in ``tests/test_backend_queries.WRITE_CONFINED_CENSUS_SUBJECTS`` and the
write census proves no other table is touched. Every statement is a string literal
with bound parameters; nothing is built at runtime.

Things this module deliberately does not do:

* ``saved_query`` has no foreign key, so no ``PRAGMA foreign_keys`` is issued (a
  PRAGMA assignment would also count as a census write).
* There is no SQLAlchemy model in ``backend/models.py``
  (``test_models_mirror_every_table_and_column`` pins the model set to the engine's
  tables), the table is never in ``cli.DELETE_ORDER``, it is never stamped in
  ``PRAGMA user_version`` and it is invisible to ``cli.check_schema_version``: the
  prowl_beacons side-schema precedent.
* The table is created inside the first write's own transaction, never at startup, so
  the application lifespan's write surface is unchanged. Reading the list or an entry
  on a database that has no table writes nothing and does not create it.

A write during an ingest waits sqlite3's default 5 seconds and may raise
``database is locked``, which surfaces as the structural 500. That is acceptable for
one local user. Stored queries are re-validated on every run; that is the route's
job (10.1-12), not this module's.

Names are untrusted text. They are refused, never trimmed or altered, when empty,
whitespace-only, over ``limits.MAX_NAME_CHARS``, not encodable as UTF-8, or holding a
control character, an invisible format character (``Cf``: bidi overrides, zero-width
spaces) or a line or paragraph separator (review WR-10: a name is shown inside the
danger confirmations, where a bidi override could make it read as another entry).
Uniqueness is case-insensitive AND normalisation-insensitive through ``name_key``
(``_name_key``: NFKC, casefold, NFKC) stored under a UNIQUE index: SQLite's NOCASE and
``lower()`` fold ASCII only, so ``Strasse`` and ``STRASSE`` would otherwise be
distinct, and a precomposed ``café`` and ``cafe`` plus a combining accent render
identically. Rows stored before WR-10 carry ``name.casefold()``; the duplicate check
also folds each stored NAME through ``prowl_name_key`` so they are compared alike.
"""

import contextlib
import json
import os
import sqlite3
import time
import unicodedata

from backend import limits, queries, query


class DuplicateNameError(query.QueryRefusal):
    """A saved query already carries this name (case-insensitively).

    Carries the existing entry's id and stored name so the UI can offer an explicit
    Replace (D-262). The message names the condition only, never the name.
    """

    def __init__(self, existing_id, existing_name):
        super().__init__("a saved query already has this name", "name")
        self.existing_id = existing_id
        self.existing_name = existing_name


class SavedQueryNotFound(Exception):
    """No saved query has this id."""

    def __init__(self, saved_id):
        super().__init__("no such saved query")
        self.saved_id = saved_id


#: Unicode categories a name may not hold: controls, invisible format characters (bidi
#: overrides, zero-width spaces), line and paragraph separators, and lone surrogates.
_REFUSED_INVISIBLE = frozenset({"Cf", "Zl", "Zp", "Cs"})

#: The SQL name of the per-connection fold the duplicate check applies to stored names.
NAME_KEY_SQL_NAME = "prowl_name_key"


def _name_key(name):
    """The uniqueness key: NFKC, then casefold, then NFKC again (review WR-10)."""
    return unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", name).casefold())


def validate_name(name):
    """Return ``name`` unchanged if acceptable; else raise ``QueryRefusal`` (operand ``name``)."""
    if type(name) is not str:
        raise query.QueryRefusal("a name must be text", "name")
    if len(name) < 1:
        raise query.QueryRefusal("a name is empty", "name")
    if len(name) > limits.MAX_NAME_CHARS:
        raise query.QueryRefusal(
            "a name is too long", "name", f"at most {limits.MAX_NAME_CHARS} characters"
        )
    if name.strip() == "":
        raise query.QueryRefusal("a name is blank", "name")
    # Review CR-02: a lone surrogate passes the strict str schema but cannot be bound
    # by sqlite3, which used to surface as a 500. It is refused here as text that is not
    # valid, the same guard ``query.validate`` applies to ``q``.
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        raise query.QueryRefusal("a name is not valid text", "name") from None
    if any(unicodedata.category(ch) == "Cc" for ch in name):
        raise query.QueryRefusal("a name holds a control character", "name")
    if any(unicodedata.category(ch) in _REFUSED_INVISIBLE for ch in name):
        raise query.QueryRefusal(
            "a name holds an invisible or line-breaking character", "name"
        )
    return name


def _now():
    return time.time()


def _has_table(con):
    return bool(
        con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'saved_query'"
        ).fetchone()[0]
    )


def _legacy_rows(con):
    """The rows of a ``saved_query`` created WITHOUT ``AUTOINCREMENT``, else ``None``.

    Review finding CR-01: the table was first created as ``id INTEGER PRIMARY KEY``,
    so SQLite handed out ``max(id) + 1`` and deleting the newest entry freed its id for
    the next save (the D-272 hazard). The frontend treats an id as a permanent
    identity, so a reused id hid the new entry and opened the deleted one. A table
    created before the fix keeps its old shape under ``CREATE TABLE IF NOT EXISTS``;
    it is detected here by its stored SQL, inside the write unit, and rebuilt by
    ``_write_unit`` in the same transaction as the write that found it.
    """
    row = con.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'saved_query'"
    ).fetchone()
    if row is None or "AUTOINCREMENT" in (row[0] or "").upper():
        return None
    return con.execute(
        "SELECT id, name, name_key, query, view, created_utc, updated_utc"
        " FROM saved_query ORDER BY id"
    ).fetchall()


@contextlib.contextmanager
def _write_unit(con):
    """One transaction holding the lazy CREATE and the write that follows it.

    Same shape as ``prowl_beacons.ensure_schema``: BEGIN IMMEDIATE (or a SAVEPOINT
    when the caller already holds a transaction), roll back and re-raise on any
    failure, so a first write either leaves the table plus its row or nothing.

    **Ids are never reused (CR-01).** The table is ``AUTOINCREMENT``, so SQLite keeps
    the highest id ever issued in ``sqlite_sequence`` and a deleted id is never handed
    out again. A table created before that change is rebuilt here, atomically, by the
    first write that sees it: its rows are read, the table is dropped and re-created
    with ``AUTOINCREMENT``, and the rows are re-inserted with their own ids, which
    seeds ``sqlite_sequence`` at the highest surviving id. Every statement writes
    ``saved_query`` only (the write-confined census); ``sqlite_sequence`` is
    maintained by SQLite itself. An id deleted before the rebuild that was ABOVE every
    surviving id cannot be known any more and may be issued once more; every id
    deleted after the rebuild is retired for good.
    """
    nested = con.in_transaction
    if nested:
        con.execute("SAVEPOINT saved_query_write")
    else:
        con.execute("BEGIN IMMEDIATE")
    try:
        legacy = _legacy_rows(con)
        if legacy is not None:
            con.execute("DROP TABLE saved_query")
        con.execute(
            "CREATE TABLE IF NOT EXISTS saved_query ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " name TEXT NOT NULL,"
            " name_key TEXT NOT NULL UNIQUE,"
            " query TEXT NOT NULL,"
            " view TEXT NOT NULL,"
            " created_utc REAL NOT NULL,"
            " updated_utc REAL NOT NULL)"
        )
        if legacy:
            con.executemany(
                "INSERT INTO saved_query"
                " (id, name, name_key, query, view, created_utc, updated_utc)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                legacy,
            )
        yield
    except BaseException:
        if con.in_transaction:
            if nested:
                con.execute("ROLLBACK TO SAVEPOINT saved_query_write")
                con.execute("RELEASE SAVEPOINT saved_query_write")
            else:
                con.execute("ROLLBACK")
        raise
    if nested:
        con.execute("RELEASE SAVEPOINT saved_query_write")
    else:
        con.execute("COMMIT")


def _session_keys(db):
    return frozenset(s["session_key"] for s in queries.list_sessions(db))


def _view_text(view):
    return json.dumps(view, sort_keys=True, separators=(",", ":"))


def _row_to_dict(row):
    return {
        "id": row[0],
        "name": row[1],
        "query": row[2],
        "view": json.loads(row[3]),
        "created_utc": row[4],
        "updated_utc": row[5],
    }


def _by_id(con, saved_id):
    return con.execute(
        "SELECT id, name, query, view, created_utc, updated_utc"
        " FROM saved_query WHERE id = :id",
        {"id": saved_id},
    ).fetchone()


@contextlib.contextmanager
def _open_store(db):
    """``queries._open`` plus the ``prowl_name_key`` fold the duplicate check needs."""
    with queries._open(db) as con:
        con.create_function(NAME_KEY_SQL_NAME, 1, _name_key, deterministic=True)
        yield con


def _conflict(con, name_key, own_id):
    """The row other than ``own_id`` whose name folds to ``name_key``, as ``(id, name)``.

    Matches the stored key, and the stored NAME folded now, so a row keyed before
    review WR-10 (``casefold()`` only) is still found by its normalised form.
    """
    return con.execute(
        "SELECT id, name FROM saved_query"
        " WHERE id != :own AND (name_key = :k OR prowl_name_key(name) = :k)"
        " ORDER BY id LIMIT 1",
        {"k": name_key, "own": own_id},
    ).fetchone()


def list_saved(db):
    """Every saved query as ``{id, name, updated_utc}``, newest first; ``[]`` if none."""
    if not os.path.exists(db):
        return []
    with queries._open(db) as con:
        if not _has_table(con):
            return []
        return [
            {"id": r[0], "name": r[1], "updated_utc": r[2]}
            for r in con.execute(
                "SELECT id, name, updated_utc FROM saved_query"
                " ORDER BY updated_utc DESC, id DESC"
            )
        ]


def get_saved(db, saved_id):
    """One saved query in full, or ``None``."""
    if not os.path.exists(db):
        return None
    with queries._open(db) as con:
        if not _has_table(con):
            return None
        row = _by_id(con, saved_id)
        return None if row is None else _row_to_dict(row)


def create_saved(db, name, query_text, view):
    """Validate everything, then insert; a duplicate name raises ``DuplicateNameError``."""
    validate_name(name)
    validated = query.validate(query_text, session_keys=_session_keys(db))
    clean_view = query.validate_view(view)
    name_key = _name_key(name)
    with _open_store(db) as con:
        try:
            with _write_unit(con):
                clash = _conflict(con, name_key, -1)
                if clash is not None:
                    raise DuplicateNameError(clash[0], clash[1])
                now = _now()
                cur = con.execute(
                    "INSERT INTO saved_query"
                    " (name, name_key, query, view, created_utc, updated_utc)"
                    " VALUES (:name, :key, :query, :view, :now, :now)",
                    {
                        "name": name,
                        "key": name_key,
                        "query": validated.canonical,
                        "view": _view_text(clean_view),
                        "now": now,
                    },
                )
                new_id = cur.lastrowid
        except sqlite3.IntegrityError:
            clash = _conflict(con, name_key, -1)
            if clash is None:
                raise
            raise DuplicateNameError(clash[0], clash[1]) from None
        return _row_to_dict(_by_id(con, new_id))


def overwrite_saved(db, saved_id, query_text, view):
    """Replace the query and view of an existing entry; id, name and created_utc stay."""
    validated = query.validate(query_text, session_keys=_session_keys(db))
    clean_view = query.validate_view(view)
    with queries._open(db) as con:
        if not _has_table(con):
            raise SavedQueryNotFound(saved_id)
        with _write_unit(con):
            if _by_id(con, saved_id) is None:
                raise SavedQueryNotFound(saved_id)
            con.execute(
                "UPDATE saved_query SET query = :query, view = :view,"
                " updated_utc = :now WHERE id = :id",
                {
                    "query": validated.canonical,
                    "view": _view_text(clean_view),
                    "now": _now(),
                    "id": saved_id,
                },
            )
        return _row_to_dict(_by_id(con, saved_id))


def rename_saved(db, saved_id, name):
    """Rename an entry; a case-only change to its own name is allowed."""
    validate_name(name)
    name_key = _name_key(name)
    with _open_store(db) as con:
        if not _has_table(con):
            raise SavedQueryNotFound(saved_id)
        try:
            with _write_unit(con):
                if _by_id(con, saved_id) is None:
                    raise SavedQueryNotFound(saved_id)
                clash = _conflict(con, name_key, saved_id)
                if clash is not None:
                    raise DuplicateNameError(clash[0], clash[1])
                con.execute(
                    "UPDATE saved_query SET name = :name, name_key = :key,"
                    " updated_utc = :now WHERE id = :id",
                    {"name": name, "key": name_key, "now": _now(), "id": saved_id},
                )
        except sqlite3.IntegrityError:
            clash = _conflict(con, name_key, saved_id)
            if clash is None:
                raise
            raise DuplicateNameError(clash[0], clash[1]) from None
        return _row_to_dict(_by_id(con, saved_id))


def delete_saved(db, saved_id):
    """Delete an entry; False when it (or the table) is absent. Never creates the table."""
    if not os.path.exists(db):
        return False
    with queries._open(db) as con:
        if not _has_table(con):
            return False
        with _write_unit(con):
            cur = con.execute(
                "DELETE FROM saved_query WHERE id = :id", {"id": saved_id}
            )
            return cur.rowcount > 0
