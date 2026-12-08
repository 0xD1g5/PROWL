"""R-12-1: the capture's UTC offset comes from the session's .meta, on every route.

Unit cases build a bare ``.meta`` in ``tmp_path``; the ``route`` cases generate the demo
drive at several offsets, ingest it through the CLI, the folder route and the upload
route, and compare the track-positioned count with the same drive at the baseline
offset (computed here, never hard-coded). The negative control ingests a shifted capture
without the offset and shows the comparison discriminates.
"""

import pathlib
import shutil
import sqlite3
import sys

import pytest
from conftest import (
    REPO,
    build_client,
    run_prowl,
)

import engine
from cli import capture_tz_offset_min, tz_fallback_notice, tz_offset_from_meta
from engine.ingest import LOCAL_TZ_OFFSET_MIN

DEMO = "demo-harbor-loop-airodump"
BASELINE = -240
SHIFTED = (-300, 60)


def _meta(tmp_path, stamp, start, name="cap"):
    lines = [f"session_id={name}"]
    if start is not None:
        lines.append(f"start={start}")
    (tmp_path / f"{name}-{stamp}.meta").write_text("\n".join(lines) + "\n")
    return tmp_path


@pytest.mark.parametrize(
    "stamp,start,expected",
    [
        ("20260115-090000", "2026-01-15T14:00:00Z", -300),
        ("20260115-150000", "2026-01-15T14:00:00Z", 60),
        ("20260115-193000", "2026-01-15T14:00:00Z", 330),
        ("20260115-194500", "2026-01-15T14:00:00Z", 345),
        ("20260115-230000", "2026-01-16T04:00:00Z", -300),
        ("20260115-090001", "2026-01-15T14:00:00Z", -300),
    ],
)
def test_collector_convention_meta_gives_the_real_offset(tmp_path, stamp, start, expected):
    folder = _meta(tmp_path, stamp, start)
    assert capture_tz_offset_min(str(folder), "cap") == (expected, "meta", "")


@pytest.mark.parametrize("start", [None, ""])
def test_helper_without_start_gives_the_no_start_tuple(start):
    assert tz_offset_from_meta("cap-20260115-090000.meta", start) == (
        LOCAL_TZ_OFFSET_MIN,
        "default",
        "the .meta has no start=",
    )


def test_helper_without_a_stamp_gives_the_no_timestamp_tuple():
    assert tz_offset_from_meta("cap.meta", "2026-01-15T14:00:00Z") == (
        LOCAL_TZ_OFFSET_MIN,
        "default",
        "the .meta name carries no timestamp",
    )


@pytest.mark.parametrize(
    "stamp,start",
    [
        ("20260115-090000", "2026-01-15T14:00:00Z"),
        ("20260115-194500", "2026-01-15T14:00:00Z"),
        ("20260115-090000", None),
        ("20260115-090000", "2026-01-15T14:00:00"),
        ("20260115-090000", "not-a-date"),
        ("20260115-091500", "2026-01-15T14:00:00Z"),
        ("20260115-090000", "2026-01-20T14:00:00Z"),
        ("20260115-090000", "2026-01-15T03:00:00Z"),
    ],
)
def test_helper_matches_capture_tz_offset_min_for_every_reason(tmp_path, stamp, start):
    folder = _meta(tmp_path, stamp, start)
    assert tz_offset_from_meta(f"cap-{stamp}.meta", start) == capture_tz_offset_min(
        str(folder), "cap"
    )


def test_no_meta_falls_back_with_a_reason(tmp_path):
    off, source, reason = capture_tz_offset_min(str(tmp_path), "cap")
    assert (off, source) == (LOCAL_TZ_OFFSET_MIN, "default")
    assert "no .meta" in reason


def test_meta_without_start_falls_back(tmp_path):
    folder = _meta(tmp_path, "20260115-090000", None)
    off, source, reason = capture_tz_offset_min(str(folder), "cap")
    assert (off, source) == (LOCAL_TZ_OFFSET_MIN, "default")
    assert "start=" in reason


def test_unparseable_start_falls_back(tmp_path):
    folder = _meta(tmp_path, "20260115-090000", "not a time")
    assert capture_tz_offset_min(str(folder), "cap")[1] == "default"


def test_residual_over_a_minute_falls_back(tmp_path):
    folder = _meta(tmp_path, "20260115-090200", "2026-01-15T14:00:00Z")
    off, source, reason = capture_tz_offset_min(str(folder), "cap")
    assert (off, source) == (LOCAL_TZ_OFFSET_MIN, "default")
    assert "disagree" in reason


