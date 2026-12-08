/**
 * Render `SessionCard.distance_driven_m` in miles, keeping the measured metres (D-10).
 *
 * Units are imperial for distance per D-10, but the engine measures and stores
 * METRES, and a converted-and-rounded figure is the only one the card shows. So
 * {@link rawMetres} exists beside {@link miles} and the card puts it in a `title`:
 * the SI value the engine actually computed is always one hover away from the
 * derived one, and no reader has to trust a rounding they cannot check.
 */

/** Exactly, by definition. Not 1609 and not 1600. */
const METRES_PER_MILE = 1609.344;

/**
 * Format metres as miles to one decimal place: `18.0 mi`.
 *
 * **`0` renders `0.0 mi`, and that is deliberate.** `distance_driven_m: 0.0` is a
 * DERIVED zero -- a haversine sum over fewer than two GPS fixes, which is a sum over
 * an empty set of segments -- and it is a real answer. It is NOT one of D-09's
 * unknowns and must not render as the dimmed em-dash; conflating the two would say
 * "we don't know how far you drove" about a session where we do know, and the answer
 * is nothing measurable.
 *
 * Takes `number`, not `number | null`, for the reason `duration` does (T-05-26).
 */
export function miles(metres: number): string {
  return `${(metres / METRES_PER_MILE).toFixed(1)} mi`;
}

/**
 * Format the raw metre value with thousands separators, for the `title`: `28,990 m`.
 *
 * **Grouped explicitly rather than via `Number.prototype.toLocaleString()`.** That
 * method is locale-sensitive: under a `de-DE` default it renders `28990` as
 * `"28.990"` -- a period where the spec requires a comma, and, far worse, a string a
 * reader can take for a decimal point. A figure whose meaning changes by a factor of
 * a thousand depending on the viewer's locale is the same class of error as a
 * timestamp that changes with the viewer's clock. The grouping is therefore computed
 * here and depends on nothing outside this function. It also keeps the offline
 * constraint trivially satisfied: no `Intl` locale data is consulted at all.
 */
export function rawMetres(metres: number): string {
  const whole = Math.round(metres);
  const sign = whole < 0 ? "-" : "";
  const digits = Math.abs(whole).toString();
  const grouped = digits.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${sign}${grouped} m`;
}
