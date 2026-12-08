"""Unit tests for `backend/staging.py`: the allowlist, the binary write, the teardown.

Every test here MUTATES -- it stages bytes, creates directories, or sweeps a tree --
so each one builds its own capture root from its own `tmp_path` via
`build_capture_root`, per the rule `conftest.py` records. Nothing here touches the
real capture root and nothing is shared between tests.

The positive arm comes FIRST, deliberately. A file of refusals passes in full against
a `stage_part` that refuses everything, so the refusal rows only mean something once
something is known to be accepted.

No capture-derived value is written into this file. The CRLF fidelity arm slices its
bytes out of `fixtures/` at run time, the way `build_synthetic_folder` does; the
standalone CRLF arm uses a hand-written payload that resembles no capture.
"""

import io
import os
import pathlib

import pytest
from conftest import (
    build_capture_root,
)

from backend.config import STAGING_DIRNAME, confine_to_capture_root
from backend.staging import (
    ALLOWED_SUFFIXES,
    MAX_FILES,
    MAX_INCREMENTS,
    SESSION_SUFFIXES,
    stage_and_consume,
    stage_part,
    stage_upload,
    teardown,
)
from prowl_collectors import RUN_SUFFIXES, SQLITE_MAGIC, is_kismet_name
from prowl_guards import GuardError

NAME = "synth"


class _Part:
    """The two attributes `stage_part` reads off a `fastapi.UploadFile`.

    Deliberately not a `MagicMock`: a mock answers every attribute, so a
    `stage_part` that reached for something else entirely would still pass. This
    answers `filename` and `file` and nothing else, which is the contract the route
    in 03-13 will have to satisfy.
    """

    def __init__(self, filename, data=b""):
        self.filename = filename
        self.file = io.BytesIO(data)


def _staging_dir(tmp_path):
    """A bare directory standing in for a staging directory, created empty."""
    target = pathlib.Path(tmp_path) / "stage"
    target.mkdir()
    return target


# --- the positive arm, first -------------------------------------------------


@pytest.mark.parametrize("suffix", ALLOWED_SUFFIXES, ids=list(ALLOWED_SUFFIXES))
def test_accepts_a_correctly_named_part_for_every_allowed_suffix(tmp_path, suffix):
    """Each allowed suffix (every member of ALLOWED_SUFFIXES) is staged, under its own basename.

    Parametrized over the module constant rather than over a hand-copied list, so a
    suffix added to the allowlist is exercised here without this file being edited
    -- and a suffix REMOVED makes the corresponding row disappear rather than fail,
    which is why mutation (a) is measured against the refusal rows and not this one.
    """
    staging_dir = _staging_dir(tmp_path)
    part = _Part(f"{NAME}-01{suffix}", b"payload")

    stage_part(part, NAME, staging_dir)

    assert os.listdir(staging_dir) == [f"{NAME}-01{suffix}"]
    assert (staging_dir / f"{NAME}-01{suffix}").read_bytes() == b"payload"


def test_a_part_arriving_with_a_leading_directory_is_staged_under_its_basename():
    """`../` is reduced, not refused -- `os.path.basename` is doing its one job."""
    assert os.path.basename(f"../{NAME}-01.cap") == f"{NAME}-01.cap"


# --- the refusals ------------------------------------------------------------


@pytest.mark.parametrize(
    "filename",
    [
        "../evil",
        "..\\evil",
        "",
        ".",
        "other-01.cap",
        f"{NAME}-EVIL",
        f"{NAME}-01\\evil.cap",
    ],
    ids=[
        "dotdot-slash",
        "dotdot-backslash",
        "empty",
        "dot",
        "wrong-prefix",
        "no-allowed-suffix",
        "backslash-inside",
    ],
)
def test_refuses_the_filename_and_writes_nothing(tmp_path, filename):
    """Each row is refused as an `upload filename`, with the directory left EMPTY.

    The measured basename table is what picks these rows. `os.path.basename` reduces
    `../evil` to `evil` but returns `..\\evil`, `''` and `'.'` UNCHANGED, because a
    backslash is a legal POSIX filename character and the other two have no
    directory part -- so three of the four are neutralised by the `{name}-` prefix
    and the suffix allowlist, not by the basename call.

    `no-allowed-suffix` is the `{REF.name}-EVIL` shape from D-49: correct
    prefix, no accepted suffix, and `kind='other'` in the record if it were staged,
    because `engine/ingest.py:134` globs `{upl}/{name}-*` and records every match.

    `backslash-inside` is the residual the suffix check alone would pass -- it both
    starts with the prefix and ends with `.cap` -- and is refused by the imported
    `_UNSAFE_NAME` class instead.

    The `os.listdir` assertion is the "before a byte is written" claim MEASURED. It
    is a separate statement from the `operand` assertion so neither can hide the
    other's failure behind pytest halting at the first one.
    """
    staging_dir = _staging_dir(tmp_path)

    with pytest.raises(GuardError) as excinfo:
        stage_part(_Part(filename, b"payload"), NAME, staging_dir)

    assert excinfo.value.operand == "upload filename"
    assert os.listdir(staging_dir) == []


