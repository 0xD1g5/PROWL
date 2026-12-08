/**
 * Every word the Phase 19 cross-session comparison shows, as a named constant or builder,
 * plus the frontend's one status rank.
 *
 * Source: 19-UI-SPEC.md § Copywriting Contract. A component imports a string from here and
 * never writes one; `compare.test.ts` pins every sentence and runs a banned-phrase census
 * over every export.
 *
 * Drive labels, ESSIDs and session keys are untrusted capture text. They appear only inside
 * the fixed straight double quotes these builders supply, and a component renders them
 * through `CaptureText` (or `escapeCapture` for attributes and status text). Where a label is
 * a `CaptureText` element the sentence is also offered as fragments (prefix, middle, suffix
 * constants or a parts builder) so the component puts the element between them without
 * re-typing words; the test asserts the fragments around a label equal the plain builder.
 * Plurals are explicit; there is no "(s)". Figures go through `count()`.
 *
 * The reason and kind tables are `ReadonlyMap` lookups (T-19-13): a token from the server is
 * never used as an object key, so `constructor` or `__proto__` cannot walk the prototype. An
 * unknown comparability kind yields `null` (renders nothing, D-471) and an unknown reason
 * yields a fixed sentence or `null`, never the raw code.
 *
 * Special characters, by code point: ellipsis U+2026, middle dot U+00B7, plus-minus U+00B1,
 * right arrow U+2192, en dash U+2013, check mark U+2713, warning sign U+26A0, down arrow
 * U+2193, up arrow U+2191, left-right arrow U+2194.
 *
 * Phase 20 (D-503) adds the direction, radius, export, strip and report-section sentences
 * below the "Phase 20" banner. The report-facing subset is frozen in
 * `src/test/compare-copy-golden.json` and twinned in `backend/compare_copy.py`.
 */

import { count } from "./count.ts";
import type { CollectorKind } from "./collector.ts";
import { DEFAULT_RADIUS_M } from "./compareRadius.ts";
import { mobileCause, pmfCause } from "./fieldState.ts";

const ELLIPSIS = "…";
const DOT = "·";
const EN_DASH = "–";
const ARROW_DOWN = "↓";
const ARROW_UP = "↑";
const ARROW_BOTH = "↔";

const plural = (n: number, one: string, many: string): string =>
  `${count(n)} ${n === 1 ? one : many}`;

// --- Status rank (D-460, D-474): the frontend's one source ---

export type CompareStatusToken =
  | "gone"
  | "new"
  | "changed"
  | "not_re_surveyed"
  | "first_observed"
  | "persisting";

/** The display rank: gone, new, changed, not re-surveyed, first observed, persisting. */
export const STATUS_ORDER: readonly CompareStatusToken[] = [
  "gone",
  "new",
  "changed",
  "not_re_surveyed",
  "first_observed",
  "persisting",
];

export type BadgedStatus = Exclude<CompareStatusToken, "persisting">;

/** The statuses that earn a map badge: every status except persisting. */
export const BADGED_STATUSES: readonly BadgedStatus[] = STATUS_ORDER.filter(
  (s): s is BadgedStatus => s !== "persisting",
);

const STATUS_WORDS: ReadonlyMap<string, string> = new Map([
  ["persisting", "persisting"],
  ["changed", "changed"],
  ["gone", "gone"],
  ["not_re_surveyed", "not re-surveyed"],
  ["new", "new"],
  ["first_observed", "first observed"],
]);

const STATUS_MEANINGS: ReadonlyMap<string, string> = new Map([
  ["gone", "In the baseline, not seen later where a later track passed."],
  ["new", "Not in the baseline, where the baseline's track passed."],
  ["changed", "Security class changed between drives."],
  ["not_re_surveyed", "In the baseline, but no later drive checked its position."],
  ["first_observed", "Not in the baseline, but the baseline didn't check its position."],
  ["persisting", "Seen in the baseline and again later."],
]);

/** The word for a status token; a token this build does not know reads as "unclassified". */
export const statusWord = (status: string): string => STATUS_WORDS.get(status) ?? "unclassified";

/** The one-line meaning of a status; empty for an unknown token. */
export const statusMeaning = (status: string): string => STATUS_MEANINGS.get(status) ?? "";

// --- Drives and their letters (D-459) ---

