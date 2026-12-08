/**
 * The cross-language copy golden (D-289, RESEARCH Pitfall 3).
 *
 * The run view renders its copy from the TypeScript builders and the exported file renders
 * the same copy from `backend/report_copy.py`. Two implementations of one sentence drift,
 * so the sentences are frozen into ONE checked-in file, `src/test/report-copy-golden.json`:
 * vitest fails here when the TypeScript output differs from it, and
 * `tests/test_report_copy_golden.py` fails when the Python port's output differs from it.
 *
 * REGENERATING. The file is written by vitest itself (`toMatchFileSnapshot`), never by hand
 * and never by a Node file-system call: `@types/node` is not a dependency of this project
 * (`src/vite-env.d.ts` records why), so the Node file, path and process APIs all fail
 * typecheck. To regenerate after an intended copy change:
 *   `(cd frontend && ./node_modules/.bin/vitest --run -u src/format/reportGolden.test.ts)`.
 *
 * WHAT IS IN IT. Number and date formatters, every constant the exported file uses, every
 * builder the exported file uses with every arm, and every posture card under the report
 * option. App-only strings (list, editor and run-view controls, status lines) are not ported
 * and not here; the second test below keeps it that way.
 *
 * Inputs are synthetic: no MAC-shaped text, no coordinates, no URL, no capture identifier.
 */

import { describe, expect, it } from "vitest";
import * as reportModule from "./report.ts";
import {
  MIXED_PMF,
  NOTHING_ONE,
  NOTHING_THREE,
  NOTHING_TWO,
  NO_TYPE,
  PLURALS,
  SPEC_EXAMPLE,
} from "../test/disclosure.ts";
import {
  REDACTION_LINE,
  SNAPSHOT_STATEMENT,
  SECTION_NOT_COMPUTED,
  AMBIGUOUS_SENTENCE,
  MULTI_SESSION_NOTE,
  MULTI_SESSION_DELTA_NOTE,
  SCOPE_ONLY_NOTE,
  CROSS_SESSION_HEADING,
  NOT_A_COUNT_TITLE,
  EMPTY_SCOPE_DELTA,
  EMPTY_SCOPE_CHANGE,
  EMPTY_SCOPE_CHANGE_TITLE,
  NA_CHANGE_TITLE,
  UNKNOWN_CHANGE_TITLE,
  ZERO_AP_HEADING,
  REPORT_ZERO_AP_BODY,
  NO_SESSIONS_SENTENCE,
  QUERY_ASKED,
  SAVED_QUERY_NOT_FOUND,
  PQC_HEADING,
  SUMMARY_HEADING,
  UNKNOWN_GLYPH,
  NO_GPS_TRACK,
  NO_META_REASON,
  NO_DISTANCE_REASON,
  RESTARTS_NA_REASON,
  NO_ROUTE_REASON,
  NATIVE_UNTESTED_TAG,
  NATIVE_RADIUS_UNKNOWN,
  CROSSCHECK_FLOOR_M,
  CROSSCHECK_OUTLIER_M,
  CROSSCHECK_WINDOW_S,
  CROSSCHECK_SPEED_FLOOR_MS,
  ALERTS_NA_REASON,
  ALERTS_PRE_V3,
  ALERTS_NO_TABLE,
  SUMMARY_ROW_LABELS,
  COLUMN_FIGURE,
  COLUMN_SCOPE_A,
  COLUMN_SCOPE_B,
  COLUMN_CHANGE,
  NOT_A_COUNT,
  MATCHING_LABEL,
  PROVENANCE_HEADING,
  PROVENANCE_TERMS,
  PROBED_SSIDS_VALUE,
  TIME_COLUMN_SUFFIX,
  REPORT_ROW_CAP,
  BROKEN_CAUSE_LABELS,
  asOfText,
  asOfLine,
  scopeDescription,
  undatableDisclosure,
  queryReadout,
  queryArmText,
  capLine,
  sectionHeading,
  sortSentence,
  disclosureLine,
  ofText,
  summaryRows,
  integrityText,
  formatDelta,
  deltaRows,
  parseStateNote,
} from "./report.ts";
import { count, percent } from "./count.ts";
import { NO_READING_REASON } from "./networkDetail.ts";
import { duration } from "./duration.ts";
import { miles } from "./miles.ts";
import { localDateTime } from "./localDateTime.ts";
import {
  CAPTURED_HEADING,
  CAPTURED_LEAD,
  EXPOSURE_HEADING,
  EXPOSURE_LEAD,
  KISMET_EXPOSURE_LEAD,
  KISMET_NOT_PARSED_NOTICE,
  KISMET_PMF_NOTICE,
  NOT_PARSED_NOTICE,
  capturedCard,
  cardCopy,
  contextLine,
  methodNote,
} from "./posture.ts";
import {
  cardHappy,
  cardMismatch,
  cardNoManifest,
  cardKismet,
  cardNoMeta,
  cardNoTrack,
  cardNotListed,
  postureAllowlistOne,
  postureFlipped,
  postureKismet,
  postureKismetPreV3,
  postureKismetNoRoute,
  postureKismetNoTrackRow,
  postureRef,
  posturePre71,
  postureServedPctDiffers,
  postureTrackless,
  postureTruncated,
  postureUnread,
  postureZeroAp,
} from "../test/fixtures.ts";
import type { ReportAsOf, ReportSide } from "../api/types.ts";

