/**
 * `SummaryRow` (SESS-01, D-06/D-07/D-08), plus `EmptyState` and `Skeleton`.
 *
 * WHY THE THREE COMPONENTS SHARE ONE TEST FILE. `05-09-PLAN.md`'s task 1 names exactly
 * one test file for the three components it builds. They are the three states of the
 * same region of the page -- the metric row, what sits under it when the list is empty,
 * and what sits under it while the list loads -- and the D-08 assertion below is
 * precisely that the first is present in the same render as the second.
 *
 * ON DISCRIMINATION. Two of the assertions here were written to fail against a
 * plausible wrong implementation, not merely to pass against the right one:
 *
 *   - The label assertion compares an ORDERED ARRAY of the label nodes' exact text.
 *     `toContain("Unique APs")` would pass against a row that also rendered a stray
 *     `APs`, and `toContain("APs")` would pass against the shortened label D-06
 *     forbids -- `APs` is a SUBSTRING of `Unique APs`, so a substring assertion cannot
 *     separate the two forms at all. The array comparison is exact on both count and
 *     order.
 *   - The D-08 case asserts the row element IS in the document. A component that
 *     returned `null` for an empty summary would satisfy every "does not contain a
 *     wrong string" assertion in this file vacuously.
 */

import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { SummaryRow } from "./SummaryRow.tsx";
import { EmptyState } from "./EmptyState.tsx";
import { Skeleton } from "./Skeleton.tsx";
import skeletonCss from "./Skeleton.css?raw";
import summaryRowCss from "./SummaryRow.css?raw";
import { summaryEmpty, summaryRef } from "../test/fixtures.ts";

/** The exact strings D-06 fixes. Shortening either `Unique` form is the defect. */
const EXPECTED_LABELS = ["Sessions", "Unique APs", "Unique clients", "GPS coverage"];

function labelsOf(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll(".metric__label")).map(
    (n) => n.textContent ?? "",
  );
}

