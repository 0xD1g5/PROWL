/**
 * The PQC posture page's copy and the view types its cards share (Phase 07.4, PQC-04 /
 * PQC-05; 07.4-UI-SPEC § Percent rule, § Page header, § Every State, § Copywriting
 * Contract, Component Inventory 20a).
 *
 * **It lays out server decisions only.** `queries.pqc_posture` decides every AP's bucket,
 * every count and every percentage, rounded by `queries._pct` against the denominator its
 * card states (D-192, D-193). Nothing here sums, divides or re-sorts a served figure:
 * `count` and `percent` are imported to FORMAT a number, never to derive one. A cell whose
 * served pct disagrees with count / denominator still renders the served pct.
 *
 * **Every string is UI-SPEC VERBATIM.** A paraphrase is a defect. A clause whose figure the
 * server did not send is DROPPED, never printed as `null`, `NaN` or `0` (D-182, D-194),
 * and a measured zero is shown as a zero.
 *
 * **No string here may imply decryptability or harvest** (D-188, D-189). The captured lead
 * is the only sentence that contains `harvested`, and only in the negative.
 *
 * Wire text is rendered by the caller as React TEXT. Keyed lookups go through
 * `Object.hasOwn`, so a wire value can never reach a prototype member (T-07.3-24), and a
 * tone name in a view object is resolved to a class by `PostureCard` through a fixed
 * lookup, never used as a class directly (T-06-24).
 *
 * **Report option (10.2-05, A-10.2-2).** Every card builder accepts `{ report: true }`,
 * which makes each row's link null and trims card 1's note to its rule sentence, so the
 * run view and the exported file carry the same posture copy with no links. Without the
 * option the output is byte-identical to the /pqc page.
 */

import type { PqcPosture, SessionCard } from "../api/types.ts";
import { count, percent } from "./count.ts";
import { escapeCapture } from "./captureText.ts";
import { CROSSCHECK_FLOOR_M } from "./crossCheck.ts";
import { sessionUrl } from "./crossView.ts";
import { notCapturedText } from "./fieldState.ts";
import { trackStatesLine, type TrackStatesLineView } from "./geo.ts";
import { localDateTime } from "./localDateTime.ts";
import { BACKFILL_COMMAND } from "./networkDetail.ts";
import { PQC_BUCKETS, pqcLabel } from "../table/pqcVocabulary.ts";
import { ownLabel } from "../table/vocabulary.ts";

// --- view types shared by the card builders (Plans 06-07) and PostureCard (Plan 08) ---

/**
 * One table cell. `kind` picks the rendering: `unknown` is an `UnknownValue` carrying
 * `title`; `lt` renders `visible` in an aria-hidden span beside the visually hidden
 * `spoken`; every other kind renders `visible` as text.
 */
export interface CellView {
  kind: "count" | "pct" | "lt" | "unknown" | "na" | "text";
  visible: string;
  spoken?: string;
  title?: string;
}

/**
 * One table row. `chipBucket` is a server bucket name for `PqcChip`, or null. `bar.tone`
 * is a `PqcChip` tone name (`danger` | `warning` | `outline` | `success` | `neutral` |
 * `ink-muted`), resolved to a class by `PostureCard` through `Object.hasOwn`.
 */
export interface RowView {
  key: string;
  label: string;
  indent: boolean;
  chipBucket: string | null;
  link: { to: string; srSuffix: string; title: string } | null;
  cells: CellView[];
  bar: { tone: string; pct: number; count: number } | null;
  group: 1 | 2;
  foot: boolean;
  /** The row header's `title` (card 8's group rows), absent when the row has none. */
  title?: string;
}

/** One headline stat: a label, a value, an optional sub-line. */
export interface StatView {
  label: string;
  value: string;
  sub: string | null;
  display: boolean;
}

/** Everything `PostureCard` lays out, in order; it renders only what this holds. */
export interface CardView {
  key: string;
  title: string;
  denominator: string;
  context: TrackStatesLineView | null;
  stats: StatView[];
  composite: { bucket: string; tone: string; count: number }[] | null;
  columns: { label: string; numeric: boolean; bar: boolean }[];
  rows: RowView[];
  notes: string[];
  /**
   * The not-parsed paragraph. `lead` replaces the default "not parsed" word where the card
   * does not apply to the collector at all (n/a, never a zero).
   */
  notParsed: { title: string; text: string; lead?: string } | null;
  scrolls: boolean;
}

// --- § Percent rule (D-193, Pitfall 9) ---

const UNKNOWN_GLYPH = "—";
const NO_PERCENTAGE_TITLE = "the server returned no percentage for this row";
const NO_SHARE_TITLE = "no share: the denominator for this column is 0 in this session";

/**
 * One percentage cell from a SERVED pct. `count` decides only the `<0.1%` arm and
 * `denominator` decides only the no-share arm and the `<0.1%` title; neither is ever
 * divided. Never `0.0% of 0`: a 0 denominator is the no-share arm whatever was served
 * (the server sends null there, D-204).
 */
export function pctCell(
  pct: number | null,
  rowCount: number | null,
  denominator: number,
): CellView {
  // D-204: the server sends null for a 0 denominator, so that arm is checked FIRST and
  // its title says why there is no share rather than blaming a missing figure.
  if (denominator === 0) {
    return { kind: "unknown", visible: UNKNOWN_GLYPH, title: NO_SHARE_TITLE };
  }
  if (pct === null) {
    return { kind: "unknown", visible: UNKNOWN_GLYPH, title: NO_PERCENTAGE_TITLE };
  }
  if (pct === 0 && rowCount !== null && rowCount > 0) {
    return {
      kind: "lt",
      visible: "<0.1%",
      spoken: "less than 0.1 percent",
      title:
        `${count(rowCount)} of ${count(denominator)}: ` +
        "more than zero, less than 0.1% after rounding",
    };
  }
  return { kind: "pct", visible: percent(pct) };
}

// --- § Page header, toolbar, notes ---

export const NAV_LABEL = "PQC posture";
export const VIEW_POSTURE_LINK = "View PQC posture";
export const VIEW_TABLE_LINK = "View network table";
// D-294: the network table's toolbar link to the same session's route map. The session
// card's own map link reads `View map` and is unchanged (11-14 records the UI-SPEC correction).
export const VIEW_MAP_LINK = "View route map";
export const SESSION_LABEL = "Session";

export const CONTEXT_TITLE =
  "Every card counts every access point heard in this session, your own included, so two " +
  "sessions of the same route can be compared card by card.";

/**
 * `{N} access points in this session · includes {self} of your own APs` (D-195, D-201).
 * The server always sends `self_aps`; read as `unknown` ON PURPOSE (IN-05, `methodNote`'s
 * idiom), so a missing or non-numeric value drops the clause (D-182) rather than printing
 * `null` or `NaN`. A measured 0 is shown.
 */