export interface DriveRef {
  index: number;
  key: string;
  /** The served label; null when it is null or empty (callers then show the key in `<code>`). */
  label: string | null;
  letter: string;
  role: "baseline" | "comparison";
  /** The drive's collector family when served; words a PMF cause in the not-comparable line. */
  family?: CollectorKind | null;
}

/** Drive letters: the baseline is `B`, the comparison drives are `2` to `8`. */
export const driveLetter = (index: number): string => (index === 0 ? "B" : String(index + 1));

export interface DriveSource {
  session_key: string;
  label: string | null;
  role: "baseline" | "comparison";
  collector_kind?: CollectorKind | null;
}

/** One DriveRef per served session, in served (start) order. */
export const driveRefs = (sessions: readonly DriveSource[]): DriveRef[] =>
  sessions.map((s, index) => ({
    index,
    key: s.session_key,
    label: s.label === null || s.label === "" ? null : s.label,
    letter: driveLetter(index),
    role: s.role,
    family: s.collector_kind ?? null,
  }));

// --- Select bar ---

export const SELECT_COMPARE = `Compare${ELLIPSIS}`;
export const COMPARE_UNAVAILABLE_REASON = "Select 2 to 8 drives to compare.";

// --- Page frame ---

export const headingFor = (n: number): string => `Comparing ${plural(n, "drive", "drives")}`;
export const VIEW_MAP = "Comparison map";
export const VIEW_TABLE = "Comparison table";
export const titleFor = (n: number, view: "table" | "map"): string =>
  `Compare ${plural(n, "drive", "drives")} ${DOT} ${view === "map" ? "Map" : "Table"}`;

export const BASELINE = "Baseline";
export const THEN = "Then";
export const EARLIEST = " (earliest)";
export const BASELINE_REASON =
  "The earliest drive is always the baseline. To use another, compare a different set of drives.";
export const DRIVE_LINK_NETWORKS = "Networks";
export const DRIVE_LINK_MAP = "Map";
export const openNetworksName = (label: string): string => `Open "${label}" network table`;
export const openMapName = (label: string): string => `Open "${label}" map`;
export const DRIVE_SEPARATOR = ` ${DOT} `;

// --- Comparability (D-437, D-471, D-472) ---

export const radiusLine = (radiusM: number, isDefault: boolean): string =>
  `Coverage radius ${count(radiusM)} m${
    isDefault ? " (default)" : ` (default ${count(DEFAULT_RADIUS_M)} m)`
  }. ` +
  `Gone and new need the other drive's GPS track within ${count(radiusM)} m.`;

/** A sentence that begins with drive names: render `labels` through CaptureText, then `text`. */
export interface ComparabilityParts {
  /** The drives named, in served order. */
  labels: string[];
  /** The separators between consecutive labels (`labels.length - 1` of them). */
  separators: string[];
  /** The rest of the sentence, starting with the space or colon that follows the names. */
  text: string;
}

/** `A`, `A and B`, `A, B and C` as separators between n labels. */
export const nameSeparators = (n: number): string[] =>
  Array.from({ length: Math.max(0, n - 1) }, (_, i) => (i === n - 2 ? " and " : ", "));

const COLLECTOR_DIFFERS_HEAD = " used a different collector from the baseline.";
const COLLECTOR_DIFFERS_TAIL =
  " PMF is compared only where both drives hold a value, and security only by its normalised class." +
  " A security difference that one collector's record explains is not compared." +
  " Gone and new across collectors can reflect what each collector could hear, not only what changed.";

/**
 * The collector_differs body (D-578, D-632): the served collector-only fields named in one
 * vocabulary, joined `a, b and c`. A token this build has no word for is skipped; none served
 * drops the list clause. The builder never adds a field the server did not serve.
 */
const collectorDiffersText = (fields: readonly string[]): string => {
  const words = fields.flatMap((f) => {
    const w = FIELD_WORDS.get(f);
    return w === undefined ? [] : [w];
  });
  if (words.length === 0) return COLLECTOR_DIFFERS_HEAD + COLLECTOR_DIFFERS_TAIL;
  const seps = nameSeparators(words.length);
  const list = words.map((w, i) => w + (seps[i] ?? "")).join("");
  return `${COLLECTOR_DIFFERS_HEAD} Fields only one collector captures are not compared across them: ${list}.${COLLECTOR_DIFFERS_TAIL}`;
};

