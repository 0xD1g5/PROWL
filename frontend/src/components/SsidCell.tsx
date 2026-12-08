/**
 * `SsidCell` -- 06-UI-SPEC section 6 (TBL-03, D-83, D-86, D-67). **The one cell in this
 * table where the wire carries THREE states and the renderer must keep all SIX resulting
 * combinations apart.**
 *
 * THE GLYPH IS DRIVEN BY `hidden`. THE TEXT IS DRIVEN BY `essid`. They are read
 * INDEPENDENTLY, which is why the table below has six rows and not three.
 *
 * | # | `essid`   | `hidden` | Renders                                   | `data-essid-state` | ref-drive rows |
 * |---|-----------|----------|-------------------------------------------|--------------------|------------|
 * | 1 | non-empty | `false`  | the name verbatim, `--color-ink`          | `named`            | 2,449      |
 * | 2 | non-empty | `true`   | the name verbatim **plus** the glyph      | `named`            | **0**      |
 * | 3 | `""`      | `false`  | the placeholder in `--color-ink-muted`    | `blank`            | **0**      |
 * | 4 | `""`      | `true`   | the placeholder **plus** the glyph        | `blank`            | 1,254      |
 * | 5 | `null`    | `false`  | `UnknownValue`'s dimmed dash              | `absent`           | **0**      |
 * | 6 | `null`    | `true`   | the dash **plus** the glyph               | `absent`           | **0**      |
 *
 * **FOUR OF THE SIX HOLD ZERO ROWS ON REF-DRIVE** -- rows 2, 3, 5 and 6, measured
 * 2026-09-29 against a fresh ingest (06-RESEARCH Measurement 2, restated in
 * `test/fixtures.ts`). So does the literal-placeholder disambiguation below. Only rows 1
 * and 4 are ref-drive-backed. Those four arms are reachable ONLY through `rowNamedHidden`,
 * `rowBlankNotHidden`, `rowAbsentEssid` and `rowAbsentEssidHidden`, and a test claiming
 * to exercise them against the ref-drive database would be the phase's standing hazard in
 * its structurally-unachievable shape: green while examining nothing.
 *
 * WHY THE FOUR ZERO-ROW ARMS STAY, NAMED SO NOBODY DELETES THEM AS DEAD CODE. This
 * follows `CollectorBadge.tsx`'s precedent verbatim -- that component keeps a branch the
 * engine cannot currently produce and says in a comment why it is not dead. Here the
 * reason is stronger: the four are not merely legal on the wire, they are the four the
 * schema was WIDENED to preserve. `backend/schemas.py::NetworkRow` spends four
 * paragraphs on it (D-67). Deleting arm 5 or 6 -- "no ref-drive row has a null ESSID" -- is
 * exactly the collapse D-83 forbids, and it would arrive silently, because the two
 * ref-drive-backed arms would still be green.
 *
 * **`null` IS NEVER MERGED INTO THE PLACEHOLDER.** 1,254 of ref-drive's 3,706 APs carry a
 * real empty string alongside `hidden = 1` -- a MEASURED, POPULATED state, the AP
 * broadcast a blank name and the capture says so. `null` means no name is recorded for
 * the row AT ALL. Those are two different facts about a capture and the model refused to
 * coalesce them precisely so they would reach this component apart. Collapsing them here
 * throws away at the last layer what the schema was widened to keep, and it makes the UI
 * state something it did not measure -- the single failure this project exists to
 * prevent (T-06-31).
 *
 * WHY THERE IS NO SWITCH OVER A COMBINED KEY. A single `switch` over some
 * `${essid}:${hidden}` shape is how `null` gets folded into the blank arm: the two
 * collapse the moment one expression has to answer for both fields. The state helper
 * below reads `essid` and NOTHING ELSE; the glyph reads `hidden` and nothing else. That
 * separation is the mechanism, not a style preference.
 *
 * THE PLACEHOLDER IS AT `--color-ink-muted`, A REAL NAME AT `--color-ink`. That
 * difference is the whole reason D-67 refused to let the server substitute a placeholder
 * string: an AP genuinely broadcasting those eight characters, `hidden: false`, reaches
 * the `named` arm at full ink and is therefore distinguishable from one that was blank.
 * ref-drive holds **0** such rows; `rowLiteralHiddenName` is the only way to see it.
 *
 * THE GLYPH IS ALWAYS PAIRED WITH CLIP-HIDDEN TEXT. `∅` sits in an `aria-hidden="true"`
 * span -- the shipped idiom (`IntegrityBadge`, `SecurityChip`, `ErrorPanel`) -- and is
 * accompanied by a `.visually-hidden` phrase. That pairing is not decoration: in arm 2
 * the word "hidden" appears in NO visible text whatsoever, so a screen-reader user would
 * otherwise lose the fact entirely. `.visually-hidden` clips rather than removing, so the
 * text stays in the accessibility tree (the shared utility added in 06-01).
 *
 * D-86 -- THE `self` TAG IS UNCONDITIONAL. The tag says what the row IS; the toggle says
 * what the view CONTAINS. This component therefore takes no toggle prop and must not:
 * coupling them is precisely how the tag would vanish from a view that is showing the
 * operator's own kit. 8 ref-drive rows carry `is_self`.
 *
 * D-86 -- `locally_admin` RENDERS NOTHING AT ALL, and its absence is a decision rather
 * than an omission. It is the first half of the randomized-MAC story -- the `rand` tag,
 * the "randomized" vendor and the suppressed probes -- that BUILD-SPEC 8.2 places in the
 * expanded row, which is Phase 7's. Shipping the tag alone would ship half a disclosure:
 * an operator would see a row flagged randomized with nothing in the UI explaining what
 * follows from it. The field is destructured nowhere below, so there is no render path to
 * remove later, only this paragraph to read.
 *
 * T-06-28 -- XSS. **ESSIDs are attacker-authored**: anyone can name an access point, and
 * this is the one cell that renders one verbatim, both as a text child and inside a
 * `title`. Both are React-escaped, and React's raw-HTML injection prop appears nowhere
 * under `frontend/src` (grep-enforced; this comment deliberately does not spell the
 * prop's name out, the precedent `CollectorBadge`, `tokens.css` and `Button.css` already
 * follow -- the text documenting a rule must not trip the check enforcing it). ref-drive
 * carries ZERO ESSIDs containing `<` or `>`, so `rowEssidScriptPayload` is the only way
 * this defence is testable at all.
 *
 * D-371 (Phase 14) -- the six-state contract above is UNCHANGED. Only the named arm's
 * text and `title` route through the capture-text boundary: the text becomes
 * `<CaptureText>` (bdi isolation, visible escape tokens) and the `title` takes
 * `escapeCapture`, since an attribute cannot hold elements. The blank and absent arms are
 * untouched.
 *
 * T-06-29 -- `data-essid-state` TAKES ONE OF THREE FIXED STRINGS computed here, never a
 * wire value. No class name and no selector is built from `essid`.
 */