export function contextLine(p: PqcPosture): { text: string; title: string } {
  const noun = p.aps === 1 ? "access point" : "access points";
  const head = `${count(p.aps)} ${noun} in this session`;
  const self: unknown = p.self_aps;
  const text =
    typeof self === "number" ? `${head} · includes ${count(self)} of your own APs` : head;
  return { text, title: CONTEXT_TITLE };
}

/** `PQC posture · {localDateTime}`, or `PQC posture` when no start time is known (D-09). */
export function subline(localStart: string | null): string {
  return localStart === null ? NAV_LABEL : `${NAV_LABEL} · ${localDateTime(localStart)}`;
}

const METHOD_LEAD =
  "Percentages are computed by the server: each count divided by the denominator its card " +
  "states, rounded to one decimal place. They are not adjusted to add up to 100, and a count " +
  "above zero that rounds below 0.1% shows as <0.1%. Computed under PROWL's current rule:";

/** `{WPA_RULE}` keyed by the served flag; an absent flag drops the sentence. */
const WPA_RULE: Record<string, string> = {
  true: "WPA with no advertised cipher counts as broken today.",
  false: "WPA with no advertised cipher counts as unknown.",
};

/**
 * The method note (D-193, D-195, OQ-6). The WPA sentence and the allowlist sentence are
 * each dropped when the server did not send their figure; the `title` is
 * `Rounding: {rounding}` with the server's sentence verbatim, null when absent.
 */
export function methodNote(p: PqcPosture): { text: string; title: string | null } {
  const parts = [METHOD_LEAD];
  const flag: unknown = p.wpa_without_cipher_is_broken;
  if (typeof flag === "boolean" && Object.hasOwn(WPA_RULE, String(flag))) {
    parts.push(WPA_RULE[String(flag)]);
  }
  const allowlist: unknown = p.pqc_safe_allowlist_size;
  if (typeof allowlist === "number") {
    const noun = allowlist === 1 ? "key establishment" : "key establishments";
    parts.push(`PROWL's post-quantum allowlist holds ${count(allowlist)} ${noun}.`);
  }
  const rounding: unknown = p.rounding;
  const title = typeof rounding === "string" && rounding !== "" ? `Rounding: ${rounding}` : null;
  return { text: parts.join(" "), title };
}

/** The pre-7.1 notice (D-194), shown when the session's beacons are `not_parsed`. */
export const NOT_PARSED_NOTICE =
  "This session's beacon frames were not parsed, so every verdict here comes from " +
  "airodump's CSV summary, and the PMF and captured-frame cards show not parsed. Run " +
  `${BACKFILL_COMMAND} with this session's folder to read them; some counts may change ` +
  "when they are.";

/**
 * Kismet posture copy (D-580, UI-SPEC Component 10), operator-locked. A Kismet session is
 * decided from Kismet's per-network security record, and beacon-level detail is not part
 * of a Kismet capture, so none of these sentences names airodump's CSV or a beacon count.
 * Chosen by the payload's `collector_kind`; the Python twins are `backend/report_copy.py`
 * and `backend/report_posture.py`, pinned by the report copy golden.
 */
export const KISMET_NOT_PARSED_NOTICE =
  "This is a Kismet session, so every verdict here comes from Kismet's security record for " +
  "each network. It was ingested before PROWL stored PMF, so the PMF card reads not parsed; " +
  "re-ingest it with --replace to fill it in. Key-exchange frames are not part of a Kismet " +
  "capture, so the captured-frame card reads n/a.";
export const KISMET_EXPOSURE_LEAD =
  "What the access points in this session advertised, as Kismet's security record states " +
  "it. Advertised exposure is a property of each network's configuration, not of any " +
  "traffic that was captured.";
export const KISMET_DOWNGRADE_NOTE =
  "This is a Kismet session, so this count comes from Kismet's security record alone.";
export const KISMET_LEGACY_NOTE =
  "This is a Kismet session, so TKIP is counted from Kismet's security record alone.";
/**
 * The Kismet session ingested before PROWL read PMF: the only Kismet card 7 that still
 * says it was not read (its figures stay null, never 0). The `--replace` remedy is the
 * re-ingest command.
 */
export const KISMET_PMF_NOT_PARSED_TITLE = "PMF not read for this session";
export const KISMET_PMF_NOT_PARSED =
  "This Kismet session was ingested before PROWL read PMF from Kismet, so PMF is unknown " +
  "for every access point here, not zero. Re-ingest it with --replace to read it.";
/** The notice on a Kismet session whose card 7 was read from Kismet's SSID record. */
export const KISMET_PMF_NOTICE =
  "This is a Kismet session, so every verdict here comes from Kismet's security record for " +
  "each network, and PMF comes from its advertised SSID record. Key-exchange frames are not " +
  "part of a Kismet capture, so the captured-frame card reads n/a.";
/** The captured-frame card on a Kismet session: not applicable, not a zero. */
export const KISMET_CAPTURED_NA =
  "Key-exchange frames are not part of a Kismet capture, so this card does not apply to a " +
  "Kismet session. It is not a zero.";
/** Card 7 on a Kismet session read with PMF (its source on the wire is the SSID record). */
export const KISMET_PMF_BASIS_NOTE =
  "These figures come from Kismet's advertised SSID record for each access point (its MFP " +
  "required and supported flags), not from a beacon. Open, WEP and WPA1-only networks carry " +
  "no PMF, so they are listed as unknown rather than counted as not offered.";
/** D-598 (with D-573): the Kismet `not_placed` state-group row. */
export const KISMET_NOT_PLACED_LABEL = "Not located: Kismet recorded no strongest-signal fix";
export const KISMET_NOT_PLACED_TITLE =
  "Kismet recorded no strongest-signal fix for these access points, so there is no " +
  "position to attribute. Their packets are not used to place them.";

/** 24-15 addendum: the states card denominator and note for a Kismet session (native placement). */
export const KISMET_STATES_DENOMINATOR = (aps: string): string =>
  `Every one of the ${aps} access points in this session, by where its position falls ` +
  "(Kismet's strongest-signal fix; its accuracy is unknown). An access point without a " +
  "position is counted on its own row, never placed in the nearest state.";
/**
 * The with-route states note. The geo verdict widens its tolerance by the access point's
 * track cross-check radius (D-59 mirror, plan 26-06; plan 26-12 supersedes the old note that
 * claimed no radius exists). The floor is the twin of backend.crosscheck.FLOOR_M.
 */
export const KISMET_STATES_NOTE =
  "States are decided offline against the Census boundary file bundled with PROWL, from each " +
  "access point's native Kismet position and a small tolerance, widened by the access " +
  "point's track cross-check radius: how far Kismet's fixes sat from the independent track " +
  `recorder, never less than ${CROSSCHECK_FLOOR_M} m. The line above lists the states the ` +
  "GPS track itself crossed.";