const COMPARABILITY_TEXT: ReadonlyMap<string, (n: number) => string> = new Map<string, (n: number) => string>([
  [
    "band_differs",
    () =>
      " captured different bands from the baseline. A network on a band a drive didn't capture can't be called gone or new there.",
  ],
  [
    "no_track",
    (n) =>
      n === 1
        ? " has no GPS track, so it can't confirm anything gone or new."
        : " have no GPS track, so they can't confirm anything gone or new.",
  ],
  [
    "no_route",
    (n) =>
      n === 1
        ? " has no GPS route, so it can't confirm anything gone or new. Its networks are still placed at Kismet's own GPS fixes."
        : " have no GPS route, so they can't confirm anything gone or new. Their networks are still placed at Kismet's own GPS fixes.",
  ],
  [
    "collector_differs",
    () => COLLECTOR_DIFFERS_HEAD + COLLECTOR_DIFFERS_TAIL,
  ],
  [
    "setup_differs",
    () =>
      " used a different capture setup from the baseline. Some differences may come from the setup, not the area.",
  ],
  [
    "bands_from_channels",
    (n) =>
      n === 1
        ? " recorded a channel list instead of a band setting, so its bands were worked out from the channels."
        : " recorded channel lists instead of a band setting, so their bands were worked out from the channels.",
  ],
  [
    "bands_not_recorded",
    (n) =>
      n === 1
        ? " didn't record which bands it captured, so a network it missed there can't be called gone or new."
        : " didn't record which bands they captured, so a network they missed there can't be called gone or new.",
  ],
  [
    "tz_default",
    () =>
      ": the time zone couldn't be read from the capture, so the default was used. Start times may be off by hours.",
  ],
]);

/**
 * The warning sentence for one comparability entry, or null: `coverage_radius` is rendered by
 * `radiusLine`, and a kind this build does not know renders nothing (D-471). `detail` is used only
 * by `setup_differs`: a non-empty detail is rendered inside the sentence (D-539). `fields` is used only
 * by `collector_differs` (D-632).
 */
export const comparabilitySentence = (
  kind: string,
  labels: readonly string[],
  detail?: string | null,
  fields?: readonly string[] | null,
): ComparabilityParts | null => {
  const text = COMPARABILITY_TEXT.get(kind);
  if (text === undefined) return null;
  const body =
    kind === "setup_differs" && detail
      ? ` used a different capture setup from the baseline (${detail}). Some differences may come from the setup, not the area.`
      : kind === "collector_differs"
        ? collectorDiffersText(fields ?? [])
        : text(labels.length);
  return { labels: [...labels], separators: nameSeparators(labels.length), text: body };
};

export const WARNING_GLYPH = "⚠";

// --- Headline (D-461) ---

export const headlineLeadIn = (of: number, ofLabel: string): string => `Of ${count(of)} ${ofLabel}:`;

export type RandomizedMode = "exclude" | "include" | "only";

const RANDOMIZED_CLAUSE: ReadonlyMap<string, string> = new Map([
  ["exclude", "counted apart and not shown."],
  ["include", "counted apart and shown with a randomized tag."],
  ["only", "counted apart. Only these are shown."],
]);

export const randomizedLine = (n: number, of: number, ofLabel: string, mode: string): string =>
  `Randomized: ${count(n)} of ${count(of)} ${ofLabel}, ${
    RANDOMIZED_CLAUSE.get(mode) ?? RANDOMIZED_CLAUSE.get("exclude")
  }`;

/** The disclosure line for explained security differences; null at 0 so nothing renders. */
export const securityExplainedLine = (n: number): string | null =>
  n === 0 ? null : `${plural(n, "security difference", "security differences")} explained by the collector, not compared.`;

export const RANDOMIZED_CAPTION = "Randomized";
export const RANDOMIZED_GROUP_NAME = "Randomized networks";
export const RANDOMIZED_CONTROL: ReadonlyArray<{ mode: RandomizedMode; label: string }> = [
  { mode: "exclude", label: "Hide" },
  { mode: "include", label: "Include" },
  { mode: "only", label: "Only" },
];
export const RANDOMIZED_TAG = "randomized";

