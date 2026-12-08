"""The report store (10.2-03): strict definition / scope validators, then the CRUD store.

Each test builds its own writable database in ``tmp_path``; no shared state. A report
is a definition only (D-273), so nothing rendered is ever asserted as stored here.
"""

import json
import sqlite3

import pytest
from conftest import build_cased_ssid_db

import cli
from backend import limits, query, reports

LIVE = "live-key"


def _defn(**over):
    d = {
        "v": 1,
        "default_scope": {"kind": "sessions", "sessions": [LIVE]},
        "sections": [{"type": "pqc"}],
    }
    d.update(over)
    return d


def _with_sections(*sections):
    return _defn(sections=list(sections))


def _text(s):
    return {"type": "text", "text": s}


def _q(sid=1, heading=None):
    return {"type": "query", "saved_query_id": sid, "heading": heading}


def _validate(obj, keys=frozenset({LIVE})):
    raw = obj if isinstance(obj, str) else json.dumps(obj)
    return reports.validate_definition(raw, session_keys=keys)


def _refusal(obj, keys=frozenset({LIVE})):
    with pytest.raises(query.QueryRefusal) as exc:
        _validate(obj, keys)
    return exc.value


def test_minimal_definition_validates_and_round_trips():
    d = _defn()
    assert _validate(d) == d


@pytest.mark.parametrize(
    ("raw", "operand"),
    [
        ("{not json", "definition"),
        ('{"v": NaN}', "definition"),
        ('{"v":1,"v":1}', "definition"),
        (
            (
                '{"v":1,"default_scope":{"kind":"sessions","sessions":[],"sessions":[]},'
                '"sections":[{"type":"pqc"}]}'
            ),
            "definition",
        ),
        (json.dumps({**_defn(), "extra": 1}), "definition"),
        (json.dumps([1]), "definition"),
        (json.dumps(_defn(v=2)), "v"),
        (json.dumps(_defn(v=True)), "v"),
        (json.dumps(_defn(sections=[])), "sections"),
        (json.dumps(_defn(sections=[{"type": "pqc"}] * 33)), "sections"),
        (json.dumps(_defn(sections="x")), "sections"),
        (json.dumps(_with_sections({"type": "pqc"}, {"type": "pqc"}, {"type": "bogus"})), "sections[2].type"),
        (json.dumps(_with_sections({"type": "pqc"}, {"type": "pqc"}, {"type": "pqc", "x": 1})), "sections[2]"),
        (json.dumps(_with_sections(_q(sid="3"))), "sections[0].saved_query_id"),
        (json.dumps(_with_sections(_q(sid=0))), "sections[0].saved_query_id"),
        (json.dumps(_with_sections(_q(sid=True))), "sections[0].saved_query_id"),
        (json.dumps(_with_sections(_q(sid=2**63))), "sections[0].saved_query_id"),
        (json.dumps(_with_sections(_q(heading=""))), "sections[0].heading"),
        (json.dumps(_with_sections(_q(heading="h" * 81))), "sections[0].heading"),
        (json.dumps(_with_sections({"type": "query", "saved_query_id": 1})), "sections[0]"),
        (json.dumps(_with_sections({"type": "pqc"}, _text("a\rb"))), "sections[1].text"),
        (json.dumps(_with_sections({"type": "pqc"}, _text("a" + chr(0x202E) + "b"))), "sections[1].text"),
        (json.dumps(_with_sections({"type": "pqc"}, _text("a\ud800b"))), "sections[1].text"),
        (json.dumps(_with_sections({"type": "pqc"}, _text("a" + chr(7) + "b"))), "sections[1].text"),
        (json.dumps(_with_sections({"type": "pqc"}, _text("x" * 4001))), "sections[1].text"),
        (json.dumps(_with_sections({"type": "pqc"}, {"type": "text", "text": 5})), "sections[1].text"),
    ],
)
def test_definition_refusals_name_the_operand(raw, operand):
    with pytest.raises(query.QueryRefusal) as exc:
        reports.validate_definition(raw, session_keys=frozenset({LIVE}))
    assert exc.value.operand == operand


def test_sections_refusal_states_the_accepted_range():
    assert _refusal(_defn(sections=[])).accepted == "1..32"


def test_text_of_exactly_the_cap_with_lf_is_accepted_unchanged():
    body = "\n" + "x" * 3998 + "\n"
    assert len(body) == 4000
    out = _validate(_with_sections(_text(body)))
    assert out["sections"][0]["text"] == body


