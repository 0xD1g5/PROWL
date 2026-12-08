"""The report run model for one scope (10.2-09, RPT-02 / RPT-03, D-273..D-286)."""

import datetime
import json
import pathlib
import shutil
import sqlite3

import pytest
from conftest import (
    _blank_database,
    _insert_ap,
    _seed_session_and_run,
    build_degenerate_estimate_db,
)

from backend import limits, queries, query, report_render, reports, saved_queries

NOW = datetime.datetime(2026, 10, 4, 12, 0, 0, tzinfo=datetime.UTC)
VIEW = {"hide": [], "sort": "best_power", "dir": "desc"}


def _c(field, op, **kw):
    return {"field": field, "op": op, **kw}


def _tree(*conds, match="all"):
    return json.dumps(
        {"v": 1, "match": match, "groups": [{"match": "all", "conditions": list(conds)}]}
    )


def _keys(db):
    con = sqlite3.connect(db)
    try:
        return [r[0] for r in con.execute("SELECT session_key FROM session ORDER BY id")]
    finally:
        con.close()


def _copy(src, tmp_path, name="copy.db"):
    dest = tmp_path / name
    shutil.copy(src, dest)
    return str(dest)


def _scope(*keys):
    return {"kind": "sessions", "sessions": list(keys)}


def _make(db, sections, scope=None, name="r"):
    """Create a report on ``db`` and return its stored entry."""
    scope = scope if scope is not None else _scope(*_keys(db)[:1])
    definition = {"v": 1, "default_scope": scope, "sections": sections}
    made = reports.create_report(db, name, json.dumps(definition))
    return reports.get_report(db, made["id"])


def _saved(db, tree, name="q", view=None):
    return saved_queries.create_saved(db, name, tree, view or VIEW)["id"]


def _qsec(sid, heading=None):
    return {"type": "query", "saved_query_id": sid, "heading": heading}


def _build(db, entry, scope=None):
    return report_render.build(str(db), entry, scope, now=NOW)


# --- scope ---------------------------------------------------------------------------


def test_scope_zero_ap_null_start_session_is_honest(tmp_path):
    db = tmp_path / "blank.db"
    con = _blank_database(db)
    _seed_session_and_run(con, "blank-key")
    con.commit()
    con.close()
    entry = _make(str(db), [{"type": "pqc"}, {"type": "summary"}], scope=_scope("blank-key"))
    model = _build(db, entry)
    posture = model["sections"][0]["a"]["posture"][0]["posture"]
    assert model["sections"][0]["a"]["status"] == "ok"
    assert posture["aps"] == 0
    assert all(b["pct"] is None for b in posture["buckets"])
    card = model["sections"][1]["a"]["summary"][0]["card"]
    assert card["duration_s"] is None and card["local_start"] is None


def test_scope_dates_lists_a_null_start_session_as_undatable(tmp_path):
    db = tmp_path / "blank.db"
    con = _blank_database(db)
    _seed_session_and_run(con, "blank-key")
    con.commit()
    con.close()
    entry = _make(
        str(db),
        [{"type": "pqc"}, {"type": "summary"}],
        scope={"kind": "dates", "from": "2000-01-01", "to": "2100-01-01"},
    )
    model = _build(db, entry)
    assert [u["session_key"] for u in model["scope"]["undatable"]] == ["blank-key"]
    assert model["scope"]["sessions"] == []
    for s in model["sections"]:
        assert s["a"]["status"] == "no_sessions"


# --- recompute, read-only, fingerprint --------------------------------------------------


    # AMENDED BY PHASE 13 (D-337/D-340): no-reading 171 -> 170; re-derived by count(*) FROM
    # ap_session WHERE best_power = -1 AND bssid NOT IN (placeholders); engine rows stay 171


# --- query sections ---------------------------------------------------------------------


