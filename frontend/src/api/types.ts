/**
 * Hand-mirrors of the wire types in `backend/schemas.py`. That file is the source of
 * truth; these are read from it, not guessed, and the field lists are compared
 * side-by-side in `05-06-SUMMARY.md`.
 *
 * **D-55: the nullability IS the contract.** Every field that is `X | None` in
 * `backend/schemas.py` is `X | null` here, with NO `?` and NO default. Unknown is
 * `null`, never `0`: a `0` duration is the card asserting the drive took no time, and
 * a `local_start` filled in from the UTC value would tell a reader they drove at a
 * time they did not (T-03-36). Marking a field optional instead — a question mark
 * after the field name — would let a component read `undefined` and silently
 * coalesce it, which is the one failure the backend model spends four paragraphs
 * preventing. The only two optional markers in this file are on
 * `ApiRefusal`, where the backend genuinely OMITS keys (`_error_body` adds
 * `session_key` only when the exception carried one).
 *
 * **Nulls reach the wire intact, measured.** There is no `response_model=` and no
 * `exclude_none` anywhere in `backend/app.py` (and `test_backend_schemas.py`
 * ::`test_exclude_none_is_set_nowhere_under_backend` pins that by AST), so a
 * Pydantic `None` serializes as JSON `null` rather than vanishing. Research measured
 * the null set on a bare `session` row as:
 *   `collector`, `start_utc`, `end_utc`, `tz_offset_min`, `local_start`,
 *   `duration_s`, `airodump_restarts`.
 *
 * **Which of those actually arrive null from a REAL engine ingest** (UI-SPEC § 5's
 * measured table) is a shorter list, and the difference is recorded here so nobody
 * deletes the surviving branches as dead code:
 *   - `start_utc`, `end_utc`, `local_start`, `duration_s`, `airodump_restarts` — YES,
 *     observed null for a legacy folder with no `.meta`.
 *   - `collector` — NO. `engine/ingest.py:105` writes the literal `'legacy airodump'`
 *     when there is no `.meta` (D-21), so it is never null in practice. Still typed
 *     `| null` because the Python is, and the `CollectorBadge` keeps its defensive
 *     branch.
 *   - `tz_offset_min` — not observed null. Same reasoning.
 *
 * `distance_driven_m` is the field that is NOT in that family: a haversine sum over
 * fewer than two fixes is a DERIVED zero, so `0.0` is the honest answer and renders
 * `0.0 mi` (D-10). It stays `| null` in the type only so a future caller that
 * genuinely cannot compute it has somewhere honest to say so.
 */

/** `backend/schemas.py::IntegritySummary`. */
export interface IntegritySummary {
  by_integrity: Record<string, number>;
  verified: number;
  verifiable: number;
  files: number;
}

/** `backend/schemas.py::PositioningBlock` — session-scoped (D-56), never DB-wide. */
export interface PositioningBlock {
  session_id: number;
  has_track: boolean;
  sightings: number;
  track: number;
  interp: number;
  /** Sightings placed at Kismet's own GPS fix; required, so a dropped count fails loudly. */
  native: number;
  pct_native: number;
  none: number;
  located: number;
  pct_track: number;
  pct_interp: number;
  pct_none: number;
  percent_located: number;
}

/**
 * `backend/schemas.py::CardKismetRemainderRow` (D-593): one device type Kismet saw that
 * PROWL does not ingest, with its stored reason. Counts plus escaped labels only.
 */
export interface CardKismetRemainderRow {
  /** The Kismet type, escaped (T-24-20); render through CaptureText. */
  kismet_type: string;
  /** The escaped type with a leading "Wi-Fi " dropped. */
  label: string;
  devices: number;
  reason: string | null;
}

/** `backend/schemas.py::CardAlertItem` (D-615): header, class and time only; no alert address. */
export interface CardAlertItem {
  header: string;
  alert_class: string;
  /** UTC epoch seconds. */
  t: number;
}

/**
 * `backend/schemas.py::CardKismetAlerts` (NAT-05, D-616): Kismet's own alert count in
 * three states. `value` carries counts and the time-ordered list; `na` (reason `airodump`)
 * and `unknown` (`pre_v3` or `no_alerts_table`) carry none.
 */
export interface CardKismetAlerts {
  state: "value" | "na" | "unknown";
  reason: string | null;
  non_system: number | null;
  system: number | null;
  items: CardAlertItem[] | null;
}

/**
 * `backend/schemas.py::CardKismetBlock` (D-577 / D-593): the Kismet card's denominators
 * and remainder. No MAC, ESSID or coordinate.
 */
export interface CardKismetBlock {
  /** Logged packets: the denominator for the located share. */
  logged_packets: number;
  aps_located: number;
  aps_total: number;
  /**
   * One row per (type, reason); a type's rows are adjacent, heaviest type first
   * (BE-WR-04). The visible line groups a type's rows; the title lists each reason.
   */
  remainder: CardKismetRemainderRow[];
  remainder_total: number;
}

/** `backend/schemas.py::CardPositionCheckAp` (XCK-01): AP figures of the track cross-check. */
export interface CardPositionCheckAp {
  /** The six AP status counts summed, placeholders excluded; agrees with the map's AP set. */
  population: number;
  tested: number;
  no_fix: number;
  no_fix_time: number;
  no_track_near: number;
  outside_track_window: number;
  no_route: number;
  residual_p50_m: number | null;
  residual_p95_m: number | null;
  residual_max_m: number | null;
  offset_n: number;
  offset_p5_s: number | null;
  offset_p50_s: number | null;
  offset_p95_s: number | null;
  /** A clamped offset is never presented. */
  offset_too_large: boolean;
  /** Tested APs left out of the offset because the track logged no speed (not slow ones). */
  offset_no_speed: number;
  timejoin_p50_m: number | null;
}

/** `backend/schemas.py::CardPositionCheckClients` (D-652): served, not shown on the card. */
export interface CardPositionCheckClients {
  tested: number;
  no_fix: number;
  untested_other: number;
  residual_p50_m: number | null;
  residual_p95_m: number | null;
  residual_max_m: number | null;
  offset_n: number;
  offset_p50_s: number | null;
}

/** `backend/schemas.py::CardPositionCheckConstants`: the locked thresholds (D-649 / D-650). */
export interface CardPositionCheckConstants {
  window_s: number;
  speed_floor_ms: number;
  floor_m: number;
  outlier_m: number;
  agrees_p95_m: number;
  partly_p95_m: number;
  min_tested: number;
}

/**
 * `backend/schemas.py::CardPositionCheck` (XCK-01 / XCK-02): Kismet's own fixes against the
 * session's GPS route, in three states. `na` reason is `airodump` (the card renders nothing,
 * D-640) or `no_route`; `unknown` reason is `not_cross_checked`. Counts and figures only.
 */
export interface CardPositionCheck {
  state: "value" | "na" | "unknown";
  reason: string | null;
  verdict: "agrees" | "partly" | "disagrees" | "too_few" | null;
  ap: CardPositionCheckAp | null;
  clients: CardPositionCheckClients | null;
  constants: CardPositionCheckConstants | null;
}

/** `backend/schemas.py::SessionCard` — API-04's card, all thirteen wireframe fields. */
export interface SessionCard {
  session_id: number;
  session_key: string;
  name: string;
  /**
   * `SessionCard.session_label` (D-397): the operator's display label, or null. `name`
   * already carries the display name; this tells the card whether to show the
   * session_key line (D-416).
   */
  session_label: string | null;
  collector: string | null;
  start_utc: string | null;
  end_utc: string | null;
  tz_offset_min: number | null;
  ingested_utc: string | null;
  has_track: boolean;

  /**
   * A NAIVE ISO string in the SESSION's own wall clock (`backend/queries.py:337`),
   * e.g. `"2025-09-16T19:42:00"`. It is NOT UTC and it is NOT the viewer's time.
   * Never construct a `Date` from it — see `src/format/localDateTime.ts`.
   */
  local_start: string | null;
  duration_s: number | null;
  distance_driven_m: number | null;
  gps_gaps: number | null;
  /** Null on a Kismet card (D-576): Kismet records no restarts, so n/a, never a zero. */
  airodump_restarts: number | null;

  /**
   * `SessionCard.collector_kind` (D-574): the collector family from the recorded capture
   * file names, never parsed from `collector`. Null only defensively.
   */
  collector_kind: "airodump" | "kismet" | null;
  /**
   * `SessionCard.local_start_reason` (D-587, BE-WR-07): why `local_start` is null.
   * `no_meta` (no `.meta` row), `meta_without_start` (a `.meta` but no stored start),
   * `meta_offset_unusable` (a stored start, but no offset could be derived from the
   * `.meta` name and its start=), or null when known.
   */
  local_start_reason: "no_meta" | "meta_without_start" | "meta_offset_unusable" | null;
  /** `SessionCard.kismet` (D-577 / D-593): the Kismet disclosure block; null on airodump cards. */
  kismet: CardKismetBlock | null;
  /** `SessionCard.kismet_alerts` (NAT-05 / D-616): Kismet's own alerts, in three states. */
  kismet_alerts: CardKismetAlerts;
  /** `SessionCard.position_check` (XCK-01 / XCK-02): APs only on the card (D-652). */
  position_check: CardPositionCheck;

  aps: number;
  aps_5ghz: number;
  clients: number;
  gps_fixes: number;

