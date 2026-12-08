"""The report run model for one scope (phase 10.2, RPT-02 / RPT-03).

SQL-free orchestration: every read goes through ``queries`` / ``query`` /
``saved_queries`` / ``reports``. Nothing rendered is stored (D-273): each run
recomputes every section from the live database, so a run after a data change shows
the new figures. The run view (JSON) and the export (HTML) both draw this one model
(D-287). There is deliberately no probe accessor here (D-283).

Each section is framed with its denominator and as-of sessions. A failure that
belongs to one section (a deleted or stale saved query, an ambiguous error radius)
becomes that section's refusal side; the other sections still render (D-276).

Amendment (R-10.2-4): D-268 refuses a 10.1 results page wholesale on an ambiguous
error radius; inside a report the refusal is narrowed to the one query section, so one
AP cannot blank the report. Raised for the operator at the end-of-phase sign-off.

Consistency (R-10.2-5): the database fingerprint is read before and after the sections;
a mismatch retries the whole computation once, then raises ``ReportDatabaseChanged``.
"""

import datetime

from backend import (
    compare,
    compare_run,
    field_state,
    limits,
    queries,
    query,
    saved_queries,
)
from backend.capture_text import escape_capture


class ReportDatabaseChanged(Exception):
    """The database changed between the first and last section read."""

    def __init__(self):
        super().__init__("the database changed while the report ran; run it again")


def resolve(db, scope, operand):
    """Resolve ``scope``; an unknown key refuses by index with the fixed D-272 message."""
    resolved = queries.resolve_scope(db, scope)
    if resolved["unknown"]:
        raise query.QueryRefusal(
            "this value names no session in this database",
            f"{operand}.sessions[{resolved['unknown'][0]}]",
        )
    return resolved


def _as_of(session):
    return {
        "session_key": session["session_key"],
        "name": session["name"],
        "local_start": session["local_start"],
    }


def _scope_out(resolved):
    return {
        "kind": resolved["kind"],
        "from": resolved["from"],
        "to": resolved["to"],
        "sessions": [_as_of(s) for s in resolved["sessions"]],
        "undatable": [
            {
                "session_key": s["session_key"],
                "name": s["name"],
                "local_start": s["local_start"],
            }
            for s in resolved["undatable"]
        ],
    }


def _side(status, as_of, **payload):
    side = {
        "status": status,
        "as_of": as_of,
        "outside_scope": False,
        "refusal": None,
        "query": None,
        "posture": None,
        "summary": None,
        "cross_session": None,
    }
    side.update(payload)
    return side


def _refused(as_of, kind, error, operand, deleted=None):
    return _side(
        "refused",
        as_of,
        refusal={"error": error, "operand": operand, "kind": kind, "deleted": deleted},
    )


def _no_sessions(**payload):
    return _side("no_sessions", [], **payload)


def _pqc_side(db, resolved):
    sessions = resolved["sessions"]
    if not sessions:
        return _no_sessions()
    posture = []
    as_of = []
    for s in sessions:
        payload = queries.pqc_posture(db, s["id"])
        if payload is None:
            continue
        posture.append({"as_of": _as_of(s), "posture": payload})
        as_of.append(_as_of(s))
    return _side("ok", as_of, posture=posture)


def _summary_side(db, resolved):
    sessions = resolved["sessions"]
    if not sessions:
        return _no_sessions()
    cards = []
    as_of = []
    for s in sessions:
        card = queries.session_card(db, s["id"])
        if card is None:
            continue
        card = dict(card)
        card["session_id"] = card.pop("id")
        cards.append({"as_of": _as_of(s), "card": card})
        as_of.append(_as_of(s))
    return _side("ok", as_of, summary=cards)