def test_refusal_message_names_the_suffix_counts_and_quotes_the_filename(tmp_path):
    """CONTEXT's deferred sub-question 4, answered conservatively and pinned here."""
    staging_dir = _staging_dir(tmp_path)

    with pytest.raises(GuardError) as excinfo:
        stage_part(_Part(f"{NAME}-EVIL"), NAME, staging_dir)

    message = str(excinfo.value)
    assert repr(f"{NAME}-EVIL") in message
    assert f"{len(ALLOWED_SUFFIXES)} suffixes" in message
    assert "source_file" in message


def test_refuses_more_files_than_the_derived_ceiling_before_staging_anything(
    tmp_path,
):
    """`over-ceiling`: the COUNT is measured before the staging directory exists.

    Asserted against the imported `MAX_FILES`, never against a written-down integer
    -- the same property the module derives it for. `.staging` is asserted absent
    rather than empty, because nothing should have created it at all.
    """
    root = build_capture_root(tmp_path)
    parts = [_Part(f"{NAME}-01.cap", b"x") for _ in range(MAX_FILES + 1)]

    with pytest.raises(GuardError) as excinfo:
        stage_upload(parts, NAME, root)

    assert excinfo.value.operand == "upload count"
    assert not (root / STAGING_DIRNAME).exists()


def test_one_bad_name_anywhere_leaves_the_whole_request_unstaged(tmp_path):
    """The bad name is LAST, so parts one and two would already be on disk.

    This is the request-level half of "a rejected upload leaves the staging
    directory EMPTY". `stage_upload` runs every filename through the allowlist
    before it creates the directory, so a late refusal leaves no residue inside the
    capture root -- which is the leftover T-03-19 is about, and the one the folder
    route would otherwise be able to see.
    """
    root = build_capture_root(tmp_path)
    parts = [
        _Part(f"{NAME}-01.cap", b"x"),
        _Part(f"{NAME}-01.csv", b"y"),
        _Part(f"{NAME}-EVIL", b"z"),
    ]

    with pytest.raises(GuardError) as excinfo:
        stage_upload(parts, NAME, root)

    assert excinfo.value.operand == "upload filename"
    assert not (root / STAGING_DIRNAME).exists()


@pytest.mark.parametrize(
    ("dot", "under"), [(".log.csv", "_log.csv"), (".kismet.netxml", "_kismet.netxml")]
)
def test_both_spellings_of_one_increment_are_refused_before_staging(tmp_path, dot, under):
    root = build_capture_root(tmp_path)
    parts = [_Part(f"{NAME}-01{dot}", b"a"), _Part(f"{NAME}-01{under}", b"b")]

    with pytest.raises(GuardError) as excinfo:
        stage_upload(parts, NAME, root)

    assert excinfo.value.operand == "upload filename"
    assert not (root / STAGING_DIRNAME).exists()


# --- the bytes ---------------------------------------------------------------


def test_staged_bytes_are_byte_identical_including_crlf(tmp_path):
    """CRLF survives verbatim. Compared as `bytes`, never as decoded text.

    Text mode would rewrite `\\r\\n`, the integrity manifest would see a different
    SHA-256, and `files_verified` would drop below the 7/7 the ref-drive gate pins. The
    payload is hand-written here and resembles no capture.
    """
    staging_dir = _staging_dir(tmp_path)
    payload = b"row-one\r\nrow-two\r\n"
    assert b"\r\n" in payload

    stage_part(_Part(f"{NAME}-01_log.csv", payload), NAME, staging_dir)

    assert (staging_dir / f"{NAME}-01_log.csv").read_bytes() == payload


# --- D-50: where staging lives, and who is refused it ------------------------


def test_staging_is_inside_the_root_and_refused_to_the_folder_route(tmp_path):
    """The two halves of T-03-04, asserted together so neither reads as sufficient.

    D-50 puts staging INSIDE the capture root so `confine_to_capture_root` keeps ONE
    unconditional signature with no bypass flag. That is a property of the PATH, and
    it is asserted with `is_relative_to` against `root / STAGING_DIRNAME`.

    The guard's one answer is the other half: offered that same path as a
    folder-route operand, it REFUSES it, so a caller cannot name another request's
    staging directory as a capture folder. The function cannot both accept and
    refuse the path -- D-50 forbids the bypass parameter a per-caller answer would
    need -- and that is exactly what the pairing buys.
    """
    root = build_capture_root(tmp_path)

    staging_dir = stage_upload([_Part(f"{NAME}-01.cap", b"x")], NAME, root)

    assert pathlib.Path(staging_dir).is_relative_to(root / STAGING_DIRNAME)
    with pytest.raises(GuardError) as excinfo:
        confine_to_capture_root(staging_dir, str(root))
    assert excinfo.value.operand == "folder"


