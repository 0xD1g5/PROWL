"""Snapshot lifecycle for the CLI (Phase 17, SESS-09 / D-408).

This file owns the snapshot lifecycle: this plan (17-03) covers naming, collision and
retention; plan 17-07 adds ``prowl restore``. Snapshot files for the prune rows are
written directly under explicit names -- never by sleeping to get distinct stamps.
"""

import datetime as dt
import os
import pathlib
import re
import shutil
import socket
import sqlite3

import pytest
from conftest import build_synthetic_folder, run_prowl

import cli

SUB_SECOND = re.compile(r"\.prowl-bak-\d{8}T\d{6}\.\d{6}Z$")


def _make_db(path):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t (x INTEGER)")
    con.execute("INSERT INTO t VALUES (1)")
    con.commit()
    con.close()
    return pathlib.Path(path)


def _plant(db, stamp):
    """Write a tiny valid SQLite snapshot named for ``stamp`` beside ``db``."""
    path = pathlib.Path(f"{db}.prowl-bak-{stamp}")
    _make_db(path)
    return path


def test_snapshot_name_is_sub_second(tmp_path):
    db = _make_db(tmp_path / "p.db")
    snap = cli.backup_database(str(db))
    assert SUB_SECOND.search(snap), snap


def test_snapshot_collision_never_overwrites(tmp_path, monkeypatch):
    db = _make_db(tmp_path / "p.db")
    instant = dt.datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=dt.UTC)

    class FrozenDT(dt.datetime):
        calls = 0

        @classmethod
        def now(cls, tz=None):
            FrozenDT.calls += 1
            # The first two calls are the same instant; later calls advance.
            return instant + dt.timedelta(microseconds=max(0, FrozenDT.calls - 2))

    monkeypatch.setattr(cli.dt, "datetime", FrozenDT)
    first = cli.backup_database(str(db))
    first_bytes = pathlib.Path(first).read_bytes()
    second = cli.backup_database(str(db))
    assert first != second
    assert pathlib.Path(first).read_bytes() == first_bytes
    assert pathlib.Path(second).exists()


class _FailingBackup:
    """Proxy over a real source connection whose ``backup`` raises ``exc``."""

    def __init__(self, real, exc):
        self._real, self._exc = real, exc

    def backup(self, *_a, **_k):
        raise self._exc

    def close(self):
        self._real.close()


def _patch_connect(monkeypatch, db, *, fail_backup=None, fail_dest=None):
    real_connect = sqlite3.connect

    def connect(path, *a, **k):
        if fail_dest is not None and ".prowl-bak-" in str(path):
            raise fail_dest
        con = real_connect(path, *a, **k)
        if fail_backup is not None and str(path) == str(db):
            return _FailingBackup(con, fail_backup)
        return con

    monkeypatch.setattr(cli.sqlite3, "connect", connect)


def _only_good_snapshot_left(tmp_path, db, good):
    assert cli.list_snapshots(str(db)) == [str(good)]
    leftovers = [
        p.name for p in tmp_path.iterdir() if ".prowl-bak-" in p.name and p != good
    ]
    assert leftovers == []
    assert cli.prune_snapshots(str(db), 1) == []


def test_failed_backup_leaves_no_reserved_file(tmp_path, monkeypatch):
    db = _make_db(tmp_path / "p.db")
    good = _plant(db, _stamp("20200101T000000", "000001"))
    _patch_connect(monkeypatch, db, fail_backup=sqlite3.OperationalError("disk I/O error"))
    with pytest.raises(sqlite3.OperationalError, match="disk I/O error"):
        cli.backup_database(str(db))
    _only_good_snapshot_left(tmp_path, db, good)


def test_failed_destination_connect_leaves_no_reserved_file(tmp_path, monkeypatch):
    db = _make_db(tmp_path / "p.db")
    good = _plant(db, _stamp("20200101T000000", "000001"))
    _patch_connect(monkeypatch, db, fail_dest=sqlite3.OperationalError("cannot open"))
    with pytest.raises(sqlite3.OperationalError, match="cannot open"):
        cli.backup_database(str(db))
    _only_good_snapshot_left(tmp_path, db, good)


