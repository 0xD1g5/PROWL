/**
 * `useDebouncedValue` -- single-update semantics and unmount safety.
 *
 * **Every assertion here counts UPDATES, not final values.** A per-character
 * implementation -- no debounce at all -- also ends at `NETGEAR`, so an assertion on
 * the settled value alone passes against the exact defect the hook exists to prevent.
 * The probe below publishes each settled value through a spy in an effect keyed on that
 * value, so the spy's call list IS the update sequence.
 *
 * The file is `.ts` rather than `.tsx` deliberately, following `api/queries.test.ts`:
 * the only markup needed is a one-input probe, and `createElement` keeps the module in
 * the same extension as the code it tests.
 *
 * **The harness is the fallback arm, and the measurement that chose it is recorded in
 * `useDebouncedValue.ts`'s docstring rather than repeated here.** In one line: `await
 * user.type(...)` deadlocks against vitest's fake clock in all five configurations
 * tried, including the `advanceTimers` one RESEARCH assumed would work, so the input is
 * driven with `fireEvent.change` inside `act`. `fireEvent` issues no internal waits.
 */

import { createElement, useEffect, useState } from "react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useDebouncedValue } from "./useDebouncedValue.ts";

/** D-91's figure, written once so no assertion below carries a bare 250. */
const DELAY_MS = 250;

/**
 * A one-input probe that publishes every SETTLED value.
 *
 * The effect is keyed on the debounced value alone, so it fires exactly once per
 * settled update and never on a keystroke that the debounce swallowed.
 */
function Probe({ onSettle }: { onSettle: (value: string) => void }) {
  const [typed, setTyped] = useState("");
  const settled = useDebouncedValue(typed, DELAY_MS);
  useEffect(() => {
    onSettle(settled);
  }, [settled, onSettle]);
  return createElement("input", {
    "aria-label": "probe",
    value: typed,
    onChange: (event: { target: { value: string } }) => setTyped(event.target.value),
  });
}

/** One keystroke. `fireEvent` inside `act` -- see the harness note above. */
function typeInto(input: HTMLElement, value: string) {
  act(() => {
    fireEvent.change(input, { target: { value } });
  });
}

function advance(ms: number) {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
}

describe("useDebouncedValue (D-91: 250 ms, search input only)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("returns the initial value immediately, with no clock advance at all", () => {
    const settle = vi.fn();
    render(createElement(Probe, { onSettle: settle }));

    // No `advance()` call precedes this. The hook seeds its state FROM the value, so a
    // first paint never shows a stale or empty reading while a timer runs.
    expect(settle.mock.calls.map((call) => call[0])).toEqual([""]);
    expect(vi.getTimerCount()).toBe(1);
  });

  it("settles ONCE on the last value across a seven-keystroke burst, not once per character", () => {
    const settle = vi.fn();
    render(createElement(Probe, { onSettle: settle }));
    const input = screen.getByLabelText("probe");
    settle.mockClear();

    // `NETGEAR` character by character. Six of these seven intermediate states are
    // questions nobody asked, and each would otherwise be a request against 3,706 rows.
    const keystrokes = ["N", "NE", "NET", "NETG", "NETGE", "NETGEA", "NETGEAR"];
    for (const value of keystrokes) typeInto(input, value);
    expect(keystrokes).toHaveLength(7); // the burst is a burst; guard the guard

    // Nothing has settled yet: the window has not closed once.
    expect(settle).not.toHaveBeenCalled();

    advance(DELAY_MS);

    // THE ASSERTION THAT MATTERS: one update, carrying the LAST value. A per-character
    // implementation produces seven entries and also ends at `NETGEAR`.
    //
    // MEASURED, and worth knowing before trusting this row too far: this assertion is
    // BLIND to a MISSING CLEANUP. With the effect's cleanup removed, all seven timers
    // survive and fire inside one `act`, React batches the seven `setSettled` calls, and
    // the probe's effect still sees one settled value -- so this test stays GREEN against
    // that defect. The `getTimerCount` assertions in the two tests below are what catch
    // it. What THIS row catches is the other defect: no debounce at all.
    expect(settle).toHaveBeenCalledTimes(1);
    expect(settle.mock.calls.map((call) => call[0])).toEqual(["NETGEAR"]);
  });

  it("does not settle early: at 249 ms nothing has fired, at 250 ms exactly one has", () => {
    const settle = vi.fn();
    render(createElement(Probe, { onSettle: settle }));
    const input = screen.getByLabelText("probe");
    settle.mockClear();

    typeInto(input, "cafe");
    advance(DELAY_MS - 1);
    expect(settle).not.toHaveBeenCalled();

    advance(1);
    expect(settle).toHaveBeenCalledTimes(1);
    expect(settle).toHaveBeenCalledWith("cafe");
  });

  it("each new keystroke RESTARTS the window rather than queueing a second update", () => {
    const settle = vi.fn();
    render(createElement(Probe, { onSettle: settle }));
    const input = screen.getByLabelText("probe");
    settle.mockClear();

    typeInto(input, "ca");
    advance(200); // 50 ms short
    expect(settle).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(1);

    typeInto(input, "cafe");
    advance(200); // 400 ms have now elapsed in total, but only 200 since the last key
    expect(settle).not.toHaveBeenCalled();

    advance(50);
    expect(settle).toHaveBeenCalledTimes(1);
    expect(settle).toHaveBeenCalledWith("cafe");
    // And the first window's timer did not survive to fire a second, stale update.
    advance(DELAY_MS * 4);
    expect(settle).toHaveBeenCalledTimes(1);
  });

  it("unmounting inside the window fires no update and leaks no timer", () => {
    const settle = vi.fn();
    const { unmount } = render(createElement(Probe, { onSettle: settle }));
    const input = screen.getByLabelText("probe");
    settle.mockClear();

    typeInto(input, "cafe");
    // Positive control: the timer this test is about to assert the absence of does in
    // fact exist before the unmount. Without this, `getTimerCount() === 0` below would
    // pass against a hook that never set a timer at all.
    //
    // Deliberately `>= 1` and NOT `=== 1`. Measured: against a hook whose effect
    // returns no cleanup, an exact `1` here reddens FIRST (`expected 2 to be 1`) and the
    // post-unmount assertion below -- the one this test is named for -- is never
    // reached. The loose floor keeps the positive control a control and leaves the leak
    // itself to be caught by the assertion that describes it.
    expect(vi.getTimerCount()).toBeGreaterThanOrEqual(1);

    unmount();

    // The cleanup cleared it. A leaked timer would still be pending here and would
    // call `setSettled` on an unmounted component when the clock moved.
    expect(vi.getTimerCount()).toBe(0);

    advance(DELAY_MS * 4);
    expect(settle).not.toHaveBeenCalled();
  });
});
