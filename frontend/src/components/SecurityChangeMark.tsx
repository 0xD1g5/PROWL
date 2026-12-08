/**
 * The one security-change mark (D-488, CMP-07): from-chip, muted connector, to-chip, then the
 * direction glyph and word from the SERVED `security_direction`. Shared by the table cell, the
 * row detail, the map popup and the report run view so they agree.
 *
 * Direction never uses colour: the glyph and word are ink text; only the chips carry their
 * existing security hue. A null or unknown direction leaves the direction slot empty, never a
 * guessed word. The visible run is aria-hidden; one visually-hidden span carries the sentence.
 */

import { ARROW, changeName, directionGlyph, directionWord } from "../format/compare.ts";
import { securityLabel } from "../table/vocabulary.ts";
import { SecurityChip } from "./SecurityChip.tsx";
import "./SecurityChangeMark.css";

export interface SecurityChangeMarkProps {
  from: string | null;
  to: string | null;
  direction: string | null;
  prefix?: string;
  /** False where a sibling Direction column states it (the report table, WR-02): chips only. */
  showDirection?: boolean;
}

const labelOf = (v: string | null): string => (v === null ? "unknown" : securityLabel(v));

export function SecurityChangeMark({
  from,
  to,
  direction,
  prefix,
  showDirection = true,
}: SecurityChangeMarkProps) {
  const shown = showDirection ? direction : null;
  const word = directionWord(shown);
  return (
    <span className="security-change">
      <span className="security-change__run" aria-hidden="true">
        {prefix}
        <SecurityChip value={from} />
        <span className="security-change__connector">{ARROW}</span>
        <SecurityChip value={to} />
        {word === "" ? null : (
          <span className="security-change__direction">
            <span className="security-change__glyph">{directionGlyph(shown)}</span> {word}
          </span>
        )}
      </span>
      <span className="visually-hidden">
        {(prefix ?? "") + changeName(labelOf(from), labelOf(to), shown)}
      </span>
    </span>
  );
}
