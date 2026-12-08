"""Pure: no SQL, no I/O, no classifier. The Python half of the 07.4 posture copy for the exported report (A-10.2-2 report option only: rows never carry links). frontend/src/format/posture.ts is the source of truth; the golden pins the two.

**It lays out server decisions only (D-192, D-193).** Every percentage is the served
one; nothing here divides, sums or re-sorts a served figure. A null figure renders the
07.4 unknown treatment, never 0 (D-194). Keyed lookups use ``dict.get`` on fixed dicts,
so a wire value is never an attribute name (T-10.2-27).

Part 1 (plan 10.2-07): helpers, context line, method note and cards 1-4. Part 2 (plan
10.2-08) adds cards 5-8, the captured card and ``card_copy``.

SQL head-word trap: ``codescan.sql_literals`` flags a string constant that begins with
``with`` / ``update`` / ``select`` ... Posture sentences are written so that none does.
"""

from collections.abc import Callable
from typing import Any

from backend.field_state import not_captured_text
from backend.report_copy import (
    CAPTURED_HEADING,
    CAPTURED_LEAD,
    CROSSCHECK_FLOOR_M,
    EXPOSURE_HEADING,
    EXPOSURE_LEAD,
    count,
    percent,
)

# The section headings and leads live in report_copy (golden `constant` group); re-exported so
# the posture section reads them from one place.
__all__ = ["CAPTURED_HEADING", "CAPTURED_LEAD", "EXPOSURE_HEADING", "EXPOSURE_LEAD"]

BACKFILL_COMMAND = "prowl backfill-beacons"

# --- Percent rule (D-193) ---

UNKNOWN_GLYPH = "—"
NO_PERCENTAGE_TITLE = "the server returned no percentage for this row"
NO_SHARE_TITLE = "no share: the denominator for this column is 0 in this session"
NO_FIGURE_TITLE = "the server returned no figure for this row"


def pct_cell(
    pct: float | None, row_count: float | None, denominator: float
) -> dict[str, Any]:
    """One percentage cell from a SERVED pct; never divides."""
    if denominator == 0:
        return {"kind": "unknown", "visible": UNKNOWN_GLYPH, "title": NO_SHARE_TITLE}
    if pct is None:
        return {
            "kind": "unknown",
            "visible": UNKNOWN_GLYPH,
            "title": NO_PERCENTAGE_TITLE,
        }
    if pct == 0 and row_count is not None and row_count > 0:
        return {
            "kind": "lt",
            "visible": "<0.1%",
            "spoken": "less than 0.1 percent",
            "title": (
                f"{count(row_count)} of {count(denominator)}: "
                "more than zero, less than 0.1% after rounding"
            ),
        }
    return {"kind": "pct", "visible": percent(pct)}


def count_cell(n: float | None) -> dict[str, Any]:
    if n is None:
        return {"kind": "unknown", "visible": UNKNOWN_GLYPH, "title": NO_FIGURE_TITLE}
    return {"kind": "count", "visible": count(n)}


def pct_text(
    pct: float | None, row_count: float | None, denominator: float
) -> str | None:
    cell = pct_cell(pct, row_count, denominator)
    return None if cell["kind"] == "unknown" else cell["visible"]


def of_all_sub(pct: float | None, row_count: float | None, aps: float) -> str | None:
    text = pct_text(pct, row_count, aps)
    return None if text is None else f"{text} of all access points"


def row_bar(tone: str, pct: float | None, n: float | None) -> dict[str, Any] | None:
    if n is None or n == 0 or pct is None:
        return None
    return {"tone": tone, "pct": pct, "count": n}


def make_row(
    key: str,
    label: str,
    cells: list[dict[str, Any]],
    *,
    indent: bool = False,
    chip_bucket: str | None = None,
    bar: dict[str, Any] | None = None,
    foot: bool = False,
    group: int = 1,
    title: str | None = None,
) -> dict[str, Any]:
    # Report option: a row never carries a link (A-10.2-2).
    row: dict[str, Any] = {
        "key": key,
        "label": label,
        "indent": indent,
        "chipBucket": chip_bucket,
        "link": None,
        "cells": cells,
        "bar": bar,
        "group": group,
        "foot": foot,
    }
    if title is not None:
        row["title"] = title  # card 8 group rows only; absent otherwise, as in the TS
    return row


def col(label: str, numeric: bool, bar: bool = False) -> dict[str, Any]:
    return {"label": label, "numeric": numeric, "bar": bar}


BAR_COLUMN = col("", False, True)


def own_label(table: dict[str, str], v: Any) -> Any:
    """An unlisted key renders as itself (T-07.4-22)."""
    return table.get(v, v) if isinstance(v, str) else v


# --- Vocabularies ---

PQC_LABEL = {
    "broken_today": "Broken today",
    "quantum_vulnerable": "Quantum-vulnerable",
    "quantum_weakened": "Quantum-weakened",
    "pqc_safe": "PQC-safe",
    "unknown": "Unknown",
}

BUCKET_TONE = {
    "broken_today": "danger",
    "quantum_vulnerable": "warning",
    "quantum_weakened": "outline",
    "pqc_safe": "success",
    "unknown": "neutral",
}

# --- Page header lines ---

CONTEXT_TITLE = (
    "Every card counts every access point heard in this session, your own included, so two "
    "sessions of the same route can be compared card by card."
)


def context_line(p: dict[str, Any]) -> dict[str, str]:
    aps = p.get("aps")
    noun = "access point" if aps == 1 else "access points"
    text = f"{count(aps)} {noun} in this session"
    self_aps = p.get("self_aps")
    if isinstance(self_aps, (int, float)) and not isinstance(self_aps, bool):
        text = f"{text} · includes {count(self_aps)} of your own APs"
    return {"text": text, "title": CONTEXT_TITLE}