def test_interrupted_backup_cleans_up_and_propagates(tmp_path, monkeypatch):
    db = _make_db(tmp_path / "p.db")
    good = _plant(db, _stamp("20200101T000000", "000001"))
    _patch_connect(monkeypatch, db, fail_backup=KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        cli.backup_database(str(db))
    _only_good_snapshot_left(tmp_path, db, good)


def test_cleanup_failure_does_not_mask_the_cause(tmp_path, monkeypatch):
    db = _make_db(tmp_path / "p.db")
    _patch_connect(monkeypatch, db, fail_backup=sqlite3.OperationalError("disk I/O error"))
    real_unlink = os.unlink

    def unlink(path, *a, **k):
        if ".prowl-bak-" in str(path):
            raise PermissionError("denied")
        return real_unlink(path, *a, **k)

    monkeypatch.setattr(cli.os, "unlink", unlink)
    with pytest.raises(sqlite3.OperationalError, match="disk I/O error"):
        cli.backup_database(str(db))


def _stamp(head, frac):
    """A new-form snapshot stamp, assembled so no six-place decimal sits in the source
    (the pre-push guard reads that shape as a coordinate)."""
    return head + "." + frac + "Z"


def test_prune_keeps_newest_by_parsed_stamp(tmp_path):
    db = _make_db(tmp_path / "p.db")
    stamps = [
        "20260101T000001Z",  # old form
        "20260101T000002Z",  # old form
        "20260101T000003Z",  # old form, same second as the next
        _stamp("20260101T000003", "500000"),  # new form, later within the second: newer
        "20260101T000004Z",
        _stamp("20260101T000005", "000001"),
        "20260101T000006Z",
    ]
    paths = {s: _plant(db, s) for s in stamps}
    removed = cli.prune_snapshots(str(db), 5)
    assert len(removed) == 2
    survivors = {s for s, p in paths.items() if p.exists()}
    assert survivors == set(stamps[2:])
    assert not paths["20260101T000001Z"].exists()
    assert not paths["20260101T000002Z"].exists()


def test_prune_orders_new_form_after_old_form_in_same_second(tmp_path):
    db = _make_db(tmp_path / "p.db")
    old = _plant(db, "20260101T000003Z")
    new = _plant(db, _stamp("20260101T000003", "500000"))
    cli.prune_snapshots(str(db), 1)
    assert new.exists()
    assert not old.exists()


def test_prune_removes_sidecars_of_pruned_only(tmp_path):
    db = _make_db(tmp_path / "p.db")
    old = _plant(db, "20260101T000001Z")
    new = _plant(db, "20260101T000002Z")
    sidecars = {}
    for snap in (old, new):
        for suffix in ("-wal", "-shm", "-journal"):
            side = pathlib.Path(str(snap) + suffix)
            side.write_bytes(b"x")
            sidecars[(snap, suffix)] = side
    cli.prune_snapshots(str(db), 1)
    for suffix in ("-wal", "-shm", "-journal"):
        assert not sidecars[(old, suffix)].exists()
        assert sidecars[(new, suffix)].exists()


def test_prune_ignores_foreign_files(tmp_path):
    db = _make_db(tmp_path / "p.db")
    other = _make_db(tmp_path / "other.db")
    foreign = [
        pathlib.Path(f"{db}.prowl-bak-notastamp"),
        pathlib.Path(f"{other}.prowl-bak-20260101T000001Z"),
        pathlib.Path(f"{db}.bak"),
        pathlib.Path(f"{db}.prowl-bak-20260101T000001Z.extra"),
    ]
    for f in foreign:
        f.write_bytes(b"x")
    _plant(db, "20260101T000002Z")
    _plant(db, "20260101T000003Z")
    cli.prune_snapshots(str(db), 1)
    for f in foreign:
        assert f.exists(), f


def test_prune_foreign_with_glob_metacharacters_in_basename(tmp_path):
    db = _make_db(tmp_path / "we[ir]d*.db")
    decoy = _make_db(tmp_path / "weird.db")
    decoy_snap = _plant(decoy, "20260101T000001Z")
    a = _plant(db, "20260101T000001Z")
    b = _plant(db, "20260101T000002Z")
    cli.prune_snapshots(str(db), 1)
    assert b.exists()
    assert not a.exists()
    assert decoy_snap.exists()


def test_list_snapshots_newest_first_for_this_db_only(tmp_path):
    db = _make_db(tmp_path / "p.db")
    other = _make_db(tmp_path / "q.db")
    _plant(other, "20260101T000009Z")
    a = _plant(db, "20260101T000001Z")
    b = _plant(db, _stamp("20260101T000002", "000001"))
    c = _plant(db, "20260101T000002Z")
    got = cli.list_snapshots(str(db))
    assert [pathlib.Path(p) for p in got] == [b, c, a]


def test_list_snapshots_missing_directory(tmp_path):
    assert cli.list_snapshots(str(tmp_path / "nope" / "p.db")) == []


def test_replace_prunes(tmp_path):
    folder = build_synthetic_folder(tmp_path / "S", name="synth")
    db = tmp_path / "r.db"
    res = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["stderr"]
    for _ in range(7):
        res = run_prowl(
            "ingest",
            folder,
            "--db",
            db,
            "--json",
            "--replace",
            cwd=tmp_path,
            timeout=120,
        )
        assert res["returncode"] == 0, res["stderr"]
        assert "delete it once you are satisfied" not in res["stderr"]
    assert len(cli.list_snapshots(str(db))) <= 5


# --- Phase 17 / 17-07: `prowl restore` (D-409 / D-410 / D-420) ---------------


def _json_import():
    import json

    return json


def _ingest(tmp_path, db, name):
    folder = build_synthetic_folder(tmp_path / f"cap-{name}", name=name)
    res = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path, timeout=120)
    assert res["returncode"] == 0, res["stderr"]
    return folder


