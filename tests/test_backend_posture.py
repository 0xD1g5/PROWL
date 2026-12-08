"""Unit tests for `backend.posture` and `pqc.akm_family` (Phase 07.4, D-186..D-200, PQC-04/05).

`backend/posture.py` COUNTS verdicts; it never decides one (D-192). Every verdict here is
built through `pqc.classify` from constructed CSV triples or constructed beacon IE
mappings, never hand-written, so a test cannot drift from the rule it counts. Every
percentage is checked against `queries._pct`, the one rounding rule (D-193).

Everything here is a CONSTRUCTED input. No capture identifier (MAC address, ESSID,
coordinate) appears in this file. The `00-0F-AC:n` / `50-6F-9A:n` strings are IEEE and
WFA suite selectors (an OUI plus a suite type), not addresses.
"""

import ast
import inspect
import re

import pytest

from backend import geo, posture, pqc
from backend.queries import _pct, _posture_pct

# --- constructed inputs ----------------------------------------------------------------


def _v(privacy="", cipher="", auth="", ie=None):
    return pqc.classify(privacy, cipher, auth, ie)


def _ap(verdict, ie=None, manufacturer=None, locally_admin=0, is_self=0):
    return {
        "verdict": verdict,
        "ie": ie,
        "manufacturer": manufacturer,
        "locally_admin": locally_admin,
        "is_self": is_self,
    }


def _ie(
    ie_kind="rsn",
    rsn_group="00-0F-AC:4",
    rsn_pairwise="00-0F-AC:4",
    rsn_akm="00-0F-AC:2",
    wpa1_group=None,
    wpa1_pairwise=None,
    wpa1_akm=None,
    capability=0x0011,
):
    return {
        "ie_kind": ie_kind,
        "capability": capability,
        "rsn_group": rsn_group,
        "rsn_pairwise": rsn_pairwise,
        "rsn_akm": rsn_akm,
        "rsn_raw_hex": None,
        "wpa1_group": wpa1_group,
        "wpa1_pairwise": wpa1_pairwise,
        "wpa1_akm": wpa1_akm,
        "wpa1_raw_hex": None,
    }


def BROKEN():
    return _v("OPN")


def VULNERABLE():
    return _v("WPA3 WPA2", "CCMP", "SAE PSK")


def SAE_ONLY():
    return _v("WPA3", "CCMP", "SAE")


def WEAKENED():
    return _v("WPA2", "CCMP", "PSK")


def UNKNOWN():
    return _v()


# --- pqc.akm_family --------------------------------------------------------------------


def test_akm_family_precedence():
    assert pqc.akm_family(_v("WPA3 WPA2", "CCMP", "SAE PSK")) == "sae_transition"
    assert pqc.akm_family(_v("WPA3", "CCMP", "SAE")) == "sae_only"
    assert pqc.akm_family(_v("WPA2", "CCMP", "MGT")) == "ieee8021x"
    assert pqc.akm_family(_v("WPA3", "CCMP", "OWE")) == "owe"
    dpp = _v("WPA2", "CCMP", "", ie=_ie(rsn_akm="50-6F-9A:2"))
    assert dpp["bucket"] == "quantum_vulnerable"
    assert dpp["source"] == "beacon_ie"
    assert pqc.akm_family(dpp) == "other_public_key"
    assert pqc.akm_family(WEAKENED()) is None
    assert pqc.akm_family(BROKEN()) is None
    assert pqc.akm_family(UNKNOWN()) is None


def test_akm_families_vocabulary():
    assert pqc.AKM_FAMILIES == (
        "sae_transition",
        "sae_only",
        "ieee8021x",
        "owe",
        "other_public_key",
    )


def test_sae_family_names_are_derived_from_the_selector_tables():
    derived = {name for (_, name) in pqc.AKM_SUITES.values() if "SAE" in name} | {"SAE"}
    assert pqc.SAE_FAMILY_NAMES == derived
    assert isinstance(pqc.SAE_FAMILY_NAMES, frozenset)
    assert {"SAE", "FT-SAE", "SAE-EXT-KEY", "FT-SAE-EXT-KEY"} <= pqc.SAE_FAMILY_NAMES


