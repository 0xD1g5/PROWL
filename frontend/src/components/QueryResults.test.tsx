import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "../api/client.ts";
import type { QueryPage, QueryRow } from "../api/types.ts";
import { DEFAULT_QUERY_STATE, type QueryState } from "../format/queryState.ts";
import { disclosureLine } from "../format/query.ts";
import { MIXED_PMF, NOTHING_TWO } from "../test/disclosure.ts";
import { rowNamed } from "../test/fixtures.ts";
import resultsCss from "./QueryResults.css?raw";
import networkCss from "../routes/NetworkTable.css?raw";
import { QueryResults, type QueryResultsProps } from "./QueryResults.tsx";

const SORTABLE = new Set(["essid", "session", "best_power", "channel"]);

function mac(i: number): string {
  const hex = i.toString(16).padStart(2, "0");
  return ["a4", "2b", "b0", "00", "00", hex].join(":");
}

function rowAt(i: number): QueryRow {
  return {
    ...rowNamed,
    bssid: mac(i),
    essid: `net-${i}`,
    session_id: 1 + (i % 3),
    session_key: `k${i % 3}`,
    session_name: `run ${i % 3}`,
  };
}

function pageOf(n: number, total: number, scopeTotal: number): QueryPage {
  return {
    rows: Array.from({ length: n }, (_, i) => rowAt(i)),
    total,
    scope_total: scopeTotal,
    limit: 50,
    offset: 0,
    disclosure: null,
  };
}

function setup(over: Partial<QueryResultsProps> = {}, state: Partial<QueryState> = {}) {
  const props: QueryResultsProps = {
    state: { ...DEFAULT_QUERY_STATE, q: "x", ...state },
    data: pageOf(50, 280, 3706),
    isPending: false,
    isFetching: false,
    error: null,
    sortable: SORTABLE,
    onSort: vi.fn(),
    onPage: vi.fn(),
    onSize: vi.fn(),
    onHide: vi.fn(),
    onClear: vi.fn(),
    onRetry: vi.fn(),
    ...over,
  };
  const view = render(
    <MemoryRouter basename="/app" initialEntries={["/app/query"]}>
      <QueryResults {...props} />
    </MemoryRouter>,
  );
  return { props, ...view };
}

function refusal(status: number, error: string) {
  return new ApiError(status, { error, tier: 2 }, "");
}

