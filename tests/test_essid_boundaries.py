"""ESSID boundary inventory (ESS-01, D-358): the rows that need no capture.

Every place a capture-derived string (ESSID, probe ESSID, session name, session key)
leaves PROWL is one row of the sink inventory. This module keeps the engine's CSV decode
pins and the two rows whose behaviour is proved in vitest and only listed here: row 2
(the app DOM) and row 10 (URL and table state). The rows that plant hostile values into a
copy of the out-of-band reference session, the hostile-SSID regression gate (ESS-05) and
the "every sink listed exactly once" meta-test need that session, so they live in a
private module under ``tests/real/`` that is not published.

Notation: ``<bs>`` means ONE literal backslash. Hostile characters are named U+XXXX and
built in code with ``chr()``; this file holds no live control or format character.

Engine CSV parse (D-367): the engine reads the CSV in text mode, so universal-newline
translation turns U+000D into U+000A BEFORE its ``.replace``; an unquoted U+000D splits
the row, a quoted one arrives as U+000A (D-363 as amended, research Pitfall 1). Only the
quoted U+000A form is planted in the fixture, because its parse is measured and pinned
below; an unquoted comma, U+000D or newline would change the parse and is never planted.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))

from engine.ingest import split_csv


def _mac(i):
    """A MAC-shaped first field assembled at runtime, never typed whole."""
    return ":".join(["02"] + ["0" + str(i)] * 5)


def _write_csv(path, essid_bytes, lead=b" "):
    """One AP row; airodump writes cells as ``, value`` (``lead``), quoted cells have none."""
    mac = _mac(1)
    row = [mac] + ["x"] * 12 + [lead + essid_bytes]
    head = b"BSSID, a, b\r\n"
    line = b",".join(f.encode() if isinstance(f, str) else f for f in row)
    path.write_bytes(head + line + b",\r\n\r\nStation MAC, a, b\r\n")
    return path


# --- fixture shape ---------------------------------------------------------------


# --- engine decode pins (D-363 as amended, research Pitfall 1) -------------------


def test_engine_decode_invalid_utf8_becomes_replacement_char(tmp_path):
    """D-363 as amended / Pitfall 1: each invalid UTF-8 byte decodes to U+FFFD."""
    path = _write_csv(tmp_path / "a.csv", bytes([0xFF, 0xFE, 0xC3]))
    ap, _ = split_csv(str(path))
    assert [r[13].strip() for r in ap] == [chr(0xFFFD) * 3]


def test_engine_decode_unquoted_cr_splits_the_row(tmp_path):
    """D-363 as amended / Pitfall 1: an unquoted U+000D is not dropped, it splits the row."""
    path = _write_csv(tmp_path / "a.csv", b"a" + bytes([13]) + b"b")
    ap, _ = split_csv(str(path))
    assert [r[13].strip() for r in ap] == ["a"], (
        "an unquoted CR no longer truncates the ESSID: the engine decode changed"
    )


def test_engine_decode_quoted_cr_arrives_as_lf(tmp_path):
    """D-363 as amended / Pitfall 1: a quoted U+000D arrives as U+000A."""
    path = _write_csv(tmp_path / "a.csv", b'"a' + bytes([13]) + b'b"', lead=b"")
    ap, _ = split_csv(str(path))
    assert [r[13] for r in ap] == ["a" + chr(10) + "b"]


# --- row 1: JSON -------------------------------------------------------------------


# --- rows 3, 4, 5: exports ---------------------------------------------------------


# --- row 6: server logs --------------------------------------------------------------


# --- row 8: CLI output ---------------------------------------------------------------


# --- row 7: access log (live serve) ---------------------------------------------------

_REPO = pathlib.Path(__file__).resolve().parent.parent


# --- row 9: launcher (declared for Phase 16) -------------------------------------------


# --- rows 2 and 10: front-end pointers --------------------------------------------------


def _frontend(rel):
    return (_REPO / "frontend" / "src" / rel).read_text(encoding="utf-8")


def _assert_popup_census_row():
    """D-357: the phase-7 popup/HTML-sink census is the inventory row for popups."""
    assert (_REPO / "frontend/src/test/stripSwallowFixture.ts").exists()
    census = _frontend("test/phase7Census.test.ts")
    assert 'FIXTURE = "./stripSwallowFixture.ts"' in census
    assert "(8a) no HTML sink and no string popup" in census
    assert "(3) the raw-HTML prop" in census
    for const in ("BIND_POPUP", "BIND_TOOLTIP", "INNER_HTML", "OUTER_HTML", "INSERT_ADJACENT"):
        assert f"const {const} =" in census, const


def test_sink_app_dom():
    """Row 2: the app DOM; behaviour is proved in vitest, this is the single listing.

    Sink: every React render of capture text. Neutralisation: ``CaptureText``
    (escape_capture inside ``<bdi>``). Planted control: ``captureTextCensusFixture.tsx``
    in the census and the hostile RLO test. Popups and HTML sinks are the phase-7 census
    with its planted ``stripSwallowFixture`` control, kept as the popup row (D-357).
    The compare sinks (Phase 19) are listed through ``captureSites.compare.test.tsx``, whose
    hostile RLO arm is the planted control. The Phase 24 PQC raw-line row (T-24-38,
    261018-px9) is listed through ``captureSites.pqcRaw.test.tsx``, whose hostile RLO arm is
    its planted control.
    """
    for rel in (
        "components/CaptureText.tsx",
        "components/CaptureText.test.tsx",
        "test/captureTextCensus.test.ts",
        "test/captureTextCensusFixture.tsx",
    ):
        assert (_REPO / "frontend/src" / rel).exists(), rel
    assert "captureTextCensusFixture.tsx" in _frontend("test/captureTextCensus.test.ts")
    assert "isolates an RLO name" in _frontend("components/CaptureText.test.tsx")
    _assert_popup_census_row()

    # Phase 17 label sinks: the rename/delete UI proofs are listed here (D-416).
    for rel, needle in (
        ("components/SessionCard.test.tsx", "session_label"),
        ("components/DeleteSessionsDialog.test.tsx", "CaptureText"),
        ("components/SessionLinkGate.test.tsx", "Session deleted"),
        ("routes/SessionList.flow.test.tsx", "Delete 2 sessions"),
    ):
        path = _REPO / "frontend/src" / rel
        assert path.exists(), rel
        assert needle in path.read_text(encoding="utf-8"), (rel, needle)

    # Phase 19 compare sinks: drive labels, keys and ESSIDs in the compare table/map (ESS-01, TD-2).
    for rel, needle in (
        ("test/captureSites.compare.test.tsx", 'describe("compare table sinks"'),
        ("test/captureSites.compare.test.tsx", "escapeCapture(hostileRlo)"),
    ):
        path = _REPO / "frontend/src" / rel
        assert path.exists(), rel
        assert needle in path.read_text(encoding="utf-8"), (rel, needle)

    # Phase 24 PQC raw line (T-24-38, 261018-px9): the network detail's raw security string.
    for rel, needle in (
        ("test/captureSites.pqcRaw.test.tsx", 'describe("network detail PQC raw line sinks (T-24-38)"'),
        ("test/captureSites.pqcRaw.test.tsx", "hostileRlo"),
    ):
        path = _REPO / "frontend/src" / rel
        assert path.exists(), rel
        assert needle in path.read_text(encoding="utf-8"), (rel, needle)


def test_sink_url_state():
    """Row 10: URL/table state; behaviour is proved in vitest, this is the single listing.

    Sink: the filter clause shown from URL state. Neutralisation: ``escapeCapture`` in
    ``tableState.filterClause``. Planted control: ``captureSites.session.test.tsx``.
    """
    session = _frontend("test/captureSites.session.test.tsx")
    assert "filterClause" in session and "parseTableState" in session
    assert "escapeCapture(state.q)" in _frontend("format/tableState.ts")

    # Phase 17: stale-link handling proofs (the link gate reads the keyed URL).
    for rel in ("format/crossView.test.ts", "test/sessionKeyLinks.test.ts"):
        assert (_REPO / "frontend/src" / rel).exists(), rel
