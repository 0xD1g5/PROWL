"""Write the synthetic demo sessions the PROWL documentation is built on.

This is a developer tool for the docs, not part of PROWL's runtime. Run it once from
the repository root, naming a directory that git ignores:

    .venv/bin/python scripts/make_demo_session.py demo-session

It writes two session folders under that directory. ``demo-harbor-loop-airodump`` is the
clean harbor-loop drive (the D-686 fictional drive set): a 12.0 km closed loop of 21
minutes that exercises every position tier an airodump capture can have and every
security class the docs describe, and ingests with
``prowl ingest demo-session/demo-harbor-loop-airodump --strict`` at exit 0.
``demo-harbor-loop-broken`` is a deliberately broken one (no GPS track, one file that
fails its integrity check, a stub increment) used to show what the data-quality warnings
look like; it also carries the invented self access point.

Every figure the screens show for the clean drive comes out of the real engine from this
generator's input: the sighting times, the GPS fixes and the beacons are laid out so that
``prowl ingest`` itself produces the 13 networks, the 2 flagged estimates and the 1 network
with no position. Nothing is inserted into the database by hand.

Every value is invented. No byte comes from a real capture, from ``fixtures/`` or from a
database; the route is laid out by metre offsets from a whole-degree origin in open
country, and every address and name is built at runtime. The output is refused
unless git confirms it is ignored, so a screenshot session can never be committed by
accident. The source is shaped to pass the pre-push hook's content scan (guard 2): no
MAC-shaped literal, no coordinate with decimals. The self access point carries an
invented name that the generator adds as a demo-only row to the self-AP allowlist of the
``paired.db`` and ``docs.db`` it writes (D-731); ``engine/schema.sql`` is executed to
build those databases but is never read for names, so no real network name can reach the demo data.
"""

import argparse
import datetime as dt
import itertools
import math
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import demo_kismet

from backend import geo
from engine import ingest as engine_ingest
from engine.ingest import CAP_STUB_BYTES, sha256

#: The generator's own source files under ``scripts/``: the content scans cover each one.
SOURCE_FILES = ("make_demo_session.py", "demo_kismet.py")

#: Session names, and the stamp the collector would put in ``<name>-<stamp>.meta``.
DRIVE1_NAME = "demo-harbor-loop-airodump"
DRIVE2_NAME = "demo-harbor-loop-kismet"
BROKEN_NAME = "demo-harbor-loop-broken"
#: Every top-level entry the generator creates under the output directory. The gitignore
#: refusal checks each one, so a new session folder must be added here.
#: D-731: two seeded, empty databases. "Paired" is for the two harbor drives (the mockup
#: captures); "docs" is for those two plus the broken drive (the screenshots).
PAIRED_DB = "paired.db"
DOCS_DB = "docs.db"
OUTPUT_CHILDREN = (DRIVE1_NAME, DRIVE2_NAME, BROKEN_NAME, PAIRED_DB, DOCS_DB)
#: The invented ESSID of the self AP, added as a demo-only allowlist row in both databases.
#: It lives only in the broken drive (D-724), so the clean drive's figures stay exact.
DEMO_SELF_ESSID = "PROWL-DEMO-Lighthouse"
#: The broken drive's one client probes this invented name.
BROKEN_PROBE_ESSID = "PROWL-DEMO-PROBE-SLIP"
#: The access point only the broken drive's stub increment names. The engine skips the
#: stub, so it never reaches a database, but its CSV is still published (29-REVIEW WR-04).
BROKEN_STUB_ESSID = "PROWL-DEMO-STUB-ONLY"
#: The collector's default and the engine's current assumption: UTC-4.
DEFAULT_TZ_OFFSET_MIN = -240
#: Real UTC offsets run from UTC-12:00 to UTC+14:00 in steps of 15 minutes or more.
TZ_OFFSET_RANGE = (-720, 840)
#: The collector version label the session card reads from the ``.meta``.
COLLECTOR_LABEL = "airodump-ng 1.7"

#: Invented start of each drive, UTC. The CSV and log files carry local time derived from
#: it with the chosen offset, and so is the stamp in ``<name>-<stamp>.meta`` (the real
#: collector stamps the local wall-clock start, while ``start=`` is the same instant in
#: UTC). Drive 1 starts 2026-09-12 09:14 local at UTC-4; the broken drive is a later,
#: separate outing so the session list sorts it as a third card.
START = dt.datetime(2026, 9, 12, 13, 14, 0, tzinfo=dt.UTC)
BROKEN_START = dt.datetime(2026, 9, 26, 14, 5, 0, tzinfo=dt.UTC)
#: Drive 2 starts one week later, 2026-09-19 09:20 local at UTC-4, and lasts 1,200 s.
DRIVE2_START = dt.datetime(2026, 9, 19, 13, 20, 0, tzinfo=dt.UTC)


def stamp_for(offset_min, start=START):
    """The collector's filename stamp: the local wall-clock time of ``start`` at the offset."""
    local = start + dt.timedelta(minutes=offset_min)
    return local.strftime("%Y%m%d-%H%M%S")


