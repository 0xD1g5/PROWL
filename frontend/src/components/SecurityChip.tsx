/**
 * `SecurityChip` -- 06-UI-SPEC section 5 (TBL-04, D-87, D-88, D-89, D-90). **The first
 * place in this product where a safety-relevant fact is colour-coded across eight
 * values.**
 *
 * NINE ARMS. Eight engine classes plus the absence, and the absence is NOT a ninth chip.
 *
 * | # | `security_class` (engine, verbatim) | Label | Tone | Glyph | ref-drive rows |
 * |---|---|---|---|---|---|
 * | 1 | `wep`             | `WEP`             | danger    | `✕` | 1 |
 * | 2 | `open`            | `Open`            | warning   | `!` | 648 |
 * | 3 | `wpa`             | `WPA`             | success   | --  | 111 |
 * | 4 | `wpa2`            | `WPA2`            | success   | --  | 1005 |
 * | 5 | `wpa3`            | `WPA3`            | success   | --  | **0** |
 * | 6 | `wpa3_transition` | `WPA3-transition` | data-blue | --  | 937 |
 * | 7 | `enterprise`      | `Enterprise`      | data-blue | --  | 869 |
 * | 8 | `unknown`         | `Unknown`         | neutral   | --  | 135 |
 * | 9 | `null`            | `UnknownValue` dash -- **no chip element at all**      | 0 |
 *
 * **`wpa3` HOLDS ZERO ROWS ON REF-DRIVE** (measured 2026-09-29, recorded in
 * `table/vocabulary.ts` and in `test/fixtures.ts`'s `rowWpa3`). Arm 5 is reachable ONLY
 * through that fixture. A test claiming to exercise it against the ref-drive database would
 * be the phase's standing hazard in its structurally-unachievable shape -- green while
 * examining nothing -- so nobody should write one. The `null` arm is fixture-only for the
 * same reason: ref-drive holds no `security_class IS NULL` row either, and `rowNullSecurity`
 * exists to reach it.
 *
 * D-87 -- THE TWO ROWS BUILD-SPEC 8.2 DOES NOT COLOUR, and why they take what they take.
 * This is a RAISED SPEC GAP, decided in `06-CONTEXT.md`, not an assumption:
 *
 *   * `wpa3` takes `--color-success` -- the strongest class an AP can advertise; green
 *     here means "this is fine". It is deliberately NOT given transition mode's blue:
 *     that blue marks a NOTABLE configuration which still accepts WPA2 clients, not a
 *     better one, and colouring plain WPA3 the same would tell the operator the two
 *     configurations are equivalent when the whole point of the distinction is that they
 *     are not.
 *   * `unknown` takes `--color-neutral`, NOT amber. An unclassifiable privacy string is a
 *     property of the capture, not a danger. Amber would accuse 135 ref-drive networks of
 *     being open when nothing measured them as open -- which is CR-01/D-20's exact error
 *     (the integrity badge accusing seven files of a hash failure that could not have
 *     occurred), one phase later and in a new costume.
 *
 * `unknown` IS A REAL STORED VALUE, `null` IS AN ABSENCE. The two are never merged. The
 * grey `Unknown` chip says the engine classified this AP's privacy string and could not
 * place it; the ink-subtle dash says no class was recorded at all. 135 rows against 0.
 *
 * D-88 -- TWO VERBATIM HOOKS, both testable without reading a pixel. The visible text is
 * the PRESENTATION label from `securityLabel`; the engine's own value travels untouched
 * in `title` and in `data-security-class`, so a value on screen greps straight back to
 * `engine/ingest.py:27 security_class()`, which is what D-60 requires.
 *
 * D-89 -- NEVER HUE ALONE. All eight labels are pairwise distinct strings, so strip every
 * colour from the page and no chip becomes any other chip. `WEP` and `Open` -- the two
 * whose misreading costs an operator something -- additionally carry a glyph. The glyph
 * follows the shipped idiom exactly: a Unicode character in an `aria-hidden="true"` span
 * with the fact in the adjacent visible text, so a screen reader hears `WEP` and not
 * `cross WEP`. `✕` means danger and `!` means warning in every component in this system
 * (`IntegrityBadge`, `ErrorPanel`); that is not a coincidence to be undone. There is no
 * `frontend/src/icons/` directory and no SVG anywhere in this tree.
 *
 * D-90 -- the geometry in `SecurityChip.css` is `IntegrityBadge.css`'s verbatim, so the
 * two chips are the same object in two colours.
 *
 * T-06-24 -- THE TONE COMES FROM A FIXED LOOKUP TABLE, NEVER FROM THE WIRE VALUE. The
 * modifier class is keyed by the engine string through `SECURITY_TONE` below and an
 * unrecognised key falls to `neutral`. The value is never spliced into a class name and
 * never into a selector: React escapes an attribute VALUE, but a selector assembled from
 * one is outside React's protection entirely, and `security` sits in a hand-editable URL.
 */

