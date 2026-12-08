"""PROWL post-quantum posture: pure counting over per-AP verdicts (Phase 07.4, PQC-04 / PQC-05).

This module turns one session's per-AP verdicts into the posture page's eight exposure
card blocks and its separate captured-ciphertext block. It COUNTS verdicts and never
decides one (D-192): every bucket, cause, AKM, pairwise cipher and broken path it counts
comes from the ``pqc.classify`` verdict dict or the stored ``beacon_ie`` projection, and
the public-key family split is ``pqc.akm_family`` and the SAE-advertising split is
``pqc.sae_family``, both owned by the rule module. There is no
second classification here.

Properties shared with ``backend/pqc.py``: it opens no database and runs no SQL (the
reads live in ``backend/queries.py``), imports nothing from ``engine/`` (D-37) and stores
nothing. Every percentage comes from the caller's ``pct`` function, which production
binds to ``queries._posture_pct`` (``queries._pct``'s rounding, and None for a 0
denominator, D-204), so one quantity has one rendering (D-193). The captured
block is denominator-free by construction: it carries frame and BSSID counts and no AP
figure at all (D-188, PQC-05).

Per-AP input (a plain dict): ``verdict`` (a ``pqc.classify`` result), ``ie`` (the
``queries._ie_dict`` mapping, or None when no ``beacon_ie`` row exists), ``manufacturer``
(str or None), ``locally_admin`` (0 / 1) and ``is_self`` (0 / 1). The results carry
counts, vendor label strings and state codes only; no BSSID is ever echoed.
"""

import collections

from backend import geo, pqc

# D-186: the eight exposure cards, in page order (the captured block is separate, D-188).
CARD_ORDER = (
    "buckets",
    "key_establishment",
    "downgrade",
    "legacy_ciphers",
    "broken",
    "vendors",
    "pmf",
    "states",
)

# D-194: whether a session's beacon side tables were parsed for it.
PARSE_STATES = ("parsed", "not_parsed")

# D-187.2: the key-establishment axis. Under the 07.2 rule it is a 1:1 relabel of the
# buckets; _AXIS_BUCKET pairs each row with its bucket by index, never by retyped string.
AXIS_ROWS = (
    "public_key",
    "symmetric_only",
    "post_quantum",
    "already_broken",
    "not_established",
)
_AXIS_BUCKET = {
    "public_key": pqc.PQC_BUCKETS[1],
    "symmetric_only": pqc.PQC_BUCKETS[2],
    "post_quantum": pqc.PQC_BUCKETS[3],
    "already_broken": pqc.PQC_BUCKETS[0],
    "not_established": pqc.PQC_BUCKETS[4],
}

# D-187.4: legacy cipher presence. The sub-rows are facts, not a partition of tkip_any.
LEGACY_ROWS = ("tkip_any", "tkip_only", "tkip_beside", "tkip_group_only", "wep")

# D-187.7: the PMF rows. The first five are over APs whose beacon carried an RSN element;
# the last two are "not captured" rows, never "absent" (RESEARCH Pitfall 8).
PMF_ROWS = (
    "required",
    "capable",
    "absent",
    "malformed",
    "undecoded",
    "no_rsn_element",
    "no_beacon",
)
PMF_NOT_CAPTURED = ("no_rsn_element", "no_beacon")
# D-610: which collector record the PMF figures come from.
PMF_SOURCES = ("beacon", "kismet_ssid_record")

# D-191 / D-200: the state card's group rows (always present, in this order) after the
# attributed states; a trackless session has the single no_track row instead.
STATE_GROUP_ROWS = ("uncertain", "outside_us", "ambiguous", "never_sighted", "not_placed")
STATE_ROW_KEYS = ("state",) + STATE_GROUP_ROWS + ("no_track",)

# D-188: the captured-ciphertext frame classes (handshake_count's four columns, in order).
FRAME_CLASSES = ("eapol_key", "eapol_other", "sae_commit", "sae_confirm")

# D-190: named vendors shown before the rest are aggregated as "other".
VENDOR_TOP_N = 10

# D-200: the marker a caller passes for an AP whose interpolation radius is ambiguous
# (AmbiguousEstimateError). Counted in its own row; no state is claimed for it.
AMBIGUOUS = object()

# D-193 / RESEARCH Pattern 3: the one rounding rule, stated accurately.
ROUNDING = (
    "Each percentage is 100 x count / denominator rounded to one decimal place by "
    "Python's round (ties go to the even digit of the binary value); a denominator of 0 "
    "gives no percentage (null), never 0.0."
)


def _buckets(aps):
    return collections.Counter(ap["verdict"]["bucket"] for ap in aps)


