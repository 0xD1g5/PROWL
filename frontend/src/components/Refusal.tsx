/**
 * A failed read, rendered as what the server actually said.
 *
 * **Extracted from `routes/SessionList.tsx` (WR-06) so there is ONE of it.** D-17's
 * rule is that one shared component renders the API's refusal payload and that no
 * generic house apology exists anywhere in the frontend; a second copy of this dispatch
 * in the second route that needs it would be the first step away from that.
 * `PlaceholderPane` now reads its session, so it needs the same three arms.
 *
 * **The two forbidden phrases are not written in this file, and that is a 06-05 fix.**
 * This paragraph used to spell one of them out while forbidding it -- reviewed and
 * accepted in Phase 5 (`05-UI-REVIEW.md` line 123 names this exact line as the only
 * occurrence, in a comment) -- but it made `06-05-PLAN.md`'s threat register claim that
 * the phrases are "grep-enforced absent from `frontend/src`" FALSE at HEAD: a plain grep
 * over that tree returned 1, from here. `api/client.ts` and `ErrorPanel.tsx` were both
 * written later and both deliberately omit the words for exactly this reason, naming it
 * the measured IN-03 failure mode: a rule's own explanation must not trip the check
 * enforcing it. This file now follows its two neighbours. `Refusal.test.tsx` carries the
 * check itself, which did not previously exist anywhere in the repo.
 *
 * Three arms, because three different things can have happened and a renderer that
 * could not tell them apart would have to invent prose for at least one:
 *
 *  1. The API refused and explained itself — `{error, tier, operand}` through
 *     `ErrorPanel`, verbatim.
 *  2. Something answered with a body this client cannot read as a refusal (a proxy,
 *     a gateway page). The status and the bytes received are carried through
 *     `ErrorPanel` unaltered; nothing is written on their behalf.
 *  3. No answer arrived at all — the network is down, the dev server is not running.
 *     There is no status and there are no server words, so `ErrorPanel` would have to
 *     print `Refused · 0`. A plain sentence carrying the transport's own message is
 *     the honest shape, and it follows the precedent `UploadControl` set in 05-10.
 */

import { ApiError } from "../api/client.ts";
import { ErrorPanel } from "./ErrorPanel.tsx";
import "./Refusal.css";

export interface RefusalProps {
  /** Whatever the query layer rejected with. */
  error: unknown;

  /**
   * Supplied ONLY where retrying can succeed -- a GET that failed transiently.
   *
   * OPTIONAL since plan 06-05, and passed straight through to `ErrorPanel`, which has
   * treated it as optional since 05-10 and renders no action row when it is undefined.
   * The reasoning is `ErrorPanel`'s, unchanged and not re-derived: the identical request
   * cannot succeed the second time, so offering the button would be a lie about what the
   * operator can do and would spend their next minute proving it.
   *
   * `06-UI-SPEC.md` sections E and F are the callers that needed it. The network table's
   * 404 (no such session), 422 (`sort=essidd` -- retrying sends the same bad parameter)
   * and D-78 500 (the error radius is derived for every row, so the failure refuses the
   * session's whole table, every page and every ordering) all pass nothing. Each offers a
   * button that CAN change the outcome instead -- `Reset table settings`,
   * `Back to sessions`.
   *
   * The transport arm below has no retry affordance and this widening did not add one.
   * That was checked rather than overlooked; `Refusal.test.tsx`'s arm-3 case pins it.
   */
  onRetry?: () => void;

  /** The rendered node's DOM id, whichever arm renders (review WR-08). */
  id?: string;
}

export function Refusal({ error, onRetry, id }: RefusalProps) {
  if (error instanceof ApiError) {
    if (error.refusal !== null) {
      return (
        <ErrorPanel
          id={id}
          status={error.status}
          refusal={error.refusal}
          onRetry={onRetry}
        />
      );
    }
    if (error.body !== "") {
      return (
        <ErrorPanel
          id={id}
          status={error.status}
          refusal={{ error: error.body }}
          onRetry={onRetry}
        />
      );
    }
  }

  return (
    <p id={id} className="refusal-transport" data-testid="transport-failure" role="alert">
      {/* The transport's own words, or the value itself when whatever rejected was
          not an Error. Nothing is written here on the server's behalf. */}
      {error instanceof Error ? error.message : String(error)}
    </p>
  );
}
