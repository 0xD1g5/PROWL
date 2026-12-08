/**
 * The copy home for the track cross-check (Phase 26, XCK-02 / XCK-03 / XCK-04).
 *
 * No string is inlined in JSX: the session card line, the timing line, their titles, the
 * display rounding rules and the leads all live here. Figures go through `count()` and are
 * set in mono by the component. The result is agreement with the independent track
 * recorder on the same receiver, never a claim about how close the receiver was to the
 * true position; a census in `crossCheck.test.ts` enforces the wording rule.
 *
 * The browser decides no state and computes no figure except the display rounding rules
 * below. Every distance rounds UP, so a card never understates a residual and a radius
 * never lands below its own evidence.
 */

import type { CardPositionCheck, CardPositionCheckConstants, ErrBasisState } from "../api/types.ts";
import { GAPS_NO_ROUTE_TITLE as NO_ROUTE_REASON, NA } from "./collector.ts";
import { count } from "./count.ts";

/** A run of card text; `mono` marks a figure. */
export interface CrossCheckSegment {
  text: string;
  mono: boolean;
}

/** U+00B1 plus-minus sign, built from its code point (never typed). */
const PLUS_MINUS = String.fromCodePoint(0xb1);

/*
 * Numeric twins of `backend/crosscheck.py` (FLOOR_M, OUTLIER_M, WINDOW_S, SPEED_FLOOR_MS).
 * Row payloads (network rows, observations, map features, query rows) do not carry the
 * thresholds, so `basisLine` reads these. A recorded deviation from UI-SPEC 2c, which says
 * the floor and the outlier distance are served: it is safe because
 * `report-copy-golden.json` pins these values and `tests/test_crosscheck_copy_twins.py`
 * asserts they equal the backend's constants, so drift fails the suite. Where a payload
 * does serve a constant, the served value is used instead.
 */
export const CROSSCHECK_FLOOR_M = 1;
export const CROSSCHECK_OUTLIER_M = 10;
export const CROSSCHECK_WINDOW_S = 30;
export const CROSSCHECK_SPEED_FLOOR_MS = 3;

/** Fallback only for a value block that serves no constants block. */
const DEFAULT_CONSTANTS: CardPositionCheckConstants = {
  window_s: CROSSCHECK_WINDOW_S,
  speed_floor_ms: CROSSCHECK_SPEED_FLOOR_MS,
  floor_m: CROSSCHECK_FLOOR_M,
  outlier_m: CROSSCHECK_OUTLIER_M,
  agrees_p95_m: 1,
  partly_p95_m: 10,
  min_tested: 30,
};

function plural(n: number, one: string, many: string): string {
  return n === 1 ? one : many;
}

/** A served threshold as text: whole numbers get grouping, others print as served. */
function num(n: number): string {
  return Number.isInteger(n) ? count(n) : String(n);
}

// --- Display rules -----------------------------------------------------------------

/**
 * A distance, rounded up. Below 1 m: the next 0.1 m (minimum 0.1 m), computed on integer
 * tenths with an epsilon so a value already on a boundary stays. 1 m and above: whole
 * metres with grouping. Unit with a space.
 */
export function residualText(m: number): string {
  if (m < 1) {
    const tenths = Math.max(1, Math.ceil(m * 10 - 1e-9));
    if (tenths >= 10) return "1 m";
    return `${(tenths / 10).toFixed(1)} m`;
  }
  return `${count(Math.ceil(m - 1e-9))} m`;
}

/** The error radius, identical to the interpolated radius rule: `±` + ceil + `m`. */
export function radiusText(errM: number): string {
  return `${PLUS_MINUS}${count(Math.ceil(errM))}m`;
}

/** An offset magnitude in whole seconds, half up, minimum 1. */
function offsetSeconds(p50: number): number {
  return Math.max(1, Math.floor(Math.abs(p50) + 0.5));
}

/** `about 2 s behind`, `about 3 s ahead of`, or `within 1 s` (under half a second). */
export function offsetText(p50: number): string {
  if (p50 >= 0.5) return `about ${count(offsetSeconds(p50))} s behind`;
  if (p50 <= -0.5) return `about ${count(offsetSeconds(p50))} s ahead of`;
  return "within 1 s";
}

/** One decimal, ordinary rounding (an offset is not a radius), no negative zero. */
function oneDecimal(x: number): string {
  const s = x.toFixed(1);
  return s === "-0.0" ? "0.0" : s;
}