METHOD_LEAD = (
    "Percentages are computed by the server: each count divided by the denominator its card "
    "states, rounded to one decimal place. They are not adjusted to add up to 100, and a count "
    "above zero that rounds below 0.1% shows as <0.1%. Computed under PROWL's current rule:"
)

WPA_RULE = {
    True: "WPA with no advertised cipher counts as broken today.",
    False: "WPA with no advertised cipher counts as unknown.",
}


def method_note(p: dict[str, Any]) -> dict[str, Any]:
    parts = [METHOD_LEAD]
    flag = p.get("wpa_without_cipher_is_broken")
    if isinstance(flag, bool):
        parts.append(WPA_RULE[flag])
    allowlist = p.get("pqc_safe_allowlist_size")
    if isinstance(allowlist, (int, float)) and not isinstance(allowlist, bool):
        noun = "key establishment" if allowlist == 1 else "key establishments"
        parts.append(f"PROWL's post-quantum allowlist holds {count(allowlist)} {noun}.")
    rounding = p.get("rounding")
    title = (
        f"Rounding: {rounding}"
        if isinstance(rounding, str) and rounding != ""
        else None
    )
    return {"text": " ".join(parts), "title": title}


NOT_PARSED = "not_parsed"

# Kismet variants (D-580, D-598), twins of posture.ts, chosen by collector_kind.
KISMET_DOWNGRADE_NOTE = (
    "This is a Kismet session, so this count comes from Kismet's security record alone."
)
KISMET_LEGACY_NOTE = (
    "This is a Kismet session, so TKIP is counted from Kismet's security record alone."
)
KISMET_PMF_NOT_PARSED_TITLE = "PMF not read for this session"
KISMET_PMF_NOT_PARSED = (
    "This Kismet session was ingested before PROWL read PMF from Kismet, so PMF is unknown "
    "for every access point here, not zero. Re-ingest it with --replace to read it."
)
KISMET_CAPTURED_NA = (
    "Key-exchange frames are not part of a Kismet capture, so this card does not apply to a "
    "Kismet session. It is not a zero."
)
KISMET_PMF_BASIS_NOTE = (
    "These figures come from Kismet's advertised SSID record for each access point (its MFP "
    "required and supported flags), not from a beacon. Open, WEP and WPA1-only networks carry "
    "no PMF, so they are listed as unknown rather than counted as not offered."
)
KISMET_NOT_PLACED_LABEL = "Not located: Kismet recorded no strongest-signal fix"
KISMET_NOT_PLACED_TITLE = (
    "Kismet recorded no strongest-signal fix for these access points, so there is no "
    "position to attribute. Their packets are not used to place them."
)


def _is_kismet(p: dict[str, Any]) -> bool:
    return p.get("collector_kind") == "kismet"

ALLOWLIST_EMPTY_NOTE = (
    "No access point can be PQC-safe yet: PROWL's allowlist of post-quantum key "
    "establishments is empty, because no deployed Wi-Fi key establishment qualifies today."
)
BUCKETS_NOTE_RULE_SENTENCE = (
    "The buckets come from the same rule as the table's PQC column."
)

TRUNCATED_NOTE = (
    "This session's beacon capture file ends early (truncated), so these figures come only "
    "from what was read before it ends and may be partial."
)
UNREAD_NOTE = (
    "Some of this session's beacon capture files could not be read, so these figures come "
    "only from the files that were read and may be partial."
)


def partial_notes(p: dict[str, Any]) -> list[str]:
    return [
        *([TRUNCATED_NOTE] if p.get("truncated") is True else []),
        *([UNREAD_NOTE] if p.get("unread_caps") is True else []),
    ]


def _empty_allowlist(p: dict[str, Any]) -> bool:
    size = p.get("pqc_safe_allowlist_size")
    return size == 0 and not isinstance(size, bool)


# --- Card 1: Post-quantum buckets ---


def _bucket_tone(bucket: Any) -> str:
    return BUCKET_TONE.get(bucket, "neutral") if isinstance(bucket, str) else "neutral"


def buckets_card(p: dict[str, Any]) -> dict[str, Any]:
    aps = p.get("aps")
    buckets = p.get("buckets") or []

    def stat(bucket: str) -> list[dict[str, Any]]:
        b = next((x for x in buckets if x.get("bucket") == bucket), None)
        if b is None:
            return []
        return [
            {
                "label": own_label(PQC_LABEL, bucket),
                "value": count(b.get("count")),
                "sub": of_all_sub(b.get("pct"), b.get("count"), aps),
                "display": True,
            }
        ]

    rows = [
        make_row(
            b["bucket"],
            own_label(PQC_LABEL, b["bucket"]),
            [count_cell(b.get("count")), pct_cell(b.get("pct"), b.get("count"), aps)],
            chip_bucket=b["bucket"],
        )
        for b in buckets
    ]
    notes = [ALLOWLIST_EMPTY_NOTE] if _empty_allowlist(p) else []
    return {
        "key": "buckets",
        "title": "Post-quantum buckets",
        "denominator": (
            f"Every one of the {count(aps)} access points in this session is in exactly one "
            "bucket. Unknown is counted, never dropped."
        ),
        "context": None,
        "stats": [*stat("quantum_vulnerable"), *stat("broken_today")],
        "composite": [
            {
                "bucket": b["bucket"],
                "tone": _bucket_tone(b["bucket"]),
                "count": b["count"],
            }
            for b in buckets
            if b.get("count") is not None and b["count"] > 0
        ],
        "columns": [
            col("Bucket", False),
            col("Access points", True),
            col("% of all", True),
        ],
        "rows": rows,
        "notes": [*notes, BUCKETS_NOTE_RULE_SENTENCE],
        "notParsed": None,
        "scrolls": False,
    }


# --- Card 2: Key establishment ---

