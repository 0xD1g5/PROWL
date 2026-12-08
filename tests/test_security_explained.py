"""Unit controls for backend.security_explained (D-658, D-670) and the payload contract.

Synthetic evidence only: every BSSID is built at run time and every bitfield from the
engine.kismet constants.
"""

import pytest

from backend import security_explained as SE
from engine import kismet as K

GROUP_BIT = 1 << 7  # mirrors GROUP_CIPHERS (a group-management cipher bit)


def _bssid(n=1):
    return ":".join(f"{x:02X}" for x in (2, 0, 0, 0, 0, n))


def _kis(cls, priv, bits, ktype=None):
    return SE.KismetEvidence(_bssid(), cls, priv, bits, ktype)


def _air(cls, priv, cipher, auth):
    return SE.AirodumpEvidence(_bssid(), cls, priv, cipher, auth)


# ---- tuple-level (D-658, D-670) ----


def test_r1_airodump_no_beacon():
    h = _kis("wpa2", "WPA2 AES-CCMP", K.PSK_FAMILY | K.CRYPT_CCMP128)
    assert SE.explain(h, _air("wpa", "WPA", "", "")) == "airodump_no_beacon"


def test_r3_kismet_sae_only():
    h = _kis("wpa3", "WPA3", K.SAE_FAMILY | K.CRYPT_CCMP128)
    n = _air("wpa3_transition", "WPA3 WPA2", "CCMP", "SAE")
    assert SE.explain(h, n) == "kismet_sae_only"


def test_r4_kismet_owe():
    h = _kis("wpa3", "OWE", K.CRYPT_OWE | K.CRYPT_CCMP128)
    n = _air("wpa3", "WPA3 WPA2", "CCMP", "OWE")
    assert SE.explain(h, n) == "kismet_owe"


def test_r5_group_cipher_only():
    h = _kis("open", "", GROUP_BIT)
    assert SE.explain(h, _air("open", "OPN", "", "")) == "kismet_group_cipher_only"


def test_r2_kismet_no_beacon():
    h = _kis("open", "", None)
    assert SE.explain(h, _air("wpa2", "", "", "")) == "kismet_no_beacon"


def test_d670_wep_and_open_refused_under_r1():
    n = _air("wpa", "WPA", "", "")
    assert SE.explain(_kis("wep", "WEP", K.CRYPT_WEP), n) is None
    assert SE.explain(_kis("open", "", 0), n) is None


def test_d659_wpa2_to_open_never_explained():
    n = _air("wpa2", "WPA2", "CCMP", "PSK")
    assert SE.explain(_kis("open", "", 0), n) is None


def test_two_matches_is_not_explained():
    h = _kis("wpa3", "WPA3", K.SAE_FAMILY | K.CRYPT_OWE)
    n = _air("wpa3_transition", "WPA3 WPA2", "CCMP", "SAE OWE")
    assert SE.explain(h, n) is None


def test_explain_rows_requires_every_evidence_key():
    kis = {"bssid": _bssid(), "security_class": "wpa2", "privacy_raw": "WPA2",
           "crypt_bitfield": K.PSK_FAMILY | K.CRYPT_CCMP128}
    air = {"bssid": _bssid(), "security_class": "wpa", "privacy_raw": "WPA",
           "cipher_raw": "", "auth_raw": ""}
    assert SE.explain_rows(kis, air) == "airodump_no_beacon"
    for k in SE.KISMET_KEYS:
        assert SE.explain_rows({a: b for a, b in kis.items() if a != k}, air) is None
    for k in SE.AIRODUMP_KEYS:
        assert SE.explain_rows(kis, {a: b for a, b in air.items() if a != k}) is None
    built = SE.explain(
        SE.KismetEvidence(kis["bssid"], "wpa2", "WPA2", kis["crypt_bitfield"], None),
        SE.AirodumpEvidence(air["bssid"], "wpa", "WPA", "", ""),
    )
    assert built == SE.explain_rows(kis, air)


def test_vocabulary():
    assert SE.CATEGORY_CODES == (
        "airodump_no_beacon", "kismet_no_beacon", "kismet_sae_only",
        "kismet_owe", "kismet_group_cipher_only",
    )
    assert tuple(SE.CODE_OF[k] for k in ("R1", "R2", "R3", "R4", "R5")) == SE.CATEGORY_CODES
    assert SE.NAMES_COLLECTOR["airodump_no_beacon"] == "airodump"
    assert {SE.NAMES_COLLECTOR[c] for c in SE.CATEGORY_CODES[1:]} == {"kismet"}


