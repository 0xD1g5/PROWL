"""NAT-02 / D-593: native counts reach the card and the summary; session_families (D-574)."""

import sys

from backend import queries

sys.path.insert(0, "tests")


def test_summary_empty_has_every_key(tmp_path):
    s = queries.summary(tmp_path / "none.db")
    assert s["native"] == 0 and s["pct_native"] == 0.0 and s["collector_kinds"] == []
