"""Dot-named per-increment files (UAT gap 11): the engine must see underscore names.

The frozen engine reads sightings only from ``{rk}_log.csv`` while staging and the
integrity map accept both spellings. These tests pin ``cli.check_increment_spellings``
and ``cli.engine_view``, and the three-route regression: the reference session with
its per-increment files dot-named gives the same figures as the underscore spelling.

The dot-named copy is always built under ``tmp_path``; ``fixtures/`` is never touched.
"""

import os
import pathlib
import tempfile

import pytest

import cli
from prowl_guards import GuardError

NAME = "unit-sess"


def _touch(folder, *names):
    for n in names:
        (pathlib.Path(folder) / n).write_bytes(b"x")


# --- helpers ----------------------------------------------------------------


def test_underscore_folder_reports_no_dot_names_and_creates_no_view(tmp_path, monkeypatch):
    _touch(tmp_path, f"{NAME}-01_log.csv", f"{NAME}-01_kismet.netxml", f"{NAME}-01.cap")
    assert cli.check_increment_spellings(str(tmp_path), NAME) == []
    calls = []
    monkeypatch.setattr(tempfile, "mkdtemp", lambda *a, **k: calls.append(1))
    with cli.engine_view(str(tmp_path), NAME) as view:
        assert view == str(tmp_path)
    assert calls == []


def test_dot_names_are_reported(tmp_path):
    _touch(tmp_path, f"{NAME}-01.log.csv", f"{NAME}-01.kismet.netxml")
    assert cli.check_increment_spellings(str(tmp_path), NAME) == [
        f"{NAME}-01.kismet.netxml",
        f"{NAME}-01.log.csv",
    ]


@pytest.mark.parametrize(
    ("dot", "under"), [(".log.csv", "_log.csv"), (".kismet.netxml", "_kismet.netxml")]
)
def test_both_spellings_of_one_increment_is_refused(tmp_path, dot, under):
    _touch(tmp_path, f"{NAME}-01{dot}", f"{NAME}-01{under}")
    with pytest.raises(GuardError) as exc:
        cli.check_increment_spellings(str(tmp_path), NAME)
    assert exc.value.operand == "session files"
    assert f"{NAME}-01" in str(exc.value)
    assert "carries both" in str(exc.value)


def test_view_links_renamed_entries_and_is_removed(tmp_path):
    _touch(tmp_path, f"{NAME}-01.log.csv", f"{NAME}-01.kismet.netxml", f"{NAME}-01.cap")
    _touch(tmp_path, f"{NAME}-20260912-090000.meta", "other-01.cap")
    with cli.engine_view(str(tmp_path), NAME) as view:
        assert view != str(tmp_path)
        seen = sorted(os.listdir(view))
        assert seen == [
            f"{NAME}-01.cap",
            f"{NAME}-01_kismet.netxml",
            f"{NAME}-01_log.csv",
            f"{NAME}-20260912-090000.meta",
        ]
        assert all(os.path.islink(os.path.join(view, n)) for n in seen)
    assert not os.path.exists(view)


def test_view_is_removed_when_the_body_raises(tmp_path):
    _touch(tmp_path, f"{NAME}-01.log.csv")
    holder = []
    with pytest.raises(RuntimeError), cli.engine_view(str(tmp_path), NAME) as view:
        holder.append(view)
        raise RuntimeError("boom")
    assert not os.path.exists(holder[0])


# --- routes -----------------------------------------------------------------


# --- silent zero ------------------------------------------------------------


# --- CR-01: the view is built before any --replace delete ---------------------


# --- CR-02: backfill-beacons reads the same view the ingest used ------------------
