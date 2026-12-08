"""24-12 (NAT-02 / KIS-02): the Python report summary says what the TS twin says on a
Kismet card: logged-packet label, native tier, n/a rows, one remainder row.

Messages print counts only (no MAC, ESSID or coordinate).
"""


from backend import queries, report_copy


def _by_key(rows):
    return {r["key"]: r for r in rows}


# --- NB-01: the Local start row gives the card's reason for an unknown start ---

NO_META = "no .meta in this session folder"
META_WITHOUT_START = "the .meta records no start= time, so the local start time is unknown"
META_OFFSET_UNUSABLE = (
    "the UTC offset could not be worked out from the .meta name and its start= time, "
    "so the local start time is unknown"
)


def _ingest_meta_variant(tmp_path, variant):
    """A synthetic Kismet folder whose .meta start= is moved 7 minutes off the name
    stamp ("offset") or removed ("no_start"); the ingested DB path."""
    import datetime as dt
    import sys

    sys.path.insert(0, "tests")
    import conftest as c

    folder = c.build_kismet_capture_folder(tmp_path / "f", manifest=False)
    (meta,) = folder.glob("*.meta")
    lines = []
    for ln in meta.read_text().splitlines(keepends=True):
        if ln.startswith("start="):
            if variant == "no_start":
                continue
            start = dt.datetime.strptime(
                ln[len("start=") :].strip(), "%Y-%m-%dT%H:%M:%SZ"
            ).replace(tzinfo=dt.UTC)
            moved = (start + dt.timedelta(minutes=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
            ln = f"start={moved}\n"
        lines.append(ln)
    meta.write_text("".join(lines))
    db = tmp_path / "k.db"
    res = c.run_prowl(
        "ingest", folder, "--name", "kis", "--db", db, cwd=tmp_path, timeout=120
    )
    assert res["returncode"] == 0, res["returncode"]
    return db


def test_ingested_unusable_offset_report_row_says_so(tmp_path):
    db = str(_ingest_meta_variant(tmp_path, "offset"))
    card = queries.session_card(db, queries.list_sessions(db)[0]["id"])
    assert card["local_start_reason"] == "meta_offset_unusable"
    row = _by_key(report_copy.summary_rows(card))["local_start"]
    assert row["reason"] == META_OFFSET_UNUSABLE


def test_ingested_meta_without_start_report_row_says_so(tmp_path):
    db = str(_ingest_meta_variant(tmp_path, "no_start"))
    card = queries.session_card(db, queries.list_sessions(db)[0]["id"])
    assert card["local_start_reason"] == "meta_without_start"
    row = _by_key(report_copy.summary_rows(card))["local_start"]
    assert row["reason"] == META_WITHOUT_START


def _export_summary_html(db, app_dir, name):
    """Create a report with one summary section over the DB's one session, run it,
    and return the exported HTML (raw, as served)."""
    import json
    import sqlite3
    import sys

    sys.path.insert(0, "tests")
    from conftest import client_over

    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        (key,) = con.execute("SELECT session_key FROM session").fetchone()
    finally:
        con.close()
    definition = {
        "v": 1,
        "default_scope": {"kind": "sessions", "sessions": [key]},
        "sections": [{"type": "summary"}],
    }
    with client_over(db, app_dir) as c:
        made = c.post(
            "/reports", json={"name": name, "definition": json.dumps(definition)}
        )
        assert made.status_code == 201, (made.status_code, made.text[:300])
        rid = made.json()["id"]
        run = c.get(f"/reports/{rid}/run")
        assert run.status_code == 200, run.status_code
        assert [s["a"]["status"] for s in run.json()["sections"]] == ["ok"]
        export = c.get(f"/reports/{rid}/export")
        assert export.status_code == 200, export.status_code
    return export.content.decode("utf-8")


def test_exported_report_gives_the_unusable_offset_reason(tmp_path, monkeypatch):
    # NB-01 end to end: the HTML export's Local start row carries the true reason.
    from backend.report_export import esc

    db = _ingest_meta_variant(tmp_path / "ingest", "offset")
    text = _export_summary_html(db, tmp_path / "app", "nb-01")
    assert esc(META_OFFSET_UNUSABLE) in text
    assert esc(NO_META) not in text

    # The same check fails when the row falls back to the no-.meta reason (the
    # pre-NB-01 behaviour), so it discriminates. Patched in-process, never in place.
    monkeypatch.setattr(report_copy, "META_OFFSET_UNUSABLE_REASON", report_copy.NO_META_REASON)
    fallback = _export_summary_html(db, tmp_path / "app2", "nb-01 fallback")
    assert esc(META_OFFSET_UNUSABLE) not in fallback
    assert esc(NO_META) in fallback


# ---- 25-14 (NAT-05 / D-616 / D-617): the Kismet alerts summary row ------------------


def test_alert_list_caps_at_ten_then_says_how_many_more():
    def mk(n):
        return [
            {"header": f"H{i}", "alert_class": "SPOOF", "t": 1789172087.0 + i} for i in range(n)
        ]

    assert "more" not in report_copy.alert_list(mk(10))
    assert len(report_copy.alert_list(mk(10)).split("; ")) == 10
    eleven = report_copy.alert_list(mk(11))
    assert eleven.endswith("; and 1 more") and "H10" not in eleven
    assert report_copy.alert_list(mk(25)).endswith("; and 15 more")


def test_planted_bidi_in_a_header_is_escaped_once():
    from backend.capture_text import escape_capture

    rlo = chr(0x202E)
    item = {"header": f"A{rlo}B", "alert_class": f"C{rlo}D", "t": 1789172087.0}
    entry = report_copy.alert_entry(item)
    assert rlo not in entry
    assert entry == f"{escape_capture(item['header'])}, {escape_capture(item['alert_class'])}, 00:14:47 UTC"
