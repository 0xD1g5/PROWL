/**
 * RouteMapCanvas (08-07): the Leaflet lifecycle, layers in paint order, one marker per AP,
 * fit once per session, and the stack popup through a React portal.
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { circleMarker, map as leafletMap, Map as LeafletMapClass, Marker, Popup, type LatLngBounds, type Circle, type Map as LeafletMap } from "leaflet";
import { MarkerCluster, MarkerClusterGroup } from "leaflet.markercluster";

import type { SessionMap } from "../api/types.ts";
import { count } from "../format/count.ts";
import { MAP_ARIA_LABEL, MAP_DESCRIPTION } from "../format/map.ts";
import { stubContainerSize } from "../test/leafletSize.ts";
import {
  MAP_PLANTED_SSID,
  MAP_PLANTED_VENDOR,
  mapBssid,
  MAP_CLUSTER_CASES,
  mapClusterDiverse,
  mapClusterXl,
  mapLensDiverse,
  mapRefShaped,
  mapSample,
  mapTrackOf,
  mapTrackOnly,
  sessionMapOf,
} from "../test/fixtures.ts";
import { readMap, withoutSelf } from "./features.ts";
import { readCompareMap } from "./compareFeatures.ts";
import compareFeaturesSource from "./compareFeatures.ts?raw";
import statusBadgeSource from "./statusBadge.ts?raw";
import routeMapCss from "../routes/RouteMap.css?raw";
import { compareMapSample, mapApOf, mapPosition } from "../test/fixtures.ts";
import type { CompareMap, CompareStatus } from "../api/types.ts";
import { vendorRanking, type Lens, type VendorRanking } from "./lens.ts";
import { CLUSTER_OFF_ZOOM } from "./cluster.ts";
import { FIT_MAX_ZOOM, POPUP_CONTENT_W } from "./markerStyle.ts";
import { RouteMapCanvas } from "./RouteMapCanvas.tsx";
import canvasSource from "./RouteMapCanvas.tsx?raw";
import type { TileHealth } from "./tiles.ts";

// Invented outlier-line origin for the position-check fixtures.
const OUT_LAT = 38.25;
const OUT_LON = -98.5;

let restoreSize: () => void;
beforeEach(() => {
  restoreSize = stubContainerSize(1024, 700);
  vi.stubEnv("VITE_CARTO_API_KEY", "");
});
afterEach(() => {
  restoreSize();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function LocationProbe() {
  const location = useLocation();
  return <p data-testid="location">{location.pathname + location.search}</p>;
}

interface Handle {
  captured: LeafletMap | null;
}

function tree(
  payload: SessionMap,
  opts: {
    sessionId?: number;
    legendExpanded?: boolean;
    handle: Handle;
    model?: ReturnType<typeof readMap>;
    tileKey?: string | null;
    onTileHealth?: (h: TileHealth) => void;
    lens?: Lens;
    ranking?: VendorRanking;
    outlierLines?: boolean;
  },
) {
  const model = opts.model ?? readMap(payload);
  return (
    <MemoryRouter basename="/app" initialEntries={["/app/sessions/7/map"]}>
      <Routes>
        <Route
          path="/sessions/:id/map"
          element={
            <RouteMapCanvas
              sessionId={opts.sessionId ?? 7}
              sessionKey={null}
              model={model}
              lens={opts.lens ?? "security"}
              hideSelf={false}
              collectorKind="airodump"
              outlierLines={opts.outlierLines ?? false}
              ranking={opts.ranking ?? vendorRanking(model.aps)}
              legendExpanded={opts.legendExpanded ?? true}
              tileKey={opts.tileKey ?? null}
              onTileHealth={opts.onTileHealth ?? (() => undefined)}
              onMapReady={(m) => {
                opts.handle.captured = m;
              }}
            />
          }
        />
        <Route path="*" element={null} />
      </Routes>
      <LocationProbe />
    </MemoryRouter>
  );
}

function mount(
  payload: SessionMap,
  opts: {
    sessionId?: number;
    legendExpanded?: boolean;
    tileKey?: string | null;
    onTileHealth?: (h: TileHealth) => void;
    lens?: Lens;
    ranking?: VendorRanking;
    model?: ReturnType<typeof readMap>;
    outlierLines?: boolean;
  } = {},
) {
  const handle: Handle = { captured: null };
  const utils = render(tree(payload, { ...opts, handle }));
  return { handle, ...utils };
}

const q = (c: ParentNode, sel: string) => Array.from(c.querySelectorAll(sel));

/**
 * Phase 10: clustering is off at CLUSTER_OFF_ZOOM (18) and above. Call this
 * before marker-level assertions, never before a fit assertion, and never
 * between node-identity snapshots (crossing the cut-off creates new nodes).
 */
function unclustered(h: Handle): void {
  act(() => {
    h.captured!.setZoom(CLUSTER_OFF_ZOOM, { animate: false });
  });
  expect(h.captured!.getZoom()).toBeGreaterThanOrEqual(CLUSTER_OFF_ZOOM);
}

describe("leaflet and size helper", () => {
  it("named imports resolve under vitest", () => {
    expect(typeof leafletMap).toBe("function");
    expect(typeof circleMarker).toBe("function");
  });

  it("stubContainerSize stubs and restores", () => {
    restoreSize(); // drop the suite-wide stub so the helper is measured alone
    const r = stubContainerSize(1024, 700);
    const a = document.createElement("div");
    expect([a.clientWidth, a.clientHeight]).toEqual([1024, 700]);
    r();
    const b = document.createElement("div");
    expect([b.clientWidth, b.clientHeight]).toEqual([0, 0]);
  });
});

describe("host and lifecycle", () => {
  it("is an accessible leaflet container with zoom and attribution controls", () => {
    const { container, handle } = mount(mapSample());
    const host = container.querySelector('[data-testid="route-map-canvas"]')!;
    expect(host.classList.contains("leaflet-container")).toBe(true);
    expect(host.getAttribute("role")).toBe("region");
    expect(host.getAttribute("aria-label")).toBe(MAP_ARIA_LABEL);
    expect(host.getAttribute("tabindex")).toBe("0");
    const described = document.getElementById(host.getAttribute("aria-describedby")!);
    expect(described?.textContent).toBe(MAP_DESCRIPTION);
    expect(container.querySelector(".leaflet-control-zoom-in")).not.toBeNull();
    const attr = container.querySelector(".leaflet-control-attribution");
    expect(attr).not.toBeNull();
    expect(attr!.textContent).not.toContain("Leaflet");
    // Phase 10: the plugin's cluster marks are icon markers below zoom 18, so the
    // "no icon marker" claim is made where clustering is off.
    unclustered(handle);
    expect(container.querySelector(".leaflet-marker-icon")).toBeNull();
    expect(document.querySelector(".leaflet-tooltip")).toBeNull();
  });

  it("removes the map exactly once on unmount", () => {
    const handle: Handle = { captured: null };
    const unmountModel = readMap(mapSample());
    let spy: ReturnType<typeof vi.spyOn> | null = null;
    const { unmount } = render(
      <MemoryRouter>
        <RouteMapCanvas
          sessionId={7}
          sessionKey={null}
          model={unmountModel}
          lens="security"
          hideSelf={false}
          collectorKind="airodump"
          outlierLines={false}
          ranking={vendorRanking(unmountModel.aps)}
          legendExpanded={true}
          tileKey={null}
          onTileHealth={vi.fn()}
          onMapReady={(m) => {
            handle.captured = m;
            spy = vi.spyOn(m, "remove");
          }}
        />
      </MemoryRouter>,
    );
    unmount();
    expect(spy).not.toBeNull();
    expect(spy!).toHaveBeenCalledTimes(1);
  });
});

