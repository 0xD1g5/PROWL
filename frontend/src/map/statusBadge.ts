/**
 * The status badge primitive (D-465, D-474, CMP-06).
 *
 * Status is shown by SHAPE, never hue: five distinct geometric path glyphs (new plus, gone
 * minus U+2212, changed triangle for delta U+0394, not re-surveyed question mark, first
 * observed ring operator U+2218). Persisting has no badge. The glyphs are path data, never
 * font text, so no such character appears in this source.
 *
 * One badge per stack, drawn in a pane between the overlay and marker panes. No icon
 * markers, no restyling of an existing layer, and no coordinate rounding: the badge is an
 * OffsetPath, a CircleMarker whose SVG path is drawn at a pixel offset from its latLng
 * through Leaflet 1.9.4's own internals (`_point`, `_renderer._setPath`). A test fails if
 * those private members disappear (T-19-27).
 *
 * Constants mirror tokens.css (--map-status-badge-d, --map-status-glyph-w,
 * --map-status-plate-w); a test reads the file and compares. The per-stack top-status
 * rule lives in map/compareFeatures.ts.
 */
import { CircleMarker, type LatLngExpression, type Renderer } from "leaflet";

import type { BadgedStatus } from "../format/compare.ts";

/** Mirrors --map-status-badge-d, px. */
export const BADGE_D = 14;
/** Mirrors --map-status-glyph-w, px. */
export const GLYPH_W = 1.5;
/** Mirrors --map-status-plate-w, px. */
export const PLATE_W = 1;
/** The badge pane, above the overlay pane (400) and below the marker pane (600). */
export const BADGE_PANE = "compare-status";
export const BADGE_PANE_Z = 450;

/**
 * Glyphs centred on (0,0), drawn as strokes. This is also the source of the inline SVG in
 * StatusGlyph, so the table, legend and popup teach the same set the map draws.
 */
export const GLYPH_D: Readonly<Record<BadgedStatus, string>> = {
  new: "M-4 0H4M0 -4V4",
  gone: "M-4 0H4",
  changed: "M0 -4L4.5 3.5H-4.5Z",
  not_re_surveyed:
    "M-2.6 " +
    "-2.2C-2.6 " +
    "-5 2.6 " +
    "-5 2.6 " +
    "-2.2C2.6 0 0 0 0 1.6M0 4.2V4.3",
  first_observed: "M2.5 0A2.5 2.5 0 1 1 -2.5 0A2.5 2.5 0 1 1 2.5 0",
};

/** The same glyphs as absolute path data at (cx, cy). */
const GLYPH_AT: Readonly<Record<BadgedStatus, (cx: number, cy: number) => string>> = {
  new: (x, y) => `M${x - 4} ${y}H${x + 4}M${x} ${y - 4}V${y + 4}`,
  gone: (x, y) => `M${x - 4} ${y}H${x + 4}`,
  changed: (x, y) => `M${x} ${y - 4}L${x + 4.5} ${y + 3.5}H${x - 4.5}Z`,
  not_re_surveyed: (x, y) =>
    `M${x - 2.6} ${y - 2.2}C${x - 2.6} ${y - 5} ${x + 2.6} ${y - 5} ${x + 2.6} ${y - 2.2}` +
    `C${x + 2.6} ${y} ${x} ${y} ${x} ${y + 1.6}M${x} ${y + 4.2}V${y + 4.3}`,
  first_observed: (x, y) =>
    `M${x + 2.5} ${y}A2.5 2.5 0 1 1 ${x - 2.5} ${y}A2.5 2.5 0 1 1 ${x + 2.5} ${y}`,
};

/** Pixel offset from the stack's latLng to the badge centre: up and right by the marker radius. */
export function badgeCentre(markerRadiusPx: number): { dx: number; dy: number } {
  return { dx: markerRadiusPx, dy: -markerRadiusPx };
}

/** The plate: a circle of radius BADGE_D / 2 at (cx, cy). */
export function platePath(cx: number, cy: number): string {
  const r = BADGE_D / 2;
  return `M${cx + r} ${cy}A${r} ${r} 0 1 1 ${cx - r} ${cy}A${r} ${r} 0 1 1 ${cx + r} ${cy}`;
}

/** The glyph for a status as absolute path data at (cx, cy). */
export function glyphPath(status: BadgedStatus, cx: number, cy: number): string {
  return GLYPH_AT[status](cx, cy);
}

interface PathInternals {
  _point: { x: number; y: number };
  _renderer: Renderer & { _setPath(layer: unknown, d: string): void };
}

/** A path drawn at a pixel offset from its latLng; `draw(x, y)` returns absolute path data. */
export class OffsetPath extends CircleMarker {
  private readonly draw: (x: number, y: number) => string;

  constructor(
    latLng: LatLngExpression,
    draw: (x: number, y: number) => string,
    opts: { renderer: Renderer; className: string; pane?: string },
  ) {
    super(latLng, { ...opts, radius: BADGE_D, interactive: false, fill: true });
    this.draw = draw;
  }

  _updatePath(): void {
    const self = this as unknown as PathInternals;
    self._renderer._setPath(this, this.draw(self._point.x, self._point.y));
  }
}