/**
 * FE-CR-01 (24-26): the states card note on a Kismet session whose `track_states.kind` is
 * `no_track`. There is no route, so the line above lists no states; the with-route
 * KISMET_STATES_NOTE would claim it lists the states the GPS track crossed. With no route the
 * tolerance is widened by the floor radius alone (plan 26-12).
 */
export const KISMET_STATES_NOTE_NO_ROUTE =
  "States are decided offline against the Census boundary file bundled with PROWL, from each " +
  "access point's native Kismet position and a small tolerance, widened by the " +
  `${CROSSCHECK_FLOOR_M} m floor radius. No GPS route was ingested, so no position was ` +
  "cross-checked against a track and the line above lists no states.";
/**
 * FE-CR-01 (24-26, defensive): the label and title of a `no_track` group row on a Kismet
 * posture. Kismet places an AP at its own fix, so the airodump "places no access point"
 * sentence would be false; the server stops sending this row for Kismet in 24-29.
 */
export const KISMET_NO_TRACK_ROW_LABEL =
  "Not attributed: no state was served for these access points";
export const KISMET_NO_TRACK_ROW_TITLE =
  "No state was served for these access points. Kismet places an access point at its own " +
  "GPS fix, not from a GPS route, so a missing route does not mean it was not placed. Every " +
  "access point is still counted on the other cards.";

/** True when the served posture is a Kismet session's (plan 24-13 `collector_kind`). */
function isKismet(p: PqcPosture): boolean {
  return p.collector_kind === "kismet";
}

/** True when card 7 was read from Kismet's advertised SSID record (the served source). */
function isKismetPmf(p: PqcPosture): boolean {
  return p.pmf.source === "kismet_ssid_record" && p.pmf.state !== NOT_PARSED;
}

/** The not-parsed notice for this posture's collector family. */
export function notParsedNotice(p: PqcPosture): string {
  if (!isKismet(p)) return NOT_PARSED_NOTICE;
  return isKismetPmf(p) ? KISMET_PMF_NOTICE : KISMET_NOT_PARSED_NOTICE;
}

/** D-202: one constant shared by card 7 and the captured card. */
export const TRUNCATED_NOTE =
  "This session's beacon capture file ends early (truncated), so these figures come only " +
  "from what was read before it ends and may be partial.";

/**
 * CR-01 (A-07.4-9): one constant shared by card 7 and the captured card, shown when a
 * capture file of the session was not read at all, so its frames were never counted.
 */
export const UNREAD_NOTE =
  "Some of this session's beacon capture files could not be read, so these figures come " +
  "only from the files that were read and may be partial.";

/** The partial-read notes of card 7 and the captured card, in UI-SPEC order. */
function partialNotes(p: PqcPosture): string[] {
  return [
    ...(p.truncated === true ? [TRUNCATED_NOTE] : []),
    ...(p.unread_caps === true ? [UNREAD_NOTE] : []),
  ];
}

export const EXPOSURE_HEADING = "Advertised exposure";
export const EXPOSURE_LEAD =
  "What the access points in this session advertised in their beacons and in airodump's " +
  "summary of them. Advertised exposure is a property of each network's configuration, not " +
  "of any traffic that was captured.";

/**
 * The exposure lead for the posture(s) it introduces. A side-by-side report shares one
 * lead between two sessions, so the Kismet lead is used only when every posture shown is
 * Kismet's; any airodump side keeps the inherited lead, byte-identical.
 */
export function exposureLead(...ps: PqcPosture[]): string {
  return ps.length > 0 && ps.every(isKismet) ? KISMET_EXPOSURE_LEAD : EXPOSURE_LEAD;
}

export const CAPTURED_HEADING = "Captured key-exchange material";
/** The D-188 disclaimer: the only sentence on the page that may contain `harvested`. */
export const CAPTURED_LEAD =
  "What this session's capture file actually holds, counted frame by frame. This is a " +
  "different question from the cards above: advertised exposure is not evidence that any " +
  "traffic was harvested.";

// --- § Every State: empty states ---

export const NO_SESSIONS_HEADING = "No sessions to assess yet";
export const NO_SESSIONS_BODY =
  "PQC posture is worked out per session from its capture. Upload a session on the Sessions " +
  "page to see its posture here.";
export const GO_TO_SESSIONS = "Go to sessions";

/** WR-04 (A-07.4-13): `/sessions/{not a number}/pqc` names no session; no request is made. */
export const INVALID_ID_HEADING = "This address names no session";
export const INVALID_ID_BODY =
  "The session id in this address is not a number, so there is no posture to show. Go back " +
  "to the session list to choose a session.";

export const ZERO_AP_HEADING = "This session holds no access points";
export const ZERO_AP_BODY =
  "Nothing was captured in this session, so there is no posture to show. Choose another " +
  "session above.";

/** The report's zero-AP body (A-10.2-2, A-10.2-3): no page to choose another session on. */
export const REPORT_ZERO_AP_BODY =
  "Nothing was captured in this session, so there is no posture to show.";

/** A selector option: `{name} · {localDateTime}`, or `{name}` alone when unknown (D-09). */
export function selectorOption(card: Pick<SessionCard, "name" | "local_start">): string {
  // D-369/D-370: an <option> cannot hold elements, so the name is escaped, not bdi-isolated.
  const name = escapeCapture(card.name);
  return card.local_start === null ? name : `${name} · ${localDateTime(card.local_start)}`;
}

// --- Card builders, advertised exposure 1-5 (07.4-06; UI-SPEC § Card 1 .. § Card 5) ---
//
// Every builder takes the served payload and returns a `CardView`. Rows are laid out in
// the order the server sent them and never re-sorted; every figure goes through
// `count()` or `pctCell()`; every label is looked up by the server's own key through
// `ownLabel` (`Object.hasOwn`), so an unknown key renders as itself (T-07.4-22).

const NO_FIGURE_TITLE = "the server returned no figure for this row";

/** A served count, or `UnknownValue` when the server sent none (D-182). */
function countCell(n: number | null): CellView {
  return n === null
    ? { kind: "unknown", visible: UNKNOWN_GLYPH, title: NO_FIGURE_TITLE }
    : { kind: "count", visible: count(n) };
}

/** The visible text of a served pct, or null when its cell is an `UnknownValue`. */
function pctText(pct: number | null, rowCount: number | null, denominator: number): string | null {
  const cell = pctCell(pct, rowCount, denominator);
  return cell.kind === "unknown" ? null : cell.visible;
}

/** `{p} of all access points`, dropped (null) when the pct cannot be shown. */
function ofAllSub(pct: number | null, rowCount: number | null, aps: number): string | null {
  const text = pctText(pct, rowCount, aps);
  return text === null ? null : `${text} of all access points`;
}

/** A row bar from a served pct; none when the served count is 0 or absent. */
function rowBar(tone: string, pct: number | null, n: number | null): RowView["bar"] {
  return n === null || n === 0 || pct === null ? null : { tone, pct, count: n };
}

