"""ref-drive pins for the post-quantum rule (PQC-01 / PQC-06, D-153 restated).

The figures (``FINAL_BUCKETS``, kept in ``tests/real/test_pqc_ref_drive_real.py``) are the
operator-confirmed restatement of 2026-10-01 (D-153): the
pure rule in ``backend/pqc.py`` run over every ref-drive AP's stored CSV
fields plus its OWN session's ``beacon_ie`` row. They are the regression gate for the
classification, in the sense ``tests/real/test_ref_drive_regression.py`` states for
positioning: the number in the test is the ground truth, and a failure means the rule
changed. Investigate the change; never "fix" a failure by editing the expected value.

Every subject is selected BY RULE at runtime (a SQL predicate or a verdict predicate),
never by address; no capture identifier is written in this file. The module fixture
works on a COPY of the conftest ``ref_drive`` database in ``tmp_path_factory``; the shared
database is never written (T-07.2-09).

RESEARCH measured these on a scratch copy of ``uat.db`` after ``prowl
backfill-beacons``; here the beacons are parsed straight from ``fixtures/`` with
``prowl_beacons.parse_session_beacons``, and the two paths agree.
"""

import sqlite3

from conftest import (
    build_pqc_contradiction_db,
)

# --- buckets, sources and causes (D-145 / D-151 / D-153) ---


# --- bits and NIST (D-154/155/157) ---


# --- legacy, open path and note support (D-146/147/148) ---


# --- CMAC, DPP ---


# --- D-152 disagreement census ---


# --- read path agreement and pre-7.1 (D-149) ---


def test_pqc_contradiction_builder_holds_both_ie_kinds(tmp_path):
    """Anti-vacuity for the D-152 conflict capture: rsn for SAE, none for the bare beacon."""
    built = build_pqc_contradiction_db(tmp_path / "built")
    con = sqlite3.connect(built["db"])
    try:
        kinds = dict(
            con.execute(
                "SELECT bssid, ie_kind FROM beacon_ie WHERE session_id = ?",
                (built["session_id"],),
            )
        )
        csv = {
            r[0]: r[1:]
            for r in con.execute(
                "SELECT bssid, privacy_raw, cipher_raw, auth_raw FROM ap_session"
                " WHERE session_id = ?",
                (built["session_id"],),
            )
        }
        sae_akm = con.execute(
            "SELECT rsn_akm FROM beacon_ie WHERE session_id = ? AND bssid = ?",
            (built["session_id"], built["sae_vs_psk"]),
        ).fetchone()[0]
    finally:
        con.close()
    assert kinds == {built["sae_vs_psk"]: "rsn", built["ienone_vs_wpa2"]: "none"}
    assert sae_akm == "00-0F-AC:8"
    assert csv == {b: ("WPA2", "CCMP", "PSK") for b in kinds}
