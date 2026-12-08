/**
 * Shared, typed fixtures for the frontend test suite.
 *
 * WHY THE HONESTY CASES EXIST. Five of the cards below (`cardNoMeta`, `cardNoTrack`,
 * `cardNoSourceFiles`, `cardNoManifest`, and the two integrity variants) are not
 * variety for its own sake.
 * Without them the component tests only ever see the happy path, and every branch this
 * phase's contract exists to protect -- D-09's unknown-is-not-zero, D-12's no-GPS-track
 * is-not-zero-percent, D-20's no-manifest-is-not-verified -- goes green while never
 * being executed. That is `tests/conftest.py`'s builder discipline carried across
 * languages: the same reasoning as `build_degenerate_estimate_db`, which exists so the
 * degenerate case is a fixture a test can demand rather than a branch nobody reaches.
 *
 * WIRE SHAPES. The types are IMPORTED from `../api/types`, which hand-mirrors
 * `backend/schemas.py` -- the source of truth. They were declared locally here in
 * 05-01 only because `src/api/types.ts` did not exist yet; plan 05-06 landed it and
 * deleted the local aliases, so there is ONE definition of the wire shape and not a
 * second copy that can drift out of agreement with the first. Note `session_id` (not
 * `id`) and the required `gps_fixes` and top-level `has_track`, all of which the
 * plan's summarised interface block omitted.
 */

import type {
  ApiRefusal,
  ApObservation,
  ClientObservation,
  CompareHeadline,
  CompareMap,
  CompareMapApFeature,
  CompareMapApProperties,
  ComparePage,
  CompareRow,
  CompareSession,
  CompareStatus,
  GeoAttribution,
  MapApFeature,
  MapApProperties,
  MapTrackFeature,
  NetworkDetail,
  PlaceholderDetail,
  NetworkPage,
  NetworkRow,
  PqcDetail,
  PqcPosture,
  PqcVerdict,
  ProbeTally,
  SessionCard,
  SessionMap,
  Summary,
  TrackStates,
  Uptime,
  UptimeReading,
} from "../api/types.ts";

/**
 * The happy path, shaped like the ref-drive drive the regression gate is built on:
 * a real collector version, a full `.meta`, a GPS track, and the 7/7 integrity the
 * approved 8.1 wireframe renders.
 */
export const cardHappy: SessionCard = {
  session_id: 1,
  session_key: "ref-drive-2025-09-16",
  name: "ref-drive",
  session_label: null,
  collector: "airodump-ng 1.7",
  start_utc: "2025-09-17T01:42:00+00:00",
  end_utc: "2025-09-17T03:39:15+00:00",
  tz_offset_min: -360,
  ingested_utc: utcMicros("2026-09-28T14:03:22", "123456"),
  has_track: true,
  local_start: "2025-09-16T19:42:00",
  duration_s: 7035,
  distance_driven_m: 28990.0,
  gps_gaps: 7,
  airodump_restarts: 2,
  collector_kind: "airodump",
  local_start_reason: null,
  kismet: null,
  kismet_alerts: { state: "na", reason: "airodump", non_system: null, system: null, items: null },
  position_check: {
    state: "na",
    reason: "airodump",
    verdict: null,
    ap: null,
    clients: null,
    constants: null,
  },
  aps: 3706,
  aps_5ghz: 3651,
  clients: 728,
  gps_fixes: 6418,
  placeholder_aps: 0,
  placeholder_stations: 0,
  placeholder_bssids: [],
  integrity: {
    by_integrity: { verified: 7 },
    verified: 7,
    verifiable: 7,
    files: 7,
  },
  positioning: {
    session_id: 1,
    has_track: true,
    sightings: 4076,
    track: 3458,
    interp: 269,
    native: 0,
    pct_native: 0.0,
    none: 349,
    located: 3727,
    pct_track: 84.8,
    pct_interp: 6.4,
    pct_none: 8.8,
    percent_located: 91.2,
  },
};

/**
 * HONESTY CASE for V-12 / D-09 / D-19 -- the `.meta`-less session.
 *
 * Every field a missing `.meta` leaves unrecorded is `null` here, with NO `0` default.
 * `airodump_restarts` is the one that matters most: `engine/ingest.py:109` writes
 * `int(meta.get('airodump_restarts', 0) or 0)`, so before D-19 this arrived as a
 * measured-false `0` and the `UnknownValue` branch the UI-SPEC requires was
 * unreachable. `backend/queries.py::session_meta` now returns `None`, which is what
 * this fixture asserts the frontend will be given.
 *
 * `collector` is deliberately the literal string `"legacy airodump"`, NOT `null`:
 * `engine/ingest.py:105` writes exactly that when there is no `.meta`, so `collector`
 * is never null in practice (D-21). It is a truthful classification but not a
 * collector VERSION, and must not wear version chrome.
 *
 * `distance_driven_m` stays `0.0` rather than `null` -- it is a haversine sum over
 * fewer than two fixes, which is a derived zero and not an unknown (D-10).
 */
export const cardNoMeta: SessionCard = {
  session_id: 2,
  session_key: "no-meta-folder",
  name: "no-meta-folder",
  session_label: null,
  collector: "legacy airodump",
  start_utc: null,
  end_utc: null,
  tz_offset_min: null,
  ingested_utc: utcMicros("2026-09-28T15:10:04", "998001"),
  has_track: true,
  local_start: null,
  duration_s: null,
  distance_driven_m: 0.0,
  gps_gaps: null,
  airodump_restarts: null,
  collector_kind: "airodump",
  local_start_reason: "no_meta",
  kismet: null,
  kismet_alerts: { state: "na", reason: "airodump", non_system: null, system: null, items: null },
  position_check: {
    state: "na",
    reason: "airodump",
    verdict: null,
    ap: null,
    clients: null,
    constants: null,
  },
  aps: 118,
  aps_5ghz: 31,
  clients: 44,
  gps_fixes: 12,
  placeholder_aps: 0,
  placeholder_stations: 0,
  placeholder_bssids: [],
  integrity: {
    by_integrity: { verified: 3 },
    verified: 3,
    verifiable: 3,
    files: 3,
  },
  positioning: {
    session_id: 2,
    has_track: true,
    sightings: 140,
    track: 96,
    interp: 14,
    native: 0,
    pct_native: 0.0,
    none: 30,
    located: 110,
    pct_track: 68.6,
    pct_interp: 10.0,
    pct_none: 21.4,
    percent_located: 78.6,
  },
};

/**
 * HONESTY CASE for V-16 / D-12 -- a session ingested with no `.gpsjson`.
 *
 * "There was no track to position from" and "nothing could be positioned" are
 * different facts and must not render alike. This card must produce `no GPS track`,
 * never `0% located` and never a dimmed em-dash: it is a known state, not an unknown
 * value. Note `has_track: false` appears BOTH at the top level and inside
 * `positioning` -- `backend/schemas.py` carries it in both places, and a test that
 * flips only one of them is testing a shape the API never sends.
 */
export const cardNoTrack: SessionCard = {
  session_id: 3,
  session_key: "trackless-drive",
  name: "Trackless drive",
  session_label: null,
  collector: "airodump-ng 1.7",
  start_utc: "2025-10-02T18:05:00+00:00",
  end_utc: "2025-10-02T18:51:00+00:00",
  tz_offset_min: -360,
  ingested_utc: utcMicros("2026-09-28T15:44:19", "220145"),
  has_track: false,
  local_start: "2025-10-02T12:05:00",
  duration_s: 2760,
  distance_driven_m: 0.0,
  gps_gaps: 0,
  airodump_restarts: 0,
  collector_kind: "airodump",
  local_start_reason: null,
  kismet: null,
  kismet_alerts: { state: "na", reason: "airodump", non_system: null, system: null, items: null },
  position_check: {
    state: "na",
    reason: "airodump",
    verdict: null,
    ap: null,
    clients: null,
    constants: null,
  },
  aps: 412,
  aps_5ghz: 140,
  clients: 97,
  gps_fixes: 0,
  placeholder_aps: 0,
  placeholder_stations: 0,
  placeholder_bssids: [],
  integrity: {
    by_integrity: { verified: 5 },
    verified: 5,
    verifiable: 5,
    files: 5,
  },
  positioning: {
    session_id: 3,
    has_track: false,
    sightings: 488,
    track: 0,
    interp: 0,
    native: 0,
    pct_native: 0.0,
    none: 488,
    located: 0,
    pct_track: 0.0,
    pct_interp: 0.0,
    pct_none: 100.0,
    percent_located: 0.0,
  },
};

/**
 * A drive-c-shaped Kismet card (D-574 / D-576 / D-577 / D-593): the family is served,
 * restarts are null (Kismet records none), gps_gaps is counted over the ingested route,
 * every sighting is native, and the `kismet` block carries the denominators and the
 * remainder (939 devices PROWL does not ingest). Counts only.
 */
export const cardKismet: SessionCard = {
  session_id: 5,
  session_key: "drive-c-20210417-093000",
  name: "drive-c",
  session_label: null,
  collector: "kismet_wardrive v2.1",
  start_utc: "2026-09-12T00:14:47+00:00",
  end_utc: "2026-09-12T01:38:00+00:00",
  tz_offset_min: -240,
  ingested_utc: utcMicros("2026-09-13T08:14:05", "412907"),
  has_track: true,
  local_start: "2021-04-17T09:30:47",
  duration_s: 4993,
  distance_driven_m: 41200.0,
  gps_gaps: 0,
  airodump_restarts: null,
  collector_kind: "kismet",
  local_start_reason: null,
  kismet: {
    logged_packets: 17532,
    aps_located: 4356,
    aps_total: 4571,
    remainder: [
      {
        kismet_type: "Wi-Fi Bridged",
        label: "Bridged",
        devices: 752,
        reason: "wired, never transmitted",
      },
      {
        kismet_type: "Wi-Fi Device",
        label: "Device",
        devices: 187,
        reason: "unclassified",
      },
    ],
    remainder_total: 939,
  },
  kismet_alerts: {
    state: "value",
    reason: null,
    non_system: 2,
    system: 1,
    items: [
      { header: "ROOTUSER", alert_class: "SYSTEM", t: 1789172087.95364 },
      { header: "NOCLIENTMFP", alert_class: "SPOOF", t: 1789172249.49883 },
      { header: "NOCLIENTMFP", alert_class: "SPOOF", t: 1789172262.17904 },
    ],
  },
  position_check: {
    state: "value",
    reason: null,
    verdict: "agrees",
    ap: {
      population: 4571,
      tested: 4356,
      no_fix: 215,
      no_fix_time: 0,
      no_track_near: 0,
      outside_track_window: 0,
      no_route: 0,
      residual_p50_m: 0.06,
      residual_p95_m: 0.09,
      residual_max_m: 0.74,
      offset_n: 4189,
      offset_p5_s: 1.31,
      offset_p50_s: 2.08,
      offset_p95_s: 2.63,
      offset_too_large: false,
      offset_no_speed: 0,
      timejoin_p50_m: 14.3,
    },
    clients: {
      tested: 688,
      no_fix: 416,
      untested_other: 0,
      residual_p50_m: 0.07,
      residual_p95_m: 0.09,
      residual_max_m: 0.81,
      offset_n: 647,
      offset_p50_s: 2.17,
    },
    constants: {
      window_s: 30.0,
      speed_floor_ms: 3.0,
      floor_m: 1,
      outlier_m: 10,
      agrees_p95_m: 1,
      partly_p95_m: 10,
      min_tested: 30,
    },
  },
  aps: 4571,
  aps_5ghz: 1200,
  clients: 1104,
  gps_fixes: 3871,
  placeholder_aps: 0,
  placeholder_stations: 0,
  placeholder_bssids: [],
  integrity: {
    by_integrity: { verified: 4 },
    verified: 4,
    verifiable: 4,
    files: 4,
  },
  positioning: {
    session_id: 5,
    has_track: true,
    sightings: 17532,
    track: 0,
    interp: 0,
    native: 17532,
    pct_native: 100.0,
    none: 0,
    located: 17532,
    pct_track: 0.0,
    pct_interp: 0.0,
    pct_none: 0.0,
    percent_located: 100.0,
  },
};

/** A Kismet card with no ingested route (D-559 / D-602): `has_track` false, no fixes. */
export const cardKismetNoRoute: SessionCard = {
  ...cardKismet,
  session_id: 6,
  session_key: "kismet-no-route",
  name: "kismet-no-route",
  has_track: false,
  distance_driven_m: 0.0,
  gps_gaps: 0,
  gps_fixes: 0,
  positioning: { ...cardKismet.positioning, session_id: 6, has_track: false },
  position_check: {
    state: "na",
    reason: "no_route",
    verdict: null,
    ap: null,
    clients: null,
    constants: null,
  },
};

/** A Kismet card whose session has no cross-check summary yet (XCK-01 unknown arm). */
export const cardKismetNotCrossChecked: SessionCard = {
  ...cardKismet,
  session_id: 7,
  session_key: "kismet-not-cross-checked",
  name: "kismet-not-cross-checked",
  position_check: {
    state: "unknown",
    reason: "not_cross_checked",
    verdict: null,
    ap: null,
    clients: null,
    constants: null,
  },
};

/**
 * Kismet value-state verdict fixtures (XCK-02). Each verdict is the one
 * `crosscheck.verdict` returns for its figures under the served constants
 * (agrees_p95_m 1, partly_p95_m 10, min_tested 30); every other field is `cardKismet`'s.
 */
const valueCheck = cardKismet.position_check;

export const cardKismetPartly: SessionCard = {
  ...cardKismet,
  session_id: 8,
  session_key: "kismet-partly",
  name: "kismet-partly",
  position_check: {
    ...valueCheck,
    verdict: "partly",
    ap: { ...valueCheck.ap!, residual_p95_m: 4.2 },
  },
};

export const cardKismetDisagrees: SessionCard = {
  ...cardKismet,
  session_id: 9,
  session_key: "kismet-disagrees",
  name: "kismet-disagrees",
  position_check: {
    ...valueCheck,
    verdict: "disagrees",
    ap: { ...valueCheck.ap!, residual_p95_m: 23.5 },
  },
};

/** Fewer than 30 tested APs: no verdict claim, the residual figures stay present (D-650). */
export const cardKismetTooFew: SessionCard = {
  ...cardKismet,
  session_id: 10,
  session_key: "kismet-too-few",
  name: "kismet-too-few",
  position_check: {
    ...valueCheck,
    verdict: "too_few",
    ap: { ...valueCheck.ap!, tested: 12, population: 235, residual_p95_m: 0.09 },
  },
};

/**
 * HONESTY CASE for V-13 / D-20 -- a session with NO SOURCE FILE ROWS AT ALL.
 *
 * Measured during research: `{by_integrity: {}, verified: 0, verifiable: 0, files: 0}`.
 * Run through the green arm this satisfies every condition (`0 == 0`, no other key)
 * and the badge renders `✓ 0/0 verified` -- the badge asserting verification for a
 * session where nothing was verified and nothing COULD be. That is D-09's invented
 * value wearing a checkmark. The `verifiable == 0` arm must be evaluated FIRST, and
 * this fixture is what proves it is.
 *
 * **RENAMED (CR-01). This was called `cardNoManifest` and it is not that shape.**
 * 05-VERIFICATION records this payload as arising from a NAME-PREFIX MISMATCH -- the
 * staged filenames did not begin with `{name}-`, so the engine's glob found nothing
 * and wrote no `source_file` rows. It is a real state an operator can reach, so it is
 * kept; it is simply not what "no manifest" means. The genuine manifest-less payload
 * is `cardNoManifest` below, and it has `verifiable: 7`. Asserting arm 1 over THIS
 * fixture alone left the real no-manifest payload rendering a red `0/7` unobserved.
 */
export const cardNoSourceFiles: SessionCard = {
  session_id: 4,
  session_key: "unmanifested",
  name: "Unmanifested capture",
  session_label: null,
  collector: "legacy airodump",
  start_utc: null,
  end_utc: null,
  tz_offset_min: null,
  ingested_utc: utcMicros("2026-09-28T16:02:51", "004003"),
  has_track: true,
  local_start: null,
  duration_s: null,
  distance_driven_m: 1204.5,
  gps_gaps: null,
  airodump_restarts: null,
  collector_kind: "airodump",
  local_start_reason: "no_meta",
  kismet: null,
  kismet_alerts: { state: "na", reason: "airodump", non_system: null, system: null, items: null },
  position_check: {
    state: "na",
    reason: "airodump",
    verdict: null,
    ap: null,
    clients: null,
    constants: null,
  },
  aps: 63,
  aps_5ghz: 18,
  clients: 22,
  gps_fixes: 301,
  placeholder_aps: 0,
  placeholder_stations: 0,
  placeholder_bssids: [],
  integrity: {
    by_integrity: {},
    verified: 0,
    verifiable: 0,
    files: 0,
  },
  positioning: {
    session_id: 4,
    has_track: true,
    sightings: 77,
    track: 61,
    interp: 9,
    native: 0,
    pct_native: 0.0,
    none: 7,
    located: 70,
    pct_track: 79.2,
    pct_interp: 11.7,
    pct_none: 9.1,
    percent_located: 90.9,
  },
};