# --- vocabulary ------------------------------------------------------------------------


def test_posture_vocabulary():
    assert posture.CARD_ORDER == (
        "buckets",
        "key_establishment",
        "downgrade",
        "legacy_ciphers",
        "broken",
        "vendors",
        "pmf",
        "states",
    )
    assert posture.PARSE_STATES == ("parsed", "not_parsed")
    assert posture.AXIS_ROWS == (
        "public_key",
        "symmetric_only",
        "post_quantum",
        "already_broken",
        "not_established",
    )
    assert posture.LEGACY_ROWS == ("tkip_any", "tkip_only", "tkip_beside", "tkip_group_only", "wep")
    assert posture.PMF_ROWS == (
        "required",
        "capable",
        "absent",
        "malformed",
        "undecoded",
        "no_rsn_element",
        "no_beacon",
    )
    assert posture.PMF_NOT_CAPTURED == ("no_rsn_element", "no_beacon")
    assert posture.STATE_GROUP_ROWS == (
        "uncertain",
        "outside_us",
        "ambiguous",
        "never_sighted",
        "not_placed",
    )
    assert posture.STATE_ROW_KEYS == ("state",) + posture.STATE_GROUP_ROWS + ("no_track",)
    assert posture.FRAME_CLASSES == ("eapol_key", "eapol_other", "sae_commit", "sae_confirm")
    assert posture.VENDOR_TOP_N == 10
    assert "half-up" not in posture.ROUNDING
    assert "round" in posture.ROUNDING


# --- card 1: buckets -------------------------------------------------------------------


def test_bucket_card_has_all_five_rows_in_order():
    aps = [_ap(BROKEN()), _ap(BROKEN()), _ap(VULNERABLE()), _ap(UNKNOWN())]
    rows = posture.bucket_card(aps, pct=_pct)
    assert [r["bucket"] for r in rows] == list(pqc.PQC_BUCKETS)
    assert [r["count"] for r in rows] == [2, 1, 0, 0, 1]
    assert [r["pct"] for r in rows] == [_pct(c, 4) for c in (2, 1, 0, 0, 1)]
    empty = posture.bucket_card([], pct=_pct)
    assert [r["bucket"] for r in empty] == list(pqc.PQC_BUCKETS)
    assert [(r["count"], r["pct"]) for r in empty] == [(0, 0.0)] * 5


# --- card 2: key-establishment axis ----------------------------------------------------


def test_axis_card_relabels_buckets_and_splits_families():
    aps = [
        _ap(BROKEN()),
        _ap(VULNERABLE()),
        _ap(VULNERABLE()),
        _ap(SAE_ONLY()),
        _ap(_v("WPA2", "CCMP", "MGT")),
        _ap(WEAKENED()),
        _ap(UNKNOWN()),
    ]
    card = posture.axis_card(aps, pct=_pct)
    rows = {r["key"]: r for r in card["rows"]}
    assert [r["key"] for r in card["rows"]] == list(posture.AXIS_ROWS)
    assert rows["public_key"]["count"] == 4
    assert rows["symmetric_only"]["count"] == 1
    assert rows["post_quantum"]["count"] == 0
    assert rows["already_broken"]["count"] == 1
    assert rows["not_established"]["count"] == 1
    for r in card["rows"]:
        assert r["pct"] == _pct(r["count"], 7)
    families = {f["key"]: f["count"] for f in card["families"]}
    assert [f["key"] for f in card["families"]] == list(pqc.AKM_FAMILIES)
    assert families == {
        "sae_transition": 2,
        "sae_only": 1,
        "ieee8021x": 1,
        "owe": 0,
        "other_public_key": 0,
    }
    assert sum(families.values()) == rows["public_key"]["count"]
    for f in card["families"]:
        assert f["pct"] == _pct(f["count"], 7)


def test_axis_rows_map_one_to_one_onto_buckets():
    # Every AXIS_ROWS key pairs with a distinct bucket and every bucket is covered.
    assert sorted(posture._AXIS_BUCKET.values()) == sorted(pqc.PQC_BUCKETS)
    assert tuple(posture._AXIS_BUCKET) == posture.AXIS_ROWS


