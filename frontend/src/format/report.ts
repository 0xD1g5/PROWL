/**
 * Every word the report views (`/app/reports`) and the exported file show, as a named
 * constant or a pure builder.
 *
 * Source: 10.2-UI-SPEC.md § Copywriting Contract and § Every State, row for row. The copy
 * is exact and a paraphrase is a defect, so a component imports a string from here and
 * never writes one, and the exporter's Python copy is pinned to this file by the golden
 * (D-289).
 *
 * FIGURES ARE FORMATTED, NEVER DERIVED (D-280). Every number here arrives from the
 * server's run model and goes through `count()`, `percent()`, `duration()`, `miles()` or
 * `localDateTime()` only: no builder divides, subtracts or sums. A delta is the server's
 * signed `change`; a count reads `N of D` with D named, so a figure never stands without
 * what it is a part of (D-281, RESEARCH Pitfall 7: a scope of several sessions says
 * `network observations across {k} sessions`, never `networks`).
 *
 * Labels are looked up by the SERVER's keys, in `Map`s and through `Object.hasOwn`
 * (T-10.2-15): a key the maps do not know, including `__proto__`, `constructor` and
 * `toString`, renders as itself, as text.
 *
 * Untrusted names (session names, saved-query names, report names) are interpolated only
 * inside fixed straight double quotes where the contract says so (R-10.2-12) and are
 * returned as plain strings: the caller renders them as React text, so nothing here
 * escapes and nothing here may be injected as markup (T-10.2-16).
 */

import type {
  IntegritySummary,
  ReportAsOf,
  ReportDelta,
  ReportScope,
  ReportScopeOut,
  ReportSectionOut,
  ReportSide,
  SessionCard,
} from "../api/types.ts";
import { pqcLabel } from "../table/pqcVocabulary.ts";
import { QUERY_COLUMN_LABELS } from "../table/queryColumns.tsx";
import { escapeCapture } from "./captureText.ts";
import { notCapturedText } from "./notCaptured.ts";
import {
  GAPS_NO_ROUTE_TITLE,
  META_OFFSET_UNUSABLE,
  META_WITHOUT_START,
  NA,
  ALERTS_AIRODUMP_REASON,
  ALERTS_NO_TABLE_REASON,
  ALERTS_PRE_V3_REASON,
  RESTARTS_NA_TITLE,
  alertList,
  alertSummaryValue,
  remainderByType,
  remainderTitle,
} from "./collector.ts";
import {
  CROSSCHECK_FLOOR_M,
  CROSSCHECK_OUTLIER_M,
  CROSSCHECK_SPEED_FLOOR_MS,
  CROSSCHECK_WINDOW_S,
  RADIUS_UNKNOWN_REASON,
  UNTESTED_TAG,
} from "./crossCheck.ts";
import { count, percent } from "./count.ts";
import { duration } from "./duration.ts";
export { disclosureLine } from "./query.ts";
import { localDateTime } from "./localDateTime.ts";
import { miles, rawMetres } from "./miles.ts";
import { placeholderReason } from "./placeholder.ts";

// --- Nav, headings, row cap ---

export const REPORTS_NAV_LABEL = "Reports";

/** D-286: a query section shows at most this many rows and says so. */
export const REPORT_ROW_CAP = 5000;

// --- Figures ---

/** `{n} of {d}`, both through `count()`. */
export const ofText = (n: number, d: number): string => `${count(n)} of ${count(d)}`;

// --- As-of and scope ---

/** `{name} · {local date time}`, or `{name}` alone when the session has no start (D-09). */
export function asOfText(a: Pick<ReportAsOf, "name" | "local_start">): string {
  // The name is capture text: escaped once here (D-368, D-372), rendered as plain text.
  const name = escapeCapture(a.name);
  if (a.local_start === null) return name;
  try {
    return `${name} · ${localDateTime(a.local_start)}`;
  } catch {
    // A malformed start is not a date; the name is still true.
    return name;
  }
}

/** `As of {as-of}` for one session, `As of {k} sessions: {as-of}; {as-of}` for several. */
export function asOfLine(sessions: readonly ReportAsOf[]): string | null {
  if (sessions.length === 0) return null;
  if (sessions.length === 1) return `As of ${asOfText(sessions[0])}`;
  return `As of ${count(sessions.length)} sessions: ${sessions.map(asOfText).join("; ")}`;
}

/** `1 session` / `{k} sessions`. */
const sessionsNoun = (k: number): string => (k === 1 ? "1 session" : `${count(k)} sessions`);

/**
 * The scope's description (run header, side headings). A date range names its two dates
 * and how many sessions fell inside; the dates are as the server resolved them.
 */
