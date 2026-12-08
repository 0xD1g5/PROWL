/**
 * The network detail region's sentences, one pure builder per sentence (UI-SPEC
 * Copywriting Contract).
 *
 * **One builder, N consumers** (the `sortDisclosure` precedent in `tableState.ts`): the
 * fact strip, its `title`s and any later view that states a placement tier read the
 * same result object, so two hand-written variants cannot drift apart on what a tier
 * or a probes cell claims.
 *
 * **The displayed words are the spec's literals; the API's raw value travels beside
 * them** (R-07-3). BUILD-SPEC 8.2 and TBL-05 require `measured`, `interpolated ±Nm` and
 * `not located`; the wire carries `strongest_sighting`, `strongest_interp` or `null`.
 * The raw value is kept in `raw` (for `data-est-method`) and in `title`, the D-88
 * pattern of a presentation label plus the verbatim value.
 *
 * Every string below is copied from UI-SPEC § 14 / § 15. Every value is rendered by the
 * caller as React TEXT, never as markup.
 */

import type {
  ClientObservation,
  ErrBasisState,
  PqcAkm,
  PqcCipher,
  PqcDetail,
  PqcVerdict,
  ProbeTally,
  Uptime,
  UptimeReading,
} from "../api/types.ts";
import { NATIVE_BASE_TITLE, RADIUS_UNKNOWN_TITLE, basisLine } from "./crossCheck.ts";
import { pqcLabel } from "../table/pqcVocabulary.ts";
import { escapeCapture } from "./captureText.ts";
import { count } from "./count.ts";
import { NA_TITLE_UPTIME, notCapturedText } from "./notCaptured.ts";

/**
 * airodump's `-1 dBm` is "no reading" (D-301); the Python twin is
 * `backend/report_copy.py` `NO_READING_REASON`, pinned equal by the copy golden.
 */
export const NO_READING_REASON = "airodump reported -1 dBm: no reading";

/* ---------------------------------------------------------------------------------- *
 * The location tier (D-115, UI-SPEC § 14)
 * ---------------------------------------------------------------------------------- */

export type TierKind = "measured" | "interpolated" | "native" | "not-located" | "other";

export interface TierText {
  kind: TierKind;
  /**
   * The displayed word: `measured`, `interpolated`, `native`, `not located` or the raw
   * value.
   */
  word: string;
  /**
   * The tier's own glyph, rendered before the word in an `aria-hidden` span: U+25C6 for
   * native (D-570); `null` for every other tier.
   */
  glyph: string | null;
  /** `ceil(err_m)` for an interpolated tier with a radius; `null` otherwise. */
  radius: number | null;
  tone: "ink" | "warning";
  title: string;
  /** Title for the radius's `UnknownValue` when an interp estimate has no radius. */
  radiusTitle: string | null;
  /** The second line under `not located`; `null` for every other tier. */
  reason: string | null;
  /** The API's `est_method` verbatim, for `data-est-method`. */
  raw: string | null;
  /** Native arm only: the radius rests on a fix that was not tested itself (D-642). */
  untested?: boolean;
}

/** What a row serves about its native radius (XCK-03); null is valid for any row. */
export type NativeBasis = {
  err_basis: ErrBasisState;
  crosscheck_reason: string | null;
  radius_source_m: number | null;
};

/** The three basis fields of a row, built once per row (no derived values). */
export function basisOf(row: NativeBasis): NativeBasis {
  return {
    err_basis: row.err_basis,
    crosscheck_reason: row.crosscheck_reason,
    radius_source_m: row.radius_source_m,
  };
}

/** U+25C6 BLACK DIAMOND, the native tier glyph (D-570, UI-SPEC Component 1). */
export const NATIVE_GLYPH = String.fromCodePoint(0x25c6);

/** The three bases whose radius was not measured against this fix itself (D-642). */
const UNTESTED_BASES: ReadonlySet<string> = new Set([
  "session_p95",
  "floor_untested",
  "floor_no_route",
]);

/** The value-state basis key of a native row, or null (unknown, na or no basis served). */
function nativeBasisKey(basis: NativeBasis | null): string | null {
  return basis !== null && basis.err_basis.state === "value" ? basis.err_basis.value : null;
}

/** The `data-err-basis` value for a native tier: the basis key, or "unknown". */
export function errBasisAttr(basis: NativeBasis | null): string {
  return nativeBasisKey(basis) ?? "unknown";
}

/** The explicit unknown basis, for a row that serves none (never an empty radius slot). */
const UNKNOWN_BASIS: NativeBasis = {
  err_basis: { state: "unknown", value: null, reason: "not_cross_checked" },
  crosscheck_reason: null,
  radius_source_m: null,
};

/**
 * The not-located reason for a Kismet device (D-573, IN-05). A Kismet device is placed
 * only by its strongest-signal fix (KIS-06 / D-559), so the GPS-track sentence would be
 * false for it.
 */
export const KISMET_NOT_LOCATED_REASON =
  "Kismet recorded no strongest-signal fix for this device, so it has no position. Its individual packets are not used to place it.";

const INTERP_TITLE =
  "est_method: strongest_interp. Placed by gated interpolation across a GPS gap.";

/**
 * `est_method` + `err_m` + the row's `collector_kind` -> the tier sentence. One `if` per
 * arm, in the UI-SPEC table's order. `collector_kind` only words the not-located reason
 * (D-573); it never changes which arm a row takes.
 *
 * **The radius is the CEILING of `err_m`, never rounded** (D-115): `15.2` shows `±16m`. A
 * radius that rounds down understates the uncertainty of a position the operator is
 * about to trust, which is the one lie the core value forbids. The `title` prints the
 * SAME ceiled figure (D-308, R-11-10): the badge, the tooltip, the map popup (which shares
 * `TierLine`) and the State cell's basis (the server's ceiled `position_err_m`) agree.
 */
