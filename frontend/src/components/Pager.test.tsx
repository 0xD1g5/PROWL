/**
 * `Pager` -- both readout forms, both boundary-disabled states with a live control, and
 * D-81's two-figure separation (D-80, D-81).
 *
 * **The filtered case uses figures that GENUINELY DIFFER, and that is mandatory rather
 * than tidy.** `total: 1254` against `sessionTotal: 3706` -- and the difference is
 * asserted in the test itself, before the rendering is. When a filter matches everything
 * the two figures are identical, the readout prints the same number twice, and the
 * assertion passes just as happily over a component that dropped `sessionTotal`
 * altogether. That is exactly STATE.md's Phase-5 V-01 confound, where a session-scoped
 * and a DB-wide query returned the same number because the database held one session, and
 * the test proved nothing about the distinction it was written for.
 *
 * **Every assertion is scoped to a `data-*` node, never to the render container's whole
 * text.** A table page is dense with figures; reading the container's text would pass on a
 * `3,706` that came from the view header, and the absence assertion in the unfiltered case
 * would pass over a component that renders no readout at all -- which is why the readout
 * node is also asserted PRESENT in every case that makes a claim about its text. The
 * property is checked by a grep for the container-text expression, so this paragraph
 * describes it without spelling it out: text documenting a rule must not trip the check
 * enforcing it.
 *
 * **No `>` combinator appears in any selector here.** Measured in plan 06-10:
 * `container.querySelector("[data-x] > *")` returns the node for the FIRST such render
 * within a test and `null` for every later one.
 *
 * **The two expected readout strings are written OUT BY HAND from `06-UI-SPEC.md` § 10**,
 * en dash and middot included. They are never composed from the component's own
 * constants: an expectation built out of the thing it checks is two consistently-blind
 * sets, and renaming the clause would move both together, green throughout.
 *
 * **jsdom loads no stylesheet**, so `tabular-nums` and the mono family cannot be observed
 * by rendering -- `getComputedStyle` reports the initial value for both. The claim is
 * therefore split in two and both halves are asserted: the figure nodes carry the figure
 * CLASS (rendering), and `Pager.css` declares `tabular-nums` on that class (source, via
 * Vite's `?raw`, guarded against the empty-string stub).
 */

import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { Pager, readoutSegments, readoutText } from "./Pager.tsx";
import type { PagerProps } from "./Pager.tsx";
import pagerCss from "./Pager.css?raw";

/** ref-drive's measured AP population, pinned in pytest by plan 06-04 (`card.aps`). */
const REF_APS = 3706;

/**
 * A filtered total that genuinely NARROWS. UI-SPEC § 10's own worked example, and the
 * whole reason the two-figure form is catchable: `1254 !== 3706`.
 */
const FILTERED_TOTAL = 1254;

/** The FilterBar's disclosure sentence, as `filterClause` would build it. */
const A_FILTER = 'Search "cafe"';

/** The unfiltered form, hand-written from UI-SPEC § 10. En dash, not a hyphen. */
const ONE_FIGURE_READOUT = "1–50 of 3,706";

/** D-81's filtered form, hand-written from UI-SPEC § 10. Middot separator. */
const TWO_FIGURE_READOUT = "1–50 of 1,254 matching · 3,706 in session";

/** The last page of 3,706 rows at size 50: page 75, offset 3700, six rows. */
const LAST_PAGE_READOUT = "3,701–3,706 of 3,706";

const BASE: PagerProps = {
  page: 1,
  requestedPage: 1,
  size: 50,
  rowsOnPage: 50,
  total: REF_APS,
  sessionTotal: REF_APS,
  activeFilters: null,
  onSizeChange: () => {},
  onPageChange: () => {},
};

