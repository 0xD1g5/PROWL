"""The API's response contract: a stable typed schema that never turns "unknown" into a number.

**D-55, the decision this module exists for.** Every interpolation figure is ALWAYS
PRESENT in the response and carries ``null`` -- never ``0`` -- when interpolation did
not run, alongside a boolean ``interpolated`` flag that says whether it ran. A reader
must be able to tell "interpolation ran and estimated nothing" from "interpolation
never ran", and the second reported as ``0`` is precisely the map lying about what it
knows. That is this project's core value stated at the serialization boundary.

**This DIVERGES from the CLI's answer, deliberately, and the two contracts must never
be read as one.** ``02-02-SUMMARY.md`` records the CLI's ``--json`` shape verbatim and
names two traps in it:

* under ``--no-interpolate`` every ``interpolate_positions`` key is **ABSENT** from
  ``db_totals``, not zeroed -- a CLI consumer must test for presence, never for ``0``;
* ``err_min_m`` is JSON ``null`` when nothing was interpolated.

D-55 resolves the first in favour of PRESENT-AND-NULL rather than absent, because an
absent key is not a typed schema: OpenAPI cannot describe it, and the Phase 05
frontend would have to branch on key existence to render a card. The second trap is
already null and stays null. So: the CLI omits, the API nulls. A test that asserts one
contract proves nothing about the other.

**``exclude_none`` is prohibited across all of ``backend/``.** FastAPI's
``response_model_exclude_none`` default is ``False`` (measured at
``fastapi/routing.py:386``), so these nulls ARE serialized as they stand and the
correct action is simply never to set it. Setting it anywhere -- on a route, on a
``model_dump`` call, on a model's config -- would delete exactly the distinction D-55
exists to preserve, silently, turning an honest ``null`` back into an absent key.
That prohibition is pinned by an AST criterion in
``tests/test_backend_schemas.py::test_exclude_none_is_set_nowhere_under_backend``, NOT
by this paragraph: a comment naming the setting would satisfy a substring scan while
the setting itself sat two lines below (the measured ``IN-03`` failure mode).

**D-56, the two-block split, survives serialization.** ``SessionBlock`` and
``DbTotalsBlock`` are separately labelled types and are never merged into one object.
``cli.split_scopes`` is IMPORTED and called by :func:`ingest_report` rather than
re-implemented, so the partition the API publishes is the same partition the CLI
prints -- there is one answer to "is this figure this session's or the whole
database's", not two. ``cli.DB_WIDE_INGEST_KEYS`` is what ``split_scopes`` filters on;
the field lists below enumerate that partition for typing, and
``tests/test_backend_schemas.py`` asserts the enumeration equals the real partition in
BOTH directions against the engine's own returns. A subset assertion left ten of
nineteen keys unguarded in ``02-12`` and is not used here.

**D-54, the tier is echoed explicitly.** The three CLI exit tiers do NOT map 1:1 onto
HTTP status, so :class:`IngestReport` carries a ``tier`` field holding
``cli.EXIT_OK`` / ``cli.EXIT_DATA_QUALITY`` / ``cli.EXIT_USAGE``. CLI/API parity is
then assertable in a test rather than inferred from a status code.

**Every union is written ``X | None``**, never the older ``typing`` bracketed-union
spelling of the same thing, which is a measured ruff ``UP045`` failure with this
repository's configuration at target 3.11. That spelling's NAME is deliberately not
written anywhere in this file: plan 03-09's acceptance criterion for the rule is a
substring scan over this source, and a criterion a docstring can fail is a criterion
nobody can trust -- the measured ``IN-03`` failure mode, hit again here and recorded
in ``03-09-SUMMARY.md``.
"""

import math
from typing import Any, ClassVar, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictStr,
    field_validator,
    model_validator,
)

import prowl_beacons
import prowl_collectors
from backend import (
    compare,
    crosscheck,
    field_state,
    geo,
    limits,
    posture,
    pqc,
    query,
    security_explained,
)
from cli import EXIT_DATA_QUALITY, EXIT_OK, EXIT_USAGE, split_scopes

#: The tiers ``IngestReport.tier`` may carry, taken from ``cli`` and never restated.
#:
#: D-54 maps these onto HTTP with deliberate non-injectivity (tier 0 and tier 1 both
#: return 200; tier 2 splits by blame into 4xx and 500), which is exactly why the tier
#: itself is a field: the status code cannot be inverted back into it.
CLI_EXIT_TIERS = (EXIT_OK, EXIT_DATA_QUALITY, EXIT_USAGE)


class InterpolationBlock(BaseModel):
    """The interpolation figures: always present, ``null`` when interpolation did not run.

    Every field but ``interpolated`` defaults to ``None`` and NONE of them defaults to
    ``0``. ``interpolated`` is required and has no default, so a caller cannot build
    this block without stating whether the pass ran -- which is what makes every
    ``null`` below unambiguous rather than merely absent-ish.

    The figures are the nineteen keys ``engine.interpolate_positions`` returns, and
    they are DB-WIDE (D-56): ``interpolate_positions`` walks every ``has_track = 1``
    session and its final queries carry no ``session_id`` filter. They are reachable
    from :class:`DbTotalsBlock`, which is the block labelled for that scope, and from
    :class:`IngestReport.interpolation`, which is the same figures surfaced at the top
    level because D-55 is about them specifically. The two are held in agreement by
    :meth:`IngestReport._interpolation_agrees_with_db_totals`, so there is no way to
    publish a report whose two copies disagree.

    **Why ``0`` is rejected here and not merely discouraged.** Under
    ``--no-interpolate``, ``gaps`` normalized to ``0`` reads as "the pass ran and found
    no gaps in the track" -- a positive claim about a clean GPS trace. The truth is
    that nothing was measured. ``err_min_m`` normalized to ``0`` reads as "some
    sighting was positioned with a zero-metre error radius", which is the strongest
    possible claim about a fix that does not exist. Both are the map lying about what
    it knows, which is the one failure this project treats as fatal.
    """

    interpolated: bool

    # The six gate counters from `interpolate_positions`' `grand` accumulator.
    gaps: int | None = None
    gaps_used: int | None = None
    skipped_len: int | None = None
    skipped_speed: int | None = None
    skipped_twisty: int | None = None
    upgraded: int | None = None

    # The post-pass positioning tally, DB-wide.
    sightings: int | None = None
    track: int | None = None
    interp: int | None = None
    none: int | None = None
    pct_track: float | None = None
    pct_interp: float | None = None
    pct_none: float | None = None

    # The error radii. These are ALREADY null in the CLI's own `--json` when nothing
    # was interpolated (02-02's second trap), so here they carry null for two distinct
    # reasons -- the pass did not run, or it ran and upgraded nothing -- and
    # `interpolated` is the only thing that tells them apart.
    err_min_m: float | None = None
    err_avg_m: float | None = None
    err_max_m: float | None = None

    ap_estimates: int | None = None
    ap_estimates_track: int | None = None
    ap_estimates_interp: int | None = None


class DbTotalsBlock(InterpolationBlock):
    """The DB-wide block: the six DB-wide ingest keys plus the whole interpolation dict.

    **The inheritance IS the flattening, expressed as a type.** ``cli.split_scopes``
    builds ``db_totals`` as ``DB_WIDE_INGEST_KEYS`` taken off ``ingest_session``'s
    return, then ``.update(interp_stats)`` merging the ENTIRE
    ``interpolate_positions`` dict in whole (its keys are unique against the six, so
    nothing is shadowed). Subclassing :class:`InterpolationBlock` reproduces that in
    one line instead of restating nineteen field declarations that could drift from
    it.

    The six ingest keys are REQUIRED and not nullable: ``ingest_session`` always
    returns them, on every run, with or without ``--no-interpolate``. A missing one is
    a real error and must raise rather than serialize as ``null`` -- ``null`` here
    means "interpolation did not run", and lending that meaning to a vendor tally
    would make the one signal this module publishes ambiguous.

    Nothing in this block is ever merged into :class:`SessionBlock`. Presenting a DB
    total as the session's own figure is ``T-02-15``, and the measurement behind it is
    in ``cli.session_position_counts``' docstring: adding a second session moves
    the DB-wide ``sightings`` and ``ap_estimates`` totals while the
    first session's own figures do not move at all.

    **``native`` / ``pct_native`` (BE-WR-05)** are PROWL's DB-wide native tier, added
    beside the engine's partition by ``cli.split_scopes``, the same owner the CLI
    report uses, so the tiers add up to ``sightings`` on a mixed database on both
    surfaces. They are ABSENT, never null, on an airodump-only database (24-04: the
    keys appear only when native > 0), so that payload is unchanged byte for byte.
    """

    locally_admin_aps: int
    top_vendors: dict[str, int]
    vendor_resolved: int
    vendor_locally_admin: int
    vendor_unresolved: int
    vendor_total: int

    native: int | None = Field(default=None, exclude_if=lambda v: v is None)
    pct_native: float | None = Field(default=None, exclude_if=lambda v: v is None)


class SessionBlock(BaseModel):
    """This session's own figures, and nothing the whole database contributed to (D-56).

    The nineteen keys ``ingest_session`` returns that are NOT in
    ``cli.DB_WIDE_INGEST_KEYS``, plus the six new keys
    ``cli.session_position_counts`` adds by re-querying this session's positioning
    tiers with a ``WHERE session_id = ?`` filter the DB-wide stats structurally cannot
    provide. ``session_id`` is in both and is one field here, as it is one key in the
    CLI's own merged dict.

    ``pct_track`` is deliberately NOT duplicated from the positioning re-query:
    ``ingest_session`` already supplies it and it is arithmetically the same number,
    because interpolation only upgrades ``pos_source = 'none'`` rows and so cannot
    move the track count. Two roundings of one quantity is the thing to avoid.

    Every field here is required. These are counts of things that were read, and a
    count that could not be taken is a structural failure of the ingest, not an
    unknown to be rendered as ``null``.
    """

    session_id: int
    session_key: str
    runs: int
    stub_runs: int
    files: int
    files_verified: int
    files_mismatch: int
    gps_fixes: int
    aps: int
    self_aps: int
    hidden_aps: int
    security: dict[str, int]
    clients: int
    randomized_clients: int
    clients_with_probes: int
    sightings: int
    positioned_track: int
    pct_track: float
    ap_estimates: int

    # From `cli.session_position_counts`, session-scoped by construction.
    has_track: bool
    track: int
    interp: int
    none: int
    pct_interp: float
    pct_none: float
    # WR-05, additive: Kismet sightings carry pos_source = 'native'. Defaults keep an
    # airodump session's block valid for callers that do not supply them.
    native: int = 0
    pct_native: float = 0.0


class ThresholdsBlock(BaseModel):
    """The three interpolation gates in effect for this run (D-30).

    The thresholds are not persisted, so echoing them is the only provenance a reader
    gets for which gates produced these numbers. Exactly the three keys the CLI's
    ``--json`` ``thresholds`` object carries.
    """

    max_gap: float
    max_implied_mph: float
    straight: float


class BeaconCounts(BaseModel):
    """The D-134 beacon parse figures for this session (Phase 07.1).

    Exactly the five keys ``prowl_beacons.parse_session_beacons`` returns in its
    ``counts`` dict; ``tests/test_beacon_hook_api.py`` asserts the field set equals
    the keys of a real ref-drive parse, so the two cannot drift.

    The counts are SESSION-scoped, yet they live at the top level of
    :class:`IngestReport` rather than inside :class:`SessionBlock`, because
    ``SessionBlock``'s field set is pinned in both directions to the engine's own
    partition via ``cli.split_scopes`` (Pitfall 5). A beacon figure there would be a
    key the engine never returns.

    ``IngestReport.beacons`` is ``null`` when the parse did not complete; a warning
    in the same response says why (D-132). ``null`` is never written as zeros.
    """

    parsed: int
    plausible: int
    implausible: int
    no_beacon: int
    multi_sample: int


class ServedCounts(BaseModel):
    """What the read layer serves for a session (D-339): placeholders excluded from ``aps``.

    Produced by ``cli.served_counts`` for both the CLI and ``POST /ingest``, so the two
    cannot disagree. Counts only.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    aps: int
    placeholder_aps: int
    placeholder_stations: int


class KismetTypeRow(BaseModel):
    """One Kismet device type's disposition (D-556 / D-557 / D-560).

    ``kismet_type`` is capture-derived text and arrives already passed through
    ``escape_capture`` (KIS-10). ``reason`` is a fixed string from
    ``engine.kismet``'s type table, null for types that were ingested.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    kismet_type: str
    destination: str
    reason: str | None
    warn: bool
    devices: int
    located: int
    packets: int


