"""The public export's path set and refusals, on a throwaway repository (D-714, PUB-01).

**Why this module exists.** ``scripts/export_public.py`` decides what crosses from this
private repository to the public one. Its contract is pinned here on a throwaway repository
whose one commit carries every excluded shape next to the files that must ship, so a
regression names the shape that leaked.

Every planted path (the throwaway repository, its excluded plants and the destination) is
built from ``tmp_path``, never from this repository: the split census (D-783) treats a
tmp-rooted path as a plant by definition. A planted relative name is only ever joined onto a
tmp-rooted path.
"""

import importlib.util
import os
import stat
import subprocess
import zlib

import pytest
from conftest import REPO
from test_design_mockups import _dirty_png, _png
from test_publish_scan import WORD, _invented, _stray_mac, publish_scan

#: Committed in the throwaway repository and absent from the export (D-714).
EXCLUDED = (
    ".planning/STATE.md",
    ".claude/CLAUDE.md",
    "PROWL-BUILD-SPEC.md",
    "tests/real/test_private.py",
    "fixtures/drive/a.cap",
    "captures/b.csv",
    "a.db",
    "a.db-wal",
    "sub/x.prowl-bak-1",
    "demo-session/s/meta.json",
    "build/app/Info.plist",
    "pkg.egg-info/PKG-INFO",
    "backend/__pycache__/m.cpython-314.pyc",
)

#: Committed in the throwaway repository and exported unchanged.
KEPT = (
    "README.md",
    "tests/test_a.py",
    "docs/design/mockups/m.png",
    "docs/design/fonts/f/OFL.txt",
    "scripts/run.sh",
    "scripts/build_tool.py",
)

_IDENTITY = (
    "-c",
    "user.name=export-test",
    "-c",
    "user.email=export-test@invalid",
    "-c",
    "commit.gpgsign=false",
)