AXIS_LABEL = {
    "public_key": "Public-key: Shor's algorithm applies",
    "symmetric_only": "Symmetric only (PSK): Grover's algorithm halves the key",
    "post_quantum": "Post-quantum (on PROWL's allowlist)",
    "already_broken": "Already broken today",
    "not_established": "Not established (unknown)",
}
AXIS_TONE = {
    "public_key": "warning",
    "symmetric_only": "outline",
    "post_quantum": "success",
    "already_broken": "danger",
    "not_established": "neutral",
}
FAMILY_LABEL = {
    "sae_transition": "SAE and PSK (transition)",
    "sae_only": "SAE only",
    "ieee8021x": "802.1X (Enterprise)",
    "owe": "OWE",
    "other_public_key": "Other public-key (DPP, FILS and others)",
}
FAMILY_TONE = "warning"


def key_establishment_card(p: dict[str, Any]) -> dict[str, Any]:
    aps = p.get("aps")
    ke = p["key_establishment"]
    families = [
        make_row(
            f"family:{f['key']}",
            own_label(FAMILY_LABEL, f["key"]),
            [count_cell(f.get("count")), pct_cell(f.get("pct"), f.get("count"), aps)],
            indent=True,
            bar=row_bar(FAMILY_TONE, f.get("pct"), f.get("count")),
        )
        for f in ke["families"]
    ]
    rows: list[dict[str, Any]] = []
    placed = False
    for r in ke["rows"]:
        tone = AXIS_TONE.get(r["key"], "neutral")
        rows.append(
            make_row(
                r["key"],
                own_label(AXIS_LABEL, r["key"]),
                [
                    count_cell(r.get("count")),
                    pct_cell(r.get("pct"), r.get("count"), aps),
                ],
                bar=row_bar(tone, r.get("pct"), r.get("count")),
            )
        )
        if r["key"] == "public_key":
            rows.extend(families)
            placed = True
    if not placed:
        rows.extend(families)
    pk = next((r for r in ke["rows"] if r["key"] == "public_key"), None)
    return {
        "key": "key_establishment",
        "title": "Key establishment",
        "denominator": (
            f"How each of the {count(aps)} access points in this session establishes its keys. "
            "Shor's algorithm breaks a public-key exchange outright; Grover's algorithm only "
            "halves the strength of a symmetric key."
        ),
        "context": None,
        "stats": []
        if pk is None
        else [
            {
                "label": "Public-key key establishment",
                "value": count(pk.get("count")),
                "sub": of_all_sub(pk.get("pct"), pk.get("count"), aps),
                "display": False,
            }
        ],
        "composite": None,
        "columns": [
            col("Key establishment", False),
            col("Access points", True),
            col("% of all", True),
            BAR_COLUMN,
        ],
        "rows": rows,
        "notes": [
            (
                "Public-key access points are split by family in the order shown, each counted "
                "once: one advertising SAE and PSK is counted under SAE and PSK only."
            ),
            (
                "An access point that is broken today is counted under Already broken, "
                "whatever key establishment it also advertises."
            ),
            *([ALLOWLIST_EMPTY_NOTE] if _empty_allowlist(p) else []),
        ],
        "notParsed": None,
        "scrolls": False,
    }


# --- Card 3: Downgrade surface ---

DOWNGRADE_LABEL = {
    "sae_transition": "SAE and PSK (transition)",
    "sae_only": "SAE without PSK",
}

SAE_DENOMINATOR_CELL = {
    "kind": "na",
    "visible": "n/a",
    "spoken": "not applicable",
    "title": "this row is the SAE-advertising denominator itself",
}


def downgrade_card(p: dict[str, Any]) -> dict[str, Any]:
    aps = p.get("aps")
    d = p["downgrade"]
    sae = d.get("sae")
    share = pct_text(d.get("sae_pct_of_all"), sae, aps)
    if sae == 0:
        denominator = (
            "No access point in this session advertises SAE, so there is no transition "
            "network to count."
        )
    elif share is None:
        denominator = (
            f"Counted among the {count(sae)} access points that advertise SAE."
        )
    else:
        denominator = (
            f"Counted among the {count(sae)} access points that advertise SAE, which are "
            f"{share} of the {count(aps)} in this session."
        )
    rows = [
        make_row(
            r["key"],
            own_label(DOWNGRADE_LABEL, r["key"]),
            [
                count_cell(r.get("count")),
                pct_cell(r.get("pct_of_subset"), r.get("count"), sae),
                pct_cell(r.get("pct_of_all"), r.get("count"), aps),
            ],
        )
        for r in d["rows"]
    ]
    rows.append(
        make_row(
            "sae",
            "All SAE-advertising",
            [
                count_cell(sae),
                pct_cell(None, 0, 0) if sae == 0 else dict(SAE_DENOMINATOR_CELL),
                pct_cell(d.get("sae_pct_of_all"), sae, aps),
            ],
            foot=True,
        )
    )
    t = next((r for r in d["rows"] if r["key"] == "sae_transition"), None)
    stats: list[dict[str, Any]] = []
    if t is not None and t.get("count") is not None:
        c0 = pct_text(t.get("pct_of_subset"), t["count"], sae)
        c1 = pct_text(t.get("pct_of_all"), t["count"], aps)
        parts: list[str] = []
        if c0 is not None:
            parts.append(f"{c0} of SAE-advertising")
        if c1 is not None:
            parts.append(f"{c1} of all access points")
        stats.append(
            {
                "label": "Advertise SAE and PSK",
                "value": count(t["count"]),
                "sub": " · ".join(parts) if parts else None,
                "display": False,
            }
        )
    notes = [
        (
            "A transition network accepts both SAE (WPA3) and PSK (WPA2) clients, so a client can "
            "join on the PSK path, which has no forward secrecy. Every access point that advertises "
            "SAE is counted here, whatever its bucket on the first card. SAE is a public-key "
            "exchange, so such an access point is quantum-vulnerable unless it offers no recognised "
            "cipher that is not already broken, in which case it is counted as broken today or "
            "unknown."
        )
    ]
    if p.get("beacons") == NOT_PARSED:
        notes.append(
            KISMET_DOWNGRADE_NOTE
            if _is_kismet(p)
            else "This session's beacons were not parsed, so this count comes from airodump's "
            "CSV summary alone."
        )
    return {
        "key": "downgrade",
        "title": "Downgrade surface (WPA3 transition)",
        "denominator": denominator,
        "context": None,
        "stats": stats,
        "composite": None,
        "columns": [
            col("Access points", False),
            col("Count", True),
            col("% of SAE-advertising", True),
            col("% of all", True),
        ],
        "rows": rows,
        "notes": notes,
        "notParsed": None,
        "scrolls": False,
    }