/** Constants the exported file uses; the `constant` group holds exactly these. */
export const EXPORT_CONSTANTS = [
  "REDACTION_LINE",
  "SNAPSHOT_STATEMENT",
  "SECTION_NOT_COMPUTED",
  "AMBIGUOUS_SENTENCE",
  "MULTI_SESSION_NOTE",
  "MULTI_SESSION_DELTA_NOTE",
  "SCOPE_ONLY_NOTE",
  "CROSS_SESSION_HEADING",
  "NOT_A_COUNT_TITLE",
  "EMPTY_SCOPE_DELTA",
  "EMPTY_SCOPE_CHANGE",
  "EMPTY_SCOPE_CHANGE_TITLE",
  "NA_CHANGE_TITLE",
  "UNKNOWN_CHANGE_TITLE",
  "ZERO_AP_HEADING",
  "REPORT_ZERO_AP_BODY",
  "CAPTURED_HEADING",
  "CAPTURED_LEAD",
  "EXPOSURE_HEADING",
  "EXPOSURE_LEAD",
  "NOT_PARSED_NOTICE",
  "KISMET_NOT_PARSED_NOTICE",
  "KISMET_PMF_NOTICE",
  "KISMET_EXPOSURE_LEAD",
  "NO_SESSIONS_SENTENCE",
  "QUERY_ASKED",
  "SAVED_QUERY_NOT_FOUND",
  "PQC_HEADING",
  "SUMMARY_HEADING",
  "UNKNOWN_GLYPH",
  "NO_GPS_TRACK",
  "NO_META_REASON",
  "NO_READING_REASON",
  "NO_DISTANCE_REASON",
  "RESTARTS_NA_REASON",
  "NO_ROUTE_REASON",
  "NATIVE_UNTESTED_TAG",
  "NATIVE_RADIUS_UNKNOWN",
  "CROSSCHECK_FLOOR_M",
  "CROSSCHECK_OUTLIER_M",
  "CROSSCHECK_WINDOW_S",
  "CROSSCHECK_SPEED_FLOOR_MS",
  "ALERTS_NA_REASON",
  "ALERTS_PRE_V3",
  "ALERTS_NO_TABLE",
  "SUMMARY_ROW_LABELS",
  "COLUMN_FIGURE",
  "COLUMN_SCOPE_A",
  "COLUMN_SCOPE_B",
  "COLUMN_CHANGE",
  "NOT_A_COUNT",
  "MATCHING_LABEL",
  "PROVENANCE_HEADING",
  "PROVENANCE_TERMS",
  "PROBED_SSIDS_VALUE",
  "TIME_COLUMN_SUFFIX",
  "REPORT_ROW_CAP",
  "BROKEN_CAUSE_LABELS",
] as const;

/** Builders the exported file uses; the `report` and `summary` groups use only these. */
export const EXPORT_BUILDERS = [
  "asOfText",
  "asOfLine",
  "scopeDescription",
  "undatableDisclosure",
  "queryReadout",
  "queryArmText",
  "capLine",
  "sectionHeading",
  "sortSentence",
  "disclosureLine",
  "ofText",
  "summaryRows",
  "integrityText",
  "formatDelta",
  "deltaRows",
  "parseStateNote",
] as const;

