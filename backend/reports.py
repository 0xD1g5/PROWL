"""The report store (10.2-03, D-273, D-274, D-275): named report definitions in one side table.

A report is a DEFINITION only: a name, an ordered list of typed sections and a default
scope. The ``report`` table has no column that could hold a rendered value, a count or
a row; nothing rendered is ever stored (D-273). This module writes ONLY ``report``,
declared in ``tests/test_backend_queries.WRITE_CONFINED_CENSUS_SUBJECTS``. Every
statement is a string literal with bound parameters.

Things this module deliberately does not do (the ``saved_queries`` obligations):

* ``report`` has no foreign key, so no ``PRAGMA foreign_keys`` is issued.
* There is no SQLAlchemy model in ``backend/models.py``, the table is never in
  ``cli.DELETE_ORDER`` and it is invisible to ``cli.check_schema_version``.
* The table is created inside the first write's own transaction, never at startup.
  Reading on a database with no table writes nothing and does not create it.

Definitions and scopes are untrusted. The validators here refuse, never alter: exact
key sets, ``type(x) is int`` ids, limits as refusals, and messages that name the
condition and the operand path but never echo the value. A stored definition is
validated again on read (``revalidate``), because the sessions a default scope names
can be deleted after the report was saved.
"""

import contextlib
import datetime
import json
import os
import re
import sqlite3
import time
import unicodedata

from backend import limits, queries, query, saved_queries

DEFINITION_VERSION = 1
SECTION_TYPES = ("text", "query", "pqc", "summary", "compare")
_REFUSED_TEXT_CATEGORIES = frozenset({"Cf", "Zl", "Zp", "Cs"})
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MAX_ID = 2**63 - 1


class ReportDuplicateNameError(query.QueryRefusal):
    """A report already carries this name (case- and normalisation-insensitively)."""

    def __init__(self, existing_id, existing_name):
        super().__init__("a report already has this name", "name")
        self.existing_id = existing_id
        self.existing_name = existing_name


class ReportNotFound(Exception):
    """No report has this id."""

    def __init__(self, report_id):
        super().__init__("no such report")
        self.report_id = report_id


# --- validation ---------------------------------------------------------------------


def _refuse(message, operand, accepted=None):
    raise query.QueryRefusal(message, operand, accepted)


def _loads(text, operand):
    """``json.loads`` with the strict hooks, every failure re-raised under ``operand``."""

    def refuse_constant(_name):
        _refuse(f"{operand} holds a number that is not finite", operand)

    def no_duplicates(pairs):
        seen = {}
        for key, value in pairs:
            if key in seen:
                _refuse(f"{operand} repeats a key within one object", operand)
            seen[key] = value
        return seen

    try:
        return json.loads(
            text, parse_constant=refuse_constant, object_pairs_hook=no_duplicates
        )
    except query.QueryRefusal:
        raise
    except (ValueError, RecursionError):
        raise query.QueryRefusal(f"{operand} is not valid JSON", operand) from None


def _validate_text(text, operand):
    """A text section body: LF allowed, CR / Cc / Cf / Zl / Zp / lone surrogates refused."""
    if type(text) is not str:
        _refuse("text must be text", operand)
    if not query._text_ok(text):
        _refuse("text is not valid text", operand)
    if len(text) > limits.MAX_TEXT_SECTION_CHARS:
        _refuse(
            "text is too long",
            operand,
            f"at most {limits.MAX_TEXT_SECTION_CHARS} characters",
        )
    if "\r" in text:
        _refuse("text holds a carriage return", operand)
    for ch in text:
        cat = unicodedata.category(ch)
        if cat == "Cc" and ch != "\n":
            _refuse("text holds a control character", operand)
        if cat in _REFUSED_TEXT_CATEGORIES:
            _refuse("text holds an invisible or line-breaking character", operand)
    return text