# --- Card 4: Legacy ciphers ---

LEGACY_LABEL = {
    "tkip_any": "TKIP, anywhere (pairwise or group)",
    "tkip_only": "TKIP only: broken today",
    "tkip_beside": "TKIP beside a stronger cipher",
    "tkip_group_only": "TKIP as the group cipher only",
    "wep": "WEP",
}
LEGACY_SUB_ROWS = frozenset({"tkip_only", "tkip_beside", "tkip_group_only"})
LEGACY_TONE = "ink-muted"


def legacy_card(p: dict[str, Any]) -> dict[str, Any]:
    aps = p.get("aps")
    rows = p["legacy_ciphers"]["rows"]

    def stat(key: str, label: str) -> list[dict[str, Any]]:
        r = next((x for x in rows if x["key"] == key), None)
        if r is None:
            return []
        return [
            {
                "label": label,
                "value": count(r.get("count")),
                "sub": of_all_sub(r.get("pct"), r.get("count"), aps),
                "display": False,
            }
        ]

    notes = [
        (
            "TKIP and WEP are broken today, without a quantum computer. An access point "
            "offering TKIP beside a stronger cipher keeps the stronger cipher's bucket, but a "
            "client that settles on TKIP is exposed now."
        ),
        "WEP is counted on its own row and is not part of the TKIP rows.",
    ]
    if p.get("beacons") == NOT_PARSED:
        notes.append(
            KISMET_LEGACY_NOTE
            if _is_kismet(p)
            else "This session's beacons were not parsed, so group ciphers are not known and "
            "TKIP is counted from airodump's CSV summary alone."
        )
    return {
        "key": "legacy_ciphers",
        "title": "Legacy ciphers (TKIP and WEP)",
        "denominator": f"Out of all {count(aps)} access points in this session.",
        "context": None,
        "stats": [*stat("tkip_any", "Offer TKIP"), *stat("wep", "Offer WEP")],
        "composite": None,
        "columns": [
            col("Cipher offered", False),
            col("Access points", True),
            col("% of all", True),
            BAR_COLUMN,
        ],
        "rows": [
            make_row(
                r["key"],
                own_label(LEGACY_LABEL, r["key"]),
                [
                    count_cell(r.get("count")),
                    pct_cell(r.get("pct"), r.get("count"), aps),
                ],
                indent=r["key"] in LEGACY_SUB_ROWS,
                bar=row_bar(LEGACY_TONE, r.get("pct"), r.get("count")),
            )
            for r in rows
        ],
        "notes": notes,
        "notParsed": None,
        "scrolls": False,
    }


# --- Card 5: Already broken today ---

CAUSE_LABEL = {
    "open": "Open: no encryption",
    "wep": "WEP",
    "tkip_only": "TKIP only",
    "wpa_no_cipher": "WPA with no cipher advertised (worst case)",
}

WORST_CASE_NOTE = (
    "WPA with no cipher advertised: only encrypted data frames were heard. airodump recorded "
    "WPA, but no beacon advertised a cipher or key establishment. PROWL treats this as the "
    "worst case, broken today. It does not mean TKIP was observed."
)


def broken_card(p: dict[str, Any]) -> dict[str, Any]:
    aps = p.get("aps")
    b = p["broken"]
    total = b.get("total")
    share = pct_text(b.get("pct_of_all"), total, aps)
    if total == 0:
        denominator = "No access point in this session is broken today."
    elif share is None:
        denominator = (
            f"Counted among the {count(total)} access points that are broken without a "
            "quantum computer."
        )
    else:
        denominator = (
            f"Counted among the {count(total)} access points that are broken without a "
            f"quantum computer, which are {share} of the {count(aps)} in this session."
        )
    notes: list[str] = []
    # The note explains an airodump-only cause; Kismet's security record never produces it,
    # so a Kismet session's zero row carries no airodump-worded explanation (twin of
    # posture.ts brokenCard).
    if not _is_kismet(p) and any(r.get("key") == "wpa_no_cipher" for r in b["rows"]):
        notes.append(WORST_CASE_NOTE)
    if p.get("wpa_without_cipher_is_broken") is False:
        notes.append(
            "PROWL is set to count WPA with no advertised cipher as unknown, so those access "
            "points are under Unknown on the first card, not here."
        )
    notes.append(
        "Each access point is counted under one cause, the one the rule decides first, so the "
        "rows add up to the broken total."
    )
    return {
        "key": "broken",
        "title": "Already broken today",
        "denominator": denominator,
        "context": None,
        "stats": [
            {
                "label": "Broken today",
                "value": count(total),
                "sub": of_all_sub(b.get("pct_of_all"), total, aps),
                "display": False,
            }
        ],
        "composite": None,
        "columns": [
            col("Cause", False),
            col("Access points", True),
            col("% of broken", True),
            col("% of all", True),
        ],
        "rows": [
            make_row(
                r["key"],
                own_label(CAUSE_LABEL, r["key"]),
                [
                    count_cell(r.get("count")),
                    pct_cell(r.get("pct_of_subset"), r.get("count"), total),
                    pct_cell(r.get("pct_of_all"), r.get("count"), aps),
                ],
            )
            for r in b["rows"]
        ],
        "notes": notes,
        "notParsed": None,
        "scrolls": False,
    }