def tz_offset_arg(text):
    """argparse type: whole minutes, a multiple of 15, within the real range of UTC offsets."""
    low, high = TZ_OFFSET_RANGE
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a whole number of minutes"
        ) from None
    if value % 15 != 0 or not low <= value <= high:
        raise argparse.ArgumentTypeError(
            f"{value} must be a multiple of 15 within {low}..{high} minutes"
        )
    return value


# --- the harbor loop: route, clock and GPS gaps ------------------------------------------

#: Drive length in seconds (21 minutes), and the closed loop in metres: four legs east,
#: north, west and south from the origin, as (heading in degrees, leg length in metres).
DURATION_S = 1260
LEGS = ((90, 3600), (0, 2400), (270, 3600), (180, 2400))
LOOP_M = sum(length for _, length in LEGS)

#: Whole-degree origin in open country, inside one US state. Whole numbers on purpose:
#: a decimal here would be a coordinate the pre-push scanner exists to refuse. The route
#: is every other position, as a metre offset from this point.
ORIGIN_LAT = 38
ORIGIN_LON = -98

#: Metres per degree of latitude.
M_PER_DEG = 111_320

#: The two GPS gaps, as ``(centre second, route metre at the centre, chord in decimetres)``.
#: The engine writes an interpolation radius of ``max(15, chord / 2)``, so the 31.4 m and
#: 47.4 m chords give the 15.7 m and 23.7 m radii the screens show as 16 m and 24 m.
#: Each gap is GAP_S seconds between the fixes either side of it. The car queues
#: (crawls) for the GAP_S seconds before the gap and across it, so the engine's
#: straightness gate (path over the preceding GAP_S seconds against the chord) reads about
#: 1, and a 30 m chord in 12 s is far under its speed gate. Read against
#: ``engine.interpolate`` thresholds, never restated.
GAP_S = 12
GAPS = ((167, 1500, 314), (550, 5100, 474))

#: The track starts late (the receiver is still acquiring a fix at the dock) and stops
#: early, so the first and last seconds of the capture have no fix within 2 s: those
#: sightings are the ones that stay unlocated. 1,235 seconds of coverage less the 22
#: seconds inside the two gaps leaves the 1,213 fixes.
FIRST_FIX_S = 13
LAST_FIX_S = 1247

#: The collector restarted airodump once, at this second: increment 01 ends and 02 begins.
RESTART_S = 700

#: Security classes as airodump spells them: (privacy, cipher, authentication).
SECURITY = {
    "wpa2": ("WPA2", "CCMP", "PSK"),
    "wpa3t": ("WPA3 WPA2", "CCMP", "SAE PSK"),
    "wpa3": ("WPA3", "CCMP", "SAE"),
    "wpa": ("WPA", "TKIP", "PSK"),
    "wep": ("WEP", "WEP", ""),
    "open": ("OPN", "", ""),
    "ent": ("WPA2", "CCMP", "MGT"),
}

#: Address families. Octets are joined at runtime with an index, so no full address is
#: ever written in this file. ``cisco`` and ``iana`` resolve to two different vendors;
#: ``random`` has the locally administered bit set (a randomized or virtual address).
FAMILIES = {
    "cisco": ("00", "00", "0C", "11", "22"),
    "iana": ("00", "00", "5E", "00", "53"),
    "random": ("02", "00", "0C", "11", "22"),
}

#: 802.11 capability words for a beacon: ESS, plus the privacy bit when encrypted.
CAP_OPEN = 0x0401
CAP_PRIVACY = 0x0411


def mac(family, index):
    """An address in ``family`` whose last octet is ``index``, built at runtime."""
    return ":".join(FAMILIES[family] + (f"{index:02X}",))


# --- the gitignore refusal -----------------------------------------------------------


#: The one rev-parse failure that means "outside any repository". Messages are pinned to
#: English by ``LC_ALL=C`` in ``_git_env``. Every other failure (dubious ownership, an
#: unreadable or broken config, a filesystem boundary) leaves the question open, and an
#: open question is a refusal.
_NOT_A_REPOSITORY = re.compile(
    r"fatal: not a git repository \(or any of the parent directories\): \.git"
)