  /** `SessionCard.placeholder_aps` (D-339): null-BSSID pseudo-APs excluded from `aps`. */
  placeholder_aps: number;
  /** `SessionCard.placeholder_stations` (D-339): stations filed under a placeholder BSSID. */
  placeholder_stations: number;
  /** `SessionCard.placeholder_bssids` (D-352): uppercase placeholder BSSIDs in this session, sorted. */
  placeholder_bssids: string[];

  integrity: IntegritySummary;
  positioning: PositioningBlock;
}

/**
 * `backend/schemas.py::Summary` — SESS-01's metric row, every figure DB-WIDE.
 *
 * Nothing here is nullable, and that is the deliberate mirror image of `SessionCard`:
 * these are genuine `count(*)`s over a possibly-empty set, so a zero is DERIVED and
 * real (D-08). `aps` / `clients` are DISTINCT counts (D-06) and are not the sum of
 * the cards'.
 */
export interface Summary {
  sessions: number;
  aps: number;
  clients: number;
  sightings: number;
  track: number;
  interp: number;
  /** Sightings placed at Kismet's own GPS fix; counted in `gps_coverage`. */
  native: number;
  gps_coverage: number;
  pct_track: number;
  pct_interp: number;
  pct_native: number;
  /** D-313: sessions with `has_track = 0` -- the ones the coverage headline cannot speak for. */
  sessions_without_track: number;
  /** The sorted capture families present, so the headline can state its base. */
  collector_kinds: ("airodump" | "kismet")[];
  /**
   * Phase 17: the snapshot retention (`limits.SNAPSHOTS_KEPT`) for the delete dialog
   * footnote. Server-supplied, never a frontend literal.
   */
  snapshots_kept: number;
}

/** `backend/schemas.py::InterpolationBlock` — D-55: present and `null`, never `0`. */
export interface InterpolationBlock {
  interpolated: boolean;

  gaps: number | null;
  gaps_used: number | null;
  skipped_len: number | null;
  skipped_speed: number | null;
  skipped_twisty: number | null;
  upgraded: number | null;

  sightings: number | null;
  track: number | null;
  interp: number | null;
  none: number | null;
  pct_track: number | null;
  pct_interp: number | null;
  pct_none: number | null;

  err_min_m: number | null;
  err_avg_m: number | null;
  err_max_m: number | null;

  ap_estimates: number | null;
  ap_estimates_track: number | null;
  ap_estimates_interp: number | null;
}

/**
 * `backend/schemas.py::DbTotalsBlock` — the DB-WIDE block. Subclasses
 * `InterpolationBlock` in Python; extends it here for the same reason: the
 * inheritance IS `cli.split_scopes`' flattening expressed as a type.
 */
export interface DbTotalsBlock extends InterpolationBlock {
  locally_admin_aps: number;
  top_vendors: Record<string, number>;
  vendor_resolved: number;
  vendor_locally_admin: number;
  vendor_unresolved: number;
  vendor_total: number;
  // BE-WR-05: the DB-wide native tier; present only when the database holds any.
  native?: number;
  pct_native?: number;
}

/**
 * `backend/schemas.py::SessionBlock` — THIS session's figures and nothing the whole
 * database contributed to (D-56). Never merged with `DbTotalsBlock`: presenting a DB
 * total as a session figure is T-02-15.
 */
export interface SessionBlock {
  session_id: number;
  session_key: string;
  runs: number;
  stub_runs: number;
  files: number;
  files_verified: number;
  files_mismatch: number;
  gps_fixes: number;
  aps: number;
  self_aps: number;
  hidden_aps: number;
  security: Record<string, number>;
  clients: number;
  randomized_clients: number;
  clients_with_probes: number;
  sightings: number;
  positioned_track: number;
  pct_track: number;
  ap_estimates: number;

  has_track: boolean;
  track: number;
  interp: number;
  none: number;
  pct_interp: number;
  pct_none: number;
  /** Phase 23 WR-05: Kismet sightings carry pos_source 'native'. */
  native: number;
  pct_native: number;
}

/** `backend/schemas.py::ThresholdsBlock` — the three interpolation gates (D-30). */
export interface ThresholdsBlock {
  max_gap: number;
  max_implied_mph: number;
  straight: number;
}

/**
 * `backend/schemas.py::ServedCounts` (D-339): what the read layer serves for a session,
 * placeholders excluded from `aps`. `/summary` gains nothing (D-353).
 */
export interface ServedCounts {
  aps: number;
  placeholder_aps: number;
  placeholder_stations: number;
}

/**
 * `backend/schemas.py::IngestReport` — what `POST /ingest` returns
 * (`backend/ingest_service.py:300`).
 *
 * `tier` is an explicit field and NOT inferrable from the HTTP status: D-54 maps the
 * three CLI tiers onto HTTP non-injectively on purpose (tier 0 and tier 1 both return
 * 200), so the status cannot be inverted back into it.
 */
export interface IngestReport {
  session_key: string;
  tier: number;
  session: SessionBlock;
  db_totals: DbTotalsBlock;
  interpolation: InterpolationBlock;
  thresholds: ThresholdsBlock;
  warnings: string[];
  /**
   * Beacon-parse totals for this ingest (Phase 07.1). `null` means the parse did not
   * complete; a `warnings` entry explains why, and every AP in the session then reads
   * `uptime.state === "not_parsed"`.
   */
  beacons: BeaconCounts | null;
  /** Served counts (D-339): `aps` excludes placeholders, which are counted beside it. */
  served: ServedCounts;
  /**
   * Kismet disclosure (Phase 23, D-556). `null` for every airodump ingest; not rendered
   * until Phase 24.
   */
  kismet: KismetBlock | null;
}

/**
 * `backend/schemas.py::KismetTypeRow` — one Kismet device type's disposition (D-556,
 * D-557, D-560). `kismet_type` arrives already escaped; `reason` is a fixed string,
 * null for ingested types. Types only in Phase 23.
 */
export interface KismetTypeRow {
  kismet_type: string;
  destination: string;
  reason: string | null;
  warn: boolean;
  devices: number;
  located: number;
  packets: number;
}

/**
 * `backend/schemas.py::KismetBlock` — the Kismet disclosure for a Kismet session
 * (D-556, D-557, D-560): counts plus escaped labels only. Not rendered until Phase 24.
 */
export interface KismetBlock {
  kismet_version: string;
  db_version: number;
  devices: number;
  aps: number;
  clients: number;
  not_ingested: number;
  located_aps: number;
  located_clients: number;
  not_located: number;
  sightings: number;
  sightings_ap: number;
  sightings_client: number;
  sightings_unlocated_devices: number;
  packets: number;
  packets_not_ingested: number;
  packets_no_device: number;
  macs_no_device: number;
  packets_zero_mac: number;
  packets_no_position: number;
  types: KismetTypeRow[];
  interpolation: "not_run";
  beacons: "not_applicable";
}

/**
 * `backend/schemas.py::BeaconCounts` — the session's beacon-parse totals, all counts of
 * APs (Phase 07.1). Not rendered by the frontend in 7.1 (D-134); typed so the ingest
 * response stays a faithful mirror of the server.
 */
export interface BeaconCounts {
  parsed: number;
  plausible: number;
  implausible: number;
  no_beacon: number;
  multi_sample: number;
}

/**
 * `backend/schemas.py::SessionDetail` — what `GET /sessions/{id}` returns.
 *
 * The card is NESTED under `card` rather than flattened, and that is D-56 at the
 * response layer: a reader who takes a number off `detail.card` has a session figure
 * and no reading of this object confuses it with a database total.
 *
 * `db_totals` and `interpolation` are `null` on a plain read — there is no DB-wide
 * interpolation pass to report — and D-55 forbids inventing zeros to fill them. They
 * are omitted from this interface rather than typed as `null`, because this phase has
 * no reader for them and a field nobody reads is a field that can drift unnoticed.
 */
export interface SessionDetail {
  card: SessionCard;

  /**
   * The US states and territories this session's GPS track passed through (Phase 07.3,
   * D-177/D-178), decided server-side against the bundled Census boundary file. A
   * SIBLING of `card`, not a card field: the 8.1 session list never receives it, and
   * the network table's heading line is its only reader. `null` only when the server
   * sends no set (D-55: null, never optional); a trackless session is `kind:
   * "no_track"`, not null.
   */
  track_states: TrackStates | null;
}

/**
 * `backend/schemas.py::NetworkRow` (schemas.py:411) — one row of API-06's network
 * table, which is everything spec section 8.2 renders. Eighteen fields: the sixteen
 * scalar fields, then the `pqc` verdict (Phase 07.2) and the `geo` attribution
 * (Phase 07.3).
 *
 * D-55 applies in full: every field the Python types `X | None` is `X | null` here,
 * with NO `?` and NO default. The Python declares no default on `bssid`, `essid`,
 * `hidden`, `is_self` or `locally_admin`, so those keys are REQUIRED on the wire; the
 * remaining eleven carry a `None` default server-side but are still ALWAYS SENT
 * (there is no `exclude_none` anywhere under `backend/`), so a reader here never sees
 * a missing key either.
 */
export interface NetworkRow {
  bssid: string;