# --- Card 6: Vendors among quantum-vulnerable access points ---

VENDOR_TONE = "ink-muted"


def other_vendors_label(m: float) -> str:
    if m == 0:
        return "Other vendors (none)"
    return f"Other vendors ({count(m)} {'manufacturer' if m == 1 else 'manufacturers'})"


def vendors_card(p: dict[str, Any]) -> dict[str, Any]:
    aps = p.get("aps")
    v = p["vendors"]
    total = v.get("total")
    share = pct_text(v.get("pct_of_all"), total, aps)
    if total == 0:
        denominator = "No access point in this session is quantum-vulnerable, so there is no vendor to rank."
    elif share is None:
        denominator = (
            f"Counted among the {count(total)} quantum-vulnerable access points."
        )
    else:
        denominator = (
            f"Counted among the {count(total)} quantum-vulnerable access points, which are "
            f"{share} of the {count(aps)} in this session."
        )

    def vendor_row(key: str, label: str, n: Any, pct: Any) -> dict[str, Any]:
        return make_row(
            key,
            label,
            [count_cell(n), pct_cell(pct, n, total)],
            bar=row_bar(VENDOR_TONE, pct, n),
        )

    other = v["other"]
    unknown = v["unknown_vendor"]
    local = v["locally_administered"]
    return {
        "key": "vendors",
        "title": "Vendors among quantum-vulnerable access points",
        "denominator": denominator,
        "context": None,
        "stats": [],
        "composite": None,
        "columns": [
            col("Vendor", False),
            col("Access points", True),
            col("% of quantum-vulnerable", True),
            BAR_COLUMN,
        ],
        # Manufacturer names are plain data; the exporter escapes them once (D-285).
        "rows": [
            *(
                vendor_row(
                    f"vendor:{i}", n["manufacturer"], n.get("count"), n.get("pct")
                )
                for i, n in enumerate(v["named"])
            ),
            vendor_row(
                "other",
                other_vendors_label(other.get("manufacturers")),
                other.get("count"),
                other.get("pct"),
            ),
            vendor_row(
                "unknown_vendor",
                "Unknown vendor (not in the offline OUI database)",
                unknown.get("count"),
                unknown.get("pct"),
            ),
            vendor_row(
                "locally_administered",
                "Locally administered BSSID — no vendor lookup",
                local.get("count"),
                local.get("pct"),
            ),
        ],
        "notes": [
            (
                "Vendors come from PROWL's offline OUI database. A locally administered BSSID is "
                "usually randomised, so no vendor is looked up for it and it is never counted "
                "under a vendor."
            ),
            (
                "The ranking reflects the access points heard on this drive, not any "
                "manufacturer's product range. Ties are ordered by vendor name."
            ),
        ],
        "notParsed": None,
        "scrolls": False,
    }


# --- Card 7: Management-frame protection ---

PMF_LABEL = {
    "required": "Required",
    "capable": "Capable, not required",
    "absent": "Not offered",
    "malformed": "Required without capable (malformed)",
    "undecoded": "RSN element present, PMF bits not decoded",
    "no_rsn_element": "Unknown: beacon had no RSN element",
    "no_beacon": "Unknown: no beacon parsed for this access point",
}
PMF_KISMET_LABEL = {
    "no_rsn_element": "Unknown: Kismet's SSID record shows no RSN",
    "no_beacon": "Unknown: Kismet kept no advertised SSID record",
}
PMF_NOT_CAPTURED = frozenset({"no_rsn_element", "no_beacon"})

NA_CELL = {
    "kind": "na",
    "visible": "n/a",
    "spoken": "not applicable",
    "title": "not part of the RSN-element denominator",
}


def pmf_card(p: dict[str, Any]) -> dict[str, Any]:
    aps = p.get("aps")
    m = p["pmf"]
    base: dict[str, Any] = {
        "key": "pmf",
        "title": "Management-frame protection (PMF)",
        "context": None,
        "stats": [],
        "composite": None,
        "scrolls": False,
    }
    from_kismet = m.get("source") == "kismet_ssid_record"
    if m.get("state") == NOT_PARSED:
        if from_kismet:
            not_parsed = {"title": KISMET_PMF_NOT_PARSED_TITLE, "text": KISMET_PMF_NOT_PARSED}
        else:
            not_parsed = {
                "title": "PMF not parsed for this session",
                "text": (
                    "This session's beacon frames were not read, so PMF is unknown for "
                    "every access point here, not zero. "
                    # %-formatted: an f-string piece starting " with" trips the SQL head-word trap.
                    + "Run %s with this session's folder to read them."  # noqa: UP031
                    % BACKFILL_COMMAND
                ),
            }
        return {
            **base,
            "denominator": "",
            "columns": [],
            "rows": [],
            "notes": [],
            "notParsed": not_parsed,
        }
    rsn_raw = m.get("rsn")
    rsn = 0 if rsn_raw is None else rsn_raw
    share = pct_text(m.get("rsn_pct_of_all"), rsn_raw, aps)
    tail = "The rest are listed as unknown, never as not offered."
    subject = (
        "whose Kismet SSID record shows RSN" if from_kismet else "whose beacon carried an RSN element"
    )
    if rsn_raw is None:
        denominator = ""
    elif rsn_raw == 0:
        denominator = (
            "No Kismet SSID record in this session showed RSN, so PMF is unknown for every "
            "access point."
            if from_kismet
            else "No beacon in this session carried an RSN element, so PMF is unknown for every "
            "access point."
        )
    elif share is None:
        denominator = (
            f"Counted among the {count(rsn_raw)} access points {subject} in this session. {tail}"
        )
    else:
        denominator = (
            f"Counted among the {count(rsn_raw)} access points {subject} in this session, "
            f"which are {share} of the {count(aps)}. {tail}"
        )
    rows = []
    for r in m["rows"]:
        outside = r["key"] in PMF_NOT_CAPTURED
        rows.append(
            make_row(
                r["key"],
                own_label(PMF_KISMET_LABEL if from_kismet and outside else PMF_LABEL, r["key"]),
                [
                    count_cell(r.get("count")),
                    dict(NA_CELL)
                    if outside
                    else pct_cell(r.get("pct_of_subset"), r.get("count"), rsn),
                    pct_cell(r.get("pct_of_all"), r.get("count"), aps),
                ],
                group=2 if outside else 1,
            )
        )
    return {
        **base,
        "denominator": denominator,
        "columns": [
            col("PMF", False),
            col("Access points", True),
            col("% of RSN networks" if from_kismet else "% of RSN beacons", True),
            col("% of all", True),
        ],
        "rows": rows,
        "notes": [
            KISMET_PMF_BASIS_NOTE
            if from_kismet
            else (
                "PMF (802.11w) is read from the RSN element's capability bits. Open and WEP "
                "beacons carry no RSN element and WPA1-only beacons carry no PMF bits, so those "
                "access points are listed as unknown here rather than counted as not offered."
            ),
            *partial_notes(p),
        ],
        "notParsed": None,
    }