export function tierText(
  est_method: string | null,
  err_m: number | null,
  collector_kind: "airodump" | "kismet" | null,
  basis: NativeBasis | null,
): TierText {
  // ARM 1 -- placed from a track fix. ref-drive: 3,373 APs. err_m is ignored (null by D-61).
  if (est_method === "strongest_sighting") {
    return {
      kind: "measured",
      word: "measured",
      glyph: null,
      radius: null,
      tone: "ink",
      title:
        "est_method: strongest_sighting. Placed at its strongest sighting from a GPS track fix.",
      radiusTitle: null,
      reason: null,
      raw: est_method,
    };
  }
  // NATIVE ARM -- placed at Kismet's own GPS fix for the device's strongest packet.
  // D-570: its own word and glyph. XCK-03 supersedes D-571 for native positions: the
  // radius is the served err_m (ceiled), with its basis in the title; an unknown basis
  // shows an explicit unknown, never an empty slot. Tone ink, because a native position
  // is a recorded fix, not an estimate (D-594): warning stays reserved for interpolated.
  if (est_method === "native_peak") {
    const key = nativeBasisKey(basis);
    const known = key !== null && err_m !== null;
    const line = basisLine(basis ?? UNKNOWN_BASIS);
    return {
      kind: "native",
      word: "native",
      glyph: NATIVE_GLYPH,
      radius: known ? Math.ceil(err_m) : null,
      tone: "ink",
      title: line === null ? NATIVE_BASE_TITLE : `${NATIVE_BASE_TITLE} ${line}`,
      radiusTitle: known ? null : RADIUS_UNKNOWN_TITLE,
      reason: null,
      raw: est_method,
      untested: known && UNTESTED_BASES.has(key),
    };
  }
  if (est_method === "strongest_interp") {
    // ARM 2 -- gated interpolation with a radius. ref-drive: 53 APs.
    if (err_m !== null) {
      return {
        kind: "interpolated",
        word: "interpolated",
        glyph: null,
        radius: Math.ceil(err_m),
        tone: "warning",
        title: `${INTERP_TITLE} Error radius ${Math.ceil(err_m)} m.`,
        radiusTitle: null,
        reason: null,
        raw: est_method,
      };
    }
    // ARM 3 -- interp with NO radius. ref-drive: 0 APs, and unreachable today
    // (`queries.err_for_estimate` raises rather than returning null). The schema
    // permits it, so the arm exists; its title omits the radius clause rather than
    // printing `Error radius null m.`, a value that does not exist.
    return {
      kind: "interpolated",
      word: "interpolated",
      glyph: null,
      radius: null,
      tone: "warning",
      title: INTERP_TITLE,
      radiusTitle: "no error radius was returned for this estimate",
      reason: null,
      raw: est_method,
    };
  }
  // ARM 4 -- no placement. ref-drive: 255 APs. The reason is true for all three causes (no
  // fix within 2.0 s, gate refused, no track at all) and never mentions airodump's own
  // coordinates, which PROWL does not read. A Kismet device gets the D-573 reason
  // instead: it is never placed from the track, so the track sentence would be false.
  if (est_method === null) {
    return {
      kind: "not-located",
      word: "not located",
      glyph: null,
      radius: null,
      tone: "ink",
      title: "est_method: null",
      radiusTitle: null,
      reason:
        collector_kind === "kismet"
          ? KISMET_NOT_LOCATED_REASON
          : "No sighting in this session could be placed from the GPS track.",
      raw: null,
    };
  }
  // ARM 5 -- a vocabulary this build does not know (a future engine). ref-drive: 0 APs.
  // Rendered verbatim and never interpreted (T-07-13).
  return {
    kind: "other",
    word: est_method,
    glyph: null,
    radius: null,
    tone: "ink",
    title: `est_method: ${est_method}`,
    radiusTitle: null,
    reason: null,
    raw: est_method,
  };
}

/* ---------------------------------------------------------------------------------- *
 * Uptime (D-140..D-143, 07.1-UI-SPEC)
 * ---------------------------------------------------------------------------------- */

const DAY_S = 86400;
const HOUR_S = 3600;
const MINUTE_S = 60;

/**
 * `uptime_s` -> the visible figure: the coarsest sensible unit, prefixed `~`.
 *
 * **It FLOORS, never rounds and never ceils** (D-141), the mirror of `tierText`'s
 * ceiling: there the uncertainty must never be understated, here the uptime must never be
 * OVERSTATED. `86399` s is `~23h`, not `~24h`, because the AP had not been up a full day.
 * A test slices this function's body out of the module text and fails if `Math.round` or
 * `Math.ceil` ever appears in it.
 *
 * **`<1m` is the one exception to the `~` prefix** (R-07.1-2). Below a minute the floor
 * is zero, and `~0m` would display a zero for something that is running, which D-143
 * forbids. `<1m` is a bound, so it cannot overstate, and `<` is the not-exact marker in
 * the place of `~`. The day figure goes through `count()` (thousands grouped); `count()`
 * rounds internally, so it is always handed an already-floored integer.
 */
export function uptimeFigure(s: number): string {
  if (s >= DAY_S) return `~${count(Math.floor(s / DAY_S))}d`;
  if (s >= HOUR_S) return `~${Math.floor(s / HOUR_S)}h`;
  if (s >= MINUTE_S) return `~${Math.floor(s / MINUTE_S)}m`;
  return "<1m";
}

/**
 * `uptime_s` -> the visually hidden spoken form of {@link uptimeFigure}: the same floored
 * unit in words, singular at exactly one (`about 1 day`), and `under 1 minute` below 60 s.
 */
export function uptimeSpoken(s: number): string {
  const spoken = (n: number, unit: string): string =>
    n === 1 ? `about 1 ${unit}` : `about ${count(n)} ${unit}s`;
  if (s >= DAY_S) return spoken(Math.floor(s / DAY_S), "day");
  if (s >= HOUR_S) return spoken(Math.floor(s / HOUR_S), "hour");
  if (s >= MINUTE_S) return spoken(Math.floor(s / MINUTE_S), "minute");
  return "under 1 minute";
}

/**
 * `samples` + `verdict` + `siblings_agree` -> the basis that always travels with an
 * estimate (D-142).
 *
 * **`consistent` is the SERVER's verdict, never inferred from the sample count**
 * (CR-02). Two distinct samples can reach state `estimate` with `verdict: "unverified"`
 * when no pair could be checked (for example a run-1 netxml reading with no run-1 `.cap`
 * beacon to compare it against). Reading `consistent` there would claim a linearity
 * check that never ran. Anything other than `"consistent"` is therefore treated as
 * unchecked, and an unchecked reading is worded like the one-beacon case: `unverified`
 * when nothing corroborates it, dropped in favour of the sibling count when siblings
 * agree. Only a checked sample set uses the `; ` join, so `N samples, consistent` stays
 * one unit and the corroboration a second.
 *
 * Returns `null` when `samples` is not a positive integer: the server only emits
 * `estimate` from a beacon, so this is a defensive arm the caller renders as
 * `basis not reported`.
 */
export function uptimeBasis(
  samples: number,
  verdict: string | null,
  siblingsAgree: number,
): string | null {
  if (!Number.isInteger(samples) || samples < 1) return null;
  const checked = samples >= 2 && verdict === "consistent";
  const sampleText = checked
    ? `${count(samples)} samples, consistent`
    : samples === 1
      ? "1 beacon"
      : `${count(samples)} samples`;
  const join = checked ? "; " : ", ";
  if (siblingsAgree >= 2) {
    return `${sampleText}${join}${count(siblingsAgree)} sibling radios agree`;
  }
  if (siblingsAgree === 1) {
    return `${sampleText}${join}1 sibling radio agrees`;
  }
  return checked ? sampleText : `${sampleText}, unverified`;
}

/**
 * The CLI subcommand that reads beacons into a session ingested before 7.1, named in the
 * `not_parsed` title. Held ONCE here: a pytest (Plan 08) parses this file and asserts the
 * shipped CLI exposes exactly this subcommand, so the title cannot drift from the CLI
 * (R-07.1-4).
 */
export const BACKFILL_COMMAND = "prowl backfill-beacons";

/** A Julian year in seconds: the unit the implausible title states a TSF in. */
const JULIAN_YEAR_S = 31_557_600;

/**
 * The uptime fact, as words. An estimate carries a floored, marked figure and its basis;
 * every other state is one of the named unknowns, whose cause text never holds a figure.
 */
export type UptimeText =
  | {
      kind: "estimate";
      figure: string;
      spoken: string;
      basis: string;
      /** Title for the defensive `basis not reported`; `null` for a real basis. */
      basisTitle: string | null;
      title: string;
      /** The server's `state` verbatim, for `data-uptime-state`. */
      state: string;
    }
  | { kind: "unknown"; cause: string; title: string; state: string }
  /** D-630: a Kismet capture holds no beacon timestamps; the fact is n/a, not unknown. */
  | { kind: "na"; text: string; title: string; collector: "kismet"; state: "na" };