@pytest.mark.parametrize(
    ("scope", "operand"),
    [
        ({"kind": "other"}, "default_scope.kind"),
        ({"kind": "sessions", "sessions": [5]}, "default_scope.sessions[0]"),
        ({"kind": "sessions", "sessions": [LIVE, LIVE]}, "default_scope.sessions[1]"),
        (
            {"kind": "sessions", "sessions": [str(i) for i in range(257)]},
            "default_scope.sessions",
        ),
        ({"kind": "dates", "from": "2026-9-1", "to": "2026-10-01"}, "default_scope.from"),
        ({"kind": "dates", "from": "2026-02-30", "to": "2026-10-01"}, "default_scope.from"),
        ({"kind": "dates", "from": "2026-10-01", "to": "2026-09-01"}, "default_scope"),
        ({"kind": "sessions"}, "default_scope"),
    ],
)
def test_scope_refusals(scope, operand):
    with pytest.raises(query.QueryRefusal) as exc:
        _validate(_defn(default_scope=scope), keys=None)
    assert exc.value.operand == operand


def test_empty_sessions_scope_and_inclusive_dates_are_accepted():
    _validate(_defn(default_scope={"kind": "sessions", "sessions": []}))
    _validate(_defn(default_scope={"kind": "dates", "from": "2026-09-01", "to": "2026-09-01"}))


def test_liveness_is_checked_only_when_keys_are_given():
    d = _defn(default_scope={"kind": "sessions", "sessions": ["gone"]})
    err = _refusal(d)
    assert err.operand == "default_scope.sessions[0]"
    assert str(err) == "this value names no session in this database"
    assert _validate(d, keys=None) == d


def _uuid_keys(n):
    """``n`` distinct UUID-length keys, the shape of a ``.meta`` ``session_id``."""
    return [f"{i:08x}-0000-4000-8000-000000000000" for i in range(n)]


def _wire(scope):
    """The scope as the run view writes it into the URL (``encodeScope``: compact JSON)."""
    return json.dumps(scope, separators=(",", ":"), ensure_ascii=False)


def test_a_stored_default_scope_is_bound_by_the_url_scope_cap():
    """WR-06: a default scope the URL cap would refuse cannot be stored.

    Pressing Run report on the default writes it into the URL as ``scope=``; a default
    over ``MAX_SCOPE_BYTES`` was storable (only the session count and the definition
    size bound it) and then refused as too long on every run.
    """
    n = 1
    while len(_wire({"kind": "sessions", "sessions": _uuid_keys(n + 1)}).encode()) <= (
        limits.MAX_SCOPE_BYTES
    ):
        n += 1
    at_cap = {"kind": "sessions", "sessions": _uuid_keys(n)}
    over = {"kind": "sessions", "sessions": _uuid_keys(n + 1)}
    assert n + 1 <= limits.MAX_SCOPE_SESSIONS  # the byte cap, not the count, is the bound
    assert _validate(_defn(default_scope=at_cap), keys=None)["default_scope"] == at_cap
    assert reports.parse_scope(_wire(at_cap), "scope") == at_cap
    err = _refusal(_defn(default_scope=over), keys=None)
    assert err.operand == "default_scope"
    assert str(err) == "default_scope is too long"
    assert err.accepted == f"at most {limits.MAX_SCOPE_BYTES} bytes"
    with pytest.raises(query.QueryRefusal):
        reports.parse_scope(_wire(over), "scope")


def test_scope_and_compare_to_at_their_caps_fit_one_request_head_together():
    """WR-06: both parameters travel in ONE request head (h11: 16 KiB). At their caps,
    percent-encoded at up to 3 characters per byte, they must fit together with 1 KiB
    left for the request line's path and the headers, or the caller gets a 400/431 from
    the transport instead of a 422 naming the operand."""
    assert 2 * 3 * limits.MAX_SCOPE_BYTES <= 16 * 1024 - 1024


def test_parse_scope_uses_its_own_operand_and_never_checks_liveness():
    ok = '{"kind":"sessions","sessions":["whatever"]}'
    assert reports.parse_scope(ok, "compare_to")["sessions"] == ["whatever"]
    with pytest.raises(query.QueryRefusal) as exc:
        reports.parse_scope('{"kind":"dates","from":"2026-9-1","to":"2026-10-01"}', "compare_to")
    assert exc.value.operand == "compare_to.from"
    with pytest.raises(query.QueryRefusal) as exc:
        reports.parse_scope("x" * (limits.MAX_SCOPE_BYTES + 1), "compare_to")
    assert exc.value.operand == "compare_to"
    for bad in ("{", '{"kind":"dates","kind":"dates"}', '{"a":NaN}'):
        with pytest.raises(query.QueryRefusal) as exc:
            reports.parse_scope(bad, "scope")
        assert exc.value.operand == "scope"


PLANTED = "PLANTED-SECRET-VALUE"