def bucket_card(aps, *, pct):
    """Card 1: all five ``pqc.PQC_BUCKETS`` rows in order, zeros included, over ALL APs.

    ``unknown`` is a row, never dropped (D-186, D-187.1).
    """
    n = len(aps)
    counts = _buckets(aps)
    return [
        {"bucket": b, "count": counts[b], "pct": pct(counts[b], n)} for b in pqc.PQC_BUCKETS
    ]


def axis_card(aps, *, pct):
    """Card 2: the key-establishment axis and its public-key family split, over ALL APs.

    The rows relabel the buckets (D-187.2); the families split the public-key row by
    ``pqc.akm_family``, one family per AP, so they sum to the public-key count.
    """
    n = len(aps)
    counts = _buckets(aps)
    families = collections.Counter(pqc.akm_family(ap["verdict"]) for ap in aps)
    return {
        "rows": [
            {"key": key, "count": counts[_AXIS_BUCKET[key]], "pct": pct(counts[_AXIS_BUCKET[key]], n)}
            for key in AXIS_ROWS
        ],
        "families": [
            {"key": f, "count": families[f], "pct": pct(families[f], n)} for f in pqc.AKM_FAMILIES
        ],
    }


def downgrade_card(aps, *, pct):
    """Card 3: SAE + PSK transition among SAE-advertising APs, and of all APs (D-187.3).

    The subset is EVERY AP that advertises SAE, whatever its bucket (D-205): its family
    is ``pqc.sae_family``, ``sae_transition`` or ``sae_only``, read from the verdict's
    AKM names. An SAE + PSK AP whose only pairwise cipher is TKIP is broken today, and it
    is still a transition network whose PSK path is the downgrade (D-146).
    """
    n = len(aps)
    families = collections.Counter(pqc.sae_family(ap["verdict"]) for ap in aps)
    keys = ("sae_transition", "sae_only")
    sae = sum(families[k] for k in keys)
    return {
        "sae": sae,
        "sae_pct_of_all": pct(sae, n),
        "rows": [
            {
                "key": k,
                "count": families[k],
                "pct_of_subset": pct(families[k], sae),
                "pct_of_all": pct(families[k], n),
            }
            for k in keys
        ],
    }


# Card 4: the TKIP and WEP selectors, DERIVED from the rule's cipher table (never retyped).
_TKIP_SELECTORS = frozenset(s for s, (name, _, _) in pqc.CIPHER_SUITES.items() if name == "TKIP")
_WEP_SELECTORS = frozenset(
    s for s, (name, _, _) in pqc.CIPHER_SUITES.items() if name.startswith("WEP")
)


def _group_selectors(ap):
    """The beacon IE's group ciphers, only when the beacon decided the verdict."""
    ie = ap["ie"]
    if ap["verdict"]["source"] != "beacon_ie" or ie is None:
        return set()
    return {ie[k] for k in ("rsn_group", "wpa1_group") if ie.get(k) is not None}


def legacy_card(aps, *, pct):
    """Card 4: TKIP and WEP presence, over ALL APs (D-187.4).

    Every fact derives from the verdict (its deciding pairwise ciphers, cause,
    ``legacy_ciphers`` and ``broken_paths``) plus the beacon IE's group cipher when the
    beacon decided; there is no second TKIP rule (RESEARCH anti-pattern). ``tkip_any`` is
    pairwise TKIP or group TKIP; ``tkip_only`` is TKIP pairwise with no non-broken
    pairwise cipher beside it (a ``tkip`` broken path and no ``legacy_ciphers``),
    whatever the cause, so a WEP + TKIP or open + TKIP AP is counted (IN-01);
    ``tkip_beside`` is TKIP offered beside a non-broken cipher; ``tkip_group_only`` is a
    TKIP group cipher with no TKIP pairwise. The sub-rows are not claimed to sum to
    ``tkip_any``.
    """
    n = len(aps)
    counts = collections.Counter()
    for ap in aps:
        v = ap["verdict"]
        names = [p["name"] for p in v["pairwise"] if p["name"] is not None]
        groups = _group_selectors(ap)
        pairwise = "TKIP" in names
        group = bool(groups & _TKIP_SELECTORS)
        counts["tkip_any"] += pairwise or group
        # IN-01: a cipher fact, not the cause. The cause precedence (open, wep, tkip)
        # would hide an AP offering only WEP + TKIP, or TKIP on an open path.
        counts["tkip_only"] += (
            "tkip" in v["broken_paths"]
            and not v["legacy_ciphers"]
            and v["bucket"] == "broken_today"
        )
        counts["tkip_beside"] += "TKIP" in v["legacy_ciphers"]
        counts["tkip_group_only"] += group and not pairwise
        counts["wep"] += (
            "wep" in v["broken_paths"]
            or any(name.startswith("WEP") for name in names)
            or bool(groups & _WEP_SELECTORS)
        )
    return {"rows": [{"key": k, "count": counts[k], "pct": pct(counts[k], n)} for k in LEGACY_ROWS]}


