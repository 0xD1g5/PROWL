/**
 * `FilterBar` -- the debounce, both complete vocabularies, the back-to-default path and
 * D-94's default.
 *
 * **TWO HARNESSES, DELIBERATELY, and the reason is measured rather than stylistic.**
 * The debounce block runs on vitest's fake clock and drives the input with
 * `fireEvent.change` inside `act`. RESEARCH assumption A1 -- that
 * `userEvent.setup({advanceTimers: vi.advanceTimersByTime})` reconciles `user-event`
 * with fake timers -- was DISPROVEN by plan 06-11 Task 1's spike: five configurations
 * were tried and every one deadlocked at vitest's 5 s per-test timeout, including the
 * `advanceTimers` one. The measurement table is in `hooks/useDebouncedValue.ts`'s
 * docstring. `fireEvent` issues no internal waits, so it cannot deadlock against a fake
 * clock.
 *
 * Every OTHER interaction here -- `selectOptions`, the checkbox, the clear button --
 * keeps `user-event` on REAL timers, because there the realism of its event sequence is
 * the point and no clock is involved.
 *
 * **The expected option labels below are written OUT BY HAND from `06-UI-SPEC.md`'s chip
 * table, and this file never reads the vocabulary module's label map.** A matrix derived
 * from the map it checks is two consistently-blind sets, which is the exact failure mode
 * recorded from Phase 3's census: relabel a class in the module and both the component
 * and the "expected" table move together, green throughout. The ordered VALUE list is
 * tied to `SECURITY_CLASSES` on purpose -- that is the closed vocabulary the component
 * must offer in full -- but the words the operator reads are pinned independently.
 *
 * **Absence assertions are scoped to a `data-*` node, never to a container's whole text**
 * (Pitfall 4). The active-filter line is addressed by `data-testid="filter-bar-active"`,
 * and that same selector is asserted PRESENT in this file, so the absence row cannot pass
 * over a component that never renders the line at all.
 *
 * **No `>` combinator appears in any selector here.** Measured in plan 06-10:
 * `container.querySelector("[data-x] > *")` returns the node for the FIRST such render
 * within a test and `null` for every later one. This file renders the same wrapper
 * several times per test.
 */

import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { FilterBar } from "./FilterBar.tsx";
import { DEFAULT_TABLE_STATE } from "../format/tableState.ts";
import type { TableState } from "../format/tableState.ts";
import { BANDS, SECURITY_CLASSES } from "../table/vocabulary.ts";
import { PQC_BUCKETS } from "../table/pqcVocabulary.ts";
// This file's own source, for the import-surface assertion below. `?raw` is text, so
// nothing is executed twice; `src/vite-env.d.ts` declares the form.
import ownSource from "./FilterBar.test.tsx?raw";
// The stylesheets as TEXT, for the 07-07 census. jsdom applies no stylesheet and `vite
// build` does not resolve custom properties, so reading the file is the only gate that
// opens it.
import filterBarCssRaw from "./FilterBar.css?raw";
import tokensCssRaw from "../styles/tokens.css?raw";

/**
 * The probe switch's props for every render that is not ABOUT the switch (07-07). The
 * prop is required, so each render names it; a no-op `onChange` here is correct because
 * those tests assert nothing about the switch.
 */
const PROBE_DEFAULT = { revealed: true, onChange: () => {} };

/** D-91's figure, so no assertion below carries a bare 250. */
const DEBOUNCE_MS = 250;

/**
 * The eight security options the operator must be offered, `[value, label]`.
 *
 * Hand-written from the UI-SPEC chip table. `unknown` is the LAST row and it is the
 * whole of D-92: it is a REAL stored value on 145 of ref-drive's 3,706 networks (and `band`
 * `unknown` on 85 more), so a vocabulary that read "unknown means unset" and dropped it
 * would leave 230 networks unreachable through this bar and the operator's filtered
 * counts would silently stop summing to 3,706.
 */
const EXPECTED_SECURITY_OPTIONS: Array<[string, string]> = [
  ["wep", "WEP"],
  ["open", "Open"],
  ["wpa", "WPA"],
  ["wpa2", "WPA2"],
  ["wpa3", "WPA3"],
  ["wpa3_transition", "WPA3-transition"],
  ["enterprise", "Enterprise"],
  ["unknown", "Unknown"],
];

/** The three band options. `Unknown` for the same reason and for 85 measured rows. */
const EXPECTED_BAND_OPTIONS: Array<[string, string]> = [
  ["2.4", "2.4 GHz"],
  ["5", "5 GHz"],
  ["unknown", "Unknown"],
];

/**
 * The default options' visible copy, so no test reaches for the sentinel's value.
 *
 * Named `..._OPTION_TEXT` and NOT `..._LABEL`, which is not a style preference: the
 * criterion proving this file writes its label table independently is a grep for the
 * vocabulary module's label-map identifier, and the obvious name for these two carries
 * that identifier as a SUBSTRING -- scoring 5 against a file that never reads the map.
 * Same shape as 06-03's `wpa3` inside `wpa3_transition`. The stronger proof of the same
 * property is the import-list assertion below.
 */
const ALL_SECURITY_OPTION_TEXT = "All security classes";
const ALL_BANDS_OPTION_TEXT = "All bands";

/**
 * The ten TableState fields (eight D-82 API parameters, 07.2's `pqc` filter (D-162), and
 * the display-only `hide`, 06.1 D-98). An eleventh field would be a new capability, not a
 * refactor.
 */
const TABLE_STATE_KEYS = [
  "band",
  "dir",
  "hide",
  "hideSelf",
  "page",
  "pqc",
  "q",
  "security",
  "size",
  "sort",
];

/**
 * The route's own shape: the bar is handed a state and publishes a whole new one, which
 * the holder adopts. Driving a CONTROLLED `<select>` back to its default requires the
 * adoption step -- without it the select never leaves its first value and the
 * back-to-default path, the phase's highest-risk defect, would be untestable.
 */