def test_query_section_naming_a_deleted_session_is_refused_as_invalid(
    shared_bssid_two_session_db, tmp_path
):
    db = _copy(shared_bssid_two_session_db, tmp_path)
    k1, k2 = _keys(db)
    sid = _saved(db, _tree(_c("session", "is", value=k2)))
    entry = _make(db, [{"type": "pqc"}, _qsec(sid)], scope=_scope(k1))
    con = sqlite3.connect(db)
    con.execute("PRAGMA foreign_keys = ON")
    sess_id = con.execute("SELECT id FROM session WHERE session_key = ?", (k2,)).fetchone()[0]
    con.execute("UPDATE session SET session_key = 'renamed-away' WHERE id = ?", (sess_id,))
    con.commit()
    con.close()
    model = _build(db, entry)
    side = model["sections"][1]["a"]
    assert side["status"] == "refused" and side["refusal"]["kind"] == "invalid"
    with pytest.raises(query.QueryRefusal) as exc:
        query.validate(
            _tree(_c("session", "is", value=k2)), session_keys=frozenset({k1, "renamed-away"})
        )
    assert side["refusal"]["error"] == str(exc.value)
    assert side["refusal"]["operand"] == exc.value.operand
    assert model["sections"][0]["a"]["status"] == "ok"


def test_query_whose_session_misses_the_scope_is_outside_scope_and_intersects(
    shared_bssid_two_session_db, tmp_path
):
    db = _copy(shared_bssid_two_session_db, tmp_path)
    k1, k2 = _keys(db)
    sid = _saved(db, _tree(_c("session", "is", value=k1)))
    entry = _make(db, [_qsec(sid)], scope=_scope(k2))
    side = _build(db, entry)["sections"][0]["a"]
    assert side["status"] == "no_sessions" and side["outside_scope"] is True
    assert side["query"] is None
    both = _build(db, entry, _scope(k1, k2))["sections"][0]["a"]
    one = _build(db, entry, _scope(k1))["sections"][0]["a"]
    assert both["status"] == "ok" and both["outside_scope"] is False
    assert both["query"]["total"] == one["query"]["total"] > 0
    assert both["query"]["scope_total"] == 2 * one["query"]["scope_total"]


def test_query_rows_are_capped_at_five_thousand(shared_bssid_two_session_db, tmp_path):
    db = _copy(shared_bssid_two_session_db, tmp_path)
    keys = _keys(db)
    sid = _saved(db, _tree(_c("tier", "any_of", value=["measured", "interpolated", "not_located"])))
    entry = _make(db, [_qsec(sid)], scope=_scope(*keys))
    side = _build(db, entry)["sections"][0]["a"]
    assert side["status"] == "ok"
    assert len(side["query"]["rows"]) == limits.MAX_REPORT_ROWS == 5000
    # AMENDED BY PHASE 13 (D-337/D-340): the served two-session total is count(*) FROM
    # ap_session WHERE bssid NOT IN (placeholders) over both sessions (the pseudo-AP sits in
    # each). RE-PINNED by 30-16 (D-783): the invented large pair, 5208 engine rows
    assert side["query"]["total"] == 5206 and side["query"]["capped"] is True


def test_ambiguous_radius_refuses_that_section_only(tmp_path):
    db = build_degenerate_estimate_db(tmp_path, "ambiguous")
    sid = _saved(str(db), _tree(_c("tier", "is", value="interpolated")))
    entry = _make(str(db), [_qsec(sid), {"type": "pqc"}], scope=_scope(*_keys(db)))
    model = _build(db, entry)
    side = model["sections"][0]["a"]
    assert side["status"] == "refused" and side["refusal"]["kind"] == "ambiguous"
    assert side["refusal"]["operand"] == "sections[0]"
    assert model["sections"][1]["a"]["status"] == "ok"


def test_report_render_is_sql_free():
    source = pathlib.Path(report_render.__file__).read_text()
    for word in ("sqlite3", "SELECT ", "run_query("):
        assert word not in source
    assert "R-10.2-4" in source


# --- comparison (10.2-10, D-279) ------------------------------------------------------