function renderPager(overrides: Partial<PagerProps> = {}) {
  const onSizeChange = vi.fn();
  const onPageChange = vi.fn();
  const props = { ...BASE, ...overrides };
  render(
    <Pager
      {...props}
      // A SETTLED view has `requestedPage === page`; only a page in flight separates
      // them. Defaulting it to the landed page keeps every case that does not name it
      // describing a settled view, so the WR-03 rows below are the only place the two
      // diverge -- and they say so.
      requestedPage={overrides.requestedPage ?? props.page}
      onSizeChange={onSizeChange}
      onPageChange={onPageChange}
    />,
  );
  return { onSizeChange, onPageChange };
}

/** The readout node, failing by name rather than by a null dereference. */
function readout(): HTMLElement {
  return screen.getByTestId("pager-readout");
}

function prevButton(): HTMLButtonElement {
  return screen.getByTestId("pager-prev") as HTMLButtonElement;
}

function nextButton(): HTMLButtonElement {
  return screen.getByTestId("pager-next") as HTMLButtonElement;
}

describe("Pager readout (D-81)", () => {
  it("shows ONE figure and no session clause when nothing is filtered", () => {
    renderPager({ activeFilters: null });
    const node = readout();
    // Asserted PRESENT before anything is asserted ABSENT: an absence claim over a node
    // that was never rendered is the inverse hazard STATE.md records biting four times.
    expect(node).toBeDefined();
    expect(node.textContent).toBe(ONE_FIGURE_READOUT);
    expect(node.textContent).not.toContain("in session");
    expect(node.textContent).not.toContain("matching");
  });

  it("shows BOTH figures when a filter is active, and they genuinely differ", () => {
    // THE DISCRIMINATION ARM. If these were equal the readout could print one number
    // twice and this test would still pass -- the V-01 confound. Asserted first, so the
    // rendering claim below is only ever made over figures that can disagree.
    expect(FILTERED_TOTAL).not.toBe(REF_APS);

    renderPager({
      total: FILTERED_TOTAL,
      sessionTotal: REF_APS,
      activeFilters: A_FILTER,
    });
    const node = readout();
    expect(node.textContent).toBe(TWO_FIGURE_READOUT);
    // Both figures present, addressed independently of the whole string, so a readout
    // that dropped either one cannot satisfy this by accident.
    expect(node.textContent).toContain("1,254 matching");
    expect(node.textContent).toContain("3,706 in session");
  });

  it("groups thousands with a comma, from `count` and not from the runner's locale", () => {
    renderPager({ total: FILTERED_TOTAL, activeFilters: A_FILTER });
    const text = readout().textContent ?? "";
    expect(text).toContain("3,706");
    expect(text).toContain("1,254");
    // The locale-dependent built-in `count` exists to replace renders 3706 as `3.706`
    // under a `de-DE` default -- a period where the contract requires a comma, which a
    // reader can take for a decimal point.
    expect(text).not.toContain("3.706");
    expect(text).not.toContain("1.254");
  });

  it("counts the rows ACTUALLY returned on the last page (D-80)", () => {
    // page 75, size 50 -> offset 3700; six rows remain of 3,706. `rowsOnPage` is
    // `rows.length`, never `size`: reading `size` here would claim 3,701-3,750.
    renderPager({ page: 75, size: 50, rowsOnPage: 6, total: REF_APS });
    expect(readout().textContent).toBe(LAST_PAGE_READOUT);
  });

  it("sets every figure in the mono figure class, prose in the prose class", () => {
    renderPager({ total: FILTERED_TOTAL, activeFilters: A_FILTER });
    const node = readout();
    const figures = Array.from(node.querySelectorAll(".pager__figure")).map(
      (element) => element.textContent,
    );
    // Three figures in the filtered form: the range, the filter count, the session count.
    expect(figures).toEqual(["1–50", "1,254", "3,706"]);
    const prose = Array.from(node.querySelectorAll(".pager__prose")).map(
      (element) => element.textContent,
    );
    expect(prose).toEqual([" of ", " matching · ", " in session"]);
  });
});

