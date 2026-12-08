/**
 * Every word the query view (`/app/query`) shows, as a named constant or builder.
 *
 * Source: 10.1-UI-SPEC.md § Copywriting Contract, row for row. The copy is exact and a
 * paraphrase is a defect, so a component imports a string from here and never writes one.
 * `query.test.ts` runs a banned-phrase census over every export (no exclamation mark, no
 * "Oops" family, no em-dash, no decision numbers, none of safe / secure / weak / strong
 * outside the fixed vocabulary labels).
 *
 * Labels are looked up by the SERVER's field, operator and value keys, in `Map`s and
 * through own-property lookups (WR-01): a key the maps do not know, including
 * `__proto__`, `constructor` and `toString`, renders as itself, as text. The frontend
 * holds presentation labels only; the allowlist of fields and operators is the server's
 * (`GET /query/fields`).
 *
 * Untrusted names (saved-query names, session names) are interpolated only inside fixed
 * straight double quotes and always rendered as React text by the caller.
 */

import type { QueryDisclosure, QueryDisclosureSegment } from "../api/types.ts";
import { bandLabel, ownLabel, securityLabel } from "../table/vocabulary.ts";
import { pqcLabel } from "../table/pqcVocabulary.ts";
import { escapeCapture } from "./captureText.ts";
import { count } from "./count.ts";
import { mobileCause, pmfCause } from "./fieldState.ts";
import { PMF_LABEL } from "./posture.ts";

// --- Nav, heading, commands ---

export const QUERY_NAV_LABEL = "Query";
export const QUERY_HEADING = "Query";
export const QUERY_SUBLINE = "Find networks across every session by field, operator and value.";

export const RUN_QUERY = "Run query";
export const SAVE_QUERY = "Save query";
export const EXPORT_CSV = "Export CSV";
export const EXPORTING = "Exporting…";
export const CLEAR_QUERY = "Clear query";
export const ADD_CONDITION = "Add condition";
export const ADD_GROUP = "Add group";
export const REMOVE = "Remove";
export const REMOVE_GROUP = "Remove group";

export const SAVED_QUERIES = "Saved queries";
export const savedQueriesLabel = (n: number): string =>
  n > 0 ? `${SAVED_QUERIES} · ${count(n)}` : SAVED_QUERIES;

// --- Groups, switches, connectors ---

export const groupLegend = (n: number): string => `Group ${count(n)}`;
export const GROUP_SENTENCE_BEFORE = "Networks matching";
export const GROUP_SENTENCE_AFTER = "of these conditions";
export const TOP_SENTENCE_BEFORE = "Match";
export const TOP_SENTENCE_AFTER = "of these groups";
export const SWITCH_ALL = "all";
export const SWITCH_ANY = "any";
export const groupSwitchLabel = (n: number): string => `Group ${count(n)} match`;
export const TOP_SWITCH_LABEL = "Match across groups";

export const CONNECTOR_WHERE = "where";
export const CONNECTOR_AND = "and";
export const CONNECTOR_OR = "or";
export const GROUP_CONNECTOR_AND = "and";
export const GROUP_CONNECTOR_OR = "or";

export const conditionLabel = (n: number, g: number): string =>
  `Condition ${count(n)} of group ${count(g)}`;
export const removeConditionName = (n: number, g: number): string =>
  `Remove condition ${count(n)} of group ${count(g)}`;

// --- Control labels and placeholders ---

export const LABEL_FIELD = "Field";
export const LABEL_OPERATOR = "Operator";
export const LABEL_VALUE = "Value";
export const LABEL_FROM = "From";
export const LABEL_TO = "To";

export const CHOOSE_FIELD = "Choose a field";
export const CHOOSE_FIELD_FIRST = "Choose a field first";
export const CHOOSE_VALUE = "Choose a value";
export const CHOOSE_VALUES = "Choose values";
export const BETWEEN_JOINER = "and";
export const POWER_UNIT = "dBm";

export const POWER_HINT =
  "Power is in dBm; closer to 0 dBm is a stronger reading. A reading of -1 dBm counts as no reading.";