describe("SummaryRow (SESS-01)", () => {
  it("renders the four D-06 labels exactly, in document order", () => {
    const { container } = render(<SummaryRow summary={summaryRef} />);
    expect(labelsOf(container)).toEqual(EXPECTED_LABELS);
  });

  it("never renders the shortened forms D-06 forbids", () => {
    // The engine DEDUPLICATES access points and clients across sessions, so the word
    // `Unique` is what keeps the figure from being read as a per-session total. A bare
    // `APs` here would be a different claim about the same number.
    const { container } = render(<SummaryRow summary={summaryRef} />);
    const labels = labelsOf(container);
    expect(labels).not.toContain("APs");
    expect(labels).not.toContain("Clients");
    expect(labels).not.toContain("clients");
  });

  it("renders the DB-wide figures with thousands grouping", () => {
    render(<SummaryRow summary={summaryRef} />);
    expect(screen.getByTestId("metric-sessions").textContent).toBe("4");
    expect(screen.getByTestId("metric-aps").textContent).toBe("3,706");
    expect(screen.getByTestId("metric-clients").textContent).toBe("728");
    expect(screen.getByTestId("metric-gps_coverage").textContent).toBe("91.2%");
  });

  it("D-07: discloses the interpolated share in a sub-line beneath the headline", () => {
    // The headline is a COMBINED figure. Folding the interpolated quarter of it
    // silently into `91.2%` would present an estimate as a measurement, which is the
    // one thing the project's core value forbids.
    render(<SummaryRow summary={summaryRef} />);
    expect(screen.getByTestId("metric-gps_coverage-sub").textContent).toBe(
      "84.8% track · 6.4% interpolated · 0.0% native",
    );
  });

  it("D-575: the coverage title states its base for each collector mix", () => {
    const title = (kinds: ("airodump" | "kismet")[]) => {
      const { unmount } = render(
        <SummaryRow summary={{ ...summaryRef, sightings: 36894, collector_kinds: kinds }} />,
      );
      const t = screen.getByTestId("metric-gps_coverage").getAttribute("title");
      unmount();
      return t;
    };
    expect(title(["airodump", "kismet"])).toBe("of 36,894 sightings and logged packets");
    expect(title(["airodump"])).toBe("of 36,894 sightings");
    expect(title(["kismet"])).toBe("of 36,894 logged packets");
  });

  it("D-575: native is named in the sub-line even at 0.0%, and nonzero native shows", () => {
    render(
      <SummaryRow summary={{ ...summaryRef, native: 5, pct_native: 12.5 }} />,
    );
    expect(screen.getByTestId("metric-gps_coverage-sub").textContent).toBe(
      "84.8% track · 6.4% interpolated · 12.5% native",
    );
  });

  it("D-575: the singular base reads 'logged packet' at one", () => {
    render(
      <SummaryRow summary={{ ...summaryRef, sightings: 1, collector_kinds: ["kismet"] }} />,
    );
    expect(screen.getByTestId("metric-gps_coverage").getAttribute("title")).toBe(
      "of 1 logged packet",
    );
  });

  it("D-575: an empty database gets no base title", () => {
    render(<SummaryRow summary={summaryEmpty} />);
    expect(screen.getByTestId("metric-gps_coverage").getAttribute("title")).toBeNull();
  });

  it("D-08: an empty database renders honest zeros and the row is NOT hidden", () => {
    render(<SummaryRow summary={summaryEmpty} />);

    // Presence first: a component that rendered nothing would make every assertion
    // below it unreachable rather than false.
    const row = screen.getByTestId("summary-row");
    expect(row).toBeDefined();
    expect(row.isConnected).toBe(true);

    expect(screen.getByTestId("metric-sessions").textContent).toBe("0");
    expect(screen.getByTestId("metric-aps").textContent).toBe("0");
    expect(screen.getByTestId("metric-clients").textContent).toBe("0");
    expect(screen.getByTestId("metric-gps_coverage").textContent).toBe("0.0%");
  });

  it("D-08: the empty sub-line reads `no sightings yet`, not a split of nothing", () => {
    render(<SummaryRow summary={summaryEmpty} />);
    const sub = screen.getByTestId("metric-gps_coverage-sub");
    expect(sub.textContent).toBe("no sightings yet");
    // `0.0% track · 0.0% interpolated` would be a tier breakdown of a set with no
    // members -- arithmetically defensible, and a statement about positioning quality
    // that no sighting supports.
    expect(sub.textContent).not.toContain("track");
    expect(sub.textContent).not.toContain("interpolated");
  });
});

/**
 * `EmptyState` after plan 06-05's generalisation.
 *
 * **THE THREE SESSION-LIST STRINGS MOVED TO THE CALL SITE, so the assertions that
 * pinned them moved with them.** They now live in `routes/SessionList.test.tsx`'s D-08
 * case, which renders the real route and therefore reads what `SessionList.tsx`
 * actually passes. That is strictly stronger than what stood here: the old form
 * asserted the COMPONENT's hard-coded copy, and would have stayed green against a
 * route that passed different strings into a component whose internal defaults were
 * still right. 06-05-PLAN's criterion that this file's diff stay EMPTY was therefore
 * unsatisfiable against correct code -- the widening it mandates deletes the `onPick`
 * prop these three cases passed and the strings they read (recorded as a Rule 2
 * deviation in `06-05-SUMMARY.md`).
 *
 * What remains here is the only property the generalised component still owns: it
 * renders what it is handed, and contributes no copy of its own.
 */
