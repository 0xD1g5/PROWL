/**
 * MapLegend (08-06 task 1): the legend is the accessible statement of every count on the
 * map. D-209 tier figures sum to the features served; D-216 the unplaced figures are never
 * merged; D-223 all three unplaced rows always render, 0 included.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render } from "@testing-library/react";

import { readMap, withoutSelf } from "../map/features.ts";
import { vendorRanking, LENSES, type Lens, type VendorRanking } from "../map/lens.ts";
import {
  MAP_PLANTED_VENDOR,
  mapLensDiverse,
  mapApOf,
  mapBssid,
  mapRefShaped,
  mapPosition,
  mapSample,
  mapTrackOf,
  kismetMapPayload,
  nativeApFeature,
  sessionMapOf,
} from "../test/fixtures.ts";
import { DOT_R } from "../map/markerStyle.ts";
import {
  CLUSTER_TIER_ROW,
  KISMET_NO_ROUTE_NOTE,
  PRIVACY_LINE,
  SIGNAL_NOTE,
  STACK_NOTE,
  clusterNote,
  legendRow,
  vendorNote,
  type MapFamily,
} from "../format/map.ts";
import { MapLegend, initialLegendExpanded, type CompareLegendProps } from "./MapLegend.tsx";
import {
  BADGE_NOTE,
  CLUSTER_CHANGES_NOTE,
  MAP_COUNTS_NOTE,
  STATUS_ORDER,
  driveRefs,
} from "../format/compare.ts";
import { expectCaptureRendered } from "../test/captureAssertions.ts";
import { hostileCaptureName } from "../test/fixtures.ts";
import legendCss from "./MapLegend.css?raw";
import tokensCss from "../styles/tokens.css?raw";
import routeCss from "../routes/RouteMap.css?raw";

afterEach(cleanup);

function view(
  payload = mapRefShaped(),
  opts: {
    tiles?: boolean;
    expanded?: boolean;
    onToggle?: () => void;
    lens?: Lens;
    ranking?: VendorRanking;
    hiddenSelf?: number | null;
    collectorKind?: MapFamily;
    noRoute?: boolean;
    outlierLinesOn?: boolean;
    onToggleOutliers?: () => void;
  } = {},
) {
  const model = readMap(payload);
  const utils = render(
    <MapLegend
      model={model}
      tilesRequested={opts.tiles ?? true}
      expanded={opts.expanded ?? true}
      onToggle={opts.onToggle ?? (() => {})}
      lens={opts.lens ?? "security"}
      ranking={opts.ranking ?? vendorRanking(model.aps)}
      hiddenSelf={opts.hiddenSelf ?? null}
      collectorKind={opts.collectorKind !== undefined ? opts.collectorKind : payload.collector_kind}
      noRoute={opts.noRoute}
      outliers={model.outliers}
      outlierLinesOn={opts.outlierLinesOn}
      onToggleOutliers={opts.onToggleOutliers}
    />,
  );
  const c = utils.container;
  const row = (k: string) => c.querySelector(`[data-row="${k}"]`);
  return { c, row, model };
}

describe("MapLegend placeholder count (D-349)", () => {
  it("shows no pseudo-AP text when placeholder_aps is 1", () => {
    const payload = { ...mapRefShaped(), placeholder_aps: 1 };
    const { c, model } = view(payload);
    expect(model.counts.placeholderAps).toBe(1);
    expect(c.textContent).not.toContain("pseudo-AP");
  });
});

describe("MapLegend rows", () => {
  it("ref-drive-shaped: every figure and sentence", () => {
    const { c, row } = view();
    const summary = c.querySelector(".map-legend__summary")!;
    expect(summary.textContent).toBe("3,426 networks on the map at 1,194 positions");
    expect(summary.querySelectorAll(".map-legend__fig").length).toBe(2);
    expect(c.textContent).toContain(STACK_NOTE);
    expect(row("measured")!.textContent).toContain("3,373");
    expect(row("measured")!.textContent).toContain("measured, placed from a GPS track fix");
    expect(row("interpolated")!.textContent).toContain("53");
    expect(row("other")).toBeNull();
    expect(row("track")!.textContent).toContain("GPS track, 8 segments, not joined across gaps");
    expect(row("unpositioned")!.textContent).toContain("255 networks have no position (not on the map)");
    expect(row("unplaced-sightings")!.textContent).toContain("1,382 sightings could not be placed");
    expect(row("ambiguous")!.textContent).toContain(
      "0 networks not placed because their position error is ambiguous",
    );
    expect(c.textContent).toContain(PRIVACY_LINE);
  });

  it("D-209: the tier figures sum to the features served", () => {
    for (const payload of [mapRefShaped(), mapSample(), kismetMapPayload()]) {
      const { row, model } = view(payload);
      const fig = (k: string) => {
        const r = row(k);
        return r ? Number((r.querySelector(".map-legend__fig")!.textContent ?? "").replace(/,/g, "")) : 0;
      };
      expect(fig("measured") + fig("interpolated") + fig("native") + fig("other")).toBe(
        model.aps.length,
      );
    }
  });

  it("D-216: networks and sightings are two rows with their own wording", () => {
    const { row } = view();
    const a = row("unpositioned")!;
    const b = row("unplaced-sightings")!;
    expect(a).not.toBe(b);
    expect(a.textContent).not.toContain("sighting");
    expect(b.textContent).not.toContain("network");
    expect(a.querySelector(".map-legend__fig")!.textContent).not.toBe(
      b.querySelector(".map-legend__fig")!.textContent,
    );
  });

  it("mapSample without tiles: other row, no privacy line", () => {
    const { c, row } = view(mapSample(), { tiles: false });
    expect(row("other")!.textContent).toContain(
      "2 placed by a method this version does not recognise, drawn as a ring",
    );
    expect(c.textContent).not.toContain(PRIVACY_LINE);
    expect(c.querySelector(".map-legend__summary")!.textContent).toBe(
      "9 networks on the map at 6 positions",
    );
  });

  it("empty map: no track row, no stack note, ambiguous figure from the top-level member", () => {
    const { c, row } = view(
      sessionMapOf({
        aps: [],
        track: mapTrackOf(null),
        unlocated_sightings: 4,
        unpositioned_aps: 3,
        ambiguous_aps: 2,
      }),
    );
    expect(row("track")).toBeNull();
    expect(c.textContent).not.toContain(STACK_NOTE);
    expect(c.querySelector(".map-legend__summary")!.textContent).toBe(
      "0 networks on the map at 0 positions",
    );
    expect(row("ambiguous")!.textContent).toContain(
      "2 networks not placed because their position error is ambiguous",
    );
    expect(row("unpositioned")!.textContent).toContain("3 networks");
    expect(row("unplaced-sightings")!.textContent).toContain("4 sightings");
  });

  it("titles come from legendRow", () => {
    const { row } = view();
    for (const k of ["measured", "interpolated", "ambiguous"] as const) {
      const t = legendRow(k, 0).title;
      expect(t).not.toBeNull();
      expect(row(k)!.getAttribute("title")).toBe(t);
    }
  });
});

describe("MapLegend swatches", () => {
  it("use the map's own classes and radii, hidden from assistive tech", () => {
    const { c, row } = view(mapSample());
    for (const s of Array.from(c.querySelectorAll("svg"))) {
      expect(s.getAttribute("aria-hidden")).toBe("true");
    }
    const m = row("measured")!.querySelector("svg circle")!;
    expect(m.getAttribute("class")).toBe("ap-marker ap-marker--measured");
    expect(m.getAttribute("r")).toBe("6");
    const ic = row("interpolated")!.querySelectorAll("svg circle");
    expect(ic[0]!.getAttribute("class")).toBe("ap-radius");
    expect(ic[0]!.getAttribute("r")).toBe("11");
    expect(ic[1]!.getAttribute("class")).toBe("ap-marker ap-marker--interpolated");
    expect(ic[1]!.getAttribute("r")).toBe("8");
    expect(row("other")!.querySelector("svg circle")!.getAttribute("class")).toBe(
      "ap-marker ap-marker--other",
    );
    expect(row("track")!.querySelector("svg line")!.getAttribute("class")).toBe("map-track");
  });
});

const lensRows = (c: HTMLElement) =>
  Array.from(c.querySelectorAll('[data-row="lens"]')) as HTMLElement[];
const keysOf = (c: HTMLElement) => lensRows(c).map((r) => r.getAttribute("data-lens-key"));
const figsOf = (c: HTMLElement) =>
  lensRows(c).map((r) => r.querySelector(".map-legend__fig")!.textContent);
const textsOf = (c: HTMLElement) =>
  lensRows(c).map((r) => r.querySelector(".map-legend__text")!.textContent);

describe("MapLegend lens section (D-234)", () => {
  it("security on mapLensDiverse", () => {
    const { c } = view(mapLensDiverse(), { lens: "security" });
    const sec = c.querySelector('[data-section="lens"]')!;
    expect(sec.getAttribute("data-lens-section")).toBe("security");
    expect(sec.firstElementChild!.className).toBe("map-legend__section");
    expect(sec.firstElementChild!.textContent).toBe("Colour by security");
    expect(keysOf(c)).toEqual([
      "wep", "open", "wpa", "wpa2", "wpa3_transition", "wpa3", "enterprise", "unknown", "none",
    ]);
    expect(figsOf(c)).toEqual(["2", "2", "1", "33", "5", "1", "1", "1", "1"]);
    const rows = lensRows(c);
    const wep = rows[0]!.querySelector(".map-legend__text")!;
    expect(wep.textContent).toBe("✕ WEP");
    expect(wep.querySelector("span")!.getAttribute("aria-hidden")).toBe("true");
    expect(rows[1]!.querySelector(".map-legend__text span")!.textContent).toBe("!");
    rows.slice(2).forEach((r) => expect(r.querySelector(".map-legend__text span")).toBeNull());
    expect(rows[0]!.getAttribute("title")).toBe("security_class: wep");
    expect(rows[8]!.getAttribute("title")).toBe("no security class is recorded for these networks");
  });

  it("security on mapRefShaped: no none row, zeros shown", () => {
    const { c } = view(mapRefShaped(), { lens: "security" });
    expect(keysOf(c)).not.toContain("none");
    expect(keysOf(c).length).toBe(8);
    expect(figsOf(c)).toEqual(["0", "0", "0", "3,426", "0", "0", "0", "0"]);
  });

  it("band", () => {
    const d = view(mapLensDiverse(), { lens: "band" });
    expect(keysOf(d.c)).toEqual(["2.4", "5", "6", "unknown"]);
    expect(figsOf(d.c)).toEqual(["38", "5", "1", "3"]);
    expect(textsOf(d.c)[2]).toBe("6 GHz");
    expect(figsOf(d.c).reduce((a, f) => a + Number(f.replace(/,/g, "")), 0)).toBe(47);
    cleanup();
    const l = view(mapRefShaped(), { lens: "band" });
    expect(keysOf(l.c)).toEqual(["2.4", "5", "unknown"]);
    expect(textsOf(l.c).some((t) => t.includes("6 GHz"))).toBe(false);
    expect(figsOf(l.c)).toEqual(["3,426", "0", "0"]);
    expect(figsOf(l.c).reduce((a, f) => a + Number(f.replace(/,/g, "")), 0)).toBe(3426);
  });

  it("vendor", () => {
    const d = view(mapLensDiverse(), { lens: "vendor" });
    expect(d.c.querySelector(".map-legend__section-note")!.textContent).toBe(vendorNote(8));
    expect(keysOf(d.c)).toEqual(["v0", "v1", "v2", "v3", "v4", "v5", "v6", "v7", "other", "rand", "none"]);
    expect(textsOf(d.c)).toEqual([
      "Vendor A", "Vendor B", "__proto__", "constructor", "Vendor C", "Vendor D", "Vendor H", "Vendor E",
      "Other vendors", "Randomized (locally administered)", "No vendor match",
    ]);
    expect(figsOf(d.c)).toEqual(["6", "5", "4", "4", "3", "3", "3", "1", "2", "15", "1"]);
    cleanup();
    const l = view(mapRefShaped(), { lens: "vendor" });
    expect(textsOf(l.c)[0]).toBe("Synthetic Vendor");
    expect(figsOf(l.c)[0]).toBe("3,426");
    expect(l.c.querySelector(".map-legend__section-note")!.textContent).toBe(vendorNote(1));
    cleanup();
    const e = view(sessionMapOf({
        aps: [],
        track: mapTrackOf(null),
        unlocated_sightings: 0,
        unpositioned_aps: 0,
        ambiguous_aps: 0,
      }), { lens: "vendor" });
    expect(e.c.querySelector(".map-legend__section-note")!.textContent).toBe(vendorNote(0));
    expect(keysOf(e.c)).toEqual(["other", "rand", "none"]);
    expect(figsOf(e.c)).toEqual(["0", "0", "0"]);
  });

  it("signal", () => {
    const { c } = view(mapLensDiverse(), { lens: "signal" });
    expect(c.querySelector(".map-legend__section-note")!.textContent).toBe(SIGNAL_NOTE);
    expect(keysOf(c)).toEqual(["s5", "s4", "s3", "s2", "s1", "none"]);
    expect(figsOf(c)).toEqual(["33", "3", "4", "3", "2", "2"]);
  });

  it("D-234 identity: lens figures sum to the markers drawn, every lens", () => {
    for (const payload of [mapLensDiverse(), mapSample()]) {
      for (const lens of LENSES) {
        const { c, model } = view(payload, { lens });
        const sum = figsOf(c).reduce((a, f) => a + Number(f!.replace(/,/g, "")), 0);
        expect(sum, lens).toBe(model.aps.length);
        const first = c.querySelector(".map-legend__summary .map-legend__fig")!.textContent!;
        expect(Number(first.replace(/,/g, "")), lens).toBe(model.aps.length);
        cleanup();
      }
    }
  });

  it("swatches share the map's attribute; tier swatches carry none", () => {
    for (const lens of LENSES) {
      const { c } = view(mapLensDiverse(), { lens });
      for (const r of lensRows(c)) {
        const svg = r.querySelector("svg")!;
        expect(svg.getAttribute("aria-hidden")).toBe("true");
        const circles = svg.querySelectorAll("circle");
        expect(circles.length).toBe(1);
        const ci = circles[0]!;
        expect(ci.getAttribute("class")).toBe("ap-marker ap-marker--measured");
        expect(ci.getAttribute("r")).toBe("6");
        expect(ci.getAttribute(`data-lens-${lens}`)).toBe(r.getAttribute("data-lens-key"));
      }
      for (const k of ["measured", "interpolated", "track"]) {
        const el = c.querySelector(`[data-row="${k}"]`)!;
        for (const e of Array.from(el.querySelectorAll("*"))) {
          for (const a of Array.from(e.attributes)) expect(a.name.startsWith("data-lens")).toBe(false);
        }
      }
      cleanup();
    }
  });

  it("untrusted vendor text is text only (T-09-13, T-09-14)", () => {
    const { c } = view(mapSample(), { lens: "vendor" });
    expect(c.textContent).toContain(MAP_PLANTED_VENDOR);
    expect(c.querySelector("script")).toBeNull();
    expect(c.querySelector("[data-lens-key]")).not.toBeNull();
    for (const e of [c, ...Array.from(c.querySelectorAll("*"))]) {
      for (const a of Array.from(e.attributes)) {
        for (const bad of [MAP_PLANTED_VENDOR, "Acme Networks", "Vendor A"]) {
          expect(a.value.includes(bad), `${a.name}`).toBe(false);
        }
      }
    }
    cleanup();
    const d = view(mapLensDiverse(), { lens: "vendor" });
    for (const e of Array.from(d.c.querySelectorAll("*"))) {
      for (const a of Array.from(e.attributes)) expect(a.value.includes("Vendor A")).toBe(false);
    }
  });

  it("order: lens group precedes the tier group, which carries map-legend__group", () => {
    const { c, row } = view(mapLensDiverse());
    const lensDiv = c.querySelector('[data-section="lens"]')!;
    const tierDiv = row("measured")!.parentElement!;
    expect(lensDiv.compareDocumentPosition(tierDiv) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(tierDiv.classList.contains("map-legend__group")).toBe(true);
  });
});

describe("MapLegend cluster explanation (D-251)", () => {
  const follows = (a: Element, b: Element) =>
    Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

  it("each lens ends with its cluster rule, then the dashed-outline row", () => {
    for (const lens of LENSES) {
      const { c, row } = view(mapLensDiverse(), { lens });
      const sec = c.querySelector('[data-section="lens"]')!;
      const notes = sec.querySelectorAll('[data-line="cluster-rule"]');
      expect(notes.length, lens).toBe(1);
      const note = notes[0]!;
      expect(note.textContent, lens).toBe(clusterNote(lens));
      const lensRowEls = lensRows(c);
      expect(follows(lensRowEls[lensRowEls.length - 1]!, note), lens).toBe(true);
      expect(c.querySelectorAll('[data-row="cluster-estimated"]').length).toBe(1);
      const r = row("cluster-estimated")!;
      expect(sec.contains(r)).toBe(true);
      expect(follows(note, r)).toBe(true);
      expect(r.querySelector(".map-legend__text")!.textContent).toBe(CLUSTER_TIER_ROW);
      expect(r.querySelector(".map-legend__fig")!.textContent).toBe("");
      cleanup();
    }
  });

  it("the swatch is a real cluster element with no lens attribute and no count", () => {
    const { row } = view(mapLensDiverse(), { lens: "vendor" });
    const r = row("cluster-estimated")!;
    const sw = r.querySelector(".map-legend__swatch")!;
    expect(sw.getAttribute("aria-hidden")).toBe("true");
    const clusters = sw.querySelectorAll('.ap-cluster.ap-cluster--swatch[data-cluster-tier="estimated"]');
    expect(clusters.length).toBe(1);
    expect(clusters[0]!.querySelectorAll(".ap-cluster__ring").length).toBe(1);
    for (const el of [r, ...Array.from(r.querySelectorAll("*"))]) {
      expect(el.getAttributeNames().filter((n) => n.startsWith("data-lens-"))).toEqual([]);
    }
    expect(sw.textContent).toBe("");
  });

  it("neither renders for 0 or 1 drawn network", () => {
    const one = sessionMapOf({
      aps: [mapApOf({ bssid: mapBssid(1), essid: "solo" }, mapPosition(1))],
      track: mapTrackOf(null),
      unlocated_sightings: 0,
      unpositioned_aps: 0,
      ambiguous_aps: 0,
    });
    const none = sessionMapOf({
      aps: [],
      track: mapTrackOf(null),
      unlocated_sightings: 0,
      unpositioned_aps: 0,
      ambiguous_aps: 0,
    });
    for (const payload of [one, none]) {
      const { c } = view(payload);
      expect(c.querySelector('[data-line="cluster-rule"]')).toBeNull();
      expect(c.querySelector('[data-row="cluster-estimated"]')).toBeNull();
      cleanup();
    }
  });

  it("under hide-self the note still renders and whole-session figures are unchanged", () => {
    const full = mapLensDiverse();
    const { c, row } = view(withoutSelf(full), {
      ranking: vendorRanking(readMap(full).aps),
      hiddenSelf: 4,
    });
    expect(c.querySelector('[data-line="cluster-rule"]')!.textContent).toBe(clusterNote("security"));
    expect(row("cluster-estimated")).not.toBeNull();
    expect(c.querySelector('[data-row="unpositioned"] .map-legend__fig')!.textContent).toBe("3");
    expect(c.querySelector('[data-row="unplaced-sightings"] .map-legend__fig')!.textContent).toBe("5");
    expect(c.querySelector('[data-row="ambiguous"] .map-legend__fig')!.textContent).toBe("2");
  });
});

describe("MapLegend hide-self (D-235)", () => {
  const hidden = () => {
    const full = mapLensDiverse();
    return { payload: withoutSelf(full), ranking: vendorRanking(readMap(full).aps) };
  };

  it("hidden-self line, summary and whole-session label", () => {
    const { payload, ranking } = hidden();
    const { c } = view(payload, { ranking, hiddenSelf: 4 });
    const summary = c.querySelector(".map-legend__summary")!;
    expect(summary.textContent).toBe("43 networks on the map at 14 positions");
    const line = summary.nextElementSibling!;
    expect(line.getAttribute("data-line")).toBe("hidden-self");
    expect(line.className).toBe("map-legend__note");
    expect(line.textContent).toBe("4 self networks hidden and left out of the counts below");
    expect(line.querySelectorAll(".map-legend__fig").length).toBe(1);
    expect(line.querySelector(".map-legend__fig")!.textContent).toBe("4");
    const ws = c.querySelector('[data-line="whole-session"]')!;
    expect(ws.className).toBe("map-legend__section");
    expect(ws.textContent).toBe("Whole-session counts, self networks included");
    expect(ws.nextElementSibling).toBe(c.querySelector('[data-row="unpositioned"]')!.parentElement);
    expect(c.querySelector('[data-row="unpositioned"] .map-legend__fig')!.textContent).toBe("3");
    expect(c.querySelector('[data-row="unplaced-sightings"] .map-legend__fig')!.textContent).toBe("5");
    expect(c.querySelector('[data-row="ambiguous"] .map-legend__fig')!.textContent).toBe("2");
  });

  it("lens rows drop by the hidden markers and still sum to 43", () => {
    const { payload, ranking } = hidden();
    const expected: Record<string, { figs?: string[]; at?: Record<number, string> }> = {
      security: { at: { 4: "1", 3: "33" } },
      band: { figs: ["37", "2", "1", "3"] },
      vendor: { at: { 6: "1", 9: "13" } },
      signal: { figs: ["32", "3", "2", "3", "1", "2"] },
    };
    for (const lens of LENSES) {
      const { c, model } = view(payload, { lens, ranking, hiddenSelf: 4 });
      const figs = figsOf(c);
      const e = expected[lens]!;
      if (e.figs) expect(figs, lens).toEqual(e.figs);
      for (const [i, v] of Object.entries(e.at ?? {})) expect(figs[Number(i)], `${lens}${i}`).toBe(v);
      if (lens === "vendor") {
        expect(textsOf(c).slice(0, 8)).toEqual([
          "Vendor A", "Vendor B", "__proto__", "constructor", "Vendor C", "Vendor D", "Vendor H", "Vendor E",
        ]);
      }
      expect(figs.reduce((a, f) => a + Number(f!.replace(/,/g, "")), 0), lens).toBe(43);
      expect(model.aps.length).toBe(43);
      cleanup();
    }
  });

  it("singular and zero are stated", () => {
    expect(view(mapLensDiverse(), { hiddenSelf: 1 }).c.querySelector('[data-line="hidden-self"]')!.textContent).toBe(
      "1 self network hidden and left out of the counts below",
    );
    cleanup();
    expect(view(mapLensDiverse(), { hiddenSelf: 0 }).c.querySelector('[data-line="hidden-self"]')!.textContent).toBe(
      "0 self networks hidden and left out of the counts below",
    );
  });

  it("hiddenSelf null: neither line", () => {
    const { c } = view(mapLensDiverse(), { hiddenSelf: null });
    expect(c.querySelector('[data-line="hidden-self"]')).toBeNull();
    expect(c.querySelector('[data-line="whole-session"]')).toBeNull();
  });
});

describe("MapLegend toggle (D-218)", () => {
  it("expanded: button in the h3, calls onToggle", () => {
    const onToggle = vi.fn();
    const { c } = view(mapSample(), { onToggle });
    const btn = c.querySelector("h3 button")!;
    expect(btn.textContent).toContain("Legend");
    expect(btn.getAttribute("aria-controls")).toBe("map-legend-body");
    expect(btn.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(btn);
    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it("collapsed: body hidden, flags false", () => {
    const { c } = view(mapSample(), { expanded: false });
    expect(c.querySelector("h3 button")!.getAttribute("aria-expanded")).toBe("false");
    expect(c.querySelector("#map-legend-body")!.hasAttribute("hidden")).toBe(true);
    expect(c.querySelector("section")!.getAttribute("data-expanded")).toBe("false");
  });
});

describe("initialLegendExpanded", () => {
  const original = Object.getOwnPropertyDescriptor(window, "matchMedia");
  afterEach(() => {
    if (original) Object.defineProperty(window, "matchMedia", original);
    else delete (window as unknown as { matchMedia?: unknown }).matchMedia;
  });

  it("is true when matchMedia is unavailable", () => {
    delete (window as unknown as { matchMedia?: unknown }).matchMedia;
    expect(initialLegendExpanded()).toBe(true);
  });

  it("follows (min-width: 640px) and (min-height: 480px)", () => {
    const stub = vi.fn(() => ({ matches: false }));
    Object.defineProperty(window, "matchMedia", { value: stub, configurable: true, writable: true });
    expect(initialLegendExpanded()).toBe(false);
    // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-299): a short screen
    // (667x375) starts with the legend collapsed too, so it does not eat the map.
    expect(stub).toHaveBeenCalledTimes(1);
    expect(stub).toHaveBeenCalledWith("(min-width: 640px) and (min-height: 480px)");
    Object.defineProperty(window, "matchMedia", {
      value: () => ({ matches: true }),
      configurable: true,
      writable: true,
    });
    expect(initialLegendExpanded()).toBe(true);
  });
});

describe("legend cluster swatch renders as a block (D-307)", () => {
  const page = routeCss.replace(/\/\*[\s\S]*?\*\//g, "");
  const pageRules = Array.from(page.matchAll(/([^{}]+)\{([^{}]*)\}/g)).map((m) => ({
    selector: m[1]!.trim(),
    decls: m[2]!.split(";").map((d) => d.replace(/\s+/g, " ").trim()).filter(Boolean),
  }));
  const declsOf = (sel: string) =>
    pageRules.filter((r) => r.selector === sel).flatMap((r) => r.decls);

  it("the swatch is display: block at --map-swatch square", () => {
    const d = declsOf(".ap-cluster--swatch");
    for (const x of ["display: block", "width: var(--map-swatch)", "height: var(--map-swatch)"]) {
      expect(d.includes(x), x).toBe(true);
    }
  });

  it("the swatch's ring is display: block, scoped to the swatch only", () => {
    expect(declsOf(".ap-cluster--swatch .ap-cluster__ring")).toEqual(["display: block"]);
    expect(declsOf(".ap-cluster__ring").includes("display: block")).toBe(false);
    expect(declsOf(".ap-cluster").some((x) => x.startsWith("display:"))).toBe(false);
  });

  it("m10 / D-807: the wrapper and ring are hollow inside the legend only, the map's base fill is untouched", () => {
    const legend = legendCss.replace(/\/\*[\s\S]*?\*\//g, "");
    const m = legend.match(/\.map-legend__swatch \.ap-cluster,\s*\.map-legend__swatch \.ap-cluster__ring\s*\{([^{}]*)\}/);
    expect(m).not.toBeNull();
    expect(m![1]!.replace(/\s+/g, " ").trim()).toBe("background: transparent;");
    expect(declsOf(".ap-cluster").includes("background: var(--color-surface)")).toBe(true);
    expect(declsOf(".ap-cluster__ring").some((x) => x.startsWith("background:") && x.includes("transparent"))).toBe(false);
  });

  it("the legend's swatch markup uses exactly those classes", () => {
    const { c } = view(mapRefShaped());
    const sw = c.querySelector(".ap-cluster.ap-cluster--swatch")!;
    expect(sw).toBeTruthy();
    expect(sw.tagName).toBe("SPAN");
    expect(sw.querySelector(":scope > .ap-cluster__ring")).toBeTruthy();
  });
});

const css = legendCss.replace(/\/\*[\s\S]*?\*\//g, "");
const rules = Array.from(css.matchAll(/([^{}]+)\{([^{}]*)\}/g)).map((m) => ({
  selector: m[1]!.trim(),
  body: m[2]!,
}));

describe("MapLegend.css census", () => {
  it("is non-empty and the legend is stacked above the canvas", () => {
    expect(legendCss.length).toBeGreaterThan(100);
    expect(rules.length).toBeGreaterThan(0);
    const legend = rules.find((r) => r.selector === ".map-legend");
    expect(legend).toBeDefined();
    expect(legend!.body).toMatch(/z-index:\s*1\s*;/);
    const all = css.match(/z-index:\s*[^;]+;/g) ?? [];
    expect(all.length).toBe(1);
  });

  // D-678 / D-728 / S3: every swatch sits on the light plate in both themes and its own
  // light-dark() tokens resolve light; section titles are G1-6 eyebrows; the legend body is surface.
  it("swatches draw on --color-legend-plate with color-scheme: light; sections are eyebrows", () => {
    const d = (sel: string) => {
      const r = rules.find((x) => x.selector === sel);
      expect(r, sel).toBeDefined();
      return r!.body.split(";").map((x) => x.replace(/\s+/g, " ").trim()).filter(Boolean);
    };
    const sw = d(".map-legend__swatch");
    expect(sw).toContain("background: var(--color-legend-plate)");
    expect(sw).toContain("color-scheme: light");
    const sec = d(".map-legend__section");
    for (const x of [
      "font-family: var(--font-mono)",
      "font-size: var(--text-eyebrow)",
      "letter-spacing: var(--tracking-eyebrow)",
      "text-transform: uppercase",
    ]) expect(sec, x).toContain(x);
    expect(d(".map-legend")).toContain("background: var(--color-surface)");
    expect(css.match(/color-scheme:\s*[^;]+;/g)).toEqual(["color-scheme: light;"]);
  });

  it("tokens only, 1px only, no hex, no forbidden palettes", () => {
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    const used = Array.from(css.matchAll(/var\((--[a-z0-9-]+)\)/g)).map((m) => m[1]!);
    expect(used.length).toBeGreaterThan(0);
    for (const t of used) expect(tokensCss, t).toContain(`${t}:`);
    const noPreludes = css.replace(/@media[^{]*\{/g, "{");
    const px = noPreludes.match(/\d+(\.\d+)?px/g) ?? [];
    expect(px.filter((v) => v !== "1px")).toEqual([]);
    for (const t of [
      "--color-danger",
      "--color-warning",
      "--color-success",
      "--color-data-blue",
      "--color-accent",
    ]) {
      expect((css.match(new RegExp(t, "g")) ?? []).length, t).toBe(0);
    }
  });
});


describe("MapLegend comparison sections (D-465..D-470)", () => {
  function cmp(over: Partial<CompareLegendProps> = {}): CompareLegendProps {
    return {
      legendCounts: { gone: 4, new: 3, changed: 2, not_re_surveyed: 1234, first_observed: 5, persisting: 70 },
      hidden: new Set(["not_re_surveyed"]),
      onToggleStatus: () => {},
      drives: driveRefs([
        { session_key: "k-a", label: "Alpha", role: "baseline" },
        { session_key: "k-b", label: hostileCaptureName, role: "comparison" },
        { session_key: "k-c", label: null, role: "comparison" },
      ]),
      tracked: [true, true, false],
      focus: null,
      onFocus: () => {},
      omitted: {
        "k-a": { ambiguous: 1, unpositioned: 2, placeholder: 0, unlocated_sightings: 0 },
        "k-b": { ambiguous: 0, unpositioned: 0, placeholder: 0, unlocated_sightings: 0 },
      },
      placedElsewhere: { "k-a": 6 },
      ...over,
    };
  }
  function cview(compare: CompareLegendProps) {
    const model = readMap(mapRefShaped());
    const utils = render(
      <MapLegend
        model={model}
        tilesRequested={true}
        expanded={true}
        onToggle={() => {}}
        lens="security"
        ranking={vendorRanking(model.aps)}
        hiddenSelf={null}
        collectorKind="airodump"
        compare={compare}
      />,
    );
    return utils.container;
  }

  it("single-drive legend is unchanged without compare", () => {
    const { c, row } = view();
    expect(c.querySelector('[data-section="status"]')).toBeNull();
    expect(c.querySelector('[data-section="drives"]')).toBeNull();
    expect(row("track")).not.toBeNull();
    expect(row("unpositioned")).not.toBeNull();
  });

  it("lists six status rows in rank order with map counts, hidden and no-badge", () => {
    const c = cview(cmp());
    const rows = [...c.querySelectorAll("[data-status-row]")];
    expect(rows.map((r) => r.getAttribute("data-status-row"))).toEqual([...STATUS_ORDER]);
    const nrs = c.querySelector('[data-status-row="not_re_surveyed"]')!;
    expect((nrs.querySelector("input") as HTMLInputElement).checked).toBe(false);
    expect(nrs.textContent).toContain("1,234");
    expect(nrs.textContent).toContain("hidden");
    const gone = c.querySelector('[data-status-row="gone"]')!;
    expect((gone.querySelector("input") as HTMLInputElement).checked).toBe(true);
    expect(c.querySelector('[data-status-row="persisting"]')!.textContent).toContain("no badge");
    expect(c.textContent).toContain(BADGE_NOTE);
    expect(c.textContent).toContain(CLUSTER_CHANGES_NOTE);
    expect(c.textContent).toContain(MAP_COUNTS_NOTE);
  });

  it("toggling a status calls onToggleStatus", () => {
    const fn = vi.fn();
    const c = cview(cmp({ onToggleStatus: fn }));
    fireEvent.click(c.querySelector('[data-status-row="not_re_surveyed"] input')!);
    expect(fn).toHaveBeenCalledWith("not_re_surveyed");
  });

  it("drops the single-session count group and track row in compare mode", () => {
    const c = cview(cmp());
    expect(c.querySelector('[data-row="track"]')).toBeNull();
    expect(c.querySelector('[data-row="unpositioned"]')).toBeNull();
    expect(c.querySelector('[data-row="ambiguous"]')).toBeNull();
  });

  it("drive buttons: dash sample, focus toggle, disabled without a track", () => {
    const fn = vi.fn();
    const c = cview(cmp({ onFocus: fn }));
    const btns = [...c.querySelectorAll<HTMLButtonElement>(".map-legend__drive")];
    expect(btns.length).toBe(3);
    btns.forEach((b, i) => {
      expect(b.querySelector(`line.map-track.map-track--d${i}`)).not.toBeNull();
    });
    expect(btns[0]!.textContent).toContain("B");
    expect(btns[1]!.textContent).toContain("2");
    fireEvent.click(btns[1]!);
    expect(fn).toHaveBeenLastCalledWith(1);
    expect(btns[2]!.getAttribute("aria-disabled")).toBe("true");
    expect(btns[2]!.textContent).toContain("no GPS track");
    fn.mockClear();
    fireEvent.click(btns[2]!);
    expect(fn).not.toHaveBeenCalled();
  });

  it("pressed drive clears on second click and on Escape", () => {
    const fn = vi.fn();
    const c = cview(cmp({ focus: 1, onFocus: fn }));
    const btns = c.querySelectorAll<HTMLButtonElement>(".map-legend__drive");
    expect(btns[1]!.getAttribute("aria-pressed")).toBe("true");
    expect(btns[0]!.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(btns[1]!);
    expect(fn).toHaveBeenLastCalledWith(null);
    fn.mockClear();
    fireEvent.keyDown(btns[0]!, { key: "Escape" });
    expect(fn).toHaveBeenCalledWith(null);
  });

  it("Escape does nothing when no drive is focused", () => {
    const fn = vi.fn();
    const c = cview(cmp({ onFocus: fn }));
    fireEvent.keyDown(c.querySelector(".map-legend__drive")!, { key: "Escape" });
    expect(fn).not.toHaveBeenCalled();
  });

  it("Not drawn shows zeros per drive and the placed-elsewhere line only when > 0", () => {
    const c = cview(cmp());
    const lines = [...c.querySelectorAll(".map-legend__not-drawn")];
    expect(lines.length).toBe(3);
    expect(lines[0]!.textContent).toContain("2 unpositioned · 1 ambiguous · 0 placeholder");
    expect(lines[0]!.textContent).toContain("6 ambiguous here placed from another drive");
    expect(lines[1]!.textContent).toContain("0 unpositioned · 0 ambiguous · 0 placeholder");
    expect(lines[1]!.textContent).not.toContain("placed from another drive");
    expect(lines[2]!.textContent).toContain("0 unpositioned");
  });

  it("renders a hostile drive label through CaptureText", () => {
    const c = cview(cmp());
    const btn = c.querySelectorAll(".map-legend__drive")[1]!;
    expectCaptureRendered(btn.querySelector("bdi")!, hostileCaptureName);
  });

  it("an unlabeled drive shows its key in code", () => {
    const c = cview(cmp());
    expect(c.querySelectorAll(".map-legend__drive")[2]!.querySelector("code")!.textContent).toBe("k-c");
  });
});

describe("MapLegend native row (D-570) and the Kismet unplaced row (D-598)", () => {
  const BLACK_DIAMOND = String.fromCodePoint(0x25c6);
  function kismetPayload(nativeCount: number, unlocated = 0) {
    const aps = Array.from({ length: nativeCount }, (_, i) => nativeApFeature(900 + i, 200 + i));
    return sessionMapOf({
      aps,
      track: mapTrackOf([[mapPosition(200), mapPosition(201)]]),
      unlocated_sightings: unlocated,
      unpositioned_aps: 0,
      ambiguous_aps: 0,
      collector_kind: "kismet",
    });
  }
  const fig = (r: Element | null) => r!.querySelector(".map-legend__fig")!.textContent;

  it("a Kismet map reads 0 measured, 0 interpolated and its native count", () => {
    const { c, row } = view(kismetPayload(3), { collectorKind: "kismet" });
    expect(fig(row("measured"))).toBe("0");
    expect(fig(row("interpolated"))).toBe("0");
    expect(fig(row("native"))).toBe("3");
    expect(row("other")).toBeNull();
    const n = row("native")!;
    expect(n.getAttribute("title")).toBe(legendRow("native", 3).title);
    const text = n.querySelector(".map-legend__text")!;
    expect(text.textContent).toBe(`${BLACK_DIAMOND} native, placed at Kismet's own GPS fix`);
    const glyph = text.querySelector('[aria-hidden="true"]')!;
    expect(glyph.textContent).toBe(BLACK_DIAMOND);
    const sw = n.querySelector("svg circle")!;
    expect(sw.getAttribute("class")).toBe("ap-marker ap-marker--native");
    expect(sw.getAttribute("r")).toBe(String(DOT_R));
    const order = [...c.querySelectorAll("[data-row]")].map((r) => r.getAttribute("data-row"));
    expect(order.indexOf("native")).toBe(order.indexOf("interpolated") + 1);
  });

  it("the native title names the served floor_m, not the twin (XCK-03)", () => {
    const payload = { ...kismetPayload(1), floor_m: 2 };
    const { row } = view(payload, { collectorKind: "kismet" });
    expect(row("native")!.getAttribute("title")).toContain("never below 2 m,");
  });

  it("the native row sits between interpolated and other when both show", () => {
    const payload = kismetPayload(1);
    payload.features.unshift(
      mapApOf({ bssid: mapBssid(77), essid: "Novel", est_method: "future_method", err_m: null }, mapPosition(300)),
    );
    const { c } = view(payload, { collectorKind: "kismet" });
    const order = [...c.querySelectorAll("[data-row]")].map((r) => r.getAttribute("data-row"));
    expect(order.indexOf("native")).toBe(order.indexOf("interpolated") + 1);
    expect(order.indexOf("other")).toBe(order.indexOf("native") + 1);
  });

  it("a Kismet map with nothing placed still says 0 native", () => {
    const { row } = view(kismetPayload(0), { collectorKind: "kismet" });
    expect(fig(row("native"))).toBe("0");
  });

  it("an airodump map with no native position has no native row", () => {
    expect(view(mapRefShaped(), { collectorKind: "airodump" }).row("native")).toBeNull();
    cleanup();
    expect(view(mapSample(), { collectorKind: null }).row("native")).toBeNull();
  });

  it("a native position shows the row on any map, and a mixed comparison always shows it", () => {
    expect(fig(view(kismetPayload(2), { collectorKind: "airodump" }).row("native"))).toBe("2");
    cleanup();
    expect(fig(view(mapRefShaped(), { collectorKind: "mixed" }).row("native"))).toBe("0");
  });

  it("the native swatch carries no lens attribute", () => {
    const { row } = view(kismetPayload(1), { collectorKind: "kismet" });
    const sw = row("native")!.querySelector("circle")!;
    expect([...sw.attributes].some((a) => a.name.startsWith("data-lens"))).toBe(false);
  });

  it("D-598: the unplaced row says logged packets on a Kismet map", () => {
    expect(
      view(kismetPayload(1, 5), { collectorKind: "kismet" }).row("unplaced-sightings")!.textContent,
    ).toContain("5 logged packets could not be placed");
    cleanup();
    expect(
      view(kismetPayload(1, 1), { collectorKind: "kismet" }).row("unplaced-sightings")!.textContent,
    ).toContain("1 logged packet could not be placed");
    cleanup();
    expect(
      view(mapRefShaped(), { collectorKind: "airodump" }).row("unplaced-sightings")!.textContent,
    ).toContain("1,382 sightings could not be placed");
  });
});

describe("MapLegend Kismet no-route note (Pitfall 4; operator decision 2026-10-17)", () => {
  function routeless(collector: "airodump" | "kismet") {
    return sessionMapOf({
      aps: [nativeApFeature(901, 200)],
      track: mapTrackOf(null),
      unlocated_sightings: 0,
      unpositioned_aps: 0,
      ambiguous_aps: 0,
      collector_kind: collector,
    });
  }
  const notes = (c: HTMLElement) => c.querySelectorAll('[data-line="no-route"]');

  it("a Kismet map with no route: one note, no track row", () => {
    const { c, row } = view(routeless("kismet"), { collectorKind: "kismet", noRoute: true });
    expect(notes(c).length).toBe(1);
    expect(notes(c)[0]!.className).toBe("map-legend__note");
    expect(notes(c)[0]!.textContent).toBe(KISMET_NO_ROUTE_NOTE);
    expect(row("track")).toBeNull();
  });

  it("no note when the session has fixes, on an airodump map, or when a track is drawn", () => {
    expect(notes(view(routeless("kismet"), { collectorKind: "kismet", noRoute: false }).c).length).toBe(0);
    cleanup();
    expect(notes(view(routeless("airodump"), { collectorKind: "airodump", noRoute: true }).c).length).toBe(0);
    cleanup();
    expect(notes(view(kismetMapPayload(), { collectorKind: "kismet", noRoute: true }).c).length).toBe(0);
  });
});


describe("MapLegend Track cross-check group (XCK-04, D-645)", () => {
  const withOutliers = (
    state: "value" | "na" | "unknown",
    n: number | null,
    reason: string | null = null,
  ) => ({
    ...kismetMapPayload(),
    position_check_state: { state, reason },
    position_outlier_count: n,
    position_outliers: Array.from({ length: n ?? 0 }, (_, i) => ({
      from: [-78.1 - i * 0.01, 42.3] as [number, number],
      to: [-78.11 - i * 0.01, 42.31] as [number, number],
      residual_m: 20,
    })),
    outlier_m: 10,
  });
  const group = (c: HTMLElement) => c.querySelector('[data-section="cross-check"]');
  const box = (c: HTMLElement) =>
    c.querySelector<HTMLInputElement>(".map-legend__outlier-row input[type=checkbox]")!;

  it("count 0: aria-disabled, focusable, activation ignored, with the note", () => {
    const onToggle = vi.fn();
    const { c } = view(withOutliers("value", 0), { onToggleOutliers: onToggle });
    expect(group(c)!.querySelector(".map-legend__section")!.textContent).toBe("Track cross-check");
    const row = c.querySelector(".map-legend__outlier-row")!;
    expect(row.textContent).toContain("Outlier lines (0 outliers)");
    const input = box(c);
    expect(input.getAttribute("aria-disabled")).toBe("true");
    expect(input.hasAttribute("disabled")).toBe(false);
    expect(input.tabIndex).toBeGreaterThanOrEqual(0);
    fireEvent.click(input);
    expect(onToggle).not.toHaveBeenCalled();
    expect(group(c)!.textContent).toContain(
      "A line joins each Kismet fix more than 10 m from the track to its nearest track point.",
    );
  });

  it("count 3: enabled, unchecked by default, toggling calls through", () => {
    const onToggle = vi.fn();
    const { c } = view(withOutliers("value", 3), { onToggleOutliers: onToggle });
    expect(c.querySelector(".map-legend__outlier-row")!.textContent).toContain("Outlier lines (3 outliers)");
    const input = box(c);
    expect(input.getAttribute("aria-disabled")).toBeNull();
    expect(input.checked).toBe(false);
    fireEvent.click(input);
    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it("is checked when the lines are on, and count 1 reads outlier", () => {
    const { c } = view(withOutliers("value", 1), { outlierLinesOn: true });
    expect(box(c).checked).toBe(true);
    expect(c.querySelector(".map-legend__outlier-row")!.textContent).toContain("(1 outlier)");
  });

  it("n/a reads no GPS route, disabled, no note", () => {
    const onToggle = vi.fn();
    const { c } = view(withOutliers("na", null, "no_route"), { onToggleOutliers: onToggle });
    expect(c.querySelector(".map-legend__outlier-row")!.textContent).toContain(
      "Outlier lines (n/a, no GPS route)",
    );
    expect(box(c).getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(box(c));
    expect(onToggle).not.toHaveBeenCalled();
    expect(group(c)!.querySelector(".map-legend__note")).toBeNull();
  });

  it("unknown reads not computed yet with the restart note", () => {
    const { c } = view(withOutliers("unknown", null));
    expect(c.querySelector(".map-legend__outlier-row")!.textContent).toContain(
      "Outlier lines (not computed yet)",
    );
    expect(box(c).getAttribute("aria-disabled")).toBe("true");
    expect(group(c)!.textContent).toContain("Restart PROWL to run the track cross-check.");
  });

  it("the swatch is an SVG line classed map-outlier", () => {
    const { c } = view(withOutliers("value", 2));
    expect(c.querySelector(".map-legend__outlier-row svg line.map-outlier")).not.toBeNull();
  });

  it("airodump single-session renders no group", () => {
    const { c } = view(mapRefShaped());
    expect(group(c)).toBeNull();
    expect(c.textContent).not.toContain("Track cross-check");
  });

  it("the compare legend renders no group", () => {
    const payload = withOutliers("value", 2);
    const model = readMap(payload);
    const { container } = render(
      <MapLegend
        model={model}
        tilesRequested={false}
        expanded={true}
        onToggle={() => {}}
        lens="security"
        ranking={vendorRanking(model.aps)}
        hiddenSelf={null}
        collectorKind="kismet"
        outliers={model.outliers}
        compare={{
          legendCounts: { gone: 0, new: 0, changed: 0, not_re_surveyed: 0, first_observed: 0, persisting: 0 },
          hidden: new Set(),
          onToggleStatus: () => {},
          drives: driveRefs([
            { session_key: "k-a", label: "Alpha", role: "baseline" },
            { session_key: "k-b", label: "Beta", role: "comparison" },
          ]),
          tracked: [true, true],
          focus: null,
          onFocus: () => {},
          omitted: {},
          placedElsewhere: {},
        }}
      />,
    );
    expect(container.textContent).not.toContain("Track cross-check");
  });

  it("disabled text keeps the muted ink with no opacity reduction", () => {
    const rule = legendCss.match(/\.map-legend__outlier-row[^{}]*\{[^}]*\}/g)!.join("\n");
    expect(rule).not.toMatch(/opacity/);
    expect(legendCss).toMatch(/accent-color:\s*var\(--color-ink\)/);
  });
});

/*
 * N-16 / D-771. jsdom does no layout: the figure's own width and the text start are the rendered
 * measurement on the built bundle (29-25 SUMMARY). These rows pin the resolved cascade of the
 * injected sheets: the tier swatches paint ink through the container's --lens-c, every lens
 * swatch keeps the colour its own data-lens attribute sets, and each row is its own grid whose
 * figure track is sized to its own figure and is not end-aligned.
 */
