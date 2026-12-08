/**
 * `UnknownValue` -- the project's single honesty primitive (D-09, UI-SPEC section 5).
 *
 * D-09's rule, verbatim: a `null` field renders as a dimmed `—` carrying a `title` that
 * says WHY it is unknown. **Never `0`, never blank, and never a value derived from a
 * different field.** A `0` duration asserts the drive took no time; a `local_start`
 * back-filled from the UTC value would tell the operator they drove at a time they did
 * not (T-03-36). Those are not cosmetic slips -- they are the UI stating something it
 * did not measure, which is the single failure this project exists to prevent.
 *
 * This is ONE shared component, not a pattern to re-implement per call site. A
 * re-implementation is a place the rule can be dropped quietly.
 *
 * WHICH FIELDS ACTUALLY REACH HERE -- measured during research against a real ingest,
 * not inferred from the type signature (UI-SPEC section 5's table):
 *
 *   | Field                                          | Arrives null? | Note                                   |
 *   |------------------------------------------------|---------------|----------------------------------------|
 *   | `start_utc`, `end_utc`, `local_start`, `duration_s` | YES      | the `.meta`-less session               |
 *   | `airodump_restarts`                            | YES, after D-19 | previously coalesced to a false `0` by `engine/ingest.py:109`; `backend/queries.py::session_meta` now returns `None` |
 *   | `gps_gaps`                                     | yes           |                                        |
 *   | `collector`                                    | **no**        | `engine/ingest.py:105` writes `'legacy airodump'` -- see `CollectorBadge`'s non-version variant (D-21) |
 *   | `tz_offset_min`                                | **no**        | never observed null                    |
 *
 * The two "no" rows still get handled branches at their call sites. A field that cannot
 * be null today is not a field that cannot be null tomorrow, and the cost of the branch
 * is a line.
 *
 * `title` is REQUIRED by this component's own types -- see `UnknownValueProps`. An
 * `UnknownValue` with no reason must not compile, so an unexplained unknown cannot reach
 * the screen (T-05-37). The reason is specific: `"no .meta in this session folder"`, not
 * `"unknown"`.
 */

import "./UnknownValue.css";

export interface UnknownValueProps {
  /**
   * Why this value is unknown. **Required, deliberately not optional.** Making it
   * optional would let a call site render a bare `—` that says nothing about its own
   * cause, which is the honesty rule with its content removed. The type is the
   * enforcement mechanism; there is no runtime check and none is needed, because
   * `npm --prefix frontend run typecheck` is a build gate.
   */
  title: string;

  /**
   * Overrides the screen-reader text. Defaults to `title`, so a screen reader hears the
   * CAUSE ("no .meta in this session folder") rather than "em dash", which carries no
   * fact at all.
   */
  ariaLabel?: string;
}

export function UnknownValue({ title, ariaLabel }: UnknownValueProps) {
  return (
    // `role="img"` is what makes `aria-label` authoritative on a span: without a role,
    // aria-label on a generic element is not reliably exposed by assistive technology,
    // and the reason would be silently dropped for exactly the users who most need it.
    <span className="unknown" title={title} aria-label={ariaLabel ?? title} role="img">
      —
    </span>
  );
}
