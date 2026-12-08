"""Standing census: the design fonts in docs/design/fonts/ are copied in once and must not drift.

Why: D-680 pins the font bytes like the brand SVGs. The design canvas and Phase 29 must use
exactly these bytes, so any re-export, re-subset or swap has to change SHA256SUMS and the pin
dict below in the same commit. This module pins the bytes, proves every woff2 is a woff2, that
each family ships its licence, that the total size stays in budget, and that the pre-push hook
arms match nothing in the text files.

The URL check (CR-01, 28-REVIEW) covers the woff2 files only. A WOFF2 keeps every table in
one Brotli-compressed stream, and OpenType name records are UTF-16BE, so a search of the raw
file bytes can never find a URL. The check parses the WOFF2 header and table directory in
Python, has node (zlib.brotliDecompressSync) decompress the table stream, and searches the
decompressed tables, plus any extended metadata block and the raw private block, for
http:// and https:// as ASCII and as UTF-16BE. Brotli is not in .venv, so node is required:
without it the check fails rather than passing vacuously. The positive controls plant a URL
INSIDE the name table, re-compress the stream with node and rebuild the WOFF2 header, then go
through the same helper. The OFL.txt files are licence text and do hold URLs; they are not
URL-checked.

Scope: every docs/design/fonts/**/*.woff2 and OFL.txt plus docs/design/fonts/SHA256SUMS and README.md.
Each absence claim is proven by a planted positive control through the SAME helper.
"""

import hashlib
import re
import shutil
import struct
import subprocess

import pytest
from conftest import REPO
from hookarms import scan_paths

FONTS = REPO / "docs" / "design" / "fonts"
WOFF2_MAGIC = b"wOF2"
MIN_TOTAL = 40_000
MAX_TOTAL = 200 * 1024

FONT_SHA256 = {
    "instrument-sans/OFL.txt": "9e27a72ed30eb49a08678f6a5d6ed98ec7ba5368f541637ee0683ec9134ef966",
    "instrument-sans/instrument-sans-latin-400.woff2": "2cc84738e790c9a6063cfcb9c988bffc683599b0c3cc6ca89d9e248b0a790c4d",
    "instrument-sans/instrument-sans-latin-600.woff2": "7a8bdcaeae6249109b34953b0925d012241f51aeb1dbf4ea9a085c7bd85190c8",
    "jetbrains-mono/OFL.txt": "30f0c136e3c88e422d0791acd97238870f9054a9729bc34cf2ff0d4ed8cac4ad",
    "jetbrains-mono/jetbrains-mono-latin-400.woff2": "c40a7b12edd30f1e8fa223e10c8769e3694c7ee27f3aa00b30c24bac37636c6c",
    "jetbrains-mono/jetbrains-mono-latin-600.woff2": "5b9097252476ffc5ff1f0356f9ebce22669b4f2107c362cb6068e29c2a1f8a53",
}


def _parse_sums(text):
    out = {}
    for line in text.splitlines():
        found = re.fullmatch(r"([0-9a-f]{64})  (\S+)", line.strip())
        if found:
            out[found.group(2)] = found.group(1)
    return out


def _font_files(root):
    found = list(root.rglob("*.woff2")) + list(root.rglob("OFL.txt"))
    return sorted(p.relative_to(root).as_posix() for p in found)


