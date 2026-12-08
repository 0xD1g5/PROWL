"""Strip every metadata chunk from PNG files, keeping only the chunks needed to draw them.

Only the chunk types in KEEP survive: the drawing chunks (IHDR, PLTE, tRNS, IDAT, IEND) and the
colour chunks sRGB, gAMA and cHRM. Those three are rendering instructions with no identifying
content, and dropping them could shift how a viewer draws the pixels (WR-02, 28-REVIEW). Each
has a fixed size (sRGB 1 byte, gAMA 4, cHRM 32); a colour chunk of any other length could hide a
path or address, so it is refused (exit 2), not kept (R-28-01). Every other chunk, such as
tEXt, iTXt, zTXt, eXIf, tIME and pHYs, is dropped. D-685 requires exported mockups to carry no
metadata ahead of the Phase 30 PUB-03 image-metadata scan; the pre-push guard skips binaries,
so this script and tests/test_design_mockups.py are the only check.

An iCCP chunk (an embedded ICC profile) is dropped only when the profile is sRGB-equivalent:
RGB, with sRGB's colorants and tone curves. An untagged PNG is drawn as sRGB, so dropping such a
profile changes nothing. A file with any other profile, such as Display P3, is refused (exit 2):
dropping the profile would make viewers read wide-gamut pixels as sRGB. Convert such a file to
sRGB, then strip it.

Run from the repo root:  python3 scripts/strip_png_metadata.py docs/design/mockups/*.png

Idempotent: a file that is already clean prints "already clean" and is left byte-identical.
A file that is not a PNG, holds a corrupt chunk, a non-sRGB ICC profile or a colour chunk of
the wrong length, or cannot be written is refused (exit 2) and left as it was, with no
temporary file behind; the remaining files on the command line are still processed.
"""

from __future__ import annotations

import contextlib
import os
import struct
import sys
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOCKUPS = ROOT / "docs" / "design" / "mockups"

KEEP = {b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND", b"sRGB", b"gAMA", b"cHRM"}
# PNG spec payload sizes of the colour chunks that survive; any other size is refused (R-28-01).
COLOUR_LENGTHS = {b"sRGB": 1, b"gAMA": 4, b"cHRM": 32}
SIG = bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])

# sRGB's colorants as an ICC profile stores them (D50-adapted), and how far a matching profile
# may differ. Display P3 and Adobe RGB differ by more than 0.05 in red X alone.
SRGB_COLORANTS = {
    b"rXYZ": (0.4361, 0.2225, 0.0139),
    b"gXYZ": (0.3851, 0.7169, 0.0971),
    b"bXYZ": (0.1431, 0.0606, 0.7141),
}
COLORANT_TOLERANCE = 0.003
# Where the tone curves are compared with sRGB's, and how far they may differ. ITU-709 shares
# sRGB's colorants but not its curve, so the curve is checked too.
TRC_POINTS = (0.02, 0.1, 0.25, 0.5, 0.75, 0.95)
TRC_TOLERANCE = 0.01
# Parameter counts of the ICC parametricCurveType function types 0 to 4.
PARA_COUNTS = {0: 1, 1: 3, 2: 4, 3: 5, 4: 7}


def chunks(data: bytes) -> Iterator[tuple[bytes, bytes]]:
    """Yield (type, payload) for every chunk, validating signature, bounds and CRC32."""
    if data[: len(SIG)] != SIG:
        raise ValueError("offset 0: not a PNG (bad signature)")
    pos = len(SIG)
    while pos < len(data):
        if pos + 8 > len(data):
            raise ValueError(f"offset {pos}: truncated chunk header")
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        ctype = data[pos + 4 : pos + 8]
        end = pos + 8 + length + 4
        if end > len(data):
            raise ValueError(
                f"offset {pos}: chunk {ctype!r} runs past the end of the file"
            )
        payload = data[pos + 8 : pos + 8 + length]
        (crc,) = struct.unpack(">I", data[end - 4 : end])
        if zlib.crc32(ctype + payload) & 0xFFFFFFFF != crc:
            raise ValueError(f"offset {pos}: CRC mismatch in chunk {ctype!r}")
        yield ctype, payload
        pos = end


def _srgb_eotf(x: float) -> float:
    return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4


def _tone_curve(tag: bytes) -> Callable[[float], float] | None:
    """The function an ICC curv or para tag describes, or None if it is neither."""
    kind = tag[:4]
    if kind == b"curv" and len(tag) >= 12:
        (n,) = struct.unpack(">I", tag[8:12])
        if n == 0:
            return lambda x: x
        if n == 1 and len(tag) >= 14:
            (gamma,) = struct.unpack(">H", tag[12:14])
            return lambda x: x ** (gamma / 256)
        if n < 2 or len(tag) < 12 + 2 * n:
            return None
        table = [v / 65535 for v in struct.unpack(f">{n}H", tag[12 : 12 + 2 * n])]

        def lookup(x: float) -> float:
            pos = x * (n - 1)
            i = min(int(pos), n - 2)
            return table[i] + (table[i + 1] - table[i]) * (pos - i)

        return lookup
    if kind == b"para" and len(tag) >= 12:
        (ftype,) = struct.unpack(">H", tag[8:10])
        count = PARA_COUNTS.get(ftype)
        if count is None or len(tag) < 12 + 4 * count:
            return None
        p = [v / 65536 for v in struct.unpack(f">{count}i", tag[12 : 12 + 4 * count])]
        g = p[0]
        if ftype == 0:
            return lambda x: x**g
        a, b = p[1], p[2]
        if a == 0:
            return None
        if ftype == 1:
            return lambda x: (a * x + b) ** g if x >= -b / a else 0.0
        if ftype == 2:
            return lambda x: (a * x + b) ** g + p[3] if x >= -b / a else p[3]
        c, d = p[3], p[4]
        if ftype == 3:
            return lambda x: (a * x + b) ** g if x >= d else c * x
        e, f = p[5], p[6]
        return lambda x: (a * x + b) ** g + e if x >= d else c * x + f
    return None