export const STATE_HINT =
  "Matches networks attributed to exactly this state. An uncertain attribution that lists it as a candidate is not included; choose uncertain to see those.";
export const timeHint = (zone: string, offset: string): string =>
  `Times are in your browser's time zone, ${zone} (UTC${offset}).`;
export const nonexistentTime = (localTime: string, zone: string): string =>
  `${localTime} does not exist in ${zone} (clocks skip this hour). Choose another time.`;

export const SESSION_NOT_FOUND = "Session not found";
export const SESSION_NOT_FOUND_HINT =
  "This saved query names a session that is no longer in the database. Choose a session, or remove this condition.";
export const sessionNotFoundTitle = (key: string): string => // D-369: the key is capture text echoed into a title.
  `session_key: ${escapeCapture(key)}`;

export const NOT_A_FIELD = "Not a query field";
export const NOT_AN_OPERATOR = "Not an operator for this field";
export const NOT_A_VALUE = "Not a value for this field";

export const groupLimitReason = (max: number): string =>
  `A query holds at most ${count(max)} groups.`;
export const conditionLimitReason = (max: number): string =>
  `A query holds at most ${count(max)} conditions.`;

export const EDITED_NOTICE =
  "Edited since the last run. Results, Save query and Export CSV use the last run until you select Run query.";
export const EXPORT_NOTE =
  "Export CSV writes every matching row, not only this page, in the columns shown. Each labelled column also gets its raw value.";
export const exportDone = (total: number, filename: string): string =>
  `Exported ${count(total)} networks to ${filename}.`;

// --- Results ---

export const RESULTS_HEADING = "Results";
export const readout = (total: number, scopeTotal: number): string =>
  total === 1
    ? `1 network matches, of ${count(scopeTotal)} in all sessions`
    : `${count(total)} networks match, of ${count(scopeTotal)} in all sessions`;
export const pagerScopeClause = " in all sessions";
export const SESSION_CELL_SUFFIX = ": open this network in that session's network table";

export const HEADER_SESSION = "Session";
export const HEADER_BSSID = "BSSID";
export const HEADER_POSITION = "Position";
export const HEADER_FIRST_SEEN = "First seen";
export const HEADER_LAST_SEEN = "Last seen";
export const HEADER_SPAN = "Span";

export const caption = (total: number, scopeTotal: number, a: number, b: number): string =>
  `Query results. ${count(total)} networks match, of ${count(scopeTotal)} in all sessions. ` +
  `Showing rows ${count(a)} to ${count(b)}.`;

// --- Zero states ---

export const NO_QUERY_HEADING = "No query yet";
export const NO_QUERY_BODY =
  "Choose a field, an operator and a value, then select Run query. A query covers every session unless you add a Session condition.";

export const NO_MATCH_HEADING = "No networks match this query";
export const noMatchBody = (scopeTotal: number): string =>
  `None of the ${count(scopeTotal)} networks in all sessions match. Change a condition and run the query again.`;

export const EMPTY_SCOPE_HEADING = "There are no networks to query";
export const EMPTY_SCOPE_BODY =
  "The database holds no networks yet. Upload a session on the Sessions page, then run the query again.";
export const EMPTY_SCOPE_ACTION = "Go to sessions";

export const pastEndHeading = (n: number): string =>
  `Page ${count(n)} is past the end of this result`;
export const pastEndBody = (total: number, pages: number, size: number): string =>
  `${count(total)} networks match this query, which is ${count(pages)} pages at ${count(size)} rows per page.`;
export const PAST_END_ACTION = "Go to the last page";

export const SERVER_500_PARAGRAPH =
  "The server refused to build this page. The query works out an error radius for every row it returns, so a failure on a single access point refuses every page of this result, in every ordering. Retrying will not change the result.";

export const REFUSED_MARK = "✕ Refused";
export const SKELETON_FIELDS = "Loading query fields";
export const SKELETON_RESULTS = "Loading results";

// --- Save form ---

export const SAVE_NAME_LABEL = "Name";
export const SAVE_NAMED = "Save named query";
export const SAVE_CLOSE = "Close without saving";
export const savedAs = (name: string): string => `Saved as "${name}".`;