  /**
   * THREE wire states, and the renderer keeps all of them apart (D-83):
   *   - a non-empty name — 2,449 ref-drive rows,
   *   - `""` — a REAL empty string, 1,254 ref-drive rows, every one of them alongside
   *     `hidden === true`; the AP broadcast a blank name and `hidden` says so,
   *   - `null` — 0 ref-drive rows; no name is recorded for this row AT ALL.
   *
   * **`null` is never merged into `""` and never into the `<hidden>` placeholder.**
   * `backend/schemas.py::NetworkRow` spends four paragraphs on this: the model was
   * WIDENED to `str | None` rather than the query coalescing, precisely so the two
   * stay distinct (D-67). A renderer that collapses them throws away at the last
   * layer what the schema was widened to preserve. An ESSID that is literally the
   * eight characters `<hidden>` is a third thing again and must not read as either.
   */
  essid: string | null;

  hidden: boolean;
  is_self: boolean;

  /**
   * Arrives on the wire and is deliberately NOT rendered in Phase 6 (D-86). It is the
   * first half of the randomized-MAC disclosure (`rand` tag, "randomized" vendor, no
   * probes) that spec 8.2 places in the expanded row; shipping half of it would ship
   * half a disclosure. Phase 7 owns it. 1,615 ref-drive rows carry `true`.
   */
  locally_admin: boolean;

  /**
   * `null` on 85 ref-drive rows: airodump reported channel `-1`, meaning data frames only
   * with no beacon carrying a channel. D-84 renders that as `UnknownValue` with a
   * `title` naming THAT cause — never a generic "unknown", and never a `0`.
   */
  channel: number | null;

  /**
   * `"2.4"` | `"5"` | `"unknown"`. **`null` is a DIFFERENT value from `"unknown"`**:
   * `unknown` is a measured, stored classification on 85 ref-drive rows, while `null` is
   * the absence of one. `band_of()` never returns `None`, so `null` is not observed on
   * ref-drive — but `backend/schemas.py` types it `str | None`, so the branch is legal on
   * the wire and stays typed here rather than being narrowed away.
   */
  band: string | null;

  /**
   * One of the engine's eight closed classes (`engine/ingest.py:27`), or `null`.
   * `null` is not observed on ref-drive and must render `UnknownValue`, not a ninth chip;
   * the stored string `"unknown"` (145 ref-drive rows) is a real class with its own grey
   * chip (D-87) and is not the same fact.
   */
  security_class: string | null;

  /** `null` on 45 ref-drive rows — no OUI match in the offline vendor table (D-84). */
  vendor: string | null;

  /**
   * dBm, rendered `-42 dBm` (D-85); `null` renders `UnknownValue`. **`null` is not
   * observed on ref-drive** — the branch exists because the schema permits it, so the only
   * honest way to test the `UnknownValue` arm is a hand-built fixture
   * (`rowNullPower`), never a query against the ref-drive database.
   */
  best_power: number | null;

  first_seen_utc: number | null;
  last_seen_utc: number | null;

  /**
   * The estimate group. These four arrive on EVERY row and are deliberately NOT
   * rendered in Phase 6 — the map is Phases 8-10 and the per-row disclosure is
   * Phase 7. Their absence from the table is a decision, not an oversight: do not
   * "fix" it by rendering them here, and do not park them in a `data-*` attribute.
   * `est_method` is the engine's vocabulary VERBATIM (D-60), `err_m` is `null` for a
   * track-placed AP because null is what the engine measured (D-61) — never a nominal
   * GPS floor.
   */
  est_lat: number | null;
  est_lon: number | null;
  est_method: string | null;
  err_m: number | null;
  /**
   * What `err_m` rests on (plan 26-06, XCK-03): a tested residual, the session p95, a floor,
   * the interpolation radius, `na` for a row with no radius to explain, or `unknown`
   * (`not_cross_checked`) for a native position whose cross-check has not run.
   */
  err_basis: ErrBasisState;
  /** Why an untested native fix was not tested; `null` otherwise. */
  crosscheck_reason: string | null;
  /** The cross-check figure the native radius came from (own residual or session p95), or `null`. */
  radius_source_m: number | null;

  /** This AP's post-quantum verdict, decided by `backend/pqc.py` (D-149). Always present. */
  pqc: PqcVerdict;

  /**
   * This AP's geographic attribution (Phase 07.3, D-170/D-182): the US state or
   * territory its estimated position falls in, decided server-side by `backend/geo.py`
   * against the bundled boundary file. Always present. The browser never computes a
   * verdict, a candidate or a radius from it; `format/geo.ts` only lays it out.
   */
  geo: GeoAttribution;

  /** D-581: which collector supplied this row; the family from the capture file kind. */
  collector_kind: "airodump" | "kismet" | null;
  /** D-581/D-555: the device's original Kismet type (capture text); null on airodump rows. */
  kismet_type: string | null;

  /**
   * Phase 25 (D-607, D-618): PMF, Mobile and span for both collectors, three states each,
   * decided server-side from the row's own session. Always present; the UI only lays them
   * out (`FieldStateValue`). `FieldState`, `PmfState`, `MobileState` and `SpanState` are
   * declared with the other wire types below.
   */
  pmf: PmfState;
  mobile: MobileState;
  span_m: SpanState;
}

/** `backend/schemas.py::NetworkPage` (schemas.py:480) — a page plus its filter count. */
export interface NetworkPage {
  rows: NetworkRow[];

  /**
   * **The count of rows the FILTERS match — NOT the number returned.** Those two differ
   * on every page but the last, and conflating them is how a table reports "50
   * networks" for a session holding 3,706. The backend computes it with a SECOND
   * statement rather than a window function, so an offset past the end still reports
   * the real total instead of claiming the filter matched nothing.
   */
  total: number;

  limit: number;
  offset: number;

  /**
   * WR-04 (code review 2026-10-01): how many AKM selectors `backend/pqc.py::PQC_SAFE_AKMS`
   * holds, stated by the SERVER. The `pqc_safe` empty-state sentence ("PROWL's allowlist
   * … is empty") renders only when this is 0, so the browser never asserts a rule fact
   * the server did not send (D-149).
   */
  pqc_safe_allowlist_size: number;
}

/**
 * The ONE refusal payload this API produces, from `backend/app.py::_error_body`
 * (`:123`) and restated literally in `get_session`'s 404 arm (`:482`): a caller parses
 * one payload shape from this API, not two.
 *
 * `operand` and `session_key` are genuinely OPTIONAL — `_error_body` adds
 * `session_key` only when the raising exception carried one, and `operand` only when a
 * handler named the offending parameter. These mark ABSENT KEYS, not unknown values.
 * D-55's rule is about values; a key the server never wrote is a different thing and is
 * typed as such.
 */
export interface ApiRefusal {
  error: string;
  tier: number;
  operand?: string;
  session_key?: string;

  /** The deleted session a refusal names (17-11, D-406); absent when none is. */
  deleted?: DeletedSessionRef | null;

  /**
   * `true` on a structural 500 the same request can get past later: a busy or locked
   * database (review WR-11). Absent on every other refusal.
   */
  retryable?: boolean;

  /**
   * The accepted set for the refused parameter. MEASURED on every 422 from
   * `GET /sessions/{id}/networks` (06-RESEARCH § Measurement 3): an ARRAY for `sort`
   * (`["band","best_power","bssid","channel","essid","first_seen","last_seen",
   * "security_class","vendor"]`) and `dir` (`["asc","desc"]`), a STRING for `limit`
   * (`"1..200"`), `offset` (`"0 or greater"`) and `hide_self`. Hence the union — the
   * server sends two shapes, so the mirror declares two.
   *
   * It is typed here because this file's whole purpose is to mirror the backend, and a
   * mirror is wrong while it omits a key the backend always sends. The `?` is correct
   * for the same reason the two above it are: refusals with no accepted set omit the
   * key entirely.
   *
   * **SCOPE SPLIT, recorded deliberately (RESEARCH finding F-1): the TYPE is widened,
   * `ErrorPanel`'s rendering is NOT changed in Phase 6.** The `ErrorPanel` copy
   * contract passed UI review at 6/6 and adding a field to what the operator reads is a
   * design decision, not an implementation one. Whoever renders this must take it
   * through UI-SPEC, not through a type file.
   */
  accepted?: string[] | string;

  /**
   * Present ONLY on the duplicate-name 422 from `POST /saved-queries` and
   * `PATCH /saved-queries/{id}` (R-10.1-8): the entry that already holds the name, so
   * the UI's Replace can target it. Absent keys on every other refusal.
   */
  existing_id?: number;
  existing_name?: string;
}

// ---------------------------------------------------------------------------
// Query builder and saved queries (Phase 10.1). Mirrors backend/schemas.py.
// ---------------------------------------------------------------------------

/** One allowlisted field as `GET /query/fields` serves it. `values` is null for free-form fields. */
export interface QueryFieldSpec {
  key: string;
  type: string;
  ops: string[];
  values: string[] | null;
}

/** A live session the `session` field may name. `local_start` is null when unknown. */
export interface QuerySession {
  session_key: string;
  name: string;
  local_start: string | null;
}

/** The server's query limits, so the UI keeps no copy of its own. */
export interface QueryLimits {
  max_groups: number;
  max_conditions: number;
  max_value_chars: number;
  max_query_bytes: number;
  max_name_chars: number;
}

/** One result column and whether the server can sort by it. */
export interface QueryColumn {
  id: string;
  sortable: boolean;
}

/** `GET /query/fields`: the one server-side allowlist. */
/** A deleted session a refusal names (17-11, D-406); `deleted_utc` is UTC. */
export interface DeletedSessionRef {
  session_key: string;
  label: string;
  deleted_utc: string;
}

