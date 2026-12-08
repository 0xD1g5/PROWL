"""A GPS track file that holds NO position fix: the receiver never got a lock.

**The problem.** ``engine/ingest.py`` raises ``has_track`` to 1 whenever a
``.gpsjson`` exists, while ``load_track`` drops every TPV line with ``mode < 2`` or
no position. A drive made without a satellite lock therefore lands with
``has_track = 1``, zero ``gps_fix`` rows, every sighting unpositioned -- and, before
the fifth data-quality warning, NO warning at all. That is a silently unpositioned
drive, the failure the core value forbids.

**The discrimination.** A no-lock ingest and a silent empty ingest both show zero
fixes. Only a non-zero AP/sighting count separates them, so the DB-shape test pins
that arm and the warning tests rest on it. The positive control (a track that DOES
hold fixes) proves the warning reads the fix count, not the file's presence.

The no-lock track is built programmatically from a synthetic folder: each TPV line
keeps only ``class``, ``device``, ``mode`` (forced to 1) and ``time``. No position
key is written, so no coordinate is spelled anywhere. No MAC is spelled either.

Clear ``__pycache__`` before trusting a red or green from a mutation here.
"""

import json
import pathlib
import sqlite3

from conftest import (
    _rewrite_manifest_line,
    build_client,
    build_synthetic_folder,
    run_prowl,
)

import cli
import engine

HEALTHY = {"files": 8, "files_mismatch": 0, "runs": 2, "stub_runs": 1}


def build_no_lock_folder(dest, name="nolock"):
    """A synthetic folder whose ``.gpsjson`` carries only no-lock TPV lines."""
    folder = build_synthetic_folder(pathlib.Path(dest), name=name)
    tracks = sorted(folder.glob("*.gpsjson"))
    assert len(tracks) == 1, f"expected one .gpsjson in {folder}, found {tracks}"
    track = tracks[0]
    out, tpv = [], 0
    for raw in track.read_text().splitlines():
        if not raw.strip():
            continue
        obj = json.loads(raw)
        if obj.get("class") != "TPV":
            continue
        slim = {"class": "TPV"}
        if "device" in obj:
            slim["device"] = obj["device"]
        slim["mode"] = 1
        slim["time"] = obj["time"]
        out.append(json.dumps(slim))
        tpv += 1
    track.write_text("\n".join(out) + "\n")
    _rewrite_manifest_line(folder, track.name, track.name)

    # Shape assertion: an absence claim over a track that still had fixes is vacuous.
    lines = [json.loads(x) for x in track.read_text().splitlines() if x.strip()]
    tpvs = [x for x in lines if x.get("class") == "TPV"]
    assert tpv >= 1 and len(tpvs) >= 1, "no-lock track has no TPV lines"
    assert all(x["mode"] < 2 for x in tpvs), "a TPV line still claims a fix"
    assert not any("lat" in x or "lon" in x for x in lines), "a position key survived"
    return folder


def test_a_no_lock_ingest_has_track_but_zero_fixes_and_real_capture_data(tmp_path):
    """Pins the engine's behaviour: has_track 1, zero fixes, NON-ZERO aps/sightings."""
    folder = build_no_lock_folder(tmp_path / "nolock")
    db = str(tmp_path / "nolock.db")
    stats = engine.ingest_session(db, str(folder), "nolock")
    engine.interpolate_positions(db)

    con = sqlite3.connect(db)
    try:
        has_track = con.execute("SELECT has_track FROM session").fetchone()[0]
        fixes = con.execute("SELECT count(*) FROM gps_fix").fetchone()[0]
        aps = con.execute("SELECT count(*) FROM ap_session").fetchone()[0]
        sightings = con.execute("SELECT count(*) FROM sighting").fetchone()[0]
    finally:
        con.close()

    assert has_track == 1
    assert fixes == 0
    assert stats["gps_fixes"] == 0
    assert stats["files_mismatch"] == 0
    assert aps > 0 and sightings > 0, (
        f"silent empty ingest, not a no-lock one: aps={aps} sightings={sightings}"
    )


