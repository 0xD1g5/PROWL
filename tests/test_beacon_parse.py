"""Parser tests for `prowl_beacons` (Phase 07.1, CAP-01's parse half).

Two kinds of subject, kept apart on purpose:

* CONSTRUCTED captures, built byte by byte with the `build_pcap` family in
  `conftest.py`. ref-drive is one run of raw 802.11 with no radiotap, no EAPOL-Key, no
  SAE Confirm and no TSF above 2**63 (RESEARCH Pitfall 12), so a green ref-drive run
  proves none of those paths. Every address in a constructed frame comes from
  `synthetic_bssid()` or `SYNTHETIC_BSSIDS`.
* ref-drive, read once per module and pinned to the measured figures in RESEARCH
  (Measured Figures). Any ref-drive subject a test needs is SELECTED BY RULE at
  runtime (for example "the BSSID with SAE commits"); no capture identifier --
  address, network name, coordinate or place -- is written in this file.
"""

import dataclasses
import pathlib
import struct

import codescan
import pytest
from conftest import (
    SYNTHETIC_BSSIDS,
    auth_frame,
    beacon_frame,
    build_pcap,
    build_synthetic_folder,
    eapol_frame,
    ie,
    probe_response_frame,
    radiotap_wrap,
    rsn_ie,
    synthetic_bssid,
    wpa1_ie,
)

import prowl_beacons

REPO = pathlib.Path(__file__).resolve().parent.parent
"""The repository root, anchored on this file and never on the working directory."""

MODULE = REPO / "prowl_beacons.py"


# --- provenance and module shape --------------------------------------------


def test_prowl_beacons_is_not_shadowed_by_a_site_packages_distribution():
    """`prowl_beacons.__file__` resolves inside THIS repository.

    The same proof `test_prowl_guards.py` gives for `prowl_guards`: the editable
    finder is APPENDED to `sys.meta_path`, so a site-packages distribution owning
    the name would WIN the import. `prowl-beacons` returns 404 on PyPI today; this
    assertion is what notices the day that stops being true. Run it as
    `.venv/bin/python -m pytest`, because interpreter provenance is the subject.
    """
    resolved = pathlib.Path(prowl_beacons.__file__).resolve()

    assert resolved.is_relative_to(REPO), (
        f"prowl_beacons resolved to {resolved}, which is outside {REPO}."
        " A site-packages distribution is shadowing the repository's module"
    )
    assert resolved == MODULE.resolve(), (
        f"prowl_beacons resolved to {resolved}, inside the repository but not to {MODULE}"
    )


def test_prowl_beacons_imports_nothing_from_backend_or_cli():
    """`cli.py` imports this module, so it must import neither `cli` nor `backend`.

    One exception (14-05, D-372): `backend.capture_text`, a stdlib-only leaf that
    imports nothing from the project, so it cannot form a cycle with `cli`.
    """
    mods = codescan.imported_modules(MODULE)
    assert mods, "imported_modules found no import at all: the check below is vacuous"
    # `imported_modules` also reports each import's top-level package, so the bare
    # `backend` entry is the parent of `backend.capture_text` and is tolerated only
    # while that leaf is the sole `backend.*` module imported.
    backend_mods = {m for m in mods if m.startswith("backend.")}
    allowed = {"backend", "backend.capture_text"} if backend_mods == {"backend.capture_text"} else set()
    offending = sorted(
        m for m in mods if ((m.startswith("backend") or m == "cli") and m not in allowed)
    )
    assert offending == [], f"prowl_beacons imports {offending}"


@pytest.mark.parametrize(
    "name",
    ["PLAUSIBLE_TSF_MAX_S", "SIBLING_MAC_WINDOW", "SIBLING_TSF_TOL_S", "LINEARITY_TOL_S"],
)
def test_constants_are_declared_once(name):
    """Each decision constant has exactly ONE assignment in code (comments excluded)."""
    code = codescan.code_only(MODULE)
    hits = [line for line in code.splitlines() if line.lstrip().startswith(f"{name} =")]
    assert len(hits) == 1, f"{name} is assigned {len(hits)} times in prowl_beacons.py"


