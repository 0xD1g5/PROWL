"""Boundary-data tests for Phase 07.3 (GEO-01; D-166..D-169, operator choice 500k / 250 m).

Two halves.

**The converter** (`scripts/build_state_boundaries.py`, a dev-only, stdlib-only, one-time
tool) is pinned on a CONSTRUCTED shapefile zip built in memory with ``struct`` and
``zipfile``: three records, positive coordinates only, every non-integer value derived at
runtime. It proves deterministic ordering, hole handling, rounding with consecutive-duplicate
removal, shared-edge identity, deterministic gzip bytes and the manifest it writes. A census
of the script's imports proves it cannot reach the network, with a positive control so the
census is not vacuous.

**The committed file** (`backend/data/us_states_500k.geojson.gz` and its manifest) is pinned
by two sha256 values, by its 56-entity census and by its invisibility to the pre-push
coordinate scan. Those tests run offline against the committed bytes.

No capture identifier and no real coordinate appears in this file. Every coordinate below is
a small positive synthetic value; real-file assertions are by range and count, never by
literal position (RESEARCH Pitfall 4).
"""

import ast
import gzip
import hashlib
import importlib.util
import json
import re
import struct
import subprocess
import tomllib
import zipfile

import pytest
from conftest import REPO

SCRIPT = REPO / "scripts" / "build_state_boundaries.py"


