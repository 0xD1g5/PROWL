"""The saved-query store (10.1-06): CRUD, Unicode uniqueness, atomic schema, no write on read.

Test discipline: every behaviour test here carries a recorded mutation check (see the
plan SUMMARY), so a test that cannot fail under its mutation does not belong here.
Each test builds its own writable database in ``tmp_path``; no shared state.
"""

import json
import sqlite3

import pytest
from conftest import build_cased_ssid_db

import cli
from backend import query, saved_queries

HIDE_ORDER = ["vendor", "channel"]


def _db(tmp_path):
    return build_cased_ssid_db(tmp_path)


def _tables(db):
    con = sqlite3.connect(db)
    try:
        return {
            r[0]
            for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    finally:
        con.close()


def _session_key(db):
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT session_key FROM session").fetchone()[0]
    finally:
        con.close()


def _q(field="security", op="any_of", value=("wep", "open")):
    return json.dumps(
        {
            "v": 1,
            "match": "all",
            "groups": [
                {
                    "match": "all",
                    "conditions": [{"field": field, "op": op, "value": list(value)}],
                }
            ],
        }
    )


def _view(hide=("channel", "vendor"), sort="best_power", direction="desc"):
    return {"hide": list(hide), "sort": sort, "dir": direction}


def _row_count(db):
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT count(*) FROM saved_query").fetchone()[0]
    finally:
        con.close()


def test_fresh_database_reads_and_delete_write_nothing(tmp_path):
    db = _db(tmp_path)
    assert saved_queries.list_saved(db) == []
    assert saved_queries.get_saved(db, 1) is None
    assert saved_queries.delete_saved(db, 1) is False
    assert "saved_query" not in _tables(db)


def test_missing_file_is_not_created_by_reads(tmp_path):
    db = tmp_path / "absent.db"
    assert saved_queries.list_saved(db) == []
    assert saved_queries.get_saved(db, 1) is None
    assert saved_queries.delete_saved(db, 1) is False
    assert not db.exists()


def test_create_then_list_and_get(tmp_path):
    db = _db(tmp_path)
    made = saved_queries.create_saved(db, "Open nets", _q(), _view())
    listed = saved_queries.list_saved(db)
    assert [set(e) for e in listed] == [{"id", "name", "updated_utc"}]
    assert listed[0]["id"] == made["id"]
    assert listed[0]["name"] == "Open nets"
    got = saved_queries.get_saved(db, made["id"])
    assert got["query"] == query.validate(_q(), session_keys=frozenset()).canonical
    assert got["view"]["hide"] == [
        c for c in query.RESULT_COLUMNS if c in ("channel", "vendor")
    ]
    assert got["view"]["sort"] == "best_power"
    assert got["created_utc"] == got["updated_utc"]


def test_an_empty_hide_list_is_stored_as_nothing_hidden(tmp_path):
    db = _db(tmp_path)
    made = saved_queries.create_saved(db, "Show all", _q(), _view(hide=()))
    assert saved_queries.get_saved(db, made["id"])["view"]["hide"] == []


def test_unicode_case_variant_names_are_duplicates(tmp_path):
    db = _db(tmp_path)
    first = saved_queries.create_saved(db, "Straße", _q(), _view())
    with pytest.raises(saved_queries.DuplicateNameError) as err:
        saved_queries.create_saved(db, "STRASSE", _q(), _view())
    assert err.value.operand == "name"
    assert err.value.existing_id == first["id"]
    assert err.value.existing_name == "Straße"
    assert "Straße" not in str(err.value) and "STRASSE" not in str(err.value)
    assert _row_count(db) == 1


def test_rename_to_a_case_variant_of_itself_is_allowed(tmp_path):
    db = _db(tmp_path)
    made = saved_queries.create_saved(db, "open nets", _q(), _view())
    renamed = saved_queries.rename_saved(db, made["id"], "OPEN NETS")
    assert renamed["name"] == "OPEN NETS"
    assert saved_queries.get_saved(db, made["id"])["name"] == "OPEN NETS"


def test_rename_to_another_entrys_name_is_a_duplicate(tmp_path):
    db = _db(tmp_path)
    a = saved_queries.create_saved(db, "alpha", _q(), _view())
    b = saved_queries.create_saved(db, "beta", _q(), _view())
    with pytest.raises(saved_queries.DuplicateNameError) as err:
        saved_queries.rename_saved(db, b["id"], "ALPHA")
    assert err.value.existing_id == a["id"]
    assert err.value.existing_name == "alpha"
    assert saved_queries.get_saved(db, b["id"])["name"] == "beta"


def test_rename_of_a_missing_entry_is_not_found(tmp_path):
    db = _db(tmp_path)
    saved_queries.create_saved(db, "alpha", _q(), _view())
    with pytest.raises(saved_queries.SavedQueryNotFound):
        saved_queries.rename_saved(db, 999, "gamma")


def test_overwrite_keeps_identity_and_advances_updated(tmp_path, monkeypatch):
    db = _db(tmp_path)
    monkeypatch.setattr(saved_queries, "_now", lambda: 1000.0)
    made = saved_queries.create_saved(db, "keep", _q(), _view())
    monkeypatch.setattr(saved_queries, "_now", lambda: 2000.0)
    new_q = _q(value=("wpa2",))
    out = saved_queries.overwrite_saved(
        db, made["id"], new_q, _view(hide=(), sort="essid", direction="asc")
    )
    assert out["id"] == made["id"]
    assert out["name"] == "keep"
    assert out["created_utc"] == 1000.0
    assert out["updated_utc"] == 2000.0
    assert out["query"] == query.validate(new_q, session_keys=frozenset()).canonical
    assert out["view"] == {"hide": [], "sort": "essid", "dir": "asc"}


def test_overwrite_of_a_missing_entry_is_not_found_and_creates_no_table(tmp_path):
    db = _db(tmp_path)
    with pytest.raises(saved_queries.SavedQueryNotFound):
        saved_queries.overwrite_saved(db, 1, _q(), _view())
    assert "saved_query" not in _tables(db)


def test_list_order_is_updated_descending_then_id_descending(tmp_path, monkeypatch):
    db = _db(tmp_path)
    clock = iter([10.0, 10.0, 5.0])
    monkeypatch.setattr(saved_queries, "_now", lambda: next(clock))
    a = saved_queries.create_saved(db, "a", _q(), _view())
    b = saved_queries.create_saved(db, "b", _q(), _view())
    c = saved_queries.create_saved(db, "c", _q(), _view())
    assert [e["id"] for e in saved_queries.list_saved(db)] == [
        b["id"],
        a["id"],
        c["id"],
    ]


def test_delete_removes_and_reports(tmp_path):
    db = _db(tmp_path)
    made = saved_queries.create_saved(db, "gone", _q(), _view())
    assert saved_queries.delete_saved(db, made["id"]) is True
    assert saved_queries.delete_saved(db, made["id"]) is False
    assert saved_queries.list_saved(db) == []


@pytest.mark.parametrize(
    "name",
    ["", "   ", "x" * 81, "bad\x00name", "tab\tname", "line\nbreak", 7, None],
)
def test_bad_names_are_refused_before_any_write(tmp_path, name):
    db = _db(tmp_path)
    with pytest.raises(query.QueryRefusal) as err:
        saved_queries.create_saved(db, name, _q(), _view())
    assert err.value.operand == "name"
    assert "saved_query" not in _tables(db)


def test_an_80_character_name_is_accepted_unaltered(tmp_path):
    db = _db(tmp_path)
    name = " " + "x" * 78 + " "
    made = saved_queries.create_saved(db, name, _q(), _view())
    assert saved_queries.get_saved(db, made["id"])["name"] == name


def test_an_invalid_query_is_refused_before_any_write(tmp_path):
    db = _db(tmp_path)
    with pytest.raises(query.QueryRefusal) as err:
        saved_queries.create_saved(db, "n", _q(field="nonesuch"), _view())
    assert err.value.operand == "groups[0].conditions[0].field"
    assert "saved_query" not in _tables(db)


def test_an_invalid_view_is_refused_before_any_write(tmp_path):
    db = _db(tmp_path)
    with pytest.raises(query.QueryRefusal) as err:
        saved_queries.create_saved(db, "n", _q(), _view(hide=("nonesuch",)))
    assert err.value.operand == "view.hide"
    assert "saved_query" not in _tables(db)


def test_a_session_key_that_is_not_live_is_refused(tmp_path):
    db = _db(tmp_path)
    stale = json.dumps(
        {
            "v": 1,
            "match": "all",
            "groups": [
                {
                    "match": "all",
                    "conditions": [
                        {"field": "session", "op": "is", "value": "no-such-session"}
                    ],
                }
            ],
        }
    )
    with pytest.raises(query.QueryRefusal) as err:
        saved_queries.create_saved(db, "n", stale, _view())
    assert err.value.operand == "groups[0].conditions[0].value"
    assert "saved_query" not in _tables(db)


def test_a_live_session_key_is_accepted(tmp_path):
    db = _db(tmp_path)
    live = json.dumps(
        {
            "v": 1,
            "match": "all",
            "groups": [
                {
                    "match": "all",
                    "conditions": [
                        {"field": "session", "op": "is", "value": _session_key(db)}
                    ],
                }
            ],
        }
    )
    assert saved_queries.create_saved(db, "n", live, _view())["id"] >= 1


def test_a_failed_first_write_leaves_no_table(tmp_path, monkeypatch):
    db = _db(tmp_path)

    def boom():
        raise RuntimeError("clock failed after the CREATE ran")

    monkeypatch.setattr(saved_queries, "_now", boom)
    with pytest.raises(RuntimeError):
        saved_queries.create_saved(db, "n", _q(), _view())
    assert "saved_query" not in _tables(db)


def test_schema_version_check_still_passes_after_a_create(tmp_path):
    db = _db(tmp_path)
    saved_queries.create_saved(db, "n", _q(), _view())
    cli.check_schema_version(db)


# --- review finding CR-01: ids are never reused ------------------------------------

_LEGACY_CREATE = (
    "CREATE TABLE saved_query ("
    " id INTEGER PRIMARY KEY,"
    " name TEXT NOT NULL,"
    " name_key TEXT NOT NULL UNIQUE,"
    " query TEXT NOT NULL,"
    " view TEXT NOT NULL,"
    " created_utc REAL NOT NULL,"
    " updated_utc REAL NOT NULL)"
)


def _table_sql(db):
    con = sqlite3.connect(db)
    try:
        return con.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'saved_query'"
        ).fetchone()[0]
    finally:
        con.close()