describe("layers", () => {
  // Phase 10: marker-level tests run at zoom 18+ where clustering is off, so
  // failures after clustering lands are attributable to the feature alone.
  it("first mount: every marker already carries data-stack-index", () => {
    const { container, handle } = mount(mapSample());
    unclustered(handle);
    const markers = q(container, "path.ap-marker");
    expect(markers.length).toBe(readMap(mapSample()).aps.length);
    for (const m of markers) expect(m.hasAttribute("data-stack-index")).toBe(true);
  });

  it("mapSample draws 9 markers by tier, 2 circles and one 3-ring track", () => {
    const { container, handle } = mount(mapSample());
    const fitZoom = handle.captured!.getZoom();
    unclustered(handle);
    expect(q(container, "path.ap-marker").length).toBe(9);
    expect(q(container, "path.ap-marker--measured").length).toBe(4);
    expect(q(container, "path.ap-marker--interpolated").length).toBe(3);
    expect(q(container, "path.ap-marker--other").length).toBe(2);
    for (const m of q(container, "path.ap-marker")) {
      expect(m.classList.contains("leaflet-interactive")).toBe(true);
    }
    expect(q(container, 'path.ap-marker[data-stack-index="1"]').length).toBe(3);
    expect(q(container, "path.ap-radius").length).toBe(2);
    // The track is clipped to the viewport at zoom 18; its ring count is a fit-zoom fact.
    act(() => {
      handle.captured!.setZoom(fitZoom, { animate: false });
    });
    const track = q(container, "path.map-track");
    expect(track.length).toBe(1);
    expect((track[0]!.getAttribute("d")!.match(/M/g) ?? []).length).toBe(3);
  });

  it("native markers draw as the solid dot in the measured pass (tierGroup 0), no circle", () => {
    const aps = [
      mapApOf({ bssid: mapBssid(1), est_method: "strongest_interp", err_m: 20 }, mapPosition(300)),
      mapApOf({ bssid: mapBssid(2), est_method: "future_method" }, mapPosition(301)),
      mapApOf({ bssid: mapBssid(3), est_method: "native_peak", err_m: 42 }, mapPosition(302)),
      mapApOf({ bssid: mapBssid(4) }, mapPosition(303)),
    ];
    const { container, handle } = mount(sessionMapOf({ aps, track: mapTrackOf(null), unlocated_sightings: 0, unpositioned_aps: 0, ambiguous_aps: 0 }));
    unclustered(handle);
    expect(q(container, "path.ap-marker--native").length).toBe(1);
    expect(q(container, "path.ap-radius").length).toBe(1);
    const order = q(container, "path.ap-marker").map((el) =>
      el.classList.contains("ap-marker--native") || el.classList.contains("ap-marker--measured") ? 0 : 1,
    );
    expect(order).toEqual([0, 0, 1, 1]);
  });

  it("mapRefShaped draws 3,426 markers, 6 circles, 8 rings", () => {
    const { container, handle } = mount(mapRefShaped());
    const fitZoom = handle.captured!.getZoom();
    unclustered(handle);
    expect(q(container, "path.ap-marker").length).toBe(3426);
    expect(q(container, "path.ap-marker--measured").length).toBe(3373);
    expect(q(container, "path.ap-marker--interpolated").length).toBe(53);
    expect(q(container, "path.ap-marker--other").length).toBe(0);
    expect(q(container, "path.ap-radius").length).toBe(6);
    // The track is clipped to the viewport at zoom 18; its ring count is a fit-zoom fact.
    act(() => {
      handle.captured!.setZoom(fitZoom, { animate: false });
    });
    const track = q(container, "path.map-track");
    expect(track.length).toBe(1);
    expect((track[0]!.getAttribute("d")!.match(/M/g) ?? []).length).toBe(8);
  });

  it("circles use the served radius verbatim and nothing but markers is interactive", () => {
    const { container, handle } = mount(mapSample());
    unclustered(handle);
    const radii: number[] = [];
    handle.captured!.eachLayer((l) => {
      const c = l as Circle;
      if (c.options?.className === "ap-radius") radii.push(c.getRadius());
    });
    const sorted = [...radii].sort((a, b) => a - b);
    expect(sorted).toEqual([466.5, 812.3]);
    expect(sorted[0]).toBe(466.5);
    expect(sorted[1]).toBe(812.3);
    for (const p of q(container, "path.ap-radius, path.map-track")) {
      expect(p.classList.contains("leaflet-interactive")).toBe(false);
    }
  });

  it("paints circles, then track, then dots, then rings", () => {
    const { container, handle } = mount(mapSample());
    unclustered(handle);
    const all = q(container, "svg path");
    const idx = (el: Element) => all.indexOf(el);
    const radius = q(container, "path.ap-radius").map(idx);
    const track = idx(q(container, "path.map-track")[0]!);
    const dots = q(container, "path.ap-marker--measured").map(idx);
    const rings = q(container, "path.ap-marker--interpolated, path.ap-marker--other").map(idx);
    expect(Math.max(...radius)).toBeLessThan(track);
    expect(track).toBeLessThan(Math.min(...dots));
    expect(Math.max(...dots)).toBeLessThan(Math.min(...rings));
  });

  it("draws AP1 at [lat, lng], not [lng, lat]", () => {
    const payload = mapSample();
    const { handle } = mount(payload);
    unclustered(handle);
    const ap1 = payload.features[0]!;
    const [lon, lat] = (ap1.geometry as { coordinates: [number, number] }).coordinates;
    let found = false;
    handle.captured!.eachLayer((l) => {
      const ll = (l as { getLatLng?: () => { lat: number; lng: number } }).getLatLng?.();
      const cls = (l as { options?: { className?: string } }).options?.className ?? "";
      if (ll && cls.includes("ap-marker--measured") && ll.lat === lat && ll.lng === lon) found = true;
    });
    expect(found).toBe(true);
  });
});

describe("fit once per session", () => {
  it("fits at mount, not on a refetch, but refits for a new session id", () => {
    const payload = mapSample();
    const handle: Handle = { captured: null };
    const { rerender } = render(tree(payload, { handle }));
    const m = handle.captured!;
    const z0 = m.getZoom();
    expect(Number.isFinite(z0)).toBe(true);
    expect(z0).toBeGreaterThanOrEqual(1);
    expect(z0).toBeLessThanOrEqual(FIT_MAX_ZOOM);
    const track = readMap(payload).track!;
    for (const ring of track.segments) {
      for (const v of ring) expect(m.getBounds().contains(v)).toBe(true);
    }
    act(() => {
      m.setZoom(z0 + 1, { animate: false });
    });
    rerender(tree(payload, { handle, model: readMap(mapSample()) }));
    expect(m.getZoom()).toBe(z0 + 1);
    rerender(tree(payload, { handle, sessionId: 8, model: readMap(mapSample()) }));
    expect(m.getZoom()).toBe(z0);
  });

  it("without a track the fit contains every AP", () => {
    const aps = mapSample().features.filter((f) => f.properties.kind === "ap");
    const payload = sessionMapOf({
      aps: aps as never,
      track: mapTrackOf(null),
      unlocated_sightings: 0,
      unpositioned_aps: 0,
      ambiguous_aps: 0,
    });
    const { handle, container } = mount(payload);
    for (const st of readMap(payload).stacks) {
      expect(handle.captured!.getBounds().contains(st.latLng)).toBe(true);
    }
    expect(q(container, "path.map-track").length).toBe(0);
  });

  it("track only: no markers, one track path", () => {
    const { container } = mount(mapTrackOnly());
    expect(q(container, "path.ap-marker").length).toBe(0);
    expect(q(container, "path.map-track").length).toBe(1);
  });
});