/**
 * HONESTY CASE for V-13 / D-20 -- the REAL no-manifest payload (CR-01).
 *
 * **MEASURED, not inferred.** `fixtures/` re-ingested with the `.sha256` deleted, read
 * back through `backend/queries.py::integrity_summary`:
 *
 *     {'by_integrity': {'no_manifest': 7}, 'verified': 0, 'verifiable': 7, 'files': 7}
 *
 * `verifiable` is **7, not 0**, because `engine/ingest.py:142` writes the literal
 * `no_manifest` for every discovered file when the folder carries no `.sha256`, and
 * `BADGE_EXCLUDED_INTEGRITY` excludes only `not_listed` -- so those rows count toward
 * the denominator. Under arm 1's original `verifiable === 0` gate this payload fell
 * through to the MISMATCH arm and rendered a red `✕ 0/7 verified` whose title accused
 * seven files of failing a hash check against a manifest that does not exist.
 *
 * This fixture is the one that makes V-13 non-vacuous: the arm it names is only
 * reachable by this shape, and the old fixture could not exhibit it.
 */
export const cardNoManifest: SessionCard = {
  ...cardNoSourceFiles,
  session_id: 7,
  session_key: "unmanifested-rows",
  name: "Unmanifested capture (files present)",
  integrity: {
    by_integrity: { no_manifest: 7 },
    verified: 0,
    verifiable: 7,
    files: 7,
  },
};

/**
 * The amber integrity arm: a file is present but absent from the `.sha256` manifest.
 * This is the eighth-file case already observed on ref-drive -- a manifest cannot list its
 * own hash. `verified == verifiable` here, so the badge must not round it into the
 * clean case; the extra `not_listed` clause is what distinguishes it, in TEXT.
 * Note the denominator is `verifiable` (7) and never `files` (8): `7/8` would read as
 * a file having FAILED verification, which did not happen (T-03-37).
 */
export const cardNotListed: SessionCard = {
  ...cardHappy,
  session_id: 5,
  session_key: "ref-drive-not-listed",
  name: "ref-drive (manifest not self-listing)",
  integrity: {
    by_integrity: { verified: 7, not_listed: 1 },
    verified: 7,
    verifiable: 7,
    files: 8,
  },
};

/**
 * The red integrity arm: a real mismatch. `verified < verifiable`, and the ratio
 * itself differs (`6/7`), so the fact survives with no colour at all.
 */
export const cardMismatch: SessionCard = {
  ...cardHappy,
  session_id: 6,
  session_key: "ref-drive-mismatch",
  name: "ref-drive (hash mismatch)",
  integrity: {
    by_integrity: { verified: 6, mismatch: 1 },
    verified: 6,
    verifiable: 7,
    files: 7,
  },
};

/** DB-wide figures matching the ref-drive regression fixture. */
export const summaryRef: Summary = {
  sessions: 4,
  aps: 3706,
  clients: 728,
  sightings: 4076,
  track: 3458,
  interp: 269,
  native: 0,
  gps_coverage: 91.2,
  pct_track: 84.8,
  pct_interp: 6.4,
  pct_native: 0.0,
  sessions_without_track: 0,
  collector_kinds: ["airodump"],
  snapshots_kept: 5,
};

/**
 * The empty database (D-08). These are REAL zeros -- genuine counts over an empty set,
 * a derived zero and not D-55's invented one -- so rendering them is honest and the
 * metric row is NOT hidden. The GPS-coverage sub-line reads `no sightings yet` rather
 * than a percentage split of nothing.
 */
export const summaryEmpty: Summary = {
  sessions: 0,
  aps: 0,
  clients: 0,
  sightings: 0,
  track: 0,
  interp: 0,
  native: 0,
  gps_coverage: 0.0,
  pct_track: 0.0,
  pct_interp: 0.0,
  pct_native: 0.0,
  sessions_without_track: 0,
  collector_kinds: ["airodump"],
  snapshots_kept: 5,
};

/* ===========================================================================
 * NETWORK ROWS — the honesty set for the Phase 6 table (API-06 / TBL-03 / TBL-04).
 *
 * WHY THESE ARE HAND-BUILT, AND WHICH OF THEM REF-DRIVE ACTUALLY CONTAINS.
 *
 * **TEN of the fifteen fixtures below, spanning NINE distinct branches, are
 * structurally unachievable against the ref-drive capture.** `essid IS NULL` supplies TWO
 * of the ten (hidden and not) over one branch, which is why ten fixtures cover nine
 * branches. The nine are: `security_class = 'wpa3'`, `security_class IS NULL`,
 * `essid IS NULL`, `essid = '' AND hidden = 0`, `hidden = 1` carrying a name, a literal
 * `<hidden>` ESSID, `best_power IS NULL`, `band IS NULL`, and an ESSID containing `<`
 * or `>`. Counts are 06-RESEARCH § Measurement 2, extended by `security_class IS NULL`,
 * `band IS NULL` and the angle-bracket ESSID, which Measurement 2's narrower "seven"
 * did not enumerate; this set is a strict superset of that seven.
 *
 * The five ref-drive-BACKED fixtures are `rowNamed` (2,449 rows), `rowBlankHidden` (1,254),
 * `rowNullChannel` (85), `rowNullVendor` (45) and `rowSelf` (8). Every other fixture
 * here is FIXTURE-ONLY: ref-drive holds zero rows of it.
 *
 * That is why they are hand-built rather than queried. D-83's six `(essid, hidden)`
 * renderings collapse to TWO observable ones on ref-drive — 2,449 named-and-not-hidden and
 * 1,254 blank-and-hidden — so a test claiming to exercise the other four against the
 * ref-drive database would be STATE.md hazard shape 1 verbatim: it would pass while
 * examining nothing, which is exactly the shape that produced review finding CR-01 in
 * Phase 5. The same argument the five honesty CARDS above are built on, carried to the
 * table, and the same argument `tests/conftest.py::build_degenerate_estimate_db` makes
 * on the Python side — the degenerate case must be a fixture a test can DEMAND rather
 * than a branch nobody reaches.
 *
 * Every fixture is annotated `: NetworkRow` and derived by spreading `rowNamed`, so a
 * field rename or a dropped field in the base literal is a COMPILE error rather than a
 * confusing runtime failure in a Wave 2 component test that is actually correct. There
 * are no optional markers on `NetworkRow`, which is what makes that gate real.
 * =========================================================================== */

/**
 * The base literal: all 18 fields, ref-drive-shaped values. D-83's `named` rendering —
 * non-empty `essid`, `hidden: false`. **ref-drive: 2,449 rows. REF-DRIVE-BACKED.**
 *
 * The one D-83 rendering the capture has in quantity, and the row every other fixture
 * below is a spread of.
 */
export const rowNamed: NetworkRow = {
  bssid: fixtureMac("33"),
  essid: "ref-drive Guest",
  hidden: false,
  is_self: false,
  locally_admin: false,

  channel: 6,
  band: "2.4",
  security_class: "wpa2",
  vendor: "NETGEAR",
  best_power: -42,
  first_seen_utc: 1758074520.0,
  last_seen_utc: 1758080940.0,

  est_lat: 41.7355,
  est_lon: -111.8344,
  est_method: "strongest_sighting",
  err_m: null,
  err_basis: { state: "na", value: null, reason: "airodump" },
  crosscheck_reason: null,
  radius_source_m: null,

  pqc: pqcOf(),
  geo: geoOf(),

  collector_kind: "airodump",
  kismet_type: null,

  pmf: { state: "unknown", value: null, reason: "beacons_not_parsed" },
  mobile: { state: "na", value: null, reason: "airodump" },
  span_m: { state: "na", value: null, reason: "airodump" },
};

/** A Kismet row placed from Kismet's own peak fix: native_peak, no error radius (D-581). */
export const nativeNetworkRow: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("4a"),
  est_method: "native_peak",
  err_m: 1,
  err_basis: { state: "value", value: "tested", reason: null },
  crosscheck_reason: null,
  radius_source_m: 0.05,
  collector_kind: "kismet",
  kismet_type: "Wi-Fi AP",
  pmf: { state: "value", value: "capable", reason: null },
  mobile: { state: "value", value: false, reason: null },
  span_m: { state: "value", value: 42.5, reason: null },
};

/** A Kismet row with no position at all (est_method null). */
export const notLocatedKismetRow: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("4b"),
  est_lat: null,
  est_lon: null,
  est_method: null,
  err_m: null,
  err_basis: { state: "na", value: null, reason: "kismet" },
  crosscheck_reason: null,
  radius_source_m: null,
  collector_kind: "kismet",
  kismet_type: "Wi-Fi Ad-Hoc",
  pmf: { state: "unknown", value: null, reason: "no_beacon" },
  mobile: { state: "unknown", value: null, reason: "no_location" },
  span_m: { state: "unknown", value: null, reason: "no_location" },
};

/**
 * D-83: non-empty `essid` AND `hidden: true`. **ref-drive: 0 rows. FIXTURE-ONLY.**
 *
 * The truthful rendering of an AP whose name was recovered elsewhere in the capture:
 * the NAME *and* the hidden glyph, because D-83 drives the glyph off `hidden` and the
 * text off `essid`. A renderer that lets `hidden` override the text would show
 * `<hidden>` for a row whose name the capture actually knows.
 */
export const rowNamedHidden: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("34"),
  essid: "Recovered Name",
  hidden: true,
};

/**
 * D-83: `essid: ""` with `hidden: true`. **ref-drive: 1,254 rows. REF-DRIVE-BACKED.**
 *
 * The capture's other observable rendering, and the reason D-67 refused to coalesce:
 * this is a MEASURED, POPULATED state — the AP broadcast a blank name and `hidden` says
 * so — not an absence. Renders the literal placeholder text `<hidden>` plus the glyph.
 */
export const rowBlankHidden: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("35"),
  essid: "",
  hidden: true,
};

/**
 * D-83: `essid: ""` with `hidden: false`. **ref-drive: 0 rows. FIXTURE-ONLY.**
 *
 * A blank name with no hidden flag. Placeholder text, NO glyph — the pair that proves
 * the glyph is driven by `hidden` alone and not inferred from the empty string.
 */
export const rowBlankNotHidden: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("36"),
  essid: "",
  hidden: false,
};

/**
 * D-83's THIRD wire state: `essid: null`, `hidden: false`. **ref-drive: 0 rows.
 * FIXTURE-ONLY.**
 *
 * No name is recorded for this row AT ALL — a different fact from `""`, and the reason
 * `backend/schemas.py::NetworkRow` was WIDENED to `str | None` rather than the query
 * coalescing (D-67). Must render `UnknownValue`'s dimmed dash, NEVER `<hidden>`.
 */
export const rowAbsentEssid: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("37"),
  essid: null,
  hidden: false,
};

/**
 * D-83: `essid: null` AND `hidden: true`. **ref-drive: 0 rows. FIXTURE-ONLY.**
 *
 * The sixth and last `(essid, hidden)` combination: `UnknownValue` AND the glyph. The
 * second fixture over the single `essid IS NULL` branch, which is why ten fixtures span
 * nine branches.
 */
export const rowAbsentEssidHidden: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("38"),
  essid: null,
  hidden: true,
};

/**
 * An ESSID that is LITERALLY the eight characters `<hidden>`, with `hidden: false`.
 * **ref-drive: 0 rows. FIXTURE-ONLY.**
 *
 * The disambiguation case D-67 refused to let the server destroy: if the backend had
 * substituted a `"(hidden)"` placeholder for blank names, the frontend could not tell
 * this AP — genuinely broadcasting that text, not hidden at all — apart from one that
 * was. This row must be distinguishable from `rowBlankHidden` in the rendered output.
 */
export const rowLiteralHiddenName: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("39"),
  essid: "<hidden>",
  hidden: false,
};

/**
 * D-87's new green arm: `security_class: "wpa3"`. **ref-drive: 0 rows. FIXTURE-ONLY.**
 *
 * Plain WPA3 is the strongest class an AP can advertise and D-87 gives it
 * `--color-success`, deliberately NOT the data-blue of `wpa3_transition` (538 ref-drive
 * rows), whose blue marks a notable configuration rather than a better one. ref-drive holds
 * zero `wpa3` rows, so this arm is reachable ONLY through this fixture.
 */
export const rowWpa3: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("40"),
  essid: "ref-drive WPA3",
  security_class: "wpa3",
};

/**
 * `security_class: null`. **ref-drive: 0 rows. FIXTURE-ONLY.**
 *
 * Must render `UnknownValue`, NOT a ninth chip. Distinct from the stored string
 * `"unknown"` (145 ref-drive rows), which is a real member of the engine's closed
 * vocabulary and carries D-87's grey chip: an unclassifiable privacy string is a
 * measurement, an absent one is not.
 */
export const rowNullSecurity: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("41"),
  security_class: null,
};

/**
 * D-85: `best_power: null`. **ref-drive: 0 rows. FIXTURE-ONLY.**
 *
 * The power column's `UnknownValue` arm exists because `backend/schemas.py` types
 * `best_power` as `int | None`, not because the capture exhibits it. Without this
 * fixture the arm is unreachable and any test of it is vacuous.
 */
export const rowNullPower: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("42"),
  best_power: null,
};

/**
 * D-84: `channel: null`. **ref-drive: 85 rows. REF-DRIVE-BACKED.**
 *
 * airodump reported channel `-1` — data frames only, no beacon carried a channel — and
 * the guardrail stores NULL rather than a false `-1`. The `title` must name THAT cause,
 * not a generic "unknown" (D-84's two-different-titles rule). The fixture exists to
 * make the assertion deterministic, not because the branch is unreachable.
 */
export const rowNullChannel: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("43"),
  channel: null,
};

/**
 * D-84: `vendor: null`. **ref-drive: 45 rows. REF-DRIVE-BACKED.**
 *
 * No OUI match in the offline vendor table. The other half of D-84's pair: an operator
 * triaging a row needs to know which of the two unknowns they are looking at, so this
 * `title` must differ from `rowNullChannel`'s.
 */
export const rowNullVendor: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("44"),
  vendor: null,
};

/**
 * `band: null`. **ref-drive: 0 rows. FIXTURE-ONLY.**
 *
 * `engine/ingest.py:38 band_of()` never returns `None`, so the capture cannot exhibit
 * this — but `backend/schemas.py` types `band` as `str | None`, so the branch is LEGAL
 * on the wire, and 06-10 Task 2 asserts it renders `UnknownValue`'s dash rather than the
 * word `Unknown`. Without this fixture that assertion has no subject.
 *
 * **`band: null` is NOT `band: "unknown"`**, which is a measured value 85 ref-drive rows
 * carry and which renders the WORD. Both must stay reachable; merging them would delete
 * the distinction the engine took the trouble to record.
 */
export const rowNullBand: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("45"),
  band: null,
};

/**
 * D-86: `is_self: true`. **ref-drive: 8 rows. REF-DRIVE-BACKED.**
 *
 * The neutral `self` tag is ALWAYS rendered when true, independent of the hide-self
 * toggle's position: the tag says what the row IS, the toggle says what the view
 * CONTAINS.
 */
export const rowSelf: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("46"),
  essid: "prowl-collector",
  is_self: true,
};

/**
 * THE XSS PROBE (threat T-06-04 / RESEARCH § S-1). **ref-drive: 0 rows. FIXTURE-ONLY.**
 *
 * ESSIDs are attacker-authored — anyone can name an access point — and they land in the
 * DOM. **ref-drive carries ZERO ESSIDs containing `<` or `>`** (13 contain `&` and several
 * an apostrophe), so the capture CANNOT demonstrate that React escapes text children:
 * hazard shape 1 again. Plan 06-09 asserts this payload renders as TEXT, with no `img`
 * element created and no handler attached.
 */
export const rowEssidScriptPayload: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("47"),
  essid: "<img src=x onerror=alert(1)>",
  vendor: "<script>alert(2)</script>",
};

/**
 * Build a `NetworkPage` around a row list.
 *
 * **`total` has NO default, deliberately.** R-2's fourth zero surface — `rows: []`
 * arriving with `total > 0`, which is what an offset past the end of a non-empty filter
 * returns — is a shape a caller must be able to STATE. A `total` defaulted to
 * `rows.length` would make that shape unconstructible, and it is precisely the shape
 * `backend/schemas.py::NetworkPage`'s docstring explains the second count statement
 * exists to get right.
 */
export function pageOf(
  rows: NetworkRow[],
  opts: { total: number; limit: number; offset: number; pqcSafeAllowlistSize?: number },
): NetworkPage {
  return {
    rows,
    total: opts.total,
    limit: opts.limit,
    offset: opts.offset,
    // WR-04: the shipped rule's allowlist is empty (backend/pqc.py::PQC_SAFE_AKMS).
    pqc_safe_allowlist_size: opts.pqcSafeAllowlistSize ?? 0,
  };
}

/* ------------------------------------------------------------------------------------
 * Phase 07 — network detail fixtures (`GET /networks/{bssid}`).
 *
 * **NO MAC-SHAPED LITERAL APPEARS BELOW, deliberately.** `scripts/hooks/pre-push` scans
 * tracked content for six colon-separated hex octets and refuses the push unless the
 * match is one of a short list of documentation values; capture identifiers must never
 * enter the repository (T-07-09). Every MAC here is therefore ASSEMBLED AT RUNTIME by
 * {@link syntheticMac} from an array of octets, so the source text never contains the
 * shape the hook looks for.
 * ---------------------------------------------------------------------------------- */

/**
 * An aware-UTC ISO timestamp with a microsecond fraction, assembled at runtime so the
 * source never carries a six-decimal literal (the pre-push hook reads that shape as a
 * GPS coordinate). `secs` is `YYYY-MM-DDTHH:MM:SS`; `micros` is six digits.
 */