def _query_side(db, section, i, resolved):
    saved = saved_queries.get_saved(db, section["saved_query_id"])
    operand = f"sections[{i}].saved_query_id"
    if saved is None:
        return _refused(
            [_as_of(s) for s in resolved["sessions"]],
            "missing",
            "the saved query this section names no longer exists",
            operand,
        ), None
    view = saved["view"]
    as_of = [_as_of(s) for s in resolved["sessions"]]
    try:
        validated = query.validate(
            saved["query"],
            session_keys=frozenset(s["session_key"] for s in queries.list_sessions(db)),
        )
    except query.QueryRefusal as exc:
        # Phase 17 (D-406): a saved query naming a deleted session says so, read-only.
        t = queries.first_deleted_session(
            db, query.referenced_session_keys_text(saved["query"])
        )
        if t is not None:
            return _refused(
                as_of,
                "invalid",
                f'Saved query "{escape_capture(saved["name"])}" can\'t run. Its session '
                f'"{escape_capture(t["label"])}" was deleted on {t["deleted_utc"][:10]} (UTC).',
                exc.operand,
                deleted={
                    "session_key": t["session_key"],
                    "label": t["label"],
                    "deleted_utc": t["deleted_utc"],
                },
            ), _ref(saved, None)
        return _refused(as_of, "invalid", str(exc), exc.operand), _ref(saved, None)
    ref = _ref(saved, validated)
    if not resolved["sessions"]:
        return _no_sessions(), ref
    named = query.tree_session_keys(validated.tree)
    keys = {s["session_key"] for s in resolved["sessions"]}
    if named is not None and named.isdisjoint(keys):
        return _no_sessions(outside_scope=True), ref
    try:
        result = query.report_rows(
            db,
            saved["query"],
            view["sort"],
            view["dir"],
            [s["id"] for s in resolved["sessions"]],
            limits.MAX_REPORT_ROWS,
        )
    except queries.AmbiguousEstimateError as exc:
        return _refused(as_of, "ambiguous", str(exc), f"sections[{i}]"), ref
    except query.QueryRefusal as exc:
        return _refused(as_of, "invalid", str(exc), exc.operand), ref
    total, scope_total = result["total"], result["scope_total"]
    if scope_total == 0:
        status = "empty_scope"
    elif total == 0:
        status = "no_match"
    else:
        status = "ok"
    return _side(
        status,
        as_of,
        query={
            "rows": result["rows"],
            "total": total,
            "scope_total": scope_total,
            "capped": total > limits.MAX_REPORT_ROWS,
            "disclosure": result["disclosure"],
        },
    ), ref


def _ref(saved, validated):
    view = saved["view"]
    return {
        "id": saved["id"],
        "name": saved["name"],
        "canonical": validated.canonical if validated is not None else saved["query"],
        "hide": view["hide"],
        "sort": view["sort"],
        "dir": view["dir"],
    }


def _compute(db, section, i, resolved):
    """One side of one section from ``resolved``; returns ``(side, saved_query_ref)``."""
    kind = section["type"]
    if kind == "pqc":
        return _pqc_side(db, resolved), None
    if kind == "summary":
        return _summary_side(db, resolved), None
    return _query_side(db, section, i, resolved)


def _delta(
    key, a, a_of, b, b_of, *, ap_denominated=False, measurement=False, a_na=None, b_na=None
):
    """One compared figure; reason precedence na > unknown > empty_scope > not_a_count > None.

    ``a_na`` / ``b_na`` name the collector of a side that cannot capture the figure; such a
    side is n/a, not unknown, and the keys appear on the row only then.

    ``change`` is ``b - a`` of two served numbers and exists only when no reason applies
    (D-279, R-10.2-16). ``ap_denominated`` rows (an AP or network count is the
    denominator) are ``empty_scope`` when that denominator is 0 on either side; for a row
    that is itself the AP count (``a_of`` is None) the value is the denominator.
    """
    if a_na is not None or b_na is not None:
        reason = "na"
    elif a is None or b is None:
        reason = "unknown"
    elif ap_denominated and (
        (a if a_of is None else a_of) == 0 or (b if b_of is None else b_of) == 0
    ):
        reason = "empty_scope"
    elif measurement:
        reason = "not_a_count"
    else:
        reason = None
    out = {
        "key": key,
        "a": a,
        "a_of": a_of,
        "b": b,
        "b_of": b_of,
        "change": None if reason else b - a,
        "reason": reason,
    }
    if reason == "na":
        out["a_na"] = a_na
        out["b_na"] = b_na
    return out