export function scopeDescription(scope: ReportScopeOut): string {
  const k = scope.sessions.length;
  if (scope.kind === "dates") {
    const head = `Sessions starting ${scope.from ?? ""} to ${scope.to ?? ""}`;
    return k === 0 ? `${head} (no sessions)` : `${head} (${sessionsNoun(k)})`;
  }
  if (k === 0) return "No sessions";
  if (k === 1) return asOfText(scope.sessions[0]);
  return `${count(k)} sessions: ${scope.sessions.map(asOfText).join("; ")}`;
}

/** The sessions a date range cannot place, named; null when there are none. */
export function undatableDisclosure(undatable: readonly ReportAsOf[]): string | null {
  if (undatable.length === 0) return null;
  const names = undatable.map((u) => escapeCapture(u.name)).join(", ");
  const lead =
    undatable.length === 1
      ? "1 session has no recorded start date"
      : `${count(undatable.length)} sessions have no recorded start date`;
  return `${lead} and cannot be placed in a date range: ${names}.`;
}

// --- Query sections ---

/** Body muted, under a several-session readout. */
export const MULTI_SESSION_NOTE =
  "A network seen in more than one session is counted once for each session.";

/**
 * The readout line: `{N} of {D} networks in {name} match this query` for one session,
 * `{N} of {D} network observations across {k} sessions match this query` for several.
 * `1` takes the singular verb.
 */
export function queryReadout(n: number, d: number, sessions: readonly ReportAsOf[]): string {
  const verb = n === 1 ? "matches" : "match";
  const figure = ofText(n, d);
  if (sessions.length === 1) return `${figure} networks in ${escapeCapture(sessions[0].name)} ${verb} this query`;
  return `${figure} network observations across ${count(sessions.length)} sessions ${verb} this query`;
}

export const NO_SESSIONS_SENTENCE = "No sessions in scope for this section.";

/**
 * The arm sentence of a query side, or null for `ok` and `refused` (those render a
 * table and the refusal block). The denominator of the no-match arm is the served
 * `scope_total`.
 */
export function queryArmText(side: ReportSide, savedName: string): string | null {
  const k = side.as_of.length;
  switch (side.status) {
    case "no_sessions":
      return side.outside_scope
        ? `${NO_SESSIONS_SENTENCE} The saved query "${savedName}" names only sessions outside this run's scope.`
        : NO_SESSIONS_SENTENCE;
    case "empty_scope":
      return k === 1
        ? `There are no networks in ${escapeCapture(side.as_of[0].name)}.`
        : `There are no networks in these ${count(k)} sessions.`;
    case "no_match": {
      const d = count(side.query?.scope_total ?? 0);
      return k === 1
        ? `No networks in ${escapeCapture(side.as_of[0].name)} match "${savedName}" (0 of ${d}).`
        : `No network observations across ${count(k)} sessions match "${savedName}" (0 of ${d}).`;
    }
    default:
      return null;
  }
}

/** The row-cap line (D-286); the export renders the same one. */
export const capLine = (total: number): string =>
  `Showing ${count(REPORT_ROW_CAP)} of ${count(total)}; export the query as CSV for all rows.`;

export const QUERY_ASKED = "Query asked";
/** The visually hidden h3 of a text section (its body is the section): `Text section 3`. */
export const textSectionName = (n: number): string => `Text section ${count(n)}`;
export const SAVED_QUERY_NOT_FOUND = "Saved query not found";
export const PQC_HEADING = "PQC posture";
export const SUMMARY_HEADING = "Session summary";
export const CROSS_SESSION_HEADING = "Cross-session comparison";
/** The compare_to note for the cross-session section (D-501). */
export const SCOPE_ONLY_NOTE =
  "Compares the drives in this report's scope; the compare-to scope doesn't apply here.";

/**
 * A section's heading: a query section's own heading, else the saved query's name; the
 * fixed headings for PQC and summary; null for text (its body is the section).
 */
export function sectionHeading(
  s: Pick<ReportSectionOut, "type" | "heading" | "saved_query">,
): string | null {
  switch (s.type) {
    case "query":
      if (s.heading !== null && s.heading !== "") return s.heading;
      return s.saved_query === null ? SAVED_QUERY_NOT_FOUND : s.saved_query.name;
    case "pqc":
      return PQC_HEADING;
    case "summary":
      return SUMMARY_HEADING;
    case "compare":
      return CROSS_SESSION_HEADING;
    default:
      return null;
  }
}

// --- The saved sort ---

type SortKind = "power" | "numeric" | "time" | "text" | "pmfOrder" | "mobileOrder";

/** Sort key to the kind that picks the direction phrases. Keys not listed are text. */
const SORT_KIND: ReadonlyMap<string, SortKind> = new Map([
  ["best_power", "power"],
  ["channel", "numeric"],
  ["pqc_bits", "numeric"],
  ["pqc_nist", "numeric"],
  ["span_m", "numeric"],
  ["first_seen", "time"],
  ["last_seen", "time"],
  ["pmf", "pmfOrder"],
  ["mobile", "mobileOrder"],
]);