# --- card 3: downgrade surface ---------------------------------------------------------


def test_downgrade_card_counts_transition_among_sae():
    aps = [_ap(VULNERABLE()), _ap(VULNERABLE()), _ap(SAE_ONLY()), _ap(WEAKENED())]
    card = posture.downgrade_card(aps, pct=_pct)
    assert card["sae"] == 3
    assert card["sae_pct_of_all"] == _pct(3, 4)
    rows = {r["key"]: r for r in card["rows"]}
    assert [r["key"] for r in card["rows"]] == ["sae_transition", "sae_only"]
    assert rows["sae_transition"]["count"] == 2
    assert rows["sae_transition"]["pct_of_subset"] == _pct(2, 3)
    assert rows["sae_transition"]["pct_of_all"] == _pct(2, 4)
    assert rows["sae_only"]["count"] == 1
    assert rows["sae_only"]["pct_of_subset"] == _pct(1, 3)
    none = posture.downgrade_card([_ap(WEAKENED())], pct=_posture_pct)
    assert none["sae"] == 0
    # D-204: 0 of 0 is no percentage, never an invented 0.0; 0 of 1 is a measured 0.0.
    assert all(r["count"] == 0 and r["pct_of_subset"] is None for r in none["rows"])
    assert all(r["pct_of_all"] == 0.0 for r in none["rows"])


def test_posture_pct_is_the_pct_rule_with_no_zero_denominator():
    """D-204: the posture binding is ``_pct`` except that a 0 denominator gives None."""
    assert _posture_pct(0, 0) is None
    assert _posture_pct(3, 0) is None
    for x, n in ((0, 1), (1, 3), (2, 3), (831, 3706), (1, 3706)):
        assert _posture_pct(x, n) == _pct(x, n)
    assert "denominator of 0 gives no percentage" in posture.ROUNDING
    assert "gives 0.0" not in posture.ROUNDING


def _sae_tkip_only():
    """SAE + PSK whose only pairwise cipher is TKIP: arm 2 makes it broken today."""
    v = _v("WPA3 WPA2", "TKIP", "SAE PSK")
    assert (v["bucket"], v["cause"]) == ("broken_today", "tkip_only")
    return v


def _sae_unrecognised_cipher():
    """SAE whose only pairwise cipher is unrecognised: unknown, never vulnerable."""
    v = _v("WPA3", "GMAC", "SAE")
    assert (v["bucket"], v["cause"]) == ("unknown", "cipher_unrecognised")
    return v


def test_sae_family_ignores_the_bucket():
    """D-205: SAE advertisement is read from the AKM names, whatever the bucket."""
    assert pqc.sae_family(VULNERABLE()) == "sae_transition"
    assert pqc.sae_family(SAE_ONLY()) == "sae_only"
    assert pqc.sae_family(_sae_tkip_only()) == "sae_transition"
    assert pqc.sae_family(_sae_unrecognised_cipher()) == "sae_only"
    assert pqc.sae_family(WEAKENED()) is None
    assert pqc.sae_family(BROKEN()) is None
    assert pqc.sae_family(_v("WPA2", "CCMP", "MGT")) is None
    # The axis family split is unchanged: only a quantum_vulnerable verdict has one.
    assert pqc.akm_family(_sae_tkip_only()) is None


def test_downgrade_card_counts_every_sae_advertiser():
    """D-205 / WR-01: a TKIP-only transition AP is the worst downgrade surface, counted."""
    aps = [
        _ap(VULNERABLE()),
        _ap(_sae_tkip_only()),
        _ap(_sae_unrecognised_cipher()),
        _ap(WEAKENED()),
    ]
    card = posture.downgrade_card(aps, pct=_pct)
    rows = {r["key"]: r for r in card["rows"]}
    assert card["sae"] == 3
    assert rows["sae_transition"]["count"] == 2
    assert rows["sae_only"]["count"] == 1
    assert rows["sae_transition"]["pct_of_subset"] == _pct(2, 3)
    assert rows["sae_transition"]["pct_of_all"] == _pct(2, 4)


# --- purity ----------------------------------------------------------------------------


