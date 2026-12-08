/**
 * The session card's collector copy (Phase 24, NAT-02; D-574 to D-577, D-587, D-593).
 *
 * This module is the copy home for every collector string the session card shows: the
 * family badge text and title, the denominator under `% located`, the tier-split title,
 * the Restarts and GPS gaps n/a reasons, the remainder line and its title, and the local
 * start reason. No string is inlined in JSX. Figures go through `count()` / `percent()`
 * and are set in mono by the component. Kismet type labels and reasons are capture text:
 * visible labels render through `CaptureText`, the title goes through `escapeCapture`.
 */

import type {
  CardAlertItem,
  CardKismetAlerts,
  CardKismetBlock,
  PositioningBlock,
} from "../api/types.ts";
import { count, percent } from "./count.ts";
import { escapeCapture } from "./captureText.ts";
import type { CopySegment } from "./map.ts";

export type CollectorKind = "airodump" | "kismet";

export const NA = "n/a";
export const RESTARTS_NA_TITLE = "not captured by Kismet";
export const GAPS_ROUTE_TITLE = "counted over the GPS route ingested with this capture";
export const GAPS_NO_ROUTE_TITLE = "no GPS route was ingested for this session";
export const META_WITHOUT_START =
  "the .meta records no start= time, so the local start time is unknown";
/** BE-WR-07: a .meta with start= whose offset could not be derived (operator-locked). */
export const META_OFFSET_UNUSABLE =
  "the UTC offset could not be worked out from the .meta name and its start= time, so the local start time is unknown";
export const FAMILY_UNKNOWN_TITLE = "no collector kind recorded for this session";
export const FAMILY_SR_PREFIX = "Collector ";

/** NAT-05 / D-617: airodump has no alerts, so the stat and the report row are n/a with this. */
export const ALERTS_AIRODUMP_REASON = "not captured by airodump";
/** D-614: a Kismet session ingested before the v3 side schema (operator-locked substance). */
export const ALERTS_PRE_V3_REASON =
  "ingested before PROWL read this from Kismet; re-ingest with --replace";
/** A v3 session whose capture had no alerts table: unknown, never a zero. */
export const ALERTS_NO_TABLE_REASON =
  "this capture has no alerts table, so Kismet's alerts were not read";
/** D-616: at most this many alerts are listed; the rest are counted. */
export const ALERT_LIST_CAP = 10;

/** `HH:MM:SS` in UTC from epoch seconds (never local: the session may have no offset, D-587). */
function utcClock(t: number): string {
  return new Date(Math.floor(t) * 1000).toISOString().slice(11, 19);
}

/**
 * One alert: `<HEADER>, <CLASS>, <HH:MM:SS> UTC`. Header and class are capture text and go
 * through `escapeCapture` exactly once; the server serves them raw. Twin of
 * `backend/report_copy.py::alert_entry`.
 */
export function alertEntry(item: CardAlertItem): string {
  return `${escapeCapture(item.header)}, ${escapeCapture(item.alert_class)}, ${utcClock(item.t)} UTC`;
}

/**
 * The alerts in the order served, joined by `; `. More than `ALERT_LIST_CAP`: the first
 * ten, then `and <m> more`. No closing full stop: the caller closes its own sentence.
 */
export function alertList(items: readonly CardAlertItem[]): string {
  const shown = items.slice(0, ALERT_LIST_CAP).map(alertEntry);
  if (items.length > ALERT_LIST_CAP) shown.push(`and ${items.length - ALERT_LIST_CAP} more`);
  return shown.join("; ");
}

/** `2 (+1 system)`: the non-system figure with the system count beside it (D-616). */
export function alertSummaryValue(alerts: CardKismetAlerts): string {
  return `${count(alerts.non_system ?? 0)} (+${count(alerts.system ?? 0)} system)`;
}

/** The closing sentence of the Alerts value title: why system alerts are not in the figure. */
export const ALERTS_FIGURE_NOTE =
  "System alerts describe Kismet itself, not the air, so they are not in the figure.";

/** The line under the Alerts value: `+1 system`. */
export function alertSystemLine(alerts: CardKismetAlerts): string {
  return `+${count(alerts.system ?? 0)} system`;
}

/**
 * The Alerts value title (D-616): `<n> Kismet alerts (+<k> system).`, then the alerts
 * joined by `; ` and closed with a full stop (the list helper has none), then the note.
 * The list is left out when there are no items.
 */
export function alertTitle(alerts: CardKismetAlerts): string {
  const n = alerts.non_system ?? 0;
  const head = `${count(n)} Kismet ${plural(n, "alert", "alerts")} (${alertSystemLine(alerts)}).`;
  const items = alerts.items ?? [];
  return items.length === 0
    ? `${head} ${ALERTS_FIGURE_NOTE}`
    : `${head} ${alertList(items)}. ${ALERTS_FIGURE_NOTE}`;
}