def broken_card(aps, *, pct):
    """Card 5: the already-broken baseline by cause, of the broken subset and of all APs.

    ``pqc.PQC_CAUSES[:4]`` are exactly the causes a ``broken_today`` verdict carries
    (open / wep / tkip_only from the broken paths, plus wpa_no_cipher). The
    ``wpa_no_cipher`` row exists only while ``pqc.WPA_WITHOUT_CIPHER_IS_BROKEN`` is true,
    read HERE at call time, never bound at import, so the operator's flip needs no edit.
    """
    n = len(aps)
    broken = [ap["verdict"] for ap in aps if ap["verdict"]["bucket"] == "broken_today"]
    total = len(broken)
    causes = collections.Counter(v["cause"] for v in broken)
    keys = [
        c
        for c in pqc.PQC_CAUSES[:4]
        if c != "wpa_no_cipher" or pqc.WPA_WITHOUT_CIPHER_IS_BROKEN
    ]
    return {
        "total": total,
        "pct_of_all": pct(total, n),
        "rows": [
            {
                "key": c,
                "count": causes[c],
                "pct_of_subset": pct(causes[c], total),
                "pct_of_all": pct(causes[c], n),
            }
            for c in keys
        ],
    }


def vendor_card(aps, *, pct):
    """Card 6: vendors of the quantum_vulnerable APs; every pct over that total (D-190).

    Spec section 11: no vendor lookup on a randomized MAC. The engine stores a LABEL in
    ``manufacturer`` for a locally administered BSSID (RESEARCH Pitfall 1), so
    ``locally_admin`` is tested FIRST and that label is never ranked as a vendor. Then a
    NULL manufacturer is the unknown-vendor row (not in the offline OUI database), then
    named vendors, ranked by (-count, name) in code-point order, matching SQLite BINARY
    (Pitfall 11). The top ``VENDOR_TOP_N`` are named; the rest aggregate as ``other``.
    """
    n = len(aps)
    laa = unknown = 0
    named = collections.Counter()
    for ap in aps:
        if ap["verdict"]["bucket"] != "quantum_vulnerable":
            continue
        if ap["locally_admin"]:
            laa += 1
        elif ap["manufacturer"] is None:
            unknown += 1
        else:
            named[ap["manufacturer"]] += 1
    total = laa + unknown + sum(named.values())
    ranked = sorted(named.items(), key=lambda kv: (-kv[1], kv[0]))
    top, rest = ranked[:VENDOR_TOP_N], ranked[VENDOR_TOP_N:]
    other = sum(c for _, c in rest)
    return {
        "total": total,
        "pct_of_all": pct(total, n),
        "named": [{"manufacturer": m, "count": c, "pct": pct(c, total)} for m, c in top],
        "other": {"count": other, "manufacturers": len(rest), "pct": pct(other, total)},
        "unknown_vendor": {"count": unknown, "pct": pct(unknown, total)},
        "locally_administered": {"count": laa, "pct": pct(laa, total)},
    }


def _pmf_row(entry):
    """One AP's PMF row key; ``entry`` is (ie_kind, rsn_mfpc, rsn_mfpr) or None."""
    if entry is None:
        return "no_beacon"
    ie_kind, mfpc, mfpr = entry
    # Pitfall 8: decode_wpa1 never sets the PMF bits, so WPA1-only is "no RSN element".
    if ie_kind not in ("rsn", "both"):
        return "no_rsn_element"
    if mfpc is None or mfpr is None:
        return "undecoded"
    if mfpr and mfpc:
        return "required"
    if mfpc:
        return "capable"
    if mfpr:
        return "malformed"
    return "absent"