function row(fields: Partial<RowView> & Pick<RowView, "key" | "label" | "cells">): RowView {
  return {
    indent: false,
    chipBucket: null,
    link: null,
    bar: null,
    group: 1,
    foot: false,
    ...fields,
  };
}

const col = (label: string, numeric: boolean, bar = false) => ({ label, numeric, bar });
const BAR_COLUMN = col("", false, true);

/**
 * Each bucket's tone NAME, mirroring `PqcChip`'s palette (UI-SPEC § Bucket palette). Data,
 * not a class: `PostureCard` resolves it. Plan 09 asserts it agrees with `PQC_TONE`.
 */
export const BUCKET_TONE: Record<string, string> = {
  broken_today: "danger",
  quantum_vulnerable: "warning",
  quantum_weakened: "outline",
  pqc_safe: "success",
  unknown: "neutral",
};

/** An unknown bucket's tone falls back to neutral, never to a wire string. */
const bucketTone = (bucket: string): string =>
  Object.hasOwn(BUCKET_TONE, bucket) ? BUCKET_TONE[bucket] : "neutral";

/** Card 1 note A and card 2 note C (WR-04), shown only when the allowlist is empty. */
const ALLOWLIST_EMPTY_NOTE =
  "No access point can be PQC-safe yet: PROWL's allowlist of post-quantum key " +
  "establishments is empty, because no deployed Wi-Fi key establishment qualifies today.";

const BUCKETS_NOTE_LINK_SENTENCE = "Each count opens the network table filtered to that bucket.";
const BUCKETS_NOTE_RULE_SENTENCE =
  "The buckets come from the same rule as the table's PQC column.";

/**
 * Build options (10.2-05, A-10.2-2). `report: true` yields `link: null` on every row and
 * drops card 1's drill-down sentence, so the run view and the exported file share one
 * copy with no app links (R-10.2-7). Omitted, every card is byte-identical to /pqc.
 */
export type CardOptions = { report: true } | { report?: false; sessionKey: string | null };

/** Card 1: Post-quantum buckets (D-187.1, D-186), the page's one drill-down. */
export function bucketsCard(p: PqcPosture, options: CardOptions): CardView {
  const served = (bucket: string) => p.buckets.find((b) => b.bucket === bucket);
  const stat = (bucket: string): StatView[] => {
    const b = served(bucket);
    return b === undefined
      ? []
      : [
          {
            label: pqcLabel(bucket),
            value: count(b.count),
            sub: ofAllSub(b.pct, b.count, p.aps),
            display: true,
          },
        ];
  };
  const rows = p.buckets.map((b) => {
    const label = pqcLabel(b.bucket);
    return row({
      key: b.bucket,
      label,
      chipBucket: b.bucket,
      link: options.report
        ? null
        : {
            to: sessionUrl(
              p.session_id,
              "networks",
              new URLSearchParams({ pqc: b.bucket }),
              options.sessionKey,
            ),
            srSuffix: ` ${label} access points: open the network table filtered to this bucket`,
            title: `Open the network table filtered to ${label}`,
          },
      cells: [countCell(b.count), pctCell(b.pct, b.count, p.aps)],
    });
  });
  const notes = p.pqc_safe_allowlist_size === 0 ? [ALLOWLIST_EMPTY_NOTE] : [];
  return {
    key: "buckets",
    title: "Post-quantum buckets",
    denominator:
      `Every one of the ${count(p.aps)} access points in this session is in exactly one ` +
      "bucket. Unknown is counted, never dropped.",
    context: null,
    stats: [...stat("quantum_vulnerable"), ...stat("broken_today")],
    composite: p.buckets
      .filter((b) => b.count > 0)
      .map((b) => ({ bucket: b.bucket, tone: bucketTone(b.bucket), count: b.count })),
    columns: [col("Bucket", false), col("Access points", true), col("% of all", true)],
    rows,
    notes: [
      ...notes,
      options.report
        ? BUCKETS_NOTE_RULE_SENTENCE
        : `${BUCKETS_NOTE_LINK_SENTENCE} ${BUCKETS_NOTE_RULE_SENTENCE}`,
    ],
    notParsed: null,
    scrolls: false,
  };
}

/** Card 2's axis rows, keyed by the server's vocabulary. */
const AXIS_LABEL: Record<string, string> = {
  public_key: "Public-key: Shor's algorithm applies",
  symmetric_only: "Symmetric only (PSK): Grover's algorithm halves the key",
  post_quantum: "Post-quantum (on PROWL's allowlist)",
  already_broken: "Already broken today",
  not_established: "Not established (unknown)",
};

/** Each axis row's fill: the bucket it relabels (UI-SPEC § Non-bucket fills). */
const AXIS_TONE: Record<string, string> = {
  public_key: "warning",
  symmetric_only: "outline",
  post_quantum: "success",
  already_broken: "danger",
  not_established: "neutral",
};

/** Card 2's public-key family sub-rows, keyed by the server's vocabulary. */
const FAMILY_LABEL: Record<string, string> = {
  sae_transition: "SAE and PSK (transition)",
  sae_only: "SAE only",
  ieee8021x: "802.1X (Enterprise)",
  owe: "OWE",
  other_public_key: "Other public-key (DPP, FILS and others)",
};

/** Family sub-rows are all quantum-vulnerable by the rule, so all take the warning fill. */
const FAMILY_TONE = "warning";

/** Card 2: Key establishment (D-187.2), with the public-key family sub-rows. */
export function keyEstablishmentCard(p: PqcPosture): CardView {
  const ke = p.key_establishment;
  const families = ke.families.map((f) =>
    row({
      key: `family:${f.key}`,
      label: ownLabel(FAMILY_LABEL, f.key),
      indent: true,
      cells: [countCell(f.count), pctCell(f.pct, f.count, p.aps)],
      bar: rowBar(FAMILY_TONE, f.pct, f.count),
    }),
  );
  const rows: RowView[] = [];
  let placed = false;
  for (const r of ke.rows) {
    const tone = Object.hasOwn(AXIS_TONE, r.key) ? AXIS_TONE[r.key] : "neutral";
    rows.push(
      row({
        key: r.key,
        label: ownLabel(AXIS_LABEL, r.key),
        cells: [countCell(r.count), pctCell(r.pct, r.count, p.aps)],
        bar: rowBar(tone, r.pct, r.count),
      }),
    );
    if (r.key === "public_key") {
      rows.push(...families);
      placed = true;
    }
  }
  if (!placed) rows.push(...families);
  const pk = ke.rows.find((r) => r.key === "public_key");
  return {
    key: "key_establishment",
    title: "Key establishment",
    denominator:
      `How each of the ${count(p.aps)} access points in this session establishes its keys. ` +
      "Shor's algorithm breaks a public-key exchange outright; Grover's algorithm only " +
      "halves the strength of a symmetric key.",
    context: null,
    stats:
      pk === undefined
        ? []
        : [
            {
              label: "Public-key key establishment",
              value: count(pk.count),
              sub: ofAllSub(pk.pct, pk.count, p.aps),
              display: false,
            },
          ],
    composite: null,
    columns: [
      col("Key establishment", false),
      col("Access points", true),
      col("% of all", true),
      BAR_COLUMN,
    ],
    rows,
    notes: [
      "Public-key access points are split by family in the order shown, each counted once: " +
        "one advertising SAE and PSK is counted under SAE and PSK only.",
      "An access point that is broken today is counted under Already broken, whatever key " +
        "establishment it also advertises.",
      ...(p.pqc_safe_allowlist_size === 0 ? [ALLOWLIST_EMPTY_NOTE] : []),
    ],
    notParsed: null,
    scrolls: false,
  };
}