def test_posture_module_is_pure():
    tree = ast.parse(inspect.getsource(posture))
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(a.name for a in node.names)
        if isinstance(node, ast.ImportFrom):
            imported.append(node.module or "")
            imported.extend(f"{node.module}.{a.name}" for a in node.names)
        if isinstance(node, ast.Attribute):
            assert node.attr not in ("execute", "executemany", "executescript", "connect")
    # Positive control: the walk saw the imports the module does make.
    assert "backend" in imported
    assert not [m for m in imported if m.split(".")[0] in ("sqlite3", "engine", "sqlalchemy")]
    assert not [m for m in imported if m.endswith(".engine") or ".engine." in m]


# --- card 4: legacy ciphers ------------------------------------------------------------


def _legacy(aps):
    card = posture.legacy_card(aps, pct=_pct)
    assert [r["key"] for r in card["rows"]] == list(posture.LEGACY_ROWS)
    for r in card["rows"]:
        assert r["pct"] == _pct(r["count"], len(aps))
    return {r["key"]: r["count"] for r in card["rows"]}


def test_legacy_card_tkip_arms():
    beside = _v("WPA2 WPA", "CCMP TKIP", "PSK")
    assert beside["bucket"] == "quantum_weakened"
    assert _legacy([_ap(beside)]) == {
        "tkip_any": 1,
        "tkip_only": 0,
        "tkip_beside": 1,
        "tkip_group_only": 0,
        "wep": 0,
    }
    only = _v("WPA", "TKIP", "PSK")
    assert only["cause"] == "tkip_only"
    assert _legacy([_ap(only)]) == {
        "tkip_any": 1,
        "tkip_only": 1,
        "tkip_beside": 0,
        "tkip_group_only": 0,
        "wep": 0,
    }
    ie = _ie(rsn_group="00-0F-AC:2", rsn_pairwise="00-0F-AC:4")
    group = _v("WPA2", "CCMP", "PSK", ie=ie)
    assert group["source"] == "beacon_ie"
    assert _legacy([_ap(group, ie=ie)]) == {
        "tkip_any": 1,
        "tkip_only": 0,
        "tkip_beside": 0,
        "tkip_group_only": 1,
        "wep": 0,
    }
    # The WPA1 element's group cipher is read too.
    ie1 = _ie(
        ie_kind="both",
        wpa1_group="00-50-F2:2",
        wpa1_pairwise="00-50-F2:4",
        wpa1_akm="00-50-F2:2",
    )
    group1 = _v("WPA2 WPA", "CCMP", "PSK", ie=ie1)
    assert _legacy([_ap(group1, ie=ie1)])["tkip_group_only"] == 1
    # A CSV-decided AP never counts a group cipher: with no IE at all, and with an IE
    # row whose suites were never decoded (the CSV decides, WR-01) but whose group
    # column happens to name TKIP.
    assert sum(_legacy([_ap(WEAKENED())]).values()) == 0
    undecoded = _ie(rsn_group="00-0F-AC:2", rsn_pairwise=None, rsn_akm=None)
    csv_decided = _v("WPA2", "CCMP", "PSK", ie=undecoded)
    assert csv_decided["source"] == "csv"
    assert sum(_legacy([_ap(csv_decided, ie=undecoded)]).values()) == 0
    wep = _v("WEP", "WEP", "")
    assert _legacy([_ap(wep)]) == {
        "tkip_any": 0,
        "tkip_only": 0,
        "tkip_beside": 0,
        "tkip_group_only": 0,
        "wep": 1,
    }
    mixed = [_ap(beside), _ap(only), _ap(group, ie=ie), _ap(wep), _ap(WEAKENED())]
    assert _legacy(mixed) == {
        "tkip_any": 3,
        "tkip_only": 1,
        "tkip_beside": 1,
        "tkip_group_only": 1,
        "wep": 1,
    }