/** Why a stored query no longer validates; `deleted` is set when a deleted session is the cause. */
export interface SavedQueryRefusal {
  error: string;
  operand: string;
  deleted?: DeletedSessionRef | null;
}

export interface QueryFields {
  version: number;
  fields: QueryFieldSpec[];
  sessions: QuerySession[];
  state_names: Record<string, string>;
  limits: QueryLimits;
  columns: QueryColumn[];
  sort_keys: string[];
  default_sort: string;
  default_dir: string;
  /** Latest tombstone of each deleted (not live) session key (17-11, D-406). */
  deleted_sessions: DeletedSessionRef[];
}

/** A network-table row plus the session it came from. */
export interface QueryRow extends NetworkRow {
  session_id: number;
  session_key: string;
  session_name: string;
}

/** One thing a collector-specific condition could not test (PAR-05, D-624). */
export interface QueryDisclosureSegment {
  field: 'kismet_type' | 'pmf' | 'mobile';
  scope: 'session' | 'row';
  collector: 'airodump' | 'kismet';
  /** A field_state unknown reason, or the collector name for an n/a. */
  reason: string;
  sessions: number;
  /** Null for a session-level segment. */
  rows: number | null;
}

/** The collector-specific fields a query tested and what it could not test. */
export interface QueryDisclosure {
  fields: Array<'kismet_type' | 'pmf' | 'mobile'>;
  segments: QueryDisclosureSegment[];
}

/** A page of query results; `scope_total` is the unfiltered count. */
export interface QueryPage {
  rows: QueryRow[];
  total: number;
  scope_total: number;
  limit: number;
  offset: number;
  /** Null unless the query uses a collector-specific field. */
  disclosure: QueryDisclosure | null;
}

/** The saved view: the effective hidden columns plus the sort. */
export interface SavedQueryView {
  hide: string[];
  sort: string;
  dir: string;
}

/** One saved-query list entry. */
export interface SavedQuerySummary {
  id: number;
  name: string;
  updated_utc: string;
}

/** One saved query with the result of re-validating it now. `query` is the q text. */
export interface SavedQueryDetail {
  id: number;
  name: string;
  query: string;
  view: SavedQueryView;
  created_utc: string;
  updated_utc: string;
  valid: boolean;
  refusal: SavedQueryRefusal | null;
}

/**
 * One element of a revealed {@link ProbeTally}'s `essids`: which client probed for
 * which name. Mirrors the `dict[str, str]` element of `ProbeTally.essids` in
 * `backend/schemas.py::ProbeTally` (schemas.py:503) — the Python types the dict
 * loosely; `queries.probes(by_client=True)` writes exactly these two keys.
 *
 * `essid` may be `""` (a directed probe for a blank name) and is attacker-authored
 * text either way: anyone can name a network, so it is rendered as a text child and
 * never as markup.
 */
export interface ProbeEssid {
  mac: string;
  essid: string;
}

/**
 * `backend/schemas.py::ProbeTally` (schemas.py:503) — one client's (or one session's)
 * probe tally, REDACTED BY DEFAULT (D-57, D-70).
 *
 * `redacted` always states which form the caller holds, so no reader infers it from a
 * null. **`essids` is `null` and NEVER `[]` in TWO cases, and the renderer must tell
 * them apart by `redacted`, not by `essids`:**
 *   - redacted (`redacted: true`) — the names were withheld;
 *   - REVEALED with zero probe rows (`redacted: false, probes: 0, essids: null`) —
 *     the tally `queries._client_probe_tally` returns for a non-randomized client that
 *     probed for nothing. That shape is measured, not hypothetical.
 * So a probes cell must branch on `redacted` FIRST and only then on `essids` / the
 * count (M9): testing `essids === null` first would call a revealed zero "withheld".
 *
 * **Under the opt-in (`?reveal_probes=true`), per-client `redacted` is NOT uniform
 * (review finding WR-01).** A non-randomized client's tally has `redacted: false` and
 * its names. A RANDOMIZED client's tally is ALWAYS `redacted: true, essids: null` with
 * its true `probes` count, whatever was asked for — the server withholds those names
 * (`queries._client_probe_tally`). So within one revealed observation a client's
 * `redacted` may be `true` while the observation's `probes_redacted` is `false`; that
 * is a correct response, not a server that ignored the parameter.
 *
 * The Python gives `essids` a `None` default, but there is no `exclude_none` under
 * `backend/`, so the key is always sent — hence `| null` with no `?` (D-55).
 */
export interface ProbeTally {
  redacted: boolean;
  probes: number;
  essids: ProbeEssid[] | null;
}

/**
 * `backend/schemas.py::ClientObservation` (schemas.py:550) — one client associated with
 * this AP in ONE session (D-69), never a cross-session union.
 *
 * `mac` and `randomized` carry no default server-side and cannot be unknown
 * (`randomized` is `NOT NULL`, derived from the MAC's locally-administered bit). A
 * randomized MAC gets NO OUI lookup (spec section 11): the engine writes its own
 * literal `"Locally administered (randomized)"` into `vendor`, while `vendor: null`
 * means a NON-randomized MAC whose OUI the offline table does not know. The two
 * absences are distinguishable and must stay so.
 */
export interface ClientObservation {
  mac: string;
  randomized: boolean;

  vendor: string | null;
  best_power: number | null;
  packets: number | null;
  first_seen_utc: number | null;
  last_seen_utc: number | null;

  probes: ProbeTally;

  /** Phase 25 (D-619): Mobile and span from THIS observation's session, three states each. */
  mobile: MobileState;
  span_m: SpanState;
}

/**
 * `backend/schemas.py::ApObservation` (schemas.py:590) — this AP as seen in ONE session,
 * with that session's own security, band, channel, power, position tier and clients.
 *
 * `essid` is REQUIRED but NULLABLE, with the same three states as
 * {@link NetworkRow.essid} (name / `""` / `null`) kept apart (D-67, D-83).
 * `est_method` is the engine's raw vocabulary (`strongest_sighting`,
 * `strongest_interp` or `null`, D-60); `err_m` is `null` for a track-placed AP because
 * null is what the engine measured (D-61). `probes_redacted` restates which form every
 * nested {@link ProbeTally} is in.
 */
export interface ApObservation {
  session_id: number;
  session_key: string;
  session_name: string;
  essid: string | null;
  hidden: boolean;
  is_self: boolean;

  channel: number | null;
  band: string | null;
  security_class: string | null;
  best_power: number | null;
  first_seen_utc: number | null;
  last_seen_utc: number | null;

  est_lat: number | null;
  est_lon: number | null;
  est_method: string | null;
  err_m: number | null;
  /** What `err_m` rests on, for THIS observation (plan 26-06, XCK-03). Always present. */
  err_basis: ErrBasisState;
  crosscheck_reason: string | null;
  radius_source_m: number | null;

  probes_redacted: boolean;
  clients: ClientObservation[];
  /** This AP's uptime fact in THIS session only (D-56, D-140). Always present. */
  uptime: Uptime;
  /** This AP's post-quantum verdict and its "why" in THIS session only (D-150, D-163). Always present. */
  pqc: PqcDetail;
  /** D-581: the collector family for this session's observation. */
  collector_kind: "airodump" | "kismet" | null;
  /** D-581/D-555: the original Kismet device type (capture text); null on airodump. */
  kismet_type: string | null;
  /** Phase 25 (D-607, D-619): PMF, Mobile and span from THIS observation's session. */
  pmf: PmfState;
  mobile: MobileState;
  span_m: SpanState;
}

/** Phase 24 additions to the PQC vocabularies (D-580, D-597); the fields stay `string`. */
export const PQC_KISMET_SOURCE = "kismet" as const;
export const PQC_KISMET_UNCLASSIFIED_CAUSE = "kismet_unclassified" as const;

/**
 * `backend/pqc.py::ROW_KEYS` — the row surface of the post-quantum verdict (PQC-01/02,
 * D-145..D-158), carried on every `NetworkRow`.
 *
 * Every value comes from `backend/pqc.py`, the ONE place the rule is stated. The browser
 * never derives a bucket, a cause or a figure from these fields or from
 * `security_class` (D-149): it lays out what the server decided.
 *
 * `bucket`, `source`, `cause`, `nist` and `ie_kind` are typed `string`, not a union, for
 * the same reason `Uptime.state` is: the unrecognised-value arm of every renderer must
 * stay reachable, and a future server vocabulary is rendered verbatim rather than
 * narrowed away. The server vocabularies today: bucket `broken_today` |
 * `quantum_vulnerable` | `quantum_weakened` | `pqc_safe` | `unknown`; source
 * `beacon_ie` | `csv` | `kismet` (null when there is no evidence at all); cause (24-13) adds
 * `kismet_unclassified` (a Kismet group-or-management-only record); nist `L1` | `L5` | null.
 *
 * D-55 convention: every nullable field is ALWAYS present on the wire; null is a value,
 * never a missing key. `bits` / `bits_exact` / `nist` are set only for
 * `quantum_weakened` and `pqc_safe` (D-154, D-157), and `bits_exact` is null whenever
 * `bits` is.
 *
 * `privacy_raw` / `cipher_raw` / `auth_raw` are airodump's CSV fields VERBATIM (D-150):
 * `""` is a recorded empty field and is not the same fact as null. The last five fields
 * are the D-150 IE evidence from this session's beacon (`ie_kind` `rsn` | `wpa1` |
 * `both` | `none`), and all five are null when no beacon IE was parsed; when `ie_kind`
 * is `none` the selector lists are `[]` and both hex fields null. The table renders none
 * of these five: they are carried, not displayed.
 *
 * PMF, group-management, group-cipher and handshake facts are deliberately ABSENT from
 * these types (D-164): no PQC surface renders them.
 */
