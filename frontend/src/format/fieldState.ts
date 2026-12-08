/**
 * The three-state field copy (Phase 25, PAR-02, NAT-03, NAT-04; D-584, D-608, D-618, D-622).
 *
 * This module is the copy home for every string a collector-specific field shows in its
 * `na` and `unknown` states, every PMF value title and visible cause, every Mobile value,
 * title, cause, detail line and popup text, and the span figure. No string is inlined in
 * JSX. PMF value labels come from `posture.ts` `PMF_LABEL` and are never re-declared here.
 * `spanText`, the n/a sentences and the visible causes are twinned in
 * `backend/field_state.py` and pinned by `frontend/src/test/field-state-golden.json`.
 */

import type { PmfKey } from "../api/types.ts";
import { count } from "./count.ts";
import type { CollectorKind } from "./collector.ts";
import { NA_TITLE_UPTIME, notCapturedText } from "./notCaptured.ts";
import { PMF_LABEL } from "./posture.ts";

/** The named threshold: a span above this is a mobile device (D-618). */
export const MOBILE_THRESHOLD_M = 1000;

// notCapturedText and NA_TITLE_UPTIME live in the leaf `notCaptured.ts` (no imports of its
// own), so `networkDetail.ts` can use them without an import cycle through `posture.ts`.
export { NA_TITLE_UPTIME, notCapturedText };

/** The kismet_type n/a cell text and title (LOCKED D-581, D-622); moved from table/columns.tsx. */
export const KISMET_TYPE_NOT_CAPTURED = notCapturedText("airodump");
export const KISMET_TYPE_NOT_CAPTURED_TITLE = "airodump does not record a Kismet device type.";
/** PMF is never n/a today (D-609); defensive title for the closed union's na arm. */
export const NA_TITLE_PMF = "This collector does not record PMF.";

export const NA_TITLE_MOBILE =
  "airodump records no location box for a device, so PROWL has no span to flag.";

/* ---- PMF (UI-SPEC 2a) ---- */

export type PmfUnknownReason =
  | "undecoded"
  | "no_rsn_element"
  | "no_beacon"
  | "beacons_not_parsed"
  | "pre_v3";

const PMF_UNKNOWN_PREFIX = "PMF unknown: ";
const PRE_V3_SENTENCE = "ingested before PROWL read this from Kismet. Re-ingest with --replace to read it.";

export function pmfUnknownTitle(reason: string, collector: CollectorKind): string {
  switch (reason) {
    case "undecoded":
      return `${PMF_UNKNOWN_PREFIX}RSN element present, PMF bits not decoded`;
    case "no_rsn_element":
      return collector === "kismet"
        ? `${PMF_UNKNOWN_PREFIX}Kismet's SSID record shows no RSN`
        : `${PMF_UNKNOWN_PREFIX}beacon had no RSN element`;
    case "no_beacon":
      return collector === "kismet"
        ? `${PMF_UNKNOWN_PREFIX}Kismet kept no advertised SSID record`
        : `${PMF_UNKNOWN_PREFIX}no beacon parsed for this access point`;
    case "beacons_not_parsed":
      return `${PMF_UNKNOWN_PREFIX}beacons not parsed for this session. Run prowl backfill-beacons with this session's folder to read them.`;
    case "pre_v3":
      return `${PMF_UNKNOWN_PREFIX}${PRE_V3_SENTENCE}`;
    default:
      return `${PMF_UNKNOWN_PREFIX}the evidence is missing for this access point`;
  }
}

/** The visible cause beside the dash in the detail and popup (the report prints it too). */
export function pmfCause(reason: string, collector: CollectorKind): string {
  switch (reason) {
    case "undecoded":
      return "bits not decoded";
    case "no_rsn_element":
      return collector === "kismet" ? "no RSN in Kismet's record" : "no RSN element";
    case "no_beacon":
      return collector === "kismet" ? "no advertised SSID record" : "no beacon parsed";
    case "beacons_not_parsed":
      return "beacons not parsed";
    case "pre_v3":
      return "ingested before PROWL read it";
    default:
      return "evidence missing";
  }
}