// --- Fixed strings -----------------------------------------------------------------

export const CARD_LEAD_NA_UNKNOWN = "Track recorder cross-check:";
/** Follows the lead and a space: `Track recorder cross-check: n/a (...)`. */
export const CROSSCHECK_NA_TEXT = `${NA} (${NO_ROUTE_REASON})`;
export const CROSSCHECK_UNKNOWN_TEXT = "not computed yet; restart PROWL to compute it";
export const CROSSCHECK_UNKNOWN_TITLE = "not computed yet; restart PROWL to run the track cross-check";

const LEADS: Readonly<Record<"agrees" | "partly" | "disagrees" | "too_few", string>> = {
  agrees: "Agrees with the track recorder:",
  partly: "Partly agrees with the track recorder:",
  disagrees: "Disagrees with the track recorder:",
  too_few: "Too few fixes to judge against the track recorder:",
};

/** The card's lead phrase for a served block. */
export function verdictLead(pc: CardPositionCheck): string {
  if (pc.state === "value" && pc.verdict !== null) return LEADS[pc.verdict];
  return CARD_LEAD_NA_UNKNOWN;
}

function constantsOf(pc: CardPositionCheck): CardPositionCheckConstants {
  return pc.constants ?? DEFAULT_CONSTANTS;
}

// --- Line 1: the figures sentence ---------------------------------------------------

/** The figures sentence after the lead, as segments (figures in mono). Empty off the value state. */
export function figuresSegments(pc: CardPositionCheck): CrossCheckSegment[] {
  const ap = pc.ap;
  if (pc.state !== "value" || ap === null) return [];
  const k = constantsOf(pc);
  const t = (text: string): CrossCheckSegment => ({ text, mono: false });
  const f = (text: string): CrossCheckSegment => ({ text, mono: true });
  const out: CrossCheckSegment[] = [];
  if (ap.tested >= 1 && ap.residual_p95_m !== null) {
    out.push(t("95% of fixes within "), f(residualText(ap.residual_p95_m)), t(" ("));
  } else {
    out.push(t("no fix could be tested ("));
  }
  out.push(
    f(count(ap.tested)),
    t(" of "),
    f(count(ap.population)),
    t(` ${plural(ap.population, "AP", "APs")} tested`),
  );
  const untested: Array<[number, string, string]> = [
    [ap.no_fix, "had no Kismet fix", "had no Kismet fix"],
    [ap.no_fix_time, "had no fix time", "had no fix time"],
    [ap.no_track_near, `had no track point within ${num(k.window_s)} s`, `had no track point within ${num(k.window_s)} s`],
    [ap.outside_track_window, "was outside the track's time span", "were outside the track's time span"],
  ];
  for (const [n, one, many] of untested) {
    if (n > 0) out.push(t("; "), f(count(n)), t(` ${n === 1 ? one : many}`));
  }
  out.push(t(")."));
  return out;
}

export function figuresText(pc: CardPositionCheck): string {
  return figuresSegments(pc)
    .map((s) => s.text)
    .join("");
}

/** The line 1 title: the method, the served figures and the thresholds. */
export function crossCheckTitle(pc: CardPositionCheck): string | null {
  if (pc.state === "unknown") return CROSSCHECK_UNKNOWN_TITLE;
  if (pc.state === "na") return pc.reason === "no_route" ? NO_ROUTE_REASON : null;
  const ap = pc.ap;
  if (ap === null) return null;
  const k = constantsOf(pc);
  const parts = [
    `Each Kismet AP fix is compared with the nearest point of the independent track recorder on the same receiver, within ${num(k.window_s)} s.`,
  ];
  if (ap.residual_p50_m !== null && ap.residual_p95_m !== null && ap.residual_max_m !== null) {
    parts.push(
      `Half are within ${residualText(ap.residual_p50_m)}, 95% within ${residualText(ap.residual_p95_m)}, the largest is ${residualText(ap.residual_max_m)}.`,
    );
  }
  parts.push(
    `Agrees means 95% within ${num(k.agrees_p95_m)} m; partly agrees, within ${num(k.partly_p95_m)} m; disagrees, beyond ${num(k.partly_p95_m)} m.`,
    `Fewer than ${num(k.min_tested)} tested fixes is too few to judge.`,
    "This shows the two recordings agree; it does not say how close the receiver was to the true position.",
  );
  return parts.join(" ");
}

