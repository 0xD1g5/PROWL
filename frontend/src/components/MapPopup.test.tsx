/**
 * MapPopup (08-06 task 2): every network at one coordinate as plain text (D-214, D-221),
 * each linking to the table filtered to its BSSID (D-215).
 */

import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

import type { MapApFeature } from "../api/types.ts";
import {
  compareMapNativeSample,
  MAP_PLANTED_SSID,
  MAP_PLANTED_VENDOR,
  mapBssid,
  mapApOf,
  mapLensDiverse,
  mapPosition,
  mapSample,
  nativeApFeature,
  syntheticMac,
} from "../test/fixtures.ts";
import { readCompareMap } from "../map/compareFeatures.ts";
import type { Lens } from "../map/lens.ts";
import { MapPopup, type MapPopupProps } from "./MapPopup.tsx";
import { KISMET_NOT_LOCATED_REASON } from "../format/networkDetail.ts";
import popupCss from "./MapPopup.css?raw";
import networkTableCss from "../routes/NetworkTable.css?raw";
import tokensCss from "../styles/tokens.css?raw";

afterEach(cleanup);

function LocationProbe() {
  const location = useLocation();
  return <p data-testid="location">{location.pathname + location.search}</p>;
}

const sample = mapSample().features.filter((f) => f.properties.kind === "ap") as MapApFeature[];
const ap = (n: number): MapApFeature => sample[n - 1]!;

function show(
  aps: MapApFeature[],
  lens: Lens = "security",
  hideSelf = false,
  sessionKey: string | null = null,
  collectorKind: MapPopupProps["collectorKind"] = "airodump",
) {
  const { container } = render(
    <MemoryRouter basename="/app" initialEntries={["/app/sessions/7/map"]}>
      <Routes>
        <Route path="/sessions/:id/map" element={<MapPopup sessionId={7} sessionKey={sessionKey} aps={aps} lens={lens} hideSelf={hideSelf} collectorKind={collectorKind} />} />
      </Routes>
      <LocationProbe />
    </MemoryRouter>,
  );
  return container;
}

const diverse = (mapLensDiverse().features.filter((f) => f.properties.kind === "ap") as MapApFeature[]);
const stack200 = diverse.slice(0, 9);
const stack201 = diverse.slice(9, 12);
const LENS_LIST: Lens[] = ["security", "band", "vendor", "signal"];
const firstDd = (e: Element) => e.querySelector("dd")!;
const dtsOf = (e: Element) => Array.from(e.querySelectorAll("dt")).map((d) => d.textContent);

const hrefOf = (a: Element) => a.getAttribute("href")!;

describe("MapPopup hide-self carry (D-290, D-293)", () => {
  const bssid = syntheticMac(0x2a);
  const one = mapApOf({ bssid }, mapPosition(1));

  it("hideSelf on: the table link carries q and hide_self=true and nothing else", () => {
    const c = show([one], "security", true);
    const href = hrefOf(c.querySelector("a.map-popup__link")!);
    const [path, query] = href.split("?");
    expect(path).toBe("/app/sessions/7/networks");
    const sp = new URLSearchParams(query);
    expect(Array.from(sp.keys()).sort()).toEqual(["hide_self", "q"]);
    expect(sp.get("q")).toBe(bssid);
    expect(sp.get("hide_self")).toBe("true");
  });

  it("hideSelf off: the table link carries q only", () => {
    const c = show([one], "band", false);
    const href = hrefOf(c.querySelector("a.map-popup__link")!);
    const sp = new URLSearchParams(href.split("?")[1]);
    expect(Array.from(sp.keys())).toEqual(["q"]);
    expect(sp.get("q")).toBe(bssid);
  });
});