describe("MapLegend ink tier swatches and per-row figures (N-16, D-771)", () => {
  function withSheets<T>(fn: () => T): T {
    // jsdom carries no user-agent sheet, so the browser's <p> margin is planted first (it is the
    // measured cause of the 28px-per-row regression this plan's first legend commit shipped).
    const sheets = ["p { margin: 1em 0; }", routeCss, legendCss].map((css) => {
      const el = document.createElement("style");
      el.textContent = css;
      document.head.appendChild(el);
      return el;
    });
    try {
      return fn();
    } finally {
      for (const el of sheets) el.remove();
    }
  }
  const lensC = (el: Element) => getComputedStyle(el).getPropertyValue("--lens-c").trim();

  it("a tier swatch resolves --lens-c to the ink token; a lens swatch keeps its own colour", () => {
    withSheets(() => {
      const c = view(mapRefShaped(), { collectorKind: "airodump" }).c;
      // The legend sits inside the map's own root in the app; its lens rules are scoped there.
      c.classList.add("route-map");
      c.setAttribute("data-lens", "security");
      for (const kind of ["measured", "native", "interpolated", "other"]) {
        const circle = c.querySelector(`[data-row="${kind}"] circle.ap-marker`);
        if (circle === null) continue;
        expect(lensC(circle), kind).toBe("var(--color-ink)");
      }
      expect(c.querySelector('[data-row="measured"] circle.ap-marker')).not.toBeNull();
      // The cluster swatch's ring fills with var(--lens-c, surface): it must not inherit the ink
      // (the artboard draws a hollow dashed ring), so it resolves no --lens-c at all.
      const ring = c.querySelector(".ap-cluster--swatch .ap-cluster__ring");
      expect(ring).not.toBeNull();
      expect(lensC(ring!)).toBe("");
      const lens = c.querySelector('[data-row="lens"] circle[data-lens-security]')!;
      expect(lensC(lens)).not.toBe("var(--color-ink)");
      expect(lensC(lens).length).toBeGreaterThan(0);
    });
  });

  it("each legend row is its own grid with a left-aligned figure", () => {
    withSheets(() => {
      const c = view().c;
      const rows = Array.from(c.querySelectorAll(".map-legend__row"));
      expect(rows.length).toBeGreaterThan(3);
      for (const row of rows) {
        const rs = getComputedStyle(row);
        expect(rs.display).toBe("grid");
        expect(rs.getPropertyValue("grid-column")).toBe("1 / -1");
        // The row is a <p>: as a box it must not bring the UA's 1em margins (28px per row).
        expect(rs.getPropertyValue("margin")).toMatch(/^0(px)?$/);
        expect(rs.getPropertyValue("grid-template-columns").replace(/\s+/g, " ")).toBe(
          "var(--map-swatch) max-content 1fr",
        );
      }
      const fig = c.querySelector(".map-legend__row .map-legend__fig") as HTMLElement;
      expect(getComputedStyle(fig).textAlign).not.toBe("end");
    });
  });
});

