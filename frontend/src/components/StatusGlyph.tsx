/**
 * `StatusGlyph` (D-465, CMP-06): the comparison status as an inline 14px SVG, drawn from
 * the same path data the map badge uses (`GLYPH_D`), so the table, headline, legend and
 * popup teach one set. Ink on surface, never a hue; decorative (`aria-hidden`), the status
 * word always sits beside it. `persisting` has no glyph and renders an empty slot so
 * the words align. A key the record lacks renders nothing (T-19-25).
 */
import type { BadgedStatus, CompareStatusToken } from "../format/compare.ts";
import { BADGE_D, GLYPH_D } from "../map/statusBadge.ts";
import "./StatusGlyph.css";

export interface StatusGlyphProps {
  status: CompareStatusToken;
  /** The legend swatch form: draw the plate behind the mark. */
  plate?: boolean;
  className?: string;
}

export function StatusGlyph({ status, plate = false, className }: StatusGlyphProps) {
  const d = Object.prototype.hasOwnProperty.call(GLYPH_D, status)
    ? GLYPH_D[status as BadgedStatus]
    : null;
  if (status !== "persisting" && d === null) return null;
  const half = BADGE_D / 2;
  return (
    <svg
      className={className ? `status-glyph ${className}` : "status-glyph"}
      viewBox={`${-half} ${-half} ${BADGE_D} ${BADGE_D}`}
      width={BADGE_D}
      height={BADGE_D}
      aria-hidden="true"
      focusable="false"
      data-status={status}
    >
      {plate && d !== null ? <circle className="status-glyph__plate" r={half - 0.5} /> : null}
      {d !== null ? <path className="status-glyph__mark" d={d} /> : null}
    </svg>
  );
}
