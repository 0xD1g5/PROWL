import { describe, expect, it } from "vitest";

import mapStateSource from "./mapState.ts?raw";
import lensSource from "../map/lens.ts?raw";
import tableStateSource from "./tableState.ts?raw";
import { mapUrlParams, parseMapState, type MapState } from "./mapState.ts";

const parse = (q: string): MapState => parseMapState(new URLSearchParams(q));

describe("parseMapState", () => {
  it.each([
    ["", "security", false],
    ["lens=signal&hide_self=1", "signal", true],
    ["hide_self=yes", "security", true],
    ["hide_self=TRUE", "security", true],
    ["hide_self=maybe", "security", false],
    ["hide_self=", "security", false],
    ["hide_self=0", "security", false],
    ["lens=__proto__", "security", false],
    ["lens=constructor", "security", false],
  ])("%s", (q, lens, hideSelf) => {
    expect(parse(q)).toEqual({ lens, hideSelf });
  });
});

describe("mapUrlParams", () => {
  it.each([
    [{ lens: "security", hideSelf: false }, ""],
    [{ lens: "band", hideSelf: false }, "lens=band"],
    [{ lens: "security", hideSelf: true }, "hide_self=true"],
    [{ lens: "vendor", hideSelf: true }, "lens=vendor&hide_self=true"],
  ] as Array<[MapState, string]>)("%j -> %s", (s, out) => {
    expect(mapUrlParams(s).toString()).toBe(out);
  });
  it("round-trips all 8 combinations", () => {
    let n = 0;
    for (const lens of ["security", "band", "vendor", "signal"] as const) {
      for (const hideSelf of [false, true]) {
        const s = { lens, hideSelf };
        expect(parseMapState(mapUrlParams(s))).toEqual(s);
        n += 1;
      }
    }
    expect(n).toBe(8);
  });
});

describe("D-235 booleanParam is reused, not copied", () => {
  it("imports the table's booleanParam and holds no token set", () => {
    expect(mapStateSource).toContain('import { booleanParam } from "./tableState.ts"');
    expect(mapStateSource.includes("TRUE_TOKENS")).toBe(false);
    expect(lensSource.includes("TRUE_TOKENS")).toBe(false);
  });
  it("positive control: tableState.ts does hold it", () => {
    expect(tableStateSource.includes("TRUE_TOKENS")).toBe(true);
  });
});