/** Card 3's rows, keyed by the server's vocabulary. */
const DOWNGRADE_LABEL: Record<string, string> = {
  sae_transition: "SAE and PSK (transition)",
  sae_only: "SAE without PSK",
};

const NOT_PARSED = "not_parsed";

/** Card 3's foot-row `% of SAE-advertising` cell: the row is that denominator (IN-02). */
const SAE_DENOMINATOR_CELL: CellView = {
  kind: "na",
  visible: "n/a",
  spoken: "not applicable",
  title: "this row is the SAE-advertising denominator itself",
};

/**
 * Card 3: Downgrade surface (D-187.3, D-205). The SAE subset is every access point that
 * advertises SAE, whatever its bucket. Two % columns, so no row bar (R-07.4-3).
 */
export function downgradeCard(p: PqcPosture): CardView {
  const d = p.downgrade;
  const share = pctText(d.sae_pct_of_all, d.sae, p.aps);
  const denominator =
    d.sae === 0
      ? "No access point in this session advertises SAE, so there is no transition network to count."
      : share === null
        ? `Counted among the ${count(d.sae)} access points that advertise SAE.`
        : `Counted among the ${count(d.sae)} access points that advertise SAE, which are ` +
          `${share} of the ${count(p.aps)} in this session.`;
  const rows = d.rows.map((r) =>
    row({
      key: r.key,
      label: ownLabel(DOWNGRADE_LABEL, r.key),
      cells: [
        countCell(r.count),
        pctCell(r.pct_of_subset, r.count, d.sae),
        pctCell(r.pct_of_all, r.count, p.aps),
      ],
    }),
  );
  // The foot row IS the SAE-advertising denominator, so its share of itself is a known
  // `n/a` (IN-02), never computed (D-193) and never an UnknownValue blaming the server.
  // With no SAE advertiser the column's no-share arm still applies.
  rows.push(
    row({
      key: "sae",
      label: "All SAE-advertising",
      foot: true,
      cells: [
        countCell(d.sae),
        d.sae === 0 ? pctCell(null, 0, 0) : SAE_DENOMINATOR_CELL,
        pctCell(d.sae_pct_of_all, d.sae, p.aps),
      ],
    }),
  );
  const t = d.rows.find((r) => r.key === "sae_transition");
  const stats: StatView[] = [];
  if (t !== undefined && t.count !== null) {
    const clauses = [
      pctText(t.pct_of_subset, t.count, d.sae),
      pctText(t.pct_of_all, t.count, p.aps),
    ];
    const parts: string[] = [];
    if (clauses[0] !== null) parts.push(`${clauses[0]} of SAE-advertising`);
    if (clauses[1] !== null) parts.push(`${clauses[1]} of all access points`);
    stats.push({
      label: "Advertise SAE and PSK",
      value: count(t.count),
      sub: parts.length === 0 ? null : parts.join(" · "),
      display: false,
    });
  }
  const notes = [
    "A transition network accepts both SAE (WPA3) and PSK (WPA2) clients, so a client can " +
      "join on the PSK path, which has no forward secrecy. Every access point that advertises " +
      "SAE is counted here, whatever its bucket on the first card. SAE is a public-key " +
      "exchange, so such an access point is quantum-vulnerable unless it offers no recognised " +
      "cipher that is not already broken, in which case it is counted as broken today or " +
      "unknown.",
  ];
  if (p.beacons === NOT_PARSED) {
    notes.push(
      isKismet(p)
        ? KISMET_DOWNGRADE_NOTE
        : "This session's beacons were not parsed, so this count comes from airodump's CSV " +
            "summary alone.",
    );
  }
  return {
    key: "downgrade",
    title: "Downgrade surface (WPA3 transition)",
    denominator,
    context: null,
    stats,
    composite: null,
    columns: [
      col("Access points", false),
      col("Count", true),
      col("% of SAE-advertising", true),
      col("% of all", true),
    ],
    rows,
    notes,
    notParsed: null,
    scrolls: false,
  };
}

/** Card 4's rows, keyed by the server's vocabulary. */
const LEGACY_LABEL: Record<string, string> = {
  tkip_any: "TKIP, anywhere (pairwise or group)",
  tkip_only: "TKIP only: broken today",
  tkip_beside: "TKIP beside a stronger cipher",
  tkip_group_only: "TKIP as the group cipher only",
  wep: "WEP",
};

/** The TKIP sub-rows, indented under `TKIP, anywhere`. */
const LEGACY_SUB_ROWS = new Set(["tkip_only", "tkip_beside", "tkip_group_only"]);

/** A cipher offered beside a non-broken one is not a bucket (UI-SPEC § Non-bucket fills). */
const LEGACY_TONE = "ink-muted";

/** Card 4: Legacy ciphers (D-187.4), over all APs. */
export function legacyCard(p: PqcPosture): CardView {
  const rows = p.legacy_ciphers.rows;
  const stat = (key: string, label: string): StatView[] => {
    const r = rows.find((x) => x.key === key);
    return r === undefined
      ? []
      : [{ label, value: count(r.count), sub: ofAllSub(r.pct, r.count, p.aps), display: false }];
  };
  const notes = [
    "TKIP and WEP are broken today, without a quantum computer. An access point offering " +
      "TKIP beside a stronger cipher keeps the stronger cipher's bucket, but a client that " +
      "settles on TKIP is exposed now.",
    "WEP is counted on its own row and is not part of the TKIP rows.",
  ];
  if (p.beacons === NOT_PARSED) {
    notes.push(
      isKismet(p)
        ? KISMET_LEGACY_NOTE
        : "This session's beacons were not parsed, so group ciphers are not known and TKIP is " +
            "counted from airodump's CSV summary alone.",
    );
  }
  return {
    key: "legacy_ciphers",
    title: "Legacy ciphers (TKIP and WEP)",
    denominator: `Out of all ${count(p.aps)} access points in this session.`,
    context: null,
    stats: [...stat("tkip_any", "Offer TKIP"), ...stat("wep", "Offer WEP")],
    composite: null,
    columns: [
      col("Cipher offered", false),
      col("Access points", true),
      col("% of all", true),
      BAR_COLUMN,
    ],
    rows: rows.map((r) =>
      row({
        key: r.key,
        label: ownLabel(LEGACY_LABEL, r.key),
        indent: LEGACY_SUB_ROWS.has(r.key),
        cells: [countCell(r.count), pctCell(r.pct, r.count, p.aps)],
        bar: rowBar(LEGACY_TONE, r.pct, r.count),
      }),
    ),
    notes,
    notParsed: null,
    scrolls: false,
  };
}

