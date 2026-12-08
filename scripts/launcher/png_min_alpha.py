"""Minimum alpha of an 8-bit PNG, stdlib only.

Why it exists: the icon build (D-393 amendment) must fail unless the rasterized
master is fully opaque, and sips gives no alpha statistic. This reads the
decoded pixels itself. It never writes anything.

Supported: 8-bit, non-interlaced, color types 2 (RGB, always opaque), 4 (gray
alpha) and 6 (RGBA). Anything else raises ValueError.
"""

import struct
import sys
import zlib

SIGNATURE = bytes([137, 80, 78, 71, 13, 10, 26, 10])
CHANNELS = {2: 3, 4: 2, 6: 4}


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _chunks(data):
    pos = len(SIGNATURE)
    while pos + 8 <= len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind = data[pos + 4 : pos + 8]
        yield kind, data[pos + 8 : pos + 8 + length]
        pos += 12 + length


def min_alpha(path):
    """Return the smallest alpha value over all pixels of the PNG at ``path``."""
    with open(path, "rb") as fh:
        data = fh.read()
    if data[: len(SIGNATURE)] != SIGNATURE:
        raise ValueError("not a PNG")
    header = None
    idat = []
    for kind, body in _chunks(data):
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat.append(body)
    if header is None:
        raise ValueError("missing IHDR")
    width, height, depth, ctype, _comp, _filt, interlace = header
    if depth != 8 or interlace != 0 or ctype not in CHANNELS:
        raise ValueError("unsupported PNG encoding")
    bpp = CHANNELS[ctype]
    raw = zlib.decompress(b"".join(idat))
    stride = width * bpp
    if len(raw) != (stride + 1) * height:
        raise ValueError("bad PNG data length")
    prev = bytearray(stride)
    lowest = 255
    pos = 0
    for _ in range(height):
        ftype = raw[pos]
        line = bytearray(raw[pos + 1 : pos + 1 + stride])
        pos += 1 + stride
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if ftype == 0:
                add = 0
            elif ftype == 1:
                add = a
            elif ftype == 2:
                add = b
            elif ftype == 3:
                add = (a + b) // 2
            elif ftype == 4:
                add = _paeth(a, b, c)
            else:
                raise ValueError("bad PNG filter type")
            line[i] = (line[i] + add) & 255
        if ctype != 2:
            lowest = min(lowest, min(line[bpp - 1 :: bpp]))
        prev = line
    return lowest


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: png_min_alpha.py FILE.png", file=sys.stderr)
        return 2
    print(min_alpha(args[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
