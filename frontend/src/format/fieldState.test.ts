import { describe, expect, it } from "vitest";

import * as copy from "./fieldState.ts";
import {
  NA_TITLE_MOBILE,
  NA_TITLE_UPTIME,
  mobileCause,
  mobileDetailLine,
  mobilePopupText,
  mobileTitle,
  mobileUnknownTitle,
  mobileWord,
  notCapturedText,
  pmfCause,
  pmfLabel,
  pmfUnknownTitle,
  pmfValueTitle,
  spanText,
} from "./fieldState.ts";
import { PMF_LABEL } from "./posture.ts";
import type { PmfKey } from "../api/types.ts";

const PMF_KEYS: PmfKey[] = ["required", "capable", "absent", "malformed"];
const PMF_REASONS = ["undecoded", "no_rsn_element", "no_beacon", "beacons_not_parsed", "pre_v3"];
const MOBILE_REASONS = ["no_location", "bad_box", "pre_v3"];

describe("n/a sentence", () => {
  it("names the collector", () => {
    expect(notCapturedText("airodump")).toBe("n/a (not captured by airodump)");
    expect(notCapturedText("kismet")).toBe("n/a (not captured by Kismet)");
  });
});

describe("spanText", () => {
  it.each([
    [0, "0 m"],
    [174.9, "174 m"],
    [923.7, "923 m"],
    [999.4, "999 m"],
    [1000, "1,000 m"],
    [1000.04, "1.1 km"],
    [1000.5, "1.1 km"],
    [1014, "1.1 km"],
    [3200, "3.2 km"],
    [12000, "12.0 km"],
    [53685, "53.7 km"],
  ])("%s -> %s", (m, out) => {
    expect(spanText(m)).toBe(out);
  });
});

describe("Mobile copy", () => {
  it("words", () => {
    expect(mobileWord(true)).toBe("Yes");
    expect(mobileWord(false)).toBe("No");
  });
  it("titles", () => {
    expect(mobileTitle(true, 3200)).toBe(
      "Mobile device: heard across 3.2 km of this drive; flagged above 1 km. Its native position is one strongest-signal point on a moving device.",
    );
    expect(mobileTitle(false, 174)).toBe("Heard across 174 m of this drive; flagged above 1 km.");
    expect(mobileTitle(false, 0)).toBe(
      "Every located packet came from one GPS fix, so there is no span; flagged above 1 km.",
    );
    expect(NA_TITLE_MOBILE).toBe(
      "airodump records no location box for a device, so PROWL has no span to flag.",
    );
    expect(NA_TITLE_UPTIME).toContain("not part of a Kismet capture");
  });
  it("unknown titles and causes", () => {
    expect(mobileUnknownTitle("no_location")).toBe(
      "Mobile unknown: Kismet recorded no location for this device.",
    );
    expect(mobileUnknownTitle("bad_box")).toBe(
      "Mobile unknown: Kismet's location box for this device failed a consistency check, so no span is claimed.",
    );
    expect(mobileUnknownTitle("pre_v3")).toBe(
      "Mobile unknown: ingested before PROWL read this from Kismet. Re-ingest with --replace to read it.",
    );
    expect(mobileCause("no_location")).toBe("no location recorded");
    expect(mobileCause("bad_box")).toBe("location box failed a check");
    expect(mobileCause("pre_v3")).toBe("ingested before PROWL read it");
  });
  it("detail and popup lines", () => {
    expect(mobileDetailLine(true, 3200)).toBe(
      "Mobile device: heard across 3.2 km of this drive, so its native position is one strongest-signal point on a moving device.",
    );
    expect(mobileDetailLine(false, 174)).toBe("heard across 174 m of this drive");
    expect(mobilePopupText(true, 3200)).toBe(
      "Yes: heard across 3.2 km of this drive, so its native position is one strongest-signal point on a moving device.",
    );
    expect(mobilePopupText(false, 174)).toBe("No (heard across 174 m)");
  });
});

describe("PMF copy", () => {
  it("session-level and per-collector unknown titles", () => {
    expect(pmfUnknownTitle("beacons_not_parsed", "airodump")).toBe(
      "PMF unknown: beacons not parsed for this session. Run prowl backfill-beacons with this session's folder to read them.",
    );
    expect(pmfUnknownTitle("pre_v3", "kismet")).toBe(
      "PMF unknown: ingested before PROWL read this from Kismet. Re-ingest with --replace to read it.",
    );
    expect(pmfUnknownTitle("no_rsn_element", "kismet")).toBe(
      "PMF unknown: Kismet's SSID record shows no RSN",
    );
    expect(pmfUnknownTitle("no_beacon", "kismet")).toBe(
      "PMF unknown: Kismet kept no advertised SSID record",
    );
  });
  it("causes", () => {
    expect(pmfCause("undecoded", "airodump")).toBe("bits not decoded");
    expect(pmfCause("no_rsn_element", "airodump")).toBe("no RSN element");
    expect(pmfCause("no_beacon", "airodump")).toBe("no beacon parsed");
    expect(pmfCause("no_rsn_element", "kismet")).toBe("no RSN in Kismet's record");
    expect(pmfCause("no_beacon", "kismet")).toBe("no advertised SSID record");
  });
  it("value titles carry the source clause", () => {
    expect(pmfValueTitle("capable", "airodump")).toBe(
      "PMF capable, not required: clients may protect management frames but are not made to. Read from the beacon's RSN element.",
    );
    expect(pmfValueTitle("required", "kismet")).toMatch(/Read from Kismet's advertised SSID record\.$/);
  });
  it("value labels come from the posture vocabulary, never re-declared", () => {
    for (const k of PMF_KEYS) expect(pmfLabel(k)).toBe(PMF_LABEL[k]);
  });
  it("each airodump unknown title contains the posture row text after its prefix", () => {
    for (const r of ["undecoded", "no_rsn_element", "no_beacon"]) {
      const label = PMF_LABEL[r] as string;
      // Posture labels may carry an "Unknown: " prefix; the tail is shared.
      const tail = label.replace(/^Unknown: /, "");
      expect(pmfUnknownTitle(r, "airodump")).toBe(`PMF unknown: ${tail}`);
    }
  });
});

describe("banned-phrase census", () => {
  const strings: string[] = [];
  for (const c of ["airodump", "kismet"] as const) {
    strings.push(notCapturedText(c));
    for (const r of PMF_REASONS) strings.push(pmfUnknownTitle(r, c), pmfCause(r, c));
    for (const k of PMF_KEYS) strings.push(pmfValueTitle(k, c));
  }
  for (const r of MOBILE_REASONS) strings.push(mobileUnknownTitle(r), mobileCause(r));
  for (const m of [true, false])
    for (const s of [0, 174, 3200]) {
      strings.push(mobileTitle(m, s), mobileDetailLine(m, s), mobilePopupText(m, s), mobileWord(m));
    }
  strings.push(NA_TITLE_MOBILE, NA_TITLE_UPTIME, copy.spanText(53685));

  it("covers a non-trivial set", () => {
    expect(strings.length).toBeGreaterThan(50);
  });
  it("has no phase number, decision id, absolute word, curly quote or em dash", () => {
    const phrase = new RegExp(
      ["\\bPhase \\d", "\\bD-\\d+", "—", "‘", "’", "“", "”"].join("|"),
      "i",
    );
    const word = /\b(safe|secure|weak|strong)\b/i;
    const bad = strings.filter((s) => phrase.test(s) || word.test(s));
    expect(bad).toEqual([]);
  });
});