def test_out_of_range_offset_falls_back(tmp_path):
    folder = _meta(tmp_path, "20260116-090000", "2026-01-15T14:00:00Z")
    off, source, reason = capture_tz_offset_min(str(folder), "cap")
    assert (off, source) == (LOCAL_TZ_OFFSET_MIN, "default")
    assert "range" in reason


def test_stamp_that_does_not_parse_falls_back(tmp_path):
    folder = _meta(tmp_path, "20261399-250000", "2026-01-15T14:00:00Z")
    assert capture_tz_offset_min(str(folder), "cap")[1] == "default"


def test_the_notice_names_the_session_and_the_reason():
    text = tz_fallback_notice("cap", "no .meta file")
    assert "cap" in text and "no .meta file" in text and "UTC-4" in text


# --- routes ---------------------------------------------------------------------


@pytest.fixture
def make_demo():
    scripts = str(REPO / "scripts")
    sys.path.insert(0, scripts)
    try:
        sys.modules.pop("make_demo_session", None)
        import make_demo_session

        yield make_demo_session
    finally:
        sys.path.remove(scripts)


def _demo(make_demo, tmp_path, off):
    out = tmp_path / f"demo{off}"
    make_demo.main([str(out), "--tz-offset-min", str(off)])
    return out / DEMO


def _stats(db):
    con = sqlite3.connect(db)
    try:
        tz = con.execute("SELECT tz_offset_min FROM session").fetchone()[0]
        n = con.execute("SELECT count(*) FROM sighting WHERE pos_source = 'track'").fetchone()[0]
    finally:
        con.close()
    return tz, n


def _cli_ingest(make_demo, tmp_path, folder, tag):
    db = tmp_path / f"{tag}.db"
    make_demo.seed_demo_db(db)
    res = run_prowl("ingest", folder, "--db", db, "--json", cwd=tmp_path)
    assert res["returncode"] in (0, 1), res["stderr"]
    return db, res


def _folder_route(tmp_path, folder, tag):
    with build_client(tmp_path / tag) as client:
        dest = pathlib.Path(client.app.state.capture_root) / DEMO
        shutil.copytree(folder, dest)
        resp = client.post("/ingest", data={"name": DEMO, "folder": str(dest)})
        assert resp.status_code == 200, resp.text
        return client.app.state.db_path


def _upload_route(tmp_path, folder, tag):
    parts = [
        ("files", (p.name, p.read_bytes(), "application/octet-stream"))
        for p in sorted(folder.iterdir())
    ]
    with build_client(tmp_path / tag) as client:
        resp = client.post("/ingest", data={"name": DEMO}, files=parts)
        assert resp.status_code == 200, resp.text
        return client.app.state.db_path


@pytest.mark.parametrize("off", SHIFTED)
def test_route_cli_positions_from_the_track_at_any_offset(make_demo, tmp_path, off):
    _, base = _stats(_cli_ingest(make_demo, tmp_path, _demo(make_demo, tmp_path, BASELINE), "b")[0])
    folder = _demo(make_demo, tmp_path, off)
    tz, n = _stats(_cli_ingest(make_demo, tmp_path, folder, "s")[0])
    assert tz == off
    assert n == base and base > 0


@pytest.mark.parametrize("off", SHIFTED)
def test_route_folder_positions_from_the_track_at_any_offset(make_demo, tmp_path, off):
    base_tz, base = _stats(_folder_route(tmp_path, _demo(make_demo, tmp_path, BASELINE), "fb"))
    assert base_tz == BASELINE
    tz, n = _stats(_folder_route(tmp_path, _demo(make_demo, tmp_path, off), "fs"))
    assert tz == off
    assert n == base and base > 0


@pytest.mark.parametrize("off", SHIFTED)
def test_route_upload_positions_from_the_track_at_any_offset(make_demo, tmp_path, off):
    _, base = _stats(_upload_route(tmp_path, _demo(make_demo, tmp_path, BASELINE), "ub"))
    tz, n = _stats(_upload_route(tmp_path, _demo(make_demo, tmp_path, off), "us"))
    assert tz == off
    assert n == base and base > 0


def test_route_negative_control_without_the_offset_loses_the_track(make_demo, tmp_path):
    _, base = _stats(_cli_ingest(make_demo, tmp_path, _demo(make_demo, tmp_path, BASELINE), "b")[0])
    folder = _demo(make_demo, tmp_path, -300)
    db = tmp_path / "nc.db"
    engine.ingest_session(str(db), str(folder), DEMO)
    _, n = _stats(db)
    assert n < base * 0.1, (n, base)