/**
 * A reading's TSF in WHOLE seconds, floored. `tsf_us` is used when it is a finite number;
 * when it is null (the raw TSF is >= 2^63 and does not fit the server's signed integer)
 * the value comes from `tsf_hex` through `BigInt`, so no title can ever read `NaN`.
 */
function tsfSeconds(r: UptimeReading): number {
  if (r.tsf_us !== null && Number.isFinite(r.tsf_us)) return Math.floor(r.tsf_us / 1e6);
  return Number(BigInt(`0x${r.tsf_hex}`) / 1_000_000n);
}

/** Years to one decimal, FLOORED, with the integer part grouped: `7.8`, `1,902.4`. */
function yearsText(seconds: number): string {
  const tenths = Math.floor((seconds * 10) / JULIAN_YEAR_S);
  return `${count(Math.floor(tenths / 10))}.${tenths % 10}`;
}

/** `YYYY-MM-DD HH:MM:SS` from epoch seconds, read through the UTC getters only (D-135). */
function utcStamp(t: number): string {
  const d = new Date(t * 1000);
  const p = (n: number): string => String(n).padStart(2, "0");
  return (
    `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ` +
    `${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())}`
  );
}

/** `.cap run {n}`, `Kismet netxml`, or a source kind this build does not know, verbatim. */
function sourceLabel(r: UptimeReading): string {
  if (r.source === "cap") return r.run === null ? ".cap" : `.cap run ${r.run}`;
  if (r.source === "netxml") return "Kismet netxml";
  return r.source;
}

/**
 * The `implausible reading` title (D-143 amendment). It quotes the `.cap` reading (the
 * first one in `readings`, or the first reading of any source if no `.cap` reading is
 * present) as EVIDENCE, never as uptime.
 *
 * **"likely a corrupt frame" is branch A only.** Branch B is chosen iff
 * `verdict === "consistent"`: a distinct second sample advanced with the clock, so the
 * counter is running and calling it corrupt would state something PROWL did not measure.
 * The bound is `bound_s` in whole Julian years, so the server's constant is the only
 * statement of it (D-126).
 */
export function implausibleTitle(u: Uptime): string {
  const r = u.readings.find((x) => x.source === "cap") ?? u.readings[0];
  const bound = Math.round(u.bound_s / JULIAN_YEAR_S);
  const reads =
    r === undefined
      ? `TSF reads above the ${bound}-year bound`
      : `TSF reads ${yearsText(tsfSeconds(r))} years, above the ${bound}-year bound`;
  const why =
    u.verdict === "consistent"
      ? "A second sample advanced with the clock, so the counter is running normally but did not start from zero."
      : "No second sample advanced with it, so this is likely a corrupt frame.";
  const raw = r === undefined ? "" : ` Raw TSF 0x${r.tsf_hex}.`;
  return `${reads}, so it is not read as uptime. ${why}${raw}`;
}

/**
 * The `samples disagree` title: every distinct reading in time order (a COPY of
 * `readings` is sorted; a reading without a time sorts last), each quoted as a reading.
 */
export function disagreeTitle(u: Uptime): string {
  const ordered = [...u.readings].sort((a, b) => {
    if (a.t_utc === b.t_utc) return 0;
    if (a.t_utc === null) return 1;
    if (b.t_utc === null) return -1;
    return a.t_utc - b.t_utc;
  });
  const list = ordered
    .map((r) => {
      const s = tsfSeconds(r);
      const when = r.t_utc === null ? "an unrecorded time" : `${utcStamp(r.t_utc)} UTC`;
      return `${sourceLabel(r)} at ${when} read ${uptimeFigure(s)} (${count(s)} s)`;
    })
    .join("; ");
  return (
    `${count(ordered.length)} TSF samples do not advance with the clock: ${list}. ` +
    "The AP may have restarted between samples, so its uptime is ambiguous and no figure is shown."
  );
}

const NO_BEACON_TITLE =
  "No beacon from this AP was captured in this session's .cap, so there is no TSF reading to estimate uptime from.";
const NO_BEACON_NETXML =
  " Kismet's netxml holds one TSF value for it, which is not used because it may come from a probe response rather than a beacon.";

/**
 * The payload's `uptime` -> the words of the Uptime fact. One `if` per state in the
 * UI-SPEC table's order, then the verbatim-raw arm, then the null arm.
 *
 * The SERVER chose the state and its precedence; this only words it. The four unknown
 * causes are four different facts and never substitute for one another, and none of them
 * holds a figure (D-143). Every value is a plain string rendered by the caller as React
 * text or attribute, never as markup (T-07.1-16).
 */
export function uptimeText(uptime: Uptime | null | undefined): UptimeText {
  // The `uptime` absent arm. ref-drive: 0 (the schema says always present).
  if (uptime === null || uptime === undefined) {
    return {
      kind: "unknown",
      cause: "not reported",
      title: "the server returned no uptime for this row",
      state: "",
    };
  }
  const state = uptime.state;
  if (state === "na") {
    return {
      kind: "na",
      text: notCapturedText("kismet"),
      title: NA_TITLE_UPTIME,
      collector: "kismet",
      state: "na",
    };
  }
  if (state === "estimate") {
    // WR-04: an estimate without a finite figure is not reported, never read as zero.
    // `?? 0` here used to render `<1m` and "the counter stood at 0 s": a fabricated
    // reading, which D-143 forbids ("never a zero, never a guess").
    const s = uptime.uptime_s;
    if (s === null || s === undefined || !Number.isFinite(s)) {
      return {
        kind: "unknown",
        cause: "not reported",
        title: "the server returned an estimate without a figure",
        state,
      };
    }
    const basis = uptimeBasis(uptime.samples, uptime.verdict, uptime.siblings_agree);
    return {
      kind: "estimate",
      figure: uptimeFigure(s),
      spoken: uptimeSpoken(s),
      basis: basis ?? "basis not reported",
      basisTitle:
        basis === null ? "the server returned an estimate without a sample count" : null,
      title:
        `Read from this AP's beacon timestamp (TSF) in this session's capture: the counter stood at ${count(Math.floor(s))} s. ` +
        "Shown floored to the coarsest unit. An AP's counter can be reset or start from a non-zero value, so this is an estimate of uptime, not a measurement.",
      state,
    };
  }
  if (state === "not_parsed") {
    return {
      kind: "unknown",
      cause: "not parsed",
      title:
        "Beacon frames were not read for this session: it was ingested before beacon parsing existed, or the parse did not complete. " +
        `Run ${BACKFILL_COMMAND} with this session's folder to read them.`,
      state,
    };
  }
  if (state === "no_beacon") {
    const netxml = uptime.readings.some((r) => r.source === "netxml");
    return {
      kind: "unknown",
      cause: "no beacon captured",
      title: netxml ? NO_BEACON_TITLE + NO_BEACON_NETXML : NO_BEACON_TITLE,
      state,
    };
  }
  if (state === "implausible") {
    return {
      kind: "unknown",
      cause: "implausible reading",
      title: implausibleTitle(uptime),
      state,
    };
  }
  if (state === "disagree") {
    return {
      kind: "unknown",
      cause: "samples disagree",
      title: disagreeTitle(uptime),
      state,
    };
  }
  // A vocabulary this build does not know (a future server). Rendered verbatim as TEXT.
  return { kind: "unknown", cause: state, title: `uptime state: ${state}`, state };
}