def _has_query(side):
    return side["query"] is not None


def _deltas_query(a, b):
    """The aggregate ``matching`` delta, or ``None`` unless both sides computed."""
    if not (_has_query(a) and _has_query(b)):
        return None
    qa, qb = a["query"], b["query"]
    return [
        _delta(
            "matching",
            qa["total"],
            qa["scope_total"],
            qb["total"],
            qb["scope_total"],
            ap_denominated=True,
        )
    ]


def _single(side):
    """The one entry of an ``ok`` side, or ``None`` when it holds zero or several."""
    entries = side["posture"] if side["posture"] is not None else side["summary"]
    if side["status"] != "ok" or not entries:
        return None
    return entries[0] if len(entries) == 1 else None


def _multi_session(a, b):
    """True when both sides have sessions and at least one has more than one."""
    return bool(a["as_of"]) and bool(b["as_of"]) and (
        len(a["as_of"]) > 1 or len(b["as_of"]) > 1
    )


def _deltas_pqc(a, b):
    """Bucket then broken-cause deltas for a one-session-each pair, else ``None``."""
    ea, eb = _single(a), _single(b)
    if ea is None or eb is None:
        return None
    pa, pb = ea["posture"], eb["posture"]
    out = []
    by_b = {r["bucket"]: r for r in pb["buckets"]}
    for row in pa["buckets"]:
        other = by_b.get(row["bucket"])
        out.append(
            _delta(
                f"bucket.{row['bucket']}",
                row["count"],
                pa["aps"],
                None if other is None else other["count"],
                pb["aps"],
                ap_denominated=True,
            )
        )
    by_b = {r["key"]: r for r in pb["broken"]["rows"]}
    for row in pa["broken"]["rows"]:
        other = by_b.get(row["key"])
        out.append(
            _delta(
                f"broken.{row['key']}",
                row["count"],
                pa["aps"],
                None if other is None else other["count"],
                pb["aps"],
                ap_denominated=True,
            )
        )
    return out


def _located(card):
    # Native placement needs no route, so a Kismet card is located whether or not it has one.
    if not card["has_track"] and card.get("collector_kind") != "kismet":
        return None, None
    pos = card["positioning"]
    return pos["located"], pos["sightings"]


def _track_count(card, key):
    """A track-derived count, or ``None`` for a trackless session (CR-01, D-281).

    ``gps_fixes`` and ``gps_gaps`` are served as integers even with no track (gaps are
    counted over zero fixes), so 0 there is not a measured zero: the figure is unknown.
    """
    return card[key] if card["has_track"] else None


#: Figures only one collector records, by the collector that records them (D-576).
CAPTURED_BY = {"airodump_restarts": "airodump"}


def _na_collector(card, key):
    """The card's collector when it cannot capture ``key``, else ``None`` (n/a, not unknown)."""
    kind = card.get("collector_kind")
    capturing = CAPTURED_BY[key]
    return kind if kind in field_state.COLLECTOR_WORD and kind != capturing else None


def _no_route(card):
    """``NO_ROUTE_NA`` when the summary row says n/a for a missing route, else ``None``."""
    return field_state.NO_ROUTE_NA if field_state.has_no_route(card) else None


def _integrity(card):
    """``(verified, verifiable)``, or ``(None, None)`` when integrity was not measured.

    WR-04: the same rule as ``report_copy.integrity_text``'s "no manifest" arm (no
    verifiable file, or any ``no_manifest`` file). A session with no manifest did not
    lose its verified files; the figure is unknown, so the delta carries no change.
    """
    integrity = card["integrity"]
    if integrity["verifiable"] == 0 or integrity["by_integrity"].get("no_manifest", 0) > 0:
        return None, None
    return integrity["verified"], integrity["verifiable"]


