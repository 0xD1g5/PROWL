"""D-55 pinned: the response schema never turns "unknown" into a number.

The decision under test is `backend/schemas.py`'s reason for existing. Interpolation
figures are ALWAYS PRESENT in a serialised response and carry JSON ``null`` -- never
``0`` -- when interpolation did not run, with a boolean ``interpolated`` beside them
saying whether it ran. A reader who cannot tell "the pass ran and estimated nothing"
from "the pass never ran" has been told something false about what the system knows,
and this project treats that as the one fatal failure.

**Why presence and nullness are asserted SEPARATELY, three claims per key.** An
``is None`` check alone passes on a schema that dropped the field entirely --
``payload.get("gaps") is None`` is True for an absent key and for a null one alike,
and "absent" is precisely the CLI behaviour D-55 diverges from. So every key is
checked to be IN the serialised dict, then checked to be ``None``, then checked not to
equal ``0``. The third looks redundant next to the second and is not: it is the claim
that survives a future field whose default changes from ``None`` to ``0``, which is
the mutation this file was measured against.

**Why the block partition is a two-directional EQUALITY and never a subset.** A subset
assertion in ``02-12`` left ten of nineteen keys unguarded: a regression that zeroed
only the unlisted ten passed outright. Here both directions are asserted, and the
reference is not a literal key list at all -- it is ``cli.split_scopes`` applied to the
engine's OWN returns for the ref-drive fixture, so a new engine key cannot land in the
wrong block and go unnoticed.

**Why the ``exclude_none`` prohibition is an AST criterion and not a grep.** The
prohibition has to be EXPLAINED where it is enforced, and `backend/schemas.py`'s module
docstring names ``exclude_none`` several times. A substring scan would be turned red by
the explanation while the setting itself sat two lines below -- the measured ``IN-03``
failure mode, which four of six Phase 02 plans hit a cousin of, and which this plan hit
again in Task 1 (`Optional` occurring only in the prose that forbade it).

**No capture-derived value is named here.** The only fixture-derived things this file
touches are key NAMES and the ``interpolated`` boolean; not one count, coordinate,
BSSID or ESSID is written down.
"""

import ast
import re

import codescan
import pytest
from pydantic import ValidationError
from test_geo_rule import (
    AA_IN,
    FAR,
    inside_aa_from_shared,
    inside_aa_from_south,
    synthetic_fc,
)

import cli
import prowl_beacons
from backend import geo, posture, pqc, schemas

#: The two settings that would delete D-55's explicit nulls at serialization time.
#:
#: FastAPI's ``response_model_exclude_none`` default is ``False``
#: (``fastapi/routing.py:386``) and pydantic's ``model_dump(exclude_none=...)`` default
#: is ``False`` too, so the correct action is to never set either. Both spellings are
#: banned because they are the same deletion reached from the route side and from the
#: model side.
EXCLUDE_NONE_SETTINGS = frozenset({"exclude_none", "response_model_exclude_none"})

#: Every interpolation figure, i.e. the block minus its flag.
#:
#: DERIVED from the model rather than restated: a field added to
#: ``InterpolationBlock`` without a ``None`` default must be caught by these tests, and
#: a hand-written list would simply not mention it.
INTERPOLATION_FIGURES = tuple(
    name for name in schemas.InterpolationBlock.model_fields if name != "interpolated"
)

THRESHOLDS = {"max_gap": 120.0, "max_implied_mph": 90.0, "straight": 1.6}
# Phase 13: the ref-drive served figures (a plumbing value here; the real ones are pinned elsewhere).
SERVED = {"aps": 3705, "placeholder_aps": 1, "placeholder_stations": 23}


# --- the D-55 core: null, never zero, and never merely absent -----------------


def test_a_never_ran_payload_carries_every_interpolation_key_as_an_explicit_null():
    """Three separate claims per key: present, ``None``, and not ``0``.

    The three fail independently and each names a different regression. PRESENT fails
    if the schema drops the field and reverts to the CLI's absent-keys contract, which
    an ``is None`` check would never notice. ``None`` fails if a value is invented.
    NOT ``0`` fails if a default changes from ``None`` to ``0`` -- the measured
    mutation (a) below -- which is the exact shape of "the map lying about what it
    knows".
    """
    assert INTERPOLATION_FIGURES, (
        "InterpolationBlock exposed no figure at all, so every assertion below is"
        " vacuous. The block must carry the interpolate_positions keys."
    )

    payload = schemas.InterpolationBlock(interpolated=False).model_dump(mode="json")

    for name in INTERPOLATION_FIGURES:
        assert name in payload, (
            f"{name!r} is ABSENT from a serialised never-ran interpolation block."
            " D-55 requires present-and-null, not absent: absent is the CLI's"
            " contract (02-02-SUMMARY.md's first trap) and an `is None` check would"
            f" pass on this. Got keys: {sorted(payload)}"
        )
        assert payload[name] is None, (
            f"{name!r} serialised as {payload[name]!r} on a run where interpolation"
            " never happened. Nothing was measured, so the only honest value is null."
        )
        assert payload[name] != 0, (
            f"{name!r} serialised as 0 on a run where interpolation never happened."
            " 0 is a positive claim -- that the pass RAN and found nothing -- and it"
            " is indistinguishable from a real zero. D-55 rejects it on core-value"
            " grounds."
        )


def test_no_interpolation_figure_declares_a_non_null_default():
    """The "not 0" claim as its OWN arm, because in the payload it is unreachable.

    MEASURED FALSIFICATION, plan 03-09 mutation (a). Changing ``gaps``' default from
    ``None`` to ``0`` was predicted to be reported by the ``!= 0`` claim in
    ``test_a_never_ran_payload_carries_every_interpolation_key_as_an_explicit_null``.
    It was not. The ``is None`` claim on the same key fires FIRST and pytest stops the
    test there, so the message read ``assert 0 is None`` and the ``!= 0`` claim never
    ran. Worse, the two claims are not independent at all over a serialised payload: a
    value that is ``0`` necessarily fails ``is None``, so ``!= 0`` can never be the
    assertion that reports. Three claims were specified; two of them were load-bearing.

    This is the third claim made independent, by asserting over the FIELD DEFAULTS
    rather than over an instance. It fires on exactly the mutation above, it names the
    field and the offending default, and -- unlike the payload arm -- it also catches a
    NEW figure added later with a ``0`` default, which no instance-level check would
    see until someone happened to serialise it.
    """
    offenders = {}
    for name in INTERPOLATION_FIGURES:
        field = schemas.InterpolationBlock.model_fields[name]
        if field.is_required() or field.default is not None:
            offenders[name] = "required" if field.is_required() else field.default
    assert not offenders, (
        f"interpolation figure(s) do not default to None: {offenders}. A figure that"
        " defaults to 0 reports 'the pass ran and measured zero' for a pass that never"
        " ran; a REQUIRED figure forces every caller to invent a value for it. Both"
        " are D-55 violations, and both are how 'unknown' silently becomes a number."
    )


def test_the_interpolated_flag_is_false_in_a_never_ran_payload():
    """The flag that makes every null above unambiguous is itself serialised.

    Without it, a reader facing ``err_min_m: null`` cannot tell whether the pass ran
    and upgraded nothing (02-02's SECOND trap, where null is already the CLI's answer)
    or never ran at all. The flag is what collapses that ambiguity, so its presence is
    asserted separately from its value.
    """
    payload = schemas.InterpolationBlock(interpolated=False).model_dump(mode="json")
    assert "interpolated" in payload, (
        "the serialised block carries no `interpolated` key, so every null in it is"
        f" ambiguous. Got: {sorted(payload)}"
    )
    assert payload["interpolated"] is False