/* ---------------------------------------------------------------------------------- *
 * The post-quantum verdict (D-145..D-165, 07.2-UI-SPEC §§ 3-8)
 * ---------------------------------------------------------------------------------- */

/**
 * The interpretation sentence (UI-SPEC § 4 `{INTERP}`) that ENDS every NIST title, held
 * once here. D-158: a NIST level is shown only as an interpretation, never as an
 * assessment, so no NIST title may be written without it.
 */
export const PQC_INTERP =
  "This is an interpretation: NIST defined its levels for candidate post-quantum algorithms, benchmarked against AES key search, and no network was assessed against a NIST process.";

/**
 * UI-SPEC § 4 `{ CSV}` (with its leading space): appended to a level title only when the
 * server says the figure is approximate (`bits_exact` false, D-155).
 */
export const PQC_CSV_WIDTH =
  " The cipher's key size was not captured in a beacon, so a 128-bit key is assumed.";

/**
 * The cipher-not-deployment caveat both bits titles end with (UI-SPEC § 3, D-156): a
 * figure describes the cipher, never the passphrase a PSK network actually depends on.
 */
export const PQC_CIPHER_CEILING =
  "This describes the cipher, not the deployment: a PSK network is only as strong as its passphrase, which can be cracked today without a quantum computer.";

/** The level titles' own caveat (UI-SPEC § 4), the same fact in the NIST wording. */
const PQC_LEVEL_CAVEAT =
  "The level describes the cipher, not the deployment: a PSK network is only as strong as its passphrase, and PBKDF2 over a weak passphrase can be cracked today without a quantum computer.";

const PQC_APPROX_LEAD = "Approximate: the cipher's key size was not captured in a beacon.";

const PQC_NO_BITS_TITLE = "the server returned no bit figure for a symmetric-only verdict";
const PQC_NO_NIST_TITLE = "the server returned no NIST level for a symmetric-only verdict.";

/**
 * The `PQ bits` cell and detail fact (UI-SPEC § 3). A figure carries its visible text,
 * its spoken form, the detail fact's muted suffix and the title; a figure-less verdict
 * carries one of four distinct causes (`falls to Shor`, `broken today`, `not
 * classified`, `not reported`), which never substitute for one another.
 */
export type PqcBitsCell =
  | { kind: "figure"; figure: string; spoken: string; title: string; detailSuffix: string }
  | { kind: "none"; cause: string; title: string };

/**
 * The `≈ NIST level` cell and detail fact (UI-SPEC § 4). `level` always carries `≈`;
 * `none` (`— (none)`) is a KNOWN answer for a figure-less bucket, not an unknown one;
 * `unknown` renders as an `UnknownValue` with its title.
 */
export type PqcNistCell =
  | { kind: "level"; visible: string; spoken: string; title: string }
  | { kind: "none"; visible: "— (none)"; spoken: "no NIST equivalent"; title: string }
  | { kind: "unknown"; title: string };

/**
 * A verdict as the basis builder reads it: the row surface, plus the detail's AKMs and
 * pairwise ciphers when held.
 */
type PqcBasisInput = PqcVerdict & { akms?: PqcAkm[]; pairwise?: PqcCipher[] };

/**
 * An AKM's display name: the server's, or `unrecognised {selector}` when it has none, or
 * bare `unrecognised` when it carries no selector or token either (FE-WR-04: the Kismet
 * arm's AKMs have neither).
 */
function akmName(a: PqcAkm): string {
  if (a.name !== null) return a.name;
  // Capture text in a sentence goes through escapeCapture once here; the sink renders it plain (261018-px9).
  const id = a.selector ?? a.token ?? null;
  return id === null || id === "" ? "unrecognised" : `unrecognised ${escapeCapture(id)}`;
}

/**
 * The Kismet PQC copy (D-580, D-597, UI-SPEC Component 10), operator-locked. A row whose
 * `pqc.source` is `kismet` is decided from Kismet's per-network security record, so no
 * sentence on it names airodump or a beacon.
 */
export const PQC_KISMET_EVIDENCE = "Kismet's security record";
export const PQC_KISMET_EVIDENCE_TITLE =
  "Decided from Kismet's per-network security record (its crypt bitfield), which separates CCMP-128 from CCMP-256.";
export const PQC_KISMET_NO_EVIDENCE_BASIS =
  "Not classified: Kismet kept no security record for this network, so there is no evidence to classify.";
export const PQC_KISMET_UNCLASSIFIED_BASIS =
  "Not classified: Kismet recorded only group or management protection for this network and no pairwise cipher PROWL recognises, so it is not guessed into a bucket.";
export const PQC_KISMET_AKM_WHERE = "Kismet's security record lists";
/** The bits-cell title lead for a Kismet row (the record, not a beacon, supplied the cipher). */
const PQC_KISMET_BITS_LEAD = "Read from Kismet's security record:";
/** The raw-line lead for a Kismet row: the stored security string, never airodump's fields. */
export const PQC_KISMET_RAW_LEAD = "Kismet security string: ";

/**
 * The cipher list that decided an `akm_not_captured` verdict (CR-01): the beacon's
 * pairwise ciphers by server name (the row surface, which holds no names, uses the
 * verbatim selectors) when the beacon decided; airodump's `cipher_raw` when the CSV did.
 * `""` when the deciding list is empty.
 */
function pqcOfferedCiphers(pqc: PqcBasisInput): string {
  // Capture text in a sentence goes through escapeCapture once here; the sink renders it plain (261018-px9).
  if (pqc.source === "beacon_ie") {
    if (pqc.pairwise !== undefined) {
      return pqc.pairwise
        .map((c) => c.name ?? `unrecognised ${escapeCapture(c.selector ?? c.token ?? "")}`)
        .join(", ");
    }
    return (pqc.pairwise_selectors ?? []).map(escapeCapture).join(" ");
  }
  return escapeCapture(pqc.cipher_raw ?? "");
}

/**
 * The lead line's basis sentence (UI-SPEC § 5, D-163, PQC-03): one sentence per server
 * `cause`, verbatim, then the verbatim-raw defensive arm and the null arm.
 *
 * It reads `cause`, `source`, `cipher_raw`, the beacon's `pairwise` / `pairwise_selectors`
 * and the server's `akms[].kind` / `name` / `selector` only. It never maps a selector
 * or `security_class` to a bucket (D-149): which AKMs are public-key, PSK-family or
 * unrecognised is the server's `kind`, not a browser table.
 *
 * **`wpa_no_cipher` never claims TKIP** (operator confirmation 2026-10-01): its sentence
 * says only that WPA was recorded with no cipher advertised, that PROWL treats it as the
 * worst case, and that TKIP was NOT observed.
 *
 * On the ROW surface (`akms` absent, ref-drive 0 for this arm) `akm_unrecognised` cannot
 * name which selector is unrecognised, because the row carries selectors but not their
 * kinds; the sentence then drops its parenthetical rather than guess.
 */