def test_route_missing_meta_defaults_and_says_so(make_demo, tmp_path):
    folder = _demo(make_demo, tmp_path, BASELINE)
    for meta in folder.glob("*.meta"):
        meta.unlink()
    for sha in folder.glob("*.sha256"):
        sha.unlink()
    db = tmp_path / "nm.db"
    make_demo.seed_demo_db(db)
    res = run_prowl("ingest", folder, "--name", DEMO, "--db", db, "--json", cwd=tmp_path)
    assert "could not read the capture's UTC offset" in res["stderr"], res["stderr"]
    assert _stats(db)[0] == LOCAL_TZ_OFFSET_MIN


# --- WR-01: the fallback is a data-quality warning on both routes ----------------

TZ_NOTICE = "could not read the capture's UTC offset"


def _metaless_demo(make_demo, tmp_path):
    folder = _demo(make_demo, tmp_path, BASELINE)
    for pattern in ("*.meta", "*.sha256"):
        for path in folder.glob(pattern):
            path.unlink()
    return folder


def _warning_lines(stderr):
    return [ln[len("WARNING: "):] for ln in stderr.splitlines() if ln.startswith("WARNING: ")]


def _post_folder(tmp_path, src, name, tag):
    with build_client(tmp_path / tag) as client:
        dest = pathlib.Path(client.app.state.capture_root) / name
        shutil.copytree(src, dest)
        resp = client.post("/ingest", data={"name": name, "folder": str(dest)})
        assert resp.status_code == 200, resp.text
        return resp.json()


def test_fallback_is_an_api_warning_at_tier_1(make_demo, tmp_path):
    body = _post_folder(tmp_path, _metaless_demo(make_demo, tmp_path), DEMO, "api")
    assert any(w.startswith(TZ_NOTICE) for w in body["warnings"]), body["warnings"]
    assert body["tier"] == 1


def test_fallback_is_a_cli_warning_that_strict_promotes(make_demo, tmp_path):
    folder = _metaless_demo(make_demo, tmp_path)
    db = tmp_path / "strict.db"
    make_demo.seed_demo_db(db)
    res = run_prowl("ingest", folder, "--name", DEMO, "--db", db, "--strict", cwd=tmp_path)
    assert res["returncode"] == 1, res["stderr"]
    lines = _warning_lines(res["stderr"])
    assert sum(w.startswith(TZ_NOTICE) for w in lines) == 1, lines


def test_a_derived_offset_adds_no_warning_on_either_route(make_demo, tmp_path):
    folder = _demo(make_demo, tmp_path, BASELINE)
    body = _post_folder(tmp_path, folder, DEMO, "api")
    assert not any(w.startswith(TZ_NOTICE) for w in body["warnings"]), body["warnings"]
    _, res = _cli_ingest(make_demo, tmp_path, folder, "cli")
    assert not any(w.startswith(TZ_NOTICE) for w in _warning_lines(res["stderr"]))


def test_a_rerun_at_another_offset_leaves_one_of_each_stamped_file(make_demo, tmp_path):
    """29-REVIEW WR-02: a rerun at a new offset clears the old stamped files first.

    The ``.meta``, ``.gpsjson``, ``.sha256`` and drive 2's ``.kismet`` carry a stamp from
    the offset, and the engine takes the first unsorted glob match, so a stale one would
    position fresh CSVs with the old offset or ingest a duplicate capture. The rerun's
    folders must hold exactly what a fresh run at the new offset writes; a file beside
    the generated children is not the generator's and survives.
    """
    out = tmp_path / "rerun"
    out.mkdir()
    keep = out / "notes.txt"
    keep.write_text("not the generator's\n")
    make_demo.main([str(out), "--tz-offset-min", str(BASELINE)])
    before = {p.name for p in (out / DEMO).iterdir()}
    make_demo.main([str(out), "--tz-offset-min", str(SHIFTED[0])])
    fresh = tmp_path / "fresh"
    make_demo.main([str(fresh), "--tz-offset-min", str(SHIFTED[0])])

    drives = (make_demo.DRIVE1_NAME, make_demo.DRIVE2_NAME, make_demo.BROKEN_NAME)
    for drive in drives:
        got = sorted(p.name for p in (out / drive).iterdir())
        assert got == sorted(p.name for p in (fresh / drive).iterdir()), drive
        for suffix in (".meta", ".sha256"):
            assert len([n for n in got if n.endswith(suffix)]) == 1, (drive, suffix)
    for drive in drives[:2]:
        assert len(list((out / drive).glob("*.gpsjson"))) == 1, drive
    assert len(list((out / make_demo.DRIVE2_NAME).glob("*.kismet"))) == 1
    # The control: the two offsets really do stamp different names, so the check bites.
    assert before - {p.name for p in (out / DEMO).iterdir()}
    assert keep.read_text() == "not the generator's\n"