// --- Line 2: the timing line ---------------------------------------------------------

/** The timing line as segments; empty off the value state. Precedence: not measured, too large, offset. */
export function timingSegments(pc: CardPositionCheck): CrossCheckSegment[] {
  const ap = pc.ap;
  if (pc.state !== "value" || ap === null) return [];
  const k = constantsOf(pc);
  const t = (text: string): CrossCheckSegment => ({ text, mono: false });
  const f = (text: string): CrossCheckSegment => ({ text, mono: true });
  if (ap.offset_n === 0) {
    // 26 review WR-02: a tested fix whose track point has no logged speed says nothing about
    // how fast the car was going, so the slow-car wording is kept for slow fixes alone.
    if (ap.tested > 0 && ap.offset_no_speed >= ap.tested) return [t(TIMING_NO_SPEED_ALL)];
    if (ap.offset_no_speed > 0) {
      return [
        t("Timing difference not measured: no tested fix had a logged track speed above "),
        f(num(k.speed_floor_ms)),
        t(" m/s."),
      ];
    }
    return [
      t("Timing difference not measured: no tested fix was taken while moving faster than "),
      f(num(k.speed_floor_ms)),
      t(" m/s."),
    ];
  }
  if (ap.offset_too_large || ap.offset_p50_s === null) {
    return [t("Timing difference too large to measure within "), f(num(k.window_s)), t(" s.")];
  }
  const moving = [f(count(ap.offset_n)), t(` moving ${plural(ap.offset_n, "fix", "fixes")}`)];
  const p50 = ap.offset_p50_s;
  if (p50 > -0.5 && p50 < 0.5) {
    return [t("Kismet's timestamps matched the track recorder to within "), f("1"), t(" s ("), ...moving, t(").")];
  }
  const dir = p50 >= 0.5 ? "behind" : "ahead of";
  return [
    t("Kismet's timestamps ran about "),
    f(count(offsetSeconds(p50))),
    t(` s ${dir} the track recorder (`),
    ...moving,
    t("). This is a timing difference, not a position error."),
  ];
}

export function timingText(pc: CardPositionCheck): string {
  return timingSegments(pc)
    .map((s) => s.text)
    .join("");
}

/** The visible not-measured line when no tested fix's track point carried a speed (WR-02). */
export const TIMING_NO_SPEED_ALL =
  "Timing difference not measured: the track recorder logged no speed for the tested fixes.";

function notUsedLead(k: number): string {
  return k === 1 ? "1 fix was not used for timing" : `${count(k)} fixes were not used for timing`;
}

/**
 * The sentences naming the tested fixes the offset did not use; null when there are none.
 * `noSpeed` is the served `offset_no_speed`: those fixes are named apart, because a track
 * point with no logged speed says nothing about whether the car was stopped (26 review WR-02).
 */
export function timingNotUsedText(
  tested: number,
  offsetN: number,
  speedFloorMs: number,
  noSpeed: number,
): string | null {
  const k = tested - offsetN;
  if (k <= 0) return null;
  const unlogged = Math.min(Math.max(noSpeed, 0), k);
  const slow = k - unlogged;
  const parts: string[] = [];
  if (slow > 0) {
    parts.push(`${notUsedLead(slow)}: the car was stopped or slower than ${num(speedFloorMs)} m/s.`);
  }
  if (unlogged > 0) {
    parts.push(
      `${notUsedLead(unlogged)}: the track recorder logged no speed for ${unlogged === 1 ? "it" : "them"}.`,
    );
  }
  return parts.join(" ");
}

/** The line 2 title: the clock explanation (behind / ahead arms) then the not-used sentence. */
export function timingTitle(pc: CardPositionCheck): string | null {
  const ap = pc.ap;
  if (pc.state !== "value" || ap === null) return null;
  const k = constantsOf(pc);
  const notUsed = timingNotUsedText(ap.tested, ap.offset_n, k.speed_floor_ms, ap.offset_no_speed);
  const p50 = ap.offset_p50_s;
  const offsetArm =
    ap.offset_n > 0 && !ap.offset_too_large && p50 !== null && (p50 >= 0.5 || p50 <= -0.5);
  const parts: string[] = [];
  if (offsetArm) {
    parts.push(
      "Kismet stamps each fix with the capture computer's clock when it arrives; the track recorder keeps GPS time.",
    );
    if (ap.offset_p5_s !== null && ap.offset_p95_s !== null) {
      parts.push(
        `The middle 90% of moving fixes ran ${oneDecimal(ap.offset_p5_s)} s to ${oneDecimal(ap.offset_p95_s)} s apart.`,
      );
    }
    if (ap.timejoin_p50_m !== null) {
      parts.push(
        `Matching fixes by time alone would put them a median ${residualText(ap.timejoin_p50_m)} from the track; that distance is the timing difference, not where Kismet placed them.`,
      );
    }
  }
  if (notUsed !== null) parts.push(notUsed);
  return parts.length === 0 ? null : parts.join(" ");
}

