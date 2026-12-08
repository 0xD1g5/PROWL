"""Collector detection for native Kismet captures (Phase 22).

This file starts with the module-shape and refusal-machinery tests of
``prowl_collectors`` (plan 22-02); later plans append the gate, doctor and call-site
tests.
"""

import os
import pathlib
import random
import sqlite3

import codescan
import pytest
from conftest import (
    SYNTH_STAMP,
    build_kismet_db,
    build_kismet_folder,
    build_synthetic_folder,
)

import prowl_collectors
from backend.capture_text import escape_capture
from engine.ingest import sha256
from prowl_guards import GuardError

REPO = codescan.REPO
MODULE = REPO / "prowl_collectors.py"

ESC = chr(0x1B)
RLO = chr(0x202E)


# --- provenance and module shape --------------------------------------------


def test_prowl_collectors_is_not_shadowed():
    resolved = pathlib.Path(prowl_collectors.__file__).resolve()
    assert resolved.is_relative_to(REPO), f"prowl_collectors resolved to {resolved}"
    assert resolved == (REPO / "prowl_collectors.py").resolve()


def test_prowl_collectors_imports_nothing_from_backend_or_cli():
    mods = codescan.imported_modules(MODULE)
    assert mods, "imported_modules found no import at all: the check below is vacuous"
    assert "cli" not in mods
    backend_mods = {m for m in mods if m == "backend" or m.startswith("backend.")}
    assert backend_mods <= {"backend", "backend.capture_text"}, sorted(backend_mods)


@pytest.mark.parametrize(
    "name", ["KISMET_SUFFIX", "SQLITE_MAGIC", "RUN_SUFFIXES", "SUPPORTED_DB_VERSIONS"]
)
def test_constants_are_declared_once(name):
    hits = []
    for path in codescan.source_files():
        for line in codescan.code_only(path).splitlines():
            if line.lstrip().startswith(f"{name} ="):
                hits.append(path.relative_to(REPO).as_posix())
    assert hits == ["prowl_collectors.py"], f"{name} assigned in {hits}"


def test_run_suffixes_is_shared_with_staging():
    import backend.staging

    assert backend.staging.RUN_SUFFIXES is prowl_collectors.RUN_SUFFIXES
    staging_src = codescan.code_only(REPO / "backend" / "staging.py")
    assert "RUN_SUFFIXES =" not in staging_src


def test_sidecar_suffixes_declared_only_in_engine_kismet():
    hits = []
    for path in codescan.source_files():
        for line in codescan.code_only(path).splitlines():
            if line.lstrip().startswith("SIDECAR_SUFFIXES ="):
                hits.append(path.relative_to(REPO).as_posix())
    assert hits == ["engine/kismet.py"], hits


# --- predicates and constants -------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("a-1.kismet", True),
        ("a-01.kismet.netxml", False),
        ("a-01_kismet.netxml", False),
        ("a.kismet-journal", False),
        ("a.kismetx", False),
        ("a.KISMET", False),
        ("kismet", False),
    ],
)
def test_is_kismet_name_naming_trap(name, expected):
    assert prowl_collectors.is_kismet_name(name) is expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("x.kismet-journal", True),
        ("x.kismet-wal", True),
        ("x.kismet-shm", True),
        ("x.kismet", False),
        ("x-journal", False),
    ],
)
def test_is_kismet_sidecar(name, expected):
    assert prowl_collectors.is_kismet_sidecar(name) is expected


def test_sqlite_magic_is_sixteen_bytes():
    magic = prowl_collectors.SQLITE_MAGIC
    assert len(magic) == 16
    assert magic.startswith(b"SQLite format 3")
    assert magic.endswith(bytes(1))


def test_supported_db_versions_is_nine_only():
    assert prowl_collectors.SUPPORTED_DB_VERSIONS == frozenset({9})
    assert prowl_collectors.REVIEW_DB_VERSION == 10


# --- refusal machinery --------------------------------------------------------


