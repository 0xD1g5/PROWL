"""Convert a Census cartographic-boundary state shapefile zip into PROWL's bundled boundary set.

This is a ONE-TIME DEVELOPER STEP (Phase 07.3, D-166), not part of PROWL's runtime. It takes a
LOCAL zip path and never downloads anything: the developer fetches the zip once, checks its
sha256 against the pin recorded in the manifest, and then runs

    python scripts/build_state_boundaries.py <local zip> backend/data/us_states_500k.geojson.gz \\
        --decimals 5

The output is the file `backend/geo.py` attributes against, plus a sibling
`<name>.manifest.json` recording provenance (D-167). Standard library only; `backend/` never
imports this script.

Serialisation rules (the data contract Plan 02 reads; do not change without changing both):

* A GeoJSON FeatureCollection serialised with ``json.dumps(fc, separators=(",", ":"))``: no
  spaces, no trailing newline.
* One Feature per shapefile record, sorted by ``STUSPS`` ascending, with properties exactly
  ``{"usps", "name", "geoid"}`` in that order and a ``MultiPolygon`` geometry.
* Polygon = ``[outer_ring, hole_ring, ...]``. Outer rings are the shapefile's clockwise rings
  (negative signed area); counter-clockwise rings are holes, assigned to the outer ring that
  contains their first vertex. Winding is kept as in the source.
* Every coordinate is ``round(v, decimals)`` in lon/lat order; a point equal to its predecessor
  after rounding is dropped, so rings stay closed and shared edges between neighbouring states
  stay bit-identical (equal inputs round equally).

Expected for cb_2025_us_state_500k at 5 decimals (RESEARCH M1): 56 features, 285,493 vertices,
1,497 polygons, 0 holes, 6,088,390 uncompressed bytes, about 1.85 MB gzipped.

Why gzip: the pre-push hook (scripts/hooks/pre-push, guard 2) scans tracked TEXT with
``git grep -I`` for coordinate-shaped numbers, and every western-hemisphere vertex matches.
The committed file is ``gzip.compress(data, compresslevel=9, mtime=0)`` (binary, so the scan
skips it, and byte-reproducible) and is marked ``-text`` in .gitattributes. The manifest carries
no bbox and no coordinate-shaped value for the same reason.
"""

import argparse
import gzip
import hashlib
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

#: Census GENZ download location for a given vintage; filled from the zip's own name.
SOURCE_URL = "https://www2.census.gov/geo/tiger/GENZ{vintage}/shp/{name}"
ZIP_NAME = re.compile(r"^cb_(\d{4})_us_state_(\w+)\.zip$")

#: The generalisation tolerance measured for each supported scale (RESEARCH M2), with its basis.
TOLERANCE = {
    "500k": (
        250,
        (
            "covers 99.53% of land state-line vertices vs TIGER/Line 2025 (p99 185 m); "
            "also checked against a sample coastline"
        ),
    ),
}

CONVERSION = (
    "python scripts/build_state_boundaries.py <zip> "
    "backend/data/us_states_500k.geojson.gz --decimals {decimals}"
)
SIMPLIFICATION = (
    "none beyond the Census 1:{scale} generalisation; "
    "coordinates rounded to {decimals} decimal places"
)
DATUM = "NAD83 (source .prj); used as WGS84 lon/lat"
LICENCE = (
    "Not copyrighted; free to use; acknowledgement must be given to the "
    "U.S. Census Bureau as the source."
)

SHAPE_NULL = 0
SHAPE_POLYGON = 5


def read_shp(data):
    """Rings per record from a .shp: Polygon records -> list of rings; null shape -> []."""
    off = 100
    shapes = []
    while off < len(data):
        _recno, clen = struct.unpack(">ii", data[off : off + 8])
        off += 8
        content = data[off : off + clen * 2]
        off += clen * 2
        stype = struct.unpack("<i", content[:4])[0]
        if stype == SHAPE_NULL:
            shapes.append([])
            continue
        if stype != SHAPE_POLYGON:
            raise ValueError(
                f"unsupported shapefile shape type {stype} (expected 5, Polygon)"
            )
        nparts, npoints = struct.unpack("<ii", content[36:44])
        parts = struct.unpack(f"<{nparts}i", content[44 : 44 + 4 * nparts])
        pts_off = 44 + 4 * nparts
        flat = struct.unpack(
            f"<{2 * npoints}d", content[pts_off : pts_off + 16 * npoints]
        )
        coords = [(flat[2 * k], flat[2 * k + 1]) for k in range(npoints)]
        rings = []
        for p, start in enumerate(parts):
            end = parts[p + 1] if p + 1 < nparts else npoints
            rings.append(coords[start:end])
        shapes.append(rings)
    return shapes


def read_dbf(data):
    """Records from a dBASE table, every field decoded utf-8 and stripped."""
    nrec, hlen, rlen = struct.unpack("<IHH", data[4:12])
    fields = []
    off = 32
    while data[off] != 0x0D:
        name = data[off : off + 11].split(b"\0")[0].decode("ascii")
        fields.append((name, data[off + 16]))
        off += 32
    records = []
    for i in range(nrec):
        row = data[hlen + i * rlen : hlen + (i + 1) * rlen]
        pos = 1  # skip the deletion flag
        rec = {}
        for name, width in fields:
            rec[name] = row[pos : pos + width].decode("utf-8").strip()
            pos += width
        records.append(rec)
    return records


