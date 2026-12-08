import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type {
  PqcPosture,
  ReportCrossSession,
  ReportAsOf,
  ReportDelta,
  ReportSavedQueryRef,
  ReportSectionOut,
  ReportSide,
} from "../api/types.ts";
import {
  cardHappy,
  compareKeys,
  compareSessions,
  cardNoMeta,
  postureRef,
  posturePre71,
  postureZeroAp,
  rowNamed,
} from "../test/fixtures.ts";
import { ComparabilityBlock } from "./ComparabilityBlock.tsx";
import { ReportSection } from "./ReportSection.tsx";
import sectionCss from "./ReportSection.css?raw";
import queryCss from "./ReportQueryTable.css?raw";
import summaryCss from "./ReportSummaryTable.css?raw";

const asOf = (name: string, key: string): ReportAsOf => ({
  session_key: key,
  name,
  local_start: "2026-03-01T10:00:00",
});
const A1 = asOf("run one", "k1");
const A2 = asOf("run two", "k2");
const B1 = asOf("run three", "k3");

const saved: ReportSavedQueryRef = {
  id: 3,
  name: "Strong open",
  canonical: "security = open",
  hide: [],
  sort: "best_power",
  dir: "desc",
};

const side = (over: Partial<ReportSide> = {}): ReportSide => ({
  status: "ok",
  as_of: [A1],
  outside_scope: false,
  refusal: null,
  query: null,
  posture: null,
  summary: null,
  cross_session: null,
  ...over,
});

const section = (over: Partial<ReportSectionOut>): ReportSectionOut => ({
  index: 1,
  type: "text",
  heading: null,
  text: null,
  saved_query_id: null,
  radius_m: null,
  saved_query: null,
  a: null,
  b: null,
  deltas: null,
  delta_note: null,
  parse_note: null,
  ...over,
});

const posture = (a: ReportAsOf, p: PqcPosture = postureRef) => ({ as_of: a, posture: p });

function show(s: ReportSectionOut, labels = { a: "run one", b: null as string | null }) {
  return render(
    <MemoryRouter basename="/app" initialEntries={["/app/reports/9/run"]}>
      <ReportSection section={s} reportId={9} scopeLabels={labels} />
    </MemoryRouter>,
  );
}

const querySection = (a: ReportSide, over: Partial<ReportSectionOut> = {}) =>
  section({ type: "query", saved_query: saved, saved_query_id: 3, a, ...over });

const okQuery = (): ReportSide =>
  side({
    query: {
      rows: [{ ...rowNamed, session_id: 1, session_key: "k1", session_name: "run one" }],
      total: 1,
      scope_total: 40,
      capped: false,
      disclosure: null,
    },
  });