def _legacy_db(tmp_path):
    """A database whose saved_query was created before CR-01, holding ids 1 and 2."""
    db = _db(tmp_path)
    canonical = query.validate(_q(), session_keys=frozenset()).canonical
    con = sqlite3.connect(db)
    try:
        con.execute(_LEGACY_CREATE)
        con.executemany(
            "INSERT INTO saved_query VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (1, "First", "first", canonical, '{"dir":"desc","hide":[],"sort":"best_power"}', 10.0, 11.0),
                (2, "Second", "second", canonical, '{"dir":"asc","hide":[],"sort":"essid"}', 20.0, 21.0),
            ],
        )
        con.commit()
    finally:
        con.close()
    return db


def test_a_deleted_newest_id_is_not_reused_on_a_fresh_database(tmp_path):
    db = _db(tmp_path)
    first = saved_queries.create_saved(db, "A", _q(), _view())
    second = saved_queries.create_saved(db, "B", _q(), _view())
    assert saved_queries.delete_saved(db, second["id"]) is True
    third = saved_queries.create_saved(db, "C", _q(), _view())
    assert third["id"] not in (first["id"], second["id"])
    assert third["id"] > second["id"]
    assert "AUTOINCREMENT" in _table_sql(db).upper()


def test_a_legacy_table_is_rebuilt_and_its_deleted_newest_id_retired(tmp_path):
    db = _legacy_db(tmp_path)
    assert "AUTOINCREMENT" not in _table_sql(db).upper()
    before = saved_queries.get_saved(db, 1)
    assert saved_queries.delete_saved(db, 2) is True
    assert "AUTOINCREMENT" in _table_sql(db).upper()
    made = saved_queries.create_saved(db, "Third", _q(), _view())
    assert made["id"] == 3
    assert saved_queries.get_saved(db, 1) == before
    assert [e["id"] for e in saved_queries.list_saved(db)] == [3, 1]
    with pytest.raises(saved_queries.DuplicateNameError) as err:
        saved_queries.create_saved(db, "FIRST", _q(), _view())
    assert err.value.existing_id == 1