def _git_env():
    """``os.environ`` with every ``GIT_*`` variable removed and git's messages in English.

    A launching hook sets ``GIT_DIR``/``GIT_WORK_TREE``/``GIT_INDEX_FILE``; a leaked
    ``GIT_CEILING_DIRECTORIES``, ``GIT_DISCOVERY_ACROSS_FILESYSTEM`` or ``GIT_COMMON_DIR``
    changes which repository is found; ``GIT_CONFIG_COUNT``/``GIT_CONFIG_PARAMETERS`` can
    inject an excludes file that makes anything look ignored. None of them may decide
    whether the output is committable, so all of them go.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.pop("LANGUAGE", None)
    env["LC_ALL"] = "C"
    return env


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
        env=_git_env(),
    )


def refuse_unignored_output(out):
    """Exit before writing anything unless ``out`` is outside a repository or ignored.

    Fails closed: the path is treated as outside any repository only when git positively
    says "not a git repository". Any other git failure is a refusal.

    The repository is the one that contains the OUTPUT path, found with
    ``git rev-parse --show-toplevel`` from its nearest existing ancestor, never the one
    this script lives in. Ignore status is asked of a CHILD of ``out``: git matches a
    trailing-slash pattern such as ``demo-session/`` only against a path it knows is a
    directory, and a not-yet-created ``out`` reads as a file.
    """
    out = Path(out).resolve()
    ancestor = out
    while not ancestor.exists():
        ancestor = ancestor.parent
    if ancestor.is_file():
        raise SystemExit(f"{out}: an ancestor of the output path is a file")
    try:
        top = _git(ancestor, "rev-parse", "--show-toplevel")
    except FileNotFoundError:
        raise SystemExit(
            "git was not found, so the output path cannot be checked"
        ) from None
    if top.returncode != 0:
        detail = top.stderr.strip()
        if out == REPO_ROOT or REPO_ROOT in out.parents:
            raise SystemExit(
                f"cannot confirm {out} is ignored: git failed inside this repository"
                f" ({detail or f'exit {top.returncode}'})"
            )
        if not _NOT_A_REPOSITORY.fullmatch(detail):
            raise SystemExit(
                f"cannot confirm {out} is outside a repository or ignored: git could not"
                f" inspect {ancestor} ({detail or f'exit {top.returncode}'})"
            )
        return  # git positively says: not inside any repository
    root = top.stdout.strip()
    # Every top-level child the generator writes, not just the first: a rule such as a
    # bare pattern naming one session folder would otherwise let the other land unignored.
    for child in OUTPUT_CHILDREN:
        check = _git(root, "check-ignore", "-q", str(out / child))
        if check.returncode == 1:
            raise SystemExit(
                f"{out / child} is inside the git repository at {root} and is not ignored;"
                " the demo session is synthetic but must never be committed. Write it"
                " inside a gitignored directory such as demo-session/."
            )
        if check.returncode != 0:
            raise SystemExit(
                f"cannot confirm {out / child} is ignored: git check-ignore failed"
                f" ({check.stderr.strip() or f'exit {check.returncode}'})"
            )


# --- the route ------------------------------------------------------------------------


def _knots():
    """``(second, route metre)`` corners of the car's progress along the loop.

    The car waits at the dock (the origin) until the receiver has a fix and again after the
    last one, so the fixes cover the whole 12.0 km. It cruises between the two gaps and crawls from GAP_S seconds before each gap to
    the fix after it, covering exactly the chord in the gap's GAP_S seconds and the same
    distance in the GAP_S seconds before it.
    """
    knots = [(0, 0.0), (FIRST_FIX_S, 0.0)]
    for centre, metre, chord_dm in GAPS:
        crawl = chord_dm / 10 / GAP_S
        before = centre - GAP_S - GAP_S // 2
        after = centre + GAP_S // 2
        knots.append((before, metre - (centre - before) * crawl))
        knots.append((after, metre + (after - centre) * crawl))
    knots.append((LAST_FIX_S, float(LOOP_M)))
    knots.append((DURATION_S, float(LOOP_M)))
    return knots


KNOTS = _knots()


def arclength(t):
    """Route metres travelled by second ``t``: cruising, with a crawl at each gap."""
    for (t0, s0), (t1, s1) in itertools.pairwise(KNOTS):
        if t <= t1:
            return s0 + (s1 - s0) * (t - t0) / (t1 - t0)
    return float(LOOP_M)


def speed_at(t):
    """Metres per second of the segment second ``t`` falls in."""
    for (t0, s0), (t1, s1) in itertools.pairwise(KNOTS):
        if t <= t1:
            return (s1 - s0) / (t1 - t0)
    return 0.0


def time_at_metre(metre):
    """The whole second at which the car is nearest route metre ``metre``."""
    for (t0, s0), (t1, s1) in itertools.pairwise(KNOTS):
        if s1 > s0 and metre <= s1:
            return round(t0 + (t1 - t0) * (metre - s0) / (s1 - s0))
    return DURATION_S


def loop_point(metre):
    """``(lat, lon, heading_deg)`` at ``metre`` along the loop."""
    metre = min(max(metre, 0.0), float(LOOP_M))
    east = north = 0.0
    walked = 0
    heading = LEGS[0][0]
    for heading, length in LEGS:
        step = min(metre - walked, length)
        east += step * round(math.sin(math.radians(heading)))
        north += step * round(math.cos(math.radians(heading)))
        walked += length
        if metre <= walked:
            break
    lat = ORIGIN_LAT + north / M_PER_DEG
    lon = ORIGIN_LON + east / (M_PER_DEG * math.cos(math.radians(ORIGIN_LAT)))
    return lat, lon, heading


def route_point(t):
    """``(lat, lon, heading_deg)`` at second ``t``."""
    return loop_point(arclength(t))


def gap_fix_bounds():
    """``(last fix before, first fix after)`` for each gap."""
    return [(c - GAP_S // 2, c + GAP_S // 2) for c, _, _ in GAPS]


def fix_seconds():
    """Seconds that carry a track fix: the covered span, except inside the two gaps."""
    gaps = gap_fix_bounds()
    return [
        t
        for t in range(FIRST_FIX_S, LAST_FIX_S + 1)
        if not any(a < t < b for a, b in gaps)
    ]


def iso_utc(epoch):
    return dt.datetime.fromtimestamp(epoch, dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def gpsjson_text(fixes, start=START):
    """gpspipe -w output: a VERSION line, then one 3D TPV line per fix."""
    lines = ['{"class":"VERSION","release":"3.25","proto_major":3,"proto_minor":15}']
    for t in fixes:
        lat, lon, heading = route_point(t)
        when = iso_utc(start.timestamp() + t)
        lines.append(
            '{"class":"TPV","device":"/dev/demo-gps","mode":3,'
            f'"time":"{when}","lat":{lat:.7f},"lon":{lon:.7f},"altMSL":300,'
            f'"eph":5,"speed":{speed_at(t):.1f},"track":{heading}}}'
        )
    return "\n".join(lines) + "\n"


def check_route_is_in_one_state(fixes):
    """Refuse to write unless every fix attributes to a single state with no ambiguity."""
    kinds = set()
    for t in fixes:
        lat, lon, _ = route_point(t)
        kinds.add(geo.attribute(lon, lat, 0)["kind"])
    if kinds != {"state"}:
        raise SystemExit(
            f"the demo route does not attribute cleanly to one state: {kinds}"
        )


# --- access points and clients ---------------------------------------------------------


def seed_demo_db(path):
    """Create ``path`` from the shipped schema plus one demo-only self-AP allowlist row.

    Any existing file is generated output and is replaced, so a rerun leaves one row.
    """
    path = Path(path)
    path.unlink(missing_ok=True)
    schema = (Path(engine_ingest.__file__).parent / "schema.sql").read_text()
    con = sqlite3.connect(path)
    try:
        con.executescript(schema)
        con.execute(
            "INSERT OR IGNORE INTO self_ap_allowlist (essid) VALUES (?)",
            (DEMO_SELF_ESSID,),
        )
        con.commit()
        # Rebuild the file so it carries no free pages (D-780: the schema seeds no rows,
        # so nothing is deleted any more; the demo row is the only one).
        con.execute("VACUUM")
    finally:
        con.close()


#: Drive 1's access points, from the D-686 table: ``(id, ESSID, address family, index,
#: security key, channel, best power in dBm, route metre of the strongest sighting,
#: seconds heard before that peak, seconds heard after it)``. Hearing windows are laid
#: out against the two gaps and the first and last seconds of the capture (see the
#: comments by each group), because those decide which sightings the engine positions
#: from the track, which it interpolates and which it leaves unlocated.
DRIVE1_APS = (
    # Heard from the first second of the capture, long enough to reach gap 1.
    ("S1", "PROWL-DEMO-Quay", "cisco", 1, "wpa2", 6, -51, 300, 60, 139),
    ("S2", "PROWL-DEMO-Pier", "cisco", 2, "wpa2", 11, -57, 900, 80, 80),
    # Heard only inside gap 1: no track sighting, so the position is an interpolation.
    ("S3", "PROWL-DEMO-Ferry", "iana", 3, "wpa2", 1, -64, 1500, 3, 3),
    ("S4", "PROWL-DEMO-Lantern", "iana", 4, "wpa3t", 36, -54, 2300, 90, 80),
    ("S5", "PROWL-DEMO-Mooring", "cisco", 5, "wpa2", 44, -66, 3100, 62, 62),
    ("S6", "PROWL-DEMO-Staff", "cisco", 6, "ent", 149, -60, 4200, 80, 110),
    # Heard only inside gap 2.
    ("S7", "PROWL-DEMO-Guest", "random", 7, "open", 6, -73, 5100, 3, 3),
    ("S8", "PROWL-DEMO-Buoy", "cisco", 8, "wpa2", 11, -62, 5900, 90, 70),
    ("S9", "PROWL-DEMO-Anchor", "cisco", 9, "wpa3t", 40, -59, 7200, 62, 62),
    ("S10", "PROWL-DEMO-Galley", "iana", 10, "wpa2", 1, -70, 8400, 67, 66),
    # Heard only at the dock, while the receiver has no fix: never located.
    ("G1", "PROWL-DEMO-Dockside", "random", 11, "open", 1, -80, None, 0, 0),
    ("G2", "PROWL-DEMO-Cargo", "cisco", 12, "wep", 6, -78, 6600, 67, 66),
    # The unnamed network, heard to the end of the capture.
    ("F0", "", "cisco", 15, "wpa2", 6, -68, 11500, 61, 63),
)

#: The four stations drive 2 re-hears from drive 1, by position in ``DRIVE1_CLIENTS``
#: (OQ-29-PL03): the cross-drive distinct client count is 9 + 31 - 4 = 36. Never N1's two
#: clients, which drive 1 does not hear.
DRIVE2_SHARED_CLIENTS = (2, 4, 6, 7)

#: Seconds the dock-only access point is heard: the capture's first and last seconds,
#: which fall outside the track's span.
DOCK_RANGES = ((0, FIRST_FIX_S - 3), (LAST_FIX_S + 3, DURATION_S))

#: Drive 1's stations: ``(address family, index, associated AP id or None, probed SSID or
#: "", power in dBm, ((first second, last second), ...))``. Four are dock stations (heard
#: only while the receiver has no fix), five travel with the car.
DRIVE1_CLIENTS = (
    ("random", 60, None, "PROWL-DEMO-PROBE-HARBOR", -63, DOCK_RANGES),
    ("iana", 61, None, "PROWL-DEMO-PROBE-FERRY", -66, DOCK_RANGES),
    ("cisco", 62, "S1", "", -58, DOCK_RANGES),
    ("cisco", 63, None, "", -70, DOCK_RANGES),
    ("iana", 64, "S2", "", -61, ((10, 175),)),
    ("cisco", 65, None, "", -64, ((120, 220),)),
    ("random", 66, None, "PROWL-DEMO-PROBE-QUAY", -72, ((130, 200),)),
    ("cisco", 67, "S6", "", -59, ((480, 600),)),
    ("iana", 68, None, "", -67, ((548, 640),)),
)


def _seconds(ranges):
    return [t for lo, hi in ranges for t in range(lo, hi + 1)]


def build_aps():
    """Drive 1's access points as dicts carrying everything the CSV, log and cap need."""
    specs = []
    for (
        ident,
        essid,
        family,
        index,
        sec,
        channel,
        power,
        metre,
        back,
        fwd,
    ) in DRIVE1_APS:
        if metre is None:
            peak = DOCK_RANGES[0][0] + 5
            ranges = DOCK_RANGES
        else:
            peak = time_at_metre(metre)
            ranges = ((max(0, peak - back), min(DURATION_S, peak + fwd)),)
        times = _seconds(ranges)
        specs.append(
            {
                "id": ident,
                "essid": essid,
                "sec": sec,
                "channel": channel,
                "power": power,
                "peak_t": peak,
                "times": times,
                "family": family,
                "bssid": mac(family, index),
                "index": index,
                "beacon": True,
                "increment": 1 if peak < RESTART_S else 2,
            }
        )
    return specs


