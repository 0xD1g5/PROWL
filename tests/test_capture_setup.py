"""Capture-setup derivation unit tests (plan 21-02, SETUP-01/SETUP-02).

Pure ``.meta`` parsers first (D-524, D-526, D-528..D-530); the ``session_setup`` side
schema, its backfill and the writer are exercised further down.
"""

import sqlite3
import subprocess
from pathlib import Path

import pytest

import cli
import prowl_beacons
from backend import capture_setup as cs

REPO = Path(__file__).resolve().parent.parent


def test_channels_both_bands():
    text = "1,2,3,4,5,6,7,8,9,10,11,36,40,44,48,149,153,157,161,165"
    assert cs.bands_from_channels(text) == frozenset({"2.4", "5"})


def test_channels_single_band():
    assert cs.bands_from_channels("1,6,11") == frozenset({"2.4"})
    assert cs.bands_from_channels("36,149") == frozenset({"5"})


@pytest.mark.parametrize(
    "text",
    ["", None, "1,20", "1,x", "1,,6", "-1", "1,0", "1,1234", "1" * 10000],
)
def test_channels_doubt_is_none(text):
    assert cs.bands_from_channels(text) is None


def test_bands_from_band_strict():
    assert cs.bands_from_band("abg") == {"2.4", "5"}
    assert cs.bands_from_band("bg") == {"2.4"}
    assert cs.bands_from_band("ABG") == frozenset()
    assert cs.bands_from_band("") == frozenset()
    assert cs.bands_from_band(None) == frozenset()


@pytest.mark.parametrize(
    "text, want",
    [
        ("kismet-default-5/sec", 200),
        ("10/sec", 100),
        ("0/sec", None),
        ("x", None),
        ("", None),
        (None, None),
        ("5/min", None),
        # WR-01: an interval that rounds to 0 ms is missing, never 0 (D-530).
        ("x-2000/sec", None),
        ("x-2001/sec", None),
        ("x-9999/sec", None),
        ("x-1999/sec", 1),
    ],
)
def test_hop_ms_from_rate(text, want):
    assert cs.hop_ms_from_rate(text) == want


def test_derive_fast_hop_rate_keeps_bands_and_drops_hop():
    """WR-01: a hop rate above 2000/sec gives no hop interval, never 0 ms."""
    got = cs.derive_setup({"channels": "1,6,36", "hop_rate": "x-2001/sec"})
    assert got == {
        "capture_bands": "2.4,5",
        "bands_source": "channels",
        "hop_ms": None,
        "hop_source": None,
    }


def test_derive_band_and_dwell():
    assert cs.derive_setup({"band": "abg", "dwell_ms": "250"}) == {
        "capture_bands": "2.4,5",
        "bands_source": "band",
        "hop_ms": 250,
        "hop_source": "dwell_ms",
    }


def test_derive_channels_and_hop_ms():
    got = cs.derive_setup({"channels": "1,6,11,36", "hop_ms": "200"})
    assert got["capture_bands"] == "2.4,5"
    assert got["bands_source"] == "channels"
    assert (got["hop_ms"], got["hop_source"]) == (200, "hop_ms")


def test_derive_band_wins_even_when_unparseable():
    got = cs.derive_setup({"band": "zz", "channels": "1,6"})
    assert got["bands_source"] == "band"
    assert got["capture_bands"] is None


def test_derive_hop_rate():
    got = cs.derive_setup({"channels": "1,6", "hop_rate": "kismet-default-5/sec"})
    assert (got["hop_ms"], got["hop_source"]) == (200, "hop_rate")


def test_derive_empty_is_unknown():
    assert cs.derive_setup({}) == {
        "capture_bands": None,
        "bands_source": "unknown",
        "hop_ms": None,
        "hop_source": None,
    }


def test_derive_unparseable_channels_is_unknown():
    got = cs.derive_setup({"channels": "1,x"})
    assert got["bands_source"] == "unknown" and got["capture_bands"] is None


@pytest.mark.parametrize(
    "meta", [{"dwell_ms": "0"}, {"hop_ms": "abc"}, {"hop_ms": "-5"}]
)
def test_derive_zero_or_bad_hop_is_none(meta):
    got = cs.derive_setup(meta)
    assert got["hop_ms"] is None and got["hop_source"] is None


def test_hop_ms_beats_dwell_ms():
    got = cs.derive_setup({"hop_ms": "200", "dwell_ms": "250"})
    assert (got["hop_ms"], got["hop_source"]) == (200, "hop_ms")


def test_capture_setup_imports_no_compare_or_starlette():
    code = (
        "import backend.capture_setup, sys;"
        " assert 'backend.compare' not in sys.modules;"
        " assert 'starlette' not in sys.modules"
    )
    r = subprocess.run(
        [str(REPO / ".venv/bin/python"), "-c", code],
        cwd=REPO,
        capture_output=True,
        check=False,
    )
    assert r.returncode == 0, r.stderr.decode()[-300:]