def test_collector_refusal_is_a_guard_error():
    err = prowl_collectors.CollectorRefusal("m", "sidecar")
    assert isinstance(err, GuardError)
    assert err.operand == "collector"
    assert err.reason == "sidecar"


def test_refuse_escapes_operands_and_states_nothing_written():
    with pytest.raises(prowl_collectors.CollectorRefusal) as ei:
        prowl_collectors._refuse(
            "db_version",
            file="k" + RLO + ".kismet" + ESC,
            db_version="9",
        )
    msg = str(ei.value)
    assert RLO not in msg
    assert ESC not in msg
    assert escape_capture("k" + RLO + ".kismet") in msg
    assert escape_capture("k" + RLO + ".kismet" + ESC) in msg
    assert msg.endswith("; nothing was written to the database")


_OPERANDS = {
    "sidecar": ["file", "sidecar"],
    "many": ["count", "files"],
    "mixed": ["file", "increment"],
    "tool_disagrees": ["meta", "tool", "file"],
    "meta_says_kismet": ["meta"],
    "kismet_case": ["file"],
    "meta_unreadable": ["meta", "why"],
    "not_sqlite": ["file"],
    "manifest_ambiguous": ["count", "files", "file"],
    "manifest_unreadable": ["manifest", "why"],
    "hash_mismatch": ["file", "manifest"],
    "unreadable": ["file", "why"],
    "no_kismet_table": ["file"],
    "bad_kismet_row": ["file", "why"],
    "quick_check": ["file", "why"],
    "db_version": ["file", "db_version"],
    "db_version_review": ["file", "db_version"],
    "missing_table": ["file", "kismet_version", "db_version", "table"],
    "missing_columns": ["file", "kismet_version", "db_version", "table", "columns"],
    "db_version_changed": ["file", "db_version"],
    "bad_device_record": ["file", "kismet_type", "why"],
    "capture_changed": ["file"],
    "hardening_unavailable": ["file", "python"],
}


def test_every_refusal_template_formats():
    assert set(_OPERANDS) == set(prowl_collectors._REFUSALS)
    for reason, names in _OPERANDS.items():
        with pytest.raises(prowl_collectors.CollectorRefusal) as ei:
            prowl_collectors._refuse(reason, **{n: "x" for n in names})
        assert ei.value.reason == reason
        assert str(ei.value).endswith("; nothing was written to the database")


# --- plan 22-03: the ordered gate, structural steps (no evidence bytes) -------------


def _refusal(folder, name):
    with pytest.raises(prowl_collectors.CollectorRefusal) as ei:
        prowl_collectors.detect(str(folder), name)
    assert ei.value.operand == "collector"
    return ei.value


def _synth_meta(folder, name="synth"):
    path = pathlib.Path(folder) / f"{name}-{SYNTH_STAMP}.meta"
    assert path.is_file(), "the synthetic folder carries no .meta at the invented stamp"
    return path


def test_naming_trap_synthetic_both_spellings(tmp_path):
    folder = build_synthetic_folder(tmp_path / "s")
    assert prowl_collectors.detect(str(folder), "synth") == "airodump"
    src = folder / "synth-01_kismet.netxml"
    src.rename(folder / "synth-01.kismet.netxml")
    assert prowl_collectors.detect(str(folder), "synth") == "airodump"


def test_unknown_tool_without_kismet_is_airodump(tmp_path):
    folder = build_synthetic_folder(tmp_path / "s")
    with open(_synth_meta(folder), "a") as f:
        f.write("tool=something-else\n")
    assert prowl_collectors.detect(str(folder), "synth") == "airodump"


def test_tool_kismet_without_file_is_refused(tmp_path):
    folder = build_synthetic_folder(tmp_path / "s")
    with open(_synth_meta(folder), "a") as f:
        f.write("tool=kismet\n")
    assert _refusal(folder, "synth").reason == "meta_says_kismet"