import { securityLabel } from "../table/vocabulary.ts";
import { UnknownValue } from "./UnknownValue.tsx";
import "./SecurityChip.css";

/** `--color-*` tone suffix; drives the modifier class only, never the fact. */
type Tone = "neutral" | "danger" | "warning" | "success" | "data-blue";

/**
 * Engine value -> tone. A CLOSED table, and the only thing that may select a modifier
 * class. Keyed `Record<string, Tone>` rather than to `SECURITY_CLASSES` because an
 * arbitrary string can arrive from the URL (see `securityLabel`'s fallback), and the
 * index signature is honest about what can be looked up.
 */
const SECURITY_TONE: Record<string, Tone> = {
  wep: "danger",
  open: "warning",
  wpa: "success",
  wpa2: "success",
  wpa3: "success", // D-87
  wpa3_transition: "data-blue",
  enterprise: "data-blue",
  unknown: "neutral", // D-87
};

/**
 * The two glyphs, on the two classes whose misreading costs something (D-89). Every
 * other class carries no glyph at all -- eight glyphs would make the column noise and
 * would spend `✕` and `!` on facts that do not warrant them.
 */
const SECURITY_GLYPH: Record<string, string> = {
  wep: "✕",
  open: "!",
};

/**
 * The one glyph lookup (R-09-20): SecurityChip and the map legend both go through it, so the
 * table exists once. `Object.hasOwn` per WR-01 below: an inherited name has no glyph.
 */
export function securityGlyph(value: string): string | undefined {
  return Object.hasOwn(SECURITY_GLYPH, value) ? SECURITY_GLYPH[value] : undefined;
}

export function SecurityChip({ value }: { value: string | null }) {
  // ARM 9 -- the absence. FIRST, and it returns a different component, not a chip with
  // an empty label: an absence is not a ninth class. `UnknownValue`'s `title` is
  // REQUIRED by its own types (T-05-37), so an unexplained dash cannot compile.
  if (value === null) {
    return <UnknownValue title="no security class is recorded for this row" />;
  }

  // Unrecognised values fall to `neutral` and render themselves through `securityLabel`'s
  // `?? v` fallback. A hand-edited URL cannot reach this component -- rows come from the
  // API -- but a wire change could, and the honest rendering of an unknown string is the
  // string. Never `undefined`, never a crash, and never an invented class.
  //
  // `Object.hasOwn`, not `?? "neutral"` (WR-01). Both tables are object literals, so plain
  // indexing walks the prototype chain and an inherited member name is not nullish: the
  // `??` never fired, `SECURITY_TONE["toString"]` returned a FUNCTION, and the template
  // below interpolated `security-chip--function toString() { [native code] }` into the
  // class attribute -- a class name built from the value, which is exactly what T-06-24
  // above forbids. `SECURITY_GLYPH["valueOf"]` was the same shape one line down: not
  // `undefined`, so the glyph span mounted around a function. Latent today (`value` comes
  // from a row the engine wrote from a closed vocabulary, not from the URL) and fixed in
  // the same pass as `vocabulary.ts`, because a wire change is all it would take.
  const tone: Tone = Object.hasOwn(SECURITY_TONE, value)
    ? SECURITY_TONE[value]
    : "neutral";
  const glyph: string | undefined = securityGlyph(value);

  return (
    <span
      className={`security-chip security-chip--${tone}`}
      data-security-class={value}
      title={`security_class: ${value}`}
    >
      {glyph === undefined ? null : (
        // aria-hidden: the fact lives in the adjacent text, so a screen reader hears
        // `WEP` rather than `cross WEP`.
        <span className="security-chip__glyph" aria-hidden="true">
          {glyph}
        </span>
      )}
      <span className="security-chip__text">{securityLabel(value)}</span>
    </span>
  );
}