export const OVERWRITE_NOTICE =
  "A saved query already has this name. Replacing it swaps in this query and its columns; the previous query cannot be recovered.";
export const replaceLabel = (storedName: string): string => `Replace "${storedName}"`;
export const KEEP_EXISTING = "Keep existing query";

// --- Saved-queries list ---

export const updatedLabel = (localTime: string): string => `Updated ${localTime}`;
export const RENAME = "Rename";
export const DELETE = "Delete";
export const renameName = (name: string): string => `Rename saved query "${name}"`;
export const deleteName = (name: string): string => `Delete saved query "${name}"`;

export const RENAME_LABEL = "New name";
export const RENAME_SAVE = "Save name";
export const RENAME_KEEP = "Keep current name";

export const SAVED_EMPTY =
  "No saved queries yet. Run a query, then select Save query to keep it here.";

export const deleteConfirm = (name: string): string =>
  `Delete "${name}"? This cannot be undone.`;
export const DELETE_QUERY = "Delete query";
export const KEEP_QUERY = "Keep query";
export const deleted = (name: string): string => `Deleted "${name}".`;

// --- Labels, keyed by the server's keys ---

export const FIELD_LABEL: ReadonlyMap<string, string> = new Map([
  ["ssid", "SSID"],
  ["bssid", "BSSID"],
  ["vendor", "Vendor"],
  ["channel", "Channel"],
  ["power", "Power"],
  ["band", "Band"],
  ["security", "Security"],
  ["pqc", "PQC"],
  ["state", "State"],
  ["tier", "Position tier"],
  ["hidden", "Hidden SSID"],
  ["self", "Own AP (self)"],
  ["randomized", "Randomized MAC"],
  ["session", "Session"],
  ["first_seen", "First seen"],
  ["last_seen", "Last seen"],
  ["collector", "Collector"],
  ["kismet_type", "Kismet type"],
  ["pmf", "PMF"],
  ["mobile", "Mobile"],
]);

export const OP_LABEL: ReadonlyMap<string, string> = new Map([
  ["is", "is"],
  ["is_not", "is not"],
  ["contains", "contains"],
  ["starts_with", "starts with"],
  ["is_empty", "is empty"],
  ["is_not_empty", "is not empty"],
  ["eq", "= equals"],
  ["ne", "≠ does not equal"],
  ["lt", "< less than"],
  ["le", "≤ at most"],
  ["gt", "> greater than"],
  ["ge", "≥ at least"],
  ["between", "between"],
  ["no_reading", "has no reading"],
  ["any_of", "is any of"],
  ["is_true", "is true"],
  ["is_false", "is false"],
  ["before", "before"],
  ["after", "after"],
]);

export const TIER_LABEL: ReadonlyMap<string, string> = new Map([
  ["measured", "measured"],
  ["interpolated", "interpolated"],
  ["native", "native"],
  ["not_located", "not located"],
]);

/** Collector value labels, keyed by the server's keys (D-581). */
export const COLLECTOR_LABEL: ReadonlyMap<string, string> = new Map([
  ["airodump", "airodump"],
  ["kismet", "Kismet"],
]);

/** The non-code members of the State vocabulary. */
export const GEO_KIND_LABEL: ReadonlyMap<string, string> = new Map([
  ["uncertain", "uncertain"],
  ["outside_us", "outside US"],
  ["unknown", "no position"],
]);

/** A field's label; an unknown key renders as itself. */
export const fieldLabel = (key: string): string => FIELD_LABEL.get(key) ?? key;

/** An operator's label; an unknown key renders as itself. */
export const opLabel = (key: string): string => OP_LABEL.get(key) ?? key;

/** A value's label for an enum field; an unknown key (or a field with no labels) is itself. */
export function valueLabel(field: string, key: string): string {
  switch (field) {
    case "band":
      return bandLabel(key);
    case "security":
      return securityLabel(key);
    case "pqc":
      return pqcLabel(key);
    case "tier":
      return TIER_LABEL.get(key) ?? key;
    case "state":
      return GEO_KIND_LABEL.get(key) ?? key;
    case "collector":
      return COLLECTOR_LABEL.get(key) ?? key;
    case "pmf":
      // D-611: the posture card's wording, never re-declared; ownLabel is prototype-safe.
      return ownLabel(PMF_LABEL, key);
    default:
      return key;
  }
}