describe("MapPopup singleton", () => {
  it("shows one entry with no stack chrome", () => {
    const c = show([ap(1)]);
    const root = c.querySelector(".map-popup")!;
    expect(root.hasAttribute("data-stack")).toBe(false);
    expect(c.querySelector(".map-popup__heading")).toBeNull();
    expect(c.querySelector(".map-popup__note")).toBeNull();
    const ul = c.querySelector("ul")!;
    expect(ul.hasAttribute("role")).toBe(false);
    expect(ul.hasAttribute("tabindex")).toBe(false);
    const entries = c.querySelectorAll("li.map-popup__entry");
    expect(entries.length).toBe(1);
    expect(entries[0]!.getAttribute("data-bssid-index")).toBe("0");
    expect(c.textContent).toContain("Cafe Guest");
    const terms = Array.from(c.querySelectorAll("dt")).map((d) => d.textContent);
    expect(terms).toEqual(["Security", "Vendor", "Location tier", "PMF", "Mobile"]);
    expect(c.querySelector(".map-popup__vendor")!.textContent).toBe("Acme Networks");
    expect(c.querySelector("[data-est-method]")!.textContent).toBe("measured");
    const links = c.querySelectorAll("a");
    expect(links.length).toBe(1);
    expect(links[0]!.textContent).toBe("View in network table");
    expect(hrefOf(links[0]!)).toBe(
      "/app/sessions/7/networks?" + new URLSearchParams({ q: mapBssid(1) }).toString(),
    );
  });

  it("D-215: clicking the link navigates to the filtered table", () => {
    const c = show([ap(1)]);
    fireEvent.click(c.querySelector("a")!);
    expect(screen.getByTestId("location").textContent).toBe(
      "/sessions/7/networks?" + new URLSearchParams({ q: mapBssid(1) }).toString(),
    );
  });
});

describe("MapPopup stack (D-221)", () => {
  it("lists every AP in served order", () => {
    const c = show([ap(2), ap(3), ap(4)]);
    expect(c.querySelector(".map-popup")!.getAttribute("data-stack")).toBe("3");
    expect(c.querySelector(".map-popup__heading")!.textContent).toBe("3 networks at this position");
    expect(c.querySelector(".map-popup__note")!.textContent).toBe(
      "All were placed at this same position from the GPS track.",
    );
    const ul = c.querySelector("ul")!;
    expect(ul.getAttribute("role")).toBe("region");
    expect(ul.getAttribute("tabindex")).toBe("0");
    expect(ul.getAttribute("aria-label")).toBe("3 networks at this position, scrolls");
    const entries = Array.from(c.querySelectorAll("li.map-popup__entry"));
    expect(entries.map((e) => e.getAttribute("data-bssid-index"))).toEqual(["0", "1", "2"]);
    const qs = entries.map((e) => new URLSearchParams(hrefOf(e.querySelector("a")!).split("?")[1]).get("q"));
    expect(qs).toEqual([mapBssid(2), mapBssid(3), mapBssid(4)]);
    const names = Array.from(c.querySelectorAll("a")).map((a) => a.textContent);
    expect(names).toEqual([
      "View in network table (network 1 of 3)",
      "View in network table (network 2 of 3)",
      "View in network table (network 3 of 3)",
    ]);
  });

  it("honesty cases: hidden, null vendor, self", () => {
    const c = show([ap(2), ap(3), ap(4)]);
    const entries = c.querySelectorAll("li.map-popup__entry");
    expect(entries[0]!.textContent).toContain("<hidden>");
    const unknown = entries[0]!.querySelector('[role="img"]')!;
    expect(unknown.getAttribute("title")).toBe("no OUI match in the offline vendor table");
    expect(entries[0]!.querySelector(".map-popup__vendor")!.textContent).toBe(
      " no match in the offline vendor table",
    );
    expect(entries[2]!.querySelector('[data-is-self="true"]')).not.toBeNull();
  });
});