const DIRECTION_PHRASE: Readonly<Record<SortKind, { desc: string; asc: string }>> = {
  power: { desc: "strongest first", asc: "weakest first" },
  numeric: { desc: "highest first", asc: "lowest first" },
  time: { desc: "newest first", asc: "oldest first" },
  // Ascending text is the alphabet read forwards.
  text: { desc: "Z to A", asc: "A to Z" },
  // Ordinal keys (queries.PMF_RANKS / MOBILE_RANKS): ascending PMF is Required, Capable,
  // Not offered, malformed; ascending Mobile is Yes before No. Unknown sorts last either way.
  pmfOrder: { desc: "required last", asc: "required first" },
  mobileOrder: { desc: "not mobile first", asc: "mobile first" },
};

/**
 * `Sorted by {column label}, {direction phrase}, as saved.` The label is the query
 * table's own header for the server's sort key; an unknown key renders as itself and
 * reads as text.
 */
export function sortSentence(sort: string, dir: "asc" | "desc"): string {
  const label = QUERY_COLUMN_LABELS.get(sort) ?? sort;
  const phrase = DIRECTION_PHRASE[SORT_KIND.get(sort) ?? "text"][dir];
  return `Sorted by ${label}, ${phrase}, as saved.`;
}

// --- The scope in a URL ---

/** The scope as the JSON text carried in the `scope` / `compare_to` parameter. */
export function encodeScope(scope: ReportScope): string {
  return scope.kind === "sessions"
    ? JSON.stringify({ kind: "sessions", sessions: scope.sessions })
    : JSON.stringify({ kind: "dates", from: scope.from, to: scope.to });
}

const hasExactKeys = (o: object, keys: readonly string[]): boolean => {
  const own = Object.keys(o);
  return own.length === keys.length && keys.every((k) => Object.hasOwn(o, k));
};

/**
 * Parse a scope out of a (hand-editable) URL parameter. Never throws and never trusts:
 * the kind and the exact key set are checked with own-property tests and a clean object
 * is rebuilt. The server is the validator (one validator, R-10.1-5); this only declines
 * to hand the picker something that is not a scope.
 */
export function decodeScope(text: string): ReportScope | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return null;
  }
  if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) return null;
  const o = parsed as Record<string, unknown>;
  if (!Object.hasOwn(o, "kind")) return null;
  if (o.kind === "sessions") {
    if (!hasExactKeys(o, ["kind", "sessions"])) return null;
    const sessions = o.sessions;
    if (!Array.isArray(sessions) || !sessions.every((s) => typeof s === "string")) return null;
    return { kind: "sessions", sessions: [...(sessions as string[])] };
  }
  if (o.kind === "dates") {
    if (!hasExactKeys(o, ["kind", "from", "to"])) return null;
    if (typeof o.from !== "string" || typeof o.to !== "string") return null;
    return { kind: "dates", from: o.from, to: o.to };
  }
  return null;
}

// --- Summary rows (UI-SPEC § 6) ---

/** The dimmed unknown marker. Never shown without a reason beside it (D-09, A-10.2-9). */
export const UNKNOWN_GLYPH = "—";
/** Shown in place of a figure for a session that has no GPS track (D-12): never `0%`. */
export const NO_GPS_TRACK = "⊘ no GPS track";
export const NO_META_REASON = "no .meta in this session folder";
export const NO_DISTANCE_REASON = "no distance was computed for this session";

/** One row of the summary table. `reason` is a visible field, not only a title. */
export interface SummaryRow {
  key: string;
  label: string;
  value: string;
  reason: string | null;
  title: string | null;
  mono: boolean;
}

/** The row headers, by the server's figure key; delta rows reuse the same labels. */
export const SUMMARY_ROW_LABELS: ReadonlyMap<string, string> = new Map([
  ["local_start", "Local start"],
  ["duration_s", "Duration"],
  ["distance_driven_m", "Distance"],
  ["aps", "Access points"],
  ["aps_5ghz", "5 GHz access points"],
  ["clients", "Clients"],
  ["gps_fixes", "GPS fixes"],
  ["gps_gaps", "GPS gaps"],
  ["airodump_restarts", "Restarts"],
  ["kismet_alerts", "Kismet alerts"],
  ["sightings_located", "Sightings located"],
  ["logged_packets_located", "Logged packets located"],
  ["kismet_remainder", "Not ingested"],
  ["integrity", "Integrity"],
  ["integrity_verified", "Integrity"],
]);

