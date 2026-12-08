"""D-580, D-598: Kismet posture copy never attributes evidence to airodump (plan 24-15).

The drive-c posture payload comes from the read layer over the ingested Kismet session; the
copy is rendered by backend/report_posture.py and backend/report_copy.py, the Python
twins of frontend/src/format/posture.ts.
"""

import json
import re

from backend import report_copy, report_posture

AIRODUMP_NOT_PLACED_LABEL = "Not located: sighted, not placed on the GPS track"


def test_airodump_posture_is_unchanged():
    p = {
        "aps": 10,
        "beacons": "not_parsed",
        "collector_kind": "airodump",
        "downgrade": {"sae": 0, "sae_pct_of_all": 0.0, "rows": []},
        "legacy_ciphers": {"rows": []},
        "states": {
            "track_states": None,
            "rows": [
                {"key": "not_placed", "code": None, "name": None, "count": 1, "pct": 10.0,
                 "buckets": []},
            ],
        },
    }
    row = next(r for r in report_posture.states_card(p)["rows"] if r["key"] == "not_placed")
    assert row["label"] == AIRODUMP_NOT_PLACED_LABEL
    assert report_copy.not_parsed_notice(p) == report_copy.NOT_PARSED_NOTICE
    assert report_copy.exposure_lead(p) == report_copy.EXPOSURE_LEAD
    assert report_copy.exposure_lead({"collector_kind": "kismet"}, p) == report_copy.EXPOSURE_LEAD
    assert "airodump" in report_posture.downgrade_card(p)["notes"][-1]
    assert "airodump" in report_posture.legacy_card(p)["notes"][-1]


# plan 26-12: the geo verdict now uses the cross-check radius (XCK-03 supersedes D-571's no-radius note)
KISMET_STATES_NOTE = (
    "States are decided offline against the Census boundary file bundled with PROWL, from each "
    "access point's native Kismet position and a small tolerance, widened by the access "
    "point's track cross-check radius: how far Kismet's fixes sat from the independent track "
    "recorder, never less than 1 m. The line above lists the states the GPS track itself "
    "crossed."
)
# FE-CR-01 (24-26): the locked no-route note and the defensive no_track row copy.
# plan 26-12: the geo verdict now uses the cross-check radius (XCK-03 supersedes D-571's no-radius note)
KISMET_STATES_NOTE_NO_ROUTE = (
    "States are decided offline against the Census boundary file bundled with PROWL, from each "
    "access point's native Kismet position and a small tolerance, widened by the 1 m floor "
    "radius. No GPS route was ingested, so no position was cross-checked against a track and "
    "the line above lists no states."
)
KISMET_NO_TRACK_ROW_LABEL = "Not attributed: no state was served for these access points"
KISMET_NO_TRACK_ROW_TITLE = (
    "No state was served for these access points. Kismet places an access point at its own "
    "GPS fix, not from a GPS route, so a missing route does not mean it was not placed. Every "
    "access point is still counted on the other cards."
)
AIRODUMP_NO_TRACK_ROW_LABEL = "Not located: this session has no GPS track"
AIRODUMP_NO_TRACK_ROW_TITLE = (
    "This session has no GPS track, so PROWL places no access point in it and attributes no "
    "state. Every access point is still counted on the other cards."
)
AIRODUMP_STATES_NOTE = (
    "States are decided offline against the Census boundary file bundled with PROWL, from each "
    "access point's estimated position and its error radius. The line above lists the states "
    "the GPS track itself crossed."
)
KISMET_NO_ROUTE_TEXT = "no GPS route was ingested, so the line lists no states"
KISMET_NO_ROUTE_TITLE = (
    "No GPS route was ingested for this session, so there is no track to list states for. "
    "Access points Kismet placed natively are still attributed to a state."
)
NO_TRACK = {
    "kind": "no_track",
    "entries": [],
    "fixes": None,
    "near_boundary_fixes": None,
    "outside_fixes": None,
    "tolerance_m": None,
}