/** Card 5's cause rows, keyed by the server's `PQC_CAUSES` vocabulary. */
const CAUSE_LABEL: Record<string, string> = {
  open: "Open: no encryption",
  wep: "WEP",
  tkip_only: "TKIP only",
  wpa_no_cipher: "WPA with no cipher advertised (worst case)",
};

/** The 07.2 worst-case wording; shown only when the server sent the `wpa_no_cipher` row. */
const WORST_CASE_NOTE =
  "WPA with no cipher advertised: only encrypted data frames were heard. airodump recorded " +
  "WPA, but no beacon advertised a cipher or key establishment. PROWL treats this as the " +
  "worst case, broken today. It does not mean TKIP was observed.";

/** Card 5: Already broken today (D-187.5). Two % columns, so no row bar (R-07.4-3). */
export function brokenCard(p: PqcPosture): CardView {
  const b = p.broken;
  const share = pctText(b.pct_of_all, b.total, p.aps);
  const denominator =
    b.total === 0
      ? "No access point in this session is broken today."
      : share === null
        ? `Counted among the ${count(b.total)} access points that are broken without a ` +
          "quantum computer."
        : `Counted among the ${count(b.total)} access points that are broken without a ` +
          `quantum computer, which are ${share} of the ${count(p.aps)} in this session.`;
  const notes: string[] = [];
  // The note explains an airodump-only cause (a WPA CSV row with no cipher, "only encrypted
  // data frames were heard"); Kismet's security record never produces it, so a Kismet
  // session's zero row carries no airodump-worded explanation.
  if (!isKismet(p) && b.rows.some((r) => r.key === "wpa_no_cipher")) notes.push(WORST_CASE_NOTE);
  if (p.wpa_without_cipher_is_broken === false) {
    notes.push(
      "PROWL is set to count WPA with no advertised cipher as unknown, so those access " +
        "points are under Unknown on the first card, not here.",
    );
  }
  notes.push(
    "Each access point is counted under one cause, the one the rule decides first, so the " +
      "rows add up to the broken total.",
  );
  return {
    key: "broken",
    title: "Already broken today",
    denominator,
    context: null,
    stats: [
      {
        label: "Broken today",
        value: count(b.total),
        sub: ofAllSub(b.pct_of_all, b.total, p.aps),
        display: false,
      },
    ],
    composite: null,
    columns: [
      col("Cause", false),
      col("Access points", true),
      col("% of broken", true),
      col("% of all", true),
    ],
    rows: b.rows.map((r) =>
      row({
        key: r.key,
        label: ownLabel(CAUSE_LABEL, r.key),
        cells: [
          countCell(r.count),
          pctCell(r.pct_of_subset, r.count, b.total),
          pctCell(r.pct_of_all, r.count, p.aps),
        ],
      }),
    ),
    notes,
    notParsed: null,
    scrolls: false,
  };
}

// --- Card builders 6-7 (07.4-07; UI-SPEC § Card 6, § Card 7) ---

/** A vendor or vendor-group row bar: a vendor is not a bucket (§ Non-bucket fills). */
const VENDOR_TONE = "ink-muted";

/** `Other vendors ({m} manufacturers)`; singular for 1, `(none)` for 0. */
function otherVendorsLabel(m: number): string {
  if (m === 0) return "Other vendors (none)";
  return `Other vendors (${count(m)} ${m === 1 ? "manufacturer" : "manufacturers"})`;
}

/**
 * Card 6: Vendors among quantum-vulnerable access points (D-190). Named rows are the
 * server's manufacturer strings verbatim, in served order, as plain text (T-07.4-25); the
 * unknown-vendor and locally-administered rows stay apart and are always present, and a
 * locally administered BSSID is never a vendor (§11).
 */
export function vendorsCard(p: PqcPosture): CardView {
  const v = p.vendors;
  const share = pctText(v.pct_of_all, v.total, p.aps);
  const denominator =
    v.total === 0
      ? "No access point in this session is quantum-vulnerable, so there is no vendor to rank."
      : share === null
        ? `Counted among the ${count(v.total)} quantum-vulnerable access points.`
        : `Counted among the ${count(v.total)} quantum-vulnerable access points, which are ` +
          `${share} of the ${count(p.aps)} in this session.`;
  const vendorRow = (key: string, label: string, n: number, pct: number | null): RowView =>
    row({
      key,
      label,
      cells: [countCell(n), pctCell(pct, n, v.total)],
      bar: rowBar(VENDOR_TONE, pct, n),
    });
  return {
    key: "vendors",
    title: "Vendors among quantum-vulnerable access points",
    denominator,
    context: null,
    stats: [],
    composite: null,
    columns: [
      col("Vendor", false),
      col("Access points", true),
      col("% of quantum-vulnerable", true),
      BAR_COLUMN,
    ],
    rows: [
      ...v.named.map((n, i) => vendorRow(`vendor:${i}`, n.manufacturer, n.count, n.pct)),
      vendorRow("other", otherVendorsLabel(v.other.manufacturers), v.other.count, v.other.pct),
      vendorRow(
        "unknown_vendor",
        "Unknown vendor (not in the offline OUI database)",
        v.unknown_vendor.count,
        v.unknown_vendor.pct,
      ),
      vendorRow(
        "locally_administered",
        "Locally administered BSSID — no vendor lookup",
        v.locally_administered.count,
        v.locally_administered.pct,
      ),
    ],
    notes: [
      "Vendors come from PROWL's offline OUI database. A locally administered BSSID is " +
        "usually randomised, so no vendor is looked up for it and it is never counted under " +
        "a vendor.",
      "The ranking reflects the access points heard on this drive, not any manufacturer's " +
        "product range. Ties are ordered by vendor name.",
    ],
    notParsed: null,
    scrolls: false,
  };
}

/** Card 7's rows, keyed by the server's `PMF_ROWS` vocabulary. */
export const PMF_LABEL: Record<string, string> = {
  required: "Required",
  capable: "Capable, not required",
  absent: "Not offered",
  malformed: "Required without capable (malformed)",
  undecoded: "RSN element present, PMF bits not decoded",
  no_rsn_element: "Unknown: beacon had no RSN element",
  no_beacon: "Unknown: no beacon parsed for this access point",
};