/** D-576: Kismet records no restarts, so the row is n/a with this reason (twin of the card's). */
export const RESTARTS_NA_REASON: string = RESTARTS_NA_TITLE;
/** D-576: a Kismet session with no ingested GPS route has no fix or gap counts. */
export const NO_ROUTE_REASON: string = GAPS_NO_ROUTE_TITLE;
/** XCK-03: the tag after a native radius whose fix was not tested itself (twin: report_copy). */
export const NATIVE_UNTESTED_TAG: string = UNTESTED_TAG;
/** XCK-03: the radius slot's reason before the cross-check has run (twin: report_copy). */
export const NATIVE_RADIUS_UNKNOWN: string = RADIUS_UNKNOWN_REASON;
export {
  CROSSCHECK_FLOOR_M,
  CROSSCHECK_OUTLIER_M,
  CROSSCHECK_WINDOW_S,
  CROSSCHECK_SPEED_FLOOR_MS,
};
/** NAT-05 / D-617: the Kismet alerts row on an airodump session (twin of the card's title). */
export const ALERTS_NA_REASON: string = ALERTS_AIRODUMP_REASON;
/** D-614: the Kismet alerts row on a pre-v3 Kismet session. */
export const ALERTS_PRE_V3: string = ALERTS_PRE_V3_REASON;
/** The Kismet alerts row on a capture with no alerts table. */
export const ALERTS_NO_TABLE: string = ALERTS_NO_TABLE_REASON;

const summaryLabel = (key: string): string => SUMMARY_ROW_LABELS.get(key) ?? key;

/**
 * The four IntegrityBadge text arms as plain text (`✓ 7/7 verified`, `✕ 6/7 verified`,
 * `! 7/7 verified · 1 not listed`, `no manifest`). `IntegrityBadge.tsx` is the component
 * and this its text twin for the file; a test renders the badge and compares the two so
 * they cannot drift. The order of evaluation is the badge's: no manifest first (D-20).
 */
export function integrityText(integrity: IntegritySummary): string {
  const { verified, verifiable, by_integrity } = integrity;
  const noManifestRows = Object.hasOwn(by_integrity, "no_manifest") ? by_integrity.no_manifest : 0;
  if (noManifestRows > 0 || verifiable === 0) return "no manifest";
  const ratio = `${count(verified)}/${count(verifiable)}`;
  const label = (key: string) => key.replace(/_/g, " ");
  const others = Object.entries(by_integrity).filter(([k, n]) => k !== "verified" && n > 0);
  const clause = (states: [string, number][]) =>
    states.map(([k, n]) => ` · ${count(n)} ${label(k)}`).join("");
  if (verified < verifiable) {
    return `✕ ${ratio} verified${clause(others.filter(([k]) => k !== "mismatch"))}`;
  }
  if (others.length > 0) return `! ${ratio} verified${clause(others)}`;
  return `✓ ${ratio} verified`;
}

/** The `% located` title: the served tier split, each through `percent()`. */
const tierSplitTitle = (p: SessionCard["positioning"]): string =>
  `${percent(p.pct_track)} track, ${percent(p.pct_interp)} interpolated, ${percent(p.pct_native)} native, ${percent(p.pct_none)} unlocated`;

/**
 * The Kismet remainder row's value: "939 devices not ingested (752 Bridged, 187 Device)".
 * Each type once with its total (BE-WR-04); the title lists every stored reason.
 */
function remainderValue(k: NonNullable<SessionCard["kismet"]>): string {
  const noun = k.remainder_total === 1 ? "device" : "devices";
  const head = `${count(k.remainder_total)} ${noun} not ingested`;
  if (k.remainder.length === 0) return head;
  const parts = remainderByType(k.remainder).map(
    (r) => `${count(r.devices)} ${escapeCapture(r.label)}`,
  );
  return `${head} (${parts.join(", ")})`;
}

/**
 * The summary table's rows in the fixed § 6 order. Served figures only: a count is
 * `count()`, a duration `duration()`, a distance `miles()` with the raw metres as title.
 * An unknown value is the dash with its reason, a trackless session says `⊘ no GPS track`.
 */
