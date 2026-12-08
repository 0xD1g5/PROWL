"""netxml reader tests for `prowl_beacons` (Phase 07.1, the second TSF source).

Kismet's netxml is read for four things only: BSSID, `bsstimestamp`, and the
network's `first-time` / `last-time` (D-135). Its times are LOCAL, so they go
through the engine's own `epoch()` at the session's `tz_offset_min`, which keeps
the project's timezone rule singular (spec section 11, local CSV vs UTC track).

Constructed documents use `synthetic_bssid()` addresses only. ref-drive is read once
per module and pinned to RESEARCH's Measured Figures; no capture identifier is
written in this file.
"""

import locale
import os
import socket

import pytest
from conftest import (
    synthetic_bssid,
)

import prowl_beacons
from engine.ingest import epoch

PROLOG = (
    '<?xml version="1.0" encoding="ISO-8859-1"?>\n'
    '<!DOCTYPE detection-run SYSTEM "http://kismetwireless.net/kismet-3.1.0.dtd">\n'
    "\n"
)


def network(number, bssid, tsf, kind="infrastructure", first="Sat Sep 12 08:45:30 2026",
            last="Sat Sep 12 08:46:26 2026"):
    """One `wireless-network` element in Kismet's shape, with a nested client."""
    return (
        f'<wireless-network number="{number}" type="{kind}" first-time="{first}"'
        f' last-time="{last}">\n'
        f'  <SSID first-time="{first}" last-time="{last}"><type>Beacon</type></SSID>\n'
        f"  <BSSID>{bssid}</BSSID>\n"
        "  <channel>6</channel>\n"
        f'  <wireless-client number="1" type="established" first-time="{first}"'
        f' last-time="{last}"><client-mac>{synthetic_bssid(0xEE)}</client-mac>'
        "</wireless-client>\n"
        f"  <bsstimestamp>{tsf}</bsstimestamp>\n"
        "</wireless-network>\n"
    )


def document(*networks):
    return (
        PROLOG
        + '<detection-run kismet-version="airodump-ng-1.0" start-time="Sat Sep 12 08:45:29 2026">\n'
        + "".join(networks)
        + "</detection-run>\n"
    )


def write(tmp_path, text, name="t_kismet.netxml"):
    path = tmp_path / name
    path.write_bytes(text.encode("iso-8859-1"))
    return path


# --- kismet_local_to_utc ----------------------------------------------------


def test_kismet_local_time_goes_through_the_engines_epoch():
    got = prowl_beacons.kismet_local_to_utc("Sat Sep 12 09:15:30 2026", -240)
    assert got == epoch("2026-09-12 09:15:30", -240)


def test_kismet_local_time_single_digit_day_is_padded():
    got = prowl_beacons.kismet_local_to_utc("Sat Aug  1 23:59:59 2026", 60)
    assert got == epoch("2026-08-01 23:59:59", 60)


@pytest.mark.parametrize("bad", ["not a time", "", "Sat Foo 12 08:45:30 2026", "Sat Sep 12 08:45 2026"])
def test_kismet_local_time_rejects_what_it_cannot_read(bad):
    with pytest.raises(ValueError):
        prowl_beacons.kismet_local_to_utc(bad, 0)


def test_kismet_local_time_is_locale_independent(record_property):
    """Under a German LC_TIME the value is unchanged (Pitfall 8).

    Skips ONLY when neither German locale name is installed; the locale that ran
    is recorded as a test property.
    """
    expected = prowl_beacons.kismet_local_to_utc("Wed Mar 23 08:45:30 2026", -240)
    previous = locale.setlocale(locale.LC_TIME)
    chosen = None
    for name in ("de_DE.UTF-8", "de_DE"):
        try:
            locale.setlocale(locale.LC_TIME, name)
        except locale.Error:
            continue
        chosen = name
        break
    if chosen is None:
        pytest.skip("no German locale (de_DE.UTF-8 / de_DE) installed")
    try:
        record_property("lc_time", chosen)
        got = prowl_beacons.kismet_local_to_utc("Wed Mar 23 08:45:30 2026", -240)
    finally:
        locale.setlocale(locale.LC_TIME, previous)
    assert got == expected == epoch("2026-03-23 08:45:30", -240)


# --- read_netxml: constructed documents ---------------------------------------


