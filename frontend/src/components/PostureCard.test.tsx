/**
 * `PostureCard` -- the one component that lays out every posture card (Phase 07.4,
 * PQC-04 / PQC-05; 07.4-UI-SPEC § Card anatomy, § Color, § Accessibility; R-07.4-2,
 * D-197, D-198, T-06-24).
 *
 * ON COLOUR. jsdom paints nothing, so the palette rules are a census over the
 * comment-stripped stylesheet text (`?raw`), guarded by a non-empty floor so the census
 * cannot pass over an empty stub (the `PqcChip.test.tsx` method).
 */

import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { act, render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import { PQC_TONE } from "./PqcChip.tsx";
import { PostureCard } from "./PostureCard.tsx";
import type { CardView, RowView } from "../format/posture.ts";
import cardCss from "./PostureCard.css?raw";
import tokensCss from "../styles/tokens.css?raw";

/** The stylesheet with every comment removed, so a token named in a comment cannot count. */
const css = cardCss.replace(/\/\*[\s\S]*?\*\//g, "");

/** Every `selector { body }` rule in the stripped stylesheet (innermost blocks). */
const rules = Array.from(css.matchAll(/([^{}]+)\{([^{}]*)\}/g)).map((m) => ({
  selector: m[1].trim(),
  body: m[2],
}));

function ruleBody(selector: string): string {
  const hit = rules.filter((r) => r.selector === selector);
  expect(hit.length, `missing rule ${selector}`).toBe(1);
  return hit[0].body;
}

describe("PqcChip exports the single bucket palette (D-198, A-07.4-6)", () => {
  it("PQC_TONE is exported and is the 07.2 table", () => {
    expect(PQC_TONE).toEqual({
      broken_today: "danger",
      quantum_vulnerable: "warning",
      quantum_weakened: "outline",
      pqc_safe: "success",
      unknown: "neutral",
    });
  });
});

describe("tokens.css -- the four Phase 07.4 sizing tokens", () => {
  it.each([
    ["--posture-bar-h", "16px"],
    ["--posture-rowbar-h", "8px"],
    ["--posture-rowbar-w", "96px"],
    ["--posture-seg-min", "4px"],
  ])("declares %s: %s exactly once", (name, value) => {
    const decl = new RegExp(`${name}:\\s*([^;]+);`, "g");
    const hits = Array.from(tokensCss.matchAll(decl));
    expect(hits.length).toBe(1);
    expect(hits[0][1].trim()).toBe(value);
  });
});

describe("PostureCard.css -- palette and literal census (UI-SPEC § Color rules 1-2)", () => {
  it("is not empty (jsdom cannot see paint)", () => {
    expect(cardCss.length, "PostureCard.css imported empty").toBeGreaterThan(100);
    expect(rules.length).toBeGreaterThan(0);
  });

  it("rule 1: no --color-data-blue anywhere", () => {
    expect(rules.length).toBeGreaterThan(0);
    expect((css.match(/--color-data-blue/g) ?? []).length).toBe(0);
  });

  it("rule 2: --color-success appears only inside .posture-fill--success", () => {
    const success = rules.filter((r) => r.body.includes("--color-success"));
    expect(success.length).toBeGreaterThan(0);
    expect(success.map((r) => r.selector)).toEqual([".posture-fill--success"]);
  });

  it("every px literal outside an @media prelude is 1px", () => {
    expect(rules.length).toBeGreaterThan(0);
    // The inherited 640 breakpoint is an @media prelude; strip preludes before the scan.
    const body = css.replace(/@media[^{]*\{/g, "{");
    const px = body.match(/\d*\.?\d+px/g) ?? [];
    expect(px.length, "expected at least the 1px borders").toBeGreaterThan(0);
    expect(px.filter((p) => p !== "1px")).toEqual([]);
  });

  it("uses tokens only: no hex colour literal", () => {
    expect(rules.length).toBeGreaterThan(0);
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
  });

  it("the outline fill is surface with an inset 1px border-strong edge", () => {
    const body = ruleBody(".posture-fill--outline");
    expect(body).toContain("background: var(--color-surface)");
    expect(body).toContain("box-shadow: inset 0 0 0 1px var(--color-border-strong)");
  });

  it("bars are square: seg, row track and row fill read --radius-bar, never --radius-xs (D-722)", () => {
    for (const sel of [".posture-bar__seg", ".posture-rowbar", ".posture-rowbar__fill"]) {
      expect(ruleBody(sel), sel).toContain("border-radius: var(--radius-bar)");
    }
    expect(css).not.toContain("--radius-xs");
  });

  it("D-755: below 640 the numeric header cells use --space-xs inline padding, tokens only", () => {
    const m = css.match(/@media \(max-width: 639px\)\s*\{[\s\S]*?\.posture-table thead th\.posture-table__num\s*\{([^}]*)\}/);
    expect(m, "missing the D-755 rule inside the 639px block").not.toBeNull();
    expect(m![1]).toContain("padding-inline: var(--space-xs)");
  });

  it("declares every tone fill, the bar geometry, and hides row bars below 640px", () => {
    for (const tone of ["danger", "warning", "outline", "success", "neutral", "ink-muted"]) {
      ruleBody(`.posture-fill--${tone}`);
    }
    expect(ruleBody(".posture-bar")).toContain("height: var(--posture-bar-h)");
    expect(ruleBody(".posture-bar__seg")).toContain("min-width: var(--posture-seg-min)");
    expect(ruleBody(".posture-rowbar")).toContain("width: var(--posture-rowbar-w)");
    expect(ruleBody(".posture-rowbar__fill")).toContain("min-width: var(--posture-seg-min)");
    expect(css).toMatch(/@media \(max-width: 639px\)\s*\{\s*\.posture-table__bar\s*\{\s*display: none;/);
  });

  // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-306, A-11-10): the
  // 07.4-11 row pinned a 640-1023 nowrap band for numeric headers; card 8 overflowed 264px
  // at 640 inside it (11-RESEARCH). Headers wrap at every width (D-306's wrap rule is kept).
  // The font contract moved under D-754: G1-6 mono uppercase eyebrows, replacing D-306's sans.
  it("numeric column headers are mono eyebrows and wrap at every width (D-306 wrap, D-754 font)", () => {
    // D-755 adds a second rule for this selector inside the 639px block; this pin reads the top-level one.
    const outsideMedia = css.replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
    const headMatch = outsideMedia.match(/\.posture-table thead th\.posture-table__num\s*\{([^}]*)\}/);
    expect(headMatch, "missing top-level numeric header rule").not.toBeNull();
    const head = headMatch![1];
    expect(head).toContain("text-align: end");
    expect(head).toContain("font-family: var(--font-mono)");
    expect(head).toContain("white-space: normal");
    expect(css).not.toContain("(max-width: 639px), (min-width: 1024px)");
    // The header rule sits outside every @media block: it is a top-level rule.
    const topLevel = css.replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
    expect(topLevel).toContain(".posture-table thead th.posture-table__num");
  });

  it("numeric cells stay mono, tabular and nowrap (07.4-11, D-306)", () => {
    const cell = ruleBody(".posture-table__num");
    expect(cell).toContain("text-align: end");
    expect(cell).toContain("font-family: var(--font-mono)");
    expect(cell).toContain("font-variant-numeric: tabular-nums");
    expect(cell).toContain("white-space: nowrap");
  });

  it("the PQC chip may wrap inside posture tables only (R-11-7)", () => {
    expect(ruleBody(".posture-table .pqc-chip")).toContain("white-space: normal");
  });

  it("card-1 count links are --touch-min wide as well as tall (D-298 U2, R-11-4)", () => {
    const link = ruleBody(".posture-table__link");
    expect(link).toContain("min-height: var(--touch-min)");
    expect(link).toContain("min-width: var(--touch-min)");
    expect(link).toContain("justify-content: flex-end");
  });
});

// --- the component (UI-SPEC § Card anatomy, § Accessibility) ---------------------------

function rowOf(fields: Partial<RowView> & Pick<RowView, "key" | "label" | "cells">): RowView {
  return {
    indent: false,
    chipBucket: null,
    link: null,
    bar: null,
    group: 1,
    foot: false,
    ...fields,
  };
}

/** A hand-built view exercising every part of the anatomy; no builder is involved. */
function fullView(overrides: Partial<CardView> = {}): CardView {
  return {
    key: "buckets",
    title: "Post-quantum buckets",
    denominator: "Every one of the 3,706 access points is in exactly one bucket.",
    context: null,
    stats: [
      { label: "Quantum-vulnerable", value: "837", sub: "22.6% of all access points", display: true },
      { label: "Broken today", value: "410", sub: null, display: false },
    ],
    composite: [
      { bucket: "broken_today", tone: "danger", count: 410 },
      { bucket: "quantum_vulnerable", tone: "warning", count: 837 },
      { bucket: "quantum_weakened", tone: "outline", count: 2176 },
    ],
    columns: [
      { label: "Bucket", numeric: false, bar: false },
      { label: "Access points", numeric: true, bar: false },
      { label: "% of all", numeric: true, bar: false },
      { label: "", numeric: false, bar: true },
    ],
    rows: [
      rowOf({
        key: "quantum_vulnerable",
        label: "Quantum-vulnerable",
        chipBucket: "quantum_vulnerable",
        link: {
          to: "/sessions/7/networks?pqc=quantum_vulnerable",
          srSuffix: " Quantum-vulnerable access points: open the network table filtered to this bucket",
          title: "Open the network table filtered to Quantum-vulnerable",
        },
        cells: [
          { kind: "count", visible: "837" },
          { kind: "pct", visible: "22.6%" },
        ],
        bar: { tone: "warning", pct: 22.6, count: 837 },
      }),
      rowOf({
        key: "vendor",
        label: "Acme <b>Corp</b>",
        indent: true,
        cells: [
          { kind: "count", visible: "1" },
          {
            kind: "lt",
            visible: "<0.1%",
            spoken: "less than 0.1 percent",
            title: "1 of 3,706: more than zero, less than 0.1% after rounding",
          },
        ],
        bar: { tone: "ink-muted", pct: 0, count: 1 },
      }),
      rowOf({
        key: "zero",
        label: "Zero row",
        cells: [
          { kind: "count", visible: "0" },
          { kind: "unknown", visible: "—", title: "the server returned no percentage for this row" },
        ],
      }),
      rowOf({
        key: "not_captured",
        label: "Unknown: beacon had no RSN element",
        group: 2,
        cells: [
          { kind: "count", visible: "234" },
          {
            kind: "na",
            visible: "n/a",
            spoken: "not applicable",
            title: "not part of the RSN-element denominator",
          },
        ],
        bar: { tone: "__proto__", pct: 6.3, count: 234 },
      }),
      rowOf({
        key: "total",
        label: "Total",
        foot: true,
        cells: [
          { kind: "count", visible: "3,706" },
          { kind: "text", visible: "100.0%" },
        ],
      }),
    ],
    notes: ["First note.", "Second note."],
    notParsed: null,
    scrolls: false,
    ...overrides,
  };
}

function renderCard(view: CardView, headingLevel?: 4 | 5): HTMLElement {
  const { container } = render(
    <MemoryRouter basename="/app" initialEntries={["/app/sessions/7/pqc"]}>
      <PostureCard view={view} headingLevel={headingLevel} />
    </MemoryRouter>,
  );
  return container;
}

describe("PostureCard -- one component for every CardView (R-07.4-2)", () => {
  it("is a group labelled by its h4 title, with a described, captioned table", () => {
    const c = renderCard(fullView());
    const root = c.querySelector<HTMLElement>(".posture-card")!;
    expect(root.getAttribute("role")).toBe("group");
    expect(root.getAttribute("aria-labelledby")).toBe("posture-buckets-title");
    expect(root.getAttribute("data-card")).toBe("buckets");
    const h4 = c.querySelector("h4#posture-buckets-title");
    expect(h4?.textContent).toBe("Post-quantum buckets");
    const denom = c.querySelector("p#posture-buckets-denom");
    expect(denom?.textContent).toMatch(/^Every one of the 3,706/);
    const table = c.querySelector("table.posture-table")!;
    expect(table.getAttribute("aria-describedby")).toBe("posture-buckets-denom");
    const caption = table.querySelector("caption")!;
    expect(caption.className).toBe("visually-hidden");
    expect(caption.textContent).toBe("Post-quantum buckets");
    const colHeads = Array.from(table.querySelectorAll("thead th"));
    expect(colHeads.length).toBeGreaterThan(0);
    for (const th of colHeads) expect(th.getAttribute("scope")).toBe("col");
    const rowHeads = Array.from(table.querySelectorAll("tbody th, tfoot th"));
    expect(rowHeads.length).toBe(5);
    for (const th of rowHeads) expect(th.getAttribute("scope")).toBe("row");
  });

  it("renders stats as a dl, Display only where the view says so", () => {
    const c = renderCard(fullView());
    const dl = c.querySelector("dl.posture-card__stats")!;
    expect(dl).not.toBeNull();
    const stats = Array.from(dl.querySelectorAll(".posture-stat"));
    expect(stats.length).toBe(2);
    expect(stats[0].querySelector("dt")?.textContent).toBe("Quantum-vulnerable");
    const v0 = stats[0].querySelector("dd.posture-stat__value")!;
    expect(v0.textContent).toBe("837");
    expect(v0.classList.contains("posture-stat__value--display")).toBe(true);
    expect(stats[0].querySelector("dd.posture-stat__sub")?.textContent).toBe(
      "22.6% of all access points",
    );
    const v1 = stats[1].querySelector("dd.posture-stat__value")!;
    expect(v1.classList.contains("posture-stat__value--display")).toBe(false);
    expect(stats[1].querySelector(".posture-stat__sub")).toBeNull();
  });

  it("the composite bar and every row-bar cell are aria-hidden (D-197)", () => {
    const c = renderCard(fullView());
    const bar = c.querySelector(".posture-bar")!;
    expect(bar).not.toBeNull();
    expect(bar.getAttribute("aria-hidden")).toBe("true");
    const barCells = Array.from(c.querySelectorAll("tbody td.posture-table__bar, tfoot td.posture-table__bar"));
    expect(barCells.length).toBe(5);
    for (const td of barCells) expect(td.getAttribute("aria-hidden")).toBe("true");
  });

  it("composite segments take the PQC_TONE fill and the served count as flex-grow", () => {
    const c = renderCard(fullView());
    const segs = Array.from(c.querySelectorAll<HTMLElement>(".posture-bar__seg"));
    expect(segs.map((s) => s.className)).toEqual([
      "posture-bar__seg posture-fill--danger",
      "posture-bar__seg posture-fill--warning",
      "posture-bar__seg posture-fill--outline",
    ]);
    expect(segs.map((s) => s.style.flexGrow)).toEqual(["410", "837", "2176"]);
    expect(segs.map((s) => s.getAttribute("data-bucket"))).toEqual([
      "broken_today",
      "quantum_vulnerable",
      "quantum_weakened",
    ]);
  });

  it("row bars fill to the served pct; an unknown tone renders no fill class (T-06-24)", () => {
    const c = renderCard(fullView());
    const fills = Array.from(c.querySelectorAll<HTMLElement>(".posture-rowbar__fill"));
    expect(fills.map((f) => f.className)).toEqual([
      "posture-rowbar__fill posture-fill--warning",
      "posture-rowbar__fill posture-fill--ink-muted",
    ]);
    expect(fills[0].style.width).toBe("22.6%");
    expect(c.innerHTML).not.toContain("__proto__");
    // Every bar's figure is table text too (D-197).
    expect(c.querySelector("tbody")!.textContent).toContain("837");
    expect(c.querySelector("tbody")!.textContent).toContain("22.6%");
  });

  it("group-2 rows sit in a second tbody and foot rows in a tfoot", () => {
    const c = renderCard(fullView());
    const bodies = c.querySelectorAll("tbody");
    expect(bodies.length).toBe(2);
    expect(bodies[0].querySelectorAll("tr").length).toBe(3);
    expect(bodies[1].classList.contains("posture-table__group")).toBe(true);
    expect(bodies[1].querySelector("th")?.textContent).toBe(
      "Unknown: beacon had no RSN element",
    );
    expect(c.querySelector("tfoot th")?.textContent).toBe("Total");
  });

  it("the drill link shows the count, a visually hidden suffix and a title", () => {
    const c = renderCard(fullView());
    const a = c.querySelector<HTMLAnchorElement>("a.posture-table__link")!;
    expect(a).not.toBeNull();
    expect(a.getAttribute("href")).toBe("/app/sessions/7/networks?pqc=quantum_vulnerable");
    expect(a.getAttribute("title")).toBe("Open the network table filtered to Quantum-vulnerable");
    expect(a.textContent).toBe(
      "837 Quantum-vulnerable access points: open the network table filtered to this bucket",
    );
    expect(a.querySelector(".visually-hidden")?.textContent).toBe(
      " Quantum-vulnerable access points: open the network table filtered to this bucket",
    );
    expect(c.querySelectorAll("a").length).toBe(1);
    // The chip renders in the row header of the chip row.
    expect(c.querySelector("tbody th .pqc-chip")?.getAttribute("data-pqc")).toBe(
      "quantum_vulnerable",
    );
  });

  it("<0.1% is aria-hidden beside its spoken form; unknown is UnknownValue; n/a is spoken", () => {
    const c = renderCard(fullView());
    const lt = Array.from(c.querySelectorAll("span[aria-hidden='true']")).find(
      (s) => s.textContent === "<0.1%",
    );
    expect(lt).toBeDefined();
    expect(lt!.nextElementSibling?.className).toBe("visually-hidden");
    expect(lt!.nextElementSibling?.textContent).toBe("less than 0.1 percent");
    const dash = c.querySelector("tbody .unknown")!;
    expect(dash.getAttribute("title")).toBe("the server returned no percentage for this row");
    const na = Array.from(c.querySelectorAll<HTMLElement>("[title]")).find(
      (e) => e.getAttribute("title") === "not part of the RSN-element denominator",
    )!;
    expect(na).toBeDefined();
    expect(na.textContent).toBe("n/anot applicable");
    expect(na.querySelector(".visually-hidden")?.textContent).toBe("not applicable");
  });

  it("renders the notes in order and wire text literally", () => {
    const c = renderCard(fullView());
    const notes = Array.from(c.querySelectorAll(".posture-card__notes p")).map((p) => p.textContent);
    expect(notes).toEqual(["First note.", "Second note."]);
    expect(c.querySelector("b")).toBeNull();
    expect(c.textContent).toContain("Acme <b>Corp</b>");
    const indented = Array.from(c.querySelectorAll("tbody th")).find(
      (th) => th.textContent === "Acme <b>Corp</b>",
    )!;
    expect(indented.classList.contains("posture-table__indent")).toBe(true);
  });

  it("a not-parsed card renders the paragraph and no table, stats or bar (D-194)", () => {
    const c = renderCard(
      fullView({
        key: "pmf",
        title: "Management-frame protection (PMF)",
        notParsed: { title: "PMF not parsed for this session", text: "Run the backfill." },
      }),
    );
    expect(c.querySelector("h4")?.textContent).toBe("Management-frame protection (PMF)");
    const p = c.querySelector(".posture-card__not-parsed")!;
    expect(p).not.toBeNull();
    expect(p.querySelector(".unknown")?.getAttribute("title")).toBe(
      "PMF not parsed for this session",
    );
    expect(p.textContent).toBe("— not parsed: Run the backfill.");
    expect(c.querySelector("table")).toBeNull();
    expect(c.querySelector("dl")).toBeNull();
    expect(c.querySelector(".posture-bar")).toBeNull();
  });

  it("a card that does not apply to the collector leads with its n/a, not the dash (D-630)", () => {
    const c = renderCard(
      fullView({
        key: "captured",
        title: "Frames in this capture",
        notParsed: {
          title: "n/a (not captured by Kismet)",
          lead: "n/a (not captured by Kismet)",
          text: "This card does not apply. It is not a zero.",
        },
      }),
    );
    const p = c.querySelector(".posture-card__not-parsed")!;
    expect(p.textContent).toBe(
      "n/a (not captured by Kismet): This card does not apply. It is not a zero.",
    );
    expect(p.querySelector(".unknown")).toBeNull();
    expect(p.querySelector("span")?.getAttribute("title")).toBe("n/a (not captured by Kismet)");
  });

  it("an empty denominator renders no paragraph and no dangling aria-describedby (IN-03)", () => {
    const np = renderCard(
      fullView({
        key: "pmf",
        denominator: "",
        notParsed: { title: "PMF not parsed for this session", text: "Run the backfill." },
      }),
    );
    expect(np.querySelector(".posture-card__denominator")).toBeNull();
    expect(np.querySelector("#posture-pmf-denom")).toBeNull();
    const empty = renderCard(fullView({ key: "pmf", denominator: "" }));
    expect(empty.querySelector(".posture-card__denominator")).toBeNull();
    expect(empty.querySelector("table")?.hasAttribute("aria-describedby")).toBe(false);
  });

  it("the context line renders with its glyph aria-hidden; scrolls wraps the table in a region", () => {
    const c = renderCard(
      fullView({
        key: "states",
        title: "By state or territory",
        composite: null,
        scrolls: true,
        context: {
          kind: "no_track",
          glyph: "⊘",
          prefix: "No GPS track: ",
          entries: [],
          title: "this session has no GPS track",
        },
      }),
    );
    const ctx = c.querySelector<HTMLElement>(".posture-card__context")!;
    expect(ctx).not.toBeNull();
    expect(ctx.previousElementSibling?.id).toBe("posture-states-denom");
    expect(ctx.querySelector("span[aria-hidden='true']")?.textContent).toBe("⊘");
    expect(ctx.textContent).toContain("No GPS track: ");
    // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-306, A-11-10): the
    // region attributes are measured now; jsdom lays out nothing (0/0), so a scrolling
    // card's wrap renders plain here. The overflow rows below stub the observer.
    const region = c.querySelector(".posture-card__table-wrap")!;
    expect(region).not.toBeNull();
    expect(region.getAttribute("role")).toBeNull();
    expect(region.getAttribute("tabindex")).toBeNull();
    expect(c.querySelector(".posture-bar")).toBeNull();
  });

  it("a row title lands on its row header; a row without one carries no title (07.4-07)", () => {
    const base = fullView();
    const titled: RowView = {
      ...base.rows[0],
      key: "ambiguous",
      label: "Position error ambiguous — not attributed",
      chipBucket: null,
      link: null,
      group: 2,
      title: "claims no state for them rather than guess",
    };
    const c = renderCard(fullView({ rows: [base.rows[1], titled] }));
    const heads = [...c.querySelectorAll("th[scope='row']")];
    const th = heads.find((h) => h.textContent === "Position error ambiguous — not attributed")!;
    expect(th.getAttribute("title")).toBe("claims no state for them rather than guess");
    expect(heads.filter((h) => h !== th).every((h) => !h.hasAttribute("title"))).toBe(true);
  });

  it("a non-scrolling table wrap is no region and no tab stop", () => {
    const region = renderCard(fullView()).querySelector(".posture-card__table-wrap")!;
    expect(region.getAttribute("role")).toBeNull();
    expect(region.getAttribute("tabindex")).toBeNull();
  });

  it("data-card is set only from the fixed allowlist of nine card keys", () => {
    expect(renderCard(fullView({ key: "captured" })).querySelector("[data-card]")?.getAttribute("data-card")).toBe("captured");
    const odd = renderCard(fullView({ key: "evil" })).querySelector(".posture-card")!;
    expect(odd.hasAttribute("data-card")).toBe(false);
  });
});

describe("PostureCard headingLevel and no-link rows (10.2-05)", () => {
  it("defaults to h4 and renders h5 with the same text and id on request", () => {
    const four = renderCard(fullView());
    expect(four.querySelector("h4#posture-buckets-title")?.textContent).toBe("Post-quantum buckets");
    expect(four.querySelector("h5")).toBeNull();
    const five = renderCard(fullView(), 5);
    expect(five.querySelector("h5#posture-buckets-title")?.textContent).toBe("Post-quantum buckets");
    expect(five.querySelector("h4")).toBeNull();
    expect(five.querySelector(".posture-card")!.getAttribute("aria-labelledby")).toBe(
      "posture-buckets-title",
    );
  });

  it("renders no anchor when every row link is null", () => {
    const v = fullView();
    const c = renderCard({ ...v, rows: v.rows.map((r) => ({ ...r, link: null })) });
    expect(c.querySelector("a")).toBeNull();
  });
});

// --- card 8: a region and a tab stop only while it scrolls (D-306 items 2 and 4) ------

/** A per-test ResizeObserver stand-in: jsdom has none (Pitfall 7). Never global. */
class StubObserver {
  static instances: StubObserver[] = [];
  observed: Element[] = [];
  disconnected = false;
  constructor(public cb: ResizeObserverCallback) {
    StubObserver.instances.push(this);
  }
  observe(el: Element) {
    this.observed.push(el);
  }
  unobserve() {}
  disconnect() {
    this.disconnected = true;
  }
  fire() {
    this.cb([], this as unknown as ResizeObserver);
  }
}

function setSize(el: Element, scrollWidth: number, clientWidth: number) {
  Object.defineProperty(el, "scrollWidth", { configurable: true, value: scrollWidth });
  Object.defineProperty(el, "clientWidth", { configurable: true, value: clientWidth });
}

function statesView(): CardView {
  return fullView({ key: "states", title: "By state or territory", composite: null, scrolls: true });
}

const REGION_LABEL = "By state or territory table, scrolls sideways";

function regionAttrs(wrap: Element) {
  return {
    role: wrap.getAttribute("role"),
    tabindex: wrap.getAttribute("tabindex"),
    label: wrap.getAttribute("aria-label"),
  };
}

describe("PostureCard card 8 region is measured, not assumed (D-306, A-11-10)", () => {
  describe("with a stubbed ResizeObserver", () => {
    const saved = globalThis.ResizeObserver;
    beforeEach(() => {
      StubObserver.instances = [];
      globalThis.ResizeObserver = StubObserver as unknown as typeof ResizeObserver;
    });
    afterEach(() => {
      globalThis.ResizeObserver = saved;
    });

    function mountAt(scrollWidth: number, clientWidth: number) {
      const r = render(
        <MemoryRouter basename="/app" initialEntries={["/app/sessions/7/pqc"]}>
          <PostureCard view={statesView()} />
        </MemoryRouter>,
      );
      const wrap = r.container.querySelector(".posture-card__table-wrap")!;
      expect(StubObserver.instances.length).toBe(1);
      const obs = StubObserver.instances[0];
      setSize(wrap, scrollWidth, clientWidth);
      act(() => obs.fire());
      return { ...r, wrap, obs };
    }

    it("overflowing (900/600): region, tab stop and the sideways label", () => {
      const { wrap } = mountAt(900, 600);
      expect(regionAttrs(wrap)).toEqual({ role: "region", tabindex: "0", label: REGION_LABEL });
    });

    it("fitting (600/600): the wrap renders with its class and none of the three attributes", () => {
      const { wrap } = mountAt(600, 600);
      expect(wrap.className).toBe("posture-card__table-wrap");
      expect(regionAttrs(wrap)).toEqual({ role: null, tabindex: null, label: null });
    });

    it("a resize toggles the attributes both ways", () => {
      const { wrap, obs } = mountAt(900, 600);
      expect(wrap.getAttribute("tabindex")).toBe("0");
      setSize(wrap, 600, 600);
      act(() => obs.fire());
      expect(regionAttrs(wrap)).toEqual({ role: null, tabindex: null, label: null });
      setSize(wrap, 700, 500);
      act(() => obs.fire());
      expect(regionAttrs(wrap)).toEqual({ role: "region", tabindex: "0", label: REGION_LABEL });
    });

    it("observes the wrap and its table; unmount disconnects the observer", () => {
      const { wrap, obs, unmount } = mountAt(600, 600);
      expect(obs.observed).toContain(wrap);
      expect(obs.observed).toContain(wrap.querySelector("table"));
      expect(obs.disconnected).toBe(false);
      unmount();
      expect(obs.disconnected).toBe(true);
    });

    it("a non-scrolling card creates no observer and no region", () => {
      const wrap = renderCard(fullView()).querySelector(".posture-card__table-wrap")!;
      expect(StubObserver.instances.length).toBe(0);
      expect(regionAttrs(wrap)).toEqual({ role: null, tabindex: null, label: null });
    });
  });

  it("without ResizeObserver (jsdom default) it mounts, measures once (0/0) and renders no region", () => {
    expect(typeof globalThis.ResizeObserver).toBe("undefined");
    const wrap = renderCard(statesView()).querySelector(".posture-card__table-wrap")!;
    expect(wrap).not.toBeNull();
    expect(regionAttrs(wrap)).toEqual({ role: null, tabindex: null, label: null });
  });

  it("without ResizeObserver the mount-time measure alone decides (prototype sizes 900/600)", () => {
    expect(typeof globalThis.ResizeObserver).toBe("undefined");
    const proto = HTMLDivElement.prototype;
    Object.defineProperty(proto, "scrollWidth", { configurable: true, get: () => 900 });
    Object.defineProperty(proto, "clientWidth", { configurable: true, get: () => 600 });
    try {
      const wrap = renderCard(statesView()).querySelector(".posture-card__table-wrap")!;
      expect(regionAttrs(wrap)).toEqual({ role: "region", tabindex: "0", label: REGION_LABEL });
    } finally {
      delete (proto as unknown as Record<string, unknown>).scrollWidth;
      delete (proto as unknown as Record<string, unknown>).clientWidth;
    }
  });
});