/**
 * A State option: a served code with its served name reads `KS · Kansas`; a code
 * without a name, or one of the non-code members, reads as `valueLabel` would.
 */
export function stateValueLabel(
  code: string,
  names: Readonly<Record<string, string>>,
): string {
  const kind = GEO_KIND_LABEL.get(code);
  if (kind !== undefined) return kind;
  return Object.hasOwn(names, code) ? `${code} · ${names[code]}` : code;
}

// --- The disclosure line (PAR-05, D-624; UI-SPEC 5b) ---

/** One run of the disclosure sentence; `figure` runs render in the mono figure span. */
export interface DisclosureToken {
  text: string;
  figure: boolean;
}

export const DISCLOSURE_LEAD = "Never matched, because the condition could not be tested: ";

const DISCLOSURE_FIELD_PHRASE: ReadonlyMap<string, string> = new Map([
  ["pmf", "PMF"],
  ["mobile", "Mobile flag"],
  ["kismet_type", "Kismet type"],
]);

const DISCLOSURE_COLLECTOR_WORD: ReadonlyMap<string, string> = new Map([
  ["airodump", "airodump"],
  ["kismet", "Kismet"],
]);

/** Why a row-level (or pre-v3, or unparsed) unknown happened, per field. */
function disclosureCause(field: string, reason: string, collector: string): string {
  if (field === "pmf") return pmfCause(reason, collector === "kismet" ? "kismet" : "airodump");
  if (field === "mobile") return mobileCause(reason);
  return reason === "no_type" ? "no type recorded" : "evidence missing";
}

function plural(n: number, one: string, many: string): string {
  return n === 1 ? one : many;
}

function segmentTokens(seg: QueryDisclosureSegment): DisclosureToken[] {
  const phrase = DISCLOSURE_FIELD_PHRASE.get(seg.field) ?? seg.field;
  const word = DISCLOSURE_COLLECTOR_WORD.get(seg.collector) ?? seg.collector;
  if (seg.scope === "session") {
    const tail =
      seg.reason === seg.collector
        ? "not captured"
        : `unknown (${disclosureCause(seg.field, seg.reason, seg.collector)})`;
    return [
      { text: count(seg.sessions), figure: true },
      { text: ` ${word} ${plural(seg.sessions, "session", "sessions")}: ${phrase} ${tail}`, figure: false },
    ];
  }
  const rows = seg.rows ?? 0;
  return [
    { text: count(rows), figure: true },
    { text: ` ${plural(rows, "access point", "access points")} in `, figure: false },
    { text: count(seg.sessions), figure: true },
    {
      text: ` ${plural(seg.sessions, "session", "sessions")}: ${phrase} unknown (${disclosureCause(seg.field, seg.reason, seg.collector)})`,
      figure: false,
    },
  ];
}

function phraseList(fields: readonly string[]): string {
  const names = fields.map((f) => DISCLOSURE_FIELD_PHRASE.get(f) ?? f);
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/** The disclosure sentence as runs, so a component can set the figures in mono. */
export function disclosureTokens(d: QueryDisclosure): DisclosureToken[] {
  if (d.segments.length === 0) {
    return [{ text: `Every session in scope could test ${phraseList(d.fields)}.`, figure: false }];
  }
  const out: DisclosureToken[] = [{ text: DISCLOSURE_LEAD, figure: false }];
  d.segments.forEach((seg, i) => {
    if (i > 0) out.push({ text: "; ", figure: false });
    out.push(...segmentTokens(seg));
  });
  out.push({ text: ".", figure: false });
  return out;
}

/** The disclosure sentence as text; the Python twin is `report_copy.disclosure_line`. */
export function disclosureLine(d: QueryDisclosure): string {
  return disclosureTokens(d)
    .map((t) => t.text)
    .join("");
}