export const SHOW_ALL_STATUSES = "Show all statuses";
export const countButtonName = (
  status: string,
  n: number,
  pressed: boolean,
  downgrades?: number,
): string => {
  const of =
    downgrades === undefined
      ? ""
      : `, of which ${count(downgrades)} ${downgrades === 1 ? "is a downgrade" : "are downgrades"}`;
  return pressed
    ? `Showing only ${statusWord(status)} networks, ${count(n)}${of}. Activate to show all`
    : `Show only ${statusWord(status)} networks, ${count(n)}${of}`;
};

export const statusAnnounce = (status: string | null, n: number): string =>
  status === null ? "Showing all statuses." : `Showing ${statusWord(status)} networks, ${count(n)}.`;

// --- Table toolbar and readout ---

const networks = (n: number): string => (n === 1 ? "network" : "networks");

/** The row readout. `status` is a token or null; the Hide clause names the randomized count. */
export const readout = (
  from: number,
  to: number,
  total: number,
  mode: string,
  status: string | null,
  randomizedCount: number,
): string => {
  const range = `${count(from)}${EN_DASH}${count(to)} of ${count(total)}`;
  const word = status === null ? "" : `${statusWord(status)} `;
  if (mode === "only") return `${range} ${word}randomized ${networks(total)}.`;
  if (mode === "include") return `${range} ${word}${networks(total)}, randomized included.`;
  return `${range} ${word}${networks(total)}. ${count(randomizedCount)} randomized not shown, counted apart.`;
};

export const CHIP_PREFIX = "1 network: ";
export const CHIP_BARE = "1 network";
export const SHOW_ALL_NETWORKS = "Show all networks";

export const HIDE_SELF = "Hide my own APs";

export const drivesColumnGroup = (n: number): string => `Drives (B to ${driveLetter(Math.max(0, n - 1))})`;
export const SEEN_IN_COLUMN = "Seen in";
export const seenOfCell = (seen: number, of: number): string => `${count(seen)} of ${count(of)}`;
export const seenInName = (label: string): string => `seen in ${label}`;
export const notSeenInName = (label: string): string => `not seen in ${label}`;
export const CELL_SEEN = "✓";
export const CELL_NOT_SEEN = DOT;

// --- Row detail (D-462, D-475) ---

export const SEEN = "seen";
export const seenChannel = (channel: string): string => `channel ${channel}`;
export const seenPower = (power: string): string => `${power} dBm`;
export const SEEN_SEPARATOR = ` ${DOT} `;
export const OPEN_IN_DRIVE = "Open in this drive";
export const openInDriveName = (bssid: string, label: string): string => `Open ${bssid} in "${label}"`;

const FIELD_WORDS: ReadonlyMap<string, string> = new Map([
  ["essid", "ESSID"],
  ["channel", "channel"],
  ["band", "band"],
  ["security", "security"],
  ["security_class", "security"],
  ["pmf", "PMF"],
  ["mobile", "Mobile flag"],
  ["kismet_type", "Kismet type"],
]);
export const VARIES_PREFIX = "Varies across drives: ";
/** The varies line, or null when no served field is one this build has a word for. */
export const variesLine = (fields: readonly string[]): string | null => {
  const words = fields.flatMap((f) => {
    const w = FIELD_WORDS.get(f);
    return w === undefined ? [] : [w];
  });
  return words.length === 0 ? null : `${VARIES_PREFIX}${words.join(", ")}`;
};

// --- Not comparable (D-625, UI-SPEC 6a) ---

export const NOT_COMPARABLE_PREFIX = "Not comparable: ";
/** D-635: the lead of the chosen observation's PMF and Mobile facts. Frontend-only copy. */
export const OBSERVED_FROM_PREFIX = "PMF and Mobile from: ";
export const FACT_PMF = "PMF";
export const FACT_MOBILE = "Mobile";

/** One drive whose value for a compared collector field could not be used. */
export interface NotComparableItem {
  field: string;
  /** The collector that cannot capture it (n/a), or the unknown reason. */
  reason: string;
  /** The drive's name as plain text. */
  drive: string;
  /** The drive's collector family, used to word a PMF cause; null or absent reads as airodump. */
  family?: CollectorKind | null;
}

/** One clause around its drive name: `lead`, then the drive of `items[index]`, then `tail`. */
export interface NotComparablePart {
  lead: string;
  index: number;
  tail: string;
}

const COLLECTOR_WORDS: ReadonlyMap<string, string> = new Map([
  ["airodump", "airodump"],
  ["kismet", "Kismet"],
]);