def _synthetic(tmp_path, a_classes, b_classes, *, b_integrity=0, b_restarts=None):
    """A blank database with sessions ``a`` and ``b`` holding APs of the given classes."""
    db = tmp_path / "cmp.db"
    con = _blank_database(db)
    n = 0
    for key, classes in (("a", a_classes), ("b", b_classes)):
        sid, _run = _seed_session_and_run(con, key)
        con.execute(
            "UPDATE session SET start_utc = ?, end_utc = ?, tz_offset_min = 0,"
            " airodump_restarts = ? WHERE id = ?",
            (
                "2026-09-12T10:00:00Z" if key == "a" else None,
                "2026-09-12T11:00:00Z" if key == "a" else None,
                2 if key == "a" else b_restarts,
                sid,
            ),
        )
        if key == "a" or b_restarts is not None:
            con.execute(
                "INSERT INTO source_file (session_id, filename, kind, integrity)"
                " VALUES (?, 'm.meta', 'meta', 'verified')",
                (sid,),
            )
        for cls in classes:
            n += 1
            raw = {"wpa2": ("WPA2", "CCMP", "PSK"), "wep": ("WEP", "WEP", ""), "open": ("OPN", "", "")}[cls]
            bssid = f"02:00:00:00:{n >> 8:02x}:{n & 255:02x}"
            _insert_ap(con, sid, bssid, f"e{n}", security_class=cls)
            con.execute(
                "UPDATE ap_session SET privacy_raw = ?, cipher_raw = ?, auth_raw = ?"
                " WHERE session_id = ? AND bssid = ?",
                (*raw, sid, bssid),
            )
        if key == "b":
            for j in range(b_integrity):
                con.execute(
                    "INSERT INTO source_file (session_id, filename, kind, integrity)"
                    " VALUES (?, ?, 'csv', 'mismatch')",
                    (sid, f"f{j}"),
                )
    con.commit()
    con.close()
    return str(db)


def pqc_buckets():
    from backend import pqc

    return pqc.PQC_BUCKETS


def _cmp(db, sections, a="a", b="b"):
    entry = _make(db, sections, scope=_scope(a))
    return report_render.build(str(db), entry, None, _scope(b), now=NOW)


def _by_key(deltas):
    return {d["key"]: d for d in deltas}


def test_compare_absent_leaves_b_and_deltas_none(tmp_path):
    db = _synthetic(tmp_path, ["wpa2"], ["wpa2"])
    entry = _make(db, [{"type": "pqc"}, {"type": "summary"}], scope=_scope("a"))
    model = _build(db, entry)
    assert model["compare_to"] is None
    for section in model["sections"]:
        assert section["b"] is None and section["deltas"] is None
        assert section["delta_note"] is None and section["parse_note"] is None


def test_compare_unknown_key_refuses_with_the_operand(tmp_path):
    db = _synthetic(tmp_path, ["wpa2"], ["wpa2"])
    entry = _make(db, [{"type": "pqc"}], scope=_scope("a"))
    with pytest.raises(query.QueryRefusal) as exc:
        report_render.build(db, entry, None, _scope("a", "nope"), now=NOW)
    assert exc.value.operand == "compare_to.sessions[1]"


def test_compare_text_section_has_no_b(tmp_path):
    db = _synthetic(tmp_path, ["wpa2"], ["wpa2"])
    model = _cmp(db, [{"type": "text", "text": "hello"}])
    section = model["sections"][0]
    assert section["a"] is None and section["b"] is None and section["deltas"] is None
    assert model["compare_to"]["sessions"][0]["session_key"] == "b"


def test_compare_query_serves_the_matching_delta(tmp_path):
    db = _synthetic(tmp_path, ["wep", "wep", "wpa2", "wpa2"], ["wep", "wpa2", "wpa2"])
    sid = _saved(db, _tree(_c("security", "is", value="wep")))
    model = _cmp(db, [_qsec(sid)])
    section = model["sections"][0]
    assert section["deltas"] == [
        {"key": "matching", "a": 2, "a_of": 4, "b": 1, "b_of": 3, "change": -1, "reason": None}
    ]
    assert section["a"]["query"]["total"] == 2 and section["b"]["query"]["total"] == 1


def test_compare_query_refused_side_has_no_deltas(tmp_path):
    db = _synthetic(tmp_path, ["wpa2"], ["wpa2"])
    sid = _saved(db, _tree(_c("security", "is", value="wep")))
    # B names a session key that does not exist in the scope: outside_scope
    other = _saved(
        db, _tree(_c("session", "is", value="a")), name="named"
    )
    model = _cmp(db, [_qsec(other)])
    assert model["sections"][0]["b"]["status"] == "no_sessions"
    assert model["sections"][0]["deltas"] is None
    assert sid


