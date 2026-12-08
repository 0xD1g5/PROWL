"""The shared session delete, ``cli.delete_session_rows`` (plan 17-01, SESS-07, SESS-11).

Contract under test: one transaction for any number of sessions (beacon rows, engine
rows, session rows, the ap/client orphan sweep and the first/last-seen recompute commit
together or not at all); the recompute touches ONLY the BSSIDs and MACs the deleted
sessions held; ``BEGIN IMMEDIATE`` comes first, then ``before(con)``, then the deletes,
then ``inside(con)``; a raise from either callback leaves every table unchanged;
``PRAGMA secure_delete = ON`` is issued; a schema refusal names the caller's verb.

Mutation discipline: with PYTHONDONTWRITEBYTECODE=1, back up cli.py to scratch, mutate
(for example drop the ``WHERE bssid IN (SELECT value FROM json_each(?))`` clause from the
ap recompute), run the matching row, restore by copying the backup back and confirm with
``git diff --quiet cli.py``. No hostile character is typed literally in this file.
"""

import shutil
import sqlite3

import pytest
from conftest import build_two_increment_db, build_two_session_db

import cli
import prowl_beacons


@pytest.fixture(scope="module")
def two_inc_template(tmp_path_factory):
    return build_two_increment_db(tmp_path_factory.mktemp("twoinc"))


@pytest.fixture(scope="module")
def ref_pair_template(tmp_path_factory):
    return build_two_session_db(tmp_path_factory.mktemp("ref_pair"))


@pytest.fixture
def two_inc(two_inc_template, tmp_path):
    """A private copy of the two-increment database: (db, twoinc_id, other_id, bssid)."""
    src, twoinc, other, bssid = two_inc_template
    dst = tmp_path / "copy.db"
    shutil.copy(src, dst)
    return str(dst), twoinc, other, bssid


def _counts(db):
    con = sqlite3.connect(db)
    try:
        names = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
                " ORDER BY name"
            )
        ]
        out = {}
        for name in names:
            out[name] = con.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
        return out
    finally:
        con.close()


def _rows(db, sql, params=()):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def _trace(monkeypatch):
    """Record every statement the delete's own connection runs."""
    statements = []
    real_connect = sqlite3.connect

    def connect(*args, **kwargs):
        con = real_connect(*args, **kwargs)
        con.set_trace_callback(statements.append)
        return con

    monkeypatch.setattr(sqlite3, "connect", connect)
    return statements


class _Boom(Exception):
    pass


def _boom(_con):
    raise _Boom


def test_recompute_shared_aps_use_surviving_sessions_only(ref_pair_template, tmp_path):
    info = ref_pair_template
    db = str(tmp_path / "pair.db")
    shutil.copy(info["db"], db)
    sid = _rows(db, "SELECT id FROM session WHERE name = ?", (info["second_name"],))[0][0]
    shared = {
        r[0]
        for r in _rows(
            db,
            "SELECT bssid FROM ap_session WHERE session_id = ?"
            " AND bssid IN (SELECT bssid FROM ap_session WHERE session_id <> ?)",
            (sid, sid),
        )
    }
    ref_only = _rows(
        db,
        "SELECT bssid, first_seen_utc, last_seen_utc FROM ap WHERE bssid NOT IN"
        " (SELECT bssid FROM ap_session WHERE session_id = ?) ORDER BY bssid",
        (sid,),
    )
    assert shared, "anti-vacuity: the two sessions must share an AP"
    assert len(ref_only) > 1000, "anti-vacuity: ref-drive-only APs must exist"

    cli.delete_session_rows(db, [sid])

    after = _rows(
        db,
        "SELECT bssid, first_seen_utc, last_seen_utc FROM ap WHERE bssid NOT IN"
        f" ({','.join('?' * len(shared))}) ORDER BY bssid",
        tuple(shared),
    )
    assert after == ref_only
    for bssid in shared:
        want = _rows(
            db,
            "SELECT min(first_seen_utc), max(last_seen_utc) FROM ap_session WHERE bssid = ?",
            (bssid,),
        )[0]
        got = _rows(db, "SELECT first_seen_utc, last_seen_utc FROM ap WHERE bssid = ?", (bssid,))[0]
        assert got == want


def test_recompute_leaves_untouched_multi_increment_ap_alone(two_inc):
    db, _twoinc, other, bssid = two_inc
    before = _rows(db, "SELECT first_seen_utc, last_seen_utc FROM ap WHERE bssid = ?", (bssid,))[0]
    sess = _rows(
        db, "SELECT first_seen_utc FROM ap_session WHERE bssid = ?", (bssid,)
    )[0][0]
    assert before[0] != sess, "anti-vacuity: engine value must differ from the session row"

    cli.delete_session_rows(db, [other])

    assert _rows(db, "SELECT first_seen_utc, last_seen_utc FROM ap WHERE bssid = ?", (bssid,))[0] == before
    assert _rows(db, "SELECT count(*) FROM session WHERE id = ?", (other,))[0][0] == 0