describe("EmptyState (D-08, generalised in 06-05)", () => {
  const FILTER_BODY =
    'This session holds 3,706 networks. None of them match Search "cafe".';

  it("renders the heading, body and action label it is given", () => {
    render(
      <EmptyState
        heading="No networks match these filters"
        body={FILTER_BODY}
        action={{ label: "Clear filters", onClick: () => {} }}
      />,
    );
    expect(
      screen.getByRole("heading", { name: "No networks match these filters" }),
    ).toBeDefined();
    expect(screen.getByTestId("empty-state").textContent).toContain(FILTER_BODY);
    expect(screen.getByRole("button", { name: "Clear filters" })).toBeDefined();
  });

  /**
   * The discriminating case. A widening that kept the old strings as fallbacks --
   * rendering them alongside or instead of the props -- satisfies every assertion
   * above. This one reads the panel's COMPLETE text and compares it to exactly the
   * three strings passed in, so any sentence of the component's own reddens it.
   */
  it("contributes no copy of its own beyond what it is handed", () => {
    render(
      <EmptyState
        heading="H"
        body="B"
        action={{ label: "A", onClick: () => {} }}
      />,
    );
    expect(screen.getByTestId("empty-state").textContent).toBe("HBA");
  });

  it("invokes the action's onClick when the button is activated", async () => {
    const onClick = vi.fn();
    render(
      <EmptyState heading="H" body="B" action={{ label: "Go", onClick }} />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Go" }));
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  /**
   * `--primary` is the default because it is what the session list and D-93 arm 1 both
   * want; UI-SPEC section D's `Go to the last page` is `--secondary`. Asserting the
   * CLASS and not merely that a button exists is what separates the two, since jsdom
   * applies no stylesheet and the rendered text is identical either way.
   */
  it("defaults the action to primary and honours an explicit secondary", () => {
    const { unmount } = render(
      <EmptyState heading="H" body="B" action={{ label: "Go", onClick: () => {} }} />,
    );
    expect(screen.getByRole("button", { name: "Go" }).className).toContain(
      "btn--primary",
    );
    unmount();

    render(
      <EmptyState
        heading="H"
        body="B"
        action={{ label: "Last", onClick: () => {}, variant: "secondary" }}
      />,
    );
    const el = screen.getByRole("button", { name: "Last" });
    expect(el.className).toContain("btn--secondary");
    expect(el.className).not.toContain("btn--primary");
  });

  /** `body` is ReactNode, not string: D-93 arm 1 emphasises the filter clause. */
  it("accepts a ReactNode body", () => {
    render(
      <EmptyState
        heading="H"
        body={<span data-testid="body-node">nested</span>}
        action={{ label: "A", onClick: () => {} }}
      />,
    );
    expect(screen.getByTestId("body-node").textContent).toBe("nested");
  });
});

/**
 * Skeleton.css read as TEXT, for the same reason CollectorBadge.test.tsx does it:
 * jsdom does not apply an imported stylesheet, so `getComputedStyle` would report
 * nothing either way. The named guard below is what keeps this from going vacuous --
 * vitest stubs CSS imports to an EMPTY STRING unless `test.css: true` is set, and four
 * `toMatch` calls over `""` report green while examining nothing.
 */
function cssBlock(selector: string): string {
  const start = skeletonCss.indexOf(`${selector} {`);
  expect(start, `${selector} is not declared in Skeleton.css`).toBeGreaterThan(-1);
  return skeletonCss.slice(start, skeletonCss.indexOf("}", start));
}

describe("Skeleton", () => {
  it("renders three placeholder blocks by default", () => {
    const { container } = render(<Skeleton />);
    expect(container.querySelectorAll(".skeleton__block")).toHaveLength(3);
  });

  it("honours an explicit count", () => {
    const { container } = render(<Skeleton count={5} />);
    expect(container.querySelectorAll(".skeleton__block")).toHaveLength(5);
  });

  it("is hidden from assistive technology and announces loading once", () => {
    render(<Skeleton />);
    const el = screen.getByTestId("skeleton");
    expect(el.getAttribute("aria-busy")).toBe("true");
    expect(el.getAttribute("aria-label")).toBe("Loading sessions");
  });

  it("disables the shimmer under prefers-reduced-motion: reduce", () => {
    // Guard first: prove the stylesheet arrived with content at all.
    expect(skeletonCss.length, "Skeleton.css imported empty").toBeGreaterThan(100);
    expect(skeletonCss).toContain("@media (prefers-reduced-motion: reduce)");
    const reduced = skeletonCss.slice(
      skeletonCss.indexOf("@media (prefers-reduced-motion: reduce)"),
    );
    expect(reduced).toMatch(/animation:\s*none/);
    // And the shimmer genuinely exists outside that block, so the `none` is turning
    // something off rather than being the only declaration in the file.
    expect(cssBlock(".skeleton__block")).toMatch(/animation:/);
  });
});

/**
 * The `rows` variant, added in plan 06-05 for `06-UI-SPEC.md` section A.
 *
 * The four cases above are UNTOUCHED, and that is the point of both new props having a
 * default: `SessionList.tsx:77`'s `<Skeleton count={3} />` and the `Loading sessions`
 * assertion two describes up are the guard that this widening did not move the shipped
 * session list. A future author who deletes either default breaks exactly those.
 *
 * ON THE CSS CASES. jsdom applies no imported stylesheet, so a test that rendered
 * `variant="rows"` and read `getComputedStyle().height` would report nothing either
 * way -- the phase's standing hazard in its blind-by-environment shape. The geometry is
 * therefore asserted against the stylesheet TEXT through `cssBlock`, which fails by name
 * when the selector is absent and is guarded against vitest's empty-string CSS stub by
 * the length check above.
 */
describe("Skeleton — the rows variant (06-UI-SPEC § A)", () => {
  it("draws the requested number of row blocks and announces the label it is given", () => {
    const { container } = render(
      <Skeleton count={10} variant="rows" label="Loading networks" />,
    );
    const el = screen.getByTestId("skeleton");
    expect(container.querySelectorAll(".skeleton__block")).toHaveLength(10);
    expect(el.getAttribute("aria-busy")).toBe("true");
    expect(el.getAttribute("aria-label")).toBe("Loading networks");
    expect(el.classList.contains("skeleton--rows")).toBe(true);
  });

  /**
   * The discriminating half. A variant prop that was accepted and ignored satisfies the
   * count and the label above, because `count` and `label` are separate props. This
   * reads the default render and requires the modifier class to be ABSENT -- so a
   * component that always emitted it, or never emitted it, reddens on one side or the
   * other.
   */
  it("emits no modifier class and keeps Loading sessions when given neither prop", () => {
    render(<Skeleton />);
    const el = screen.getByTestId("skeleton");
    expect(el.classList.contains("skeleton--rows")).toBe(false);
    expect(el.className).toBe("skeleton");
    expect(el.getAttribute("aria-label")).toBe("Loading sessions");
  });

  it("sizes the row block from --table-row-h, with no size literal of its own", () => {
    const rule = cssBlock(".skeleton--rows .skeleton__block");
    expect(rule).toMatch(/height:\s*var\(--table-row-h\)/);
    expect(rule).toMatch(/border-radius:\s*var\(--radius-sm\)/);
    // The height is the token and nothing else. A `height: 40px` that happened to equal
    // the token today would satisfy the first assertion's intent while decoupling the
    // skeleton from the table's density -- which is the one thing --table-row-h's own
    // comment in tokens.css warns against.
    expect(rule).not.toMatch(/\d+px/);
  });

  /**
   * The shimmer is REUSED, not reimplemented. Asserting the keyframes count rather than
   * merely that the animation works: a second `@keyframes` block would mean the
   * `prefers-reduced-motion` gate -- which names one animation -- silently stopped
   * covering the rows variant.
   */
  it("adds no second animation", () => {
    expect(skeletonCss.match(/@keyframes/g)).toHaveLength(1);
    expect(cssBlock(".skeleton--rows .skeleton__block")).not.toMatch(/animation:/);
  });
});

/*
 * 11-02 D-313 / R-11-3: the coverage headline names the sessions it cannot speak
 * for. Every row also re-asserts the headline and sub-line 1 byte for byte, so a
 * change that moved them while adding the trackless line goes red here.
 */
describe("SummaryRow trackless sub-line (D-313)", () => {
  const TRACKLESS = "metric-gps_coverage-trackless";

  function renderWith(k: number, n: number, base = summaryRef) {
    const view = render(
      <SummaryRow summary={{ ...base, sessions: n, sessions_without_track: k }} />,
    );
    return view;
  }

  function expectUnchangedHeadline() {
    expect(screen.getByTestId("metric-gps_coverage").textContent).toBe("91.2%");
    expect(screen.getByTestId("metric-gps_coverage-sub").textContent).toBe(
      "84.8% track · 6.4% interpolated · 0.0% native",
    );
  }

  it("k = 0 renders no trackless line", () => {
    renderWith(0, 3);
    expect(screen.queryByTestId(TRACKLESS)).toBeNull();
    expectUnchangedHeadline();
  });

  it("k = 2, n = 3 reads `2 of 3 sessions have no track, so none of their sightings are located`", () => {
    renderWith(2, 3);
    expect(screen.getByTestId(TRACKLESS).textContent).toBe(
      "2 of 3 sessions have no track, so none of their sightings are located",
    );
    expect(screen.getByTestId(TRACKLESS).className).toBe("metric__sub");
    expectUnchangedHeadline();
  });

  it("k = 1, n = 2 reads `1 of 2 sessions has no track, so none of its sightings are located`", () => {
    renderWith(1, 2);
    expect(screen.getByTestId(TRACKLESS).textContent).toBe(
      "1 of 2 sessions has no track, so none of its sightings are located",
    );
    expectUnchangedHeadline();
  });

  it("k = 1, n = 1 reads `1 of 1 session has no track, so none of its sightings are located`", () => {
    renderWith(1, 1);
    expect(screen.getByTestId(TRACKLESS).textContent).toBe(
      "1 of 1 session has no track, so none of its sightings are located",
    );
    expectUnchangedHeadline();
  });

  it("renders both figures through count()", () => {
    renderWith(1234, 2000);
    expect(screen.getByTestId(TRACKLESS).textContent).toBe(
      "1,234 of 2,000 sessions have no track, so none of their sightings are located",
    );
    expectUnchangedHeadline();
  });

  it("follows sub-line 1 in document order", () => {
    const { container } = renderWith(2, 3);
    const subs = Array.from(container.querySelectorAll(".metric__sub")).map(
      (n) => n.getAttribute("data-testid"),
    );
    expect(subs).toEqual(["metric-gps_coverage-sub", TRACKLESS]);
  });

  it("an empty database renders no trackless line and its sub-line is unchanged", () => {
    render(<SummaryRow summary={{ ...summaryEmpty, sessions_without_track: 0 }} />);
    expect(screen.queryByTestId(TRACKLESS)).toBeNull();
    expect(screen.getByTestId("metric-gps_coverage").textContent).toBe("0.0%");
    expect(screen.getByTestId("metric-gps_coverage-sub").textContent).toBe("no sightings yet");
  });

  it("sessions without sightings render no trackless line even when k > 0", () => {
    render(<SummaryRow summary={{ ...summaryEmpty, sessions: 1, sessions_without_track: 1 }} />);
    expect(screen.queryByTestId(TRACKLESS)).toBeNull();
    expect(screen.getByTestId("metric-gps_coverage-sub").textContent).toBe("no sightings yet");
  });

  it("G1-6: the metric labels are eyebrows (mono, uppercase, tracked)", () => {
    const start = summaryRowCss.indexOf(".metric__label {");
    expect(start).toBeGreaterThan(-1);
    const block = summaryRowCss.slice(start, summaryRowCss.indexOf("}", start));
    expect(block).toMatch(/font-size:\s*var\(--text-eyebrow\)/);
    expect(block).toMatch(/letter-spacing:\s*var\(--tracking-eyebrow\)/);
    expect(block).toMatch(/text-transform:\s*uppercase/);
  });
});

/*
 * N-11 / D-771. jsdom does no layout: the 72 px label pitch on the S1 phone artboard (UNIQUE
 * CLIENTS 72 px under SESSIONS) is the rendered measurement on the built bundle (29-25 SUMMARY).
 * This row pins the resolved cascade of the injected sheet: the phone base rule's row gap is
 * --space-md and its column gap stays --space-xl.
 */
describe("SummaryRow phone stat grid gaps (N-11, D-771)", () => {
  it("the base rule resolves row-gap --space-md and column-gap --space-xl", () => {
    const sheet = document.createElement("style");
    sheet.textContent = summaryRowCss;
    document.head.appendChild(sheet);
    try {
      const { container } = render(<SummaryRow summary={summaryRef} />);
      const cs = getComputedStyle(container.querySelector(".summary-row") as HTMLElement);
      expect(cs.getPropertyValue("row-gap")).toBe("var(--space-md)");
      expect(cs.getPropertyValue("column-gap")).toBe("var(--space-xl)");
    } finally {
      sheet.remove();
    }
  });
});
