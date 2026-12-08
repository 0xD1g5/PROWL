import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { CircleMarker, map as leafletMap, svg as svgRenderer, SVG, type Map as LeafletMap } from "leaflet";

import { BADGED_STATUSES } from "../format/compare.ts";
import tokensCss from "../styles/tokens.css?raw";
import { stubContainerSize } from "../test/leafletSize.ts";
import source from "./statusBadge.ts?raw";
import {
  BADGE_D,
  BADGE_PANE_Z,
  GLYPH_D,
  GLYPH_W,
  OffsetPath,
  PLATE_W,
  badgeCentre,
  glyphPath,
  platePath,
} from "./statusBadge.ts";

// A neutral synthetic map centre, well away from any real route.
const CENTER_LAT = 42.7;
const CENTER_LON = -78.1;
const CENTER: [number, number] = [CENTER_LAT, CENTER_LON];

function tokenValue(name: string): string {
  const hits = Array.from(tokensCss.matchAll(new RegExp(`${name}:\\s*([^;]+);`, "g")));
  expect(hits.length).toBe(1);
  return hits[0][1].trim();
}

describe("glyph set", () => {
  it("has exactly the five badged statuses, distinct, and no persisting", () => {
    expect(Object.keys(GLYPH_D).sort()).toEqual([...BADGED_STATUSES].sort());
    expect(new Set(Object.values(GLYPH_D)).size).toBe(5);
    expect("persisting" in GLYPH_D).toBe(false);
  });

  it("glyphPath at the origin draws the same shape as GLYPH_D", () => {
    for (const s of BADGED_STATUSES) {
      const norm = (d: string) => d.replace(/[A-Za-z]/g, " $& ").split(/[\s,]+/).filter(Boolean);
      const a = norm(glyphPath(s, 0, 0)).map((t) => (/^[A-Za-z]$/.test(t) ? t : Number(t)));
      const b = norm(GLYPH_D[s]).map((t) => (/^[A-Za-z]$/.test(t) ? t : Number(t)));
      // The absolute form repeats an implicit C command; compare numeric content only.
      const nums = (xs: (string | number)[]) => xs.filter((x) => typeof x === "number");
      expect(nums(a)).toEqual(nums(b));
    }
  });

  it("glyphPath translates without rounding", () => {
    const x = 10 + 123456 / 1e6;
    expect(glyphPath("gone", x, 20.5)).toBe(`M${x - 4} 20.5H${x + 4}`);
  });

  it("badgeCentre is up and right; platePath is a circle of radius BADGE_D / 2", () => {
    expect(badgeCentre(6)).toEqual({ dx: 6, dy: -6 });
    expect(platePath(10, 20)).toBe("M17 20A7 7 0 1 1 3 20A7 7 0 1 1 17 20");
  });
});

describe("token mirror", () => {
  it("constants equal tokens.css", () => {
    expect(tokenValue("--map-status-badge-d")).toBe("14px");
    expect(tokenValue("--map-status-plate-w")).toBe("1px");
    expect(tokenValue("--map-status-glyph-w")).toBe("1.5px");
    expect(BADGE_D).toBe(14);
    expect(PLATE_W).toBe(1);
    expect(GLYPH_W).toBe(1.5);
    expect(BADGE_PANE_Z).toBeGreaterThan(400);
    expect(BADGE_PANE_Z).toBeLessThan(600);
  });

  it("the Phase 19 block declares every token and no colour", () => {
    const names = [
      "--table-col-drive", "--map-track-w-thin", "--map-track-dash-2", "--map-track-dash-3",
      "--map-track-dash-4", "--map-track-dash-5", "--map-track-dash-6", "--map-track-dash-7",
      "--map-track-dash-8", "--map-track-dim-opacity", "--map-track-focus-opacity",
      "--map-cluster-changes-h",
    ];
    for (const n of names) tokenValue(n);
    const start = tokensCss.indexOf("Phase 19 comparison sizing");
    const block = tokensCss.slice(start, tokensCss.indexOf("\n}", start));
    expect(block).not.toMatch(/#[0-9a-fA-F]{3,8}\b|rgb|hsl/);
  });
});

describe("private Leaflet members (T-19-27)", () => {
  it("exist on 1.9.4", () => {
    const proto = CircleMarker.prototype as unknown as Record<string, unknown>;
    expect(typeof proto._project).toBe("function");
    expect(typeof proto._updatePath).toBe("function");
    expect(typeof (SVG.prototype as unknown as Record<string, unknown>)._setPath).toBe("function");
  });
});

describe("OffsetPath", () => {
  let restore: () => void;
  let host: HTMLDivElement;
  let m: LeafletMap;
  beforeEach(() => {
    restore = stubContainerSize(800, 600);
    host = document.createElement("div");
    document.body.appendChild(host);
    m = leafletMap(host, { renderer: svgRenderer() }).setView(CENTER, 12);
  });
  afterEach(() => {
    m.remove();
    host.remove();
    restore();
  });

  it("draws a path at the projected point and follows zoom", () => {
    const draw = (x: number, y: number) => glyphPath("new", x, y);
    const p = new OffsetPath(CENTER, draw, { renderer: m.getRenderer(m as never), className: "badge" });
    p.addTo(m);
    const el = host.querySelector("path.badge") as SVGPathElement;
    expect(el).not.toBeNull();
    const pt = (p as unknown as { _point: { x: number; y: number } })._point;
    expect(el.getAttribute("d")).toBe(draw(pt.x, pt.y));
    expect(el.getAttribute("tabindex")).toBeNull();
    expect(p.options.interactive).toBe(false);
    m.setZoom(14, { animate: false });
    const pt2 = (p as unknown as { _point: { x: number; y: number } })._point;
    expect(el.getAttribute("d")).toBe(draw(pt2.x, pt2.y));
  });
});

describe("source census", () => {
  it("has no icon markers, restyling, rounding or lens colour", () => {
    const code = source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/.*$/gm, "");
    expect(code).not.toMatch(/divIcon|setStyle\(|Math\.round|toFixed|--lens-c/);
    expect(code.replace(/CircleMarker/g, "")).not.toMatch(/[mM]arker\(/);
  });
});