@pytest.mark.parametrize(
    "obj",
    [
        _defn(v=PLANTED),
        _defn(sections=[{"type": PLANTED}]),
        _defn(sections=[{"type": "pqc", PLANTED: 1}]),
        _defn(sections=[_q(sid=PLANTED)]),
        _defn(sections=[_q(heading=PLANTED + "\x07")]),
        _defn(sections=[_text(PLANTED + "\r")]),
        _defn(default_scope={"kind": PLANTED}),
        _defn(default_scope={"kind": "sessions", "sessions": [PLANTED]}),
        _defn(default_scope={"kind": "dates", "from": PLANTED, "to": "2026-01-01"}),
        {**_defn(), PLANTED: 1},
    ],
)
def test_refusal_messages_never_echo_the_value(obj):
    err = _refusal(obj)
    assert PLANTED not in str(err)
    assert PLANTED not in (err.operand or "")


# --- the store -----------------------------------------------------------------------


def _db(tmp_path):
    return build_cased_ssid_db(tmp_path)


def _key(db):
    con = sqlite3.connect(db)
    try:
        return con.execute("SELECT session_key FROM session").fetchone()[0]
    finally:
        con.close()


def _def_text(db, sections=None):
    d = _defn(default_scope={"kind": "sessions", "sessions": [_key(db)]})
    if sections is not None:
        d["sections"] = sections
    return json.dumps(d)


def _tables(db):
    con = sqlite3.connect(db)
    try:
        return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    finally:
        con.close()


def test_fresh_database_reads_and_delete_write_nothing(tmp_path):
    db = _db(tmp_path)
    assert reports.list_reports(db) == []
    assert reports.get_report(db, 1) is None
    assert reports.delete_report(db, 1) is False
    assert "report" not in _tables(db)


def test_missing_file_is_not_created_by_reads(tmp_path):
    db = tmp_path / "absent.db"
    assert reports.list_reports(db) == []
    assert reports.get_report(db, 1) is None
    assert reports.delete_report(db, 1) is False
    assert not db.exists()


def test_create_list_get_shapes(tmp_path):
    db = _db(tmp_path)
    made = reports.create_report(db, "Drive", _def_text(db, [{"type": "pqc"}, {"type": "summary"}]))
    assert set(made) == {"id", "name", "definition", "definition_text", "created_utc", "updated_utc"}
    assert made["definition"]["sections"] == [{"type": "pqc"}, {"type": "summary"}]
    listed = reports.list_reports(db)
    assert listed == [
        {"id": made["id"], "name": "Drive", "sections": 2, "updated_utc": made["updated_utc"]}
    ]
    assert reports.get_report(db, made["id"]) == made