def test_the_no_fix_warning_is_mutually_exclusive_with_the_no_track_warning():
    """No lock -> new warning only; no track -> old warning only; fixes -> neither."""
    no_lock = cli.data_quality_warnings({**HEALTHY, "gps_fixes": 0}, True)
    assert no_lock == [cli.NO_FIX_TRACK_WARNING]

    no_track = cli.data_quality_warnings({**HEALTHY, "gps_fixes": 0}, False)
    assert len(no_track) == 1
    assert cli.NO_FIX_TRACK_WARNING not in no_track

    healthy = cli.data_quality_warnings({**HEALTHY, "gps_fixes": 10}, True)
    assert healthy == []


def _warning_lines(stderr):
    return [x for x in stderr.splitlines() if x.startswith("WARNING: ")]


def _baseline_warnings(tmp_path):
    """The WARNING lines a healthy synthetic folder already prints (truncated .cap etc.)."""
    folder = build_synthetic_folder(tmp_path / "base", name="base")
    res = run_prowl(
        "ingest", folder, "--name", "base", "--db", tmp_path / "base.db", cwd=tmp_path
    )
    lines = _warning_lines(res["stderr"])
    return [x.replace("base-", "nolock-") for x in lines]


def test_cli_ingest_of_a_no_lock_folder_warns_exactly_once(tmp_path):
    """The synthetic folder carries unrelated engine warnings of its own, so the
    claim is made against that baseline: baseline + exactly one new line."""
    baseline = _baseline_warnings(tmp_path)
    folder = build_no_lock_folder(tmp_path / "nolock")
    res = run_prowl(
        "ingest", folder, "--name", "nolock", "--db", tmp_path / "a.db", "--json",
        cwd=tmp_path,
    )
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    assert sorted(_warning_lines(res["stderr"])) == sorted(
        baseline + ["WARNING: " + cli.NO_FIX_TRACK_WARNING]
    )
    session = res["json"]["session"]
    assert session["gps_fixes"] == 0
    assert session["aps"] > 0


def test_cli_strict_promotes_the_no_fix_warning(tmp_path):
    """NOTE: the synthetic folder already exits EXIT_DATA_QUALITY under --strict from
    its unrelated baseline warnings, so this row pins the exit code but cannot by
    itself discriminate the new branch; the warning-list rows above do."""
    folder = build_no_lock_folder(tmp_path / "nolock")
    res = run_prowl(
        "ingest", folder, "--name", "nolock", "--db", tmp_path / "b.db", "--strict",
        cwd=tmp_path,
    )
    assert res["returncode"] == cli.EXIT_DATA_QUALITY, res["stderr"]


def test_a_track_with_fixes_does_not_warn(tmp_path):
    """Positive control: the warning reads the fix count, not the file's presence."""
    folder = build_synthetic_folder(tmp_path / "synth", name="synth")
    res = run_prowl(
        "ingest", folder, "--name", "synth", "--db", tmp_path / "c.db", "--json",
        cwd=tmp_path,
    )
    assert res["json"]["session"]["gps_fixes"] > 0
    assert not any(cli.NO_FIX_TRACK_WARNING in x for x in _warning_lines(res["stderr"]))


def test_api_ingest_of_a_no_lock_folder_carries_the_same_warning(tmp_path):
    no_track_text = cli.data_quality_warnings({**HEALTHY, "gps_fixes": 0}, False)[0]
    with build_client(tmp_path) as client:
        root = pathlib.Path(client.app.state.capture_root)
        folder = build_no_lock_folder(root / "nolock")
        body = client.post(
            "/ingest", data={"name": "nolock", "folder": str(folder)}
        ).json()
    assert body["warnings"].count(cli.NO_FIX_TRACK_WARNING) == 1, body
    assert no_track_text not in body["warnings"]