export function pqcBasis(pqc: PqcBasisInput): string {
  const cause = pqc.cause;
  const akms = pqc.akms ?? [];
  const names = (pick: (a: PqcAkm) => boolean): string =>
    akms.filter(pick).map(akmName).join(", ");
  if (cause === null) return "The server returned no basis for this verdict.";
  if (pqc.source === "kismet" && cause === "no_evidence") return PQC_KISMET_NO_EVIDENCE_BASIS;
  if (cause === "kismet_unclassified") return PQC_KISMET_UNCLASSIFIED_BASIS;
  if (cause === "open") {
    return "Broken today, no quantum computer needed: the network is open, so its traffic is not encrypted.";
  }
  if (cause === "wep") {
    return "Broken today, no quantum computer needed: its only protection is WEP, whose key can be recovered from captured traffic.";
  }
  if (cause === "tkip_only") {
    return "Broken today, no quantum computer needed: the only cipher it offers is TKIP, which is deprecated and has practical attacks today.";
  }
  if (cause === "wpa_no_cipher") {
    return "Only encrypted data frames were heard: airodump recorded WPA, but no beacon advertised a cipher or key establishment. PROWL treats this as the worst case, broken today. It does not mean TKIP was observed.";
  }
  if (cause === "shor") {
    return `Shor's algorithm breaks the public-key key exchange this network advertises (${names((a) => a.kind === "public_key")}). A quantum computer able to run it defeats this exchange outright, which is why it is more exposed here than a PSK network.`;
  }
  if (cause === "grover") {
    return `Grover's algorithm halves the strength of the symmetric key. Key establishment here is PSK only (${names(() => true)}), so there is no public-key exchange for Shor's algorithm to break.`;
  }
  if (cause === "allowlisted") {
    return `Key establishment uses an AKM on PROWL's post-quantum allowlist (${names(() => true)}).`;
  }
  if (cause === "no_evidence") {
    // WR-01: a beacon row whose security fields were never decoded is no evidence, but
    // it WAS parsed, so the sentence must not claim otherwise.
    if (pqc.ie_kind !== null) {
      return "Not classified: no security evidence was captured. airodump's privacy, cipher and auth fields are all empty, and this session's beacon was parsed but its security fields could not be decoded.";
    }
    return "Not classified: no security evidence was captured. airodump's privacy, cipher and auth fields are all empty, and no beacon was parsed for this network.";
  }
  if (cause === "akm_not_captured") {
    // CR-01: the parenthesis names the cipher list that DECIDED -- the beacon's pairwise
    // list when the beacon decided, airodump's cipher field when the CSV did -- and is
    // dropped rather than rendered as an empty `()`.
    const offered = pqcOfferedCiphers(pqc);
    const list = offered === "" ? "" : ` (${offered})`;
    return `Not classified: a non-broken cipher is offered${list}, but the key establishment was not captured, so PROWL does not guess between Shor and Grover.`;
  }
  if (cause === "akm_unrecognised") {
    // CR-01: the CSV path emits this cause too; the sentence names the real source.
    const where =
      pqc.source === "csv"
        ? "airodump's auth field lists"
        : pqc.source === "beacon_ie"
          ? "the beacon advertises"
          : pqc.source === "kismet"
            ? PQC_KISMET_AKM_WHERE
            : "this network advertises";
    // FE-WR-04: one builder for both forms, so the parenthesis-free sentence cannot drift.
    const sentence = (paren: string): string =>
      `Not classified: ${where} a key establishment PROWL does not recognise${paren}, so it is not guessed into a bucket.`;
    if (pqc.akms === undefined) return sentence("");
    // FE-WR-04: an unrecognised AKM with no selector or token (the Kismet arm) names
    // nothing, so the parenthesis is dropped rather than rendered as an empty `()`.
    // Capture text in a sentence goes through escapeCapture once here; the sink renders it plain (261018-px9).
    const unrecognised = akms
      .filter((a) => a.kind === "unrecognised")
      .map((a) => a.selector ?? a.token ?? "")
      .filter((id) => id !== "")
      .map(escapeCapture);
    return sentence(unrecognised.length === 0 ? "" : ` (${unrecognised.join(", ")})`);
  }
  if (cause === "cmac_ambiguous") {
    return "Not classified: airodump's auth field says CMAC, which it writes for two different key establishments, PSK-SHA256 (symmetric) and FT-802.1X-SHA384 (public-key), and no beacon was parsed to tell them apart.";
  }
  if (cause === "wpa_no_cipher_unknown") {
    return "Not classified: only encrypted data frames were heard. airodump recorded WPA, but no beacon advertised a cipher or key establishment.";
  }
  // csv_unclassified, cipher_unrecognised (no UI-SPEC copy, ref-drive 0) and any future
  // token: rendered verbatim as TEXT, never interpreted.
  return `Verdict basis: ${cause}.`;
}

/**
 * The server's `bits` / `bits_exact` / `bucket` / `cause` -> the `PQ bits` cell
 * (D-154..D-156, UI-SPEC § 3, PQC-06).
 *
 * **The browser never computes a figure.** `N` is the server's `bits`; the title's
 * `{2N}` is display arithmetic on that figure, not a derivation. The three figure-less
 * buckets are tested FIRST, so even a server that sent a figure for one of them cannot
 * make this cell show it (D-154), and no arm ever shows `0`.
 */
export function pqcBitsCell(pqc: PqcVerdict | null | undefined): PqcBitsCell {
  if (pqc === null || pqc === undefined) {
    return { kind: "none", cause: "not reported", title: PQC_NO_BITS_TITLE };
  }
  if (pqc.bucket === "quantum_vulnerable") {
    return {
      kind: "none",
      cause: "falls to Shor",
      title:
        "No figure: this network's key establishment is public-key, which Shor's algorithm breaks, so there is no post-quantum strength to quote.",
    };
  }
  if (pqc.bucket === "broken_today") {
    return {
      kind: "none",
      cause: "broken today",
      title:
        pqc.cause === "wpa_no_cipher"
          ? "No figure: PROWL treats this network as broken today (worst case), because no beacon advertised a cipher."
          : "No figure: this network is broken without a quantum computer, so there is no strength to quote.",
    };
  }
  if (pqc.bucket === "unknown") {
    return {
      kind: "none",
      cause: "not classified",
      title: `No figure: this network could not be classified, so no strength is quoted. ${pqcBasis(pqc)}`,
    };
  }
  const n = pqc.bits;
  // D-154: no figure is never a zero. A null (or non-positive) figure is not reported.
  if (n === null || !Number.isFinite(n) || n <= 0) {
    return { kind: "none", cause: "not reported", title: PQC_NO_BITS_TITLE };
  }
  const arithmetic = `weakest cipher a client can negotiate has a ${count(2 * n)}-bit key, which an idealised Grover search reduces to ${count(n)} bits.`;
  if (pqc.bits_exact === true) {
    return {
      kind: "figure",
      figure: count(n),
      spoken: `${count(n)} bits`,
      detailSuffix: " bits",
      title: `${pqc.source === "kismet" ? PQC_KISMET_BITS_LEAD : "Read from this session's beacon:"} the ${arithmetic} ${PQC_CIPHER_CEILING}`,
    };
  }
  // Approximate (D-155): the CSV path only ever assumes a 128-bit key, so the 64-bit
  // title says so literally; any other N keeps the exact-row arithmetic.
  const approx =
    n === 64
      ? `${PQC_APPROX_LEAD} airodump's CSV names the cipher without its key size, so a 128-bit key is assumed, which an idealised Grover search reduces to 64 bits.`
      : `${PQC_APPROX_LEAD} The ${arithmetic}`;
  return {
    kind: "figure",
    figure: `≈${count(n)}`,
    spoken: `about ${count(n)} bits`,
    detailSuffix: " bits, approximate",
    title: `${approx} ${PQC_CIPHER_CEILING}`,
  };
}