def _deltas_summary(a, b):
    """The summary-card deltas in contract order for a one-session-each pair."""
    ea, eb = _single(a), _single(b)
    if ea is None or eb is None:
        return None
    ca, cb = ea["card"], eb["card"]
    la, sa = _located(ca)
    lb, sb = _located(cb)
    va, da = _integrity(ca)
    vb, db_ = _integrity(cb)
    return [
        _delta("aps", ca["aps"], None, cb["aps"], None, ap_denominated=True),
        _delta(
            "aps_5ghz", ca["aps_5ghz"], ca["aps"], cb["aps_5ghz"], cb["aps"], ap_denominated=True
        ),
        _delta("clients", ca["clients"], None, cb["clients"], None),
        _delta(
            "gps_fixes",
            _track_count(ca, "gps_fixes"),
            None,
            _track_count(cb, "gps_fixes"),
            None,
            a_na=_no_route(ca),
            b_na=_no_route(cb),
        ),
        _delta(
            "gps_gaps",
            _track_count(ca, "gps_gaps"),
            None,
            _track_count(cb, "gps_gaps"),
            None,
            a_na=_no_route(ca),
            b_na=_no_route(cb),
        ),
        _delta(
            "airodump_restarts",
            ca["airodump_restarts"],
            None,
            cb["airodump_restarts"],
            None,
            a_na=_na_collector(ca, "airodump_restarts"),
            b_na=_na_collector(cb, "airodump_restarts"),
        ),
        _delta("sightings_located", la, sa, lb, sb),
        _delta("integrity_verified", va, da, vb, db_),
        _delta("duration_s", ca["duration_s"], None, cb["duration_s"], None, measurement=True),
        _delta(
            "distance_driven_m",
            ca["distance_driven_m"],
            None,
            cb["distance_driven_m"],
            None,
            measurement=True,
        ),
    ]


def _parse_note(a, b):
    """Which side was classified from the CSV summary only, when the sides differ (Pitfall 5)."""

    def state(side):
        if side["status"] != "ok" or not side["posture"]:
            return None
        parsed = [e["posture"]["beacons"] != "not_parsed" for e in side["posture"]]
        if all(parsed):
            return "ie"
        if not any(parsed):
            return "csv"
        return None

    sa, sb = state(a), state(b)
    if sa == "csv" and sb == "ie":
        return {"csv_side": "A", "ie_side": "B"}
    if sa == "ie" and sb == "csv":
        return {"csv_side": "B", "ie_side": "A"}
    return None


def _cross_unavailable(reason, **fields):
    """A cross-session payload that carries only why it could not compare (D-498, D-510)."""
    unavailable = {"reason": reason, "drive_count": None, "label": None, "session_key": None}
    unavailable.update(fields)
    return {
        "sessions": [],
        "coverage_radius_m": None,
        "radius_is_default": None,
        "headline": None,
        "comparability": None,
        "changes": [],
        "changes_total": 0,
        "changes_more": 0,
        "capped": False,
        "unavailable": unavailable,
    }


_CHANGE_FIELDS = (
    "bssid",
    "essid",
    "hidden",
    "security_from",
    "security_to",
    "security_direction",
)


def _cross_session_side(db, section, resolved):
    """The cross-session section for the scope's drives, via the one classifier path (D-502)."""
    sessions = resolved["sessions"]
    as_of = [_as_of(s) for s in sessions]
    n = len(sessions)
    if not limits.MIN_COMPARE_SESSIONS <= n <= limits.MAX_COMPARE_SESSIONS:
        return _side("ok", as_of, cross_session=_cross_unavailable("drive_count", drive_count=n))
    live = queries.compare_sessions(db, [s["session_key"] for s in sessions])
    try:
        result = compare_run.classify_keys(db, live, radius_m=section["radius_m"])
    except compare.CompareRefusal as refusal:
        if refusal.operand != "scope":
            raise
        # CR-01: the classifier's own predicate, so a naive or unparseable start is named
        # too. A scope refusal never escapes the report arm (D-498): the rest still runs.
        undated = compare.unorderable(live) or live[0]
        label = undated.get("label") or undated.get("name") or undated["session_key"]
        return _side(
            "ok",
            as_of,
            cross_session=_cross_unavailable(
                "unordered", label=str(label), session_key=undated["session_key"]
            ),
        )
    ordered = compare.security_changes(result["rows"])
    changes = [
        {f: row.get(f) for f in _CHANGE_FIELDS} for row in ordered[: limits.MAX_REPORT_CHANGES]
    ]
    return _side(
        "ok",
        as_of,
        cross_session={
            "sessions": [
                {"session_key": s["session_key"], "label": s.get("label"), "role": s["role"]}
                for s in result["sessions"]
            ],
            "coverage_radius_m": result["coverage_radius_m"],
            "radius_is_default": result["radius_is_default"],
            "headline": result["headline"],
            "comparability": result["comparability"],
            "changes": changes,
            "changes_total": len(ordered),
            "changes_more": len(ordered) - len(changes),
            "capped": len(ordered) > len(changes),
            "unavailable": None,
        },
    )


