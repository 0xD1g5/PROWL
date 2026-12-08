"""Phase 23 plan 05: the Kismet disclosure (D-556 / D-557 / D-560) and its escaping (KIS-10).

The capture is built by hand from drive-c-shaped figures; no .kismet file is opened
and no MAC literal appears here.
"""

from test_beacon_hook_cli import _report_args

import cli
from engine.kismet import KismetCapture

ESC = chr(0x1B)
RLO = chr(0x202E)


def _row(kismet_type, destination, reason, devices, located, packets):
    return {
        "kismet_type": kismet_type,
        "destination": destination,
        "reason": reason,
        "devices": devices,
        "located": located,
        "packets": packets,
    }


def _capture(extra_rows=(), version="2024-01-R1", no_position=0):
    rows = (
        _row("Wi-Fi AP", "ap", None, 4547, 4500, 9000),
        _row("Wi-Fi WDS AP", "ap", None, 3, 3, 4),
        _row("Wi-Fi WDS", "ap", None, 4, 4, 5),
        _row("Wi-Fi Ad-Hoc", "ap", None, 17, 10, 20),
        _row("Wi-Fi Client", "client", None, 1104, 900, 2000),
        _row("Wi-Fi Bridged", "remainder", "wired, never transmitted", 752, 0, 2741),
        _row("Wi-Fi Device", "remainder", "unclassified", 187, 0, 863),
    ) + tuple(extra_rows)
    sightings = tuple(("ap", "m", float(i), -50, 1.0, 2.0) for i in range(3))
    return KismetCapture(
        path="p",
        filename="f.kismet",
        sha256="0" * 64,
        size=1,
        kismet_version=version,
        db_version=9,
        device_total=6614 + sum(r["devices"] for r in extra_rows),
        devices=(),
        type_counts=rows,
        warnings=(),
        sightings=sightings,
        packets_total=17532 + 11730 - 3 + 0,
        packets_no_device=7912,
        macs_no_device=1402,
        packets_zero_mac=214,
        packets_no_position=no_position,
        sightings_unlocated_devices=0,
        alerts=(),
        alerts_read=True,
    )


def _capture_big(**kw):
    # 17,532 native sightings: build the sighting tuple at full size.
    cap = _capture(**kw)
    sightings = tuple(
        ("ap" if i % 2 else "client", "m", float(i), -50, 1.0, 2.0)
        for i in range(17532)
    )
    import dataclasses

    return dataclasses.replace(cap, sightings=sightings, packets_total=17532 + 11730)


STATS = {"aps": 4571, "clients": 1104, "ap_estimates": 4517}


def test_d557_not_ingested_line_is_exact():
    block = cli.kismet_report_block(_capture_big(), STATS)
    lines = cli.format_kismet_lines(block)
    assert (
        " not ingested: 752 Bridged (wired, never transmitted), 187 Device (unclassified);"
        " 4,571 APs + 1,104 clients + 939 not ingested = 6,614 devices"
    ) in lines


def test_d560_packets_line_is_exact():
    block = cli.kismet_report_block(_capture_big(), STATS)
    lines = cli.format_kismet_lines(block)
    assert (
        " packets: 17,532 native sightings; 11,730 not ingested (2,741 Bridged, 863 Device,"
        " 7,912 from 1,402 addresses with no device record, 214 from the all-zero address)"
    ) in lines
    assert not any("without a valid position" in x for x in lines)


def test_no_position_count_only_when_nonzero():
    block = cli.kismet_report_block(_capture_big(no_position=12), STATS)
    joined = "\n".join(cli.format_kismet_lines(block))
    assert "12 without a valid position" in joined


def test_block_figures_and_order():
    block = cli.kismet_report_block(_capture_big(), STATS)
    assert block["not_ingested"] == 939
    assert block["packets_not_ingested"] == 11730
    assert block["located_clients"] == 900
    assert block["located_aps"] == 4517
    assert block["not_located"] == 4571 + 1104 - 4517 - 900
    assert block["interpolation"] == "not_run" and block["beacons"] == "not_applicable"
    dests = [r["destination"] for r in block["types"]]
    assert dests == sorted(dests, key={"ap": 0, "client": 1, "remainder": 2}.get)


def test_unmapped_type_is_listed_with_its_reason_and_warns():
    extra = (
        _row("Odd Thing", "remainder", "type not in PROWL's mapping table", 5, 0, 7),
    )
    block = cli.kismet_report_block(_capture_big(extra_rows=extra), STATS)
    row = next(r for r in block["types"] if r["kismet_type"] == "Odd Thing")
    assert row["warn"] is True
    line = next(x for x in cli.format_kismet_lines(block) if "not ingested:" in x)
    assert "5 Odd Thing (type not in PROWL's mapping table)" in line