ROUTE = {
    "kind": "states",
    "entries": [
        {"code": "KS", "name": "Kansas", "near_boundary": False, "outside": False}
    ],
    "fixes": 10,
    "near_boundary_fixes": 0,
    "outside_fixes": 0,
    "tolerance_m": 50,
}
NO_TRACK_ROW = {
    "key": "no_track",
    "code": None,
    "name": None,
    "count": 1234,
    "pct": 100.0,
    "buckets": [],
}


def _states_posture(kind, track_states):
    return {
        "aps": 1234,
        "collector_kind": kind,
        "states": {"track_states": track_states, "rows": []},
    }


def test_kismet_states_card_uses_native_placement_wording():
    card = report_posture.states_card(_states_posture("kismet", NO_TRACK))
    assert card["denominator"] == (
        "Every one of the 1,234 access points in this session, by where its position falls "
        "(Kismet's strongest-signal fix; its accuracy is unknown). An access point without a "
        "position is counted on its own row, never placed in the nearest state."
    )
    assert card["notes"] == [KISMET_STATES_NOTE_NO_ROUTE]
    routed = report_posture.states_card(_states_posture("kismet", ROUTE))
    assert routed["notes"] == [KISMET_STATES_NOTE]
    ctx = card["context"]
    assert ctx["kind"] == "no_track"
    assert ctx["glyph"] == "⊘"
    assert ctx["prefix"] == KISMET_NO_ROUTE_TEXT
    assert ctx["title"] == KISMET_NO_ROUTE_TITLE


def test_airodump_states_card_wording_is_unchanged():
    for kind in ("airodump", None):
        card = report_posture.states_card(_states_posture(kind, NO_TRACK))
        assert "by where its estimated position falls." in card["denominator"]
        assert "estimated position and its error radius" in card["notes"][0]
        assert card["context"]["prefix"] == "no GPS track, so no state is attributed"
        assert card["context"]["title"] == report_posture.NO_TRACK_LINE_TITLE
    assert report_posture.track_states_line(NO_TRACK) == report_posture.track_states_line(
        NO_TRACK, "airodump"
    )


def test_report_posture_fe_cr_01_constants_are_the_locked_copy():
    assert report_posture.KISMET_STATES_NOTE_NO_ROUTE == KISMET_STATES_NOTE_NO_ROUTE
    assert report_posture.KISMET_NO_TRACK_ROW_LABEL == KISMET_NO_TRACK_ROW_LABEL
    assert report_posture.KISMET_NO_TRACK_ROW_TITLE == KISMET_NO_TRACK_ROW_TITLE
    assert report_posture.KISMET_STATES_NOTE == KISMET_STATES_NOTE


def test_kismet_states_notes_name_the_floor_from_the_twin_and_no_forbidden_word():
    """Plan 26-12 (T-26-49): the floor is the report_copy twin; UI-SPEC forbidden words absent."""
    for note in (report_posture.KISMET_STATES_NOTE, report_posture.KISMET_STATES_NOTE_NO_ROUTE):
        assert f"{report_copy.CROSSCHECK_FLOOR_M} m" in note
        assert "records no error radius" not in note
        lowered = note.lower()
        for word in ("accuracy", "accurate", "gps error", "precise", "precision", "safe", "wrong"):
            assert word not in lowered, word
        assert not re.search(r"\b(?:D-\d+|phase \d+|plan \d+)", note, re.IGNORECASE)


def test_kismet_no_track_row_never_says_no_access_point_was_placed():
    """FE-CR-01: a Kismet posture that still receives the collapsed row (defensive)."""
    p = _states_posture("kismet", NO_TRACK)
    p["states"]["rows"] = [dict(NO_TRACK_ROW)]
    card = report_posture.states_card(p)
    row = next(r for r in card["rows"] if r["key"] == "no_track")
    assert row["label"] == KISMET_NO_TRACK_ROW_LABEL
    assert row["title"] == KISMET_NO_TRACK_ROW_TITLE
    text = json.dumps(card)
    assert "PROWL places no access point" not in text
    assert "this session has no GPS track" not in text
    assert card["notes"] == [KISMET_STATES_NOTE_NO_ROUTE]


