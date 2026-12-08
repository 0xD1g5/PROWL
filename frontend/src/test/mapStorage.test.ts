import { describe, expect, it } from "vitest";

import { mapStorage } from "./mapStorage.ts";
import { recordingStorage } from "./recordingStorage.ts";

describe("mapStorage (Pitfall 6, D-291 round trip)", () => {
  it("persists a write so a later read sees it", () => {
    const writes: string[] = [];
    const s = mapStorage("localStorage", writes);
    s.setItem("k", "v");
    expect(s.getItem("k")).toBe("v");
  });

  it("records writes in recordingStorage's exact format", () => {
    const a: string[] = [];
    const b: string[] = [];
    mapStorage("localStorage", a).setItem("k", "v");
    recordingStorage("localStorage", b).setItem("k", "v");
    expect(a).toEqual(["localStorage.setItem(k)"]);
    expect(a).toEqual(b);
  });

  it("an unseeded key reads null, and prototype members are not keys", () => {
    const s = mapStorage("localStorage", [], { seeded: "1" });
    expect(s.getItem("missing")).toBeNull();
    expect(s.getItem("__proto__")).toBeNull();
    expect(s.getItem("toString")).toBeNull();
    expect(s.getItem("seeded")).toBe("1");
  });

  it("removeItem is recorded and removes", () => {
    const writes: string[] = [];
    const s = mapStorage("sessionStorage", writes, { k: "v" });
    s.removeItem("k");
    expect(s.getItem("k")).toBeNull();
    expect(writes).toEqual(["sessionStorage.removeItem(k)"]);
  });

  it("does not mutate the seed object", () => {
    const seed = { k: "v" };
    const s = mapStorage("localStorage", [], seed);
    s.setItem("k", "w");
    expect(seed).toEqual({ k: "v" });
    expect(s.getItem("k")).toBe("w");
  });
});