def test_compare_zero_ap_side_is_empty_scope_but_real_counts_keep_their_change(tmp_path):
    db = _synthetic(tmp_path, ["wpa2", "wep"], [], b_integrity=6)
    sid = _saved(db, _tree(_c("security", "is", value="wep")))
    model = _cmp(db, [_qsec(sid), {"type": "pqc"}, {"type": "summary"}])
    matching = model["sections"][0]["deltas"][0]
    assert matching["reason"] == "empty_scope" and matching["change"] is None
    pqc = _by_key(model["sections"][1]["deltas"])
    assert all(
        d["reason"] == "empty_scope" and d["change"] is None
        for k, d in pqc.items()
        if k.startswith(("bucket.", "broken."))
    )
    summary = _by_key(model["sections"][2]["deltas"])
    for key in ("aps", "aps_5ghz"):
        assert summary[key]["reason"] == "empty_scope" and summary[key]["change"] is None
    assert summary["clients"]["reason"] is None and summary["clients"]["change"] == 0
    assert summary["integrity_verified"]["b"] == 0 and summary["integrity_verified"]["b_of"] == 6
    assert summary["integrity_verified"]["reason"] is None
    assert summary["distance_driven_m"]["reason"] == "not_a_count"
    assert summary["distance_driven_m"]["change"] is None


def test_compare_precedence_unknown_beats_not_a_count_and_empty_scope(tmp_path):
    db = _synthetic(tmp_path, ["wpa2"], [], b_restarts=None)
    summary = _by_key(_cmp(db, [{"type": "summary"}])["sections"][0]["deltas"])
    assert summary["airodump_restarts"]["reason"] == "unknown"
    assert summary["airodump_restarts"]["change"] is None
    assert summary["duration_s"]["reason"] == "unknown"
    assert summary["aps"]["reason"] == "empty_scope"
    assert summary["sightings_located"]["reason"] in (None, "unknown")


def test_compare_trackless_side_serves_gps_counts_as_unknown_never_zero(tmp_path):
    """CR-01 (D-281): a trackless session's GPS fixes and gaps are unknown, not 0.

    ``gps_gap_count`` counts intervals over zero fixes, so it is 0 for a trackless
    session, and ``gps_fixes`` is 0 as well. Neither is a measured zero: the deltas must
    carry no figure and no change for that side, exactly as ``sightings_located`` does.
    """
    db = _synthetic(tmp_path, ["wpa2"], ["wpa2"])
    con = sqlite3.connect(db)
    with con:
        con.execute("UPDATE session SET has_track = 0 WHERE session_key = 'b'")
    con.close()
    summary = _by_key(_cmp(db, [{"type": "summary"}])["sections"][0]["deltas"])
    for key in ("gps_fixes", "gps_gaps", "sightings_located"):
        d = summary[key]
        assert d["b"] is None and d["b_of"] is None, key
        assert d["reason"] == "unknown" and d["change"] is None, key
    # the side WITH a track keeps its served figure
    assert summary["gps_fixes"]["a"] == 0 and summary["gps_gaps"]["a"] == 0


@pytest.mark.parametrize("arm", ["no_source_files", "no_manifest"])
def test_compare_integrity_without_a_manifest_is_unknown_not_a_fall(tmp_path, arm):
    """WR-04: integrity_text renders "no manifest" for ``verifiable == 0`` or any
    ``no_manifest`` file, so integrity was not measured on that side; the delta must not
    read ``0 of 0`` (or ``0 of 7``) with a change."""
    db = _synthetic(tmp_path, ["wpa2"], ["wpa2"])
    if arm == "no_manifest":
        con = sqlite3.connect(db)
        with con:
            sid = con.execute("SELECT id FROM session WHERE session_key = 'b'").fetchone()[0]
            for j in range(3):
                con.execute(
                    "INSERT INTO source_file (session_id, filename, kind, integrity)"
                    " VALUES (?, ?, 'csv', 'no_manifest')",
                    (sid, f"n{j}"),
                )
        con.close()
    d = _by_key(_cmp(db, [{"type": "summary"}])["sections"][0]["deltas"])["integrity_verified"]
    assert (d["a"], d["a_of"]) == (1, 1)
    assert d["b"] is None and d["b_of"] is None
    assert d["reason"] == "unknown" and d["change"] is None


