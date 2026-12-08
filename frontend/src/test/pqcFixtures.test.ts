/**
 * Census of the constructed PQC fixtures (07.2-02 Task 1, UI-SPEC Component Inventory
 * 18m). Every later PQC plan builds its unit tests on these constants, so each one is
 * pinned here to the bucket / cause / evidence shape its docstring claims. A fixture
 * that drifts would otherwise make a builder test exercise a different arm than it
 * names, and still go green.
 */

import { describe, expect, it } from "vitest";

import type { PqcDetail } from "../api/types.ts";
import {
  observationOf,
  pqcBrokenMultiPath,
  pqcBrokenOpen,
  pqcBrokenOpenIeNone,
  pqcBrokenTkipOnly,
  pqcBrokenWep,
  pqcBrokenWpaNoCipher,
  pqcConflict,
  pqcDetailOf,
  pqcIeNoneConflict,
  pqcOf,
  pqcResolvedByIe,
  pqcSafeFixture,
  pqcUnknownAkmNotCaptured,
  pqcUnknownAkmUnrecognised,
  pqcUnknownCmac,
  pqcUnknownNoEvidence,
  pqcUnknownWpaNoCipherFlip,
  pqcUnrecognisedBucket,
  pqcVulnerableEnterpriseOpen,
  pqcVulnerableTransition,
  pqcWeakened128,
  pqcWeakenedBeacon,
  pqcWeakenedCsv,
  pqcWeakenedNullBits,
  rowNamed,
} from "./fixtures.ts";

const ROW_KEYS = [
  "bucket",
  "bits",
  "bits_exact",
  "nist",
  "source",
  "cause",
  "privacy_raw",
  "cipher_raw",
  "auth_raw",
  "ie_kind",
  "akm_selectors",
  "pairwise_selectors",
  "rsn_raw_hex",
  "wpa1_raw_hex",
];

const DETAIL_KEYS = [
  ...ROW_KEYS,
  "akms",
  "pairwise",
  "legacy_ciphers",
  "open_path",
  "broken_paths",
  "disagreement",
];

const IE_FIELDS = [
  "ie_kind",
  "akm_selectors",
  "pairwise_selectors",
  "rsn_raw_hex",
  "wpa1_raw_hex",
] as const;

/** [name, fixture, bucket, cause] for every named constant. */
const CENSUS: [string, PqcDetail, string, string | null][] = [
  ["pqcWeakenedBeacon", pqcWeakenedBeacon, "quantum_weakened", "grover"],
  ["pqcWeakenedCsv", pqcWeakenedCsv, "quantum_weakened", "grover"],
  ["pqcWeakened128", pqcWeakened128, "quantum_weakened", "grover"],
  ["pqcVulnerableTransition", pqcVulnerableTransition, "quantum_vulnerable", "shor"],
  ["pqcVulnerableEnterpriseOpen", pqcVulnerableEnterpriseOpen, "quantum_vulnerable", "shor"],
  ["pqcBrokenOpen", pqcBrokenOpen, "broken_today", "open"],
  ["pqcBrokenOpenIeNone", pqcBrokenOpenIeNone, "broken_today", "open"],
  ["pqcBrokenWep", pqcBrokenWep, "broken_today", "wep"],
  ["pqcBrokenTkipOnly", pqcBrokenTkipOnly, "broken_today", "tkip_only"],
  ["pqcBrokenWpaNoCipher", pqcBrokenWpaNoCipher, "broken_today", "wpa_no_cipher"],
  ["pqcBrokenMultiPath", pqcBrokenMultiPath, "broken_today", "open"],
  ["pqcSafeFixture", pqcSafeFixture, "pqc_safe", "allowlisted"],
  ["pqcUnknownNoEvidence", pqcUnknownNoEvidence, "unknown", "no_evidence"],
  ["pqcUnknownAkmNotCaptured", pqcUnknownAkmNotCaptured, "unknown", "akm_not_captured"],
  ["pqcUnknownAkmUnrecognised", pqcUnknownAkmUnrecognised, "unknown", "akm_unrecognised"],
  ["pqcUnknownCmac", pqcUnknownCmac, "unknown", "cmac_ambiguous"],
  ["pqcUnknownWpaNoCipherFlip", pqcUnknownWpaNoCipherFlip, "unknown", "wpa_no_cipher_unknown"],
  ["pqcResolvedByIe", pqcResolvedByIe, "quantum_weakened", "grover"],
  ["pqcConflict", pqcConflict, "quantum_vulnerable", "shor"],
  ["pqcIeNoneConflict", pqcIeNoneConflict, "broken_today", "open"],
  ["pqcUnrecognisedBucket", pqcUnrecognisedBucket, "future_bucket", "grover"],
  ["pqcWeakenedNullBits", pqcWeakenedNullBits, "quantum_weakened", "grover"],
];