function Harness({
  initial,
  onEmit,
  probeDisclosure,
}: {
  initial?: Partial<TableState>;
  onEmit: (next: TableState) => void;
  probeDisclosure?: { revealed: boolean; onChange: (next: boolean) => void };
}) {
  const [state, setState] = useState<TableState>({
    ...DEFAULT_TABLE_STATE,
    ...initial,
  });
  return (
    <FilterBar
      state={state}
      onChange={(next) => {
        setState(next);
        onEmit(next);
      }}
      probeDisclosure={probeDisclosure ?? PROBE_DEFAULT}
    />
  );
}

/** `[value, label]` for every option of a `<select>`, in document order. */
function optionsOf(select: HTMLElement): Array<[string, string]> {
  return [...within(select).getAllByRole("option")].map((option) => [
    (option as HTMLOptionElement).value,
    option.textContent ?? "",
  ]);
}

/** The last state the bar published. */
function lastEmit(emit: { mock: { calls: unknown[][] } }): TableState {
  const calls = emit.mock.calls;
  expect(calls.length).toBeGreaterThan(0); // never read an emission that never happened
  return calls[calls.length - 1][0] as TableState;
}

describe("FilterBar copy and defaults (D-91, D-94)", () => {
  it("D-91: the placeholder names the search as a literal substring, verbatim", () => {
    render(<Harness onEmit={vi.fn()} />);
    // Exact, parenthesis included. D-76 made the needle literal -- `_` and `%` match
    // themselves -- and RESEARCH reproduced the alternative: a four-character term
    // returning eleven rows of which exactly one was meant, with nothing in the
    // response to say so. The word is here because this is where the expectation forms.
    expect(
      screen.getByPlaceholderText("Search SSID, BSSID or vendor (contains)"),
    ).toBe(screen.getByTestId("filter-search"));
  });

  it("D-94: hide-self is UNCHECKED on a clean URL", () => {
    render(<Harness onEmit={vi.fn()} />);
    const checkbox = screen.getByTestId("filter-hide-self-input") as HTMLInputElement;
    // Only 8 of ref-drive's 3,706 APs are the operator's own kit. A default-on filter means
    // the very first view of the table is already silently incomplete.
    expect(checkbox.checked).toBe(false);
    expect(DEFAULT_TABLE_STATE.hideSelf).toBe(false);
  });

  it("D-94: the toggle discloses what it hides, and that the hidden rows still carry the tag", () => {
    render(<Harness onEmit={vi.fn()} />);
    expect(screen.getByTestId("filter-hide-self")).toHaveProperty(
      "title",
      "Hides APs the collector recorded as its own kit. When shown, those rows still carry the self tag.",
    );
  });

  it("both selects open on their default option, and neither default is a wire value", () => {
    render(<Harness onEmit={vi.fn()} />);
    const security = screen.getByTestId("filter-security") as HTMLSelectElement;
    const band = screen.getByTestId("filter-band") as HTMLSelectElement;
    expect(
      (within(security).getByRole("option", { selected: true }) as HTMLOptionElement)
        .textContent,
    ).toBe(ALL_SECURITY_OPTION_TEXT);
    expect(
      (within(band).getByRole("option", { selected: true }) as HTMLOptionElement)
        .textContent,
    ).toBe(ALL_BANDS_OPTION_TEXT);
    // The defaults each carry SOME value -- a select's value is always a string -- and
    // what matters is that it is not the one the API answers 200/total 0 for.
    expect(security.value.length).toBeGreaterThan(0);
    expect(band.value.length).toBeGreaterThan(0);
  });
});

describe("FilterBar vocabularies (D-92: static, complete, `unknown` included)", () => {
  it("the security select offers the default plus all eight classes, in module order", () => {
    render(<Harness onEmit={vi.fn()} />);
    const options = optionsOf(screen.getByTestId("filter-security"));

    // Nine: the default plus eight. Length FIRST, so nothing below can be satisfied by
    // an empty or truncated list.
    expect(options).toHaveLength(9);
    expect(options[0]).toEqual(["__all__", ALL_SECURITY_OPTION_TEXT]);

    // The eight VALUES are the module's closed vocabulary, as an ORDERED array. An
    // unordered per-name check passes against every permutation, and a permutation is a
    // defect: the order is weakest-first and it is what the operator scans.
    expect(options.slice(1).map(([value]) => value)).toEqual([...SECURITY_CLASSES]);

    // The eight LABELS against the independently-written table above.
    expect(options.slice(1)).toEqual(EXPECTED_SECURITY_OPTIONS);
  });

  it("this file reads only the VALUE lists from the vocabulary module, never its label map", () => {
    // THE REAL PROOF that the expected labels above are written independently, and it is
    // stronger than the grep it replaces: a grep for the label map's identifier is
    // satisfied by any variable whose name merely CONTAINS it, and is blind to a
    // wildcard or aliased import. This reads the import statement itself.
    const line = /import \{([^}]*)\} from "\.\.\/table\/vocabulary\.ts";/.exec(ownSource);
    expect(line, "no vocabulary import found -- the pattern has drifted").not.toBeNull();
    const imported = (line as RegExpExecArray)[1]
      .split(",")
      .map((name) => name.trim())
      .filter((name) => name.length > 0);
    expect(imported.sort()).toEqual(["BANDS", "SECURITY_CLASSES"]);
    // Non-empty subject: the source really was read, so the assertion above is a fact
    // about this file rather than about an empty string.
    expect(ownSource.length).toBeGreaterThan(1000);
    // And no wildcard or default import smuggles the rest of the module in.
    expect(/import \* as \w+ from "\.\.\/table\/vocabulary\.ts"/.test(ownSource)).toBe(
      false,
    );
  });

  it("the independently-written security table agrees with the module, value for value", () => {
    // This is what ties the hand-written labels to the closed vocabulary without reading
    // the module's label map: the VALUES must match, so dropping a class from the module
    // reddens here as well as in the rendered-options row above.
    expect(EXPECTED_SECURITY_OPTIONS.map(([value]) => value)).toEqual([
      ...SECURITY_CLASSES,
    ]);
    expect(new Set(EXPECTED_SECURITY_OPTIONS.map(([, label]) => label)).size).toBe(8);
  });

  it("D-92: `unknown` is offered in the SECURITY dropdown, by name", () => {
    render(<Harness onEmit={vi.fn()} />);
    const options = optionsOf(screen.getByTestId("filter-security"));
    // Asserted by name rather than by count, because this single membership is the whole
    // of D-92 and 145 ref-drive networks are reachable only through it.
    expect(options.map(([value]) => value)).toContain("unknown");
    expect(options).toContainEqual(["unknown", "Unknown"]);
  });

  it("the band select offers the default plus 2.4, 5 and unknown", () => {
    render(<Harness onEmit={vi.fn()} />);
    const options = optionsOf(screen.getByTestId("filter-band"));

    expect(options).toHaveLength(4);
    expect(options[0]).toEqual(["__all__", ALL_BANDS_OPTION_TEXT]);
    expect(options.slice(1).map(([value]) => value)).toEqual([...BANDS]);
    expect(options.slice(1)).toEqual(EXPECTED_BAND_OPTIONS);
  });

  it("D-92: `unknown` is offered in the BAND dropdown, by name", () => {
    render(<Harness onEmit={vi.fn()} />);
    const options = optionsOf(screen.getByTestId("filter-band"));
    // 85 ref-drive rows carry a stored `unknown` band. Distinct from `null`, which is a
    // separate state the table renders as an ink-subtle dash and never as this word.
    expect(options.map(([value]) => value)).toContain("unknown");
    expect(options).toContainEqual(["unknown", "Unknown"]);
  });
});