def _font_problems(root, pins):
    problems = []
    names = _font_files(root)
    if set(names) != set(pins):
        problems.append(f"file set drifted: {sorted(set(names) ^ set(pins))}")
    for name in names:
        if name not in pins:
            continue
        data = (root / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != pins[name]:
            problems.append(f"{name} drifted from its pin")
        if name.endswith(".woff2") and data[:4] != WOFF2_MAGIC:
            problems.append(f"{name} lacks the wOF2 magic")
    for directory in sorted({(root / n).parent for n in names if n.endswith(".woff2")}):
        if not (directory / "OFL.txt").is_file():
            problems.append(f"{directory.name} has no OFL.txt")
    return problems


WOFF2_HEADER = struct.Struct(">4s4sIHHIIHHIIIII")
# The WOFF2 known-table-tag list, indexed by the low six bits of a directory entry's flags.
_KNOWN_TAGS = (
    b"cmap", b"head", b"hhea", b"hmtx", b"maxp", b"name", b"OS/2", b"post",
    b"cvt ", b"fpgm", b"glyf", b"loca", b"prep", b"CFF ", b"VORG", b"EBDT",
    b"EBLC", b"gasp", b"hdmx", b"kern", b"LTSH", b"PCLT", b"VDMX", b"vhea",
    b"vmtx", b"BASE", b"GDEF", b"GPOS", b"GSUB", b"EBSC", b"JSTF", b"MATH",
    b"CBDT", b"CBLC", b"COLR", b"CPAL", b"SVG ", b"sbix", b"acnt", b"avar",
    b"bdat", b"bloc", b"bsln", b"cvar", b"fdsc", b"feat", b"fmtx", b"fvar",
    b"gvar", b"hsty", b"just", b"lcar", b"mort", b"morx", b"opbd", b"prop",
    b"trak", b"Zapf", b"Silf", b"Glat", b"Gloc", b"Feat", b"Sill",
)
_BROTLI_SCRIPT = (
    "const mode = process.argv[1];"
    "const chunks = [];"
    'process.stdin.on("data", (d) => chunks.push(d)).on("end", () => {'
    "const zlib = require('node:zlib');"
    "const input = Buffer.concat(chunks);"
    'const out = mode === "d" ? zlib.brotliDecompressSync(input) : zlib.brotliCompressSync(input);'
    "process.stdout.write(out);"
    "});"
)


def _node():
    node = shutil.which("node")
    if node is None:
        raise AssertionError("node is not on PATH; the WOFF2 URL check would be vacuous")
    return node


def _brotli(mode, data):
    """Brotli through node's zlib: mode "d" decompresses, "c" compresses."""
    try:
        run = subprocess.run(
            [_node(), "-e", _BROTLI_SCRIPT, mode],
            input=data,
            capture_output=True,
            check=False,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        raise AssertionError("node brotli timed out") from None
    if run.returncode != 0:
        raise AssertionError(f"node brotli exited {run.returncode}")
    return run.stdout


def _base128(data, pos):
    value = 0
    for i in range(5):
        byte = data[pos + i]
        if i == 0 and byte == 0x80:
            raise ValueError("UIntBase128 with a leading zero")
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            return value, pos + i + 1
    raise ValueError("UIntBase128 longer than five bytes")


def _woff2_layout(data):
    """Header fields, the table directory [(tag, stream length)] and the stream offset."""
    if len(data) < WOFF2_HEADER.size or data[:4] != WOFF2_MAGIC:
        raise ValueError("not a WOFF2 file")
    header = dict(
        zip(
            (
                "signature", "flavor", "length", "num_tables", "reserved", "sfnt_size",
                "compressed_size", "major", "minor", "meta_offset", "meta_length",
                "meta_orig_length", "priv_offset", "priv_length",
            ),
            WOFF2_HEADER.unpack_from(data),
        )
    )
    if header["flavor"] == b"ttcf":
        raise ValueError("WOFF2 collections are not handled")
    pos, tables = WOFF2_HEADER.size, []
    for _ in range(header["num_tables"]):
        flags = data[pos]
        pos += 1
        if flags & 0x3F == 0x3F:
            tag = data[pos:pos + 4]
            pos += 4
        else:
            tag = _KNOWN_TAGS[flags & 0x3F]
        length, pos = _base128(data, pos)
        transform = flags >> 6
        transformed = transform == 0 if tag in (b"glyf", b"loca") else transform != 0
        if transformed:
            length, pos = _base128(data, pos)
        tables.append((tag, length))
    return header, tables, pos


def _woff2_decoded_blocks(data):
    """Every block a WOFF2 can carry text in, decompressed: tables, metadata, private data."""
    header, _tables, start = _woff2_layout(data)
    stream = data[start:start + header["compressed_size"]]
    if len(stream) != header["compressed_size"]:
        raise ValueError("table stream is truncated")
    blocks = [_brotli("d", stream)]
    if header["meta_length"]:
        meta = data[header["meta_offset"]:header["meta_offset"] + header["meta_length"]]
        blocks.append(_brotli("d", meta))
    if header["priv_length"]:
        blocks.append(data[header["priv_offset"]:header["priv_offset"] + header["priv_length"]])
    return blocks


URL_NEEDLES = [
    (f"{text} ({encoding})", text.encode(encoding))
    for text in ("http://", "https://")
    for encoding in ("ascii", "utf-16-be")
]


def _egress_problems(data):
    """Each URL needle found in the decompressed WOFF2 tables, metadata or private block."""
    blocks = _woff2_decoded_blocks(data)
    return [f"contains {label}" for label, needle in URL_NEEDLES if any(needle in b for b in blocks)]


def _plant_in_name_table(data, find, plant):
    """A rebuilt WOFF2 whose name table has `find` overwritten in place by `plant`.

    The table stream is decompressed, the bytes are replaced inside the name table only (same
    length, so the table directory stays valid), the stream is re-compressed with node and the
    header's length and compressed-size fields are rewritten. Nothing is appended in plaintext.
    """
    assert len(find) == len(plant)
    header, tables, start = _woff2_layout(data)
    assert header["meta_length"] == 0 and header["priv_length"] == 0
    stream = bytearray(_brotli("d", data[start:start + header["compressed_size"]]))
    offset = 0
    for tag, length in tables:
        if tag == b"name":
            break
        offset += length
    else:
        raise AssertionError("no name table")
    name_end = offset + dict(tables)[b"name"]
    at = stream.find(find, offset, name_end)
    assert at >= 0, "the record to overwrite is not in the name table"
    stream[at:at + len(plant)] = plant
    compressed = _brotli("c", bytes(stream))
    body = data[WOFF2_HEADER.size:start] + compressed
    body += b"\x00" * (-len(body) % 4)
    fields = list(WOFF2_HEADER.unpack_from(data))
    fields[2] = WOFF2_HEADER.size + len(body)
    fields[6] = len(compressed)
    return WOFF2_HEADER.pack(*fields) + body


def _size_problems(total):
    if MIN_TOTAL < total <= MAX_TOTAL:
        return []
    return [f"total {total} outside {MIN_TOTAL}..{MAX_TOTAL}"]


def _woff2s(root=FONTS):
    return sorted(root.rglob("*.woff2"))


def _copy(tmp_path):
    dest = tmp_path / "fonts"
    shutil.copytree(FONTS, dest)
    return dest


def test_font_files_match_their_pins():
    assert _font_problems(FONTS, FONT_SHA256) == []
    parsed = _parse_sums((FONTS / "SHA256SUMS").read_text())
    assert parsed == FONT_SHA256, "docs/design/fonts/SHA256SUMS and FONT_SHA256 disagree"


def test_the_pin_check_passes_on_a_clean_copy(tmp_path):
    assert _font_problems(_copy(tmp_path), FONT_SHA256) == []


def test_a_planted_wrong_byte_is_reported(tmp_path):
    copy = _copy(tmp_path)
    target = copy / "instrument-sans" / "instrument-sans-latin-400.woff2"
    data = bytearray(target.read_bytes())
    data[-1] ^= 0x01
    target.write_bytes(bytes(data))
    problems = _font_problems(copy, FONT_SHA256)
    assert any("drifted from its pin" in p for p in problems), problems


def test_a_planted_missing_magic_is_reported(tmp_path):
    copy = _copy(tmp_path)
    target = copy / "jetbrains-mono" / "jetbrains-mono-latin-600.woff2"
    target.write_bytes(b"XXXX" + target.read_bytes()[4:])
    problems = _font_problems(copy, FONT_SHA256)
    assert any("lacks the wOF2 magic" in p for p in problems), problems


def test_a_planted_extra_woff2_is_reported(tmp_path):
    copy = _copy(tmp_path)
    (copy / "jetbrains-mono" / "extra.woff2").write_bytes(WOFF2_MAGIC + b"\x00" * 8)
    problems = _font_problems(copy, FONT_SHA256)
    assert any("file set drifted" in p for p in problems), problems


def test_a_family_without_its_licence_is_reported(tmp_path):
    copy = _copy(tmp_path)
    (copy / "instrument-sans" / "OFL.txt").unlink()
    problems = _font_problems(copy, FONT_SHA256)
    assert any("has no OFL.txt" in p for p in problems), problems


FAMILY_NAMES = {"instrument-sans": "Instrument Sans", "jetbrains-mono": "JetBrains Mono"}


def test_woff2_files_carry_no_url():
    files = _woff2s()
    assert len(files) == 4
    for path in files:
        data = path.read_bytes()
        assert _egress_problems(data) == [], path.name
        # Not vacuous: the helper searched real decompressed tables, sized as the directory
        # says, holding the family name as the UTF-16BE text a name record stores.
        _header, tables, _start = _woff2_layout(data)
        blocks = _woff2_decoded_blocks(data)
        assert len(blocks[0]) == sum(length for _tag, length in tables), path.name
        assert FAMILY_NAMES[path.parent.name].encode("utf-16-be") in blocks[0], path.name



@pytest.mark.parametrize("label, needle", URL_NEEDLES)
def test_the_url_check_sees_a_url_planted_inside_the_name_table(label, needle):
    source = FONTS / "instrument-sans" / "instrument-sans-latin-400.woff2"
    original = source.read_bytes()
    family = FAMILY_NAMES["instrument-sans"].encode("utf-16-be")
    planted = _plant_in_name_table(original, family[: len(needle)], needle)
    assert planted != original
    # The URL is inside the compressed stream: the raw file bytes do not show it, which is
    # exactly why a raw-byte search was vacuous.
    assert needle not in planted
    assert _egress_problems(planted) == [f"contains {label}"]


def test_the_url_check_fails_loudly_without_node(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    with pytest.raises(AssertionError, match="node is not on PATH"):
        _egress_problems(_woff2s()[0].read_bytes())


def test_total_size_is_inside_the_budget():
    total = sum(len(p.read_bytes()) for p in _woff2s())
    assert _size_problems(total) == [], total


def test_the_size_check_sees_planted_totals():
    assert _size_problems(MIN_TOTAL) != []
    assert _size_problems(MAX_TOTAL + 1) != []
    assert _size_problems(MIN_TOTAL + 1) == []
    assert _size_problems(MAX_TOTAL) == []


def _mac_shaped():
    """A MAC-shaped string built at runtime so this file holds no such literal."""
    octets = [format(0x02 + i * 0x11, "02x") for i in range(6)]
    return ":".join(octets)


def test_font_text_files_are_clean_against_the_hook_arms(tmp_path):
    relative = [
        (FONTS / name).relative_to(REPO)
        for name in ("README.md", "SHA256SUMS", "instrument-sans/OFL.txt", "jetbrains-mono/OFL.txt")
    ]
    assert scan_paths(relative) == {}, "hook arms match a font text file"

    probe = tmp_path / "probe.txt"
    probe.write_text(f"{_mac_shaped()}\n")
    assert scan_paths([probe.name], root=tmp_path) == {probe.name: [1]}, (
        "the scan did not report a MAC-shaped control, so it would pass vacuously"
    )