describe("PQC fixture census", () => {
  it("is not vacuous", () => {
    expect(CENSUS.length).toBe(22);
  });

  it.each(CENSUS)("%s has its stated bucket and cause", (_name, fx, bucket, cause) => {
    expect(fx.bucket).toBe(bucket);
    expect(fx.cause).toBe(cause);
  });

  it.each(CENSUS)("%s carries exactly the server's DETAIL_KEYS", (_name, fx) => {
    expect(Object.keys(fx).sort()).toEqual([...DETAIL_KEYS].sort());
  });

  it.each(CENSUS)("%s keeps bits_exact null whenever bits is null", (_name, fx) => {
    if (fx.bits === null) expect(fx.bits_exact).toBeNull();
  });

  it.each(CENSUS.filter(([, fx]) => fx.source === "csv" || fx.source === null))(
    "%s (CSV or no evidence) carries the five IE-evidence fields as null",
    (_name, fx) => {
      for (const key of IE_FIELDS) expect(fx[key]).toBeNull();
    },
  );

  it("pqcOf yields exactly the server's ROW_KEYS", () => {
    expect(Object.keys(pqcOf()).sort()).toEqual([...ROW_KEYS].sort());
  });

  it("the default verdict is the beacon-sourced 64-bit weakened PSK network", () => {
    const d = pqcDetailOf();
    expect(d).toEqual(pqcWeakenedBeacon);
    expect(d.source).toBe("beacon_ie");
    expect(d.bits).toBe(64);
    expect(d.bits_exact).toBe(true);
    expect(d.nist).toBe("L1");
    expect(d.ie_kind).toBe("rsn");
    expect(d.akm_selectors).toEqual(["00-0F-AC:2"]);
    expect(d.pairwise_selectors).toEqual(["00-0F-AC:4"]);
    expect(d.rsn_raw_hex).toEqual(expect.any(String));
    expect(d.wpa1_raw_hex).toBeNull();
    expect(d.akms).toEqual([
      { selector: "00-0F-AC:2", token: null, name: "PSK", kind: "psk" },
    ]);
    expect(d.pairwise).toEqual([
      { selector: "00-0F-AC:4", token: null, name: "CCMP-128", broken: false },
    ]);
  });

  it("existing row and observation fixtures inherit a valid verdict", () => {
    expect(rowNamed.pqc.bucket).toBe("quantum_weakened");
    expect(observationOf().pqc).toEqual(pqcWeakenedBeacon);
  });

  it("pqcWeakenedCsv is the approximate CSV figure with TKIP named", () => {
    expect(pqcWeakenedCsv.source).toBe("csv");
    expect(pqcWeakenedCsv.bits).toBe(64);
    expect(pqcWeakenedCsv.bits_exact).toBe(false);
    expect(pqcWeakenedCsv.legacy_ciphers).toEqual(["TKIP"]);
    expect(pqcWeakenedCsv.cipher_raw).toBe("CCMP TKIP");
  });

  it("pqcWeakened128 is the fixture-only 128-bit L5 figure", () => {
    expect(pqcWeakened128.bits).toBe(128);
    expect(pqcWeakened128.nist).toBe("L5");
  });

  it("pqcVulnerableTransition offers SAE and PSK (N1)", () => {
    expect(pqcVulnerableTransition.akms.map((a) => a.kind)).toEqual(["public_key", "psk"]);
  });

  it("pqcVulnerableEnterpriseOpen is MGT with an open path (N4)", () => {
    expect(pqcVulnerableEnterpriseOpen.akms.map((a) => a.token)).toContain("MGT");
    expect(pqcVulnerableEnterpriseOpen.open_path).toBe(true);
  });

  it("pqcBrokenOpenIeNone is the beacon with no RSN/WPA IE and the privacy bit clear", () => {
    const f = pqcBrokenOpenIeNone;
    expect(f.source).toBe("beacon_ie");
    expect(f.ie_kind).toBe("none");
    expect(f.akm_selectors).toEqual([]);
    expect(f.pairwise_selectors).toEqual([]);
    expect(f.rsn_raw_hex).toBeNull();
    expect(f.wpa1_raw_hex).toBeNull();
    expect(f.privacy_raw).toBe("OPN");
    expect(f.disagreement).toBeNull();
  });

  it("pqcBrokenWpaNoCipher is privacy WPA with empty cipher and auth", () => {
    expect(pqcBrokenWpaNoCipher.privacy_raw).toBe("WPA");
    expect(pqcBrokenWpaNoCipher.cipher_raw).toBe("");
    expect(pqcBrokenWpaNoCipher.auth_raw).toBe("");
  });

  it("pqcBrokenMultiPath names open and TKIP (N5)", () => {
    expect(pqcBrokenMultiPath.broken_paths).toEqual(["open", "tkip"]);
  });

  it("pqcUnknownNoEvidence has every raw field empty and no source", () => {
    expect(pqcUnknownNoEvidence.privacy_raw).toBe("");
    expect(pqcUnknownNoEvidence.cipher_raw).toBe("");
    expect(pqcUnknownNoEvidence.auth_raw).toBe("");
    expect(pqcUnknownNoEvidence.source).toBeNull();
  });

  it("pqcUnknownAkmUnrecognised advertises 00-0F-AC:31 with no name", () => {
    expect(pqcUnknownAkmUnrecognised.akms).toEqual([
      { selector: "00-0F-AC:31", token: null, name: null, kind: "unrecognised" },
    ]);
  });

  it("the disagreement fixtures cover N7, N8 and N9", () => {
    expect(pqcResolvedByIe.disagreement?.csv_bucket).toBe("unknown");
    expect(pqcConflict.disagreement).toEqual({
      csv_bucket: "quantum_weakened",
      ie_bucket: "quantum_vulnerable",
    });
    expect(pqcIeNoneConflict.ie_kind).toBe("none");
    expect(pqcIeNoneConflict.privacy_raw).toBe("WPA2");
    expect(pqcIeNoneConflict.disagreement).not.toBeNull();
  });

  it("pqcWeakenedNullBits is the defensive arm: weakened with no figure", () => {
    expect(pqcWeakenedNullBits.bits).toBeNull();
    expect(pqcWeakenedNullBits.nist).toBeNull();
  });
});