def _clean_env():
    """``os.environ`` without the variables a launching git hook sets."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["LC_ALL"] = "C"
    return env


def _git(repo, *args):
    return subprocess.run(
        ["git", *_IDENTITY, "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env=_clean_env(),
    ).stdout


def _plant(repo, rel, data=b"x\n"):
    path = repo.joinpath(*rel.split("/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.fixture(scope="module")
def export():
    """``scripts/export_public.py`` loaded by path (``scripts/`` is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "export_public", REPO / "scripts" / "export_public.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def source(tmp_path):
    """A throwaway repository whose one commit holds every EXCLUDED and KEPT path."""
    repo = tmp_path / "src"
    repo.mkdir()
    _git(repo, "init", "-q")
    for rel in EXCLUDED + KEPT:
        _plant(repo, rel, f"planted {rel}\n".encode())
    run = repo / "scripts" / "run.sh"
    run.chmod(run.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    _git(repo, "add", "-f", "--", *EXCLUDED, *KEPT)
    _git(repo, "commit", "-q", "-m", "planted")
    return repo


def _tree(root):
    return sorted(
        p.relative_to(root).as_posix() for p in root.rglob("*") if not p.is_dir()
    )


def test_export_holds_exactly_the_kept_files(export, source, tmp_path):
    dest = tmp_path / "out"
    names = export.export_tree(source, dest)
    assert names == sorted(KEPT)
    assert _tree(dest) == sorted(KEPT)
    assert (dest / "README.md").read_bytes() == b"planted README.md\n"


def test_an_untracked_file_never_ships(export, source, tmp_path):
    _plant(source, "untracked.txt")
    _plant(source, "docs/notes-untracked.md")
    dest = tmp_path / "out"
    export.export_tree(source, dest)  # untracked files alone do not refuse
    assert _tree(dest) == sorted(KEPT)


def test_a_modified_tracked_file_is_refused(export, source, tmp_path):
    (source / "README.md").write_bytes(b"edited\n")
    dest = tmp_path / "out"
    with pytest.raises(SystemExit, match="dirty"):
        export.export_tree(source, dest)
    assert not dest.exists()


def test_a_staged_tracked_change_is_refused(export, source, tmp_path):
    (source / "tests" / "test_a.py").write_bytes(b"edited\n")
    _git(source, "add", "--", "tests/test_a.py")
    with pytest.raises(SystemExit, match="dirty"):
        export.export_tree(source, tmp_path / "out")


def test_a_destination_inside_the_repository_is_refused(export, source):
    for dest in (source / "out", source / "docs" / "out", source):
        with pytest.raises(SystemExit, match="inside the repository"):
            export.export_tree(source, dest)
    assert not (source / "out").exists()


def test_a_destination_reached_through_a_symlink_is_refused(export, source, tmp_path):
    link = tmp_path / "link"
    link.symlink_to(source, target_is_directory=True)
    with pytest.raises(SystemExit, match="inside the repository"):
        export.export_tree(source, link / "out")


def test_a_non_empty_destination_is_refused(export, source, tmp_path):
    dest = tmp_path / "out"
    _plant(dest, "already-here.txt")
    with pytest.raises(SystemExit, match="not empty"):
        export.export_tree(source, dest)


def test_an_empty_existing_destination_is_used(export, source, tmp_path):
    dest = tmp_path / "out"
    dest.mkdir()
    assert export.export_tree(source, dest) == sorted(KEPT)


def test_list_equals_the_exported_path_set_and_writes_nothing(export, source, tmp_path):
    before = _tree(tmp_path)
    listed = export.list_paths(source)
    assert _tree(tmp_path) == before
    dest = tmp_path / "out"
    assert export.export_tree(source, dest) == listed
    assert _tree(dest) == listed


def test_the_exec_bit_survives(export, source, tmp_path):
    dest = tmp_path / "out"
    export.export_tree(source, dest)
    assert os.access(dest / "scripts" / "run.sh", os.X_OK)
    assert not os.access(dest / "scripts" / "build_tool.py", os.X_OK)


def test_is_excluded_names_every_planted_shape(export):
    assert [rel for rel in EXCLUDED if not export.is_excluded(rel)] == []
    assert [rel for rel in KEPT if export.is_excluded(rel)] == []


def test_this_repository_lists_no_excluded_path(export):
    listed = export.list_paths(REPO)
    assert len(listed) > 100
    assert [n for n in listed if export.is_excluded(n)] == []
    tops = {n.split("/", 1)[0] for n in listed}
    assert not tops & {".planning", ".claude", "PROWL-BUILD-SPEC.md"}


# --- the publish scan over an export (plan 30-29, D-713, D-779, 29 D-734) --------------
#
# The PNG arm's unit controls, then one planted tracked hit per arm in a throwaway source
# repository, exported and scanned. Every value is built at run time; the PNGs are built
# with the mockup census's own helpers.

_NOREPLY = ("-c", "user.name=scan-test", "-c", "user.email=1+scan-test@users.noreply.github.com")


def _entries():
    return [publish_scan.Entry(WORD, "place", "insensitive")]


def _png_hits(data, essids=frozenset()):
    families = publish_scan.generator().FAMILIES
    return publish_scan.png_hits("p.png", data, _entries(), families, lambda: essids)


def _with_trns(payload):
    """A minimal PNG whose allowed tRNS chunk carries ``payload``."""
    return _png([
        (b"IHDR", bytes([0, 0, 0, 1, 0, 0, 0, 1, 8, 0, 0, 0, 0])),
        (b"tRNS", payload),
        (b"IDAT", zlib.compress(b"\x00\x7f")),
        (b"IEND", b""),
    ])


def test_png_arm_a_clean_png_has_no_hit():
    assert _png_hits(_png()) == []


def test_png_arm_a_planted_text_chunk_is_outside_the_allowlist():
    assert _png_hits(_dirty_png()) == ["p.png:tEXt", "p.png:tIME"]


def test_png_arm_a_wrong_length_colour_chunk_and_junk_are_hits():
    assert _png_hits(_png([(b"IHDR", bytes(13)), (b"gAMA", bytes(5)), (b"IEND", b"")])) == [
        "p.png:gAMA"
    ]
    assert _png_hits(b"junk") == ["p.png:invalid"]


def test_png_arm_byte_scans_allowed_payloads():
    mac = _stray_mac(":")
    # Each run is also declared an invented ESSID, so only the arm under test can fire.
    assert _png_hits(_with_trns(mac.encode()), {mac}) == ["p.png:tRNS"]
    assert _png_hits(_with_trns(WORD.encode()), {WORD}) == ["p.png:tRNS"]
    named = _invented(5).capitalize() + "Net"
    assert _png_hits(_with_trns(named.encode())) == ["p.png:tRNS"]
    assert _png_hits(_with_trns(named.encode()), {named}) == []
    assert _png_hits(_with_trns(bytes(range(8)))) == []  # no printable run


def _source(tmp_path, plants, identity=_NOREPLY):
    """A throwaway repository holding clean files plus ``plants``, one commit."""
    repo = tmp_path / "src"
    repo.mkdir()
    _git(repo, "init", "-q")
    files = {"README.md": b"clean\n", "docs/a.png": _png(), "scripts/x.py": b"x = 1\n"}
    files.update(plants)
    for rel, data in files.items():
        _plant(repo, rel, data)
    subprocess.run(
        ["git", *identity, "-C", str(repo), "add", "-f", "--", *files],
        check=True, capture_output=True, env=_clean_env(),
    )
    subprocess.run(
        ["git", *identity, "-c", "commit.gpgsign=false", "-C", str(repo), "commit", "-q",
         "-m", "planted"],
        check=True, capture_output=True, env=_clean_env(),
    )
    return repo


def _exported(export, tmp_path, plants, identity=_NOREPLY):
    repo = _source(tmp_path, plants, identity)
    dest = tmp_path / "out"
    export.export_tree(repo, dest)
    return repo, dest


def test_scan_of_a_clean_export_is_empty(export, tmp_path):
    repo, dest = _exported(export, tmp_path, {})
    assert publish_scan.scan_export(dest, _entries(), repo_for_commit=repo) == {}


@pytest.mark.parametrize(
    ("arm", "rel", "data"),
    [
        ("deny", "docs/notes.md", lambda: f"one {WORD}\n".encode()),
        ("mac", "docs/notes.md", lambda: f"one {_stray_mac(':')}\n".encode()),
        ("coordinate", "docs/notes.md", lambda: f"at {1 / 3:.4f}, {-1 / 7:.4f}\n".encode()),
        ("png", "docs/b.png", _dirty_png),
        ("path", "x.kismet", lambda: b"x\n"),
    ],
)
def test_one_planted_hit_reports_exactly_its_arm(export, tmp_path, arm, rel, data):
    repo, dest = _exported(export, tmp_path, {rel: data()})
    got = publish_scan.scan_export(dest, _entries(), repo_for_commit=repo)
    assert set(got) == {arm}


def test_a_personal_commit_identity_reports_exactly_the_commit_arm(export, tmp_path):
    repo, dest = _exported(export, tmp_path, {}, identity=_IDENTITY)
    got = publish_scan.scan_export(dest, _entries(), repo_for_commit=repo)
    assert set(got) == {"commit"}


def test_every_shipped_png_of_this_repository_passes_the_png_arm(export):
    """Every PNG in this repository's shipped set (29 D-734), with no deny-list."""
    pngs = [n for n in export.list_paths(REPO) if n.lower().endswith(".png")]
    assert len(pngs) >= 15
    stats = {}
    got = publish_scan._scan(REPO, pngs, [], None, stats)
    assert got == {}
    assert stats == {"files": len(pngs), "pngs": len(pngs)}


def test_this_repository_shipped_set_passes_every_public_arm(export):
    """The whole shipped set of this repository, with no deny-list (the public arms only)."""
    listed = export.list_paths(REPO)
    stats = {}
    assert publish_scan._scan(REPO, listed, [], None, stats) == {}
    assert stats["files"] == len(listed)


# --- publish: the public clone's next commit (plan 30-30, D-714, D-718, D-790) ----------
#
# A throwaway source repository, a synthetic deny-list and an invented noreply identity are
# passed in; ``gh`` is never called. Every planted path roots in ``tmp_path``.

_PUBLIC = ("0xD1g5", "1+0xD1g5@users.noreply.github.com")

_PUB_FILES = {
    "README.md": b"clean\n",
    "docs/a.md": b"alpha\n",
    "docs/b.md": b"beta\n",
    "scripts/x.py": b"x = 1\n",
}


def _pub_source(tmp_path, files=None):
    """A throwaway source with one commit and an empty capture folder (runtime entries)."""
    repo = tmp_path / "src"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "fixtures").mkdir()
    files = dict(_PUB_FILES if files is None else files)
    for rel, data in files.items():
        _plant(repo, rel, data)
    _git(repo, "add", "-f", "--", *files)
    _git(repo, "commit", "-q", "-m", "planted")
    return repo


def _denylist(tmp_path):
    path = tmp_path / "deny.toml"
    path.write_text(
        f'[[entry]]\nvalue = "{WORD}"\nkind = "place"\ncase = "insensitive"\n',
        encoding="utf-8",
    )
    return path


def _publish(export, repo, clone, deny, identity=_PUBLIC, **kw):
    kw.setdefault("install_hooks", False)
    return export.publish(repo, clone, identity, deny, **kw)


def _out(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
        env=_clean_env(),
    ).stdout


def _count(clone):
    return int(_out(clone, "rev-list", "--count", "HEAD"))


def _tracked(clone):
    return sorted(_out(clone, "ls-tree", "-r", "--name-only", "HEAD").splitlines())


def _commit_source(repo, edits=(), deletes=()):
    for rel, data in edits:
        _plant(repo, rel, data)
    if deletes:
        _git(repo, "rm", "-q", "--", *deletes)
    if edits:
        _git(repo, "add", "-f", "--", *(rel for rel, _ in edits))
    _git(repo, "commit", "-q", "-m", "change")


def test_publish_makes_one_commit_with_the_noreply_identity(export, tmp_path):
    repo = _pub_source(tmp_path)
    before = _out(repo, "config", "--local", "--list")
    clone = tmp_path / "public"
    sha = _publish(export, repo, clone, _denylist(tmp_path))
    assert _out(clone, "rev-parse", "HEAD").strip() == sha
    assert _count(clone) == 1
    assert _out(clone, "symbolic-ref", "--short", "HEAD").strip() == "main"
    assert _tracked(clone) == export.list_paths(repo) == sorted(_PUB_FILES)
    ident = _out(clone, "log", "-1", "--format=%an|%ae|%cn|%ce").strip()
    assert ident == "|".join(_PUBLIC * 2)
    assert _out(clone, "config", "--local", "user.email").strip() == _PUBLIC[1]
    assert _out(repo, "config", "--local", "--list") == before


def test_a_re_export_adds_exactly_one_commit_and_propagates_deletions(export, tmp_path):
    repo = _pub_source(tmp_path)
    clone = tmp_path / "public"
    deny = _denylist(tmp_path)
    first = _publish(export, repo, clone, deny)
    _commit_source(repo, edits=[("docs/a.md", b"alpha two\n"), ("docs/c.md", b"gamma\n")],
                   deletes=["docs/b.md"])
    second = _publish(export, repo, clone, deny)
    assert second != first
    assert _count(clone) == 2
    assert _out(clone, "rev-parse", "HEAD~1").strip() == first
    assert _tracked(clone) == export.list_paths(repo)
    assert "docs/b.md" not in _tracked(clone)
    assert not (clone / "docs" / "b.md").exists()
    assert (clone / "docs" / "a.md").read_bytes() == b"alpha two\n"


def test_a_re_export_with_nothing_changed_makes_no_commit(export, tmp_path):
    repo = _pub_source(tmp_path)
    clone = tmp_path / "public"
    deny = _denylist(tmp_path)
    first = _publish(export, repo, clone, deny)
    assert _publish(export, repo, clone, deny) == first
    assert _count(clone) == 1


def test_untracked_clone_artefacts_with_hits_never_ship(export, tmp_path, capsys):
    """Blocker 4 / D-714: setup and test leftovers in the clone are never staged or scanned."""
    repo = _pub_source(tmp_path)
    clone = tmp_path / "public"
    deny = _denylist(tmp_path)
    _publish(export, repo, clone, deny)
    bad = f"{WORD} {_stray_mac(':')}\n".encode()
    planted = (".venv/marker", "x.db", "frontend/node_modules/m.js", "notes.txt")
    for rel in planted:
        _plant(clone, rel, bad)
    _commit_source(repo, edits=[("docs/a.md", b"alpha two\n")])
    _publish(export, repo, clone, deny)
    assert _count(clone) == 2
    assert [rel for rel in planted if rel in _tracked(clone)] == []
    assert _tracked(clone) == export.list_paths(repo)
    assert all((clone / rel).exists() for rel in planted)
    code = publish_scan.main([str(clone), "--denylist", str(deny), "--runtime-repo", str(repo)])
    out = capsys.readouterr().out
    assert code == 0, out
    assert f"files scanned: {len(export.list_paths(repo))}" in out


@pytest.mark.parametrize("existing", [False, True])
def test_a_scan_hit_blocks_the_commit(export, tmp_path, existing):
    repo = _pub_source(tmp_path)
    clone = tmp_path / "public"
    deny = _denylist(tmp_path)
    head = _publish(export, repo, clone, deny) if existing else None
    _commit_source(repo, edits=[("docs/a.md", f"one {WORD}\n".encode())])
    with pytest.raises(SystemExit, match="deny 1"):
        _publish(export, repo, clone, deny)
    if existing:
        assert _out(clone, "rev-parse", "HEAD").strip() == head
        assert _count(clone) == 1
        assert _out(clone, "status", "--porcelain", "--untracked-files=no") == ""
        assert (clone / "docs" / "a.md").read_bytes() == b"alpha\n"
    else:
        assert not clone.exists()


@pytest.mark.parametrize(
    "identity",
    [
        ("someone", _PUBLIC[1]),
        (_PUBLIC[0], "1+0xD1g5@example.invalid"),
        (_PUBLIC[0], "users.noreply.github.com"),
    ],
)
def test_any_other_identity_is_refused(export, tmp_path, identity):
    repo = _pub_source(tmp_path)
    clone = tmp_path / "public"
    with pytest.raises(SystemExit, match="public commit"):
        _publish(export, repo, clone, _denylist(tmp_path), identity=identity)
    assert not clone.exists()


def test_a_missing_denylist_refuses_before_anything_is_written(export, tmp_path):
    repo = _pub_source(tmp_path)
    clone = tmp_path / "public"
    with pytest.raises(FileNotFoundError):
        _publish(export, repo, clone, tmp_path / "absent.toml")
    assert not clone.exists()


def test_a_staged_set_that_is_not_the_export_is_refused(export, tmp_path):
    """The ls-files == export assertion: an extra staged path refuses the commit."""
    clone = tmp_path / "public"
    clone.mkdir()
    _git(clone, "init", "-q", "-b", "main")
    _plant(clone, "a.txt")
    _plant(clone, "extra.txt")
    _git(clone, "add", "--", "extra.txt")
    with pytest.raises(SystemExit, match="staged set differs"):
        export._stage(clone, ["a.txt"], existing=False)
    assert export._head(clone) is None


def test_a_dirty_or_foreign_clone_directory_is_refused(export, tmp_path):
    repo = _pub_source(tmp_path)
    deny = _denylist(tmp_path)
    plain = tmp_path / "plain"
    _plant(plain, "a.txt")
    with pytest.raises(SystemExit, match="not a git repository"):
        _publish(export, repo, plain, deny)
    clone = tmp_path / "public"
    head = _publish(export, repo, clone, deny)
    (clone / "README.md").write_bytes(b"edited\n")
    with pytest.raises(SystemExit, match="uncommitted tracked changes"):
        _publish(export, repo, clone, deny)
    assert _out(clone, "rev-parse", "HEAD").strip() == head


def test_publish_installs_the_exported_pre_push_hook(export, tmp_path):
    files = dict(_PUB_FILES)
    files["Makefile"] = (REPO / "Makefile").read_bytes()
    files["scripts/hooks/pre-push"] = b"#!/bin/sh\nexit 0\n"
    repo = _pub_source(tmp_path, files)
    clone = tmp_path / "public"
    _publish(export, repo, clone, _denylist(tmp_path), install_hooks=True)
    hook = clone / ".git" / "hooks" / "pre-push"
    assert hook.read_bytes() == files["scripts/hooks/pre-push"]
    assert os.access(hook, os.X_OK)