def test_ran_but_estimated_nothing_is_distinguishable_from_never_ran():
    """The inequality D-55 exists to preserve, asserted on the serialised payloads.

    The sharpest case is deliberately chosen: a pass that RAN and upgraded nothing
    leaves ``err_min_m`` / ``err_avg_m`` / ``err_max_m`` at null too, because
    ``interpolate_positions`` aggregates over zero ``pos_source='interp'`` rows
    (02-02-SUMMARY.md records the measurement). So the two payloads agree on all three
    error radii, and ``interpolated`` plus the zeroed gate counters are the ONLY things
    that separate them. If the schema normalised the never-ran case to 0, or dropped
    the flag, these two payloads would collapse into one and the distinction would be
    unrecoverable downstream.
    """
    never_ran = schemas.InterpolationBlock(interpolated=False).model_dump(mode="json")
    ran_nothing = schemas.InterpolationBlock(
        interpolated=True,
        gaps=0,
        gaps_used=0,
        skipped_len=0,
        skipped_speed=0,
        skipped_twisty=0,
        upgraded=0,
    ).model_dump(mode="json")

    assert never_ran != ran_nothing, (
        "a never-ran interpolation block serialises identically to one that ran and"
        " estimated nothing. That is exactly the distinction D-55 exists to preserve,"
        f" and it has been lost. Payload: {never_ran}"
    )

    # Where the difference IS, and where it is not: the error radii agree in both,
    # which is why `interpolated` -- not a null-check on err_min_m -- is the signal.
    for radius in ("err_min_m", "err_avg_m", "err_max_m"):
        assert never_ran[radius] is None and ran_nothing[radius] is None, (
            f"{radius} differs between the two cases, so this test would pass even"
            " without the `interpolated` flag and would not be testing what it claims."
        )
    assert never_ran["interpolated"] is False
    assert ran_nothing["interpolated"] is True
    assert never_ran["gaps"] is None and ran_nothing["gaps"] == 0, (
        "a real zero and an unknown must serialise differently; they did not."
    )


def test_a_report_whose_two_interpolation_copies_disagree_cannot_be_built():
    """``IngestReport`` carries the figures twice and refuses to publish a disagreement.

    ``db_totals`` holds them because ``split_scopes`` flattens them there;
    ``interpolation`` holds them because D-55 is about them specifically. Two copies of
    one quantity is the hazard, so the model validator is the thing that makes the
    duplication safe -- and it is pinned here rather than trusted.
    """
    block = schemas.InterpolationBlock(interpolated=True, gaps=7)
    with pytest.raises(ValueError, match="must agree"):
        schemas.IngestReport(
            session_key="k",
            tier=cli.EXIT_OK,
            session=_a_session_block(),
            db_totals=schemas.DbTotalsBlock(
                interpolated=True,
                gaps=8,
                locally_admin_aps=0,
                top_vendors={},
                vendor_resolved=0,
                vendor_locally_admin=0,
                vendor_unresolved=0,
                vendor_total=0,
            ),
            interpolation=block,
            thresholds=schemas.ThresholdsBlock(**THRESHOLDS),
            # 07.1 D-134: beacons is a required, nullable top-level field.
            beacons=None,
            served=schemas.ServedCounts(**SERVED),
            kismet=None,  # Phase 23: required, nullable
        )


def _a_session_block():
    """A minimal valid ``SessionBlock``; no figure in it is asserted anywhere."""
    return schemas.SessionBlock(
        **{
            name: _zero_for(field.annotation)
            for name, field in schemas.SessionBlock.model_fields.items()
        }
    )


def _zero_for(annotation):
    """A type-correct placeholder, so the block above tests structure and not values."""
    return {int: 0, float: 0.0, str: "", bool: False, dict[str, int]: {}}[annotation]


# --- the exclude_none prohibition, structurally -------------------------------


def _backend_sources():
    """Every file ``codescan.source_files()`` reports under ``backend/``.

    The census is ``codescan``'s, not a fresh glob, so this criterion covers whatever
    the project census covers and cannot silently diverge from it.
    """
    census = codescan.source_files()
    assert census, (
        "codescan.source_files() enumerated nothing, so the absence claim below would"
        " be vacuous: a scan of zero files finds zero violations."
    )
    return [p for p in census if p.parent.name == "backend"]


def _keyword_names(path):
    """Every ``ast.keyword`` argument name and every string dict KEY in ``path``.

    Both shapes are collected because both are how the prohibited setting could
    actually be written: ``model_dump(exclude_none=True)`` and
    ``@app.post(..., response_model_exclude_none=True)`` are ``ast.keyword`` nodes,
    while pydantic's ``model_config`` also accepts a plain dict, where the same setting
    would be a string key. A keyword-only scan would be blind to the second, and a
    criterion blind to a reachable spelling of the thing it forbids is the defect class
    this phase has now been falsified by seven times.

    Prose cannot reach either shape: ``ast`` does not see a comment at all, and a
    docstring is a ``Constant`` that is neither a keyword arg nor a dict key. That is
    the whole reason this is an AST scan.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg is not None:
            names.append(node.arg)
        elif isinstance(node, ast.Dict):
            names.extend(
                key.value
                for key in node.keys
                if isinstance(key, ast.Constant) and isinstance(key.value, str)
            )
    return names


def test_exclude_none_is_set_nowhere_under_backend():
    """``exclude_none`` / ``response_model_exclude_none`` appear in NO call under ``backend/``.

    Its own test, deliberately: a mutation that trips one of the behaviour arms above
    must not be able to mask this one by stopping the run early. Plan 03-04's recorded
    falsification was an AST criterion that stayed GREEN against the mutation it was
    written for, so the derivation is asserted non-empty in three steps -- the census,
    the ``backend/`` subset, and the keyword nodes actually parsed -- before the
    absence claim is made.
    """
    sources = _backend_sources()
    assert sources, (
        "no file under backend/ was found, so the absence claim is vacuous."
        f" codescan.source_files() reported: {[p.name for p in codescan.source_files()]}"
    )
    assert any(p.name == "schemas.py" for p in sources), (
        "backend/schemas.py -- the file this prohibition is FOR -- is not in the"
        f" census. Found: {sorted(p.name for p in sources)}"
    )

    found = {}
    parsed = 0
    for path in sources:
        names = _keyword_names(path)
        parsed += len(names)
        offenders = sorted(set(names) & EXCLUDE_NONE_SETTINGS)
        if offenders:
            found[path.name] = offenders

    assert parsed, (
        "the scan parsed zero keyword arguments and zero dict keys across all of"
        " backend/, so it would report 'clean' for a tree that set the flag on every"
        " line. The derivation is broken, not the code."
    )
    assert not found, (
        f"{sorted(EXCLUDE_NONE_SETTINGS)} is set under backend/: {found}. Setting it"
        " deletes exactly the distinction D-55 exists to preserve -- every explicit"
        " null becomes an absent key and 'unknown' becomes indistinguishable from"
        " 'not applicable'. FastAPI's default is already False"
        " (fastapi/routing.py:386), so the correct action is to set nothing."
    )


def test_the_exclude_none_scan_would_see_the_setting_if_it_were_there():
    """The positive control for the arm above: the scan is not silently finding nothing.

    03-04's falsification was an AST criterion that stayed green against its own
    mutation. An absence assertion is only worth its ink next to a demonstration that
    the same derivation DOES report a planted instance, so both prohibited spellings
    and both node shapes are planted here and must be reported.
    """
    planted = ast.parse(
        "app.post('/x', response_model_exclude_none=True)\n"
        "m.model_dump(exclude_none=True)\n"
        "model_config = {'exclude_none': True}\n"
    )
    names = []
    for node in ast.walk(planted):
        if isinstance(node, ast.keyword) and node.arg is not None:
            names.append(node.arg)
        elif isinstance(node, ast.Dict):
            names.extend(
                key.value
                for key in node.keys
                if isinstance(key, ast.Constant) and isinstance(key.value, str)
            )
    assert set(names) >= EXCLUDE_NONE_SETTINGS, (
        "the keyword scan failed to see a planted response_model_exclude_none /"
        f" exclude_none, so its clean verdict above means nothing. Saw: {sorted(names)}"
    )
    assert names.count("exclude_none") == 2, (
        "the dict-key shape was not seen, so a model_config written as a plain dict"
        f" would slip past the prohibition. Saw: {names}"
    )


# --- D-56: the two-block split, both directions -------------------------------


def test_no_db_wide_ingest_key_is_declared_in_the_session_block():
    """``cli.DB_WIDE_INGEST_KEYS`` is asserted against DIRECTLY, not only through ``split_scopes``.

    This arm exists because the two equalities above both DERIVE their reference from
    ``split_scopes``, which filters on ``DB_WIDE_INGEST_KEYS`` -- so a mutation to the
    constant itself moves both sides of those comparisons together on the session side.
    Naming the constant directly here is what keeps a shrunk or reordered
    ``DB_WIDE_INGEST_KEYS`` from quietly relabelling a database total as this session's
    own figure, which is ``T-02-15`` and this project's core value at the same time.
    """
    assert cli.DB_WIDE_INGEST_KEYS, "cli.DB_WIDE_INGEST_KEYS is empty; nothing to check."
    leaked = set(cli.DB_WIDE_INGEST_KEYS) & set(schemas.SessionBlock.model_fields)
    assert not leaked, (
        f"SessionBlock declares DB-wide ingest key(s) {sorted(leaked)}. Those figures"
        " are totals over every session in the database; rendering one as this"
        " session's own is T-02-15."
    )
    missing = set(cli.DB_WIDE_INGEST_KEYS) - set(schemas.DbTotalsBlock.model_fields)
    assert not missing, (
        f"DbTotalsBlock does not declare DB-wide ingest key(s) {sorted(missing)}, so"
        " they cannot be published under the label that makes their scope readable."
    )


# --- D-54: the CLI tier is echoed, not inferred --------------------------------


def test_a_tier_that_is_not_a_cli_exit_code_is_refused():
    """The tier is validated against ``cli``'s constants, not against a restated literal."""
    assert 3 not in schemas.CLI_EXIT_TIERS
    with pytest.raises(ValueError, match="not one of cli's exit tiers"):
        schemas.IngestReport(
            session_key="k",
            tier=3,
            session=_a_session_block(),
            db_totals=schemas.DbTotalsBlock(
                interpolated=False,
                locally_admin_aps=0,
                top_vendors={},
                vendor_resolved=0,
                vendor_locally_admin=0,
                vendor_unresolved=0,
                vendor_total=0,
            ),
            interpolation=schemas.InterpolationBlock(interpolated=False),
            thresholds=schemas.ThresholdsBlock(**THRESHOLDS),
            # 07.1 D-134: beacons is a required, nullable top-level field.
            beacons=None,
            served=schemas.ServedCounts(**SERVED),
            kismet=None,  # Phase 23: required, nullable
        )