def test_compare_has_no_local_band_letters():
    text = (REPO / "backend/compare.py").read_text()
    assert "_BAND_LETTERS = {" not in text
    assert "from backend.capture_setup import" in text


# --- schema, backfill, writer, DELETE_ORDER (plan 21-02 task 2) ---------------------

SCHEMA_SQL = (REPO / "engine" / "schema.sql").read_text()


def _db(tmp_path, sessions=()):
    """An engine-schema DB with minimal session rows: (id, band, dwell_ms)."""
    path = tmp_path / "t.db"
    con = sqlite3.connect(path)
    con.executescript(SCHEMA_SQL)
    for sid, band, dwell in sessions:
        con.execute(
            "INSERT INTO session(id, session_key, name, band, dwell_ms, ingested_utc)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (sid, f"k{sid}", f"n{sid}", band, dwell, "2026-01-01T00:00:00Z"),
        )
    con.commit()
    con.close()
    return path


def _con(path):
    return sqlite3.connect(path, isolation_level=None)


def _rows(path):
    con = sqlite3.connect(path)
    try:
        return con.execute(
            "SELECT session_id, capture_bands, bands_source, hop_ms, hop_source"
            " FROM session_setup ORDER BY session_id"
        ).fetchall()
    finally:
        con.close()


def _versions(path):
    con = sqlite3.connect(path)
    try:
        return [r[0] for r in con.execute("SELECT version FROM setup_schema")]
    finally:
        con.close()