type Group = "meta" | "number" | "constant" | "report" | "summary" | "posture";
interface Case {
  group: Group;
  builder: string;
  args: unknown[];
  fixture?: string;
}

const CONSTANTS: Readonly<Record<string, unknown>> = {
  REDACTION_LINE,
  SNAPSHOT_STATEMENT,
  SECTION_NOT_COMPUTED,
  AMBIGUOUS_SENTENCE,
  MULTI_SESSION_NOTE,
  MULTI_SESSION_DELTA_NOTE,
  SCOPE_ONLY_NOTE,
  CROSS_SESSION_HEADING,
  NOT_A_COUNT_TITLE,
  EMPTY_SCOPE_DELTA,
  EMPTY_SCOPE_CHANGE,
  EMPTY_SCOPE_CHANGE_TITLE,
  NA_CHANGE_TITLE,
  UNKNOWN_CHANGE_TITLE,
  ZERO_AP_HEADING,
  REPORT_ZERO_AP_BODY,
  CAPTURED_HEADING,
  CAPTURED_LEAD,
  EXPOSURE_HEADING,
  EXPOSURE_LEAD,
  KISMET_EXPOSURE_LEAD,
  KISMET_NOT_PARSED_NOTICE,
  KISMET_PMF_NOTICE,
  NOT_PARSED_NOTICE,
  NO_SESSIONS_SENTENCE,
  QUERY_ASKED,
  SAVED_QUERY_NOT_FOUND,
  PQC_HEADING,
  SUMMARY_HEADING,
  UNKNOWN_GLYPH,
  NO_GPS_TRACK,
  NO_META_REASON,
  NO_READING_REASON,
  NO_DISTANCE_REASON,
  RESTARTS_NA_REASON,
  NO_ROUTE_REASON,
  NATIVE_UNTESTED_TAG,
  NATIVE_RADIUS_UNKNOWN,
  CROSSCHECK_FLOOR_M,
  CROSSCHECK_OUTLIER_M,
  CROSSCHECK_WINDOW_S,
  CROSSCHECK_SPEED_FLOOR_MS,
  ALERTS_NA_REASON,
  ALERTS_PRE_V3,
  ALERTS_NO_TABLE,
  SUMMARY_ROW_LABELS: Object.fromEntries(SUMMARY_ROW_LABELS),
  COLUMN_FIGURE,
  COLUMN_SCOPE_A,
  COLUMN_SCOPE_B,
  COLUMN_CHANGE,
  NOT_A_COUNT,
  MATCHING_LABEL,
  PROVENANCE_HEADING,
  PROVENANCE_TERMS,
  PROBED_SSIDS_VALUE,
  TIME_COLUMN_SUFFIX,
  REPORT_ROW_CAP,
  BROKEN_CAUSE_LABELS: Object.fromEntries(BROKEN_CAUSE_LABELS),
};

type Fn = (...a: never[]) => unknown;
const BUILDERS: Readonly<Record<string, Fn>> = {
  count,
  percent,
  duration,
  miles,
  localDateTime,
  asOfText,
  asOfLine,
  scopeDescription,
  undatableDisclosure,
  queryReadout,
  queryArmText,
  capLine,
  sectionHeading,
  sortSentence,
  disclosureLine,
  ofText,
  summaryRows,
  integrityText,
  formatDelta,
  deltaRows,
  parseStateNote,
  cardCopy,
  capturedCard,
  contextLine,
  methodNote,
} as unknown as Record<string, Fn>;

const clone = <T>(v: T): T => JSON.parse(JSON.stringify(v)) as T;

/**
 * The shared card fixtures carry a microsecond `ingested_utc`. No report sentence reads it, and
 * a six-decimal literal is the shape the pre-push hook refuses as a receiver coordinate, so the
 * golden's copy of each card drops the fraction (seconds precision is still a real ISO value).
 */
const coarse = <T extends { ingested_utc: string | null }>(card: T): T => ({
  ...card,
  ingested_utc: card.ingested_utc === null ? null : card.ingested_utc.replace(/\.\d+(?=\+)/, ""),
});

