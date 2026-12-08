/**
 * Render `SessionCard.duration_s` as `1h 57m` (D-10).
 *
 * Never `107 minutes` and never `1:47:00` -- the second is a clock time wearing a
 * duration's clothes, and an operator scanning a list of drives should not have to
 * work out which they are looking at.
 */

/**
 * Format a number of seconds as `Hh Mm`.
 *
 * **The parameter is `number`, NOT `number | null`, and that is a mitigation rather
 * than a convenience (T-05-26).** A null `duration_s` means nothing recorded how long
 * the drive took; rendering it as `0h 0m` would be the card asserting the drive took
 * no time, which is D-55's invented value in the one place an operator would believe
 * it. The caller renders `UnknownValue` for null, and this signature is what makes
 * that a compile error to forget rather than a code review item.
 *
 * A zero that DOES arrive here is a derived zero -- a session whose recorded start
 * and end coincide -- and `0h 0m` is the honest rendering of it.
 *
 * Minutes TRUNCATE rather than round: 3599s is 59.98 minutes, and rounding it would
 * render `1h 0m` for a drive that never reached an hour.
 */
export function duration(seconds: number): string {
  const whole = Math.floor(seconds);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  return `${hours}h ${minutes}m`;
}