export function summaryRows(card: SessionCard): SummaryRow[] {
  const row = (
    key: string,
    value: string,
    over: Partial<Pick<SummaryRow, "reason" | "title" | "mono">> = {},
  ): SummaryRow => ({
    key,
    label: summaryLabel(key),
    value,
    reason: over.reason ?? null,
    title: over.title ?? null,
    mono: over.mono ?? true,
  });
  const unknown = (key: string, reason: string) =>
    row(key, UNKNOWN_GLYPH, { reason, mono: false });
  const noTrack = (key: string) => row(key, NO_GPS_TRACK, { mono: false });

  let start: SummaryRow;
  if (card.local_start === null) {
    // NB-01: the card's reason, as its local start title gives it (collector.ts).
    const reason =
      card.local_start_reason === "meta_without_start"
        ? META_WITHOUT_START
        : card.local_start_reason === "meta_offset_unusable"
          ? META_OFFSET_UNUSABLE
          : NO_META_REASON;
    start = unknown("local_start", reason);
  }
  else {
    try {
      start = row("local_start", localDateTime(card.local_start));
    } catch {
      start = unknown("local_start", "the recorded start time could not be read");
    }
  }
  const p = card.positioning;
  const kismet = card.collector_kind === "kismet";
  const naRow = (key: string, reason: string) =>
    row(key, NA, { reason, mono: false });
  // D-576: Kismet has no restarts, and its fix and gap counts need an ingested route.
  const fixes = kismet
    ? card.has_track
      ? row("gps_fixes", count(card.gps_fixes))
      : naRow("gps_fixes", NO_ROUTE_REASON)
    : card.has_track
      ? row("gps_fixes", count(card.gps_fixes))
      : noTrack("gps_fixes");
  const gaps = kismet
    ? !card.has_track
      ? naRow("gps_gaps", NO_ROUTE_REASON)
      : card.gps_gaps === null
        ? unknown("gps_gaps", NO_META_REASON)
        : row("gps_gaps", count(card.gps_gaps))
    : !card.has_track
      ? noTrack("gps_gaps")
      : card.gps_gaps === null
        ? unknown("gps_gaps", NO_META_REASON)
        : row("gps_gaps", count(card.gps_gaps));
  const restarts = kismet
    ? naRow("airodump_restarts", RESTARTS_NA_REASON)
    : card.airodump_restarts === null
      ? unknown("airodump_restarts", NO_META_REASON)
      : row("airodump_restarts", count(card.airodump_restarts));
  // NAT-05: the report has no hover, so the alert list is the row's visible reason.
  const ka = card.kismet_alerts;
  const alertsRow =
    ka.state === "na"
      ? naRow("kismet_alerts", ALERTS_NA_REASON)
      : ka.state === "unknown"
        ? unknown(
            "kismet_alerts",
            ka.reason === "no_alerts_table" ? ALERTS_NO_TABLE : ALERTS_PRE_V3,
          )
        : row("kismet_alerts", alertSummaryValue(ka), {
            reason: ka.items === null || ka.items.length === 0 ? null : alertList(ka.items),
          });
  const locatedValue = `${ofText(p.located, p.sightings)} (${percent(p.percent_located)})`;
  // Native placement needs no route (Pitfall 4), so the Kismet row shows with or without one.
  const located = kismet
    ? row("logged_packets_located", locatedValue, { title: tierSplitTitle(p) })
    : card.has_track
      ? row("sightings_located", locatedValue, { title: tierSplitTitle(p) })
      : noTrack("sightings_located");
  const remainder: SummaryRow[] =
    kismet && card.kismet !== null
      ? [
          row("kismet_remainder", remainderValue(card.kismet), {
            title: card.kismet.remainder.length === 0 ? null : remainderTitle(card.kismet),
            mono: false,
          }),
        ]
      : [];
  return [
    start,
    card.duration_s === null
      ? unknown("duration_s", NO_META_REASON)
      : row("duration_s", duration(card.duration_s)),
    card.distance_driven_m === null
      ? unknown("distance_driven_m", NO_DISTANCE_REASON)
      : row("distance_driven_m", miles(card.distance_driven_m), {
          title: rawMetres(card.distance_driven_m),
        }),
    row("aps", count(card.aps), { reason: placeholderReason(card.placeholder_aps) }),
    row("aps_5ghz", count(card.aps_5ghz)),
    row("clients", count(card.clients)),
    fixes,
    // CR-01 (D-281): gaps are counted over the track's fixes, so with no track the served
    // 0 is not a measured zero.
    gaps,
    restarts,
    alertsRow,
    located,
    ...remainder,
    row("integrity", integrityText(card.integrity), { mono: false }),
  ];
}

// --- Deltas (UI-SPEC § 7; D-279, D-280, R-10.2-16, R-10.2-18) ---

export const COLUMN_FIGURE = "Figure";
export const COLUMN_SCOPE_A = "Scope A";
export const COLUMN_SCOPE_B = "Scope B";
export const COLUMN_CHANGE = "Change (B − A)";
export const NOT_A_COUNT = "not a count";
export const NOT_A_COUNT_TITLE =
  "Changes are computed for counts only. Percentages and measurements are shown side by side.";
export const EMPTY_SCOPE_DELTA = "No networks in scope";
export const EMPTY_SCOPE_CHANGE = "not computed";
export const EMPTY_SCOPE_CHANGE_TITLE =
  "A change is not computed when either scope holds no networks.";
