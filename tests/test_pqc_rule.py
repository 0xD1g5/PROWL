"""Rule tests for `backend.pqc` (Phase 07.2, D-145..D-158, operator confirmation 2026-10-01).

`backend/pqc.py` is THE post-quantum rule: one pure `classify` over the airodump CSV
fields and, when one exists, this session's beacon IE row. Every later surface (row and
detail reads, filter, sort, 07.4 posture, 10.2 reports) calls it, so a verdict pinned
here is the verdict those surfaces show.

Everything here is a CONSTRUCTED input. No capture identifier (MAC address, ESSID,
coordinate) appears in this file. The `00-0F-AC:n` / `00-50-F2:n` strings are IEEE and
WFA suite selectors (an OUI plus a suite type), not addresses. The ref-drive pins follow in
Plan 03.
"""

import ast
import inspect

from backend import pqc
from engine import kismet as ek

# --- vocabularies --------------------------------------------------------------------


def test_buckets_in_declared_order():
    assert pqc.PQC_BUCKETS == (
        "broken_today",
        "quantum_vulnerable",
        "quantum_weakened",
        "pqc_safe",
        "unknown",
    )


def test_sources_in_declared_order():
    assert pqc.PQC_SOURCES == ("beacon_ie", "csv", "kismet")


def test_causes_in_declared_order():
    assert pqc.PQC_CAUSES == (
        "open",
        "wep",
        "tkip_only",
        "wpa_no_cipher",
        "shor",
        "grover",
        "allowlisted",
        "no_evidence",
        "akm_not_captured",
        "akm_unrecognised",
        "cmac_ambiguous",
        "wpa_no_cipher_unknown",
        "csv_unclassified",
        "cipher_unrecognised",
        "kismet_unclassified",
    )


def test_akm_kinds_in_declared_order():
    assert pqc.AKM_KINDS == ("psk", "public_key", "ambiguous", "unrecognised")


def test_broken_paths_in_declared_order():
    assert pqc.BROKEN_PATHS == ("open", "wep", "tkip")


def test_the_pqc_safe_allowlist_ships_empty():
    # D-145 arm 6: declared, empty. A draft AKM is NOT allowlisted.
    assert isinstance(pqc.PQC_SAFE_AKMS, frozenset)
    assert pqc.PQC_SAFE_AKMS == frozenset()


def test_wpa_without_cipher_constant_is_the_operator_confirmed_reading():
    assert pqc.WPA_WITHOUT_CIPHER_IS_BROKEN is True


def test_nist_for_bits_has_no_level_zero():
    assert pqc.NIST_FOR_BITS == {64: "L1", 128: "L5"}
    for value in pqc.NIST_FOR_BITS.values():
        assert value not in ("L0", "Level 0", 0)


EXPECTED_ROW_KEYS = (
    "bucket",
    "bits",
    "bits_exact",
    "nist",
    "source",
    "cause",
    "privacy_raw",
    "cipher_raw",
    "auth_raw",
    "ie_kind",
    "akm_selectors",
    "pairwise_selectors",
    "rsn_raw_hex",
    "wpa1_raw_hex",
)

EXPECTED_DETAIL_KEYS = (
    "bucket",
    "bits",
    "bits_exact",
    "nist",
    "source",
    "cause",
    "privacy_raw",
    "cipher_raw",
    "auth_raw",
    "akms",
    "pairwise",
    "ie_kind",
    "akm_selectors",
    "pairwise_selectors",
    "rsn_raw_hex",
    "wpa1_raw_hex",
    "legacy_ciphers",
    "open_path",
    "broken_paths",
    "disagreement",
)


def test_row_and_detail_keys_are_the_wire_contract():
    assert pqc.ROW_KEYS == EXPECTED_ROW_KEYS
    assert pqc.DETAIL_KEYS == EXPECTED_DETAIL_KEYS
    assert len(pqc.ROW_KEYS) == 14
    assert len(pqc.DETAIL_KEYS) == 20


def test_row_keys_are_an_order_preserving_subset_of_detail_keys():
    positions = [pqc.DETAIL_KEYS.index(k) for k in pqc.ROW_KEYS]
    assert positions == sorted(positions)


def test_row_keys_carry_the_d150_ie_evidence():
    for key in ("ie_kind", "akm_selectors", "pairwise_selectors", "rsn_raw_hex", "wpa1_raw_hex"):
        assert key in pqc.ROW_KEYS


# --- selector tables -----------------------------------------------------------------