def test_rollback_when_inside_raises(two_inc):
    db, _twoinc, other, _bssid = two_inc
    before = _counts(db)
    with pytest.raises(_Boom):
        cli.delete_session_rows(db, [other], inside=_boom)
    assert _rows(db, "SELECT count(*) FROM session WHERE id = ?", (other,))[0][0] == 1
    after = _counts(db)
    # ensure_schema may add beacon tables on a pre-7.1 file; those are empty either way.
    assert {k: v for k, v in after.items() if k in before} == before


def test_batch_removes_both_sessions_in_one_call(two_inc):
    db, twoinc, other, _bssid = two_inc
    cli.delete_session_rows(db, [twoinc, other])
    counts = _counts(db)
    assert counts["session"] == 0
    assert counts["ap_session"] == 0
    assert counts["ap"] == 0


def test_batch_rolls_back_both_when_inside_raises(two_inc):
    db, twoinc, other, _bssid = two_inc
    with pytest.raises(_Boom):
        cli.delete_session_rows(db, [twoinc, other], inside=_boom)
    assert _rows(db, "SELECT count(*) FROM session")[0][0] == 2


def test_secure_delete_pragma_is_issued(two_inc, monkeypatch):
    db, _twoinc, other, _bssid = two_inc
    statements = _trace(monkeypatch)
    cli.delete_session_rows(db, [other])
    assert "PRAGMA secure_delete = ON" in statements


def test_orphan_sweep_removes_only_unshared_aps(two_inc):
    db, twoinc, other, _bssid = two_inc
    own = _rows(db, "SELECT bssid FROM ap_session WHERE session_id = ?", (other,))
    kept = _rows(db, "SELECT bssid FROM ap_session WHERE session_id = ?", (twoinc,))
    assert own and kept
    cli.delete_session_rows(db, [other])
    for (b,) in own:
        assert _rows(db, "SELECT count(*) FROM ap WHERE bssid = ?", (b,))[0][0] == 0
    for (b,) in kept:
        assert _rows(db, "SELECT count(*) FROM ap WHERE bssid = ?", (b,))[0][0] == 1


def test_before_raises_rolls_back_and_skips_inside(two_inc):
    db, _twoinc, other, _bssid = two_inc
    before = _counts(db)
    called = []
    with pytest.raises(_Boom):
        cli.delete_session_rows(db, [other], before=_boom, inside=lambda _c: called.append(1))
    assert called == []
    after = _counts(db)
    assert {k: v for k, v in after.items() if k in before} == before


def test_begin_immediate_precedes_capture_and_every_delete(two_inc, monkeypatch):
    db, _twoinc, other, _bssid = two_inc
    statements = _trace(monkeypatch)
    seen = []

    def before(con):
        seen.append(con.execute("SELECT count(*) FROM session WHERE id = ?", (other,)).fetchone()[0])

    cli.delete_session_rows(db, [other], before=before)
    assert seen == [1], "before() must see the session rows still present"
    begin = statements.index("BEGIN IMMEDIATE")
    capture = next(i for i, s in enumerate(statements) if s.startswith("SELECT DISTINCT bssid"))
    deletes = [i for i, s in enumerate(statements) if s.startswith("DELETE")]
    assert deletes
    assert begin < capture
    assert all(begin < i for i in deletes)


def test_verb_delete_names_the_caller_and_deletes_nothing(two_inc):
    db, _twoinc, other, _bssid = two_inc
    con = sqlite3.connect(db)
    try:
        prowl_beacons.ensure_schema(con)
        with con:
            con.execute("UPDATE beacon_schema SET version = 99")
    finally:
        con.close()
    before = _counts(db)
    with pytest.raises(cli.CliError, match=r"^cannot delete: "):
        cli.delete_session_rows(db, [other], verb="delete")
    with pytest.raises(cli.CliError, match=r"^cannot replace: "):
        cli.delete_session_rows(db, [other])
    assert _counts(db) == before