export const UNKNOWN_CHANGE_TITLE = "A change is not computed when either figure is unknown.";
/** A side whose collector cannot capture the figure reads n/a (its sentence is notCapturedText). */
export const NA_CHANGE_TITLE =
  "A change is not computed when either scope has no value to compare for it (n/a).";
export const MULTI_SESSION_DELTA_NOTE =
  "Changes are shown only when each scope holds exactly one session. Each session's figures are listed below.";
export const MATCHING_LABEL = "Matching networks";

/** `! Scope {X} was classified from airodump's CSV summary only and scope {Y} ...` */
export const parseStateNote = (csvSide: string, ieSide: string): string =>
  `! Scope ${csvSide} was classified from airodump's CSV summary only and scope ${ieSide} ` +
  "from parsed beacon frames, so some bucket counts can differ for that reason alone.";

/** Card 5's cause labels, keyed by the server's vocabulary (matches `brokenCard`'s rows). */
export const BROKEN_CAUSE_LABELS: ReadonlyMap<string, string> = new Map([
  ["open", "Open: no encryption"],
  ["wep", "WEP"],
  ["tkip_only", "TKIP only"],
  ["wpa_no_cipher", "WPA with no cipher advertised (worst case)"],
]);

/**
 * A delta row's label by the server's key: summary keys, `matching`, `bucket.<b>` through
 * the 07.4 bucket label, `broken.<c>` through the card-5 cause label. An unknown key
 * renders as itself.
 */
export function deltaLabel(key: string): string {
  if (key === "matching") return MATCHING_LABEL;
  if (key.startsWith("bucket.")) return pqcLabel(key.slice("bucket.".length));
  if (key.startsWith("broken.")) {
    const cause = key.slice("broken.".length);
    return BROKEN_CAUSE_LABELS.get(cause) ?? cause;
  }
  return summaryLabel(key);
}

/**
 * The server's signed change as text: `+3`, `−3` (U+2212), `0`; no change is served for
 * the three reasons, which read `not a count`, `not computed` and the unknown dash.
 */
export function formatDelta(
  change: number | null,
  reason: ReportDelta["reason"] = null,
): string {
  if (change === null) {
    if (reason === "not_a_count") return NOT_A_COUNT;
    if (reason === "empty_scope") return EMPTY_SCOPE_CHANGE;
    if (reason === "na") return NA;
    return UNKNOWN_GLYPH;
  }
  if (change > 0) return `+${count(change)}`;
  if (change < 0) return `−${count(Math.abs(change))}`;
  return "0";
}

/** The change read aloud: `minus 3`, `plus 3`, `no change`. */
export function deltaSpoken(change: number | null): string {
  if (change === null) return "not computed";
  if (change > 0) return `plus ${count(change)}`;
  if (change < 0) return `minus ${count(Math.abs(change))}`;
  return "no change";
}

/** One row of the deltas table, every cell already text. */
export interface DeltaRow {
  key: string;
  label: string;
  a: string;
  b: string;
  change: string;
  spoken: string;
  notCount: boolean;
  reason: ReportDelta["reason"];
  changeTitle: string | null;
}

/** Non-count figures: shown side by side through their own formatter, never subtracted. */
const MEASURE_FORMAT: ReadonlyMap<string, (n: number) => string> = new Map([
  ["duration_s", duration],
  ["distance_driven_m", miles],
]);

const CHANGE_TITLE: ReadonlyMap<string, string> = new Map([
  ["not_a_count", NOT_A_COUNT_TITLE],
  ["empty_scope", EMPTY_SCOPE_CHANGE_TITLE],
  ["unknown", UNKNOWN_CHANGE_TITLE],
  ["na", NA_CHANGE_TITLE],
]);

/**
 * The served deltas in served order. The zero-denominator rule is the served
 * `reason: empty_scope`, never an inspection of the figures: the zero side is the one
 * whose denominator (its `of`, or its value where it has none) is 0, and it reads
 * `No networks in scope` rather than `0 of 0`; the change cell reads `not computed`.
 */
export function deltaRows(section: Pick<ReportSectionOut, "deltas">): DeltaRow[] {
  return (section.deltas ?? []).map((d) => {
    const measure = MEASURE_FORMAT.get(d.key);
    const empty = d.reason === "empty_scope";
    const cell = (
      value: number | null,
      of: number | null,
      na: ReportDelta["a_na"],
    ): string => {
      // A Kismet side with no ingested route: the summary row's reason, in the same shape.
      if (na === "no_route") return `${NA} (${NO_ROUTE_REASON})`;
      if (na) return notCapturedText(na);
      if (value === null) return UNKNOWN_GLYPH;
      if (empty && (of ?? value) === 0) return EMPTY_SCOPE_DELTA;
      if (measure !== undefined) return measure(value);
      return of === null ? count(value) : ofText(value, of);
    };
    return {
      key: d.key,
      label: deltaLabel(d.key),
      a: cell(d.a, d.a_of, d.a_na),
      b: cell(d.b, d.b_of, d.b_na),
      change: empty ? EMPTY_SCOPE_CHANGE : formatDelta(d.change, d.reason),
      spoken: empty ? EMPTY_SCOPE_CHANGE : deltaSpoken(d.change),
      notCount: d.reason === "not_a_count",
      reason: d.reason,
      changeTitle: d.reason === null ? null : (CHANGE_TITLE.get(d.reason) ?? null),
    };
  });
}