export interface PqcVerdict {
  bucket: string;
  bits: number | null;
  bits_exact: boolean | null;
  nist: string | null;
  source: string | null;
  cause: string | null;
  privacy_raw: string | null;
  cipher_raw: string | null;
  auth_raw: string | null;
  ie_kind: string | null;
  akm_selectors: string[] | null;
  pairwise_selectors: string[] | null;
  rsn_raw_hex: string | null;
  wpa1_raw_hex: string | null;
}

/**
 * One candidate place in an `uncertain` geo verdict: a USPS code and its full name,
 * both server-sent (Phase 07.3, D-171).
 */
export interface GeoCandidate {
  code: string;
  name: string;
}

/**
 * `NetworkRow.geo` -- mirrors `backend/geo.py` ROW_KEYS by name (Phase 07.3, D-182).
 *
 * `kind` is `state` | `uncertain` | `outside_us` | `unknown` and `cause` is
 * `never_sighted` | `not_placed` | `no_track` | null; both are typed `string` (the
 * `PqcVerdict` idiom) so an unrecognised value stays reachable by the defensive arms.
 * `position_err_m` is the server's ceiling-rounded figure, equal to the expanded row's
 * `interpolated ±Nm`, and null for a measured AP, whose radius the engine never computed
 * (D-61; WR-02 -- `radius_m` is then the tolerance alone, D-172). Every nullable field is
 * `X | null`, never optional (D-55).
 */
export interface GeoAttribution {
  kind: string;
  code: string | null;
  name: string | null;
  candidates: GeoCandidate[];
  /**
   * Every state or territory the position itself lies in (WR-01): empty in none, one
   * entry squarely inside, two on an exact state line. The "falls ..." clause reads this,
   * never `name` (null both in none and in two).
   */
  position_in: GeoCandidate[];
  includes_outside: boolean;
  radius_m: number | null;
  position_err_m: number | null;
  tolerance_m: number | null;
  cause: string | null;
}

/**
 * One entry of the track's state set -- mirrors `backend/geo.py` ENTRY_KEYS. An outside
 * entry is closed-shaped: `outside: true` with `code` and `name` null (a boolean, never
 * a sentinel string). `near_boundary` is true only when no track fix lay inside that
 * state; a state a near-boundary fix lay inside is entered, `near_boundary` false (CR-01).
 */
export interface TrackStateEntry {
  code: string | null;
  name: string | null;
  near_boundary: boolean;
  outside: boolean;
}

/**
 * `SessionDetail.track_states` -- mirrors `backend/geo.py` TRACK_KEYS (Phase 07.3,
 * D-177/D-178). `kind` is `states` | `no_track`, typed `string`. `entries` are in order
 * of first entry along the track. `near_boundary_fixes` is a session total, never one
 * state's figure.
 */
export interface TrackStates {
  kind: string;
  entries: TrackStateEntry[];
  fixes: number | null;
  near_boundary_fixes: number | null;
  outside_fixes: number | null;
  tolerance_m: number | null;
}

/**
 * One advertised key establishment, as `backend/pqc.py` normalises it. From a beacon,
 * `selector` is set (`00-0F-AC:8`) and `token` is null; from the CSV, `token` is set
 * (`SAE`) and `selector` is null. `name` is the server's display name, null when the
 * selector or token is unrecognised (the browser holds no selector table, D-145).
 * `kind` is one of `backend/pqc.py::AKM_KINDS` (`psk` | `public_key` | `ambiguous` |
 * `unrecognised`), typed `string` so a future kind stays reachable.
 */
export interface PqcAkm {
  selector: string | null;
  token: string | null;
  name: string | null;
  kind: string;
}

/**
 * One offered pairwise cipher, as `backend/pqc.py` normalises it. `selector` / `token`
 * follow `PqcAkm`. `broken` is true for a cipher broken today (WEP, TKIP), false for a
 * recognised non-broken one, and null when the cipher is unrecognised.
 */
export interface PqcCipher {
  selector: string | null;
  token: string | null;
  name: string | null;
  broken: boolean | null;
}

/**
 * D-152: this session's beacon decided, and airodump's CSV alone would have given a
 * different bucket. Both values are server bucket strings, verbatim.
 */
export interface PqcDisagreement {
  csv_bucket: string;
  ie_bucket: string;
}

/**
 * `backend/pqc.py::DETAIL_KEYS` — the detail surface of the verdict (the expanded row's
 * "why", D-150, D-163), carried on every `ApObservation`. It is the row surface plus the
 * normalised evidence; `ie_kind`, the selector lists and the raw hex are inherited from
 * `PqcVerdict`.
 *
 * `legacy_ciphers` names broken ciphers offered beside a non-broken one (D-147, N3);
 * `open_path` is this session's observation of an open path (D-148, N4); `broken_paths`
 * lists the broken paths in `backend/pqc.py::BROKEN_PATHS` order (`open` | `wep` |
 * `tkip`, N5); `disagreement` is null unless the CSV bucket differs (N7 / N8 / N9).
 * As with `PqcVerdict`, D-164 facts are deliberately absent, and the browser derives
 * nothing from these fields that the server did not already decide (D-149).
 */
export interface PqcDetail extends PqcVerdict {
  akms: PqcAkm[];
  pairwise: PqcCipher[];
  legacy_ciphers: string[];
  open_path: boolean;
  broken_paths: string[];
  disagreement: PqcDisagreement | null;
}

/**
 * `backend/schemas.py::UptimeReading` — one distinct TSF reading quoted as evidence.
 *
 * `source` is a `string`, not a union: a source kind this build does not know prints
 * verbatim rather than being coerced. `run` is the capture run number (the run_key's
 * two-digit suffix) for a `.cap` reading and `null` for netxml. `tsf_us` is `null` when
 * the raw 64-bit TSF is >= 2^63 (it does not fit a signed integer); `tsf_hex` is then the
 * only form of the value, 16 lowercase hex digits with no prefix (D-129).
 */
export interface UptimeReading {
  source: string;
  run: number | null;
  tsf_us: number | null;
  tsf_hex: string;
  t_utc: number | null;
}

/**
 * `backend/schemas.py::Uptime` — the AP-uptime estimate from beacon TSF (CAP-02,
 * D-140..D-143), for ONE observation.
 *
 * `state` is typed `string`, not a union, for the same reason `est_method` is
 * `string | null`: the unrecognised-state arm of `uptimeText` must stay reachable, and a
 * future server vocabulary is rendered verbatim rather than narrowed away. The SERVER
 * decides the state and its precedence (`not_parsed` > `no_beacon` > `implausible` >
 * `disagree` > `estimate`); the browser switches on `state` and never infers it.
 *
 * `uptime_s` is set only for `estimate`. `samples` counts DISTINCT TSF readings in this
 * session (a netxml value identical to the `.cap` value is the same frame and is not
 * counted). `verdict` is `"unverified"` / `"consistent"` for an estimate and
 * `"consistent"` or `null` for `implausible` (it picks the title branch). `readings`
 * holds every distinct reading for `implausible` and `disagree`, the netxml reading (if
 * any) for `no_beacon`, and is empty otherwise. `bound_s` is the server's
 * PLAUSIBLE_TSF_MAX_S, so the frontend never holds the bound as a literal (D-126).
 *
 * The RSN/WPA1 and handshake facts the parser also reads are absent from this wire
 * type. 7.1 wrote: "deliberately ABSENT from this wire type (D-139): 7.1 renders none of
 * them, and uptime never depends on them (D-144)". From 07.2 the RSN/WPA1 facts live on
 * `ApObservation.pqc` (`PqcDetail`), still not on `Uptime`; handshake, PMF and group
 * facts stay absent everywhere (D-164 narrows D-139).
 */
export interface Uptime {
  /**
   * `estimate | no_beacon | implausible | disagree | not_parsed`, or `na` on a Kismet
   * observation (D-630: a collector fact; a Kismet capture holds no beacon timestamps).
   */
  state: string;
  uptime_s: number | null;
  samples: number;
  verdict: string | null;
  siblings_agree: number;
  readings: UptimeReading[];
  bound_s: number;
}

/**
 * `backend/schemas.py::NetworkDetail` (schemas.py:646) — API-07's AP detail: the GLOBAL
 * `ap` row plus an ARRAY of per-session observations (D-68).
 *
 * **There is deliberately NO position field here.** A BSSID seen on two drives has two
 * positions, two powers and two securities; a top-level field would have to pick one
 * silently. A reader takes global facts off this object and per-session facts off an
 * element of `observations` — never the reverse.
 */
export interface NetworkDetail {
  bssid: string;
  /** Server always sends `false` (D-341); optional here so existing fixtures stay valid. */
  placeholder?: false;
  locally_admin: boolean;

  vendor: string | null;
  first_seen_utc: number | null;
  last_seen_utc: number | null;

  observations: ApObservation[];
}

/**
 * `backend/schemas.py::PlaceholderSession` (D-341/D-342): the stations filed under a
 * placeholder BSSID in ONE session. No vendor, security, power, channel, band, essid,
 * uptime, position or first/last-seen field exists (UI-SPEC 3.3).
 */
