"""Plan 25-07: PMF, Mobile and span on every network row, for both collectors.

D-607 / D-608 (PMF from either collector's evidence, through the one posture rule),
D-609 (an airodump session whose .cap was never parsed says so), D-613 / D-614 (a
pre-v3 side schema or session is "pre_v3", never "not observed"), D-618 / D-620
(Mobile and span from the stored Kismet box and peak, one haversine).

Messages print counts only (no MAC, ESSID or coordinate); no MAC literal is written.
"""

import pathlib
import sqlite3
import sys

import pytest

sys.path.insert(0, "tests")
from conftest import (
    KISMET_SYNTH_T0,
    SYNTHETIC_LAT,
    SYNTHETIC_LON,
    build_kismet_capture_folder,
    downgrade_kismet_side_to_v2,
    kismet_device,
    kismet_mac,
    standard_kismet_scenario,
)

import engine.kismet as K
from backend import field_state, queries

EXCLUDED = ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF")


def _macs(con, sid, kind):
    return [
        m
        for (m,) in con.execute(
            "SELECT mac FROM kismet_device WHERE session_id = ? AND kind = ? ORDER BY mac",
            (sid, kind),
        )
        if m not in EXCLUDED
    ]


# --- Task 1: the per-session preload ------------------------------------------------


def _boxed_ap():
    return kismet_device(
        kismet_mac(40),
        "Wi-Fi AP",
        first_time=KISMET_SYNTH_T0,
        last_time=KISMET_SYNTH_T0 + 50,
        peak=(SYNTHETIC_LAT, SYNTHETIC_LON, 3, KISMET_SYNTH_T0),
        box=(SYNTHETIC_LAT, SYNTHETIC_LON, SYNTHETIC_LAT + 0.01, SYNTHETIC_LON + 0.01),
        ssid_records=[
            {"ssid": "N", "last_time": KISMET_SYNTH_T0, "mfp_required": 1, "mfp_supported": 1}
        ],
    )


def _folder(dest, name, stamp, *, boxed=False):
    devices, packets = standard_kismet_scenario()
    if boxed:
        devices = [*devices, _boxed_ap()]
    return build_kismet_capture_folder(
        dest, name, stamp=stamp, devices=devices, packets=packets
    )


def _write(db, folder, name):
    cap = K.read_capture(next(pathlib.Path(folder).glob("*.kismet")))
    con = sqlite3.connect(str(db))
    try:
        return K.write_capture(con, cap, str(folder), name, tz_offset_min=-240)
    finally:
        con.close()


def test_v2_era_and_v3_sessions_in_one_database(tmp_path):
    db = tmp_path / "mix.db"
    _write(db, _folder(tmp_path / "a", "kisa", "20260919-000000"), "kisa")
    downgrade_kismet_side_to_v2(db)
    _write(db, _folder(tmp_path / "b", "kisb", "20261016-000000", boxed=True), "kisb")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        old, new = [r[0] for r in con.execute("SELECT id FROM session ORDER BY id")]
        assert queries._kismet_side_version(con, old) is None
        assert queries._kismet_side_version(con, new) == 3
        f_old = queries._collector_fields_for(con, old)
        f_new = queries._collector_fields_for(con, new)
        old_macs = _macs(con, old, "ap")
        assert old_macs
        for m in old_macs:
            assert f_old.pmf(m) == field_state.unknown("pre_v3")
            assert f_old.mobile(m) == field_state.unknown("pre_v3")
        boxed = kismet_mac(40)
        assert f_new.mobile(boxed)["state"] == "value"
        assert f_new.span(boxed)["state"] == "value"
        row = con.execute(
            "SELECT crypt_bitfield, mfp_required, mfp_supported FROM kismet_device"
            " WHERE session_id = ? AND mac = ?",
            (new, boxed),
        ).fetchone()
        from backend import posture

        assert f_new.pmf(boxed) == field_state.pmf_state(
            posture._pmf_row(field_state.kismet_pmf_entry(*row))
        )
        # a NULL inside a v3 session is a per-row reason, never pre_v3
        for m in _macs(con, new, "ap"):
            for s in (f_new.pmf(m), f_new.mobile(m)):
                assert s["reason"] != "pre_v3"
    finally:
        con.close()


# --- Task 2: the fields on NetworkRow and QueryRow ----------------------------------

FIELDS = ("pmf", "mobile", "span_m")


def test_schema_models_validate_against_field_state_itself():
    from pydantic import ValidationError

    from backend.schemas import MobileState, PmfState, SpanState

    ok = PmfState(state="value", value="capable", reason=None)
    assert ok.value == "capable"
    PmfState(state="na", value=None, reason="airodump")
    PmfState(state="unknown", value=None, reason="pre_v3")
    MobileState(state="value", value=True, reason=None)
    MobileState(state="unknown", value=None, reason="bad_box")
    SpanState(state="value", value=12.5, reason=None)
    SpanState(state="na", value=None, reason="airodump")
    bad = [
        (PmfState, {"state": "value", "value": "nope", "reason": None}),
        (PmfState, {"state": "value", "value": None, "reason": None}),
        (PmfState, {"state": "unknown", "value": "capable", "reason": "pre_v3"}),
        (PmfState, {"state": "unknown", "value": None, "reason": "no_location"}),
        (PmfState, {"state": "unknown", "value": None, "reason": None}),
        (PmfState, {"state": "na", "value": None, "reason": "wifi"}),
        (PmfState, {"state": "maybe", "value": None, "reason": None}),
        (PmfState, {"state": "value", "value": "capable", "reason": "airodump"}),
        (MobileState, {"state": "value", "value": "yes", "reason": None}),
        (MobileState, {"state": "unknown", "value": None, "reason": "no_beacon"}),
        (SpanState, {"state": "value", "value": -1.0, "reason": None}),
        (SpanState, {"state": "value", "value": float("inf"), "reason": None}),
        (SpanState, {"state": "value", "value": float("nan"), "reason": None}),
        (SpanState, {"state": "unknown", "value": 1.0, "reason": "bad_box"}),
        (PmfState, {"state": "value", "value": "capable", "reason": None, "extra": 1}),
    ]
    for model, kw in bad:
        with pytest.raises(ValidationError):
            model(**kw)


def test_networkrow_requires_the_three_fields():
    from backend.schemas import NetworkRow, QueryRow

    for model in (NetworkRow, QueryRow):
        for name in FIELDS:
            assert model.model_fields[name].is_required(), (model.__name__, name)


# --- Task 3: pmf and mobile as derived sort keys --------------------------------------


def test_sort_keys_are_registered():
    assert "pmf" in queries.DERIVED_SORT_KEYS and "mobile" in queries.DERIVED_SORT_KEYS
    from backend import query

    assert "pmf" in query.QUERY_SORT_KEYS and "mobile" in query.QUERY_SORT_KEYS


# --- Plan 25-08: posture card 7 agrees with the per-row tally and the pre-v3 copy ---------


# --- Review WR-04: pre-v3 is "side_version missing or < 3", never "!= 3" ---------------