def test_build_pcap_round_trips_its_header(tmp_path):
    """The builder writes the declared magic and linktype where pcap puts them."""
    frame = b"\x80\x00" + b"\x00" * 34
    path = build_pcap(tmp_path / "x.cap", [(1.5, frame), (2.25, frame)], linktype=127)
    raw = path.read_bytes()
    assert raw[:4] == b"\xd4\xc3\xb2\xa1"
    assert struct.unpack("<I", raw[20:24])[0] == 127
    assert len(raw) == 24 + 2 * (16 + len(frame))

    be = build_pcap(tmp_path / "y.cap", [(1.5, frame)], magic="be_ns")
    raw_be = be.read_bytes()
    assert raw_be[:4] == b"\xa1\xb2\x3c\x4d"
    assert struct.unpack(">I", raw_be[20:24])[0] == 105


def test_synthetic_bssid_is_built_at_runtime_and_well_formed():
    """The helper gives distinct, well-formed addresses; the 0x33 one is allow-listed."""
    made = {synthetic_bssid(n) for n in range(4)}
    assert len(made) == 4
    assert all(len(m) == 17 and m.count(":") == 5 for m in made)
    assert synthetic_bssid(0x33) not in SYNTHETIC_BSSIDS  # a different allow-listed prefix


# --- scan_cap: the container half (Task 2) -----------------------------------

T0 = 1_800_000_000 + 123_457 / 10**6
"""A constructed capture time with a microsecond fraction, matching no real capture."""


def _three_beacons():
    return [
        (T0 + i, beacon_frame(bssid, tsf=10**6 * (i + 1), interval_tu=100 + i, capability=0x0411 + i))
        for i, bssid in enumerate(SYNTHETIC_BSSIDS)
    ]


def test_three_beacons_read_complete_with_their_fields(tmp_path):
    path = build_pcap(tmp_path / "a.cap", _three_beacons())
    scan = prowl_beacons.scan_cap(path)
    assert (scan.status, scan.linktype, scan.records_read) == ("complete", 105, 3)
    assert scan.bytes_read == path.stat().st_size
    assert sorted(scan.beacons) == sorted(SYNTHETIC_BSSIDS)
    for i, bssid in enumerate(SYNTHETIC_BSSIDS):
        b = scan.beacons[bssid]
        assert (b.bssid, b.record_index, b.tsf) == (bssid, i, 10**6 * (i + 1))
        assert (b.interval_tu, b.capability) == (100 + i, 0x0411 + i)
        assert b.t_utc == pytest.approx(T0 + i, abs=1e-6)
        assert (b.rsn, b.wpa1, b.ie_kind) == (None, None, "none")
    assert scan.handshakes == {}


@pytest.mark.parametrize("magic", ["le_us", "be_us", "le_ns", "be_ns"])
def test_every_pcap_magic_reads_the_same_beacons(tmp_path, magic):
    path = build_pcap(tmp_path / "m.cap", _three_beacons(), magic=magic)
    scan = prowl_beacons.scan_cap(path)
    assert scan.status == "complete"
    assert [scan.beacons[b].tsf for b in SYNTHETIC_BSSIDS] == [10**6, 2 * 10**6, 3 * 10**6]
    for i, bssid in enumerate(SYNTHETIC_BSSIDS):
        assert scan.beacons[bssid].t_utc == pytest.approx(T0 + i, abs=1e-6)


def test_unsupported_linktype_and_magic_never_raise(tmp_path):
    pcapng = tmp_path / "ng.cap"
    pcapng.write_bytes(b"\x0a\x0d\x0d\x0a" + b"\x00" * 60)
    tiny = tmp_path / "tiny.cap"
    tiny.write_bytes(b"\xd4\xc3\xb2\xa1" + b"\x00" * 6)
    ppi = build_pcap(tmp_path / "ppi.cap", _three_beacons(), linktype=192)
    for path in (pcapng, tiny, ppi):
        scan = prowl_beacons.scan_cap(path)
        assert scan.status == "unsupported_format", path.name
        assert scan.beacons == {} and scan.handshakes == {}
        assert scan.records_read == 0
    assert prowl_beacons.scan_cap(ppi).linktype == 192


@pytest.mark.parametrize("fcs", [False, True])
@pytest.mark.parametrize("extended", [False, True])
def test_radiotap_linktype_beacon_is_read(tmp_path, fcs, extended):
    bssid = SYNTHETIC_BSSIDS[0]
    frame = radiotap_wrap(beacon_frame(bssid, tsf=4242), fcs=fcs, extended_present=extended)
    scan = prowl_beacons.scan_cap(build_pcap(tmp_path / "rt.cap", [(T0, frame)], linktype=127))
    assert (scan.status, scan.linktype) == ("complete", 127)
    assert scan.beacons[bssid].tsf == 4242