# ---- schema and headline contract ----


def test_schema_pairing():
    from backend import schemas

    ok = schemas.CompareNotComparable(
        field="security_class", reason="kismet_sae_only", session_key="k",
        from_class="wpa3_transition", to_class="wpa3")
    assert ok.field == "security_class"
    assert (ok.from_class, ok.to_class) == ("wpa3_transition", "wpa3")
    # WR-01: the security entry needs both classes; no other entry may carry them.
    for missing in ({}, {"from_class": "wpa"}, {"to_class": "wpa2"}):
        with pytest.raises(ValueError):
            schemas.CompareNotComparable(
                field="security_class", reason="airodump_no_beacon", session_key="k", **missing)
    with pytest.raises(ValueError):
        schemas.CompareNotComparable(
            field="security_class", reason="airodump_no_beacon", session_key="k",
            from_class="wpa", to_class="made_up")
    with pytest.raises(ValueError):
        schemas.CompareNotComparable(
            field="pmf", reason="airodump", session_key="k", from_class="wpa", to_class="wpa2")
    plain = schemas.CompareNotComparable(field="pmf", reason="airodump", session_key="k")
    assert (plain.from_class, plain.to_class) == (None, None)
    with pytest.raises(ValueError):
        schemas.CompareNotComparable(field="security_class", reason="airodump", session_key="k")
    with pytest.raises(ValueError):
        schemas.CompareNotComparable(field="pmf", reason="kismet_owe", session_key="k")
    for bad in ("essid", "made_up"):
        with pytest.raises(ValueError):
            schemas.CompareNotComparable(field=bad, reason="airodump", session_key="k")


def test_headline_carries_zero_security_explained():
    from backend import compare, schemas

    sessions = [
        {"id": 1, "session_key": "a", "start_utc": "2026-01-01T12:00:00+00:00",
         "collector_kind": "airodump"},
        {"id": 2, "session_key": "b", "start_utc": "2026-01-02T12:00:00+00:00",
         "collector_kind": "kismet"},
    ]
    out = compare.classify(sessions, [], {s["id"]: [] for s in sessions}, {}, radius_m=150)
    se = out["headline"]["security_explained"]
    assert se["count"] == 0
    assert se["by_category"] == dict.fromkeys(SE.CATEGORY_CODES, 0)
    assert se["of_label"] == compare.OF_BASELINE
    schemas.CompareExplained(**se)


# ---- classify controls (plan 27-02: D-656, D-657, D-659, D-668b, D-670) ----

import sys

sys.path.insert(0, "tests")
from test_parity_compare import SESSION_KEYS, _row_of, _run, _sess
from test_parity_compare import _bssid as _pb
from test_parity_compare import _kis as _pkis
from test_parity_compare import _row as _prow

from backend import compare, schemas


def _a(sid, b, cls, ev, **kw):
    p, c, a = ev
    return _prow(sid, b, security_class=cls, privacy_raw=p, cipher_raw=c, auth_raw=a,
                 crypt_bitfield=None, **kw)


def _k(sid, b, cls, priv, bits, **kw):
    return _pkis(sid, b, security_class=cls, privacy_raw=priv, cipher_raw=None,
                 auth_raw=None, crypt_bitfield=bits, **kw)


def _validate(out):
    for r in out["rows"]:
        schemas.CompareRow.model_validate(r)
    schemas.CompareHeadline.model_validate(out["headline"])


def _entry_of(row):
    return [e for e in row["not_comparable"] if e["field"] == "security_class"]


def test_d659_wpa2_to_open_stays_changed_and_counts():
    b = _pb()
    out = _run([_a(1, b, "wpa2", ("WPA2", "CCMP", "PSK")), _k(2, b, "open", "", 0)])
    row = _row_of(out, b)
    assert row["status"] == "changed"
    assert (row["security_from"], row["security_to"]) == ("wpa2", "open")
    assert row["security_direction"] == "downgrade"
    assert row in compare.security_changes(out["rows"])
    assert out["headline"]["changed"]["count"] == 1
    assert out["headline"]["changed"]["downgrades"] == 1
    assert out["headline"]["security_explained"]["count"] == 0
    _validate(out)