def icc_problem(payload: bytes) -> str | None:
    """None when an iCCP payload holds an sRGB-equivalent profile, else why it does not."""
    _name, sep, rest = payload.partition(b"\x00")
    if not sep or not rest or rest[0] != 0:
        return "iCCP chunk is malformed"
    try:
        profile = zlib.decompress(rest[1:])
    except zlib.error:
        return "iCCP profile does not decompress"
    if len(profile) < 132 or profile[36:40] != b"acsp":
        return "iCCP does not hold an ICC profile"
    if profile[16:20] != b"RGB ":
        return "ICC profile is not RGB"
    (count,) = struct.unpack(">I", profile[128:132])
    if 132 + 12 * count > len(profile):
        return "ICC tag table runs past the profile"
    tags = {}
    for i in range(count):
        sig, off, size = struct.unpack(">4sII", profile[132 + 12 * i : 144 + 12 * i])
        if off + size > len(profile):
            return f"ICC tag {sig!r} runs past the profile"
        tags[sig] = profile[off : off + size]
    for sig, expected in SRGB_COLORANTS.items():
        tag = tags.get(sig, b"")
        if len(tag) < 20 or tag[:4] != b"XYZ ":
            return f"ICC profile has no {sig.decode()} colorant"
        found = [v / 65536 for v in struct.unpack(">3i", tag[8:20])]
        if any(abs(x - y) > COLORANT_TOLERANCE for x, y in zip(found, expected)):
            return f"ICC {sig.decode()} colorant is not sRGB's"
    for sig in (b"rTRC", b"gTRC", b"bTRC"):
        curve = _tone_curve(tags.get(sig, b""))
        if curve is None:
            return f"ICC profile has no usable {sig.decode()} tone curve"
        try:
            off_curve = any(
                abs(curve(x) - _srgb_eotf(x)) > TRC_TOLERANCE for x in TRC_POINTS
            )
        except (ArithmeticError, ValueError, TypeError):
            return f"ICC {sig.decode()} tone curve does not evaluate"
        if off_curve:
            return f"ICC {sig.decode()} tone curve is not sRGB's"
    return None


def colour_problem(ctype: bytes, payload: bytes) -> str | None:
    """None when a chunk is not a colour chunk or has its fixed size, else why it does not."""
    expected = COLOUR_LENGTHS.get(ctype)
    if expected is None or len(payload) == expected:
        return None
    name = ctype.decode("ascii", "replace")
    return f"colour chunk {name} is {len(payload)} bytes, not {expected}"


def _chunk_bytes(ctype: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", crc)


def strip(data: bytes) -> bytes:
    """Return the PNG with only the KEEP chunks.

    Refuse a non-sRGB ICC profile and a colour chunk (sRGB, gAMA, cHRM) of the wrong length.
    """
    kept = []
    for ctype, payload in chunks(data):
        colour = colour_problem(ctype, payload)
        if colour is not None:
            raise ValueError(
                f"{colour}: a colour chunk may carry only its fixed-size value"
            )
        if ctype == b"iCCP":
            problem = icc_problem(payload)
            if problem is not None:
                raise ValueError(
                    f"non-sRGB ICC profile ({problem}): convert to sRGB before stripping"
                )
        if ctype in KEEP:
            kept.append(_chunk_bytes(ctype, payload))
    return SIG + b"".join(kept)


def size(data: bytes) -> tuple[int, int]:
    """(width, height) from IHDR."""
    if data[: len(SIG)] != SIG or data[12:16] != b"IHDR":
        raise ValueError("offset 12: IHDR is not the first chunk")
    return struct.unpack(">II", data[16:24])


def main(argv: list[str] | None = None) -> int:
    paths = sys.argv[1:] if argv is None else argv
    status = 0
    for name in paths:
        path = Path(name)
        try:
            data = path.read_bytes()
            dropped = [t for t, _ in chunks(data) if t not in KEEP]
            out = strip(data)
        except (ValueError, OSError) as exc:
            print(f"REFUSING: {path}: {exc}", file=sys.stderr)
            status = 2
            continue
        if out == data:
            print(f"already clean: {path.name}")
            continue
        tmp = path.with_name(path.name + ".tmp")
        try:
            tmp.write_bytes(out)
            os.replace(tmp, path)
        except OSError as exc:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
            print(f"REFUSING: {path}: {exc}", file=sys.stderr)
            status = 2
            continue
        types = ", ".join(t.decode("ascii", "replace") for t in dropped)
        print(f"stripped: {path.name} (dropped {types})")
    return status


if __name__ == "__main__":
    sys.exit(main())