def validate_scope(obj, operand, *, session_keys=None):
    """Return ``obj`` unchanged if it is a well-formed scope; else raise ``QueryRefusal``.

    ``session_keys`` (a collection of live keys) turns on the liveness check; ``None``
    skips it (a run's ``compare_to`` is checked by the renderer).
    """
    if type(obj) is not dict:
        _refuse("a scope must be an object", operand)
    kind = obj.get("kind")
    if kind == "sessions":
        if set(obj) != {"kind", "sessions"}:
            _refuse("a scope has the wrong keys", operand, ["kind", "sessions"])
        keys = obj["sessions"]
        if type(keys) is not list:
            _refuse("sessions must be a list", f"{operand}.sessions")
        if len(keys) > limits.MAX_SCOPE_SESSIONS:
            _refuse(
                "too many sessions",
                f"{operand}.sessions",
                f"at most {limits.MAX_SCOPE_SESSIONS}",
            )
        seen = set()
        for i, key in enumerate(keys):
            here = f"{operand}.sessions[{i}]"
            if type(key) is not str or not query._text_ok(key):
                _refuse("a session key must be text", here)
            if key in seen:
                _refuse("a session key is repeated", here)
            seen.add(key)
            if session_keys is not None and key not in session_keys:
                _refuse("this value names no session in this database", here)
        return obj
    if kind == "dates":
        if set(obj) != {"kind", "from", "to"}:
            _refuse("a scope has the wrong keys", operand, ["kind", "from", "to"])
        parsed = {}
        for name in ("from", "to"):
            value = obj[name]
            here = f"{operand}.{name}"
            if type(value) is not str or not _DATE_RE.match(value):
                _refuse("a date must be YYYY-MM-DD", here)
            try:
                parsed[name] = datetime.date.fromisoformat(value)
            except ValueError:
                _refuse("a date is not a real calendar date", here)
        if parsed["from"] > parsed["to"]:
            _refuse("the range starts after it ends", operand)
        return obj
    _refuse("a scope kind must be sessions or dates", f"{operand}.kind", ["sessions", "dates"])


def parse_scope(text, operand, *, session_keys=None):
    """Parse and validate a scope given as JSON text (a run's ``scope`` / ``compare_to``)."""
    if type(text) is not str:
        _refuse(f"{operand} must be text", operand)
    if not query._text_ok(text):
        _refuse(f"{operand} is not valid text", operand)
    if len(text.encode("utf-8")) > limits.MAX_SCOPE_BYTES:
        _refuse(
            f"{operand} is too long", operand, f"at most {limits.MAX_SCOPE_BYTES} bytes"
        )
    return validate_scope(_loads(text, operand), operand, session_keys=session_keys)


def _validate_section(section, i):
    here = f"sections[{i}]"
    if type(section) is not dict:
        _refuse("a section must be an object", here)
    kind = section.get("type")
    if type(kind) is not str or kind not in SECTION_TYPES:
        _refuse("a section type is not recognised", f"{here}.type", list(SECTION_TYPES))
    expected = {
        "text": {"type", "text"},
        "query": {"type", "saved_query_id", "heading"},
        "pqc": {"type"},
        "summary": {"type"},
        "compare": {"type", "radius_m"},
    }[kind]
    if set(section) != expected:
        _refuse("a section has the wrong keys", here, sorted(expected))
    if kind == "text":
        _validate_text(section["text"], f"{here}.text")
    elif kind == "compare":
        r = section["radius_m"]
        if not query._is_int(r) or not (
            limits.COMPARE_RADIUS_MIN_M <= r <= limits.COMPARE_RADIUS_MAX_M
        ):
            _refuse(
                "a coverage radius must be a whole number of metres in range",
                f"{here}.radius_m",
                f"{limits.COMPARE_RADIUS_MIN_M}..{limits.COMPARE_RADIUS_MAX_M}",
            )
    elif kind == "query":
        sid = section["saved_query_id"]
        if not query._is_int(sid) or not 1 <= sid <= _MAX_ID:
            _refuse("a saved query id must be a positive integer", f"{here}.saved_query_id")
        heading = section["heading"]
        if heading is not None:
            try:
                saved_queries.validate_name(heading)
            except query.QueryRefusal as exc:
                raise query.QueryRefusal(
                    str(exc).replace("a name", "a heading", 1),
                    f"{here}.heading",
                    exc.accepted,
                ) from None


