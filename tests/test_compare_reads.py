"""Read-contract tests for the four comparison reads (plan 18-01, D-430, D-434, D-443, D-448, D-449).

Expected figures come from SQL in the test, except the 2603 / 2473 served counts that
``test_report_compare_ref_drive`` already pins. No full MAC literal appears here.
"""

import shutil
import sqlite3

from backend import queries

pytest_plugins = ()

PLACEHOLDER = "('00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF')"


def _ids(db):
    con = sqlite3.connect(db)
    try:
        return [r[0] for r in con.execute("SELECT id FROM session ORDER BY id")]
    finally:
        con.close()


def _sql(db, sql, *args):
    con = sqlite3.connect(db)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def test_presence_counts_and_uniqueness(two_drive_compare_db):
    db = two_drive_compare_db
    s1, s2 = _ids(db)
    rows = queries.compare_presence(db, [s1, s2])
    assert [r for r in rows if r["session_id"] == s1].__len__() == 2603
    assert [r for r in rows if r["session_id"] == s2].__len__() == 2473
    assert not [r for r in rows if r["bssid"] in ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF")]
    keys = [(r["session_id"], r["bssid"]) for r in rows]
    assert len(keys) == len(set(keys))
    assert keys == sorted(keys, key=lambda k: (k[1], k[0]))


def test_presence_randomized_flag_pinned_against_sql(two_drive_compare_db):
    db = two_drive_compare_db
    s1, _s2 = _ids(db)
    rows = queries.compare_presence(db, [s1])
    got = sum(1 for r in rows if r["locally_admin"])
    (want,) = _sql(
        db,
        "SELECT count(*) FROM ap_session a JOIN ap p ON p.bssid = a.bssid"
        f" WHERE a.session_id = ? AND p.locally_admin = 1 AND a.bssid NOT IN {PLACEHOLDER}",
        s1,
    )[0:1]
    assert got == want[0] and got > 0


def test_presence_err_m_by_method(two_drive_compare_db):
    db = two_drive_compare_db
    rows = queries.compare_presence(db, _ids(db))
    strongest = [r for r in rows if r["est_method"] == "strongest_sighting"]
    interp = [r for r in rows if r["est_method"] == "strongest_interp" and not r["ambiguous"]]
    assert strongest and interp
    assert all(r["err_m"] is None for r in strongest)
    assert all(r["err_m"] is not None for r in interp)


def test_presence_ambiguous_is_flagged_not_dropped(two_drive_compare_db, tmp_path):
    src = two_drive_compare_db
    db = str(tmp_path / "amb.db")
    shutil.copy(src, db)
    s1, s2 = _ids(db)
    before = queries.compare_presence(db, [s1, s2])
    target = next(
        r for r in before if r["session_id"] == s2 and r["est_method"] == "strongest_interp"
    )
    con = sqlite3.connect(db)
    try:
        with con:
            row = con.execute(
                "SELECT run_id, t_utc, kind, essid, power, security, pos_dt_s, pos_err_m"
                " FROM sighting WHERE session_id = ? AND mac = ? AND lat = ? AND lon = ?"
                " AND pos_source = 'interp' AND pos_err_m IS NOT NULL LIMIT 1",
                (s2, target["bssid"], target["est_lat"], target["est_lon"]),
            ).fetchone()
            assert row is not None
            con.execute(
                "INSERT INTO sighting (session_id, run_id, t_utc, kind, mac, essid, power,"
                " security, lat, lon, pos_source, pos_dt_s, pos_err_m)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'interp', ?, ?)",
                (s2, row[0], row[1] + 0.5, row[2], target["bssid"], row[3], row[4], row[5],
                 target["est_lat"], target["est_lon"], row[6], row[7] + 1),
            )
    finally:
        con.close()
    after = queries.compare_presence(db, [s1, s2])
    assert len(after) == len(before)
    hit = next(
        r for r in after if r["session_id"] == s2 and r["bssid"] == target["bssid"]
    )
    assert hit["ambiguous"] is True and hit["err_m"] is None


def test_fixes_sorted_and_counted(two_drive_compare_db):
    db = two_drive_compare_db
    s1, s2 = _ids(db)
    fixes = queries.compare_fixes(db, [s1, s2, 999999])
    for sid in (s1, s2):
        (n,) = _sql(db, "SELECT count(*) FROM gps_fix WHERE session_id = ?", sid)[0]
        assert len(fixes[sid]) == n and n > 0
        times = [f[0] for f in fixes[sid]]
        assert times == sorted(times)
    assert fixes[999999] == []


def test_sessions_only_requested_live_keys(two_drive_compare_db):
    db = two_drive_compare_db
    s1, s2 = _ids(db)
    keys = [r[0] for r in _sql(db, "SELECT session_key FROM session ORDER BY id")]
    got = queries.compare_sessions(db, [keys[0], "no-such-key"])
    assert [g["session_key"] for g in got] == [keys[0]]
    assert got[0]["id"] == s1 and got[0]["label"] and got[0]["start_utc"]
    both = queries.compare_sessions(db, keys)
    assert {g["id"] for g in both} == {s1, s2}


def test_meta_files_match_sql(two_drive_compare_db):
    db = two_drive_compare_db
    s1, s2 = _ids(db)
    got = queries.compare_meta_files(db, [s1, s2])
    for sid in (s1, s2):
        want = sorted(
            r[0] for r in _sql(
                db, "SELECT filename FROM source_file WHERE kind = 'meta' AND session_id = ?", sid
            )
        )
        assert got[sid] == want
    assert len(got[s1]) == 1


def test_reads_never_touch_probe_or_the_lag_column(two_drive_compare_db):
    db = two_drive_compare_db
    s1, s2 = _ids(db)
    seen = []

    real_connect = queries.sqlite3.connect

    def spy(*a, **k):
        con = real_connect(*a, **k)

        def auth(action, arg1, arg2, dbname, source):
            if action == sqlite3.SQLITE_READ:
                seen.append((arg1, arg2))
            return sqlite3.SQLITE_OK

        con.set_authorizer(auth)
        return con

    queries.sqlite3.connect = spy
    try:
        keys = [r[0] for r in _sql(db, "SELECT session_key FROM session")]
        queries.compare_sessions(db, keys)
        queries.compare_presence(db, [s1, s2])
        queries.compare_fixes(db, [s1, s2])
        queries.compare_meta_files(db, [s1, s2])
    finally:
        queries.sqlite3.connect = real_connect
    assert seen
    assert not [s for s in seen if s[0] == "probe"]
    assert not [s for s in seen if s[1] and s[1].startswith("airodump_")]


# --- plan 27-02 (D-656, D-672): evidence columns and the shared collector-field read ----


def test_presence_rows_carry_security_evidence(two_drive_compare_db):
    db = two_drive_compare_db
    ids = _ids(db)
    rows = queries.compare_presence(db, ids)
    for r in rows:
        assert {"privacy_raw", "cipher_raw", "auth_raw", "crypt_bitfield"} <= set(r)
        assert r["crypt_bitfield"] is None
    want = {
        (sid, b): (p, c, a)
        for sid, b, p, c, a in _sql(
            db, "SELECT session_id, bssid, privacy_raw, cipher_raw, auth_raw FROM ap_session"
        )
    }
    for r in rows:
        assert (r["privacy_raw"], r["cipher_raw"], r["auth_raw"]) == want[
            (r["session_id"], r["bssid"])
        ]


def test_presence_and_pmf_equals_the_two_reads(two_drive_compare_db):
    db = two_drive_compare_db
    ids = _ids(db)
    assert queries.compare_presence_and_pmf(db, ids) == (
        queries.compare_presence(db, ids),
        queries.compare_session_pmf_states(db, ids),
    )


def test_presence_and_pmf_builds_collector_fields_once_per_session(
    two_drive_compare_db, monkeypatch
):
    db = two_drive_compare_db
    ids = _ids(db)
    calls = []
    real = queries._collector_fields_for

    def counting(con, sid):
        calls.append(sid)
        return real(con, sid)

    monkeypatch.setattr(queries, "_collector_fields_for", counting)
    queries.compare_presence_and_pmf(db, ids)
    assert len(calls) == 2 and sorted(calls) == sorted(ids)


def test_classify_keys_uses_the_shared_read(two_drive_compare_db, monkeypatch):
    from backend import compare_run

    db = two_drive_compare_db
    keys = [r[0] for r in _sql(db, "SELECT session_key FROM session ORDER BY id")]
    sessions = queries.compare_sessions(db, keys)
    seen = []
    real = queries.compare_presence_and_pmf

    def spy(*a, **k):
        seen.append(1)
        return real(*a, **k)

    def boom(*a, **k):
        raise AssertionError("separate read used")

    monkeypatch.setattr(queries, "compare_presence_and_pmf", spy)
    monkeypatch.setattr(queries, "compare_presence", boom)
    monkeypatch.setattr(queries, "compare_session_pmf_states", boom)
    compare_run.classify_keys(db, sessions, radius_m=100)
    assert seen == [1]


def test_compare_presence_is_the_shared_read(two_drive_compare_db, monkeypatch):
    """WR-03: compare_presence is a thin wrapper, so the two reads cannot drift."""
    db = two_drive_compare_db
    ids = _ids(db)
    seen = []
    real = queries.compare_presence_and_pmf

    def spy(*a, **k):
        seen.append(1)
        return real(*a, **k)

    monkeypatch.setattr(queries, "compare_presence_and_pmf", spy)
    rows = queries.compare_presence(db, ids)
    assert seen == [1]
    assert rows == real(db, ids)[0]