def test_legacy_tkip_only_is_a_cipher_fact_not_the_cause():
    """IN-01: "TKIP only" counts TKIP pairwise with no non-broken pairwise beside it.

    The cause precedence is open, then wep, then tkip, so an AP offering only WEP and
    TKIP has cause ``wep`` and an open + TKIP AP has cause ``open``; both still offer
    TKIP and nothing stronger, so both are TKIP-only APs.
    """
    wep_tkip = _v("WPA WEP", "TKIP WEP", "PSK")
    open_tkip = _v("OPN WPA", "TKIP", "PSK")
    plain = _v("WPA", "TKIP", "PSK")
    beside = _v("WPA2 WPA", "CCMP TKIP", "PSK")
    assert (wep_tkip["cause"], open_tkip["cause"], plain["cause"]) == ("wep", "open", "tkip_only")
    counts = _legacy([_ap(wep_tkip), _ap(open_tkip), _ap(plain), _ap(beside)])
    assert counts["tkip_only"] == 3
    assert counts["tkip_beside"] == 1
    assert counts["tkip_any"] == 4


def test_legacy_card_wep_group_cipher_from_the_beacon():
    ie = _ie(rsn_group="00-0F-AC:1", rsn_pairwise="00-0F-AC:4")
    v = _v("WPA2", "CCMP", "PSK", ie=ie)
    assert v["source"] == "beacon_ie" and v["bucket"] == "quantum_weakened"
    assert _legacy([_ap(v, ie=ie)])["wep"] == 1


# --- card 5: already broken ------------------------------------------------------------


def test_broken_causes_are_exactly_the_first_four():
    assert set(pqc.PQC_CAUSES[:4]) == set(pqc._CAUSE_FOR_PATH.values()) | {"wpa_no_cipher"}


def _broken_aps():
    return [
        _ap(_v("OPN")),
        _ap(_v("OPN")),
        _ap(_v("WEP", "WEP", "")),
        _ap(_v("WPA", "TKIP", "PSK")),
        _ap(_v("WPA")),
        _ap(WEAKENED()),
        _ap(VULNERABLE()),
    ]


def test_broken_card_rows_follow_the_cause_order():
    aps = _broken_aps()
    card = posture.broken_card(aps, pct=_pct)
    assert card["total"] == 5
    assert card["pct_of_all"] == _pct(5, 7)
    assert [r["key"] for r in card["rows"]] == list(pqc.PQC_CAUSES[:4])
    assert [r["count"] for r in card["rows"]] == [2, 1, 1, 1]
    for r in card["rows"]:
        assert r["pct_of_subset"] == _pct(r["count"], 5)
        assert r["pct_of_all"] == _pct(r["count"], 7)
    assert sum(r["count"] for r in card["rows"]) == card["total"]


def test_broken_card_reads_the_constant_at_call_time(monkeypatch):
    monkeypatch.setattr(pqc, "WPA_WITHOUT_CIPHER_IS_BROKEN", False)
    aps = _broken_aps()
    wpa = [
        ap
        for ap in aps
        if ap["verdict"]["privacy_raw"] == "WPA" and ap["verdict"]["cipher_raw"] == ""
    ]
    assert len(wpa) == 1
    assert wpa[0]["verdict"]["bucket"] == "unknown"
    card = posture.broken_card(aps, pct=_pct)
    assert [r["key"] for r in card["rows"]] == ["open", "wep", "tkip_only"]
    assert card["total"] == 4
    assert sum(r["count"] for r in card["rows"]) == 4


# --- card 6: vendors -------------------------------------------------------------------

LAA_LABEL = "Locally administered (randomized)"


def test_vendor_card_laa_first_then_null_then_named():
    aps = [
        _ap(VULNERABLE(), manufacturer=LAA_LABEL, locally_admin=1),
        _ap(VULNERABLE(), manufacturer=None, locally_admin=1),
        _ap(VULNERABLE(), manufacturer=None, locally_admin=0),
        _ap(VULNERABLE(), manufacturer="Acme Ltd", locally_admin=0),
        _ap(SAE_ONLY(), manufacturer="Acme Ltd", locally_admin=0),
        # Not quantum_vulnerable: never counted.
        _ap(WEAKENED(), manufacturer="Acme Ltd"),
        _ap(BROKEN(), manufacturer=None),
        _ap(UNKNOWN(), manufacturer=LAA_LABEL, locally_admin=1),
    ]
    card = posture.vendor_card(aps, pct=_pct)
    assert card["total"] == 5
    assert card["pct_of_all"] == _pct(5, 8)
    assert card["locally_administered"] == {"count": 2, "pct": _pct(2, 5)}
    assert card["unknown_vendor"] == {"count": 1, "pct": _pct(1, 5)}
    assert card["named"] == [{"manufacturer": "Acme Ltd", "count": 2, "pct": _pct(2, 5)}]
    assert LAA_LABEL not in [r["manufacturer"] for r in card["named"]]
    assert card["other"] == {"count": 0, "manufacturers": 0, "pct": 0.0}


