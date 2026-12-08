"""Tests for the PROWL.app build (scripts/build_app.sh) and its PNG alpha helper.

What is proven: the helper reads 8-bit PNGs across every filter type and refuses
unsupported encodings; the build script runs its steps in the D-393 order with
codesign as the last write; a real build produces a sealed, ad-hoc signed bundle
whose plist carries the repo path; and no tracked file outside .planning/ carries
this machine's repo root, home directory or login name (D-394).
"""

import getpass
import hashlib
import importlib.util
import os
import pathlib
import re
import shutil
import socket
import struct
import subprocess
import zlib

import pytest
from conftest import PROWL_BIN, REPO
from hookarms import scan_paths

HELPER = REPO / "scripts" / "launcher" / "png_min_alpha.py"
BUILD = REPO / "scripts" / "build_app.sh"
MARK = REPO / "docs" / "brand" / "prowl-mark-dark.svg"

_spec = importlib.util.spec_from_file_location("png_min_alpha", HELPER)
png_min_alpha = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(png_min_alpha)


def _chunk(kind, body):
    crc = zlib.crc32(kind + body) & 0xFFFFFFFF
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc)


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _png(rows, ctype=6, filters=None, depth=8, interlace=0):
    """Encode ``rows`` (lists of pixel tuples) as a PNG using per-row filters."""
    width = len(rows[0])
    bpp = len(rows[0][0])
    prev = bytes(width * bpp)
    out = b""
    for n, row in enumerate(rows):
        cur = bytes(v for px in row for v in px)
        ft = filters[n] if filters else 0
        enc = bytearray()
        for i, v in enumerate(cur):
            a = cur[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            pred = (0, a, b, (a + b) // 2, _paeth(a, b, c))[ft]
            enc.append((v - pred) & 255)
        out += bytes([ft]) + bytes(enc)
        prev = cur
    ihdr = struct.pack(">IIBBBBB", width, len(rows), depth, ctype, 0, 0, interlace)
    return (
        png_min_alpha.SIGNATURE
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(out))
        + _chunk(b"IEND", b"")
    )


def _grid(alpha_at=None, value=255):
    rows = []
    for y in range(3):
        rows.append(
            [
                (10 * y, 20 + x, 30, (alpha_at[1] if alpha_at and alpha_at[0] == (x, y) else 255))
                for x in range(3)
            ]
        )
    return rows


def test_png_min_alpha_opaque_rgba(tmp_path):
    p = tmp_path / "a.png"
    p.write_bytes(_png(_grid()))
    assert png_min_alpha.min_alpha(p) == 255


def test_png_min_alpha_finds_one_transparent_pixel(tmp_path):
    p = tmp_path / "a.png"
    p.write_bytes(_png(_grid(((1, 1), 0))))
    assert png_min_alpha.min_alpha(p) == 0


def test_png_min_alpha_unfilters_sub_up_average_paeth(tmp_path):
    rows = _grid(((2, 2), 7))
    rows = rows + [[(200 - x, 100 + x, 50, 255) for x in range(3)]]
    p = tmp_path / "a.png"
    p.write_bytes(_png(rows, filters=[1, 2, 3, 4]))
    assert png_min_alpha.min_alpha(p) == 7


def test_png_min_alpha_rgb_is_opaque(tmp_path):
    rows = [[(1, 2, 3), (4, 5, 6)], [(7, 8, 9), (10, 11, 12)]]
    p = tmp_path / "a.png"
    p.write_bytes(_png(rows, ctype=2))
    assert png_min_alpha.min_alpha(p) == 255


def test_png_min_alpha_rejects_unsupported(tmp_path):
    p = tmp_path / "a.png"
    p.write_bytes(_png(_grid(), interlace=1))
    with pytest.raises(ValueError):
        png_min_alpha.min_alpha(p)
    p.write_bytes(_png(_grid(), depth=16))
    with pytest.raises(ValueError):
        png_min_alpha.min_alpha(p)


# --- build script ----------------------------------------------------------------------


def _code_lines():
    out = []
    for n, line in enumerate(BUILD.read_text(encoding="utf-8").splitlines()):
        s = line.strip()
        if not s or s.startswith(("#", "echo")):
            continue
        out.append((n, s))
    return out


def test_build_script_static_order():
    assert subprocess.run(["bash", "-n", str(BUILD)], check=False).returncode == 0
    assert os.access(BUILD, os.X_OK)
    lines = _code_lines()
    needles = [
        "swiftc",
        "plutil -create",
        "sips ",
        "iconutil",
        "codesign --force --sign -",
        "codesign --verify --deep --strict",
    ]
    firsts = []
    for needle in needles:
        idx = [n for n, s in lines if needle in s]
        assert idx, needle
        firsts.append(idx[0])
    assert firsts == sorted(set(firsts))
    seal = firsts[4]
    for n, s in lines:
        if n > seal:
            assert not re.match(r"(plutil|sips|iconutil|cp|mv|touch|ditto)\b", s), s
    rms = [s for _, s in lines if "rm -rf" in s]
    assert len(rms) == 2  # the bundle and the trap's temp dir
    assert any(re.search(r'rm -rf "\$APP"', s) for s in rms)
    assert any("trap" in s and '"$TMP"' in s for s in rms)


@pytest.mark.skipif(
    shutil.which("swiftc") is None or not PROWL_BIN.exists(),
    reason="needs swiftc and .venv/bin/prowl",
)
def test_build_app_into_tmp(tmp_path):
    before = hashlib.sha256(MARK.read_bytes()).hexdigest()
    r = subprocess.run(
        ["bash", str(BUILD), str(tmp_path)],
        capture_output=True, text=True, timeout=600, check=False,
    )
    assert r.returncode == 0, r.stderr
    app = tmp_path / "PROWL.app"
    plist = app / "Contents" / "Info.plist"

    def extract(key):
        return subprocess.run(
            ["plutil", "-extract", key, "raw", "-o", "-", str(plist)],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

    assert subprocess.run(["plutil", "-lint", str(plist)], check=False,
                          capture_output=True).returncode == 0
    assert extract("PROWLRepo") == os.path.realpath(REPO)
    assert extract("CFBundleIdentifier") == "local.prowl.launcher"
    assert extract("LSMinimumSystemVersion") == "14.0"
    assert extract("CFBundleIconFile") == "prowl"
    icns = app / "Contents" / "Resources" / "prowl.icns"
    assert icns.exists() and icns.stat().st_size > 0
    assert subprocess.run(
        ["codesign", "--verify", "--deep", "--strict", str(app)],
        capture_output=True, check=False,
    ).returncode == 0
    dv = subprocess.run(["codesign", "-dv", str(app)], capture_output=True, text=True,
                        check=False)
    assert "adhoc" in dv.stderr
    vt = subprocess.run(["vtool", "-show-build", str(app / "Contents/MacOS/PROWL")],
                        capture_output=True, text=True, check=False)
    assert "minos 14.0" in vt.stdout
    xa = subprocess.run(["xattr", "-l", str(app)], capture_output=True, text=True,
                        check=False)
    assert "com.apple.quarantine" not in xa.stdout
    assert hashlib.sha256(MARK.read_bytes()).hexdigest() == before


def test_publish_ready_no_identity_in_tracked_files():
    listing = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-z"], capture_output=True, check=True
    ).stdout
    needles = {
        os.path.realpath(REPO): re.compile(re.escape(os.path.realpath(REPO))),
        str(pathlib.Path.home()): re.compile(re.escape(str(pathlib.Path.home()))),
        "login": re.compile(r"\b" + re.escape(getpass.getuser()) + r"\b"),
        # D-713: the host name, case-sensitive (pattern-map finding), read at run time.
        "host": re.compile(re.escape(socket.gethostname())),
    }
    scanned = 0
    hits = []
    for rel in listing.decode("utf-8", "surrogateescape").split("\0"):
        if not rel or rel.startswith(".planning/"):
            continue
        path = REPO / rel
        if not path.is_file():
            continue
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        scanned += 1
        for name, rx in needles.items():
            if rx.search(text):
                hits.append((rel, name if name in ("login", "host") else "root"))
    assert scanned > 100
    assert hits == []
    assert subprocess.run(
        ["git", "-C", str(REPO), "check-ignore", "-q", "build/app/PROWL.app"],
        check=False,
    ).returncode == 0
    assert scan_paths(["scripts/build_app.sh", "scripts/launcher/png_min_alpha.py"]) == {}
