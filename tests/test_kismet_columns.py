"""The Collector and Kismet type columns in the query results and the HTML report (D-581).

Plan 24-20. The report's query table renders a ``collector`` cell (the closed
``query.COLLECTOR_LABEL`` vocabulary) and a ``kismet_type`` cell (the stored Kismet
device type through the module's capture path on Kismet rows; the literal
``n/a (not captured by airodump)`` on airodump rows). The CSV ``EXPORT_COLUMNS`` stays
unchanged until Phase 25 (PAR-04).

No hostile character is typed in this file: each is built with ``chr()``. No MAC,
BSSID or ESSID literal appears here; failure messages print counts only.
"""



from backend import (
    field_state,
    report_export,
)

RLO = chr(0x202E)
NOT_CAPTURED = "n/a (not captured by airodump)"


# --- Task 1: header labels and cells (hand-built rows) ------------------------------


def test_headers_read_collector_and_kismet_type():
    assert report_export._header("collector") == "Collector"
    assert report_export._header("kismet_type") == "Kismet type"


def test_collector_cell_reads_the_closed_label():
    assert report_export._cell_html("collector", {"collector_kind": "kismet"}) == "Kismet"
    assert report_export._cell_html("collector", {"collector_kind": "airodump"}) == "airodump"


def test_collector_cell_without_a_kind_is_the_unknown_dash():
    dash = report_export.esc(report_export.DASH)
    assert report_export._cell_html("collector", {"collector_kind": None}) == dash
    assert report_export._cell_html("collector", {}) == dash


def test_kismet_type_cell_on_a_kismet_row_is_capture_text():
    cell = report_export._cell_html(
        "kismet_type", {"collector_kind": "kismet", "kismet_type": "Wi-Fi Ad-Hoc"}
    )
    assert cell == "<bdi>Wi-Fi Ad-Hoc</bdi>"


def test_kismet_type_cell_escapes_a_bidi_override_and_markup():
    hostile = "AP" + RLO + "<b>x</b>"
    cell = report_export._cell_html(
        "kismet_type", {"collector_kind": "kismet", "kismet_type": hostile}
    )
    assert RLO not in cell, "a live U+202E reached the report cell"
    assert "<b>" not in cell
    assert cell.startswith("<bdi>") and cell.endswith("</bdi>")
    assert "\\u202e" in cell


def test_kismet_type_cell_on_an_airodump_row_reads_not_captured():
    assert field_state.NOT_CAPTURED_AIRODUMP == NOT_CAPTURED
    cell = report_export._cell_html(
        "kismet_type", {"collector_kind": "airodump", "kismet_type": None}
    )
    assert cell == NOT_CAPTURED


def test_kismet_type_cell_on_a_kismet_row_without_a_type_is_dash_with_a_visible_reason():
    # Inverted by plan 25-13 (PAR-02): a bare dash became the dash plus a visible reason.
    dash = report_export.esc(report_export.DASH)
    cell = report_export._cell_html(
        "kismet_type", {"collector_kind": "kismet", "kismet_type": None}
    )
    assert cell == f'{dash} <span class="reason">{field_state.KISMET_TYPE_CAUSE}</span>'


# --- Task 3: the report's query table and the query results on real data -------------