def test_vendor_card_top_ten_and_other():
    aps = []
    for i in range(12):
        aps += [_ap(VULNERABLE(), manufacturer=f"Vendor {i:02d}")] * (13 - i)
    card = posture.vendor_card(aps, pct=_pct)
    total = sum(range(2, 14))
    assert card["total"] == total
    assert len(card["named"]) == posture.VENDOR_TOP_N
    assert [r["manufacturer"] for r in card["named"]] == [f"Vendor {i:02d}" for i in range(10)]
    assert [r["count"] for r in card["named"]] == list(range(13, 3, -1))
    for r in card["named"]:
        assert r["pct"] == _pct(r["count"], total)
    assert card["other"] == {"count": 3 + 2, "manufacturers": 2, "pct": _pct(5, total)}
    assert card["unknown_vendor"] == {"count": 0, "pct": 0.0}
    assert card["locally_administered"] == {"count": 0, "pct": 0.0}
    few = posture.vendor_card([_ap(VULNERABLE(), manufacturer="Acme Ltd")], pct=_pct)
    assert few["other"] == {"count": 0, "manufacturers": 0, "pct": 0.0}
    empty = posture.vendor_card([], pct=_pct)
    assert empty["total"] == 0 and empty["named"] == []
    assert empty["unknown_vendor"] == {"count": 0, "pct": 0.0}
    assert empty["locally_administered"] == {"count": 0, "pct": 0.0}


def test_vendor_tie_order_is_code_point():
    aps = [
        _ap(VULNERABLE(), manufacturer="eero inc."),
        _ap(VULNERABLE(), manufacturer="eero inc."),
        _ap(VULNERABLE(), manufacturer="Zeta"),
        _ap(VULNERABLE(), manufacturer="Zeta"),
        _ap(VULNERABLE(), manufacturer="Most"),
        _ap(VULNERABLE(), manufacturer="Most"),
        _ap(VULNERABLE(), manufacturer="Most"),
    ]
    card = posture.vendor_card(aps, pct=_pct)
    assert [r["manufacturer"] for r in card["named"]] == ["Most", "Zeta", "eero inc."]


# --- card 7: PMF -----------------------------------------------------------------------


def test_pmf_card_rows():
    inputs = [
        ("rsn", 1, 1),
        ("both", 1, 0),
        ("rsn", 1, 0),
        ("rsn", 0, 0),
        ("rsn", 0, 1),
        ("rsn", None, None),
        ("both", 1, None),
        ("none", None, None),
        ("wpa1", None, None),
        None,
    ]
    n = len(inputs)
    card = posture.pmf_card("parsed", inputs, n, pct=_pct)
    assert card["state"] == "parsed"
    assert [r["key"] for r in card["rows"]] == list(posture.PMF_ROWS)
    counts = {r["key"]: r["count"] for r in card["rows"]}
    assert counts == {
        "required": 1,
        "capable": 2,
        "absent": 1,
        "malformed": 1,
        "undecoded": 2,
        "no_rsn_element": 2,
        "no_beacon": 1,
    }
    assert card["rsn"] == 7
    assert card["rsn_pct_of_all"] == _pct(7, n)
    for r in card["rows"]:
        if r["key"] in posture.PMF_NOT_CAPTURED:
            assert r["pct_of_subset"] is None
        else:
            assert r["pct_of_subset"] == _pct(r["count"], 7)
        assert r["pct_of_all"] == _pct(r["count"], n)
    assert sum(counts.values()) == n
    empty = posture.pmf_card("parsed", [], 0, pct=_pct)
    assert [r["key"] for r in empty["rows"]] == list(posture.PMF_ROWS)
    assert all(r["count"] == 0 for r in empty["rows"])
    assert empty["rsn"] == 0