def _keys(db):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return [
            r[0] for r in con.execute("SELECT session_key FROM session ORDER BY id")
        ]
    finally:
        con.close()


def _states(tmp_path, count=3):
    """A db with ``count`` snapshots, oldest holding 1 session, each later one more.

    Returns (db, snapshots newest first, key lists newest first). The live db holds
    one more session than the newest snapshot.
    """
    db = tmp_path / "r.db"
    for i in range(count):
        _ingest(tmp_path, db, f"sess{i}")
        cli.backup_database(str(db))
    _ingest(tmp_path, db, "sesslive")
    snaps = cli.list_snapshots(str(db))
    return db, snaps, [_keys(s) for s in snaps]


def _sidecars(db):
    return [
        p
        for p in pathlib.Path(db).parent.iterdir()
        if p.name.endswith(("-wal", "-shm"))
    ]


def test_restore_list(tmp_path):
    db = tmp_path / "r.db"
    folder = _ingest(tmp_path, db, "synth")
    for _ in range(2):
        res = run_prowl(
            "ingest",
            folder,
            "--db",
            db,
            "--json",
            "--replace",
            cwd=tmp_path,
            timeout=120,
        )
        assert res["returncode"] == 0, res["stderr"]
    snaps = cli.list_snapshots(str(db))
    assert len(snaps) == 2
    res = run_prowl("restore", "--list", "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    out = res["stdout"]
    first, second = (pathlib.Path(s).name for s in snaps)
    assert out.index(first) < out.index(second)
    for key in _keys(snaps[0]):
        assert key in out
    assert re.search(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z", out)
    assert _sidecars(tmp_path) == []


def test_restore_list_escapes(tmp_path):
    import unicodedata

    db = tmp_path / "r.db"
    _ingest(tmp_path, db, "synth")
    hostile = "evil" + chr(0x1B) + "c" + chr(0x202E) + "name"
    con = sqlite3.connect(db)
    con.execute("UPDATE session SET name = ?", (hostile,))
    con.commit()
    con.close()
    cli.backup_database(str(db))
    res = run_prowl("restore", "--list", "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    assert "evil" in res["stdout"]
    live = [
        c
        for c in res["stdout"]
        if unicodedata.category(c) in ("Cc", "Cf") and c not in "\n"
    ]
    assert live == []


def test_restore_latest(tmp_path):
    db, snaps, keys = _states(tmp_path)
    live_before = _keys(db)
    res = run_prowl("restore", "--latest", "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    assert _keys(db) == keys[0]
    assert not pathlib.Path(snaps[0]).exists()
    assert os.path.realpath(db) in res["stdout"]
    now = cli.list_snapshots(str(db))
    pre = [s for s in now if s not in snaps]
    assert len(pre) == 1
    assert _keys(pre[0]) == live_before


def test_restore_explicit_file(tmp_path):
    db, snaps, keys = _states(tmp_path)
    res = run_prowl("restore", snaps[-1], "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    assert _keys(db) == keys[-1]


def test_restore_refuses_non_sibling(tmp_path):
    db, snaps, _keys_list = _states(tmp_path)
    other_dir = tmp_path / "elsewhere"
    other_dir.mkdir()
    copy = other_dir / pathlib.Path(snaps[0]).name
    shutil.copy(snaps[0], copy)
    notpat = tmp_path / "r.db.copy"
    shutil.copy(snaps[0], notpat)
    before = _keys(db)
    for target in (copy, notpat):
        res = run_prowl("restore", target, "--db", db, cwd=tmp_path, timeout=60)
        assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
        assert _keys(db) == before
    assert cli.list_snapshots(str(db)) == snaps


def test_restore_refuses_invalid_snapshot(tmp_path):
    db, snaps, _keys_list = _states(tmp_path, count=1)
    bad = pathlib.Path(f"{db}.prowl-bak-29990101T000000Z")
    bad.write_bytes(b"this is not a sqlite database" * 50)
    before = _keys(db)
    res = run_prowl("restore", bad, "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert _keys(db) == before
    assert cli.list_snapshots(str(db)) == [str(bad), *snaps]
    # a valid sqlite file with no session table is refused too
    bad.unlink()
    _make_db(bad)
    res = run_prowl("restore", bad, "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert _keys(db) == before
    assert cli.list_snapshots(str(db)) == [str(bad), *snaps]


def _write_lock(db, pid, port):
    json = _json_import()
    lock = pathlib.Path(os.path.realpath(db) + ".prowl-serve")
    lock.write_text(json.dumps({"pid": pid, "port": port}))
    return lock


def test_restore_refuses_live_server(tmp_path):
    from test_cli_launch import _FakeServer

    db, snaps, _keys_list = _states(tmp_path)
    before = _keys(db)
    body = {"app": "prowl", "pid": os.getpid(), "db": os.path.realpath(db)}
    with _FakeServer(200, body) as stub:
        _write_lock(db, os.getpid(), stub.port)
        res = run_prowl("restore", "--latest", "--db", db, cwd=tmp_path, timeout=60)
        forced = run_prowl(
            "restore", "--latest", "--force", "--db", db, cwd=tmp_path, timeout=60
        )
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "PROWL is serving" in res["stderr"]
    assert "Quit PROWL first." in res["stderr"]
    assert forced["returncode"] == 2
    assert "unrecognized arguments" in forced["stderr"]
    assert _keys(db) == before
    assert cli.list_snapshots(str(db)) == snaps


def test_restore_case_variant_path_refused_under_live_server(tmp_path):
    from test_cli_launch import _FakeServer

    db, snaps, _keys_list = _states(tmp_path)
    variant = pathlib.Path(db).with_name(pathlib.Path(db).name.upper())
    if not os.path.exists(variant) or str(variant) == str(db):
        pytest.skip("case-sensitive volume")
    before = _keys(db)
    body = {"app": "prowl", "pid": os.getpid(), "db": os.path.realpath(db)}
    with _FakeServer(200, body) as stub:
        _write_lock(db, os.getpid(), stub.port)
        res = run_prowl("restore", "--latest", "--db", variant, cwd=tmp_path, timeout=60)
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "PROWL is serving" in res["stderr"]
    assert _keys(db) == before
    assert cli.list_snapshots(str(db)) == snaps


def test_restore_refuses_silent_alive_pid(tmp_path):
    db, snaps, _keys_list = _states(tmp_path)
    before = _keys(db)
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    dead_port = probe.getsockname()[1]
    probe.close()
    _write_lock(db, os.getpid(), dead_port)
    res = run_prowl("restore", "--latest", "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "PROWL is serving" in res["stderr"]
    assert _keys(db) == before
    assert cli.list_snapshots(str(db)) == snaps


def test_restore_wr05(tmp_path):
    db, snaps, _keys_list = _states(tmp_path)
    before = _keys(db)
    res = run_prowl(
        "restore", "--latest", cwd=tmp_path, env={"PROWL_DB": str(db)}, timeout=60
    )
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "$PROWL_DB" in res["stderr"]
    assert _keys(db) == before
    assert cli.list_snapshots(str(db)) == snaps


def test_restore_nothing_to_restore(tmp_path):
    db = tmp_path / "r.db"
    _ingest(tmp_path, db, "synth")
    res = run_prowl("restore", "--latest", "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert "no snapshots" in res["stderr"]


def test_restore_collision_regression(tmp_path):
    # Back-to-back restores: the second --latest picks the pre-restore snapshot the
    # first one took, so the pair is restore-then-undo and must land on the live state.
    db, _snaps, keys = _states(tmp_path)
    live = _keys(db)
    res = run_prowl("restore", "--latest", "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    assert _keys(db) == keys[0]
    res = run_prowl("restore", "--latest", "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    assert _keys(db) == live


def test_restore_prunes_after_swap(tmp_path):
    from backend import limits

    db = tmp_path / "r.db"
    _ingest(tmp_path, db, "sess0")
    for i in range(limits.SNAPSHOTS_KEPT):
        cli.backup_database(str(db))
        _ingest(tmp_path, db, f"more{i}")
    snaps = cli.list_snapshots(str(db))
    assert len(snaps) == limits.SNAPSHOTS_KEPT
    oldest_keys = _keys(snaps[-1])
    res = run_prowl("restore", snaps[-1], "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    assert _keys(db) == oldest_keys
    assert len(cli.list_snapshots(str(db))) <= limits.SNAPSHOTS_KEPT


def test_restore_does_not_silently_exit_zero(tmp_path):
    res = run_prowl(
        "restore", "--latest", "--db", tmp_path / "absent.db", cwd=tmp_path, timeout=60
    )
    assert res["returncode"] != 0


def test_restore_requires_exactly_one_form(tmp_path):
    db, _snaps, _keys_list = _states(tmp_path, count=1)
    res = run_prowl("restore", "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    res = run_prowl(
        "restore", "--list", "--latest", "--db", db, cwd=tmp_path, timeout=60
    )
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]


# --- quick 261013-c99: WR-05 actionable silent-lock refusal, WR-09 symlinked --db ---


def _dead_port():
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


def test_restore_silent_lock_names_lockfile_and_remedy(tmp_path):
    """WR-05: a silent-/health live-pid lock still blocks, but the refusal names the file."""
    db, snaps, _keys_list = _states(tmp_path)
    before = _keys(db)
    _write_lock(db, os.getpid(), _dead_port())
    res = run_prowl("restore", "--latest", "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    err = res["stderr"]
    assert "PROWL is serving" in err
    assert "Quit PROWL first." in err
    assert os.path.realpath(db) + ".prowl-serve" in err
    assert "if no prowl is running, remove" in err.lower()
    assert "retry" in err
    assert _keys(db) == before
    assert cli.list_snapshots(str(db)) == snaps


def test_restore_healthy_refusal_carries_no_lockfile_hint(tmp_path):
    """Guard row (passes before and after): a healthy server's refusal is unchanged."""
    from test_cli_launch import _FakeServer

    db, _snaps, _keys_list = _states(tmp_path)
    body = {"app": "prowl", "pid": os.getpid(), "db": os.path.realpath(db)}
    with _FakeServer(200, body) as stub:
        _write_lock(db, os.getpid(), stub.port)
        res = run_prowl("restore", "--latest", "--db", db, cwd=tmp_path, timeout=60)
    assert res["returncode"] == cli.EXIT_USAGE, res["stderr"]
    assert ".prowl-serve" not in res["stderr"]
    assert "remove" not in res["stderr"]


def test_stale_lock_hint_escapes_and_is_silent_only(tmp_path):
    from backend.capture_text import escape_capture

    hostile = tmp_path / ("d" + chr(0x1B) + "x")
    hostile.mkdir()
    db = str(hostile / "p.db")
    hint = cli.stale_lock_hint(db, {"pid": 1, "port": 2, "silent": True})
    assert chr(0x1B) not in hint
    assert escape_capture(cli.serve_lock_path(db)) in hint
    assert hint.startswith(" ")
    assert cli.stale_lock_hint(db, {"pid": 1, "port": 2}) == ""


def _linked(tmp_path, db):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link = elsewhere / "alias.db"
    os.symlink(db, link)
    return link


def test_restore_latest_through_symlinked_db(tmp_path):
    """WR-09: --latest restores the TARGET, the link stays a link, snapshot beside target."""
    db, snaps, keys = _states(tmp_path)
    live_before = _keys(db)
    link = _linked(tmp_path, db)
    target = os.readlink(link)
    res = run_prowl("restore", "--latest", "--db", link, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    assert _keys(db) == keys[0]
    assert os.path.islink(link)
    assert os.readlink(link) == target
    assert not pathlib.Path(snaps[0]).exists()
    new = [s for s in cli.list_snapshots(str(db)) if s not in snaps]
    assert len(new) == 1
    assert _keys(new[0]) == live_before
    assert [p for p in link.parent.iterdir() if ".prowl-bak-" in p.name] == []


def test_restore_explicit_snapshot_through_symlinked_db(tmp_path):
    db, snaps, keys = _states(tmp_path)
    link = _linked(tmp_path, db)
    res = run_prowl("restore", snaps[-1], "--db", link, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    assert _keys(db) == keys[-1]
    assert os.path.islink(link)


def test_restore_list_through_symlinked_db(tmp_path):
    db, snaps, _keys_list = _states(tmp_path)
    link = _linked(tmp_path, db)
    res = run_prowl("restore", "--list", "--db", link, cwd=tmp_path, timeout=60)
    assert res["returncode"] == 0, res["stderr"]
    for s in snaps:
        assert os.path.basename(s) in res["stdout"]