describe("MapPopup untrusted text (D-214, T-08-22)", () => {
  it("renders the planted SSID and vendor literally", () => {
    const c = show([ap(2), ap(3), ap(4)]);
    expect(c.textContent).toContain(MAP_PLANTED_SSID);
    expect(c.textContent).toContain(MAP_PLANTED_VENDOR);
    expect(c.querySelector("img, b, script")).toBeNull();
    expect((window as unknown as { __pwned?: unknown }).__pwned).toBeUndefined();
    // positive control: the selector machinery finds real elements here
    expect(c.querySelector("span")).not.toBeNull();
  });

  it("T-08-23: only an href carries a bssid; no class or id carries wire text", () => {
    const c = show([ap(2), ap(3), ap(4)]);
    const bssids = [2, 3, 4].map((n) => mapBssid(n));
    const encoded = bssids.map((b) => encodeURIComponent(b));
    let hrefs = 0;
    for (const el of Array.from(c.querySelectorAll("*"))) {
      for (const attr of Array.from(el.attributes)) {
        const holds = [...bssids, ...encoded].some((b) => attr.value.includes(b));
        if (holds) {
          expect(attr.name).toBe("href");
          hrefs += 1;
        }
        if (attr.name === "class" || attr.name === "id") {
          expect(attr.value).not.toContain(MAP_PLANTED_SSID);
        }
      }
    }
    expect(hrefs).toBe(3);
  });
});

describe("MapPopup tiers (D-115)", () => {
  it("interpolated with a radius", () => {
    expect(show([ap(5)]).querySelector("[data-est-method]")!.textContent).toBe("interpolated ±467m");
  });
  it("a stack of two interpolated", () => {
    const c = show([ap(6), ap(7)]);
    const t = Array.from(c.querySelectorAll("[data-est-method]")).map((e) => e.textContent);
    expect(t).toEqual(["interpolated ±813m", "interpolated ±813m"]);
  });
  it("unknown method is shown raw", () => {
    expect(show([ap(8)]).querySelector("[data-est-method]")!.textContent).toBe("future_method");
  });
  // XCK-03 supersedes D-571: a native position shows its cross-check radius, not "no radius".
  it("native (D-570; XCK-03 supersedes D-571): glyph, word and radius", () => {
    const t = show([nativeApFeature(901, 200)]).querySelector<HTMLElement>("[data-est-method]")!;
    expect(t.dataset.estMethod).toBe("native_peak");
    expect(t.textContent).toBe(`${String.fromCodePoint(0x25c6)} native ±1m`);
    expect(t.querySelector('.tier-line__glyph[aria-hidden="true"]')!.textContent).toBe(
      String.fromCodePoint(0x25c6),
    );
    expect(t.querySelector('[role="img"]')).toBeNull();
  });
  it("compare map: a native AP keeps its radius through compareFeatures.adapt (XCK-03)", () => {
    const model = readCompareMap(compareMapNativeSample(), new Set());
    const native = model.model.aps.find((f) => f.properties.est_method === "native_peak")!;
    expect(native).toBeDefined();
    const c = show([native], "security", false, null, null);
    const t = c.querySelector<HTMLElement>("[data-est-method]")!;
    expect(t.textContent).toBe(`${String.fromCodePoint(0x25c6)} native ±1m`);
    expect(c.textContent).not.toContain("radius not computed yet");
    expect(c.querySelector('[role="img"][title*="radius not computed yet"]')).toBeNull();
  });
  it("interpolated with no radius carries an UnknownValue", () => {
    const c = show([ap(9)]);
    const t = c.querySelector("[data-est-method]")!;
    expect(t.textContent!.startsWith("interpolated")).toBe(true);
    expect(t.querySelector('[role="img"]')).not.toBeNull();
  });
});