export interface PlaceholderSession {
  session_id: number;
  session_key: string;
  session_name: string;
  probes_redacted: boolean;
  stations: ClientObservation[];
}

/** `backend/schemas.py::PlaceholderDetail` (D-341): discriminated by `placeholder: true`. */
export interface PlaceholderDetail {
  bssid: string;
  placeholder: true;
  sessions: PlaceholderSession[];
}

export type NetworkDetailResponse = NetworkDetail | PlaceholderDetail;

// --- Phase 07.4: PQC posture (D-186..D-202) ---------------------------------------
//
// Mirrors the `PqcPosture` block of `backend/schemas.py` model-for-model and
// field-for-field. Every figure is the SERVER's (D-193): counts AND percentages, the
// latter rounded by `queries._posture_pct` with the rule stated in `rounding`. Every
// percentage is `null` when its denominator is 0, never an invented 0.0 (D-204). The browser
// formats them and never sums, divides or re-sorts. Vocabulary fields (`bucket`, `key`,
// `state`, `beacons`, `card_order` entries) are typed `string`, as `PqcVerdict` does:
// the server validates them against its own tuples. No BSSID, ESSID, MAC, probe or
// coordinate field exists anywhere in this payload (D-199).

/** Card 1: one PQC bucket over ALL APs (D-186, D-187.1). */
export interface PqcPostureBucketRow {
  bucket: string;
  count: number;
  pct: number | null;
}

/** One keyed row over ALL APs; the parent card fixes the key vocabulary. */
export interface PqcPostureRow {
  key: string;
  count: number;
  pct: number | null;
}

/**
 * One keyed row with a subset denominator and the all-APs denominator. The figures are
 * `null` -- present, never `0` -- when the fact was not parsed (D-194); `pct_of_subset`
 * is also `null` on a row outside the subset (a "not captured" PMF row).
 */
export interface PqcPostureSubsetRow {
  key: string;
  count: number | null;
  pct_of_subset: number | null;
  pct_of_all: number | null;
}

/** Card 2: the key-establishment axis and its public-key family split (D-187.2). */
export interface PqcPostureAxis {
  rows: PqcPostureRow[];
  families: PqcPostureRow[];
}

/** Card 3: SAE + PSK transition among SAE-advertising APs, and of all APs (D-187.3). */
export interface PqcPostureDowngrade {
  sae: number;
  sae_pct_of_all: number | null;
  rows: PqcPostureSubsetRow[];
}

/** Card 4: TKIP and WEP presence over ALL APs. */
export interface PqcPostureLegacy {
  rows: PqcPostureRow[];
}

/**
 * Card 5: the already-broken baseline by cause (D-187.5). The `wpa_no_cipher` row exists
 * only while `PqcPosture.wpa_without_cipher_is_broken` is true (D-195).
 */
export interface PqcPostureBroken {
  total: number;
  pct_of_all: number | null;
  rows: PqcPostureSubsetRow[];
}

/** Card 6: one named vendor of the quantum_vulnerable APs; `pct` of `vendors.total`. */
export interface PqcPostureVendorRow {
  manufacturer: string;
  count: number;
  pct: number | null;
}

/** Card 6: the vendors past the top N. `manufacturers` is a NUMBER, never a list. */
export interface PqcPostureOtherVendors {
  count: number;
  manufacturers: number;
  pct: number | null;
}

/** A count and its percentage of the card's stated denominator (D-193). */
export interface PqcPostureCountPct {
  count: number;
  pct: number | null;
}

/** Card 6: vendors of the quantum_vulnerable APs (D-190). */
export interface PqcPostureVendors {
  total: number;
  pct_of_all: number | null;
  named: PqcPostureVendorRow[];
  other: PqcPostureOtherVendors;
  unknown_vendor: PqcPostureCountPct;
  locally_administered: PqcPostureCountPct;
}

/**
 * Card 7: management-frame protection (D-187.7). When `state` is `not_parsed`, `rsn`,
 * `rsn_pct_of_all` and every row figure are `null`, never `0` (D-194).
 */
export interface PqcPosturePmf {
  state: string;
  /** Which collector record the figures come from: "beacon" or "kismet_ssid_record". */
  source: string;
  rsn: number | null;
  rsn_pct_of_all: number | null;
  rows: PqcPostureSubsetRow[];
}

/** One bucket's count inside a state row (no percentage: the row carries it). */
export interface PqcPostureBucketCount {
  bucket: string;
  count: number;
}

/**
 * Card 8: one attributed state or group row (D-191, D-200). `code` / `name` are set on
 * an attributed state row and `null` on a group row. No coordinate crosses here.
 */
export interface PqcPostureStateRow {
  key: string;
  code: string | null;
  name: string | null;
  count: number;
  pct: number | null;
  buckets: PqcPostureBucketCount[];
}

/** Card 8: the track's states (the 07.3 `TrackStates` shape) and the rows. */
export interface PqcPostureStates {
  track_states: TrackStates;
  rows: PqcPostureStateRow[];
}

/**
 * One frame class of the captured block (D-188). `bssids` is the NUMBER of BSSIDs the
 * frames involve, never an identifier. Both are `null` when not parsed (D-194).
 */
export interface PqcFrames {
  frames: number | null;
  bssids: number | null;
}

/**
 * The captured-ciphertext block (D-188, PQC-05). **There is no denominator field and no
 * percentage field here, by design**: frames are not APs, so this block never shares a
 * denominator with the advertised-exposure cards. PROWL counts frames and never claims
 * a handshake was reassembled.
 */
export interface PqcCaptured {
  state: string;
  eapol_key: PqcFrames;
  eapol_other: PqcFrames;
  sae_commit: PqcFrames;
  sae_confirm: PqcFrames;
}

/**
 * `GET /sessions/{id}/pqc` -- one session's post-quantum posture (PQC-04 / PQC-05).
 * `aps` counts every AP, the operator's own included; `self_aps` discloses how many are
 * self (D-201). `truncated` is true when a capture was read only partially (D-202);
 * `unread_caps` is true when a capture file of the session was not read at all (and not
 * skipped by design), so its frames were never counted (CR-01).
 * `rounding`, `wpa_without_cipher_is_broken`, `pqc_safe_allowlist_size` and `card_order`
 * travel so two payloads stay comparable (D-195).
 */
export interface PqcPosture {
  session_id: number;
  name: string;
  local_start: string | null;
  /** The session's capture family (24-13), so posture copy never names airodump on a Kismet session. */
  collector_kind: "airodump" | "kismet" | null;
  aps: number;
  self_aps: number;
  beacons: string;
  truncated: boolean;
  unread_caps: boolean;
  rounding: string;
  wpa_without_cipher_is_broken: boolean;
  pqc_safe_allowlist_size: number;
  card_order: string[];
  buckets: PqcPostureBucketRow[];
  key_establishment: PqcPostureAxis;
  downgrade: PqcPostureDowngrade;
  legacy_ciphers: PqcPostureLegacy;
  broken: PqcPostureBroken;
  vendors: PqcPostureVendors;
  pmf: PqcPosturePmf;
  states: PqcPostureStates;
  captured: PqcCaptured;
}

/**
 * `GET /sessions/{id}/map` -- one session's route map (MAP-01, MAP-02). One GeoJSON
 * FeatureCollection (D-72): AP points placed from the track-derived estimate only (D-75),
 * coordinates [lon, lat] (D-81), the track split at every gap (D-73), and THREE top-level
 * counts read before any Leaflet call (D-80): unlocated_sightings (sightings),
 * unpositioned_aps (networks with no estimate) and ambiguous_aps (networks not placed
 * because their radius is ambiguous, D-219). The server appends the track feature LAST.
 */
export interface MapApProperties {
  kind: "ap";
  bssid: string;
  essid: string | null;
  hidden: boolean;
  is_self: boolean;
  security_class: string | null;
  band: string | null;
  best_power: number | null;
  vendor: string | null;
  locally_admin: boolean;
  est_method: string | null;
  err_m: number | null;
  /**
   * What `err_m` rests on, plus the cross-check figures (plan 26-07, XCK-03). REQUIRED, so an
   * adapter that drops them fails typecheck; the comparison-map adapter copies them.
   */
  err_basis: ErrBasisState;
  crosscheck_reason: string | null;
  radius_source_m: number | null;
  /**
   * Phase 25 (D-607, D-619): PMF, Mobile and span from this session, three states each,
   * for the popup. The marker style inputs above are unchanged (D-570; native draws no circle by D-643; XCK-03 supersedes D-571). Present on
   * every `GET /sessions/{id}/map` feature; ABSENT on features adapted from the comparison
   * map (`compareFeatures.ts`), whose payload does not carry them, so a reader treats a
   * missing value as "not served" and never invents a state.
   */
  pmf?: PmfState;
  mobile?: MobileState;
  span_m?: SpanState;
}

export interface MapApFeature {
  type: "Feature";
  properties: MapApProperties;
  geometry: { type: "Point"; coordinates: [number, number] };
}

export interface MapTrackFeature {
  type: "Feature";
  properties: { kind: "track"; segments: number };
  geometry: { type: "MultiLineString"; coordinates: [number, number][][] } | null;
}