# WR-01: a case-variant suffix on a case-insensitive volume must not route as airodump.
@pytest.mark.parametrize("suffix", [".KISMET", ".Kismet"])
@pytest.mark.parametrize("tool", [None, "kismet"])
def test_kismet_case_variant_is_refused(tmp_path, suffix, tool):
    variant = "kc-20260919-00-00-00-1" + suffix
    folder = build_kismet_folder(tmp_path / "k", "kc", tool=tool, kismet_filename=variant)
    err = _refusal(folder, "kc")
    assert err.reason == "kismet_case"
    assert variant in str(err)
    assert str(err).endswith("; nothing was written to the database")


def test_kismet_case_variant_refusal_is_escaped(tmp_path):
    variant = "kc" + RLO + "-1.KISMET"
    folder = build_kismet_folder(tmp_path / "k", "kc", tool=None, kismet_filename=variant)
    msg = str(_refusal(folder, "kc"))
    assert RLO not in msg
    assert escape_capture(variant) in msg


@pytest.mark.parametrize("suffix", ["-journal", "-wal", "-shm"])
def test_sidecar_refused_before_any_read(tmp_path, suffix):
    folder = build_kismet_folder(tmp_path / "k")
    kis = next(p for p in folder.iterdir() if p.name.endswith(".kismet"))
    (folder / (kis.name + suffix)).write_bytes(b"")
    os.chmod(kis, 0o000)
    try:
        err = _refusal(folder, "kis")
    finally:
        os.chmod(kis, 0o644)
    assert err.reason == "sidecar"
    assert suffix in str(err)


def test_orphan_sidecar_without_kismet_is_refused(tmp_path):
    folder = build_synthetic_folder(tmp_path / "s")
    (folder / "x.kismet-wal").write_bytes(b"")
    assert _refusal(folder, "synth").reason == "sidecar"


def test_many_kismet_refused(tmp_path):
    folder = build_kismet_folder(tmp_path / "k")
    build_kismet_db(folder / "kis-20260919-00-00-00-2.kismet")
    err = _refusal(folder, "kis")
    assert err.reason == "many"
    msg = str(err)
    assert "2 .kismet files" in msg
    assert "kis-20260919-00-00-00-1.kismet" in msg
    assert "kis-20260919-00-00-00-2.kismet" in msg


def test_mixed_collectors_refused(tmp_path):
    folder = build_synthetic_folder(tmp_path / "s")
    build_kismet_db(folder / "Kismet-20260919-00-00-00-1.kismet")
    err = _refusal(folder, "synth")
    assert err.reason == "mixed"
    assert "Kismet-20260919-00-00-00-1.kismet" in str(err)
    assert "synth-01." in str(err)


def test_mixed_refused_before_any_read(tmp_path):
    folder = build_synthetic_folder(tmp_path / "s")
    kis = build_kismet_db(folder / "Kismet-20260919-00-00-00-1.kismet")
    os.chmod(kis, 0o000)
    try:
        err = _refusal(folder, "synth")
    finally:
        os.chmod(kis, 0o644)
    assert err.reason == "mixed"


def test_tool_disagrees_refused(tmp_path):
    folder = build_kismet_folder(tmp_path / "k", tool="airodump-ng")
    err = _refusal(folder, "kis")
    assert err.reason == "tool_disagrees"
    msg = str(err)
    assert "kis-20260919-000000.meta" in msg
    assert "tool=airodump-ng" in msg
    assert "kis-20260919-00-00-00-1.kismet" in msg


def test_no_tool_line_proceeds(tmp_path):
    folder = build_kismet_folder(tmp_path / "k", tool=None)
    assert prowl_collectors.detect(str(folder), "kis") == "kismet"


def test_structural_refusal_message_escapes_hostile_names(tmp_path):
    folder = build_kismet_folder(tmp_path / "k")
    hostile = "k" + RLO + "-1.kismet"
    build_kismet_db(folder / hostile)
    err = _refusal(folder, "kis")
    assert err.reason == "many"
    assert RLO not in str(err)
    assert escape_capture(hostile) in str(err)