describe("MapPopup lens facts (D-233)", () => {
  it("Security: chip first for classes, UnknownValue plus text for null", () => {
    const c = show(stack200, "security");
    const entries = Array.from(c.querySelectorAll("li.map-popup__entry"));
    expect(entries.length).toBe(9);
    const classes = stack200.map((f) => f.properties.security_class);
    entries.slice(0, 8).forEach((e, i) => {
      expect(dtsOf(e)[0]).toBe("Security");
      expect(e.querySelector(".security-chip")!.getAttribute("data-security-class")).toBe(classes[i]);
    });
    expect(entries[0]!.querySelector(".security-chip")!.textContent).toContain("✕");
    const last = firstDd(entries[8]!);
    expect(last.querySelector('[role="img"]')).not.toBeNull();
    expect(last.querySelector(".security-chip")).toBeNull();
    expect(last.querySelector(".map-popup__muted")!.textContent).toBe(" no security class recorded");
  });

  it("Band: label text, null honest, unrecognised raw", () => {
    const c = show(stack200, "band");
    const entries = Array.from(c.querySelectorAll("li.map-popup__entry"));
    entries.forEach((e) => expect(dtsOf(e)[0]).toBe("Band"));
    const vals = entries.map((e) => firstDd(e).textContent);
    expect(vals).toEqual([
      "5 GHz",
      "6 GHz",
      "Unknown",
      "2.4 GHz",
      "5 GHz",
      "\u2014 no band recorded",
      "7",
      "2.4 GHz",
      "2.4 GHz",
    ]);
    const nul = firstDd(entries[5]!);
    expect(nul.querySelector('[role="img"]')!.getAttribute("title")).toBe(
      "no band is recorded for this network",
    );
    expect(nul.querySelector(".map-popup__muted")!.textContent).toBe(" no band recorded");
  });

  it("Vendor: adds no lens pair", () => {
    const c = show(stack200, "vendor");
    for (const e of Array.from(c.querySelectorAll("li.map-popup__entry"))) {
      expect(dtsOf(e)).toEqual(["Vendor", "Location tier", "PMF", "Mobile"]);
    }
  });

  it("order, links and later facts are identical under every lens", () => {
    const seq = (lens: Lens) => {
      const c = show(stack200, lens);
      const out = Array.from(c.querySelectorAll("li.map-popup__entry")).map((e) => [
        e.getAttribute("data-bssid-index"),
        hrefOf(e.querySelector("a")!),
        dtsOf(e).slice(-4).join("|"),
      ]);
      cleanup();
      return out;
    };
    const base = seq("security");
    for (const l of LENS_LIST) expect(seq(l)).toEqual(base);
    for (const row of base) expect(row[2]).toBe("Vendor|Location tier|PMF|Mobile");
  });

  it("singleton: Security first, Band text", () => {
    expect(dtsOf(show([ap(1)], "security"))).toEqual(["Security", "Vendor", "Location tier", "PMF", "Mobile"]);
    cleanup();
    expect(firstDd(show([ap(1)], "band")).textContent).toBe("2.4 GHz");
  });

  it("Signal: mono dBm values, null honest", () => {
    const c = show(stack200, "signal");
    const entries = Array.from(c.querySelectorAll("li.map-popup__entry"));
    entries.forEach((e) => expect(dtsOf(e)[0]).toBe("Power"));
    const vals = entries.slice(0, 8).map((e) => firstDd(e).querySelector(".map-popup__mono")!.textContent);
    expect(vals).toEqual([
      "-91 dBm", "-81 dBm", "-71 dBm", "-61 dBm", "-60 dBm", "-90 dBm", "-80 dBm", "-70 dBm",
    ]);
    const nul = firstDd(entries[8]!);
    expect(nul.querySelector('[role="img"]')!.getAttribute("title")).toBe("no power reading was recorded");
    expect(nul.querySelector(".map-popup__muted")!.textContent).toBe(" no reading recorded");
    expect(nul.querySelector(".map-popup__mono")).toBeNull();
  });

  it("-1 power says it is counted as no reading", () => {
    const c = show(stack201, "signal");
    const third = firstDd(c.querySelectorAll("li.map-popup__entry")[2]!);
    expect(third.querySelector(".map-popup__mono")!.textContent).toBe("-1 dBm");
    expect(third.querySelector(".map-popup__muted")!.textContent).toBe(" (counted as no reading)");
  });

  it("planted text stays literal under every lens", () => {
    for (const l of LENS_LIST) {
      const c = show([ap(2), ap(3), ap(4)], l);
      expect(c.textContent).toContain(MAP_PLANTED_SSID);
      expect(c.textContent).toContain(MAP_PLANTED_VENDOR);
      expect(c.querySelector("img, b, script")).toBeNull();
      expect((window as unknown as { __pwned?: unknown }).__pwned).toBeUndefined();
      expect(c.querySelector("span")).not.toBeNull();
      cleanup();
    }
  });
});