export interface SessionMap {
  type: "FeatureCollection";
  features: Array<MapApFeature | MapTrackFeature>;
  unlocated_sightings: number;
  unpositioned_aps: number;
  ambiguous_aps: number;
  /** `SessionMap.placeholder_aps` (D-339). Read for the partition; never shown (D-349). */
  placeholder_aps: number;
  /** The session's collector family (D-591, from its capture file kind); null for an unknown session. */
  collector_kind: "airodump" | "kismet" | null;
  /**
   * Served on `GET /sessions/{id}/map` only (XCK-04, plan 26-07); absent on the
   * compare-adapted SessionMap built in map/compareFeatures.ts, read as not served.
   * Leaflet drops foreign members (D-80), so a reader takes these off the parsed JSON first.
   */
  position_check_state?: { state: "value" | "na" | "unknown"; reason: string | null };
  /** An int for a value state, null for na / unknown. */
  position_outlier_count?: number | null;
  /** Each AP more than `outlier_m` from the track; `from` is the drawn AP, `to` the track point. */
  position_outliers?: PositionOutlier[];
  floor_m?: number;
  outlier_m?: number;
}

/** One outlier connector (XCK-04): [lon, lat] endpoints and the residual in metres. */
export interface PositionOutlier {
  from: [number, number];
  to: [number, number];
  residual_m: number;
}

// --- Phase 10.2 reports (D-287) ---
//
// The wire types of the report endpoints. Field names are the pydantic schemas' exactly
// (`tests/test_report_wire_parity.py` pins the two). The run model carries FIGURES ONLY
// (D-273: a report stores a definition, never a stored result) and the browser never
// derives one (D-280): every delta is the server's signed `change`, every sentence is
// built in `format/report.ts` from the served numbers.

/** A report's scope: an explicit list of session keys, or an inclusive local-date range. */
export type ReportScope =
  | { kind: "sessions"; sessions: string[] }
  | { kind: "dates"; from: string; to: string };

/** One section of a stored definition. */
export type ReportSectionDef =
  | { type: "text"; text: string }
  | { type: "query"; saved_query_id: number; heading: string | null }
  | { type: "pqc" }
  | { type: "summary" }
  | { type: "compare"; radius_m: number };

/** The stored definition, version 1. */
export interface ReportDefinition {
  v: 1;
  default_scope: ReportScope;
  sections: ReportSectionDef[];
}

/** One row of `GET /reports`. */
export interface ReportSummary {
  id: number;
  name: string;
  sections: number;
  updated_utc: string;
}

/** A refusal's two fields, as the server words them. */
export interface ReportRefusal {
  error: string;
  operand: string;
  deleted?: DeletedSessionRef | null;
}

/** One stored report. `definition` is the canonical JSON text; the editor parses it. */
export interface ReportDetail {
  id: number;
  name: string;
  definition: string;
  created_utc: string;
  updated_utc: string;
  valid: boolean;
  refusal: ReportRefusal | null;
}

/** The server's report limits, so the editor states them without a second copy. */
export interface ReportLimits {
  max_sections: number;
  max_text_chars: number;
  max_name_chars: number;
}

/** One session a section was computed over: the "as of" the report names. */
export interface ReportAsOf {
  session_key: string;
  name: string;
  /** Naive session-local ISO string, never converted (see {@link SessionCard.local_start}). */
  local_start: string | null;
}

/** The resolved scope of a run. `undatable` holds sessions a date range cannot place. */
export interface ReportScopeOut {
  kind: "sessions" | "dates";
  from: string | null;
  to: string | null;
  sessions: ReportAsOf[];
  undatable: ReportAsOf[];
}

/** Why a query section was not computed (D-276, R-10.2-4). */
export interface ReportSectionRefusal {
  error: string;
  operand: string;
  kind: "missing" | "invalid" | "ambiguous";
  deleted?: DeletedSessionRef | null;
}

/** A query section's rows (capped, D-286) with its two denominators. */
export interface ReportQueryResult {
  rows: QueryRow[];
  total: number;
  scope_total: number;
  capped: boolean;
  /** What a collector-specific condition could not test (PAR-05, D-624); null when none. */
  disclosure: QueryDisclosure | null;
}

/** One session's PQC posture inside a section. */
export interface ReportPostureEntry {
  as_of: ReportAsOf;
  posture: PqcPosture;
}

/** One session's summary card inside a section. */
export interface ReportSummaryEntry {
  as_of: ReportAsOf;
  card: SessionCard;
}

/** A drive in the cross-session section and its role (D-498). */
export interface ReportCrossDrive {
  session_key: string;
  label: string | null;
  role: "baseline" | "comparison";
}

/** One network whose security changed between the drives (D-500). */
export interface ReportCrossChange {
  bssid: string;
  essid: string | null;
  hidden: boolean | null;
  security_from: string | null;
  security_to: string | null;
  security_direction: string | null;
}

/** Why the section could not compare (D-501, D-510). */
export interface ReportCrossUnavailable {
  reason: "drive_count" | "unordered";
  drive_count: number | null;
  label: string | null;
  session_key: string | null;
}

/** The cross-session comparison of one run side; `changes_more` is served, never subtracted. */
export interface ReportCrossSession {
  sessions: ReportCrossDrive[];
  coverage_radius_m: number | null;
  radius_is_default: boolean | null;
  headline: CompareHeadline | null;
  comparability: CompareComparability[] | null;
  changes: ReportCrossChange[];
  changes_total: number;
  changes_more: number;
  capped: boolean;
  unavailable: ReportCrossUnavailable | null;
}

/** One side (scope A or scope B) of one section. */
export interface ReportSide {
  status: "ok" | "refused" | "no_sessions" | "empty_scope" | "no_match";
  as_of: ReportAsOf[];
  outside_scope: boolean;
  refusal: ReportSectionRefusal | null;
  query: ReportQueryResult | null;
  posture: ReportPostureEntry[] | null;
  summary: ReportSummaryEntry[] | null;
  cross_session: ReportCrossSession | null;
}

/**
 * One compared figure. `change` is the server's signed difference and is null exactly
 * when `reason` is set; the browser never subtracts (D-279, D-280).
 */
export interface ReportDelta {
  key: string;
  a: number | null;
  a_of: number | null;
  b: number | null;
  b_of: number | null;
  change: number | null;
  reason: "not_a_count" | "empty_scope" | "unknown" | "na" | null;
  /** The collector of a side that cannot capture this figure (reason `na`); absent otherwise. */
  a_na?: "airodump" | "kismet" | "no_route" | null;
  b_na?: "airodump" | "kismet" | "no_route" | null;
}

/** The saved query a section ran, for the export's "Questions asked" and the table view. */
export interface ReportSavedQueryRef {
  id: number;
  name: string;
  canonical: string;
  hide: string[];
  sort: string;
  dir: "asc" | "desc";
}

/** Which side was classified from the CSV summary only (the sides differ, Pitfall 5). */
export interface ReportParseNote {
  csv_side: "A" | "B";
  ie_side: "A" | "B";
}

/** One section of a run. `index` is 1-based; `a` is null only for a text section. */
export interface ReportSectionOut {
  index: number;
  type: "text" | "query" | "pqc" | "summary" | "compare";
  heading: string | null;
  text: string | null;
  saved_query_id: number | null;
  radius_m: number | null;
  saved_query: ReportSavedQueryRef | null;
  a: ReportSide | null;
  b: ReportSide | null;
  deltas: ReportDelta[] | null;
  delta_note: "multi_session" | "scope_only" | null;
  parse_note: ReportParseNote | null;
}

/** The report a run belongs to. */
export interface ReportRunHeader {
  id: number;
  name: string;
  updated_utc: string;
  section_count: number;
}

/** The whole run model of `GET /reports/{id}/run`. */
export interface ReportRun {
  report: ReportRunHeader;
  generated_utc: string;
  scope: ReportScopeOut;
  compare_to: ReportScopeOut | null;
  sections: ReportSectionOut[];
}

// --- Phase 17: session rename and delete (wire shapes of backend/schemas.py) ---

/** One (id, session_key) pair a tab holds; the key guards against a reused id. */
export interface SessionRef {
  id: number;
  session_key: string;
}

/** `PATCH /sessions/{id}` response. `session_label` is null once the label is cleared. */
export interface SessionLabelResult {
  session_id: number;
  session_key: string;
  name: string;
  session_label: string | null;
}

/** A session named by an impact or delete response. */
export interface SessionIdentity {
  session_id: number;
  session_key: string;
  display_name: string;
}

export interface ImpactCounts {
  total: number;
  removed: number;
  kept: number;
}

export interface ImpactReport {
  id: number;
  name: string;
  via_saved_query: string | null;
}

export interface ImpactSavedQuery {
  id: number;
  name: string;
}

/** `POST /sessions/impact` response. */
export interface SessionImpact {
  sessions: SessionIdentity[];
  networks: ImpactCounts;
  clients: ImpactCounts;
  references: { reports: ImpactReport[]; saved_queries: ImpactSavedQuery[] };
  snapshots_kept: number;
}

/** `POST /sessions/delete` response. */
export interface SessionDeleteResult {
  deleted: SessionIdentity[];
  snapshot: string | null;
  snapshots_kept: number;
}

export interface SessionLinkSession {
  session_id: number;
  session_key: string;
  display_name: string;
  ingested_utc: string | null;
}

export interface SessionTombstone {
  id: number;
  session_key: string;
  label: string;
  deleted_utc: string;
}

export type SessionLinkState =
  | "live"
  | "moved"
  | "deleted"
  | "interstitial"
  | "mismatch"
  | "missing";

