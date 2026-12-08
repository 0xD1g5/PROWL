/**
 * `Skeleton` -- an INITIAL load, in the shape of the content that is coming.
 *
 * Two geometries: the session list's cards (`05-UI-SPEC.md`, "Loading States") and the
 * network table's rows (`06-UI-SPEC.md` section A). Both props that select between them
 * are OPTIONAL AND DEFAULTED so `routes/SessionList.tsx:77` and its aria-label assertion
 * are untouched by the widening -- see the props below, which name the call site and the
 * test.
 *
 * Skeletons rather than a spinner, because the layout is known before the data is and
 * a skeleton avoids the jump. The blocks are sized at the session card's real
 * dimensions for the same reason.
 *
 * **A REFETCH MUST NOT RENDER THIS.** UI-SPEC's rule: refetches triggered by
 * invalidation -- which is what an upload's success does to `/sessions` and
 * `/summary` -- do NOT clear the list to skeletons. Stale cards stay visible at 0.6
 * opacity until fresh data lands, so the operator never watches their sessions vanish
 * mid-upload and wonders whether the ingest destroyed them. Plan 05-12 wires that
 * behaviour on the route (TanStack Query distinguishes `isPending` from `isFetching`,
 * and this component belongs only to the first). The note lives here as well as there
 * so a later reader of the route cannot "simplify" the two states into one without
 * meeting the rule.
 */

import "./Skeleton.css";

export interface SkeletonProps {
  /** Placeholder blocks to draw. Three by default, per UI-SPEC. */
  count?: number;

  /**
   * What a screen reader hears while this is on screen.
   *
   * **THE DEFAULT IS LOAD-BEARING.** `routes/SessionList.tsx:77` renders
   * `<Skeleton count={3} />` and passes no label, and
   * `components/SummaryRow.test.tsx`'s "is hidden from assistive technology and
   * announces loading once" case asserts `aria-label === "Loading sessions"` on exactly
   * that call. Removing this default, or changing the string, breaks a shipped view
   * that was UI-reviewed at 6/6 and both of those. `06-UI-SPEC.md` section A specified
   * the default for that reason. The network table passes `Loading networks`.
   */
  label?: string;

  /**
   * Which geometry the blocks take. `"cards"` -- the default, and again load-bearing
   * for `SessionList.tsx:77` -- draws the session card's real rendered height.
   * `"rows"` draws table rows at `--table-row-h` for `06-UI-SPEC.md` section A.
   *
   * A variant and not a `height` prop, because the whole reason these blocks exist is
   * that they match a REAL rendered height the stylesheet already knows; a caller
   * passing a number would be the second place that height lives.
   */
  variant?: "cards" | "rows";
}

export function Skeleton({
  count = 3,
  label = "Loading sessions",
  variant = "cards",
}: SkeletonProps) {
  return (
    // aria-busy plus a single aria-label, so a screen reader hears the label once
    // rather than announcing N empty boxes. The blocks themselves carry no text and no
    // role.
    //
    // `cards` adds NO modifier class, so the default render's className is exactly
    // `skeleton` -- the session list's markup is byte-identical to before this prop
    // existed, which is what SummaryRow.test.tsx's defaults case asserts.
    <div
      className={`skeleton${variant === "rows" ? " skeleton--rows" : ""}`}
      data-testid="skeleton"
      aria-busy="true"
      aria-label={label}
    >
      {Array.from({ length: count }, (_, i) => (
        <div key={i} className="skeleton__block" />
      ))}
    </div>
  );
}