def _section(db, section, i, resolved, resolved_b=None):
    kind = section["type"]
    out = {
        "index": i + 1,
        "type": kind,
        "heading": section.get("heading") if kind == "query" else None,
        "text": section["text"] if kind == "text" else None,
        "saved_query_id": section["saved_query_id"] if kind == "query" else None,
        "radius_m": section["radius_m"] if kind == "compare" else None,
        "saved_query": None,
        "a": None,
        "b": None,
        "deltas": None,
        "delta_note": None,
        "parse_note": None,
    }
    if kind == "text":
        return out
    if kind == "compare":
        out["a"] = _cross_session_side(db, section, resolved)
        out["delta_note"] = "scope_only" if resolved_b is not None else None
        return out
    out["a"], out["saved_query"] = _compute(db, section, i, resolved)
    if resolved_b is None:
        return out
    # Side B is an independent recomputation with the same definition (D-279).
    out["b"], _ = _compute(db, section, i, resolved_b)
    a, b = out["a"], out["b"]
    if kind == "query":
        out["deltas"] = _deltas_query(a, b)
        return out
    if _multi_session(a, b):
        out["delta_note"] = "multi_session"
    elif kind == "pqc":
        out["deltas"] = _deltas_pqc(a, b)
    else:
        out["deltas"] = _deltas_summary(a, b)
    if kind == "pqc":
        out["parse_note"] = _parse_note(a, b)
    return out


def _iso(moment):
    return moment.astimezone(datetime.UTC).isoformat().replace("+00:00", "Z")


def _iso_epoch(epoch):
    return _iso(datetime.datetime.fromtimestamp(epoch, tz=datetime.UTC))


def build(db, entry, scope, compare_to=None, *, now):
    """The run model for one scope; recomputed from the live database every call.

    ``scope`` is the given scope or ``None`` for the stored default. ``compare_to`` is
    the comparison scope: every non-text section is then computed a second time for it,
    never derived from side A, and count figures carry a served delta (D-279).
    """
    definition = entry["definition"]
    use = definition["default_scope"] if scope is None else scope
    for _attempt in range(2):
        resolved = resolve(db, use, "scope")
        resolved_b = None if compare_to is None else resolve(db, compare_to, "compare_to")
        ids = [s["id"] for s in resolved["sessions"]]
        if resolved_b is not None:
            ids = sorted({*ids, *(s["id"] for s in resolved_b["sessions"])})
        before = queries.db_fingerprint(db, ids)
        sections = [
            _section(db, section, i, resolved, resolved_b)
            for i, section in enumerate(definition["sections"])
        ]
        if queries.db_fingerprint(db, ids) == before:
            break
    else:
        raise ReportDatabaseChanged()
    return {
        "report": {
            "id": entry["id"],
            "name": entry["name"],
            "updated_utc": _iso_epoch(entry["updated_utc"]),
            "section_count": len(definition["sections"]),
        },
        "generated_utc": _iso(now),
        "scope": _scope_out(resolved),
        "compare_to": None if resolved_b is None else _scope_out(resolved_b),
        "sections": sections,
    }
