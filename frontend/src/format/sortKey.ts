/**
 * D-12's list ordering: cards sort newest first by `local_start`.
 *
 * **The same trap as the renderer, in a second form.** `local_start` is NAIVE and in
 * the session's own clock; `ingested_utc` is AWARE UTC and in a different format
 * (`engine/ingest.py:109` writes `datetime.now(timezone.utc).isoformat()` ->
 * an ISO-8601 string with a six-digit microsecond fraction and a `+00:00` offset). The two are not lexicographically comparable
 * to each other, and `Date.parse` on the naive one would read it in the VIEWER's
 * zone -- which would let a list reorder itself depending on who is looking at it.
 * Both are therefore normalised to explicit epoch milliseconds.
 */

import type { SessionCard } from "../api/types.ts";

const LOCAL_START = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?/;

/**
 * A sort key in epoch milliseconds. Higher is newer; the list sorts descending.
 *
 * **This is an APPROXIMATION across two clocks, and D-12 accepts it as one.** A
 * session's local start time and its UTC ingest time are not on one line, so a card
 * that falls back to `ingested_utc` is placed by a timestamp that means something
 * different from its neighbours'. The fallback exists so the card "takes its place in
 * the ordering by the best timestamp available" -- NOT so the ordering is exact. It
 * is deliberately **not** sunk to the bottom and **not** visually marked: an unknown
 * start time is a missing `.meta`, not a lesser session.
 *
 * The local branch treats the digits at face value in a FIXED frame via `Date.UTC`.
 * That frame is not UTC in any meaningful sense -- it is just a consistent one -- and
 * nothing outside this function should read the returned number as an instant.
 */
export function sortKey(card: SessionCard): number {
  if (card.local_start) {
    const m = LOCAL_START.exec(card.local_start);
    if (m) {
      return Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +(m[6] ?? 0));
    }
    // A malformed local_start falls through to the same fallback an absent one takes,
    // rather than throwing: a list must still render when one card's metadata is bad.
  }

  if (card.ingested_utc) {
    // Aware -- it carries +00:00 -- so parsing it IS safe and is zone-independent.
    const parsed = Date.parse(card.ingested_utc);
    if (Number.isFinite(parsed)) return parsed;
  }

  // Neither timestamp is available or parseable. Returning NaN here would be the
  // real hazard: NaN compares false against everything, so a comparison sort leaves
  // such a card in an implementation-defined position -- D-12's "sunk to the bottom"
  // outcome arrived at by accident rather than by decision, and unstable between
  // renders. A finite, explicit floor is the honest answer: the card sorts last
  // because nothing is known about when it happened, and that is a decision.
  return 0;
}