def test_a_legacy_table_rebuild_continues_from_its_highest_id(tmp_path):
    db = _legacy_db(tmp_path)
    made = saved_queries.create_saved(db, "Third", _q(), _view())
    assert made["id"] == 3
    assert saved_queries.delete_saved(db, 3) is True
    assert saved_queries.create_saved(db, "Fourth", _q(), _view())["id"] == 4


def test_a_failed_write_leaves_a_legacy_table_untouched(tmp_path, monkeypatch):
    db = _legacy_db(tmp_path)
    before_sql = _table_sql(db)
    before_rows = saved_queries.list_saved(db)

    def boom():
        raise RuntimeError("clock failed after the rebuild ran")

    monkeypatch.setattr(saved_queries, "_now", boom)
    with pytest.raises(RuntimeError):
        saved_queries.create_saved(db, "n", _q(), _view())
    assert _table_sql(db) == before_sql
    assert saved_queries.list_saved(db) == before_rows


# --- review finding CR-02: a lone surrogate is a refusal, not a 500 ------------------


@pytest.mark.parametrize("name", ["a\ud800b", "\udfff", "ok\udc80"])
def test_a_name_holding_a_lone_surrogate_is_refused_before_any_write(tmp_path, name):
    db = _db(tmp_path)
    with pytest.raises(query.QueryRefusal) as err:
        saved_queries.create_saved(db, name, _q(), _view())
    assert err.value.operand == "name"
    assert "saved_query" not in _tables(db)
    made = saved_queries.create_saved(db, "fine", _q(), _view())
    with pytest.raises(query.QueryRefusal) as err:
        saved_queries.rename_saved(db, made["id"], name)
    assert err.value.operand == "name"
    assert saved_queries.get_saved(db, made["id"])["name"] == "fine"


