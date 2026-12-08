/**
 * Render `SessionCard.local_start` in the DRIVE's own clock.
 *
 * **THE RULE: never construct a `Date` from `local_start`.** The viewer's timezone is
 * irrelevant here and must never be consulted, because `local_start` is ALREADY local
 * to the drive -- `backend/queries.py:337` returns a NAIVE ISO string in the session's
 * own wall clock, e.g. `"2025-09-16T19:42:00"`. There is no offset in it and none is
 * implied.
 *
 * `new Date("2025-09-16T19:42:00")` parses that as the VIEWER's local time. Measured
 * with `TZ=America/Denver`:
 *
 *     new Date("2025-09-16T19:42:00").toString()   -> Tue Sep 16 2025 19:42:00 GMT-0600
 *     new Date("2025-09-16T19:42:00Z").toString()  -> Tue Sep 16 2025 13:42:00 GMT-0600
 *
 * Through a bare `toLocaleString()` the digits coincidentally round-trip, which is
 * PRECISELY what makes the approach dangerous rather than merely wrong: it looks
 * correct until someone adds a `timeZone` option, calls `toISOString()`, or the
 * viewer's zone crosses a DST boundary. Then the card reports a time the operator did
 * not drive at -- T-03-36 reintroduced in the renderer, and this project's core value
 * is not lying about where and when something was seen.
 *
 * So the string is SPLIT and its digits are formatted. Nothing is parsed as an
 * instant, because these digits do not denote an instant without an offset nobody
 * recorded.
 *
 * Pinned by V-14 (`localDateTime.test.ts`), which runs every case under `TZ=UTC` and
 * `TZ=Asia/Tokyo` and requires identical output.
 */

const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MON = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

const LOCAL_START = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/;

/**
 * Format a naive, session-local ISO string as `Tue 16 Sep 2025, 7:42 PM`.
 *
 * Throws on anything the pattern does not match. A formatter that returned
 * `"Invalid Date"` or an empty string would put a renderable but wrong value on a
 * card; refusing is the honest answer, and a MALFORMED `local_start` is a different
 * fact from an ABSENT one (the caller renders `UnknownValue` for `null` and never
 * calls this).
 */
export function localDateTime(s: string): string {
  const m = LOCAL_START.exec(s);
  if (!m) throw new Error(`unparseable local_start: ${s}`);
  const [, y, mo, d, hh, mm] = m;

  // Day-of-week is the ONE thing here that needs a calendar. It is computed from a
  // UTC date built out of the SAME DIGITS and read back with getUTCDay(), so the
  // value never passes through a local-timezone conversion in either direction.
  // This is the only permitted construction of a Date in this module, and the
  // argument is Date.UTC(...) -- never the input string.
  const dow = DOW[new Date(Date.UTC(+y, +mo - 1, +d)).getUTCDay()];

  const h24 = +hh;
  const h12 = h24 % 12 || 12;
  const meridiem = h24 < 12 ? "AM" : "PM";

  return `${dow} ${+d} ${MON[+mo - 1]} ${y}, ${h12}:${mm} ${meridiem}`;
}