def _load_converter():
    """`scripts/` is not a package: load the script as a module by path."""
    spec = importlib.util.spec_from_file_location("build_state_boundaries", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def conv():
    return _load_converter()


#: The manifest's keys, in the order the data contract fixes (Plan 01 interfaces block).
MANIFEST_KEYS = [
    "source_url",
    "vintage",
    "scale",
    "original_filename",
    "original_sha256",
    "geojson_sha256",
    "committed_sha256",
    "conversion",
    "simplification",
    "datum",
    "entities",
    "generalisation_tolerance_m",
    "tolerance_basis",
    "licence",
]

ORIGINAL_SHA256 = "9cbfe171dad1555e11770c981d8f4db9e687a65c86f5bdae684eeb487e2e9b80"

# --- the synthetic shapefile ---------------------------------------------------------

#: A sub-tolerance nudge, derived at runtime so no long decimal literal is ever written.
NUDGE = 3 / 10**7
NUDGE2 = 2 / 10**7

#: Record AA: one clockwise square. Its east edge carries x = 2 + NUDGE (rounds to 2), and its
#: west edge carries a point and a near-copy that become a consecutive duplicate once rounded.
AA_RING = [
    (1.0, 1.0),
    (1.0, 1.5),
    (1.0, 1.5 + NUDGE),
    (1.0, 2.0),
    (2.0 + NUDGE, 2.0),
    (2.0 + NUDGE, 1.0),
    (1.0, 1.0),
]
#: Record BB: a clockwise square sharing AA's east edge; its copy of the edge is nudged by a
#: DIFFERENT amount, so equality after rounding is not equality of input.
BB_RING = [
    (2.0 + NUDGE2, 1.0),
    (2.0 + NUDGE2, 2.0),
    (3.0, 2.0),
    (3.0, 1.0),
    (2.0 + NUDGE2, 1.0),
]
#: Record CC: a clockwise outer ring and one counter-clockwise hole.
CC_OUTER = [(5.0, 5.0), (5.0, 9.0), (9.0, 9.0), (9.0, 5.0), (5.0, 5.0)]
CC_HOLE = [(6.0, 6.0), (7.0, 6.0), (7.0, 7.0), (6.0, 7.0), (6.0, 6.0)]

#: DBF order is deliberately NOT usps order, so the converter's sort is observable.
RECORDS = [
    ({"STUSPS": "CC", "NAME": "Gamma", "GEOID": "03"}, [CC_OUTER, CC_HOLE]),
    ({"STUSPS": "AA", "NAME": "Alpha", "GEOID": "01"}, [AA_RING]),
    ({"STUSPS": "BB", "NAME": "Beta", "GEOID": "02"}, [BB_RING]),
]


def _shp_bytes(shapes):
    """A minimal ESRI shapefile (.shp): 100-byte header, then one Polygon record per shape."""
    body = b""
    for recno, rings in enumerate(shapes, start=1):
        points = [p for ring in rings for p in ring]
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        parts, start = [], 0
        for ring in rings:
            parts.append(start)
            start += len(ring)
        content = struct.pack("<i", 5)
        content += struct.pack("<4d", min(xs), min(ys), max(xs), max(ys))
        content += struct.pack("<ii", len(parts), len(points))
        content += struct.pack(f"<{len(parts)}i", *parts)
        content += b"".join(struct.pack("<2d", x, y) for x, y in points)
        body += struct.pack(">ii", recno, len(content) // 2) + content
    header = struct.pack(">i", 9994) + b"\0" * 20
    header += struct.pack(">i", (100 + len(body)) // 2)
    header += struct.pack("<ii", 1000, 5) + struct.pack("<8d", *([0.0] * 8))
    assert len(header) == 100
    return header + body


def _dbf_bytes(rows, widths=(("STUSPS", 2), ("NAME", 20), ("GEOID", 2))):
    """A minimal dBASE III table with fixed-width character fields."""
    hlen = 32 + 32 * len(widths) + 1
    rlen = 1 + sum(w for _, w in widths)
    out = struct.pack("<B3BIHH", 3, 125, 1, 1, len(rows), hlen, rlen) + b"\0" * 20
    for name, width in widths:
        out += name.encode("ascii").ljust(11, b"\0") + b"C" + b"\0" * 4
        out += bytes([width, 0]) + b"\0" * 14
    out += b"\x0d"
    for row in rows:
        out += b" " + b"".join(row[n].encode("utf-8").ljust(w) for n, w in widths)
    return out + b"\x1a"


def _write_zip(path, records=RECORDS):
    rows = [r for r, _ in records]
    shapes = [s for _, s in records]
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("cb_2025_us_state_500k.shp", _shp_bytes(shapes))
        z.writestr("cb_2025_us_state_500k.dbf", _dbf_bytes(rows))
        z.writestr("cb_2025_us_state_500k.prj", 'GEOGCS["GCS_North_American_1983"]')
    return path


@pytest.fixture
def synth_zip(tmp_path):
    return _write_zip(tmp_path / "cb_2025_us_state_500k.zip")


def _features(fc):
    return {f["properties"]["usps"]: f for f in fc["features"]}


# --- converter rows ------------------------------------------------------------------


def test_converter_reads_three_polygon_records(conv, synth_zip):
    with zipfile.ZipFile(synth_zip) as z:
        shapes = conv.read_shp(z.read("cb_2025_us_state_500k.shp"))
        rows = conv.read_dbf(z.read("cb_2025_us_state_500k.dbf"))
    assert [len(s) for s in shapes] == [2, 1, 1]
    assert [r["STUSPS"] for r in rows] == ["CC", "AA", "BB"]
    assert rows[0]["NAME"] == "Gamma"


def test_converter_rejects_a_non_polygon_shape_type(conv):
    shp = bytearray(_shp_bytes([[AA_RING]]))
    struct.pack_into("<i", shp, 108, 3)  # the record's shape type: PolyLine
    with pytest.raises(ValueError, match="3"):
        conv.read_shp(bytes(shp))


def test_converter_null_shape_yields_no_rings(conv):
    rec = struct.pack(">ii", 1, 2) + struct.pack("<i", 0)
    header = (
        struct.pack(">i", 9994) + b"\0" * 20 + struct.pack(">i", (100 + len(rec)) // 2)
    )
    header += struct.pack("<ii", 1000, 5) + struct.pack("<8d", *([0.0] * 8))
    assert conv.read_shp(header + rec) == [[]]


def test_converter_sorts_features_by_usps(conv, synth_zip):
    fc = conv.build_feature_collection(synth_zip, decimals=5)
    assert fc["type"] == "FeatureCollection"
    assert [f["properties"]["usps"] for f in fc["features"]] == ["AA", "BB", "CC"]


def test_converter_properties_are_exactly_usps_name_geoid(conv, synth_zip):
    fc = conv.build_feature_collection(synth_zip, decimals=5)
    for f in fc["features"]:
        assert list(f) == ["type", "properties", "geometry"]
        assert f["type"] == "Feature"
        assert list(f["properties"]) == ["usps", "name", "geoid"]
        assert f["geometry"]["type"] == "MultiPolygon"
    assert _features(fc)["AA"]["properties"] == {
        "usps": "AA",
        "name": "Alpha",
        "geoid": "01",
    }


def test_converter_assigns_the_hole_to_its_outer_ring(conv, synth_zip):
    fc = conv.build_feature_collection(synth_zip, decimals=5)
    feats = _features(fc)
    cc = feats["CC"]["geometry"]["coordinates"]
    assert len(cc) == 1 and len(cc[0]) == 2
    assert cc[0][1] == [list(p) for p in CC_HOLE]
    assert len(feats["AA"]["geometry"]["coordinates"]) == 1
    assert len(feats["AA"]["geometry"]["coordinates"][0]) == 1
    assert len(feats["BB"]["geometry"]["coordinates"][0]) == 1


def test_converter_rings_closed_rounded_and_deduplicated(conv, synth_zip):
    fc = conv.build_feature_collection(synth_zip, decimals=5)
    aa = _features(fc)["AA"]["geometry"]["coordinates"][0][0]
    # Seven input points; the near-copy of (1, 1.5) collapses into it once rounded.
    assert len(aa) == 6
    assert aa[0] == aa[-1]
    assert aa.count([1.0, 1.5]) == 1
    for f in fc["features"]:
        for poly in f["geometry"]["coordinates"]:
            for ring in poly:
                assert ring[0] == ring[-1]
                for x, y in ring:
                    assert x == round(x, 5) and y == round(y, 5)
                assert all(ring[i] != ring[i + 1] for i in range(len(ring) - 1))


def test_converter_shared_edge_is_bit_identical_after_rounding(conv, synth_zip):
    fc = conv.build_feature_collection(synth_zip, decimals=5)
    feats = _features(fc)
    aa = {tuple(p) for p in feats["AA"]["geometry"]["coordinates"][0][0]}
    bb = {tuple(p) for p in feats["BB"]["geometry"]["coordinates"][0][0]}
    assert {(2.0, 1.0), (2.0, 2.0)} <= aa & bb


def test_converter_gzip_is_deterministic_with_zero_mtime(conv, synth_zip, tmp_path):
    fc = conv.build_feature_collection(synth_zip, decimals=5)
    one = tmp_path / "one" / "us_states_500k.geojson.gz"
    two = tmp_path / "two" / "us_states_500k.geojson.gz"
    one.parent.mkdir()
    two.parent.mkdir()
    conv.write_outputs(fc, synth_zip, one, 5)
    conv.write_outputs(fc, synth_zip, two, 5)
    raw = one.read_bytes()
    assert raw[:2] == b"\x1f\x8b"
    assert raw[4:8] == b"\0\0\0\0"
    assert raw == two.read_bytes()
    assert gzip.decompress(raw) == json.dumps(fc, separators=(",", ":")).encode()


def test_converter_manifest_keys_and_hashes(conv, synth_zip, tmp_path):
    fc = conv.build_feature_collection(synth_zip, decimals=5)
    out = tmp_path / "us_states_500k.geojson.gz"
    conv.write_outputs(fc, synth_zip, out, 5)
    manifest_path = tmp_path / "us_states_500k.manifest.json"
    text = manifest_path.read_text()
    assert text.endswith("}\n")
    manifest = json.loads(text)
    assert list(manifest) == MANIFEST_KEYS
    raw = out.read_bytes()
    assert manifest["committed_sha256"] == hashlib.sha256(raw).hexdigest()
    assert (
        manifest["geojson_sha256"] == hashlib.sha256(gzip.decompress(raw)).hexdigest()
    )
    assert (
        manifest["original_sha256"]
        == hashlib.sha256(synth_zip.read_bytes()).hexdigest()
    )
    assert manifest["original_filename"] == "cb_2025_us_state_500k.zip"
    assert manifest["entities"] == 3
    assert manifest["vintage"] == 2025 and manifest["scale"] == "500k"
    assert manifest["generalisation_tolerance_m"] == 250


def test_converter_main_writes_both_files(conv, synth_zip, tmp_path, capsys):
    out = tmp_path / "us_states_500k.geojson.gz"
    assert conv.main([str(synth_zip), str(out), "--decimals", "5"]) == 0
    assert out.exists() and (tmp_path / "us_states_500k.manifest.json").exists()
    printed = capsys.readouterr().out
    assert "3 features" in printed


def test_converter_source_opens_no_url():
    src = SCRIPT.read_text()
    assert "urlopen" not in src and "urlretrieve" not in src


# --- network census ------------------------------------------------------------------

#: Every stdlib or third-party module through which a script could reach the network.
#: WR-04 (07.3 code review) added the HTTP clients installed or commonly imported
#: (``httpx`` ships in the venv for the TestClient), ``subprocess`` (a shelled-out curl)
#: and ``importlib`` (a dynamic import of any of the above).
NETWORK_MODULES = (
    "socket",
    "urllib",
    "http",
    "requests",
    "ssl",
    "asyncio",
    "ftplib",
    "smtplib",
    "httpx",
    "urllib3",
    "aiohttp",
    "websockets",
    "xmlrpc",
    "subprocess",
    "importlib",
)

#: Calls that import a module by NAME at run time, bypassing Import / ImportFrom nodes.
DYNAMIC_IMPORT_CALLS = ("__import__", "import_module")


def _imports(source):
    """Every module name imported by `source` (Import and ImportFrom), in source order."""
    names = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return names


def _network_imports(source):
    """The imports in `source` that name a network module or any submodule of one."""
    return [
        n
        for n in _imports(source)
        if any(n == m or n.startswith(m + ".") for m in NETWORK_MODULES)
    ]


def _dynamic_imports(source):
    """Calls in `source` to ``__import__`` or ``import_module`` (bare or as an attribute)."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            func = node.func
            name = (
                func.id
                if isinstance(func, ast.Name)
                else func.attr
                if isinstance(func, ast.Attribute)
                else None
            )
            if name in DYNAMIC_IMPORT_CALLS:
                found.append(name)
    return found


def test_network_census_converter():
    source = SCRIPT.read_text()
    # Anti-vacuity: the derivation must see the script's real imports.
    assert "zipfile" in _imports(source) and "gzip" in _imports(source)
    assert _network_imports(source) == []
    # Positive control: the same helper catches a planted network import.
    assert _network_imports("import urllib.request\n") == ["urllib.request"]
    assert _network_imports("from http import client\n") == ["http"]
    assert _network_imports("import httpx_free_name\n") == []
    assert _dynamic_imports(source) == []


def test_network_census_catches_every_listed_client():
    """WR-04 (07.3 code review): the census names the clients a planted import would use.

    The old list missed ``httpx`` (installed in the venv for the TestClient), ``urllib3``,
    ``aiohttp``, ``websockets``, ``xmlrpc``, ``subprocess`` (curl) and ``importlib``, and
    the positive control only proved a near-miss NAME was ignored, never that ``import
    httpx`` was caught. Each is now a positive control, and so are dynamic imports."""
    assert _network_imports("import httpx\n") == ["httpx"]
    for module in ("urllib3", "aiohttp", "websockets", "xmlrpc", "subprocess", "importlib"):
        assert _network_imports(f"import {module}\n") == [module], module
    assert _network_imports("from xmlrpc.client import ServerProxy\n") == ["xmlrpc.client"]
    assert _network_imports("from importlib import import_module\n") == ["importlib"]
    # Dynamic imports bypass Import / ImportFrom nodes, so calls are censused too.
    assert _dynamic_imports("m = __import__('socket')\n") == ["__import__"]
    assert _dynamic_imports("import importlib\nm = importlib.import_module('ssl')\n") == [
        "import_module"
    ]
    assert _dynamic_imports("m = import_module('ssl')\n") == ["import_module"]
    assert _dynamic_imports("import gzip\ngzip.open('x')\n") == []


# --- the committed boundary file -----------------------------------------------------

DATA = REPO / "backend" / "data"
BOUNDARY_GZ = DATA / "us_states_500k.geojson.gz"
MANIFEST = DATA / "us_states_500k.manifest.json"
HOOK = REPO / "scripts" / "hooks" / "pre-push"

#: The 50 states by USPS code.
STATES = frozenset(
    (
        "AK",
        "AL",
        "AR",
        "AZ",
        "CA",
        "CO",
        "CT",
        "DE",
        "FL",
        "GA",
        "HI",
        "IA",
        "ID",
        "IL",
        "IN",
        "KS",
        "KY",
        "LA",
        "MA",
        "MD",
        "ME",
        "MI",
        "MN",
        "MO",
        "MS",
        "MT",
        "NC",
        "ND",
        "NE",
        "NH",
        "NJ",
        "NM",
        "NV",
        "NY",
        "OH",
        "OK",
        "OR",
        "PA",
        "RI",
        "SC",
        "SD",
        "TN",
        "TX",
        "UT",
        "VA",
        "VT",
        "WA",
        "WI",
        "WV",
        "WY",
    )
)
#: DC and the five inhabited territories the 500k file carries (D-169).
NON_STATES = {"DC", "PR", "AS", "GU", "MP", "VI"}


@pytest.fixture(scope="module")
def manifest():
    return json.loads(MANIFEST.read_text())


@pytest.fixture(scope="module")
def boundary_fc():
    return json.loads(gzip.decompress(BOUNDARY_GZ.read_bytes()))


def _coordinate_arms():
    """Guard 2's two coordinate patterns, READ OUT OF THE HOOK (test_prepush_hook idiom)."""
    arms = re.findall(r"^\s*-e\s+'(.+)'\s*\\\s*$", HOOK.read_text(), re.MULTILINE)
    coordinate = [a for a in arms if r"\." in a]
    assert len(coordinate) == 2, arms
    return [re.compile(a) for a in coordinate]


def _git(*args):
    return subprocess.run(
        ["git", *args], cwd=REPO, capture_output=True, text=True, check=True
    ).stdout


def test_manifest_committed_sha256_matches_the_file(manifest):
    assert (
        hashlib.sha256(BOUNDARY_GZ.read_bytes()).hexdigest()
        == manifest["committed_sha256"]
    )


def test_manifest_geojson_sha256_matches_the_decompressed_bytes(manifest):
    raw = gzip.decompress(BOUNDARY_GZ.read_bytes())
    assert hashlib.sha256(raw).hexdigest() == manifest["geojson_sha256"]


def test_manifest_carries_exactly_the_provenance_keys(manifest):
    assert list(manifest) == MANIFEST_KEYS
    assert manifest["vintage"] == 2025
    assert manifest["scale"] == "500k"
    assert manifest["original_filename"] == "cb_2025_us_state_500k.zip"
    assert manifest["source_url"].endswith("/GENZ2025/shp/cb_2025_us_state_500k.zip")
    assert manifest["entities"] == 56
    assert manifest["generalisation_tolerance_m"] == 250
    assert manifest["original_sha256"] == ORIGINAL_SHA256
    assert "U.S. Census Bureau" in manifest["licence"]
    assert "bbox" not in MANIFEST.read_text()


def test_manifest_holds_no_coordinate_shaped_value():
    arms = _coordinate_arms()
    # Positive control, built at runtime so this file never spells a coordinate itself.
    single = f"{12}.{'3' * 6}"
    pair = f"{12}.5, -{34}.5"
    assert all(any(a.search(s) for a in arms) for s in (single, pair))
    text = MANIFEST.read_text()
    assert [a.pattern for a in arms if a.search(text)] == []


def test_manifest_gzip_header_mtime_is_zero():
    raw = BOUNDARY_GZ.read_bytes()
    assert raw[:2] == b"\x1f\x8b"
    assert raw[4:8] == b"\0\0\0\0"


def test_manifest_file_is_binary_to_git():
    attr = _git("check-attr", "text", "--", "backend/data/us_states_500k.geojson.gz")
    assert attr.strip() == "backend/data/us_states_500k.geojson.gz: text: unset"
    hits = subprocess.run(
        [
            "git",
            "grep",
            "-I",
            "-c",
            "-E",
            r"[0-9]{1,3}\.[0-9]{6,}",
            "--",
            "backend/data",
        ],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert hits.returncode == 1 and hits.stdout == ""  # 1 = no match, not an error


def test_entities_are_the_56_census_entities(boundary_fc):
    codes = [f["properties"]["usps"] for f in boundary_fc["features"]]
    assert len(STATES) == 50 and len(NON_STATES) == 6
    assert len(codes) == 56
    assert len(set(codes)) == 56
    assert set(codes) == STATES | NON_STATES
    assert codes == sorted(codes)


def test_entities_dc_is_named_by_its_own_name(boundary_fc):
    dc = [f for f in boundary_fc["features"] if f["properties"]["usps"] == "DC"]
    assert [f["properties"]["name"] for f in dc] == ["District of Columbia"]


def test_entities_geometry_is_multipolygon_lon_lat(boundary_fc):
    vertices = 0
    for f in boundary_fc["features"]:
        assert list(f["properties"]) == ["usps", "name", "geoid"]
        assert f["geometry"]["type"] == "MultiPolygon"
        for poly in f["geometry"]["coordinates"]:
            for ring in poly:
                assert len(ring) >= 4 and ring[0] == ring[-1]
                for lon, lat in ring:
                    assert -180 <= lon <= 180 and -90 <= lat <= 90
                vertices += len(ring)
    assert vertices > 0


def test_entities_package_data_ships_the_boundary_file():
    pyproject = tomllib.loads((REPO / "pyproject.toml").read_text())
    shipped = pyproject["tool"]["setuptools"]["package-data"]["backend"]
    assert "data/us_states_500k.geojson.gz" in shipped
    assert "data/us_states_500k.manifest.json" in shipped


# --- the rule module (07.3-02) -------------------------------------------------------


def test_network_census_geo():
    """backend/geo.py imports nothing network-capable and nothing from engine/ (D-170, D-37)."""
    import inspect

    from backend import geo

    source = inspect.getsource(geo)
    imports = _imports(source)
    # Anti-vacuity: the derivation sees the module's real imports.
    assert imports and "gzip" in imports and "json" in imports
    assert _network_imports(source) == []
    assert _dynamic_imports(source) == []
    assert [n for n in imports if n == "engine" or n.startswith("engine.")] == []
    # Positive control: a planted network import in the same source is caught.
    assert _network_imports(source + "\nimport socket\n") == ["socket"]
    assert _network_imports(source + "\nimport httpx\n") == ["httpx"]
    assert _dynamic_imports(source + "\n__import__('socket')\n") == ["__import__"]


def test_manifest_tolerance_equals_the_rule_constant(manifest):
    """The rule's tolerance is the tolerance the bundled file declares (D-168 resolved)."""
    from backend import geo

    assert geo.GENERALISATION_TOLERANCE_M == manifest["generalisation_tolerance_m"]