describe("FilterBar back-to-default (Pitfall 1: the phase's highest-risk defect)", () => {
  it("returning the SECURITY dropdown to its default emits null, not an empty string", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness onEmit={emit} />);
    const security = screen.getByTestId("filter-security");

    await user.selectOptions(security, "open");
    expect(lastEmit(emit).security).toBe("open"); // positive control: the path works

    await user.selectOptions(
      security,
      within(security).getByRole("option", { name: ALL_SECURITY_OPTION_TEXT }),
    );

    // AN EXPLICIT NULL MATCHER, and the plan forbids the loose falsy one here for a
    // measured reason: the empty string is falsy, so a loose matcher passes against the
    // exact defect. `security=` is 200 with total 0 (06-04 pinned it), which renders as
    // a silently empty table wearing the honest "no networks match these filters"
    // chrome -- for a filter the operator just cleared.
    expect(lastEmit(emit).security).toBeNull();
  });

  it("returning the BAND dropdown to its default emits null, not an empty string", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness onEmit={emit} />);
    const band = screen.getByTestId("filter-band");

    await user.selectOptions(band, "5");
    expect(lastEmit(emit).band).toBe("5");

    await user.selectOptions(
      band,
      within(band).getByRole("option", { name: ALL_BANDS_OPTION_TEXT }),
    );
    // `band=` is the other measured 200/total 0.
    expect(lastEmit(emit).band).toBeNull();
  });

  /**
   * WR-02, and it is the SIBLING COMPONENT'S remedy rather than a second invention.
   * `Pager.tsx:186-192` identifies this browser behaviour and defends `size` against it,
   * in prose -- *"a select whose value matches no option displays its FIRST option, which
   * would have this control calmly reporting 50 for a `?size=500` that the server
   * refused"* -- and `FilterBar` committed the sin the sibling documents.
   *
   * `/app/sessions/1/networks?security=bogus` is a 200 with total 0 (measured), so the
   * table empties and the dropdown read **"All security classes"**: a control calmly
   * reporting that no security filter is applied while a security filter empties the
   * table. Mitigated but not closed by `filterClause`, which DOES render `Security =
   * bogus` in the disclosure line -- so two controls on one screen disagreed about
   * whether a filter was active.
   *
   * Asserted on `select.value` and the option list, exactly as `Pager.test.tsx`'s
   * `?size=500` row does, rather than on what jsdom decides to display.
   */
  it("WR-02: an out-of-vocabulary SECURITY value is shown, not read as the default", () => {
    render(<Harness initial={{ security: "bogus" }} onEmit={vi.fn()} />);
    const select = screen.getByTestId("filter-security") as HTMLSelectElement;
    expect(select.value).toBe("bogus");
    // The extra option is APPENDED, mirroring the Pager: the closed vocabulary keeps its
    // weakest-first order, and the interloper is visibly last rather than smuggled inside.
    const values = Array.from(select.options).map((option) => option.value);
    expect(values).toEqual(["__all__", ...SECURITY_CLASSES, "bogus"]);
    // Nothing was corrected: the value the URL carries is still the selected one.
    expect(
      (within(select).getByRole("option", { selected: true }) as HTMLOptionElement)
        .value,
    ).toBe("bogus");
    // The lie, by the words it used.
    expect(
      (within(select).getByRole("option", { selected: true }) as HTMLOptionElement)
        .textContent,
    ).not.toBe(ALL_SECURITY_OPTION_TEXT);
  });

  it("WR-02: an out-of-vocabulary BAND value is shown, not read as the default", () => {
    render(<Harness initial={{ band: "6" }} onEmit={vi.fn()} />);
    const select = screen.getByTestId("filter-band") as HTMLSelectElement;
    expect(select.value).toBe("6");
    expect(Array.from(select.options).map((option) => option.value)).toEqual([
      "__all__",
      ...BANDS,
      "6",
    ]);
    expect(
      (within(select).getByRole("option", { selected: true }) as HTMLOptionElement)
        .textContent,
    ).not.toBe(ALL_BANDS_OPTION_TEXT);
  });

  it("WR-02: a value the vocabulary DOES offer adds no duplicate option", () => {
    // The inverse, and it is what stops the fix from being an unconditional append: nine
    // options for a recognised value would put `Open` in the list twice.
    render(<Harness initial={{ security: "open" }} onEmit={vi.fn()} />);
    const select = screen.getByTestId("filter-security") as HTMLSelectElement;
    expect(select.options).toHaveLength(9);
    expect(select.value).toBe("open");
  });

  it("a state arriving from the URL with a filter set opens on that option, and clears to null", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness initial={{ security: "wpa3_transition" }} onEmit={emit} />);
    const security = screen.getByTestId("filter-security");
    expect((security as HTMLSelectElement).value).toBe("wpa3_transition");

    await user.selectOptions(
      security,
      within(security).getByRole("option", { name: ALL_SECURITY_OPTION_TEXT }),
    );
    expect(lastEmit(emit).security).toBeNull();
  });
});