describe("the row range at zero rows (F-UAT-1)", () => {
  /**
   * `readoutText` rather than a render, because the live region in `NetworkTable.tsx` is the
   * consumer that survives at zero rows -- the VISIBLE strip is unmounted there, which is
   * why `06-REVIEW.md` recorded this range as unreachable and why nothing in this file had
   * covered it. UAT read `1–0 of 0` in a browser over a 0-AP session.
   *
   * Both `total` cases are exercised, because they are different claims: `0 of 0` is an
   * empty session, `0 of 1,254` is a page past the end of a result that HAS rows, and a fix
   * that collapsed the second to `0 of 0` would be a new lie of exactly the kind R-2 exists
   * to prevent.
   */
  it("reads `0`, never a range starting at a row that was not returned", () => {
    // Positive control first: the same builder over the same figures WITH rows produces the
    // range, so the zero cases below are facts about the guard and not about a stub.
    expect(readoutText({ ...BASE, page: 40, size: 50, rowsOnPage: 50, total: 3706 })).toBe(
      "1,951–2,000 of 3,706",
    );
    // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-312, A-11-3): an
    // unfiltered empty session reads `0 networks`, not `0 of 0`.
    expect(readoutText({ ...BASE, rowsOnPage: 0, total: 0, sessionTotal: 0 })).toBe(
      "0 networks",
    );
    expect(
      readoutText({ ...BASE, page: 40, size: 50, rowsOnPage: 0, total: FILTERED_TOTAL }),
    ).toBe("0 of 1,254");
  });

  it("scopeClause replaces the trailing clause as prose (A-10.1-3)", () => {
    const figures = { ...BASE, total: FILTERED_TOTAL, activeFilters: A_FILTER };
    // Positive control: with no scopeClause the existing clause is unchanged.
    expect(readoutText(figures)).toBe(TWO_FIGURE_READOUT);
    const scoped = { ...figures, scopeClause: " in all sessions" };
    expect(readoutText(scoped)).toBe("1–50 of 1,254 matching · 3,706 in all sessions");
    const last = readoutSegments(scoped).at(-1);
    expect(last).toEqual({ text: " in all sessions", mono: false });
  });

  it("keeps D-81's two-figure form when a filter is active over zero rows", () => {
    // The guard replaces the RANGE segment only. It must not drop the session figure, which
    // is the one thing this readout exists for (`backend/schemas.py`'s named failure).
    expect(
      readoutText({
        ...BASE,
        rowsOnPage: 0,
        total: 0,
        sessionTotal: REF_APS,
        activeFilters: A_FILTER,
      }),
    ).toBe("0 of 0 matching · 3,706 in session");
  });
});

describe("the empty-session readout (D-312, R-11-9, A-11-3)", () => {
  it("an unfiltered 0-AP session reads `0 networks`, the figure mono and the noun prose", () => {
    expect(
      readoutSegments({ ...BASE, rowsOnPage: 0, total: 0, sessionTotal: 0, activeFilters: null }),
    ).toEqual([
      { text: "0", mono: true },
      { text: " networks", mono: false },
    ]);
  });

  it("the filtered-empty form is unchanged", () => {
    expect(
      readoutText({
        ...BASE,
        rowsOnPage: 0,
        total: 0,
        sessionTotal: FILTERED_TOTAL,
        activeFilters: "x",
      }),
    ).toBe("0 of 0 matching · 1,254 in session");
  });

  it("a page past the end is unchanged", () => {
    expect(readoutText({ ...BASE, page: 80, rowsOnPage: 0 })).toBe("0 of 3,706");
  });
});

describe("Pager.css, as written on disk", () => {
  it("declares tabular numerals on the figure class", () => {
    // Guard the guard: an empty or missing stylesheet would make every absence-shaped
    // assertion below vacuous, and `?raw` resolves a missing file to "" rather than
    // failing the import.
    expect(pagerCss.length).toBeGreaterThan(0);
    const figureRule = pagerCss.slice(pagerCss.indexOf(".pager__figure {"));
    expect(figureRule.length).toBeGreaterThan(0);
    expect(figureRule).toContain("font-variant-numeric: tabular-nums");
    expect(figureRule).toContain("font-family: var(--font-mono)");
  });
});

