"""Map tile setup guards (D-211, D-220, D-224, D-236 WR-04).

The README states the tile-privacy line and the key setup verbatim, the key file, every
other Vite env file and the built bundle are gitignored, no tracked file carries a
filled-in tile URL, and the operator's configured key value occurs in no tracked or
untracked-not-ignored file.

The key is checked here as well as in the UAT as a permanent guard against committing it.
It is resolved BY Vite (WR-01, 09-REVIEW): `node` calls Vite's own loadEnv for production,
development, test and every custom mode an env file in frontend/ names, so the parser,
the merge order, the process environment and $VAR / ${VAR} expansion are Vite's. The
trimmed and encodeURIComponent forms are searched too. Without vite installed it falls
back to Node's util.parseEnv per file. Nothing in this module prints, logs or repr's a
key; failures name PATHS ONLY. The regexes are built from fragments and the positive controls are
assembled at runtime, so this file's own text can never match them.
"""

import json
import os
import re
import shutil
import subprocess
import urllib.parse
import uuid

import pytest
from conftest import REPO

PRIVACY = "Base map tiles are fetched from CARTO, which can see the area of the map you are viewing."
KEY_SETUP = (
    "Map tiles need a free CARTO API key. Put it in frontend/.env.local as VITE_CARTO_API_KEY"
    " and rebuild. The file is gitignored. Without a key the map still draws the track and"
    " every marker on a plain background."
)

# Built from fragments: a cartocdn host followed by the light_all path and a digit (a
# filled tile URL), and a key query parameter not followed by the placeholder.
FILLED_TILE = re.compile("cartocdn" + r"\.com/light_all/" + r"\d")
FILLED_KEY = re.compile(r"\?" + "key" + "=" + r"(?!\{key\})")


def _git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, check=False)


def _tracked():
    out = _git("ls-files", "-z").stdout
    return [p for p in out.decode("utf-8", errors="replace").split("\0") if p]


# Phase 12 (D-315): the README became a landing page, so the old 10,000-character floor, which
# measured the full manual, no longer applies. This floor is measured on the landing page
# (whitespace-normalised length, rounded down to the nearest 500), so an emptied README still
# fails; the "## Fixtures" check below is the second anti-vacuity guard.
MIN_README_CHARS = 6500


def test_the_readme_states_the_tile_privacy_line_and_the_key_setup():
    raw_text = (REPO / "README.md").read_text(encoding="utf-8")
    text = " ".join(raw_text.split())
    assert len(text) > MIN_README_CHARS, "the README read as nearly empty; the check would be vacuous"
    assert "## Fixtures" in raw_text, "the README lost its Fixtures section; the check would be vacuous"
    assert PRIVACY in text, "README lacks the tile privacy sentence"
    assert KEY_SETUP in text, "README lacks the key setup sentences"


def test_the_key_file_and_the_built_bundle_are_gitignored():
    for name in (
        ".env.local",
        ".env.production",
        ".env.development",
        ".env.test",
        ".env.staging",
    ):
        assert _git("check-ignore", "-q", f"frontend/{name}").returncode == 0, name
    assert _git("check-ignore", "-q", "frontend/dist/index.html").returncode == 0
    # positive control: an ordinary source file is NOT ignored
    assert _git("check-ignore", "-q", "frontend/src/main.tsx").returncode == 1


def test_no_tracked_file_carries_a_filled_in_tile_url():
    scanned = [
        p
        for p in _tracked()
        if p.startswith(("frontend/", "backend/", "tests/", "docs/")) or p == "README.md"
    ]
    assert "frontend/src/map/tiles.ts" in scanned
    assert "docs/api.md" in scanned, "docs/ is not in the scan; the new prefix would be vacuous"
    hits = []
    read = 0
    for rel in scanned:
        path = REPO / rel
        if not path.is_file():
            continue
        text = path.read_bytes().decode("utf-8", errors="replace")
        read += 1
        if FILLED_TILE.search(text) or FILLED_KEY.search(text):
            hits.append(rel)
    assert read > 100, f"only {read} files were read; the census is vacuous"
    assert hits == [], f"these tracked files carry a filled-in tile URL or key parameter: {hits}"

    # positive controls, assembled at runtime
    host = "cartocdn" + ".com/light_all/" + "3/1/2.png"
    assert FILLED_TILE.search(host)
    assert FILLED_KEY.search("?" + "key" + "=" + "abc")
    assert not FILLED_KEY.search("?" + "key" + "=" + "{key}")


