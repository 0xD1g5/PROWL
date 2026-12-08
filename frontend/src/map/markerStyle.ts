/**
 * The one tier rule for map markers.
 *
 * D-206: style alone carries tier until Phase 9's lens. D-208: the one neutral colour
 * lives in CSS, not here. A Leaflet circleMarker radius is in pixels and must be set in
 * JS, so the sizes are named constants mirrored against tokens.css by the test
 * (UI-SPEC R-08-2).
 */

export type MarkerKind = "measured" | "interpolated" | "native" | "other";

export interface MarkerStyle {
  kind: MarkerKind;
  className: string;
  radiusPx: number;
  hasCircle: boolean;
}

/** Measured dot radius, px. */
export const DOT_R = 6;
/** Ring radius, px (interpolated and other). */
export const RING_R = 8;
/** --popover-w (288) - 2 x --space-md (16). */
export const POPUP_CONTENT_W = 256;
/** --space-lg. */
export const FIT_PAD = 24;
export const FIT_MAX_ZOOM = 16;

/**
 * Kinds drawn as the solid dot and counted as a recorded fix, not an estimate (D-570,
 * D-594): measured, and native (Kismet's own fix). An explicit set so an unrecognised
 * kind is never solid by default.
 */
export const SOLID_KINDS: ReadonlySet<MarkerKind> = new Set<MarkerKind>(["measured", "native"]);

export function markerStyle(estMethod: string | null, errM: number | null): MarkerStyle {
  // (1) Placed from a track fix: the solid dot. err_m is ignored (null by D-61).
  if (estMethod === "strongest_sighting") {
    return {
      kind: "measured",
      className: "ap-marker ap-marker--measured",
      radiusPx: DOT_R,
      hasCircle: false,
    };
  }
  // (1b) Native collector fix (D-570): the same solid dot as measured, no third marker
  // style, wireframe 8.3 intact. Native draws no circle by D-643 / D-570 even
  // though err_m now carries the cross-check radius; XCK-03 supersedes D-571's reason.
  if (estMethod === "native_peak") {
    return {
      kind: "native",
      className: "ap-marker ap-marker--native",
      radiusPx: DOT_R,
      hasCircle: false,
    };
  }
  // (2) Gated interpolation WITH a radius: dashed ring plus a radius circle.
  if (estMethod === "strongest_interp" && errM !== null) {
    return {
      kind: "interpolated",
      className: "ap-marker ap-marker--interpolated",
      radiusPx: RING_R,
      hasCircle: true,
    };
  }
  // (3) Everything else is a ring with no circle. "No estimate may look measured"
  // (D-206): an unknown method or an interpolation with no radius has no circle to draw
  // and must never be the solid dot.
  return {
    kind: "other",
    className: "ap-marker ap-marker--other",
    radiusPx: RING_R,
    hasCircle: false,
  };
}