/** The two rows whose wording changes on a Kismet card (UI-SPEC 2a). */
const PMF_KISMET_LABEL: Record<string, string> = {
  no_rsn_element: "Unknown: Kismet's SSID record shows no RSN",
  no_beacon: "Unknown: Kismet kept no advertised SSID record",
};

/** The server's `PMF_NOT_CAPTURED` rows: outside the RSN denominator, never `absent`. */
const PMF_NOT_CAPTURED = new Set(["no_rsn_element", "no_beacon"]);

/** A known answer, not an `UnknownValue`: this row is outside the RSN denominator. */
const NA_CELL: CellView = {
  kind: "na",
  visible: "n/a",
  spoken: "not applicable",
  title: "not part of the RSN-element denominator",
};

/**
 * Card 7: Management-frame protection (D-187.7, D-194, D-202, CR-01). A not-parsed session
 * renders the not-parsed paragraph and no figure at all, never a zero.
 */
export function pmfCard(p: PqcPosture): CardView {
  const m = p.pmf;
  const base = {
    key: "pmf",
    title: "Management-frame protection (PMF)",
    context: null,
    stats: [],
    composite: null,
    scrolls: false,
  };
  const fromKismet = m.source === "kismet_ssid_record";
  if (m.state === NOT_PARSED) {
    return {
      ...base,
      denominator: "",
      columns: [],
      rows: [],
      notes: [],
      notParsed: fromKismet
        ? { title: KISMET_PMF_NOT_PARSED_TITLE, text: KISMET_PMF_NOT_PARSED }
        : {
            title: "PMF not parsed for this session",
            text:
              "This session's beacon frames were not read, so PMF is unknown for every access " +
              `point here, not zero. Run ${BACKFILL_COMMAND} with this session's folder to read ` +
              "them.",
          },
    };
  }
  const rsn = m.rsn ?? 0;
  const share = pctText(m.rsn_pct_of_all, m.rsn, p.aps);
  const tail = "The rest are listed as unknown, never as not offered.";
  const subject = fromKismet
    ? "whose Kismet SSID record shows RSN"
    : "whose beacon carried an RSN element";
  const denominator =
    m.rsn === null
      ? ""
      : m.rsn === 0
        ? fromKismet
          ? "No Kismet SSID record in this session showed RSN, so PMF is unknown for every " +
            "access point."
          : "No beacon in this session carried an RSN element, so PMF is unknown for every " +
            "access point."
        : share === null
          ? `Counted among the ${count(m.rsn)} access points ${subject} in this session. ${tail}`
          : `Counted among the ${count(m.rsn)} access points ${subject} in this session, ` +
            `which are ${share} of the ${count(p.aps)}. ${tail}`;
  const rows = m.rows.map((r) => {
    const outside = PMF_NOT_CAPTURED.has(r.key);
    return row({
      key: r.key,
      label: ownLabel(fromKismet && outside ? PMF_KISMET_LABEL : PMF_LABEL, r.key),
      group: outside ? 2 : 1,
      cells: [
        countCell(r.count),
        outside ? NA_CELL : pctCell(r.pct_of_subset, r.count, rsn),
        pctCell(r.pct_of_all, r.count, p.aps),
      ],
    });
  });
  return {
    ...base,
    denominator,
    columns: [
      col("PMF", false),
      col("Access points", true),
      col(fromKismet ? "% of RSN networks" : "% of RSN beacons", true),
      col("% of all", true),
    ],
    rows,
    notes: [
      fromKismet
        ? KISMET_PMF_BASIS_NOTE
        : "PMF (802.11w) is read from the RSN element's capability bits. Open and WEP " +
          "beacons carry no RSN element and WPA1-only beacons carry no PMF bits, so those " +
          "access points are listed as unknown here rather than counted as not offered.",
      ...partialNotes(p),
    ],
    notParsed: null,
  };
}

// --- Card 8, the captured card and the dispatcher (07.4-07; UI-SPEC § Card 8, § Captured) ---

/** Card 8's group rows, keyed by the server's `STATE_GROUP_ROWS` plus `no_track`. */
const STATE_GROUP_LABEL: Record<string, string> = {
  uncertain: "Uncertain — no single state claimed",
  outside_us: "Outside US",
  ambiguous: "Position error ambiguous — not attributed",
  never_sighted: "Not located: no access-point sighting",
  not_placed: "Not located: sighted, not placed on the GPS track",
  no_track: "Not located: this session has no GPS track",
};

const STATE_GROUP_TITLE: Record<string, string> = {
  uncertain:
    "The position's error radius reaches more than one state, territory or non-US area, so " +
    "no single one is claimed.",
  outside_us:
    "The position is not on the land of any US state or territory in the bundled Census " +
    "boundary file, and none is within its error radius; open water can read outside US.",
  ambiguous:
    "These access points have an interpolated position whose error radius cannot be derived " +
    "unambiguously, so PROWL claims no state for them rather than guess.",
  never_sighted:
    "No access-point sighting in this session, so there is no position to attribute.",
  not_placed:
    "Sighted in this session, but no sighting could be placed on the GPS track, so there is " +
    "no position to attribute.",
  no_track:
    "This session has no GPS track, so PROWL places no access point in it and attributes no " +
    "state. Every access point is still counted on the other cards.",
};

/** The server's attributed-state row key; every other key is a group row. */
const STATE_ROW = "state";

/**
 * Card 8: By state or territory (D-191, D-200). The context line is the 07.3
 * `trackStatesLine` itself (one builder, no second wording). Bucket cells are placed by
 * bucket name under the `PQC_BUCKETS` columns; a bucket the server did not send renders
 * `UnknownValue`. Five count columns, so no row bar.
 */