@pytest.fixture
def no_network(monkeypatch):
    """Any attempt to open a socket fails loudly."""

    def refuse(*_a, **_k):
        raise AssertionError("netxml parsing attempted a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def test_read_netxml_infrastructure_only_and_no_dtd_fetch(tmp_path, no_network):
    a, b, p = synthetic_bssid(0x10), synthetic_bssid(0x11), synthetic_bssid(0x12)
    path = write(
        tmp_path,
        document(
            network(1, a, 1_000_000),
            network(2, p, 7_000_000, kind="probe"),
            network(3, b.lower(), 2_000_000, first="Sat Sep 12 09:00:00 2026",
                    last="Sat Sep 12 09:00:05 2026"),
        ),
    )
    scan = prowl_beacons.read_netxml(path, -240)
    assert scan.status == "complete"
    assert scan.networks_read == 3
    assert sorted(scan.samples) == sorted([a, b])
    rb = scan.samples[b]
    assert rb.bssid == b
    assert rb.tsf == 2_000_000
    assert rb.first_utc == epoch("2026-09-12 09:00:00", -240)
    assert rb.last_utc == epoch("2026-09-12 09:00:05", -240)


def test_read_netxml_bssids_are_uppercase(tmp_path):
    path = write(tmp_path, document(network(1, synthetic_bssid(0xAB).lower(), 5)))
    scan = prowl_beacons.read_netxml(path, 0)
    assert list(scan.samples) == [synthetic_bssid(0xAB)]
    key = next(iter(scan.samples))
    assert key == key.upper()
    assert scan.samples[key].bssid == key


def _malformed_bssids():
    """BSSID text that is not six colon-separated hex octets, built at runtime."""
    good = synthetic_bssid(0x20)
    return [
        good[:5],  # two octets: _nic24 would raise on the empty tail
        good[:-2] + "ZZ",  # non-hex octet
        good[:-3],  # five octets of hex: would store a wrong oui/nic24 silently
        good + ":00",  # seven octets
        good.replace(":", "-"),  # wrong separator
    ]


def test_read_netxml_skips_and_counts_a_malformed_bssid(tmp_path):
    """WR-01: a bad <BSSID> costs that network only, never the file or the session."""
    bad = _malformed_bssids()
    nets = [network(i, b, 9) for i, b in enumerate(bad, 1)]
    nets.append(network(len(bad) + 1, synthetic_bssid(0x21), 9))
    scan = prowl_beacons.read_netxml(write(tmp_path, document(*nets)), 0)
    assert scan.status == "complete"
    assert scan.networks_read == len(bad) + 1
    assert list(scan.samples) == [synthetic_bssid(0x21)]
    assert scan.bssids_rejected == len(bad)


def test_read_netxml_zero_tsf_gives_no_sample(tmp_path):
    path = write(tmp_path, document(network(1, synthetic_bssid(0x10), 0),
                                    network(2, synthetic_bssid(0x11), 9)))
    scan = prowl_beacons.read_netxml(path, 0)
    assert scan.networks_read == 2
    assert list(scan.samples) == [synthetic_bssid(0x11)]


def test_read_netxml_unparseable_time_is_none_not_raise(tmp_path):
    path = write(tmp_path, document(network(1, synthetic_bssid(0x10), 9, first="not a time",
                                            last="not a time")))
    scan = prowl_beacons.read_netxml(path, 0)
    r = scan.samples[synthetic_bssid(0x10)]
    assert (r.first_utc, r.last_utc, r.tsf) == (None, None, 9)


def test_read_netxml_truncated_mid_element_keeps_completed_networks(tmp_path):
    a, b, c = synthetic_bssid(0x10), synthetic_bssid(0x11), synthetic_bssid(0x12)
    text = document(network(1, a, 1), network(2, b, 2), network(3, c, 3))
    cut = text.index(f"<BSSID>{c}") + 10
    path = write(tmp_path, text[:cut])
    scan = prowl_beacons.read_netxml(path, 0)
    assert scan.status == "truncated"
    assert sorted(scan.samples) == [a, b]
    assert scan.networks_read == 2


def test_read_netxml_missing(tmp_path):
    scan = prowl_beacons.read_netxml(tmp_path / "absent.netxml", 0)
    assert (scan.status, scan.networks_read, scan.samples) == ("missing", 0, {})


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root reads mode 000")
def test_read_netxml_unreadable(tmp_path):
    path = write(tmp_path, document(network(1, synthetic_bssid(0x10), 9)))
    path.chmod(0)
    try:
        scan = prowl_beacons.read_netxml(path, 0)
    finally:
        path.chmod(0o644)
    assert scan.status == "unreadable"
    assert scan.samples == {}


# --- ref-drive --------------------------------------------------------------------