# --- the card's nulls, which are D-55's principle outside the interpolation block ---


def test_a_card_with_unknown_metadata_reports_null_and_never_zero():
    """A legacy folder with no ``.meta`` is a real case, and its unknowns stay unknown.

    ``engine.ingest.session_key_for`` falls through to returning ``name`` when no
    ``.meta`` is found, leaving ``start_utc``, ``end_utc``, ``collector`` and
    ``tz_offset_min`` NULL. Then the duration is not known and the local start is not
    known. A ``0`` duration asserts the drive took no time and a local start copied
    from UTC tells the operator they drove at a time they did not (``T-03-36``) --
    the same lie D-55 forbids, one block over.
    """
    card = schemas.SessionCard(
        session_id=1,
        session_key="k",
        name="n",
        session_label=None,
        has_track=False,
        collector_kind=None,  # Phase 24: required, nullable
        local_start_reason="no_meta",
        kismet=None,
        # Phase 25 (NAT-05): required, three-state.
        kismet_alerts=schemas.CardKismetAlerts(
            state="na", reason="airodump", non_system=None, system=None, items=None
        ),
        # Phase 26 (XCK-01): required, three-state.
        position_check=schemas.CardPositionCheck(
            state="na", reason="airodump", verdict=None, ap=None, clients=None, constants=None
        ),
        aps=0,
        aps_5ghz=0,
        # AMENDED BY PHASE 13 (D-339): the omit-and-count fields are required.
        placeholder_aps=0,
        placeholder_stations=0,
        placeholder_bssids=[],
        clients=0,
        gps_fixes=0,
        integrity=schemas.IntegritySummary(
            by_integrity={}, verified=0, verifiable=0, files=0
        ),
        positioning=schemas.PositioningBlock(
            session_id=1,
            has_track=False,
            sightings=0,
            track=0,
            interp=0,
            native=0,
            pct_native=0.0,
            none=0,
            located=0,
            pct_track=0.0,
            pct_interp=0.0,
            pct_none=0.0,
            percent_located=0.0,
        ),
    ).model_dump(mode="json")

    for name in ("local_start", "duration_s", "collector", "start_utc", "end_utc"):
        assert name in card, f"{name} is absent from a serialised card"
        assert card[name] is None, f"{name} is {card[name]!r}, not null, when unknown"
        assert card[name] != 0, f"{name} defaulted to 0, which is a claim, not a gap"


# --- 07.1 D-134: the beacon counts block -----------------------------------------


# --- 07.1 uptime (CAP-02, D-140..D-143) ----------------------------------------

_UPTIME_BASE = {
    "uptime_s": None,
    "samples": 0,
    "verdict": None,
    "siblings_agree": 0,
    "readings": [],
    "bound_s": prowl_beacons.PLAUSIBLE_TSF_MAX_S,
}


@pytest.mark.parametrize("state", prowl_beacons.UPTIME_STATES)
def test_uptime_accepts_every_state_of_the_shared_vocabulary(state):
    assert schemas.Uptime(state=state, **_UPTIME_BASE).state == state


def test_uptime_refuses_a_state_outside_the_shared_vocabulary():
    assert "unknown" not in prowl_beacons.UPTIME_STATES
    with pytest.raises(ValueError, match="UPTIME_STATES|uptime state"):
        schemas.Uptime(state="unknown", **_UPTIME_BASE)


def test_uptime_state_vocabulary_is_read_from_prowl_beacons_not_restated():
    """No ``Literal`` copy: the validator checks membership in the tuple itself."""
    source = (codescan.REPO / "backend" / "schemas.py").read_text(encoding="utf-8")
    assert "prowl_beacons.UPTIME_STATES" in source
    for state in prowl_beacons.UPTIME_STATES:
        assert f'"{state}"' not in source, state


def test_uptime_nullable_fields_are_always_present_and_readings_required():
    dumped = schemas.Uptime(state="not_parsed", **_UPTIME_BASE).model_dump()
    assert set(dumped) == {
        "state", "uptime_s", "samples", "verdict", "siblings_agree", "readings", "bound_s"
    }
    assert dumped["uptime_s"] is None and dumped["verdict"] is None
    fields = schemas.Uptime.model_fields
    for required in schemas.Uptime.model_fields:
        assert fields[required].is_required(), required
    reading = {"source": "cap", "run": None, "tsf_us": None, "tsf_hex": "0" * 16, "t_utc": None}
    assert set(schemas.UptimeReading(**reading).model_dump()) == set(reading)


