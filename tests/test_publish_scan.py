"""The deny-list matcher in ``scripts/publish_scan.py`` (D-713, D-817, W9).

Every needle here is invented and built at run time from a seeded generator. Every planted
file lives under ``tmp_path``. No real value is read or written: the real list is the
gitignored ``publish_denylist.local.toml``, and only the private census
(``tests/real/test_place_name_census.py``) loads it.
"""

import importlib.util
import os
import random
import re
import socket
import subprocess
import sys

import pytest
from conftest import REPO


def _load():
    """``scripts/publish_scan.py``, loaded by path once (``scripts/`` is not a package)."""
    mod = sys.modules.get("publish_scan")
    if mod is None:
        spec = importlib.util.spec_from_file_location(
            "publish_scan", REPO / "scripts" / "publish_scan.py"
        )
        mod = importlib.util.module_from_spec(spec)
        sys.modules["publish_scan"] = mod
        spec.loader.exec_module(mod)
    return mod


publish_scan = _load()
Entry = publish_scan.Entry


def _invented(seed, n=7):
    """An invented lower-case word, built at run time."""
    rng = random.Random(seed)
    return "".join(rng.choice("bcdfghjklmnpqrstvwxz") for _ in range(n))


WORD = _invented(1)
TITLE = WORD.capitalize()


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def _toml(entries):
    out = []
    for e in entries:
        out.append("[[entry]]")
        for k, v in e.items():
            out.append(f"{k} = {str(v).lower() if isinstance(v, bool) else repr(v)}")
        out.append("")
    return "\n".join(out).replace("'", '"')


# --- load_denylist ---------------------------------------------------------------------


def test_load_a_valid_list_gives_its_entries_in_order(tmp_path):
    path = _write(tmp_path / "d.toml", _toml([
        {"value": WORD, "kind": "place", "case": "insensitive"},
        {"value": TITLE + " Guest", "kind": "essid", "word": False},
    ]))
    got = publish_scan.load_denylist(path)
    assert got == [
        Entry(WORD, "place", "insensitive", True),
        Entry(TITLE + " Guest", "essid", "sensitive", False),
    ]


def test_a_missing_list_raises_and_never_reads_as_empty(tmp_path):
    with pytest.raises(publish_scan.DenylistMissing):
        publish_scan.load_denylist(tmp_path / "absent.toml")


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "nowhere"},
        {"case": "sometimes"},
        {"value": ""},
        {"value": "   "},
        {"word": "yes"},
    ],
)
def test_a_malformed_entry_names_its_index_and_never_its_value(tmp_path, bad):
    good = {"value": WORD, "kind": "place"}
    entry = {**good, **bad}
    path = _write(tmp_path / "d.toml", _toml([good, entry]))
    with pytest.raises(publish_scan.DenylistMalformed) as exc:
        publish_scan.load_denylist(path)
    assert "entry 1" in str(exc.value)
    assert WORD not in str(exc.value)


def test_the_committed_example_loads_with_two_entries_per_kind():
    entries = publish_scan.load_denylist(REPO / "publish_denylist.example.toml")
    for kind in publish_scan.KINDS:
        assert sum(1 for e in entries if e.kind == kind) == 2, kind


def test_the_local_list_is_ignored_and_untracked():
    name = publish_scan.LOCAL_NAME
    assert subprocess.run(
        ["git", "-C", str(REPO), "check-ignore", "-q", name], check=False
    ).returncode == 0
    listed = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "--", name],
        capture_output=True, text=True, check=True,
    ).stdout
    assert listed == ""


# --- deny_hits -------------------------------------------------------------------------


def _hits(text, entry):
    return [i for _, i in publish_scan.deny_hits(text, [entry])]


def test_a_word_entry_matches_a_standalone_word():
    e = Entry(WORD, "place", "insensitive")
    assert _hits(f"x {WORD} y", e) == [0]
    assert _hits(f"x {WORD.upper()} y", e) == [0]