def test_rename_label_survives_replace(tmp_path):
    """The label is keyed by session_key and in neither DELETE_ORDER, so --replace keeps it."""
    from conftest import build_synthetic_folder, run_prowl

    from backend import session_admin

    folder = build_synthetic_folder(tmp_path / "synth")
    db = tmp_path / "survive.db"
    first = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)
    assert first["returncode"] == 0, first
    key = first["json"]["session_key"]
    old_id = _rows(db, "SELECT id FROM session WHERE session_key = ?", (key,))[0][0]
    session_admin.rename_session(str(db), old_id, key, "Kept label")

    again = run_prowl("ingest", folder, "--db", db, "--json", "--replace", cwd=tmp_path)
    assert again["returncode"] == 0, again
    assert _rows(db, "SELECT label FROM session_label WHERE session_key = ?", (key,)) == [("Kept label",)]
    assert _rows(db, "SELECT count(*) FROM session WHERE session_key = ?", (key,))[0][0] == 1


# --- 17-09: the references walk (SESS-08, D-400, D-417) ---------------------------------

REF_KEY_A = "synthetic-session-a"
REF_KEY_B = "synthetic-session-b"


def _ref_q(*conditions):
    import json

    return json.dumps(
        {"v": 1, "match": "all", "groups": [{"match": "all", "conditions": list(conditions)}]}
    )


def _ref_report(scope, *sections):
    import json

    return json.dumps({"v": 1, "default_scope": scope, "sections": list(sections) or [{"type": "summary"}]})


@pytest.fixture
def ref_env(tmp_path):
    from conftest import _blank_database, _seed_session_and_run, client_over

    db = tmp_path / "refs.db"
    con = _blank_database(db)
    _seed_session_and_run(con, REF_KEY_A)
    _seed_session_and_run(con, REF_KEY_B)
    con.commit()
    con.close()
    with client_over(db, tmp_path) as client:
        yield {"client": client, "db": str(db)}


def _save_query(client, name, *conditions):
    r = client.post(
        "/saved-queries",
        json={
            "name": name,
            "query": _ref_q(*conditions),
            "view": {"hide": [], "sort": "best_power", "dir": "desc"},
        },
    )
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _save_report(client, name, definition):
    r = client.post("/reports", json={"name": name, "definition": definition})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def test_references_saved_query_conditions(ref_env):
    from backend import session_admin

    c = ref_env["client"]
    is_id = _save_query(c, "q-is", {"field": "session", "op": "is", "value": REF_KEY_A})
    not_id = _save_query(c, "q-not", {"field": "session", "op": "is_not", "value": REF_KEY_A})
    any_id = _save_query(
        c, "q-any", {"field": "session", "op": "any_of", "value": [REF_KEY_A, REF_KEY_B]}
    )
    _save_query(c, "q-other", {"field": "session", "op": "is", "value": REF_KEY_B})
    refs = session_admin._references(ref_env["db"], {REF_KEY_A})
    assert sorted(q["id"] for q in refs["saved_queries"]) == sorted([is_id, not_id, any_id])
    assert {q["name"] for q in refs["saved_queries"]} == {"q-is", "q-not", "q-any"}


def test_references_reports(ref_env):
    from backend import session_admin

    c = ref_env["client"]
    sq = _save_query(c, "q-is", {"field": "session", "op": "is", "value": REF_KEY_A})
    direct = _save_report(
        c, "r-direct", _ref_report({"kind": "sessions", "sessions": [REF_KEY_A]})
    )
    via = _save_report(
        c,
        "r-via",
        _ref_report(
            {"kind": "sessions", "sessions": [REF_KEY_B]},
            {"type": "query", "saved_query_id": sq, "heading": "H"},
        ),
    )
    _save_report(c, "r-none", _ref_report({"kind": "sessions", "sessions": [REF_KEY_B]}))
    refs = session_admin._references(ref_env["db"], {REF_KEY_A})
    got = {r["id"]: r for r in refs["reports"]}
    assert set(got) == {direct, via}
    assert got[direct]["via_saved_query"] is None
    assert got[via]["via_saved_query"] == "q-is"


def test_delete_sessions_through_symlinked_db_snapshots_beside_the_real_file(
    two_inc, tmp_path
):
    """WR-09: the delete snapshot sits beside the target file, never beside the link."""
    import os

    from backend import session_admin

    db, twoinc, _other, _bssid = two_inc
    con = sqlite3.connect(db)
    key = con.execute("SELECT session_key FROM session WHERE id = ?", (twoinc,)).fetchone()[0]
    con.close()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link = elsewhere / "alias.db"
    os.symlink(db, link)
    result = session_admin.delete_sessions(str(link), [(twoinc, key)])
    assert result["snapshot"].startswith(os.path.basename(db) + ".prowl-bak-")
    assert (tmp_path / result["snapshot"]).exists()
    assert [p for p in elsewhere.iterdir() if ".prowl-bak-" in p.name] == []
    assert os.path.islink(link)
