"""Generate the PROWL brand mark's P geometry (trail fixes, track path, sighting, ring, ghost).

This replaces the lost build_logo.py for the mark only. The Phase 15 artifact export drew the
P's bowl closing at 73% of cap height, which at the 24 px header reads as a D (todo
2026-10-11, Option 1, quick 261012-0tv). The bowl now closes at 55% of cap height (centreline
y 110.5 of 50.5..160); the 60-fix trail, the sighting point, the dashed error ring and the
hollow airodump point are re-fitted inside it. Everything else in the brand files (ROWL, colours,
title, desc) is still the artifact export.

Run from the repo root:  python3 scripts/build_brand_mark.py

Before writing, the script proves that the OLD parameters reproduce, substring for substring,
what the files hold today. If the NEW strings are already present it prints "already applied"
and exits 0. All geometry is in the 400-unit brand space (favicon: 32-unit space).
"""

from __future__ import annotations

import math
import sys
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRAND = ROOT / "docs" / "brand"
TRAIL_SVGS = [
    BRAND / n
    for n in (
        "prowl-mark.svg",
        "prowl-mark-dark.svg",
        "prowl-logo.svg",
        "prowl-logo-dark.svg",
        "prowl-logo-descriptor.svg",
        "prowl-logo-descriptor-dark.svg",
    )
]
FAVICON_SVGS = [
    BRAND / "prowl-favicon.svg",
    BRAND / "prowl-favicon-dark.svg",
    ROOT / "frontend" / "public" / "favicon.svg",
]
WORDMARK_TSX = ROOT / "frontend" / "src" / "components" / "Wordmark.tsx"

STEM_X = 62.0
Y_BOTTOM = 160.0
Y_TOP = 50.5
CHORDS = 180
N_FIXES = 60
STROKE = 21.0
RING_R = 15.0
RING_STROKE = 2.2
GHOST_R = 4.11
GHOST_STROKE = 1.46
SIGHT_R = 6.0

OLD = {
    "bar_end": 100.0,
    "radius": 40.0,
    "sighting": (106, 84),
    "ghost": (84, 108),
    "fav_d": "M9 29 V3 H15 A8.6 8.6 0 0 1 15 20.2 H9",
    "fav_dot": ("16.2", "11.6"),
}
NEW = {
    "bar_end": 110.0,
    "radius": 30.0,
    "sighting": (106, 80.5),
    "ghost": (82, 90),
    "fav_d": "M9 29 V3 H16.45 A7.15 7.15 0 0 1 16.45 17.3 H9",
    "fav_dot": ("16.2", "10.15"),
}