def test_r1_airodump_no_beacon_is_explained():
    b = _pb()
    out = _run([
        _a(1, b, "wpa", ("WPA", "", "")),
        _k(2, b, "wpa2", "WPA2 AES-CCMP", K.PSK_FAMILY | K.CRYPT_CCMP128),
    ])
    row = _row_of(out, b)
    assert row["status"] == "persisting"
    assert row["security_from"] is None and row["security_to"] is None
    assert row["not_comparable"][-1] == {
        "field": "security_class", "reason": "airodump_no_beacon",
        "session_key": SESSION_KEYS[0], "from_class": "wpa", "to_class": "wpa2"}
    assert row not in compare.security_changes(out["rows"])
    se = out["headline"]["security_explained"]
    assert se["count"] == 1 and se["by_category"]["airodump_no_beacon"] == 1
    assert out["headline"]["changed"]["count"] == 0
    _validate(out)


def test_r3_and_r4_name_the_kismet_drive():
    b, c = _pb(1), _pb(2)
    out = _run([
        _a(1, b, "wpa3_transition", ("WPA3 WPA2", "CCMP", "SAE")),
        _k(2, b, "wpa3", "WPA3", K.SAE_FAMILY | K.CRYPT_CCMP128),
        _a(1, c, "wpa3", ("WPA3 WPA2", "CCMP", "OWE")),
        _k(2, c, "wpa3", "OWE", K.CRYPT_OWE | K.CRYPT_CCMP128),
    ])
    assert _row_of(out, b)["not_comparable"][-1] == {
        "field": "security_class", "reason": "kismet_sae_only", "session_key": SESSION_KEYS[1],
        "from_class": "wpa3_transition", "to_class": "wpa3"}
    rc = _row_of(out, c)
    if rc["status"] == "persisting" and _entry_of(rc):
        assert _entry_of(rc)[0]["reason"] == "kismet_owe"
        assert _entry_of(rc)[0]["session_key"] == SESSION_KEYS[1]
    _validate(out)


def test_d657_two_airodump_drives_stay_changed():
    b = _pb()
    sessions = [
        _sess(1, SESSION_KEYS[0], "2026-01-01T12:00:00+00:00", "airodump"),
        _sess(2, SESSION_KEYS[1], "2026-01-02T12:00:00+00:00", "airodump"),
    ]
    out = _run([
        _a(1, b, "wpa", ("WPA", "", "")),
        _a(2, b, "wpa2", ("WPA2", "CCMP", "PSK")),
    ], sessions=sessions)
    row = _row_of(out, b)
    assert row["status"] == "changed" and not _entry_of(row)
    _validate(out)


def test_d668b_kismet_first_pair_is_explained_without_false_downgrade():
    b = _pb()
    out = _run([
        _k(1, b, "wpa2", "WPA2 AES-CCMP", K.PSK_FAMILY | K.CRYPT_CCMP128),
        _a(2, b, "wpa", ("WPA", "", "")),
    ], sessions=[
        _sess(1, SESSION_KEYS[0], "2026-01-01T12:00:00+00:00", "kismet"),
        _sess(2, SESSION_KEYS[1], "2026-01-02T12:00:00+00:00", "airodump"),
    ])
    row = _row_of(out, b)
    assert row["status"] == "persisting"
    assert _entry_of(row)[0]["reason"] == "airodump_no_beacon"
    assert _entry_of(row)[0]["session_key"] == SESSION_KEYS[1]
    assert out["headline"]["changed"]["downgrades"] == 0
    _validate(out)


def test_d670_wep_and_open_stay_changed():
    b, c = _pb(1), _pb(2)
    out = _run([
        _a(1, b, "wpa", ("WPA", "", "")),
        _k(2, b, "wep", "WEP", K.CRYPT_WEP),
        _a(1, c, "wpa", ("WPA", "", "")),
        _k(2, c, "open", "", 0),
    ])
    rb, rc = _row_of(out, b), _row_of(out, c)
    assert rb["status"] == "changed" and rc["status"] == "changed"
    assert rb in compare.security_changes(out["rows"])
    assert rc["security_direction"] == "downgrade"
    assert out["headline"]["changed"]["downgrades"] >= 1
    _validate(out)


