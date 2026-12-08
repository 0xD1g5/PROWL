import { describe, expect, it } from "vitest";
import { underTz } from "../test/tz.ts";
import {
  epochToLocalDisplay,
  isoToLocalInput,
  localInputToIso,
  utcIsoToLocalDisplay,
  zoneLabel,
} from "./queryTime.ts";

// Each zone-dependent block sets the zone in process (src/test/tz.ts), so it executes in a
// plain `vitest --run` under any ambient TZ. `npm run test:tz`-style runs under TZ=... also
// execute it, which additionally covers anything reading the zone once at module load.
const NY = "America/New_York";

describe("localInputToIso under America/New_York", () => {
  it("uses the offset for that instant, not for now", () => {
    underTz(NY, () => {
      expect(localInputToIso("2025-09-16T19:42")).toEqual({
        kind: "ok",
        iso: "2025-09-16T19:42:00-04:00",
      });
      expect(localInputToIso("2025-01-16T19:42")).toEqual({
        kind: "ok",
        iso: "2025-01-16T19:42:00-05:00",
      });
    });
  });

  it("resolves the ambiguous fall-back hour to the earlier instant", () => {
    underTz(NY, () => {
      expect(localInputToIso("2025-11-02T01:30")).toEqual({
        kind: "ok",
        iso: "2025-11-02T01:30:00-04:00",
      });
    });
  });

  it("reports the nonexistent spring-forward hour and returns no string", () => {
    underTz(NY, () => {
      const r = localInputToIso("2025-03-09T02:30");
      expect(r).toEqual({ kind: "nonexistent" });
      expect("iso" in r).toBe(false);
    });
  });

  it("round-trips every non-ambiguous instant", () => {
    underTz(NY, () => {
      for (const v of ["2025-09-16T19:42", "2025-01-16T00:00", "2025-03-09T03:00", "2025-12-31T23:59"]) {
        const r = localInputToIso(v);
        expect(r.kind).toBe("ok");
        if (r.kind === "ok") expect(isoToLocalInput(r.iso)).toBe(v);
      }
    });
  });

  it("shows a Z instant in browser local time", () => {
    underTz(NY, () => {
      expect(isoToLocalInput("2025-09-16T23:42:00Z")).toBe("2025-09-16T19:42");
      expect(isoToLocalInput("2025-09-16T19:42:00-04:00")).toBe("2025-09-16T19:42");
    });
  });

  it("formats epoch seconds with the offset in the title", () => {
    underTz(NY, () => {
      const epoch = Date.parse("2025-09-16T23:42:00Z") / 1000;
      expect(epochToLocalDisplay(epoch)).toEqual({
        text: "2025-09-16 19:42",
        title: "2025-09-16T19:42:00-04:00",
      });
    });
  });

  it("labels the zone and the offset for the date given", () => {
    underTz(NY, () => {
      expect(zoneLabel(new Date("2025-01-16T12:00:00Z"))).toEqual({ zone: NY, offset: "-05:00" });
      expect(zoneLabel(new Date("2025-07-16T12:00:00Z"))).toEqual({ zone: NY, offset: "-04:00" });
    });
  });
});

describe("localInputToIso under UTC", () => {
  it("gives every input +00:00", () => {
    underTz("UTC", () => {
      expect(localInputToIso("2025-09-16T19:42")).toEqual({
        kind: "ok",
        iso: "2025-09-16T19:42:00+00:00",
      });
      expect(localInputToIso("2025-03-09T02:30")).toEqual({
        kind: "ok",
        iso: "2025-03-09T02:30:00+00:00",
      });
      expect(zoneLabel(new Date("2025-07-16T12:00:00Z")).offset).toBe("+00:00");
    });
  });
});

describe("localInputToIso malformed input", () => {
  it.each(["", "abc", "2025-09-16", "2025-09-16T19:42:00", "2025-13-01T00:00", "2025-02-30T10:00", "2025-09-16T25:00", " 2025-09-16T19:42"])(
    "reports %j as invalid",
    (v) => {
      expect(localInputToIso(v)).toEqual({ kind: "invalid" });
    },
  );

  it("returns an empty input for an unparseable ISO", () => {
    expect(isoToLocalInput("not a time")).toBe("");
  });
});

describe("utcIsoToLocalDisplay", () => {
  it("shows an instant in the browser's own clock, with the localDateTime shape", () => {
    underTz(NY, () => {
      expect(utcIsoToLocalDisplay("2026-10-03T13:12:00Z")).toBe("Sat 3 Oct 2026, 9:12 AM");
      expect(utcIsoToLocalDisplay("2026-01-03T13:12:00Z")).toBe("Sat 3 Jan 2026, 8:12 AM");
    });
    underTz("Asia/Tokyo", () => {
      expect(utcIsoToLocalDisplay("2026-10-03T13:12:00Z")).toBe("Sat 3 Oct 2026, 10:12 PM");
    });
  });

  it("returns an unparseable value unchanged rather than inventing a time", () => {
    expect(utcIsoToLocalDisplay("not a time")).toBe("not a time");
  });
});