export function utcMicros(secs: string, micros: string): string {
  return `${secs}.${micros}+00:00`;
}

/**
 * A synthetic access-point MAC built from octets at runtime (no MAC-shaped literal
 * in source). `last` is a two-digit decimal string, used as the final octet verbatim.
 */
export function fixtureMac(last: string): string {
  return ["A4", "2B", "B0", "11", "22", last].join(":");
}

/**
 * Build a synthetic MAC from an index, at runtime.
 *
 * The first octet is `02` when `randomized` (the locally-administered bit set, which is
 * what the engine reads to decide a MAC is randomized) and `00` otherwise; the middle
 * octets are the documentation-style `00 0C 11 22` the pre-push allowlist is built
 * around; the last octet is the index in two-digit upper-case hex. Indices are taken
 * modulo 256, so callers building more than 256 distinct MACs must vary `randomized`
 * or accept collisions — no fixture here needs that many.
 */
export function syntheticMac(
  index: number,
  opts: { randomized?: boolean } = {},
): string {
  const first = opts.randomized === true ? "02" : "00";
  const last = (index & 0xff).toString(16).toUpperCase().padStart(2, "0");
  return [first, "00", "0C", "11", "22", last].join(":");
}

/** A probe tally. Defaults to the REDACTED form every route serves without opt-in. */
export function probeTally(overrides: Partial<ProbeTally> = {}): ProbeTally {
  return { redacted: true, probes: 0, essids: null, ...overrides };
}

/** One client observation. Defaults: non-randomized, known vendor, redacted probes. */
export function clientOf(
  overrides: Partial<ClientObservation> = {},
): ClientObservation {
  return {
    mac: syntheticMac(1),
    randomized: false,
    vendor: "Apple, Inc.",
    best_power: -61,
    packets: 42,
    first_seen_utc: 1758073320,
    last_seen_utc: 1758073920,
    probes: probeTally(),
    mobile: { state: "na", value: null, reason: "airodump" },
    span_m: { state: "na", value: null, reason: "airodump" },
    ...overrides,
  };
}

/**
 * One per-session observation. Defaults: session 1, 5 GHz, -52 dBm, placed from the
 * strongest sighting with `err_m: null` (what the engine measures for a track-placed
 * AP, D-61), no clients, probes redacted.
 */
export function observationOf(
  overrides: Partial<ApObservation> = {},
): ApObservation {
  return {
    session_id: 1,
    session_key: "ref-drive-2025-09-16",
    session_name: "ref-drive",
    essid: "CoffeeShop-5G",
    hidden: false,
    is_self: false,
    channel: 36,
    band: "5",
    security_class: "wpa2",
    best_power: -52,
    first_seen_utc: 1758073320,
    last_seen_utc: 1758073920,
    est_lat: 41.7,
    est_lon: -111.8,
    est_method: "strongest_sighting",
    err_m: null,
    err_basis: { state: "na", value: null, reason: "airodump" },
    crosscheck_reason: null,
    radius_source_m: null,
    probes_redacted: true,
    clients: [],
    uptime: uptimeOf(),
    pqc: pqcDetailOf(),
    collector_kind: "airodump",
    kismet_type: null,
    pmf: { state: "unknown", value: null, reason: "beacons_not_parsed" },
    mobile: { state: "na", value: null, reason: "airodump" },
    span_m: { state: "na", value: null, reason: "airodump" },
    ...overrides,
  };
}

/* ------------------------------------------------------------------------------------
 * Phase 07.1 — uptime fixtures (CAP-02, 07.1-UI-SPEC Component Inventory 14g).
 *
 * Constructed values only: no TSF, time or identifier below comes from a capture.
 * ---------------------------------------------------------------------------------- */

/** A TSF in microseconds as the 16-digit lowercase hex the server sends (D-129). */
export function tsfHex(tsfUs: number | bigint): string {
  return BigInt(tsfUs).toString(16).padStart(16, "0");
}

/**
 * One uptime payload. Defaults: an `estimate` of 31,387,123 s (~363d) from one beacon,
 * unverified, no sibling, with the server's 5-year bound in seconds.
 */
export function uptimeOf(overrides: Partial<Uptime> = {}): Uptime {
  return {
    state: "estimate",
    uptime_s: 31_387_123,
    samples: 1,
    verdict: "unverified",
    siblings_agree: 0,
    readings: [],
    bound_s: 157_788_000,
    ...overrides,
  };
}

/** One TSF reading. Defaults: `.cap` run 1, the default estimate's TSF. */
export function readingOf(overrides: Partial<UptimeReading> = {}): UptimeReading {
  const tsf_us = 31_387_123_000_000;
  return {
    source: "cap",
    run: 1,
    tsf_us,
    tsf_hex: tsfHex(tsf_us),
    t_utc: 1758631530,
    ...overrides,
  };
}

/** `not_parsed`: the session was ingested before beacon parsing existed. */
export const uptimeNotParsed: Uptime = uptimeOf({
  state: "not_parsed",
  uptime_s: null,
  samples: 0,
  verdict: null,
});

/** `no_beacon`, with nothing from netxml either: the base title only. */
export const uptimeNoBeacon: Uptime = uptimeOf({
  state: "no_beacon",
  uptime_s: null,
  samples: 0,
  verdict: null,
});

/** `no_beacon` where Kismet's netxml holds one TSF value: the title's second sentence. */
export const uptimeNoBeaconWithNetxml: Uptime = uptimeOf({
  state: "no_beacon",
  uptime_s: null,
  samples: 0,
  verdict: null,
  readings: [
    readingOf({
      source: "netxml",
      run: null,
      tsf_us: 11_204_000_000,
      tsf_hex: tsfHex(11_204_000_000),
    }),
  ],
});

/** 1,902.47 Julian years in microseconds: far above any plausible bound, and a tenth
 * that a rounding title would push up to `1,902.5`. */
const TSF_CORRUPT_US = 60_037_387_272_000_000;

/** `implausible`, branch A: no consistent second sample (verdict null). */
export const uptimeImplausibleCorrupt: Uptime = uptimeOf({
  state: "implausible",
  uptime_s: null,
  samples: 1,
  verdict: null,
  readings: [readingOf({ tsf_us: TSF_CORRUPT_US, tsf_hex: tsfHex(TSF_CORRUPT_US) })],
});

/** About 7.84 Julian years in microseconds: above the 5-year bound, below 10. */
const TSF_COUNTER_US = 247_412_000_000_000;

/** `implausible`, branch B: a second sample advanced with the clock. */
export const uptimeImplausibleCounter: Uptime = uptimeOf({
  state: "implausible",
  uptime_s: null,
  samples: 2,
  verdict: "consistent",
  readings: [
    readingOf({ tsf_us: TSF_COUNTER_US, tsf_hex: tsfHex(TSF_COUNTER_US) }),
    readingOf({
      source: "netxml",
      run: null,
      tsf_us: TSF_COUNTER_US + 92_000_000,
      tsf_hex: tsfHex(TSF_COUNTER_US + 92_000_000),
      t_utc: 1758631622,
    }),
  ],
});

/** `implausible` with the top TSF bit set: `tsf_us` is null and only the hex holds it. */
export const uptimeImplausibleOverflow: Uptime = uptimeOf({
  state: "implausible",
  uptime_s: null,
  samples: 1,
  verdict: null,
  readings: [readingOf({ tsf_us: null, tsf_hex: "8000000000000005" })],
});

/** `disagree`: the later netxml sample reads an EARLIER TSF than the `.cap` one. */
export const uptimeDisagree: Uptime = uptimeOf({
  state: "disagree",
  uptime_s: null,
  samples: 2,
  verdict: null,
  readings: [
    readingOf({
      source: "netxml",
      run: null,
      tsf_us: 11_204_000_000,
      tsf_hex: tsfHex(11_204_000_000),
      t_utc: 1758631622,
    }),
    readingOf({
      tsf_us: 1_036_812_000_000,
      tsf_hex: tsfHex(1_036_812_000_000),
      t_utc: 1758631530,
    }),
  ],
});

/** An estimate below one minute: the `<1m` figure (R-07.1-2). */
export const uptimeSubMinute: Uptime = uptimeOf({ uptime_s: 37 });

/** An estimate with two consistent samples and two agreeing sibling radios. */
export const uptimeSiblings: Uptime = uptimeOf({
  samples: 2,
  verdict: "consistent",
  siblings_agree: 2,
});

/**
 * CR-02: an estimate from two distinct samples where NO pair could be checked (e.g. a
 * run-1 netxml reading with no run-1 `.cap` beacon, plus a run-2 `.cap` beacon). The
 * server reports `verdict: "unverified"`, so the basis must never say `consistent`.
 */
export const uptimeTwoUnverified: Uptime = uptimeOf({
  samples: 2,
  verdict: "unverified",
});

/** A network detail. Defaults: one session-1 observation, non-locally-administered. */
export function detailOf(overrides: Partial<NetworkDetail> = {}): NetworkDetail {
  return {
    bssid: syntheticMac(0xa0),
    locally_admin: false,
    vendor: "Ubiquiti Inc",
    first_seen_utc: 1758073320,
    last_seen_utc: 1758073920,
    observations: [observationOf()],
    ...overrides,
  };
}

/**
 * The same BSSID seen on TWO drives, with DIFFERENT band, power and position tier per
 * session. Every per-session value differs, so a test that asserts the session-1
 * values are the ones shown cannot pass by reading session 2 (D-68: the detail never
 * picks a winner silently).
 */
export const detailTwoObservations: NetworkDetail = detailOf({
  observations: [
    observationOf({
      session_id: 1,
      band: "5",
      channel: 36,
      best_power: -52,
      est_method: "strongest_sighting",
      err_m: null,
    }),
    observationOf({
      session_id: 2,
      session_key: "ref-drive-2025-09-23",
      session_name: "ref-drive return",
      band: "2.4",
      channel: 6,
      best_power: -78,
      est_method: "strongest_interp",
      err_m: 35.5,
      err_basis: { state: "value", value: "interpolation", reason: null },
    }),
  ],
});

/** A network with no associated clients in its only observation. */
export const detailZeroClients: NetworkDetail = detailOf({
  observations: [observationOf({ clients: [] })],
});

/**
 * Three clients covering the probes-cell arms, in either disclosure.
 *
 *   1. RANDOMIZED, with probe rows — no OUI lookup (the engine's literal vendor);
 *   2. non-randomized, two probed ESSIDs;
 *   3. non-randomized, ZERO probe rows. Revealed, this is
 *      `{redacted: false, probes: 0, essids: null}` — `network_detail`'s MEASURED
 *      fallback shape, which is why `essids === null` alone never means "withheld".
 *
 * Redacted, every tally is `{redacted: true, probes: n, essids: null}` and the
 * observation's `probes_redacted` is `true`.
 */
export function detailThreeClients(
  disclosure: "revealed" | "redacted",
): NetworkDetail {
  const revealed = disclosure === "revealed";
  const randomMac = syntheticMac(0x10, { randomized: true });
  const namedMac = syntheticMac(0x11);
  const quietMac = syntheticMac(0x12);

  const tally = (mac: string, essids: string[]): ProbeTally =>
    revealed
      ? {
          redacted: false,
          probes: essids.length,
          essids:
            essids.length === 0 ? null : essids.map((essid) => ({ mac, essid })),
        }
      : { redacted: true, probes: essids.length, essids: null };

  return detailOf({
    observations: [
      observationOf({
        probes_redacted: !revealed,
        clients: [
          clientOf({
            mac: randomMac,
            randomized: true,
            vendor: "Locally administered (randomized)",
            probes: tally(randomMac, ["HomeNet"]),
          }),
          clientOf({
            mac: namedMac,
            probes: tally(namedMac, ["HomeNet", "Office-Guest"]),
          }),
          clientOf({
            mac: quietMac,
            vendor: null,
            probes: tally(quietMac, []),
          }),
        ],
      }),
    ],
  });
}

/** A network with `n` associated clients (default 99) — the long-list case. */
export function detailManyClients(n = 99): NetworkDetail {
  const clients = Array.from({ length: n }, (_, i) =>
    clientOf({ mac: syntheticMac(0x20 + i), best_power: -40 - (i % 50) }),
  );
  return detailOf({ observations: [observationOf({ clients })] });
}

/**
 * `best_power: null` on a client. **[FIXTURE-ONLY, 0 ref-drive rows]** — the schema types it
 * `int | None`, so the `UnknownValue` arm is legal on the wire, but only a hand-built
 * fixture can exercise it.
 */
export const clientNullPower: ClientObservation = clientOf({
  mac: syntheticMac(0x30),
  best_power: null,
});

/**
 * A revealed probe for the EMPTY ESSID `""`. **[FIXTURE-ONLY, 0 ref-drive rows]** — a
 * directed probe for a blank name must render as its own visible state, not vanish.
 */
export const clientEmptyEssidProbe: ClientObservation = (() => {
  const mac = syntheticMac(0x31);
  return clientOf({
    mac,
    probes: { redacted: false, probes: 1, essids: [{ mac, essid: "" }] },
  });
})();

/**
 * THE XSS PROBE for probed names (threat T-06-04 carried into Phase 07).
 * **[FIXTURE-ONLY, 0 ref-drive rows]** — a revealed probe whose ESSID is the same payload
 * {@link rowEssidScriptPayload} uses. Probed names are attacker-authored exactly as
 * broadcast names are, and must render as TEXT.
 */
export const probeEssidScriptPayload: ClientObservation = (() => {
  const mac = syntheticMac(0x32);
  return clientOf({
    mac,
    probes: {
      redacted: false,
      probes: 2,
      essids: [
        { mac, essid: "<img src=x onerror=alert(1)>" },
        { mac, essid: "HomeNet" },
      ],
    },
  });
})();

/* ------------------------------------------------------------------------------------
 * Phase 07.2 — post-quantum fixtures (PQC-02, 07.2-UI-SPEC Component Inventory 18m).
 *
 * CONSTRUCTED values only. No address appears in any of them: a verdict carries none,
 * and a test that needs a row spreads one of these into `rowNamed` / `observationOf`.
 * Each payload is shaped exactly as `backend/pqc.py::classify` would return it for the
 * stated CSV fields and beacon element (DETAIL_KEYS; `pqcRowView` cuts it to ROW_KEYS),
 * so a builder test exercises the arm its name claims. The selector hex is a generic
 * element body, not one read from a capture. "ref-drive" is the regression-gate count of
 * rows the server puts in that condition; FIXTURE-ONLY marks a condition ref-drive holds 0
 * of (the `rowWpa3` idiom: no ref-drive-backed test may claim to exercise it).
 *
 * `pqcOf` / `pqcDetailOf` are function declarations with inline literals (no module
 * const) because `rowNamed` and `observationOf` above call them during module
 * evaluation, before this section's consts exist.
 * ---------------------------------------------------------------------------------- */

/**
 * One ROW verdict (`NetworkRow.pqc`). Default: the beacon-sourced 64-bit
 * `quantum_weakened` PSK / CCMP-128 network, cut to ROW_KEYS.
 */
export function pqcOf(overrides: Partial<PqcVerdict> = {}): PqcVerdict {
  return {
    bucket: "quantum_weakened",
    bits: 64,
    bits_exact: true,
    nist: "L1",
    source: "beacon_ie",
    cause: "grover",
    privacy_raw: "WPA2",
    cipher_raw: "CCMP",
    auth_raw: "PSK",
    ie_kind: "rsn",
    akm_selectors: ["00-0F-AC:2"],
    pairwise_selectors: ["00-0F-AC:4"],
    rsn_raw_hex: "0100000fac040100000fac040100000fac020000",
    wpa1_raw_hex: null,
    ...overrides,
  };
}

/**
 * One DETAIL verdict (`ApObservation.pqc`). Default: the same beacon-sourced 64-bit
 * `quantum_weakened` network as `pqcOf()`, with its normalised evidence: AKM PSK
 * `00-0F-AC:2`, pairwise CCMP-128 `00-0F-AC:4`, no legacy cipher, no open path, and a
 * CSV that agrees (no disagreement).
 */
export function pqcDetailOf(overrides: Partial<PqcDetail> = {}): PqcDetail {
  return {
    ...pqcOf(),
    akms: [{ selector: "00-0F-AC:2", token: null, name: "PSK", kind: "psk" }],
    pairwise: [{ selector: "00-0F-AC:4", token: null, name: "CCMP-128", broken: false }],
    legacy_ciphers: [],
    open_path: false,
    broken_paths: [],
    disagreement: null,
    ...overrides,
  };
}

/** The ROW surface of a detail fixture: exactly ROW_KEYS, as `backend/pqc.py::row_view`. */
export function pqcRowView(detail: PqcDetail): PqcVerdict {
  return {
    bucket: detail.bucket,
    bits: detail.bits,
    bits_exact: detail.bits_exact,
    nist: detail.nist,
    source: detail.source,
    cause: detail.cause,
    privacy_raw: detail.privacy_raw,
    cipher_raw: detail.cipher_raw,
    auth_raw: detail.auth_raw,
    ie_kind: detail.ie_kind,
    akm_selectors: detail.akm_selectors,
    pairwise_selectors: detail.pairwise_selectors,
    rsn_raw_hex: detail.rsn_raw_hex,
    wpa1_raw_hex: detail.wpa1_raw_hex,
  };
}