def validate_definition(raw, *, session_keys, default_scope_liveness=True):
    """Return the parsed definition unchanged if valid; else raise ``QueryRefusal``.

    ``default_scope_liveness=False`` keeps every shape check but skips the liveness of
    the stored default scope's keys: a run given an explicit ``scope`` never reads the
    default, so a deleted session named only there must not refuse it (WR-05, D-276).
    """
    if type(raw) is not str:
        _refuse("definition must be text", "definition")
    if not query._text_ok(raw):
        _refuse("definition is not valid text", "definition")
    if len(raw.encode("utf-8")) > limits.MAX_REPORT_BYTES:
        _refuse(
            "definition is too long",
            "definition",
            f"at most {limits.MAX_REPORT_BYTES} bytes",
        )
    obj = _loads(raw, "definition")
    if type(obj) is not dict:
        _refuse("definition must be an object", "definition")
    if set(obj) != {"v", "default_scope", "sections"}:
        _refuse("definition has the wrong keys", "definition", ["default_scope", "sections", "v"])
    if not query._is_int(obj["v"]) or obj["v"] != DEFINITION_VERSION:
        _refuse("unsupported definition version", "v", [DEFINITION_VERSION])
    # WR-06: Run report writes the default into the URL as ``scope``, so the URL's cap
    # binds it here too (compact JSON, the length the run view sends).
    if len(_canonical(obj["default_scope"]).encode("utf-8")) > limits.MAX_SCOPE_BYTES:
        _refuse(
            "default_scope is too long",
            "default_scope",
            f"at most {limits.MAX_SCOPE_BYTES} bytes",
        )
    validate_scope(
        obj["default_scope"],
        "default_scope",
        session_keys=session_keys if default_scope_liveness else None,
    )
    sections = obj["sections"]
    if type(sections) is not list or not 1 <= len(sections) <= limits.MAX_REPORT_SECTIONS:
        _refuse("a report needs a list of sections", "sections", f"1..{limits.MAX_REPORT_SECTIONS}")
    for i, section in enumerate(sections):
        _validate_section(section, i)
    return obj


# --- the store ----------------------------------------------------------------------


def _now():
    return time.time()


def _has_table(con):
    return bool(
        con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type = 'table' AND name = 'report'"
        ).fetchone()[0]
    )


@contextlib.contextmanager
def _write_unit(con):
    """One transaction holding the lazy CREATE and the write that follows it.

    BEGIN IMMEDIATE (or a SAVEPOINT when the caller already holds a transaction);
    rolled back and re-raised on any failure, so a first write leaves the table plus
    its row or nothing. ``AUTOINCREMENT`` from birth: a deleted id is never reused.
    """
    nested = con.in_transaction
    if nested:
        con.execute("SAVEPOINT report_write")
    else:
        con.execute("BEGIN IMMEDIATE")
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS report ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " name TEXT NOT NULL,"
            " name_key TEXT NOT NULL UNIQUE,"
            " definition TEXT NOT NULL,"
            " created_utc REAL NOT NULL,"
            " updated_utc REAL NOT NULL)"
        )
        yield
    except BaseException:
        if con.in_transaction:
            if nested:
                con.execute("ROLLBACK TO SAVEPOINT report_write")
                con.execute("RELEASE SAVEPOINT report_write")
            else:
                con.execute("ROLLBACK")
        raise
    if nested:
        con.execute("RELEASE SAVEPOINT report_write")
    else:
        con.execute("COMMIT")


def _session_keys(db):
    return frozenset(s["session_key"] for s in queries.list_sessions(db))


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _row_to_dict(row):
    text = row[2]
    try:
        definition = json.loads(text)
    except ValueError:
        definition = None
    return {
        "id": row[0],
        "name": row[1],
        "definition": definition,
        "definition_text": text,
        "created_utc": row[3],
        "updated_utc": row[4],
    }


def _by_id(con, report_id):
    return con.execute(
        "SELECT id, name, definition, created_utc, updated_utc"
        " FROM report WHERE id = :id",
        {"id": report_id},
    ).fetchone()


@contextlib.contextmanager
def _open_store(db):
    """``queries._open`` plus the ``prowl_name_key`` fold the duplicate check needs."""
    with queries._open(db) as con:
        con.create_function(
            saved_queries.NAME_KEY_SQL_NAME,
            1,
            saved_queries._name_key,
            deterministic=True,
        )
        yield con


def _conflict(con, name_key, own_id):
    return con.execute(
        "SELECT id, name FROM report"
        " WHERE id != :own AND (name_key = :k OR prowl_name_key(name) = :k)"
        " ORDER BY id LIMIT 1",
        {"k": name_key, "own": own_id},
    ).fetchone()


def _section_count(definition):
    try:
        return len(json.loads(definition)["sections"])
    except (ValueError, KeyError, TypeError):
        return 0