def test_radiotap_with_inconsistent_length_is_skipped_not_raised(tmp_path):
    bad = b"\x00\x00\xff\x7f" + b"\x00" * 40  # it_len far beyond the frame
    scan = prowl_beacons.scan_cap(build_pcap(tmp_path / "rt.cap", [(T0, bad)], linktype=127))
    assert (scan.status, scan.records_read, scan.beacons) == ("complete", 1, {})


@pytest.mark.parametrize("cut", ["header", "body"])
def test_truncated_file_keeps_whole_records_and_reports_the_offset(tmp_path, cut):
    path = build_pcap(tmp_path / "t.cap", _three_beacons())
    raw = path.read_bytes()
    frame_len = len(_three_beacons()[0][1])
    third_record_at = 24 + 2 * (16 + frame_len)
    cut_at = third_record_at + (7 if cut == "header" else 16 + 5)
    path.write_bytes(raw[:cut_at])
    scan = prowl_beacons.scan_cap(path)
    assert (scan.status, scan.records_read, scan.bytes_read) == ("truncated", 2, third_record_at)
    assert sorted(scan.beacons) == sorted(SYNTHETIC_BSSIDS[:2])


def test_hostile_record_length_is_corrupt_before_any_body_read(tmp_path):
    path = build_pcap(tmp_path / "c.cap", _three_beacons()[:2])
    good = path.stat().st_size
    hostile = struct.pack("<IIII", 1, 0, prowl_beacons.MAX_RECORD_BYTES + 1, 10)
    path.write_bytes(path.read_bytes() + hostile + b"\x00" * 32)
    assert path.stat().st_size < prowl_beacons.MAX_RECORD_BYTES  # the body was never there
    scan = prowl_beacons.scan_cap(path)
    assert (scan.status, scan.records_read, scan.bytes_read) == ("corrupt", 2, good)
    assert sorted(scan.beacons) == sorted(SYNTHETIC_BSSIDS[:2])


def test_first_beacon_per_bssid_wins(tmp_path):
    bssid = SYNTHETIC_BSSIDS[1]
    records = [(T0, beacon_frame(bssid, tsf=111)), (T0 + 5, beacon_frame(bssid, tsf=999))]
    scan = prowl_beacons.scan_cap(build_pcap(tmp_path / "f.cap", records))
    assert (scan.beacons[bssid].tsf, scan.beacons[bssid].record_index) == (111, 0)


def test_probe_response_is_never_stored_as_a_beacon(tmp_path):
    records = [(T0, probe_response_frame(SYNTHETIC_BSSIDS[2], tsf=5))]
    scan = prowl_beacons.scan_cap(build_pcap(tmp_path / "p.cap", records))
    assert (scan.status, scan.records_read, scan.beacons) == ("complete", 1, {})


def test_short_beacon_is_skipped_without_raising(tmp_path):
    short = beacon_frame(SYNTHETIC_BSSIDS[0], tsf=1)[:35]
    records = [(T0, short), (T0, b"\x80"), (T0, b"")]
    scan = prowl_beacons.scan_cap(build_pcap(tmp_path / "s.cap", records))
    assert (scan.status, scan.records_read, scan.beacons) == ("complete", 3, {})


def test_beacon_tsf_above_two_to_the_63_is_kept_exact(tmp_path):
    big = 2**63 + 5
    scan = prowl_beacons.scan_cap(
        build_pcap(tmp_path / "o.cap", [(T0, beacon_frame(SYNTHETIC_BSSIDS[0], tsf=big))])
    )
    assert scan.beacons[SYNTHETIC_BSSIDS[0]].tsf == big


def test_synthetic_builder_cap_is_truncated_at_the_measured_offset(tmp_path):
    folder = build_synthetic_folder(tmp_path / "synth")
    scan = prowl_beacons.scan_cap(folder / "synth-01.cap")
    assert (scan.status, scan.records_read, scan.bytes_read) == ("truncated", 34, 1500)


# --- RSN / WPA1 decoding and handshake counts (Task 3) -----------------------

CCMP = b"\x00\x0f\xac\x04"
PSK = b"\x00\x0f\xac\x02"
SAE = b"\x00\x0f\xac\x08"
BIP_CMAC_128 = b"\x00\x0f\xac\x06"
MFPR, MFPC = 0x40, 0x80
RSN_KEYS = {
    "version", "group", "pairwise", "akm", "caps", "mfpc", "mfpr", "pmkid_count", "group_mgmt",
}