def test_uptime_round_trips_the_pure_rule_output():
    """``prowl_beacons.uptime_state``'s dict IS the wire shape, for every state."""
    s = prowl_beacons.Sample
    cap = s("cap", 1, 100.0, 5_000_000, "plausible", False)
    bad = s("cap", 1, 100.0, 2**63 + 5, "implausible", False)
    nx = s("netxml", 1, 160.0, 1_000_000, "plausible", False)
    cases = {
        "not_parsed": (False, [], 0),
        "no_beacon": (True, [nx], 0),
        "implausible": (True, [bad], 0),
        "disagree": (True, [cap, nx], 0),
        "estimate": (True, [cap], 2),
    }
    for state, args in cases.items():
        wire = prowl_beacons.uptime_state(*args)
        assert wire["state"] == state
        assert schemas.Uptime(**wire).model_dump() == wire


def test_ap_observation_requires_uptime():
    base = {
        "session_id": 1,
        "session_key": "k",
        "session_name": "n",
        "essid": "",
        "hidden": True,
        "is_self": False,
        "clients": [],
        "collector_kind": "airodump",
        "kismet_type": None,
        "pmf": {"state": "unknown", "value": None, "reason": "beacons_not_parsed"},
        "mobile": {"state": "na", "value": None, "reason": "airodump"},
        "span_m": {"state": "na", "value": None, "reason": "airodump"},
        "err_basis": {"state": "na", "value": None, "reason": "airodump"},  # plan 26-06
    }
    with pytest.raises(ValueError, match="uptime"):
        schemas.ApObservation(**base)
    assert schemas.ApObservation.model_fields["uptime"].is_required()
    wire = prowl_beacons.uptime_state(False, [], 0)
    # Phase 07.2: pqc is required too (test_ap_observation_requires_pqc).
    verdict = pqc.classify(None, None, None)
    assert schemas.ApObservation(**base, uptime=wire, pqc=verdict).uptime.state == "not_parsed"


def test_no_ie_or_handshake_field_on_the_uptime_models():
    """D-139: the wire carries no RSN/WPA1/handshake fact."""
    banned = re.compile(r"rsn|wpa1|akm|eapol|sae|handshake|ie_kind", re.IGNORECASE)
    for model in (schemas.Uptime, schemas.UptimeReading, schemas.ApObservation):
        assert not [f for f in model.model_fields if banned.search(f)], model


# --- Phase 07.2 (PQC-01, D-149, D-150, D-164): the PQC wire models ------------------

_PQC_IE = {
    "ie_kind": "rsn",
    "capability": 0x0011,
    "rsn_group": "00-0F-AC:4",
    "rsn_pairwise": "00-0F-AC:4",
    "rsn_akm": "00-0F-AC:2",
    "rsn_raw_hex": "0100000fac040100000fac040100000fac021100",
    "wpa1_group": None,
    "wpa1_pairwise": None,
    "wpa1_akm": None,
    "wpa1_raw_hex": None,
}

_PQC_INPUTS = {
    "broken_today": (("OPN", "", ""), None),
    "quantum_vulnerable": (("WPA2", "CCMP", "MGT"), None),
    "quantum_weakened": (("WPA2", "CCMP", "PSK"), None),
    "pqc_safe": (("WPA2", "CCMP", "PSK"), _PQC_IE),
    "unknown": ((None, None, None), None),
}

_PQC_BANNED = re.compile(r"mfp|pmf|pmkid|group_mgmt|handshake|eapol|caps", re.IGNORECASE)


def _pqc_verdict(bucket, monkeypatch):
    """One constructed classify() result per bucket; pqc_safe through a patched allowlist."""
    if bucket == "pqc_safe":
        monkeypatch.setattr(pqc, "PQC_SAFE_AKMS", frozenset({"00-0F-AC:2"}))
    raw, ie = _PQC_INPUTS[bucket]
    verdict = pqc.classify(*raw, ie)
    assert verdict["bucket"] == bucket
    return verdict


def test_pqc_inputs_cover_every_bucket():
    assert set(_PQC_INPUTS) == set(pqc.PQC_BUCKETS)


@pytest.mark.parametrize("bucket", pqc.PQC_BUCKETS)
def test_pqc_verdict_accepts_the_row_view_of_every_bucket(bucket, monkeypatch):
    row = pqc.row_view(_pqc_verdict(bucket, monkeypatch))
    dumped = schemas.PqcVerdict(**row).model_dump()
    assert tuple(dumped) == pqc.ROW_KEYS
    assert dumped == row
    for key, value in row.items():
        if value is None:
            assert key in dumped and dumped[key] is None, key


@pytest.mark.parametrize("bucket", pqc.PQC_BUCKETS)
def test_pqc_detail_round_trips_the_rule_output_unchanged(bucket, monkeypatch):
    """``pqc.classify``'s dict IS the wire shape."""
    verdict = _pqc_verdict(bucket, monkeypatch)
    dumped = schemas.PqcDetail(**verdict).model_dump()
    assert set(dumped) == set(pqc.DETAIL_KEYS)
    assert dumped == verdict


def test_pqc_verdict_refuses_a_bucket_outside_the_rule_vocabulary(monkeypatch):
    row = pqc.row_view(_pqc_verdict("unknown", monkeypatch))
    assert "future_bucket" not in pqc.PQC_BUCKETS
    with pytest.raises(ValueError, match="PQC_BUCKETS"):
        schemas.PqcVerdict(**{**row, "bucket": "future_bucket"})


def test_pqc_verdict_refuses_a_source_outside_the_rule_vocabulary(monkeypatch):
    row = pqc.row_view(_pqc_verdict("quantum_weakened", monkeypatch))
    assert schemas.PqcVerdict(**{**row, "source": None}).source is None
    with pytest.raises(ValueError, match="PQC_SOURCES"):
        schemas.PqcVerdict(**{**row, "source": "netxml"})


def test_pqc_disagreement_buckets_are_validated():
    ok = schemas.PqcDisagreement(csv_bucket="quantum_weakened", ie_bucket="broken_today")
    assert ok.ie_bucket == "broken_today"
    with pytest.raises(ValueError, match="PQC_BUCKETS"):
        schemas.PqcDisagreement(csv_bucket="future_bucket", ie_bucket="broken_today")


def test_pqc_akm_refuses_a_kind_outside_the_rule_vocabulary():
    base = {"selector": "00-0F-AC:2", "token": None, "name": "PSK"}
    assert schemas.PqcAkm(**base, kind="psk").kind == "psk"
    with pytest.raises(ValueError, match="AKM_KINDS"):
        schemas.PqcAkm(**base, kind="symmetric")


def test_pqc_vocabularies_are_read_from_backend_pqc_not_restated():
    """No ``Literal`` copy: the Uptime precedent, applied to the PQC buckets."""
    source = (codescan.REPO / "backend" / "schemas.py").read_text(encoding="utf-8")
    assert "pqc.PQC_BUCKETS" in source
    assert "pqc.PQC_SOURCES" in source
    assert "pqc.AKM_KINDS" in source
    # "unknown" is skipped: the module docstring's first line quotes the English word
    # (never a number for "unknown"), which predates and is unrelated to the bucket.
    for value in pqc.PQC_BUCKETS + pqc.PQC_SOURCES + pqc.AKM_KINDS:
        if value == "unknown":
            continue
        assert f'"{value}"' not in source, value


def test_pqc_models_require_every_field():
    for model in (schemas.PqcVerdict, schemas.PqcDetail):
        for name, field in model.model_fields.items():
            assert field.is_required(), (model.__name__, name)
    assert tuple(schemas.PqcVerdict.model_fields) == pqc.ROW_KEYS
    assert set(schemas.PqcDetail.model_fields) == set(pqc.DETAIL_KEYS)