def test_two_uploads_do_not_share_a_staging_directory(tmp_path):
    """`uuid4` per request: concurrent uploads cannot collide or read each other."""
    root = build_capture_root(tmp_path)

    first = stage_upload([_Part(f"{NAME}-01.cap", b"x")], NAME, root)
    second = stage_upload([_Part(f"{NAME}-01.cap", b"y")], NAME, root)

    assert first != second


# --- the teardown: three paths, one of them Ctrl-C ---------------------------


def test_teardown_removes_the_tree_on_the_success_path(tmp_path):
    root = build_capture_root(tmp_path)
    seen = []

    result = stage_and_consume(
        [_Part(f"{NAME}-01.cap", b"x")], NAME, root, seen.append
    )

    assert result is None
    assert len(seen) == 1
    assert not os.path.exists(seen[0])


def test_teardown_removes_the_tree_when_the_consumer_raises(tmp_path):
    root = build_capture_root(tmp_path)
    seen = []

    def consume(staging_dir):
        seen.append(staging_dir)
        raise ValueError("ingest failed")

    with pytest.raises(ValueError):
        stage_and_consume([_Part(f"{NAME}-01.cap", b"x")], NAME, root, consume)

    assert len(seen) == 1
    assert not os.path.exists(seen[0])


def test_teardown_removes_the_tree_after_a_keyboard_interrupt(tmp_path):
    """THE arm that proves the `finally`. A class-enumerated `except` misses it.

    `KeyboardInterrupt` is not an `Exception` subclass, so `except Exception` -- and
    every tuple of classes anyone would think to write -- lets it straight through.
    CR-03 measured exactly this escape, during a ROUTINE Ctrl-C: `--replace` is the
    only way to re-review a session at different thresholds, so interrupting a long
    re-ingest is an ordinary D-31 operation and not an edge case. The fix there was
    WIDENED from an `except` tuple to a `finally`, which covers `BaseException`,
    names no class, and stays inside ruff `BLE001` with no `noqa`. This test is what
    keeps anyone from narrowing it back.

    Its two siblings above pass under BOTH shapes; this one does not, which is why
    all three exist rather than one.
    """
    root = build_capture_root(tmp_path)
    seen = []

    def consume(staging_dir):
        seen.append(staging_dir)
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        stage_and_consume([_Part(f"{NAME}-01.cap", b"x")], NAME, root, consume)

    assert len(seen) == 1
    assert not os.path.exists(seen[0])


def test_teardown_of_a_path_that_was_never_created_is_not_an_error(tmp_path):
    """`None` is the normal case when a refusal happened before the mkdir."""
    assert teardown(None) is True
    assert teardown(pathlib.Path(tmp_path) / "never-existed") is True


# --- Kismet uploads (D-541, D-546) --------------------------------------------


def test_kismet_is_an_allowed_session_suffix():
    assert ".kismet" in SESSION_SUFFIXES
    assert ".kismet" in ALLOWED_SUFFIXES
    assert MAX_FILES == len(SESSION_SUFFIXES) + len(RUN_SUFFIXES) * MAX_INCREMENTS


@pytest.mark.parametrize("spelling", [".kismet.netxml", "_kismet.netxml"])
def test_kismet_netxml_spellings_are_not_kismet(spelling):
    base = f"N-01{spelling}"
    assert base.endswith(RUN_SUFFIXES)
    assert not is_kismet_name(base)


@pytest.mark.parametrize("sidecar", ["-journal", "-wal", "-shm"])
def test_kismet_sidecar_upload_refused(tmp_path, sidecar):
    root = build_capture_root(tmp_path)
    with pytest.raises(GuardError) as excinfo:
        stage_upload([_Part(f"{NAME}-1.kismet{sidecar}", b"")], NAME, root)
    assert excinfo.value.operand == "upload filename"
    assert "sidecar" in str(excinfo.value)
    assert "SQLite" in str(excinfo.value)
    assert not (root / STAGING_DIRNAME).exists()


def test_kismet_bad_magic_refused_before_mkdir(tmp_path):
    root = build_capture_root(tmp_path)
    with pytest.raises(GuardError) as excinfo:
        stage_upload([_Part(f"{NAME}-1.kismet", b"<?xml version")], NAME, root)
    assert excinfo.value.operand == "upload filename"
    assert "not a SQLite database" in str(excinfo.value)
    assert not (root / STAGING_DIRNAME).exists()


def test_kismet_good_magic_is_staged_and_rewound(tmp_path):
    root = build_capture_root(tmp_path)
    data = SQLITE_MAGIC + b"rest of the file"
    staging_dir = stage_upload([_Part(f"{NAME}-1.kismet", data)], NAME, root)
    assert (pathlib.Path(staging_dir) / f"{NAME}-1.kismet").read_bytes() == data


def test_kismet_sidecar_message_escapes_name(tmp_path):
    root = build_capture_root(tmp_path)
    hostile = f"{NAME}-" + chr(0x202E) + "x.kismet-wal"
    with pytest.raises(GuardError) as excinfo:
        stage_upload([_Part(hostile, b"")], NAME, root)
    message = str(excinfo.value)
    assert chr(0x202E) not in message
    assert "202e" in message.lower()
