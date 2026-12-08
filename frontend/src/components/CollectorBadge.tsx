/**
 * `CollectorBadge` -- UI-SPEC section 3(b) (D-21). **Three branches in order, with the
 * catch-all LAST.**
 *
 * | # | Variant     | Condition                         | Rendering                                        |
 * |---|-------------|-----------------------------------|--------------------------------------------------|
 * | 1 | Unknown     | `collector` is `null`             | `UnknownValue`. **Currently unreachable.**       |
 * | 2 | Non-version | `collector === "legacy airodump"` | no fill, 1px dashed, italic sans, ink-muted      |
 * | 3 | Version     | any other string (catch-all)      | neutral-tint fill, mono, solid                   |
 *
 * WHY BRANCH 1 IS UNREACHABLE AND STAYS ANYWAY. `engine/ingest.py:105` writes the
 * literal string `'legacy airodump'` when a session folder has no `.meta`, so
 * `collector` is **never `null`** in practice and this branch is dead code TODAY. It is
 * marked unreachable here, naming that engine line as the reason, so a later reader does
 * not delete it as dead or -- worse -- mistake it for a live path and reason about the
 * unknown state as something operators actually see. It stays because the field is typed
 * `str | None` on the wire (`backend/schemas.py`, mirrored in `src/api/types.ts`), and a
 * future collector, a future migration, or a hand-edited database can all produce it.
 * The engine itself is frozen by D-37 and is read here, never edited.
 *
 * WHY 'legacy airodump' IS NOT THE UNKNOWN STATE. The string is arguably truthful -- the
 * format IS legacy airodump output -- so mapping it to `—` would DISCARD a real
 * classification and tell the operator less than the data knows. But it is **not a
 * collector version**, and rendering it in the same mono version chrome would invite the
 * operator to read it as one. Hence a third, visually distinct variant.
 *
 * WHY DASHED, UNFILLED, ITALIC SANS. `--font-mono` is this system's reserved signal for
 * *a figure you can compare or verify* -- ratios, counts, BSSIDs, coordinates. A
 * classification is not one of those, so the non-version variant is deliberately NOT
 * mono. The distinction survives with all colour removed, carried by border style
 * (dashed vs solid), fill (none vs tinted) and typeface (italic sans vs mono) -- the
 * Never Hue Alone rule (T-05-35).
 *
 * XSS: `collector` is server-controlled text and is rendered as a React text child,
 * which React escapes. React's raw-HTML injection prop appears nowhere under
 * `frontend/src`, and a repo-wide grep enforces that (T-05-36). This comment
 * deliberately does NOT spell the prop's name out -- the text documenting a rule must
 * not trip the check enforcing it, the same precedent tokens.css and Button.css
 * already follow for the focus-outline scan.
 */

import { UnknownValue } from "./UnknownValue.tsx";
import "./CollectorBadge.css";
import { CaptureText } from "./CaptureText.tsx";

export function CollectorBadge({ collector }: { collector: string | null }) {
  // BRANCH 1 -- UNREACHABLE TODAY. See engine/ingest.py:105, quoted in the doc comment
  // above: the engine substitutes 'legacy airodump' rather than leaving this null.
  // Defensive, deliberate, and not to be deleted as dead code.
  if (collector === null) {
    return <UnknownValue title="no collector recorded for this session" />;
  }

  // BRANCH 2 -- the engine's own default classification. Not a version, not unknown.
  if (collector === "legacy airodump") {
    return (
      <span
        className="collector-badge collector-badge--classification"
        title="no .meta was present; the capture was classified by format"
      >
        {collector}
      </span>
    );
  }

  // BRANCH 3 -- the catch-all, LAST. A real collector version string from the `.meta`.
  // D-370: the version string was read from a capture's .meta -- isolated, escaped text.
  return (
    <span className="collector-badge collector-badge--version">
      <CaptureText text={collector} />
    </span>
  );
}