def _network_row_base():
    return {
        "bssid": "00:00:0C:11:22:33",
        "essid": "",
        "hidden": True,
        "is_self": False,
        "locally_admin": False,
        "collector_kind": "airodump",
        "kismet_type": None,
        # AMENDED BY PHASE 25 (D-607): the three-state fields are required.
        "pmf": {"state": "unknown", "value": None, "reason": "beacons_not_parsed"},
        "mobile": {"state": "na", "value": None, "reason": "airodump"},
        "span_m": {"state": "na", "value": None, "reason": "airodump"},
        "err_basis": {"state": "na", "value": None, "reason": "airodump"},  # plan 26-06
    }


def test_network_row_requires_pqc(monkeypatch):
    with pytest.raises(ValueError, match="pqc"):
        schemas.NetworkRow(**_network_row_base())
    assert schemas.NetworkRow.model_fields["pqc"].is_required()
    row = pqc.row_view(_pqc_verdict("quantum_weakened", monkeypatch))
    geo_row = geo.row_view(geo.unknown("never_sighted"))
    built = schemas.NetworkRow(**_network_row_base(), pqc=row, geo=geo_row)
    assert built.pqc.bucket == "quantum_weakened"
    # AMENDED BY PHASE 07.3: ``geo`` follows ``pqc``; AMENDED BY PHASE 24 (D-581): the
    # two collector fields follow ``geo``.
    # AMENDED BY PHASE 25 (D-607): pmf, mobile and span_m follow kismet_type.
    assert list(schemas.NetworkRow.model_fields)[-7:] == [
        "pqc",
        "geo",
        "collector_kind",
        "kismet_type",
        "pmf",
        "mobile",
        "span_m",
    ]


def test_network_row_requires_geo(monkeypatch):
    """D-170 / D-182: every row carries the read-time attribution; no default."""
    row = pqc.row_view(_pqc_verdict("quantum_weakened", monkeypatch))
    with pytest.raises(ValueError, match="geo"):
        schemas.NetworkRow(**_network_row_base(), pqc=row)
    assert schemas.NetworkRow.model_fields["geo"].is_required()
    assert list(schemas.NetworkRow.model_fields)[-6] == "geo"
    built = schemas.NetworkRow(
        **_network_row_base(), pqc=row, geo=geo.row_view(geo.unknown("not_placed"))
    )
    assert built.geo.cause == "not_placed"


def test_ap_observation_requires_pqc(monkeypatch):
    base = {
        "session_id": 1,
        "session_key": "k",
        "session_name": "n",
        "essid": "",
        "hidden": True,
        "is_self": False,
        "clients": [],
        "uptime": prowl_beacons.uptime_state(False, [], 0),
        "collector_kind": "airodump",
        "kismet_type": None,
        "pmf": {"state": "unknown", "value": None, "reason": "beacons_not_parsed"},
        "mobile": {"state": "na", "value": None, "reason": "airodump"},
        "span_m": {"state": "na", "value": None, "reason": "airodump"},
        "err_basis": {"state": "na", "value": None, "reason": "airodump"},  # plan 26-06
    }
    with pytest.raises(ValueError, match="pqc"):
        schemas.ApObservation(**base)
    assert schemas.ApObservation.model_fields["pqc"].is_required()
    verdict = _pqc_verdict("broken_today", monkeypatch)
    built = schemas.ApObservation(**base, pqc=verdict)
    assert built.pqc.model_dump() == verdict


def test_no_pmf_group_mgmt_or_handshake_field_on_the_pqc_models():
    """D-164: PMF, group-management cipher and handshake facts never cross the wire."""
    models = (
        schemas.PqcVerdict,
        schemas.PqcDetail,
        schemas.PqcAkm,
        schemas.PqcCipher,
        schemas.PqcDisagreement,
    )
    for model in models:
        assert not [f for f in model.model_fields if _PQC_BANNED.search(f)], model


# --- PHASE 07.3: the geographic attribution payload (D-170, D-171, D-172, D-182) -----


@pytest.fixture(scope="module")
def synthetic_boundaries():
    return geo.Boundaries(synthetic_fc())


def _geo_rule_verdicts(boundaries):
    """One verdict per arm of the rule: state, uncertain, outside_us and every unknown."""
    state = geo.attribute(*AA_IN, 0, boundaries=boundaries)
    uncertain = geo.attribute(*inside_aa_from_shared(10), 0, boundaries=boundaries)
    outside = geo.attribute(*FAR, 0, boundaries=boundaries)
    assert state["kind"] == "state"
    assert uncertain["kind"] == "uncertain"
    assert len(uncertain["candidates"]) == 2
    assert outside["kind"] == "outside_us"
    return [state, uncertain, outside] + [geo.unknown(c) for c in geo.GEO_CAUSES]


def test_geo_attribution_fields_are_the_rule_row_keys():
    assert tuple(schemas.GeoAttribution.model_fields) == geo.ROW_KEYS
    assert set(schemas.GeoCandidate.model_fields) == {"code", "name"}


def test_geo_models_require_every_field():
    for model in (schemas.GeoAttribution, schemas.GeoCandidate):
        for name, field in model.model_fields.items():
            assert field.is_required(), (model.__name__, name)


def test_geo_attribution_accepts_every_rule_verdict(synthetic_boundaries):
    verdicts = _geo_rule_verdicts(synthetic_boundaries)
    assert {v["kind"] for v in verdicts} == set(geo.GEO_KINDS)
    for verdict in verdicts:
        row = geo.row_view(verdict)
        dumped = schemas.GeoAttribution(**row).model_dump()
        assert tuple(dumped) == geo.ROW_KEYS
        assert dumped == row


def test_geo_attribution_with_includes_outside_round_trips(synthetic_boundaries):
    """A near-coast uncertain verdict sends the boolean, never a pseudo-code candidate."""
    verdict = geo.attribute(*inside_aa_from_south(10), 0, boundaries=synthetic_boundaries)
    assert verdict["kind"] == "uncertain" and verdict["includes_outside"] is True
    built = schemas.GeoAttribution(**geo.row_view(verdict))
    assert built.includes_outside is True
    assert all(c.code in ("AA", "BB", "CC", "DD") for c in built.candidates)


def test_geo_attribution_refuses_a_kind_outside_the_rule_vocabulary():
    row = geo.row_view(geo.unknown("never_sighted"))
    assert "nearest" not in geo.GEO_KINDS
    with pytest.raises(ValueError, match="GEO_KINDS"):
        schemas.GeoAttribution(**{**row, "kind": "nearest"})
    assert "guess" not in geo.GEO_CAUSES
    with pytest.raises(ValueError, match="GEO_CAUSES"):
        schemas.GeoAttribution(**{**row, "cause": "guess"})
    assert schemas.GeoAttribution(**{**row, "kind": "state", "cause": None}).cause is None