const css = popupCss.replace(/\/\*[\s\S]*?\*\//g, "");
const rules = Array.from(css.matchAll(/([^{}]+)\{([^{}]*)\}/g)).map((m) => ({
  selector: m[1]!.trim(),
  body: m[2]!,
}));

describe("MapPopup.css census", () => {
  it("is non-empty, tokens only, 1px only, no hex, no forbidden palettes, no z-index", () => {
    expect(popupCss.length).toBeGreaterThan(100);
    expect(rules.length).toBeGreaterThan(0);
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
    expect(css).not.toContain("z-index");
  });

  it("lens text rules declare only font or ink-muted", () => {
    const body = (sel: string) =>
      rules.find((r) => r.selector === sel)!.body.replace(/\s+/g, " ").trim();
    expect(body(".map-popup__mono")).toBe(
      "font-family: var(--font-mono); font-variant-numeric: tabular-nums;",
    );
    expect(body(".map-popup__muted")).toBe("color: var(--color-ink-muted);");
  });

  it("selectors beat leaflet.css specificity", () => {
    const heading = rules.find((r) => r.selector.includes("map-popup__heading"));
    const note = rules.find((r) => r.selector.includes("map-popup__note"));
    expect(heading!.selector).toContain("p.map-popup__heading");
    expect(note!.selector).toContain("p.map-popup__note");
    expect(
      rules.some((r) => r.selector === ".map-popup .map-popup__entry a.map-popup__link"),
    ).toBe(true);
  });
});

describe("MapPopup carries the session key (D-403)", () => {
  it("appends k last, URL-encoded", () => {
    const c = show([ap(1)], "security", true, "a b&c");
    const href = hrefOf(c.querySelector("a.map-popup__link")!);
    expect(href).toBe(
      "/app/sessions/7/networks?" +
        new URLSearchParams({ q: mapBssid(1), hide_self: "true", k: "a b&c" }).toString(),
    );
    expect(Array.from(new URLSearchParams(href.split("?")[1]).keys()).pop()).toBe("k");
  });

  it("with a null key the link is unchanged", () => {
    const c = show([ap(1)]);
    expect(hrefOf(c.querySelector("a.map-popup__link")!)).toBe(
      "/app/sessions/7/networks?" + new URLSearchParams({ q: mapBssid(1) }).toString(),
    );
  });
});

describe("MapPopup extension points (D-469)", () => {
  it("renderEntryExtra renders after each entry's facts list", () => {
    const { container } = render(
      <MemoryRouter>
        <MapPopup
          sessionId={7}
          sessionKey={null}
          aps={[ap(2), ap(3)]}
          lens="security"
          hideSelf={false}
          collectorKind="airodump"
          renderEntryExtra={(_a, i) => <p data-testid={"x" + i} />}
        />
      </MemoryRouter>,
    );
    const entries = Array.from(container.querySelectorAll("li.map-popup__entry"));
    expect(entries.length).toBe(2);
    entries.forEach((e, i) => {
      const extra = e.querySelector(`[data-testid="x${i}"]`)!;
      expect(extra).not.toBeNull();
      expect(e.querySelector("dl")!.nextElementSibling).toBe(extra);
    });
  });

  it("renderEntryLink replaces the default link and needs no session identity", () => {
    const { container } = render(
      <MemoryRouter>
        <MapPopup
          aps={[ap(1)]}
          lens="security"
          collectorKind={null}
          renderEntryLink={(_a, i, stacked, n) => (
            <a href="/custom" data-args={`${i}|${stacked}|${n}`}>
              custom
            </a>
          )}
        />
      </MemoryRouter>,
    );
    expect(container.textContent).not.toContain("View in network table");
    const links = container.querySelectorAll("a");
    expect(links.length).toBe(1);
    expect(links[0]!.textContent).toBe("custom");
    expect(links[0]!.getAttribute("data-args")).toBe("0|false|1");
  });
});

describe("MapPopup collector family (NAT-01; operator decision 2026-10-17)", () => {
  const note = (c: HTMLElement) => c.querySelector(".map-popup__note")!.textContent;
  const AIRODUMP = "All were placed at this same position from the GPS track.";
  const KISMET = "All were placed at this same position from Kismet's own GPS fix.";
  const MIXED = "All were placed at this same position from the GPS track or Kismet's own GPS fixes.";
  const pair = [nativeApFeature(901, 200), nativeApFeature(902, 200)];

  it("an airodump stack keeps today's note; null reads the same", () => {
    expect(note(show(pair, "security", false, null, "airodump"))).toBe(AIRODUMP);
    cleanup();
    expect(note(show(pair, "security", false, null, null))).toBe(AIRODUMP);
  });

  it("a Kismet stack says Kismet's own GPS fix", () => {
    expect(note(show(pair, "security", false, null, "kismet"))).toBe(KISMET);
  });

  it("per-feature families: one shared family takes its note, both take the mixed one", () => {
    const [a, b] = pair;
    const kismetOnly = () => "kismet" as const;
    expect(note(show(pair, "security", false, null, kismetOnly))).toBe(KISMET);
    cleanup();
    const byFirst = (f: MapApFeature) => (f === a ? "kismet" : "airodump") as "kismet" | "airodump";
    expect(note(show([a!, b!], "security", false, null, byFirst))).toBe(MIXED);
    cleanup();
    expect(note(show(pair, "security", false, null, () => "airodump" as const))).toBe(AIRODUMP);
  });

  it("the tier line receives the family", () => {
    const unplaced = mapApOf({ bssid: mapBssid(61), est_method: null, err_m: null }, mapPosition(1));
    expect(show([unplaced], "security", false, null, "kismet").textContent).toContain(
      KISMET_NOT_LOCATED_REASON,
    );
    cleanup();
    expect(
      show([unplaced], "security", false, null, (_f) => "kismet").textContent,
    ).toContain(KISMET_NOT_LOCATED_REASON);
    cleanup();
    expect(show([unplaced], "security", false, null, "airodump").textContent).not.toContain(
      KISMET_NOT_LOCATED_REASON,
    );
  });
});

describe("MapPopup PMF and Mobile facts (Phase 25, NAT-03, NAT-04, PAR-02)", () => {
  const MOBILE_YES_3200 =
    "Yes: heard across 3.2 km of this drive, so its native position is one strongest-signal point on a moving device.";
  const kismetAp = (i: number, overrides: Partial<MapApFeature["properties"]> = {}): MapApFeature =>
    mapApOf(
      {
        bssid: mapBssid(i),
        est_method: "native_peak",
        pmf: { state: "value", value: "capable", reason: null },
        mobile: { state: "value", value: true, reason: null },
        span_m: { state: "value", value: 3200, reason: null },
        ...overrides,
      },
      mapPosition(300 + i),
    );
  const ddAfter = (c: Element, term: string): HTMLElement => {
    const dt = Array.from(c.querySelectorAll("dt")).find((d) => d.textContent === term)!;
    return dt.nextElementSibling as HTMLElement;
  };

  it("orders the terms Vendor, Location tier, PMF, Mobile", () => {
    const c = show([kismetAp(1)], "vendor", false, null, "kismet");
    expect(dtsOf(c)).toEqual(["Vendor", "Location tier", "PMF", "Mobile"]);
  });

  it("Kismet capable and mobile Yes at 3.2 km", () => {
    const c = show([kismetAp(1)], "vendor", false, null, "kismet");
    expect(ddAfter(c, "PMF").textContent).toBe("Capable, not required");
    expect(ddAfter(c, "Mobile").textContent).toBe(MOBILE_YES_3200);
  });

  it("Kismet mobile No at 174 m", () => {
    const c = show(
      [
        kismetAp(2, {
          mobile: { state: "value", value: false, reason: null },
          span_m: { state: "value", value: 174, reason: null },
        }),
      ],
      "vendor",
      false,
      null,
      "kismet",
    );
    expect(ddAfter(c, "Mobile").textContent).toBe("No (heard across 174 m)");
  });

  it("airodump: PMF unknown with its visible cause, Mobile n/a", () => {
    const c = show([mapApOf({ bssid: mapBssid(3) }, mapPosition(1))], "vendor");
    const pmf = ddAfter(c, "PMF");
    expect(pmf.querySelector('[role="img"]')).not.toBeNull();
    expect(pmf.textContent).toContain("beacons not parsed");
    const mobile = ddAfter(c, "Mobile");
    expect(mobile.textContent).toBe("n/a (not captured by airodump)");
    expect(mobile.querySelector("[data-not-captured]")).not.toBeNull();
  });

  it("Mobile unknown shows a dash and a cause, never Yes or No", () => {
    const c = show(
      [
        kismetAp(4, {
          mobile: { state: "unknown", value: null, reason: "no_location" },
          span_m: { state: "unknown", value: null, reason: "no_location" },
        }),
      ],
      "vendor",
      false,
      null,
      "kismet",
    );
    const mobile = ddAfter(c, "Mobile");
    expect(mobile.querySelector('[role="img"]')).not.toBeNull();
    expect(mobile.textContent).toContain("no location recorded");
    expect(mobile.textContent).not.toMatch(/Yes|No \(/);
  });

  it("a stacked popup renders each entry's own values", () => {
    const here = mapPosition(310);
    const air = mapApOf({ bssid: mapBssid(5) }, here);
    const kis = { ...kismetAp(6), geometry: { type: "Point" as const, coordinates: here } };
    const c = show([air, kis], "vendor", false, null, (f) => (f === kis ? "kismet" : "airodump"));
    const entries = Array.from(c.querySelectorAll("li.map-popup__entry"));
    expect(entries.length).toBe(2);
    expect(ddAfter(entries[0]!, "Mobile").textContent).toBe("n/a (not captured by airodump)");
    expect(ddAfter(entries[1]!, "Mobile").textContent).toBe(MOBILE_YES_3200);
    expect(ddAfter(entries[1]!, "PMF").textContent).toBe("Capable, not required");
  });

  it("features without the Phase 25 properties (comparison map) omit both facts", () => {
    const bare = mapApOf({ bssid: mapBssid(7) }, mapPosition(1));
    delete bare.properties.pmf;
    delete bare.properties.mobile;
    delete bare.properties.span_m;
    const c = show([bare], "vendor");
    expect(dtsOf(c)).toEqual(["Vendor", "Location tier"]);
  });

  it("a Mobile value without a served span states the word only", () => {
    const c = show([kismetAp(8, { span_m: { state: "unknown", value: null, reason: "no_location" } })], "vendor", false, null, "kismet");
    expect(ddAfter(c, "Mobile").textContent).toBe("Yes");
  });
});

/*
 * D-753 / S3-D01. jsdom does no layout, so the 11 px overrun cannot be read here; the rendered
 * measurement on the built bundle is in the 29-24 SUMMARY. These rows pin the resolved cascade:
 * inside the popup facts the shared .network-cell nowrap floor is overridden so the sentence
 * wraps; outside the popup the cell keeps its floor.
 */
describe("MapPopup Mobile sentence wraps (D-753, resolved cascade)", () => {
  const sheets: HTMLStyleElement[] = [];
  afterEach(() => {
    for (const el of sheets.splice(0)) el.remove();
  });
  const load = () => {
    for (const css of [networkTableCss, popupCss]) {
      const el = document.createElement("style");
      el.textContent = css;
      document.head.appendChild(el);
      sheets.push(el);
    }
  };

  it("the not-captured value inside .map-popup__facts dd wraps, with no ellipsis", () => {
    load();
    const c = show([ap(1)], "security", true, null, "airodump");
    document.body.appendChild(c);
    const span = c.querySelector(".map-popup__facts dd .network-cell--not-captured")!;
    expect(span).not.toBeNull();
    const cs = getComputedStyle(span);
    expect(cs.whiteSpace).toBe("normal");
    expect(cs.textOverflow).not.toBe("ellipsis");
  });

  it("a not-captured cell outside the popup keeps white-space nowrap (planted control)", () => {
    load();
    const lone = document.createElement("span");
    lone.className = "network-cell network-cell--not-captured";
    document.body.appendChild(lone);
    expect(getComputedStyle(lone).whiteSpace).toBe("nowrap");
    lone.remove();
  });
});