describe("Pager boundaries (D-80)", () => {
  it("disables Previous on page 1", () => {
    renderPager({ page: 1 });
    expect(prevButton().disabled).toBe(true);
  });

  it("disables Next on the last page", () => {
    renderPager({ page: 75, size: 50, rowsOnPage: 6, total: REF_APS });
    expect(nextButton().disabled).toBe(true);
  });

  it("disables NEITHER button mid-result -- the control both claims above need", () => {
    // Without this case, "Previous is disabled" and "Next is disabled" are both satisfied
    // by a component that disables them unconditionally, and neither assertion measures
    // anything. Page 2 of 75: 50 rows shown from offset 50, 3,706 matching.
    renderPager({ page: 2, size: 50, rowsOnPage: 50, total: REF_APS });
    expect(prevButton().disabled).toBe(false);
    expect(nextButton().disabled).toBe(false);
  });

  it("emits the neighbouring page when either button is pressed", async () => {
    const user = userEvent.setup();
    const { onPageChange } = renderPager({ page: 2, rowsOnPage: 50 });
    await user.click(nextButton());
    expect(onPageChange.mock.calls).toEqual([[3]]);
    await user.click(prevButton());
    expect(onPageChange.mock.calls).toEqual([[3], [1]]);
  });

  /**
   * WR-03. The READOUT and the BUTTONS are different roles and must read different
   * sources, which the single `figures.page` conflated.
   *
   * `figures.page` is `landedPage(landed)` -- the page the SERVER answered -- and that is
   * correct for the readout and is 06-14's fix: § B's rule is that the readout must not
   * move until the rows do. But an ACTION is about where the operator has asked to go,
   * which is `state.page`.
   *
   * With the two conflated, on page 1, clicking Next twice inside the request window (a
   * double-click, or any two clicks under ~200 ms): click 1 emits 2 and the URL becomes
   * `page=2`, but `placeholderData: keepPreviousData` holds page 1's rows so `figures.page`
   * is STILL 1; click 2 emits `1 + 1 = 2` again. The operator clicked Next twice and
   * advanced one page, and `setSearchParams` pushed a DUPLICATE history entry -- so the
   * first press of Back appears to do nothing. Prev had the mirror-image bug.
   */
  it("WR-03: Next steps from the REQUESTED page, so a second click inside the window is not swallowed", async () => {
    const user = userEvent.setup();
    // The in-flight state: the server has answered page 1, the operator has asked for 2.
    const { onPageChange } = renderPager({ page: 1, requestedPage: 2 });
    // The readout still describes the LANDED page -- § B is untouched by this fix.
    expect(readout().textContent).toBe(ONE_FIGURE_READOUT);

    await user.click(nextButton());
    // 3, not 2. Emitting 2 again is the swallowed click and the duplicate history entry.
    expect(onPageChange.mock.calls).toEqual([[3]]);
  });

  it("WR-03: Prev likewise steps from the REQUESTED page", async () => {
    const user = userEvent.setup();
    // Landed on 3, the operator has already asked for 2 and it is in flight.
    const { onPageChange } = renderPager({
      page: 3,
      requestedPage: 2,
      rowsOnPage: 50,
    });
    await user.click(prevButton());
    expect(onPageChange.mock.calls).toEqual([[1]]);
  });

  it("WR-03: the disabled flags stay on the LANDED figures", async () => {
    // They are claims about the result that EXISTS, not about where the operator is
    // heading, so they keep reading `figures`. Landed on the last page: Next is disabled
    // even though a further page has been requested, because no such result exists.
    renderPager({
      page: 75,
      requestedPage: 76,
      rowsOnPage: 6,
      total: REF_APS,
    });
    expect(nextButton().disabled).toBe(true);
    expect(prevButton().disabled).toBe(false);
    expect(readout().textContent).toBe(LAST_PAGE_READOUT);
  });
});