/** The two levels the server sends today (D-157): number, key size and AES variant. */
const PQC_LEVELS: Record<string, { level: string; key: string; aes: string }> = {
  L1: { level: "1", key: "128", aes: "AES-128" },
  L5: { level: "5", key: "256", aes: "AES-256" },
};

/**
 * The server's `nist` / `bucket` / `cause` / `bits_exact` -> the `≈ NIST level` cell
 * (D-157, D-158, UI-SPEC § 4, PQC-07).
 *
 * Every visible level carries `≈` (never a bare `L1`, never a zero level); `— (none)` is
 * worded differently for `quantum_vulnerable` (Shor) and `broken_today` (no quantum
 * computer needed), because they are different facts; and every title, in every arm,
 * ENDS with {@link PQC_INTERP}.
 */
export function pqcNistCell(pqc: PqcVerdict | null | undefined): PqcNistCell {
  if (pqc === null || pqc === undefined) {
    return { kind: "unknown", title: `${PQC_NO_NIST_TITLE} ${PQC_INTERP}` };
  }
  if (pqc.bucket === "quantum_vulnerable") {
    return {
      kind: "none",
      visible: "— (none)",
      spoken: "no NIST equivalent",
      title: `No NIST equivalent: the key exchange is public-key and falls to Shor's algorithm, so no key search stands between an attacker and the session keys. ${PQC_INTERP}`,
    };
  }
  if (pqc.bucket === "broken_today") {
    const why =
      pqc.cause === "wpa_no_cipher"
        ? "No NIST equivalent: PROWL treats this network as broken today (worst case), because no beacon advertised a cipher."
        : "No NIST equivalent: this network is broken without a quantum computer.";
    return {
      kind: "none",
      visible: "— (none)",
      spoken: "no NIST equivalent",
      title: `${why} ${PQC_INTERP}`,
    };
  }
  if (pqc.bucket === "unknown") {
    return {
      kind: "unknown",
      title: `No level: this network could not be classified. ${PQC_INTERP}`,
    };
  }
  const nist = pqc.nist;
  if (nist === null) {
    return { kind: "unknown", title: `${PQC_NO_NIST_TITLE} ${PQC_INTERP}` };
  }
  const known = Object.hasOwn(PQC_LEVELS, nist) ? PQC_LEVELS[nist] : undefined;
  if (known === undefined) {
    // A level this build does not know: verbatim, still marked ≈, still interpreted.
    return {
      kind: "level",
      visible: `≈ ${nist}`,
      spoken: `roughly ${nist}`,
      title: `nist: ${nist} ${PQC_INTERP}`,
    };
  }
  const csv = pqc.bits_exact === false ? PQC_CSV_WIDTH : "";
  return {
    kind: "level",
    visible: `≈ ${nist}`,
    spoken: `roughly NIST level ${known.level}`,
    title:
      `Roughly NIST level ${known.level}: the weakest cipher a client can negotiate has a ${known.key}-bit key, the ${known.aes} key search that defines level ${known.level}. ` +
      `${PQC_LEVEL_CAVEAT}${csv} ${PQC_INTERP}`,
  };
}

/**
 * One `Key establishment` or `Ciphers offered` list item, in structured parts so the
 * layout can set `{name}` in sans and `{selector}` / `({token})` in mono (UI-SPEC § 6).
 * A beacon item carries `selector`, a CSV item `token`; `unrecognised` marks an item
 * the server could not name, which the layout renders as `unrecognised {selector}`.
 */
export interface PqcItem {
  name: string | null;
  selector: string | null;
  token: string | null;
  unrecognised: boolean;
}

/**
 * One raw-line value (UI-SPEC § 8): a recorded value verbatim, a recorded EMPTY field
 * (`(empty)`, not an unknown), or no field at all (`UnknownValue` with its title).
 */
export type PqcRawValue =
  | { kind: "value"; text: string }
  | { kind: "empty" }
  | { kind: "null"; title: string };

/** The expanded row's whole Post-quantum section, as words (UI-SPEC §§ 5-8). */
export type PqcText =
  | {
      bucket: string | null;
      source: string | null;
      basis: string;
      akms: PqcItem[];
      akmsAbsentTitle: string | null;
      ciphers: PqcItem[];
      ciphersCsv: string | null;
      ciphersAbsentTitle: string | null;
      evidence: string;
      evidenceTitle: string;
      bits: PqcBitsCell;
      nist: PqcNistCell;
      notes: string[];
      raw: { privacy: PqcRawValue; cipher: PqcRawValue; auth: PqcRawValue };
      /** `kismet`: the raw line is the one stored security string, led by Kismet's name. */
      rawFamily: "airodump" | "kismet";
    }
  | { absent: true; title: "the server returned no post-quantum verdict for this observation" };

/**
 * N5's words for the server's `broken_paths` tokens (`backend/pqc.py::BROKEN_PATHS`).
 * Read through `Object.hasOwn`, so a token named like an `Object.prototype` member is
 * printed verbatim rather than resolved to an inherited value (T-07.2-16).
 */
const PQC_PATH_WORD: Record<string, string> = {
  open: "an open path",
  wep: "WEP",
  tkip: "TKIP",
};

/** The broken path a `broken_today` cause names, so N5 lists only the OTHER paths. */
const PQC_PRIMARY_PATH: Record<string, string> = {
  open: "open",
  wep: "wep",
  tkip_only: "tkip",
};

const pathWord = (token: string): string =>
  Object.hasOwn(PQC_PATH_WORD, token) ? PQC_PATH_WORD[token] : token;