/** `GET /sessions/{id}/link?k=` response (SESS-10). */
export interface SessionLink {
  state: SessionLinkState;
  session: SessionLinkSession | null;
  tombstone: SessionTombstone | null;
  db: string;
}

// --- Compare (Phase 18 API, Phase 19 UI) ---
//
// The wire types of `GET /compare/networks` and `GET /compare/map`. Field names are
// `backend/schemas.py`'s exactly. The UI computes none of the figures (D-431): every count,
// status and reason is served.

/** The six comparison statuses (D-427, D-460). */
export type CompareStatus =
  | "persisting"
  | "changed"
  | "gone"
  | "not_re_surveyed"
  | "new"
  | "first_observed";

/** Why a coverage verdict was reached (D-429, D-433). */
export type CompareReason =
  | "covered"
  | "no_track"
  | "out_of_radius"
  | "track_gap"
  | "band_not_captured"
  | "band_unknown"
  | "no_position"
  | "position_uncertain";

/** An open string: a kind this build does not know must be tolerated, not typed away (D-471). */
export type CompareComparabilityKind = string;

/** Which estimate a coverage verdict tested (D-434). */
export interface CompareTestedAt {
  session_key: string;
  est_method: string | null;
  err_m: number | null;
}

/** The coverage verdict of a gone, not re-surveyed, new or first observed row (D-429, D-433). */
export interface CompareCoverage {
  reason: CompareReason;
  radius_m: number;
  tested_at: CompareTestedAt | null;
  /** Per-drive verdict by `session_key`; a drive absent here has no verdict (D-475). */
  by_session: Record<string, string>;
}

/** The one drive's estimate a row is drawn from (D-438, D-449). */
export interface CompareObservation {
  session_key: string;
  est_lat: number | null;
  est_lon: number | null;
  est_method: string | null;
  err_m: number | null;
  /** XCK-03 (plan 26-07): what `err_m` rests on, for this observation's own session. */
  err_basis: ErrBasisState;
  crosscheck_reason: string | null;
  radius_source_m: number | null;
  /** The collector family of the drive this observation came from (D-579); null when unknown. */
  collector_kind: "airodump" | "kismet" | null;
  /** D-626: this observation's own session values, three states each (never another drive's). */
  pmf: PmfState;
  mobile: MobileState;
  span_m: SpanState;
}

/** One drive whose value for a compared collector field could not be used (D-625). */
export interface CompareNotComparable {
  /**
   * compare.COMPARED_COLLECTOR_FIELDS: "pmf" or "mobile"; "security_class" carries a
   * reviewed category code as `reason` (D-656).
   */
  field: "pmf" | "mobile" | "security_class";
  /** The collector that cannot capture it (n/a), the unknown reason, or the security category code. */
  reason: string;
  session_key: string;
  /**
   * The baseline side's security class, on the "security_class" entry only; null on every
   * other entry. The row's security_from/to/direction stay null on an explained row.
   */
  from_class?: string | null;
  /** The comparison side's security class, on the "security_class" entry only; null otherwise. */
  to_class?: string | null;
}

/** One BSSID across the selected drives (D-427, D-428); `vendor` added by D-476. */
export interface CompareRow {
  bssid: string;
  essid: string | null;
  hidden: boolean | null;
  channel: number | null;
  band: string | null;
  security_class: string | null;
  best_power: number | null;
  vendor: string | null;
  status: CompareStatus;
  randomized: boolean;
  is_self: boolean;
  seen_in: string[];
  seen_count: number;
  varies: string[];
  /** D-625: collector fields a drive could not supply; never a change, never a variance. */
  not_comparable: CompareNotComparable[];
  security_from: string | null;
  security_to: string | null;
  // compare.DIRECTIONS (D-488, D-511): null on every non-changed row.
  security_direction: SecurityDirection | null;
  gone_evidence: string[];
  new_evidence: string[];
  coverage: CompareCoverage | null;
  observation: CompareObservation | null;
}

/** compare.DIRECTIONS: the direction of a security change (D-488). */
export type SecurityDirection = "downgrade" | "upgrade" | "same_tier";

/** A headline figure with its denominator and the server's words for it (D-431). */
export interface CompareCount {
  count: number;
  of: number;
  of_label: string;
}

/** The changed figure plus its downgrade subset, same pool and denominator (D-488). */
export interface CompareChangedCount extends CompareCount {
  downgrades: number;
}

export interface CompareUnion {
  count: number;
  of_label: string;
}

export interface CompareRandomized {
  count: number;
  of: number;
  of_label: string;
  by_session: Record<string, number>;
}

/** D-656: security differences explained by the collector, with the per-category split. */
export interface CompareExplained {
  count: number;
  of: number;
  of_label: string;
  by_category: Record<string, number>;
}

/** The denominated headline over the full union, never over the page (D-430, D-431). */
export interface CompareHeadline {
  persisting: CompareCount;
  changed: CompareChangedCount;
  gone: CompareCount;
  not_re_surveyed: CompareCount;
  new: CompareCount;
  first_observed: CompareCount;
  union: CompareUnion;
  randomized: CompareRandomized;
  security_explained: CompareExplained;
  self_excluded: boolean;
}

/** One disclosed way the drives are not like for like (D-437, D-448, D-471). */
export interface CompareComparability {
  kind: CompareComparabilityKind;
  session_keys: string[];
  detail: string;
  /** D-632: the collector-only fields a collector_differs entry names; empty otherwise. */
  fields: string[];
}

/** A selected drive and its role (D-426). */
export interface CompareSession {
  session_key: string;
  label: string | null;
  start_utc: string | null;
  role: "baseline" | "comparison";
  /** The drive's collector family (served `collector_kind`, D-578); null when unknown. */
  collector_kind: "airodump" | "kismet" | null;
}

/** `GET /compare/networks`; `total` counts rows after the filters (D-428). */
export interface ComparePage {
  rows: CompareRow[];
  total: number;
  limit: number;
  offset: number;
  headline: CompareHeadline;
  comparability: CompareComparability[];
  coverage_radius_m: number;
  radius_is_default: boolean;
  sessions: CompareSession[];
}

/** An AP point on the comparison map (D-476, D-477): one drive's estimate plus the status. */
export interface CompareMapApProperties {
  kind: "ap";
  bssid: string;
  essid: string | null;
  hidden: boolean;
  security_class: string | null;
  band: string | null;
  vendor: string | null;
  randomized: boolean;
  is_self: boolean;
  session_key: string;
  est_method: string | null;
  err_m: number | null;
  /** XCK-03 (plan 26-07): the basis of `err_m`, copied from the observation drive's map row. */
  err_basis: ErrBasisState;
  crosscheck_reason: string | null;
  radius_source_m: number | null;
  status: CompareStatus;
  seen_in: string[];
  best_power: number | null;
  coverage: CompareCoverage | null;
  security_from: string | null;
  security_to: string | null;
  // compare.DIRECTIONS (D-488, D-511): null on every non-changed row.
  security_direction: SecurityDirection | null;
  varies: string[];
  /** D-625: verbatim from the classified row, beside varies. */
  not_comparable: CompareNotComparable[];
}

export interface CompareMapApFeature {
  type: "Feature";
  properties: CompareMapApProperties;
  geometry: { type: "Point"; coordinates: [number, number] };
}

/** One drive's track; `geometry` is null when the drive has none (D-466). */
export interface CompareMapTrackFeature {
  type: "Feature";
  properties: { kind: "track"; session_key: string; segments: number };
  geometry: { type: "MultiLineString"; coordinates: [number, number][][] } | null;
}

/** What one drive could not draw (D-470). */
export interface CompareOmitted {
  ambiguous: number;
  unpositioned: number;
  placeholder: number;
  unlocated_sightings: number;
}

/** `GET /compare/map` (D-465..D-470). */
export interface CompareMap {
  type: "FeatureCollection";
  features: Array<CompareMapApFeature | CompareMapTrackFeature>;
  omitted: Record<string, CompareOmitted>;
  ambiguous_placed_elsewhere: Record<string, number>;
  headline: CompareHeadline;
  comparability: CompareComparability[];
  coverage_radius_m: number;
  radius_is_default: boolean;
  sessions: CompareSession[];
}

/*
 * The three-state collector-specific field (Phase 25 UI-SPEC "Data needs the UI depends
 * on"; D-622). The server decides the state, the browser only lays it out. An `na` state
 * carries the collector that cannot capture the field; an `unknown` state carries a
 * closed reason code (PMF: undecoded, no_rsn_element, no_beacon, beacons_not_parsed,
 * pre_v3; Mobile: no_location, bad_box, pre_v3). Defined once for every display plan.
 */
export type FieldState<T> =
  | { state: "value"; value: T; reason: null }
  | { state: "na"; value: null; reason: "airodump" | "kismet" }
  | { state: "unknown"; value: null; reason: string };

export type PmfKey = "required" | "capable" | "absent" | "malformed";
export type PmfState = FieldState<PmfKey>;
export type MobileState = FieldState<boolean>;
/** The basis of an error radius (plan 26-06, XCK-03); `unknown` carries `not_cross_checked`. */
export type ErrBasisKey =
  | "tested"
  | "session_p95"
  | "floor_untested"
  | "floor_no_route"
  | "interpolation";
export type ErrBasisState = FieldState<ErrBasisKey>;
/** Span in raw metres; the UI applies only the display rule `spanText`. */
export type SpanState = FieldState<number>;