def _tables(path):
    con = sqlite3.connect(path)
    try:
        return {
            r[0]
            for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    finally:
        con.close()


def test_ensure_schema_creates_and_stamps(tmp_path):
    db = _db(tmp_path)
    con = _con(db)
    cs.ensure_schema(con)
    con.close()
    assert _versions(db) == [1]
    assert "session_setup" in _tables(db)


def test_ensure_schema_one_unit(tmp_path, monkeypatch):
    db = _db(tmp_path)

    def boom(con):
        raise RuntimeError("injected")

    monkeypatch.setattr(cs, "_read_versions", boom)
    con = _con(db)
    with pytest.raises(RuntimeError):
        cs.ensure_schema(con)
    con.close()
    assert not {"setup_schema", "session_setup"} & _tables(db)


def test_ensure_schema_idempotent(tmp_path):
    db = _db(tmp_path, [(1, "abg", 250)])
    for _ in range(2):
        con = _con(db)
        cs.ensure_schema(con)
        con.close()
    assert _versions(db) == [1]
    assert len(_rows(db)) == 1


def test_unknown_version_raises_and_writes_nothing(tmp_path):
    db = _db(tmp_path, [(1, "abg", 250)])
    con = _con(db)
    cs.ensure_schema(con, backfill=False)
    con.execute("UPDATE setup_schema SET version = 99")
    con.close()
    con = _con(db)
    with pytest.raises(cs.SetupSchemaError):
        cs.ensure_schema(con)
    con.close()
    assert _rows(db) == []


def test_backfill_values_and_later_sessions(tmp_path):
    db = _db(tmp_path, [(1, "abg", 250), (2, None, 0), (3, "zz", 0)])
    con = _con(db)
    cs.ensure_schema(con)  # the FIRST call, fresh stamp
    con.close()
    assert _rows(db) == [
        (1, "2.4,5", "band", 250, "dwell_ms"),
        (2, None, "unknown", None, None),
        (3, None, "band", None, None),
    ]
    con = _con(db)
    con.execute(
        "INSERT INTO session(id, session_key, name, band, dwell_ms, ingested_utc)"
        " VALUES (4, 'k4', 'n4', 'bg', 100, 'x')"
    )
    cs.ensure_schema(con)  # already stamped path
    con.close()
    assert _rows(db)[-1] == (4, "2.4", "band", 100, "dwell_ms")


def test_backfill_false_adds_no_rows(tmp_path):
    db = _db(tmp_path, [(1, "abg", 250)])
    con = _con(db)
    cs.ensure_schema(con, backfill=False)
    con.close()
    assert _rows(db) == []


def test_ensure_schema_skips_backfill_without_session_table(tmp_path):
    path = tmp_path / "bare.db"
    con = sqlite3.connect(path, isolation_level=None)
    cs.ensure_schema(con)
    con.close()
    assert _versions(path) == [1]


def _meta(tmp_path, text, name="drv"):
    folder = tmp_path / "view"
    folder.mkdir(exist_ok=True)
    (folder / f"{name}-20260101-000000.meta").write_text(text)
    return folder


def test_writer_upserts_over_backfilled_unknown(tmp_path):
    db = _db(tmp_path, [(1, None, 0)])
    con = _con(db)
    cs.ensure_schema(con)
    con.close()
    assert _rows(db) == [(1, None, "unknown", None, None)]
    folder = _meta(tmp_path, "channels=1,6,11,36\nhop_ms=200\n")
    out = cs.write_session_setup(str(db), str(folder), "drv", 1)
    assert out["warnings"] == []
    assert out["row"]["capture_bands"] == "2.4,5"
    assert _rows(db) == [(1, "2.4,5", "channels", 200, "hop_ms")]


def test_writer_fast_hop_rate_still_records_the_bands(tmp_path):
    """WR-01: a 0 ms hop interval must not trip the CHECK and lose the whole row."""
    db = _db(tmp_path, [(1, None, 0)])
    folder = _meta(tmp_path, "channels=1,6,11,36\nhop_rate=x-2001/sec\n")
    out = cs.write_session_setup(str(db), str(folder), "drv", 1)
    assert out["warnings"] == []
    assert _rows(db) == [(1, "2.4,5", "channels", None, None)]


def test_writer_no_meta_writes_unknown(tmp_path):
    db = _db(tmp_path, [(1, None, 0)])
    folder = tmp_path / "empty"
    folder.mkdir()
    out = cs.write_session_setup(str(db), str(folder), "drv", 1)
    assert out["warnings"] == []
    assert _rows(db) == [(1, None, "unknown", None, None)]


def test_writer_unreadable_meta_writes_unknown(tmp_path):
    db = _db(tmp_path, [(1, None, 0)])
    folder = tmp_path / "bad"
    folder.mkdir()
    (folder / "drv-20260101-000000.meta").write_bytes(bytes([0xFF, 0xFE, 0xFF]))
    out = cs.write_session_setup(str(db), str(folder), "drv", 1)
    assert out["warnings"] == []
    assert _rows(db) == [(1, None, "unknown", None, None)]


def test_writer_schema_error_becomes_warning(tmp_path):
    db = _db(tmp_path, [(1, None, 0)])
    con = _con(db)
    cs.ensure_schema(con, backfill=False)
    con.execute("UPDATE setup_schema SET version = 99")
    con.close()
    folder = _meta(tmp_path, "band=abg\n")
    out = cs.write_session_setup(str(db), str(folder), "drv", 1)
    assert out["row"] is None
    assert len(out["warnings"]) == 1
    assert "SetupSchemaError" in out["warnings"][0]
    assert _rows(db) == []


def test_writer_no_meta_derives_from_the_session_row(tmp_path):
    """WR-02: no .meta must not record ``unknown`` over the band the engine stored."""
    db = _db(tmp_path, [(1, "abg", 250)])
    folder = tmp_path / "empty"
    folder.mkdir()
    out = cs.write_session_setup(str(db), str(folder), "drv", 1)
    assert out["warnings"] == []
    assert out["row"]["bands_source"] == "band"
    assert _rows(db) == [(1, "2.4,5", "band", 250, "dwell_ms")]


def test_writer_unreadable_meta_derives_from_the_session_row(tmp_path):
    """WR-02: a read failure keeps the band and dwell the session row holds."""
    db = _db(tmp_path, [(1, "bg", 200)])
    folder = tmp_path / "bad"
    folder.mkdir()
    (folder / "drv-20260101-000000.meta").write_bytes(bytes([0xFF, 0xFE, 0xFF]))
    out = cs.write_session_setup(str(db), str(folder), "drv", 1)
    assert out["warnings"] == []
    assert _rows(db) == [(1, "2.4", "band", 200, "dwell_ms")]


def test_writer_missing_folder_derives_from_the_session_row(tmp_path):
    """WR-02: an unreadable folder (OSError on scandir) takes the same fallback."""
    db = _db(tmp_path, [(1, "a", 0)])
    out = cs.write_session_setup(str(db), str(tmp_path / "gone"), "drv", 1)
    assert out["warnings"] == []
    assert _rows(db) == [(1, "5", "band", None, None)]


def test_check_constraints(tmp_path):
    db = _db(tmp_path, [(1, None, 0)])
    con = _con(db)
    cs.ensure_schema(con, backfill=False)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO session_setup(session_id, bands_source) VALUES (1, 'both')"
        )
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(
            "INSERT INTO session_setup(session_id, bands_source, hop_ms)"
            " VALUES (1, 'band', 0)"
        )
    con.close()


def test_delete_order_literal_and_disjoint():
    assert cs.DELETE_ORDER == ("session_setup",)
    assert not set(cs.DELETE_ORDER) & set(cli.DELETE_ORDER)
    assert not set(cs.DELETE_ORDER) & set(prowl_beacons.DELETE_ORDER)


def test_delete_order_covers_every_session_scoped_table(tmp_path):
    db = _db(tmp_path)
    con = _con(db)
    cs.ensure_schema(con)
    scoped = set()
    for (name,) in con.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
        " AND name IN ('setup_schema', 'session_setup')"
    ).fetchall():
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({name})")]
        if "session_id" in cols:
            scoped.add(name)
    con.close()
    assert scoped, "the DDL built no session-scoped table: the census is vacuous"
    assert scoped == set(cs.DELETE_ORDER)