/** `a`, `a and b`, `a, b and c`. */
function andList(items: readonly string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

/**
 * The notes N1-N9 (UI-SPEC § 7), in that order, each only when its server-field
 * condition holds. Every sentence is the approved copy, verbatim.
 *
 * - N1 (D-146): a public-key network that also offers a PSK-family AKM is exposed on
 *   the downgrade path too.
 * - N2 (PQC-03, D-163): the forward-secrecy fact, ONLY for `quantum_weakened`.
 * - N3 (D-147): a broken legacy cipher offered beside the non-broken one.
 * - N4 (D-148): an open path beside a secured one.
 * - N5: a broken network's OTHER broken paths (the primary cause is the basis).
 * - N10 (WR-02): a symmetric-only verdict that also offers an unrecognised pairwise
 *   cipher, for which the server quotes no figure; placed before N6.
 * - N6 (D-158): whenever a level is shown; its PSK sentence is dropped when no AKM is
 *   PSK-family.
 * - N7 / N8 / N9 (D-152, D-151): the beacon resolved a blank CSV, contradicted it, or
 *   carried no element at all while the CSV claimed a protected path.
 *
 * It reads `bucket`, `cause`, `nist`, `akms[].kind`, `pairwise[].broken`,
 * `legacy_ciphers`, `open_path`, `broken_paths`, `disagreement`, `ie_kind` and
 * `privacy_raw` only, and never decides a bucket itself (D-149). D-164: this builder has no note for the facts D-164 excludes.
 */
export function pqcNotes(pqc: PqcDetail): string[] {
  const notes: string[] = [];
  const bucket = pqc.bucket;
  const hasPsk = pqc.akms.some((a) => a.kind === "psk");
  // N1
  if (bucket === "quantum_vulnerable" && hasPsk) {
    const psk = pqc.akms.filter((a) => a.kind === "psk").map(akmName).join(", ");
    notes.push(
      `Also offers PSK (${psk}), so it is exposed on both paths: Shor's algorithm on the public-key exchange, and a downgrade to the PSK path, which has no forward secrecy.`,
    );
  }
  // N2
  if (bucket === "quantum_weakened") {
    notes.push(
      "No forward secrecy: anyone who recorded a handshake and later learns the passphrase can decrypt that past traffic. No quantum computer is needed.",
    );
  }
  // N3
  const legacy = pqc.legacy_ciphers;
  if (legacy.length > 0 && bucket !== "broken_today") {
    notes.push(
      legacy.length === 1
        ? `Also offers ${legacy[0]}, which is broken today. The bucket follows the non-broken cipher a client can negotiate, but a client that settles on ${legacy[0]} is exposed now.`
        : `Also offers ${andList(legacy)}, which are broken today. The bucket follows the non-broken cipher a client can negotiate, but a client that settles on one of them is exposed now.`,
    );
  }
  // N4
  if (pqc.open_path && bucket !== "broken_today") {
    notes.push(
      "Also advertises an open path with no encryption. The bucket follows the secured path, but a client that joins the open path is exposed now.",
    );
  }
  // N5
  if (bucket === "broken_today" && pqc.broken_paths.length > 1) {
    const cause = pqc.cause;
    const primary =
      cause !== null && Object.hasOwn(PQC_PRIMARY_PATH, cause)
        ? PQC_PRIMARY_PATH[cause]
        : null;
    const others = pqc.broken_paths.filter((p) => p !== primary).map(pathWord);
    if (others.length > 0) {
      notes.push(`Also offers ${andList(others)}, which is also broken today.`);
    }
  }
  // N10 (WR-02, code review 2026-10-01): the server quotes no figure when an
  // unrecognised pairwise cipher is offered beside a recognised one; say why.
  // Capture text in a sentence goes through escapeCapture once here; the sink renders it plain (261018-px9).
  const unrecognisedCiphers = pqc.pairwise
    .filter((c) => c.broken === null)
    .map((c) => escapeCapture(c.selector ?? c.token ?? ""));
  if (
    (bucket === "quantum_weakened" || bucket === "pqc_safe") &&
    unrecognisedCiphers.length > 0
  ) {
    const what =
      unrecognisedCiphers.length === 1
        ? "a cipher PROWL does not recognise"
        : "ciphers PROWL does not recognise";
    notes.push(
      `Also offers ${what} (${unrecognisedCiphers.join(", ")}), so no bit figure or NIST level is quoted: the weakest cipher a client can negotiate is not known.`,
    );
  }
  // N6
  if (pqc.nist !== null) {
    const psk = hasPsk
      ? " A PSK network is only as strong as its passphrase: PBKDF2 over a weak passphrase can be cracked today, without a quantum computer."
      : "";
    notes.push(
      `The bits and NIST level describe the cipher, not the deployment.${psk} The NIST level is an interpretation: NIST defined its levels for candidate post-quantum algorithms, benchmarked against AES key search, and this network was not assessed against a NIST process.`,
    );
  }
  // N7 / N8 / N9 (CR-01: each sentence only where its claim is true)
  const d = pqc.disagreement;
  if (d !== null) {
    const privacy = pqc.privacy_raw ?? "";
    if (pqc.ie_kind === "none" && privacy !== "") {
      // N9 first: a beacon with no RSN/WPA element names no key establishment, so N7's
      // claim would be false for it whatever the CSV bucket is.
      // Capture text in a sentence goes through escapeCapture (261018-px9).
      notes.push(
        `This session's beacon carried no RSN or WPA information element, but airodump's summary says ${escapeCapture(privacy)}. The beacon decides.`,
      );
    } else if (d.csv_bucket === "unknown" && pqc.ie_kind !== "none" && pqc.akms.length > 0) {
      // N7 only when the beacon really supplied the AKMs that resolve the blank CSV.
      notes.push(
        "airodump's CSV summary could not classify this network; this session's beacon names its key establishment, so the beacon decides.",
      );
    } else {
      notes.push(
        `airodump's summary says ${pqcLabel(d.csv_bucket)}; the beacon advertises ${pqcLabel(d.ie_bucket)}. The beacon decides, because it is the frame itself and the CSV is airodump's summary of it.`,
      );
    }
  }
  return notes;
}

/** One raw CSV field: verbatim, `(empty)`, or not recorded. */
function rawValue(v: string | null, field: string): PqcRawValue {
  if (v === null) return { kind: "null", title: `no ${field} field is recorded for this row` };
  if (v === "") return { kind: "empty" };
  return { kind: "value", text: v };
}

/**
 * The raw line (UI-SPEC § 8, D-150, D-60): airodump's three CSV fields VERBATIM, for
 * every bucket, so the spreadsheet value is always visible beside the verdict.
 */
export function pqcRawLine(pqc: PqcVerdict): {
  privacy: PqcRawValue;
  cipher: PqcRawValue;
  auth: PqcRawValue;
} {
  return {
    privacy: rawValue(pqc.privacy_raw, "privacy"),
    cipher: rawValue(pqc.cipher_raw, "cipher"),
    auth: rawValue(pqc.auth_raw, "auth"),
  };
}

/** The Evidence fact and its title (UI-SPEC § 6, amended P-3 for `ie_kind` none). */
function pqcEvidence(pqc: PqcDetail): { evidence: string; evidenceTitle: string } {
  if (pqc.source === "kismet") {
    return { evidence: PQC_KISMET_EVIDENCE, evidenceTitle: PQC_KISMET_EVIDENCE_TITLE };
  }
  if (pqc.source === "beacon_ie") {
    if (pqc.ie_kind === "none") {
      return {
        evidence: "this session's beacon",
        evidenceTitle:
          "Decided from this session's beacon: it carried no RSN or WPA information element, so the privacy bit decides.",
      };
    }
    const raw: string[] = [];
    if (pqc.rsn_raw_hex !== null) raw.push(`RSN ${pqc.rsn_raw_hex}`);
    if (pqc.wpa1_raw_hex !== null) raw.push(`WPA1 ${pqc.wpa1_raw_hex}`);
    const kind = pqc.ie_kind === null ? "" : ` (${pqc.ie_kind} information element)`;
    // Defensive: with no hex the title stops rather than end on an empty `Raw: `.
    const tail = raw.length > 0 ? ` Raw: ${raw.join("; ")}` : "";
    return {
      evidence: "this session's beacon",
      evidenceTitle: `Decided from this session's beacon${kind}.${tail}`,
    };
  }
  // WR-01: the server lets the CSV decide (or reports no evidence) when this session's
  // beacon row carries an `ie_kind` but no decoded suite or privacy bit. It was parsed,
  // so neither title may say "no beacon".
  if (pqc.source === "csv" && pqc.ie_kind !== null) {
    return {
      evidence: "airodump's CSV summary",
      evidenceTitle:
        "Decided from airodump's CSV fields: this session's beacon was parsed, but its security fields could not be decoded, so the beacon cannot decide.",
    };
  }
  if (pqc.source === null && pqc.ie_kind !== null) {
    return {
      evidence: "none captured",
      evidenceTitle:
        "This session's beacon was parsed, but its security fields could not be decoded, and airodump's CSV security fields are empty.",
    };
  }
  if (pqc.source === "csv") {
    return {
      evidence: "airodump's CSV summary",
      evidenceTitle:
        "Decided from airodump's CSV fields, because no beacon with an RSN or WPA information element was parsed for this network in this session.",
    };
  }
  if (pqc.source === null) {
    return {
      evidence: "none captured",
      evidenceTitle: "No beacon was parsed and airodump's CSV security fields are empty.",
    };
  }
  // A source this build does not know: verbatim, never interpreted.
  return { evidence: pqc.source, evidenceTitle: `source: ${pqc.source}` };
}

/**
 * The observation's `pqc` -> every word of the expanded row's Post-quantum section
 * (UI-SPEC §§ 5-8, D-150, D-163). `NetworkDetail.tsx` only lays out what this returns.
 *
 * **One builder per sentence:** `bits` and `nist` ARE {@link pqcBitsCell} and
 * {@link pqcNistCell}, the table cells' builders, so a cell and its detail fact cannot
 * drift; `basis` is {@link pqcBasis}, `notes` {@link pqcNotes}, `raw` {@link pqcRawLine}.
 * Nothing here derives a bucket, a figure or a level (D-149). Every value is a plain
 * string the caller renders as React text, never as markup (T-07.2-15).
 */
export function pqcText(pqc: PqcDetail | null | undefined): PqcText {
  if (pqc === null || pqc === undefined) {
    return {
      absent: true,
      title: "the server returned no post-quantum verdict for this observation",
    };
  }
  const akms: PqcItem[] = pqc.akms.map((a) => ({
    name: a.name,
    selector: a.selector,
    token: a.token,
    unrecognised: a.name === null,
  }));
  const csvCiphers =
    pqc.source === "csv" && pqc.cipher_raw !== null && pqc.cipher_raw !== ""
      ? pqc.cipher_raw
      : null;
  const ciphers: PqcItem[] =
    csvCiphers === null
      ? pqc.pairwise.map((c) => ({
          name: c.name,
          selector: c.selector,
          token: c.token,
          unrecognised: c.name === null,
        }))
      : [];
  return {
    bucket: pqc.bucket,
    source: pqc.source,
    basis: pqcBasis(pqc),
    akms,
    akmsAbsentTitle:
      akms.length === 0 ? "no key establishment was captured for this network" : null,
    ciphers,
    ciphersCsv: csvCiphers,
    ciphersAbsentTitle:
      csvCiphers === null && ciphers.length === 0
        ? "no cipher was captured for this network"
        : null,
    ...pqcEvidence(pqc),
    bits: pqcBitsCell(pqc),
    nist: pqcNistCell(pqc),
    notes: pqcNotes(pqc),
    raw: pqcRawLine(pqc),
    rawFamily: pqc.source === "kismet" ? "kismet" : "airodump",
  };
}

/* ---------------------------------------------------------------------------------- *
 * The Probed SSIDs cell (D-119 amended, D-125, UI-SPEC § 15)
 * ---------------------------------------------------------------------------------- */

export type ProbesCellKind = "randomized" | "none" | "redacted" | "list";

export type ProbesCell =
  | { kind: "randomized" | "none" | "redacted"; text: string; title: string }
  | { kind: "list"; essids: string[] };

/**
 * A client's `randomized` flag + the RESPONSE's `ProbeTally` -> the probes cell.
 *
 * **It reads the response, never the Show probed SSIDs switch** (D-125). The switch
 * decides what is requested; this decides what the browser actually holds. If they
 * disagree -- a stale response, a server that ignored the parameter -- the cell tells
 * the truth about the response (T-07-11).
 *
 * First match wins, and the ORDER is the contract; each arm says why it sits where it
 * does.
 */
export function probesCell(randomized: boolean, tally: ProbeTally): ProbesCell {
  // ARM 1 -- randomized, FIRST: a randomized MAC's probes are never listed, whatever
  // the tally holds. ref-drive: 4 associated randomized clients carry probes, so a later
  // position would print their names.
  if (randomized) {
    return {
      kind: "randomized",
      text: "not listed for randomized MACs",
      title:
        "Probes from a randomized MAC are not listed here, whatever Show probed SSIDs is set to.",
    };
  }
  // ARM 2 -- zero probes, BEFORE the null test (M9). The revealed fallback shape
  // `{redacted: false, probes: 0, essids: null}` from `queries.network_detail` has a
  // null `essids`; testing null first would call a client that probed for nothing
  // "redacted", claiming a withholding that never happened.
  if (tally.probes === 0) {
    return {
      kind: "none",
      text: "none recorded",
      title: "this client was not recorded probing for any SSID in this session",
    };
  }
  // ARM 3 -- names withheld, or simply not held. `essids === null` with
  // `redacted: false` is a server that ignored the parameter: the browser holds no
  // names, so it says "redacted" rather than rendering an empty list.
  if (tally.redacted || tally.essids === null) {
    const n = tally.probes;
    return {
      kind: "redacted",
      text: n === 1 ? "redacted (1 probed SSID)" : `redacted (${count(n)} probed SSIDs)`,
      title: "Turn on Show probed SSIDs in the filter bar to see these names.",
    };
  }
  // ARM 4 -- revealed names, in server order (`ORDER BY mac, essid`). Each is
  // attacker-authored text and is rendered as a React text child only (D-120).
  return { kind: "list", essids: tally.essids.map((e) => e.essid) };
}

/* ---------------------------------------------------------------------------------- *
 * The associated-clients order (D-118)
 * ---------------------------------------------------------------------------------- */

/**
 * `best_power` descending, then airodump's `-1` and null together, ties by `mac`
 * ascending. Returns a NEW array; the input is not mutated.
 *
 * The tie-break is a plain `<` comparison, not `localeCompare`: MACs are fixed-width
 * hex and the order must not move with the viewer's locale.
 *
 * **airodump's `-1` is "no reading" and sorts with null, LAST** (D-301, A-11-7): the
 * sub-table renders it as the same dash the Power column of the row it expands shows
 * (`NO_READING_REASON`), so it must not lead the list as the strongest client. Phase 7's
 * "-1 sorts FIRST" (R-07-2) is superseded. ref-drive: 190 of 432 associated rows.
 */
export function sortClients(
  clients: readonly ClientObservation[],
): ClientObservation[] {
  const reading = (p: number | null): number | null => (p === null || p === -1 ? null : p);
  return [...clients].sort((a, b) => {
    const pa = reading(a.best_power);
    const pb = reading(b.best_power);
    if (pa !== pb) {
      if (pa === null) return 1;
      if (pb === null) return -1;
      return pb - pa;
    }
    return a.mac < b.mac ? -1 : a.mac > b.mac ? 1 : 0;
  });
}
