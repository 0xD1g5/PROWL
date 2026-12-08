/**
 * `count` -- a whole-number figure rendered with thousands separators.
 *
 * UI-SPEC's font-stack section writes the summary metric values as `4`, `3,706`,
 * `87.2%`, so the grouping is part of the contract rather than a flourish. The stat
 * strip uses the same helper: two figures of the same kind rendered one grouped and
 * one not, in the same view, would read as two different kinds of figure.
 *
 * **It does not call `toLocaleString`, and that is the whole reason this exists rather
 * than an inline call.** `src/format/format.test.ts` records the measurement for
 * `rawMetres`: under a `de-DE` default locale `toLocaleString` renders `28990` as
 * `28.990` -- a period where the contract requires a comma, which a reader can take
 * for a decimal point. A figure whose meaning shifts by a factor of a thousand with
 * the viewer's locale is the same class of error as a timestamp that shifts with the
 * viewer's clock, and this project already refuses the second one.
 *
 * The parameter is `number`, NOT `number | null`, for the same reason `duration`'s is
 * (T-05-26): a null count must reach `UnknownValue` at the call site, and the
 * signature is what makes forgetting that a compile error rather than a review note.
 */
export function count(n: number): string {
  const whole = Math.round(n);
  const sign = whole < 0 ? "-" : "";
  return (
    sign + Math.abs(whole).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",")
  );
}

/**
 * A percentage to one decimal place: `87.2%`, and `0.0%` for a genuine zero.
 *
 * The decimal is never dropped. `0%` and `0.0%` carry the same value but not the same
 * precision claim, and every other percentage in this view shows a tenth.
 */
export function percent(n: number): string {
  return `${n.toFixed(1)}%`;
}