// --- Inputs (synthetic) ---

const asOf = (name: string, start: string | null, key = "k"): ReportAsOf => ({
  session_key: key,
  name,
  local_start: start,
});
const A1 = asOf("Alpha", "2026-09-12T09:05:00", "key-a");
const B1 = asOf("Bravo", "2026-09-13T21:30:00", "key-b");
const C1 = asOf("Charlie", null, "key-c");
// C0 controls and a backslash only: JSON.stringify writes anything above U+001F live (Pitfall 5).
const CTRL_NAME =
  "Drive" + String.fromCodePoint(0x1b) + "c" + String.fromCodePoint(0x0a) + "x" + String.fromCharCode(92) + "y";
const CTRL = asOf(CTRL_NAME, "2026-01-02T00:00:00", "key-x");
const CTRL_NODATE = asOf(CTRL_NAME, null, "key-y");
const HOSTILE = asOf('<b>"x"</b>', "2026-01-02T00:00:00", "key-h");

const side = (over: Partial<ReportSide>): ReportSide => ({
  status: "ok",
  as_of: [A1],
  outside_scope: false,
  refusal: null,
  query: null,
  posture: null,
  summary: null,
  cross_session: null,
  ...over,
});
const query = (scope_total: number) => ({ rows: [], total: 0, scope_total, capped: false, disclosure: null });

const POSTURES: ReadonlyArray<[string, typeof postureRef]> = [
  ["postureRef", postureRef],
  ["posturePre71", posturePre71],
  ["postureZeroAp", postureZeroAp],
  ["postureTrackless", postureTrackless],
  ["postureTruncated", postureTruncated],
  ["postureUnread", postureUnread],
  ["postureFlipped", postureFlipped],
  ["postureAllowlistOne", postureAllowlistOne],
  ["postureServedPctDiffers", postureServedPctDiffers],
  ["postureKismet", postureKismet],
  ["postureKismetPreV3", postureKismetPreV3],
  ["postureKismetNoRoute", postureKismetNoRoute],
  ["postureKismetNoTrackRow", postureKismetNoTrackRow],
];

const delta = (
  key: string,
  a: number | null,
  a_of: number | null,
  b: number | null,
  b_of: number | null,
  change: number | null,
  reason: "not_a_count" | "empty_scope" | "unknown" | "na" | null,
  na: { a_na?: "airodump" | "kismet" | "no_route"; b_na?: "airodump" | "kismet" | "no_route" } = {},
) => ({ key, a, a_of, b, b_of, change, reason, ...na });