# The pin IS the literal. Cross-checked in RESEARCH against hostap wpa_common.h and
# Wireshark packet-ieee80211.c; names are UI-SPEC's "Display names the rule module declares".
EXPECTED_AKM_SUITES = {
    "00-0F-AC:1": ("public_key", "802.1X/EAP"),
    "00-0F-AC:2": ("psk", "PSK"),
    "00-0F-AC:3": ("public_key", "FT-802.1X"),
    "00-0F-AC:4": ("psk", "FT-PSK"),
    "00-0F-AC:5": ("public_key", "802.1X-SHA256"),
    "00-0F-AC:6": ("psk", "PSK-SHA256"),
    "00-0F-AC:8": ("public_key", "SAE"),
    "00-0F-AC:9": ("public_key", "FT-SAE"),
    "00-0F-AC:11": ("public_key", "802.1X Suite B"),
    "00-0F-AC:12": ("public_key", "802.1X Suite B 192"),
    "00-0F-AC:13": ("public_key", "FT-802.1X Suite B 192"),
    "00-0F-AC:14": ("public_key", "FILS-SHA256"),
    "00-0F-AC:15": ("public_key", "FILS-SHA384"),
    "00-0F-AC:16": ("public_key", "FT-FILS-SHA256"),
    "00-0F-AC:17": ("public_key", "FT-FILS-SHA384"),
    "00-0F-AC:18": ("public_key", "OWE"),
    "00-0F-AC:19": ("psk", "FT-PSK-SHA384"),
    "00-0F-AC:20": ("psk", "PSK-SHA384"),
    "00-0F-AC:21": ("public_key", "PASN"),
    "00-0F-AC:22": ("public_key", "FT-802.1X-SHA384"),
    "00-0F-AC:23": ("public_key", "802.1X-SHA384"),
    "00-0F-AC:24": ("public_key", "SAE-EXT-KEY"),
    "00-0F-AC:25": ("public_key", "FT-SAE-EXT-KEY"),
    "00-0F-AC:29": ("public_key", "EPPKE"),
    "00-50-F2:1": ("public_key", "802.1X/EAP (WPA1)"),
    "00-50-F2:2": ("psk", "PSK (WPA1)"),
    "00-40-96:0": ("public_key", "CCKM"),
    "50-6F-9A:1": ("public_key", "OSEN"),
    "50-6F-9A:2": ("public_key", "DPP"),
}

EXPECTED_CIPHER_SUITES = {
    "00-0F-AC:1": ("WEP-40", True, None),
    "00-0F-AC:2": ("TKIP", True, None),
    "00-0F-AC:3": ("WRAP", False, 64),
    "00-0F-AC:4": ("CCMP-128", False, 64),
    "00-0F-AC:5": ("WEP-104", True, None),
    "00-0F-AC:8": ("GCMP-128", False, 64),
    "00-0F-AC:9": ("GCMP-256", False, 128),
    "00-0F-AC:10": ("CCMP-256", False, 128),
    "00-50-F2:1": ("WEP-40", True, None),
    "00-50-F2:2": ("TKIP", True, None),
    "00-50-F2:4": ("CCMP-128", False, 64),
    "00-50-F2:5": ("WEP-104", True, None),
}

EXPECTED_AUTH_TOKENS = {
    "PSK": ("psk", "PSK"),
    "MGT": ("public_key", "802.1X/EAP"),
    "SAE": ("public_key", "SAE"),
    "OWE": ("public_key", "OWE"),
    "CMAC": ("ambiguous", "CMAC (AKM 6 or 13)"),
    "SKA": ("wep", "WEP shared key"),
    "OPN": ("wep", "WEP open system"),
}

EXPECTED_CIPHER_TOKENS = {
    "CCMP": ("CCMP", False, 64),
    "GCMP": ("GCMP", False, 64),
    "WRAP": ("WRAP", False, 64),
    "TKIP": ("TKIP", True, None),
    "WEP": ("WEP", True, None),
    "WEP40": ("WEP-40", True, None),
    "WEP104": ("WEP-104", True, None),
}


def test_akm_suites_table_is_pinned_literally():
    assert pqc.AKM_SUITES == EXPECTED_AKM_SUITES


def test_akm_kinds_in_the_table_are_declared_kinds():
    assert {kind for kind, _ in pqc.AKM_SUITES.values()} <= set(pqc.AKM_KINDS)


def test_tdls_peerkey_and_draft_pqc_akms_are_not_recognised():
    # RESEARCH Pitfall 3: the P802.11bt draft AKMs stay unrecognised, never allowlisted.
    for selector in ("00-0F-AC:7", "00-0F-AC:10", "00-0F-AC:31", "00-0F-AC:32"):
        assert selector not in pqc.AKM_SUITES
        assert selector not in pqc.PQC_SAFE_AKMS


def test_cipher_suites_table_is_pinned_literally():
    assert pqc.CIPHER_SUITES == EXPECTED_CIPHER_SUITES


def test_broken_ciphers_carry_no_bit_figure():
    for name, broken, bits in pqc.CIPHER_SUITES.values():
        if broken:
            assert bits is None, name
        else:
            assert bits in pqc.NIST_FOR_BITS, name


def test_group_management_suites_are_not_pairwise_ciphers():
    assert pqc.GROUP_MGMT_SUITES == frozenset(
        {"00-0F-AC:6", "00-0F-AC:11", "00-0F-AC:12", "00-0F-AC:13"}
    )
    for selector in pqc.GROUP_MGMT_SUITES:
        assert selector not in pqc.CIPHER_SUITES


def test_use_group_cipher_selectors_are_declared():
    assert pqc.USE_GROUP_CIPHER == frozenset({"00-0F-AC:0", "00-50-F2:0"})


def test_airodump_auth_token_table_is_pinned_literally():
    assert pqc.AIRODUMP_AUTH_TOKENS == EXPECTED_AUTH_TOKENS


def test_ska_and_opn_auth_tokens_mark_the_wep_path_not_an_akm():
    for token in ("SKA", "OPN"):
        kind, _ = pqc.AIRODUMP_AUTH_TOKENS[token]
        assert kind not in pqc.AKM_KINDS
        assert kind in pqc.BROKEN_PATHS


def test_airodump_cipher_token_table_is_pinned_literally():
    assert pqc.AIRODUMP_CIPHER_TOKENS == EXPECTED_CIPHER_TOKENS
    assert "GMAC" not in pqc.AIRODUMP_CIPHER_TOKENS


