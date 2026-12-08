import { describe, expect, it } from "vitest";

import { MAP_PLANTED_SSID, MAP_PLANTED_VENDOR } from "../test/fixtures.ts";
import type { ClusterSummary } from "./cluster.ts";
import { clusterMark } from "./clusterMark.ts";
import markSource from "./clusterMark.ts?raw";

const SEC_RE = /^(wep|open|wpa|wpa2|wpa3|wpa3_transition|enterprise|unknown|none)$/;
const BAND_RE = /^(2\.4|5|6|unknown|mixed)$/;
const VENDOR_RE = /^(v[0-7]|other|rand|none|mixed)$/;
const SIGNAL_RE = /^(s[1-5]|none)$/;

function summary(over: Partial<ClusterSummary> = {}): ClusterSummary {
  return {
    count: 5,
    security: "wpa2",
    signal: "s3",
    band: "5",
    bands: ["5"],
    vendor: "v0",
    estimated: false,
    changes: 0,
    ...over,
  };
}

const q = (root: Element, sel: string): HTMLElement[] =>
  Array.from(root.querySelectorAll<HTMLElement>(sel));

describe("clusterMark change pill (D-468)", () => {
  const PM = String.fromCodePoint(0xb1);
  it("appends one neutral pill when changes > 0", () => {
    const pills = q(clusterMark(summary({ changes: 7 })), ".ap-cluster__changes");
    expect(pills).toHaveLength(1);
    expect(pills[0].textContent).toBe(`${PM}7`);
  });
  it("appends none when changes is 0", () => {
    expect(q(clusterMark(summary()), ".ap-cluster__changes")).toHaveLength(0);
  });
  it("groups large figures through count()", () => {
    expect(q(clusterMark(summary({ changes: 1234 })), ".ap-cluster__changes")[0].textContent).toBe(
      `${PM}${(1234).toLocaleString("en-US")}`,
    );
  });
  it("never uses innerHTML", () => {
    expect(markSource).not.toMatch(/innerHTML/);
  });
});