# --- plan 22-03: evidence steps (magic, hash, content, version) ----------------


KIS = "kis-20260919-00-00-00-1.kismet"
KIS_MANIFEST = "kis-20260919-000000.sha256"


def _set_manifest_hash(folder, listed=KIS, value=None):
    folder = pathlib.Path(folder)
    path = folder / KIS_MANIFEST
    lines = []
    for line in path.read_text().splitlines():
        h, n = line.split(None, 1)
        if n.strip() == listed:
            h = value or sha256(folder / listed)
        lines.append(f"{h}  {n.strip()}")
    path.write_text("\n".join(lines) + "\n")


def test_content_not_sqlite(tmp_path):
    folder = build_kismet_folder(tmp_path / "k", manifest=False)
    (folder / KIS).write_bytes(b"<?xml version='1.0'?>")
    assert _refusal(folder, "kis").reason == "not_sqlite"


def test_content_corrupt_body_is_a_refusal_not_sqlite_error(tmp_path):
    folder = tmp_path / "k"
    folder.mkdir()
    body = prowl_collectors.SQLITE_MAGIC + random.Random(22).randbytes(8192)
    (folder / KIS).write_bytes(body)
    err = _refusal(folder, "kis")
    assert not isinstance(err, sqlite3.Error)
    assert err.reason in {"unreadable", "quick_check", "no_kismet_table"}


def test_content_no_kismet_table(tmp_path):
    folder = build_kismet_folder(tmp_path / "k", create_table=False)
    assert _refusal(folder, "kis").reason == "no_kismet_table"


def test_content_kismet_view_is_not_a_table(tmp_path):
    folder = build_kismet_folder(tmp_path / "k", create_table=False)
    con = sqlite3.connect(str(folder / KIS))
    try:
        con.execute(
            "CREATE VIEW KISMET AS SELECT 'v' AS kismet_version,"
            " 9 AS db_version, 'kismetlog' AS db_module"
        )
        con.commit()
    finally:
        con.close()
    _set_manifest_hash(folder)
    assert _refusal(folder, "kis").reason == "no_kismet_table"


def test_content_bad_module(tmp_path):
    folder = build_kismet_folder(tmp_path / "k", module="other")
    assert _refusal(folder, "kis").reason == "bad_kismet_row"


def test_content_two_kismet_rows(tmp_path):
    folder = build_kismet_folder(tmp_path / "k")
    con = sqlite3.connect(str(folder / KIS))
    try:
        con.execute("INSERT INTO KISMET VALUES ('x', 9, 'kismetlog')")
        con.commit()
    finally:
        con.close()
    _set_manifest_hash(folder)
    assert _refusal(folder, "kis").reason == "bad_kismet_row"


def test_hash_mismatch(tmp_path):
    folder = build_kismet_folder(tmp_path / "k")
    _set_manifest_hash(folder, value="0" * 64)
    err = _refusal(folder, "kis")
    assert err.reason == "hash_mismatch"
    assert KIS_MANIFEST in str(err)


def test_manifest_ambiguous(tmp_path):
    folder = build_kismet_folder(tmp_path / "k")
    (folder / "kis-other.sha256").write_text("")
    assert _refusal(folder, "kis").reason == "manifest_ambiguous"


def test_unlisted_or_missing_manifest_skips_hash(tmp_path):
    folder = build_kismet_folder(tmp_path / "a", manifest=False)
    assert prowl_collectors.detect(str(folder), "kis") == "kismet"
    folder = build_kismet_folder(tmp_path / "b")
    path = folder / KIS_MANIFEST
    path.write_text(
        "".join(ln for ln in path.read_text().splitlines(True) if KIS not in ln)
    )
    assert prowl_collectors.detect(str(folder), "kis") == "kismet"


@pytest.mark.parametrize("version", [4, 5, 8, 11, "nine"])
def test_db_version_refused_by_name(tmp_path, version):
    folder = build_kismet_folder(tmp_path / "k", db_version=version)
    err = _refusal(folder, "kis")
    assert err.reason == "db_version"
    assert f"db v{version}" in str(err)