def build_clients(aps):
    """Drive 1's nine stations, associated by AP id where they are."""
    by_id = {a["id"]: a for a in aps}
    out = []
    for family, index, assoc, probe, power, ranges in DRIVE1_CLIENTS:
        times = _seconds(ranges)
        out.append(
            {
                "mac": mac(family, index),
                "assoc": by_id[assoc]["bssid"] if assoc else None,
                "probe": probe,
                "power": power,
                "times": times,
                "increment": 1 if times[0] < RESTART_S else 2,
            }
        )
    return out


def ap_power(spec, t):
    """Signal peaks once, at ``peak_t``, and falls away from it as the car moves on."""
    gap = abs(t - spec["peak_t"])
    return spec["power"] if gap == 0 else spec["power"] - 1 - min(25, gap // 3)


# --- file writers ----------------------------------------------------------------------


def local_text(epoch, offset_min):
    shifted = epoch + offset_min * 60
    return dt.datetime.fromtimestamp(shifted, dt.UTC).strftime("%Y-%m-%d %H:%M:%S")


def utc_text(epoch):
    return dt.datetime.fromtimestamp(epoch, dt.UTC).strftime("%Y-%m-%d %H:%M:%S")


def csv_text(aps, clients, offset_min, start=START):
    header = (
        "BSSID, First time seen, Last time seen, channel, Speed, Privacy, Cipher, "
        "Authentication, Power, # beacons, # IV, LAN IP, ID-length, ESSID, Key"
    )
    base = start.timestamp()
    out = ["", header]
    for a in aps:
        times = a["times"] or [20]
        priv, cipher, auth = SECURITY[a["sec"]]
        channel = -1 if a["channel"] is None else a["channel"]
        out.append(
            f"{a['bssid']}, {local_text(base + min(times), offset_min)},"
            f" {local_text(base + max(times), offset_min)}, {channel}, 130,"
            f" {priv}, {cipher}, {auth}, {a['power']}, {len(times) * 5}, 0,   0.  0.  0.  0,"
            f" {len(a['essid'])}, {a['essid']}, "
        )
    out += [
        "",
        "Station MAC, First time seen, Last time seen, Power, # packets, BSSID, Probed ESSIDs",
    ]
    for c in clients:
        link = c["assoc"] or "(not associated)"
        out.append(
            f"{c['mac']}, {local_text(base + min(c['times']), offset_min)},"
            f" {local_text(base + max(c['times']), offset_min)}, {c['power']}, 12, {link},"
            f" {c['probe']}"
        )
    return "\r\n".join(out) + "\r\n\r\n"


def log_text(aps, clients, offset_min, start=START, window=None):
    """The sightings log; ``window`` is ``(first, last)`` second to keep, both inclusive."""
    lo, hi = window if window else (-(10**9), 10**9)
    rows = []
    for a in aps:
        priv, cipher, auth = SECURITY[a["sec"]]
        security = " ".join(p for p in (priv, cipher, auth) if p)
        for t in a["times"]:
            rows.append((t, a["bssid"], a["essid"], ap_power(a, t), security, "ap"))
    for c in clients:
        for t in c["times"]:
            rows.append((t, c["mac"], "", c["power"], "", "client"))
    rows = sorted(r for r in rows if lo <= r[0] <= hi)
    zero = "0"
    header = (
        "LocalTime, GPSTime, ESSID, BSSID, Power, Security, Latitude, Longitude, "
        "Latitude Error, Longitude Error, Type"
    )
    out = [header]
    for t, bssid, essid, power, security, kind in rows:
        epoch = start.timestamp() + t
        out.append(
            f"{local_text(epoch, offset_min)}, {utc_text(epoch)}, {essid}, {bssid}, {power}, {security},"
            f" {zero}, {zero}, {zero}, {zero}, {kind}"
        )
    return "\r\n".join(out) + "\r\n"


def _ie(eid, body):
    return bytes([eid, len(body)]) + body


#: RSN capability bits: management frame protection capable, and required.
RSN_MFPC = 0x0080
RSN_MFPR = 0x0040


def _rsn(akm, caps=0):
    suite = b"\x00\x0f\xac"
    body = (
        struct.pack("<H", 1) + suite + b"\x04" + struct.pack("<H", 1) + suite + b"\x04"
    )
    body += struct.pack("<H", len(akm)) + b"".join(suite + bytes([a]) for a in akm)
    return _ie(48, body + struct.pack("<H", caps))


#: Authentication key-management selector bytes: 802.1X, PSK, SAE.
AKM = {"ent": (1,), "wpa2": (2,), "wpa3t": (2, 8), "wpa3": (8,)}

#: The RSN capability word each class advertises. A transition network is management
#: frame protection capable but does not require it (D-609: a value read from the
#: beacon); WPA3 alone must require it; the rest do not offer it.
RSN_CAPS = {"wpa3t": RSN_MFPC, "wpa3": RSN_MFPC | RSN_MFPR}


def beacon_frame(spec, tsf):
    addr = bytes.fromhex(spec["bssid"].replace(":", ""))
    header = bytes([0x80, 0]) + b"\x00\x00" + b"\xff" * 6 + addr + addr + b"\x00\x00"
    ies = _ie(0, spec["essid"].encode()) + _ie(1, bytes([0x82, 0x84, 0x8B, 0x96]))
    if spec["channel"]:
        ies += _ie(3, bytes([spec["channel"]]))
    if spec["sec"] in AKM:
        ies += _rsn(AKM[spec["sec"]], RSN_CAPS.get(spec["sec"], 0))
    capability = CAP_OPEN if spec["sec"] == "open" else CAP_PRIVACY
    return header + struct.pack("<QHH", tsf, 100, capability) + ies


def pcap_bytes(records):
    """A classic little-endian pcap with a raw 802.11 link type, from ``(t, frame)`` pairs."""
    out = bytearray(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 105))
    for t, frame in sorted(records, key=lambda r: r[0]):
        sec = int(t)
        out += struct.pack(
            "<IIII", sec, round((t - sec) * 10**6), len(frame), len(frame)
        )
        out += frame
    return bytes(out)