/** The five IE-evidence fields of a verdict decided without a beacon element. */
const PQC_NO_IE = {
  ie_kind: null,
  akm_selectors: null,
  pairwise_selectors: null,
  rsn_raw_hex: null,
  wpa1_raw_hex: null,
} as const;

/** A figure-less verdict (every bucket but quantum_weakened / pqc_safe, D-154). */
const PQC_NO_FIGURE = { bits: null, bits_exact: null, nist: null } as const;

/**
 * UI-SPEC § 3 exact row, § 4 L1, § 5 `grover`, N2, N6. **ref-drive: 2,199 rows** (beacon,
 * all N = 64). The default verdict.
 */
export const pqcWeakenedBeacon: PqcDetail = pqcDetailOf();

/**
 * UI-SPEC § 3 approximate row (`≈64`), § 4 `{ CSV}` title, N3 (TKIP offered beside
 * CCMP, D-147). CSV-sourced, so the five IE fields are null. **ref-drive: 114 rows**
 * approximate; 158 carry a legacy cipher.
 */
export const pqcWeakenedCsv: PqcDetail = pqcDetailOf({
  ...PQC_NO_IE,
  bits_exact: false,
  source: "csv",
  privacy_raw: "WPA2 WPA",
  cipher_raw: "CCMP TKIP",
  auth_raw: "PSK",
  akms: [{ selector: null, token: "PSK", name: "PSK", kind: "psk" }],
  pairwise: [
    { selector: null, token: "CCMP", name: "CCMP", broken: false },
    { selector: null, token: "TKIP", name: "TKIP", broken: true },
  ],
  legacy_ciphers: ["TKIP"],
  broken_paths: ["tkip"],
});

/**
 * UI-SPEC § 3 `128` and § 4 `≈ L5`: a beacon offering only GCMP-256. **ref-drive: 0 rows.
 * FIXTURE-ONLY** (the weakest-cipher rule gives every ref-drive AP 64).
 */
export const pqcWeakened128: PqcDetail = pqcDetailOf({
  bits: 128,
  nist: "L5",
  cipher_raw: "GCMP",
  pairwise_selectors: ["00-0F-AC:9"],
  rsn_raw_hex: "0100000fac090100000fac090100000fac020000",
  pairwise: [{ selector: "00-0F-AC:9", token: null, name: "GCMP-256", broken: false }],
});

/**
 * UI-SPEC § 5 `shor`, N1: the WPA3 transition network (SAE + PSK, D-146), decided by
 * its beacon. **ref-drive-backed:** these rows carry N1.
 */
export const pqcVulnerableTransition: PqcDetail = pqcDetailOf({
  ...PQC_NO_FIGURE,
  bucket: "quantum_vulnerable",
  cause: "shor",
  privacy_raw: "WPA3 WPA2",
  auth_raw: "SAE PSK",
  akm_selectors: ["00-0F-AC:8", "00-0F-AC:2"],
  rsn_raw_hex: "0100000fac040100000fac040200000fac08000fac02c000",
  akms: [
    { selector: "00-0F-AC:8", token: null, name: "SAE", kind: "public_key" },
    { selector: "00-0F-AC:2", token: null, name: "PSK", kind: "psk" },
  ],
});

/**
 * UI-SPEC § 5 `shor`, N4: an Enterprise (MGT) network whose CSV also records an open
 * path (D-148). CSV-sourced. **ref-drive: 1 row** carries N4.
 */
export const pqcVulnerableEnterpriseOpen: PqcDetail = pqcDetailOf({
  ...PQC_NO_IE,
  ...PQC_NO_FIGURE,
  bucket: "quantum_vulnerable",
  cause: "shor",
  source: "csv",
  privacy_raw: "WPA2 OPN",
  cipher_raw: "CCMP",
  auth_raw: "MGT",
  akms: [{ selector: null, token: "MGT", name: "802.1X/EAP", kind: "public_key" }],
  pairwise: [{ selector: null, token: "CCMP", name: "CCMP", broken: false }],
  open_path: true,
  broken_paths: ["open"],
});

/** UI-SPEC § 5 `open` from the CSV (no beacon parsed). **ref-drive: 277 rows** `open` in all. */
export const pqcBrokenOpen: PqcDetail = pqcDetailOf({
  ...PQC_NO_IE,
  ...PQC_NO_FIGURE,
  bucket: "broken_today",
  cause: "open",
  source: "csv",
  privacy_raw: "OPN",
  cipher_raw: "",
  auth_raw: "",
  akms: [],
  pairwise: [],
  open_path: true,
  broken_paths: ["open"],
});

/**
 * UI-SPEC § 5 `open`, § 6 `ie_kind` none Evidence title (P-3): the beacon carried no
 * RSN or WPA element and its privacy bit was clear, so the beacon decides open.
 * **ref-drive: 225 rows.**
 */
export const pqcBrokenOpenIeNone: PqcDetail = pqcDetailOf({
  ...pqcBrokenOpen,
  source: "beacon_ie",
  ie_kind: "none",
  akm_selectors: [],
  pairwise_selectors: [],
  rsn_raw_hex: null,
  wpa1_raw_hex: null,
});

/** UI-SPEC § 5 `wep`. CSV-sourced. **ref-drive: 3 rows.** */
export const pqcBrokenWep: PqcDetail = pqcDetailOf({
  ...PQC_NO_IE,
  ...PQC_NO_FIGURE,
  bucket: "broken_today",
  cause: "wep",
  source: "csv",
  privacy_raw: "WEP",
  cipher_raw: "WEP",
  auth_raw: "",
  akms: [],
  pairwise: [{ selector: null, token: "WEP", name: "WEP", broken: true }],
  broken_paths: ["wep"],
});

/** UI-SPEC § 5 `tkip_only`. CSV-sourced. **ref-drive: 4 rows.** */
export const pqcBrokenTkipOnly: PqcDetail = pqcDetailOf({
  ...PQC_NO_IE,
  ...PQC_NO_FIGURE,
  bucket: "broken_today",
  cause: "tkip_only",
  source: "csv",
  privacy_raw: "WPA",
  cipher_raw: "TKIP",
  auth_raw: "PSK",
  akms: [{ selector: null, token: "PSK", name: "PSK", kind: "psk" }],
  pairwise: [{ selector: null, token: "TKIP", name: "TKIP", broken: true }],
  broken_paths: ["tkip"],
});

/**
 * UI-SPEC § 3/§ 4/§ 5 `wpa_no_cipher` (operator confirmation 2026-10-01): privacy WPA
 * with empty cipher and auth, kept broken today behind the named constant; NOT a TKIP
 * claim, so no broken path is listed. **ref-drive-backed.**
 */
export const pqcBrokenWpaNoCipher: PqcDetail = pqcDetailOf({
  ...PQC_NO_IE,
  ...PQC_NO_FIGURE,
  bucket: "broken_today",
  cause: "wpa_no_cipher",
  source: "csv",
  privacy_raw: "WPA",
  cipher_raw: "",
  auth_raw: "",
  akms: [],
  pairwise: [],
});

/**
 * N5: two broken paths (open and TKIP-only); the primary cause is the first in
 * BROKEN_PATHS order. CSV-sourced. **ref-drive: within the 410 broken rows (not measured).**
 */
export const pqcBrokenMultiPath: PqcDetail = pqcDetailOf({
  ...pqcBrokenTkipOnly,
  cause: "open",
  privacy_raw: "WPA OPN",
  open_path: true,
  broken_paths: ["open", "tkip"],
});

/**
 * UI-SPEC § 5 `allowlisted`, the `PQC-safe` chip, N6 without its PSK sentence.
 * **ref-drive: 0 rows. FIXTURE-ONLY** — unreachable while PQC_SAFE_AKMS ships empty. The AKM
 * is a made-up allowlisted selector; its kind is not `psk` (so N6 drops its PSK
 * sentence) and not `public_key` (which would decide Shor first). airodump's CSV can
 * never yield `pqc_safe` (here it is `unknown`, a cipher with no auth token), so the
 * server would report a disagreement and this fixture carries it.
 */
export const pqcSafeFixture: PqcDetail = pqcDetailOf({
  bucket: "pqc_safe",
  cause: "allowlisted",
  bits: 128,
  nist: "L5",
  privacy_raw: "WPA3",
  cipher_raw: "GCMP",
  auth_raw: "",
  akm_selectors: ["00-0F-AC:99"],
  pairwise_selectors: ["00-0F-AC:9"],
  rsn_raw_hex: "0100000fac090100000fac090100000fac630000",
  akms: [{ selector: "00-0F-AC:99", token: null, name: "FIXTURE-PQ-AKM", kind: "unrecognised" }],
  pairwise: [{ selector: "00-0F-AC:9", token: null, name: "GCMP-256", broken: false }],
  disagreement: { csv_bucket: "unknown", ie_bucket: "pqc_safe" },
});

/**
 * UI-SPEC § 5 `no_evidence`, § 6 "no evidence" column, § 8 `(empty)` raw line: all three
 * CSV fields empty and no beacon, so `source` is null. **ref-drive: 145 rows.**
 */
export const pqcUnknownNoEvidence: PqcDetail = pqcDetailOf({
  ...PQC_NO_IE,
  ...PQC_NO_FIGURE,
  bucket: "unknown",
  cause: "no_evidence",
  source: null,
  privacy_raw: "",
  cipher_raw: "",
  auth_raw: "",
  akms: [],
  pairwise: [],
});

/**
 * UI-SPEC § 5 `akm_not_captured`: a non-broken cipher with no key establishment. CSV.
 * **ref-drive: 1 row.**
 */
export const pqcUnknownAkmNotCaptured: PqcDetail = pqcDetailOf({
  ...PQC_NO_IE,
  ...PQC_NO_FIGURE,
  bucket: "unknown",
  cause: "akm_not_captured",
  source: "csv",
  privacy_raw: "WPA2",
  cipher_raw: "CCMP",
  auth_raw: "",
  akms: [],
  pairwise: [{ selector: null, token: "CCMP", name: "CCMP", broken: false }],
});

/**
 * UI-SPEC § 5 `akm_unrecognised`, § 6 `unrecognised {selector}`: the beacon advertises
 * only the P802.11bt draft AKM `00-0F-AC:31` (RESEARCH Pitfall 3). The CSV alone is also
 * `unknown`, so there is no disagreement. **ref-drive: 0 rows. FIXTURE-ONLY.**
 */
export const pqcUnknownAkmUnrecognised: PqcDetail = pqcDetailOf({
  ...PQC_NO_FIGURE,
  bucket: "unknown",
  cause: "akm_unrecognised",
  auth_raw: "",
  akm_selectors: ["00-0F-AC:31"],
  rsn_raw_hex: "0100000fac040100000fac040100000fac1f0000",
  akms: [{ selector: "00-0F-AC:31", token: null, name: null, kind: "unrecognised" }],
});

/**
 * UI-SPEC § 5 `cmac_ambiguous` (RESEARCH A5): airodump's CMAC with no beacon to say AKM
 * 6 or 13. CSV. **ref-drive: 0 rows. FIXTURE-ONLY** (all 19 ref-drive CMAC rows have a beacon).
 */
export const pqcUnknownCmac: PqcDetail = pqcDetailOf({
  ...PQC_NO_IE,
  ...PQC_NO_FIGURE,
  bucket: "unknown",
  cause: "cmac_ambiguous",
  source: "csv",
  privacy_raw: "WPA2",
  cipher_raw: "CCMP",
  auth_raw: "CMAC",
  akms: [{ selector: null, token: "CMAC", name: "CMAC (AKM 6 or 13)", kind: "ambiguous" }],
  pairwise: [{ selector: null, token: "CCMP", name: "CCMP", broken: false }],
});

/**
 * UI-SPEC § 5 `wpa_no_cipher_unknown`: the same CSV as `pqcBrokenWpaNoCipher` with
 * WPA_WITHOUT_CIPHER_IS_BROKEN flipped off. **ref-drive-backed while the constant is True
 * (another count if flipped). FIXTURE-ONLY.**
 */
export const pqcUnknownWpaNoCipherFlip: PqcDetail = pqcDetailOf({
  ...pqcBrokenWpaNoCipher,
  bucket: "unknown",
  cause: "wpa_no_cipher_unknown",
});

/**
 * N7: the CSV could not classify (CMAC), the beacon resolves it through AKMs
 * `00-0F-AC:2` + `00-0F-AC:6` (A5, P-1). **ref-drive: 20 rows** carry N7.
 */
export const pqcResolvedByIe: PqcDetail = pqcDetailOf({
  auth_raw: "CMAC",
  akm_selectors: ["00-0F-AC:2", "00-0F-AC:6"],
  rsn_raw_hex: "0100000fac040100000fac040200000fac02000fac068000",
  akms: [
    { selector: "00-0F-AC:2", token: null, name: "PSK", kind: "psk" },
    { selector: "00-0F-AC:6", token: null, name: "PSK-SHA256", kind: "psk" },
  ],
  disagreement: { csv_bucket: "unknown", ie_bucket: "quantum_weakened" },
});

/**
 * N8 (D-152 conflict, RESEARCH Pitfall 9): the beacon advertises SAE, the CSV says
 * WPA2 / CCMP / PSK. The beacon decides. **ref-drive: 0 rows. FIXTURE-ONLY.**
 */
export const pqcConflict: PqcDetail = pqcDetailOf({
  ...PQC_NO_FIGURE,
  bucket: "quantum_vulnerable",
  cause: "shor",
  akm_selectors: ["00-0F-AC:8"],
  rsn_raw_hex: "0100000fac040100000fac040100000fac08c000",
  akms: [{ selector: "00-0F-AC:8", token: null, name: "SAE", kind: "public_key" }],
  disagreement: { csv_bucket: "quantum_weakened", ie_bucket: "quantum_vulnerable" },
});

/**
 * N9 (D-151 conflict): the beacon carried no RSN or WPA element with the privacy bit
 * clear, but the CSV claims WPA2 / CCMP / PSK. The beacon decides open. **ref-drive: 0
 * rows. FIXTURE-ONLY.**
 */
export const pqcIeNoneConflict: PqcDetail = pqcDetailOf({
  ...pqcBrokenOpenIeNone,
  privacy_raw: "WPA2",
  cipher_raw: "CCMP",
  auth_raw: "PSK",
  disagreement: { csv_bucket: "quantum_weakened", ie_bucket: "broken_today" },
});

/**
 * Defensive: a bucket this build does not know. Every renderer must print it verbatim
 * through the `ownLabel` fallback, in neutral tone. **ref-drive: 0 rows. FIXTURE-ONLY.**
 */
export const pqcUnrecognisedBucket: PqcDetail = pqcDetailOf({ bucket: "future_bucket" });

/**
 * Defensive (UI-SPEC § 3/§ 4 last rows): a symmetric-only verdict with no figure and no
 * level. **ref-drive: 0 rows. FIXTURE-ONLY.**
 */
export const pqcWeakenedNullBits: PqcDetail = pqcDetailOf({ ...PQC_NO_FIGURE });

/* ------------------------------------------------------------------------------------
 * Phase 07.3 — geographic-attribution fixtures (GEO-01/02, 07.3-UI-SPEC Component
 * Inventory 19j).
 *
 * CONSTRUCTED values only. No capture identifier appears in any of them, and no
 * coordinate: the State cell and the heading line never need one, because the server
 * decides the verdict and the browser only lays it out (D-149, D-182). Each payload is
 * shaped exactly as `backend/geo.py` would emit it (ROW_KEYS / TRACK_KEYS / ENTRY_KEYS),
 * so a builder test exercises the arm its name claims. The places are a constructed
 * Utah / Idaho / Wyoming drive, not the ref-drive capture's. "ref-drive" is the regression-gate
 * count of rows the server puts in that condition; FIXTURE-ONLY marks a condition ref-drive
 * holds 0 of.
 *
 * `geoOf` / `trackStatesOf` are function declarations with inline literals (no module
 * const) because `rowNamed` above calls `geoOf` during module evaluation, before this
 * section's consts exist (the PQC section's reason).
 * ---------------------------------------------------------------------------------- */

/**
 * One ROW attribution (`NetworkRow.geo`). Default: a measured AP squarely inside one
 * state, radius = the 250 m tolerance alone; its position error is null, because the
 * engine computed none (D-61; WR-02, null never zero).
 */
export function geoOf(overrides: Partial<GeoAttribution> = {}): GeoAttribution {
  const geo: GeoAttribution = {
    kind: "state",
    code: "UT",
    name: "Utah",
    candidates: [],
    position_in: [],
    includes_outside: false,
    radius_m: 250,
    position_err_m: null,
    tolerance_m: 250,
    cause: null,
    ...overrides,
  };
  // WR-01: unless a case overrides it, containment is what the server would send for
  // this code -- the one entity it names, or none.
  if (!Object.hasOwn(overrides, "position_in")) {
    geo.position_in =
      geo.code !== null && geo.name !== null ? [{ code: geo.code, name: geo.name }] : [];
  }
  return geo;
}

/**
 * One track state set (`SessionDetail.track_states`). Default: the one-entry `states`
 * shape, every fix squarely inside one state.
 */
export function trackStatesOf(overrides: Partial<TrackStates> = {}): TrackStates {
  return {
    kind: "states",
    entries: [{ code: "UT", name: "Utah", near_boundary: false, outside: false }],
    fixes: 1200,
    near_boundary_fixes: 0,
    outside_fixes: 0,
    tolerance_m: 250,
    ...overrides,
  };
}