KEY_NAME = "VITE_CARTO_API_KEY"
_PARSE_SCRIPT = (
    'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{'
    'const p=require("node:util").parseEnv(s);'
    f'process.stdout.write(JSON.stringify(p.{KEY_NAME}??null));}});'
)


def _node():
    node = shutil.which("node")
    if node is None:
        raise AssertionError("node is not on PATH; the key guard would be vacuous")
    return node


def _parse_vite_key(text):
    """The key value as Vite's parser (node:util parseEnv) reads it, or None."""
    try:
        run = subprocess.run(
            [_node(), "-e", _PARSE_SCRIPT],
            input=text,
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        raise AssertionError("node parseEnv timed out") from None
    code, out = run.returncode, run.stdout
    del run
    if code != 0:
        raise AssertionError("node parseEnv exited non-zero")
    value = json.loads(out)
    return value.encode("utf-8") if value else None


FRONTEND = REPO / "frontend"
# The modes Vite itself runs in (build, dev server, vitest). _env_modes adds every other mode
# an env file names, so a key kept only in .env.staging or .env.staging.local is resolved too.
BASE_MODES = ("production", "development", "test")

# WR-01 (09-REVIEW): the key is resolved by asking Vite's own loadEnv, so the per-file parser,
# the merge order (.env < .env.local < .env.[mode] < .env.[mode].local < process.env) and
# dotenv-expand's $VAR / ${VAR} expansion are Vite's and not a re-implementation. For each
# mode the script writes the raw value, the trimmed value configuredTileKey() uses, and
# encodeURIComponent of it (the form tileUrl() puts into a URL). Exit 3: vite is not
# installed. The script writes nothing to stderr and the caller never reads stderr.
_LOADENV_SCRIPT = (
    "const [dir, modes] = process.argv.slice(1);"
    'import("vite").then(({ loadEnv }) => {'
    "const out = {};"
    "for (const m of JSON.parse(modes)) {"
    f'const v = loadEnv(m, dir, "VITE_").{KEY_NAME};'
    'const t = typeof v === "string" ? v.trim() : "";'
    'out[m] = t === "" ? null : [v, t, encodeURIComponent(t)];'
    "}"
    "process.stdout.write(JSON.stringify(out));"
    '}, (e) => { process.exitCode = e && e.code === "ERR_MODULE_NOT_FOUND" ? 3 : 2; })'
    ".catch(() => { process.exitCode = 2; });"
)


def _env_files(env_dir):
    """Every env file Vite could load from env_dir: .env and every .env.* (custom modes too)."""
    return sorted(p for p in [env_dir / ".env", *env_dir.glob(".env.*")] if p.is_file())


def _env_modes(env_dir):
    modes = set(BASE_MODES)
    for path in _env_files(env_dir):
        rest = "" if path.name == ".env" else path.name.removeprefix(".env.")
        rest = rest.removesuffix(".local")
        if rest and rest != "local":
            modes.add(rest)
    return sorted(modes)


def _vite_needles(env_dir, environ=None):
    """Every form of the key Vite resolves in any mode, or None when vite is not installed.

    Never prints, logs or repr's a value: the CompletedProcess is dropped before any check,
    and every failure names the env directory only.
    """
    try:
        run = subprocess.run(
            [_node(), "-e", _LOADENV_SCRIPT, str(env_dir), json.dumps(_env_modes(env_dir))],
            cwd=FRONTEND,
            env=dict(os.environ if environ is None else environ),
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        raise AssertionError(f"node loadEnv timed out for {env_dir}") from None
    code, out = run.returncode, run.stdout
    del run
    if code == 3:
        return None
    if code != 0:
        raise AssertionError(f"node loadEnv exited {code} for {env_dir}")
    needles = set()
    for forms in json.loads(out).values():
        for form in forms or ():
            if form:
                needles.add(form.encode("utf-8"))
    return needles


def _forms(value):
    """Fallback only: the raw, trimmed and encodeURIComponent forms of a value."""
    trimmed = value.strip()
    if not trimmed:
        return set()
    return {value, trimmed, urllib.parse.quote(trimmed, safe="-_.!~*'()")}


def _parsed_needles(env_dir, environ=None):
    """Fallback when vite is not installed: node:util parseEnv per file (no expansion)."""
    values = set()
    for path in _env_files(env_dir):
        value = _parse_vite_key(path.read_bytes().decode("utf-8", errors="replace"))
        if value:
            values.add(value.decode("utf-8"))
    env = (os.environ if environ is None else environ).get(KEY_NAME)
    if env:
        values.add(env)
    return {form.encode("utf-8") for value in values for form in _forms(value)}


def _configured_needles(env_dir=FRONTEND, environ=None):
    needles = _vite_needles(env_dir, environ)
    return _parsed_needles(env_dir, environ) if needles is None else needles


def _candidates():
    out = _git("ls-files", "-z", "--cached", "--others", "--exclude-standard").stdout
    return [p for p in out.decode("utf-8", errors="replace").split("\0") if p]


def _files_containing(needle):
    found = []
    for rel in _candidates():
        path = REPO / rel
        if path.is_file() and needle in path.read_bytes():
            found.append(rel)
    return found


def test_the_vite_parser_sees_through_export_quotes_and_comments(tmp_path):
    value = "fake" + "-" + uuid.uuid4().hex
    assert _parse_vite_key(f"export {KEY_NAME}={value}\n") == value.encode()
    assert _parse_vite_key(f'{KEY_NAME}="{value}" # carto\n') == value.encode()
    assert _parse_vite_key(f"{KEY_NAME}={value}#tail\n") == value.encode()
    assert _parse_vite_key(f"{KEY_NAME}={value} # carto\n") == value.encode()
    assert _parse_vite_key("VITE_OTHER=abc\n") is None
    assert _parse_vite_key("") is None
    missing = tmp_path / "absent.env"
    assert not missing.exists()
    # the collector treats a missing file as nothing (only existing files are read)
    assert all(p.is_file() for p in _env_files(FRONTEND))


def test_the_scan_sees_an_untracked_unignored_file():
    probe = REPO / "tests" / f"_probe_{uuid.uuid4().hex}.txt"
    fake = ("fake" + "-" + uuid.uuid4().hex).encode()
    try:
        probe.write_bytes(b"x " + fake + b"\n")
        rel = probe.relative_to(REPO).as_posix()
        assert rel in _candidates()
        assert rel in _files_containing(fake)
    finally:
        probe.unlink(missing_ok=True)
    assert not probe.exists()


def _key_hits(needles):
    hits = set()
    for needle in needles:
        hits.update(_files_containing(needle))
    return sorted(hits)


def _assert_no_key_hits(needles):
    """Raise naming PATHS ONLY. An explicit raise, so pytest never introspects a needle."""
    hits = _key_hits(needles)
    if hits:
        raise AssertionError(f"a configured CARTO key occurs in these files: {hits}")


def _clean_environ():
    return {k: v for k, v in os.environ.items() if not k.startswith("VITE_")}


def _fake():
    return "fake" + "-" + uuid.uuid4().hex


def _require_vite(tmp_path):
    if _vite_needles(tmp_path, _clean_environ()) is None:
        pytest.skip("vite is not installed in frontend/node_modules; run npm install")


def test_the_env_modes_include_every_custom_mode_file(tmp_path):
    for name in (".env", ".env.local", ".env.staging", ".env.qa.local", ".env.production"):
        (tmp_path / name).write_text("X=1\n")
    assert _env_modes(tmp_path) == ["development", "production", "qa", "staging", "test"]
    assert [p.name for p in _env_files(tmp_path)] == sorted(
        [".env", ".env.local", ".env.production", ".env.qa.local", ".env.staging"]
    )


def test_vite_resolution_expands_variables(tmp_path):
    _require_vite(tmp_path)
    fake = _fake()
    for ref in ("$CARTO", "${CARTO}"):
        (tmp_path / ".env.local").write_text(f"CARTO={fake}\n{KEY_NAME}={ref}\n")
        needles = _configured_needles(tmp_path, _clean_environ())
        assert fake.encode() in needles, ref
        assert ref.encode() not in needles, ref


def test_vite_resolution_reads_custom_mode_files(tmp_path):
    _require_vite(tmp_path)
    fake = _fake()
    (tmp_path / ".env.staging.local").write_text(f"{KEY_NAME}={fake}\n")
    assert fake.encode() in _configured_needles(tmp_path, _clean_environ())


def test_vite_resolution_follows_vite_merge_order(tmp_path):
    _require_vite(tmp_path)
    base, local, prod, dev = _fake(), _fake(), _fake(), _fake()
    (tmp_path / ".env").write_text(f"{KEY_NAME}={base}\n")
    (tmp_path / ".env.local").write_text(f"{KEY_NAME}={local}\n")
    needles = _configured_needles(tmp_path, _clean_environ())
    # .env.local overrides .env in every mode, so Vite never uses the .env value
    assert local.encode() in needles
    assert base.encode() not in needles
    (tmp_path / ".env.production.local").write_text(f"{KEY_NAME}={prod}\n")
    (tmp_path / ".env.development").write_text(f"{KEY_NAME}={dev}\n")
    needles = _configured_needles(tmp_path, _clean_environ())
    assert {local.encode(), prod.encode(), dev.encode()} <= needles
    # the process environment overrides every file
    env_key = _fake()
    needles = _configured_needles(tmp_path, {**_clean_environ(), KEY_NAME: env_key})
    assert needles == {env_key.encode()}


def test_vite_resolution_adds_the_trimmed_and_url_encoded_forms(tmp_path):
    _require_vite(tmp_path)
    core = "ab/c+d" + uuid.uuid4().hex
    (tmp_path / ".env.local").write_text(f'{KEY_NAME}="  {core}  "\n')
    needles = _configured_needles(tmp_path, _clean_environ())
    assert core.encode() in needles
    assert core.replace("/", "%2F").replace("+", "%2B").encode() in needles
    (tmp_path / ".env.local").write_text(f'{KEY_NAME}="   "\n')
    assert _configured_needles(tmp_path, _clean_environ()) == set()


def test_an_expanded_key_copied_into_a_file_is_found_and_reported_by_path_only(tmp_path):
    _require_vite(tmp_path)
    fake = _fake()
    (tmp_path / ".env.local").write_text(f"CARTO={fake}\n{KEY_NAME}=$CARTO\n")
    needles = _configured_needles(tmp_path, _clean_environ())
    probe = REPO / "tests" / f"_probe_{uuid.uuid4().hex}.txt"
    try:
        probe.write_bytes(b"x " + fake.encode() + b"\n")
        rel = probe.relative_to(REPO).as_posix()
        assert rel in _key_hits(needles)
        with pytest.raises(AssertionError) as caught:
            _assert_no_key_hits(needles)
        message = str(caught.value)
        assert rel in message
        assert fake not in message
    finally:
        probe.unlink(missing_ok=True)
    assert not probe.exists()


def test_the_configured_key_occurs_in_no_tracked_or_untracked_file():
    # anti-vacuity: the same helper does find a string that is really there
    assert "README.md" in _files_containing(b"PROWL")
    needles = _configured_needles()
    if not needles:
        pytest.skip("no CARTO key configured in any Vite env file or the environment")
    _assert_no_key_hits(needles)