describe("FilterBar hide-self (D-94, D-86 cross-check)", () => {
  it("toggling hide-self emits that change and nothing else", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness onEmit={emit} />);

    await user.click(screen.getByTestId("filter-hide-self-input"));

    // `toEqual` against the whole default state, not a single field: it pins that no
    // sort, no page size and no search moved along with the toggle.
    expect(emit).toHaveBeenCalledTimes(1);
    expect(lastEmit(emit)).toEqual({ ...DEFAULT_TABLE_STATE, hideSelf: true });
  });

  it("D-86: the bar emits exactly the ten TableState fields, so nothing here can reach the self tag", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness onEmit={emit} />);
    await user.click(screen.getByTestId("filter-hide-self-input"));

    // The toggle says what the view CONTAINS; SsidCell's tag says what a row IS. There
    // is no further field here through which the first could reach the second, and this
    // assertion is what keeps that structural rather than a convention.
    expect(Object.keys(lastEmit(emit)).sort()).toEqual(TABLE_STATE_KEYS);
  });
});

describe("FilterBar active-filter disclosure (UI-SPEC section 4)", () => {
  it("is ABSENT when nothing is filtered", () => {
    render(<Harness onEmit={vi.fn()} />);
    // Scoped to the line's own node, never to a whole subtree's text: the bar is dense
    // with copy and a text-wide absence claim would be reddened by any of it.
    expect(screen.queryByTestId("filter-bar-active")).toBeNull();
    // Non-empty subject: the bar itself DID render, so the absence above is a fact about
    // the line rather than about an empty document.
    expect(screen.getByTestId("filter-bar")).toBeDefined();
    expect(screen.queryByTestId("filter-clear")).toBeNull();
  });

  it("is PRESENT with the expected clause when filters are set -- the same selector", async () => {
    render(
      <Harness
        initial={{ q: "cafe", security: "open", band: "5", hideSelf: true }}
        onEmit={vi.fn()}
      />,
    );
    const line = screen.getByTestId("filter-bar-active");
    // Clauses in control order, from `filterClause` -- one builder, three consumers.
    expect(within(line).getByText(
      'Filtered by: Search "cafe" · Security = Open · Band = 5 GHz · Hiding my own APs',
    )).toBeDefined();
    expect(screen.getByTestId("filter-clear")).toBeDefined();
  });

  it("Clear filters resets the four filters and page, and touches neither sort, dir nor size", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(
      <Harness
        initial={{
          q: "cafe",
          security: "open",
          band: "5",
          hideSelf: true,
          sort: "channel",
          dir: "asc",
          page: 7,
          size: 100,
        }}
        onEmit={emit}
      />,
    );

    await user.click(screen.getByTestId("filter-clear"));

    // Both filter fields come back as null and NOT as an empty string -- the clear
    // button is a third route to the defect above.
    expect(lastEmit(emit).security).toBeNull();
    expect(lastEmit(emit).band).toBeNull();
    expect(lastEmit(emit)).toEqual({
      ...DEFAULT_TABLE_STATE,
      // Not filters. Silently resetting them would move the operator's view without
      // being asked (UI-SPEC section 4).
      sort: "channel",
      dir: "asc",
      size: 100,
      page: 1,
    });
    // And the line goes with the filters it described.
    expect(screen.queryByTestId("filter-bar-active")).toBeNull();
  });
});

describe("FilterBar Clear filters keeps hidden columns (06.1 D-101)", () => {
  it("clears the search but carries `hide` through unchanged", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness initial={{ q: "x", hide: ["vendor"] }} onEmit={emit} />);

    await user.click(screen.getByTestId("filter-clear"));

    // Positive: the clear DID happen, so the `hide` claim is about a real emission.
    expect(lastEmit(emit).q).toBe("");
    // Hiding a column is not a filter; clearing filters must not reshape the table.
    expect(lastEmit(emit).hide).toEqual(["vendor"]);
  });
});