def test_rows_without_evidence_keys_stay_changed():
    b = _pb()
    out = _run([_prow(1, b, security_class="wpa"), _pkis(2, b, security_class="wpa2")])
    assert _row_of(out, b)["status"] == "changed"


def test_three_drives_only_the_airodump_kismet_pair_is_explained():
    b, c = _pb(1), _pb(2)
    sessions = [
        _sess(1, "air-a", "2026-01-01T12:00:00+00:00", "airodump"),
        _sess(2, "air-b", "2026-01-02T12:00:00+00:00", "airodump"),
        _sess(3, "kis-c", "2026-01-03T12:00:00+00:00", "kismet"),
    ]
    out = _run([
        _a(1, b, "wpa", ("WPA", "", "")),
        _a(2, b, "wpa2", ("WPA2", "CCMP", "PSK")),
        _a(1, c, "wpa3_transition", ("WPA3 WPA2", "CCMP", "SAE")),
        _k(3, c, "wpa3", "WPA3", K.SAE_FAMILY | K.CRYPT_CCMP128),
    ], sessions=sessions)
    assert _row_of(out, b)["status"] == "changed"
    rc = _row_of(out, c)
    assert rc["status"] == "persisting" and _entry_of(rc)[0]["reason"] == "kismet_sae_only"
    _validate(out)


# ---- CR-01: an explained row shows the class of the drive the reason does not name ----


def test_r1_with_airodump_observation_shows_the_kismet_class():
    b = _pb()
    out = _run([
        _a(1, b, "wpa", ("WPA", "", "")),
        _k(2, b, "wpa2", "WPA2 AES-CCMP", K.PSK_FAMILY | K.CRYPT_CCMP128),
    ])
    row = _row_of(out, b)
    # strongest_sighting outranks native_peak, so the airodump row is the observation.
    assert row["observation"]["session_key"] == SESSION_KEYS[0]
    assert _entry_of(row)[0]["reason"] == "airodump_no_beacon"
    assert row["security_class"] == "wpa2"
    _validate(out)


def test_r1_blank_privacy_never_shows_open():
    b = _pb()
    out = _run([
        _a(1, b, "open", ("", "", "")),
        _k(2, b, "wpa3", "WPA3", K.SAE_FAMILY | K.CRYPT_CCMP128),
    ])
    row = _row_of(out, b)
    assert row["observation"]["session_key"] == SESSION_KEYS[0]
    assert _entry_of(row)[0]["reason"] == "airodump_no_beacon"
    assert row["security_class"] == "wpa3"
    _validate(out)


def test_r3_with_kismet_observation_shows_the_airodump_class():
    b = _pb()
    out = _run([
        _a(1, b, "wpa3_transition", ("WPA3 WPA2", "CCMP", "SAE"),
           est_method="strongest_interp"),
        _k(2, b, "wpa3", "WPA3", K.SAE_FAMILY | K.CRYPT_CCMP128),
    ])
    row = _row_of(out, b)
    # native_peak outranks strongest_interp, so the Kismet row is the observation.
    assert row["observation"]["session_key"] == SESSION_KEYS[1]
    assert _entry_of(row)[0]["reason"] == "kismet_sae_only"
    assert row["security_class"] == "wpa3_transition"
    _validate(out)


def test_d452_changed_row_still_shows_the_later_class():
    b = _pb()
    out = _run([_a(1, b, "wpa2", ("WPA2", "CCMP", "PSK")), _k(2, b, "open", "", 0)])
    row = _row_of(out, b)
    assert row["status"] == "changed"
    assert row["security_class"] == row["security_to"] == "open"


# ---- WR-01: the security entry carries both classes, base-to-comparison order ----


def test_kismet_first_entry_carries_classes_in_drive_order():
    b = _pb()
    out = _run([
        _k(1, b, "wpa2", "WPA2 AES-CCMP", K.PSK_FAMILY | K.CRYPT_CCMP128),
        _a(2, b, "wpa", ("WPA", "", "")),
    ], sessions=[
        _sess(1, SESSION_KEYS[0], "2026-01-01T12:00:00+00:00", "kismet"),
        _sess(2, SESSION_KEYS[1], "2026-01-02T12:00:00+00:00", "airodump"),
    ])
    row = _row_of(out, b)
    (e,) = _entry_of(row)
    assert (e["from_class"], e["to_class"]) == ("wpa2", "wpa")
    # The classes ride on the entry only: no direction, never a change or a downgrade.
    assert row["security_from"] is None and row["security_to"] is None
    assert row["security_direction"] is None
    assert out["headline"]["changed"]["count"] == 0
    assert out["headline"]["changed"]["downgrades"] == 0
    _validate(out)