# --- Card 8: By state or territory ---

TRACK_PREFIX_ONE = "State on the GPS track: "
TRACK_PREFIX_MANY = "States on the GPS track: "
NO_TRACK_GLYPH = "⊘"
NO_TRACK_LINE_TEXT = "no GPS track, so no state is attributed"
NO_TRACK_LINE_TITLE = (
    "This session has no GPS track, so PROWL places no network in it and attributes no state. "
    "Every network's State reads not located."
)
TRACK_EMPTY_TITLE = "the server returned no states for this GPS track"
TRACK_ABSENT_TITLE = "the server returned no track state set for this session"
KISMET_NO_TRACK_LINE_TEXT = "no GPS route was ingested, so the line lists no states"
KISMET_NO_TRACK_LINE_TITLE = (
    "No GPS route was ingested for this session, so there is no track to list states for. "
    "Access points Kismet placed natively are still attributed to a state."
)
# Plan 26-12: the geo verdict widens its tolerance by the track cross-check radius (XCK-03,
# supersedes D-571's "no error radius" note); the floor comes from the report_copy twin.
KISMET_STATES_NOTE = (
    "States are decided offline against the Census boundary file bundled with PROWL, from "
    "each access point's native Kismet position and a small tolerance, widened by the access "
    "point's track cross-check radius: how far Kismet's fixes sat from the independent track "
    f"recorder, never less than {CROSSCHECK_FLOOR_M} m. The line above lists the states the "
    "GPS track itself crossed."
)
# FE-CR-01 (24-26): the Kismet states card note when track_states.kind is no_track.
KISMET_STATES_NOTE_NO_ROUTE = (
    "States are decided offline against the Census boundary file bundled with PROWL, from "
    "each access point's native Kismet position and a small tolerance, widened by the "
    f"{CROSSCHECK_FLOOR_M} m floor radius. No GPS route was ingested, so no position was "
    "cross-checked against a track and the line above lists no states."
)
# FE-CR-01 (24-26, defensive): a no_track group row on a Kismet posture.
KISMET_NO_TRACK_ROW_LABEL = "Not attributed: no state was served for these access points"
KISMET_NO_TRACK_ROW_TITLE = (
    "No state was served for these access points. Kismet places an access point at its own "
    "GPS fix, not from a GPS route, so a missing route does not mean it was not placed. Every "
    "access point is still counted on the other cards."
)
OUTSIDE_US = "outside US"


def _track_title(ts: dict[str, Any], any_near: bool) -> str:
    fixes = ts.get("fixes")
    tol = ts.get("tolerance_m")
    frm = (
        "from the track fixes "
        if fixes is None
        else f"from {count(fixes)} track fixes "
    )
    # Head-word trap: a piece starting "with" after whitespace is flagged by
    # codescan.sql_literals, so the clause is built by %-formatting.
    tolerance = "" if tol is None else "%swith a %s m tolerance" % (" ", count(tol))  # noqa: UP031
    reach = "passed through or came near" if any_near else "passed through"
    return (
        f"Every US state or territory the GPS track {reach}, in order of first entry, "
        f"{frm}checked offline against the bundled Census boundary file{tolerance}. Each "
        "network's own State column comes from its position, not from this line."
    )


def _near_title(ts: dict[str, Any]) -> str:
    tol = ts.get("tolerance_m")
    within = "the boundary file's tolerance" if tol is None else f"{count(tol)} m"
    nf = ts.get("near_boundary_fixes")
    fixes = (
        ""
        if nf is None
        else f" {count(nf)} track fixes were within the tolerance of a boundary."
    )
    return (
        f"(near boundary) marks a state the track came within {within} of without any track "
        f"fix inside it.{fixes}"
    )


def _outside_title(ts: dict[str, Any]) -> str:
    of = ts.get("outside_fixes")
    fixes = "track fixes" if of is None else f"{count(of)} track fixes"
    tol = ts.get("tolerance_m")
    tolerance = "the boundary file's tolerance" if tol is None else f"{count(tol)} m"
    return (
        f"outside US marks {fixes} on no US state or territory's land in the boundary file "
        f"and more than {tolerance} from any of it. That file follows the shoreline, so open "
        "water such as a ferry crossing can read outside US; a fix off the shore but within "
        f"{tolerance} of land counts as near boundary instead."
    )