def test_a_word_entry_matches_inside_identifiers_by_segment_d817():
    e = Entry(WORD, "place", "insensitive")
    assert _hits(f"x_{WORD}s_y", e) == [0]
    assert _hits(f"{TITLE}Thing", e) == [0]
    assert _hits(f"fooBar{TITLE}", e) == [0]
    assert _hits(f"x/{WORD}-1.txt", e) == [0]
    assert _hits(f"{WORD}2", e) == [0]


def test_a_word_entry_does_not_match_the_word_buried_mid_letters():
    e = Entry(WORD, "place", "insensitive")
    assert _hits(f"ma{WORD}y", e) == []
    assert _hits(f"x {WORD}ing y", e) == []


def test_a_case_sensitive_entry_ignores_a_different_case():
    e = Entry(TITLE, "essid")
    assert _hits(f"x {TITLE} y", e) == [0]
    assert _hits(f"x {WORD} y", e) == []
    assert _hits(f"x {WORD.upper()} y", e) == []


def test_word_false_matches_inside_a_token():
    e = Entry(WORD, "stamp", "sensitive", False)
    assert _hits(f"ma{WORD}y", e) == [0]


def test_a_digit_edged_entry_never_matches_inside_a_longer_number():
    date = "-".join(str(random.Random(2).randint(a, b)).zfill(w) for a, b, w in
                    ((2090, 2099, 4), (1, 12, 2), (1, 28, 2)))
    e = Entry(date, "date")
    assert _hits(f"on {date}.", e) == [0]
    assert _hits(f"x{date}y", e) == [0]
    assert _hits(f"1{date}", e) == []
    assert _hits(f"{date}7", e) == []


def test_hits_report_line_and_index_only():
    entries = [Entry(WORD, "place", "insensitive"), Entry(TITLE + "Net", "essid")]
    text = f"a\n{WORD}\nb {TITLE}Net c {WORD}\n"
    got = publish_scan.deny_hits(text, entries)
    # Line 3 holds the word twice for entry 0: as the camel head of `<Title>Net` and alone.
    assert got == [(2, 0), (3, 0), (3, 0), (3, 1)]
    assert all(isinstance(line, int) and isinstance(i, int) for line, i in got)


# --- fixture_hashes and runtime_entries ------------------------------------------------


def test_fixture_hashes_of_an_absent_folder_is_empty_and_never_raises(tmp_path):
    assert publish_scan.fixture_hashes(tmp_path / "no-such-folder") == set()


def test_fixture_hashes_is_one_lower_hex_digest_per_file(tmp_path):
    root = tmp_path / "fixtures"
    (root / "sub").mkdir(parents=True)
    (root / "a.bin").write_bytes(bytes(range(32)))
    (root / "sub" / "b.bin").write_bytes(b"\x00" * 9)
    got = publish_scan.fixture_hashes(root)
    assert len(got) == 2
    assert all(len(h) == 64 and h == h.lower() for h in got)


def _git_init(path):
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)


def test_runtime_entries_raises_when_the_fixtures_folder_is_absent(tmp_path):
    repo = tmp_path / "repo"
    _git_init(repo)
    with pytest.raises(FileNotFoundError):
        publish_scan.runtime_entries(repo)


def test_runtime_entries_adds_host_login_email_and_fixture_hashes(tmp_path):
    repo = tmp_path / "repo"
    _git_init(repo)
    email = f"{_invented(3)}@example.invalid"
    subprocess.run(["git", "-C", str(repo), "config", "user.email", email], check=True)
    (repo / "fixtures").mkdir()
    (repo / "fixtures" / "f.bin").write_bytes(bytes(range(16)))
    got = publish_scan.runtime_entries(repo)
    host = [e for e in got if e.kind == "host"]
    assert host == [Entry(socket.gethostname(), "host", "sensitive", True)]
    assert [e.case for e in got if e.kind == "login"] == ["sensitive"]
    assert Entry(email, "other", "insensitive", True) in got
    hashes = publish_scan.fixture_hashes(repo / "fixtures")
    assert {e.value for e in got if len(e.value) == 64} == hashes


