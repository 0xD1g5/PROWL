/**
 * The TypeScript escape against the cross-language golden (D-372).
 *
 * The golden is written once by a script (ensure_ascii, inputs as code-point arrays) and is
 * only READ here. It is never written from this file: JSON.stringify would emit a live
 * U+202E. Every hostile character is built with String.fromCodePoint, and the backslash
 * with String.fromCharCode(92).
 */
import { describe, expect, it } from "vitest";
import golden from "./../test/capture-escape-golden.json";
import { FORMAT_RANGES, escapeCapture, escapeCaptureParts } from "./captureText.ts";

type Case = { label: string; in_cp: number[]; out?: string; out_cp?: number[] };

const CASES = golden.cases as Case[];
const BS = String.fromCharCode(92);
const TOKEN = new RegExp(
  "^" + BS + BS + "(?:" + BS + BS + "|x[0-9a-f]{2}|u[0-9a-f]{4}|U[0-9a-f]{8})$",
);

function input(c: Case): string {
  // A lone surrogate is a single UTF-16 unit; fromCodePoint accepts it too, but the unit
  // form is spelled out because it is the case that breaks naive iteration.
  return c.in_cp.map((cp) => (cp >= 0xd800 && cp <= 0xdfff ? String.fromCharCode(cp) : String.fromCodePoint(cp))).join("");
}
function expected(c: Case): string {
  return c.out !== undefined ? c.out : String.fromCodePoint(...(c.out_cp as number[]));
}

describe("escapeCapture against the shared golden", () => {
  it("has a non-vacuous golden", () => {
    expect(CASES.length).toBeGreaterThanOrEqual(30);
    expect(CASES.filter((c) => expected(c) !== input(c)).length).toBeGreaterThanOrEqual(10);
  });

  it.each(CASES.map((c) => [c.label, c] as const))("%s", (_label, c) => {
    expect(escapeCapture(input(c))).toBe(expected(c));
  });

  it("uses the golden's range table", () => {
    expect(FORMAT_RANGES.map((r) => [...r])).toEqual(golden.ranges);
  });
});

describe("escapeCaptureParts", () => {
  it.each(CASES.map((c) => [c.label, c] as const))("%s concatenates to the escape", (_l, c) => {
    const parts = escapeCaptureParts(input(c));
    expect(parts.map((p) => p.text).join("")).toBe(escapeCapture(input(c)));
    for (const p of parts.filter((q) => q.esc)) expect(p.text).toMatch(TOKEN);
  });

  it("gives no escaped part for ordinary names", () => {
    for (const label of ["ascii name", "hebrew name", "emoji"]) {
      const c = CASES.find((x) => x.label === label) as Case;
      const parts = escapeCaptureParts(input(c));
      expect(parts).toHaveLength(1);
      expect(parts[0].esc).toBe(false);
    }
  });

  it("merges ordinary runs around one token", () => {
    const c = CASES.find((x) => x.label === "rlo") as Case;
    const parts = escapeCaptureParts(input(c));
    expect(parts.map((p) => p.esc)).toEqual([false, true, false]);
    expect(parts.map((p) => p.text)).toEqual(["Cafe", BS + "u202e", "resu"]);
  });

  it("positive control: the token matcher rejects ordinary text", () => {
    expect(TOKEN.test("Cafe")).toBe(false);
    expect(TOKEN.test(BS + "x1b")).toBe(true);
  });
});