def _scan(tmp_path, frames, linktype=105):
    records = [(T0 + i, f) for i, f in enumerate(frames)]
    return prowl_beacons.scan_cap(build_pcap(tmp_path / "h.cap", records, linktype=linktype))


def test_decode_rsn_full_element():
    body = rsn_ie(
        group=CCMP, pairwise=(CCMP,), akm=(PSK, SAE), caps=MFPR | MFPC,
        pmkid_count=0, group_mgmt=BIP_CMAC_128,
    )[2:]
    got = prowl_beacons.decode_rsn(body)
    assert set(got) == RSN_KEYS
    assert got == {
        "version": 1,
        "group": "00-0F-AC:4",
        "pairwise": ["00-0F-AC:4"],
        "akm": ["00-0F-AC:2", "00-0F-AC:8"],
        "caps": MFPR | MFPC,
        "mfpc": True,
        "mfpr": True,
        "pmkid_count": 0,
        "group_mgmt": "00-0F-AC:6",
    }


def test_decode_rsn_cut_after_akm_leaves_the_tail_none_never_defaulted():
    body = rsn_ie(akm=(PSK,), caps=MFPC, pmkid_count=0, group_mgmt=BIP_CMAC_128,
                  truncate_after="akm")[2:]
    got = prowl_beacons.decode_rsn(body)
    assert got["akm"] == ["00-0F-AC:2"]
    for key in ("caps", "mfpc", "mfpr", "pmkid_count", "group_mgmt"):
        assert got[key] is None, key


def test_decode_rsn_overclaiming_pairwise_count_stops_without_raising():
    body = rsn_ie(pairwise=(CCMP,), pairwise_count=50, caps=MFPC)[2:]
    got = prowl_beacons.decode_rsn(body)
    assert (got["version"], got["group"]) == (1, "00-0F-AC:4")
    for key in ("pairwise", "akm", "caps", "mfpc", "mfpr", "pmkid_count", "group_mgmt"):
        assert got[key] is None, key


@pytest.mark.parametrize("body", [b"", b"\x01", b"\x01\x00\x00\x0f"])
def test_decode_rsn_on_fragments_never_raises(body):
    got = prowl_beacons.decode_rsn(body)
    assert set(got) == RSN_KEYS
    assert got["group"] is None


def test_decode_wpa1_vendor_element():
    body = wpa1_ie(caps=0)[2:]
    assert body[:4] == b"\x00\x50\xf2\x01"
    got = prowl_beacons.decode_wpa1(body)
    assert set(got) == RSN_KEYS
    assert (got["version"], got["group"]) == (1, "00-50-F2:2")
    assert (got["pairwise"], got["akm"], got["caps"]) == (["00-50-F2:2"], ["00-50-F2:2"], 0)
    assert got["group_mgmt"] is None


@pytest.mark.parametrize(
    ("rsn", "wpa1", "kind"),
    [(True, True, "both"), (True, False, "rsn"), (False, True, "wpa1"), (False, False, "none")],
)
def test_ie_kind_of(rsn, wpa1, kind):
    assert prowl_beacons.ie_kind_of(rsn, wpa1) == kind


def test_beacon_with_both_elements_carries_both_decodes_and_raw_hex(tmp_path):
    bssid = SYNTHETIC_BSSIDS[0]
    r, w = rsn_ie(caps=MFPC), wpa1_ie()
    scan = _scan(tmp_path, [beacon_frame(bssid, tsf=7, ies=ie(1, b"\x82\x84") + r + w)])
    b = scan.beacons[bssid]
    assert b.ie_kind == "both"
    assert (b.rsn_raw_hex, b.wpa1_raw_hex) == (r[2:].hex(), w[2:].hex())
    assert b.rsn["mfpc"] is True and b.wpa1["group"] == "00-50-F2:2"


def test_beacon_with_neither_element_is_a_stored_none_state(tmp_path):
    bssid = SYNTHETIC_BSSIDS[1]
    scan = _scan(tmp_path, [beacon_frame(bssid, tsf=7, ies=ie(1, b"\x82"))])
    b = scan.beacons[bssid]
    assert (b.ie_kind, b.rsn, b.rsn_raw_hex, b.wpa1, b.wpa1_raw_hex) == (
        "none", None, None, None, None,
    )