import { CaptureText } from "./CaptureText.tsx";
import { UnknownValue } from "./UnknownValue.tsx";
import { escapeCapture } from "../format/captureText.ts";
import "./SsidCell.css";

/** The three `essid` wire states, as a closed set. Never a value from the wire. */
export type EssidState = "named" | "blank" | "absent";

export interface SsidCellProps {
  /**
   * The ESSID exactly as `backend/schemas.py::NetworkRow` carries it. **Three states,
   * all three required to be spelled out by the caller** -- there is no `?` and no
   * default here, mirroring `api/types.ts`'s standing rule, because an optional marker
   * would let a caller hand this cell `undefined` and have it coalesce into one of the
   * three branches unnoticed.
   */
  essid: string | null;
  /** The capture's own hidden flag. Drives the GLYPH and nothing else. */
  hidden: boolean;
  /** D-86. Drives the `self` tag, unconditionally. Named for the wire field. */
  is_self: boolean;
}

/**
 * `essid` -> state. Reads `essid` and NOTHING else -- no `hidden`, no second field. The
 * order is empty-string BEFORE the catch-all so a blank name cannot fall through into
 * `named` and render as nothing at all.
 */
function essidState(essid: string | null): EssidState {
  // ARM A -- the absence. FIRST and separate, never folded into the blank test: as a
  // clause inside another condition a later "tidy" deletes it silently and restores
  // exactly the merge D-67 widened the schema to prevent. ref-drive: 0 rows. NOT dead code.
  if (essid === null) return "absent";
  // ARM B -- the measured empty string. 1,254 ref-drive rows.
  if (essid === "") return "blank";
  // ARM C -- the catch-all, LAST. Includes an AP literally broadcasting the placeholder
  // text, which is the disambiguation case and belongs here at full ink. ref-drive: 0 rows.
  return "named";
}

export function SsidCell({ essid, hidden, is_self }: SsidCellProps) {
  const state: EssidState = essidState(essid);

  return (
    <span className="ssid-cell" data-essid-state={state}>
      {/* The glyph is a function of `hidden` ALONE -- outside the text branches, so no
          edit to the text can take it with it. Its clip-hidden partner is what carries
          the fact to a screen reader in the named+hidden rows. */}
      {hidden ? (
        <>
          <span className="ssid-cell__glyph" aria-hidden="true">
            ∅
          </span>
          <span className="visually-hidden">hidden SSID</span>
        </>
      ) : null}

      {state === "absent" ? (
        <UnknownValue title="no ESSID is recorded for this row" />
      ) : state === "blank" ? (
        <span
          className="ssid-cell__name ssid-cell__name--placeholder"
          title="this AP broadcast an empty ESSID"
        >
          {"<hidden>"}
        </span>
      ) : essid !== null ? (
        // `title` carries the full name because the cell truncates with an ellipsis; it
        // discloses nothing the cell is not already showing (T-06-30). `essid` is
        // non-null in this branch by construction, and the cast is avoided by reading
        // the prop through the same nullable type React escapes either way.
        <span className="ssid-cell__name" title={escapeCapture(essid)}>
          <CaptureText text={essid} />
        </span>
      ) : null}

      {/* D-86. No condition here mentions any view-level control, and none may. */}
      {is_self ? (
        <span
          className="ssid-cell__tag"
          data-is-self="true"
          title="this AP was recorded as the collector's own kit"
        >
          self
        </span>
      ) : null}
    </span>
  );
}