def beacon_records(aps, start=START):
    """Two beacons per beaconing AP, TSF advancing in step with the wall clock."""
    records = []
    for a in aps:
        if not a["beacon"] or not a["times"]:
            continue
        uptime_us = (600 + 137 * a["index"]) * 10**6
        for step in (0, 30):
            t = start.timestamp() + a["times"][0] + step
            records.append((t, beacon_frame(a, uptime_us + step * 10**6)))
    return records


def netxml_text(offset_min, start=START):
    when = (start + dt.timedelta(minutes=offset_min)).strftime("%a %b %d %H:%M:%S %Y")
    return (
        '<?xml version="1.0" encoding="ISO-8859-1"?>\n'
        f'<detection-run kismet-version="airodump-ng-1.0" start-time="{when}">'
        "</detection-run>\n"
    )


def meta_text(name, runs, track, end_s, offset_min, start=START, restarts=0):
    first = iso_utc(start.timestamp()).replace(".000Z", "Z")
    last = iso_utc(start.timestamp() + end_s).replace(".000Z", "Z")
    return (
        f"session_id={name}-{stamp_for(offset_min, start)}\n"
        f"runs={runs}\n"
        f"gps_track={track}\n"
        f"airodump_restarts={restarts}\n"
        "watchdog_events=0\n"
        "host=demo-host\n"
        "kernel=demo-kernel\n"
        "interface=wlan-demo\n"
        "driver=demo-nic-driver\n"
        "band=abg\n"
        "dwell_ms=250\n"
        f"start={first}\n"
        f"end={last}\n"
        f"collector={COLLECTOR_LABEL}\n"
    )