def test_wmm_vendor_element_is_not_taken_as_wpa1(tmp_path):
    bssid = SYNTHETIC_BSSIDS[2]
    wmm = ie(221, b"\x00\x50\xf2\x02\x01\x01\x00")
    scan = _scan(tmp_path, [beacon_frame(bssid, tsf=7, ies=wmm)])
    assert (scan.beacons[bssid].ie_kind, scan.beacons[bssid].wpa1) == ("none", None)


def test_ssid_element_is_never_read(tmp_path):
    marker = b"MARKER-SSID-TEXT"
    bssid = SYNTHETIC_BSSIDS[0]
    scan = _scan(tmp_path, [beacon_frame(bssid, tsf=7, ies=ie(0, marker) + rsn_ie())])
    b = scan.beacons[bssid]
    assert b.ie_kind == "rsn"
    text = repr(dataclasses.asdict(b))
    assert marker.decode() not in text and marker.hex() not in text


def test_overrunning_element_stops_the_walk_without_raising(tmp_path):
    bssid = SYNTHETIC_BSSIDS[1]
    ies = rsn_ie() + bytes([221, 200]) + b"\x00\x50\xf2\x01"
    scan = _scan(tmp_path, [beacon_frame(bssid, tsf=7, ies=ies)])
    assert (scan.status, scan.beacons[bssid].ie_kind) == ("complete", "rsn")


def test_rsn_placed_last_decodes_under_radiotap_with_fcs(tmp_path):
    bssid = SYNTHETIC_BSSIDS[2]
    r = rsn_ie(caps=MFPR | MFPC, pmkid_count=0, group_mgmt=BIP_CMAC_128)
    frame = radiotap_wrap(beacon_frame(bssid, tsf=9, ies=r), fcs=True)
    b = _scan(tmp_path, [frame], linktype=127).beacons[bssid]
    assert b.rsn_raw_hex == r[2:].hex()
    assert b.rsn["group_mgmt"] == "00-0F-AC:6"


def test_eapol_key_and_other_frames_are_counted_per_bssid(tmp_path):
    bssid = SYNTHETIC_BSSIDS[0]
    frames = [eapol_frame(bssid, 3) for _ in range(4)] + [eapol_frame(bssid, 0)]
    scan = _scan(tmp_path, frames)
    assert scan.handshakes == {bssid: prowl_beacons.HandshakeCounts(eapol_key=4, eapol_other=1)}


def test_sae_auth_frames_split_commit_and_confirm(tmp_path):
    sae_ap, open_ap = SYNTHETIC_BSSIDS[1], SYNTHETIC_BSSIDS[2]
    frames = [auth_frame(sae_ap, 3, 1, 0), auth_frame(sae_ap, 3, 2, 0), auth_frame(open_ap, 0, 1, 0)]
    scan = _scan(tmp_path, frames)
    assert scan.handshakes == {sae_ap: prowl_beacons.HandshakeCounts(sae_commit=1, sae_confirm=1)}


def test_protected_data_frame_counts_nothing(tmp_path):
    scan = _scan(tmp_path, [eapol_frame(SYNTHETIC_BSSIDS[0], 3, protected=True)])
    assert scan.handshakes == {}


@pytest.mark.parametrize(
    ("to_ds", "from_ds"), [(True, False), (False, True), (False, False)]
)
def test_data_frame_bssid_attribution_follows_the_ds_bits(tmp_path, to_ds, from_ds):
    bssid = SYNTHETIC_BSSIDS[0]
    scan = _scan(tmp_path, [eapol_frame(bssid, 3, to_ds=to_ds, from_ds=from_ds)])
    assert scan.handshakes == {bssid: prowl_beacons.HandshakeCounts(eapol_key=1)}


def test_wds_data_frame_counts_nothing(tmp_path):
    scan = _scan(tmp_path, [eapol_frame(SYNTHETIC_BSSIDS[0], 3, to_ds=True, from_ds=True)])
    assert scan.handshakes == {}


@pytest.mark.parametrize("order", [False, True])
def test_qos_data_header_shift_is_honoured(tmp_path, order):
    bssid = SYNTHETIC_BSSIDS[1]
    scan = _scan(tmp_path, [eapol_frame(bssid, 3, qos=True, order=order)])
    assert scan.handshakes == {bssid: prowl_beacons.HandshakeCounts(eapol_key=1)}


def test_handshake_counts_hold_integers_only():
    fields = dataclasses.fields(prowl_beacons.HandshakeCounts)
    assert fields, "HandshakeCounts has no fields: the check below is vacuous"
    assert all(f.type in (int, "int") for f in fields), [(f.name, f.type) for f in fields]
