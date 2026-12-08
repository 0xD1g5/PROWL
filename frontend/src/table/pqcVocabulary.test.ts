/**
 * `pqcVocabulary.ts` -- the closed post-quantum bucket vocabulary (D-149, D-165).
 *
 * A pure unit test. Anti-vacuity as in `vocabulary.test.ts`: every absence or
 * distinctness claim is preceded by a length assertion over the same subject.
 */

import { describe, expect, it } from "vitest";

import { PQC_BUCKETS, PQC_LABEL, pqcLabel } from "./pqcVocabulary.ts";
import src from "./pqcVocabulary.ts?raw";
import { bandLabel, securityLabel } from "./vocabulary.ts";

describe("PQC_BUCKETS -- the server's five buckets, in its order", () => {
  it("equals backend/pqc.py PQC_BUCKETS as an ORDERED array (filter order and sort ordinal)", () => {
    expect([...PQC_BUCKETS]).toEqual([
      "broken_today",
      "quantum_vulnerable",
      "quantum_weakened",
      "pqc_safe",
      "unknown",
    ]);
  });

  it("D-92: `unknown` is a member, not an absence", () => {
    expect(PQC_BUCKETS).toContain("unknown");
  });

  it("`pqc_safe` is present even though ref-drive holds ZERO rows of it", () => {
    expect(PQC_BUCKETS).toContain("pqc_safe");
  });
});

describe("PQC_LABEL -- the five D-165 labels", () => {
  it("maps exactly the five buckets to the locked labels", () => {
    expect(PQC_LABEL).toEqual({
      broken_today: "Broken today",
      quantum_vulnerable: "Quantum-vulnerable",
      quantum_weakened: "Quantum-weakened",
      pqc_safe: "PQC-safe",
      unknown: "Unknown",
    });
  });

  it("gives every bucket a label", () => {
    expect(PQC_BUCKETS.length).toBe(5);
    for (const b of PQC_BUCKETS) expect(PQC_LABEL[b], `no label for ${b}`).toBeTruthy();
  });

  it("the five labels are pairwise distinct", () => {
    const labels = Object.values(PQC_LABEL);
    expect(labels.length).toBe(5);
    expect(new Set(labels).size).toBe(5);
  });

  it("no label reads as an endorsement (UI-SPEC copy rule)", () => {
    const labels = Object.values(PQC_LABEL);
    expect(labels.length).toBe(5);
    for (const l of labels) {
      expect(l).not.toMatch(/secure|good|recommended|best practice/i);
    }
  });
});

describe("pqcLabel -- prototype-safe lookup through the shared ownLabel (WR-01)", () => {
  it("labels a known bucket", () => {
    expect(pqcLabel("quantum_weakened")).toBe("Quantum-weakened");
    expect(pqcLabel("broken_today")).toBe("Broken today");
  });

  it("renders an unrecognised bucket as itself", () => {
    expect(pqcLabel("future_bucket")).toBe("future_bucket");
  });

  it.each(["__proto__", "constructor", "toString", "valueOf", "hasOwnProperty"])(
    "returns the inherited prototype name %s itself, never a prototype member",
    (name) => {
      expect(pqcLabel(name)).toBe(name);
      expect(typeof pqcLabel(name)).toBe("string");
    },
  );

  it("leaves securityLabel / bandLabel behaviour unchanged", () => {
    expect(securityLabel("wpa3_transition")).toBe("WPA3-transition");
    expect(securityLabel("__proto__")).toBe("__proto__");
    expect(bandLabel("5")).toBe("5 GHz");
  });
});

describe("pqcVocabulary.ts source -- labels only, one import", () => {
  const imports = src.split("\n").filter((l) => /^\s*import\b/.test(l));

  it("imports only ownLabel from ./vocabulary.ts", () => {
    expect(imports.length).toBe(1);
    expect(imports[0]).toMatch(/^import \{ ownLabel \} from "\.\/vocabulary\.ts";$/);
  });

  it("derives no bucket: no selector or security_class appears outside comments", () => {
    const code = src
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .split("\n")
      .filter((l) => !/^\s*\/\//.test(l))
      .join("\n");
    expect(code.length).toBeGreaterThan(0);
    expect(code).not.toMatch(/security_class|00-0F-AC/);
  });
});