/** A measured AP inside one state (`strongest_sighting`). **ref-drive-backed.** */
export const geoStateMeasured: GeoAttribution = geoOf();

/** An interpolated AP inside one state: ±60 m error, 310 m radius. FIXTURE-ONLY figure. */
export const geoStateInterp: GeoAttribution = geoOf({ position_err_m: 60, radius_m: 310 });

/** D-169: the District of Columbia, never called a state. **ref-drive: 0. FIXTURE-ONLY.** */
export const geoStateDc: GeoAttribution = geoOf({ code: "DC", name: "District of Columbia" });

/** D-169: a territory, shown by its USPS code. **ref-drive: 0. FIXTURE-ONLY.** */
export const geoStateTerritory: GeoAttribution = geoOf({ code: "PR", name: "Puerto Rico" });

const GEO_UT = { code: "UT", name: "Utah" };
const GEO_ID = { code: "ID", name: "Idaho" };
const GEO_WY = { code: "WY", name: "Wyoming" };

/** Uncertain between its own state and one other. **ref-drive: 0. FIXTURE-ONLY.** */
export const geoUncertainTwo: GeoAttribution = geoOf({
  kind: "uncertain",
  candidates: [GEO_UT, GEO_ID],
});

/**
 * Uncertain between one state and area outside every US state or territory (the
 * `! UT / outside` shape). **ref-drive-backed.**
 */
export const geoUncertainOutside: GeoAttribution = geoOf({
  kind: "uncertain",
  candidates: [GEO_UT],
  includes_outside: true,
});

/** Three candidates: the overflow case (R-07.3-3). **ref-drive: 0. FIXTURE-ONLY.** */
export const geoUncertainThree: GeoAttribution = geoOf({
  kind: "uncertain",
  candidates: [GEO_UT, GEO_ID, GEO_WY],
});

/** Defensive: an uncertain verdict whose radius was not sent. **ref-drive: 0. FIXTURE-ONLY.** */
export const geoUncertainNullRadius: GeoAttribution = geoOf({
  kind: "uncertain",
  candidates: [GEO_UT, GEO_ID],
  radius_m: null,
});

/** On no US state or territory's land within the radius. **ref-drive: 0. FIXTURE-ONLY.** */
export const geoOutside: GeoAttribution = geoOf({ kind: "outside_us", code: null, name: null });

/** Defensive: outside US with no radius sent. **ref-drive: 0. FIXTURE-ONLY.** */
export const geoOutsideNullRadius: GeoAttribution = geoOf({
  kind: "outside_us",
  code: null,
  name: null,
  radius_m: null,
});

/** The figure-free shape every `unknown` verdict shares: no position, no radius. */
function geoUnknown(cause: string | null): GeoAttribution {
  return geoOf({
    kind: "unknown",
    code: null,
    name: null,
    radius_m: null,
    position_err_m: null,
    tolerance_m: null,
    cause,
  });
}

/** No access-point sighting in this session (heard only as a client). **ref-drive-backed.** */
export const geoUnknownNeverSighted: GeoAttribution = geoUnknown("never_sighted");

/** Sighted, but no sighting could be placed on the track. **ref-drive: 84.** */
export const geoUnknownNotPlaced: GeoAttribution = geoUnknown("not_placed");

/** A trackless session. **ref-drive: 0 (uat.db sessions 2 and 3). FIXTURE-ONLY.** */
export const geoUnknownNoTrack: GeoAttribution = geoUnknown("no_track");

/** Defensive: unknown with no cause. **ref-drive: 0. FIXTURE-ONLY.** */
export const geoUnknownNullCause: GeoAttribution = geoUnknown(null);

/** Defensive: a cause this build does not know. **ref-drive: 0. FIXTURE-ONLY.** */
export const geoUnknownOtherCause: GeoAttribution = geoUnknown("future_cause");

/**
 * Defensive: a kind this build does not know, printed raw (`ownLabel`). The value is
 * the word the copy contract forbids the browser to invent, so a test can prove it only
 * ever appears as the server's own verbatim string. **ref-drive: 0. FIXTURE-ONLY.**
 */
export const geoOtherKind: GeoAttribution = geoOf({ kind: "nearest" });

/** One state on the track. **ref-drive: the one-entry shape.** */
export const trackStatesOne: TrackStates = trackStatesOf();

/** Three states in server order, the last only near the boundary. FIXTURE-ONLY. */
export const trackStatesMulti: TrackStates = trackStatesOf({
  entries: [
    { code: "UT", name: "Utah", near_boundary: false, outside: false },
    { code: "ID", name: "Idaho", near_boundary: false, outside: false },
    { code: "WY", name: "Wyoming", near_boundary: true, outside: false },
  ],
  near_boundary_fixes: 14,
});

/** An outside entry in its server position, between two states. FIXTURE-ONLY. */
export const trackStatesWithOutside: TrackStates = trackStatesOf({
  entries: [
    { code: "UT", name: "Utah", near_boundary: false, outside: false },
    { code: null, name: null, near_boundary: false, outside: true },
    { code: "ID", name: "Idaho", near_boundary: false, outside: false },
  ],
  outside_fixes: 9,
});

/** A track entirely off US land: one entry, the outside one. FIXTURE-ONLY. */
export const trackStatesOutsideOnly: TrackStates = trackStatesOf({
  entries: [{ code: null, name: null, near_boundary: false, outside: true }],
  outside_fixes: 1200,
});

/** A trackless session (D-176). **ref-drive: 0 (uat.db sessions 2 and 3).** */
export const trackStatesNoTrack: TrackStates = {
  kind: "no_track",
  entries: [],
  fixes: null,
  near_boundary_fixes: null,
  outside_fixes: null,
  tolerance_m: null,
};

/** Defensive: a `states` set with no entries. **ref-drive: 0. FIXTURE-ONLY.** */
export const trackStatesEmpty: TrackStates = trackStatesOf({ entries: [] });

/** Defensive: the multi-entry set with every figure null. **ref-drive: 0. FIXTURE-ONLY.** */
export const trackStatesNullFigures: TrackStates = trackStatesOf({
  entries: trackStatesMulti.entries,
  fixes: null,
  near_boundary_fixes: null,
  outside_fixes: null,
  tolerance_m: null,
});

/** Defensive: a kind this build does not know. **ref-drive: 0. FIXTURE-ONLY.** */
export const trackStatesOtherKind: TrackStates = trackStatesOf({ kind: "future_kind" });


// --- Phase 07.4: PQC posture payloads ------------------------------------------------

/**
 * One `GET /sessions/{id}/pqc` payload. Defaults: the ref-drive drive, beacon-parsed, in the
 * shape the server sends it. The figures are invented (D-785, D-830): every count keeps the
 * relations `queries.pqc_posture` guarantees; the real figures stay in
 * `tests/real/test_pqc_posture_ref_drive.py`, never typed from a display string (D-193). Every pct is Python's
 * `round(100 * count / denominator, 1)` against that card's stated denominator, which
 * `posture.test.ts` re-checks so a hand edit cannot drift. Vendor strings are OUI
 * database text; no MAC, BSSID or coordinate appears anywhere (D-199).
 *
 * AMENDED BY PHASE 13 (D-351): re-dumped from the filtered queries.pqc_posture; served `aps` is one less
 * than the engine rows (the delta is the null-BSSID pseudo-AP).
 */