def track_states_line(
    ts: dict[str, Any] | None, collector_kind: str | None = None
) -> dict[str, Any]:
    """The geo.ts trackStatesLine, as card 8's context line."""
    if ts is None:
        return {
            "kind": "absent",
            "glyph": None,
            "prefix": TRACK_PREFIX_MANY,
            "entries": [],
            "title": TRACK_ABSENT_TITLE,
        }
    kind = ts.get("kind")
    if kind == "no_track":
        return {
            "kind": "no_track",
            "glyph": NO_TRACK_GLYPH,
            "prefix": KISMET_NO_TRACK_LINE_TEXT
            if collector_kind == "kismet"
            else NO_TRACK_LINE_TEXT,
            "entries": [],
            "title": KISMET_NO_TRACK_LINE_TITLE
            if collector_kind == "kismet"
            else NO_TRACK_LINE_TITLE,
        }
    if kind == "states":
        raw = ts.get("entries") or []
        if len(raw) == 0:
            return {
                "kind": "empty",
                "glyph": None,
                "prefix": TRACK_PREFIX_MANY,
                "entries": [],
                "title": TRACK_EMPTY_TITLE,
            }
        entries = []
        for e in raw:
            if e.get("outside"):
                entries.append(
                    {"code": None, "text": OUTSIDE_US, "near": False, "outside": True}
                )
                continue
            name = e.get("name") or e.get("code") or ""
            if e.get("near_boundary"):
                entries.append(
                    {
                        "code": e.get("code"),
                        "text": f"{name} (near boundary)",
                        "near": True,
                        "outside": False,
                    }
                )
            else:
                entries.append(
                    {
                        "code": e.get("code"),
                        "text": name,
                        "near": False,
                        "outside": False,
                    }
                )
        any_near = any(e["near"] for e in entries)
        title = _track_title(ts, any_near)
        if any_near:
            title += f" {_near_title(ts)}"
        if any(e["outside"] for e in entries):
            title += f" {_outside_title(ts)}"
        return {
            "kind": "states",
            "glyph": None,
            "prefix": TRACK_PREFIX_ONE if len(entries) == 1 else TRACK_PREFIX_MANY,
            "entries": entries,
            "title": title,
        }
    return {
        "kind": "other",
        "glyph": None,
        "prefix": TRACK_PREFIX_MANY,
        "entries": [{"code": None, "text": kind, "near": False, "outside": False}],
        "title": f"track_states: {kind}",
    }


PQC_BUCKET_ORDER = (
    "broken_today",
    "quantum_vulnerable",
    "quantum_weakened",
    "pqc_safe",
    "unknown",
)

STATE_GROUP_LABEL = {
    "uncertain": "Uncertain — no single state claimed",
    "outside_us": "Outside US",
    "ambiguous": "Position error ambiguous — not attributed",
    "never_sighted": "Not located: no access-point sighting",
    "not_placed": "Not located: sighted, not placed on the GPS track",
    "no_track": "Not located: this session has no GPS track",
}

STATE_GROUP_TITLE = {
    "uncertain": (
        "The position's error radius reaches more than one state, territory or non-US area, so "
        "no single one is claimed."
    ),
    "outside_us": (
        "The position is not on the land of any US state or territory in the bundled Census "
        "boundary file, and none is within its error radius; open water can read outside US."
    ),
    "ambiguous": (
        "These access points have an interpolated position whose error radius cannot be derived "
        "unambiguously, so PROWL claims no state for them rather than guess."
    ),
    "never_sighted": (
        "No access-point sighting in this session, so there is no position to attribute."
    ),
    "not_placed": (
        "Sighted in this session, but no sighting could be placed on the GPS track, so there is "
        "no position to attribute."
    ),
    "no_track": (
        "This session has no GPS track, so PROWL places no access point in it and attributes no "
        "state. Every access point is still counted on the other cards."
    ),
}

STATE_ROW = "state"


def states_card(p: dict[str, Any]) -> dict[str, Any]:
    aps = p.get("aps")
    states = p["states"]
    rows = []
    for i, r in enumerate(states["rows"]):
        served = r.get("buckets") or []
        bucket_cells = []
        for b in PQC_BUCKET_ORDER:
            hit = next((x for x in served if x.get("bucket") == b), None)
            bucket_cells.append(count_cell(None if hit is None else hit.get("count")))
        cells = [
            count_cell(r.get("count")),
            pct_cell(r.get("pct"), r.get("count"), aps),
            *bucket_cells,
        ]
        if r["key"] == STATE_ROW:
            name, code = r.get("name"), r.get("code")
            if name is not None and code is not None:
                label = f"{name} ({code})"
            else:
                label = name if name is not None else (code if code is not None else "")
            rows.append(
                make_row(f"state:{code if code is not None else i}", label, cells)
            )
        else:
            kismet_not_placed = _is_kismet(p) and r["key"] == "not_placed"
            # FE-CR-01: a Kismet AP is placed at its own fix, so a stray no_track row never
            # reads the airodump "places no access point" sentence.
            kismet_no_track = _is_kismet(p) and r["key"] == "no_track"
            rows.append(
                make_row(
                    r["key"],
                    KISMET_NOT_PLACED_LABEL
                    if kismet_not_placed
                    else KISMET_NO_TRACK_ROW_LABEL
                    if kismet_no_track
                    else own_label(STATE_GROUP_LABEL, r["key"]),
                    cells,
                    group=2,
                    title=KISMET_NOT_PLACED_TITLE
                    if kismet_not_placed
                    else KISMET_NO_TRACK_ROW_TITLE
                    if kismet_no_track
                    else STATE_GROUP_TITLE.get(r["key"]),
                )
            )
    return {
        "key": "states",
        "title": "By state or territory",
        "denominator": (
            f"Every one of the {count(aps)} access points in this session, by where its "
            "position falls (Kismet's strongest-signal fix; its accuracy is unknown). An "
            "access point without a position is counted on its own row, never placed in the "
            "nearest state."
            if _is_kismet(p)
            else f"Every one of the {count(aps)} access points in this session, by where its "
            "estimated position falls. An access point without a position is counted on its own "
            "row, never placed in the nearest state."
        ),
        "context": track_states_line(states.get("track_states"), p.get("collector_kind")),
        "stats": [],
        "composite": None,
        "columns": [
            col("Attribution", False),
            col("Access points", True),
            col("% of all", True),
            *(col(PQC_LABEL[b], True) for b in PQC_BUCKET_ORDER),
        ],
        "rows": rows,
        "notes": [
            (
                KISMET_STATES_NOTE_NO_ROUTE
                if (states.get("track_states") or {}).get("kind") == "no_track"
                else KISMET_STATES_NOTE
            )
            if _is_kismet(p)
            else (
                "States are decided offline against the Census boundary file bundled with PROWL, "
                "from each access point's estimated position and its error radius. The line "
                "above lists the states the GPS track itself crossed."
            )
        ],
        "notParsed": None,
        "scrolls": True,
    }


