"""D-580: the Kismet PQC arm through every read-layer view (plan 24-13).

The drive-c figures are the acceptance numbers measured in plan 24-03. Every BSSID is
picked from the database at runtime; none is written here.
"""

import sqlite3

from backend import queries


def test_missing_side_table_classifies_without_error():
    con = sqlite3.connect(":memory:")
    assert queries._kismet_bitfields_for(con, 1) is None
    con.close()


# --- Plan 25-08: card 7 counts Kismet PMF from the advertised-SSID MFP flags ------------


def test_pmf_sources_are_the_two_collectors():
    from backend import posture

    assert posture.PMF_SOURCES == ("beacon", "kismet_ssid_record")


def test_pmf_card_carries_its_source():
    from backend import posture

    for state in ("parsed", "not_parsed"):
        card = posture.pmf_card(state, [], 0, pct=queries._pct, source="kismet_ssid_record")
        assert card["source"] == "kismet_ssid_record"
    assert posture.pmf_card("parsed", [], 0, pct=queries._pct)["source"] == "beacon"


def test_pmf_schema_validates_source():
    import pytest
    from pydantic import ValidationError

    from backend import posture
    from backend.schemas import PqcPosturePmf

    card = posture.pmf_card("not_parsed", [], 0, pct=queries._pct)
    assert PqcPosturePmf(**card).source == "beacon"
    with pytest.raises(ValidationError):
        PqcPosturePmf(**{**card, "source": "guess"})