describe("QueryResults", () => {
  it("renders the heading, picker, readout, 50 rows and the two-figure pager", () => {
    const { container } = setup();
    expect(screen.getByRole("heading", { name: "Results" })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Columns · 11 hidden/ })).toBeTruthy();
    expect(screen.getByTestId("query-readout").textContent).toBe(
      "280 networks match, of 3,706 in all sessions",
    );
    expect(screen.getByTestId("query-readout").querySelectorAll(".query-results__figure")).toHaveLength(2);
    expect(container.querySelectorAll("tbody tr")).toHaveLength(50);
    expect((screen.getByTestId("pager-readout").textContent ?? "").endsWith("3,706 in all sessions")).toBe(
      true,
    );
  });

  it("renders no disclosure line when the page carries none", () => {
    setup();
    expect(screen.queryByTestId("query-disclosure")).toBeNull();
  });

  it("renders the disclosure line directly after the readout, figures in mono, not aria-hidden", () => {
    setup({ data: { ...pageOf(50, 280, 3706), disclosure: MIXED_PMF } });
    const readoutEl = screen.getByTestId("query-readout");
    const line = screen.getByTestId("query-disclosure");
    expect(line.tagName).toBe("P");
    expect(line.classList.contains("query-results__disclosure")).toBe(true);
    expect(readoutEl.nextElementSibling).toBe(line);
    expect(line.textContent).toBe(disclosureLine(MIXED_PMF));
    expect(line.hasAttribute("aria-hidden")).toBe(false);
    expect(
      Array.from(line.querySelectorAll(".query-results__figure")).map((e) => e.textContent),
    ).toEqual(["1", "263", "1", "251", "1"]);
  });

  it("renders the 'every session could test' line when nothing is unevaluable", () => {
    setup({ data: { ...pageOf(50, 280, 3706), disclosure: NOTHING_TWO } });
    expect(screen.getByTestId("query-disclosure").textContent).toBe(
      "Every session in scope could test PMF and Mobile flag.",
    );
  });

  it("keeps the 0-match readout and puts the line under it", () => {
    setup({ data: { ...pageOf(0, 0, 3706), disclosure: MIXED_PMF } });
    const readoutEl = screen.getByTestId("query-readout");
    expect(readoutEl.textContent).toBe("0 networks match, of 3,706 in all sessions");
    expect(readoutEl.nextElementSibling).toBe(screen.getByTestId("query-disclosure"));
    expect(screen.getByTestId("zero-no-match")).toBeTruthy();
  });

  it("styles the line with ink-muted and the small gap only", () => {
    const block = /\.query-results__disclosure\s*\{[^}]*\}/.exec(resultsCss)?.[0] ?? "";
    expect(block).toContain("var(--color-ink-muted)");
    expect(block).toContain("var(--space-sm)");
    expect(block).not.toMatch(/--color-(warning|accent)/);
  });

  it("renders sort buttons only for sortable columns and sorts with the right first direction", () => {
    const { props, container } = setup();
    expect(container.querySelector('[data-testid="sort-best_power"]')).not.toBeNull();
    expect(container.querySelector('[data-testid="sort-essid"]')).not.toBeNull();
    expect(container.querySelector('[data-testid="sort-security_class"]')).toBeNull();
    expect(container.querySelector('[data-testid="sort-tier"]')).toBeNull();
    // best_power is the default sort; sort by an unsorted one instead.
    fireEvent.click(screen.getByTestId("sort-essid"));
    expect(props.onSort).toHaveBeenCalledWith("essid", "asc");
    fireEvent.click(screen.getByTestId("sort-channel"));
    expect(props.onSort).toHaveBeenCalledWith("channel", "desc");
  });

  it("sorts an unsorted Power header descending", () => {
    const { props } = setup({}, { sort: "essid", dir: "asc" });
    fireEvent.click(screen.getByTestId("sort-best_power"));
    expect(props.onSort).toHaveBeenCalledWith("best_power", "desc");
  });

  it("marks the sorted header with aria-sort and the shared accent caret (D-695)", () => {
    const { container } = setup({}, { sort: "essid", dir: "asc" });
    const th = container.querySelector('th[data-sort-id="essid"]');
    expect(th?.getAttribute("aria-sort")).toBe("ascending");
    expect(th?.querySelector(".network-table__caret--on")).not.toBeNull();
    expect(
      container.querySelector('th[data-sort-id="channel"]')?.getAttribute("aria-sort"),
    ).toBe("none");
  });

  it("does not override the shared accent caret locally (D-695)", () => {
    expect(resultsCss).not.toContain("network-table__caret--on");
  });

  it("sets the Results heading at 20/600 (D-693)", () => {
    const block = /\.query-results__heading\s*\{[^}]*\}/.exec(resultsCss)?.[0] ?? "";
    expect(block).toContain("font-size: var(--text-head)");
    expect(block).toContain("font-weight: var(--weight-semibold)");
    expect(block).toContain("line-height: var(--lh-head)");
  });

  it("renders the no-match zero state with no action", () => {
    setup({ data: pageOf(0, 0, 3706) });
    const zero = screen.getByTestId("zero-no-match");
    expect(within(zero).getByRole("heading", { name: "No networks match this query" })).toBeTruthy();
    expect(zero.textContent).toContain("3,706");
    expect(within(zero).queryAllByRole("button")).toHaveLength(0);
  });

  it("renders the empty-scope zero state with Go to sessions", () => {
    setup({ data: pageOf(0, 0, 0) });
    const zero = screen.getByTestId("zero-empty-scope");
    expect(within(zero).getByRole("button", { name: "Go to sessions" })).toBeTruthy();
  });

  it("renders the past-the-end state and goes to the last page", () => {
    const { props } = setup({ data: pageOf(0, 120, 3706) }, { page: 5 });
    const zero = screen.getByTestId("zero-past-end");
    fireEvent.click(within(zero).getByRole("button", { name: "Go to the last page" }));
    expect(props.onPage).toHaveBeenCalledWith(3);
  });

  it("shows the header and 10 skeleton rows on first load", () => {
    const { container } = setup({ data: undefined, isPending: true, isFetching: true });
    expect(container.querySelector("thead th")).not.toBeNull();
    const skeleton = screen.getByLabelText("Loading results");
    expect(skeleton.querySelectorAll(".skeleton__block")).toHaveLength(10);
    expect(container.querySelector("tbody")).toBeNull();
  });

  it("keeps rows busy and stale while fetching over data", () => {
    const { container } = setup({ isFetching: true });
    const body = container.querySelector("tbody");
    expect(body?.getAttribute("aria-busy")).toBe("true");
    expect(body?.className).toContain("network-table__body--stale");
    expect(container.querySelectorAll("tbody tr")).toHaveLength(50);
  });

  it("renders a 422 verbatim with Clear query and no retry", () => {
    const { props } = setup({ error: refusal(422, "unknown field: nope") });
    expect(screen.getByTestId("error-panel-message").textContent).toBe("unknown field: nope");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Clear query" }));
    expect(props.onClear).toHaveBeenCalledTimes(1);
  });

  it("renders a 500 with the server text and the paragraph, no retry", () => {
    setup({ error: refusal(500, "the estimate failed") });
    expect(screen.getByTestId("error-panel-message").textContent).toBe("the estimate failed");
    expect(screen.getByTestId("blast-radius").textContent).toContain("Retrying will not change the result.");
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Clear query" })).toBeNull();
  });

  it("offers a retry on a transport failure", () => {
    const { props } = setup({ error: new TypeError("network down") });
    expect(screen.getByTestId("transport-failure").textContent).toBe("network down");
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(props.onRetry).toHaveBeenCalledTimes(1);
  });

  it("retries through the panel button for an ApiError with status 0 and a body", () => {
    const { props } = setup({ error: new ApiError(0, null, "connection reset") });
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(props.onRetry).toHaveBeenCalledTimes(1);
  });

  it("puts only data-session-id and data-bssid on rows, plus one status readout and the caption", () => {
    const { container } = setup();
    const tr = container.querySelector("tbody tr") as HTMLElement;
    const names = Array.from(tr.attributes).map((a) => a.name).sort();
    expect(names).toEqual(["class", "data-bssid", "data-session-id"]);
    expect(container.querySelectorAll('[role="status"]')).toHaveLength(1);
    expect(screen.getByRole("status").textContent).toBe("280 networks match, of 3,706 in all sessions");
    expect(container.querySelector("caption")?.textContent).toBe(
      "Query results. 280 networks match, of 3,706 in all sessions. Showing rows 1 to 50.",
    );
  });
});