class KismetBlock(BaseModel):
    """The Kismet disclosure for a Kismet session (D-556 / D-557 / D-560).

    Counts plus escaped labels only: no MAC, ESSID or coordinate. Produced by
    ``cli.kismet_report_block`` for both the CLI and ``POST /ingest``. Top-level on
    :class:`IngestReport`, never inside ``SessionBlock`` (Pitfall 8).
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    kismet_version: str
    db_version: int
    devices: int
    aps: int
    clients: int
    not_ingested: int
    located_aps: int
    located_clients: int
    not_located: int
    sightings: int
    sightings_ap: int
    sightings_client: int
    sightings_unlocated_devices: int
    packets: int
    packets_not_ingested: int
    packets_no_device: int
    macs_no_device: int
    packets_zero_mac: int
    packets_no_position: int
    types: list[KismetTypeRow]
    interpolation: Literal["not_run"]
    beacons: Literal["not_applicable"]


class IngestReport(BaseModel):
    """The ``POST /ingest`` response body: the CLI's report as a typed object.

    Carries the D-56 two-block split intact (``session`` and ``db_totals`` as
    separately labelled objects), the D-55 interpolation block, the tier-1 warning
    array ``cli.data_quality_warnings`` produces, and -- per D-54 -- the CLI exit
    ``tier`` as an explicit field.

    **Why ``tier`` is a field and not read off the HTTP status.** D-54 maps the three
    tiers onto HTTP non-injectively on purpose: tier 0 and tier 1 BOTH return 200,
    because the rows landed either way and a 4xx would invite a retry into the
    ``session_key`` UNIQUE constraint. The status therefore cannot be inverted back
    into a tier, so CLI/API parity would be unassertable without this field.
    """

    session_key: str
    tier: int
    session: SessionBlock
    db_totals: DbTotalsBlock
    interpolation: InterpolationBlock
    thresholds: ThresholdsBlock
    warnings: list[str] = []
    # 07.1 D-134: REQUIRED and nullable -- always present, null when the beacon
    # parse did not complete. No default, so no caller can build a report that is
    # silent about whether beacons were parsed.
    beacons: BeaconCounts | None
    # Phase 13 (D-339): REQUIRED, no default (D-134 style), so no caller can build a
    # report silent about the served figures. Top-level, never inside `session`.
    served: ServedCounts
    # Phase 23 (D-556): REQUIRED and nullable, top-level, never inside `session`
    # (D-134 precedent). null for every airodump ingest; a KismetBlock for Kismet.
    kismet: KismetBlock | None

    @field_validator("tier")
    @classmethod
    def _tier_is_a_cli_exit_tier(cls, value):
        """``tier`` holds one of ``cli``'s three exit codes, checked against ``cli`` itself.

        Not a ``Literal[0, 1, 2]``: that would be a fourth copy of the tier values,
        and D-54's whole point is that the CLI's tiers are the authority the API
        echoes rather than a parallel vocabulary.
        """
        if value not in CLI_EXIT_TIERS:
            raise ValueError(
                f"tier {value!r} is not one of cli's exit tiers {CLI_EXIT_TIERS}"
            )
        return value

    @model_validator(mode="after")
    def _interpolation_agrees_with_db_totals(self):
        """The top-level interpolation block equals ``db_totals``' interpolation fields.

        ``db_totals`` carries the interpolation figures because ``split_scopes``
        flattens them there, and ``interpolation`` carries them because D-55 is about
        them specifically and a consumer should not have to know that interpolation is
        DB-wide in order to find the flag. Two copies of one quantity is exactly the
        hazard ``SessionBlock``'s ``pct_track`` note names, so they are checked equal
        here rather than merely intended equal -- a report whose two copies disagreed
        would be a response that contradicts itself about whether interpolation ran.
        """
        for name in InterpolationBlock.model_fields:
            mine, theirs = getattr(self.interpolation, name), getattr(self.db_totals, name)
            if mine != theirs:
                raise ValueError(
                    f"interpolation.{name} is {mine!r} but db_totals.{name} is"
                    f" {theirs!r}; the two copies of the interpolation figures must"
                    " agree (D-55)"
                )
        return self


class IntegritySummary(BaseModel):
    """The integrity badge's two numbers, and the raw tally behind them.

    ``verified / verifiable`` is the badge; ``files`` is the raw ``source_file`` row
    count and is NOT the denominator. Measured on the fixture: 8 rows, 7 ``verified``,
    the eighth being the ``.sha256`` manifest recorded ``not_listed`` -- a manifest
    cannot list its own hash. ``verified / files`` renders ``7/8`` and reads as though
    a file FAILED verification, contradicting spec section 8.1's approved wireframe of
    ``7/7`` (``T-03-37``). Both numbers are carried so neither can stand in for the
    other, and ``by_integrity`` keeps the ``not_listed`` row visible.
    """

    by_integrity: dict[str, int]
    verified: int
    verifiable: int
    files: int


class PositioningBlock(BaseModel):
    """This session's positioning tiers and the share of its sightings that are located.

    ``pct_track`` is the TRUSTED share alone and ``percent_located`` is
    ``(track + interp + native) / sightings`` -- both are shown, precisely so a flagged
    estimate is never read as a trusted fix. Session-scoped (D-56): the tiers come
    from ``cli.session_position_counts``, never from a DB-wide return relabelled.

    ``native`` / ``pct_native`` are Kismet's own GPS fix tier. REQUIRED, no default, so
    a payload that drops native fails loudly (Pitfall 3); ``located`` and
    ``percent_located`` include native.
    """

    session_id: int
    has_track: bool
    sightings: int
    track: int
    interp: int
    native: int
    pct_native: float
    none: int
    located: int
    pct_track: float
    pct_interp: float
    pct_none: float
    percent_located: float


class Summary(BaseModel):
    """SESS-01's metric row: every figure is DB-WIDE, and none of them is ``| None``.

    **Read this beside ``SessionCard`` below, because the two models apply the SAME
    rule to opposite cases and the difference is easy to misread as an oversight.**
    ``SessionCard``'s nullable fields are D-55's UNKNOWNS: nothing recorded the
    drive's duration, so a ``0`` there would be the card asserting the drive took no
    time. Every figure HERE is a DERIVED zero: a genuine ``count(*)`` over an empty
    set, whose answer on a fresh database really is zero (D-08). So these fields are
    plain ``int`` / ``float`` with no ``| None`` and no default -- adding one would
    say "this might be unknown" about a quantity that never can be -- and the metric
    row renders those zeros rather than hiding itself.

    ``aps`` and ``clients`` are DISTINCT DB-wide counts (D-06): the engine
    deduplicates both across sessions, so an AP seen on three drives counts once
    here, and the UI labels them ``Unique APs`` / ``Unique clients`` so the number
    cannot be misread. They are NOT the sum of the session cards' ``aps``.

    ``gps_coverage`` is ``(track + interp + native) / sightings`` (Phase 24:
    Kismet's native fixes count in the numerator), and ``native``, ``pct_native``,
    ``pct_track`` and ``pct_interp`` are carried BESIDE it rather than folded into it (D-07), for the
    reason ``PositioningBlock`` records one scope down: a flagged estimate must never
    be read as a trusted fix. The scope is the only difference between the two models
    -- session-scoped there, DB-wide here -- and they are separate classes on separate
    routes precisely so no reading of one can be taken for the other (D-56/T-02-15).

    ``sessions_without_track`` is the count of airodump sessions with
    ``has_track = 0`` (D-313, amended by D-605): the sessions the coverage headline
    cannot speak for. A session with no GPS track positions nothing -- on airodump; a
    Kismet session is placed natively at Kismet's own GPS fix, so it is not counted
    (FE-WR-03). A derived zero like its siblings, so it too is a plain ``int``.

    ``collector_kinds`` is the sorted capture families present (``airodump``,
    ``kismet``), derived from source_file names, so the headline can state its base.
    ``native`` / ``pct_native`` / ``collector_kinds`` are required, no default.

    ADDED BY PHASE 17 (revision 1): ``snapshots_kept`` is not a figure about captured
    data; it is this database's snapshot retention (limits.SNAPSHOTS_KEPT, D-408),
    DB-wide by nature, carried here so the delete dialog's footnote can show a
    server-supplied count the moment it opens (UI-SPEC section 3). It never belongs
    on a SessionCard (D-56).
    """

    sessions: int
    aps: int
    clients: int
    sightings: int
    track: int
    interp: int
    native: int
    gps_coverage: float
    pct_track: float
    pct_interp: float
    pct_native: float
    sessions_without_track: int
    collector_kinds: list[str]
    snapshots_kept: int

    @field_validator("collector_kinds")
    @classmethod
    def _kinds_are_collector_kinds(cls, value):
        """Every entry is one of ``prowl_collectors.COLLECTOR_KINDS`` (not a Literal copy)."""
        for kind in value:
            if kind not in prowl_collectors.COLLECTOR_KINDS:
                raise ValueError("collector kind is not one of COLLECTOR_KINDS")
        return value


class CardKismetRemainderRow(BaseModel):
    """One remainder disposition on a Kismet card (D-593, BE-WR-04): a type, one stored
    reason and its device count.

    Counts plus escaped labels only: no MAC, ESSID or coordinate.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    kismet_type: str
    label: str
    devices: int
    reason: str | None


class CardKismetBlock(BaseModel):
    """The Kismet block of a session card (D-577 / D-593).

    Counts plus escaped labels only: no MAC, ESSID or coordinate. ``None`` on the card
    of an airodump session. ``remainder`` holds one row per (type, reason) (BE-WR-04),
    sorted by the type's total devices descending, then label, then the row's devices
    descending, then reason (NULL last), so a type's rows are adjacent.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    logged_packets: int
    aps_located: int
    aps_total: int
    remainder: list[CardKismetRemainderRow]
    remainder_total: int


class _FieldStateModel(BaseModel):
    """The shared shape of a three-state field (D-622): value, n/a or unknown.

    Every check reads ``backend/field_state.py`` itself, never a copy, so a state or a
    reason added there is accepted here and one removed there is refused here.
    Subclasses name the value check and the unknown vocabulary.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    #: The unknown reasons this field may carry (set by the subclass).
    unknown_reasons: ClassVar[tuple] = ()

    @classmethod
    def _value_ok(cls, value):
        raise NotImplementedError

    @model_validator(mode="after")
    def _state_is_consistent(self):
        if self.state not in field_state.FIELD_STATES:
            raise ValueError("state is not one of field_state.FIELD_STATES")
        if self.state == "value":
            if self.reason is not None:
                raise ValueError("a value state carries no reason")
            if self.value is None or not self._value_ok(self.value):
                raise ValueError("value is not valid for this field")
            return self
        if self.value is not None:
            raise ValueError("only a value state carries a value")
        if self.state == "na":
            if self.reason not in prowl_collectors.COLLECTOR_KINDS:
                raise ValueError("an n/a reason names a collector in COLLECTOR_KINDS")
        elif self.reason not in self.unknown_reasons:
            raise ValueError("unknown reason is not in this field's vocabulary")
        return self


class PmfState(_FieldStateModel):
    """Management-frame protection of one network, in three states (D-608, D-622).

    The value is one of ``field_state.PMF_VALUE_KEYS``; an unknown carries a reason from
    ``field_state.PMF_UNKNOWN_REASONS``. Never a blank: a missing beacon is "unknown",
    not "absent".
    """

    state: str
    value: Any
    reason: str | None

    unknown_reasons = field_state.PMF_UNKNOWN_REASONS

    @classmethod
    def _value_ok(cls, value):
        return isinstance(value, str) and value in field_state.PMF_VALUE_KEYS


class ErrBasisState(_FieldStateModel):
    """What an error radius rests on, in three states (XCK-03, D-641, D-642).

    The value is one of ``crosscheck.ERR_BASIS_VALUES`` (tested, session_p95,
    floor_untested, floor_no_route) or ``"interpolation"`` (the engine's own radius on an
    interpolated airodump position). ``na`` names the row's collector (a measured or
    unpositioned row has no radius to explain); ``unknown`` carries
    ``not_cross_checked`` for a native position whose cross-check has not run.
    """

    state: str
    value: Any
    reason: str | None

    unknown_reasons = field_state.CROSSCHECK_UNKNOWN_REASONS

    @classmethod
    def _value_ok(cls, value):
        return isinstance(value, str) and (
            value in crosscheck.ERR_BASIS_VALUES or value == "interpolation"
        )


class MobileState(_FieldStateModel):
    """Whether a Kismet device moved more than the mobile threshold, in three states (D-618).

    The value is a bool; an unknown carries a reason from
    ``field_state.MOBILE_UNKNOWN_REASONS``.
    """

    state: str
    value: Any
    reason: str | None

    unknown_reasons = field_state.MOBILE_UNKNOWN_REASONS

    @classmethod
    def _value_ok(cls, value):
        return isinstance(value, bool)


class SpanState(_FieldStateModel):
    """The diagonal of a Kismet device's location box, in metres, in three states (D-618).

    The value is a finite, non-negative float of raw metres (the display rule is applied by
    the UI); an unknown shares Mobile's reasons.
    """

    state: str
    value: Any
    reason: str | None

    unknown_reasons = field_state.MOBILE_UNKNOWN_REASONS

    @classmethod
    def _value_ok(cls, value):
        return (
            isinstance(value, float)
            and not isinstance(value, bool)
            and math.isfinite(value)
            and value >= 0
        )


class CardAlertItem(BaseModel):
    """One Kismet alert on a card (D-615): header, class and time only.

    The alert addresses are never selected, served or exported. ``header`` and
    ``alert_class`` are served RAW; every sink escapes them once.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    header: str
    alert_class: str
    t: float


class CardKismetAlerts(BaseModel):
    """Kismet's own alert count on a session card, in three states (NAT-05, D-616).

    ``value``: ``non_system`` (class other than SYSTEM), ``system`` and ``items`` in time
    order, a real measured zero included. ``na`` (reason ``airodump``) and ``unknown``
    (``pre_v3`` or ``no_alerts_table``) carry no counts.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    state: str
    reason: str | None
    non_system: int | None
    system: int | None
    items: list[CardAlertItem] | None

    @model_validator(mode="after")
    def _state_is_consistent(self):
        if self.state not in field_state.FIELD_STATES:
            raise ValueError("state is not one of field_state.FIELD_STATES")
        if self.state == "value":
            if self.reason is not None:
                raise ValueError("a value state carries no reason")
            for n in (self.non_system, self.system):
                if not isinstance(n, int) or isinstance(n, bool) or n < 0:
                    raise ValueError("a value state carries non-negative counts")
            if self.items is None:
                raise ValueError("a value state carries an items list")
            return self
        if (self.non_system, self.system, self.items) != (None, None, None):
            raise ValueError("only a value state carries counts or items")
        if self.state == "na":
            if self.reason not in prowl_collectors.COLLECTOR_KINDS:
                raise ValueError("an n/a reason names a collector in COLLECTOR_KINDS")
        elif self.reason not in field_state.ALERTS_UNKNOWN_REASONS:
            raise ValueError("unknown reason is not in the alerts vocabulary")
        return self


class CardPositionCheckAp(BaseModel):
    """AP figures of the native-vs-track cross-check on a card (XCK-01); counts and metres."""

    model_config = ConfigDict(extra="forbid", strict=True)

    population: int
    tested: int
    no_fix: int
    no_fix_time: int
    no_track_near: int
    outside_track_window: int
    no_route: int
    residual_p50_m: float | None
    residual_p95_m: float | None
    residual_max_m: float | None
    offset_n: int
    offset_p5_s: float | None
    offset_p50_s: float | None
    offset_p95_s: float | None
    offset_too_large: bool
    #: Tested APs left out of the offset because the track logged no speed (26 review WR-02).
    offset_no_speed: int
    timejoin_p50_m: float | None


class CardPositionCheckClients(BaseModel):
    """Client figures: served, not shown on the card (D-652)."""

    model_config = ConfigDict(extra="forbid", strict=True)

    tested: int
    no_fix: int
    untested_other: int
    residual_p50_m: float | None
    residual_p95_m: float | None
    residual_max_m: float | None
    offset_n: int
    offset_p50_s: float | None


class CardPositionCheckConstants(BaseModel):
    """The locked cross-check constants the verdict was derived from (D-649, D-650)."""

    model_config = ConfigDict(extra="forbid", strict=True)

    window_s: float
    speed_floor_ms: float
    floor_m: float
    outlier_m: float
    agrees_p95_m: float
    partly_p95_m: float
    min_tested: int


CROSSCHECK_VERDICTS = ("agrees", "partly", "disagrees", "too_few")


class CardPositionCheck(BaseModel):
    """Kismet's own fixes checked against the session's GPS route, in three states (XCK-01).

    ``value`` carries a verdict and the three blocks; ``na`` (reason a collector in
    COLLECTOR_KINDS, or ``no_route``) and ``unknown`` (``not_cross_checked``) carry none.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    state: str
    reason: str | None
    verdict: str | None
    ap: CardPositionCheckAp | None
    clients: CardPositionCheckClients | None
    constants: CardPositionCheckConstants | None

    @model_validator(mode="after")
    def _state_is_consistent(self):
        if self.state not in field_state.FIELD_STATES:
            raise ValueError("state is not one of field_state.FIELD_STATES")
        blocks = (self.ap, self.clients, self.constants)
        if self.state == "value":
            if self.reason is not None:
                raise ValueError("a value state carries no reason")
            if self.verdict not in CROSSCHECK_VERDICTS:
                raise ValueError("a value state carries a verdict from CROSSCHECK_VERDICTS")
            if any(b is None for b in blocks):
                raise ValueError("a value state carries ap, clients and constants")
            return self
        if self.verdict is not None or any(b is not None for b in blocks):
            raise ValueError("only a value state carries a verdict or figures")
        if self.state == "na":
            if (
                self.reason not in prowl_collectors.COLLECTOR_KINDS
                and self.reason != field_state.NO_ROUTE_NA
            ):
                raise ValueError("an n/a reason names a collector or no_route")
        elif self.reason not in field_state.CROSSCHECK_UNKNOWN_REASONS:
            raise ValueError("unknown reason is not in the cross-check vocabulary")
        return self


class SessionCard(BaseModel):
    """API-04's session card: every field spec section 8.1's wireframe renders.

    **D-55's principle applies outside the interpolation block too.** Three of these
    fields are unknown for a real, reachable case -- a legacy folder with no ``.meta``
    leaves ``start_utc``, ``end_utc``, ``collector`` and ``tz_offset_min`` NULL -- and
    each is ``| None`` with no ``0`` default. A ``0`` duration is the card asserting
    the drive took no time, and a ``local_start`` filled in from the UTC value would
    tell a reader they drove at a time they did not (``T-03-36``).

    ``distance_driven_m`` is the one derived figure that is correctly ``0.0`` rather
    than ``null`` when there is nothing to sum: the haversine walk over fewer than two
    fixes is a sum over an empty set of segments, which is a derived zero and not an
    unknown. It stays ``| None`` in the type so a future caller that genuinely cannot
    compute it has somewhere honest to say so.

    The thirteen wireframe fields map here as: ``name``; ``local_start``;
    ``duration_s``; ``distance_driven_m``; ``integrity``; ``collector``; ``aps``;
    ``aps_5ghz``; ``clients``; ``airodump_restarts``; ``gps_gaps``;
    ``positioning.percent_located``; ``gps_fixes``. Nothing DB-wide is merged in.
    """

    session_id: int
    session_key: str
    name: str
    # The operator's display label (D-397), or null. ``name`` already carries the
    # display name; this tells the card whether to show the session_key line (D-416).
    session_label: str | None
    collector: str | None = None
    start_utc: str | None = None
    end_utc: str | None = None
    tz_offset_min: int | None = None
    ingested_utc: str | None = None
    has_track: bool

    local_start: str | None = None
    duration_s: float | None = None
    distance_driven_m: float | None = None
    gps_gaps: int | None = None
    airodump_restarts: int | None = None

    # D-574: the collector family from the recorded capture file names, never parsed
    # from ``collector``. D-587: why ``local_start`` is null. D-577: Kismet-only block.
    collector_kind: str | None
    local_start_reason: Literal["no_meta", "meta_without_start", "meta_offset_unusable"] | None
    kismet: CardKismetBlock | None
    # NAT-05 / D-616: Kismet's own alerts, in three states; required on every card.
    kismet_alerts: CardKismetAlerts
    # XCK-01 / XCK-02: Kismet's own fixes vs the GPS route; required on every card.
    position_check: CardPositionCheck

    aps: int
    aps_5ghz: int
    clients: int
    gps_fixes: int

    @field_validator("collector_kind")
    @classmethod
    def _collector_kind_is_a_known_family(cls, value):
        """Checked against ``prowl_collectors.COLLECTOR_KINDS`` itself, never a copy."""
        if value is not None and value not in prowl_collectors.COLLECTOR_KINDS:
            raise ValueError("collector_kind is not one of COLLECTOR_KINDS")
        return value

    # AMENDED BY PHASE 13 (D-339/D-347/D-352): what ``aps`` omits is counted here.
    # ``clients`` still includes the placeholder-filed stations (D-346).
    placeholder_aps: int
    placeholder_stations: int
    placeholder_bssids: list[str]

    integrity: IntegritySummary
    positioning: PositioningBlock


def _check_bucket(value):
    """``value`` is one of ``pqc.PQC_BUCKETS``, checked against the tuple itself."""
    if value not in pqc.PQC_BUCKETS:
        raise ValueError(f"pqc bucket {value!r} is not one of pqc.PQC_BUCKETS {pqc.PQC_BUCKETS}")
    return value


class PqcAkm(BaseModel):
    """One advertised AKM: the beacon selector or the airodump token, and its kind.

    ``kind`` is validated against ``pqc.AKM_KINDS`` itself, never a ``Literal`` copy.
    ``selector`` is set when the beacon IE decided, ``token`` when the CSV did; the
    other is ``null``, always present (D-55). ``name`` is ``null`` for an AKM the rule
    does not recognise.
    """

    selector: str | None
    token: str | None
    name: str | None
    kind: str

    @field_validator("kind")
    @classmethod
    def _kind_is_an_akm_kind(cls, value):
        """``kind`` is one of ``pqc.AKM_KINDS``, checked against the tuple."""
        if value not in pqc.AKM_KINDS:
            raise ValueError(f"akm kind {value!r} is not one of pqc.AKM_KINDS {pqc.AKM_KINDS}")
        return value


class PqcCipher(BaseModel):
    """One offered pairwise cipher. ``broken`` is ``null`` when the rule does not know it."""

    selector: str | None
    token: str | None
    name: str | None
    broken: bool | None


class PqcDisagreement(BaseModel):
    """D-152: the CSV bucket differs from the beacon bucket that decided. Reported, not hidden."""

    csv_bucket: str
    ie_bucket: str

    @field_validator("csv_bucket", "ie_bucket")
    @classmethod
    def _bucket_is_a_pqc_bucket(cls, value):
        return _check_bucket(value)


class PqcVerdict(BaseModel):
    """One AP's post-quantum verdict in one session, as the table row carries it (PQC-01).

    **The verdict is decided by the server, once, by ``backend/pqc.classify`` (D-149)**,
    at read time from the stored CSV fields and this session's beacon IE. Nothing is
    stored, so a rule change needs no re-ingest and the browser only labels the bucket
    it is handed.

    **``bucket`` is validated against ``pqc.PQC_BUCKETS`` itself and ``source`` against
    ``pqc.PQC_SOURCES``**, not a ``Literal`` copy, for the :class:`Uptime` reason: a
    second spelled-out vocabulary is one that can drift from the rule's.

    The fields are exactly ``pqc.ROW_KEYS``. Every one is REQUIRED and the nullable ones
    are always present carrying ``null`` (D-55). ``privacy_raw`` / ``cipher_raw`` /
    ``auth_raw`` are airodump's CSV fields VERBATIM, and ``ie_kind``, the two selector
    lists and the raw RSN / WPA1 hex are this session's beacon IE verbatim, ``null``
    when this session holds no IE row (D-150, D-60). A row whose suites were never
    decoded still sends them while the CSV decides (WR-01, ``pqc._ie_decoded``).

    **PMF, group-management cipher and handshake facts are deliberately absent
    (D-164).** The verdict never depends on them, so they do not cross this boundary.
    """

    bucket: str
    bits: int | None
    bits_exact: bool | None
    nist: str | None
    source: str | None
    cause: str
    privacy_raw: str | None
    cipher_raw: str | None
    auth_raw: str | None
    ie_kind: str | None
    akm_selectors: list[str] | None
    pairwise_selectors: list[str] | None
    rsn_raw_hex: str | None
    wpa1_raw_hex: str | None

    @field_validator("bucket")
    @classmethod
    def _bucket_is_a_pqc_bucket(cls, value):
        return _check_bucket(value)

    @field_validator("source")
    @classmethod
    def _source_is_a_pqc_source(cls, value):
        """``source`` is ``null`` (no evidence) or one of ``pqc.PQC_SOURCES``."""
        if value is not None and value not in pqc.PQC_SOURCES:
            raise ValueError(
                f"pqc source {value!r} is not one of pqc.PQC_SOURCES {pqc.PQC_SOURCES}"
            )
        return value


class PqcDetail(PqcVerdict):
    """The detail surface of a verdict: exactly ``pqc.DETAIL_KEYS`` (D-150, D-151).

    ``backend/pqc.classify``'s dict IS this shape, unchanged. On top of the row fields
    it names the AKMs and pairwise ciphers that decided, the legacy ciphers offered
    beside a stronger one (D-147), the open path (D-148), every broken path, and a
    CSV / beacon disagreement (D-152). Decided from THIS observation's session's
    beacon IE only (D-56). PMF, group-management and handshake facts stay absent
    (D-164).
    """

    akms: list[PqcAkm]
    pairwise: list[PqcCipher]
    legacy_ciphers: list[str]
    open_path: bool
    broken_paths: list[str]
    disagreement: PqcDisagreement | None


class GeoCandidate(BaseModel):
    """One entity an uncertain verdict names: its USPS code and its name.

    The outside of the US is never a candidate: it travels as
    :attr:`GeoAttribution.includes_outside` (RESEARCH Pattern 5).
    """

    code: str
    name: str


class GeoAttribution(BaseModel):
    """One AP's geographic attribution in one session, as the table row carries it (GEO-01).

    **Decided by the server, at read time, by ``backend/geo.py`` (D-170)**, from this
    session's estimated position and its error. Nothing is stored, so a boundary-file or
    rule change needs no re-ingest and the browser only labels what it is handed.

    ``kind`` is the closed D-171 vocabulary ``geo.GEO_KINDS`` and ``cause`` is
    ``geo.GEO_CAUSES`` or ``null``, both **validated against the module tuples, never a
    ``Literal`` copy**, for the 07.2 :class:`PqcVerdict` reason: a second spelled-out
    vocabulary is one that can drift from the rule's.

    **``radius_m`` = ``position_err_m`` (or 0 when null) + ``tolerance_m``, and both components are sent**
    so a title can state the basis (D-172, D-182). ``position_err_m`` is ceiling-rounded
    server-side and equals the ``±N`` the expanded row shows (D-115); it is ``null`` for a
    measured fix, whose radius the engine never computed (D-61, D-55: null, never zero;
    WR-02), and ``radius_m`` is then the tolerance alone. An ``unknown`` verdict carries a
    ``cause`` and no figure (D-175, D-176):
    never a nearest-state guess, never a zero.

    **``position_in`` is every entity the position itself lies in** (WR-01, 07.3 code
    review): empty in none, one entry squarely inside, two on an exact state line. A title
    states containment from it, never from ``name`` being ``null``, which is ``null`` both
    in no entity and in two.

    The fields are exactly ``geo.ROW_KEYS``; every one is REQUIRED and the nullable ones
    are always present carrying ``null`` (D-55). **No coordinate crosses in this object.**
    """

    kind: str
    code: str | None
    name: str | None
    candidates: list[GeoCandidate]
    position_in: list[GeoCandidate]
    includes_outside: bool
    radius_m: int | None
    position_err_m: int | None
    tolerance_m: int | None
    cause: str | None

    @field_validator("kind")
    @classmethod
    def _kind_is_a_geo_kind(cls, value):
        """``kind`` is one of ``geo.GEO_KINDS``, checked against the tuple."""
        if value not in geo.GEO_KINDS:
            raise ValueError(f"geo kind {value!r} is not one of geo.GEO_KINDS {geo.GEO_KINDS}")
        return value

    @field_validator("cause")
    @classmethod
    def _cause_is_a_geo_cause(cls, value):
        """``cause`` is ``null`` (a placed verdict) or one of ``geo.GEO_CAUSES``."""
        if value is not None and value not in geo.GEO_CAUSES:
            raise ValueError(
                f"geo cause {value!r} is not one of geo.GEO_CAUSES {geo.GEO_CAUSES}"
            )
        return value


class NetworkRow(BaseModel):
    """One row of API-06's network table: everything spec section 8.2 renders.

    **``essid`` is ``str | None`` AND CARRIES NO DEFAULT, and the two halves of that
    are two different decisions.** Over a thousand of a capture's APs can carry a real
    empty string alongside ``hidden = 1`` -- a measured, populated state, not an
    absence -- and D-67 is that the empty string travels through UNTOUCHED: never
    coalesced to ``null``, never replaced by a ``"(hidden)"`` placeholder the
    frontend could not tell apart from an AP genuinely broadcasting that text. That
    is unchanged. What is new is that ``null`` is ACCEPTED as a second, DIFFERENT
    value, because ``engine/schema.sql:63`` declares ``ap_session.essid TEXT`` --
    nullable -- and a model narrower than the schema it reads rejects a row the
    database permits. It did: review finding CR-01 measured a single NULL taking
    down the ENTIRE page with a bare ``Internal Server Error`` that escaped all four
    registered handlers, because the failure happens while the response list is
    being built.

    **``null`` and ``""`` are not merged, and that is the whole reason the type
    widened instead of the query coalescing.** ``""`` means "this AP broadcast a
    blank name" (and ``hidden`` travels beside it saying so); ``null`` means "no
    name is recorded for this row at all". A ``coalesce(a.essid, '')`` in the
    projection would have made the 500 go away by turning the second fact into the
    first -- which is D-67's own objection, reached from the other side.
    ``networks_page`` still coalesces for the SEARCH PREDICATE only, where the
    alternative is ``str.casefold`` raising on ``None``.

    No default is declared, so the key is REQUIRED and is always present on the
    wire: an omitted key and a key holding ``null`` are different answers, and a
    default would let a caller build a row that silently lost its name.

    **``est_method`` is the engine's own vocabulary VERBATIM (D-60)** --
    ``strongest_sighting``, ``strongest_interp``, ``native_peak`` (Kismet's own GPS fix at the strongest packet) or ``null``. No translation layer
    and no prettier wording: the value a caller reads here greps straight back to
    the module that wrote it, and the frontend owns labelling and marker styling
    (spec section 8.2). A renamed tier would break that grep silently.

    **``err_m`` is ``null`` for a track-placed AP, because null is what the engine
    measured (D-61)** -- never a nominal GPS floor and never anything derived from
    ``pos_dt_s``. A native Kismet position now carries a radius derived from its
    track cross-check (plan 26-06, XCK-03, which supersedes D-571's "no radius"):
    ``err_basis`` says what it rests on, ``crosscheck_reason`` why an untested fix was
    not tested and ``radius_source_m`` the figure the radius came from. It is populated
    by ``queries.err_for_estimate`` and the native radius prefetch, never by this model.

    Every optional field is ALWAYS PRESENT carrying ``null``, never omitted and
    never given a ``0`` default, the convention ``SessionCard`` sets. ``channel`` is
    NULL on 85 rows -- the ``-1``-means-data-frames-only guardrail -- and ``vendor``
    on 45, where the offline OUI table knows no manufacturer. The four fields that
    cannot be unknown carry no default at all, so a caller cannot build a row that
    is silently missing them.

    **AMENDED BY PHASE 07.2 (D-149, D-150).** ``pqc`` is REQUIRED, with no default:
    every row carries this session's :class:`PqcVerdict`, decided at read time by
    ``backend/pqc.classify`` in ``queries.networks_page``. The three raw CSV security
    fields travel ONLY inside it, verbatim, beside the verdict they decided.

    **AMENDED BY PHASE 07.3 (D-170, D-172, D-175, D-176, D-182).** ``geo`` is REQUIRED,
    with no default: every row carries this session's :class:`GeoAttribution`, decided
    at read time by ``backend/geo.py`` through ``queries._geo_classifier``. It carries
    the radius with its basis, or the cause of an unknown, and no coordinate.
    """

    bssid: str
    essid: str | None
    hidden: bool
    is_self: bool
    locally_admin: bool

    channel: int | None = None
    band: str | None = None
    security_class: str | None = None
    vendor: str | None = None
    best_power: int | None = None
    first_seen_utc: float | None = None
    last_seen_utc: float | None = None

    est_lat: float | None = None
    est_lon: float | None = None
    est_method: str | None = None
    err_m: float | None = None
    # Plan 26-06 (XCK-03): what the radius rests on, and for a native position the
    # cross-check's reason and the figure the radius came from. REQUIRED state, no default.
    err_basis: ErrBasisState
    crosscheck_reason: str | None = None
    radius_source_m: float | None = None

    pqc: PqcVerdict
    geo: GeoAttribution

    # D-581: which collector supplied this row (from the capture file kind) and, for a
    # Kismet row, the device's original Kismet type (D-555); null on airodump rows.
    collector_kind: str | None
    kismet_type: str | None

    # Phase 25 (D-607, D-618): PMF, Mobile and span for both collectors, three states each,
    # from the row's own session. REQUIRED with no default so a row cannot lose them.
    pmf: PmfState
    mobile: MobileState
    span_m: SpanState

    @field_validator("collector_kind")
    @classmethod
    def _row_collector_kind_is_a_known_family(cls, value):
        """Checked against ``prowl_collectors.COLLECTOR_KINDS`` itself, never a copy."""
        if value is not None and value not in prowl_collectors.COLLECTOR_KINDS:
            raise ValueError("collector_kind is not one of COLLECTOR_KINDS")
        return value


class NetworkPage(BaseModel):
    """A page of :class:`NetworkRow` plus the count of rows matching the FILTERS.

    **``total`` is the number of rows the filters match, NOT the number returned.**
    Those two differ on every page but the last, and conflating them is how a table
    reports "50 networks" for a session holding thousands. It is computed by a SECOND
    statement rather than by a window function over the page, because a window
    count is evaluated over the rows the query returns: an offset past the end
    returns no rows, so the total comes back as 0 and the response asserts the
    filter matched nothing -- false, and shown at exactly the moment the operator
    is paging.

    Composed rather than flattened, following ``SessionDetail``: a reader takes
    rows off ``rows`` and the page's own arithmetic off ``total`` / ``limit`` /
    ``offset``, and no reading of this object confuses a row count for a row.
    """

    rows: list[NetworkRow]
    total: int
    limit: int
    offset: int
    #: WR-04 (code review 2026-10-01): ``len(pqc.PQC_SAFE_AKMS)``, the size of the
    #: rule's post-quantum allowlist (D-145 arm 6, ships empty). The browser's
    #: ``pqc_safe`` empty-state sentence renders only when this is 0 (D-149).
    pqc_safe_allowlist_size: int


class QueryRow(NetworkRow):
    """A query result row: a network-table row plus the session it came from (D-253, D-263)."""

    session_id: int
    session_key: str
    session_name: str


class QueryDisclosureSegment(BaseModel):
    """One thing a collector-specific condition could not test (PAR-05, D-624).

    ``scope`` "session": the whole session cannot test ``field`` (``rows`` is null).
    ``scope`` "row": ``rows`` access points in ``sessions`` sessions can not. ``reason`` is a
    ``field_state`` unknown reason, or the collector name when the collector cannot capture the
    field at all (n/a).
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    field: str
    scope: Literal["session", "row"]
    collector: str
    reason: str
    sessions: int
    rows: int | None

    @model_validator(mode="after")
    def _closed_vocabularies(self):
        if self.field not in query.COLLECTOR_SPECIFIC_FIELDS:
            raise ValueError("field is not collector-specific")
        if self.collector not in prowl_collectors.COLLECTOR_KINDS:
            raise ValueError("collector is not in COLLECTOR_KINDS")
        if (
            self.reason not in field_state.UNKNOWN_REASONS
            and self.reason not in prowl_collectors.COLLECTOR_KINDS
        ):
            raise ValueError("reason is not in the field_state vocabulary")
        if (self.scope == "row") != (self.rows is not None):
            raise ValueError("rows is set exactly for a row-level segment")
        return self


class QueryDisclosure(BaseModel):
    """The fields a query tested and what it could not test, per session and reason."""

    model_config = ConfigDict(extra="forbid", strict=True)

    fields: list[str]
    segments: list[QueryDisclosureSegment]


class QueryPage(BaseModel):
    """A page of :class:`QueryRow` with the match ``total`` and the unfiltered ``scope_total`` (D-253).

    ``disclosure`` is null unless the query uses a collector-specific field (PAR-05, D-624).
    """

    rows: list[QueryRow]
    total: int
    scope_total: int
    limit: int
    offset: int
    disclosure: QueryDisclosure | None = None


class QueryFieldSpec(BaseModel):
    """One allowlisted field as ``GET /query/fields`` serves it (D-254)."""

    key: str
    type: str
    ops: list[str]
    values: list[str] | None


class QuerySession(BaseModel):
    """A live session the ``session`` field may name (D-272)."""

    session_key: str
    name: str
    local_start: str | None


class QueryLimits(BaseModel):
    """The server's query limits, so the UI never keeps its own copy."""

    max_groups: int
    max_conditions: int
    max_value_chars: int
    max_query_bytes: int
    max_name_chars: int


class QueryColumn(BaseModel):
    """One result column and whether the server can sort by it."""

    id: str
    sortable: bool


class DeletedSessionRef(BaseModel):
    """A deleted session a refusal names: its key, display label and UTC deletion time (D-406)."""

    session_key: str
    label: str
    deleted_utc: str


class QueryFields(BaseModel):
    """``GET /query/fields``: the one server-side allowlist (D-254, D-258, D-272)."""

    version: int
    fields: list[QueryFieldSpec]
    sessions: list[QuerySession]
    state_names: dict[str, str]
    limits: QueryLimits
    columns: list[QueryColumn]
    sort_keys: list[str]
    default_sort: str
    default_dir: str
    deleted_sessions: list[DeletedSessionRef]


class ProbeTally(BaseModel):
    """One device's (or one session's) probe tally -- REDACTED BY DEFAULT.

    **``essids`` is ``null`` when redacted and NEVER ``[]`` (D-57, D-70).** An empty
    list is a positive claim that nothing was probed for; a withheld field must not
    read as a measured zero. That is D-55's principle applied to a redaction rather
    than to an unknown, and it is why the field carries a ``None`` default rather
    than a ``[]`` one -- a default of ``[]`` would make "withheld" and "measured
    none" the same JSON.

    **The field is always PRESENT, and ``redacted`` always states which form the
    caller received**, so no reader has to infer from a null whether it is holding a
    redaction or a measurement. Redaction itself lives in the data layer, as the
    DEFAULT VALUE of ``queries.probes``' parameter, not in this model: a response
    model cannot protect Phase 04's map GeoJSON, which is exactly the kind of
    non-model response that would fall outside such a guarantee.

    **AMENDED BY PHASE 07 (D-125).** *Original wording, no longer true:* "D-70: no
    probe-reveal affordance is exposed over HTTP in this phase, so in practice every
    ``essids`` served by a Phase 04 route is ``null``. The unredacted shape is typed
    here because the accessor can produce it for a local caller."

    *What is true now.* Exactly one HTTP affordance exists:
    ``GET /networks/{bssid}?reveal_probes=true``. Every other route, and that route
    without the opt-in, still serves ``essids`` as ``null`` with ``redacted`` true.
    With the opt-in, ``redacted`` is false and ``essids`` carries this unredacted
    shape -- which is why it was typed here from the start. No field changed.

    **AMENDED BY REVIEW FINDING WR-01 (phase 07).** *Wording above, no longer the whole
    truth:* "With the opt-in, ``redacted`` is false and ``essids`` carries this
    unredacted shape."

    *What is true now.* Under the opt-in, a NON-randomized client's tally has
    ``redacted: false`` and its names (or, having probed for nothing, ``probes: 0`` with
    ``essids`` null). A RANDOMIZED client's tally is ALWAYS ``redacted: true, essids:
    null`` with its true ``probes`` count, whatever the caller asked for (spec section
    11, TBL-05; enforced by ``queries._client_probe_tally``). So within one revealed
    observation, a client's ``redacted`` may be true while the observation's
    ``probes_redacted`` is false -- that is a correct response, not a server that
    ignored the parameter.
    """

    redacted: bool
    probes: int
    essids: list[dict[str, str]] | None = None


class ClientObservation(BaseModel):
    """One client associated with this AP in ONE session (D-69).

    Scoped by session AND by ``assoc_bssid``, never a flat cross-session union, for
    the same reason :class:`ApObservation` is an array element: a client that
    appeared on only one drive must not be reported as though it were present on
    both.

    **``randomized`` carries no default, because it cannot be unknown** -- the column
    is ``NOT NULL`` in ``engine/schema.sql`` and the engine derives it from the MAC's
    own locally-administered bit. ``mac`` likewise.

    **A randomized MAC gets NO OUI lookup, and that is the spec section 11
    guardrail, not a gap.** Measured on a real capture: most clients are
    randomized, and every one of them carries the engine's own literal
    ``"Locally administered (randomized)"`` in ``vendor`` rather than a real
    manufacturer -- the engine says plainly that no lookup was possible instead of
    leaving the field to be misread. ``vendor`` is still ``| None`` because a
    genuinely unresolved OUI is a separate, real case: 46 clients are NULL there, and
    all 46 are NON-randomized, so a null means "the offline OUI table knows this
    prefix by no name", never "randomized". The two absences are distinguishable,
    which is the point.

    ``probes`` is a :class:`ProbeTally` and not a bare count, so the caller is told
    which form it holds. A client that probed for nothing carries a tally of zero
    probes with ``essids`` null -- present and honest -- rather than an omitted key.
    """

    mac: str
    randomized: bool

    vendor: str | None = None
    best_power: int | None = None
    packets: int | None = None
    first_seen_utc: float | None = None
    last_seen_utc: float | None = None

    probes: ProbeTally

    # Phase 25 (D-619): Mobile and span from THIS observation's session, three states each.
    mobile: MobileState
    span_m: SpanState


class UptimeReading(BaseModel):
    """One DISTINCT TSF reading, quoted as evidence beside an uptime state (D-129).

    ``source`` is ``cap`` or ``netxml`` (a plain ``str``, so a future source prints
    verbatim). ``run`` is the capture run number, ``null`` when the reading carries
    none. ``tsf_us`` is ``null`` when the raw 64-bit TSF is at or above 2**63 and so
    cannot be held as a signed integer; ``tsf_hex`` (16 lowercase hex digits) is then
    the only form of the value. Every field is required, so a nullable one is
    always present carrying ``null``, never omitted.
    """

    source: str
    run: int | None
    tsf_us: int | None
    tsf_hex: str
    t_utc: float | None


# D-630: "na" is a collector fact (a Kismet capture holds no beacon timestamps), not a parse
# state, so prowl_beacons.UPTIME_STATES is not extended; the wire vocabulary adds it here.
UPTIME_WIRE_STATES = (*prowl_beacons.UPTIME_STATES, "na")


class Uptime(BaseModel):
    """One observation's AP-uptime fact from the beacon TSF (CAP-02, D-140..D-143 amended).

    **The state is decided by the server, once, by ``prowl_beacons.uptime_state``**,
    the same pure function the parse-time report counts call, so a report figure
    and a displayed row cannot disagree. Its precedence is not_parsed > no_beacon >
    implausible > disagree > estimate (D-143 as amended); the browser only labels
    the state it is handed and never infers one.

    **``state`` is validated against ``UPTIME_WIRE_STATES``** (``prowl_beacons.UPTIME_STATES``
    plus ``"na"``, D-630), not a ``Literal`` copy, for the ``IngestReport._tier_is_a_cli_exit_tier`` reason: a
    second spelled-out vocabulary is one that can drift from the rule's.

    ``uptime_s`` is set only for an estimate; ``verdict`` is ``unverified`` /
    ``consistent`` for an estimate and ``consistent`` or ``null`` for implausible.
    Both are REQUIRED and nullable: always present, never 0-defaulted (the D-55
    convention). ``readings`` is required too, with no default, so an observation
    can never silently claim "no evidence". ``bound_s`` is the server's
    ``PLAUSIBLE_TSF_MAX_S``, stated once so the frontend never holds the bound as a
    literal (D-126).

    **The RSN/WPA1 and handshake facts the parser also stores are deliberately
    absent (D-139).** Uptime never depends on them (D-144), and 7.1 renders none of
    them, so they do not cross this boundary.
    """

    state: str
    uptime_s: float | None
    samples: int
    verdict: str | None
    siblings_agree: int
    readings: list[UptimeReading]
    bound_s: float

    @field_validator("state")
    @classmethod
    def _state_is_an_uptime_state(cls, value):
        """``state`` is one of ``UPTIME_WIRE_STATES``, checked against the tuple."""
        if value not in UPTIME_WIRE_STATES:
            raise ValueError(
                f"uptime state {value!r} is not one of UPTIME_WIRE_STATES"
                f" {UPTIME_WIRE_STATES}"
            )
        return value


class ApObservation(BaseModel):
    """This AP as seen in ONE session: its own tier, radius, clients and probes.

    One element of :class:`NetworkDetail`'s array. Everything here is per-session by
    construction -- security class, band, channel, best power and position all come
    off that session's ``ap_session`` row -- which is what makes the array honest
    rather than decorative.

    **``essid`` is ``str``, not ``str | None``, and that typing IS D-67**, the same
    reason :class:`NetworkRow` carries it: over a thousand of a capture's APs can carry a
    real empty string alongside ``hidden = 1``, a measured populated state and not an
    absence. Nullable typing would invite a ``None`` that says "unknown ESSID" about
    a network whose ESSID is known to be empty, and a server-side ``"(hidden)"``
    placeholder would be worse -- the frontend could not tell it apart from an AP
    genuinely broadcasting that text.

    **``est_method`` is the engine's RAW vocabulary (D-60)** --
    ``strongest_sighting``, ``strongest_interp``, ``native_peak`` (Kismet's own GPS fix at the strongest packet) or ``null``. No translation and no
    prettier wording, so the value a caller reads greps straight back to
    ``engine/interpolate.py`` and cannot drift out of sync with the module that wrote
    it. The frontend owns labelling and marker styling.

    **``err_m`` is ``null`` for a track-placed AP because null is what the engine
    MEASURED (D-61).** A nominal GPS-accuracy floor was explicitly rejected, and so
    was a radius derived from ``pos_dt_s``: no reported radius may imply precision
    the validated engine did not compute. A native Kismet position carries a radius
    derived from its track cross-check, with ``err_basis``, ``crosscheck_reason`` and
    ``radius_source_m`` (plan 26-06, XCK-03, superseding D-571). It is populated by
    ``queries.err_for_estimate`` and the native radius state, never by this model.

    Every nullable field is ALWAYS PRESENT carrying ``null``, never omitted and never
    given a ``0`` default -- the convention :class:`SessionCard` sets. The fields
    that cannot be unknown (``session_id``, ``session_key``, ``session_name``,
    ``essid``, ``hidden``, ``is_self``) carry no default at all, so a caller cannot
    build an observation that is silently missing them. ``essid`` is REQUIRED but
    NULLABLE -- ``engine/schema.sql`` declares the column nullable, so ``null`` is a
    value this model must be able to carry, and it is a DIFFERENT value from the
    empty string an AP broadcasting a blank name stores (review finding CR-01; see
    :class:`NetworkRow` for the full weighing).

    ``probes_redacted`` restates, at the observation level, which form every nested
    :class:`ProbeTally` is in, so a reader scanning one observation does not have to
    open a client to find out. Its default is ``True`` -- the SAFE direction, matching
    ``queries.probes``' own parameter default -- so an observation constructed without
    it claims redaction rather than claiming a reveal that did not happen.

    **``uptime`` is REQUIRED, with no default (Phase 07.1, D-140/D-56).** Every
    observation states its own session's uptime fact, computed by
    ``queries._uptime_for`` from THAT session's samples only. A session that was
    never beacon-parsed says ``not_parsed`` rather than leaving the key out, so a
    missing field can never be mistaken for "this AP sent no beacon".

    **AMENDED BY PHASE 07.2 (D-149, D-150).** ``pqc`` is REQUIRED, with no default:
    every observation carries its :class:`PqcDetail`, computed by
    ``backend/pqc.classify`` from THAT session's CSV fields and beacon IE only (D-56),
    so a pre-7.1 session classifies from its CSV instead of leaving the key out.
    """

    session_id: int
    session_key: str
    session_name: str
    essid: str | None
    hidden: bool
    is_self: bool

    channel: int | None = None
    band: str | None = None
    security_class: str | None = None
    best_power: int | None = None
    first_seen_utc: float | None = None
    last_seen_utc: float | None = None

    est_lat: float | None = None
    est_lon: float | None = None
    est_method: str | None = None
    err_m: float | None = None
    # Plan 26-06 (XCK-03): what the radius rests on, and for a native position the
    # cross-check's reason and the figure the radius came from. REQUIRED state, no default.
    err_basis: ErrBasisState
    crosscheck_reason: str | None = None
    radius_source_m: float | None = None

    probes_redacted: bool = True
    clients: list[ClientObservation]
    uptime: Uptime
    pqc: PqcDetail

    # D-581: the collector family and, for Kismet, the device's original type (D-555).
    collector_kind: str | None
    kismet_type: str | None

    # Phase 25 (D-607, D-619): PMF, Mobile and span from THIS observation's session.
    pmf: PmfState
    mobile: MobileState
    span_m: SpanState

    @field_validator("collector_kind")
    @classmethod
    def _obs_collector_kind_is_a_known_family(cls, value):
        """Checked against ``prowl_collectors.COLLECTOR_KINDS`` itself, never a copy."""
        if value is not None and value not in prowl_collectors.COLLECTOR_KINDS:
            raise ValueError("collector_kind is not one of COLLECTOR_KINDS")
        return value


class NetworkDetail(BaseModel):
    """API-07's AP detail: the GLOBAL ``ap`` row plus an ARRAY of observations (D-68).

    **There is NO position field on this model, and its absence is the mitigation.**
    ``ap`` is keyed by BSSID globally while ``ap_session`` is per-session, so a BSSID
    seen on two drives has TWO securities, TWO powers and TWO positions. A single
    ``position`` / ``est_lat`` / ``est_method`` field here would have to pick one of
    them, and it would pick silently -- which is the map lying about where something
    was, reached by a different route than bad positioning. Leaving the field out
    makes winner-picking impossible at the SCHEMA level rather than merely
    discouraged by a docstring, and ``tests`` assert the absence.

    Composed, never flattened, following :class:`SessionDetail`'s nesting convention:
    a reader takes global facts off this object and per-session facts off an element
    of ``observations``, and no reading of it confuses the two scopes.

    ``locally_admin`` carries no default because ``ap.locally_admin`` is ``NOT NULL``
    in ``engine/schema.sql``; ``vendor`` is ``| None`` because the offline OUI table
    knows no manufacturer for some APs (measured), which is a real absence and
    not an error.

    An absent BSSID is signalled by the query returning nothing at all, so the route
    can 404 it; a BSSID that EXISTS but carries no position estimate is served as
    this model with null coordinates on its observations (D-71). Absent is not the
    same as unpositioned -- 404-ing an unpositioned AP would hide 255 real networks
    behind a "not found".
    """

    bssid: str
    locally_admin: bool

    vendor: str | None = None
    first_seen_utc: float | None = None
    last_seen_utc: float | None = None

    observations: list[ApObservation]

    # AMENDED BY PHASE 13 (D-341, R-13-2): the discriminator beside PlaceholderDetail's
    # ``True``. A real network is never a placeholder, and a client can tell by one key.
    placeholder: Literal[False] = False


class PlaceholderSession(BaseModel):
    """One session's stations filed under a placeholder BSSID (D-341, D-342).

    ``stations`` reuses :class:`ClientObservation`: no new station model. The server
    never calls these stations "associated clients" (D-344/D-345): the client labels
    them "not associated (null BSSID)". Their probe tallies go through the same
    redaction path as every other client (D-354, WR-01), so ``probes_redacted`` says
    whether the names were withheld.
    """

    session_id: int
    session_key: str
    session_name: str
    probes_redacted: bool
    stations: list[ClientObservation]


class PlaceholderDetail(BaseModel):
    """The detail answer for a placeholder BSSID: the pseudo-AP, never a network (D-341).

    **Every network-shaped field is absent, and the absence is the mitigation** (R-13-2).
    There is no ``vendor`` or ``locally_admin`` (an OUI lookup of an all-zero BSSID makes
    a pseudo-AP read as a manufacturer's device), no ``security`` or PQC verdict (an
    ``open`` chip would call the null BSSID an open network), no ``power`` or ``channel``
    or ``band`` (the engine's -1 dBm and channel -1 are sentinels, not readings), no
    ``essid`` or ``uptime``, no position, and no ``first_seen_utc`` / ``last_seen_utc``.
    ``placeholder`` is ``Literal[True]`` so a network detail cannot validate as this
    model.

    A database holding no row for the placeholder answers with ``sessions: []`` (D-342).
    """

    bssid: str
    placeholder: Literal[True]
    sessions: list[PlaceholderSession]


class TrackStateEntry(BaseModel):
    """One entry of a session's track-crossed set: a state, or the one outside entry (D-177).

    The fields are exactly ``geo.ENTRY_KEYS``, every one REQUIRED (D-55). ``outside`` is
    ``True`` exactly when ``code`` and ``name`` are ``null``: the outside entry names no
    state, and a state entry is never outside. The validator holds both directions so a
    payload cannot carry a coded "outside" entry or an uncoded state. ``near_boundary`` is
    ``True`` only when no track fix lay inside that state: a near-boundary fix that lies
    inside a state makes it entered (CR-01, 07.3 code review).
    """

    code: str | None
    name: str | None
    near_boundary: bool
    outside: bool

    @model_validator(mode="after")
    def _outside_iff_uncoded(self):
        """``outside`` <=> ``code is None and name is None``."""
        uncoded = self.code is None and self.name is None
        if self.outside != uncoded:
            raise ValueError(
                f"track entry outside={self.outside} but code={self.code!r},"
                f" name={self.name!r}: outside is True exactly when code and name are null"
            )
        return self


class TrackStates(BaseModel):
    """The SET of states a session's GPS track crossed, in order of first entry (D-177).

    Computed at read time by ``queries.track_states`` from ``gps_fix`` in ``t_utc``
    order through ``geo.track_set`` (the file tolerance only), never from AP positions.
    ``kind`` is validated against ``geo.TRACK_KINDS``, never a ``Literal`` copy; a
    trackless session is ``no_track`` with ``entries`` empty and every figure ``null``
    (D-176), never invented zeros.

    The fields are exactly ``geo.TRACK_KEYS``; every one is REQUIRED and the nullable
    ones are always present (D-55). **No coordinate crosses in this object**: state
    codes, names and counts only (T-07.3-18).
    """

    kind: str
    entries: list[TrackStateEntry]
    fixes: int | None
    near_boundary_fixes: int | None
    outside_fixes: int | None
    tolerance_m: int | None

    @field_validator("kind")
    @classmethod
    def _kind_is_a_track_kind(cls, value):
        """``kind`` is one of ``geo.TRACK_KINDS``, checked against the tuple."""
        if value not in geo.TRACK_KINDS:
            raise ValueError(
                f"track kind {value!r} is not one of geo.TRACK_KINDS {geo.TRACK_KINDS}"
            )
        return value


class SessionDetail(BaseModel):
    """API-05's session detail: the card, plus the two-block split, plus interpolation.

    The card is NESTED rather than flattened, and ``db_totals`` sits beside it under
    its own name rather than merged into it. That is D-56 at the response layer: a
    reader who takes a number off ``detail.card`` has a session figure and a reader
    who takes one off ``detail.db_totals`` has a database figure, and no reading of
    this object confuses the two.

    ``db_totals`` and ``interpolation`` are both ``| None`` because a detail response
    may legitimately be served without re-running an ingest: there is no DB-wide
    interpolation pass to report on a plain read, and D-55's own rule forbids
    inventing zeros to fill them.

    **AMENDED BY PHASE 07.3 (D-177, D-178).** ``track_states`` is the set of states the
    session's GPS track crossed. It lives BESIDE the card, not in it, so ``GET /sessions``
    (wireframe 8.1) never computes it and :class:`SessionCard` stays unchanged -- the
    reading the operator confirmed with "8.1 unchanged". Its default is ``None`` only
    because other builders of this model (the ingest response) do not compute it;
    ``GET /sessions/{id}`` always sends it.
    """

    card: SessionCard
    session: SessionBlock | None = None
    db_totals: DbTotalsBlock | None = None
    interpolation: InterpolationBlock | None = None
    track_states: TrackStates | None = None



# --- PHASE 07.4: the PQC posture payload (D-186..D-202, PQC-04 / PQC-05) -------------


def _check_keys(rows, expected, label):
    """The rows' keys equal ``expected`` in order; the error names the tuple checked."""
    keys = [row.key for row in rows]
    if keys != list(expected):
        raise ValueError(f"posture row keys {keys} are not {label} {tuple(expected)}")


def _check_parse_state(value):
    """``value`` is one of ``posture.PARSE_STATES``, checked against the tuple itself."""
    if value not in posture.PARSE_STATES:
        raise ValueError(
            f"parse state {value!r} is not one of posture.PARSE_STATES {posture.PARSE_STATES}"
        )
    return value


class PqcPostureBucketRow(BaseModel):
    """Card 1: one ``pqc.PQC_BUCKETS`` row over ALL APs (D-186, D-187.1).

    ``pct`` is computed by the server through ``queries._posture_pct`` (D-193); the
    browser formats it and never divides. It is ``null`` in a 0-AP session (D-204).
    """

    bucket: str
    count: int
    pct: float | None

    @field_validator("bucket")
    @classmethod
    def _bucket_is_a_pqc_bucket(cls, value):
        return _check_bucket(value)


class PqcPostureRow(BaseModel):
    """One keyed row over ALL APs. ``key`` is validated by the PARENT model, whose
    vocabulary differs per card."""

    key: str
    count: int
    pct: float | None


class PqcPostureSubsetRow(BaseModel):
    """One keyed row with a subset denominator and the all-APs denominator (D-186).

    The figures are ``null`` -- present, never ``0`` -- when the fact was not parsed for
    this session (D-194, D-55); ``pct_of_subset`` is also ``null`` on a row that is not
    a member of the subset (a "not captured" PMF row).
    """

    key: str
    count: int | None
    pct_of_subset: float | None
    pct_of_all: float | None


class PqcPostureAxis(BaseModel):
    """Card 2: the key-establishment axis and its public-key family split (D-187.2).

    ``rows`` are ``posture.AXIS_ROWS`` and ``families`` are ``pqc.AKM_FAMILIES``, in
    order, checked against the tuples themselves.
    """

    rows: list[PqcPostureRow]
    families: list[PqcPostureRow]

    @model_validator(mode="after")
    def _keys_are_the_axis_and_families(self):
        _check_keys(self.rows, posture.AXIS_ROWS, "posture.AXIS_ROWS")
        _check_keys(self.families, pqc.AKM_FAMILIES, "pqc.AKM_FAMILIES")
        return self


class PqcPostureDowngrade(BaseModel):
    """Card 3: SAE + PSK transition among SAE-advertising APs, and of all APs (D-187.3).

    The two rows are the first two ``pqc.AKM_FAMILIES``, taken from the tuple.
    """

    sae: int
    sae_pct_of_all: float | None
    rows: list[PqcPostureSubsetRow]

    @model_validator(mode="after")
    def _keys_are_the_sae_families(self):
        _check_keys(self.rows, pqc.AKM_FAMILIES[:2], "pqc.AKM_FAMILIES[:2]")
        return self


class PqcPostureLegacy(BaseModel):
    """Card 4: TKIP and WEP presence over ALL APs; rows are ``posture.LEGACY_ROWS``."""

    rows: list[PqcPostureRow]

    @model_validator(mode="after")
    def _keys_are_the_legacy_rows(self):
        _check_keys(self.rows, posture.LEGACY_ROWS, "posture.LEGACY_ROWS")
        return self


class PqcPostureBroken(BaseModel):
    """Card 5: the already-broken baseline by cause (D-187.5).

    The rows are a PREFIX of ``pqc.PQC_CAUSES[:4]``: the fourth cause row exists only
    while ``pqc.WPA_WITHOUT_CIPHER_IS_BROKEN`` is true, and the header carries that flag
    so two payloads stay comparable (D-195).
    """

    total: int
    pct_of_all: float | None
    rows: list[PqcPostureSubsetRow]

    @model_validator(mode="after")
    def _keys_are_a_prefix_of_the_broken_causes(self):
        causes = pqc.PQC_CAUSES[:4]
        _check_keys(self.rows, causes[: len(self.rows)], "a prefix of pqc.PQC_CAUSES[:4]")
        if len(self.rows) < len(causes) - 1:
            raise ValueError(
                f"broken rows {len(self.rows)} are fewer than pqc.PQC_CAUSES[:4] allows {causes}"
            )
        return self


class PqcPostureVendorRow(BaseModel):
    """Card 6: one named vendor of the quantum_vulnerable APs; ``pct`` of that total."""

    manufacturer: str
    count: int
    pct: float | None


class PqcPostureOtherVendors(BaseModel):
    """Card 6: the vendors past ``posture.VENDOR_TOP_N``, aggregated.

    ``manufacturers`` is the NUMBER of vendors aggregated, never a list of them.
    """

    count: int
    manufacturers: int
    pct: float | None


class PqcPostureCountPct(BaseModel):
    """A count and its percentage of the card's stated denominator (D-193).

    ``pct`` is ``null`` when that denominator is 0 (D-204).
    """

    count: int
    pct: float | None


class PqcPostureVendors(BaseModel):
    """Card 6: vendors of the quantum_vulnerable APs (D-190).

    Every ``pct`` is over ``total``; ``pct_of_all`` is ``total`` over ALL APs. A locally
    administered BSSID is never ranked as a vendor (spec section 11).
    """

    total: int
    pct_of_all: float | None
    named: list[PqcPostureVendorRow]
    other: PqcPostureOtherVendors
    unknown_vendor: PqcPostureCountPct
    locally_administered: PqcPostureCountPct


class PqcPosturePmf(BaseModel):
    """Card 7: management-frame protection (D-187.7).

    ``state`` is one of ``posture.PARSE_STATES``; the rows are ``posture.PMF_ROWS`` in
    order. When the session's beacons were not parsed, ``rsn`` and every row figure are
    ``null``, never ``0`` (D-194).
    """

    state: str
    source: str
    rsn: int | None
    rsn_pct_of_all: float | None
    rows: list[PqcPostureSubsetRow]

    @field_validator("state")
    @classmethod
    def _state_is_a_parse_state(cls, value):
        return _check_parse_state(value)

    @field_validator("source")
    @classmethod
    def _source_is_a_pmf_source(cls, value):
        if value not in posture.PMF_SOURCES:
            raise ValueError("source is not one of posture.PMF_SOURCES")
        return value

    @model_validator(mode="after")
    def _keys_are_the_pmf_rows(self):
        _check_keys(self.rows, posture.PMF_ROWS, "posture.PMF_ROWS")
        return self


class PqcPostureBucketCount(BaseModel):
    """One bucket's count inside a state row (no percentage: the row carries it)."""

    bucket: str
    count: int

    @field_validator("bucket")
    @classmethod
    def _bucket_is_a_pqc_bucket(cls, value):
        return _check_bucket(value)


class PqcPostureStateRow(BaseModel):
    """Card 8: one attributed state or group row, with its bucket split (D-191, D-200).

    ``key`` is one of ``posture.STATE_ROW_KEYS``; ``code`` / ``name`` are set on an
    attributed state row and ``null`` on a group row. ``buckets`` are every
    ``pqc.PQC_BUCKETS`` entry in order. No coordinate crosses here.
    """

    key: str
    code: str | None
    name: str | None
    count: int
    pct: float | None
    buckets: list[PqcPostureBucketCount]

    @field_validator("key")
    @classmethod
    def _key_is_a_state_row_key(cls, value):
        if value not in posture.STATE_ROW_KEYS:
            raise ValueError(
                f"state row key {value!r} is not one of posture.STATE_ROW_KEYS"
                f" {posture.STATE_ROW_KEYS}"
            )
        return value

    @model_validator(mode="after")
    def _buckets_are_every_pqc_bucket(self):
        buckets = [b.bucket for b in self.buckets]
        if buckets != list(pqc.PQC_BUCKETS):
            raise ValueError(f"state row buckets {buckets} are not pqc.PQC_BUCKETS")
        return self


class PqcPostureStates(BaseModel):
    """Card 8: the track's states (the 07.3 :class:`TrackStates` shape) and the rows.

    The row order (IN-04 / D-191) is checked on :class:`PqcPosture`, which can read the
    session's ``collector_kind`` (FE-CR-01).
    """

    track_states: TrackStates
    rows: list[PqcPostureStateRow]


class PqcFrames(BaseModel):
    """One frame class of the captured block: its frame count and BSSID count (D-188).

    ``bssids`` is the NUMBER of BSSIDs the frames involve, never an identifier. Both are
    ``null`` -- never ``0`` -- when the session's capture was not parsed (D-194).
    """

    frames: int | None
    bssids: int | None


class PqcCaptured(BaseModel):
    """The captured-ciphertext block, separate from the exposure cards (D-188, PQC-05).

    Fields are ``state`` then ``posture.FRAME_CLASSES`` in order. **It has no AP
    denominator and no percentage field by construction**: frames are not APs, so this
    block never shares a denominator with the advertised-exposure cards. PROWL counts
    frames and never claims a handshake was reassembled.
    """

    state: str
    eapol_key: PqcFrames
    eapol_other: PqcFrames
    sae_commit: PqcFrames
    sae_confirm: PqcFrames

    @field_validator("state")
    @classmethod
    def _state_is_a_parse_state(cls, value):
        return _check_parse_state(value)


class PqcPosture(BaseModel):
    """PQC-04 / PQC-05: one session's post-quantum posture, computed at read time.

    Built by ``queries.pqc_posture`` from the SAME ``pqc.classify`` and geo verdicts the
    network table uses (D-192); nothing is stored. Every percentage is the server's,
    through ``queries._posture_pct`` (D-193), against the denominator its card states
    (D-186); every percentage field is ``null`` when that denominator is 0, never an
    invented ``0.0`` (D-204).

    ``aps`` counts every AP in the session, the operator's own included; ``self_aps``
    discloses how many of them are self (D-201). ``beacons`` is one of
    ``posture.PARSE_STATES``; when ``not_parsed``, PMF and captured figures are ``null``,
    never ``0`` (D-194). ``truncated`` is true when any cap of the session was parsed
    only partially (D-202); ``unread_caps`` is true when any cap of the session was not
    read at all and was not skipped by design, so its frames were never counted (CR-01).
    ``rounding``, ``wpa_without_cipher_is_broken``,
    ``pqc_safe_allowlist_size`` and ``card_order`` travel so two payloads can be compared
    under the rule constants that produced them (D-195); ``card_order`` is
    ``posture.CARD_ORDER``. The captured block (``captured``) shares no denominator with
    any card (D-188, PQC-05).

    Every field is REQUIRED; nullable ones are always present (D-55). No BSSID, ESSID,
    MAC, probe or coordinate field exists anywhere in this payload (D-199).
    """

    session_id: int
    name: str
    local_start: str | None
    # D-574 / 24-13: the session's capture family, so posture copy never names airodump
    # on a Kismet session. Required, no default (D-55); None only for an unrecorded family.
    collector_kind: str | None
    aps: int
    self_aps: int
    beacons: str
    truncated: bool
    unread_caps: bool
    rounding: str
    wpa_without_cipher_is_broken: bool
    pqc_safe_allowlist_size: int
    card_order: list[str]
    buckets: list[PqcPostureBucketRow]
    key_establishment: PqcPostureAxis
    downgrade: PqcPostureDowngrade
    legacy_ciphers: PqcPostureLegacy
    broken: PqcPostureBroken
    vendors: PqcPostureVendors
    pmf: PqcPosturePmf
    states: PqcPostureStates
    captured: PqcCaptured

    @field_validator("collector_kind")
    @classmethod
    def _collector_kind_is_a_known_family(cls, value):
        """Checked against ``prowl_collectors.COLLECTOR_KINDS`` itself, never a copy."""
        if value is not None and value not in prowl_collectors.COLLECTOR_KINDS:
            raise ValueError("collector_kind is not one of COLLECTOR_KINDS")
        return value

    @field_validator("beacons")
    @classmethod
    def _beacons_is_a_parse_state(cls, value):
        return _check_parse_state(value)

    @field_validator("card_order")
    @classmethod
    def _card_order_is_the_posture_order(cls, value):
        if value != list(posture.CARD_ORDER):
            raise ValueError(f"card_order {value} is not posture.CARD_ORDER {posture.CARD_ORDER}")
        return value

    @model_validator(mode="after")
    def _buckets_are_every_pqc_bucket(self):
        buckets = [row.bucket for row in self.buckets]
        if buckets != list(pqc.PQC_BUCKETS):
            raise ValueError(f"posture buckets {buckets} are not pqc.PQC_BUCKETS")
        return self

    @model_validator(mode="after")
    def _rows_follow_the_state_card_order(self):
        """Card 8's row order is D-191's, checked here (IN-04).

        A trackless airodump session (or one whose family is unrecorded) has exactly one
        row, the last ``posture.STATE_ROW_KEYS`` entry; any other session has zero or
        more attributed-state rows (the first key) and then exactly
        ``posture.STATE_GROUP_ROWS``, in order. FE-CR-01: a Kismet session places each AP
        at Kismet's own GPS fix, so with no route it still takes the state rows then
        ``posture.STATE_GROUP_ROWS``, never the single no-track row. Keys are indexed
        from the tuples, never spelled here.
        """
        keys = [row.key for row in self.states.rows]
        state_key, no_track_key = posture.STATE_ROW_KEYS[0], posture.STATE_ROW_KEYS[-1]
        native = self.collector_kind == prowl_collectors.COLLECTOR_KINDS[1]
        if self.states.track_states.kind == geo.TRACK_KINDS[1] and not native:
            expected = [no_track_key]
        else:
            leading = 0
            while leading < len(keys) and keys[leading] == state_key:
                leading += 1
            expected = [state_key] * leading + list(posture.STATE_GROUP_ROWS)
        if keys != expected:
            raise ValueError(
                f"state rows {keys} are not the attributed states then"
                f" posture.STATE_GROUP_ROWS {posture.STATE_GROUP_ROWS} (or the single"
                f" no-track row for a trackless session)"
            )
        return self

    @model_validator(mode="after")
    def _broken_rows_follow_the_served_flag(self):
        """IN-04: the fourth cause row exists exactly when the served flag says it does."""
        expected = len(pqc.PQC_CAUSES[:4]) - 1 + int(self.wpa_without_cipher_is_broken)
        if len(self.broken.rows) != expected:
            raise ValueError(
                f"broken rows {len(self.broken.rows)} disagree with"
                f" wpa_without_cipher_is_broken={self.wpa_without_cipher_is_broken}"
                f" (expected {expected})"
            )
        return self


def interpolation_block(db_totals: dict[str, Any], *, interpolated: bool):
    """Build an :class:`InterpolationBlock` from a ``split_scopes`` ``db_totals`` dict.

    The CLI's ``db_totals`` carries the interpolation keys only when the pass ran;
    under ``--no-interpolate`` they are ABSENT (02-02's first trap). ``dict.get``
    turns that absence into ``None``, which is D-55's whole move -- and ``.get`` with
    NO second argument, because ``.get(key, 0)`` is the one-character version of the
    bug this module exists to prevent.
    """
    figures = {
        name: db_totals.get(name)
        for name in InterpolationBlock.model_fields
        if name != "interpolated"
    }
    return InterpolationBlock(interpolated=interpolated, **figures)


def ingest_report(
    session_key: str,
    ingest_stats: dict[str, Any],
    interp_stats: dict[str, Any] | None,
    position_counts: dict[str, Any],
    thresholds: dict[str, float],
    warnings: list[str],
    tier: int,
    *,
    beacons: dict[str, int] | None,
    served: dict[str, int],
    kismet: dict | None,
    native_totals: tuple[int, float] | None,
):
    """Assemble an :class:`IngestReport` from the engine's returns, via ``split_scopes``.

    ``beacons`` is ``prowl_beacons.parse_session_beacons``'s ``counts`` (07.1 D-134),
    passed through into :class:`BeaconCounts`, or ``None`` passed through as null.
    Keyword-only and required, so no call site can omit it by accident.

    ``native_totals`` is ``cli.database_native_totals``' ``(native, pct_native)`` when
    interpolation ran, else ``None`` (BE-WR-05). Keyword-only and required for the same
    reason; it is passed through to ``split_scopes``, the one owner of the addition.

    ``cli.split_scopes`` is CALLED, not re-implemented: the API's partition of
    session-scoped from DB-wide figures is then the same partition the CLI prints, by
    construction rather than by review. Re-filtering on a hand-written key list here
    would be a second answer to the question ``cli.DB_WIDE_INGEST_KEYS`` already
    answers, and the two would drift the first time the engine returns a new key.

    ``interpolated`` is taken from whether ``interp_stats`` was supplied at all -- the
    same fact ``cmd_ingest``'s ``interpolate = not args.no_interpolate`` carries --
    and never inferred from whether a figure happens to be zero.
    """
    session, db_totals = split_scopes(ingest_stats, interp_stats, native_totals)
    interpolated = bool(interp_stats)
    return IngestReport(
        session_key=session_key,
        tier=tier,
        session=SessionBlock(**{**session, **position_counts}),
        db_totals=DbTotalsBlock(interpolated=interpolated, **db_totals),
        interpolation=interpolation_block(db_totals, interpolated=interpolated),
        thresholds=ThresholdsBlock(**thresholds),
        warnings=warnings,
        beacons=None if beacons is None else BeaconCounts(**beacons),
        served=ServedCounts(**served),
        kismet=None if kismet is None else KismetBlock(**kismet),
    )


class SavedQueryView(BaseModel):
    """The saved view (D-263): the effective hidden columns plus the sort. Strict, no extras."""

    model_config = ConfigDict(extra="forbid", strict=True)

    hide: list[StrictStr]
    sort: StrictStr
    dir: StrictStr


class SavedQueryCreate(BaseModel):
    """``POST /saved-queries`` body (D-261, D-262).

    ``query`` is the q TEXT, not a JSON object: the framework's lenient decoder would
    keep duplicate keys silently, so the tree travels as a string and only
    ``query.validate`` parses it.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    name: StrictStr
    query: StrictStr
    view: SavedQueryView


class SavedQueryOverwrite(BaseModel):
    """``PUT /saved-queries/{id}`` body: the explicit overwrite. ``query`` is q text, as above."""

    model_config = ConfigDict(extra="forbid", strict=True)

    query: StrictStr
    view: SavedQueryView


class SavedQueryRename(BaseModel):
    """``PATCH /saved-queries/{id}`` body."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: StrictStr


class SessionRename(BaseModel):
    """``PATCH /sessions/{id}`` body: the live key the tab holds, and the label ("" clears)."""

    model_config = ConfigDict(extra="forbid", strict=True)

    session_key: StrictStr
    label: StrictStr


class SessionRef(BaseModel):
    """One (id, session_key) pair a tab holds; the key guards against a reused id."""

    model_config = ConfigDict(extra="forbid", strict=True)

    id: int
    session_key: StrictStr


class SessionBatch(BaseModel):
    """``POST /sessions/delete`` body: 1..MAX_SCOPE_SESSIONS pairs with unique ids."""

    model_config = ConfigDict(extra="forbid", strict=True)

    sessions: list[SessionRef] = Field(min_length=1, max_length=limits.MAX_SCOPE_SESSIONS)

    @field_validator("sessions")
    @classmethod
    def _unique_ids(cls, value):
        ids = [s.id for s in value]
        if len(set(ids)) != len(ids):
            raise ValueError("a session id may appear only once")
        return value


class DeletedSession(BaseModel):
    session_id: int
    session_key: str
    display_name: str


class ImpactCounts(BaseModel):
    total: int
    removed: int
    kept: int


class ImpactReport(BaseModel):
    id: int
    name: str
    via_saved_query: str | None


class ImpactSavedQuery(BaseModel):
    id: int
    name: str


class ImpactReferences(BaseModel):
    reports: list[ImpactReport]
    saved_queries: list[ImpactSavedQuery]


class SessionImpact(BaseModel):
    """``POST /sessions/impact`` response (D-417)."""

    sessions: list[DeletedSession]
    networks: ImpactCounts
    clients: ImpactCounts
    references: ImpactReferences
    snapshots_kept: int


class SessionDeleteResult(BaseModel):
    """``POST /sessions/delete`` response."""

    deleted: list[DeletedSession]
    snapshot: str | None
    snapshots_kept: int


class SessionLabelResult(BaseModel):
    """``PATCH /sessions/{id}`` response: the engine identity and the stored label."""

    session_id: int
    session_key: str
    name: str
    session_label: str | None


class SavedQueryRefusal(BaseModel):
    """Why a stored query no longer validates."""

    error: str
    operand: str
    deleted: DeletedSessionRef | None = None


class SavedQuerySummary(BaseModel):
    """One list entry."""

    id: int
    name: str
    updated_utc: str


class SavedQueryDetail(BaseModel):
    """One saved query with the result of re-validating it now (D-261)."""

    id: int
    name: str
    query: str
    view: SavedQueryView
    created_utc: str
    updated_utc: str
    valid: bool
    refusal: SavedQueryRefusal | None


# --- Phase 10.2 reports (D-273..D-289) ----------------------------------------------


class ReportCreate(BaseModel):
    """``POST /reports`` body (D-287).

    ``definition`` is the definition's JSON TEXT, not an object, for the reason the
    saved-query ``query`` is q text (10.1): the framework's lenient decoder keeps the
    last of two equal keys silently, so the definition travels as a string and only
    ``reports.validate_definition`` parses it.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    name: StrictStr
    definition: StrictStr


class ReportOverwrite(BaseModel):
    """``PUT /reports/{id}`` body: the explicit overwrite of the definition; the name stays."""

    model_config = ConfigDict(extra="forbid", strict=True)

    definition: StrictStr


class ReportRename(BaseModel):
    """``PATCH /reports/{id}`` body."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: StrictStr


class ReportSummary(BaseModel):
    """One list entry of ``GET /reports``."""

    id: int
    name: str
    sections: int
    updated_utc: str


class ReportRefusal(BaseModel):
    """Why a stored report definition no longer validates."""

    error: str
    operand: str
    deleted: DeletedSessionRef | None = None


class ReportDetail(BaseModel):
    """One stored report with the result of re-validating it now (D-274)."""

    id: int
    name: str
    definition: str
    created_utc: str
    updated_utc: str
    valid: bool
    refusal: ReportRefusal | None


class ReportLimits(BaseModel):
    """The server's report limits, served so the editor holds no second copy (R-10.2-17)."""

    max_sections: int
    max_text_chars: int
    max_name_chars: int


class ReportAsOf(BaseModel):
    """One session a section was computed over: the "as of" a report names."""

    session_key: str
    name: str
    local_start: str | None


class ReportScopeOut(BaseModel):
    """The resolved scope of a run; ``undatable`` holds sessions a date range cannot place."""

    kind: Literal["sessions", "dates"]
    from_: str | None = Field(alias="from")
    to: str | None
    sessions: list[ReportAsOf]
    undatable: list[ReportAsOf]

    model_config = ConfigDict(populate_by_name=True)


class ReportSectionRefusal(BaseModel):
    """Why a query section was not computed (D-276, R-10.2-4)."""

    error: str
    operand: str
    #: One of three section-refusal kinds, spelled in the TypeScript union.
    #: Deliberately ``str``, not ``Literal``: ``tests/test_backend_schemas`` forbids
    #: restating a vocabulary a data-layer module owns, and one of the three is the
    #: posture module's word. The run renderer (10.2-12) is the only producer.
    kind: str
    deleted: DeletedSessionRef | None = None


class ReportQueryResult(BaseModel):
    """A query section's rows (capped, D-286) with its two denominators."""

    rows: list[QueryRow]
    total: int
    scope_total: int
    capped: bool
    disclosure: QueryDisclosure | None = None


class ReportPostureEntry(BaseModel):
    """One session's PQC posture inside a section."""

    as_of: ReportAsOf
    posture: PqcPosture


class ReportSummaryEntry(BaseModel):
    """One session's summary card inside a section."""

    as_of: ReportAsOf
    card: SessionCard


class ReportSide(BaseModel):
    """One side (scope A or scope B) of one section."""

    status: Literal["ok", "refused", "no_sessions", "empty_scope", "no_match"]
    as_of: list[ReportAsOf]
    outside_scope: bool
    refusal: ReportSectionRefusal | None
    query: ReportQueryResult | None
    posture: list[ReportPostureEntry] | None
    summary: list[ReportSummaryEntry] | None
    # Forward reference: ReportCrossSession is declared after the compare models it embeds.
    cross_session: "ReportCrossSession | None"


class ReportDelta(BaseModel):
    """One compared figure. ``change`` is the server's signed difference (D-279, D-280).

    ``change`` is null exactly when ``reason`` is set. Reason ``na`` means a side's collector
    cannot capture the figure (``a_na`` / ``b_na`` name it); it takes precedence over unknown.
    """

    key: str
    a: int | float | None
    a_of: int | float | None
    b: int | float | None
    b_of: int | float | None
    change: int | float | None
    reason: Literal["not_a_count", "empty_scope", "unknown", "na"] | None
    # Phase 25 follow-up: why a side is n/a (reason "na"): the collector that cannot capture the
    # figure, or ``field_state.NO_ROUTE_NA`` for a Kismet side with no ingested GPS route.
    # Present on the wire only on such a row; a side that could have captured it is null.
    a_na: str | None = None
    b_na: str | None = None

    @field_validator("a_na", "b_na")
    @classmethod
    def _na_names_a_collector(cls, value):
        if (
            value is not None
            and value not in field_state.COLLECTOR_WORD
            and value != field_state.NO_ROUTE_NA
        ):
            raise ValueError("a delta n/a side names a collector in COLLECTOR_KINDS or no route")
        return value


class ReportSavedQueryRef(BaseModel):
    """The saved query a section ran, for the export's "Questions asked" and the table view."""

    id: int
    name: str
    canonical: str
    hide: list[str]
    sort: str
    dir: Literal["asc", "desc"]


class ReportParseNote(BaseModel):
    """Which side was classified from the CSV summary only (the sides differ, Pitfall 5)."""

    csv_side: Literal["A", "B"]
    ie_side: Literal["A", "B"]


class ReportSectionOut(BaseModel):
    """One section of a run. ``index`` is 1-based; ``a`` is null only for a text section."""

    index: int
    type: Literal["text", "query", "pqc", "summary", "compare"]
    heading: str | None
    text: str | None
    saved_query_id: int | None
    radius_m: int | None
    saved_query: ReportSavedQueryRef | None
    a: ReportSide | None
    b: ReportSide | None
    deltas: list[ReportDelta] | None
    delta_note: Literal["multi_session", "scope_only"] | None
    parse_note: ReportParseNote | None


class ReportRunHeader(BaseModel):
    """The report a run belongs to."""

    id: int
    name: str
    updated_utc: str
    section_count: int


class ReportRun(BaseModel):
    """The whole run model of ``GET /reports/{id}/run``.

    Holds figures recomputed per run, never stored (D-273); the browser derives none (D-280).
    """

    report: ReportRunHeader
    generated_utc: str
    scope: ReportScopeOut
    compare_to: ReportScopeOut | None
    sections: list[ReportSectionOut]


class SessionTombstone(BaseModel):
    """One deleted session's tombstone (D-403)."""

    id: int
    session_key: str
    label: str
    deleted_utc: str


class SessionLinkSession(BaseModel):
    """A live session named by a link resolution."""

    session_id: int
    session_key: str
    display_name: str
    ingested_utc: str | None


class SessionLink(BaseModel):
    """``GET /sessions/{id}/link`` response (SESS-10, D-403)."""

    state: Literal["live", "moved", "deleted", "interstitial", "mismatch", "missing"]
    session: SessionLinkSession | None
    tombstone: SessionTombstone | None
    db: str


# --- Phase 18 cross-session comparison (CMP-03, CMP-04; D-427..D-437) ---------------


class CompareTestedAt(BaseModel):
    """Which estimate a coverage verdict tested (D-434): one drive's own row, never a blend."""

    session_key: str
    est_method: str | None
    err_m: float | None


class CompareCoverage(BaseModel):
    """The coverage verdict of a gone, not re-surveyed, new or first observed row (D-429, D-433)."""

    reason: Literal[
        "covered",
        "no_track",
        "out_of_radius",
        "track_gap",
        "band_not_captured",
        "band_unknown",
        "no_position",
        "position_uncertain",
    ]
    radius_m: int
    tested_at: CompareTestedAt | None
    by_session: dict[str, str]


class CompareObservation(BaseModel):
    """The one drive's estimate the row is drawn from (D-438, D-449)."""

    session_key: str
    est_lat: float | None
    est_lon: float | None
    est_method: str | None
    err_m: float | None
    # XCK-03 (plan 26-07): what ``err_m`` rests on, for THIS observation's own session.
    err_basis: ErrBasisState
    crosscheck_reason: str | None
    radius_source_m: float | None
    # D-579: the collector family of the drive this observation came from, so the shared
    # tier line can word a Kismet not-located observation. Checked against
    # ``prowl_collectors.COLLECTOR_KINDS`` itself, never a copy.
    collector_kind: str | None
    # D-626: this observation's own session values, three states each. An airodump-chosen
    # observation reads its own beacon PMF (or unknown) and Mobile / span n/a.
    pmf: PmfState
    mobile: MobileState
    span_m: SpanState

    @field_validator("collector_kind")
    @classmethod
    def _cmp_obs_collector_kind_is_a_known_family(cls, value):
        if value is not None and value not in prowl_collectors.COLLECTOR_KINDS:
            raise ValueError("collector_kind is not one of COLLECTOR_KINDS")
        return value


class CompareNotComparable(BaseModel):
    """One drive whose value for a collector field the comparison could not use (D-625).

    The field is one of ``compare.COMPARED_COLLECTOR_FIELDS``; the reason is the collector
    that cannot capture it (an n/a state) or one of ``field_state.UNKNOWN_REASONS``. Both
    vocabularies are read from their owners, never restated.

    WR-01: the security entry also carries the two classes that disagreed, ``from_class``
    (baseline side) and ``to_class`` (comparison side), each one of
    ``query.SECURITY_CLASSES``. Every other entry carries both as null. The row's
    ``security_from`` / ``security_to`` / ``security_direction`` stay null on an explained
    row, so it never enters the changed or downgrade counts (D-656).
    """

    field: str
    reason: str
    session_key: str
    from_class: str | None = None
    to_class: str | None = None

    @field_validator("field")
    @classmethod
    def _cmp_nc_field_is_compared(cls, value):
        if value not in (*compare.COMPARED_COLLECTOR_FIELDS, compare.SECURITY_ENTRY_FIELD):
            raise ValueError("field is not one of COMPARED_COLLECTOR_FIELDS or the security entry")
        return value

    @field_validator("reason")
    @classmethod
    def _cmp_nc_reason_is_known(cls, value):
        if (
            value not in prowl_collectors.COLLECTOR_KINDS
            and value not in field_state.UNKNOWN_REASONS
            and value not in security_explained.CATEGORY_CODES
        ):
            raise ValueError("reason is not a collector, an unknown reason or a reviewed category")
        return value

    @model_validator(mode="after")
    def _cmp_nc_security_pairing(self):
        """The security entry carries a reviewed category code and no other field does (D-656)."""
        is_code = self.reason in security_explained.CATEGORY_CODES
        is_security = self.field == compare.SECURITY_ENTRY_FIELD
        if is_security != is_code:
            raise ValueError("a reviewed category code pairs only with the security entry")
        classes = (self.from_class, self.to_class)
        if is_security:
            if any(c not in query.SECURITY_CLASSES for c in classes):
                raise ValueError("the security entry carries both security classes")
        elif classes != (None, None):
            raise ValueError("only the security entry carries security classes")
        return self


class CompareRow(BaseModel):
    """One BSSID across the selected drives (D-427, D-428)."""

    bssid: str
    essid: str | None
    hidden: bool | None
    channel: int | None
    band: str | None
    security_class: str | None
    best_power: int | None
    vendor: str | None  # stored ap.manufacturer, copied; null for randomized (D-476)
    status: Literal[
        "persisting", "changed", "gone", "not_re_surveyed", "new", "first_observed"
    ]
    randomized: bool
    is_self: bool
    seen_in: list[str]
    seen_count: int
    varies: list[str]
    # D-625: collector fields a drive could not supply; never a change, never a variance.
    not_comparable: list[CompareNotComparable]
    security_from: str | None
    security_to: str | None
    # downgrade / upgrade / same_tier on a changed row, else null; the vocabulary is
    # compare.DIRECTIONS and is not restated here (D-488).
    security_direction: str | None
    gone_evidence: list[str]
    new_evidence: list[str]
    coverage: CompareCoverage | None
    observation: CompareObservation | None


class CompareCount(BaseModel):
    """A headline figure with its denominator and the words for it (D-431)."""

    count: int
    of: int
    of_label: str


class CompareChangedCount(CompareCount):
    """The changed figure plus its downgrade subset (D-488): same pool and denominator."""

    downgrades: int


class CompareUnion(BaseModel):
    count: int
    of_label: str


class CompareRandomized(BaseModel):
    count: int
    of: int
    of_label: str
    by_session: dict[str, int]


class CompareExplained(BaseModel):
    """Security differences the collector explains, over the baseline pool (D-663)."""

    count: int
    of: int
    of_label: str
    by_category: dict[str, int]


class CompareHeadline(BaseModel):
    """The denominated headline over the full union, never over the page (D-430, D-431)."""

    persisting: CompareCount
    changed: CompareChangedCount
    gone: CompareCount
    not_re_surveyed: CompareCount
    new: CompareCount
    first_observed: CompareCount
    union: CompareUnion
    randomized: CompareRandomized
    security_explained: CompareExplained
    self_excluded: bool


class CompareComparability(BaseModel):
    """One disclosed way the drives are not like for like (D-437, D-448)."""

    kind: str
    session_keys: list[str]
    detail: str
    # D-632: the collector-only fields a collector_differs entry names; empty otherwise.
    fields: list[str]


class ReportCrossDrive(BaseModel):
    """A drive in the cross-session section and its role (D-498)."""

    session_key: str
    label: str | None
    role: Literal["baseline", "comparison"]


class ReportCrossChange(BaseModel):
    """One network whose security changed between the drives (D-500)."""

    bssid: str
    essid: str | None
    hidden: bool | None
    security_from: str | None
    security_to: str | None
    security_direction: str | None


class ReportCrossUnavailable(BaseModel):
    """Why the section could not compare: too few drives, or no order (D-501, D-510)."""

    reason: Literal["drive_count", "unordered"]
    drive_count: int | None
    label: str | None
    session_key: str | None


class ReportCrossSession(BaseModel):
    """The cross-session comparison of one run side (D-498, D-500, D-510).

    ``changes_more`` is served so no renderer subtracts ``changes_total`` and the page size.
    """

    sessions: list[ReportCrossDrive]
    coverage_radius_m: int | None
    radius_is_default: bool | None
    headline: CompareHeadline | None
    comparability: list[CompareComparability] | None
    changes: list[ReportCrossChange]
    changes_total: int
    changes_more: int
    capped: bool
    unavailable: ReportCrossUnavailable | None


ReportSide.model_rebuild()
ReportSectionOut.model_rebuild()


class CompareSession(BaseModel):
    """A selected drive and its role (D-426)."""

    session_key: str
    label: str | None
    start_utc: str | None
    role: Literal["baseline", "comparison"]
    # D-578: the drive's collector family (session_families), so the compare map can pick
    # its notice variants. Checked against ``prowl_collectors.COLLECTOR_KINDS`` itself.
    collector_kind: str | None

    @field_validator("collector_kind")
    @classmethod
    def _cmp_session_collector_kind_is_a_known_family(cls, value):
        if value is not None and value not in prowl_collectors.COLLECTOR_KINDS:
            raise ValueError("collector_kind is not one of COLLECTOR_KINDS")
        return value


class ComparePage(BaseModel):
    """``GET /compare/networks`` response; ``total`` counts rows after the filters (D-428)."""

    rows: list[CompareRow]
    total: int
    limit: int
    offset: int
    headline: CompareHeadline
    comparability: list[CompareComparability]
    coverage_radius_m: int
    radius_is_default: bool
    sessions: list[CompareSession]