def fmt(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def num(v: float) -> str:
    return fmt(v)


def polyline(p: dict) -> list[tuple[float, float]]:
    r = p["radius"]
    cx = p["bar_end"]
    cy = Y_TOP + r
    pts = [(STEM_X, Y_BOTTOM), (STEM_X, Y_TOP), (cx, Y_TOP)]
    for j in range(1, CHORDS + 1):
        a = math.pi * j / CHORDS
        pts.append((cx + r * math.sin(a), cy - r * math.cos(a)))
    pts.append((STEM_X, Y_TOP + 2 * r))
    return pts


def fixes(p: dict) -> list[tuple[str, str]]:
    pts = polyline(p)
    cum = [0.0]
    for (x0, y0), (x1, y1) in pairwise(pts):
        cum.append(cum[-1] + math.hypot(x1 - x0, y1 - y0))
    total = cum[-1]
    out = []
    seg = 0
    for i in range(N_FIXES):
        s = total * i / (N_FIXES - 1)
        while seg < len(pts) - 2 and cum[seg + 1] < s:
            seg += 1
        length = cum[seg + 1] - cum[seg]
        t = 0.0 if length == 0 else (s - cum[seg]) / length
        t = min(max(t, 0.0), 1.0)
        (x0, y0), (x1, y1) = pts[seg], pts[seg + 1]
        out.append((fmt(x0 + (x1 - x0) * t), fmt(y0 + (y1 - y0) * t)))
    return out


def track_d(p: dict) -> str:
    fx = fixes(p)
    return "M" + " ".join(fx[0]) + "".join(" L" + " ".join(f) for f in fx[1:])


def mask_run(p: dict) -> str:
    return "".join(
        f'<circle cx="{x}" cy="{y}" r="1.7" fill="#000"></circle>' for x, y in fixes(p)
    )


def mark_geometry(p: dict) -> dict[str, str]:
    gx, gy = p["ghost"]
    sx, sy = p["sighting"]
    return {
        "mask": mask_run(p),
        "path_d": track_d(p),
        "ghost": f'cx="{num(gx)}" cy="{num(gy)}" r="4.11"',
        "ring": f'cx="{num(sx)}" cy="{num(sy)}" r="15"',
        "sighting": f'cx="{num(sx)}" cy="{num(sy)}" r="6"',
    }


def favicon_geometry(p: dict) -> dict[str, str]:
    x, y = p["fav_dot"]
    return {"d": p["fav_d"], "dot": f'cx="{x}" cy="{y}" r="3.3"'}


def _seg_dist(px: float, py: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    t = min(max(t, 0.0), 1.0)
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _dist_to_track(px: float, py: float, p: dict) -> float:
    pts = [(float(x), float(y)) for x, y in fixes(p)]
    return min(_seg_dist(px, py, a, b) for a, b in pairwise(pts))


def clearances(p: dict) -> dict[str, float]:
    sx, sy = p["sighting"]
    gx, gy = p["ghost"]
    ring_outer = RING_R + RING_STROKE / 2
    ghost_outer = GHOST_R + GHOST_STROKE / 2
    half = STROKE / 2
    fx = float(p["fav_dot"][0])
    fy = float(p["fav_dot"][1])
    # favicon bowl: inner span between the top bar and the bottom bar (stroke 4.6, centrelines
    # y 3 and the bowl bottom); dot margin is the smaller gap to either inner edge.
    bottom = float(p["fav_d"].split(" A")[1].split(" ")[6])
    inner_top = 3 + 4.6 / 2
    inner_bot = bottom - 4.6 / 2
    return {
        "ring_to_stroke": _dist_to_track(sx, sy, p) - half - ring_outer,
        "ghost_to_stroke": _dist_to_track(gx, gy, p) - half - ghost_outer,
        "ghost_to_ring": math.hypot(gx - sx, gy - sy) - ring_outer - ghost_outer,
        "favicon_dot_margin": min(fy - 3.3 - inner_top, inner_bot - (fy + 3.3)),
        "spacing": _spacing(p),
        "fav_dot_x": fx,
    }


def _spacing(p: dict) -> float:
    pts = polyline(p)
    total = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in pairwise(pts))
    return total / (N_FIXES - 1)


def _tsx_fixes_block(p: dict) -> str:
    pairs = [f"[{x}, {y}]" for x, y in fixes(p)]
    lines = ["  " + ", ".join(pairs[i : i + 6]) + "," for i in range(0, len(pairs), 6)]
    return "\n".join(lines)


def _replacements(old: dict, new: dict) -> dict[Path, list[tuple[str, str]]]:
    og, ng = mark_geometry(old), mark_geometry(new)
    trail = [(og[k], ng[k]) for k in ("mask", "path_d", "ghost", "ring", "sighting")]
    ofv, nfv = favicon_geometry(old), favicon_geometry(new)
    fav = [(ofv["d"], nfv["d"]), (ofv["dot"], nfv["dot"])]
    tsx = [
        (_tsx_fixes_block(old), _tsx_fixes_block(new)),
        (og["path_d"], ng["path_d"]),
        (og["ghost"], ng["ghost"]),
        (og["ring"], ng["ring"]),
        (og["sighting"], ng["sighting"]),
    ]
    out: dict[Path, list[tuple[str, str]]] = {}
    for f in TRAIL_SVGS:
        out[f] = trail
    for f in FAVICON_SVGS:
        out[f] = fav
    out[WORDMARK_TSX] = tsx
    return out


def main() -> int:
    old_to_new = _replacements(OLD, NEW)
    texts = {f: f.read_bytes().decode("utf-8") for f in old_to_new}

    # Already applied?
    if all(all(n in texts[f] for _, n in reps) for f, reps in old_to_new.items()) and not any(
        o in texts[f] for f, reps in old_to_new.items() for o, _ in reps
    ):
        print("already applied")
        return 0

    # (1) The OLD parameters must reproduce what the files hold today.
    for f, reps in old_to_new.items():
        for o, _ in reps:
            if texts[f].count(o) != 1:
                print(f"REFUSING: old geometry not reproduced exactly once in {f}", file=sys.stderr)
                return 1

    # (2) NEW clearances.
    fx = fixes(NEW)
    assert len(fx) == 60, len(fx)
    assert (fx[0][0], fx[0][1]) == ("62", "160"), fx[0]
    assert (fx[-1][0], fx[-1][1]) == ("62", "110.5"), fx[-1]
    c = clearances(NEW)
    assert c["ring_to_stroke"] >= 3.0, c
    assert c["ghost_to_stroke"] >= 3.0, c
    assert c["ghost_to_ring"] >= 3.0, c
    assert c["favicon_dot_margin"] >= 1.0, c
    print(f"fixes: {len(fx)}, spacing: {c['spacing']:.3f} (old {_spacing(OLD):.3f})")
    print(f"ring outer edge to stroke inner edge: {c['ring_to_stroke']:.2f}")
    print(f"ghost outer edge to stroke inner edge: {c['ghost_to_stroke']:.2f}")
    print(f"ghost to ring gap: {c['ghost_to_ring']:.2f}")
    print(f"favicon dot margin: {c['favicon_dot_margin']:.2f}")
    oc = clearances(OLD)
    print(
        f"(old: ring {oc['ring_to_stroke']:.2f}, ghost {oc['ghost_to_stroke']:.2f}, "
        f"ghost-ring {oc['ghost_to_ring']:.2f})"
    )

    # (3)-(5) write.
    for f, reps in old_to_new.items():
        t = texts[f]
        for o, n in reps:
            t = t.replace(o, n)
        f.write_bytes(t.encode("utf-8"))
    print(f"rewrote {len(old_to_new)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