# --- The captured card ---


def _counted(n: float, one: str, many: str) -> str:
    return f"{count(n)} {one if n == 1 else many}"


FRAME_ROWS = (
    ("eapol_key", "EAPOL-Key (WPA key exchange)"),
    ("eapol_other", "Other EAPOL (802.1X EAP)"),
    ("sae_commit", "SAE Commit"),
    ("sae_confirm", "SAE Confirm"),
)


def _pos(n: Any) -> bool:
    return n is not None and n > 0


def captured_card(p: dict[str, Any]) -> dict[str, Any]:
    c = p["captured"]
    base: dict[str, Any] = {
        "key": "captured",
        "title": "Frames in this capture",
        "denominator": (
            "Counted in frames heard, and in the BSSIDs those frames involve, not in access "
            "points. No share of the access points above is given, because a frame count is not "
            "an exposure figure."
        ),
        "context": None,
        "composite": None,
        "scrolls": False,
    }
    if c.get("state") == NOT_PARSED:
        if _is_kismet(p):
            not_parsed = {
                "title": not_captured_text("kismet"),
                "lead": not_captured_text("kismet"),
                "text": KISMET_CAPTURED_NA,
            }
        else:
            not_parsed = {
                "title": "capture frames not parsed for this session",
                "text": (
                    "This session's capture file was not read for key-exchange frames, so "
                    "nothing is counted here, not even zero. "
                    # %-formatted: an f-string piece starting " with" trips the SQL head-word trap.
                    + "Run %s with this session's folder to read them."  # noqa: UP031
                    % BACKFILL_COMMAND
                ),
            }
        return {
            **base,
            "stats": [],
            "columns": [],
            "rows": [],
            "notes": [],
            "notParsed": not_parsed,
        }
    key = c["eapol_key"].get("frames")
    commit = c["sae_commit"].get("frames")
    confirm = c["sae_confirm"].get("frames")
    other = c["eapol_other"].get("frames")
    notes: list[str] = []
    if key == 0 and p.get("unread_caps") is True:
        notes.append(
            "No EAPOL-Key frames were counted in the capture files that were read."
        )
    elif key == 0:
        notes.append(
            "No EAPOL-Key frames were captured, so this capture holds no WPA2 4-way-handshake "
            "material."
        )
    elif _pos(key):
        bssids = c["eapol_key"].get("bssids")
        involving = (
            ""
            if bssids is None
            else f" involving {_counted(bssids, 'BSSID', 'BSSIDs')}"
        )
        notes.append(
            f"The capture holds {_counted(key, 'EAPOL-Key frame', 'EAPOL-Key frames')}{involving}. "
            "PROWL counts these frames one by one and does not reassemble them, so this is not a "
            "count of finished key exchanges."
        )
    if _pos(commit) and confirm == 0:
        notes.append(
            "SAE Commit without Confirm: the capture holds "
            f"{_counted(commit, 'SAE Commit frame', 'SAE Commit frames')} and no SAE Confirm frame."
        )
    if _pos(confirm):
        pron = "it" if confirm == 1 else "them"
        notes.append(
            f"The capture holds {_counted(confirm, 'SAE Confirm frame', 'SAE Confirm frames')}. "
            # %-formatted: an f-string piece starting " with" trips the SQL head-word trap.
            + "PROWL counts %s and does not pair %s with Commit frames." % (pron, pron)  # noqa: UP031
        )
    if _pos(other):
        notes.append(
            "Other EAPOL frames are 802.1X EAP authentication traffic, not WPA key exchange."
        )
    notes.extend(partial_notes(p))
    return {
        **base,
        "stats": [
            {
                "label": "EAPOL-Key frames",
                "value": count_cell(key)["visible"],
                "sub": None,
                "display": False,
            }
        ],
        "columns": [col("Frame type", False), col("Frames", True), col("BSSIDs", True)],
        "rows": [
            make_row(
                k,
                label,
                [count_cell(c[k].get("frames")), count_cell(c[k].get("bssids"))],
            )
            for k, label in FRAME_ROWS
        ],
        "notes": notes,
        "notParsed": None,
    }


PY_CARD_BUILDERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "buckets": buckets_card,
    "key_establishment": key_establishment_card,
    "downgrade": downgrade_card,
    "legacy_ciphers": legacy_card,
    "broken": broken_card,
    "vendors": vendors_card,
    "pmf": pmf_card,
    "states": states_card,
}


def card_copy(key: str, p: dict[str, Any]) -> dict[str, Any] | None:
    """One exposure card for a served card_order key, or None for a key not known here.

    Own-key dict dispatch: a wire key such as ``__proto__`` is never an attribute (T-10.2-29).
    The captured block is not an exposure card (D-188); callers use ``captured_card``.
    """
    if not isinstance(key, str):
        return None
    builder = PY_CARD_BUILDERS.get(key)
    return None if builder is None else builder(p)
