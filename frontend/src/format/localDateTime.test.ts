/**
 * V-14 — `local_start` renders in the DRIVE's clock, never the viewer's (T-03-36).
 *
 * **THE TWO-TIMEZONE ARM IS THE TEST.** Every assertion below that matters is run
 * under `TZ=UTC` and under `TZ=Asia/Tokyo` and required to produce the IDENTICAL
 * string. A single-timezone run examines nothing: `localDateTime` is a pure function
 * of its argument's digits, so under one zone a correct implementation and a
 * `Date`-based one are indistinguishable. The divergence between zones is the whole
 * signal.
 *
 * Why this matters more than a formatting nicety: `queries.local_start`
 * (`backend/queries.py:337`) returns a NAIVE ISO string in the session's own wall
 * clock. `new Date("2025-09-16T19:42:00")` parses it as the VIEWER's local time.
 * Today the digits coincidentally round-trip through a bare `toLocaleString()` --
 * which is exactly what makes it dangerous, because it looks correct right up until
 * someone adds a `timeZone` option, calls `toISOString()`, or the viewer's zone
 * crosses a DST boundary. Then the card reports a time the operator did not drive at.
 *
 * MECHANISM. Two, deliberately, because they cover different things:
 *   1. `underTz()` (in `../test/tz.ts`) mutates `process.env.TZ` in-process, so a single
 *      `npm run test` invocation covers both zones. Verified in this Node (v26.10.0):
 *      a runtime change to `process.env.TZ` IS honoured by subsequent `Date`
 *      construction -- measured, not assumed.
 *   2. `npm run test:tz` runs this whole file twice as two separate processes with
 *      `TZ` set in the environment, which also covers anything that reads the zone
 *      once at module load and would therefore be blind to (1).
 */

import { describe, expect, it } from "vitest";

import { cardHappy } from "../test/fixtures.ts";
import { ZONES, underTz } from "../test/tz.ts";
import { localDateTime } from "./localDateTime.ts";

/** Evaluate `fn` under both zones and assert the results are identical. Returns the
 *  agreed value so the caller can additionally assert WHAT it is -- agreement alone
 *  would be satisfied by a function that is uniformly wrong. */
function agreedAcrossZones(fn: () => string): string {
  const [first, ...rest] = ZONES.map((tz) => [tz, underTz(tz, fn)] as const);
  for (const [tz, rendered] of rest) {
    expect(
      rendered,
      `rendered differently under TZ=${tz} (${rendered}) than under ` +
        `TZ=${first[0]} (${first[1]}) -- the viewer's timezone leaked into a ` +
        `session-local wall clock (T-03-36)`,
    ).toBe(first[1]);
  }
  return first[1];
}

describe("localDateTime (V-14)", () => {
  it("renders the drive's own wall clock", () => {
    expect(localDateTime("2025-09-16T19:42:00")).toBe("Tue 16 Sep 2025, 7:42 PM");
  });

  it("renders identically under TZ=UTC and TZ=Asia/Tokyo", () => {
    const rendered = agreedAcrossZones(() => localDateTime("2025-09-16T19:42:00"));
    expect(rendered).toBe("Tue 16 Sep 2025, 7:42 PM");
  });

  it("does not shift the DATE across zones for a late-evening start", () => {
    // 23:30 is the sharpest case: interpreted as Tokyo-local and re-expressed in UTC
    // this falls on the PREVIOUS calendar day, so a Date-based implementation gets the
    // weekday, the day number and the meridiem all wrong at once.
    const rendered = agreedAcrossZones(() => localDateTime("2025-09-16T23:30:00"));
    expect(rendered).toBe("Tue 16 Sep 2025, 11:30 PM");
  });

  it("does not shift the DATE across zones for an early-morning start", () => {
    const rendered = agreedAcrossZones(() => localDateTime("2025-09-17T00:15:00"));
    expect(rendered).toBe("Wed 17 Sep 2025, 12:15 AM");
  });

  it("renders noon as 12:00 PM and midnight as 12:00 AM, not 0:00", () => {
    expect(agreedAcrossZones(() => localDateTime("2025-09-16T12:00:00"))).toBe(
      "Tue 16 Sep 2025, 12:00 PM",
    );
    expect(agreedAcrossZones(() => localDateTime("2025-09-16T00:00:00"))).toBe(
      "Tue 16 Sep 2025, 12:00 AM",
    );
  });

  it("renders the ref-drive fixture's local_start", () => {
    const rendered = agreedAcrossZones(() =>
      localDateTime(cardHappy.local_start!),
    );
    expect(rendered).toBe("Tue 16 Sep 2025, 7:42 PM");
  });

  it("renders a timestamp inside a DST GAP without relocating it", () => {
    // 02:30 on 2025-03-09 does not exist in America/Denver: the clocks jump straight
    // from 02:00 to 03:00. A Date-based implementation -- even one that parses and
    // reads back in the SAME local zone, and so round-trips the digits perfectly
    // under UTC and Tokyo -- renders this as 3:30 AM, reporting a drive that started
    // an hour after it did. This case is what makes the arm catch that mutation
    // class; the two non-DST zones alone provably do not (see ../test/tz.ts).
    const rendered = agreedAcrossZones(() => localDateTime("2025-03-09T02:30:00"));
    expect(rendered).toBe("Sun 9 Mar 2025, 2:30 AM");
  });

  it("throws on an unparseable input rather than returning a plausible wrong value", () => {
    // A formatter that returned "Invalid Date" or an empty string here would put a
    // wrong-looking-but-renderable value on a card. Refusing is the honest answer:
    // the caller renders UnknownValue for a null, and a MALFORMED value is a
    // different fact from an absent one.
    expect(() => localDateTime("not-a-date")).toThrow();
    expect(() => localDateTime("")).toThrow();
    expect(() => localDateTime("2025-09-16")).toThrow();
  });
});