def pmf_card(state, pmf_inputs, n, *, pct, source=PMF_SOURCES[0]):
    """Card 7: management-frame protection over APs whose beacon carried an RSN element.

    ``pmf_inputs`` holds one entry per AP: (ie_kind, rsn_mfpc, rsn_mfpr), or None when the
    AP has no ``beacon_ie`` row. The five RSN rows count over that subset; an AP whose
    beacon had no RSN element and an AP with no beacon at all are "not captured" rows,
    never "absent" (D-187.7, RESEARCH Pitfall 8), with no subset percentage. A session
    whose beacons were not parsed has every figure None, present and null, never 0
    (D-194, D-55). ``source`` names the record the figures come from (``PMF_SOURCES``).
    """
    if source not in PMF_SOURCES:
        raise ValueError("unknown PMF source")
    if state == "not_parsed":
        return {
            "state": state,
            "source": source,
            "rsn": None,
            "rsn_pct_of_all": None,
            "rows": [
                {"key": k, "count": None, "pct_of_subset": None, "pct_of_all": None}
                for k in PMF_ROWS
            ],
        }
    counts = collections.Counter(_pmf_row(entry) for entry in pmf_inputs)
    rsn = sum(counts[k] for k in PMF_ROWS if k not in PMF_NOT_CAPTURED)
    return {
        "state": state,
        "source": source,
        "rsn": rsn,
        "rsn_pct_of_all": pct(rsn, n),
        "rows": [
            {
                "key": k,
                "count": counts[k],
                "pct_of_subset": None if k in PMF_NOT_CAPTURED else pct(counts[k], rsn),
                "pct_of_all": pct(counts[k], n),
            }
            for k in PMF_ROWS
        ],
    }


def _state_row(key, code, name, buckets, n, pct):
    count = sum(buckets.values())
    return {
        "key": key,
        "code": code,
        "name": name,
        "count": count,
        "pct": pct(count, n),
        "buckets": [{"bucket": b, "count": buckets[b]} for b in pqc.PQC_BUCKETS],
    }


def state_card(track_states, geo_rows, n, *, pct, native=False):
    """Card 8: state attribution with each row's bucket split, over ALL APs (D-191).

    ``geo_rows`` holds one (geo verdict or ``AMBIGUOUS``, bucket) per AP. A trackless
    session (``track_states["kind"] == "no_track"``) has one ``no_track`` row holding every
    AP. Otherwise attributed states come first, ordered (-count, code), then the
    ``STATE_GROUP_ROWS`` in order, always present, zeros included. An ``AMBIGUOUS`` marker
    (the AP's interpolation radius was ambiguous) is counted in its own row and never
    claims a state (D-200). An unknown verdict with cause ``no_track`` inside a tracked
    session cannot come from the attribution rule, so it raises rather than being folded
    into another row. ``track_states`` is passed through untouched.

    native=True (a Kismet session, FE-CR-01): positions come from Kismet's own GPS fix,
    not the route, so a missing route never collapses the card; track_states still
    passes through and the context line words it.
    """
    if not native and isinstance(track_states, dict) and track_states.get("kind") == "no_track":
        buckets = collections.Counter(bucket for _, bucket in geo_rows)
        return {
            "track_states": track_states,
            "rows": [_state_row("no_track", None, None, buckets, n, pct)],
        }
    states = collections.defaultdict(collections.Counter)
    groups = {k: collections.Counter() for k in STATE_GROUP_ROWS}
    for verdict, bucket in geo_rows:
        if verdict is AMBIGUOUS:
            groups["ambiguous"][bucket] += 1
            continue
        kind = verdict["kind"]
        if kind == "state":
            states[(verdict["code"], verdict["name"])][bucket] += 1
        elif kind in ("uncertain", "outside_us"):
            groups[kind][bucket] += 1
        elif kind == "unknown" and verdict["cause"] in ("never_sighted", "not_placed"):
            groups[verdict["cause"]][bucket] += 1
        else:
            raise ValueError(
                f"geo verdict kind {kind!r} cause {verdict.get('cause')!r} has no row in a "
                f"tracked session; expected kinds {geo.GEO_KINDS}"
            )
    ranked = sorted(states.items(), key=lambda kv: (-sum(kv[1].values()), kv[0][0]))
    rows = [_state_row("state", code, name, b, n, pct) for (code, name), b in ranked]
    rows += [_state_row(k, None, None, groups[k], n, pct) for k in STATE_GROUP_ROWS]
    return {"track_states": track_states, "rows": rows}


def captured_card(state, handshake_rows):
    """Card 9 (separate): captured frames per class and the BSSIDs they touch (D-188).

    ``handshake_rows`` holds one (eapol_key, eapol_other, sae_commit, sae_confirm) frame
    count tuple per stored BSSID row. PROWL counts frames; it never reassembles a
    handshake, so nothing here claims one was captured (D-188, operator confirmation). No
    AP denominator exists in this block by construction: it has the state and one
    {frames, bssids} object per ``FRAME_CLASSES`` entry and nothing else (PQC-05). A
    session whose capture was not parsed has every figure None, never 0 (D-194).
    """
    if state == "not_parsed":
        return {"state": state, **{c: {"frames": None, "bssids": None} for c in FRAME_CLASSES}}
    block = {"state": state}
    for i, cls in enumerate(FRAME_CLASSES):
        column = [row[i] for row in handshake_rows]
        block[cls] = {"frames": sum(column), "bssids": sum(1 for x in column if x > 0)}
    return block