def test_pmf_card_not_parsed_is_never_zero():
    card = posture.pmf_card("not_parsed", [], 12, pct=_pct)
    assert card["state"] == "not_parsed"
    assert card["rsn"] is None
    assert card["rsn_pct_of_all"] is None
    assert [r["key"] for r in card["rows"]] == list(posture.PMF_ROWS)
    for r in card["rows"]:
        assert r["count"] is None
        assert r["pct_of_subset"] is None
        assert r["pct_of_all"] is None


# --- card 8: states --------------------------------------------------------------------

TRACKED = {"kind": "states", "entries": [], "fixes": 3}


def _geo(kind, code=None, name=None):
    verdict = {key: None for key in geo.ROW_KEYS}
    verdict.update({"kind": kind, "code": code, "name": name})
    verdict["candidates"] = []
    verdict["position_in"] = []
    verdict["includes_outside"] = False
    return verdict


def _rows(card):
    return {(r["key"], r["code"]): r for r in card["rows"]}


def _split(row):
    assert [b["bucket"] for b in row["buckets"]] == list(pqc.PQC_BUCKETS)
    assert sum(b["count"] for b in row["buckets"]) == row["count"]
    return {b["bucket"]: b["count"] for b in row["buckets"] if b["count"]}


def test_state_card_rows_and_groups():
    geo_rows = [
        (_geo("state", "NH", "New Hampshire"), "quantum_weakened"),
        (_geo("state", "KS", "Kansas"), "quantum_weakened"),
        (_geo("state", "KS", "Kansas"), "broken_today"),
        (_geo("state", "VT", "Vermont"), "quantum_vulnerable"),
        (_geo("uncertain"), "quantum_weakened"),
        (geo.unknown("never_sighted"), "unknown"),
        (geo.unknown("never_sighted"), "broken_today"),
        (geo.unknown("not_placed"), "quantum_vulnerable"),
    ]
    n = len(geo_rows)
    card = posture.state_card(TRACKED, geo_rows, n, pct=_pct)
    assert card["track_states"] is TRACKED
    keys = [(r["key"], r["code"]) for r in card["rows"]]
    assert keys == [
        ("state", "KS"),
        ("state", "NH"),
        ("state", "VT"),
        ("uncertain", None),
        ("outside_us", None),
        ("ambiguous", None),
        ("never_sighted", None),
        ("not_placed", None),
    ]
    rows = _rows(card)
    assert rows[("state", "KS")]["name"] == "Kansas"
    assert rows[("state", "KS")]["count"] == 2
    assert _split(rows[("state", "KS")]) == {"broken_today": 1, "quantum_weakened": 1}
    assert rows[("outside_us", None)]["count"] == 0
    assert _split(rows[("outside_us", None)]) == {}
    assert _split(rows[("never_sighted", None)]) == {"unknown": 1, "broken_today": 1}
    for r in card["rows"]:
        assert r["key"] in posture.STATE_ROW_KEYS
        assert r["pct"] == _pct(r["count"], n)
        _split(r)
    assert sum(r["count"] for r in card["rows"]) == n


def test_state_card_ambiguous_is_its_own_row():
    geo_rows = [
        (posture.AMBIGUOUS, "unknown"),
        (_geo("state", "KS", "Kansas"), "quantum_weakened"),
    ]
    card = posture.state_card(TRACKED, geo_rows, 2, pct=_pct)
    rows = _rows(card)
    amb = rows[("ambiguous", None)]
    assert amb["count"] == 1 and amb["code"] is None and amb["name"] is None
    assert _split(amb) == {"unknown": 1}
    assert rows[("state", "KS")]["count"] == 1
    assert rows[("never_sighted", None)]["count"] == 0
    assert [r["key"] for r in card["rows"] if r["key"] == "state"] == ["state"]


