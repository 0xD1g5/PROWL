/**
 * `PqcChip` -- the post-quantum bucket chip (PQC-02, D-165, 07.2-UI-SPEC § 1 and § Color).
 *
 * | `pqc` bucket (server, verbatim) | Label | Tone | Glyph | on ref-drive |
 * |---|---|---|---|---|
 * | `broken_today`       | `Broken today`       | danger  | `✕` | yes |
 * | `quantum_vulnerable` | `Quantum-vulnerable` | warning | `!` | yes |
 * | `quantum_weakened`   | `Quantum-weakened`   | outline | --  | yes |
 * | `pqc_safe`           | `PQC-safe`           | success | --  | **0** (FIXTURE-ONLY) |
 * | `unknown`            | `Unknown`            | neutral | --  | yes |
 * | any other string     | the raw string       | neutral | --  | 0 (defensive) |
 * | `null`               | `UnknownValue` dash -- **no chip element** | 0 (defensive) |
 *
 * THE PALETTE IS THE CONTRACT (UI-SPEC rules 1-3). This column exists to show that
 * WPA3-SAE and Enterprise are MORE quantum-exposed than WPA2-PSK, so a reader must not
 * carry "WPA3 = good" over from the Security column:
 *   1. No blue token here: blue means WPA3-transition / Enterprise next door.
 *   2. Green (`--color-success`) is reserved for `pqc_safe` alone, which ref-drive never
 *      shows, so no ref-drive row is green in this column.
 *   3. Severity inverts the Security column on exactly the rows that matter: a blue
 *      Enterprise chip sits beside an amber `! Quantum-vulnerable`, a green WPA2 chip
 *      beside a quiet outlined `Quantum-weakened`.
 * The census in `PqcChip.test.tsx` pins rules 1 and 2 against the stylesheet text.
 *
 * D-88 / D-60: the visible text is the D-165 label from `pqcLabel`; the server's bucket
 * travels verbatim in `data-pqc` and `title` (`pqc: {bucket}; source: {source}`), so a
 * value on screen greps back to `backend/pqc.py`. The browser decides no bucket (D-149).
 *
 * T-06-24 / WR-01: the tone and glyph come from closed tables read through
 * `Object.hasOwn`; the wire value is never spliced into a class name, so `__proto__` or
 * `toString` reaches the neutral tone and renders as text.
 */

import { pqcLabel } from "../table/pqcVocabulary.ts";
import { UnknownValue } from "./UnknownValue.tsx";
import "./PqcChip.css";

/** Tone suffix; drives the modifier class only. There is deliberately no blue tone. */
export type Tone = "danger" | "warning" | "outline" | "success" | "neutral";

/**
 * Server bucket -> tone. The ONLY thing that may select a modifier class. Exported so the
 * posture page's bars share this one palette (07.4 D-198, A-07.4-6).
 */
export const PQC_TONE: Record<string, Tone> = {
  broken_today: "danger",
  quantum_vulnerable: "warning",
  quantum_weakened: "outline",
  pqc_safe: "success",
  unknown: "neutral",
};

/** `✕` means danger and `!` warning in every component in this system. */
const PQC_GLYPH: Record<string, string> = {
  broken_today: "✕",
  quantum_vulnerable: "!",
};

export function PqcChip({ bucket, source }: { bucket: string | null; source: string | null }) {
  // The absence first: a null bucket is not a sixth chip.
  if (bucket === null) {
    return <UnknownValue title="the server returned no post-quantum bucket for this row" />;
  }

  const tone: Tone = Object.hasOwn(PQC_TONE, bucket) ? PQC_TONE[bucket] : "neutral";
  const glyph: string | undefined = Object.hasOwn(PQC_GLYPH, bucket)
    ? PQC_GLYPH[bucket]
    : undefined;
  const title = source === null ? `pqc: ${bucket}` : `pqc: ${bucket}; source: ${source}`;

  return (
    <span className={`pqc-chip pqc-chip--${tone}`} data-pqc={bucket} title={title}>
      {glyph === undefined ? null : (
        // aria-hidden: a screen reader hears `Broken today`, not `cross Broken today`.
        <span className="pqc-chip__glyph" aria-hidden="true">
          {glyph}
        </span>
      )}
      <span className="pqc-chip__text">{pqcLabel(bucket)}</span>
    </span>
  );
}