# --- scan_files_for_denylist -----------------------------------------------------------


def test_scan_reports_paths_lines_and_indices_and_skips_binaries(tmp_path):
    entries = [Entry(WORD, "place", "insensitive")]
    _write(tmp_path / "hit.md", f"one\ntwo {WORD}\n")
    _write(tmp_path / "clean.md", "nothing here\n")
    (tmp_path / "blob.bin").write_bytes(b"\x00" + WORD.encode())
    (tmp_path / "latin.txt").write_bytes(b"\xff" + WORD.encode())
    rels = ["hit.md", "clean.md", "blob.bin", "latin.txt", "absent.md"]
    got = publish_scan.scan_files_for_denylist(tmp_path, rels, entries)
    assert got == {"hit.md": [(2, 0)]}
    assert publish_scan.scan_paths_for_denylist is publish_scan.scan_files_for_denylist


# --- scan_export: the text, path and commit arms (plan 30-29, D-713, D-779, D-790) -----
#
# Every value a scan must find is built at run time (``":".join``, numeric formatting), and
# every planted tree roots in ``tmp_path``. Each control also asserts its clean negative.

_NOREPLY = ("-c", "user.name=scan-test", "-c", "user.email=1+scan-test@users.noreply.github.com")
_PERSONAL = ("-c", "user.name=scan-test", "-c", "user.email=scan-test@example.invalid")


def _clean_env():
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["LC_ALL"] = "C"
    return env


def _git(repo, *args, identity=_NOREPLY):
    return subprocess.run(
        ["git", *identity, "-c", "commit.gpgsign=false", "-C", str(repo), *args],
        check=True, capture_output=True, text=True, env=_clean_env(),
    ).stdout