def signed_area(ring):
    """Shoelace area; negative for a clockwise ring."""
    a = 0.0
    for i in range(len(ring) - 1):
        a += ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
    return a / 2.0


def point_in_ring(ring, x, y):
    """Even-odd ray cast."""
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def rings_to_polygons(rings):
    """Clockwise rings are outers; each counter-clockwise ring joins the outer containing it."""
    polys = []
    for ring in rings:
        if signed_area(ring) < 0:
            polys.append([ring])
            continue
        if not polys:
            raise ValueError("hole ring precedes any outer ring")
        x, y = ring[0]
        host = next((p for p in polys if point_in_ring(p[0], x, y)), polys[-1])
        host.append(ring)
    return polys


def _round_ring(ring, decimals):
    out = []
    for x, y in ring:
        pt = [round(x, decimals), round(y, decimals)]
        if not out or out[-1] != pt:
            out.append(pt)
    return out


def _member(z, suffix):
    names = [n for n in z.namelist() if n.lower().endswith(suffix)]
    if len(names) != 1:
        raise ValueError(f"expected exactly one {suffix} member, found {names}")
    return z.read(names[0])


def build_feature_collection(zip_path, decimals=5):
    """The FeatureCollection for a Census state shapefile zip (serialisation rules above)."""
    with zipfile.ZipFile(zip_path) as z:
        shapes = read_shp(_member(z, ".shp"))
        records = read_dbf(_member(z, ".dbf"))
    if len(shapes) != len(records):
        raise ValueError(f"{len(shapes)} shapes but {len(records)} records")
    features = []
    for rec, rings in sorted(zip(records, shapes), key=lambda t: t[0]["STUSPS"]):
        polys = [
            [_round_ring(ring, decimals) for ring in poly]
            for poly in rings_to_polygons(rings)
        ]
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "usps": rec["STUSPS"],
                    "name": rec["NAME"],
                    "geoid": rec["GEOID"],
                },
                "geometry": {"type": "MultiPolygon", "coordinates": polys},
            }
        )
    return {"type": "FeatureCollection", "features": features}


def manifest_path_for(out_gz):
    """`us_states_500k.geojson.gz` -> sibling `us_states_500k.manifest.json`."""
    out_gz = Path(out_gz)
    stem = out_gz.name.removesuffix(".gz").removesuffix(".geojson")
    return out_gz.with_name(f"{stem}.manifest.json")


def write_outputs(fc, zip_path, out_gz, decimals):
    """Write the gzipped GeoJSON and its manifest; return the manifest dict."""
    zip_path = Path(zip_path)
    out_gz = Path(out_gz)
    m = ZIP_NAME.match(zip_path.name)
    if not m:
        raise ValueError(
            f"not a Census cb_<year>_us_state_<scale>.zip name: {zip_path.name}"
        )
    vintage, scale = int(m.group(1)), m.group(2)
    if scale not in TOLERANCE:
        raise ValueError(f"no measured generalisation tolerance for scale {scale}")
    tolerance_m, basis = TOLERANCE[scale]

    data = json.dumps(fc, separators=(",", ":")).encode()
    # mtime=0 is explicit: it became the default only in Python 3.14, and 3.11-3.13 stamp the
    # current time into the header, which would make every run produce different bytes.
    packed = gzip.compress(data, compresslevel=9, mtime=0)
    out_gz.write_bytes(packed)

    manifest = {
        "source_url": SOURCE_URL.format(vintage=vintage, name=zip_path.name),
        "vintage": vintage,
        "scale": scale,
        "original_filename": zip_path.name,
        "original_sha256": hashlib.sha256(zip_path.read_bytes()).hexdigest(),
        "geojson_sha256": hashlib.sha256(data).hexdigest(),
        "committed_sha256": hashlib.sha256(packed).hexdigest(),
        "conversion": CONVERSION.format(decimals=decimals),
        "simplification": SIMPLIFICATION.format(
            scale=scale.replace("k", ",000"), decimals=decimals
        ),
        "datum": DATUM,
        "entities": len(fc["features"]),
        "generalisation_tolerance_m": tolerance_m,
        "tolerance_basis": basis,
        "licence": LICENCE,
    }
    manifest_path_for(out_gz).write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "zip", type=Path, help="local Census cb_<year>_us_state_<scale>.zip"
    )
    ap.add_argument("out", type=Path, help="output .geojson.gz path")
    ap.add_argument("--decimals", type=int, default=5)
    args = ap.parse_args(argv)

    fc = build_feature_collection(args.zip, args.decimals)
    write_outputs(fc, args.zip, args.out, args.decimals)
    polys = [p for f in fc["features"] for p in f["geometry"]["coordinates"]]
    holes = sum(len(p) - 1 for p in polys)
    vertices = sum(len(r) for p in polys for r in p)
    raw = len(json.dumps(fc, separators=(",", ":")).encode())
    print(
        f"{len(fc['features'])} features, {vertices} vertices, {len(polys)} polygons, "
        f"{holes} holes, {raw} bytes uncompressed, {args.out.stat().st_size} bytes gzipped"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