function strip(src: string): string {
  return src.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
}
const FORBIDDEN: RegExp[] = [
  /Math\.round\(/,
  /Math\.ceil\(/,
  /Math\.floor\(/,
  /toFixed\(/,
  /bindPopup\(/,
  /bindTooltip\(/,
  /geoJSON\(/,
  /(?<!circle)[mM]arker\(/,
  /setStyle\(/,
];

describe("source census", () => {
  it("has no rounding, string popups, tooltips, geojson or icon markers", () => {
    const code = strip(canvasSource);
    expect(code.length).toBeGreaterThan(500);
    for (const re of FORBIDDEN) expect(re.test(code), String(re)).toBe(false);
  });

  it("the colour is CSS-only: no inline --lens-c and no style.setProperty", () => {
    const code = strip(canvasSource);
    expect(code.includes("--lens-c")).toBe(false);
    expect(code.includes("style.setProperty(")).toBe(false);
  });

  it("positive control: planted strings are flagged", () => {
    const planted = strip(
      "const a = Math.ceil(1); x.bindPopup('a'); y.bindTooltip('b'); geoJSON(z); marker(p); toFixed(2); Math.round(1); Math.floor(2); x.setStyle({});",
    );
    for (const re of FORBIDDEN) expect(re.test(planted), String(re)).toBe(true);
    expect(/(?<!circle)[mM]arker\(/.test("circleMarker(p)")).toBe(false);
    expect(/(?<!circle)[mM]arker\(/.test("new MarkerClusterGroup(")).toBe(false);
  });
});

function openStack(container: ParentNode, index: number): void {
  const path = container.querySelector(`path.ap-marker[data-stack-index="${index}"]`)!;
  act(() => {
    path.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
  });
}

function popupOf(m: LeafletMap): Popup {
  let found: Popup | null = null;
  m.eachLayer((l) => {
    if (l instanceof Popup) found = l;
  });
  return found!;
}

describe("stack popup", () => {
  it("a singleton opens one popup with one entry and no heading", () => {
    const { container, handle } = mount(mapSample());
    unclustered(handle);
    openStack(container, 0);
    expect(document.querySelectorAll(".leaflet-popup").length).toBe(1);
    const content = document.querySelector(".leaflet-popup-content")!;
    expect(content.querySelectorAll(".map-popup__entry").length).toBe(1);
    expect(content.textContent).toContain("Cafe Guest");
    expect(content.querySelector(".map-popup__heading")).toBeNull();
  });

  it("a stack lists every network at the coordinate", () => {
    const { container, handle } = mount(mapSample());
    unclustered(handle);
    openStack(container, 1);
    expect(document.querySelectorAll(".leaflet-popup").length).toBe(1);
    const content = document.querySelector(".leaflet-popup-content")!;
    expect(content.querySelector(".map-popup__heading")!.textContent).toBe(
      "3 networks at this position",
    );
    expect(content.querySelectorAll(".map-popup__entry").length).toBe(3);
  });

  it("the planted SSID and vendor are text, never markup", () => {
    const { container, handle } = mount(mapSample());
    unclustered(handle);
    openStack(container, 1);
    const pop = document.querySelector(".leaflet-popup")!;
    expect(pop.textContent).toContain(MAP_PLANTED_SSID);
    expect(pop.textContent).toContain(MAP_PLANTED_VENDOR);
    expect(pop.querySelector("img, b, script")).toBeNull();
    expect((window as unknown as { __pwned?: number }).__pwned).toBeUndefined();
    expect(pop.querySelector("span")).not.toBeNull();
  });

  it("interpolated stacks show the ceiled radius", () => {
    const { container, handle } = mount(mapSample());
    unclustered(handle);
    openStack(container, 2);
    expect(document.querySelector(".leaflet-popup-content")!.textContent).toContain(
      "interpolated \u00b1467m",
    );
    openStack(container, 3);
    const content = document.querySelector(".leaflet-popup-content")!;
    expect(content.querySelectorAll(".map-popup__entry").length).toBe(2);
    expect(content.textContent!.match(/interpolated \u00b1813m/g)!.length).toBe(2);
  });

  it("closing unmounts the portal", () => {
    const { container, handle } = mount(mapSample());
    unclustered(handle);
    openStack(container, 0);
    expect(document.querySelector(".map-popup")).not.toBeNull();
    // Leaflet detaches the node on close, so the document query alone cannot see the portal;
    // read the node itself.
    const node = popupOf(handle.captured!).getContent() as HTMLElement;
    expect(node.querySelector(".map-popup")).not.toBeNull();
    act(() => {
      fireEvent.click(document.querySelector(".leaflet-popup-close-button")!);
    });
    expect(document.querySelector(".map-popup")).toBeNull();
    expect(node.querySelector(".map-popup")).toBeNull();
  });

  it("the link navigates client-side to the table filtered by BSSID", () => {
    const { container, getByTestId, handle } = mount(mapSample());
    unclustered(handle);
    openStack(container, 0);
    fireEvent.click(document.querySelector(".map-popup__link")!);
    expect(getByTestId("location").textContent).toBe(
      "/sessions/7/networks?" + new URLSearchParams({ q: mapBssid(1) }).toString(),
    );
  });

  it("popup options", () => {
    const { container, handle } = mount(mapSample());
    unclustered(handle);
    openStack(container, 0);
    const p = popupOf(handle.captured!);
    expect(p.options.minWidth).toBe(POPUP_CONTENT_W);
    expect(p.options.maxWidth).toBe(POPUP_CONTENT_W);
    expect(p.options.closeButton).toBe(true);
    expect(p.options.autoPan).toBe(true);
  });

  it("auto-pan clears an expanded legend only on a wide viewport", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query === "(min-width: 640px)",
      media: query,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    const handle: Handle = { captured: null };
    const { container, rerender } = render(tree(mapSample(), { handle, legendExpanded: true }));
    unclustered(handle);
    openStack(container, 0);
    let p = popupOf(handle.captured!);
    expect(p.options.autoPanPaddingTopLeft).toEqual([16, 16]);
    expect(p.options.autoPanPaddingBottomRight).toEqual([304, 16]);
    rerender(tree(mapSample(), { handle, legendExpanded: false, model: readMap(mapSample()) }));
    openStack(container, 0);
    p = popupOf(handle.captured!);
    expect(p.options.autoPanPaddingTopLeft).toEqual([16, 16]);
    expect(p.options.autoPanPaddingBottomRight).toEqual([16, 16]);
  });

  it("matchMedia that does not match gives the plain inset", () => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: false,
      media: query,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    const { container, handle } = mount(mapSample(), { legendExpanded: true });
    unclustered(handle);
    openStack(container, 0);
    expect(popupOf(handle.captured!).options.autoPanPaddingBottomRight).toEqual([16, 16]);
  });

  describe("initial fit padding", () => {
    const stubWide = (wide: boolean) =>
      vi.stubGlobal("matchMedia", (query: string) => ({
        matches: wide && query === "(min-width: 640px)",
        media: query,
        addEventListener: () => undefined,
        removeEventListener: () => undefined,
      }));

    it("wide and expanded: pads the right by the legend clearance, no padding key", () => {
      stubWide(true);
      const spy = vi.spyOn(LeafletMapClass.prototype, "fitBounds");
      mount(mapSample(), { legendExpanded: true });
      expect(spy).toHaveBeenCalledTimes(1);
      const o = spy.mock.calls[0]![1]!;
      expect(o.paddingTopLeft).toEqual([24, 24]);
      expect(o.paddingBottomRight).toEqual([320, 24]);
      expect("padding" in o).toBe(false);
    });

    it("wide and collapsed: symmetric inset", () => {
      stubWide(true);
      const spy = vi.spyOn(LeafletMapClass.prototype, "fitBounds");
      mount(mapSample(), { legendExpanded: false });
      expect(spy.mock.calls[0]![1]!.paddingBottomRight).toEqual([24, 24]);
    });

    it("narrow and expanded: symmetric inset", () => {
      stubWide(false);
      const spy = vi.spyOn(LeafletMapClass.prototype, "fitBounds");
      mount(mapSample(), { legendExpanded: true });
      expect(spy.mock.calls[0]![1]!.paddingBottomRight).toEqual([24, 24]);
    });

    it("no matchMedia function: symmetric inset", () => {
      vi.stubGlobal("matchMedia", undefined);
      const spy = vi.spyOn(LeafletMapClass.prototype, "fitBounds");
      mount(mapSample(), { legendExpanded: true });
      expect(spy.mock.calls[0]![1]!.paddingBottomRight).toEqual([24, 24]);
    });

    it("toggling the legend does not refit", () => {
      stubWide(true);
      const spy = vi.spyOn(LeafletMapClass.prototype, "fitBounds");
      const handle: Handle = { captured: null };
      const { rerender } = render(tree(mapSample(), { handle, legendExpanded: true }));
      rerender(tree(mapSample(), { handle, legendExpanded: false, model: readMap(mapSample()) }));
      expect(spy).toHaveBeenCalledTimes(1);
    });
  });

  it("census: exactly one setContent, with an identifier argument", () => {
    const code = strip(canvasSource);
    expect((code.match(/\.setContent\(/g) ?? []).length).toBe(1);
    expect(/\.setContent\(\s*[A-Za-z_$]/.test(code)).toBe(true);
  });
});

describe("tile layer and health", () => {
  const tiles = (c: HTMLElement) => c.querySelectorAll(".leaflet-tile-pane .leaflet-layer");

  it("no key: no layer, no img, empty attribution, and offline reports nothing", () => {
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    const onTileHealth = vi.fn();
    const { container } = mount(mapSample(), { tileKey: null, onTileHealth });
    expect(tiles(container).length).toBe(0);
    expect(container.querySelectorAll("img").length).toBe(0);
    expect(container.querySelector(".leaflet-control-attribution")?.textContent).toBe("");
    expect(onTileHealth).not.toHaveBeenCalled();
  });

  it("keyed: one layer, substituted src, no-referrer, two attribution anchors", () => {
    const { container } = mount(mapSample(), { tileKey: "planted-test-key" });
    expect(tiles(container).length).toBe(1);
    const imgs = Array.from(container.querySelectorAll<HTMLImageElement>("img.leaflet-tile"));
    expect(imgs.length).toBeGreaterThan(0);
    for (const img of imgs) {
      const src = img.getAttribute("src") ?? "";
      expect(src.includes("key=planted-test-key")).toBe(true);
      expect(src.includes(".basemaps.cartocdn.com/light_all/")).toBe(true);
      expect(src.includes("{")).toBe(false);
      expect(img.referrerPolicy).toBe("no-referrer");
    }
    const attr = container.querySelector(".leaflet-control-attribution") as HTMLElement;
    const anchors = Array.from(attr.querySelectorAll("a")).map((a) => a.textContent);
    expect(anchors).toEqual(["OpenStreetMap", "CARTO"]);
    expect((attr.textContent ?? "").includes("Leaflet")).toBe(false);
  });

  it("a tile error event reports failed", () => {
    const onTileHealth = vi.fn();
    const { container } = mount(mapSample(), { tileKey: "planted-test-key", onTileHealth });
    const img = container.querySelector("img.leaflet-tile") as HTMLImageElement;
    act(() => {
      img.dispatchEvent(new Event("error"));
    });
    expect(onTileHealth).toHaveBeenCalledWith("failed");
  });

  it("offline at mount with a key reports failed", () => {
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    const onTileHealth = vi.fn();
    mount(mapSample(), { tileKey: "planted-test-key", onTileHealth });
    expect(onTileHealth).toHaveBeenCalledWith("failed");
  });
});

const SEC_RE = /^(wep|open|wpa|wpa2|wpa3|wpa3_transition|enterprise|unknown|none)$/;
const BAND_RE = /^(2\.4|5|6|unknown)$/;
const VENDOR_RE = /^(v[0-7]|other|rand|none)$/;
const SIGNAL_RE = /^(s[1-5]|none)$/;
const LENS_ATTRS = [
  "data-lens-security",
  "data-lens-band",
  "data-lens-vendor",
  "data-lens-signal",
] as const;

function lensTree(
  model: ReturnType<typeof readMap>,
  lens: Lens,
  handle: Handle,
  sessionId = 7,
) {
  return tree(mapLensDiverse(), { handle, model, lens, sessionId });
}

describe("lens attributes (D-228)", () => {
  it("every marker path carries four closed-vocabulary keys; nothing else does", () => {
    const { container, handle } = mount(mapLensDiverse());
    unclustered(handle);
    const markers = q(container, "path.ap-marker");
    expect(markers.length).toBe(47);
    for (const m of markers) {
      expect(m.getAttribute("data-lens-security")).toMatch(SEC_RE);
      expect(m.getAttribute("data-lens-band")).toMatch(BAND_RE);
      expect(m.getAttribute("data-lens-vendor")).toMatch(VENDOR_RE);
      expect(m.getAttribute("data-lens-signal")).toMatch(SIGNAL_RE);
    }
    const stack0 = q(container, 'path.ap-marker[data-stack-index="0"]').map((m) =>
      m.getAttribute("data-lens-security"),
    );
    expect(stack0.sort()).toEqual(
      ["wep", "open", "wpa", "wpa2", "wpa3", "wpa3_transition", "enterprise", "unknown", "none"].sort(),
    );
    for (const p of q(container, "path.ap-radius, path.map-track")) {
      for (const a of LENS_ATTRS) expect(p.hasAttribute(a), a).toBe(false);
    }
  });

  it("no attribute anywhere holds a vendor name, the proto vendor or the planted vendor", () => {
    const { container, handle } = mount(mapLensDiverse());
    unclustered(handle);
    for (const el of q(container, "*")) {
      for (const a of Array.from(el.attributes)) {
        expect(a.value.includes("Vendor A"), a.name).toBe(false);
        expect(a.value.includes("__proto__"), a.name).toBe(false);
        expect(a.value.includes(MAP_PLANTED_VENDOR), a.name).toBe(false);
      }
    }
    // positive control: the __proto__ vendor ranks third, so key v2 exists.
    expect(q(container, 'path.ap-marker[data-lens-vendor="v2"]').length).toBeGreaterThan(0);
  });
});

describe("a lens switch rebuilds nothing (D-227)", () => {
  it("keeps every node, class, attribute, radius, track, zoom and centre", () => {
    const model = readMap(mapLensDiverse());
    const handle: Handle = { captured: null };
    const { container, rerender } = render(lensTree(model, "security", handle));
    unclustered(handle);
    const m = handle.captured!;
    const markers = q(container, "path.ap-marker");
    expect(markers.length).toBe(47);
    markers.forEach((n, i) => ((n as unknown as { _x: number })._x = i));
    const snap = markers.map((n) => [
      n.getAttribute("class"),
      ...LENS_ATTRS.map((a) => n.getAttribute(a)),
    ]);
    const radii = q(container, "path.ap-radius");
    const radiusD = radii.map((r) => r.getAttribute("d"));
    const track = q(container, "path.map-track")[0]!;
    const zoom = m.getZoom();
    const centre = m.getCenter();
    for (const lens of ["band", "vendor", "signal", "security"] as Lens[]) {
      rerender(lensTree(model, lens, handle));
      const now = q(container, "path.ap-marker");
      expect(now.length).toBe(47);
      for (const n of now) expect(markers.includes(n)).toBe(true);
      markers.forEach((n, i) => {
        expect((n as unknown as { _x: number })._x).toBe(i);
        expect([n.getAttribute("class"), ...LENS_ATTRS.map((a) => n.getAttribute(a))]).toEqual(
          snap[i],
        );
      });
      const r2 = q(container, "path.ap-radius");
      expect(r2.length).toBe(radii.length);
      r2.forEach((r, i) => {
        expect(r).toBe(radii[i]);
        expect(r.getAttribute("d")).toBe(radiusD[i]);
      });
      expect(q(container, "path.map-track")[0]).toBe(track);
      expect(m.getZoom()).toBe(zoom);
      expect(m.getCenter()).toEqual(centre);
    }
  });

  it("an open popup stays open and its lens fact follows the lens", () => {
    const model = readMap(mapLensDiverse());
    const handle: Handle = { captured: null };
    const { container, rerender } = render(lensTree(model, "security", handle));
    unclustered(handle);
    openStack(container, 0);
    const first = () =>
      document.querySelector(".leaflet-popup-content .map-popup__entry dt")?.textContent;
    expect(first()).toBe("Security");
    const spy = vi.spyOn(Popup.prototype, "update");
    const expected: Array<[Lens, string]> = [
      ["band", "Band"],
      ["vendor", "Vendor"],
      ["signal", "Power"],
    ];
    for (const [lens, term] of expected) {
      spy.mockClear();
      rerender(lensTree(model, lens, handle));
      expect(document.querySelectorAll(".leaflet-popup").length).toBe(1);
      expect(document.querySelectorAll(".leaflet-popup-content .map-popup__entry").length).toBe(9);
      expect(first()).toBe(term);
      expect(spy.mock.calls.length).toBeGreaterThan(0);
    }
  });
});

const SEC_ORDER = ["wep", "open", "wpa", "wpa2", "wpa3", "wpa3_transition", "enterprise", "unknown", "none"];

/** Marker paths of one stack and kind, in svg document order. */
function stackPaths(container: ParentNode, index: number, rings: boolean): Element[] {
  const sel = rings
    ? "path.ap-marker--interpolated, path.ap-marker--other"
    : "path.ap-marker--measured";
  return q(container, "svg path")
    .filter((p) => p.matches(sel))
    .filter((p) => p.getAttribute("data-stack-index") === String(index));
}
const lastOf = (els: Element[]) => els[els.length - 1]!;

function assertPaintOrder(container: ParentNode): void {
  const all = q(container, "svg path");
  const idx = (el: Element) => all.indexOf(el);
  const radius = q(container, "path.ap-radius").map(idx);
  const track = idx(q(container, "path.map-track")[0]!);
  const dots = q(container, "path.ap-marker--measured").map(idx);
  const rings = q(container, "path.ap-marker--interpolated, path.ap-marker--other").map(idx);
  expect(Math.max(...radius)).toBeLessThan(track);
  expect(track).toBeLessThan(Math.min(...dots));
  expect(Math.max(...dots)).toBeLessThan(Math.min(...rings));
}

describe("draw order (D-230, D-232, R-09-1)", () => {
  it("Security: the most severe network is last in each stack and tier group", () => {
    const { container, handle } = mount(mapLensDiverse(), { lens: "security" });
    unclustered(handle);
    expect(lastOf(stackPaths(container, 0, false)).getAttribute("data-lens-security")).toBe("wep");
    expect(lastOf(stackPaths(container, 1, true)).getAttribute("data-lens-security")).toBe("wep");
    expect(lastOf(stackPaths(container, 2, false)).getAttribute("data-lens-security")).toBe("wpa2");
  });

  it("Signal: the strongest network is last", () => {
    const { container, handle } = mount(mapLensDiverse(), { lens: "signal" });
    unclustered(handle);
    expect(lastOf(stackPaths(container, 0, false)).getAttribute("data-lens-signal")).toBe("s5");
    const ring = lastOf(stackPaths(container, 1, true));
    expect(ring.getAttribute("data-lens-signal")).toBe("s5");
    expect(ring.getAttribute("data-lens-security")).toBe("wpa2");
    const dot = lastOf(stackPaths(container, 2, false));
    expect(dot.getAttribute("data-lens-signal")).toBe("s5");
    expect(dot.getAttribute("data-lens-security")).toBe("wpa3_transition");
  });

  it("Band and Vendor restore served order; Security -> Band -> Security is idempotent", () => {
    const model = readMap(mapLensDiverse());
    const handle: Handle = { captured: null };
    const { container, rerender } = render(lensTree(model, "band", handle));
    unclustered(handle);
    const order = () => q(container, "svg path").filter((p) => p.matches("path.ap-marker"));
    const L0 = order();
    const servedCheck = () => {
      for (const rings of [false, true]) {
        const seq = q(container, "svg path")
          .filter((p) =>
            p.matches(
              rings
                ? "path.ap-marker--interpolated, path.ap-marker--other"
                : "path.ap-marker--measured",
            ),
          )
          .map((p) => Number(p.getAttribute("data-stack-index")));
        for (let i = 1; i < seq.length; i += 1) expect(seq[i]!).toBeGreaterThanOrEqual(seq[i - 1]!);
      }
      expect(stackPaths(container, 0, false).map((p) => p.getAttribute("data-lens-security"))).toEqual(
        SEC_ORDER,
      );
    };
    servedCheck();
    assertPaintOrder(container);
    rerender(lensTree(model, "security", handle));
    const S1 = order();
    expect(S1.some((n, i) => n !== L0[i])).toBe(true);
    assertPaintOrder(container);
    rerender(lensTree(model, "band", handle));
    expect(order()).toEqual(L0);
    order().forEach((n, i) => expect(n).toBe(L0[i]));
    assertPaintOrder(container);
    rerender(lensTree(model, "vendor", handle));
    order().forEach((n, i) => expect(n).toBe(L0[i]));
    servedCheck();
    assertPaintOrder(container);
    rerender(lensTree(model, "security", handle));
    order().forEach((n, i) => expect(n).toBe(S1[i]));
    assertPaintOrder(container);
  });

  it("a hide-self rebuild closes the popup, never refits, and re-applies the order", () => {
    const model = readMap(mapLensDiverse());
    const handle: Handle = { captured: null };
    const { container, rerender } = render(lensTree(model, "security", handle));
    unclustered(handle);
    const m = handle.captured!;
    openStack(container, 0);
    expect(document.querySelectorAll(".leaflet-popup").length).toBe(1);
    const zoom = m.getZoom();
    const centre = m.getCenter();
    const hidden = readMap(withoutSelf(mapLensDiverse()));
    rerender(tree(mapLensDiverse(), { handle, model: hidden, lens: "security" }));
    expect(document.querySelectorAll(".leaflet-popup").length).toBe(0);
    expect(m.getZoom()).toBe(zoom);
    expect(m.getCenter()).toEqual(centre);
    expect(q(container, "path.ap-marker").length).toBe(43);
    expect(q(container, "path.ap-radius").length).toBe(1);
    expect(lastOf(stackPaths(container, 0, false)).getAttribute("data-lens-security")).toBe("wep");
    expect(lastOf(stackPaths(container, 2, false)).getAttribute("data-lens-security")).toBe("wpa2");
    assertPaintOrder(container);
  });
});

describe("fit is recorded only when it ran", () => {
  it("a session first drawn with nothing to fit fits once when markers appear", () => {
    const empty = sessionMapOf({
      aps: [],
      track: mapTrackOf(null),
      unlocated_sightings: 0,
      unpositioned_aps: 0,
      ambiguous_aps: 0,
    });
    const handle: Handle = { captured: null };
    const { container, rerender } = render(
      tree(empty, { handle, model: readMap(empty), lens: "security" }),
    );
    const m = handle.captured!;
    rerender(lensTree(readMap(mapLensDiverse()), "security", handle));
    expect(Number.isFinite(m.getZoom())).toBe(true);
    unclustered(handle);
    expect(q(container, "path.ap-marker").length).toBe(47);
    const zoom = m.getZoom();
    const centre = m.getCenter();
    rerender(tree(mapLensDiverse(), { handle, model: readMap(withoutSelf(mapLensDiverse())) }));
    expect(m.getZoom()).toBe(zoom);
    expect(m.getCenter()).toEqual(centre);
  });
});

function zoomTo(h: Handle, z: number): void {
  act(() => {
    h.captured!.setZoom(z, { animate: false });
  });
}

describe("clustering (D-238, D-245, D-249, R-10-3)", () => {
  it("the lens fixture is clustered at fit", () => {
    const { container } = mount(mapLensDiverse());
    expect(q(container, ".ap-cluster").length).toBeGreaterThan(0);
    expect(q(container, "path.ap-marker").filter((n) => n.isConnected).length).toBeLessThan(47);
  });

  it("zoom 17 still clusters; the cut-off unclusters every drawn network", () => {
    const { container, handle } = mount(mapClusterDiverse());
    zoomTo(handle, 17);
    expect(q(container, ".ap-cluster").length).toBeGreaterThan(0);
    unclustered(handle);
    expect(q(container, ".ap-cluster").length).toBe(0);
    const aps = readMap(mapClusterDiverse()).aps.length;
    expect(q(container, "path.ap-marker").filter((n) => n.isConnected).length).toBe(aps);
  });

  it("circles and the track are never clustered at any zoom", () => {
    const model = readMap(mapClusterDiverse());
    const { container, handle } = mount(mapClusterDiverse());
    for (const z of [14, 10, 18]) {
      zoomTo(handle, z);
      expect(q(container, "path.ap-radius").length, `zoom ${z}`).toBe(model.circles.length);
      expect(q(container, "path.map-track").length, `zoom ${z}`).toBe(1);
      for (const p of q(container, "path.ap-radius, path.map-track")) {
        expect(p.closest(".leaflet-marker-pane")).toBeNull();
      }
    }
  });

  it("every cluster icon is our node: no default div-icon class, one mark, a 44px box", () => {
    const { container, handle } = mount(mapClusterDiverse());
    zoomTo(handle, 14);
    const icons = q(container, ".ap-cluster-icon") as HTMLElement[];
    expect(icons.length).toBeGreaterThan(0);
    for (const icon of icons) {
      expect(icon.classList.contains("leaflet-div-icon")).toBe(false);
      expect(icon.querySelectorAll(".ap-cluster").length).toBe(1);
      expect(parseFloat(icon.style.width)).toBeGreaterThanOrEqual(44);
      expect(parseFloat(icon.style.height)).toBeGreaterThanOrEqual(44);
    }
  });

  it("1,380 networks make one xl mark", () => {
    const { container, handle } = mount(mapClusterXl());
    zoomTo(handle, 14);
    const icons = q(container, ".ap-cluster-icon") as HTMLElement[];
    expect(icons.length).toBe(1);
    expect(icons[0]!.style.width).toBe("60px");
    expect(icons[0]!.style.height).toBe("60px");
    const root = icons[0]!.querySelector(".ap-cluster")!;
    expect(root.getAttribute("data-cluster-size")).toBe("xl");
    expect(root.querySelector(".ap-cluster__count")!.textContent).toBe("1,380");
  });

  it("marks are not tab stops; plain Leaflet markers keep keyboard", () => {
    const { container, handle } = mount(mapClusterDiverse());
    zoomTo(handle, 14);
    const pane = container.querySelector(".leaflet-marker-pane")!;
    expect(pane.querySelectorAll(".ap-cluster-icon").length).toBeGreaterThan(0);
    for (const el of q(pane, "*")) {
      expect(el.hasAttribute("tabindex")).toBe(false);
      expect(el.hasAttribute("role")).toBe(false);
    }
    expect(Marker.prototype.options.keyboard).toBe(true);
  });

  it("the reorder survives a zoom through the cut-off (animationend wiring)", () => {
    const { container, handle } = mount(mapLensDiverse());
    zoomTo(handle, 17);
    unclustered(handle);
    const last = lastOf(stackPaths(container, 0, false));
    expect(last.getAttribute("data-lens-security")).toBe("wep");
  });
});

function markOf(container: ParentNode, n: number): Element {
  const hits = q(container, ".ap-cluster").filter(
    (m) => m.querySelector(".ap-cluster__count")?.textContent === count(n),
  );
  expect(hits.length, `one mark with count ${n}`).toBe(1);
  return hits[0]!;
}

describe("cluster summaries on the map (MAP-05, MAP-06)", () => {
  function atFourteen() {
    const utils = mount(mapClusterDiverse());
    zoomTo(utils.handle, 14);
    return utils.container;
  }

  it.each(Object.entries(MAP_CLUSTER_CASES))("case %s", (_name, c) => {
    const mark = markOf(atFourteen(), c.count);
    const e = c.expect;
    if (e.security !== undefined) expect(mark.getAttribute("data-lens-security")).toBe(e.security);
    if (e.band !== undefined) expect(mark.getAttribute("data-lens-band")).toBe(e.band);
    if (e.vendor !== undefined) expect(mark.getAttribute("data-lens-vendor")).toBe(e.vendor);
    if (e.signal !== undefined) expect(mark.getAttribute("data-lens-signal")).toBe(e.signal);
    if (e.estimated !== undefined) {
      expect(mark.getAttribute("data-cluster-tier")).toBe(e.estimated ? "estimated" : "measured");
    }
    const stripes = q(mark, ".ap-cluster__stripe").map((n) => n.getAttribute("data-lens-band"));
    if (e.bands !== undefined && e.band === "mixed") {
      expect(stripes).toEqual([...e.bands]);
    } else if (e.band !== undefined) {
      expect(q(mark, ".ap-cluster__stripes").length).toBe(0);
    }
  });

  it("a lone WEP among WPA2 is keyed wep with the cross badge (T-10-21)", () => {
    const mark = markOf(atFourteen(), MAP_CLUSTER_CASES.loneWep.count);
    expect(mark.getAttribute("data-lens-security")).toBe("wep");
    const badges = q(mark, ".ap-cluster__badge");
    expect(badges.length).toBe(1);
    expect(badges[0]!.textContent).toBe("\u2715");
  });

  it("open shows the exclamation badge; wpa3 beats enterprise; bands stripe in order", () => {
    const c = atFourteen();
    expect(markOf(c, MAP_CLUSTER_CASES.openMax.count).querySelector(".ap-cluster__badge")!.textContent).toBe("!");
    expect(markOf(c, MAP_CLUSTER_CASES.wpa3Enterprise.count).getAttribute("data-lens-security")).toBe("wpa3");
    const stripes = q(markOf(c, MAP_CLUSTER_CASES.bandsMixed.count), ".ap-cluster__stripe").map((n) =>
      n.getAttribute("data-lens-band"),
    );
    expect(stripes).toEqual(["2.4", "5", "unknown"]);
  });

  it("the strongest member sets the signal bin; vendors mixed; an unknown method is estimated", () => {
    const c = atFourteen();
    expect(markOf(c, MAP_CLUSTER_CASES.signalMax.count).getAttribute("data-lens-signal")).toBe("s5");
    expect(markOf(c, MAP_CLUSTER_CASES.vendorMixed.count).getAttribute("data-lens-vendor")).toBe("mixed");
    expect(markOf(c, MAP_CLUSTER_CASES.oneOther.count).getAttribute("data-cluster-tier")).toBe("estimated");
    expect(markOf(c, MAP_CLUSTER_CASES.oneInterpolated.count).getAttribute("data-cluster-tier")).toBe("estimated");
  });

  it("every mark carries four closed-vocabulary keys; no untrusted text reaches the map", () => {
    const c = atFourteen();
    const roots = q(c, ".leaflet-marker-pane .ap-cluster");
    expect(roots.length).toBeGreaterThan(0);
    for (const r of roots) {
      expect(r.getAttribute("data-lens-security")).toMatch(SEC_RE);
      expect(r.getAttribute("data-lens-band")).toMatch(/^(2\.4|5|6|unknown|mixed)$/);
      expect(r.getAttribute("data-lens-vendor")).toMatch(/^(v[0-7]|other|rand|none|mixed)$/);
      expect(r.getAttribute("data-lens-signal")).toMatch(SIGNAL_RE);
    }
    expect(roots.some((r) => r.getAttribute("data-lens-vendor") === "v0")).toBe(true);
    const banned = [MAP_PLANTED_VENDOR, MAP_PLANTED_SSID, "__proto__", "Vendor A", "Vendor B", "Vendor Z"];
    for (const el of q(c, "*")) {
      for (const a of Array.from(el.attributes)) {
        for (const b of banned) expect(a.value.includes(b), `${a.name} ${b}`).toBe(false);
      }
    }
    for (const r of roots) {
      for (const b of banned) expect((r.textContent ?? "").includes(b)).toBe(false);
    }
  });

  it("the Phase 9 vendor-name sweep also holds at a clustered zoom", () => {
    const { container, handle } = mount(mapLensDiverse());
    zoomTo(handle, 14);
    for (const el of q(container, "*")) {
      for (const a of Array.from(el.attributes)) {
        expect(a.value.includes("Vendor A"), a.name).toBe(false);
        expect(a.value.includes("__proto__"), a.name).toBe(false);
        expect(a.value.includes(MAP_PLANTED_VENDOR), a.name).toBe(false);
      }
    }
  });
});

describe("a lens switch rebuilds no mark (D-246)", () => {
  const LENSES: Lens[] = ["band", "vendor", "signal", "security"];

  function identityRun(payload: SessionMap, zoom: number | null): void {
    const model = readMap(payload);
    const handle: Handle = { captured: null };
    const { container, rerender } = render(tree(payload, { handle, model, lens: "security" }));
    if (zoom !== null) zoomTo(handle, zoom);
    const m = handle.captured!;
    const marks = q(container, ".ap-cluster");
    expect(marks.length).toBeGreaterThan(0);
    marks.forEach((n, i) => ((n as unknown as { _x: number })._x = i));
    const snap = marks.map((n) => Array.from(n.attributes).map((a) => [a.name, a.value]));
    const createIcon = vi.spyOn(MarkerCluster.prototype as unknown as { createIcon(): HTMLElement }, "createIcon");
    const refresh = vi.spyOn(MarkerClusterGroup.prototype, "refreshClusters");
    const zoomNow = m.getZoom();
    const centre = m.getCenter();
    for (const lens of LENSES) {
      rerender(tree(payload, { handle, model, lens }));
      const now = q(container, ".ap-cluster");
      expect(now.length).toBe(marks.length);
      for (const n of now) expect(marks.includes(n), `${lens}: same node`).toBe(true);
      marks.forEach((n, i) => {
        expect((n as unknown as { _x: number })._x).toBe(i);
        expect(Array.from(n.attributes).map((a) => [a.name, a.value])).toEqual(snap[i]);
      });
      expect(createIcon, `${lens}: icon builder`).toHaveBeenCalledTimes(0);
      expect(refresh, `${lens}: refreshClusters`).toHaveBeenCalledTimes(0);
      expect(m.getZoom()).toBe(zoomNow);
      expect(m.getCenter()).toEqual(centre);
    }
  }

  it("a clustered zoom keeps every mark node and never builds an icon", () => {
    identityRun(mapClusterDiverse(), 14);
  });

  it("the fit zoom of the lens fixture keeps every mark node too", () => {
    identityRun(mapLensDiverse(), null);
  });
});

describe("draw order through zoom crossings (D-252)", () => {
  // RESEARCH measured 243 of 638 stacks wrong in Chrome without the animationend hook.
  const secTops = (c: ParentNode) => {
    expect(lastOf(stackPaths(c, 0, false)).getAttribute("data-lens-security")).toBe("wep");
    expect(lastOf(stackPaths(c, 1, true)).getAttribute("data-lens-security")).toBe("wep");
    expect(lastOf(stackPaths(c, 2, false)).getAttribute("data-lens-security")).toBe("wpa2");
  };
  const sigTops = (c: ParentNode) => {
    expect(lastOf(stackPaths(c, 0, false)).getAttribute("data-lens-signal")).toBe("s5");
    const ring = lastOf(stackPaths(c, 1, true));
    expect(ring.getAttribute("data-lens-signal")).toBe("s5");
    expect(ring.getAttribute("data-lens-security")).toBe("wpa2");
    const dot = lastOf(stackPaths(c, 2, false));
    expect(dot.getAttribute("data-lens-signal")).toBe("s5");
    expect(dot.getAttribute("data-lens-security")).toBe("wpa3_transition");
  };

  it("Security: fit -> 18, and 18 -> 17 -> 18, keep the most severe on top", () => {
    const { container, handle } = mount(mapLensDiverse(), { lens: "security" });
    unclustered(handle);
    secTops(container);
    assertPaintOrder(container);
    zoomTo(handle, 17);
    zoomTo(handle, CLUSTER_OFF_ZOOM);
    secTops(container);
    assertPaintOrder(container);
  });

  it("Signal: 18 -> 17 -> 18 keeps the strongest on top", () => {
    const { container, handle } = mount(mapLensDiverse(), { lens: "signal" });
    unclustered(handle);
    sigTops(container);
    assertPaintOrder(container);
    zoomTo(handle, 17);
    zoomTo(handle, CLUSTER_OFF_ZOOM);
    sigTops(container);
    assertPaintOrder(container);
  });

  it("Security -> Band -> Security at 18 restores the Security tops", () => {
    const model = readMap(mapLensDiverse());
    const handle: Handle = { captured: null };
    const { container, rerender } = render(lensTree(model, "security", handle));
    unclustered(handle);
    secTops(container);
    rerender(lensTree(model, "band", handle));
    assertPaintOrder(container);
    rerender(lensTree(model, "security", handle));
    secTops(container);
    assertPaintOrder(container);
  });
});

describe("cluster clicks (D-247, D-248)", () => {
  const countOf = (mark: Element) =>
    Number((mark.querySelector(".ap-cluster__count")!.textContent ?? "0").replace(/,/g, ""));
  const iconOf = (mark: Element) => mark.closest(".ap-cluster-icon") as HTMLElement;

  it("a click zooms to the mark's bounds", () => {
    const { container, handle } = mount(mapClusterDiverse());
    zoomTo(handle, 10);
    const m = handle.captured!;
    const zoomToBounds = vi.spyOn(MarkerCluster.prototype, "zoomToBounds");
    const biggest = q(container, ".ap-cluster").sort((a, b) => countOf(b) - countOf(a))[0]!;
    const before = m.getZoom();
    act(() => {
      fireEvent.click(iconOf(biggest));
    });
    expect(zoomToBounds).toHaveBeenCalledTimes(1);
    expect(m.getZoom()).toBeGreaterThan(before);
    const target = (zoomToBounds.mock.contexts[0] as unknown as { getBounds(): LatLngBounds }).getBounds();
    expect(m.getBounds().contains(target)).toBe(true);
  });

  it("hovering a mark paints no coverage polygon and no tooltip", () => {
    const { container, handle } = mount(mapClusterDiverse());
    zoomTo(handle, 10);
    const paths = () => q(container, "svg path").length;
    const before = paths();
    const mark = q(container, ".ap-cluster").find((n) => countOf(n) > 2)!;
    act(() => {
      fireEvent.mouseOver(iconOf(mark));
    });
    expect(paths()).toBe(before);
    act(() => {
      fireEvent.mouseOut(iconOf(mark));
    });
    expect(paths()).toBe(before);
    const stray = q(container, "svg path").filter(
      (p) => !p.matches("path.ap-marker, path.ap-radius, path.map-track"),
    );
    expect(stray.length).toBe(0);
    expect(container.querySelectorAll(".leaflet-tooltip").length).toBe(0);
  });

  it("a pure stack goes to 18 in one click with no spider legs; the next click opens the popup", () => {
    const model = readMap(mapClusterDiverse());
    const pure = MAP_CLUSTER_CASES.pureStack.count;
    const stackIndex = model.stacks.findIndex((st) => st.aps.length === pure);
    expect(stackIndex).toBeGreaterThanOrEqual(0);
    const { container, handle } = mount(mapClusterDiverse());
    zoomTo(handle, 17);
    const m = handle.captured!;
    const mark = markOf(container, pure);
    act(() => {
      fireEvent.click(iconOf(mark));
    });
    expect(m.getZoom()).toBe(CLUSTER_OFF_ZOOM);
    expect(container.querySelectorAll(".leaflet-cluster-spider-leg").length).toBe(0);
    openStack(container, stackIndex);
    expect(document.querySelectorAll(".leaflet-popup").length).toBe(1);
    expect(document.querySelectorAll(".leaflet-popup-content .map-popup__entry").length).toBe(pure);
    zoomTo(handle, 14);
    expect(document.querySelectorAll(".leaflet-popup").length).toBe(1);
    expect(markOf(container, pure)).toBeTruthy();
  });
});

describe("hide-self and clusters (D-239, D-250)", () => {
  const sumOf = (container: ParentNode) =>
    q(container, ".leaflet-marker-pane .ap-cluster").reduce(
      (a, mk) =>
        a + Number((mk.querySelector(".ap-cluster__count")!.textContent ?? "0").replace(/,/g, "")),
      0,
    ) + q(container, "path.ap-marker").filter((n) => n.isConnected).length;
  const keysOf = (mk: Element) => LENS_ATTRS.map((a) => mk.getAttribute(a));

  it("a self-only WEP mark drops to its next class and its count drops by its self members", () => {
    const payload = mapClusterDiverse();
    const full = readMap(payload);
    const handle: Handle = { captured: null };
    const { container, rerender } = render(tree(payload, { handle, model: full, lens: "security" }));
    zoomTo(handle, 14);
    const m = handle.captured!;
    const zoom = m.getZoom();
    const centre = m.getCenter();
    const sw = MAP_CLUSTER_CASES.selfOnlyWep;
    const before = markOf(container, sw.count);
    expect(before.getAttribute("data-lens-security")).toBe("wep");
    expect(q(before, ".ap-cluster__badge")[0]!.textContent).toBe("\u2715");
    expect(sumOf(container)).toBe(full.aps.length);
    const others = Object.values(MAP_CLUSTER_CASES).filter((c) => c !== sw);
    const keysBefore = others.map((c) => keysOf(markOf(container, c.count)));

    const hidden = readMap(withoutSelf(payload));
    rerender(tree(payload, { handle, model: hidden, lens: "security", ranking: vendorRanking(full.aps) }));
    expect(q(container, ".ap-cluster").filter(
      (mk) => mk.querySelector(".ap-cluster__count")?.textContent === count(sw.count),
    ).length).toBe(0);
    const after = markOf(container, sw.countWithoutSelf);
    expect(after.getAttribute("data-lens-security")).toBe("wpa2");
    expect(q(after, ".ap-cluster__badge").length).toBe(0);
    expect(m.getZoom()).toBe(zoom);
    expect(m.getCenter()).toEqual(centre);
    others.forEach((c, i) => expect(keysOf(markOf(container, c.count)), `case ${c.count}`).toEqual(keysBefore[i]));
    expect(sumOf(container)).toBe(hidden.aps.length);
    expect(hidden.aps.length).toBe(full.aps.length - 1);
  });
});


// --- Phase 19 comparison (19-11) ---------------------------------------------------------

/** The fixture's est_method uses prose; the canvas reads the engine vocabulary (markerStyle). */
function enginePayload(payload: CompareMap = compareMapSample()): CompareMap {
  for (const f of payload.features) {
    if (f.properties.kind !== "ap") continue;
    if (f.properties.est_method === "measured") f.properties.est_method = "strongest_sighting";
    else if (f.properties.est_method === "interpolated") f.properties.est_method = "strongest_interp";
  }
  return payload;
}

function cmpTree(
  payload: CompareMap,
  opts: { fitKey?: string; handle: Handle; hidden?: ReadonlySet<CompareStatus>; withOutliers?: boolean },
) {
  const cm = readCompareMap(payload, opts.hidden ?? new Set<CompareStatus>());
  if (opts.withOutliers === true) {
    cm.model = {
      ...cm.model,
      outliers: {
        state: "value",
        count: 1,
        outlierM: 10,
        lines: [
          { from: [OUT_LAT, OUT_LON], to: [OUT_LAT + 0.01, OUT_LON - 0.01], residualM: 20 },
        ],
      },
    };
  }
  return (
    <MemoryRouter basename="/app" initialEntries={["/app/compare/map"]}>
      <RouteMapCanvas
        fitKey={opts.fitKey ?? "a,b,c"}
        model={cm.model}
        tracks={cm.tracks}
        stackTop={cm.stackTop}
        statusOf={(ap) => cm.compareOf(ap)?.status}
        renderPopup={(aps) => <p data-testid="cmp-popup">{aps.length}</p>}
        lens="security"
        ranking={vendorRanking(cm.model.aps)}
        legendExpanded={false}
        tileKey={null}
        onTileHealth={() => undefined}
        onMapReady={(m) => {
          opts.handle.captured = m;
        }}
      />
    </MemoryRouter>
  );
}

function cmpMount(payload: CompareMap = enginePayload()) {
  const handle: Handle = { captured: null };
  const utils = render(cmpTree(payload, { handle }));
  return { handle, ...utils };
}

const badgePaths = (c: ParentNode) => q(c, ".leaflet-compare-status-pane path");

describe("outlier connectors (XCK-04, D-646)", () => {
  const outlierPayload = (): SessionMap => ({
    ...mapSample(),
    position_check_state: { state: "value", reason: null },
    position_outlier_count: 2,
    position_outliers: [
      { from: [OUT_LON, OUT_LAT], to: [OUT_LON - 0.01, OUT_LAT + 0.01], residual_m: 20 },
      { from: [OUT_LON - 0.1, OUT_LAT + 0.02], to: [OUT_LON - 0.11, OUT_LAT + 0.03], residual_m: 30 },
    ],
    outlier_m: 10,
  });
  const orderOf = (c: ParentNode, sel: string) => {
    const all = q(c, "path");
    return q(c, sel).map((el) => all.indexOf(el));
  };

  it("draws one non-interactive classed polyline per outlier, after the track and before the dots", () => {
    const { container, handle } = mount(outlierPayload(), { outlierLines: true });
    unclustered(handle);
    const lines = q(container, "path.map-outlier");
    expect(lines.length).toBe(2);
    for (const l of lines) expect(l.classList.contains("leaflet-interactive")).toBe(false);
    const lastLine = Math.max(...orderOf(container, "path.map-outlier"));
    const firstLine = Math.min(...orderOf(container, "path.map-outlier"));
    expect(firstLine).toBeGreaterThan(Math.max(...orderOf(container, "path.map-track")));
    expect(lastLine).toBeLessThan(Math.min(...orderOf(container, "path.ap-marker")));
    expect(Math.max(...orderOf(container, "path.ap-radius"))).toBeLessThan(
      Math.min(...orderOf(container, "path.map-track")),
    );
  });

  it("draws none when the toggle is off", () => {
    const { container } = mount(outlierPayload(), { outlierLines: false });
    expect(q(container, "path.map-outlier").length).toBe(0);
  });

  it("toggling neither refits nor pans", () => {
    const spy = vi.spyOn(LeafletMapClass.prototype, "fitBounds");
    const handle: Handle = { captured: null };
    const payload = outlierPayload();
    const model = readMap(payload);
    const { rerender, container } = render(tree(payload, { handle, model, outlierLines: false }));
    expect(spy).toHaveBeenCalledTimes(1);
    const centre = handle.captured!.getCenter();
    rerender(tree(payload, { handle, model, outlierLines: true }));
    expect(q(container, "path.map-outlier").length).toBe(2);
    expect(spy).toHaveBeenCalledTimes(1);
    expect(handle.captured!.getCenter()).toEqual(centre);
    rerender(tree(payload, { handle, model, outlierLines: false }));
    expect(q(container, "path.map-outlier").length).toBe(0);
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it("toggling keeps every marker node, the track node and the open popup (26 review CR-01)", () => {
    const handle: Handle = { captured: null };
    const payload = outlierPayload();
    const model = readMap(payload);
    const { rerender, container } = render(tree(payload, { handle, model, outlierLines: false }));
    unclustered(handle);
    openStack(container, 0);
    expect(document.querySelectorAll(".leaflet-popup").length).toBe(1);
    const markers = q(container, "path.ap-marker");
    const track = q(container, "path.map-track")[0];
    expect(markers.length).toBeGreaterThan(0);
    const close = vi.spyOn(LeafletMapClass.prototype, "closePopup");
    for (const on of [true, false, true]) {
      rerender(tree(payload, { handle, model, outlierLines: on }));
      expect(q(container, "path.map-outlier").length).toBe(on ? 2 : 0);
      expect(document.querySelectorAll(".leaflet-popup").length).toBe(1);
      const now = q(container, "path.ap-marker");
      expect(now.length).toBe(markers.length);
      now.forEach((n, i) => expect(n).toBe(markers[i]));
      expect(q(container, "path.map-track")[0]).toBe(track);
    }
    expect(close).not.toHaveBeenCalled();
    // Still above the track and below every dot after the toggles.
    expect(Math.min(...orderOf(container, "path.map-outlier"))).toBeGreaterThan(
      Math.max(...orderOf(container, "path.map-track")),
    );
    expect(Math.max(...orderOf(container, "path.map-outlier"))).toBeLessThan(
      Math.min(...orderOf(container, "path.ap-marker")),
    );
  });

  it("a model rebuild with the lines on re-places them above the new track", () => {
    const handle: Handle = { captured: null };
    const payload = outlierPayload();
    const { rerender, container } = render(
      tree(payload, { handle, model: readMap(payload), outlierLines: true }),
    );
    unclustered(handle);
    rerender(tree(payload, { handle, model: readMap(outlierPayload()), outlierLines: true }));
    expect(q(container, "path.map-outlier").length).toBe(2);
    expect(Math.min(...orderOf(container, "path.map-outlier"))).toBeGreaterThan(
      Math.max(...orderOf(container, "path.map-track")),
    );
    expect(Math.max(...orderOf(container, "path.map-outlier"))).toBeLessThan(
      Math.min(...orderOf(container, "path.ap-marker")),
    );
  });

  it("the compare canvas never draws outlier lines", () => {
    const handle: Handle = { captured: null };
    const { container } = render(cmpTree(enginePayload(), { handle, withOutliers: true }));
    expect(q(container, "path.map-outlier").length).toBe(0);
  });

  it("styles the class from the neutral tokens only", () => {
    const m = routeMapCss.match(/\.map-outlier\s*\{[^}]*\}/);
    expect(m).not.toBeNull();
    const body = m![0];
    expect(body).toContain("var(--color-ink-muted)");
    expect(body).toContain("var(--map-outlier-w)");
    expect(body).toContain("var(--map-outlier-dash)");
    expect(body).toContain("stroke-linecap: butt");
    expect(body).toContain("fill: none");
    expect(body).not.toMatch(/accent|success|warning|danger|brand-fix|24cde0/i);
  });
});

describe("comparison canvas: tracks and fit (D-466, D-470)", () => {
  it("draws one path per non-null drive, classed by index, between the circles and the dots", () => {
    const { container, handle } = cmpMount();
    unclustered(handle);
    const tracks = q(container, "path.map-track");
    expect(tracks.length).toBe(2);
    expect(tracks[0]!.classList.contains("map-track--d0")).toBe(true);
    expect(tracks[1]!.classList.contains("map-track--d1")).toBe(true);
    expect(tracks.some((t) => t.classList.contains("map-track--d2"))).toBe(false);
    for (const t of tracks) expect(t.classList.contains("leaflet-interactive")).toBe(false);
    const svgEl = tracks[0]!.parentNode!;
    const all = Array.from(svgEl.querySelectorAll("path"));
    const lastRadius = all.map((n) => n.classList.contains("ap-radius")).lastIndexOf(true);
    const firstTrack = all.indexOf(tracks[0] as SVGPathElement);
    const lastTrack = all.indexOf(tracks[1] as SVGPathElement);
    const firstDot = all.findIndex((n) => n.classList.contains("ap-marker"));
    expect(lastRadius).toBeGreaterThanOrEqual(0);
    expect(lastRadius).toBeLessThan(firstTrack);
    expect(lastTrack).toBeLessThan(firstDot);
  });

  it("fits once per fit key, to the union of the track bounds", () => {
    const spy = vi.spyOn(LeafletMapClass.prototype, "fitBounds");
    const handle: Handle = { captured: null };
    const payload = enginePayload();
    const { rerender } = render(cmpTree(payload, { handle }));
    expect(spy).toHaveBeenCalledTimes(1);
    const b = spy.mock.calls[0]![0] as LatLngBounds;
    // Track A runs from the fixture's south-east corner to its north-west corner; track B lies inside it.
    expect(b.getSouth()).toBeCloseTo(42.35, 5);
    expect(b.getNorth()).toBeCloseTo(42.41, 5);
    expect(b.getWest()).toBeCloseTo(-78.06, 5);
    expect(b.getEast()).toBeCloseTo(-78.0, 5);
    rerender(cmpTree(payload, { handle, hidden: new Set<CompareStatus>(["gone"]) }));
    expect(spy).toHaveBeenCalledTimes(1);
    rerender(cmpTree(payload, { handle, fitKey: "a,c" }));
    expect(spy).toHaveBeenCalledTimes(2);
  });

  it("falls back to the marker bounds when no drive has a track", () => {
    const spy = vi.spyOn(LeafletMapClass.prototype, "fitBounds");
    const payload = enginePayload();
    payload.features = payload.features.filter((f) => f.properties.kind !== "track");
    cmpMount(payload);
    expect(spy).toHaveBeenCalledTimes(1);
    const b = spy.mock.calls[0]![0] as LatLngBounds;
    const cm = readCompareMap(payload, new Set<CompareStatus>());
    for (const st of cm.model.stacks) expect(b.contains(st.latLng)).toBe(true);
    expect(b.getNorth()).toBeCloseTo(42.41, 5);
  });

  it("renders the renderPopup content for a clicked stack", () => {
    const { container, handle, getByTestId } = cmpMount();
    unclustered(handle);
    const dot = q(container, "path.ap-marker")[0]!;
    act(() => {
      fireEvent.click(dot);
    });
    expect(getByTestId("cmp-popup")).toBeTruthy();
  });
});

describe("comparison canvas: badges and cluster pills (D-465, D-468, D-474)", () => {
  it("draws one plate and one glyph per badged stack in the compare-status pane", () => {
    const { container, handle } = cmpMount();
    unclustered(handle);
    const cm = readCompareMap(enginePayload(), new Set<CompareStatus>());
    const badged = cm.stackTop.filter((t) => t !== null);
    expect(badged.length).toBeLessThan(cm.stackTop.length);
    expect(q(container, ".leaflet-compare-status-pane path.status-badge__plate").length).toBe(badged.length);
    const glyphs = q(container, ".leaflet-compare-status-pane path.status-badge__glyph");
    expect(glyphs.length).toBe(badged.length);
    for (const g of glyphs) {
      expect(Array.from(g.classList).some((c) => c.startsWith("status-badge__glyph--"))).toBe(true);
    }
    for (const n of badgePaths(container)) {
      expect(n.hasAttribute("tabindex")).toBe(false);
      expect(n.hasAttribute("title")).toBe(false);
    }
    expect(container.querySelector(".leaflet-compare-status-pane")).not.toBeNull();
  });

  it("offsets the plate (+r, -r) from the stack marker", () => {
    const { container, handle } = cmpMount();
    const cm = readCompareMap(enginePayload(), new Set<CompareStatus>());
    // A stack holding an interpolated member: its largest radius is RING_R (8), not DOT_R (6).
    const first = cm.model.stacks.findIndex((st, i) => cm.stackTop[i] !== null && st.aps.some((a) => a.properties.est_method === "strongest_interp"));
    expect(first).toBeGreaterThanOrEqual(0);
    act(() => {
      handle.captured!.setView(cm.model.stacks[first]!.latLng, CLUSTER_OFF_ZOOM, { animate: false });
    });
    const dot = q(container, `path.ap-marker[data-stack-index="${first}"]`)[0]!;
    const mm = /^M(-?[\d.]+)[ ,](-?[\d.]+)a(-?[\d.]+)/.exec(dot.getAttribute("d")!)!;
    const r = Number(mm[3]);
    expect(r).toBe(8);
    const cx = Number(mm[1]) + r;
    const cy = Number(mm[2]);
    const plates = q(container, "path.status-badge__plate").map((pl) => /^M(-?[\d.]+)[ ,](-?[\d.]+)/.exec(pl.getAttribute("d")!)!);
    const near = plates.find((pm) => Math.abs(Number(pm[1]) - 7 - cx - r) < 0.01 && Math.abs(Number(pm[2]) - (cy - r)) < 0.01);
    expect(near).toBeDefined();
  });

  it("removes a stack's badge when it clusters and restores it when released (assumption A3)", () => {
    const { container, handle } = cmpMount();
    unclustered(handle);
    const before = badgePaths(container).length;
    expect(before).toBeGreaterThan(0);
    zoomTo(handle, 8);
    expect(badgePaths(container).length).toBe(0);
    zoomTo(handle, CLUSTER_OFF_ZOOM);
    expect(badgePaths(container).length).toBe(before);
  });

  it("shows the change pill on a cluster and none on the single-drive map", () => {
    const { container, handle } = cmpMount();
    zoomTo(handle, 8);
    const pills = q(container, ".ap-cluster__changes");
    expect(pills.length).toBeGreaterThan(0);
    expect(pills.map((p) => p.textContent).join(" ")).toContain(String.fromCharCode(0xb1));
    const single = mount(mapClusterDiverse());
    expect(q(single.container, ".ap-cluster__changes").length).toBe(0);
  });
});

describe("comparison canvas: censuses (CMP-06)", () => {
  it("the forbidden list covers the canvas, the badge primitive and the compare model", () => {
    for (const src of [canvasSource, statusBadgeSource, compareFeaturesSource]) {
      const code = strip(src);
      expect(code.length).toBeGreaterThan(300);
      for (const re of FORBIDDEN) expect(re.test(code), String(re)).toBe(false);
      expect(code.includes("--lens-c")).toBe(false);
      expect(code.includes("brand-fix")).toBe(false);
    }
  });

  it("drive track CSS reads the dash tokens, butt caps except the dotted drive, thin from drive 5", () => {
    const rule = (sel: string): string => {
      const m = new RegExp(sel.replace(/\./g, "\\.") + "\\s*\\{([^}]*)\\}").exec(routeMapCss);
      expect(m, sel).not.toBeNull();
      return m![1]!;
    };
    for (let i = 1; i <= 7; i += 1) {
      const body = rule(`.map-track--d${i}`);
      expect(body).toContain(`var(--map-track-dash-${i + 1})`);
      if (i === 2) expect(body).toContain("stroke-linecap: round");
      else expect(body).toContain("stroke-linecap: butt");
      if (i >= 4) expect(body).toContain("var(--map-track-w-thin)");
    }
  });

  it("badge and pill paint use only ink, surface and the Phase 19 size tokens", () => {
    const cssCode = routeMapCss.replace(/\/\*[\s\S]*?\*\//g, "");
    const blocks = cssCode.match(/[^{}]*(?:status-badge|ap-cluster__changes|map-track--d)[^{}]*\{[^}]*\}/g) ?? [];
    expect(blocks.length).toBeGreaterThan(8);
    for (const b of blocks) {
      expect(/lens-c|brand-fix|color-accent|color-sec|color-cat/.test(b), b).toBe(false);
    }
    const status = blocks.filter((b) => /status-badge|ap-cluster__changes/.test(b)).join("\n");
    const colours = Array.from(status.matchAll(/(?:fill|stroke|color|background):\s*([^;]+);/g)).map((m) => m[1]!.trim());
    for (const c of colours) {
      expect(["none", "var(--color-ink)", "var(--color-surface)"]).toContain(c);
    }
  });
});