def list_reports(db):
    """Every report as ``{id, name, sections, updated_utc}``, newest first; ``[]`` if none."""
    if not os.path.exists(db):
        return []
    with queries._open(db) as con:
        if not _has_table(con):
            return []
        return [
            {"id": r[0], "name": r[1], "sections": _section_count(r[2]), "updated_utc": r[3]}
            for r in con.execute(
                "SELECT id, name, definition, updated_utc FROM report"
                " ORDER BY updated_utc DESC, id DESC"
            )
        ]


def get_report(db, report_id):
    """One report in full, or ``None``. Never raises for a row that no longer validates."""
    if not os.path.exists(db):
        return None
    with queries._open(db) as con:
        if not _has_table(con):
            return None
        row = _by_id(con, report_id)
        return None if row is None else _row_to_dict(row)


def create_report(db, name, definition_text):
    """Validate everything, then insert; a duplicate name raises ``ReportDuplicateNameError``."""
    saved_queries.validate_name(name)
    validated = validate_definition(definition_text, session_keys=_session_keys(db))
    name_key = saved_queries._name_key(name)
    with _open_store(db) as con:
        try:
            with _write_unit(con):
                clash = _conflict(con, name_key, -1)
                if clash is not None:
                    raise ReportDuplicateNameError(clash[0], clash[1])
                cur = con.execute(
                    "INSERT INTO report"
                    " (name, name_key, definition, created_utc, updated_utc)"
                    " VALUES (:name, :key, :definition, :now, :now)",
                    {
                        "name": name,
                        "key": name_key,
                        "definition": _canonical(validated),
                        "now": _now(),
                    },
                )
                new_id = cur.lastrowid
        except sqlite3.IntegrityError:
            clash = _conflict(con, name_key, -1)
            if clash is None:
                raise
            raise ReportDuplicateNameError(clash[0], clash[1]) from None
        return _row_to_dict(_by_id(con, new_id))


def overwrite_report(db, report_id, definition_text):
    """Replace the definition of an existing report; id, name and created_utc stay."""
    validated = validate_definition(definition_text, session_keys=_session_keys(db))
    with queries._open(db) as con:
        if not _has_table(con):
            raise ReportNotFound(report_id)
        with _write_unit(con):
            if _by_id(con, report_id) is None:
                raise ReportNotFound(report_id)
            con.execute(
                "UPDATE report SET definition = :definition, updated_utc = :now"
                " WHERE id = :id",
                {"definition": _canonical(validated), "now": _now(), "id": report_id},
            )
        return _row_to_dict(_by_id(con, report_id))


def rename_report(db, report_id, name):
    """Rename a report; a case-only change to its own name is allowed."""
    saved_queries.validate_name(name)
    name_key = saved_queries._name_key(name)
    with _open_store(db) as con:
        if not _has_table(con):
            raise ReportNotFound(report_id)
        try:
            with _write_unit(con):
                if _by_id(con, report_id) is None:
                    raise ReportNotFound(report_id)
                clash = _conflict(con, name_key, report_id)
                if clash is not None:
                    raise ReportDuplicateNameError(clash[0], clash[1])
                con.execute(
                    "UPDATE report SET name = :name, name_key = :key, updated_utc = :now"
                    " WHERE id = :id",
                    {"name": name, "key": name_key, "now": _now(), "id": report_id},
                )
        except sqlite3.IntegrityError:
            clash = _conflict(con, name_key, report_id)
            if clash is None:
                raise
            raise ReportDuplicateNameError(clash[0], clash[1]) from None
        return _row_to_dict(_by_id(con, report_id))


def delete_report(db, report_id):
    """Delete a report; False when it (or the table) is absent. Never creates the table."""
    if not os.path.exists(db):
        return False
    with queries._open(db) as con:
        if not _has_table(con):
            return False
        with _write_unit(con):
            cur = con.execute("DELETE FROM report WHERE id = :id", {"id": report_id})
            return cur.rowcount > 0


def revalidate(db, entry, *, default_scope_liveness=True):
    """Re-run the strict validator on a stored entry: ``(True, None)`` or ``(False, refusal)``.

    ``default_scope_liveness`` is passed through to :func:`validate_definition`.
    """
    try:
        validate_definition(
            entry["definition_text"],
            session_keys=_session_keys(db),
            default_scope_liveness=default_scope_liveness,
        )
    except query.QueryRefusal as exc:
        return False, {"error": str(exc), "operand": exc.operand}
    return True, None