const cases = (): Case[] => {
  const out: Case[] = [
    {
      group: "meta",
      builder: "note",
      args: [],
    },
  ];
  const add = (group: Group, builder: string, ...args: unknown[]) =>
    out.push({ group, builder, args });

  // number. 0.25, 1.25, 2.5 are exact binary ties; 0.35 is just below its tie.
  for (const n of [0, 1, 999, 1000, 3706, 1234567, 2.5, 0.5, 1.5, -1500, -2.5]) add("number", "count", n);
  for (const n of [0, 0.05, 0.25, 1.25, 2.5, 0.35, 87.2, 92.4, 99.95, 100, 62.1])
    add("number", "percent", n);
  for (const n of [0, 59, 60, 3599, 3600, 4301, 7035, 86399, 90061]) add("number", "duration", n);
  // 402.336 and 2011.68 are metres whose mile figure sits on or beside an x.x5 tie.
  for (const n of [0, 41683, 402.336, 563.27, 160.9344 * 0.25, 2011.68, 28990, 1609.344, 80467.2])
    add("number", "miles", n);
  for (const s of [
    "2026-09-12T09:05:00",
    "2025-09-16T19:42:00",
    "2026-01-01T00:00:00",
    "2026-06-15T12:00:00",
    "2026-12-31T23:59:00",
    "2024-02-29T00:30:00",
  ])
    add("number", "localDateTime", s);

  // constant
  for (const name of EXPORT_CONSTANTS) {
    out.push({ group: "constant", builder: name, args: [] });
  }

  // report: as-of and scope
  add("report", "asOfText", A1);
  add("report", "asOfText", C1);
  add("report", "asOfText", asOf("Bad", "not-a-date"));
  add("report", "asOfText", HOSTILE);
  add("report", "asOfText", CTRL);
  add("report", "asOfText", CTRL_NODATE);
  add("report", "asOfLine", []);
  add("report", "asOfLine", [A1]);
  add("report", "asOfLine", [A1, B1]);
  add("report", "asOfLine", [A1, C1, HOSTILE]);
  const scope = (kind: "sessions" | "dates", from: string | null, to: string | null, sessions: ReportAsOf[]) => ({
    kind,
    from,
    to,
    sessions,
    undatable: [],
  });
  add("report", "scopeDescription", scope("sessions", null, null, []));
  add("report", "scopeDescription", scope("sessions", null, null, [A1]));
  add("report", "scopeDescription", scope("sessions", null, null, [A1, B1]));
  add("report", "scopeDescription", scope("sessions", null, null, [C1]));
  add("report", "scopeDescription", scope("dates", "2026-09-01", "2026-09-30", []));
  add("report", "scopeDescription", scope("dates", "2026-09-01", "2026-09-30", [A1]));
  add("report", "scopeDescription", scope("dates", "2026-09-01", "2026-09-30", [A1, B1]));
  add("report", "undatableDisclosure", []);
  add("report", "undatableDisclosure", [C1]);
  add("report", "undatableDisclosure", [C1, HOSTILE]);
  add("report", "undatableDisclosure", [C1, CTRL_NODATE]);

  // report: query arms
  add("report", "queryReadout", 0, 3706, [A1]);
  add("report", "queryReadout", 1, 3706, [A1]);
  add("report", "queryReadout", 410, 3706, [A1]);
  add("report", "queryReadout", 1, 12, [A1, B1]);
  add("report", "queryReadout", 1234, 56789, [A1, B1, C1]);
  add("report", "queryReadout", 2, 5, [HOSTILE]);
  add("report", "queryReadout", 2, 5, [CTRL]);
  add("report", "queryArmText", side({ status: "no_sessions", as_of: [] }), "Saved");
  add("report", "queryArmText", side({ status: "no_sessions", as_of: [], outside_scope: true }), 'Wep "x"');
  add("report", "queryArmText", side({ status: "empty_scope" }), "Saved");
  add("report", "queryArmText", side({ status: "empty_scope", as_of: [A1, B1] }), "Saved");
  add("report", "queryArmText", side({ status: "no_match", query: query(3706) }), "Open nets");
  add("report", "queryArmText", side({ status: "no_match", as_of: [A1, B1], query: query(1234567) }), "Open nets");
  add("report", "queryArmText", side({ status: "no_match", query: null }), "Open nets");
  add("report", "queryArmText", side({ status: "no_match", as_of: [HOSTILE], query: query(2) }), '<b>"x"</b>');
  add("report", "queryArmText", side({ status: "empty_scope", as_of: [CTRL] }), "Saved");
  add("report", "queryArmText", side({ status: "no_match", as_of: [CTRL], query: query(7) }), "Open nets");
  add("report", "queryArmText", side({ status: "ok", query: query(5) }), "Saved");
  add("report", "queryArmText", side({ status: "refused" }), "Saved");
  for (const total of [5001, 5000 + 1, 12345, 1234567]) add("report", "capLine", total);
  add("report", "ofText", 0, 0);
  add("report", "ofText", 1, 3706);
  add("report", "ofText", 1234, 1234567);

  const sec = (type: "text" | "query" | "pqc" | "summary" | "compare", heading: string | null, saved: string | null) => ({
    type,
    heading,
    saved_query:
      saved === null
        ? null
        : { id: 1, name: saved, canonical: "", hide: [], sort: "last_seen", dir: "desc" as const },
  });
  add("report", "sectionHeading", sec("query", "My heading", "Saved"));
  add("report", "sectionHeading", sec("query", "", "Saved"));
  add("report", "sectionHeading", sec("query", null, "Saved"));
  add("report", "sectionHeading", sec("query", null, null));
  add("report", "sectionHeading", sec("query", null, '<b>"x"</b>'));
  add("report", "sectionHeading", sec("pqc", "ignored", null));
  add("report", "sectionHeading", sec("summary", null, null));
  add("report", "sectionHeading", sec("compare", null, null));
  add("report", "sectionHeading", sec("text", "ignored", null));
  for (const key of [
    "best_power",
    "channel",
    "pqc_bits",
    "pqc_nist",
    "first_seen",
    "last_seen",
    "bssid",
    "session",
    "tier",
    "ssid",
    "vendor",
    "security",
    "band",
    "pqc",
    "collector",
    "kismet_type",
    "pmf",
    "mobile",
    "span_m",
    "no_such_key",
    "__proto__",
    "constructor",
  ])
    for (const dir of ["asc", "desc"]) add("report", "sortSentence", key, dir);

  for (const d of [MIXED_PMF, SPEC_EXAMPLE, NO_TYPE, PLURALS, NOTHING_ONE, NOTHING_TWO, NOTHING_THREE])
    add("report", "disclosureLine", clone(d));


  add("report", "parseStateNote", "A", "B");
  add("report", "parseStateNote", "B", "A");

  for (const [c, r] of [
    [3, null],
    [-3, null],
    [0, null],
    [1234, null],
    [-1234567, null],
    [null, "not_a_count"],
    [null, "empty_scope"],
    [null, "unknown"],
    [null, null],
  ] as const)
    add("report", "formatDelta", c, r);

  // report: delta rows over a query, pqc and summary section
  const querySection = {
    deltas: [
      delta("matching", 410, 3706, 12, 3706, -398, null),
      delta("matching", 5, 5, 3, 3, -2, null),
      delta("matching", 0, 0, 7, 12, null, "empty_scope"),
      delta("matching", 7, 12, 0, 0, null, "empty_scope"),
    ],
  };
  const pqcSection = {
    deltas: [
      delta("bucket.broken_today", 410, 3706, 12, 3706, -398, null),
      delta("bucket.quantum_vulnerable", 837, 3706, 927, 3800, 90, null),
      delta("bucket.pqc_safe", 0, 3706, 0, 3800, 0, null),
      delta("bucket.unknown", 150, 3706, 155, 3800, 5, null),
      delta("bucket.no_such_bucket", 1, 2, 3, 4, 2, null),
      delta("broken.open", 10, 3706, 20, 3800, 10, null),
      delta("broken.wep", 1, 3706, 1, 3800, 0, null),
      delta("broken.tkip_only", 2, 3706, 1, 3800, -1, null),
      delta("broken.wpa_no_cipher", 3, 3706, 4, 3800, 1, null),
      delta("broken.__proto__", 3, 3706, 4, 3800, 1, null),
      delta("bucket.broken_today", 0, 0, 5, 12, null, "empty_scope"),
      delta("bucket.pqc_safe", 0, 3706, null, null, null, "unknown"),
    ],
  };
  const summarySection = {
    deltas: [
      delta("local_start", null, null, null, null, null, "not_a_count"),
      delta("duration_s", 7035, null, 4301, null, null, "not_a_count"),
      delta("distance_driven_m", 28990, null, 41683, null, null, "not_a_count"),
      delta("aps", 3706, null, 3800, null, 94, null),
      delta("aps_5ghz", 3651, null, 3100, null, -551, null),
      delta("clients", 728, null, 728, null, 0, null),
      delta("gps_fixes", 6418, null, null, null, null, "unknown"),
      delta("gps_fixes", 6418, null, null, null, null, "na", { b_na: "no_route" }),
      delta("gps_gaps", null, null, null, null, null, "na", { a_na: "no_route", b_na: "no_route" }),
      delta("airodump_restarts", 2, null, null, null, null, "na", { b_na: "kismet" }),
      delta("airodump_restarts", null, null, null, null, null, "na", { a_na: "kismet", b_na: "kismet" }),
      delta("airodump_restarts", null, null, null, null, null, "na", { b_na: "kismet" }),
      delta("sightings_located", 3727, 4076, 2754, 4000, -973, null),
      delta("aps", 0, null, 12, null, null, "empty_scope"),
      delta("no_such_key", 1, null, 2, null, 1, null),
      delta("constructor", 1, null, 2, null, 1, null),
    ],
  };
  add("report", "deltaRows", querySection);
  add("report", "deltaRows", pqcSection);
  add("report", "deltaRows", summarySection);
  add("report", "deltaRows", { deltas: [] });
  add("report", "deltaRows", { deltas: null });
  for (const d of [...querySection.deltas, ...summarySection.deltas.slice(0, 3)])
    add("report", "deltaRows", { deltas: [d] });

  // summary
  const cards: ReadonlyArray<[string, typeof cardHappy]> = [
    ["cardHappy", cardHappy],
    ["cardNoMeta", cardNoMeta],
    ["cardNoTrack", cardNoTrack],
    ["cardNoManifest", cardNoManifest],
    ["cardNotListed", cardNotListed],
    ["cardMismatch", cardMismatch],
  ];
  for (const [fixture, card] of cards) {
    out.push({ group: "summary", builder: "summaryRows", args: [clone(coarse(card))], fixture });
    out.push({
      group: "summary",
      builder: "integrityText",
      args: [clone(card.integrity)],
      fixture,
    });
  }
  const malformedStart = { ...cardHappy, local_start: "garbled" };
  add("summary", "summaryRows", coarse(malformedStart));
  // Phase 24: the Kismet arms (synthetic; counts and type labels only).
  const kismetCard = {
    ...coarse(cardHappy),
    collector_kind: "kismet" as const,
    airodump_restarts: null,
    gps_gaps: 0,
    positioning: {
      ...cardHappy.positioning,
      sightings: 17532,
      located: 17532,
      track: 0,
      interp: 0,
      native: 17532,
      none: 0,
      pct_track: 0.0,
      pct_interp: 0.0,
      pct_native: 100.0,
      pct_none: 0.0,
      percent_located: 100.0,
    },
    kismet: {
      logged_packets: 17532,
      aps_located: 4356,
      aps_total: 4571,
      remainder: [
        { kismet_type: "Wi-Fi Bridged", label: "Bridged", devices: 752, reason: "wired, never transmitted" },
        { kismet_type: "Wi-Fi Device", label: "Device", devices: 187, reason: "unclassified" },
      ],
      remainder_total: 939,
    },
  };
  add("summary", "summaryRows", kismetCard);
  add("summary", "summaryRows", {
    ...kismetCard,
    has_track: false,
    gps_fixes: 0,
    gps_gaps: 0,
    positioning: { ...kismetCard.positioning, has_track: false },
  });
  add("summary", "summaryRows", {
    ...kismetCard,
    kismet: {
      ...kismetCard.kismet,
      remainder: [{ kismet_type: "Wi-Fi Odd", label: "Od\\d", devices: 1, reason: null }],
      remainder_total: 1,
    },
  });
  add("summary", "summaryRows", {
    ...kismetCard,
    kismet: { ...kismetCard.kismet, remainder: [], remainder_total: 0 },
  });
  // Phase 25 (NAT-05): the Kismet alerts row in its four arms.
  const noAlerts = { non_system: null, system: null, items: null };
  add("summary", "summaryRows", {
    ...kismetCard,
    kismet_alerts: coarse(cardKismet).kismet_alerts,
  });
  add("summary", "summaryRows", {
    ...kismetCard,
    kismet_alerts: { state: "value" as const, reason: null, non_system: 0, system: 0, items: [] },
  });
  add("summary", "summaryRows", {
    ...kismetCard,
    kismet_alerts: { state: "unknown" as const, reason: "pre_v3", ...noAlerts },
  });
  add("summary", "summaryRows", {
    ...kismetCard,
    kismet_alerts: { state: "unknown" as const, reason: "no_alerts_table", ...noAlerts },
  });
  add("summary", "summaryRows", {
    ...kismetCard,
    kismet_alerts: {
      state: "value" as const,
      reason: null,
      non_system: 12,
      system: 0,
      items: Array.from({ length: 12 }, (_, i) => ({
        header: `H${i}`,
        alert_class: "SPOOF",
        t: 1789172087 + i,
      })),
    },
  });
  add("summary", "summaryRows", {
    ...kismetCard,
    kismet_alerts: {
      state: "value" as const,
      reason: null,
      non_system: 1,
      system: 0,
      items: [{ header: "A\\u{202E}B", alert_class: "SPOOF", t: 1789172087 }],
    },
  });
  add("summary", "summaryRows", { ...coarse(cardHappy), distance_driven_m: 0, duration_s: 0 });
  add("summary", "summaryRows", { ...coarse(cardHappy), aps: 1234567, clients: 1000 });
  add("summary", "summaryRows", {
    ...coarse(cardHappy),
    placeholder_aps: 1,
    placeholder_stations: 23,
    placeholder_bssids: ["00:00:00:00:00:00"],
  });
  add("summary", "summaryRows", {
    ...coarse(cardHappy),
    placeholder_aps: 2,
    placeholder_stations: 1,
    placeholder_bssids: ["00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF"],
  });
  add("summary", "integrityText", { by_integrity: {}, verified: 0, verifiable: 0, files: 0 });
  add("summary", "integrityText", {
    by_integrity: { verified: 1234, not_listed: 2, mismatch: 1 },
    verified: 1234,
    verifiable: 1236,
    files: 1237,
  });
  add("summary", "integrityText", {
    by_integrity: { verified: 3, missing_file: 2 },
    verified: 3,
    verifiable: 5,
    files: 5,
  });

  // posture
  for (const [fixture, p] of POSTURES) {
    for (const key of p.card_order) {
      out.push({
        group: "posture",
        builder: "cardCopy",
        args: [key, clone(p), { report: true }],
        fixture,
      });
    }
    out.push({
      group: "posture",
      builder: "capturedCard",
      args: [clone(p), { report: true }],
      fixture,
    });
    out.push({ group: "posture", builder: "contextLine", args: [clone(p)], fixture });
    out.push({ group: "posture", builder: "methodNote", args: [clone(p)], fixture });
  }
  return out;
};