// --- Export, redaction, provenance ---

export const REDACTION_LINE =
  "Probed SSIDs: redacted (no section in this report includes probes).";
export const EXPORT_NOTE =
  "Export HTML saves a self-contained file of the last run. It has no scripts and loads nothing from the network.";
/** D-284 verbatim; the exporter places it directly after the Generated line (R-10.2-19). */
export const SNAPSHOT_STATEMENT =
  "This file is a snapshot of a report computed at the time above; re-run the report in PROWL for current figures.";
export const SECTION_NOT_COMPUTED = "✕ Section not computed";
export const AMBIGUOUS_SENTENCE =
  "A network in this result has an ambiguous error radius, so this section cannot be computed. The other sections are not affected.";
export const ZERO_AP_HEADING = "This session holds no access points";
export const REPORT_ZERO_AP_BODY =
  "Nothing was captured in this session, so there is no posture to show.";
export const EXPORT_HTML = "Export HTML";
export const EXPORTING = "Exporting…";
export const exportDone = (name: string, filename: string): string =>
  `Exported "${name}" to ${filename}.`;

export const PROVENANCE_HEADING = "Provenance";
export const PROVENANCE_TERMS = {
  report: "Report",
  scope: "Scope",
  comparedWith: "Compared with",
  noStartDate: "No start date",
  generated: "Generated",
  version: "PROWL version",
  probedSsids: "Probed SSIDs",
  questionsAsked: "Questions asked",
} as const;
export const PROBED_SSIDS_VALUE = "redacted (no section in this report includes probes)";
export const TIME_COLUMN_SUFFIX = " (UTC)";

// --- List ---

export const REPORTS_HEADING = "Reports";
export const REPORTS_SUBLINE =
  "Compose saved queries, PQC posture, session summaries and notes into a report you can re-run against any session or date range, and export.";
export const NEW_REPORT = "New report";
export const EDIT = "Edit";
export const EDIT_REPORT = "Edit report";
export const DELETE = "Delete";
export const DELETE_REPORT = "Delete report";
export const KEEP_REPORT = "Keep report";
export const GO_TO_REPORTS = "Go to reports";
export const GO_TO_QUERY = "Go to Query";
export const BACK_TO_REPORTS = "← Back to reports";

/** `4 sections` / `1 section`. */
export const sectionCount = (k: number): string => (k === 1 ? "1 section" : `${count(k)} sections`);
export const updatedLabel = (time: string): string => `Updated ${time}`;
export const editReportName = (name: string): string => `Edit report "${name}"`;
export const deleteReportName = (name: string): string => `Delete report "${name}"`;
export const deleteConfirm = (name: string): string =>
  `Delete "${name}"? This cannot be undone. Saved queries it uses are not deleted.`;
export const deleted = (name: string): string => `Deleted "${name}".`;

export const LIST_EMPTY_HEADING = "No reports yet";
export const LIST_EMPTY_BODY =
  "A report collects saved queries, PQC posture, session summaries and notes, and re-runs them against any session or date range. Create one to start.";
export const NOT_FOUND_HEADING = "This report no longer exists";
export const NOT_FOUND_BODY =
  "It may have been deleted. Go back to the report list to open another.";
export const INVALID_ID_HEADING = "This address names no report";
export const INVALID_ID_BODY =
  "The report id in this address is not a number. Go back to the report list to choose a report.";
export const SKELETON_LIST = "Loading reports";
export const SKELETON_REPORT = "Loading report";
export const SKELETON_RUN = "Running report";

// --- Editor ---

export const EDITOR_HEADING_NEW = "New report";
export const EDITOR_HEADING_EDIT = "Edit report";
export const SECTIONS_HEADING = "Sections";
export const SAVE_REPORT = "Save report";
export const RUN_REPORT = "Run report";
export const CLOSE_EDITOR = "Close editor";
export const MOVE_UP = "Move up";
export const MOVE_DOWN = "Move down";
export const REMOVE_SECTION = "Remove section";
export const ADD_SAVED_QUERY = "Add saved query";
export const ADD_PQC = "Add PQC posture";
export const ADD_SUMMARY = "Add session summary";
export const ADD_TEXT = "Add text";
export const ADD_COMPARE = "Add cross-session comparison";
export const LABEL_NAME = "Report name";
export const LABEL_DEFAULT_SCOPE = "Default scope";
export const LABEL_SAVED_QUERY = "Saved query";
export const LABEL_HEADING = "Heading";
export const LABEL_TEXT = "Text";
export const LABEL_ADD_SECTION = "Add a section";
export const DEFAULT_SCOPE_HINT =
  "Each run starts from this scope. You can change the scope when you run the report.";