describe("clusterMark node", () => {
  it("returns a fresh HTMLElement per call", () => {
    const a = clusterMark(summary());
    expect(a instanceof HTMLElement).toBe(true);
    expect(clusterMark(summary())).not.toBe(a);
  });

  it("root is aria-hidden with no title, role or tabindex", () => {
    const m = clusterMark(summary());
    expect(m.getAttribute("class")).toBe("ap-cluster");
    expect(m.getAttribute("aria-hidden")).toBe("true");
    for (const a of ["title", "role", "tabindex", "style"]) expect(m.hasAttribute(a), a).toBe(false);
  });

  it("root keys come from closed vocabularies", () => {
    const m = clusterMark(summary({ band: "mixed", bands: ["2.4", "5"], vendor: "mixed" }));
    expect(m.getAttribute("data-lens-security")).toMatch(SEC_RE);
    expect(m.getAttribute("data-lens-band")).toMatch(BAND_RE);
    expect(m.getAttribute("data-lens-vendor")).toMatch(VENDOR_RE);
    expect(m.getAttribute("data-lens-signal")).toMatch(SIGNAL_RE);
  });

  it("only stripes below the root carry a lens key, and only the band one", () => {
    const m = clusterMark(
      summary({ band: "mixed", bands: ["2.4", "5"], security: "wep" }),
    );
    for (const d of q(m, "*")) {
      for (const a of ["data-lens-security", "data-lens-vendor", "data-lens-signal"]) {
        expect(d.hasAttribute(a), `${d.className} ${a}`).toBe(false);
      }
      if (!d.classList.contains("ap-cluster__stripe")) {
        expect(d.hasAttribute("data-lens-band"), d.className).toBe(false);
      }
    }
  });

  it.each([
    [2, "2"],
    [508, "508"],
    [1380, "1,380"],
    [10000, "10,000"],
  ])("count text for %i is %s", (n, text) => {
    const m = clusterMark(summary({ count: n }));
    expect(q(m, ".ap-cluster__count").map((e) => e.textContent)).toEqual([text]);
  });

  it.each([
    [2, "s"],
    [37, "m"],
    [508, "l"],
    [1380, "xl"],
    [10000, "xxl"],
  ])("size attribute for %i is %s", (n, size) => {
    expect(clusterMark(summary({ count: n })).getAttribute("data-cluster-size")).toBe(size);
  });

  it("tier attribute follows estimated", () => {
    expect(clusterMark(summary({ estimated: true })).getAttribute("data-cluster-tier")).toBe(
      "estimated",
    );
    expect(clusterMark(summary({ estimated: false })).getAttribute("data-cluster-tier")).toBe(
      "measured",
    );
  });

  it("a single band has no stripes", () => {
    expect(q(clusterMark(summary()), ".ap-cluster__stripes").length).toBe(0);
    expect(q(clusterMark(summary()), ".ap-cluster__stripe").length).toBe(0);
  });

  it("a mixed band has one stripe per present band, in order", () => {
    const m = clusterMark(summary({ band: "mixed", bands: ["2.4", "5", "unknown"] }));
    expect(q(m, ".ap-cluster__stripes").length).toBe(1);
    expect(q(m, ".ap-cluster__stripe").map((e) => e.getAttribute("data-lens-band"))).toEqual([
      "2.4",
      "5",
      "unknown",
    ]);
    const m2 = clusterMark(summary({ band: "mixed", bands: ["5", "6"] }));
    expect(q(m2, ".ap-cluster__stripe").map((e) => e.getAttribute("data-lens-band"))).toEqual([
      "5",
      "6",
    ]);
  });

  it.each([
    ["wep", "✕"],
    ["open", "!"],
  ] as const)("security %s has a badge with its glyph", (security, glyph) => {
    const m = clusterMark(summary({ security }));
    const badges = q(m, ".ap-cluster__badge");
    expect(badges.map((b) => b.textContent)).toEqual([glyph]);
    expect(badges[0].parentElement).toBe(m);
    expect(q(m, ".ap-cluster__ring .ap-cluster__badge").length).toBe(0);
  });

  it.each(["wpa2", "unknown", "none"] as const)("security %s has no badge", (security) => {
    expect(q(clusterMark(summary({ security })), ".ap-cluster__badge").length).toBe(0);
  });

  it("no planted text or proto key reaches any attribute or text", () => {
    const sums = [
      summary(),
      summary({ security: "wep", band: "mixed", bands: ["2.4", "5"], vendor: "mixed" }),
      summary({ security: "open", estimated: true, count: 1380 }),
    ];
    for (const s of sums) {
      const m = clusterMark(s);
      for (const e of [m, ...q(m, "*")]) {
        for (const a of Array.from(e.attributes)) {
          for (const bad of [MAP_PLANTED_VENDOR, MAP_PLANTED_SSID, "__proto__"]) {
            expect(a.value.includes(bad), a.name).toBe(false);
          }
        }
      }
      for (const bad of [MAP_PLANTED_VENDOR, MAP_PLANTED_SSID, "__proto__"]) {
        expect((m.textContent ?? "").includes(bad)).toBe(false);
      }
    }
  });
});

describe("clusterMark source census", () => {
  const code = markSource.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "");
  const INNER = ["inner", "HTML"].join("");
  const OUTER = ["outer", "HTML"].join("");
  const ADJ = ["insertAdjacent", "HTML"].join("");
  const LENS_C = ["--lens", "-c"].join("");
  const STYLE = [".sty", "le"].join("");
  const LEAFLET = ["from \"", "leaflet", "\""].join("");
  const SCHEME = ["https", "://"].join("");

  it("has no HTML sink, inline style, leaflet import or URL", () => {
    expect(code.length).toBeGreaterThan(300);
    for (const t of [INNER, OUTER, ADJ, LENS_C, STYLE, LEAFLET, SCHEME]) {
      expect(code.includes(t), t).toBe(false);
    }
  });

  it("positive halves: it builds by textContent and createElement", () => {
    expect(code).toContain(".textContent");
    expect(code).toContain("createElement(");
    for (const t of [INNER, OUTER, ADJ, LENS_C, STYLE, LEAFLET, SCHEME]) {
      expect(`x = 1; ${t} y`.includes(t)).toBe(true);
    }
  });
});