def test_compare_summary_and_pqc_deltas_follow_the_contract_order(tmp_path):
    db = _synthetic(tmp_path, ["wpa2", "wep", "open"], ["wpa2", "wpa2"], b_restarts=5)
    model = _cmp(db, [{"type": "pqc"}, {"type": "summary"}])
    pqc = model["sections"][0]["deltas"]
    keys = [d["key"] for d in pqc]
    assert keys[0] == "bucket.broken_today" and keys[:5] == [
        f"bucket.{b}" for b in pqc_buckets()
    ]
    assert all(k.startswith(("bucket.", "broken.")) for k in keys)
    assert keys.index("bucket.broken_today") < keys.index("broken.wep")
    broken = _by_key(pqc)["bucket.broken_today"]
    assert (broken["a"], broken["a_of"], broken["b"], broken["b_of"]) == (2, 3, 0, 2)
    assert broken["change"] == -2
    summary = model["sections"][1]["deltas"]
    assert [d["key"] for d in summary] == [
        "aps",
        "aps_5ghz",
        "clients",
        "gps_fixes",
        "gps_gaps",
        "airodump_restarts",
        "sightings_located",
        "integrity_verified",
        "duration_s",
        "distance_driven_m",
    ]
    by = _by_key(summary)
    assert by["aps"]["change"] == -1 and by["airodump_restarts"]["change"] == 3
    # a percentage is never a delta: no key names one
    assert not any("pct" in d["key"] or "percent" in d["key"] for d in pqc + summary)


def test_compare_duration_has_values_and_no_change(tmp_path):
    db = _synthetic(tmp_path, ["wpa2"], ["wpa2"])
    con = sqlite3.connect(db)
    con.execute(
        "UPDATE session SET start_utc = '2026-09-13T10:00:00Z', end_utc = '2026-09-13T10:30:00Z'"
        " WHERE session_key = 'b'"
    )
    con.commit()
    con.close()
    duration = _by_key(_cmp(db, [{"type": "summary"}])["sections"][0]["deltas"])["duration_s"]
    assert (duration["a"], duration["b"]) == (3600, 1800)
    assert duration["change"] is None and duration["reason"] == "not_a_count"


def test_compare_multi_session_side_gets_a_note_not_deltas(shared_bssid_two_session_db, tmp_path):
    db = _copy(shared_bssid_two_session_db, tmp_path)
    k1, k2 = _keys(db)
    entry = _make(db, [{"type": "pqc"}, {"type": "summary"}], scope=_scope(k1, k2))
    model = report_render.build(db, entry, None, _scope(k1), now=NOW)
    for section in model["sections"]:
        assert section["deltas"] is None and section["delta_note"] == "multi_session"
        assert len(section["a"]["as_of"]) == 2 and len(section["b"]["as_of"]) == 1
    sid = _saved(db, _tree(_c("security", "is", value="wep")))
    entry = _make(db, [_qsec(sid)], scope=_scope(k1, k2), name="q")
    query_model = report_render.build(db, entry, None, _scope(k1), now=NOW)
    assert query_model["sections"][0]["deltas"][0]["key"] == "matching"
    assert query_model["sections"][0]["delta_note"] is None


def test_compare_empty_side_has_no_deltas_and_no_note(tmp_path):
    db = _synthetic(tmp_path, ["wpa2"], ["wpa2"])
    entry = _make(db, [{"type": "pqc"}, {"type": "summary"}], scope=_scope("a"))
    empty = {"kind": "sessions", "sessions": []}
    model = report_render.build(db, entry, None, empty, now=NOW)
    for section in model["sections"]:
        assert section["b"]["status"] == "no_sessions"
        assert section["deltas"] is None and section["delta_note"] is None


def test_compare_parse_note_names_the_csv_only_side(two_drive_compare_db, tmp_path):
    db = _copy(two_drive_compare_db, tmp_path)
    k1, k2 = _keys(db)
    entry = _make(db, [{"type": "pqc"}], scope=_scope(k1))
    both = report_render.build(db, entry, None, _scope(k2), now=NOW)
    assert both["sections"][0]["parse_note"] is None
    # make session 1 CSV-only: its caps count as never read
    con = sqlite3.connect(db)
    s1 = con.execute("SELECT id FROM session WHERE session_key = ?", (k1,)).fetchone()[0]
    con.execute("UPDATE beacon_file SET status = 'missing' WHERE session_id = ?", (s1,))
    con.commit()
    con.close()
    mixed = report_render.build(db, entry, None, _scope(k2), now=NOW)
    assert mixed["sections"][0]["parse_note"] == {"csv_side": "A", "ie_side": "B"}
    flipped = report_render.build(db, _make(db, [{"type": "pqc"}], scope=_scope(k2), name="f"), None, _scope(k1), now=NOW)
    assert flipped["sections"][0]["parse_note"] == {"csv_side": "B", "ie_side": "A"}