def write_manifest(folder, name, listed, offset_min, start=START):
    """The ``.sha256`` manifest, listing the dot variants as the collector does.

    The files on disk use the underscore variants; hashing the on-disk name under the
    dot-variant listed name is the both-filename-variants guardrail.
    """
    manifest = ""
    for listed_name in listed:
        on_disk = listed_name.replace(".kismet.netxml", "_kismet.netxml").replace(
            ".log.csv", "_log.csv"
        )
        manifest += f"{sha256(folder / on_disk)}  {listed_name}\n"
    (folder / f"{name}-{stamp_for(offset_min, start)}.sha256").write_text(manifest)


def write_drive1(root, offset_min):
    """demo-harbor-loop-airodump: the clean 12.0 km, 21 minute session (D-686 drive 1).

    Two increments, because airodump restarted once at RESTART_S. The manifest lists the
    seven files of the integrity figure (both increments' cap, csv and log, plus the
    track); the ``.meta`` is written beside them and is not listed.
    """
    folder = root / DRIVE1_NAME
    folder.mkdir(parents=True, exist_ok=True)
    fixes = fix_seconds()
    aps = build_aps()
    clients = build_clients(aps)
    name = DRIVE1_NAME
    stamp = stamp_for(offset_min)
    (folder / f"{name}-{stamp}.gpsjson").write_text(gpsjson_text(fixes))
    (folder / f"{name}-{stamp}.meta").write_text(
        meta_text(
            name,
            f"{name}-01,{name}-02",
            f"{name}-{stamp}.gpsjson",
            DURATION_S,
            offset_min,
            restarts=1,
        )
    )
    windows = {1: (0, RESTART_S - 1), 2: (RESTART_S, DURATION_S)}
    listed = []
    for n, window in windows.items():
        aps_n = [a for a in aps if a["increment"] == n]
        clients_n = [c for c in clients if c["increment"] == n]
        (folder / f"{name}-{n:02d}.cap").write_bytes(pcap_bytes(beacon_records(aps_n)))
        (folder / f"{name}-{n:02d}.csv").write_text(
            csv_text(aps_n, clients_n, offset_min), newline=""
        )
        (folder / f"{name}-{n:02d}_log.csv").write_text(
            log_text(aps, clients, offset_min, window=window), newline=""
        )
        listed += [
            f"{name}-{n:02d}.cap",
            f"{name}-{n:02d}.csv",
            f"{name}-{n:02d}.log.csv",
        ]
    write_manifest(folder, name, [*listed, f"{name}-{stamp}.gpsjson"], offset_min)
    return len(aps), len(clients), len(fixes)