def test_geo_vocabularies_are_read_from_backend_geo_not_restated():
    """No ``Literal`` copy: the vocabulary lives only in backend/geo.py (07.2 precedent)."""
    source = (codescan.REPO / "backend" / "schemas.py").read_text(encoding="utf-8")
    assert "geo.GEO_KINDS" in source
    assert "geo.GEO_CAUSES" in source
    constants = {
        node.value
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    assert "outside_us" not in constants
    assert "never_sighted" not in constants


def test_geo_attribution_carries_no_coordinate():
    for model in (schemas.GeoAttribution, schemas.GeoCandidate):
        for name in model.model_fields:
            assert "lat" not in name and "lon" not in name, (model.__name__, name)


# --- PHASE 07.3 Plan 05: the session's track-crossed state set (D-177, D-178) -----------

#: ``SessionCard``'s field tuple, MEASURED read-only before Plan 07.3-05 touched the
#: schema. The card (wireframe 8.1) is unchanged by the D-177 set, which lives beside it
#: on ``SessionDetail``; a field added to the card fails this literal.
SESSION_CARD_FIELDS_BEFORE_07_3_05 = (
    "session_id",
    "session_key",
    "name",
    "collector",
    "start_utc",
    "end_utc",
    "tz_offset_min",
    "ingested_utc",
    "has_track",
    "local_start",
    "duration_s",
    "distance_driven_m",
    "gps_gaps",
    "airodump_restarts",
    "aps",
    "aps_5ghz",
    "clients",
    "gps_fixes",
    "integrity",
    "positioning",
)

# AMENDED BY PHASE 13 (D-339/D-347/D-352): SessionCard gains the omit-and-count fields.
# The old tuple stays above as evidence of what the card was before 07.3-05.
SESSION_CARD_FIELDS_PHASE_13 = (
    *SESSION_CARD_FIELDS_BEFORE_07_3_05[:-2],
    "placeholder_aps",
    "placeholder_stations",
    "placeholder_bssids",
    *SESSION_CARD_FIELDS_BEFORE_07_3_05[-2:],
)

# AMENDED BY PHASE 17 (D-397/D-416): SessionCard gains ``session_label`` right after ``name``.
_NAME_AT = SESSION_CARD_FIELDS_PHASE_13.index("name") + 1
SESSION_CARD_FIELDS_PHASE_17 = (
    *SESSION_CARD_FIELDS_PHASE_13[:_NAME_AT],
    "session_label",
    *SESSION_CARD_FIELDS_PHASE_13[_NAME_AT:],
)

# AMENDED BY PHASE 24 (D-574/D-577/D-587): SessionCard gains three required fields right
# after ``airodump_restarts``.
_RESTARTS_AT = SESSION_CARD_FIELDS_PHASE_17.index("airodump_restarts") + 1
SESSION_CARD_FIELDS_PHASE_24 = (
    *SESSION_CARD_FIELDS_PHASE_17[:_RESTARTS_AT],
    "collector_kind",
    "local_start_reason",
    "kismet",
    *SESSION_CARD_FIELDS_PHASE_17[_RESTARTS_AT:],
)

# AMENDED BY PHASE 25 (NAT-05, D-616): SessionCard gains ``kismet_alerts`` right after ``kismet``.
_KISMET_AT = SESSION_CARD_FIELDS_PHASE_24.index("kismet") + 1
SESSION_CARD_FIELDS_PHASE_25 = (
    *SESSION_CARD_FIELDS_PHASE_24[:_KISMET_AT],
    "kismet_alerts",
    *SESSION_CARD_FIELDS_PHASE_24[_KISMET_AT:],
)

# AMENDED BY PHASE 26 (XCK-01): SessionCard gains ``position_check`` right after ``kismet_alerts``.
_ALERTS_AT = SESSION_CARD_FIELDS_PHASE_25.index("kismet_alerts") + 1
SESSION_CARD_FIELDS_PHASE_26 = (
    *SESSION_CARD_FIELDS_PHASE_25[:_ALERTS_AT],
    "position_check",
    *SESSION_CARD_FIELDS_PHASE_25[_ALERTS_AT:],
)


def _track_states_payload(**overrides):
    payload = {
        "kind": "states",
        "entries": [
            {"code": "AA", "name": "Alpha Territory", "near_boundary": False, "outside": False}
        ],
        "fixes": 2,
        "near_boundary_fixes": 0,
        "outside_fixes": 0,
        "tolerance_m": 250,
    }
    payload.update(overrides)
    return payload


def test_track_states_models_mirror_the_rule_keys():
    """The wire models carry exactly the rule's keys, all required (D-55)."""
    assert tuple(schemas.TrackStates.model_fields) == geo.TRACK_KEYS
    assert tuple(schemas.TrackStateEntry.model_fields) == geo.ENTRY_KEYS
    for model in (schemas.TrackStates, schemas.TrackStateEntry):
        for name, field in model.model_fields.items():
            assert field.is_required(), f"{model.__name__}.{name} carries a default"

    built = schemas.TrackStates(**_track_states_payload())
    assert built.entries[0].code == "AA"
    no_track = schemas.TrackStates(
        kind="no_track",
        entries=[],
        fixes=None,
        near_boundary_fixes=None,
        outside_fixes=None,
        tolerance_m=None,
    )
    assert no_track.model_dump()["fixes"] is None

    with pytest.raises(ValueError, match=r"geo\.TRACK_KINDS"):
        schemas.TrackStates(**_track_states_payload(kind="aps"))

    with pytest.raises(ValueError, match="outside"):
        schemas.TrackStateEntry(code="AA", name="Alpha Territory", near_boundary=False, outside=True)
    with pytest.raises(ValueError, match="outside"):
        schemas.TrackStateEntry(code=None, name=None, near_boundary=False, outside=False)
    outside = schemas.TrackStateEntry(code=None, name=None, near_boundary=False, outside=True)
    assert outside.outside is True


def test_track_states_session_card_is_unchanged():
    """D-178: the set lives beside the card; SessionCard gains no field (8.1 unchanged)."""
    fields = tuple(schemas.SessionCard.model_fields)
    # AMENDED BY PHASE 13 (D-339/D-347/D-352): SessionCard gains the omit-and-count fields.
    # AMENDED BY PHASE 17 (D-416): plus session_label.
    # AMENDED BY PHASE 24: plus collector_kind, local_start_reason and kismet.
    # AMENDED BY PHASE 25: plus kismet_alerts.
    # AMENDED BY PHASE 26: plus position_check.
    assert fields == SESSION_CARD_FIELDS_PHASE_26
    assert set(SESSION_CARD_FIELDS_BEFORE_07_3_05) < set(fields)
    assert "track_states" not in fields
    assert schemas.SessionDetail.model_fields["track_states"].default is None


# --- PHASE 07.4: the PQC posture payload (D-186..D-202, PQC-04 / PQC-05) -------------


def _posture_payload(boundaries):
    """A whole posture payload assembled from the ``posture`` card functions.

    Every verdict comes from ``pqc.classify`` / ``geo.attribute``; every percentage
    from ``queries._pct``. The vendor label is a constructed word, not a capture value.
    """
    from backend.queries import _pct

    verdicts = [
        pqc.classify("OPN", "", "", None),
        pqc.classify("WPA3 WPA2", "CCMP", "SAE PSK", None),
        pqc.classify("WPA2", "CCMP", "PSK", None),
        pqc.classify("WPA2", "CCMP TKIP", "PSK", None),
        pqc.classify("", "", "", None),
    ]
    aps = [
        {
            "verdict": v,
            "ie": None,
            "manufacturer": "Acme" if i % 2 else None,
            "locally_admin": 0,
            "is_self": int(i == 0),
        }
        for i, v in enumerate(verdicts)
    ]
    n = len(aps)
    state, uncertain, outside = _geo_rule_verdicts(boundaries)[:3]
    geo_rows = list(
        zip(
            [state, uncertain, outside, geo.unknown("never_sighted"), posture.AMBIGUOUS],
            [v["bucket"] for v in verdicts],
            strict=True,
        )
    )
    pmf_inputs = [("rsn", 1, 1), ("rsn", 1, 0), ("wpa1", None, None), None, ("rsn", None, None)]
    return {
        "session_id": 1,
        "name": "constructed",
        "local_start": None,
        "collector_kind": "airodump",
        "aps": n,
        "self_aps": 1,
        "beacons": "parsed",
        "truncated": False,
        "unread_caps": False,
        "rounding": posture.ROUNDING,
        "wpa_without_cipher_is_broken": pqc.WPA_WITHOUT_CIPHER_IS_BROKEN,
        "pqc_safe_allowlist_size": len(pqc.PQC_SAFE_AKMS),
        "card_order": list(posture.CARD_ORDER),
        "buckets": posture.bucket_card(aps, pct=_pct),
        "key_establishment": posture.axis_card(aps, pct=_pct),
        "downgrade": posture.downgrade_card(aps, pct=_pct),
        "legacy_ciphers": posture.legacy_card(aps, pct=_pct),
        "broken": posture.broken_card(aps, pct=_pct),
        "vendors": posture.vendor_card(aps, pct=_pct),
        "pmf": posture.pmf_card("parsed", pmf_inputs, n, pct=_pct),
        "states": posture.state_card(_track_states_payload(), geo_rows, n, pct=_pct),
        "captured": posture.captured_card("parsed", [(4, 0, 0, 0), (0, 1, 2, 2)]),
    }


def _posture_models(root):
    """Every BaseModel reachable from ``root`` through its field annotations."""
    import typing

    from pydantic import BaseModel

    seen, stack = [], [root]
    while stack:
        model = stack.pop()
        if model in seen:
            continue
        seen.append(model)
        for field in model.model_fields.values():
            annotations = [field.annotation]
            while annotations:
                ann = annotations.pop()
                if isinstance(ann, type) and issubclass(ann, BaseModel):
                    stack.append(ann)
                annotations.extend(typing.get_args(ann))
    return seen


def _field_names(root):
    return [name for model in _posture_models(root) for name in model.model_fields]


def test_posture_accepts_a_built_payload(synthetic_boundaries):
    payload = _posture_payload(synthetic_boundaries)
    built = schemas.PqcPosture(**payload)
    assert built.model_dump() == payload
    no_track = {
        "kind": "no_track",
        "entries": [],
        "fixes": None,
        "near_boundary_fixes": None,
        "outside_fixes": None,
        "tolerance_m": None,
    }
    from backend.queries import _pct

    unparsed = {
        **payload,
        "beacons": "not_parsed",
        "pmf": posture.pmf_card("not_parsed", [], 5, pct=_pct),
        "captured": posture.captured_card("not_parsed", []),
        "states": posture.state_card(no_track, [(None, "unknown")] * 5, 5, pct=_pct),
    }
    dumped = schemas.PqcPosture(**unparsed).model_dump()
    assert dumped == unparsed
    assert dumped["captured"]["eapol_key"]["frames"] is None
    assert dumped["pmf"]["rows"][0]["count"] is None


def test_posture_models_require_every_field():
    models = _posture_models(schemas.PqcPosture)
    assert len(models) >= 15
    for model in models:
        for name, field in model.model_fields.items():
            assert field.is_required(), (model.__name__, name)


def test_captured_field_order_is_the_frame_classes():
    assert tuple(schemas.PqcCaptured.model_fields) == ("state",) + posture.FRAME_CLASSES
    assert tuple(schemas.PqcFrames.model_fields) == ("frames", "bssids")


def _mutated(payload, path, value):
    import copy

    out = copy.deepcopy(payload)
    target = out
    for step in path[:-1]:
        target = target[step]
    target[path[-1]] = value
    return out


@pytest.mark.parametrize(
    ("path", "value", "names"),
    [
        (("buckets", 0, "bucket"), "safe-ish", r"PQC_BUCKETS"),
        (("key_establishment", "rows", 0, "key"), "classical", r"AXIS_ROWS"),
        (("key_establishment", "families", 0, "key"), "wpa3", r"AKM_FAMILIES"),
        (("downgrade", "rows", 0, "key"), "wpa3", r"AKM_FAMILIES"),
        (("legacy_ciphers", "rows", 0, "key"), "rc4", r"LEGACY_ROWS"),
        (("broken", "rows", 0, "key"), "shor", r"PQC_CAUSES"),
        (("pmf", "rows", 0, "key"), "optional", r"PMF_ROWS"),
        (("pmf", "state"), "partial", r"PARSE_STATES"),
        (("states", "rows", 0, "key"), "province", r"STATE_ROW_KEYS"),
        (("states", "rows", 0, "buckets", 0, "bucket"), "safe-ish", r"PQC_BUCKETS"),
        (("captured", "state"), "partial", r"PARSE_STATES"),
        (("beacons",), "partial", r"PARSE_STATES"),
        (("card_order",), list(reversed(posture.CARD_ORDER)), r"CARD_ORDER"),
    ],
)
def test_posture_refuses_out_of_vocabulary_keys(synthetic_boundaries, path, value, names):
    payload = _posture_payload(synthetic_boundaries)
    schemas.PqcPosture(**payload)
    with pytest.raises(ValueError, match=names):
        schemas.PqcPosture(**_mutated(payload, path, value))


def test_posture_broken_rows_follow_the_served_flag(synthetic_boundaries):
    """IN-04: the fourth broken row exists exactly when the served flag says it does."""
    import copy

    payload = _posture_payload(synthetic_boundaries)
    schemas.PqcPosture(**payload)
    four = payload["broken"]["rows"]
    assert len(four) == 4 and payload["wpa_without_cipher_is_broken"] is True
    three = copy.deepcopy(payload)
    three["broken"]["rows"] = four[:3]
    with pytest.raises(ValueError, match="wpa_without_cipher_is_broken"):
        schemas.PqcPosture(**three)
    flipped = copy.deepcopy(payload)
    flipped["wpa_without_cipher_is_broken"] = False
    with pytest.raises(ValueError, match="wpa_without_cipher_is_broken"):
        schemas.PqcPosture(**flipped)
    flipped["broken"]["rows"] = four[:3]
    schemas.PqcPosture(**flipped)


def _states_rows(payload):
    return payload["states"]["rows"]


def test_posture_states_tail_is_the_group_rows(synthetic_boundaries):
    """IN-04 / D-191: state rows, then exactly ``STATE_GROUP_ROWS`` in order; or ``no_track``."""
    import copy

    payload = _posture_payload(synthetic_boundaries)
    rows = _states_rows(payload)
    assert [r["key"] for r in rows][-5:] == list(posture.STATE_GROUP_ROWS)
    assert rows[0]["key"] == posture.STATE_ROW_KEYS[0]
    schemas.PqcPosture(**payload)

    def broken(mutate):
        bad = copy.deepcopy(payload)
        mutate(_states_rows(bad))
        with pytest.raises(ValueError, match="STATE_GROUP_ROWS"):
            schemas.PqcPosture(**bad)

    broken(lambda r: r.reverse())
    broken(lambda r: r.pop())
    broken(lambda r: r.append({**r[-1], "key": posture.STATE_ROW_KEYS[-1]}))
    broken(lambda r: r.insert(len(r), copy.deepcopy(r[0])))
    trackless = copy.deepcopy(payload)
    trackless["states"]["track_states"] = {
        "kind": geo.TRACK_KINDS[1],
        "entries": [],
        "fixes": None,
        "near_boundary_fixes": None,
        "outside_fixes": None,
        "tolerance_m": None,
    }
    with pytest.raises(ValueError, match="STATE_GROUP_ROWS"):
        schemas.PqcPosture(**trackless)
    only = _states_rows(trackless)[-1]
    trackless["states"]["rows"] = [{**only, "key": posture.STATE_ROW_KEYS[-1]}]
    schemas.PqcPosture(**trackless)


def test_kismet_no_track_posture_takes_the_group_rows(synthetic_boundaries):
    """FE-CR-01: a Kismet posture with no route keeps its state rows and STATE_GROUP_ROWS.

    Kismet places each AP at its own fix, so a missing route never collapses the card.
    Every other trackless posture (airodump, or an unrecorded family) still takes only
    the single no_track row.
    """
    import copy

    payload = _posture_payload(synthetic_boundaries)
    payload["states"]["track_states"] = {
        "kind": geo.TRACK_KINDS[1],
        "entries": [],
        "fixes": None,
        "near_boundary_fixes": None,
        "outside_fixes": None,
        "tolerance_m": None,
    }
    kismet = copy.deepcopy(payload)
    kismet["collector_kind"] = "kismet"
    schemas.PqcPosture(**kismet)
    for family in ("airodump", None):
        other = copy.deepcopy(payload)
        other["collector_kind"] = family
        with pytest.raises(ValueError, match="STATE_GROUP_ROWS"):
            schemas.PqcPosture(**other)
    collapsed = copy.deepcopy(kismet)
    only = _states_rows(collapsed)[-1]
    collapsed["states"]["rows"] = [{**only, "key": posture.STATE_ROW_KEYS[-1]}]
    with pytest.raises(ValueError, match="STATE_GROUP_ROWS"):
        schemas.PqcPosture(**collapsed)


#: Vocabulary values that must never be SPELLED as a string literal in schemas.py.
_POSTURE_SPELLINGS = ("sae_transition", "tkip_group_only", "no_rsn_element", "eapol_key", "ambiguous")


def _non_docstring_strings(source):
    """Every str Constant in ``source`` except the module / class / function docstrings."""
    tree = ast.parse(source)
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                docstrings.add(id(body[0].value))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


def test_posture_vocabularies_are_read_from_modules_not_restated():
    source = (codescan.REPO / "backend" / "schemas.py").read_text(encoding="utf-8")
    for reference in ("posture.CARD_ORDER", "posture.PMF_ROWS", "pqc.AKM_FAMILIES"):
        assert reference in source, reference
    strings = _non_docstring_strings(source)
    assert strings, "the walk found no string constant at all"
    for spelling in _POSTURE_SPELLINGS:
        assert not [s for s in strings if s == spelling], spelling
    # Anti-vacuity: the same walk finds a planted literal, and skips a docstring.
    planted = _non_docstring_strings('"""ambiguous"""\nX = "ambiguous"\n')
    assert planted.count("ambiguous") == 1


_DENOMINATOR = re.compile(r"pct|aps|percent|denominator")


def test_captured_block_has_no_denominator():
    for root in (schemas.PqcCaptured, schemas.PqcFrames):
        names = _field_names(root)
        assert names
        assert not [n for n in names if _DENOMINATOR.search(n)], root
    # Anti-vacuity: the same walk over the whole payload finds the AP denominator.
    assert "aps" in [n for n in _field_names(schemas.PqcPosture) if _DENOMINATOR.search(n)]


def _identifier_fields(root):
    suffixes = ("bssid", "essid", "mac", "lat", "lon")
    return [
        n
        for n in _field_names(root)
        if n in suffixes or n.endswith(suffixes) or n.startswith("probe")
    ]


def test_posture_carries_no_identifier_field():
    assert _identifier_fields(schemas.PqcPosture) == []
    assert "bssids" in _field_names(schemas.PqcPosture)
    # Anti-vacuity: the same walk over a network row finds its identifiers.
    assert {"bssid", "essid"} <= set(_identifier_fields(schemas.NetworkRow))


def test_session_card_names_match_the_typescript_interface():
    """PHASE 13 (T-13-21): SessionCard's wire names equal types.ts's."""
    from test_report_wire_parity import TYPES_TS, interface_fields, model_fields

    text = TYPES_TS.read_text(encoding="utf-8")
    assert set(interface_fields(text, "SessionCard")) == model_fields(schemas.SessionCard)


# --- PHASE 13 plan 08: the placeholder detail schema (D-341, R-13-2) ---------------


def test_placeholder_detail_field_sets_are_exact():
    assert set(schemas.PlaceholderDetail.model_fields) == {"bssid", "placeholder", "sessions"}
    assert set(schemas.PlaceholderSession.model_fields) == {
        "session_id",
        "session_key",
        "session_name",
        "probes_redacted",
        "stations",
    }


def test_placeholder_detail_cannot_be_false():
    with pytest.raises(ValidationError):
        schemas.PlaceholderDetail(bssid="00:00:00:00:00:00", placeholder=False, sessions=[])
    ok = schemas.PlaceholderDetail(bssid="00:00:00:00:00:00", placeholder=True, sessions=[])
    assert ok.model_dump()["placeholder"] is True


def test_network_detail_serialises_placeholder_false():
    detail = schemas.NetworkDetail(bssid="00:00:0C:11:22:33", locally_admin=False, observations=[])
    assert detail.model_dump()["placeholder"] is False
    with pytest.raises(ValidationError):
        schemas.NetworkDetail(
            bssid="00:00:0C:11:22:33", locally_admin=False, observations=[], placeholder=True
        )


def test_placeholder_detail_names_match_the_typescript_interfaces():
    from test_report_wire_parity import TYPES_TS, interface_fields, model_fields

    text = TYPES_TS.read_text(encoding="utf-8")
    for name in ("PlaceholderDetail", "PlaceholderSession"):
        assert set(interface_fields(text, name)) == model_fields(getattr(schemas, name)), name


def test_served_counts_and_ingest_report_served_match_the_typescript_mirror():
    """Phase 13: `ServedCounts` and `IngestReport.served` names equal types.ts."""
    from test_report_wire_parity import TYPES_TS, interface_fields, model_fields

    text = TYPES_TS.read_text(encoding="utf-8")
    assert set(interface_fields(text, "ServedCounts")) == model_fields(schemas.ServedCounts)
    assert set(interface_fields(text, "IngestReport")) == model_fields(schemas.IngestReport)


def _kismet_block_dict():
    row = {
        "kismet_type": "Wi-Fi Bridged", "destination": "remainder",
        "reason": "wired, never transmitted", "warn": False,
        "devices": 1, "located": 0, "packets": 2,
    }
    return {
        "kismet_version": "2024", "db_version": 9, "devices": 1, "aps": 0, "clients": 0,
        "not_ingested": 1, "located_aps": 0, "located_clients": 0, "not_located": 0,
        "sightings": 0, "sightings_ap": 0, "sightings_client": 0,
        "sightings_unlocated_devices": 0, "packets": 2, "packets_not_ingested": 2,
        "packets_no_device": 0, "macs_no_device": 0, "packets_zero_mac": 0,
        "packets_no_position": 0, "types": [row],
        "interpolation": "not_run", "beacons": "not_applicable",
    }


def _full_report_kwargs():
    return {
        "session_key": "k",
        "tier": cli.EXIT_OK,
        "session": _a_session_block(),
        "db_totals": schemas.DbTotalsBlock(
            interpolated=False,
            locally_admin_aps=0,
            top_vendors={},
            vendor_resolved=0,
            vendor_locally_admin=0,
            vendor_unresolved=0,
            vendor_total=0,
        ),
        "interpolation": schemas.InterpolationBlock(interpolated=False),
        "thresholds": schemas.ThresholdsBlock(**THRESHOLDS),
        "beacons": None,
        "served": schemas.ServedCounts(**SERVED),
    }


def test_kismet_is_required_and_nullable():
    """Phase 23: `kismet` is always present, null for airodump; no default; no extras."""
    kwargs = {k: v for k, v in _full_report_kwargs().items() if k != "kismet"}
    with pytest.raises(ValidationError, match="kismet"):
        schemas.IngestReport(**kwargs)
    assert schemas.IngestReport(**kwargs, kismet=None).kismet is None
    block = schemas.KismetBlock(**_kismet_block_dict())
    assert schemas.IngestReport(**kwargs, kismet=block).kismet.devices == 1
    with pytest.raises(ValidationError):
        schemas.KismetBlock(**{**_kismet_block_dict(), "extra_key": 1})


def test_kismet_block_matches_the_typescript_mirror():
    """Phase 23: KismetBlock / KismetTypeRow field names equal the types.ts interfaces."""
    from test_report_wire_parity import TYPES_TS, interface_fields, model_fields

    text = TYPES_TS.read_text(encoding="utf-8")
    for name in ("KismetBlock", "KismetTypeRow"):
        assert set(interface_fields(text, name)) == model_fields(getattr(schemas, name)), name