def test_compare_fingerprint_covers_the_union_of_both_sides(tmp_path, monkeypatch):
    db = _synthetic(tmp_path, ["wpa2"], ["wpa2"])
    seen = []
    real = queries.db_fingerprint
    monkeypatch.setattr(
        queries, "db_fingerprint", lambda d, ids: seen.append(list(ids)) or real(d, ids)
    )
    _cmp(db, [{"type": "pqc"}])
    assert len(seen) == 2 and all(len(ids) == 2 for ids in seen)


def test_compare_side_b_is_recomputed_not_copied_from_a(tmp_path):
    db = _synthetic(tmp_path, ["wpa2", "wep"], ["wpa2"])
    pqc = _cmp(db, [{"type": "pqc"}])["sections"][0]
    assert pqc["a"]["posture"][0]["posture"]["aps"] == 2
    assert pqc["b"]["posture"][0]["posture"]["aps"] == 1


# --- the cross-session compare section (20-14, CMP-09 / CMP-10) ----------------------


def _two_drive(tmp_path, name="two"):
    from conftest import build_two_drive_compare_db

    db = build_two_drive_compare_db(tmp_path / name)
    return str(db), _keys(db)


def _route_compare(db, keys, tmp_path, radius, tag="rt"):
    from conftest import client_over

    with client_over(db, tmp_path / tag) as client:
        body = client.get(
            "/compare/networks",
            params={
                "scope": json.dumps({"kind": "sessions", "sessions": keys}),
                "radius_m": radius,
                "limit": 1,
            },
        ).json()
    return body


def _compare_run(db, keys, radius, scope=None, compare_to=None):
    entry = _make(db, [{"type": "text", "text": "x"}, {"type": "compare", "radius_m": radius}],
                  scope=scope or _scope(*keys), name=f"r{len(str(scope))}{id(scope)}")
    return report_render.build(db, entry, scope or _scope(*keys), compare_to, now=NOW)


def _cross(run):
    return run["sections"][1]["a"]["cross_session"]


def test_compare_section_matches_the_route_headline(tmp_path):
    db, keys = _two_drive(tmp_path)
    run = _compare_run(db, keys, 200)
    sec = run["sections"][1]
    assert sec["a"]["status"] == "ok"
    cross = _cross(run)
    assert cross["coverage_radius_m"] == 200 and cross["radius_is_default"] is False
    assert [d["role"] for d in cross["sessions"]] == ["baseline", "comparison"]
    assert cross["headline"] == _route_compare(db, keys, tmp_path, 200)["headline"]
    assert cross["unavailable"] is None
    assert sec["b"] is None and sec["deltas"] is None and sec["radius_m"] == 200


def test_compare_section_radius_default_flag(tmp_path):
    db, keys = _two_drive(tmp_path)
    cross = _cross(_compare_run(db, keys, 150))
    assert cross["radius_is_default"] is True and cross["coverage_radius_m"] == 150


def test_compare_section_dates_scope_matches_sessions_scope(tmp_path):
    db, keys = _two_drive(tmp_path)
    by_keys = _cross(_compare_run(db, keys, 200))
    dates = {"kind": "dates", "from": "1970-01-01", "to": "2999-12-31"}
    by_dates = _cross(_compare_run(db, keys, 200, scope=dates))
    assert by_dates["headline"] == by_keys["headline"]


def test_compare_section_one_and_zero_drives_are_unavailable(tmp_path):
    db, keys = _two_drive(tmp_path)
    one = _cross(_compare_run(db, keys[:1], 200, scope=_scope(keys[0])))
    assert one["unavailable"]["reason"] == "drive_count"
    assert one["unavailable"]["drive_count"] == 1 and one["changes"] == []
    zero = _cross(_compare_run(db, keys, 200, scope={"kind": "dates", "from": "1970-01-01", "to": "1970-01-02"}))
    assert zero["unavailable"]["drive_count"] == 0