# The tables every selector literal must live in (D-145 "declared once").
SELECTOR_TABLES = {"AKM_SUITES", "CIPHER_SUITES", "GROUP_MGMT_SUITES", "USE_GROUP_CIPHER"}


def _is_selector_literal(node):
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and ("00-0F-AC:" in node.value or "00-50-F2:" in node.value)
    )


def test_every_selector_literal_lives_in_a_table():
    tree = ast.parse(inspect.getsource(pqc))
    inside = set()
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = {t.id for t in targets if isinstance(t, ast.Name)}
            if names & SELECTOR_TABLES:
                inside.update(id(n) for n in ast.walk(node.value))
    stray = [
        n.value for n in ast.walk(tree) if _is_selector_literal(n) and id(n) not in inside
    ]
    assert stray == []


def test_the_rule_imports_nothing_from_the_engine():
    tree = ast.parse(inspect.getsource(pqc))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(not a.name.startswith("engine") for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("engine")


# --- builders ------------------------------------------------------------------------

PSK = "00-0F-AC:2"
CCMP = "00-0F-AC:4"
RSN_HEX = "0100000fac040100000fac040100000fac020000"


def csv(p, c, a):
    """The three airodump CSV fields, verbatim, as classify's positional arguments."""
    return (p, c, a)


def ie(
    kind,
    akm=(PSK,),
    pairwise=(CCMP,),
    group=CCMP,
    capability=0x0411,
    wpa1_akm=None,
    wpa1_pairwise=None,
    wpa1_group=None,
):
    """A beacon_ie-shaped row (prowl_beacons._ie_row): selectors joined by one space."""

    def joined(xs):
        return None if xs is None else " ".join(xs)

    row = {
        "ie_kind": kind,
        "capability": capability,
        "rsn_group": None,
        "rsn_pairwise": None,
        "rsn_akm": None,
        "rsn_raw_hex": None,
        "wpa1_group": None,
        "wpa1_pairwise": None,
        "wpa1_akm": None,
        "wpa1_raw_hex": None,
    }
    if kind in ("rsn", "both"):
        row.update(
            rsn_group=group,
            rsn_pairwise=joined(pairwise),
            rsn_akm=joined(akm),
            rsn_raw_hex=RSN_HEX,
        )
    if kind in ("wpa1", "both"):
        row.update(
            wpa1_group=wpa1_group or "00-50-F2:2",
            wpa1_pairwise=joined(wpa1_pairwise),
            wpa1_akm=joined(wpa1_akm),
            wpa1_raw_hex="0050f201",
        )
    return row


def run(fields, ie_row=None):
    return pqc.classify(*fields, ie=ie_row)


def figure_less(v):
    assert v["bits"] is None
    assert v["bits_exact"] is None
    assert v["nist"] is None


# --- arm 1: no evidence --------------------------------------------------------------


def test_arm1_all_empty_csv_and_no_ie_is_unknown_no_evidence():
    for fields in (csv("", "", ""), csv(None, None, None)):
        v = run(fields)
        assert (v["bucket"], v["cause"], v["source"]) == ("unknown", "no_evidence", None)
        figure_less(v)


# --- arm 2: every path broken today --------------------------------------------------


def test_arm2_open():
    v = run(csv("OPN", "", ""))
    assert (v["bucket"], v["cause"], v["source"]) == ("broken_today", "open", "csv")
    assert v["broken_paths"] == ["open"]
    assert v["open_path"] is True
    figure_less(v)


def test_arm2_wep():
    v = run(csv("WEP", "WEP", ""))
    assert (v["bucket"], v["cause"]) == ("broken_today", "wep")
    assert v["broken_paths"] == ["wep"]


def test_arm2_wep_with_shared_key_auth_is_not_an_akm():
    v = run(csv("WEP", "WEP", "SKA"))
    assert (v["bucket"], v["cause"]) == ("broken_today", "wep")
    assert v["akms"] == []


def test_arm2_tkip_only():
    v = run(csv("WPA2", "TKIP", "PSK"))
    assert (v["bucket"], v["cause"]) == ("broken_today", "tkip_only")
    assert v["broken_paths"] == ["tkip"]
    assert v["legacy_ciphers"] == []
    figure_less(v)


def test_arm2_cause_is_the_first_broken_path_in_declared_order():
    v = run(csv("WPA2 OPN", "TKIP", "PSK"))
    assert (v["bucket"], v["cause"]) == ("broken_today", "open")
    assert v["broken_paths"] == ["open", "tkip"]


# --- the operator's constant (WPA with no cipher) ------------------------------------


def test_wpa_without_cipher_is_broken_today_by_the_operator_constant():
    v = run(csv("WPA", "", ""))
    assert (v["bucket"], v["cause"]) == ("broken_today", "wpa_no_cipher")
    assert v["broken_paths"] == []
    assert v["legacy_ciphers"] == []
    figure_less(v)


def test_flipping_the_constant_makes_wpa_without_cipher_unknown(monkeypatch):
    monkeypatch.setattr(pqc, "WPA_WITHOUT_CIPHER_IS_BROKEN", False)
    v = run(csv("WPA", "", ""))
    assert (v["bucket"], v["cause"]) == ("unknown", "wpa_no_cipher_unknown")
    figure_less(v)


# --- arm 3: AKM not captured ---------------------------------------------------------


def test_arm3_non_broken_cipher_with_blank_auth_is_never_guessed():
    v = run(csv("WPA2", "CCMP", ""))
    assert (v["bucket"], v["cause"]) == ("unknown", "akm_not_captured")
    figure_less(v)


# --- arm 4: public-key key establishment (D-146) -------------------------------------


def test_arm4_wpa3_transition_is_vulnerable():
    v = run(csv("WPA3 WPA2", "CCMP", "SAE PSK"))
    assert (v["bucket"], v["cause"]) == ("quantum_vulnerable", "shor")
    figure_less(v)
    assert [a["kind"] for a in v["akms"]] == ["public_key", "psk"]


def test_arm4_every_public_key_token_is_vulnerable():
    for fields in (
        csv("WPA2", "CCMP", "MGT"),
        csv("WPA3", "CCMP", "OWE"),
        csv("WPA3", "CCMP", "SAE"),
    ):
        v = run(fields)
        assert (v["bucket"], v["cause"]) == ("quantum_vulnerable", "shor"), fields
        figure_less(v)


# --- arm 5: PSK-family only (D-147) --------------------------------------------------


def test_arm5_tkip_beside_ccmp_is_weakened_and_names_tkip():
    v = run(csv("WPA2 WPA", "CCMP TKIP", "PSK"))
    assert (v["bucket"], v["cause"], v["source"]) == ("quantum_weakened", "grover", "csv")
    assert (v["bits"], v["bits_exact"], v["nist"]) == (64, False, "L1")
    assert v["legacy_ciphers"] == ["TKIP"]
    assert v["broken_paths"] == ["tkip"]


# --- D-148: open beside secured ------------------------------------------------------


def test_d148_open_beside_enterprise_is_vulnerable_with_the_open_path_named():
    v = run(csv("WPA2 OPN", "CCMP", "MGT"))
    assert v["bucket"] == "quantum_vulnerable"
    assert v["open_path"] is True
    assert v["broken_paths"] == ["open"]


# --- CMAC (RESEARCH A5) --------------------------------------------------------------


def test_cmac_without_a_public_key_token_or_ie_is_ambiguous():
    v = run(csv("WPA2", "CCMP", "CMAC PSK"))
    assert (v["bucket"], v["cause"]) == ("unknown", "cmac_ambiguous")
    figure_less(v)
    assert v["akms"][0] == {
        "selector": None,
        "token": "CMAC",
        "name": "CMAC (AKM 6 or 13)",
        "kind": "ambiguous",
    }


def test_cmac_beside_sae_is_vulnerable():
    v = run(csv("WPA3 WPA2", "CCMP", "SAE CMAC PSK"))
    assert v["bucket"] == "quantum_vulnerable"


def test_cmac_resolved_by_the_beacon_is_weakened():
    v = run(csv("WPA2", "CCMP", "CMAC PSK"), ie("rsn", akm=[PSK, "00-0F-AC:6"]))
    assert (v["bucket"], v["source"]) == ("quantum_weakened", "beacon_ie")
    assert v["disagreement"] == {"csv_bucket": "unknown", "ie_bucket": "quantum_weakened"}


# --- unrecognised AKMs and the allowlist ---------------------------------------------


def test_a_draft_pqc_akm_alone_is_unknown_never_safe_or_weakened():
    v = run(csv("", "", ""), ie("rsn", akm=["00-0F-AC:31"]))
    assert (v["bucket"], v["cause"]) == ("unknown", "akm_unrecognised")
    figure_less(v)
    assert v["akms"] == [
        {"selector": "00-0F-AC:31", "token": None, "name": None, "kind": "unrecognised"}
    ]


def test_an_unrecognised_akm_beside_sae_is_vulnerable():
    v = run(csv("", "", ""), ie("rsn", akm=["00-0F-AC:31", "00-0F-AC:8"]))
    assert v["bucket"] == "quantum_vulnerable"


def test_an_unrecognised_akm_beside_psk_is_unknown():
    v = run(csv("", "", ""), ie("rsn", akm=["00-0F-AC:31", PSK]))
    assert (v["bucket"], v["cause"]) == ("unknown", "akm_unrecognised")


def test_pqc_safe_is_reachable_only_through_the_allowlist(monkeypatch):
    monkeypatch.setattr(pqc, "PQC_SAFE_AKMS", frozenset({"00-0F-AC:31"}))
    v = run(csv("", "", ""), ie("rsn", akm=["00-0F-AC:31"], pairwise=["00-0F-AC:9"]))
    assert (v["bucket"], v["cause"]) == ("pqc_safe", "allowlisted")
    assert (v["bits"], v["bits_exact"], v["nist"]) == (128, True, "L5")
    assert pqc.ordinal(v) == 4


def test_an_allowlisted_akm_beside_psk_takes_the_weaker_path(monkeypatch):
    monkeypatch.setattr(pqc, "PQC_SAFE_AKMS", frozenset({"00-0F-AC:31"}))
    v = run(csv("", "", ""), ie("rsn", akm=["00-0F-AC:31", PSK], pairwise=["00-0F-AC:9"]))
    assert (v["bucket"], v["cause"]) == ("quantum_weakened", "grover")


# --- IE precedence (D-151) -----------------------------------------------------------


def test_the_beacon_decides_and_agreement_is_not_a_disagreement():
    row = ie("rsn", akm=[PSK], pairwise=[CCMP])
    v = run(csv("WPA2", "CCMP", "PSK"), row)
    assert (v["bucket"], v["source"]) == ("quantum_weakened", "beacon_ie")
    assert (v["bits"], v["bits_exact"], v["nist"]) == (64, True, "L1")
    assert v["akms"] == [{"selector": PSK, "token": None, "name": "PSK", "kind": "psk"}]
    assert v["pairwise"] == [{"selector": CCMP, "token": None, "name": "CCMP-128", "broken": False}]
    assert v["disagreement"] is None


def test_both_elements_union_their_akms_and_ciphers():
    row = ie("both", akm=[PSK], pairwise=[CCMP], wpa1_akm=["00-50-F2:2"], wpa1_pairwise=["00-50-F2:2"])
    v = run(csv("WPA2 WPA", "CCMP TKIP", "PSK"), row)
    assert v["bucket"] == "quantum_weakened"
    assert [a["selector"] for a in v["akms"]] == [PSK, "00-50-F2:2"]
    assert [p["name"] for p in v["pairwise"]] == ["CCMP-128", "TKIP"]
    assert v["legacy_ciphers"] == ["TKIP"]
    assert v["broken_paths"] == ["tkip"]


def test_use_group_cipher_resolves_to_the_group_cipher():
    v = run(csv("", "", ""), ie("rsn", pairwise=["00-0F-AC:0"], group="00-0F-AC:2"))
    assert (v["bucket"], v["cause"]) == ("broken_today", "tkip_only")
    assert v["pairwise"] == [
        {"selector": "00-0F-AC:2", "token": None, "name": "TKIP", "broken": True}
    ]


def test_bip_in_a_pairwise_list_is_ignored():
    v = run(csv("", "", ""), ie("rsn", pairwise=[CCMP, "00-0F-AC:6"]))
    assert v["bucket"] == "quantum_weakened"
    assert [p["selector"] for p in v["pairwise"]] == [CCMP]


def test_an_unknown_pairwise_selector_is_listed_and_ignored():
    v = run(csv("", "", ""), ie("rsn", pairwise=[CCMP, "00-0F-AC:99"]))
    assert v["bucket"] == "quantum_weakened"
    assert v["pairwise"][1] == {"selector": "00-0F-AC:99", "token": None, "name": None, "broken": None}


#: WR-02 (code review 2026-10-01): D-154's figure is the WEAKEST cipher a client can
#: negotiate. An unrecognised pairwise cipher on offer could be weaker than the
#: recognised one, so the weakest is not established: the bucket stands (the AKMs decide
#: it) but no bit figure, exactness or NIST level is quoted, and the sort ranks the
#: figure-less weakened verdict with the 64-bit tier, never as stronger. ref-drive: 0 such
#: rows (measured), so no pin moves.


def test_wr02_an_unrecognised_beacon_cipher_beside_ccmp_quotes_no_figure():
    v = run(csv("WPA2", "CCMP", "PSK"), ie("rsn", pairwise=[CCMP, "00-0F-AC:99"]))
    assert (v["bucket"], v["cause"], v["source"]) == ("quantum_weakened", "grover", "beacon_ie")
    figure_less(v)
    assert pqc.ordinal(v) == 2


def test_wr02_an_unrecognised_csv_cipher_beside_ccmp_quotes_no_figure():
    v = run(csv("WPA2", "CCMP GMAC", "PSK"))
    assert (v["bucket"], v["cause"], v["source"]) == ("quantum_weakened", "grover", "csv")
    figure_less(v)
    assert pqc.ordinal(v) == 2


def test_wr02_a_figure_less_weakened_verdict_never_sorts_above_a_64_bit_one():
    weak_64 = run(csv("", "", ""), ie("rsn", pairwise=[CCMP]))
    weak_128 = run(csv("", "", ""), ie("rsn", pairwise=["00-0F-AC:9"]))
    unknown_width = run(csv("", "", ""), ie("rsn", pairwise=["00-0F-AC:9", "00-0F-AC:99"]))
    assert pqc.ordinal(unknown_width) <= pqc.ordinal(weak_64) < pqc.ordinal(weak_128)


def test_an_ie_with_only_unknown_pairwise_is_cipher_unrecognised():
    v = run(csv("", "", ""), ie("rsn", pairwise=["00-0F-AC:99"]))
    assert (v["bucket"], v["cause"]) == ("unknown", "cipher_unrecognised")


def test_a_gmac_csv_cipher_is_unrecognised():
    v = run(csv("WPA2", "GMAC", "PSK"))
    assert (v["bucket"], v["cause"]) == ("unknown", "cipher_unrecognised")
    assert v["pairwise"] == [{"selector": None, "token": "GMAC", "name": None, "broken": None}]


def test_ie_kind_none_with_the_privacy_bit_set_is_wep():
    v = run(csv("WEP", "WEP", ""), ie("none", capability=0x0411))
    assert (v["bucket"], v["cause"], v["source"]) == ("broken_today", "wep", "beacon_ie")
    assert v["akms"] == [] and v["pairwise"] == []
    assert v["disagreement"] is None


def test_ie_kind_none_with_the_privacy_bit_clear_is_open():
    v = run(csv("OPN", "", ""), ie("none", capability=0x0401))
    assert (v["bucket"], v["cause"]) == ("broken_today", "open")
    assert v["open_path"] is True


def test_ie_kind_none_against_a_wpa2_csv_is_a_surfaced_conflict():
    v = run(csv("WPA2", "CCMP", "PSK"), ie("none", capability=0x0411))
    assert (v["bucket"], v["source"]) == ("broken_today", "beacon_ie")
    assert v["disagreement"] == {"csv_bucket": "quantum_weakened", "ie_bucket": "broken_today"}


#: WR-01 (code review 2026-10-01): ``prowl_beacons._decode_suites`` stores NULL for a
#: suite field it could not read and ``""`` for a list that is present but empty. An
#: element whose pairwise AND AKM lists are both NULL carries no beacon evidence, and
#: neither does an ``ie_kind`` none row whose capability (privacy bit) is NULL. ref-drive: 0
#: such rows (measured), so no pin moves.


def test_wr01_an_rsn_element_whose_suites_were_never_decoded_does_not_override_the_csv():
    v = run(csv("WPA2", "CCMP", "PSK"), ie("rsn", akm=None, pairwise=None))
    assert (v["bucket"], v["cause"], v["source"]) == ("quantum_weakened", "grover", "csv")
    assert (v["bits"], v["bits_exact"], v["nist"]) == (64, False, "L1")
    assert v["disagreement"] is None
    # The raw IE facts still travel beside the verdict (D-150).
    assert v["ie_kind"] == "rsn"
    assert v["rsn_raw_hex"] == RSN_HEX


def test_wr01_a_both_row_with_neither_element_decoded_falls_back_to_the_csv():
    row = ie("both", akm=None, pairwise=None, wpa1_akm=None, wpa1_pairwise=None)
    v = run(csv("WPA3 WPA2", "CCMP", "SAE PSK"), row)
    assert (v["bucket"], v["source"]) == ("quantum_vulnerable", "csv")
    assert v["disagreement"] is None


def test_wr01_one_decoded_element_still_decides():
    # RSN undecoded, WPA1 decoded: the WPA1 lists are beacon evidence.
    row = ie("both", akm=None, pairwise=None, wpa1_akm=["00-50-F2:2"], wpa1_pairwise=["00-50-F2:4"])
    v = run(csv("WPA2", "CCMP", "SAE"), row)
    assert (v["bucket"], v["source"]) == ("quantum_weakened", "beacon_ie")


def test_wr01_empty_lists_are_evidence_not_an_undecoded_element():
    # "" = the lists were read and hold zero entries: the beacon decides (as before).
    v = run(csv("WPA2", "CCMP", "PSK"), ie("rsn", akm=[], pairwise=[]))
    assert (v["bucket"], v["source"]) == ("unknown", "beacon_ie")
    assert v["disagreement"] == {"csv_bucket": "quantum_weakened", "ie_bucket": "unknown"}


def test_wr01_ie_kind_none_with_no_capability_falls_back_to_the_csv():
    v = run(csv("WPA2", "CCMP", "PSK"), ie("none", capability=None))
    assert (v["bucket"], v["cause"], v["source"]) == ("quantum_weakened", "grover", "csv")
    assert v["disagreement"] is None


def test_wr01_undecoded_ie_over_an_empty_csv_is_no_evidence():
    v = run(csv("", "", ""), ie("rsn", akm=None, pairwise=None))
    assert (v["bucket"], v["cause"], v["source"]) == ("unknown", "no_evidence", None)
    assert v["ie_kind"] == "rsn"


def test_wr01_a_beacon_decided_verdict_never_carries_csv_unclassified():
    for row in (
        ie("rsn", akm=None, pairwise=None),
        ie("wpa1", wpa1_akm=None, wpa1_pairwise=None),
        ie("none", capability=None),
    ):
        v = run(csv("WPA2", "CCMP", "PSK"), row)
        assert not (v["source"] == "beacon_ie" and v["cause"] == "csv_unclassified"), row


def test_d152_sae_beacon_against_a_psk_csv_is_a_surfaced_conflict():
    v = run(csv("WPA2", "CCMP", "PSK"), ie("rsn", akm=["00-0F-AC:8"], pairwise=[CCMP]))
    assert v["bucket"] == "quantum_vulnerable"
    assert v["disagreement"] == {"csv_bucket": "quantum_weakened", "ie_bucket": "quantum_vulnerable"}


def test_the_beacon_resolves_a_blank_csv_auth():
    v = run(csv("WPA2", "CCMP", ""), ie("rsn", akm=["00-0F-AC:5"]))
    assert v["bucket"] == "quantum_vulnerable"
    assert v["disagreement"] == {"csv_bucket": "unknown", "ie_bucket": "quantum_vulnerable"}


# --- bits and NIST (D-154, D-155, D-157) ---------------------------------------------


def test_bits_are_the_weakest_offered_cipher():
    v = run(csv("", "", ""), ie("rsn", pairwise=["00-0F-AC:9", CCMP]))
    assert (v["bits"], v["nist"]) == (64, "L1")


def test_a_lone_256_bit_cipher_gives_128_bits():
    v = run(csv("", "", ""), ie("rsn", pairwise=["00-0F-AC:9"]))
    assert (v["bits"], v["bits_exact"], v["nist"]) == (128, True, "L5")


def test_csv_bits_are_approximate():
    v = run(csv("WPA2", "CCMP GCMP", "PSK"))
    assert (v["bits"], v["bits_exact"], v["nist"]) == (64, False, "L1")


def test_defensive_csv_privacy_alone_is_unclassified():
    v = run(csv("WPA2", "", ""))
    assert (v["bucket"], v["cause"]) == ("unknown", "csv_unclassified")


# --- D-150 row surface ---------------------------------------------------------------


def test_row_view_carries_the_ie_selectors_and_hex():
    row = ie("rsn", akm=[PSK], pairwise=[CCMP])
    r = pqc.row_view(run(csv("WPA2", "CCMP", "PSK"), row))
    assert tuple(r) == pqc.ROW_KEYS
    assert r["ie_kind"] == "rsn"
    assert r["akm_selectors"] == [PSK]
    assert r["pairwise_selectors"] == [CCMP]
    assert r["rsn_raw_hex"] == row["rsn_raw_hex"]
    assert r["wpa1_raw_hex"] is None


def test_row_view_of_a_csv_verdict_carries_no_ie_evidence():
    r = pqc.row_view(run(csv("WPA2", "CCMP", "PSK")))
    for key in ("ie_kind", "akm_selectors", "pairwise_selectors", "rsn_raw_hex", "wpa1_raw_hex"):
        assert r[key] is None, key


def test_row_view_of_ie_kind_none_has_empty_selector_lists():
    r = pqc.row_view(run(csv("OPN", "", ""), ie("none", capability=0x0401)))
    assert r["ie_kind"] == "none"
    assert (r["akm_selectors"], r["pairwise_selectors"]) == ([], [])
    assert (r["rsn_raw_hex"], r["wpa1_raw_hex"]) == (None, None)


def test_row_view_of_both_lists_rsn_then_wpa1_selectors():
    row = ie("both", akm=[PSK], pairwise=[CCMP], wpa1_akm=["00-50-F2:2"], wpa1_pairwise=["00-50-F2:2"])
    r = pqc.row_view(run(csv("WPA2 WPA", "CCMP TKIP", "PSK"), row))
    assert r["akm_selectors"] == [PSK, "00-50-F2:2"]
    assert r["pairwise_selectors"] == [CCMP, "00-50-F2:2"]
    assert r["wpa1_raw_hex"] == row["wpa1_raw_hex"]


def test_selectors_are_verbatim_while_pairwise_resolves_use_group():
    v = run(csv("", "", ""), ie("rsn", pairwise=["00-0F-AC:0"], group="00-0F-AC:2"))
    assert v["pairwise_selectors"] == ["00-0F-AC:0"]
    assert v["pairwise"][0]["name"] == "TKIP"


# --- shape ---------------------------------------------------------------------------

SHAPE_INPUTS = [
    (csv("", "", ""), None),
    (csv(None, None, None), None),
    (csv("OPN", "", ""), None),
    (csv("WPA", "", ""), None),
    (csv("WPA2", "CCMP", ""), None),
    (csv("WPA3 WPA2", "CCMP", "SAE PSK"), None),
    (csv("WPA2 WPA", "CCMP TKIP", "PSK"), None),
    (csv("WPA2", "CCMP", "CMAC PSK"), None),
    (csv("WPA2", "CCMP", "PSK"), ie("rsn")),
    (csv("WPA2", "CCMP", "PSK"), ie("none")),
    (csv("", "", ""), ie("rsn", akm=["00-0F-AC:31"])),
]


def test_every_verdict_has_exactly_the_detail_keys_and_a_declared_vocabulary():
    for fields, row in SHAPE_INPUTS:
        v = run(fields, row)
        assert tuple(v) == pqc.DETAIL_KEYS, fields
        assert v["bucket"] in pqc.PQC_BUCKETS
        assert v["cause"] in pqc.PQC_CAUSES
        assert v["source"] in (*pqc.PQC_SOURCES, None)
        assert v["bits"] != 0
        assert all(a["kind"] in pqc.AKM_KINDS for a in v["akms"])
        assert set(v["broken_paths"]) <= set(pqc.BROKEN_PATHS)
        assert tuple(pqc.row_view(v)) == pqc.ROW_KEYS


def test_raw_fields_are_returned_verbatim():
    v = run(csv(" WPA2  WPA ", "CCMP TKIP ", None))
    assert (v["privacy_raw"], v["cipher_raw"], v["auth_raw"]) == (" WPA2  WPA ", "CCMP TKIP ", None)


def test_ordinal_is_weakest_first_with_unknown_none(monkeypatch):
    assert pqc.ordinal(run(csv("OPN", "", ""))) == 0
    assert pqc.ordinal(run(csv("WPA3", "CCMP", "SAE"))) == 1
    assert pqc.ordinal(run(csv("WPA2", "CCMP", "PSK"))) == 2
    assert pqc.ordinal(run(csv("", "", ""), ie("rsn", pairwise=["00-0F-AC:9"]))) == 3
    assert pqc.ordinal(run(csv("", "", ""))) is None
    monkeypatch.setattr(pqc, "PQC_SAFE_AKMS", frozenset({"00-0F-AC:31"}))
    assert pqc.ordinal(run(csv("", "", ""), ie("rsn", akm=["00-0F-AC:31"]))) == 4


def test_security_class_is_never_relabelled():
    assert "security_class" not in inspect.getsource(pqc)


# --- purity --------------------------------------------------------------------------


def test_classify_is_pure_and_never_mutates_the_ie_row():
    row = ie("both", akm=[PSK], pairwise=["00-0F-AC:0"], wpa1_akm=["00-50-F2:2"], wpa1_pairwise=["00-50-F2:0"])
    before = dict(row)
    first = run(csv("WPA2 WPA", "CCMP TKIP", "PSK"), row)
    second = run(csv("WPA2 WPA", "CCMP TKIP", "PSK"), row)
    assert first == second
    assert row == before
    first["akms"].append("x")
    assert run(csv("WPA2 WPA", "CCMP TKIP", "PSK"), row) == second


# --- the Kismet arm (D-580, D-597) ----------------------------------------------------

_GROUP_ONLY = (1 << 7) | (1 << 8) | ek.CRYPT_BIP_CMAC128 | ek.CRYPT_BIP_GMAC256


def _k(bits, privacy="WPA2"):
    return pqc.classify(privacy, None, None, kismet_bitfield=bits)


def test_kismet_zero_bitfield_is_open_broken_today():
    v = _k(0)
    assert (v["bucket"], v["cause"], v["source"]) == ("broken_today", "open", "kismet")
    assert v["open_path"] is True


def test_kismet_psk_ccmp128_is_weakened_exact():
    v = _k(ek.CRYPT_PSK | ek.CRYPT_CCMP128)
    assert (v["bucket"], v["cause"]) == ("quantum_weakened", "grover")
    assert (v["bits"], v["bits_exact"], v["source"], v["nist"]) == (64, True, "kismet", "L1")
    assert set(v) == set(pqc.DETAIL_KEYS)


def test_kismet_tkip_beside_ccmp_is_weakened_naming_tkip():
    v = _k(ek.CRYPT_PSK | ek.CRYPT_TKIP | ek.CRYPT_CCMP128)
    assert v["bucket"] == "quantum_weakened"
    assert "TKIP" in v["legacy_ciphers"]


def test_kismet_tkip_only_is_broken_today():
    v = _k(ek.CRYPT_PSK | ek.CRYPT_TKIP)
    assert (v["bucket"], v["cause"]) == ("broken_today", "tkip_only")


def test_kismet_wep_bit_is_broken_today_wep():
    v = _k(ek.CRYPT_WEP)
    assert (v["bucket"], v["cause"]) == ("broken_today", "wep")


def test_kismet_public_key_akms_are_vulnerable():
    for akm in (ek.CRYPT_SAE, ek.CRYPT_1X, ek.CRYPT_OWE):
        v = _k(akm | ek.CRYPT_CCMP128)
        assert (v["bucket"], v["cause"]) == ("quantum_vulnerable", "shor")


def test_kismet_eap_method_bits_without_1x_are_public_key():
    v = _k((1 << 58) | ek.CRYPT_CCMP128)
    assert v["bucket"] == "quantum_vulnerable"
    assert [a["name"] for a in v["akms"]] == ["802.1X/EAP"]


def test_kismet_group_and_bip_bits_only_is_kismet_unclassified():
    v = _k(_GROUP_ONLY)
    assert (v["bucket"], v["cause"]) == ("unknown", "kismet_unclassified")


def test_kismet_null_bitfield_is_no_evidence_never_open():
    v = _k(None)
    assert (v["bucket"], v["cause"], v["source"]) == ("unknown", "no_evidence", "kismet")
    assert v["open_path"] is False


def test_kismet_256_bit_ciphers_give_128():
    assert _k(ek.CRYPT_PSK | ek.CRYPT_CCMP256)["bits"] == 128
    assert _k(ek.CRYPT_PSK | ek.CRYPT_GCMP256)["bits"] == 128


def test_kismet_unrecognised_akm_bits_are_unknown():
    v = _k(ek.CRYPT_TDLS | ek.CRYPT_CCMP128)
    assert (v["bucket"], v["cause"]) == ("unknown", "akm_unrecognised")


def test_classify_without_kismet_keyword_never_reports_the_kismet_source():
    v = pqc.classify("WPA2", "CCMP", "PSK")
    assert v["source"] == "csv"
    assert v["bits_exact"] is False


def test_kismet_bit_tables_match_the_engine_constants():
    constants = {
        23: ek.CRYPT_WEP40, 24: ek.CRYPT_WEP104, 25: ek.CRYPT_TKIP, 26: ek.CRYPT_CCMP128,
        28: ek.CRYPT_GCMP128, 29: ek.CRYPT_GCMP256, 30: ek.CRYPT_CCMP256, 34: ek.CRYPT_OCB,
    }
    for bit, value in constants.items():
        assert bit in pqc.KISMET_PAIRWISE_BITS
        assert value == 1 << bit
    assert set(constants) == set(pqc.KISMET_PAIRWISE_BITS)
    akm = {
        37: ek.CRYPT_1X, 38: ek.CRYPT_PSK, 39: ek.CRYPT_1X_FT, 40: ek.CRYPT_PSK_FT,
        41: ek.CRYPT_1X_SHA256, 42: ek.CRYPT_PSK_SHA256, 43: ek.CRYPT_TDLS, 44: ek.CRYPT_SAE,
        45: ek.CRYPT_SAE_FT, 46: ek.CRYPT_AP_PEER, 49: ek.CRYPT_1X_FT_SHA384,
        54: ek.CRYPT_OWE, 55: ek.CRYPT_PSK_SHA384_FT, 56: ek.CRYPT_PSK_SHA384,
    }
    for bit, value in akm.items():
        assert value == 1 << bit
        assert bit in pqc.KISMET_AKM_BITS
    for bit in (47, 48):
        assert ek.CRYPT_SUITEB & (1 << bit)
    for bit in (50, 51, 52, 53):
        assert ek.CRYPT_FILS & (1 << bit)
    assert set(akm) | {47, 48, 50, 51, 52, 53} == set(pqc.KISMET_AKM_BITS)
    assert pqc.KISMET_GENERAL_WEP_BIT == 0 and ek.CRYPT_WEP == 1
    assert sum(1 << b for b in pqc.KISMET_EAP_METHOD_BITS) == ek.CRYPT_EAP_METHODS


def test_kismet_rsn_bits_match_the_engine_constants():
    assert pqc.KISMET_RSN_BITS == (3, 4)
    assert ek.CRYPT_WPA2 == 1 << pqc.KISMET_RSN_BITS[0]
    assert ek.CRYPT_WPA3 == 1 << pqc.KISMET_RSN_BITS[1]