def test_state_card_trackless():
    track = {"kind": "no_track", "entries": [], "fixes": 0}
    geo_rows = [
        (geo.unknown("no_track"), "broken_today"),
        (geo.unknown("no_track"), "quantum_weakened"),
        (geo.unknown("no_track"), "quantum_weakened"),
    ]
    card = posture.state_card(track, geo_rows, 3, pct=_pct)
    assert card["track_states"] is track
    assert len(card["rows"]) == 1
    row = card["rows"][0]
    assert row["key"] == "no_track" and row["code"] is None and row["name"] is None
    assert row["count"] == 3 and row["pct"] == _pct(3, 3)
    assert _split(row) == {"broken_today": 1, "quantum_weakened": 2}


NO_TRACK_BLOCK = {"kind": "no_track", "entries": [], "fixes": 0}


def _native_geo_rows():
    return [
        (_geo("state", "KS", "Kansas"), "quantum_weakened"),
        (_geo("state", "NH", "New Hampshire"), "broken_today"),
        (_geo("uncertain"), "quantum_weakened"),
        (geo.unknown("not_placed"), "quantum_vulnerable"),
    ]


def test_state_card_native_never_collapses_to_no_track():
    """FE-CR-01: a Kismet session is placed at its own fix, so no route never collapses."""
    geo_rows = _native_geo_rows()
    n = len(geo_rows)
    card = posture.state_card(NO_TRACK_BLOCK, geo_rows, n, pct=_pct, native=True)
    assert card["track_states"] is NO_TRACK_BLOCK
    keys = [(r["key"], r["code"]) for r in card["rows"]]
    assert ("no_track", None) not in keys
    assert keys == [
        ("state", "KS"),
        ("state", "NH"),
        *((k, None) for k in posture.STATE_GROUP_ROWS),
    ]
    rows = _rows(card)
    assert rows[("uncertain", None)]["count"] == 1
    assert rows[("not_placed", None)]["count"] == 1
    assert sum(r["count"] for r in card["rows"]) == n


def test_state_card_default_still_collapses_a_trackless_session():
    geo_rows = _native_geo_rows()
    card = posture.state_card(NO_TRACK_BLOCK, geo_rows, len(geo_rows), pct=_pct)
    assert [r["key"] for r in card["rows"]] == ["no_track"]
    explicit = posture.state_card(NO_TRACK_BLOCK, geo_rows, len(geo_rows), pct=_pct, native=False)
    assert explicit == card


def test_state_card_refuses_no_track_cause_in_a_tracked_session():
    with pytest.raises(ValueError):
        posture.state_card(TRACKED, [(geo.unknown("no_track"), "unknown")], 1, pct=_pct)


# --- card 9: captured ciphertext -------------------------------------------------------


def test_captured_card_counts_frames_and_bssids():
    card = posture.captured_card("parsed", [(0, 292, 0, 0), (0, 0, 2, 0), (0, 0, 0, 0)])
    assert card == {
        "state": "parsed",
        "eapol_key": {"frames": 0, "bssids": 0},
        "eapol_other": {"frames": 292, "bssids": 1},
        "sae_commit": {"frames": 2, "bssids": 1},
        "sae_confirm": {"frames": 0, "bssids": 0},
    }
    assert tuple(card) == ("state",) + posture.FRAME_CLASSES


def test_captured_card_not_parsed():
    card = posture.captured_card("not_parsed", [])
    assert card["state"] == "not_parsed"
    for cls in posture.FRAME_CLASSES:
        assert card[cls] == {"frames": None, "bssids": None}


def _walk_keys(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk_keys(v)


def test_captured_block_keys_carry_no_denominator():
    banned = re.compile(r"pct|aps|percent|denominator")
    for card in (
        posture.captured_card("parsed", [(3, 1, 2, 1)]),
        posture.captured_card("not_parsed", []),
    ):
        keys = list(_walk_keys(card))
        assert len(keys) == 1 + 3 * len(posture.FRAME_CLASSES)  # the walk saw every key
        assert [k for k in keys if banned.search(k)] == []
    # Positive control: the same census flags a block that does carry a denominator.
    assert [k for k in _walk_keys({"x": {"pct_of_aps": 1}}) if banned.search(k)]