const NOTE =
  "Generated by frontend/src/format/reportGolden.test.ts via vitest -u (toMatchFileSnapshot); do not edit by hand.";

/** A case's output, as the JSON the golden stores (`undefined` fields are omitted). */
function run(c: Case): unknown {
  if (c.group === "meta") return NOTE;
  if (c.group === "constant") {
    if (!Object.hasOwn(CONSTANTS, c.builder)) throw new Error(`unknown constant ${c.builder}`);
    return CONSTANTS[c.builder];
  }
  if (!Object.hasOwn(BUILDERS, c.builder)) throw new Error(`unknown builder ${c.builder}`);
  const result = (BUILDERS[c.builder] as (...a: unknown[]) => unknown)(...clone(c.args));
  return result === undefined ? null : result;
}

export function compute(): { version: number; cases: Record<string, unknown>[] } {
  return {
    version: 1,
    cases: cases().map((c) => {
      const row: Record<string, unknown> = { group: c.group, builder: c.builder, args: c.args };
      if (c.fixture !== undefined) row.fixture = c.fixture;
      row.out = run(c);
      return row;
    }),
  };
}

describe("report copy golden (D-289)", () => {
  it("the TypeScript builders still produce the checked-in golden", async () => {
    await expect(JSON.stringify(compute(), null, 2) + "\n").toMatchFileSnapshot(
      "../test/report-copy-golden.json",
    );
  });

  it("the constant group is exactly EXPORT_CONSTANTS and every report / summary case uses an export builder", () => {
    const all = cases();
    const constants = all.filter((c) => c.group === "constant").map((c) => c.builder);
    expect([...constants].sort()).toEqual([...EXPORT_CONSTANTS].sort());
    const used = new Set(
      all.filter((c) => c.group === "report" || c.group === "summary").map((c) => c.builder),
    );
    for (const name of used) expect(EXPORT_BUILDERS as readonly string[]).toContain(name);
    for (const name of EXPORT_BUILDERS) expect(used.has(name)).toBe(true);
    // Every constant and builder named here really is exported by report.ts or posture.ts.
    const exported = new Set(Object.keys(reportModule));
    for (const name of EXPORT_BUILDERS) expect(exported.has(name)).toBe(true);
  });

  it("every posture fixture's card_order keys appear in at least one cardCopy case", () => {
    const seen = new Set(
      cases()
        .filter((c) => c.builder === "cardCopy")
        .map((c) => `${c.fixture}/${String(c.args[0])}`),
    );
    for (const [fixture, p] of POSTURES)
      for (const key of p.card_order) expect(seen.has(`${fixture}/${key}`)).toBe(true);
  });
});