/*
 * D-774 (29-26 F3). S3 draws the three remainder rows as an indented count with no swatch. The
 * rows keep the 24 px slot, so the count column and the row pitch hold, but the slot paints no
 * plate; every real swatch keeps its plate and the N-16 --lens-c scoping is untouched.
 */
describe("remainder rows draw no plate (D-774)", () => {
  const REMAINDER = ["unpositioned", "unplaced-sightings", "ambiguous"];
  function withSheets<T>(fn: () => T): T {
    const sheets = ["p { margin: 1em 0; }", routeCss, legendCss].map((text) => {
      const el = document.createElement("style");
      el.textContent = text;
      document.head.appendChild(el);
      return el;
    });
    try {
      return fn();
    } finally {
      for (const el of sheets) el.remove();
    }
  }

  it("each remainder row starts with an empty, aria-hidden blank swatch, then its figure", () => {
    const c = view().c;
    for (const kind of REMAINDER) {
      const row = c.querySelector(`[data-row="${kind}"]`);
      expect(row, kind).not.toBeNull();
      const sw = row!.firstElementChild as HTMLElement;
      expect(sw.tagName, kind).toBe("SPAN");
      expect(sw.classList.contains("map-legend__swatch"), kind).toBe(true);
      expect(sw.classList.contains("map-legend__swatch--blank"), kind).toBe(true);
      expect(sw.getAttribute("aria-hidden"), kind).toBe("true");
      expect(sw.childNodes.length, kind).toBe(0);
      expect(sw.nextElementSibling?.classList.contains("map-legend__fig"), kind).toBe(true);
    }
    // Only the remainder rows carry the modifier.
    expect(c.querySelectorAll(".map-legend__swatch--blank").length).toBe(REMAINDER.length);
  });

  it("the blank swatch resolves no plate and keeps its slot; real swatches keep theirs", () => {
    withSheets(() => {
      const c = view(mapRefShaped(), { collectorKind: "airodump" }).c;
      c.classList.add("route-map");
      c.setAttribute("data-lens", "security");
      for (const kind of REMAINDER) {
        const sw = c.querySelector(`[data-row="${kind}"] .map-legend__swatch`) as HTMLElement;
        const s = getComputedStyle(sw);
        expect(s.getPropertyValue("background").trim(), kind).toBe("none");
        expect(s.getPropertyValue("width").trim(), kind).toBe("var(--map-swatch)");
        expect(s.getPropertyValue("height").trim(), kind).toBe("var(--map-swatch)");
      }
      // Controls: a tier swatch keeps the plate and its circle the ink --lens-c; the cluster
      // swatch's ring still resolves no --lens-c.
      const tier = c.querySelector('[data-row="measured"] svg.map-legend__swatch')!;
      expect(getComputedStyle(tier).getPropertyValue("background").trim()).toBe("var(--color-legend-plate)");
      const circle = tier.querySelector("circle.ap-marker")!;
      expect(getComputedStyle(circle).getPropertyValue("--lens-c").trim()).toBe("var(--color-ink)");
      const ring = c.querySelector(".ap-cluster--swatch .ap-cluster__ring")!;
      expect(getComputedStyle(ring).getPropertyValue("--lens-c").trim()).toBe("");
    });
  });
});