/** The spoken form: `Alerts: 2 Kismet alerts, plus 1 system`. */
export function alertSrText(alerts: CardKismetAlerts): string {
  const n = alerts.non_system ?? 0;
  return `Alerts: ${count(n)} Kismet ${plural(n, "alert", "alerts")}, plus ${count(alerts.system ?? 0)} system`;
}

const REMAINDER_LEAD =
  "Kismet logged these devices, but PROWL ingests only access points and clients.";

function plural(n: number, one: string, many: string): string {
  return n === 1 ? one : many;
}

export function familyLabel(kind: CollectorKind): string {
  return kind === "kismet" ? "Kismet" : "airodump";
}

export function familyTitle(kind: CollectorKind): string {
  return `Collector: ${familyLabel(kind)}. Read from the kind of capture file ingested, not from the version badge.`;
}

/** "of 18,463 sightings" / "of 17,532 logged packets", the figure mono. */
export function denominatorSegments(kind: CollectorKind, sightings: number): CopySegment[] {
  const noun =
    kind === "kismet"
      ? plural(sightings, "logged packet", "logged packets")
      : plural(sightings, "sighting", "sightings");
  return [
    { text: "of ", mono: false },
    { text: count(sightings), mono: true },
    { text: ` ${noun}`, mono: false },
  ];
}

export function denominatorText(kind: CollectorKind, sightings: number): string {
  return denominatorSegments(kind, sightings)
    .map((s) => s.text)
    .join("");
}

/** The `% located` value title: native is its own tier on both collectors. */
export function tierSplitTitle(
  p: PositioningBlock,
  kind: CollectorKind,
  kismet: CardKismetBlock | null,
): string {
  const split = `${percent(p.pct_track)} track, ${percent(p.pct_interp)} interpolated, ${percent(p.pct_native)} native, ${percent(p.pct_none)} unlocated`;
  if (kind !== "kismet" || kismet === null) return split;
  const aps = plural(kismet.aps_total, "AP", "APs");
  return `${split}. ${count(kismet.aps_located)} of ${count(kismet.aps_total)} ${aps} placed natively.`;
}

export interface RemainderSegment extends CopySegment {
  /** True for a Kismet type label: the component renders it through `CaptureText`. */
  capture: boolean;
}

function devicesNoun(n: number): string {
  return plural(n, "device", "devices");
}

/** One Kismet type on the visible remainder line: its raw type, label and total. */
export interface RemainderTypeTotal {
  kismet_type: string;
  label: string;
  devices: number;
}

/**
 * The remainder rows grouped by type for the visible line (BE-WR-04). The server serves
 * one row per (type, reason) with a type's rows adjacent; this sums ADJACENT rows of the
 * same `kismet_type` (never the label: two raw types can shorten to one label) in
 * first-appearance order. On a one-reason-per-type payload it returns the rows as served.
 * The title stays per row, so no stored reason is hidden. Twin of
 * `backend/report_copy.py::_remainder_by_type`.
 */
export function remainderByType(rows: CardKismetBlock["remainder"]): RemainderTypeTotal[] {
  const out: RemainderTypeTotal[] = [];
  for (const row of rows) {
    const last = out[out.length - 1];
    if (last !== undefined && last.kismet_type === row.kismet_type) {
      last.devices += row.devices;
    } else {
      out.push({ kismet_type: row.kismet_type, label: row.label, devices: row.devices });
    }
  }
  return out;
}

/** "939 devices not ingested (752 Bridged, 187 Device)"; each type once (BE-WR-04). */
export function remainderSegments(kismet: CardKismetBlock): RemainderSegment[] {
  const out: RemainderSegment[] = [
    { text: count(kismet.remainder_total), mono: true, capture: false },
    {
      text: ` ${devicesNoun(kismet.remainder_total)} not ingested`,
      mono: false,
      capture: false,
    },
  ];
  if (kismet.remainder.length === 0) return out;
  out.push({ text: " (", mono: false, capture: false });
  remainderByType(kismet.remainder).forEach((row, i) => {
    if (i > 0) out.push({ text: ", ", mono: false, capture: false });
    out.push({ text: count(row.devices), mono: true, capture: false });
    out.push({ text: " ", mono: false, capture: false });
    out.push({ text: row.label, mono: false, capture: true });
  });
  out.push({ text: ")", mono: false, capture: false });
  return out;
}

export function remainderText(kismet: CardKismetBlock): string {
  return remainderSegments(kismet)
    .map((s) => s.text)
    .join("");
}

export function remainderTitle(kismet: CardKismetBlock): string {
  // A stored reason can be null (a type the engine has no reason for): the clause is
  // omitted rather than invented.
  const parts = kismet.remainder.map((row) => {
    const head = `${escapeCapture(row.label)} (${count(row.devices)})`;
    return row.reason === null ? `${head}.` : `${head}: ${escapeCapture(row.reason)}.`;
  });
  return [REMAINDER_LEAD, ...parts].join(" ");
}