describe("ReportSection", () => {
  it("wraps a section in a labelled group with type, heading and as-of line", () => {
    const { container } = show(querySection(okQuery(), { index: 2 }));
    const group = screen.getByRole("group", { name: "Strong open" });
    expect(group.getAttribute("data-section-type")).toBe("query");
    expect(group.getAttribute("data-testid")).toBe("report-section-2");
    expect(container.querySelector("h3#report-section-2-title")?.textContent).toBe("Strong open");
    expect(within(group).getByText(/^As of run one/)).toBeTruthy();
  });

  it("a query section holds a Query asked disclosure with the canonical text in a pre", () => {
    const { container } = show(querySection(okQuery()));
    const details = container.querySelector("details");
    expect(details?.querySelector("summary")?.textContent).toBe("Query asked");
    expect(details?.querySelector("pre")?.textContent).toBe("security = open");
    expect(details?.textContent).toContain("Strong open");
  });

  it("the canonical text shows a session key's control and bidi characters as tokens (CR-01)", () => {
    // Built from code points so no live character is typed in this file.
    const key = "k" + String.fromCodePoint(0x1b) + "c" + String.fromCodePoint(0x202e) + "kcab";
    const canonical = JSON.stringify({ field: "session", op: "is", value: key });
    const { container } = show(querySection(okQuery(), { saved_query: { ...saved, canonical } }));
    const pre = container.querySelector("pre");
    expect(pre?.querySelector("bdi.capture-text")).not.toBeNull();
    const text = pre?.textContent ?? "";
    expect(text).not.toContain(String.fromCodePoint(0x202e));
    expect(text).toContain(String.fromCharCode(92) + "u202e");
  });

  it("a refused side renders the refusal with an edit link", () => {
    show(
      querySection(
        side({ status: "refused", refusal: { error: "unknown field", operand: "x", kind: "invalid" } }),
      ),
    );
    expect(screen.getByTestId("section-refused").textContent).toContain("unknown field");
    expect(screen.getByRole("link").getAttribute("href")).toBe("/app/reports/9/edit");
  });

  it("a query section renders the N of D readout and a table", () => {
    const { container } = show(querySection(okQuery()));
    expect(screen.getByTestId("report-query-readout").textContent).toContain("1 of 40 networks in run one match");
    expect(container.querySelector("table")).not.toBeNull();
  });

  it("no_sessions on a pqc section renders the arm sentence", () => {
    show(section({ type: "pqc", a: side({ status: "no_sessions", as_of: [] }) }));
    expect(screen.getByTestId("section-no-sessions").textContent).toBe(
      "No sessions in scope for this section.",
    );
  });

  it("pqc renders per session: context, method note, cards in order at h5, captured, no links", () => {
    const { container } = show(section({ type: "pqc", a: side({ posture: [posture(A1)] }) }));
    expect(container.querySelector("h3")?.textContent).toBe("PQC posture");
    expect(container.querySelector("h4")?.textContent).toContain("run one");
    expect(screen.getByTestId("report-pqc-context").textContent).toContain("access points in this session");
    const order = postureRef.card_order;
    const cards = Array.from(container.querySelectorAll("[data-card]")).map((e) => e.getAttribute("data-card"));
    for (const key of order) expect(cards).toContain(key);
    expect(container.querySelectorAll("h5").length).toBeGreaterThan(order.length - 1);
    expect(container.querySelectorAll("a").length).toBe(0);
  });

  it("a pre-7.1 session shows the not-parsed notice", () => {
    show(section({ type: "pqc", a: side({ posture: [posture(A1, posturePre71)] }) }));
    expect(screen.getByTestId("pqc-not-parsed-notice")).toBeTruthy();
  });

  it("a zero-AP session renders the report zero-AP copy and no cards", () => {
    const { container } = show(section({ type: "pqc", a: side({ posture: [posture(A1, postureZeroAp)] }) }));
    const zero = screen.getByTestId("section-pqc-zero");
    expect(zero.textContent).toContain("This session holds no access points");
    expect(zero.textContent).toContain("Nothing was captured in this session, so there is no posture to show.");
    expect(container.querySelector("[data-card]")).toBeNull();
  });

  it("a summary section renders a summary table per session", () => {
    const { container } = show(
      section({
        type: "summary",
        a: side({
          as_of: [A1, A2],
          summary: [
            { as_of: A1, card: cardHappy },
            { as_of: A2, card: cardNoMeta },
          ],
        }),
      }),
    );
    expect(container.querySelectorAll("h4").length).toBe(2);
    expect(container.querySelectorAll("table").length).toBe(2);
    expect(screen.getByText(/^As of 2 sessions/)).toBeTruthy();
  });

  it("a text section renders its body as pre-wrap text under a hidden h3", () => {
    const { container } = show(section({ index: 3, text: "line <b>one</b>\nline two" }));
    expect(container.querySelector("h3.visually-hidden")?.textContent).toBe("Text section 3");
    expect(container.querySelector("b")).toBeNull();
    expect(screen.getByTestId("report-text").textContent).toBe("line <b>one</b>\nline two");
    expect(container.querySelector(".report-section__asof")).toBeNull();
  });

  const delta: ReportDelta = { key: "aps", a: 10, a_of: null, b: 12, b_of: null, change: 2, reason: null };

  it("comparing puts the deltas table before the sides, then the parse-state note", () => {
    const { container } = show(
      querySection(okQuery(), {
        b: side({ as_of: [B1], query: okQuery().query }),
        deltas: [delta],
        parse_note: { csv_side: "A", ie_side: "B" },
      }),
      { a: "run one", b: "run three" },
    );
    const deltas = container.querySelector(".report-deltas")!;
    const firstSide = container.querySelector(".report-section__side")!;
    expect(deltas.compareDocumentPosition(firstSide) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByTestId("report-parse-note").textContent).toContain("Scope A was classified");
    const heads = Array.from(container.querySelectorAll("h4")).map((h) => h.textContent);
    expect(heads).toEqual(["Scope A · run one", "Scope B · run three"]);
  });

  it("comparing posture interleaves A1, B1, A2, B2 with side tags", () => {
    const { container } = show(
      section({
        type: "pqc",
        a: side({ posture: [posture(A1)] }),
        b: side({ as_of: [B1], posture: [posture(B1)] }),
      }),
      { a: "run one", b: "run three" },
    );
    const cells = Array.from(
      container.querySelectorAll(".report-section__grid")[1].querySelectorAll(":scope > .report-section__cell"),
    ).map((c) => c.getAttribute("data-side"));
    expect(cells.slice(0, 4)).toEqual(["A", "B", "A", "B"]);
    const tags = Array.from(container.querySelectorAll(".report-section__side-tag")).map((t) => t.textContent);
    expect(tags.some((t) => t?.startsWith("Scope A · run one"))).toBe(true);
    expect(tags.some((t) => t?.startsWith("Scope B · run three"))).toBe(true);
    expect(container.querySelectorAll("a").length).toBe(0);
  });

  it("summary compared with one session per side shows the deltas and no per-side table", () => {
    const rows: ReportDelta[] = [delta, { ...delta, key: "clients" }];
    const { container } = show(
      section({
        type: "summary",
        a: side({ summary: [{ as_of: A1, card: cardHappy }] }),
        b: side({ as_of: [B1], summary: [{ as_of: B1, card: cardHappy }] }),
        deltas: rows,
      }),
      { a: "run one", b: "run three" },
    );
    expect(container.querySelectorAll(".report-deltas").length).toBe(1);
    expect(container.querySelectorAll("table").length).toBe(1);
  });

  it("multi-session sides stack Scope A and Scope B blocks with the multi-session sentence", () => {
    const { container } = show(
      section({
        type: "summary",
        a: side({ as_of: [A1, A2], summary: [{ as_of: A1, card: cardHappy }, { as_of: A2, card: cardNoMeta }] }),
        b: side({ as_of: [B1], summary: [{ as_of: B1, card: cardHappy }] }),
        delta_note: "multi_session",
      }),
      { a: "two sessions", b: "run three" },
    );
    expect(container.querySelector(".report-deltas__note")).not.toBeNull();
    expect(container.querySelectorAll(".report-section__side").length).toBe(2);
    expect(container.querySelectorAll("h4.report-section__side-heading").length).toBe(2);
    expect(container.querySelectorAll("table").length).toBe(3);
  });
});