/** The security clause per reviewed category: lead, then the drive name, then tail. */
export const SECURITY_NOT_COMPARED_CLAUSES: ReadonlyMap<string, { lead: string; tail: string }> = new Map([
  [
    "airodump_no_beacon",
    {
      lead: "Security, because airodump heard no beacon from this network on ",
      tail: ", so it recorded no cipher or authentication",
    },
  ],
  [
    "kismet_no_beacon",
    { lead: "Security, because Kismet heard no frame that carries this network's security on ", tail: "" },
  ],
  [
    "kismet_sae_only",
    { lead: "Security, because Kismet recorded SAE only on ", tail: ", while airodump recorded both WPA3 and WPA2" },
  ],
  [
    "kismet_owe",
    { lead: "Security, because Kismet recorded this Enhanced Open (OWE) network as WPA3 on ", tail: "" },
  ],
  [
    "kismet_group_cipher_only",
    {
      lead: "Security, because Kismet recorded only a group cipher and no key management on ",
      tail: ", while airodump recorded the network as open",
    },
  ],
]);
export const SECURITY_NOT_COMPARED_FALLBACK_LEAD = "Security, explained by the collector on ";

const causeOf = (field: string, reason: string, collector: CollectorKind): string =>
  field === "pmf" ? pmfCause(reason, collector) : mobileCause(reason);

/** The clauses of the not-comparable line; an item for a field with no word is skipped. */
export const notComparableParts = (items: readonly NotComparableItem[]): NotComparablePart[] =>
  items.flatMap((item, index) => {
    if (item.field === "security_class") {
      const clause = SECURITY_NOT_COMPARED_CLAUSES.get(item.reason);
      return [{ lead: clause?.lead ?? SECURITY_NOT_COMPARED_FALLBACK_LEAD, index, tail: clause?.tail ?? "" }];
    }
    const word = FIELD_WORDS.get(item.field);
    if (word === undefined || (item.field !== "pmf" && item.field !== "mobile")) return [];
    const by = COLLECTOR_WORDS.get(item.reason);
    if (by !== undefined) return [{ lead: `${word} not captured by ${by} on `, index, tail: "" }];
    const cause = causeOf(item.field, item.reason, item.family === "kismet" ? "kismet" : "airodump");
    return [{ lead: `${word} unknown on `, index, tail: ` (${cause})` }];
  });

/** `Not comparable: <clause>; <clause>.`, or null when there is nothing to say. */
export const notComparableLine = (items: readonly NotComparableItem[]): string | null => {
  const parts = notComparableParts(items);
  if (parts.length === 0) return null;
  const clauses = parts.map((p) => `${p.lead}${items[p.index]?.drive ?? ""}${p.tail}`);
  return `${NOT_COMPARABLE_PREFIX}${clauses.join("; ")}.`;
};

export const SECURITY_CHANGED = "Security changed: ";
export const ARROW = " → ";
export const POSITION_FROM = "Position from: ";
export const NOT_PLACED = "Not placed on the map: no drive could position it.";

/** Absent from `by_session` or an unknown code: the fixed fallback, never an invented reason. */
export const PER_DRIVE_FALLBACK = "not seen; this status doesn't depend on this drive";

const PER_DRIVE_REASONS: ReadonlyMap<string, (radiusM: number, band?: string) => string> = new Map<
  string,
  (radiusM: number, band?: string) => string
>([
  ["covered", (r) => `not seen; its GPS track passed within ${count(r)} m`],
  ["track_gap", () => "not seen; GPS gap here, so not checked"],
  ["out_of_radius", (r) => `not seen; its track didn't pass within ${count(r)} m, so not checked`],
  [
    "band_not_captured",
    (_r, band) => `not seen; this drive didn't capture ${bandWords(band)}, so not checked`,
  ],
  ["no_track", () => "not seen; no GPS track, so not checked"],
]);

function bandWords(band: string | undefined): string {
  return band === undefined || band === "" ? "that band" : `${band} GHz`;
}

export const perDriveReason = (
  code: string | undefined,
  radiusM: number,
  band?: string,
): string => {
  const build = code === undefined ? undefined : PER_DRIVE_REASONS.get(code);
  return build === undefined ? PER_DRIVE_FALLBACK : build(radiusM, band);
};

