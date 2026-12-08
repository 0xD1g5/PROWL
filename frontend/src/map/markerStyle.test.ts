import { describe, expect, it } from "vitest";

import routeMapCss from "../routes/RouteMap.css?raw";
import tokensCss from "../styles/tokens.css?raw";
import markerSource from "./markerStyle.ts?raw";
import {
  DOT_R,
  FIT_MAX_ZOOM,
  FIT_PAD,
  POPUP_CONTENT_W,
  RING_R,
  markerStyle,
} from "./markerStyle.ts";

function tokenPx(name: string): number {
  const decl = new RegExp(`${name}:\\s*([^;]+);`, "g");
  const hits = Array.from(tokensCss.matchAll(decl));
  expect(hits.length).toBe(1);
  return Number.parseInt(hits[0][1].trim(), 10);
}

describe("markerStyle -- the one tier rule", () => {
  it.each([
    [null],
    [466.5],
  ])("strongest_sighting with err_m %s is the measured dot", (err) => {
    expect(markerStyle("strongest_sighting", err)).toEqual({
      kind: "measured",
      className: "ap-marker ap-marker--measured",
      radiusPx: 6,
      hasCircle: false,
    });
  });

  it("strongest_interp with a radius is the interpolated ring with a circle", () => {
    expect(markerStyle("strongest_interp", 466.5)).toEqual({
      kind: "interpolated",
      className: "ap-marker ap-marker--interpolated",
      radiusPx: 8,
      hasCircle: true,
    });
  });

  it.each([
    ["strongest_interp", null],
    ["future_method", null],
    ["future_method", 466.5],
    [null, null],
    ["", null],
    ["Strongest_Sighting", null],
  ])("(%s, %s) is the other ring with no circle", (method, err) => {
    expect(markerStyle(method, err)).toEqual({
      kind: "other",
      className: "ap-marker ap-marker--other",
      radiusPx: 8,
      hasCircle: false,
    });
  });

  it.each([null, 1, 42, 250])("native_peak with err %s is the solid dot, no circle (D-643 / D-570; XCK-03 supersedes D-571)", (err) => {
    expect(markerStyle("native_peak", err)).toEqual({
      kind: "native",
      className: "ap-marker ap-marker--native",
      radiusPx: DOT_R,
      hasCircle: false,
    });
  });

  it("RouteMap.css groups native with the measured selector", () => {
    expect(routeMapCss).toMatch(/\.ap-marker--measured,\s*\.ap-marker--native\s*\{/);
    expect(routeMapCss.match(/ap-marker--native/g)?.length).toBe(1);
  });

  it("no estimate looks measured", () => {
    const methods = ["strongest_sighting", "native_peak", "strongest_interp", "future_method", null, "", "Strongest_Sighting"];
    const errs = [null, 466.5];
    for (const m of methods) {
      for (const e of errs) {
        const st = markerStyle(m, e);
        expect(st.kind === "measured").toBe(m === "strongest_sighting");
        if (m === "native_peak") {
          expect(st.kind).toBe("native");
          expect(st.hasCircle).toBe(false);
        }
      }
    }
  });
});

describe("markerStyle -- JS constants mirror the tokens", () => {
  it("has the UI-SPEC values", () => {
    expect([DOT_R, RING_R, POPUP_CONTENT_W, FIT_PAD, FIT_MAX_ZOOM]).toEqual([6, 8, 256, 24, 16]);
  });
  it("POPUP_CONTENT_W = --popover-w - 2 x --space-md", () => {
    expect(POPUP_CONTENT_W).toBe(tokenPx("--popover-w") - 2 * tokenPx("--space-md"));
  });
  it("FIT_PAD = --space-lg", () => {
    expect(FIT_PAD).toBe(tokenPx("--space-lg"));
  });
  it("markerStyle.ts calls no rounding function", () => {
    expect(/Math\.\w+\(/.test(markerSource.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, ""))).toBe(false);
  });
});

describe("tokens.css -- the eleven Phase 8 map tokens", () => {
  it.each([
    ["--map-dot-halo-w", "1px"],
    ["--map-ring-w", "2px"],
    ["--map-ring-dash", "4px 4px"],
    ["--map-radius-w", "1px"],
    ["--map-radius-stroke-opacity", "0.4"],
    ["--map-radius-fill-opacity", "0.06"],
    ["--map-track-w", "4px"],
    ["--map-track-opacity", "0.8"],
    ["--map-swatch", "24px"],
    ["--map-popup-list-h", "320px"],
    ["--map-min-h", "200px"],
  ])("declares %s: %s exactly once", (name, value) => {
    const decl = new RegExp(`${name}:\\s*([^;]+);`, "g");
    const hits = Array.from(tokensCss.matchAll(decl));
    expect(hits.length).toBe(1);
    expect(hits[0][1].trim()).toBe(value);
  });
});

describe("tokens.css -- the thirteen Phase 9 lens tokens", () => {
  it.each([
    ["--color-cat-1", "#5b1a69"],
    ["--color-cat-2", "#527869"],
    ["--color-cat-3", "#3b4203"],
    ["--color-cat-4", "#c43f63"],
    ["--color-cat-5", "#7b58b6"],
    ["--color-cat-6", "#16604a"],
    ["--color-cat-7", "#6c7623"],
    ["--color-cat-8", "#744e77"],
    ["--color-signal-1", "#9565b6"],
    ["--color-signal-2", "#7d4e9d"],
    ["--color-signal-3", "#653784"],
    ["--color-signal-4", "#4f1f6c"],
    ["--color-signal-5", "#390454"],
  ])("declares %s: %s exactly once", (name, value) => {
    const decl = new RegExp(`${name}:\\s*([^;]+);`, "g");
    const hits = Array.from(tokensCss.matchAll(decl));
    expect(hits.length).toBe(1);
    expect(hits[0][1].trim()).toBe(value);
  });
});