def test_compare_section_too_many_drives_is_unavailable(tmp_path, monkeypatch):
    db, keys = _two_drive(tmp_path)
    monkeypatch.setattr(limits, "MAX_COMPARE_SESSIONS", 1)
    cross = _cross(_compare_run(db, keys, 200))
    assert cross["unavailable"] == {
        "reason": "drive_count", "drive_count": 2, "label": None, "session_key": None,
    }


def test_compare_section_unordered_drive_names_it_and_report_continues(tmp_path):
    db, keys = _two_drive(tmp_path)
    con = sqlite3.connect(db)
    with con:
        con.execute("UPDATE session SET start_utc = NULL WHERE session_key = ?", (keys[1],))
    raw = queries.compare_sessions(db, [keys[1]])[0]["label"]
    con.close()
    run = _compare_run(db, keys, 200)
    cross = _cross(run)
    assert cross["unavailable"]["reason"] == "unordered"
    assert cross["unavailable"]["session_key"] == keys[1]
    assert cross["unavailable"]["label"] == raw
    assert run["sections"][0]["type"] == "text"


def test_compare_section_changes_are_projected_ordered_and_counted(tmp_path):
    from conftest import plant_security_directions

    db, keys = _two_drive(tmp_path)
    pre = _route_compare(db, keys, tmp_path, 150, "pre")["headline"]["changed"]["count"]
    manifest = plant_security_directions(db)
    cross = _cross(_compare_run(db, keys, 150))
    post = _route_compare(db, keys, tmp_path, 150, "post")["headline"]["changed"]["count"]
    assert cross["changes_total"] == post == pre + manifest["total"]
    assert cross["changes_more"] == 0 and cross["capped"] is False
    assert len(cross["changes"]) == cross["changes_total"]
    for c in cross["changes"]:
        assert set(c) == {"bssid", "essid", "hidden", "security_from", "security_to",
                          "security_direction"}
    assert cross["headline"]["changed"]["downgrades"] >= manifest["downgrades"]


def test_compare_section_caps_the_changes_list(tmp_path):
    from conftest import plant_many_downgrades

    db, keys = _two_drive(tmp_path)
    pre = _route_compare(db, keys, tmp_path, 150, "pre")["headline"]["changed"]["count"]
    manifest = plant_many_downgrades(db, limits.MAX_REPORT_CHANGES + 5)
    expected = pre + manifest["flipped"]
    assert expected > limits.MAX_REPORT_CHANGES
    cross = _cross(_compare_run(db, keys, 150))
    post = _route_compare(db, keys, tmp_path, 150, "post")["headline"]["changed"]["count"]
    assert len(cross["changes"]) == limits.MAX_REPORT_CHANGES
    assert cross["changes_total"] == expected == post
    assert cross["changes_more"] == expected - limits.MAX_REPORT_CHANGES
    assert cross["capped"] is True


def test_compare_section_with_compare_to_is_scope_only(tmp_path):
    db, keys = _two_drive(tmp_path)
    entry = _make(db, [{"type": "summary"}, {"type": "compare", "radius_m": 150}],
                  scope=_scope(*keys))
    run = report_render.build(db, entry, _scope(*keys), _scope(keys[0]), now=NOW)
    sec = run["sections"][1]
    assert sec["b"] is None and sec["deltas"] is None and sec["delta_note"] == "scope_only"
    assert sec["a"]["cross_session"]["headline"] is not None
    assert run["sections"][0]["b"] is not None


@pytest.mark.parametrize("start_utc", ["2025-01-01T10:00:00", "garbage", "  "])
def test_compare_section_non_empty_unorderable_start_is_unordered(tmp_path, start_utc):
    """CR-01: the culprit is found with the classifier's own predicate, not NULL-only."""
    db, keys = _two_drive(tmp_path)
    con = sqlite3.connect(db)
    with con:
        con.execute("UPDATE session SET start_utc = ? WHERE session_key = ?", (start_utc, keys[1]))
    con.close()
    run = _compare_run(db, keys, 200)
    cross = _cross(run)
    assert cross["unavailable"]["reason"] == "unordered"
    assert cross["unavailable"]["session_key"] == keys[1]
    assert run["sections"][0]["type"] == "text"