describe("ReportSection compare arm", () => {
  const RLO = String.fromCodePoint(0x202e);
  const cnt = (count: number, of: number, of_label: string) => ({ count, of, of_label });
  const cross = (over: Partial<ReportCrossSession> = {}): ReportCrossSession => ({
    sessions: [
      { session_key: "k1", label: "ref-drive run", role: "baseline" },
      { session_key: "k2", label: null, role: "comparison" },
      { session_key: "k3", label: "Airport loop", role: "comparison" },
    ],
    coverage_radius_m: 200,
    radius_is_default: false,
    headline: {
      persisting: cnt(1476, 2087, "non-randomized networks in the baseline"),
      changed: { ...cnt(141, 2087, "non-randomized networks in the baseline"), downgrades: 12 },
      gone: cnt(218, 2087, "non-randomized networks in the baseline"),
      not_re_surveyed: cnt(23, 2087, "non-randomized networks in the baseline"),
      new: cnt(106, 211, "non-randomized networks seen only in comparison drives"),
      first_observed: cnt(11, 211, "non-randomized networks seen only in comparison drives"),
      union: { count: 3496, of_label: "distinct networks" },
      randomized: { count: 1521, of: 3496, of_label: "distinct networks", by_session: {} },
      security_explained: { ...cnt(0, 2087, "non-randomized networks in the baseline"), by_category: {} },
      self_excluded: false,
    },
    comparability: [
      { kind: "coverage_radius", session_keys: [], detail: "", fields: [] },
      { kind: "band_differs", session_keys: ["k3"], detail: "", fields: [] },
    ],
    changes: [
      {
        bssid: "00:00:0c",
        essid: "Corp-Guest",
        hidden: false,
        security_from: "wpa2",
        security_to: "open",
        security_direction: "downgrade",
      },
    ],
    changes_total: 6,
    changes_more: 5,
    capped: true,
    unavailable: null,
    ...over,
  });
  const compare = (cs: ReportCrossSession, over: Partial<ReportSectionOut> = {}) =>
    section({
      type: "compare",
      radius_m: cs.coverage_radius_m,
      a: side({ cross_session: cs }),
      ...over,
    });

  it("renders heading, drives, link, radius line, strips, randomized line", () => {
    show(compare(cross()));
    expect(screen.getByRole("heading", { name: "Cross-session comparison" })).toBeTruthy();
    expect(screen.getByText(/\(earliest\)/)).toBeTruthy();
    const link = screen.getByRole("link", { name: "Open in comparison table" });
    const href = link.getAttribute("href") ?? "";
    expect(href).toContain("k=k1&k=k2&k=k3");
    expect(href).toContain("status=changed");
    expect(href).toContain("radius_m=200");
    expect(screen.getByText(/^Coverage radius 200 m \(default 150 m\)\./)).toBeTruthy();
    expect(screen.getByTestId("cross-strip-baseline").textContent).toContain(
      "changed 141 (12 downgrades)",
    );
    expect(screen.getByTestId("cross-strip-new").textContent).toContain("new 106");
    expect(screen.getByTestId("cross-randomized").textContent).toContain("counted apart and not shown.");
    expect(screen.getByTestId("cross-warning").textContent).toContain("\u26a0");
  });

  it("renders the setup_differs detail and the new kinds in cross-warning paragraphs (D-539)", () => {
    const detail = "hop interval: 250 ms in the baseline, 200 ms in Airport loop";
    show(
      compare(
        cross({
          comparability: [
            { kind: "setup_differs", session_keys: ["k3"], detail, fields: [] },
            { kind: "bands_not_recorded", session_keys: ["k3"], detail: "", fields: [] },
            { kind: "bands_from_channels", session_keys: ["k3"], detail: "", fields: [] },
          ],
        }),
      ),
    );
    const w = screen.getAllByTestId("cross-warning");
    expect(w).toHaveLength(3);
    expect(w[0].textContent).toContain(`(${detail}).`);
    expect(w[1].textContent).toContain("didn't record which bands it captured");
    expect(w[2].textContent).toContain("worked out from the channels.");
  });

  it("the collector_differs line names its fields and matches the app's block (D-671)", () => {
    const entry = {
      kind: "collector_differs" as const,
      session_keys: [compareKeys[1]],
      detail: "",
      fields: ["mobile", "kismet_type"],
    };
    const sessions = [
      { session_key: compareKeys[0], label: "ref-drive run (Thu)", role: "baseline" as const },
      { session_key: compareKeys[1], label: "ref-drive return", role: "comparison" as const },
    ];
    show(compare(cross({ sessions, comparability: [entry] })));
    const inReport = screen.getByTestId("cross-warning").textContent ?? "";
    expect(inReport).toContain("Mobile flag and Kismet type");
    const block = render(
      <ComparabilityBlock comparability={[entry]} radiusM={150} radiusIsDefault sessions={compareSessions} />,
    ).container.querySelector("li")!.textContent ?? "";
    const strip = (t: string) => t.replace(/^\u26a0\s*/, "");
    expect(strip(inReport)).toBe(strip(block));
  });

  it("states the explained count under Security changes, after the table or the capped line (D-664)", () => {
    const explained = (count: number) => ({
      ...cross().headline!,
      security_explained: {
        count,
        of: 2087,
        of_label: "non-randomized networks in the baseline",
        by_category: {},
      },
    });
    const LINE = "21 security differences explained by the collector, not compared.";
    show(compare(cross({ headline: explained(21), changes: [], changes_total: 0, changes_more: 0, capped: false })));
    const none = screen.getByTestId("cross-explained");
    expect(none.textContent).toBe(LINE);
    expect(none.className).toBe("report-section__muted");
    expect(none.previousElementSibling?.textContent).toBe("No network changed security between these drives.");
    cleanup();
    show(compare(cross({ headline: explained(21) })));
    const capped = screen.getByTestId("cross-explained");
    expect(capped.previousElementSibling?.textContent).toContain("5");
    expect(capped.previousElementSibling?.getAttribute("data-testid")).not.toBe("cross-explained");
    cleanup();
    show(compare(cross({ headline: explained(0) })));
    expect(screen.queryByTestId("cross-explained")).toBeNull();
    cleanup();
    show(compare(cross({ headline: null, unavailable: "missing_session" as never })));
    expect(screen.queryByTestId("cross-explained")).toBeNull();
  });

  it("omits radius_m from the link at the default", () => {
    show(compare(cross({ coverage_radius_m: 150, radius_is_default: true })));
    const href = screen.getByTestId("cross-open-table").getAttribute("href") ?? "";
    expect(href).not.toContain("radius_m");
  });

  it("lists changes with accessible text and the served cap line", () => {
    show(compare(cross()));
    const row = within(screen.getByTestId("cross-changes")).getAllByRole("row")[1];
    expect(row.textContent).toContain("WPA2 to Open");
    expect(screen.getByText(/^And 5 more\./)).toBeTruthy();
  });

  it("states the direction once per row: Change is chips only, Direction has the word (WR-02)", () => {
    show(compare(cross()));
    const row = within(screen.getByTestId("cross-changes")).getAllByRole("row")[1];
    const cells = within(row).getAllByRole("cell");
    const down = String.fromCodePoint(0x2193);
    expect(cells[2].textContent).toContain("WPA2 to Open");
    expect(cells[2].textContent).not.toMatch(/downgrade/i);
    expect(cells[2].textContent).not.toContain(down);
    expect(cells[3].textContent).toBe(`${down} Downgrade`);
    expect(row.textContent?.match(/downgrade/gi)).toHaveLength(1);
  });

  it("shows no cap line when not capped", () => {
    show(compare(cross({ capped: false, changes_more: 0 })));
    expect(screen.queryByText(/^And \d+ more/)).toBeNull();
  });

  it("shows the empty sentence with no changes", () => {
    show(compare(cross({ changes: [], changes_total: 0, changes_more: 0, capped: false })));
    expect(screen.getByText("No network changed security between these drives.")).toBeTruthy();
    expect(screen.queryByTestId("cross-changes")).toBeNull();
  });

  it("scope_only shows the note once and no Scope A/B blocks", () => {
    show(compare(cross(), { delta_note: "scope_only" }), { a: "x", b: "y" });
    expect(screen.getAllByTestId("report-scope-only-note")).toHaveLength(1);
    expect(screen.queryByText(/Scope A/)).toBeNull();
    expect(screen.queryByText(/Scope B/)).toBeNull();
  });

  it("unavailable drive_count shows one sentence", () => {
    show(
      compare(
        cross({
          unavailable: { reason: "drive_count", drive_count: 1, label: null, session_key: null },
        }),
      ),
    );
    expect(screen.getByText("This section needs 2 to 8 drives; this scope has 1.")).toBeTruthy();
    expect(screen.queryByTestId("cross-open-table")).toBeNull();
  });

  it("unordered renders the label escaped", () => {
    show(
      compare(
        cross({
          unavailable: { reason: "unordered", drive_count: null, label: `a${RLO}b`, session_key: "k1" },
        }),
      ),
    );
    const t = screen.getByTestId("cross-unavailable").textContent ?? "";
    expect(t).not.toContain(RLO);
    expect(t).toContain("has no start time");
  });

  it("escapes a hostile drive label and ESSID", () => {
    const cs = cross();
    cs.sessions[0].label = `x${RLO}y`;
    cs.changes[0].essid = `e${RLO}f`;
    const { container } = show(compare(cs));
    expect(container.textContent).not.toContain(RLO);
  });
});

describe("ReportSection headings (D-693)", () => {
  it("sets the section h3 at 20/600", () => {
    const block = /\.report-section__heading\s*\{[^}]*\}/.exec(sectionCss)?.[0] ?? "";
    expect(block).toContain("font-size: var(--text-head)");
    expect(block).toContain("font-weight: var(--weight-semibold)");
    expect(block).toContain("line-height: var(--lh-head)");
  });

  it("sets the side h4 at 14/600", () => {
    const block = /\.report-section__side-heading\s*\{[^}]*\}/.exec(sectionCss)?.[0] ?? "";
    expect(block).toContain("font-size: var(--text-body)");
    expect(block).toContain("font-weight: var(--weight-semibold)");
    expect(block).toContain("line-height: var(--lh-body)");
  });

  it("the query table wrapper declares no sticky rule (the column comes from NetworkTable.css, D-727)", () => {
    expect(queryCss).not.toContain("position: sticky");
  });

  it("the summary remainder and alerts read ink-muted, never warning", () => {
    expect(summaryCss).not.toContain("--color-warning");
  });
});