const ROW_REASONS: ReadonlyMap<string, (radiusM: number, band?: string) => string> = new Map<
  string,
  (radiusM: number, band?: string) => string
>([
  [
    "covered",
    (r) => `Checked: the track of the drive that missed it passed within ${count(r)} m.`,
  ],
  ["track_gap", () => "Not checked: GPS gap near this position."],
  ["out_of_radius", (r) => `Not checked: no track passed within ${count(r)} m.`],
  ["band_not_captured", (_r, band) => `Not checked: a drive didn't capture ${bandWords(band)}.`],
  ["no_track", () => "Not checked: a drive has no GPS track."],
  ["no_position", () => "Not checked: no drive could place this network."],
  ["position_uncertain", () => "Not checked: the position is too uncertain."],
  ["band_unknown", () => "Not checked: the band is unknown."],
]);

/** The row-level reason sentence, or null for a code this build does not know. */
/**
 * The statuses whose row-level coverage reason is stated in words (D-462, D-469), in the table's
 * row detail and the map popup alike (WR-03: the two views never disagree).
 */
export const ROW_REASON_STATUSES: ReadonlySet<string> = new Set([
  "gone",
  "not_re_surveyed",
  "new",
  "first_observed",
]);

export const rowReason = (
  code: string,
  radiusM: number,
  band?: string,
  estMethod?: string | null,
): string | null => {
  // D-582: a covered verdict tested at a native Kismet position says so.
  if (code === "covered" && estMethod === "native_peak")
    return `Checked at a native Kismet position: the track of the drive that missed it passed within ${count(radiusM)} m.`;
  const build = ROW_REASONS.get(code);
  return build === undefined ? null : build(radiusM, band);
};

// --- Map legend (D-465..D-467, D-470) ---

export const STATUS_ON_MAP = "Status on this map";
export const HIDDEN = "hidden";
export const NO_BADGE = "no badge";
export const BADGE_NOTE =
  "A badge shows the most notable status at that point. Open it to see each network.";
export const CLUSTER_CHANGES_NOTE = "±N on a cluster: new, gone or changed networks inside.";
export const MAP_COUNTS_NOTE =
  "These count markers on this map. Networks that couldn't be placed are counted below.";
export const DRIVES = "Drives";
export const NO_GPS_TRACK = "no GPS track";
export const NOT_DRAWN = "Not drawn";
export const notDrawnLine = (unpositioned: number, ambiguous: number, placeholder: number): string =>
  `${count(unpositioned)} unpositioned ${DOT} ${count(ambiguous)} ambiguous ${DOT} ${count(placeholder)} placeholder`;
export const placedElsewhereLine = (n: number): string =>
  `${count(n)} ambiguous here placed from another drive`;
export const clusterChangesText = (n: number): string => `±${count(n)}`;
export const clusterChangesName = (n: number): string => `, ${count(n)} new, gone or changed`;

// --- Popup ---

export const SHOW_IN_TABLE = "Show in comparison table";

// --- Map notices ---

export const NO_TRACKS_NOTICE =
  "None of these drives has a GPS track, so there are no route lines and nothing can be called gone or new.";
export const HIGHLIGHT_PREFIX = "Highlighting ";
export const HIGHLIGHT_SUFFIX = "'s track.";
export const highlighting = (label: string): string => `${HIGHLIGHT_PREFIX}${label}${HIGHLIGHT_SUFFIX}`;
export const SHOWING_ALL_TRACKS = "Showing all tracks.";
export const ALL_STATUSES_HIDDEN =
  "All statuses are hidden. Tick one in the legend to show markers.";

// --- Empty and error states ---

export const emptyStatusHeading = (status: string): string =>
  `No ${statusWord(status)} networks in this comparison`;
export const EMPTY_STATUS_BODY = "Try another status, or show all statuses.";
export const EMPTY_ONLY_HEADING = "No randomized networks in these drives";
export const EMPTY_ONLY_BODY = "Switch Randomized to Hide or Include to see the other networks.";
export const EMPTY_ALL_HEADING = "No networks in these drives";
export const EMPTY_ALL_BODY =
  "None of the selected drives recorded a network. Pick other drives from the session list.";
/**
 * WR-04: the empty state under the BSSID chip. It never names the BSSID (the URL text is never
 * echoed); it names the filters that may hide the network and offers the chip's way back.
 */