describe("Pager rows-per-page (D-80)", () => {
  it("offers 50 / 100 / 200 and emits the chosen size unchanged", async () => {
    const user = userEvent.setup();
    const { onSizeChange } = renderPager({ size: 50 });
    const select = screen.getByTestId("pager-size") as HTMLSelectElement;
    expect(Array.from(select.options).map((option) => option.value)).toEqual([
      "50",
      "100",
      "200",
    ]);
    await user.selectOptions(select, "200");
    // 200 is MAX_PAGE_SIZE and is emitted VERBATIM. Nothing is clamped here: the ceiling
    // is the server's, declared once, and a second one in the client is how a bound
    // drifts without anything failing (T-06-43).
    expect(onSizeChange.mock.calls).toEqual([[200]]);
  });

  it("shows an out-of-vocabulary size rather than silently reading as 50", () => {
    // `?size=500` earns a 422 from the route and D-93 arm 2 renders it. A select whose
    // value matches no option displays its FIRST option, which would have this control
    // reporting 50 for a request that asked for 500 -- a control lying about the URL it
    // mirrors. Not clamped, not corrected: shown.
    renderPager({ size: 500 });
    const select = screen.getByTestId("pager-size") as HTMLSelectElement;
    expect(select.value).toBe("500");
    expect(Array.from(select.options).map((option) => option.value)).toEqual([
      "50",
      "100",
      "200",
      "500",
    ]);
  });
});

describe("Pager hideSize (10.2-05, R-10.2-2)", () => {
  it("renders no Rows per page select when hideSize is set", () => {
    renderPager({ hideSize: true });
    expect(screen.queryByTestId("pager-size")).toBeNull();
    expect(screen.queryByLabelText("Rows per page")).toBeNull();
    expect(screen.getByTestId("pager-readout")).toBeTruthy();
  });

  it("renders the select unchanged without the prop", () => {
    renderPager();
    expect(screen.getByLabelText("Rows per page")).toBeTruthy();
    expect(screen.getByTestId("pager-size")).toBeTruthy();
  });
});

describe("the excluded-placeholder clause (D-349, R-13-5)", () => {
  const P = { placeholderExcluded: 1 };
  it("appends the clause in every arm", () => {
    expect(readoutText({ ...BASE, ...P })).toBe(
      `${readoutText(BASE)} · 1 null-BSSID pseudo-AP excluded`,
    );
    expect(readoutText({ ...BASE, total: FILTERED_TOTAL, activeFilters: A_FILTER, ...P })).toBe(
      `${TWO_FIGURE_READOUT} · 1 null-BSSID pseudo-AP excluded`,
    );
    expect(readoutText({ ...BASE, rowsOnPage: 0, total: 0, sessionTotal: 0, ...P })).toBe(
      "0 networks · 1 null-BSSID pseudo-AP excluded",
    );
    expect(readoutText({ ...BASE, page: 40, size: 50, rowsOnPage: 0, total: 3706, ...P })).toBe(
      "0 of 3,706 · 1 null-BSSID pseudo-AP excluded",
    );
  });
  it("pluralises and is byte-identical at 0 or absent", () => {
    expect(readoutText({ ...BASE, placeholderExcluded: 2 })).toMatch(
      / · 2 null-BSSID pseudo-APs excluded$/,
    );
    expect(readoutText({ ...BASE, placeholderExcluded: 0 })).toBe(readoutText(BASE));
  });
  it("sets the figure mono and the prose as prose", () => {
    const segs = readoutSegments({ ...BASE, ...P }).slice(-3);
    expect(segs).toEqual([
      { text: " · ", mono: false },
      { text: "1", mono: true },
      { text: " null-BSSID pseudo-AP excluded", mono: false },
    ]);
  });
});
