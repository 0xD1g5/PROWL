/**
 * `duration`, `miles` / `rawMetres` (D-10) and `sortKey` (D-12).
 *
 * The two zeros in here are not the same zero, and that is the point of several of
 * these cases. `distance_driven_m: 0.0` is a DERIVED zero -- a haversine sum over
 * fewer than two fixes -- and renders `0.0 mi`. A null `duration_s` is an UNKNOWN and
 * never reaches `duration` at all, because the caller renders `UnknownValue` for it;
 * that is enforced by the parameter type being `number` rather than `number | null`,
 * so a null cannot arrive here and be coalesced to `0h 0m` (T-05-26).
 */

import { describe, expect, it } from "vitest";

import type { SessionCard } from "../api/types.ts";
import { cardHappy, cardNoMeta, cardNoTrack, utcMicros } from "../test/fixtures.ts";
// D-12's ORDERING must not depend on the viewer's clock either, for the same reason
// the rendered timestamp must not -- so V-14's helper is reused here.
import { underTz } from "../test/tz.ts";
import { duration } from "./duration.ts";
import { miles, rawMetres } from "./miles.ts";
import { sortKey } from "./sortKey.ts";


describe("duration (D-10)", () => {
  it("renders 1h 57m", () => {
    expect(duration(7035)).toBe("1h 57m");
  });

  it("renders a derived zero as 0h 0m", () => {
    // Reachable only for a session whose recorded start and end coincide. A null
    // duration never arrives here -- see the module docstring.
    expect(duration(0)).toBe("0h 0m");
  });

  it("never renders total minutes or a clock time", () => {
    expect(duration(2760)).toBe("0h 46m");
    expect(duration(3600)).toBe("1h 0m");
    expect(duration(45296)).toBe("12h 34m");
  });

  it("truncates rather than rounding the minute up into a second hour", () => {
    // 3599s is 59.98 minutes. Rounding would render "1h 0m" for a drive that never
    // reached an hour.
    expect(duration(3599)).toBe("0h 59m");
  });
});

describe("miles and rawMetres (D-10)", () => {
  it("renders 28990 m as 18.0 mi", () => {
    expect(miles(28990)).toBe("18.0 mi");
  });

  it("renders a derived zero as 0.0 mi, not an em-dash", () => {
    expect(miles(0)).toBe("0.0 mi");
  });

  it("always shows exactly one decimal place", () => {
    expect(miles(1609.344)).toBe("1.0 mi");
    expect(miles(cardNoTrack.distance_driven_m!)).toBe("0.0 mi");
  });

  it("carries the raw metre value with thousands separators for the title", () => {
    expect(rawMetres(28990)).toBe("28,990 m");
    expect(rawMetres(0)).toBe("0 m");
    expect(rawMetres(999)).toBe("999 m");
    expect(rawMetres(1000)).toBe("1,000 m");
    expect(rawMetres(1234567)).toBe("1,234,567 m");
  });

  it("does not group digits via toLocaleString, which is locale-sensitive", () => {
    // WHY THIS IS A SPY AND NOT A COMPARISON. The first version of this test called
    // rawMetres under a non-default TZ and asserted "28,990 m". It passed against an
    // implementation that DID use toLocaleString -- measured -- because TZ has
    // nothing to do with number grouping and this process's default locale is en-US,
    // where toLocaleString produces the same string. The test named locale
    // independence and examined nothing.
    //
    // Node's default locale is fixed by ICU at startup and cannot be reassigned
    // mid-process the way TZ can, so the honest check is direct: make the forbidden
    // call fail loudly and confirm it is never made. Under a de-DE default it would
    // render "28.990" -- a period where the spec requires a comma, and a string a
    // reader can take for a decimal point. A figure whose meaning shifts by a factor
    // of a thousand with the viewer's locale is the same class of error as a
    // timestamp that shifts with the viewer's clock.
    const real = Number.prototype.toLocaleString;
    Number.prototype.toLocaleString = function (): string {
      throw new Error("rawMetres must not depend on the ambient locale");
    };
    try {
      expect(rawMetres(28990)).toBe("28,990 m");
      expect(rawMetres(1234567)).toBe("1,234,567 m");
    } finally {
      Number.prototype.toLocaleString = real;
    }
  });
});