export function postureOf(overrides: Partial<PqcPosture> = {}): PqcPosture {
  return {
  session_id: 1,
  name: "ref-drive",
  local_start: "2025-09-16T19:42:00",
  collector_kind: "airodump",
  aps: 3705,
  self_aps: 8,
  beacons: "parsed",
  truncated: false,
  unread_caps: false,
  rounding: "Each percentage is 100 x count / denominator rounded to one decimal place by Python's round (ties go to the even digit of the binary value); a denominator of 0 gives no percentage (null), never 0.0.",
  wpa_without_cipher_is_broken: true,
  pqc_safe_allowlist_size: 0,
  card_order: [
    "buckets",
    "key_establishment",
    "downgrade",
    "legacy_ciphers",
    "broken",
    "vendors",
    "pmf",
    "states",
  ],
  buckets: [
    { bucket: "broken_today", count: 542, pct: 14.6 },
    { bucket: "quantum_vulnerable", count: 837, pct: 22.6 },
    { bucket: "quantum_weakened", count: 2176, pct: 58.7 },
    { bucket: "pqc_safe", count: 0, pct: 0.0 },
    { bucket: "unknown", count: 150, pct: 4.0 },
  ],
  key_establishment: {
    rows: [
      { key: "public_key", count: 837, pct: 22.6 },
      { key: "symmetric_only", count: 2176, pct: 58.7 },
      { key: "post_quantum", count: 0, pct: 0.0 },
      { key: "already_broken", count: 542, pct: 14.6 },
      { key: "not_established", count: 150, pct: 4.0 },
    ],
    families: [
      { key: "sae_transition", count: 381, pct: 10.3 },
      { key: "sae_only", count: 82, pct: 2.2 },
      { key: "ieee8021x", count: 372, pct: 10.0 },
      { key: "owe", count: 2, pct: 0.1 },
      { key: "other_public_key", count: 0, pct: 0.0 },
    ],
  },
  downgrade: {
    sae: 463,
    sae_pct_of_all: 12.5,
    rows: [
      { key: "sae_transition", count: 381, pct_of_subset: 82.3, pct_of_all: 10.3 },
      { key: "sae_only", count: 82, pct_of_subset: 17.7, pct_of_all: 2.2 },
    ],
  },
  legacy_ciphers: {
    rows: [
      { key: "tkip_any", count: 158, pct: 4.3 },
      { key: "tkip_only", count: 4, pct: 0.1 },
      { key: "tkip_beside", count: 154, pct: 4.2 },
      { key: "tkip_group_only", count: 0, pct: 0.0 },
      { key: "wep", count: 3, pct: 0.1 },
    ],
  },
  broken: {
    total: 542,
    pct_of_all: 14.6,
    rows: [
      { key: "open", count: 438, pct_of_subset: 80.8, pct_of_all: 11.8 },
      { key: "wep", count: 3, pct_of_subset: 0.6, pct_of_all: 0.1 },
      { key: "tkip_only", count: 4, pct_of_subset: 0.7, pct_of_all: 0.1 },
      { key: "wpa_no_cipher", count: 97, pct_of_subset: 17.9, pct_of_all: 2.6 },
    ],
  },
  vendors: {
    total: 837,
    pct_of_all: 22.6,
    named: [
      { manufacturer: "eero inc.", count: 61, pct: 7.3 },
      { manufacturer: "Arcadyan Corporation", count: 50, pct: 6.0 },
      { manufacturer: "Vantiva USA LLC", count: 40, pct: 4.8 },
      { manufacturer: "Hewlett Packard Enterprise", count: 27, pct: 3.2 },
      { manufacturer: "Extreme Networks, Inc.", count: 21, pct: 2.5 },
      { manufacturer: "LG Innotek", count: 18, pct: 2.2 },
      { manufacturer: "Cisco Systems, Inc", count: 17, pct: 2.0 },
      { manufacturer: "Sercomm Philippines Inc", count: 17, pct: 2.0 },
      { manufacturer: "Ubiquiti Inc", count: 17, pct: 2.0 },
      { manufacturer: "TP-Link Systems Inc.", count: 11, pct: 1.3 },
    ],
    other: { count: 87, manufacturers: 34, pct: 10.4 },
    unknown_vendor: { count: 7, pct: 0.8 },
    locally_administered: { count: 464, pct: 55.4 },
  },
  pmf: {
    state: "parsed",
    source: "beacon",
    rsn: 2981,
    rsn_pct_of_all: 80.5,
    rows: [
      { key: "required", count: 95, pct_of_subset: 3.2, pct_of_all: 2.6 },
      { key: "capable", count: 531, pct_of_subset: 17.8, pct_of_all: 14.3 },
      { key: "absent", count: 2355, pct_of_subset: 79.0, pct_of_all: 63.6 },
      { key: "malformed", count: 0, pct_of_subset: 0.0, pct_of_all: 0.0 },
      { key: "undecoded", count: 0, pct_of_subset: 0.0, pct_of_all: 0.0 },
      { key: "no_rsn_element", count: 234, pct_of_subset: null, pct_of_all: 6.3 },
      { key: "no_beacon", count: 490, pct_of_subset: null, pct_of_all: 13.2 },
    ],
  },
  states: {
    track_states: {
      kind: "states",
      entries: [
        { code: "KS", name: "Kansas", near_boundary: false, outside: false },
      ],
      fixes: 6413,
      near_boundary_fixes: 0,
      outside_fixes: 0,
      tolerance_m: 250,
    },
    rows: [
      {
        key: "state",
        code: "KS",
        name: "Kansas",
        count: 3403,
        pct: 91.8,
        buckets: [
          { bucket: "broken_today", count: 428 },
          { bucket: "quantum_vulnerable", count: 798 },
          { bucket: "quantum_weakened", count: 2134 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 43 },
        ],
      },
      {
        key: "uncertain",
        code: null,
        name: null,
        count: 1,
        pct: 0.0,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 1 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
      {
        key: "outside_us",
        code: null,
        name: null,
        count: 0,
        pct: 0.0,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
      {
        key: "ambiguous",
        code: null,
        name: null,
        count: 0,
        pct: 0.0,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
      {
        key: "never_sighted",
        code: null,
        name: null,
        count: 214,
        pct: 5.8,
        buckets: [
          { bucket: "broken_today", count: 107 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 107 },
        ],
      },
      {
        key: "not_placed",
        code: null,
        name: null,
        count: 87,
        pct: 2.3,
        buckets: [
          { bucket: "broken_today", count: 7 },
          { bucket: "quantum_vulnerable", count: 39 },
          { bucket: "quantum_weakened", count: 41 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
    ],
  },
  captured: {
    state: "parsed",
    eapol_key: { frames: 0, bssids: 0 },
    eapol_other: { frames: 27, bssids: 1 },
    sae_commit: { frames: 2, bssids: 1 },
    sae_confirm: { frames: 0, bssids: 0 },
  },
    ...overrides,
  };
}

/** The ref-drive drive, beacon-parsed (AMENDED BY PHASE 13, D-351). */
export const postureRef: PqcPosture = postureOf();

/**
 * The same drive ingested before beacon parsing existed (D-194): the CSV-only rule gives
 * its own bucket and downgrade figures, and PMF / captured `not_parsed` with every
 * figure `null`, never `0`. Dumped from an engine-only copy.
 * AMENDED BY PHASE 13 (D-351): re-dumped from the filtered queries.pqc_posture.
 */
export const posturePre71: PqcPosture = postureOf({
  beacons: "not_parsed",
  buckets: [
    { bucket: "broken_today", count: 542, pct: 14.6 },
    { bucket: "quantum_vulnerable", count: 835, pct: 22.5 },
    { bucket: "quantum_weakened", count: 2138, pct: 57.7 },
    { bucket: "pqc_safe", count: 0, pct: 0.0 },
    { bucket: "unknown", count: 190, pct: 5.1 },
  ],
  key_establishment: {
    rows: [
      { key: "public_key", count: 835, pct: 22.5 },
      { key: "symmetric_only", count: 2138, pct: 57.7 },
      { key: "post_quantum", count: 0, pct: 0.0 },
      { key: "already_broken", count: 542, pct: 14.6 },
      { key: "not_established", count: 190, pct: 5.1 },
    ],
    families: [
      { key: "sae_transition", count: 365, pct: 9.9 },
      { key: "sae_only", count: 98, pct: 2.6 },
      { key: "ieee8021x", count: 370, pct: 10.0 },
      { key: "owe", count: 2, pct: 0.1 },
      { key: "other_public_key", count: 0, pct: 0.0 },
    ],
  },
  downgrade: {
    sae: 463,
    sae_pct_of_all: 12.5,
    rows: [
      { key: "sae_transition", count: 365, pct_of_subset: 78.8, pct_of_all: 9.9 },
      { key: "sae_only", count: 98, pct_of_subset: 21.2, pct_of_all: 2.6 },
    ],
  },
  vendors: {
    total: 835,
    pct_of_all: 22.5,
    named: [
      { manufacturer: "eero inc.", count: 61, pct: 7.3 },
      { manufacturer: "Arcadyan Corporation", count: 50, pct: 6.0 },
      { manufacturer: "Vantiva USA LLC", count: 40, pct: 4.8 },
      { manufacturer: "Hewlett Packard Enterprise", count: 27, pct: 3.2 },
      { manufacturer: "Extreme Networks, Inc.", count: 19, pct: 2.3 },
      { manufacturer: "LG Innotek", count: 18, pct: 2.2 },
      { manufacturer: "Cisco Systems, Inc", count: 17, pct: 2.0 },
      { manufacturer: "Sercomm Philippines Inc", count: 17, pct: 2.0 },
      { manufacturer: "Ubiquiti Inc", count: 17, pct: 2.0 },
      { manufacturer: "TP-Link Systems Inc.", count: 11, pct: 1.3 },
    ],
    other: { count: 87, manufacturers: 34, pct: 10.4 },
    unknown_vendor: { count: 7, pct: 0.8 },
    locally_administered: { count: 464, pct: 55.6 },
  },
  pmf: {
    state: "not_parsed",
    source: "beacon",
    rsn: null,
    rsn_pct_of_all: null,
    rows: [
      { key: "required", count: null, pct_of_subset: null, pct_of_all: null },
      { key: "capable", count: null, pct_of_subset: null, pct_of_all: null },
      { key: "absent", count: null, pct_of_subset: null, pct_of_all: null },
      { key: "malformed", count: null, pct_of_subset: null, pct_of_all: null },
      { key: "undecoded", count: null, pct_of_subset: null, pct_of_all: null },
      { key: "no_rsn_element", count: null, pct_of_subset: null, pct_of_all: null },
      { key: "no_beacon", count: null, pct_of_subset: null, pct_of_all: null },
    ],
  },
  states: {
    track_states: {
      kind: "states",
      entries: [
        { code: "KS", name: "Kansas", near_boundary: false, outside: false },
      ],
      fixes: 6413,
      near_boundary_fixes: 0,
      outside_fixes: 0,
      tolerance_m: 250,
    },
    rows: [
      {
        key: "state",
        code: "KS",
        name: "Kansas",
        count: 3403,
        pct: 91.8,
        buckets: [
          { bucket: "broken_today", count: 428 },
          { bucket: "quantum_vulnerable", count: 796 },
          { bucket: "quantum_weakened", count: 2096 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 83 },
        ],
      },
      {
        key: "uncertain",
        code: null,
        name: null,
        count: 1,
        pct: 0.0,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 1 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
      {
        key: "outside_us",
        code: null,
        name: null,
        count: 0,
        pct: 0.0,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
      {
        key: "ambiguous",
        code: null,
        name: null,
        count: 0,
        pct: 0.0,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
      {
        key: "never_sighted",
        code: null,
        name: null,
        count: 214,
        pct: 5.8,
        buckets: [
          { bucket: "broken_today", count: 107 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 107 },
        ],
      },
      {
        key: "not_placed",
        code: null,
        name: null,
        count: 87,
        pct: 2.3,
        buckets: [
          { bucket: "broken_today", count: 7 },
          { bucket: "quantum_vulnerable", count: 39 },
          { bucket: "quantum_weakened", count: 41 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
    ],
  },
  captured: {
    state: "not_parsed",
    eapol_key: { frames: null, bssids: null },
    eapol_other: { frames: null, bssids: null },
    sae_commit: { frames: null, bssids: null },
    sae_confirm: { frames: null, bssids: null },
  },
});

/**
 * A session holding no APs: every count 0 and every pct 0.0, as the server answers it
 * (the `test_zero_ap_session` payload); no state row, the five group rows at 0.
 */
export const postureZeroAp: PqcPosture = postureOf({
  session_id: 2,
  name: "parked-no-aps",
  local_start: "2025-09-18T08:05:00",
  aps: 0,
  self_aps: 0,
  buckets: [
    { bucket: "broken_today", count: 0, pct: null },
    { bucket: "quantum_vulnerable", count: 0, pct: null },
    { bucket: "quantum_weakened", count: 0, pct: null },
    { bucket: "pqc_safe", count: 0, pct: null },
    { bucket: "unknown", count: 0, pct: null },
  ],
  key_establishment: {
    rows: [
      { key: "public_key", count: 0, pct: null },
      { key: "symmetric_only", count: 0, pct: null },
      { key: "post_quantum", count: 0, pct: null },
      { key: "already_broken", count: 0, pct: null },
      { key: "not_established", count: 0, pct: null },
    ],
    families: [
      { key: "sae_transition", count: 0, pct: null },
      { key: "sae_only", count: 0, pct: null },
      { key: "ieee8021x", count: 0, pct: null },
      { key: "owe", count: 0, pct: null },
      { key: "other_public_key", count: 0, pct: null },
    ],
  },
  downgrade: {
    sae: 0,
    sae_pct_of_all: null,
    rows: [
      { key: "sae_transition", count: 0, pct_of_subset: null, pct_of_all: null },
      { key: "sae_only", count: 0, pct_of_subset: null, pct_of_all: null },
    ],
  },
  legacy_ciphers: {
    rows: [
      { key: "tkip_any", count: 0, pct: null },
      { key: "tkip_only", count: 0, pct: null },
      { key: "tkip_beside", count: 0, pct: null },
      { key: "tkip_group_only", count: 0, pct: null },
      { key: "wep", count: 0, pct: null },
    ],
  },
  broken: {
    total: 0,
    pct_of_all: null,
    rows: [
      { key: "open", count: 0, pct_of_subset: null, pct_of_all: null },
      { key: "wep", count: 0, pct_of_subset: null, pct_of_all: null },
      { key: "tkip_only", count: 0, pct_of_subset: null, pct_of_all: null },
      { key: "wpa_no_cipher", count: 0, pct_of_subset: null, pct_of_all: null },
    ],
  },
  vendors: {
    total: 0,
    pct_of_all: null,
    named: [],
    other: { count: 0, manufacturers: 0, pct: null },
    unknown_vendor: { count: 0, pct: null },
    locally_administered: { count: 0, pct: null },
  },
  pmf: {
    state: "parsed",
    source: "beacon",
    rsn: 0,
    rsn_pct_of_all: null,
    rows: [
      { key: "required", count: 0, pct_of_subset: null, pct_of_all: null },
      { key: "capable", count: 0, pct_of_subset: null, pct_of_all: null },
      { key: "absent", count: 0, pct_of_subset: null, pct_of_all: null },
      { key: "malformed", count: 0, pct_of_subset: null, pct_of_all: null },
      { key: "undecoded", count: 0, pct_of_subset: null, pct_of_all: null },
      { key: "no_rsn_element", count: 0, pct_of_subset: null, pct_of_all: null },
      { key: "no_beacon", count: 0, pct_of_subset: null, pct_of_all: null },
    ],
  },
  states: {
    track_states: {
      kind: "states",
      entries: [],
      fixes: 0,
      near_boundary_fixes: 0,
      outside_fixes: 0,
      tolerance_m: 250,
    },
    rows: [
      {
        key: "uncertain",
        code: null,
        name: null,
        count: 0,
        pct: null,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
      {
        key: "outside_us",
        code: null,
        name: null,
        count: 0,
        pct: null,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
      {
        key: "ambiguous",
        code: null,
        name: null,
        count: 0,
        pct: null,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
      {
        key: "never_sighted",
        code: null,
        name: null,
        count: 0,
        pct: null,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
      {
        key: "not_placed",
        code: null,
        name: null,
        count: 0,
        pct: null,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
    ],
  },
  captured: {
    state: "parsed",
    eapol_key: { frames: 0, bssids: 0 },
    eapol_other: { frames: 0, bssids: 0 },
    sae_commit: { frames: 0, bssids: 0 },
    sae_confirm: { frames: 0, bssids: 0 },
  },
});

/** ref-drive with no GPS track (D-191): only the state card changes, to one `no_track` row. */
export const postureTrackless: PqcPosture = postureOf({
  states: {
    track_states: {
      kind: "no_track",
      entries: [],
      fixes: null,
      near_boundary_fixes: null,
      outside_fixes: null,
      tolerance_m: null,
    },
    rows: [
      {
        key: "no_track",
        code: null,
        name: null,
        count: 3705,
        pct: 100.0,
        buckets: [
          { bucket: "broken_today", count: 542 },
          { bucket: "quantum_vulnerable", count: 837 },
          { bucket: "quantum_weakened", count: 2176 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 150 },
        ],
      },
    ],
  },
});

/** ref-drive with a capture read only partially (D-202): `truncated` true, figures as parsed. */
export const postureTruncated: PqcPosture = postureOf({ truncated: true });

/**
 * ref-drive with a second capture file that was not read (CR-01): `unread_caps` true, figures
 * as parsed from the file that was. **FIXTURE-ONLY: ref-drive has one cap, `complete`.**
 */
export const postureUnread: PqcPosture = postureOf({ unread_caps: true });

/**
 * ref-drive under `WPA_WITHOUT_CIPHER_IS_BROKEN = False` (D-195): the no-cipher WPA APs move
 * from broken today to unknown, and the broken card has no `wpa_no_cipher` row. Dumped with the constant flipped.
 * AMENDED BY PHASE 13 (D-351): re-dumped from the filtered queries.pqc_posture.
 */
export const postureFlipped: PqcPosture = postureOf({
  wpa_without_cipher_is_broken: false,
  buckets: [
    { bucket: "broken_today", count: 445, pct: 12.0 },
    { bucket: "quantum_vulnerable", count: 837, pct: 22.6 },
    { bucket: "quantum_weakened", count: 2176, pct: 58.7 },
    { bucket: "pqc_safe", count: 0, pct: 0.0 },
    { bucket: "unknown", count: 247, pct: 6.7 },
  ],
  key_establishment: {
    rows: [
      { key: "public_key", count: 837, pct: 22.6 },
      { key: "symmetric_only", count: 2176, pct: 58.7 },
      { key: "post_quantum", count: 0, pct: 0.0 },
      { key: "already_broken", count: 445, pct: 12.0 },
      { key: "not_established", count: 247, pct: 6.7 },
    ],
    families: [
      { key: "sae_transition", count: 381, pct: 10.3 },
      { key: "sae_only", count: 82, pct: 2.2 },
      { key: "ieee8021x", count: 372, pct: 10.0 },
      { key: "owe", count: 2, pct: 0.1 },
      { key: "other_public_key", count: 0, pct: 0.0 },
    ],
  },
  broken: {
    total: 445,
    pct_of_all: 12.0,
    rows: [
      { key: "open", count: 438, pct_of_subset: 98.4, pct_of_all: 11.8 },
      { key: "wep", count: 3, pct_of_subset: 0.7, pct_of_all: 0.1 },
      { key: "tkip_only", count: 4, pct_of_subset: 0.9, pct_of_all: 0.1 },
    ],
  },
  states: {
    track_states: {
      kind: "states",
      entries: [
        { code: "KS", name: "Kansas", near_boundary: false, outside: false },
      ],
      fixes: 6413,
      near_boundary_fixes: 0,
      outside_fixes: 0,
      tolerance_m: 250,
    },
    rows: [
      {
        key: "state",
        code: "KS",
        name: "Kansas",
        count: 3403,
        pct: 91.8,
        buckets: [
          { bucket: "broken_today", count: 339 },
          { bucket: "quantum_vulnerable", count: 798 },
          { bucket: "quantum_weakened", count: 2134 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 132 },
        ],
      },
      {
        key: "uncertain",
        code: null,
        name: null,
        count: 1,
        pct: 0.0,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 1 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
      {
        key: "outside_us",
        code: null,
        name: null,
        count: 0,
        pct: 0.0,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
      {
        key: "ambiguous",
        code: null,
        name: null,
        count: 0,
        pct: 0.0,
        buckets: [
          { bucket: "broken_today", count: 0 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
      {
        key: "never_sighted",
        code: null,
        name: null,
        count: 214,
        pct: 5.8,
        buckets: [
          { bucket: "broken_today", count: 97 },
          { bucket: "quantum_vulnerable", count: 0 },
          { bucket: "quantum_weakened", count: 0 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 117 },
        ],
      },
      {
        key: "not_placed",
        code: null,
        name: null,
        count: 87,
        pct: 2.3,
        buckets: [
          { bucket: "broken_today", count: 7 },
          { bucket: "quantum_vulnerable", count: 39 },
          { bucket: "quantum_weakened", count: 41 },
          { bucket: "pqc_safe", count: 0 },
          { bucket: "unknown", count: 0 },
        ],
      },
    ],
  },
});

/**
 * A Kismet session's posture (D-580, D-598): no beacon or capture-frame parse is possible,
 * so beacons / PMF / captured are `not_parsed`, and `collector_kind` is "kismet". The
 * Pre-7.1 figures and its non-zero `not_placed` group row stand in for the served
 * shape; only the family differs, so this pins the Kismet copy variants.
 */
export const postureKismet: PqcPosture = {
  ...posturePre71,
  // Kismet never emits the airodump-only `wpa_no_cipher` cause (backend/pqc.py), but the
  // server still serves its row, at zero (drive-c). The flipped fixture's three rows plus that
  // zero row pin that the worst-case note, which names airodump, is not shown.
  broken: {
    ...postureFlipped.broken,
    rows: [
      ...postureFlipped.broken.rows,
      { key: "wpa_no_cipher", count: 0, pct_of_subset: 0.0, pct_of_all: 0.0 },
    ],
  },
  // D-610: a Kismet session read with PMF counts Kismet's advertised-SSID MFP flags over its
  // RSN subset (the figures are ref-drive's, only the source differs).
  pmf: { ...postureRef.pmf, source: "kismet_ssid_record" },
  collector_kind: "kismet",
};

/**
 * A Kismet session ingested before PROWL read PMF (D-614): card 7 is `not_parsed` with its
 * source still `kismet_ssid_record`, every figure null. The captured block's wire state is
 * `not_parsed` too; the n/a is a copy arm keyed on `collector_kind` (D-634).
 */
export const postureKismetPreV3: PqcPosture = {
  ...postureKismet,
  pmf: { ...posturePre71.pmf, source: "kismet_ssid_record" },
};

/**
 * A Kismet session with no ingested GPS route (24-15 addendum), in the shape the server
 * serves after FE-CR-01 (plan 24-29): `track_states` is `no_track`, but Kismet places each
 * access point at its own fix, so the rows are postureKismet's state and group rows, never
 * one collapsed `no_track` row.
 */
export const postureKismetNoRoute: PqcPosture = {
  ...postureKismet,
  states: {
    track_states: postureTrackless.states.track_states,
    rows: postureKismet.states.rows,
  },
};

/**
 * FE-CR-01: the pre-fix collapsed shape (one `no_track` row on a Kismet posture); only the
 * defensive arm of statesCard / report_posture.states_card uses it.
 */
export const postureKismetNoTrackRow: PqcPosture = {
  ...postureKismet,
  states: postureTrackless.states,
};

/** ref-drive with a one-entry post-quantum allowlist: only the method note's count changes. */
export const postureAllowlistOne: PqcPosture = postureOf({ pqc_safe_allowlist_size: 1 });

/**
 * DELIBERATELY WRONG served figure: quantum_vulnerable's pct is not the value its count over
 * `aps` rounds to. It exists only so a test can prove the browser renders the
 * SERVED pct and never recomputes it (D-193); it is the one pct the self-check exempts.
 */
export const postureServedPctDiffers: PqcPosture = postureOf({
  buckets: postureRef.buckets.map((row) =>
    row.bucket === "quantum_vulnerable" ? { ...row, pct: 100.0 } : row,
  ),
});

// ---------------------------------------------------------------------------------------
// Phase 08 map payloads
//
// Why each case exists: D-214 the planted SSID and vendor (markup in attacker-authored text
// must reach the DOM as text); D-206 an unknown est_method is never drawn as measured;
// D-221 stacks of both tiers; D-222 radius pairs (a stack's circle is one (position, radius)
// pair); OQ-5 the trackless session. Every MAC is built at runtime and every coordinate from
// integers, so no capture identifier and no long decimal literal reaches git (pre-push hook).
// ---------------------------------------------------------------------------------------

export const MAP_PLANTED_SSID = '<img src=x onerror="window.__pwned=1">&amp;<b>x</b>';
export const MAP_PLANTED_VENDOR = "<script>window.__pwned=1</script>";
/** Ceils to the table's +/-467m. */
export const MAP_RADIUS_NEAR = 466.5;
/** Ceils to +/-813m. */
export const MAP_RADIUS_FAR = 812.3;

/** A synthetic BSSID built at runtime from an index (00:00:0C prefix, then three bytes). */
export function mapBssid(i: number): string {
  const byte = (n: number): string => (n & 255).toString(16).toUpperCase().padStart(2, "0");
  return ["00", "00", "0C", byte(i >> 16), byte(i >> 8), byte(i)].join(":");
}

/** [lon, lat] computed from integers. */
export function mapPosition(k: number): [number, number] {
  return [-(111000 + k) / 1000, (42000 + k) / 1000];
}

export function mapApOf(
  overrides: Partial<MapApProperties>,
  coordinates: [number, number],
): MapApFeature {
  return {
    type: "Feature",
    properties: {
      kind: "ap",
      bssid: mapBssid(0),
      essid: "synthetic-net",
      hidden: false,
      is_self: false,
      security_class: "wpa2",
      band: "2.4",
      best_power: -60,
      vendor: "Synthetic Vendor",
      locally_admin: false,
      est_method: "strongest_sighting",
      err_m: null,
      err_basis: { state: "na", value: null, reason: "airodump" },
      crosscheck_reason: null,
      radius_source_m: null,
      pmf: { state: "unknown", value: null, reason: "beacons_not_parsed" },
      mobile: { state: "na", value: null, reason: "airodump" },
      span_m: { state: "na", value: null, reason: "airodump" },
      ...overrides,
    },
    geometry: { type: "Point", coordinates },
  };
}

export function mapTrackOf(segments: Array<Array<[number, number]>> | null): MapTrackFeature {
  return {
    type: "Feature",
    properties: { kind: "track", segments: segments?.length ?? 0 },
    geometry: segments === null ? null : { type: "MultiLineString", coordinates: segments },
  };
}

export function sessionMapOf(parts: {
  aps: MapApFeature[];
  track: MapTrackFeature;
  unlocated_sightings: number;
  unpositioned_aps: number;
  ambiguous_aps: number;
  placeholder_aps?: number;
  collector_kind?: SessionMap["collector_kind"];
}): SessionMap {
  return {
    type: "FeatureCollection",
    features: [...parts.aps, parts.track],
    unlocated_sightings: parts.unlocated_sightings,
    unpositioned_aps: parts.unpositioned_aps,
    ambiguous_aps: parts.ambiguous_aps,
    placeholder_aps: parts.placeholder_aps ?? 0,
    collector_kind: parts.collector_kind ?? "airodump",
  };
}

/** A Kismet-native AP: native_peak with a cross-check radius (XCK-03; supersedes D-571). Synthetic position, BSSID and figures. */
export function nativeApFeature(i: number, k: number): MapApFeature {
  return mapApOf(
    {
      bssid: mapBssid(i),
      essid: "synthetic-native",
      est_method: "native_peak",
      err_m: 1,
      err_basis: { state: "value", value: "tested", reason: null },
      crosscheck_reason: null,
      radius_source_m: 0.08,
    },
    mapPosition(k),
  );
}

/** A Kismet session's map: native features only, collector_kind "kismet". */
export function kismetMapPayload(): SessionMap {
  return sessionMapOf({
    aps: [nativeApFeature(901, 200), nativeApFeature(902, 201), nativeApFeature(903, 202)],
    track: mapTrackOf([[mapPosition(200), mapPosition(201), mapPosition(202)]]),
    unlocated_sightings: 0,
    unpositioned_aps: 0,
    ambiguous_aps: 0,
    collector_kind: "kismet",
  });
}

/** Nine APs, six positions, one of every honesty case, and a 3-segment track. */
export function mapSample(): SessionMap {
  const interp = (i: number, k: number, err: number | null, essid: string): MapApFeature =>
    mapApOf(
      { bssid: mapBssid(i), essid, est_method: "strongest_interp", err_m: err },
      mapPosition(k),
    );
  const aps: MapApFeature[] = [
    mapApOf(
      { bssid: mapBssid(1), essid: "Cafe Guest", vendor: "Acme Networks" },
      mapPosition(100),
    ),
    mapApOf(
      { bssid: mapBssid(2), essid: "", hidden: true, vendor: null },
      mapPosition(101),
    ),
    mapApOf(
      { bssid: mapBssid(3), essid: MAP_PLANTED_SSID, vendor: MAP_PLANTED_VENDOR },
      mapPosition(101),
    ),
    mapApOf({ bssid: mapBssid(4), essid: "Home 5G", is_self: true }, mapPosition(101)),
    interp(5, 102, MAP_RADIUS_NEAR, "Library"),
    interp(6, 103, MAP_RADIUS_FAR, "Depot A"),
    interp(7, 103, MAP_RADIUS_FAR, "Depot B"),
    mapApOf(
      { bssid: mapBssid(8), essid: "Novel", est_method: "future_method", err_m: null },
      mapPosition(104),
    ),
    interp(9, 105, null, "No Radius"),
  ];
  const segments: Array<Array<[number, number]>> = [0, 1, 2].map((j) => [
    mapPosition(90 + 5 * j),
    mapPosition(91 + 5 * j),
    mapPosition(92 + 5 * j),
  ]);
  return sessionMapOf({
    aps,
    track: mapTrackOf(segments),
    unlocated_sightings: 9,
    unpositioned_aps: 4,
    ambiguous_aps: 0,
  });
}

/**
 * ref-drive-shaped: 280 x 5 + 355 x 4 + 553 = 3,373 measured; 37 + 11 + 2 + 1 + 1 = 52 NEAR plus
 * 1 FAR = 53 interpolated; positions 6 + 280 + 355 + 553 = 1,194; singletons 553 + 3 = 556;
 * stacks 280 + 355 + 3 = 638; 3,426 - 1,194 = 2,232 APs under another.
 */
export function mapRefShaped(): SessionMap {
  const aps: MapApFeature[] = [];
  let i = 0;
  const put = (k: number, count: number, overrides: Partial<MapApProperties>): void => {
    for (let n = 0; n < count; n += 1) {
      aps.push(mapApOf({ ...overrides, bssid: mapBssid(i), essid: `net-${i}` }, mapPosition(k)));
      i += 1;
    }
  };
  const sizes = [37, 11, 2, 1, 1, 1];
  const radii = [
    MAP_RADIUS_NEAR,
    MAP_RADIUS_NEAR,
    MAP_RADIUS_NEAR,
    MAP_RADIUS_NEAR,
    MAP_RADIUS_NEAR,
    MAP_RADIUS_FAR,
  ];
  for (let k = 0; k < 6; k += 1) {
    put(k, sizes[k]!, { est_method: "strongest_interp", err_m: radii[k]! });
  }
  for (let k = 6; k <= 285; k += 1) put(k, 5, {});
  for (let k = 286; k <= 640; k += 1) put(k, 4, {});
  for (let k = 641; k <= 1193; k += 1) put(k, 1, {});
  const segments: Array<Array<[number, number]>> = [0, 1, 2, 3, 4, 5, 6, 7].map((j) => [
    mapPosition(149 * j),
    mapPosition(149 * j + 50),
    mapPosition(149 * j + 100),
  ]);
  return sessionMapOf({
    aps,
    track: mapTrackOf(segments),
    unlocated_sightings: 1382,
    unpositioned_aps: 255,
    ambiguous_aps: 0,
  });
}

export function mapTrackless(): SessionMap {
  return sessionMapOf({
    aps: [],
    track: mapTrackOf(null),
    unlocated_sightings: 0,
    unpositioned_aps: 0,
    ambiguous_aps: 0,
  });
}

export function mapTrackOnly(): SessionMap {
  return sessionMapOf({
    aps: [],
    track: mapTrackOf([
      [mapPosition(10), mapPosition(11)],
      [mapPosition(20), mapPosition(21), mapPosition(22)],
    ]),
    unlocated_sightings: 9,
    unpositioned_aps: 4,
    ambiguous_aps: 0,
  });
}

// ---------------------------------------------------------------------------------------
// Phase 09 lens-diverse map payload
//
// Why each case exists: every security class plus null; every band plus null and an
// unrecognised "7"; every signal bin edge plus null and -1; the 8th-place vendor tie broken
// by name against served order; `__proto__` and `constructor` vendor names (prototype-chain
// keys); randomized outnumbering every named vendor; a null vendor; a self AP in a mixed
// stack, an all-self stack, an all-self interpolated circle; self APs whose vendor changes
// the ranking when filtered (the R-09-17 mutation target). MACs are runtime-built and
// coordinates integer-derived (pre-push hook).
// ---------------------------------------------------------------------------------------

export const MAP_RANDOMIZED_VENDOR = "Locally administered (randomized)";

export function mapLensDiverse(): SessionMap {
  const aps: MapApFeature[] = [];
  let i = 0;
  const add = (k: number, overrides: Partial<MapApProperties>): void => {
    aps.push(
      mapApOf({ ...overrides, bssid: mapBssid(1000 + i), essid: `lens-${i}` }, mapPosition(k)),
    );
    i += 1;
  };
  const rand: Partial<MapApProperties> = {
    locally_admin: true,
    vendor: MAP_RANDOMIZED_VENDOR,
  };
  const nine: Array<[string | null, string | null, number | null]> = [
    ["wep", "5", -91],
    ["open", "6", -81],
    ["wpa", "unknown", -71],
    ["wpa2", "2.4", -61],
    ["wpa3", "5", -60],
    ["wpa3_transition", null, -90],
    ["enterprise", "7", -80],
    ["unknown", "2.4", -70],
    [null, "2.4", null],
  ];
  for (const [security_class, band, best_power] of nine) {
    add(200, { ...rand, security_class, band, best_power });
  }
  const interpNear: Partial<MapApProperties> = {
    ...rand,
    est_method: "strongest_interp",
    err_m: MAP_RADIUS_NEAR,
    band: "2.4",
  };
  add(201, { ...interpNear, security_class: "wep", best_power: -85 });
  add(201, { ...interpNear, security_class: "wpa2", best_power: -55 });
  add(201, { ...interpNear, security_class: "open", best_power: -1 });
  add(202, {
    ...rand,
    is_self: true,
    security_class: "wpa3_transition",
    band: "5",
    best_power: -50,
  });
  add(202, { ...rand, security_class: "wpa2", band: "2.4", best_power: -65 });
  for (let n = 0; n < 2; n += 1) {
    add(203, {
      is_self: true,
      locally_admin: false,
      vendor: "Vendor H",
      security_class: "wpa3_transition",
      band: "5",
      best_power: -75,
    });
  }
  add(204, {
    ...rand,
    is_self: true,
    est_method: "strongest_interp",
    err_m: MAP_RADIUS_FAR,
    security_class: "wpa3_transition",
    band: "2.4",
    best_power: -95,
  });
  const put = (k: number, count: number, vendor: string | null): void => {
    for (let n = 0; n < count; n += 1) add(k, { vendor, locally_admin: false });
  };
  put(210, 6, "Vendor A");
  put(211, 5, "Vendor B");
  put(212, 4, "__proto__");
  put(213, 4, "constructor");
  put(214, 3, "Vendor C");
  put(215, 3, "Vendor D");
  put(216, 1, "Vendor G");
  put(217, 1, "Vendor F");
  put(218, 1, "Vendor E");
  put(219, 1, "Vendor H");
  put(220, 1, null);
  return sessionMapOf({
    aps,
    track: mapTrackOf([
      [mapPosition(195), mapPosition(205)],
      [mapPosition(208), mapPosition(222)],
    ]),
    unlocated_sightings: 5,
    unpositioned_aps: 3,
    ambiguous_aps: 2,
  });
}

// ---------------------------------------------------------------------------------------
// Phase 10 cluster-diverse map payload
//
// Why each case exists: one per locked cluster rule (D-240 most severe security wins, a lone
// wep or open outranks a majority, ties resolve by legend order; D-241 stripes only for a
// mixed band, in 2.4 / 5 / 6 / unknown order; D-242 strongest signal wins; D-243 one vendor
// or mixed, a vendor ranked below 8th is "other"; D-244 estimated when any member is, an
// unknown est_method counts; R-09-17 a self AP that alone sets the severity; an exact-
// coordinate stack). Groups sit 0.1 degrees apart (anchor k = 100 * g, so they separate at
// zoom 14) and each group's positions are 0.001 degrees apart (k, k + 1, k + 2: ONE mark at
// zoom 14 at radius 60, separate positions at zoom 17). Every mark-forming group, the seven
// ballast groups included, has a member count distinct from every other group both with and
// without self APs, so a test finds its mark by the `.ap-cluster__count` text.
//
// Ballast: seven groups of 19..25 members, one named vendor each (Vendor B..H). With Vendor A
// (every other group) they are the eight ranked vendors, so the vendorOther case's vendor
// ("Vendor Z", 2 members) ranks ninth and keys "other". One ballast member carries
// MAP_PLANTED_VENDOR; neither it nor MAP_PLANTED_SSID (a loneWep member) may reach a mark.
// MACs are runtime-built (mapBssid(3000 + i)), coordinates integer-derived (pre-push hook).
// ---------------------------------------------------------------------------------------

export type MapClusterCaseName =
  | "vendorOther"
  | "unknownNone"
  | "openMax"
  | "loneWep"
  | "wpa3Enterprise"
  | "oneBand"
  | "bandsMixed"
  | "bands56"
  | "signalMax"
  | "vendorOne"
  | "vendorMixed"
  | "allMeasured"
  | "oneInterpolated"
  | "oneOther"
  | "selfOnlyWep"
  | "pureStack";

export interface MapClusterCase {
  anchor: number;
  count: number;
  countWithoutSelf: number;
  expect: {
    security?: string;
    band?: string;
    bands?: readonly string[];
    vendor?: string;
    signal?: string;
    estimated?: boolean;
  };
}

interface MapClusterDef {
  name: MapClusterCaseName;
  count: number;
  members: (n: number) => Partial<MapApProperties>;
  stacked?: boolean;
  expect: MapClusterCase["expect"];
}

const CLUSTER_BASE: Partial<MapApProperties> = { vendor: "Vendor A", best_power: -85 };

function pick<T>(list: readonly T[], n: number): T {
  return list[n % list.length]!;
}

const CLUSTER_DEFS: readonly MapClusterDef[] = [
  {
    name: "vendorOther",
    count: 2,
    members: () => ({ vendor: "Vendor Z" }),
    expect: { vendor: "other" },
  },
  {
    name: "unknownNone",
    count: 3,
    members: (n) => ({ security_class: pick(["mystery_class", null, null], n) }),
    expect: { security: "unknown" },
  },
  {
    name: "openMax",
    count: 4,
    members: (n) => ({ security_class: pick(["open", "wpa2", "wpa3_transition", "wpa2"], n) }),
    expect: { security: "open" },
  },
  {
    name: "loneWep",
    count: 5,
    members: (n) => ({
      security_class: n === 0 ? "wep" : "wpa2",
      ...(n === 1 ? { essid: MAP_PLANTED_SSID } : {}),
    }),
    expect: { security: "wep" },
  },
  {
    name: "wpa3Enterprise",
    count: 6,
    members: (n) => ({ security_class: pick(["wpa3", "enterprise"], n) }),
    expect: { security: "wpa3" },
  },
  {
    name: "oneBand",
    count: 7,
    members: () => ({ band: "5" }),
    expect: { band: "5", bands: ["5"] },
  },
  {
    name: "bandsMixed",
    count: 8,
    members: (n) => ({ band: pick([null, "5", "2.4", "5", "5", "5", "5", "5"], n) }),
    expect: { band: "mixed", bands: ["2.4", "5", "unknown"] },
  },
  {
    name: "bands56",
    count: 9,
    members: (n) => ({ band: n < 4 ? "5" : "6" }),
    expect: { band: "mixed", bands: ["5", "6"] },
  },
  {
    name: "signalMax",
    count: 10,
    members: (n) => ({ best_power: n === 0 ? -55 : -85 }),
    expect: { signal: "s5" },
  },
  {
    name: "vendorOne",
    count: 11,
    members: () => ({ vendor: "Vendor A" }),
    expect: { vendor: "v0" },
  },
  {
    name: "vendorMixed",
    count: 12,
    members: (n) => ({ vendor: n === 0 ? "Vendor B" : "Vendor A" }),
    expect: { vendor: "mixed" },
  },
  {
    name: "allMeasured",
    count: 13,
    members: () => ({}),
    expect: { estimated: false },
  },
  {
    name: "oneInterpolated",
    count: 14,
    members: (n) =>
      n === 0 ? { est_method: "strongest_interp", err_m: MAP_RADIUS_NEAR } : {},
    expect: { estimated: true },
  },
  {
    name: "oneOther",
    count: 15,
    members: (n) => (n === 0 ? { est_method: "future_method", err_m: null } : {}),
    expect: { estimated: true },
  },
  {
    name: "selfOnlyWep",
    count: 17,
    members: (n) => (n === 0 ? { security_class: "wep", is_self: true } : {}),
    expect: { security: "wep" },
  },
  {
    name: "pureStack",
    count: 18,
    members: () => ({}),
    stacked: true,
    expect: { estimated: false },
  },
];

const CLUSTER_BALLAST_VENDORS: readonly string[] = [
  "Vendor B",
  "Vendor C",
  "Vendor D",
  "Vendor E",
  "Vendor F",
  "Vendor G",
  "Vendor H",
];

/** Anchors are 100 * (index + 1). */
export const MAP_CLUSTER_CASES: Readonly<Record<MapClusterCaseName, MapClusterCase>> =
  Object.fromEntries(
    CLUSTER_DEFS.map((d, g) => [
      d.name,
      {
        anchor: 100 * (g + 1),
        count: d.count,
        countWithoutSelf: d.name === "selfOnlyWep" ? d.count - 1 : d.count,
        expect: d.expect,
      },
    ]),
  ) as Record<MapClusterCaseName, MapClusterCase>;

export function mapClusterDiverse(): SessionMap {
  const aps: MapApFeature[] = [];
  let i = 0;
  const add = (k: number, overrides: Partial<MapApProperties>): void => {
    aps.push(
      mapApOf({ essid: `cluster-${i}`, ...overrides, bssid: mapBssid(3000 + i) }, mapPosition(k)),
    );
    i += 1;
  };
  CLUSTER_DEFS.forEach((d, g) => {
    const anchor = 100 * (g + 1);
    for (let n = 0; n < d.count; n += 1) {
      add(d.stacked === true ? anchor : anchor + (n % 3), {
        ...CLUSTER_BASE,
        ...d.members(n),
      });
    }
  });
  CLUSTER_BALLAST_VENDORS.forEach((vendor, b) => {
    const anchor = 100 * (CLUSTER_DEFS.length + b + 1);
    for (let n = 0; n < 19 + b; n += 1) {
      add(anchor + (n % 3), {
        ...CLUSTER_BASE,
        vendor: b === 0 && n === 0 ? MAP_PLANTED_VENDOR : vendor,
      });
    }
  });
  const groupCount = CLUSTER_DEFS.length + CLUSTER_BALLAST_VENDORS.length;
  const segments: Array<Array<[number, number]>> = [];
  for (let g = 0; g < groupCount; g += 6) {
    const seg: Array<[number, number]> = [];
    for (let h = g; h < Math.min(g + 6, groupCount); h += 1) seg.push(mapPosition(100 * (h + 1)));
    segments.push(seg);
  }
  return sessionMapOf({
    aps,
    track: mapTrackOf(segments),
    unlocated_sightings: 0,
    unpositioned_aps: 0,
    ambiguous_aps: 0,
  });
}

/** One cluster of 1,380 measured APs over three positions 0.001 degrees apart (xl tier). */
export function mapClusterXl(): SessionMap {
  const aps: MapApFeature[] = [];
  for (let n = 0; n < 1380; n += 1) {
    aps.push(
      mapApOf({ bssid: mapBssid(20000 + n), essid: `xl-${n}` }, mapPosition(100 + (n % 3))),
    );
  }
  return sessionMapOf({
    aps,
    track: mapTrackOf([[mapPosition(95), mapPosition(100), mapPosition(105)]]),
    unlocated_sightings: 0,
    unpositioned_aps: 0,
    ambiguous_aps: 0,
  });
}

// --- Phase 13: null-BSSID placeholders (D-339, D-341, D-352) ----------------------
//
// Only the two PLACEHOLDER_BSSIDS literals appear; every station MAC is invented.

/** A session that holds the all-zero pseudo-AP: 1 excluded AP, 23 stations under it. */
export const cardWithPlaceholder: SessionCard = {
  ...cardHappy,
  placeholder_aps: 1,
  placeholder_stations: 23,
  placeholder_bssids: ["00:00:00:00:00:00"],
};

/** A session that holds the broadcast pseudo-AP. */
export const cardWithBroadcastPlaceholder: SessionCard = {
  ...cardHappy,
  placeholder_aps: 1,
  placeholder_stations: 1,
  placeholder_bssids: ["FF:FF:FF:FF:FF:FF"],
};

/** WR-01: one session holding BOTH placeholders (invented figures). */
export const cardWithBothPlaceholders: SessionCard = {
  ...cardHappy,
  placeholder_aps: 2,
  placeholder_stations: 5,
  placeholder_bssids: ["00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF"],
};

/** WR-01: stations filed under a placeholder that has no AP row in the session. */
export const cardStationsOnlyPlaceholder: SessionCard = {
  ...cardHappy,
  placeholder_aps: 0,
  placeholder_stations: 3,
  placeholder_bssids: ["FF:FF:FF:FF:FF:FF"],
};

/** Defensive arm (R-13-11): a placeholder count with no BSSID list to link to. */
export const cardPlaceholderNoBssid: SessionCard = {
  ...cardHappy,
  placeholder_aps: 1,
  placeholder_stations: 23,
  placeholder_bssids: [],
};

/** The placeholder detail: one session, three stations (plain, randomized, power -1). */
export const placeholderDetail: PlaceholderDetail = {
  bssid: "00:00:00:00:00:00",
  placeholder: true,
  sessions: [
    {
      session_id: 1,
      session_key: "ref-drive-2025-09-16",
      session_name: "ref-drive",
      probes_redacted: true,
      stations: [
        clientOf({
          mac: syntheticMac(0x40),
          probes: { redacted: true, probes: 3, essids: null },
        }),
        clientOf({
          mac: syntheticMac(0x41),
          randomized: true,
          vendor: "Locally administered (randomized)",
          probes: { redacted: true, probes: 0, essids: null },
        }),
        clientOf({ mac: syntheticMac(0x42), best_power: -1 }),
      ],
    },
  ],
};

/** A session holds the BSSID but filed no stations under it. */
export const placeholderDetailZeroStations: PlaceholderDetail = {
  bssid: "00:00:00:00:00:00",
  placeholder: true,
  sessions: [{ ...placeholderDetail.sessions[0]!, stations: [] }],
};

/** No session in the database holds the BSSID. */
export const placeholderDetailNoRow: PlaceholderDetail = {
  bssid: "FF:FF:FF:FF:FF:FF",
  placeholder: true,
  sessions: [],
};

/** A real network's detail with the explicit discriminant the server sends. */
export const networkDetailNotPlaceholder: NetworkDetail = {
  ...detailOf(),
  placeholder: false,
};

/**
 * Hostile capture strings (Phase 14, ESS-03). Every control, escape and bidi character is
 * built with `String.fromCodePoint` and never typed, so no live code point sits in this
 * source file (tests/test_no_live_control_characters.py).
 */

/** [FIXTURE-ONLY, 0 ref-drive rows] ANSI colour sequence: U+001B around ordinary text. */
export const hostileEsc =
  "a" + String.fromCodePoint(0x1b) + "[31mred" + String.fromCodePoint(0x1b) + "[0m";

/** [FIXTURE-ONLY, 0 ref-drive rows] A right-to-left override (U+202E) mid-name. */
export const hostileRlo = "Cafe" + String.fromCodePoint(0x202e) + "resu";

/** [FIXTURE-ONLY, 0 ref-drive rows] Thirty-two NUL characters (U+0000). */
export const hostileNuls = String.fromCodePoint(0).repeat(32);

/** [FIXTURE-ONLY, 0 ref-drive rows] A line feed (U+000A) inside a name. */
export const hostileLf = "top" + String.fromCodePoint(0x0a) + "tail";

/** [FIXTURE-ONLY, 0 ref-drive rows] A single backslash inside a name. */
export const hostileBackslash = "a" + String.fromCharCode(92) + "b";

/** [FIXTURE-ONLY, 0 ref-drive rows] ESC, RLO, LF and a trailing backslash in one name. */
export const hostileCaptureName =
  "Drive" +
  String.fromCodePoint(0x1b) +
  "c" +
  String.fromCodePoint(0x202e) +
  "kcab" +
  String.fromCodePoint(0x0a) +
  "x" +
  String.fromCharCode(92);

/** [FIXTURE-ONLY, 0 ref-drive rows] A named network whose ESSID is `hostileCaptureName`. */
export const rowEssidHostile: NetworkRow = {
  ...rowNamed,
  bssid: fixtureMac("48"),
  essid: hostileCaptureName,
};

// --- Compare samples (Phase 19) ---
//
// Served-shape payloads for `GET /compare/networks` and `GET /compare/map`. BSSIDs are built
// at runtime by `mapBssid`; no MAC literal appears here. The figures are illustrative served
// values: the UI computes none of them (D-431).

export const compareKeys = ["demo-harbor-loop-a", "demo-harbor-loop-b", "demo-harbor-loop-c"] as const;

export const compareSessions: CompareSession[] = [
  {
    session_key: compareKeys[0],
    label: "ref-drive run (Thu)",
    start_utc: "2025-09-25T23:42:00Z",
    role: "baseline",
    collector_kind: "airodump",
  },
  {
    session_key: compareKeys[1],
    label: "ref-drive return",
    start_utc: "2025-09-26T12:10:00Z",
    role: "comparison",
    collector_kind: "airodump",
  },
  {
    session_key: compareKeys[2],
    label: "Airport loop",
    start_utc: "2025-09-30T21:05:00Z",
    role: "comparison",
    collector_kind: "airodump",
  },
];

const COMPARE_STATUSES: CompareStatus[] = [
  "persisting",
  "changed",
  "gone",
  "not_re_surveyed",
  "new",
  "first_observed",
];

function compareRowOf(i: number, status: CompareStatus, over: Partial<CompareRow> = {}): CompareRow {
  const covered = status !== "persisting" && status !== "changed";
  const seen =
    status === "gone" || status === "not_re_surveyed"
      ? [compareKeys[0]]
      : status === "new" || status === "first_observed"
        ? [compareKeys[1]]
        : [compareKeys[0], compareKeys[1]];
  return {
    bssid: mapBssid(9000 + i),
    essid: `Net ${i}`,
    hidden: false,
    channel: 6,
    band: "2.4",
    security_class: status === "changed" ? "open" : "wpa2",
    best_power: -61,
    vendor: "Example Vendor",
    status,
    randomized: false,
    is_self: false,
    seen_in: [...seen],
    seen_count: seen.length,
    varies: status === "changed" ? ["security"] : [],
    not_comparable:
      i === 2
        ? [{ field: "mobile", reason: "airodump", session_key: compareKeys[0] }]
        : [],
    security_from: status === "changed" ? "wpa2" : null,
    security_to: status === "changed" ? "open" : null,
    security_direction: status === "changed" ? "downgrade" : null,
    gone_evidence: [],
    new_evidence: [],
    coverage: covered
      ? {
          reason: status === "not_re_surveyed" ? "no_position" : "covered",
          radius_m: 150,
          tested_at: { session_key: compareKeys[0], est_method: "strongest_interp", err_m: 16 },
          // Only some drives carry a verdict: the third has none (D-475).
          by_session:
            status === "gone"
              ? { [compareKeys[1]]: "covered" }
              : status === "not_re_surveyed"
                ? { [compareKeys[1]]: "track_gap" }
                : { [compareKeys[0]]: "covered" },
        }
      : null,
    observation: {
      session_key: compareKeys[0],
      est_lat: 42.36,
      est_lon: -78.01,
      est_method: "strongest_interp",
      err_m: 16,
      err_basis: { state: "value", value: "interpolation", reason: null },
      crosscheck_reason: null,
      radius_source_m: null,
      collector_kind: "airodump",
      pmf: { state: "value", value: "capable", reason: null },
      mobile: { state: "na", value: null, reason: "airodump" },
      span_m: { state: "na", value: null, reason: "airodump" },
    },
    ...over,
  };
}

/** An explained persisting row: mobile n/a on drive A, Kismet SAE-only on drive B (D-656). */
export function compareExplainedRowSample(): CompareRow {
  return compareRowOf(30, "persisting", {
    not_comparable: [
      { field: "mobile", reason: "airodump", session_key: compareKeys[0] },
      {
        field: "security_class",
        reason: "kismet_sae_only",
        session_key: compareKeys[1],
        from_class: "wpa3_transition",
        to_class: "wpa3",
      },
    ],
  });
}

export function compareHeadlineSample(explainedCount = 21): CompareHeadline {
  const of1 = "non-randomized networks in the baseline";
  const of2 = "non-randomized networks seen only in comparison drives";
  return {
    persisting: { count: 1476, of: 2087, of_label: of1 },
    changed: { count: 141, of: 2087, of_label: of1, downgrades: 60 },
    gone: { count: 218, of: 2087, of_label: of1 },
    not_re_surveyed: { count: 23, of: 2087, of_label: of1 },
    new: { count: 106, of: 211, of_label: of2 },
    first_observed: { count: 11, of: 211, of_label: of2 },
    union: { count: 2298, of_label: "non-randomized networks across the selected drives" },
    randomized: {
      count: 1521,
      of: 3496,
      of_label: "distinct networks across the selected drives",
      by_session: { [compareKeys[0]]: 900, [compareKeys[1]]: 800 },
    },
    security_explained: {
      count: explainedCount,
      of: 2087,
      of_label: of1,
      by_category: {
        airodump_no_beacon: 10,
        kismet_no_beacon: 0,
        kismet_sae_only: 9,
        kismet_owe: 2,
        kismet_group_cipher_only: 0,
      },
    },
    self_excluded: false,
  };
}

/** A 3-drive page: one row per status, one randomized row, all five comparability kinds. */
export function comparePageSample(overrides: Partial<ComparePage> = {}): ComparePage {
  const rows = COMPARE_STATUSES.map((s, i) => compareRowOf(i, s));
  rows.push(compareRowOf(COMPARE_STATUSES.length, "persisting", { randomized: true, essid: null, hidden: true }));
  return {
    rows,
    total: rows.length,
    limit: 50,
    offset: 0,
    headline: compareHeadlineSample(),
    comparability: [
      { kind: "coverage_radius", session_keys: [], detail: "radius 150 m", fields: [] },
      { kind: "band_differs", session_keys: [compareKeys[1]], detail: "band", fields: [] },
      { kind: "no_track", session_keys: [compareKeys[2]], detail: "no track", fields: [] },
      { kind: "setup_differs", session_keys: [compareKeys[1]], detail: "setup", fields: [] },
      { kind: "collector_differs", session_keys: [compareKeys[1]], detail: "collector", fields: ["mobile", "kismet_type"] },
      { kind: "tz_default", session_keys: [compareKeys[2]], detail: "tz", fields: [] },
    ],
    coverage_radius_m: 150,
    radius_is_default: true,
    sessions: compareSessions.map((s) => ({ ...s })),
    ...overrides,
  };
}

function compareApOf(
  i: number,
  status: CompareStatus,
  coordinates: [number, number],
  over: Partial<CompareMapApProperties> = {},
): CompareMapApFeature {
  const row = compareRowOf(i, status);
  return {
    type: "Feature",
    properties: {
      kind: "ap",
      bssid: row.bssid,
      essid: row.essid,
      hidden: false,
      security_class: row.security_class,
      band: row.band,
      vendor: row.vendor,
      randomized: false,
      is_self: false,
      session_key: compareKeys[0],
      est_method: "strongest_sighting",
      err_m: null,
      err_basis: { state: "na", value: null, reason: "airodump" },
      crosscheck_reason: null,
      radius_source_m: null,
      status,
      seen_in: row.seen_in,
      best_power: row.best_power,
      coverage: row.coverage,
      security_from: row.security_from,
      security_to: row.security_to,
      security_direction: row.security_direction,
      varies: row.varies,
      not_comparable: row.not_comparable,
      ...over,
    },
    geometry: { type: "Point", coordinates },
  };
}

/**
 * `compareMapSample()` plus one native AP (plan 26-07, XCK-03): `native_peak`, `err_m` 1,
 * basis `tested`, radius source 0.08 m, persisting, inside the sample's coordinate box.
 * For the compare adapter test here and the compare popup pin.
 */
export function compareMapNativeSample(): CompareMap {
  const base = compareMapSample();
  const native = compareApOf(11, "persisting", [-78.035, 42.385], {
    est_method: "native_peak",
    err_m: 1,
    err_basis: { state: "value", value: "tested", reason: null },
    crosscheck_reason: null,
    radius_source_m: 0.08,
  });
  const firstTrack = base.features.findIndex((f) => f.properties.kind === "track");
  const features = [...base.features];
  features.splice(firstTrack, 0, native);
  return { ...base, features };
}

/** Track endpoints of the comparison map fixture, [lon, lat], one pair per line. */
export const COMPARE_TRACK_A_START: [number, number] = [-78.0, 42.35];
export const COMPARE_TRACK_A_END: [number, number] = [-78.06, 42.41];
export const COMPARE_TRACK_B_START: [number, number] = [-78.01, 42.355];
export const COMPARE_TRACK_B_END: [number, number] = [-78.05, 42.4];

/**
 * A comparison map: two stacks at an identical coordinate (one gone+new, one gone+new+changed),
 * one persisting-only stack, a not re-surveyed point, a first observed point, an interpolated
 * point with an error radius, and the third drive's track null. Coordinates carry at most 5
 * decimals.
 */
export function compareMapSample(): CompareMap {
  const stackA: [number, number] = [-78.01, 42.36];
  const stackB: [number, number] = [-78.02, 42.37];
  const keys = [...compareKeys];
  return {
    type: "FeatureCollection",
    features: [
      compareApOf(1, "gone", stackA),
      compareApOf(2, "new", stackA, { session_key: compareKeys[1] }),
      compareApOf(3, "gone", stackB),
      compareApOf(4, "new", stackB, { session_key: compareKeys[1] }),
      compareApOf(5, "changed", stackB),
      compareApOf(6, "persisting", [-78.03, 42.38]),
      compareApOf(7, "persisting", [-78.03, 42.38]),
      compareApOf(8, "not_re_surveyed", [-78.04, 42.39]),
      compareApOf(9, "first_observed", [-78.05, 42.4], { session_key: compareKeys[1] }),
      compareApOf(10, "gone", [-78.06, 42.41], {
        est_method: "strongest_interp",
        err_m: 16,
        err_basis: { state: "value", value: "interpolation", reason: null },
      }),
      {
        type: "Feature",
        properties: { kind: "track", session_key: compareKeys[0], segments: 1 },
        geometry: {
          type: "MultiLineString",
          coordinates: [[COMPARE_TRACK_A_START, COMPARE_TRACK_A_END]],
        },
      },
      {
        type: "Feature",
        properties: { kind: "track", session_key: compareKeys[1], segments: 1 },
        geometry: {
          type: "MultiLineString",
          coordinates: [[COMPARE_TRACK_B_START, COMPARE_TRACK_B_END]],
        },
      },
      {
        type: "Feature",
        properties: { kind: "track", session_key: compareKeys[2], segments: 0 },
        geometry: null,
      },
    ],
    omitted: Object.fromEntries(
      keys.map((k, i) => [
        k,
        { ambiguous: i, unpositioned: 12 - 4 * i, placeholder: 0, unlocated_sightings: 3 * i },
      ]),
    ),
    ambiguous_placed_elsewhere: Object.fromEntries(keys.map((k, i) => [k, i === 1 ? 6 : 0])),
    headline: compareHeadlineSample(),
    comparability: [{ kind: "coverage_radius", session_keys: [], detail: "radius 150 m", fields: [] }],
    coverage_radius_m: 150,
    radius_is_default: true,
    sessions: compareSessions.map((s) => ({ ...s })),
  };
}

/** The 422 body naming a deleted drive (D-457); `label` may be hostile. */
export function compareDeletedRefusalBody(label: string): ApiRefusal {
  return {
    error: "A session in this scope was deleted.",
    tier: 0,
    operand: "scope.sessions",
    deleted: { session_key: compareKeys[1], label, deleted_utc: "2026-10-01T12:00:00Z" },
  };
}

/** The 404 body for an unknown drive; names the operand index, never the URL text (D-457). */
export function compareNotFoundBody(index: number): ApiRefusal {
  return {
    error: "No such session.",
    tier: 0,
    operand: `scope.sessions[${index}]`,
  };
}