def write_drive2(root, offset_min):
    """demo-harbor-loop-kismet: the Kismet harbor-loop drive (D-686 drive 2, D-698).

    The writer lives in ``scripts/demo_kismet.py``; this hands it the address builder, the
    route and the four stations drive 1 also heard.
    """
    shared = [
        (DRIVE1_CLIENTS[i][0], DRIVE1_CLIENTS[i][1], DRIVE1_CLIENTS[i][2])
        for i in DRIVE2_SHARED_CLIENTS
    ]
    devices, packets, alerts = demo_kismet.write_drive(
        root / DRIVE2_NAME,
        DRIVE2_NAME,
        start=DRIVE2_START,
        stamp=stamp_for(offset_min, DRIVE2_START),
        mac=mac,
        loop_point=loop_point,
        shared=shared,
    )
    return devices, packets, alerts


#: The broken drive's few networks: ``(ESSID, family, index, security key, channel, power,
#: first second heard)``. Harbor-style invented names, plus the invented self AP.
BROKEN_APS = (
    ("PROWL-DEMO-Slip", "cisco", 61, "wpa2", 6, -55, 10),
    ("PROWL-DEMO-Chandlery", "iana", 62, "wpa3t", 36, -62, 40),
    ("PROWL-DEMO-Wharf", "cisco", 63, "open", 11, -68, 80),
    (DEMO_SELF_ESSID, "cisco", 64, "wpa2", 44, -48, 20),
    ("PROWL-DEMO-Breakwater", "iana", 65, "wpa2", 1, -71, 120),
)