def test_db_version_10_awaits_review(tmp_path):
    folder = build_kismet_folder(tmp_path / "k", db_version=10)
    err = _refusal(folder, "kis")
    assert err.reason == "db_version_review"
    assert "has not been reviewed yet" in str(err)


def test_db_version_9_detects_kismet(tmp_path):
    folder = build_kismet_folder(tmp_path / "k")
    assert prowl_collectors.detect(str(folder), "kis") == "kismet"


def test_detect_refuses_when_hardening_missing(tmp_path, monkeypatch):
    import engine.kismet

    folder = build_kismet_folder(tmp_path / "k")
    calls = []
    real = sqlite3.connect

    def spy(*a, **kw):
        calls.append(a)
        return real(*a, **kw)

    monkeypatch.setattr(engine.kismet, "_hardening_available", lambda: False)
    monkeypatch.setattr(sqlite3, "connect", spy)
    err = _refusal(folder, "kis")
    assert err.reason == "hardening_unavailable"
    assert "Python 3.12" in str(err)
    assert KIS in str(err)
    assert str(err).endswith("; nothing was written to the database")
    assert calls == []


def test_message_hostile_kismet_version_escaped(tmp_path):
    hostile = "2025" + ESC + RLO
    folder = build_kismet_folder(tmp_path / "k", kismet_version=hostile)
    with pytest.raises(prowl_collectors.CollectorRefusal) as ei:
        prowl_collectors.read_kismet(str(folder))
    err = ei.value
    assert err.reason == "missing_table"
    assert escape_capture(hostile) in str(err)
    assert ESC not in str(err)
    assert RLO not in str(err)


def test_order_peel(tmp_path):
    folder = build_kismet_folder(tmp_path / "k", tool="airodump-ng")
    kis = folder / KIS
    (folder / (KIS + "-journal")).write_bytes(b"")
    second = build_kismet_db(folder / "kis-20260919-00-00-00-2.kismet")
    cap = folder / "kis-01.cap"
    cap.write_bytes(b"x")
    kis.write_bytes(b"<?xml version='1.0'?>")
    meta = folder / "kis-20260919-000000.meta"

    seen = [_refusal(folder, "kis").reason]
    (folder / (KIS + "-journal")).unlink()
    seen.append(_refusal(folder, "kis").reason)
    second.unlink()
    seen.append(_refusal(folder, "kis").reason)
    cap.unlink()
    seen.append(_refusal(folder, "kis").reason)
    meta.write_text("session_id=kis-20260919-000000\n")
    seen.append(_refusal(folder, "kis").reason)
    build_kismet_db(kis, create_table=False)
    seen.append(_refusal(folder, "kis").reason)
    _set_manifest_hash(folder)
    seen.append(_refusal(folder, "kis").reason)
    build_kismet_db(kis, db_version=8)
    _set_manifest_hash(folder)
    seen.append(_refusal(folder, "kis").reason)
    build_kismet_db(kis, db_version=9)
    _set_manifest_hash(folder)
    seen.append(prowl_collectors.detect(str(folder), "kis"))
    assert seen == [
        "sidecar",
        "many",
        "mixed",
        "tool_disagrees",
        "not_sqlite",
        "hash_mismatch",
        "no_kismet_table",
        "db_version",
        "kismet",
    ]


# --- plan 22-03: the real drive-c capture ----------------------------------


def test_read_kismet_refuses_header_only_capture_writing_nothing(tmp_path):
    folder = build_kismet_folder(tmp_path / "k")
    before = sorted(p.name for p in folder.iterdir())
    with pytest.raises(prowl_collectors.CollectorRefusal) as ei:
        prowl_collectors.read_kismet(str(folder))
    assert ei.value.reason == "missing_table"
    assert ei.value.operand == "collector"
    assert str(ei.value).endswith("; nothing was written to the database")
    assert sorted(p.name for p in folder.iterdir()) == before