# --- review finding WR-10: invisible characters and normalisation ---------------------


@pytest.mark.parametrize(
    "name",
    ["a\u202eb", "zero\u200bwidth", "line\u2028sep", "para\u2029sep", "\ufeffbom"],
)
def test_a_name_holding_an_invisible_or_separator_character_is_refused(tmp_path, name):
    db = _db(tmp_path)
    with pytest.raises(query.QueryRefusal) as err:
        saved_queries.create_saved(db, name, _q(), _view())
    assert err.value.operand == "name"
    assert "saved_query" not in _tables(db)


def test_canonically_equivalent_names_are_duplicates(tmp_path):
    db = _db(tmp_path)
    made = saved_queries.create_saved(db, "caf\u00e9", _q(), _view())
    with pytest.raises(saved_queries.DuplicateNameError) as err:
        saved_queries.create_saved(db, "CAFE\u0301", _q(), _view())
    assert err.value.existing_id == made["id"]
    other = saved_queries.create_saved(db, "other", _q(), _view())
    with pytest.raises(saved_queries.DuplicateNameError):
        saved_queries.rename_saved(db, other["id"], "cafe\u0301")
    assert _row_count(db) == 2


def test_a_row_keyed_before_normalisation_is_still_a_duplicate(tmp_path):
    db = _db(tmp_path)
    saved_queries.create_saved(db, "seed", _q(), _view())
    decomposed = "cafe\u0301"
    con = sqlite3.connect(db)
    try:
        con.execute(
            "INSERT INTO saved_query"
            " (name, name_key, query, view, created_utc, updated_utc)"
            " SELECT ?, ?, query, view, created_utc, updated_utc FROM saved_query"
            " WHERE name = 'seed'",
            (decomposed, decomposed.casefold()),
        )
        con.commit()
        legacy_id = con.execute(
            "SELECT id FROM saved_query WHERE name = ?", (decomposed,)
        ).fetchone()[0]
    finally:
        con.close()
    with pytest.raises(saved_queries.DuplicateNameError) as err:
        saved_queries.create_saved(db, "Caf\u00e9", _q(), _view())
    assert err.value.existing_id == legacy_id