export const EMPTY_BSSID_HEADING = "This network isn't in the current view";
export const emptyBssidBody = (filters: { status: string | null; randomized: string; hideSelf: boolean }): string => {
  const words: string[] = [];
  if (filters.status !== null) words.push(`only ${statusWord(filters.status)} networks`);
  if (filters.randomized === "exclude") words.push("randomized networks hidden");
  else if (filters.randomized === "only") words.push("only randomized networks");
  if (filters.hideSelf) words.push("your own APs hidden");
  if (words.length === 0) {
    return "No network in this comparison matches this link. Show all networks to see the whole comparison.";
  }
  const seps = nameSeparators(words.length);
  const list = words.map((w, i) => w + (seps[i] ?? "")).join("");
  return `The current filters may hide it: ${list}. Show all networks, or change the filters.`;
};
export const EMPTY_MAP_HEADING = "Nothing in this comparison could be placed on the map";
export const EMPTY_MAP_BODY = "The legend lists what each drive couldn't place.";
export const ERROR_COPY =
  "Couldn't load this comparison. Check that PROWL is still running, then try again.";

// --- Refusals (D-457) ---

export const DELETED_HEADING = "A drive in this comparison was deleted";
export const DELETED_INCLUDES_PREFIX = 'This comparison includes "';
export const DELETED_INCLUDES_MIDDLE = '", deleted ';
export const DELETED_INCLUDES_SUFFIX = ".";
export const deletedIncludes = (label: string, date: string): string =>
  `${DELETED_INCLUDES_PREFIX}${label}${DELETED_INCLUDES_MIDDLE}${date}${DELETED_INCLUDES_SUFFIX}`;
export const stillHere = (n: number): string =>
  `${count(n)} of the drives in this link ${n === 1 ? "is" : "are"} still here.`;
export const compareRemaining = (n: number): string => `Compare the remaining ${count(n)}`;
export const FEWER_THAN_TWO =
  "Fewer than two drives in this link are still here, so there is nothing to compare.";
export const SESSION_LIST = "Session list";
export const NOT_FOUND_HEADING = "Drive not found";

const ORDINALS = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth"];
/** The ordinal word for a zero-based drive index; digits past the eighth. */
export const ordinal = (index: number): string => ORDINALS[index] ?? `${count(index + 1)}th`;
export const notFoundBody = (ord: string): string =>
  `The ${ord} drive in this link isn't in this database. The link may come from another PROWL database.`;
export const CANNOT_SHOW_HEADING = "This comparison can't be shown";

// m11 (D-781): plain words for the setting a refusal names. A fixed lookup (T-30-02-01): an
// operand this table does not know gets the generic sentence and is never interpolated.
const REFUSAL_PLAIN: ReadonlyMap<string, string> = new Map([
  ["radius_m", "The coverage radius in this link is not one this comparison accepts."],
  ["scope.sessions", "The drives in this link can't be compared with each other."],
  ["randomized", "The randomized-address setting in this link is not one this comparison accepts."],
  ["sort", "The sort order in this link is not one this comparison accepts."],
  ["dir", "The sort direction in this link is not one this comparison accepts."],
  ["status", "The status filter in this link is not one this comparison accepts."],
]);
export const REFUSAL_PLAIN_GENERIC = "One of the settings in this link is not one this comparison accepts.";
export const refusalPlainSentence = (operand?: string): string =>
  (operand === undefined ? undefined : REFUSAL_PLAIN.get(operand)) ?? REFUSAL_PLAIN_GENERIC;

// --- Phase 20: direction, radius, export, strips and the report section (D-503) ---

const DIRECTION_WORDS: ReadonlyMap<string, string> = new Map([
  ["downgrade", "Downgrade"],
  ["upgrade", "Upgrade"],
  ["same_tier", "Same tier"],
]);
const DIRECTION_GLYPHS: ReadonlyMap<string, string> = new Map([
  ["downgrade", ARROW_DOWN],
  ["upgrade", ARROW_UP],
  ["same_tier", ARROW_BOTH],
]);

/** The word for a served security_direction; empty for null or an unknown token (D-488). */
export const directionWord = (direction: string | null): string =>
  direction === null ? "" : (DIRECTION_WORDS.get(direction) ?? "");