def test_airodump_no_track_row_and_note_are_unchanged():
    p = _states_posture("airodump", NO_TRACK)
    p["states"]["rows"] = [dict(NO_TRACK_ROW)]
    card = report_posture.states_card(p)
    row = next(r for r in card["rows"] if r["key"] == "no_track")
    assert row["label"] == AIRODUMP_NO_TRACK_ROW_LABEL
    assert row["title"] == AIRODUMP_NO_TRACK_ROW_TITLE
    assert card["notes"] == [AIRODUMP_STATES_NOTE]


# --- Plan 25-08: card 7 and the captured-frame card, one vocabulary, Kismet arms ---------


KISMET_PMF_LABELS = {
    "no_rsn_element": "Unknown: Kismet's SSID record shows no RSN",
    "no_beacon": "Unknown: Kismet kept no advertised SSID record",
}


def test_pmf_label_vocabulary():
    assert report_posture.PMF_LABEL == {
        "required": "Required",
        "capable": "Capable, not required",
        "absent": "Not offered",
        "malformed": "Required without capable (malformed)",
        "undecoded": "RSN element present, PMF bits not decoded",
        "no_rsn_element": "Unknown: beacon had no RSN element",
        "no_beacon": "Unknown: no beacon parsed for this access point",
    }
    assert report_posture.PMF_KISMET_LABEL == KISMET_PMF_LABELS


def test_pre_v3_kismet_card7_is_the_not_read_paragraph():
    pmf_rows = [
        {"key": k, "count": None, "pct_of_subset": None, "pct_of_all": None}
        for k in report_posture.PMF_LABEL
    ]
    p = {
        "aps": 5,
        "collector_kind": "kismet",
        "pmf": {
            "state": "not_parsed",
            "source": "kismet_ssid_record",
            "rsn": None,
            "rsn_pct_of_all": None,
            "rows": pmf_rows,
        },
    }
    card = report_posture.pmf_card(p)
    assert card["notParsed"] == {
        "title": "PMF not read for this session",
        "text": (
            "This Kismet session was ingested before PROWL read PMF from Kismet, so PMF is "
            "unknown for every access point here, not zero. Re-ingest it with --replace to read it."
        ),
    }
    assert report_copy.not_parsed_notice(p) == report_copy.KISMET_NOT_PARSED_NOTICE


def test_airodump_card7_and_captured_keep_their_arms():
    p = {
        "aps": 5,
        "collector_kind": "airodump",
        "pmf": {
            "state": "not_parsed",
            "source": "beacon",
            "rsn": None,
            "rsn_pct_of_all": None,
            "rows": [],
        },
        "captured": {"state": "not_parsed"},
    }
    assert report_posture.pmf_card(p)["notParsed"]["title"] == "PMF not parsed for this session"
    cap = report_posture.captured_card(p)["notParsed"]
    assert cap["title"] == "capture frames not parsed for this session"
    assert "lead" not in cap


def test_airodump_card7_words_unknown_not_the_na_vocabulary():
    # Review WR-03 / D-608, D-630: an AP with no RSN element (or no PMF bits) is unknown,
    # never "not captured" (the n/a word) and never "absent" (now "Not offered").
    rows = [{"key": "required", "count": 0, "pct_of_subset": None, "pct_of_all": 0.0}]
    p = {
        "aps": 5,
        "collector_kind": "airodump",
        "pmf": {
            "state": "parsed",
            "source": "beacon",
            "rsn": 0,
            "rsn_pct_of_all": 0.0,
            "rows": rows,
        },
    }
    card = report_posture.pmf_card(p)
    assert card["denominator"] == (
        "No beacon in this session carried an RSN element, so PMF is unknown for every "
        "access point."
    )
    assert card["notes"][0] == (
        "PMF (802.11w) is read from the RSN element's capability bits. Open and WEP "
        "beacons carry no RSN element and WPA1-only beacons carry no PMF bits, so those "
        "access points are listed as unknown here rather than counted as not offered."
    )
    text = card["denominator"] + " " + " ".join(card["notes"])
    assert "not captured" not in text and "absent" not in text