export function statesCard(p: PqcPosture): CardView {
  const rows = p.states.rows.map((r, i) => {
    const buckets = PQC_BUCKETS.map((b) => {
      const served = r.buckets.find((x) => x.bucket === b);
      return countCell(served === undefined ? null : served.count);
    });
    const cells = [countCell(r.count), pctCell(r.pct, r.count, p.aps), ...buckets];
    if (r.key === STATE_ROW) {
      // IN-05: `{name} ({code})` only when both are served; either alone labels the row,
      // so a nameless row reads `KS`, never `KS (KS)`.
      const label =
        r.name !== null && r.code !== null ? `${r.name} (${r.code})` : (r.name ?? r.code ?? "");
      return row({
        key: `state:${r.code ?? i}`,
        label,
        cells,
      });
    }
    // D-598: a Kismet session has no strongest-signal fix to place an AP on; it was never
    // "placed on the GPS track", so its `not_placed` row reads the Kismet variant.
    const kismetNotPlaced = isKismet(p) && r.key === "not_placed";
    // FE-CR-01: a Kismet AP is placed at its own fix, so a stray `no_track` row never reads
    // the airodump "places no access point" sentence.
    const kismetNoTrack = isKismet(p) && r.key === "no_track";
    const title = kismetNotPlaced
      ? KISMET_NOT_PLACED_TITLE
      : kismetNoTrack
        ? KISMET_NO_TRACK_ROW_TITLE
        : Object.hasOwn(STATE_GROUP_TITLE, r.key)
          ? STATE_GROUP_TITLE[r.key]
          : null;
    return row({
      key: r.key,
      label: kismetNotPlaced
        ? KISMET_NOT_PLACED_LABEL
        : kismetNoTrack
          ? KISMET_NO_TRACK_ROW_LABEL
          : ownLabel(STATE_GROUP_LABEL, r.key),
      group: 2,
      cells,
      ...(title !== null ? { title } : {}),
    });
  });
  return {
    key: "states",
    title: "By state or territory",
    denominator: isKismet(p)
      ? KISMET_STATES_DENOMINATOR(count(p.aps))
      : `Every one of the ${count(p.aps)} access points in this session, by where its ` +
        "estimated position falls. An access point without a position is counted on its own " +
        "row, never placed in the nearest state.",
    context: trackStatesLine(p.states.track_states, p.collector_kind),
    stats: [],
    composite: null,
    columns: [
      col("Attribution", false),
      col("Access points", true),
      col("% of all", true),
      ...PQC_BUCKETS.map((b) => col(pqcLabel(b), true)),
    ],
    rows,
    notes: [
      isKismet(p)
        ? p.states.track_states?.kind === "no_track"
          ? KISMET_STATES_NOTE_NO_ROUTE
          : KISMET_STATES_NOTE
        : "States are decided offline against the Census boundary file bundled with PROWL, from " +
          "each access point's estimated position and its error radius. The line above lists " +
          "the states the GPS track itself crossed.",
    ],
    notParsed: null,
    scrolls: true,
  };
}

/** `{n} {noun}` with the noun singular for exactly 1. */
const counted = (n: number, one: string, many: string): string =>
  `${count(n)} ${n === 1 ? one : many}`;

/** The captured block's four frame classes, in the server's order. */
const FRAME_ROWS = [
  ["eapol_key", "EAPOL-Key (WPA key exchange)"],
  ["eapol_other", "Other EAPOL (802.1X EAP)"],
  ["sae_commit", "SAE Commit"],
  ["sae_confirm", "SAE Confirm"],
] as const;

/**
 * The captured card: Frames in this capture (D-188, PQC-05, D-194, D-202, CR-01). Frames and
 * BSSIDs only: no percentage, no access-point total, no bar, no composite, and no claim
 * that a key exchange was completed or that anything can be read. Each note is keyed on
 * the served figure it names.
 */
export function capturedCard(p: PqcPosture, _options: CardOptions): CardView {
  const c = p.captured;
  const base = {
    key: "captured",
    title: "Frames in this capture",
    denominator:
      "Counted in frames heard, and in the BSSIDs those frames involve, not in access " +
      "points. No share of the access points above is given, because a frame count is not " +
      "an exposure figure.",
    context: null,
    composite: null,
    scrolls: false,
  };
  if (c.state === NOT_PARSED) {
    return {
      ...base,
      stats: [],
      columns: [],
      rows: [],
      notes: [],
      notParsed: isKismet(p)
        ? {
            title: notCapturedText("kismet"),
            lead: notCapturedText("kismet"),
            text: KISMET_CAPTURED_NA,
          }
        : {
            title: "capture frames not parsed for this session",
            text:
              "This session's capture file was not read for key-exchange frames, so nothing " +
              `is counted here, not even zero. Run ${BACKFILL_COMMAND} with this session's ` +
              "folder to read them.",
          },
    };
  }
  const key = c.eapol_key.frames;
  const commit = c.sae_commit.frames;
  const confirm = c.sae_confirm.frames;
  const other = c.eapol_other.frames;
  const notes: string[] = [];
  if (key === 0 && p.unread_caps === true) {
    // CR-01: a file nothing read may hold frames, so the zero is stated of the files read
    // and the absolute claim about the capture is withheld.
    notes.push("No EAPOL-Key frames were counted in the capture files that were read.");
  } else if (key === 0) {
    notes.push(
      // D-203: narrowed to EAPOL-Key, because SAE Commit / Confirm frames (WPA3 key
      // exchange) are reported in their own rows and may be present.
      "No EAPOL-Key frames were captured, so this capture holds no WPA2 4-way-handshake " +
        "material.",
    );
  } else if (key !== null && key > 0) {
    const bssids = c.eapol_key.bssids;
    const involving = bssids === null ? "" : ` involving ${counted(bssids, "BSSID", "BSSIDs")}`;
    notes.push(
      `The capture holds ${counted(key, "EAPOL-Key frame", "EAPOL-Key frames")}${involving}. ` +
        "PROWL counts these frames one by one and does not reassemble them, so this is not a " +
        "count of finished key exchanges.",
    );
  }
  if (commit !== null && commit > 0 && confirm === 0) {
    notes.push(
      "SAE Commit without Confirm: the capture holds " +
        `${counted(commit, "SAE Commit frame", "SAE Commit frames")} and no SAE Confirm frame.`,
    );
  }
  if (confirm !== null && confirm > 0) {
    notes.push(
      `The capture holds ${counted(confirm, "SAE Confirm frame", "SAE Confirm frames")}. ` +
        `PROWL counts ${confirm === 1 ? "it" : "them"} and does not pair ` +
        `${confirm === 1 ? "it" : "them"} with Commit frames.`,
    );
  }
  if (other !== null && other > 0) {
    notes.push("Other EAPOL frames are 802.1X EAP authentication traffic, not WPA key exchange.");
  }
  notes.push(...partialNotes(p));
  return {
    ...base,
    stats: [{ label: "EAPOL-Key frames", value: countCell(key).visible, sub: null, display: false }],
    columns: [col("Frame type", false), col("Frames", true), col("BSSIDs", true)],
    rows: FRAME_ROWS.map(([k, label]) =>
      row({ key: k, label, cells: [countCell(c[k].frames), countCell(c[k].bssids)] }),
    ),
    notes,
    notParsed: null,
  };
}

/** The eight exposure cards, keyed by the server's `CARD_ORDER` vocabulary. */
const CARD_BUILDERS: Record<string, (p: PqcPosture, options: CardOptions) => CardView> = {
  buckets: bucketsCard,
  key_establishment: keyEstablishmentCard,
  downgrade: downgradeCard,
  legacy_ciphers: legacyCard,
  broken: brokenCard,
  vendors: vendorsCard,
  pmf: pmfCard,
  states: statesCard,
};

/**
 * One exposure card for a served `card_order` key, or null for a key this build does not
 * know (the page skips it). The captured block is not an exposure card (D-188): the page
 * calls `capturedCard` in its own section.
 */
export function cardCopy(key: string, p: PqcPosture, options: CardOptions): CardView | null {
  return Object.hasOwn(CARD_BUILDERS, key) ? CARD_BUILDERS[key](p, options) : null;
}