describe("FilterBar search debounce (D-91: 250 ms, one request per burst)", () => {
  /**
   * The fake-clock block. `user-event` is deliberately absent from every test below --
   * see this file's docstring for the five measured deadlocks.
   */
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

  it("typing NETGEAR character by character emits ONCE, carrying NETGEAR", () => {
    vi.useFakeTimers();
    try {
      const emit = vi.fn();
      render(<Harness onEmit={emit} />);
      const input = screen.getByTestId("filter-search");

      const keystrokes = ["N", "NE", "NET", "NETG", "NETGE", "NETGEA", "NETGEAR"];
      for (const value of keystrokes) typeInto(input, value);
      expect(keystrokes).toHaveLength(7); // guard the guard: the burst is a burst
      expect(emit).not.toHaveBeenCalled();

      advance(DEBOUNCE_MS);

      // THE COUNT is the assertion. A per-character implementation also ends at
      // `NETGEAR`, so the final value alone passes against seven requests over 3,706
      // rows where one was asked for.
      expect(emit).toHaveBeenCalledTimes(1);
      expect(lastEmit(emit).q).toBe("NETGEAR");
      expect(lastEmit(emit).page).toBe(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("nothing is emitted before the window closes", () => {
    vi.useFakeTimers();
    try {
      const emit = vi.fn();
      render(<Harness onEmit={emit} />);
      typeInto(screen.getByTestId("filter-search"), "cafe");

      advance(DEBOUNCE_MS - 1);
      expect(emit).not.toHaveBeenCalled();

      advance(1);
      expect(emit).toHaveBeenCalledTimes(1);
      expect(lastEmit(emit).q).toBe("cafe");
    } finally {
      vi.useRealTimers();
    }
  });

  it("a pause between two bursts emits twice -- the debounce delays, it does not swallow", () => {
    vi.useFakeTimers();
    try {
      const emit = vi.fn();
      render(<Harness onEmit={emit} />);
      const input = screen.getByTestId("filter-search");

      typeInto(input, "cafe");
      advance(DEBOUNCE_MS);
      typeInto(input, "cafe wifi");
      advance(DEBOUNCE_MS);

      // The inverse of the single-emit row, and it is why that row is not satisfied by
      // an implementation that emits once and then stops listening.
      expect(emit).toHaveBeenCalledTimes(2);
      expect(emit.mock.calls.map((call) => (call[0] as TableState).q)).toEqual([
        "cafe",
        "cafe wifi",
      ]);
    } finally {
      vi.useRealTimers();
    }
  });

  /**
   * CR-01. `typed` is what is IN the box and `state.q` is what has been ASKED, and the
   * box must follow an EXTERNAL change to the second -- Back, Forward, a shared link,
   * and the zero surface's own `Clear filters`, which is a second button this phase
   * shipped that cannot reach `FilterBar`'s own `setTyped`.
   *
   * The two rows below are a pair on purpose. The first is the defect; the second pins the
   * regression the naive `useEffect(() => setTyped(state.q), [state.q])` introduces --
   * the debounce writes `state.q` FROM `typed`, so an unguarded resync fires on the
   * component's own echo and can rewind the box to whatever had been typed 250 ms ago.
   *
   * **The second row adopts the emitted state on a TIMER, and that is a measured
   * necessity rather than a flourish.** With a parent that adopts SYNCHRONOUSLY -- the
   * `Harness` above, and the route itself -- the naive resync is indistinguishable from
   * the guarded one, because the whole echo chain runs inside the single flush the
   * debounce's `setTimeout` callback triggers: `setSettled` -> the `[debouncedQ]` effect
   * -> the parent's `setState` -> the `[state.q]` effect, with no point at which a
   * keystroke (a separate macrotask) can interleave. Measured: the unguarded form was
   * written into `FilterBar.tsx`, its presence grepped, and this whole file stayed at
   * 23 passed. So the guard is stated here against the case that DOES separate them --
   * an adoption deferred past the next keystroke, which is what a transition, a
   * `StrictMode` remount or a router that batches its write would produce. Without the
   * deferral this row is a regression guard that discriminates nothing.
   */
  it("CR-01: an EXTERNAL change to `q` moves the box, so it never displays an inert term", () => {
    vi.useFakeTimers();
    try {
      // `state` is held out here rather than in `Harness`, because the scenario is a
      // change the BAR did not make -- exactly what `Harness`'s adopt-what-was-emitted
      // loop cannot express.
      const view = render(
        <FilterBar
            state={{ ...DEFAULT_TABLE_STATE, q: "cafe" }}
            onChange={vi.fn()}
            probeDisclosure={PROBE_DEFAULT}
          />,
      );
      const input = () => screen.getByTestId("filter-search") as HTMLInputElement;
      expect(input().value).toBe("cafe"); // the shared-link case, already working

      // The zero surface's `Clear filters`: the parent publishes `q: ""` and re-renders
      // the same, never-remounted `FilterBar` (the route gives it no `key`).
      act(() => {
        view.rerender(
          <FilterBar
            state={{ ...DEFAULT_TABLE_STATE, q: "" }}
            onChange={vi.fn()}
            probeDisclosure={PROBE_DEFAULT}
          />,
        );
      });
      expect(input().value).toBe("");

      // And Forward/back again, so the resync is not a one-way `""` special case.
      act(() => {
        view.rerender(
          <FilterBar
            state={{ ...DEFAULT_TABLE_STATE, q: "cafe" }}
            onChange={vi.fn()}
            probeDisclosure={PROBE_DEFAULT}
          />,
        );
      });
      expect(input().value).toBe("cafe");
    } finally {
      vi.useRealTimers();
    }
  });

  it("CR-01: a LATE echo of the bar's own emission does not rewind the box", () => {
    vi.useFakeTimers();
    try {
      // A parent that adopts what it was handed 100 ms later. See the block comment: a
      // synchronous adopter cannot separate the guarded resync from the naive one.
      const ADOPT_DELAY_MS = 100;
      function DeferredHarness() {
        const [state, setState] = useState<TableState>(DEFAULT_TABLE_STATE);
        return (
          <FilterBar
            state={state}
            probeDisclosure={PROBE_DEFAULT}
            onChange={(next) => {
              setTimeout(() => setState(next), ADOPT_DELAY_MS);
            }}
          />
        );
      }
      render(<DeferredHarness />);
      const input = screen.getByTestId("filter-search") as HTMLInputElement;

      typeInto(input, "ca");
      advance(DEBOUNCE_MS); // the bar emits `q: "ca"`; the parent has not adopted it yet

      // The operator kept typing. The echo of `ca` is still in flight behind them.
      typeInto(input, "cafe");
      expect(input.value).toBe("cafe");

      advance(ADOPT_DELAY_MS); // `state.q` becomes "ca" -- the bar's OWN, late, echo
      // The whole of the guard: this is not an external change and must not move the box.
      expect(input.value).toBe("cafe");

      // ...and the word the operator finished typing is what finally gets asked.
      advance(DEBOUNCE_MS + ADOPT_DELAY_MS);
      expect(input.value).toBe("cafe");
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("FilterBar trailing slot (D-103, A-6)", () => {
  // The slot holds the `Columns` control: not a filter, never described by filterClause,
  // and never routed through commit() (which forces page 1 and would break D-101).
  it("renders the trailing node as the LAST child of the controls row", () => {
    const { container } = render(
      <FilterBar
        state={DEFAULT_TABLE_STATE}
        onChange={vi.fn()}
        probeDisclosure={PROBE_DEFAULT}
        trailing={<span data-testid="trailing-probe" />}
      />,
    );
    const controls = container.querySelector(".filter-bar__controls");
    expect(controls).not.toBeNull();
    expect(controls?.lastElementChild?.getAttribute("data-testid")).toBe(
      "trailing-probe",
    );
  });

  // 07-07 (A-07-8): the probe switch now sits between hide-self and the slot, so with no
  // trailing node IT is the last child -- the slot still adds nothing of its own.
  it("without a trailing node the probe switch is the last child", () => {
    const { container } = render(
      <FilterBar
        state={DEFAULT_TABLE_STATE}
        onChange={vi.fn()}
        probeDisclosure={PROBE_DEFAULT}
      />,
    );
    const controls = container.querySelector(".filter-bar__controls");
    expect(controls).not.toBeNull();
    expect(controls?.lastElementChild?.getAttribute("data-testid")).toBe(
      "probe-disclosure",
    );
  });

  it("a trailing node does not count as an active filter", () => {
    // 06.1 review WR-02: at DEFAULT_TABLE_STATE the active line is absent with or without
    // a trailing node, so asserting its absence there could not fail. With a REAL filter
    // the line renders, and its sentence is pinned exactly: a slot folded into the
    // disclosure (as a clause, or as a child of the line) changes a string this test pins.
    render(
      <FilterBar
        state={{ ...DEFAULT_TABLE_STATE, q: "x" }}
        onChange={vi.fn()}
        probeDisclosure={PROBE_DEFAULT}
        trailing={<span data-testid="trailing-probe">Columns · 1 hidden</span>}
      />,
    );
    // Guards: the probe mounted with its visible text, and the line exists.
    const probe = screen.getByTestId("trailing-probe");
    expect(probe.textContent).toBe("Columns · 1 hidden");
    const line = screen.getByTestId("filter-bar-active");
    expect(line.querySelector(".filter-bar__clause")?.textContent).toBe(
      'Filtered by: Search "x"',
    );
    expect(line.textContent).not.toContain("Columns");
    expect(line.contains(probe)).toBe(false);
  });
});

/**
 * The probe disclosure switch (TBL-08, D-122..D-124, UI-SPEC section 17).
 *
 * The note text is written OUT BY HAND from the UI-SPEC Copywriting Contract rather than
 * imported from the component, so a copy edit in the component cannot move the expected
 * string with it.
 */
const PROBE_NOTE =
  "Probed SSIDs are the only field this redacts; <hidden> names and randomized clients are unaffected. Exports stay redacted by default either way.";

/** Strip CSS comments, so a comment naming a forbidden declaration cannot trip a census. */
function stripCss(css: string): string {
  return css.replace(/\/\*[\s\S]*?\*\//g, "");
}

describe("FilterBar probe disclosure switch (TBL-08, D-122..D-124)", () => {
  it("revealed: checked, labelled `Show probed SSIDs`", () => {
    render(<Harness onEmit={vi.fn()} probeDisclosure={{ revealed: true, onChange: vi.fn() }} />);
    const input = screen.getByTestId("probe-disclosure-input") as HTMLInputElement;
    expect(input.type).toBe("checkbox");
    expect(input.checked).toBe(true);
    expect(screen.getByTestId("probe-disclosure").textContent).toContain(
      "Show probed SSIDs",
    );
  });

  it("sits after hide-self and before the trailing slot, inside the controls row", () => {
    const { container } = render(
      <FilterBar
        state={DEFAULT_TABLE_STATE}
        onChange={vi.fn()}
        probeDisclosure={PROBE_DEFAULT}
        trailing={<span data-testid="trailing-probe" />}
      />,
    );
    const controls = container.querySelector(".filter-bar__controls");
    expect(controls).not.toBeNull();
    const hideSelf = screen.getByTestId("filter-hide-self");
    const probe = screen.getByTestId("probe-disclosure");
    const slot = screen.getByTestId("trailing-probe");
    expect(controls?.contains(probe)).toBe(true);
    expect(
      hideSelf.compareDocumentPosition(probe) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      probe.compareDocumentPosition(slot) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("the note is present with NO active filter, verbatim, and describes the checkbox", () => {
    const { container } = render(<Harness onEmit={vi.fn()} />);
    // The active line is absent here, so the note cannot be riding on it.
    expect(screen.queryByTestId("filter-bar-active")).toBeNull();
    const note = container.querySelector("#probe-disclosure-note");
    expect(note).not.toBeNull();
    expect(note?.tagName).toBe("P");
    expect(note?.textContent).toBe(PROBE_NOTE);
    expect(
      screen.getByTestId("probe-disclosure-input").getAttribute("aria-describedby"),
    ).toBe("probe-disclosure-note");
  });

  it("the note is present WITH an active filter too", () => {
    const { container } = render(<Harness initial={{ band: "5" }} onEmit={vi.fn()} />);
    expect(screen.getByTestId("filter-bar-active")).toBeDefined();
    expect(container.querySelector("#probe-disclosure-note")?.textContent).toBe(
      PROBE_NOTE,
    );
  });

  it("D-123: the note claims safety only for exports", () => {
    const { container } = render(<Harness onEmit={vi.fn()} />);
    const text = container.querySelector("#probe-disclosure-note")?.textContent ?? "";
    expect(text.length).toBeGreaterThan(0);
    expect(text).toContain("Exports stay redacted by default");
    expect(text.toLowerCase()).not.toContain("safe");
    expect(text.toLowerCase()).not.toContain("hidden from view");
  });

  it("clicking it calls the switch's onChange(false) and NEVER the bar's onChange (no commit, no page reset)", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    const flip = vi.fn();
    render(
      <Harness
        initial={{ page: 3 }}
        onEmit={emit}
        probeDisclosure={{ revealed: true, onChange: flip }}
      />,
    );
    await user.click(screen.getByTestId("probe-disclosure-input"));
    expect(flip).toHaveBeenCalledTimes(1);
    expect(flip).toHaveBeenCalledWith(false);
    expect(emit).not.toHaveBeenCalled();
  });

  it("redacted: unchecked, and clicking asks for revealed", async () => {
    const user = userEvent.setup();
    const flip = vi.fn();
    render(
      <Harness onEmit={vi.fn()} probeDisclosure={{ revealed: false, onChange: flip }} />,
    );
    const input = screen.getByTestId("probe-disclosure-input") as HTMLInputElement;
    expect(input.checked).toBe(false);
    await user.click(input);
    expect(flip).toHaveBeenCalledTimes(1);
    expect(flip).toHaveBeenCalledWith(true);
  });

  it("A-07-10: Clear filters emits a state and never touches the switch", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    const flip = vi.fn();
    render(
      <Harness
        initial={{ band: "5" }}
        onEmit={emit}
        probeDisclosure={{ revealed: false, onChange: flip }}
      />,
    );
    await user.click(screen.getByTestId("filter-clear"));
    expect(lastEmit(emit).band).toBeNull();
    expect(flip).not.toHaveBeenCalled();
    expect(
      (screen.getByTestId("probe-disclosure-input") as HTMLInputElement).checked,
    ).toBe(false);
  });
});

/**
 * 11 D-309 / R-11-14 / A-11-9: the probe note follows the `Filtered by` line, so the
 * filter summary sits directly under the filters it describes, and it carries no margin
 * of its own -- the bar's flex gap (`--space-sm`) is the only spacing above it.
 */
describe("FilterBar probe note placement (11 D-309)", () => {
  /** The bar's own children, in DOM order, named by role. */
  function barChildren(container: HTMLElement): string[] {
    const bar = container.querySelector(".filter-bar__controls")?.parentElement;
    expect(bar).toBeTruthy();
    return [...(bar?.children ?? [])].map((child) => {
      if (child.classList.contains("filter-bar__controls")) return "controls";
      if (child.getAttribute("data-testid") === "filter-bar-active") return "active";
      if (child.id === "probe-disclosure-note") return "note";
      return `other:${child.tagName}`;
    });
  }

  it("with a filter active: controls, then the Filtered-by line, then the note", () => {
    const { container } = render(<Harness initial={{ band: "5" }} onEmit={vi.fn()} />);
    expect(barChildren(container)).toEqual(["controls", "active", "note"]);
  });

  it("with no filter active: controls, then the note (always rendered)", () => {
    const { container } = render(<Harness onEmit={vi.fn()} />);
    expect(barChildren(container)).toEqual(["controls", "note"]);
  });

  it("the note copy and the switch's aria-describedby are unchanged by the move", () => {
    const { container } = render(<Harness initial={{ band: "5" }} onEmit={vi.fn()} />);
    expect(container.querySelector("#probe-disclosure-note")?.textContent).toBe(
      PROBE_NOTE,
    );
    expect(
      screen.getByTestId("probe-disclosure-input").getAttribute("aria-describedby"),
    ).toBe("probe-disclosure-note");
  });

  it("CSS census: .filter-bar__note declares margin 0 and the bar's gap is --space-sm", () => {
    const css = stripCss(filterBarCssRaw);
    const note = css.match(/\.filter-bar__note\s*\{([^}]*)\}/);
    expect(note).not.toBeNull();
    expect(note?.[1]).toMatch(/(^|;|\s)margin:\s*0\s*;/);
    const bar = css.match(/\.filter-bar\s*\{([^}]*)\}/);
    expect(bar?.[1]).toMatch(/gap:\s*var\(--space-sm\)\s*;/);
  });
});

describe("FilterBar.css census (07-07)", () => {
  const css = stripCss(filterBarCssRaw);
  const tokens = stripCss(tokensCssRaw);

  it("declares .filter-bar__note outside a comment", () => {
    expect(css).toMatch(/\.filter-bar__note\s*\{/);
  });

  it("S2: native select and checkbox follow the active theme through the inherited root color-scheme", () => {
    // color-scheme is an inherited property (tokens-dark.css sets it on the root and on the
    // forced-theme selectors), so FilterBar must not override it.
    expect(css).not.toMatch(/color-scheme\s*:/);
  });

  it("every var(--x) it uses is declared in tokens.css", () => {
    const names = [
      ...new Set([...css.matchAll(/var\(--([a-z0-9-]+)\)/g)].map((m) => m[1])),
    ];
    expect(names.length).toBeGreaterThanOrEqual(10);
    const undeclared = names.filter(
      (name) => !new RegExp(`^\\s*--${name}:`, "m").test(tokens),
    );
    expect(undeclared).toEqual([]);
  });

  it("no checkbox paints the accent", () => {
    expect(css).toContain("accent-color: var(--color-ink)");
    expect(css.split("accent-color: var(--color-accent)").length - 1).toBe(0);
  });
});

/**
 * 07.2 D-162: the PQC dropdown. Labels written out BY HAND from `07.2-UI-SPEC.md`
 * § Filter bar, never read from the vocabulary's label map, for the reason the module
 * docstring gives; the VALUE list is tied to `PQC_BUCKETS` on purpose.
 */
const EXPECTED_PQC_OPTIONS: Array<[string, string]> = [
  ["broken_today", "Broken today"],
  ["quantum_vulnerable", "Quantum-vulnerable"],
  ["quantum_weakened", "Quantum-weakened"],
  ["pqc_safe", "PQC-safe"],
  ["unknown", "Unknown"],
];

describe("FilterBar PQC dropdown (07.2 D-162, UI-SPEC § Filter bar)", () => {
  it("sits directly after Security and before Band, labelled `PQC`", () => {
    const { container } = render(<Harness onEmit={vi.fn()} />);
    const labels = Array.from(container.querySelectorAll(".filter-bar__label")).map(
      (label) => label.textContent,
    );
    expect(labels).toEqual(["Search", "Security", "PQC", "Band"]);
    const select = screen.getByTestId("filter-pqc");
    expect(select.id).toBe("filter-pqc");
    expect(screen.getByLabelText("PQC")).toBe(select);
  });

  it("offers `All PQC buckets` then the five buckets in the closed tuple's order", () => {
    render(<Harness onEmit={vi.fn()} />);
    const options = optionsOf(screen.getByTestId("filter-pqc"));
    expect(options).toHaveLength(6);
    expect(options[0]).toEqual(["__all__", "All PQC buckets"]);
    expect(options.slice(1).map(([value]) => value)).toEqual([...PQC_BUCKETS]);
    expect(options.slice(1)).toEqual(EXPECTED_PQC_OPTIONS);
    // D-92 / T-07.2-20: Unknown and PQC-safe are always offered, by name.
    expect(options).toContainEqual(["unknown", "Unknown"]);
    expect(options).toContainEqual(["pqc_safe", "PQC-safe"]);
  });

  it("opens on `All PQC buckets` on a clean URL, whose value is not a wire value", () => {
    render(<Harness onEmit={vi.fn()} />);
    const select = screen.getByTestId("filter-pqc") as HTMLSelectElement;
    expect(
      (within(select).getByRole("option", { selected: true }) as HTMLOptionElement)
        .textContent,
    ).toBe("All PQC buckets");
    expect(select.value.length).toBeGreaterThan(0);
  });

  it("choosing a bucket commits it with page 1 and nothing else moved; the default commits null", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness initial={{ page: 4, sort: "channel" }} onEmit={emit} />);
    const select = screen.getByTestId("filter-pqc");

    await user.selectOptions(select, "quantum_vulnerable");
    expect(lastEmit(emit)).toEqual({
      ...DEFAULT_TABLE_STATE,
      sort: "channel",
      pqc: "quantum_vulnerable",
      page: 1,
    });

    await user.selectOptions(
      select,
      within(select).getByRole("option", { name: "All PQC buckets" }),
    );
    expect(lastEmit(emit).pqc).toBeNull();
  });

  it("an out-of-vocabulary pqc value is shown as one appended option, not read as the default", () => {
    render(<Harness initial={{ pqc: "future_bucket" }} onEmit={vi.fn()} />);
    const select = screen.getByTestId("filter-pqc") as HTMLSelectElement;
    expect(select.value).toBe("future_bucket");
    expect(optionsOf(select)).toEqual([
      ["__all__", "All PQC buckets"],
      ...EXPECTED_PQC_OPTIONS,
      ["future_bucket", "future_bucket"],
    ]);
  });

  it("a recognised pqc value adds no duplicate option", () => {
    render(<Harness initial={{ pqc: "unknown" }} onEmit={vi.fn()} />);
    const select = screen.getByTestId("filter-pqc") as HTMLSelectElement;
    expect(select.options).toHaveLength(6);
    expect(select.value).toBe("unknown");
  });

  it("the active-filter line names `PQC = Quantum-vulnerable`", () => {
    render(<Harness initial={{ pqc: "quantum_vulnerable" }} onEmit={vi.fn()} />);
    const line = screen.getByTestId("filter-bar-active");
    expect(within(line).getByText("Filtered by: PQC = Quantum-vulnerable")).toBeDefined();
  });

  it("Clear filters clears pqc with the others and keeps hide, sort, dir and size", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(
      <Harness
        initial={{
          q: "cafe",
          security: "open",
          pqc: "quantum_weakened",
          band: "5",
          hideSelf: true,
          sort: "channel",
          dir: "asc",
          page: 7,
          size: 100,
          hide: ["vendor"],
        }}
        onEmit={emit}
      />,
    );
    await user.click(screen.getByTestId("filter-clear"));
    expect(lastEmit(emit).pqc).toBeNull();
    expect(lastEmit(emit)).toEqual({
      ...DEFAULT_TABLE_STATE,
      sort: "channel",
      dir: "asc",
      size: 100,
      page: 1,
      hide: ["vendor"],
    });
  });

  it("Clear filters is offered when pqc is the only filter, and clears it", async () => {
    const user = userEvent.setup();
    const emit = vi.fn();
    render(<Harness initial={{ pqc: "pqc_safe" }} onEmit={emit} />);
    await user.click(screen.getByTestId("filter-clear"));
    expect(lastEmit(emit).pqc).toBeNull();
    expect(screen.queryByTestId("filter-bar-active")).toBeNull();
  });

  it("keyboard order: Search -> Security -> PQC -> Band (UI-SPEC § Accessibility)", async () => {
    const user = userEvent.setup();
    render(<Harness onEmit={vi.fn()} />);
    screen.getByTestId("filter-search").focus();
    expect(document.activeElement).toBe(screen.getByTestId("filter-search"));
    await user.tab();
    expect(document.activeElement).toBe(screen.getByTestId("filter-security"));
    await user.tab();
    expect(document.activeElement).toBe(screen.getByTestId("filter-pqc"));
    await user.tab();
    expect(document.activeElement).toBe(screen.getByTestId("filter-band"));
  });
});