def test_collector_field_entries_carry_null_classes():
    b = _pb()
    out = _run([
        _a(1, b, "wpa", ("WPA", "", "")),
        _k(2, b, "wpa2", "WPA2 AES-CCMP", K.PSK_FAMILY | K.CRYPT_CCMP128),
    ])
    others = [e for e in _row_of(out, b)["not_comparable"] if e["field"] != "security_class"]
    assert others
    for e in others:
        assert e["from_class"] is None and e["to_class"] is None
    _validate(out)


# ---- WR-02: R4 refuses a Kismet wep, open or enterprise class, and an SAE flag ----


def _kis_from_bits(bits, priv="OWE"):
    # The class comes from the engine's own mapper, never restated here.
    return _kis(K.kismet_security_class(bits, priv), priv, bits)


def test_r4_planted_wep_with_owe_bit_is_not_explained():
    bits = K.CRYPT_OWE | K.CRYPT_WEP
    h = _kis_from_bits(bits)
    assert h[1] == "wep"
    n = _air("wpa3", "WPA3 WPA2", "CCMP", "OWE")
    assert SE.r4(h, n)  # the KIS-08 predicate still matches; the wrapper refuses it
    assert SE.explain(h, n) is None


def test_r4_planted_enterprise_with_owe_bit_is_not_explained():
    one_x = K.ENTERPRISE_FAMILY & -K.ENTERPRISE_FAMILY  # the lowest enterprise bit
    bits = K.CRYPT_OWE | one_x | K.CRYPT_CCMP128
    h = _kis_from_bits(bits)
    assert h[1] == "enterprise"
    n = _air("wpa3", "WPA3 WPA2", "CCMP", "OWE")
    assert SE.r4(h, n)
    assert SE.explain(h, n) is None


def test_r4_with_an_sae_flag_is_not_explained():
    # D-673: the reviewed R4 shape is "OWE flag with no SAE flag". An airodump privacy
    # without WPA2 keeps r3 from matching, so only the wrapper can refuse this pair.
    bits = K.CRYPT_OWE | K.SAE_FAMILY | K.CRYPT_CCMP128
    h = _kis_from_bits(bits, "WPA3")
    n = _air("wpa2", "WPA2", "CCMP", "OWE")
    assert SE.r4(h, n) and not SE.r3(h, n)
    assert SE.explain(h, n) is None


def test_r4_refusal_map():
    assert SE.REFUSED_KISMET_CLASSES == {
        "R1": ("wep", "open"),
        "R4": ("wep", "open", "enterprise"),
    }
    assert SE.R1_REFUSED_KISMET_CLASSES == SE.REFUSED_KISMET_CLASSES["R1"]


def test_r4_planted_wep_and_enterprise_stay_changed_and_wep_counts_as_downgrade():
    b, c = _pb(1), _pb(2)
    one_x = K.ENTERPRISE_FAMILY & -K.ENTERPRISE_FAMILY
    wep_bits = K.CRYPT_OWE | K.CRYPT_WEP
    ent_bits = K.CRYPT_OWE | one_x | K.CRYPT_CCMP128
    out = _run([
        _a(1, b, "wpa3", ("WPA3 WPA2", "CCMP", "OWE")),
        _k(2, b, K.kismet_security_class(wep_bits, "OWE"), "OWE", wep_bits),
        _a(1, c, "wpa3", ("WPA3 WPA2", "CCMP", "OWE")),
        _k(2, c, K.kismet_security_class(ent_bits, "OWE"), "OWE", ent_bits),
    ])
    rb, rc = _row_of(out, b), _row_of(out, c)
    assert rb["status"] == "changed" and not _entry_of(rb)
    assert rb["security_direction"] == "downgrade"
    assert rc["status"] == "changed" and not _entry_of(rc)
    assert out["headline"]["security_explained"]["count"] == 0
    assert out["headline"]["changed"]["downgrades"] >= 1
    _validate(out)