def test_hostile_labels_print_escaped_everywhere():
    label = "Wi-Fi " + ESC + "[31m" + RLO + "x"
    extra = (_row(label, "remainder", "type not in PROWL's mapping table", 1, 0, 1),)
    cap = _capture_big(extra_rows=extra, version="v" + ESC + RLO)
    block = cli.kismet_report_block(cap, STATS)
    text = "\n".join(cli.format_kismet_lines(block)) + repr(block)
    # the raw codepoints never survive; the escaped form does
    assert ESC not in text and RLO not in text
    assert block["kismet_version"] == cli.escape_capture("v" + ESC + RLO)
    assert any(r["kismet_type"] == cli.escape_capture(label) for r in block["types"])
    full = cli.format_report(*_report_args(), kismet=block)
    assert ESC not in full and RLO not in full


AIRODUMP_BASELINE = (
    "SESSION k\n\nthresholds in effect: --max-gap 120.0  --max-implied-mph 90.0"
    "  --straight 1.6\n\n--- This session ---\n runs: 1 stub: 0\n files: 1 verified 1"
    " mismatch 0\n gps fixes: 1\n APs: 1 self: 0 hidden: 0\n security: {}\n clients: 0"
    " randomized: 0 probes: 0\n sightings: 1 positioned 1 (100.0%)\n this session's"
    " sightings: track 1 (100.0%)  interp 0 (0.0%)  none 0 (0.0%)\n AP position"
    " estimates: 1\n\n--- Database totals (every session in this database) ---\n"
    " localadmin APs: 0\n top AP vendors: []\n AP vendor coverage: 0 resolved,"
    " 0 locally-admin, 1 unresolved of 1\n interpolation skipped (--no-interpolate)"
)


def test_airodump_report_is_byte_identical_without_a_kismet_block():
    # AIRODUMP_BASELINE was rendered by the pre-Phase-23 format_report from these inputs.
    assert cli.format_report(*_report_args()) == AIRODUMP_BASELINE


def test_kismet_report_replaces_interpolation_and_beacon_lines():
    block = cli.kismet_report_block(_capture_big(), STATS)
    out = cli.format_report(*_report_args(), kismet=block)
    assert "interpolation not run: Kismet positions are native" in out
    assert "beacons: not parsed (a Kismet capture has no .cap or netxml)" in out
    assert "interpolation skipped" not in out
    assert "see warnings" not in out


def test_d573_not_located_wording_replaces_never_mapped():
    block = cli.kismet_report_block(_capture_big(), STATS)
    joined = "\n".join(cli.format_kismet_lines(block))
    assert "not-located devices get no device position" in joined
    assert "never mapped" not in joined


def test_native_only_session_does_not_trip_the_silent_log_warning(tmp_path):
    # RESEARCH B15: the call sites sum four tiers; an all-native session reads > 0.
    counts = {"track": 0, "interp": 0, "none": 0, "native": 6}
    total = counts["track"] + counts["interp"] + counts["none"] + counts["native"]
    assert cli.silent_log_warning(str(tmp_path), "kis", total, True) == []


def _interp_totals(**extra):
    totals = {
        "gaps": 1, "gaps_used": 1, "skipped_len": 0, "skipped_speed": 0,
        "skipped_twisty": 0, "upgraded": 0, "sightings": 10, "track": 6,
        "pct_track": 60.0, "interp": 2, "pct_interp": 20.0, "none": 0,
        "pct_none": 0.0, "err_min_m": 1, "err_avg_m": 2, "err_max_m": 3,
        "ap_estimates": 1, "ap_estimates_track": 1, "ap_estimates_interp": 0,
    }
    totals.update(extra)
    return totals


def _sightings_now_line(db_totals):
    args = list(_report_args())
    args[2] = {**args[2], **db_totals}
    args[4] = True
    out = cli.format_report(*args)
    return next(x for x in out.splitlines() if x.startswith(" sightings now:"))


def test_database_totals_line_appends_native_when_present():
    line = _sightings_now_line(_interp_totals(native=2, pct_native=20.0))
    assert line == (
        " sightings now: 10  track 6 (60.0%)  interp 2 (20.0%)  none 0 (0.0%)"
        "  native 2 (20.0%)"
    )


def test_database_totals_line_is_unchanged_without_native():
    exact = " sightings now: 10  track 6 (60.0%)  interp 2 (20.0%)  none 0 (0.0%)"
    assert _sightings_now_line(_interp_totals()) == exact
    assert _sightings_now_line(_interp_totals(native=0, pct_native=0.0)) == exact