/** The glyph for a served security_direction; empty for null or an unknown token. */
export const directionGlyph = (direction: string | null): string =>
  direction === null ? "" : (DIRECTION_GLYPHS.get(direction) ?? "");

export const SECURITY_CHANGE_HEADER = "Security change";

/** The hidden accessible name of a change cell: `WPA2 to Open, downgrade`. */
export const changeName = (from: string, to: string, direction: string | null): string => {
  const word = directionWord(direction);
  return word === "" ? `${from} to ${to}` : `${from} to ${to}, ${word.toLowerCase()}`;
};

/** The headline clause after the changed figure: `(1 downgrade)`, `(12 downgrades)`. */
export const changedClauseParts = (downgrades: number): { figure: string; tail: string } => ({
  figure: count(downgrades),
  tail: downgrades === 1 ? "downgrade" : "downgrades",
});

export const changedClause = (downgrades: number): string => {
  const { figure, tail } = changedClauseParts(downgrades);
  return `(${figure} ${tail})`;
};

// Radius control (D-489..D-492, D-508)
export const RADIUS_CAPTION = "Coverage radius";
export const RADIUS_UNIT = "m";
export const RESET_RADIUS = "Reset to default";
export const USE_DEFAULT_RADIUS = "Use the default radius";
export const radiusDefaultNote = (isDefault: boolean): string =>
  isDefault ? "(default)" : `(default ${count(DEFAULT_RADIUS_M)} m)`;
export const radiusStopName = (radiusM: number, isDefaultStop: boolean): string =>
  `${count(radiusM)} m${isDefaultStop ? ", default" : ""}`;
export const customStopLabel = (radiusM: number): string => `${count(radiusM)} (custom)`;
export const customStopName = (radiusM: number): string => `${count(radiusM)} m (custom)`;
export const radiusNeed = (radiusM: number): string =>
  `Gone and new need the other drive's GPS track within ${count(radiusM)} m.`;
export const recomputingAt = (radiusM: number): string =>
  Number.isFinite(radiusM) ? `Recomputing at ${count(radiusM)} m${ELLIPSIS}` : `Recomputing${ELLIPSIS}`;
export const countsUpdatedAt = (radiusM: number): string => `Counts updated at ${count(radiusM)} m.`;

// Export (D-493..D-496)
export const EXPORT_CSV = "Export CSV";
export const EXPORTING = `Exporting${ELLIPSIS}`;
export const exportScope = (rows: number, radiusM: number): string =>
  `${plural(rows, "row", "rows")} ${DOT} radius ${count(radiusM)} m`;
export const exportDone = (rows: number, filename: string): string =>
  `Exported ${plural(rows, "row", "rows")} to ${filename}.`;
export const EXPORT_FAILED =
  "Couldn't export this comparison. Check that PROWL is still running, then try again.";

// Report section (D-498..D-501, D-510)
export const COMPARE_SECTION_HINT =
  "Compares the drives in the run's scope, with the earliest as the baseline. It needs 2 to 8 drives.";
export const RADIUS_SAVED_HINT = "Saved with the report. Every run uses this radius.";
export const OPEN_IN_COMPARISON_TABLE = "Open in comparison table";
export const SECURITY_CHANGES_HEADING = "Security changes";
export const CHANGES_HEADERS: readonly string[] = ["ESSID", "BSSID", "Change", "Direction"];
export const NO_SECURITY_CHANGES = "No network changed security between these drives.";
export const driveCountUnavailable = (n: number): string =>
  `This section needs 2 to 8 drives; this scope has ${count(n)}.`;
export const UNORDERED_PREFIX = '"';
export const UNORDERED_SUFFIX = `" has no start time, so the drives can't be put in order.`;
export const unorderedSentence = (label: string): string =>
  `${UNORDERED_PREFIX}${label}${UNORDERED_SUFFIX}`;
export const changesMore = (n: number): string =>
  `And ${count(n)} more. The comparison table filtered to changed lists every one and exports them as CSV.`;

export interface StripItem {
  status: string;
  count: number;
  downgrades?: number;
}

/** One headline strip as text; renders served figures only and derives nothing (D-461). */
export const stripText = (items: readonly StripItem[]): string =>
  items
    .map((i) => {
      const base = `${statusWord(i.status)} ${count(i.count)}`;
      return i.downgrades === undefined ? base : `${base} ${changedClause(i.downgrades)}`;
    })
    .join(` ${DOT} `);