def test_stored_definition_is_canonical_and_definition_only(tmp_path):
    db = _db(tmp_path)
    made = reports.create_report(db, "Drive", _def_text(db))
    expect = json.dumps(made["definition"], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert made["definition_text"] == expect
    assert set(made["definition"]) == {"v", "default_scope", "sections"}
    con = sqlite3.connect(db)
    try:
        cols = [r[1] for r in con.execute("PRAGMA table_info(report)")]
    finally:
        con.close()
    assert cols == ["id", "name", "name_key", "definition", "created_utc", "updated_utc"]


@pytest.mark.parametrize(("a", "b"), [("Straße", "STRASSE"), ("café", "café")])
def test_duplicate_names_fold_unicode(tmp_path, a, b):
    db = _db(tmp_path)
    first = reports.create_report(db, a, _def_text(db))
    with pytest.raises(reports.ReportDuplicateNameError) as exc:
        reports.create_report(db, b, _def_text(db))
    assert exc.value.existing_id == first["id"]
    assert exc.value.existing_name == a
    assert str(exc.value) == "a report already has this name"
    assert exc.value.operand == "name"


def test_rename_to_own_case_variant_is_allowed_and_keeps_definition(tmp_path):
    db = _db(tmp_path)
    made = reports.create_report(db, "drive", _def_text(db))
    other = reports.create_report(db, "Other", _def_text(db))
    renamed = reports.rename_report(db, made["id"], "DRIVE")
    assert renamed["name"] == "DRIVE"
    assert renamed["definition_text"] == made["definition_text"]
    with pytest.raises(reports.ReportDuplicateNameError):
        reports.rename_report(db, other["id"], "drive")


def test_a_saved_query_and_a_report_may_share_a_name(tmp_path):
    from backend import saved_queries

    db = _db(tmp_path)
    q = json.dumps(
        {"v": 1, "match": "all", "groups": [{"match": "all", "conditions": [
            {"field": "security", "op": "any_of", "value": ["wep"]}]}]}
    )
    saved_queries.create_saved(db, "Same", q, {"hide": [], "sort": "best_power", "dir": "desc"})
    assert reports.create_report(db, "Same", _def_text(db))["id"] >= 1


def test_refused_name_or_definition_writes_nothing(tmp_path):
    db = _db(tmp_path)
    with pytest.raises(query.QueryRefusal):
        reports.create_report(db, "", _def_text(db))
    with pytest.raises(query.QueryRefusal):
        reports.create_report(db, "ok", "{")
    with pytest.raises(query.QueryRefusal):
        reports.create_report(
            db, "ok", json.dumps(_defn(default_scope={"kind": "sessions", "sessions": ["gone"]}))
        )
    assert "report" not in _tables(db)


def test_a_failed_first_write_leaves_no_table(tmp_path, monkeypatch):
    db = _db(tmp_path)

    def boom():
        raise RuntimeError("clock failed after the CREATE ran")

    monkeypatch.setattr(reports, "_now", boom)
    with pytest.raises(RuntimeError):
        reports.create_report(db, "n", _def_text(db))
    assert "report" not in _tables(db)


def test_a_deleted_newest_id_is_not_reused(tmp_path):
    db = _db(tmp_path)
    first = reports.create_report(db, "A", _def_text(db))
    second = reports.create_report(db, "B", _def_text(db))
    assert reports.delete_report(db, second["id"]) is True
    third = reports.create_report(db, "C", _def_text(db))
    assert third["id"] not in (first["id"], second["id"])
    assert third["id"] > second["id"]


def test_overwrite_keeps_name_and_advances_updated(tmp_path, monkeypatch):
    db = _db(tmp_path)
    monkeypatch.setattr(reports, "_now", lambda: 100.0)
    made = reports.create_report(db, "A", _def_text(db))
    monkeypatch.setattr(reports, "_now", lambda: 200.0)
    new = reports.overwrite_report(db, made["id"], _def_text(db, [{"type": "summary"}]))
    assert new["name"] == "A"
    assert new["created_utc"] == 100.0
    assert new["updated_utc"] == 200.0
    assert new["definition"]["sections"] == [{"type": "summary"}]


def test_missing_ids_raise_not_found(tmp_path):
    db = _db(tmp_path)
    with pytest.raises(reports.ReportNotFound):
        reports.overwrite_report(db, 9, _def_text(db))
    with pytest.raises(reports.ReportNotFound):
        reports.rename_report(db, 9, "x")
    assert "report" not in _tables(db)


def test_revalidate_turns_a_deleted_session_into_data(tmp_path):
    db = _db(tmp_path)
    made = reports.create_report(db, "A", _def_text(db))
    assert reports.revalidate(db, made) == (True, None)
    con = sqlite3.connect(db)
    try:
        con.execute("UPDATE session SET session_key = 'renamed'")
        con.commit()
    finally:
        con.close()
    ok, refusal = reports.revalidate(db, reports.get_report(db, made["id"]))
    assert ok is False
    assert refusal["operand"] == "default_scope.sessions[0]"
    assert reports.get_report(db, made["id"])["id"] == made["id"]


def test_schema_version_check_still_passes_after_a_create(tmp_path):
    db = _db(tmp_path)
    reports.create_report(db, "n", _def_text(db))
    cli.check_schema_version(db)


def _cmp(**over):
    d = {"type": "compare", "radius_m": 200}
    d.update(over)
    return d


@pytest.mark.parametrize("r", [50, 200, 300])
def test_compare_section_accepts_radius_unchanged(r):
    d = _with_sections(_cmp(radius_m=r))
    assert _validate(d) == d


def test_compare_section_definition_version_is_still_one():
    assert reports.DEFINITION_VERSION == 1
    assert reports.SECTION_TYPES[-1] == "compare"


@pytest.mark.parametrize(
    "section",
    [{"type": "compare"}, {"type": "compare", "radius_m": 150, "keys": ["x"]}],
)
def test_compare_section_wrong_keys_refused(section):
    exc = _refusal(_with_sections(section))
    assert "wrong keys" in str(exc)
    assert exc.accepted == ["radius_m", "type"]


@pytest.mark.parametrize("bad", [49, 301, 150.0, True, "150", None])
def test_compare_section_bad_radius_refused_without_echo(bad):
    exc = _refusal(_with_sections(_cmp(radius_m=bad)))
    assert exc.operand == "sections[0].radius_m"
    assert "50" in exc.accepted and "300" in exc.accepted
    for text in (str(exc), exc.operand):
        assert str(bad) not in text.replace("sections[0].radius_m", "")


def test_max_report_changes_is_a_positive_int():
    assert type(limits.MAX_REPORT_CHANGES) is int and limits.MAX_REPORT_CHANGES == 200