def build_broken_aps():
    specs = []
    for essid, family, index, sec, channel, power, first in BROKEN_APS:
        times = list(range(first, first + 50, 5))
        specs.append(
            {
                "id": essid,
                "essid": essid,
                "sec": sec,
                "channel": channel,
                "power": power,
                "peak_t": times[len(times) // 2],
                "times": times,
                "family": family,
                "bssid": mac(family, index),
                "index": index,
                "beacon": True,
                "increment": 1,
            }
        )
    return specs


def write_broken(root, offset_min):
    """demo-harbor-loop-broken: no GPS track, one file failing its checksum, a stub increment.

    Used to show what the data-quality warnings look like and to carry the invented self
    AP. It still ingests at exit 0 without ``--strict``; with it the warnings become exit 1.
    """
    folder = root / BROKEN_NAME
    folder.mkdir(parents=True, exist_ok=True)
    name = BROKEN_NAME
    start = BROKEN_START
    stamp = stamp_for(offset_min, start)
    aps = build_broken_aps()
    clients = [
        {
            "mac": mac("cisco", 160),
            "assoc": aps[0]["bssid"],
            "probe": BROKEN_PROBE_ESSID,
            "power": -62,
            "times": [30, 40, 50],
            "increment": 1,
        }
    ]
    (folder / f"{name}-{stamp}.meta").write_text(
        meta_text(name, f"{name}-01", "", 300, offset_min, start)
    )
    (folder / f"{name}-01.cap").write_bytes(pcap_bytes(beacon_records(aps, start)))
    (folder / f"{name}-01.csv").write_text(
        csv_text(aps, clients, offset_min, start), newline=""
    )
    (folder / f"{name}-01_log.csv").write_text(
        log_text(aps, clients, offset_min, start), newline=""
    )
    (folder / f"{name}-01_kismet.netxml").write_text(netxml_text(offset_min, start))
    (folder / f"{name}-01.gps").write_text("demo gps log line 1\ndemo gps log line 2\n")
    # Increment 02 is a stub: a capture too small to hold anything. Its CSV names an
    # access point -01 never saw, so a test can tell "skipped" from "deduplicated".
    stray = [
        {
            "essid": BROKEN_STUB_ESSID,
            "sec": "wpa2",
            "channel": 6,
            "power": -60,
            "peak_t": 20,
            "times": [20, 30],
            "bssid": mac("iana", 200),
        }
    ]
    (folder / f"{name}-02.cap").write_bytes(b"\x00" * (CAP_STUB_BYTES // 10))
    (folder / f"{name}-02.csv").write_text(
        csv_text(stray, [], offset_min, start), newline=""
    )
    (folder / f"{name}-02_log.csv").write_text(
        log_text(stray, [], offset_min, start), newline=""
    )
    write_manifest(
        folder,
        name,
        [
            f"{name}-01.cap",
            f"{name}-01.csv",
            f"{name}-01.kismet.netxml",
            f"{name}-01.log.csv",
            f"{name}-01.gps",
            f"{name}-02.cap",
            f"{name}-02.csv",
            f"{name}-02.log.csv",
            f"{name}-{stamp}.meta",
        ],
        offset_min,
        start,
    )
    # Altered AFTER the manifest was written, so exactly one listed file fails its hash.
    with open(folder / f"{name}-01.gps", "a") as f:
        f.write("demo gps log line edited after the checksum was taken\n")
    return len(aps)


def clear_generated_output(root):
    """Remove every child the generator writes, before it writes any (29-REVIEW WR-02).

    The ``.meta``, ``.gpsjson``, ``.sha256`` and drive 2's ``.kismet`` names carry a stamp
    from the UTC offset, and the engine reads the first unsorted glob match, so a rerun at
    another offset must not leave the old ones beside the new. Only ``OUTPUT_CHILDREN`` is
    touched, and only after ``refuse_unignored_output`` has passed; a symlink is unlinked,
    never followed.
    """
    for child in OUTPUT_CHILDREN:
        target = root / child
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        else:
            target.unlink(missing_ok=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", type=Path, help="directory to write; must be gitignored")
    ap.add_argument(
        "--tz-offset-min",
        type=tz_offset_arg,
        default=DEFAULT_TZ_OFFSET_MIN,
        help="UTC offset of the simulated capture, in minutes (multiple of 15, -720..840;"
        " default %(default)s)",
    )
    args = ap.parse_args(argv)

    refuse_unignored_output(args.out)
    check_route_is_in_one_state(fix_seconds())
    root = args.out.resolve()
    clear_generated_output(root)
    aps, clients, fixes = write_drive1(root, args.tz_offset_min)
    drive2 = write_drive2(root, args.tz_offset_min)
    broken_aps = write_broken(root, args.tz_offset_min)
    seed_demo_db(root / PAIRED_DB)
    seed_demo_db(root / DOCS_DB)
    print(
        f"wrote {root}: {DRIVE1_NAME} ({aps} access points, {clients} clients, {fixes} fixes),"
        f" {DRIVE2_NAME} ({drive2[0]} devices, {drive2[1]} packets, {drive2[2]} alerts),"
        f" {BROKEN_NAME} ({broken_aps} access points, no track), UTC offset {args.tz_offset_min} min"
    )
    for name in (PAIRED_DB, DOCS_DB):
        print(f"wrote {root / name}: schema plus the demo-only self-AP allowlist row")
    return 0


if __name__ == "__main__":
    sys.exit(main())
