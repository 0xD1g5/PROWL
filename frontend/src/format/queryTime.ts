/**
 * Time values for the query builder (D-266, 10.1-UI-SPEC § 8, R-10.1-9).
 *
 * A `<input type="datetime-local">` holds a NAIVE local string (`2025-09-16T19:42`). The
 * server wants an instant, so on Run each value is converted to an ISO-8601 string with the
 * browser's explicit offset for THAT instant (`2025-09-16T19:42:00-04:00`). A naive string
 * never leaves the browser.
 *
 * Two daylight-saving edges, both decided here and never left to the engine:
 *
 * - **Ambiguous** (fall-back, the repeated hour): ECMAScript resolves the local time to the
 *   EARLIER instant, the pre-transition offset. `queryTime.test.ts` asserts that under a
 *   real zone rather than assuming it.
 * - **Nonexistent** (spring-forward, the skipped hour): the engine silently moves the time
 *   forward, so the constructed date's local components differ from the input. That is
 *   reported as `{ kind: "nonexistent" }` and no ISO string exists, so it cannot be sent.
 *
 * Offline only: `Date` and `Intl`, no network, no library.
 */

import { localDateTime } from "./localDateTime.ts";

export type LocalToIso =
  | { kind: "ok"; iso: string }
  | { kind: "nonexistent" }
  | { kind: "invalid" };

const LOCAL_INPUT = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/;

const pad = (n: number, width = 2): string => String(n).padStart(width, "0");

/** `+hh:mm` / `-hh:mm` for a date's own offset from UTC. */
function offsetOf(date: Date): string {
  const minutes = -date.getTimezoneOffset();
  const sign = minutes < 0 ? "-" : "+";
  const abs = Math.abs(minutes);
  return `${sign}${pad(Math.floor(abs / 60))}:${pad(abs % 60)}`;
}

function localDate(date: Date): string {
  return `${pad(date.getFullYear(), 4)}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function localMinute(date: Date): string {
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/** `YYYY-MM-DDTHH:MM:SS` in browser local time plus that instant's offset. */
function isoWithOffset(date: Date): string {
  return `${localDate(date)}T${localMinute(date)}:${pad(date.getSeconds())}${offsetOf(date)}`;
}

/** A `datetime-local` value to an ISO-8601 instant with the browser's offset for it. */
export function localInputToIso(local: string): LocalToIso {
  const m = LOCAL_INPUT.exec(local);
  if (!m) return { kind: "invalid" };
  const [y, mo, d, hh, mi] = m.slice(1).map(Number);
  // A calendar impossibility (month 13, 30 February, 25:00) is malformed, not skipped.
  const calendar = new Date(Date.UTC(2000, mo - 1, d, hh, mi));
  calendar.setUTCFullYear(y);
  if (
    calendar.getUTCFullYear() !== y ||
    calendar.getUTCMonth() !== mo - 1 ||
    calendar.getUTCDate() !== d ||
    calendar.getUTCHours() !== hh ||
    calendar.getUTCMinutes() !== mi
  ) {
    return { kind: "invalid" };
  }
  const date = new Date(2000, mo - 1, d, hh, mi);
  date.setFullYear(y);
  if (
    date.getFullYear() !== y ||
    date.getMonth() !== mo - 1 ||
    date.getDate() !== d ||
    date.getHours() !== hh ||
    date.getMinutes() !== mi
  ) {
    return { kind: "nonexistent" };
  }
  return { kind: "ok", iso: isoWithOffset(date) };
}

/** An ISO instant to the `datetime-local` value showing it in browser local time. */
export function isoToLocalInput(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return `${localDate(date)}T${localMinute(date)}`;
}

/** Epoch seconds to the results cell: `YYYY-MM-DD HH:MM` plus the ISO instant as `title`. */
export function epochToLocalDisplay(epochSeconds: number): { text: string; title: string } {
  const date = new Date(epochSeconds * 1000);
  return {
    text: `${localDate(date)} ${localMinute(date)}`,
    title: isoWithOffset(date),
  };
}

/** The browser's IANA zone and its `±hh:mm` offset at `at` (now by default). */
export function zoneLabel(at: Date = new Date()): { zone: string; offset: string } {
  return {
    zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    offset: offsetOf(at),
  };
}

/**
 * A server timestamp (`updated_utc`, ISO-8601 with `Z`) as the browser-local
 * `Sat 3 Oct 2026, 9:12 AM` shape. The instant is parsed WITH its zone designator and read
 * back through the browser's own clock, so the digits handed to `localDateTime` are already
 * local to this machine. Anything that does not parse is returned unchanged: a raw string
 * is honest where a made-up time would not be.
 */
export function utcIsoToLocalDisplay(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return localDateTime(`${localDate(date)}T${localMinute(date)}:00`);
}