export type SectionType = "text" | "query" | "pqc" | "summary" | "compare";
const SECTION_TYPE_LABEL: ReadonlyMap<string, string> = new Map([
  ["query", "Saved query"],
  ["pqc", "PQC posture"],
  ["summary", "Session summary"],
  ["text", "Text"],
  ["compare", "Cross-session comparison"],
]);
export const sectionTypeLabel = (type: string): string => SECTION_TYPE_LABEL.get(type) ?? type;
/** `Section {n} · Saved query` and its three siblings. */
export const sectionLegend = (n: number, type: string): string =>
  `Section ${count(n)} · ${sectionTypeLabel(type)}`;
export const PQC_SECTION_DESCRIPTION =
  "The post-quantum posture cards for each session in the run's scope.";
export const SUMMARY_SECTION_DESCRIPTION =
  "The session figures (access points, clients, GPS, positioning, integrity, duration and distance) for each session in the run's scope.";
export const SAVED_QUERY_PLACEHOLDER = "Choose a saved query";
export const HEADING_HINT = "Optional. Uses the saved query's name when empty.";
export const SAVED_QUERY_MISSING_HINT =
  "This section names a saved query that has been deleted. Choose another, or remove this section. Until then the report shows this section as not computed.";
export const NO_SAVED_QUERIES = "No saved queries yet. Save a query on the Query page first.";
export const textCounter = (n: number, max: number): string =>
  `${count(n)} of ${count(max)} characters`;
export const sectionLimitReason = (max: number): string =>
  `A report holds at most ${count(max)} sections.`;
export const movedStatus = (label: string, n: number, total: number): string =>
  `Moved section "${label}" to position ${count(n)} of ${count(total)}.`;
export const removedStatus = (n: number): string => `Removed section ${count(n)}.`;
export const EDITED_NOTICE =
  "Edited since the last save. Save the report to keep these changes and to run it with them.";
/**
 * WR-09: the stored definition held content the editor cannot represent. Shown above the
 * details panel and describing Save, so a save never drops it silently (D-276).
 */
export const LOSSY_NOTICE =
  "The stored report holds content this editor cannot show: a section of an unrecognised type, or a value of the wrong kind. It is left out below. Saving the report replaces the stored definition without it.";
export const savedStatus = (name: string): string => `Saved "${name}".`;
export const DUPLICATE_NAME_OFFER =
  "A report already has this name. Replacing it swaps in these sections and this default scope; the previous report cannot be recovered.";
export const replaceLabel = (storedName: string): string => `Replace "${storedName}"`;
export const KEEP_EXISTING = "Keep existing report";
export const DISCARD_CONFIRM = "Discard the changes made since the last save? This cannot be undone.";
export const DISCARD_CHANGES = "Discard changes";
export const KEEP_EDITING = "Keep editing";

// --- Run view ---

export const runSubline = (k: number, time: string): string =>
  `${sectionCount(k)} · ${updatedLabel(time)}`;
export const SCOPE_LABEL = "Scope";
export const COMPARE_LABEL = "Compare with a second scope";
export const SWITCH_SESSIONS = "Sessions";
export const SWITCH_DATE_RANGE = "Date range";
export const CHOOSE_SESSIONS = "Choose sessions";
export const LABEL_FROM = "From";
export const LABEL_TO = "To";
export const DATE_HINT =
  "Dates are each session's local start date, the date shown on its session card. Both dates are included.";
export const SESSION_NOT_FOUND = "Session not found";
export const SESSION_NOT_FOUND_HINT =
  "This scope names a session that is no longer in the database. Uncheck it, or choose other sessions.";
export const RUN_EDITED_NOTICE =
  "Scope edited. The sections below and Export HTML use the last run until you select Run report.";
export const scopeLine = (description: string): string => `Scope: ${description}`;
export const comparedWithLine = (description: string): string => `Compared with: ${description}`;
export const computedLine = (time: string): string => `Computed ${time}`;
export const NO_SESSIONS_MATCH = "No sessions match this scope.";
export const sideTag = (side: "A" | "B", asOf: string): string => `Scope ${side} · ${asOf}`;
export const sideHeading = (side: "A" | "B", description: string): string =>
  `Scope ${side} · ${description}`;
export const runSettled = (k: number): string => `Report computed: ${sectionCount(k)}.`;