// --- The radius: tag, titles and the detail basis line ---------------------------------

/** The compact-free tag after a radius whose fix was not tested itself. */
export const UNTESTED_TAG = "(untested)";
/** The reason the exported file prints in the radius slot before the cross-check has run. */
export const RADIUS_UNKNOWN_REASON = "radius not computed yet";
export const RADIUS_UNKNOWN_TITLE = "radius not computed yet; restart PROWL to run the track cross-check";
export const NATIVE_BASE_TITLE =
  "est_method: native_peak. Kismet's own GPS fix at the device's strongest packet.";

/** What a row serves about its native radius (network rows, observations, map features, query rows). */
export interface BasisInput {
  err_basis: ErrBasisState;
  crosscheck_reason: string | null;
  radius_source_m: number | null;
}

function untestedBecause(reason: string | null): string {
  switch (reason) {
    case "no_fix_time":
      return "not tested, because Kismet stored no time for this fix";
    case "no_track_near":
      return `not tested, because the track has no point within ${num(CROSSCHECK_WINDOW_S)} s of this fix`;
    case "outside_track_window":
      return "not tested, because this fix was taken outside the track's time span";
    default:
      return "not tested";
  }
}

/**
 * The sentence that explains a native radius, or null for a row with no native radius to
 * explain (a measured row, an interpolated row). Also the title tail of the tier line.
 */
export function basisLine(row: BasisInput): string | null {
  const lead = "Track cross-check:";
  const floor = residualText(CROSSCHECK_FLOOR_M);
  const b = row.err_basis;
  if (b.state === "unknown") return `${lead} radius not computed yet. Restart PROWL to run it.`;
  if (b.state !== "value") return null;
  const r = row.radius_source_m;
  switch (b.value) {
    case "tested": {
      if (r === null) return null;
      const own = `${lead} ${residualText(r)} from the track recorder's nearest point`;
      if (r <= CROSSCHECK_FLOOR_M) return `${own}. The radius is the ${floor} floor.`;
      const sized = `${own}, so the radius is ${radiusText(r)}.`;
      if (r <= CROSSCHECK_OUTLIER_M) return sized;
      return `${sized} That is more than ${residualText(CROSSCHECK_OUTLIER_M)}, so the map can draw its outlier line.`;
    }
    case "session_p95": {
      const source =
        r === null ? "" : `: 95% within ${residualText(r)}`;
      return `${lead} ${untestedBecause(row.crosscheck_reason)}. The radius comes from the session's tested fixes${source}, never below the ${floor} floor.`;
    }
    case "floor_untested":
      return `${lead} ${untestedBecause(row.crosscheck_reason)}. No fix in this session could be tested, so the radius is the ${floor} floor.`;
    case "floor_no_route":
      return `${lead} not tested, because ${NO_ROUTE_REASON}. The radius is the ${floor} floor.`;
    default:
      return null;
  }
}

// --- The legend ---------------------------------------------------------------------

export const OUTLIER_SECTION_LABEL = "Track cross-check";
export const OUTLIER_UNKNOWN_NOTE = "Restart PROWL to run the track cross-check.";

/** The toggle label in its three states. `n` is the served outlier count (value state). */
export function outlierLabel(state: "value" | "na" | "unknown", n: number | null): string {
  if (state === "na") return "Outlier lines (n/a, no GPS route)";
  if (state === "unknown" || n === null) return "Outlier lines (not computed yet)";
  return `Outlier lines (${count(n)} ${plural(n, "outlier", "outliers")})`;
}

/** The note under the toggle; `outlierM` is the served outlier distance. */
export function outlierNote(outlierM: number): string {
  return `A line joins each Kismet fix more than ${num(outlierM)} m from the track to its nearest track point.`;
}