const PMF_VALUE_TITLE: Record<PmfKey, string> = {
  required: "PMF required: the access point refuses clients that do not protect management frames.",
  capable:
    "PMF capable, not required: clients may protect management frames but are not made to.",
  absent: "PMF not offered: the RSN element advertises neither capable nor required.",
  malformed:
    "PMF required without capable: the RSN element sets an invalid combination of bits.",
};

const PMF_SOURCE_CLAUSE: Record<CollectorKind, string> = {
  airodump: " Read from the beacon's RSN element.",
  kismet: " Read from Kismet's advertised SSID record.",
};

export function pmfValueTitle(key: PmfKey, collector: CollectorKind): string {
  return PMF_VALUE_TITLE[key] + PMF_SOURCE_CLAUSE[collector];
}

/** The visible PMF word for a value state: the shared posture vocabulary. */
export function pmfLabel(key: PmfKey): string {
  return PMF_LABEL[key] ?? key;
}

/* ---- Span (UI-SPEC 3a) ---- */

/**
 * The displayed span. At or below 1,000 m: whole metres rounded down. Above: kilometres to
 * one decimal rounded up, so the figure never lands on the wrong side of the threshold.
 * Twin of `backend/field_state.py::span_text`.
 */
export function spanText(m: number): string {
  if (m <= MOBILE_THRESHOLD_M) return `${count(Math.floor(m))} m`;
  let tenths = Math.ceil(m / 100);
  // Correct a float division that landed one tenth off, using exact comparisons.
  if ((tenths - 1) * 100 >= m) tenths -= 1;
  else if (tenths * 100 < m) tenths += 1;
  return `${count(Math.floor(tenths / 10))}.${tenths % 10} km`;
}

/* ---- Mobile (UI-SPEC 3a, 3c) ---- */

export const MOBILE_WORD: Record<"true" | "false", string> = { true: "Yes", false: "No" };

export function mobileWord(mobile: boolean): string {
  return mobile ? MOBILE_WORD.true : MOBILE_WORD.false;
}

export function mobileTitle(mobile: boolean, spanM: number): string {
  if (mobile) {
    return `Mobile device: heard across ${spanText(spanM)} of this drive; flagged above 1 km. Its native position is one strongest-signal point on a moving device.`;
  }
  if (spanM === 0) {
    return "Every located packet came from one GPS fix, so there is no span; flagged above 1 km.";
  }
  return `Heard across ${spanText(spanM)} of this drive; flagged above 1 km.`;
}

export function mobileUnknownTitle(reason: string): string {
  switch (reason) {
    case "no_location":
      return "Mobile unknown: Kismet recorded no location for this device.";
    case "bad_box":
      return "Mobile unknown: Kismet's location box for this device failed a consistency check, so no span is claimed.";
    case "pre_v3":
      return `Mobile unknown: ${PRE_V3_SENTENCE}`;
    default:
      return "Mobile unknown: the evidence is missing for this device.";
  }
}

export function mobileCause(reason: string): string {
  switch (reason) {
    case "no_location":
      return "no location recorded";
    case "bad_box":
      return "location box failed a check";
    case "pre_v3":
      return "ingested before PROWL read it";
    default:
      return "evidence missing";
  }
}

/** The second line under `Yes` / `No` in the detail Mobile fact (3c). */
export function mobileDetailLine(mobile: boolean, spanM: number): string {
  return mobile
    ? `Mobile device: heard across ${spanText(spanM)} of this drive, so its native position is one strongest-signal point on a moving device.`
    : `heard across ${spanText(spanM)} of this drive`;
}

/** The popup Mobile fact for a value state (3c). */
export function mobilePopupText(mobile: boolean, spanM: number): string {
  return mobile
    ? `Yes: heard across ${spanText(spanM)} of this drive, so its native position is one strongest-signal point on a moving device.`
    : `No (heard across ${spanText(spanM)})`;
}