def _plant(root, rel, text="x\n"):
    path = root.joinpath(*rel.split("/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def _octets(seed, n=6):
    rng = random.Random(seed)
    return [f"{rng.randrange(256):02X}" for _ in range(n)]


def _stray_mac(sep=":"):
    """A runtime-built address in no generator family and outside the hook's ALLOW list."""
    gen = publish_scan.generator()
    prefixes = publish_scan.family_prefixes(gen.FAMILIES)
    allow = re.compile(publish_scan._hookarms().allow_regex())
    for seed in range(100):
        octets = _octets(seed)
        if ":".join(octets[:5]) in prefixes:
            continue
        colon = ":".join(octets)
        if allow.search(":" + colon) is None:
            return sep.join(octets)
    raise AssertionError("no stray address found")


def _cisco(sep):
    gen = publish_scan.generator()
    return gen.mac("cisco", 7).replace(":", sep)


def _entries():
    return [Entry(WORD, "place", "insensitive")]


def _scan(root, **kw):
    return publish_scan.scan_export(root, _entries(), **kw)


def test_control_mac_arm_colon_dash_and_bare(tmp_path):
    root = tmp_path / "out"
    _plant(root, "colon.md", f"a\nb {_stray_mac(':')}\n")
    _plant(root, "dash.md", f"{_stray_mac('-')}\n")
    _plant(root, "bare.md", f"x\ny\n{_stray_mac('')}\n")
    _plant(root, "clean.md", "nothing here\n")
    got = _scan(root)
    assert got == {"mac": ["bare.md:3", "colon.md:2", "dash.md:1"]}


def test_control_cisco_synthetic_dash_and_bare_pass_d723(tmp_path):
    root = tmp_path / "out"
    _plant(root, "ok.md", f"{_cisco('-')}\n{_cisco('')}\n")
    assert _scan(root) == {}
    # A twelve-digit decimal number is a number, not an address.
    _plant(root, "num.md", f"{10 ** 11 + 7}\n")
    assert _scan(root) == {}


def test_control_coordinate_arm_and_the_no_fix_pair_d767(tmp_path):
    from test_demo_publish import coordinate_hits, loop_box

    box = loop_box(publish_scan.generator())
    lat, lon = box[1] + 1.5, -(abs(box[3]) + 2.5)
    assert coordinate_hits([(lat, lon)], box) == (1, 1)  # non-zero and outside the box
    root = tmp_path / "out"
    _plant(root, "far.md", f"one\nat {lat:.4f}, {lon:.4f}\n")
    _plant(root, "zero.md", f"{0.0:.1f}, {0.0:.1f}\n{0.0:.6f}, {-0.0:.6f}\n")
    assert _scan(root) == {"coordinate": ["far.md:2"]}


def test_control_deny_arm_reports_location_only(tmp_path):
    root = tmp_path / "out"
    _plant(root, "notes.md", f"one\ntwo {TITLE}Thing\n")
    _plant(root, f"docs/{WORD}-map.md", "clean\n")
    got = _scan(root)
    assert got == {"deny": [f"docs/{WORD}-map.md (path)", "notes.md:2"]}


@pytest.mark.parametrize(
    "rel",
    ["x.kismet", "y.PCAPNG", "fixtures/a.cap", "a.db-wal", "self_aps.txt",
     "sub/drives.local.toml", publish_scan.LOCAL_NAME, "tests/real/t.py", ".planning/x",
     ".claude/x", "PROWL-BUILD-SPEC.md", "s/b.prowl-bak-1"],
)
def test_control_path_arm(tmp_path, rel):
    root = tmp_path / "out"
    _plant(root, rel)
    _plant(root, "README.md", "clean\n")
    assert _scan(root) == {"path": [rel]}


def _repo(tmp_path, identity=_NOREPLY):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _plant(repo, "README.md", "clean\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-q", "-m", "one", identity=identity)
    return repo


def test_control_commit_arm_personal_identity_d790(tmp_path):
    repo = _repo(tmp_path, identity=_PERSONAL)
    got = _scan(repo, repo_for_commit=repo)
    assert set(got) == {"commit"}
    assert [loc.split(":")[1] for loc in got["commit"]] == ["author-email", "committer-email"]


def test_control_commit_arm_noreply_passes_and_deny_entry_hits(tmp_path):
    repo = _repo(tmp_path)
    assert _scan(repo, repo_for_commit=repo) == {}
    named = ("-c", f"user.name={TITLE} Q", "-c", _NOREPLY[3])
    _plant(repo, "b.md", "clean\n")
    _git(repo, "add", "b.md")
    _git(repo, "commit", "-q", "-m", "two", identity=named)
    got = _scan(repo, repo_for_commit=repo)
    assert [loc.split(":")[1] for loc in got["commit"]] == ["author-name", "committer-name"]


# --- the file set (D-801) ------------------------------------------------------------------


def _hit_text():
    return f"{_stray_mac(':')} {WORD}\n"


def _cli(root, tmp_path, capsys):
    deny = _write(tmp_path / "deny.toml", _toml([{"value": WORD, "kind": "place",
                                                  "case": "insensitive"}]))
    runtime = tmp_path / "runtime"
    (runtime / "fixtures").mkdir(parents=True, exist_ok=True)
    code = publish_scan.main([str(root), "--denylist", str(deny), "--runtime-repo", str(runtime)])
    return code, capsys.readouterr().out


def test_scope_untracked_artefacts_in_a_work_tree_are_not_reported(tmp_path, capsys):
    repo = _repo(tmp_path)
    _plant(repo, ".venv/x", _hit_text())
    _plant(repo, ".pytest-tmp/a.db", _hit_text())
    assert _scan(repo) == {}
    code, out = _cli(repo, tmp_path, capsys)
    assert code == 0
    assert "files scanned: 1" in out


def test_scope_the_same_files_tracked_are_reported(tmp_path, capsys):
    repo = _repo(tmp_path)
    _plant(repo, ".venv/x", _hit_text())
    _plant(repo, ".pytest-tmp/a.db", _hit_text())
    _git(repo, "add", "-f", ".venv/x", ".pytest-tmp/a.db")
    _git(repo, "commit", "-q", "-m", "tracked")
    got = _scan(repo)
    assert got == {
        "deny": [".pytest-tmp/a.db:1", ".venv/x:1"],
        "mac": [".pytest-tmp/a.db:1", ".venv/x:1"],
        "path": [".pytest-tmp/a.db"],
    }
    code, out = _cli(repo, tmp_path, capsys)
    assert code == 1
    assert "files scanned: 3" in out
    assert "mac\t.venv/x:1" in out
    assert WORD not in out


def test_scope_an_explicit_list_is_scanned_exactly(tmp_path):
    root = tmp_path / "out"
    _plant(root, "clean.md", "clean\n")
    _plant(root, "hit.md", _hit_text())
    assert _scan(root, paths=["clean.md"]) == {}
    assert set(_scan(root, paths=["hit.md"])) == {"deny", "mac"}


def test_scope_a_plain_directory_is_walked_in_full(tmp_path):
    root = tmp_path / "plain"
    _plant(root, ".venv/x", _hit_text())
    assert _scan(root) == {"deny": [".venv/x:1"], "mac": [".venv/x:1"]}


def test_scope_a_leaked_git_dir_never_narrows_a_plain_directory(tmp_path, monkeypatch):
    other = _repo(tmp_path)
    root = tmp_path / "plain"
    _plant(root, ".venv/x", _hit_text())
    # The other repository tracks README.md: an unscrubbed git would take the plain
    # directory as that repository's work tree and scan README.md alone.
    _plant(root, "README.md", "clean\n")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    assert _scan(root) == {"deny": [".venv/x:1"], "mac": [".venv/x:1"]}


def test_scope_a_subdirectory_of_a_repository_is_walked(tmp_path):
    repo = _repo(tmp_path)
    _plant(repo, "sub/untracked.md", _hit_text())
    assert set(_scan(repo / "sub")) == {"deny", "mac"}


def test_fail_closed_on_an_empty_set_and_a_missing_path(tmp_path, capsys):
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(publish_scan.ScanRefused):
        _scan(empty)
    code, out = _cli(empty, tmp_path, capsys)
    assert code == 2
    assert "files scanned: 0" in out
    root = tmp_path / "out"
    _plant(root, "clean.md", "clean\n")
    with pytest.raises(publish_scan.ScanRefused):
        _scan(root, paths=["clean.md", "absent.md"])


def test_the_cli_refuses_a_missing_denylist(tmp_path, capsys):
    root = tmp_path / "out"
    _plant(root, "clean.md", "clean\n")
    runtime = tmp_path / "runtime"
    (runtime / "fixtures").mkdir(parents=True)
    code = publish_scan.main([str(root), "--denylist", str(tmp_path / "absent.toml"),
                              "--runtime-repo", str(runtime)])
    assert code == 2


def test_the_cli_prints_a_count_per_arm_and_exits_zero_when_clean(tmp_path, capsys):
    root = tmp_path / "out"
    _plant(root, "clean.md", "clean\n")
    code, out = _cli(root, tmp_path, capsys)
    assert code == 0
    for arm in publish_scan.ARMS:
        assert f"{arm}: 0" in out
    assert "files scanned: 1" in out


def test_no_mac_or_coordinate_pattern_is_typed_in_the_scanner():
    text = (REPO / "scripts" / "publish_scan.py").read_text()
    assert "{5}" not in text
    assert "hookarms" in text


def test_control_manuf_is_exempt_from_the_deny_arm_only_d818_d837(tmp_path):
    root = tmp_path / "out"
    text = f"one {WORD}\n"
    _plant(root, "engine/data/manuf", text)
    assert _scan(root) == {}
    # The exemption is the path, not the text: the same line elsewhere still hits.
    _plant(root, "engine/data/manuf-copy", text)
    _plant(root, "docs/manuf", text)
    assert _scan(root) == {"deny": ["docs/manuf:1", "engine/data/manuf-copy:1"]}
    # Every other arm still reads the vendor file.
    _plant(root, "engine/data/manuf", f"{text}{_stray_mac(':')}\n")
    assert _scan(root)["mac"] == ["engine/data/manuf:2"]