describe("QueryResults: React-owned ids and focus target (review WR-08)", () => {
  it("puts errorId on the refusal panel in the very render that shows it", () => {
    setup({ error: refusal(422, "unknown field: nope"), errorId: "the-refusal" });
    expect(screen.getByTestId("error-panel").id).toBe("the-refusal");
  });

  it("puts errorId on a transport failure too", () => {
    setup({ error: new TypeError("network down"), errorId: "the-refusal" });
    expect(screen.getByTestId("transport-failure").id).toBe("the-refusal");
  });

  it("renders the Results heading focusable by script and hands it to headingRef", () => {
    const headingRef = { current: null as HTMLHeadingElement | null };
    setup({ headingRef });
    const heading = screen.getByRole("heading", { name: "Results" });
    expect(heading.getAttribute("tabindex")).toBe("-1");
    expect(headingRef.current).toBe(heading);
  });
});

describe("QueryResults: which 5xx is final (review WR-11)", () => {
  it("offers a retry, and no whole-result paragraph, for a busy database", () => {
    const { props } = setup({
      error: new ApiError(500, { error: "database is locked", tier: 2, retryable: true }, ""),
    });
    expect(screen.getByTestId("error-panel-message").textContent).toBe("database is locked");
    expect(screen.queryByTestId("blast-radius")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(props.onRetry).toHaveBeenCalledTimes(1);
  });

  it("offers a retry for a proxy 502 whose body is not the API's", () => {
    const { props } = setup({ error: new ApiError(502, null, "Bad Gateway") });
    expect(screen.getByTestId("error-panel-message").textContent).toBe("Bad Gateway");
    expect(screen.queryByTestId("blast-radius")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(props.onRetry).toHaveBeenCalledTimes(1);
  });
});

describe("QueryResults: sticky header region (D-300)", () => {
  it("the results scroll region carries the sticky modifier", () => {
    const { container } = setup();
    const region = container.querySelector('[role="region"]');
    expect(region?.className).toBe("network-table__scroll network-table__scroll--sticky");
  });

  it("session cells link with the key and carry the key title (D-403, D-416)", () => {
    const { container } = setup();
    const link = container.querySelector("a.query-results__session")!;
    const href = link.getAttribute("href")!;
    const [path, query] = href.split("?");
    expect(path).toBe("/app/sessions/1/networks");
    const sp = new URLSearchParams(query);
    expect(sp.get("k")).toBe("k0");
    expect(Array.from(sp.keys()).pop()).toBe("k");
    expect(link.getAttribute("title")).toBe("session_key: k0");
  });

  it("escapes a bidi control in the key title", () => {
    const rlo = String.fromCodePoint(0x202e);
    const row = { ...rowAt(0), session_key: `x${rlo}y` };
    const { container } = setup({ data: { ...pageOf(1, 1, 1), rows: [row] } });
    const title = container.querySelector("a.query-results__session")!.getAttribute("title")!;
    expect(title.includes(rlo)).toBe(false);
    expect(title).toBe("session_key: x" + String.fromCharCode(92) + "u202ey");
  });
});

/*
 * N-12 / D-771 (rows). jsdom does no layout: the 44 px pitch is the rendered measurement on the
 * built bundle (29-25 SUMMARY). This row pins the resolved cascade: the cell that holds the
 * Session link has no block padding, so the 44 px link sets the row; another body cell keeps
 * --space-sm, and the link keeps its --touch-min hit height.
 */
describe("QueryResults row pitch (N-12, D-771)", () => {
  it("the Session cell has no block padding, the link keeps 44 px, other cells keep --space-sm", () => {
    const sheets = [networkCss, resultsCss].map((css) => {
      const el = document.createElement("style");
      el.textContent = css;
      document.head.appendChild(el);
      return el;
    });
    try {
      const { container } = setup();
      const link = container.querySelector(".query-results__session") as HTMLElement;
      const sessionCell = link.closest("td") as HTMLElement;
      expect(getComputedStyle(sessionCell).getPropertyValue("padding-block")).toMatch(/^0(px)?$/);
      expect(getComputedStyle(link).getPropertyValue("min-height")).toBe("var(--touch-min)");
      const other = Array.from(container.querySelectorAll("tbody tr:first-child td")).find(
        (td) => td !== sessionCell,
      ) as HTMLElement;
      // jsdom cannot parse a two-var padding shorthand, so the control reads the longhand it keeps:
      // the other cell is not zeroed (the rule is scoped to the cell that holds the link).
      expect(getComputedStyle(other).getPropertyValue("padding-block")).not.toMatch(/^0(px)?$/);
    } finally {
      for (const el of sheets) el.remove();
    }
  });
});
