/**
 * `useDebouncedValue(value, 250)` -- the one debounce in this application.
 *
 * **It applies to the search input ONLY (D-91).** The two selects and the hide-self
 * checkbox commit IMMEDIATELY: they are discrete choices from closed vocabularies, and
 * there is nothing to wait for. Waiting on a `<select>` would only delay a request the
 * operator has already finished asking for. Free text is different -- `NETGEAR` passes
 * through seven intermediate states, six of which are questions nobody asked, and each
 * one is a `GET /sessions/{id}/networks` against 3,706 rows.
 *
 * **250 ms is D-91's figure**, not a tuning knob discovered here.
 *
 * `setTimeout` in a `useEffect` with a cleanup that clears it, and nothing more. No
 * dependency is warranted for one input (`06-RESEARCH.md` § "Don't Hand-Roll"): the
 * hazard in a debounce is never the eight lines of code, it is the TEST HARNESS.
 *
 * ---------------------------------------------------------------------------
 * **THE HARNESS, MEASURED. RESEARCH assumption A1 is DISPROVEN -- do not re-derive it.**
 *
 * A1 claimed that `vi.useFakeTimers()` combined with
 * `userEvent.setup({advanceTimers: vi.advanceTimersByTime})` is the working combination
 * and that only a BARE `vi.useFakeTimers()` deadlocks `user-event`. Measured this
 * session at the installed versions (`@testing-library/user-event` 14.6.7,
 * `vitest` 4.1.11, `jsdom` 30.1.1), FIVE arms, one `await user.type(input, "AB")` each:
 *
 *     bare vi.useFakeTimers() + userEvent.setup()                      -> TIMED OUT 5010ms
 *     advanceTimers: vi.advanceTimersByTime                            -> TIMED OUT 5003ms
 *     advanceTimers: (ms) => vi.advanceTimersByTime(ms)                -> TIMED OUT 5010ms
 *     advanceTimers + delay: null                                      -> TIMED OUT 5003ms
 *     setup() called BEFORE vi.useFakeTimers()                         -> TIMED OUT 5004ms
 *     no fake timers at all (control)                                  -> PASSED
 *
 * So `advanceTimers` does not rescue it: **`user-event` and vitest's fake clock cannot
 * be reconciled here at all.** The five failures are vitest's own 5 s per-test
 * `testTimeout` firing, which is what turns a deadlock into a red test rather than a
 * hung run -- `vite.config.ts` sets no `testTimeout`, and raising it would delete that
 * tripwire.
 *
 * **The arm taken, therefore, is the plan's stated fallback:** drive the input with
 * `fireEvent.change(input, {target: {value: "..."}})` inside `act`, then
 * `act(() => vi.advanceTimersByTime(250))`. `fireEvent` issues no internal waits, so it
 * cannot deadlock against a fake clock -- measured PASSING in the same spike run.
 *
 * **This fallback is scoped to the debounce tests ONLY.** Every other interaction in
 * this phase (clicks, `selectOptions`, the checkbox) keeps `user-event`, because there
 * the realism of its event sequence is the point and no fake clock is involved.
 * `FilterBar.test.tsx` uses both, deliberately, and says so.
 * ---------------------------------------------------------------------------
 */

import { useEffect, useState } from "react";

export function useDebouncedValue<T>(value: T, delayMs: number): T {
  const [settled, setSettled] = useState<T>(value);

  useEffect(() => {
    const id = setTimeout(() => setSettled(value), delayMs);
    // The cleanup is the whole mechanism, not a tidiness measure. It runs before the
    // NEXT effect and on unmount, so a change inside the window cancels the pending
    // update rather than queueing a second one -- which is what makes a burst of N
    // keystrokes settle ONCE, on the LAST value, and what stops a timer outliving the
    // component that owns it.
    return () => clearTimeout(id);
  }, [value, delayMs]);

  return settled;
}