describe("sortKey (D-12)", () => {
  it("prefers local_start and reads it as the session's own clock", () => {
    // ref-drive started 2025-09-16T19:42:00 local. Normalised into a fixed frame, that is
    // Date.UTC(2025, 8, 16, 19, 42, 0) -- the digits taken at face value, not
    // reinterpreted through any zone.
    expect(sortKey(cardHappy)).toBe(Date.UTC(2025, 8, 16, 19, 42, 0));
  });

  it("orders two cards that both have local_start, newest first", () => {
    // cardNoTrack started 2025-10-02, cardHappy 2025-09-16.
    expect(sortKey(cardNoTrack)).toBeGreaterThan(sortKey(cardHappy));
  });

  it("gives a card with a null local_start a FINITE key from ingested_utc", () => {
    // D-12: the card takes its place in the ordering by the best timestamp available.
    // A NaN would make it compare false against everything, which in a comparison
    // sort leaves its position implementation-defined -- the "sunk to the bottom"
    // outcome D-12 forbids, arrived at by accident rather than by decision.
    expect(cardNoMeta.local_start).toBeNull();
    const key = sortKey(cardNoMeta);
    expect(Number.isFinite(key)).toBe(true);
    expect(key).toBe(Date.parse(utcMicros("2026-09-28T15:10:04", "998001")));
  });

  it("returns a FINITE key when BOTH timestamps are null", () => {
    // THIS CASE WAS MISSING and its absence made a falsification structurally
    // unreachable: the test above uses cardNoMeta, which HAS an ingested_utc, so it
    // returns from the fallback branch and never reaches the final one. Replacing
    // that final `return 0` with `return NaN` was measured to leave the whole suite
    // GREEN. A NaN there compares false against everything, leaving such a card in an
    // implementation-defined position that can differ between renders.
    const noTimestamps: SessionCard = {
      ...cardNoMeta,
      local_start: null,
      ingested_utc: null,
    };
    expect(Number.isFinite(sortKey(noTimestamps))).toBe(true);
  });

  it("returns a FINITE key when local_start is malformed", () => {
    // A bad local_start falls through to ingested_utc rather than throwing: a list
    // must still render when one card's metadata is corrupt.
    const malformed: SessionCard = { ...cardHappy, local_start: "not-a-date" };
    const key = sortKey(malformed);
    expect(Number.isFinite(key)).toBe(true);
    expect(key).toBe(Date.parse(cardHappy.ingested_utc!));
  });

  it("does not sink the null-local_start card to the bottom", () => {
    // cardNoMeta was INGESTED in 2026, later than every other fixture's local_start,
    // so by the best timestamp available it sorts FIRST in a newest-first list. That
    // it outranks the happy card is the evidence it was not sunk.
    const ordered = [cardHappy, cardNoMeta, cardNoTrack].sort(
      (a, b) => sortKey(b) - sortKey(a),
    );
    expect(ordered[0]).toBe(cardNoMeta);
  });

  it("produces the same keys under TZ=UTC and TZ=Asia/Tokyo", () => {
    // The ordering contract has the same viewer-clock hazard the renderer does:
    // `Date.parse` on a NAIVE local_start is zone-dependent, so a list could reorder
    // itself under a different viewer. Both the local_start path and the
    // ingested_utc fallback are checked.
    for (const card of [cardHappy, cardNoMeta, cardNoTrack]) {
      const utc = underTz("UTC", () => sortKey(card));
      const tokyo = underTz("Asia/Tokyo", () => sortKey(card));
      expect(tokyo, `sortKey(${card.session_key}) is viewer-clock dependent`).toBe(
        utc,
      );
    }
  });
});
