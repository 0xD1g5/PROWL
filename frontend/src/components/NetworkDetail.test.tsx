/**
 * `NetworkDetail` -- the expanded row's content (07-UI-SPEC § 14, § 15, § 16 and
 * "Every State of the Detail Region").
 *
 * The census block reads the stylesheets as TEXT. jsdom applies no stylesheet, and
 * `vite build` does not resolve custom properties (measured in 06-08/06-09: a typo'd
 * `var(--x)` builds clean), so a token census is the only gate that opens the file.
 */

import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider, focusManager } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { NetworkDetail } from "./NetworkDetail.tsx";
import type { Disclosure } from "../api/queries.ts";
import type { NetworkDetail as NetworkDetailBody } from "../api/types.ts";
import type { ClientObservation } from "../api/types.ts";
import { NO_READING_REASON, pqcText, sortClients, uptimeText } from "../format/networkDetail.ts";
import type { ApObservation, PqcDetail, Uptime } from "../api/types.ts";
import {
  clientEmptyEssidProbe,
  clientNullPower,
  clientOf,
  detailManyClients,
  detailOf,
  detailThreeClients,
  detailTwoObservations,
  detailZeroClients,
  observationOf,
  pqcBrokenOpen,
  pqcConflict,
  pqcDetailOf,
  pqcIeNoneConflict,
  pqcResolvedByIe,
  pqcUnknownAkmNotCaptured,
  pqcUnknownAkmUnrecognised,
  pqcUnknownNoEvidence,
  pqcVulnerableTransition,
  pqcWeakenedBeacon,
  pqcWeakenedCsv,
  pqcWeakenedNullBits,
  probeEssidScriptPayload,
  syntheticMac,
  uptimeDisagree,
  uptimeImplausibleCorrupt,
  uptimeImplausibleCounter,
  uptimeImplausibleOverflow,
  uptimeNoBeacon,
  uptimeNoBeaconWithNetxml,
  uptimeNotParsed,
  uptimeOf,
  uptimeSiblings,
  uptimeTwoUnverified,
  uptimeSubMinute,
} from "../test/fixtures.ts";

// `vite.config.ts` sets `test.css: true`; without it these import as "" and the floor
// assertions below fail by name rather than passing over an empty string.
import detailCssRaw from "./NetworkDetail.css?raw";
import tokensCssRaw from "../styles/tokens.css?raw";
import networkTableCssRaw from "../routes/NetworkTable.css?raw";

/** Strip CSS comments, so a comment naming a forbidden declaration cannot trip a census. */
function stripCss(css: string): string {
  return css.replace(/\/\*[\s\S]*?\*\//g, "");
}

function occurrences(haystack: string, needle: string): number {
  return haystack.split(needle).length - 1;
}

const detailCss = stripCss(detailCssRaw);
const tokensCss = stripCss(tokensCssRaw);
const networkTableCss = stripCss(networkTableCssRaw);

/** The declaration body of the FIRST rule whose selector is exactly `selector`. */
function ruleBody(css: string, selector: string): string {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = new RegExp(`(?:^|})\\s*${escaped}\\s*\\{([^}]*)\\}`).exec(css);
  return match?.[1] ?? "";
}

describe("NetworkDetail.css census", () => {
  it("every var(--x) it uses is declared in tokens.css", () => {
    const names = [
      ...new Set([...detailCss.matchAll(/var\(--([a-z0-9-]+)\)/g)].map((m) => m[1])),
    ];
    expect(names.length).toBeGreaterThanOrEqual(10);
    const undeclared = names.filter(
      (name) => !new RegExp(`^\\s*--${name}:`, "m").test(tokensCss),
    );
    expect(undeclared).toEqual([]);
  });

  it("paints no accent: the left rule belongs to the route's detail cell", () => {
    expect(detailCss.length).toBeGreaterThan(0);
    expect(occurrences(detailCss, "--color-accent")).toBe(0);
  });

  it("never uses the sunken surface (4.39:1 for UnknownValue at Body size)", () => {
    expect(occurrences(detailCss, "--color-surface")).toBeGreaterThan(0);
    expect(occurrences(detailCss, "--color-surface-sunken")).toBe(0);
  });

  it("07.1 folded todo: the scroll region is an inline-size query container", () => {
    const block = ruleBody(networkTableCss, ".network-table__scroll");
    expect(block).toContain("overflow-x: auto");
    expect(block).toContain("container-type: inline-size");
  });

  it("07.1 folded todo: every non-table child is pinned and capped to 100cqi", () => {
    const block = ruleBody(detailCss, ".network-detail > :not(table)");
    expect(block).toContain("position: sticky");
    expect(block).toContain("left: var(--space-md)");
    expect(block).toContain(
      "max-width: calc(100cqi - 2 * var(--space-md) - var(--space-xs))",
    );
    expect(ruleBody(detailCss, ".network-detail__facts > div")).toContain("min-width: 0");
    expect(ruleBody(detailCss, ".network-detail__uptime-when")).toContain(
      "white-space: nowrap",
    );
  });

  it("07.2 Post-quantum section: a flex column with a --space-sm gap", () => {
    const block = ruleBody(detailCss, ".network-detail__pqc");
    expect(block).toContain("display: flex");
    expect(block).toContain("flex-direction: column");
    expect(block).toContain("gap: var(--space-sm)");
  });

  // AMENDED under D-772 (N-09, 29-25): the 07.2 pin "wrapping flex row on the baseline, --space-sm
  // gap" is replaced. The S2 artboard draws the chip and its sentence as inline flow, with line 2
  // wrapping under the chip; a flex row kept the sentence one whole item that wrapped under the
  // chip's line. The chip-to-sentence --space-sm spacing is now the chip's inline-end margin; the
  // "no margin" part of the pin is unchanged.
  it("07.2 lead line (D-772): inline flow, not a flex row; --space-sm after the chip; no margin", () => {
    const block = ruleBody(detailCss, ".network-detail__pqc-lead");
    expect(block).toContain("margin: 0");
    expect(block).not.toContain("display: flex");
    expect(block).not.toContain("flex-wrap");
    const chip = ruleBody(detailCss, ".network-detail__pqc-lead > .pqc-chip");
    expect(chip).toContain("margin-inline-end: var(--space-sm)");
  });

  it("07.2 notes: a flex column with a --space-xs gap; each list item never wraps", () => {
    const notes = ruleBody(detailCss, ".network-detail__pqc-notes");
    expect(notes).toContain("display: flex");
    expect(notes).toContain("flex-direction: column");
    expect(notes).toContain("gap: var(--space-xs)");
    expect(ruleBody(detailCss, ".network-detail__pqc-item")).toContain("white-space: nowrap");
  });

  it("07.2 the section title has margin 0, so spacing comes from the gap alone", () => {
    expect(
      ruleBody(detailCss, ".network-detail__pqc > .network-detail__caption-line"),
    ).toContain("margin: 0");
  });

  it("07.2 new rules: tokens only -- no hex, no px other than 0, no accent", () => {
    const bodies = [
      ".network-detail__pqc",
      ".network-detail__pqc-lead",
      ".network-detail__pqc-notes",
      ".network-detail__pqc-item",
      ".network-detail__pqc > .network-detail__caption-line",
    ].map((sel) => ruleBody(detailCss, sel));
    for (const body of bodies) {
      expect(body.trim().length).toBeGreaterThan(0);
      expect(body).not.toMatch(/#[0-9a-f]{3,8}\b/i);
      expect(body).not.toMatch(/\b[1-9]\d*px\b/);
      expect(body).not.toContain("--color-accent");
    }
  });

  it("07.1 pinning rule is byte-unchanged and covers the section (a direct non-table child)", async () => {
    expect(ruleBody(detailCss, ".network-detail > :not(table)").trim()).toBe(
      [
        "position: sticky;",
        "left: var(--space-md);",
        "max-width: calc(100cqi - 2 * var(--space-md) - var(--space-xs));",
      ].join("\n  "),
    );
    renderDetail({ kind: "ok", body: detailOf() });
    const section = await waitFor(() => {
      const el = document.querySelector<HTMLElement>(".network-detail__pqc");
      expect(el).not.toBeNull();
      return el as HTMLElement;
    });
    expect(section.parentElement?.classList.contains("network-detail")).toBe(true);
    expect(section.tagName).not.toBe("TABLE");
  });

  it("tokens.css declares the Phase 7 sizing tokens", () => {
    expect(tokensCss).toContain("--detail-col-mac: 216px");
    expect(tokensCss).toContain("--table-min-w: 752px");
  });
});

/* ---------------------------------------------------------------------------------- *
 * Harness: a fresh QueryClient per render and a stubbed `fetch`.
 * ---------------------------------------------------------------------------------- */

type Answer =
  | { kind: "ok"; body: NetworkDetailBody }
  | { kind: "refused"; status: number; error: string }
  | { kind: "pending" };

function stubFetch(answer: Answer) {
  const fetchMock = vi.fn(async (_path: string, _init?: RequestInit) => {
    if (answer.kind === "pending") return new Promise<never>(() => {});
    if (answer.kind === "refused") {
      const body = JSON.stringify({ error: answer.error, tier: 1 });
      return { ok: false, status: answer.status, text: async () => body };
    }
    return { ok: true, status: 200, json: async () => answer.body };
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderDetail(
  answer: Answer,
  {
    sessionId = 1,
    disclosure = "revealed" as Disclosure,
    bssid,
  }: { sessionId?: number; disclosure?: Disclosure; bssid?: string } = {},
) {
  stubFetch(answer);
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  const id =
    bssid ?? (answer.kind === "ok" ? answer.body.bssid : detailOf().bssid);
  return render(
    <NetworkDetail
      bssid={id}
      sessionId={sessionId}
      disclosure={disclosure}
      regionId="network-detail-7"
    />,
    { wrapper },
  );
}

/** Wait for the loaded fact strip, failing by name if it never appears. */
async function facts(): Promise<HTMLElement> {
  return waitFor(() => {
    const dl = document.querySelector<HTMLElement>(".network-detail__facts");
    expect(dl, "the fact strip never rendered").not.toBeNull();
    return dl as HTMLElement;
  });
}

/** The `<dd>` for one fact term, by the term's exact text. */
function factValue(dl: HTMLElement, term: string): HTMLElement {
  const dt = [...dl.querySelectorAll("dt")].find((d) => d.textContent === term);
  expect(dt, `no fact term ${term}`).toBeDefined();
  const dd = dt?.parentElement?.querySelector("dd");
  expect(dd, `no value for ${term}`).not.toBeNull();
  return dd as HTMLElement;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

/* ---------------------------------------------------------------------------------- *
 * Task 2 -- the states and the fact strip (D-113..D-116, D-56)
 * ---------------------------------------------------------------------------------- */

describe("NetworkDetail states", () => {
  it("wraps everything in the region group, labelled by BSSID", async () => {
    const body = detailOf();
    renderDetail({ kind: "ok", body });
    const region = screen.getByRole("group", { name: `Details for ${body.bssid}` });
    expect(region.id).toBe("network-detail-7");
    await facts();
  });

  it("pending: a busy skeleton labelled Loading network detail, no fact strip", () => {
    const { container } = renderDetail({ kind: "pending" });
    const busy = container.querySelector('[aria-busy="true"]');
    expect(busy).not.toBeNull();
    expect(busy?.getAttribute("aria-label")).toBe("Loading network detail");
    expect(container.querySelector(".network-detail__facts")).toBeNull();
  });

  it("refused: the server's words verbatim, no button, and the reopen line", async () => {
    const { container } = renderDetail({
      kind: "refused",
      status: 404,
      error: "network not found",
    });
    const region = container.querySelector<HTMLElement>("#network-detail-7");
    expect(region).not.toBeNull();
    await within(region as HTMLElement).findByText("network not found");
    expect(within(region as HTMLElement).queryByRole("button")).toBeNull();
    expect(
      within(region as HTMLElement).getByText(
        "Close and reopen this row to request it again.",
      ),
    ).toBeTruthy();
    expect(container.querySelector(".network-detail__facts")).toBeNull();
  });

  it("no observation for this session: the defensive line, no fact strip", async () => {
    const { container } = renderDetail(
      { kind: "ok", body: detailOf() },
      { sessionId: 99 },
    );
    await screen.findByText("This AP has no record in this session.");
    expect(container.querySelector(".network-detail__facts")).toBeNull();
  });
});

describe("NetworkDetail fact strip", () => {
  it("names exactly the five facts, in order (D-140)", async () => {
    renderDetail({ kind: "ok", body: detailOf() });
    const dl = await facts();
    expect([...dl.querySelectorAll("dt")].map((d) => d.textContent)).toEqual([
      "BSSID",
      "Band",
      "Best power",
      "Location tier",
      "Uptime",
    ]);
  });

  it("BSSID is the top-level bssid, in mono", async () => {
    const body = detailOf();
    renderDetail({ kind: "ok", body });
    const dd = factValue(await facts(), "BSSID");
    expect(dd.textContent).toBe(body.bssid);
    expect(dd.querySelector(".network-detail__mono")?.textContent).toBe(body.bssid);
  });

  it("best power reads -52 dBm in mono", async () => {
    renderDetail({ kind: "ok", body: detailOf() });
    const dd = factValue(await facts(), "Best power");
    expect(dd.textContent).toBe("-52 dBm");
    expect(dd.querySelector(".network-detail__mono")?.textContent).toBe("-52 dBm");
  });

  it("D-56: session 1 shows session 1's band and power, never session 2's", async () => {
    renderDetail({ kind: "ok", body: detailTwoObservations }, { sessionId: 1 });
    const dl = await facts();
    expect(factValue(dl, "Band").textContent).toBe("5 GHz");
    expect(factValue(dl, "Best power").textContent).toBe("-52 dBm");
    expect(dl.textContent).not.toContain("2.4 GHz");
    expect(dl.textContent).not.toContain("-78 dBm");
    expect(dl.textContent).toContain("measured");
  });

  it("D-56 positive control: session 2 shows session 2's values, never session 1's", async () => {
    renderDetail({ kind: "ok", body: detailTwoObservations }, { sessionId: 2 });
    const dl = await facts();
    expect(factValue(dl, "Band").textContent).toBe("2.4 GHz");
    expect(factValue(dl, "Best power").textContent).toBe("-78 dBm");
    expect(dl.textContent).not.toContain("5 GHz");
    expect(dl.textContent).not.toContain("-52 dBm");
    expect(factValue(dl, "Location tier").textContent).toContain("interpolated ±36m");
  });

  it("band null and best_power null render UnknownValue with their causes", async () => {
    renderDetail({
      kind: "ok",
      body: detailOf({
        observations: [observationOf({ band: null, best_power: null })],
      }),
    });
    const dl = await facts();
    const band = factValue(dl, "Band").querySelector('[role="img"]');
    expect(band?.getAttribute("title")).toBe("no band is recorded for this row");
    const power = factValue(dl, "Best power").querySelector('[role="img"]');
    expect(power?.getAttribute("title")).toBe(
      "no signal level is recorded for this row",
    );
  });

  it("D-301: best_power -1 renders the no-reading dash, agreeing with the table row (R-07-2)", async () => {
    renderDetail({
      kind: "ok",
      body: detailOf({ observations: [observationOf({ best_power: -1 })] }),
    });
    const dd = factValue(await facts(), "Best power");
    const power = dd.querySelector('[role="img"]');
    expect(power?.textContent).toBe("—");
    expect(power?.getAttribute("title")).toBe(NO_READING_REASON);
    expect(dd.textContent).not.toContain("-1 dBm");
  });

  it("tier measured: the word, ink, raw value in data-est-method", async () => {
    renderDetail({ kind: "ok", body: detailOf() });
    const dd = factValue(await facts(), "Location tier");
    const tier = dd.querySelector<HTMLElement>("[data-est-method]");
    expect(tier?.textContent).toBe("measured");
    expect(tier?.dataset.estMethod).toBe("strongest_sighting");
    expect(tier?.classList.contains("network-detail__tier--warning")).toBe(false);
  });

  it("tier interpolated: ±ceil(err_m)m in warning, raw radius in the title", async () => {
    renderDetail({
      kind: "ok",
      body: detailOf({
        observations: [
          observationOf({ est_method: "strongest_interp", err_m: 22.4 }),
        ],
      }),
    });
    const dd = factValue(await facts(), "Location tier");
    const tier = dd.querySelector<HTMLElement>("[data-est-method]");
    expect(tier?.textContent).toBe("interpolated ±23m");
    expect(tier?.classList.contains("network-detail__tier--warning")).toBe(true);
    expect(tier?.dataset.estMethod).toBe("strongest_interp");
    // UPDATED BECAUSE THE CONTRACT MOVED (D-308, A-11-8): the title prints the ceiled radius.
    expect(tier?.getAttribute("title")).toContain("Error radius 23 m.");
    expect(tier?.querySelector(".network-detail__mono")?.textContent).toBe("±23m");
  });

  it("tier null: not located plus its reason line", async () => {
    renderDetail({
      kind: "ok",
      body: detailOf({
        observations: [observationOf({ est_method: null, err_m: null })],
      }),
    });
    const dd = factValue(await facts(), "Location tier");
    const tier = dd.querySelector<HTMLElement>("[data-est-method]");
    expect(tier?.textContent).toBe("not located");
    expect(tier?.dataset.estMethod).toBe("");
    expect(
      dd.querySelector(".network-detail__reason")?.textContent,
    ).toBe("No sighting in this session could be placed from the GPS track.");
  });

  // XCK-03 supersedes D-571: a native position never renders with an empty radius slot.
  it("tier native, basis unknown (D-570; XCK-03 supersedes D-571): glyph, word, UnknownValue radius", async () => {
    renderDetail({
      kind: "ok",
      body: detailOf({
        observations: [
          observationOf({
            est_method: "native_peak",
            err_m: null,
            collector_kind: "kismet",
            err_basis: { state: "unknown", value: null, reason: "not_cross_checked" },
          }),
        ],
      }),
    });
    const dd = factValue(await facts(), "Location tier");
    const tier = dd.querySelector<HTMLElement>("[data-est-method]");
    expect(tier?.dataset.estMethod).toBe("native_peak");
    expect(tier?.dataset.errBasis).toBe("unknown");
    expect(tier?.textContent).toBe(`${String.fromCodePoint(0x25c6)} native —`);
    expect(tier?.querySelector('.tier-line__glyph[aria-hidden="true"]')).not.toBeNull();
    expect(tier?.querySelector('[role="img"]')?.getAttribute("title")).toBe(
      "radius not computed yet; restart PROWL to run the track cross-check",
    );
    expect(tier?.classList.contains("network-detail__tier--warning")).toBe(false);
    expect(dd.textContent).not.toContain("±");
    expect(dd.querySelector(".network-detail__reason")).toBeNull();
  });

  it("tier native, tested (XCK-03): the served radius shows as ±1m", async () => {
    renderDetail({
      kind: "ok",
      body: detailOf({
        observations: [
          observationOf({
            est_method: "native_peak",
            err_m: 1,
            collector_kind: "kismet",
            err_basis: { state: "value", value: "tested", reason: null },
            radius_source_m: 0.08,
          }),
        ],
      }),
    });
    const dd = factValue(await facts(), "Location tier");
    const tier = dd.querySelector<HTMLElement>("[data-est-method]");
    expect(tier?.dataset.errBasis).toBe("tested");
    expect(tier?.textContent).toBe(`${String.fromCodePoint(0x25c6)} native ±1m`);
    expect(tier?.classList.contains("network-detail__tier--warning")).toBe(false);
  });

  it("basis line (D-637): tested native shows the sentence under the tier value", async () => {
    renderDetail({
      kind: "ok",
      body: detailOf({
        observations: [
          observationOf({
            est_method: "native_peak", err_m: 1, collector_kind: "kismet",
            err_basis: { state: "value", value: "tested", reason: null },
            radius_source_m: 0.08,
          }),
        ],
      }),
    });
    const dd = factValue(await facts(), "Location tier");
    const basis = dd.querySelector(".tier-line__basis");
    expect(basis?.textContent).toBe(
      "Track cross-check: 0.1 m from the track recorder's nearest point. The radius is the 1 m floor.",
    );
    expect(dd.textContent).not.toMatch(/accuracy|accurate|GPS error|precision/i);
  });

  it("basis line (D-637): session_p95 and unknown arms", async () => {
    renderDetail({
      kind: "ok",
      body: detailOf({
        observations: [
          observationOf({
            est_method: "native_peak", err_m: 3, collector_kind: "kismet",
            err_basis: { state: "value", value: "session_p95", reason: null },
            crosscheck_reason: "no_fix_time",
            radius_source_m: 2.5,
          }),
        ],
      }),
    });
    const dd = factValue(await facts(), "Location tier");
    expect(dd.querySelector(".tier-line__basis")?.textContent).toContain("never below the 1 m floor");
    expect(dd.textContent).not.toMatch(/accuracy|accurate|GPS error|precision/i);
  });

  it("basis line (D-637): unknown native basis says restart PROWL", async () => {
    renderDetail({
      kind: "ok",
      body: detailOf({
        observations: [
          observationOf({
            est_method: "native_peak", err_m: null, collector_kind: "kismet",
            err_basis: { state: "unknown", value: null, reason: "not_cross_checked" },
          }),
        ],
      }),
    });
    const dd = factValue(await facts(), "Location tier");
    expect(dd.querySelector(".tier-line__basis")?.textContent).toBe(
      "Track cross-check: radius not computed yet. Restart PROWL to run it.",
    );
  });

  it("basis line (D-637): an airodump observation has none", async () => {
    renderDetail({
      kind: "ok",
      body: detailOf({
        observations: [observationOf({ est_method: "interpolated", err_m: 12 })],
      }),
    });
    const dd = factValue(await facts(), "Location tier");
    expect(dd.querySelector(".tier-line__basis")).toBeNull();
  });

  it("tier null on a Kismet observation: the D-573 reason, never the GPS-track sentence", async () => {
    renderDetail({
      kind: "ok",
      body: detailOf({
        observations: [observationOf({ est_method: null, err_m: null, collector_kind: "kismet" })],
      }),
    });
    const dd = factValue(await facts(), "Location tier");
    expect(dd.querySelector("[data-est-method]")?.textContent).toBe("not located");
    expect(dd.querySelector(".network-detail__reason")?.textContent).toBe(
      "Kismet recorded no strongest-signal fix for this device, so it has no position. Its individual packets are not used to place it.",
    );
  });

  it("locally_admin: a rand tag follows the BSSID; not locally administered: none", async () => {
    const { unmount } = renderDetail({
      kind: "ok",
      body: detailOf({ locally_admin: true }),
    });
    const tag = factValue(await facts(), "BSSID").querySelector<HTMLElement>(
      '[data-randomized="true"]',
    );
    expect(tag?.textContent).toBe("rand");
    expect(tag?.getAttribute("title")).toBe(
      "this AP's BSSID is locally administered (randomized), so no vendor lookup was attempted",
    );
    unmount();

    renderDetail({ kind: "ok", body: detailOf({ locally_admin: false }) });
    const bssid = factValue(await facts(), "BSSID");
    expect(bssid.querySelector('[data-randomized="true"]')).toBeNull();
  });

  it("D-116: no cross-session line", async () => {
    const { container } = renderDetail(
      { kind: "ok", body: detailTwoObservations },
      { sessionId: 1 },
    );
    await facts();
    const text = container.textContent ?? "";
    expect(text.length).toBeGreaterThan(0);
    expect(text).not.toContain("other session");
    expect(text).not.toContain("also seen");
  });
});

/* ---------------------------------------------------------------------------------- *
 * Task 3 -- the associated-clients sub-table (D-118..D-121, D-119 amended, D-120)
 * ---------------------------------------------------------------------------------- */

function detailWith(clients: ClientObservation[]) {
  return detailOf({ observations: [observationOf({ clients })] });
}

/** The loaded sub-table, failing by name if it never appears. */
async function clientsTable(): Promise<HTMLTableElement> {
  return waitFor(() => {
    const table = document.querySelector<HTMLTableElement>(".network-detail__clients");
    expect(table, "the clients sub-table never rendered").not.toBeNull();
    return table as HTMLTableElement;
  });
}

function bodyRows(table: HTMLTableElement): HTMLTableRowElement[] {
  return [...table.querySelectorAll<HTMLTableRowElement>("tbody tr")];
}

/** The MAC text of a body row -- the mono span only, so a `rand` tag is not included. */
function macOf(row: HTMLTableRowElement): string {
  return row.cells[0].querySelector(".network-detail__mono")?.textContent ?? "";
}

function rowFor(table: HTMLTableElement, mac: string): HTMLTableRowElement {
  const row = bodyRows(table).find((r) => macOf(r) === mac);
  expect(row, `no body row for the client under test`).toBeDefined();
  return row as HTMLTableRowElement;
}

describe("NetworkDetail clients sub-table", () => {
  const revealed = detailThreeClients("revealed");
  const [randomClient, namedClient, quietClient] = revealed.observations[0].clients;

  it("caption, five plain headers (Mobile after Power), and rows in sortClients order", async () => {
    renderDetail({ kind: "ok", body: revealed });
    const table = await clientsTable();
    expect(table.querySelector("caption")?.textContent).toBe("Associated clients · 3");
    const headers = [...table.querySelectorAll("thead th")];
    expect(headers.map((th) => th.textContent)).toEqual([
      "Client MAC",
      "Vendor",
      "Power",
      "Mobile",
      "Probed SSIDs",
    ]);
    for (const th of headers) {
      expect(th.getAttribute("scope")).toBe("col");
      expect(th.querySelector("button")).toBeNull();
      expect(th.hasAttribute("aria-sort")).toBe(false);
    }
    expect(bodyRows(table).map(macOf)).toEqual(
      sortClients(revealed.observations[0].clients).map((c) => c.mac),
    );
  });

  it("D-119 amended: a randomized client gets rand, vendor `randomized`, probes not listed", async () => {
    // The fixture's tally HOLDS a name for this client; it must still not be listed.
    expect(randomClient.randomized).toBe(true);
    expect(randomClient.probes.essids?.length).toBe(1);
    renderDetail({ kind: "ok", body: revealed });
    const row = rowFor(await clientsTable(), randomClient.mac);

    const tag = row.cells[0].querySelector<HTMLElement>('[data-randomized="true"]');
    expect(tag?.textContent).toBe("rand");
    expect(tag?.getAttribute("title")).toBe(
      "this client's MAC is randomized (locally administered)",
    );

    // UPDATED BECAUSE THE CONTRACT MOVED (D-304): the cell now leads with an aria-hidden term; read the value.
    expect(valueText(row.cells[1])).toBe("randomized");
    expect(row.cells[1].querySelector('[role="img"]')).toBeNull();
    expect(row.cells[1].querySelector("[title]")?.getAttribute("title")).toBe(
      "no vendor lookup is attempted for a randomized MAC",
    );

    // UPDATED BECAUSE THE CONTRACT MOVED (D-304): the cell now leads with an aria-hidden term; read the value.
    expect(valueText(row.cells[4])).toBe("not listed for randomized MACs");
    expect(row.cells[4].querySelector("li")).toBeNull();
  });

  it("a non-randomized client with two names: one <li> each, server order", async () => {
    renderDetail({ kind: "ok", body: revealed });
    const row = rowFor(await clientsTable(), namedClient.mac);
    expect(row.cells[0].querySelector('[data-randomized="true"]')).toBeNull();
    // UPDATED BECAUSE THE CONTRACT MOVED (D-304): the cell now leads with an aria-hidden term; read the value.
    expect(valueText(row.cells[1])).toBe("Apple, Inc.");
    // UPDATED BECAUSE THE CONTRACT MOVED (D-304): the cell now leads with an aria-hidden term; read the value.
    expect(valueText(row.cells[2])).toBe("-61 dBm");
    const list = row.cells[4].querySelector("ul.probe-list");
    expect(list).not.toBeNull();
    expect([...(list as HTMLElement).querySelectorAll("li")].map((li) => li.textContent)).toEqual(
      ["HomeNet", "Office-Guest"],
    );
  });

  it("revealed zero probes: none recorded; vendor null: UnknownValue with its cause", async () => {
    renderDetail({ kind: "ok", body: revealed });
    const row = rowFor(await clientsTable(), quietClient.mac);
    // UPDATED BECAUSE THE CONTRACT MOVED (D-304): the cell now leads with an aria-hidden term; read the value.
    expect(valueText(row.cells[4])).toBe("none recorded");
    const unknown = row.cells[1].querySelector('[role="img"]');
    expect(unknown?.getAttribute("title")).toBe("no OUI match in the offline vendor table");
  });

  it("redacted: the count, never the names; no <li> anywhere", async () => {
    const redacted = detailThreeClients("redacted");
    const { container } = renderDetail(
      { kind: "ok", body: redacted },
      { disclosure: "redacted" },
    );
    const row = rowFor(await clientsTable(), namedClient.mac);
    // UPDATED BECAUSE THE CONTRACT MOVED (D-304): the cell now leads with an aria-hidden term; read the value.
    expect(valueText(row.cells[4])).toBe("redacted (2 probed SSIDs)");
    expect(container.querySelector("li")).toBeNull();
    expect(container.textContent).not.toContain("Office-Guest");
  });

  it("client power null: UnknownValue with its cause, sorted last", async () => {
    const known = clientOf();
    renderDetail({ kind: "ok", body: detailWith([clientNullPower, known]) });
    const table = await clientsTable();
    const rows = bodyRows(table);
    expect(rows.map(macOf)).toEqual([known.mac, clientNullPower.mac]);
    const unknown = rows[1].cells[2].querySelector('[role="img"]');
    expect(unknown?.getAttribute("title")).toBe(
      "no signal level is recorded for this client",
    );
  });

  it("D-301: client power -1 renders the no-reading dash and sorts with null, after real readings", async () => {
    const real = clientOf({ mac: syntheticMac(0x0c), best_power: -50 });
    const quiet = clientOf({ mac: syntheticMac(0x0b), best_power: -1 });
    const blank = clientOf({ mac: syntheticMac(0x0a), best_power: null });
    renderDetail({ kind: "ok", body: detailWith([quiet, real, blank]) });
    const rows = bodyRows(await clientsTable());
    expect(rows.map(macOf)).toEqual([real.mac, blank.mac, quiet.mac]);
    const cell = rows[2].cells[2];
    const dash = cell.querySelector('[role="img"]');
    expect(dash?.textContent).toBe("—");
    expect(dash?.getAttribute("title")).toBe(NO_READING_REASON);
    expect(cell.textContent).not.toContain("-1 dBm");
    expect(rows[1].cells[2].querySelector('[role="img"]')?.getAttribute("title")).toBe(
      "no signal level is recorded for this client",
    );
  });

  it("an empty-ESSID probe renders <empty> with its title [FIXTURE-ONLY]", async () => {
    renderDetail({ kind: "ok", body: detailWith([clientEmptyEssidProbe]) });
    const table = await clientsTable();
    const li = table.querySelector("ul.probe-list li");
    expect(li?.textContent).toBe("<empty>");
    expect(li?.querySelector("[title]")?.getAttribute("title")).toBe(
      "this client sent a probe with an empty ESSID",
    );
  });

  it("D-120: a script-bearing ESSID is inert text", async () => {
    const payload = probeEssidScriptPayload.probes.essids?.[0].essid ?? "";
    expect(payload).toContain("<img");
    const { container } = renderDetail({
      kind: "ok",
      body: detailWith([probeEssidScriptPayload]),
    });
    await clientsTable();
    // Positive control: the list rendered, so the absence below examined something.
    expect(container.querySelector("li")).not.toBeNull();
    const texts = [...container.querySelectorAll("li")].map((li) => li.textContent);
    expect(texts).toContain(payload);
    expect(container.querySelector("img")).toBeNull();
  });

  it("D-121: zero clients -> the caption line and the sentence, no table", async () => {
    const { container } = renderDetail({ kind: "ok", body: detailZeroClients });
    await screen.findByText(
      "No clients were seen associated with this AP in this session.",
    );
    const region = container.querySelector("#network-detail-7") as HTMLElement;
    expect(within(region).getByText("Associated clients · 0")).toBeTruthy();
    expect(region.querySelector("table")).toBeNull();
  });

  it("D-121: no cap -- 99 clients render 99 body rows", async () => {
    renderDetail({ kind: "ok", body: detailManyClients(99) });
    const table = await clientsTable();
    expect(bodyRows(table)).toHaveLength(99);
    expect(table.querySelector("caption")?.textContent).toBe("Associated clients · 99");
  });

  it("never says `not collected`", async () => {
    const { container } = renderDetail({ kind: "ok", body: revealed });
    await clientsTable();
    const text = container.textContent ?? "";
    expect(text).toContain("not listed for randomized MACs");
    expect(text).not.toContain("not collected");
  });
});

/* ---------------------------------------------------------------------------------- *
 * Phase 07.1 -- the Uptime fact (D-140..D-143, CAP-02, 07.1-UI-SPEC)
 * ---------------------------------------------------------------------------------- */

function detailWithUptime(uptime: Uptime) {
  return detailOf({ observations: [observationOf({ uptime })] });
}

async function uptimeDd(): Promise<HTMLElement> {
  return factValue(await facts(), "Uptime");
}

describe("NetworkDetail Uptime fact", () => {
  it("estimate: mono figure, spoken form, nowrap `at capture`, and the basis", async () => {
    renderDetail({ kind: "ok", body: detailOf() });
    const dd = await uptimeDd();
    const expected = uptimeText(uptimeOf());
    expect(expected.kind).toBe("estimate");
    expect(dd.textContent).toBe("~363dabout 363 days at capture · 1 beacon, unverified");

    const wrapper = dd.querySelector<HTMLElement>(".network-detail__uptime");
    expect(wrapper?.dataset.uptimeState).toBe("estimate");
    expect(wrapper?.getAttribute("title")).toBe(expected.title);

    const when = dd.querySelector<HTMLElement>(".network-detail__uptime-when");
    expect(when).not.toBeNull();
    expect(when?.textContent).toContain(" at capture");
    const figure = when?.querySelector<HTMLElement>(".network-detail__mono");
    expect(figure?.textContent).toBe("~363d");
    expect(figure?.getAttribute("aria-hidden")).toBe("true");
    expect(when?.querySelector(".visually-hidden")?.textContent).toBe("about 363 days");

    const basis = wrapper?.querySelector<HTMLElement>(":scope > .network-detail__muted");
    expect(basis?.textContent).toBe(" · 1 beacon, unverified");
    expect(basis?.hasAttribute("title")).toBe(false);
    expect(dd.querySelector('[role="img"]')).toBeNull();
  });

  it("siblings: the corroborated basis, no `unverified`", async () => {
    renderDetail({ kind: "ok", body: detailWithUptime(uptimeSiblings) });
    const dd = await uptimeDd();
    expect(
      dd.querySelector(".network-detail__uptime > .network-detail__muted")?.textContent,
    ).toBe(" · 2 samples, consistent; 2 sibling radios agree");
    expect(dd.textContent).not.toContain("unverified");
  });

  it("CR-02: two unverified samples render `unverified`, never `consistent`", async () => {
    renderDetail({ kind: "ok", body: detailWithUptime(uptimeTwoUnverified) });
    const dd = await uptimeDd();
    expect(
      dd.querySelector(".network-detail__uptime > .network-detail__muted")?.textContent,
    ).toBe(" · 2 samples, unverified");
    expect(dd.textContent).not.toContain("consistent");
  });

  it("sub-minute: <1m, spoken `under 1 minute`", async () => {
    renderDetail({ kind: "ok", body: detailWithUptime(uptimeSubMinute) });
    const dd = await uptimeDd();
    expect(dd.querySelector(".network-detail__mono")?.textContent).toBe("<1m");
    expect(dd.querySelector(".visually-hidden")?.textContent).toBe("under 1 minute");
  });

  const unknowns: [string, Uptime][] = [
    ["not_parsed", uptimeNotParsed],
    ["no_beacon", uptimeNoBeacon],
    ["no_beacon with netxml", uptimeNoBeaconWithNetxml],
    ["implausible corrupt", uptimeImplausibleCorrupt],
    ["implausible counter", uptimeImplausibleCounter],
    ["implausible overflow", uptimeImplausibleOverflow],
    ["disagree", uptimeDisagree],
  ];

  it.each(unknowns)(
    "unknown %s: UnknownValue + visible cause with the same title, no figure",
    async (_name, uptime) => {
      const expected = uptimeText(uptime);
      expect(expected.kind).toBe("unknown");
      if (expected.kind !== "unknown") return;
      renderDetail({ kind: "ok", body: detailWithUptime(uptime) });
      const dd = await uptimeDd();

      const wrapper = dd.querySelector<HTMLElement>(".network-detail__uptime");
      expect(wrapper?.dataset.uptimeState).toBe(uptime.state);

      const imgs = dd.querySelectorAll('[role="img"]');
      expect(imgs).toHaveLength(1);
      expect(imgs[0].getAttribute("title")).toBe(expected.title);

      const cause = imgs[0].nextElementSibling;
      expect(cause?.classList.contains("network-detail__muted")).toBe(true);
      expect(cause?.textContent).toBe(expected.cause);
      expect(cause?.getAttribute("title")).toBe(expected.title);

      expect(/\d/.test(expected.cause)).toBe(false);
      expect(/\d/.test(dd.textContent ?? "")).toBe(false);
      expect(dd.querySelector(".network-detail__mono")).toBeNull();
      expect(dd.querySelector(".visually-hidden")).toBeNull();
    },
  );

  it("the four causes are four different strings in the DOM", async () => {
    const seen: string[] = [];
    for (const uptime of [
      uptimeNotParsed,
      uptimeNoBeacon,
      uptimeImplausibleCorrupt,
      uptimeDisagree,
    ]) {
      const { unmount } = renderDetail({ kind: "ok", body: detailWithUptime(uptime) });
      const dd = await uptimeDd();
      seen.push(
        dd.querySelector(".network-detail__uptime > .network-detail__muted")
          ?.textContent ?? "",
      );
      unmount();
    }
    expect(seen).toEqual([
      "not parsed",
      "no beacon captured",
      "implausible reading",
      "samples disagree",
    ]);
    expect(new Set(seen).size).toBe(4);
  });

  it("D-630: a Kismet observation's Uptime is n/a, never a dash", async () => {
    const kismetUptime = uptimeOf({
      state: "na",
      uptime_s: null,
      samples: 0,
      verdict: null,
      readings: [],
    });
    renderDetail({ kind: "ok", body: detailWithUptime(kismetUptime) });
    const dd = await uptimeDd();
    const cell = dd.querySelector("span.network-cell.network-cell--not-captured");
    expect(cell?.textContent).toBe("n/a (not captured by Kismet)");
    expect(cell?.getAttribute("data-not-captured")).toBe("kismet");
    expect(cell?.getAttribute("title")).toBe(
      "Uptime is read from beacon timestamps, which are not part of a Kismet capture.",
    );
    expect(dd.querySelector(".network-detail__uptime")?.getAttribute("data-uptime-state")).toBe(
      "na",
    );
    expect(dd.textContent).not.toContain("\u2014");
  });

  const twoUptimes = detailOf({
    observations: detailTwoObservations.observations.map((o) =>
      o.session_id === 1 ? { ...o, uptime: uptimeOf() } : { ...o, uptime: uptimeNotParsed },
    ),
  });

  it("D-56: session 1 shows session 1's estimate, never session 2's not parsed", async () => {
    renderDetail({ kind: "ok", body: twoUptimes }, { sessionId: 1 });
    const dd = await uptimeDd();
    expect(dd.textContent).toContain("~363d");
    expect(dd.textContent).not.toContain("not parsed");
  });

  it("D-56 positive control: session 2 shows not parsed, never session 1's figure", async () => {
    renderDetail({ kind: "ok", body: twoUptimes }, { sessionId: 2 });
    const dd = await uptimeDd();
    expect(dd.textContent).toContain("not parsed");
    expect(dd.textContent).not.toContain("~363d");
  });

  // D-139, original intent: "no RSN, WPA1, PMF, AKM, cipher-suite or handshake fact"
  // anywhere in the region. Narrowed by D-164 (07.2): the Post-quantum section now
  // legitimately names SAE / PSK and carries "RSN information element" in a title, so the
  // full ban holds OUTSIDE `.network-detail__pqc`; inside it, the D-164 ban applies
  // (see the Post-quantum describe block).
  it("D-139 narrowed by D-164: outside the Post-quantum section, no RSN, WPA1, PMF, AKM, cipher-suite or handshake fact", async () => {
    const { container } = renderDetail({ kind: "ok", body: detailThreeClients("revealed") });
    await uptimeDd();
    const region = container.querySelector("#network-detail-7") as HTMLElement;
    const clone = region.cloneNode(true) as HTMLElement;
    const section = clone.querySelector(".network-detail__pqc");
    expect(section, "the Post-quantum section must exist to be excluded").not.toBeNull();
    section?.remove();
    const text = clone.textContent ?? "";
    expect(text.length).toBeGreaterThan(0);
    for (const word of ["RSN", "WPA1", "PMF", "AKM", "handshake", "EAPOL", "SAE"]) {
      expect(new RegExp(`\\b${word}\\b`, "i").test(text), word).toBe(false);
    }
  });

  it("adds no button to the region", async () => {
    const { container } = renderDetail({ kind: "ok", body: detailOf() });
    await uptimeDd();
    const region = container.querySelector("#network-detail-7") as HTMLElement;
    expect(within(region).queryAllByRole("button")).toHaveLength(0);
  });
});

/* ---------------------------------------------------------------------------------- *
 * 07.2-10 -- the Post-quantum section (D-163, D-164, PQC-03, 07.2-UI-SPEC § The
 * expanded row, §§ 3-8, § Every State, § Accessibility)
 * ---------------------------------------------------------------------------------- */

const N2_TEXT =
  "No forward secrecy: anyone who recorded a handshake and later learns the passphrase can decrypt that past traffic. No quantum computer is needed.";

/** Render one observation carrying `pqc` and wait for the Post-quantum section. */
async function pqcSection(pqc: PqcDetail | undefined): Promise<HTMLElement> {
  const base = observationOf();
  const observation =
    pqc === undefined
      ? (Object.fromEntries(
          Object.entries(base).filter(([k]) => k !== "pqc"),
        ) as unknown as ApObservation)
      : { ...base, pqc };
  renderDetail({ kind: "ok", body: detailOf({ observations: [observation] }) });
  return waitFor(() => {
    const el = document.querySelector<HTMLElement>(".network-detail__pqc");
    expect(el, "the Post-quantum section never rendered").not.toBeNull();
    return el as HTMLElement;
  });
}

function pqcFacts(section: HTMLElement): HTMLElement {
  const dl = section.querySelector<HTMLElement>("dl.network-detail__facts.network-detail__pqc-facts");
  expect(dl, "no Post-quantum fact list").not.toBeNull();
  return dl as HTMLElement;
}

/** A CSV-sourced transition network: auth tokens, not selectors (UI-SPEC § 6). */
const pqcVulnerableTransitionCsv = pqcDetailOf({
  ...pqcVulnerableTransition,
  source: "csv",
  ie_kind: null,
  akm_selectors: null,
  pairwise_selectors: null,
  rsn_raw_hex: null,
  wpa1_raw_hex: null,
  akms: [
    { selector: null, token: "SAE", name: "SAE", kind: "public_key" },
    { selector: null, token: "PSK", name: "PSK", kind: "psk" },
  ],
  pairwise: [{ selector: null, token: "CCMP", name: "CCMP", broken: false }],
});

describe("NetworkDetail Post-quantum section: placement and markup", () => {
  it("D-163: strip, the collector-fields row, the section, then the clients section; the strip is unchanged", async () => {
    const section = await pqcSection(pqcWeakenedBeacon);
    const region = document.querySelector("#network-detail-7") as HTMLElement;
    const children = [...region.children];
    expect(children).toHaveLength(4);
    expect(children[0].matches("dl.network-detail__facts")).toBe(true);
    expect(children[0].classList.contains("network-detail__pqc-facts")).toBe(false);
    expect(children[1].matches("dl.network-detail__collector-facts")).toBe(true);
    expect(children[2]).toBe(section);
    expect(children[3].textContent).toContain("Associated clients");
    expect([...children[0].querySelectorAll("dt")].map((d) => d.textContent)).toEqual([
      "BSSID",
      "Band",
      "Best power",
      "Location tier",
      "Uptime",
    ]);
  });

  it("role=group labelled by its visible title, with an id built from the region id", async () => {
    const section = await pqcSection(pqcVulnerableTransition);
    expect(section.getAttribute("role")).toBe("group");
    const title = section.querySelector("p.network-detail__caption-line");
    expect(title?.textContent).toBe("Post-quantum");
    expect(title?.id).toBe("network-detail-7-pqc");
    expect(section.getAttribute("aria-labelledby")).toBe("network-detail-7-pqc");
    expect(screen.getByRole("group", { name: "Post-quantum" })).toBe(section);
  });

  it("bucket and source travel only in data-* values; source null is empty", async () => {
    const section = await pqcSection(pqcVulnerableTransition);
    expect(section.dataset.pqc).toBe("quantum_vulnerable");
    expect(section.dataset.pqcSource).toBe("beacon_ie");
    expect(section.className).toBe("network-detail__pqc");
  });

  it("source null renders data-pqc-source as an empty string", async () => {
    const section = await pqcSection(pqcUnknownNoEvidence);
    expect(section.dataset.pqc).toBe("unknown");
    expect(section.getAttribute("data-pqc-source")).toBe("");
  });

  it("lead line: the chip then the Shor basis (quantum_vulnerable)", async () => {
    const section = await pqcSection(pqcVulnerableTransition);
    const lead = section.querySelector("p.network-detail__pqc-lead") as HTMLElement;
    expect(lead).not.toBeNull();
    const [chip, basis] = [...lead.children];
    expect(chip.classList.contains("pqc-chip")).toBe(true);
    expect(chip.textContent).toContain("Quantum-vulnerable");
    expect(basis.textContent?.startsWith("Shor's algorithm breaks the public-key key exchange")).toBe(true);
  });

  it("lead line: the Grover basis (quantum_weakened)", async () => {
    const section = await pqcSection(pqcWeakenedBeacon);
    const lead = section.querySelector("p.network-detail__pqc-lead") as HTMLElement;
    expect(lead.children[0].textContent).toContain("Quantum-weakened");
    expect(lead.children[1].textContent?.startsWith("Grover's algorithm halves")).toBe(true);
  });

  it("the fact list names its five terms in order", async () => {
    const dl = pqcFacts(await pqcSection(pqcWeakenedBeacon));
    expect([...dl.querySelectorAll("dt")].map((d) => d.textContent)).toEqual([
      "Key establishment",
      "Ciphers offered",
      "Evidence",
      "PQ bits",
      "≈ NIST level",
    ]);
  });
});

describe("NetworkDetail Post-quantum section: facts", () => {
  it("Key establishment, beacon: name + mono muted selector items joined by ` · `", async () => {
    const dd = factValue(pqcFacts(await pqcSection(pqcVulnerableTransition)), "Key establishment");
    expect(dd.textContent).toBe("SAE 00-0F-AC:8 · PSK 00-0F-AC:2");
    const items = dd.querySelectorAll(".network-detail__pqc-item");
    expect(items).toHaveLength(2);
    const sel = items[0].querySelector(".network-detail__mono.network-detail__muted");
    expect(sel?.textContent).toBe("00-0F-AC:8");
  });

  it("Key establishment, CSV: `{name} ({token})`", async () => {
    const dd = factValue(pqcFacts(await pqcSection(pqcVulnerableTransitionCsv)), "Key establishment");
    expect(dd.textContent).toBe("SAE (SAE) · PSK (PSK)");
  });

  it.each([null, ""])("D-693: a Kismet item with token %j renders its name with no empty bracket", async (token) => {
    const kismet = pqcDetailOf({
      ...pqcVulnerableTransitionCsv,
      akms: [{ selector: null, token, name: "PSK", kind: "psk" }],
      pairwise: [{ selector: null, token, name: "CCMP-128", broken: false }],
    } as Parameters<typeof pqcDetailOf>[0]);
    const facts = pqcFacts(await pqcSection(kismet));
    for (const label of ["Key establishment", "Ciphers offered"]) {
      const dd = factValue(facts, label);
      expect(dd.textContent).not.toContain("()");
      if (label === "Key establishment") {
        expect(dd.querySelectorAll(".network-detail__muted")).toHaveLength(0);
      }
    }
    expect(factValue(facts, "Key establishment").textContent).toBe("PSK");
  });

  it("Key establishment, unrecognised: `unrecognised {selector}`", async () => {
    const dd = factValue(pqcFacts(await pqcSection(pqcUnknownAkmUnrecognised)), "Key establishment");
    expect(dd.textContent).toBe("unrecognised 00-0F-AC:31");
  });

  it("Key establishment, none: UnknownValue + muted `not captured`", async () => {
    const dd = factValue(pqcFacts(await pqcSection(pqcUnknownAkmNotCaptured)), "Key establishment");
    const title = "no key establishment was captured for this network";
    expect(dd.querySelector('[role="img"]')?.getAttribute("title")).toBe(title);
    expect(dd.textContent).toBe("— not captured");
    expect(dd.querySelector(".network-detail__muted")?.getAttribute("title")).toBe(title);
  });

  it("Ciphers offered, beacon: the pairwise items", async () => {
    const dd = factValue(pqcFacts(await pqcSection(pqcWeakenedBeacon)), "Ciphers offered");
    expect(dd.textContent).toBe("CCMP-128 00-0F-AC:4");
    expect(dd.querySelectorAll(".network-detail__pqc-item")).toHaveLength(1);
  });

  it("Ciphers offered, CSV: cipher_raw in mono + muted `(key size not recorded)`", async () => {
    const dd = factValue(pqcFacts(await pqcSection(pqcWeakenedCsv)), "Ciphers offered");
    expect(dd.textContent).toBe("CCMP TKIP (key size not recorded)");
    expect(dd.querySelector(".network-detail__mono")?.textContent).toBe("CCMP TKIP");
    expect(dd.querySelector(".network-detail__muted")?.textContent).toBe(" (key size not recorded)");
  });

  it("Ciphers offered, none: UnknownValue + muted `not captured`", async () => {
    const dd = factValue(pqcFacts(await pqcSection(pqcUnknownNoEvidence)), "Ciphers offered");
    expect(dd.querySelector('[role="img"]')?.getAttribute("title")).toBe(
      "no cipher was captured for this network",
    );
    expect(dd.textContent).toBe("— not captured");
  });

  it("Evidence: three sources, each with its title", async () => {
    for (const fixture of [pqcWeakenedBeacon, pqcWeakenedCsv, pqcUnknownNoEvidence]) {
      const t = pqcText(fixture);
      if ("absent" in t) throw new Error("fixture absent");
      const { unmount } = renderDetail({
        kind: "ok",
        body: detailOf({ observations: [observationOf({ pqc: fixture })] }),
      });
      const section = await waitFor(() => {
        const el = document.querySelector<HTMLElement>(".network-detail__pqc");
        expect(el).not.toBeNull();
        return el as HTMLElement;
      });
      const dd = factValue(pqcFacts(section), "Evidence");
      expect(dd.textContent).toBe(t.evidence);
      expect(dd.querySelector("[title]")?.getAttribute("title")).toBe(t.evidenceTitle);
      unmount();
    }
    expect(pqcText(pqcWeakenedBeacon)).toMatchObject({ evidence: "this session's beacon" });
    expect(pqcText(pqcWeakenedCsv)).toMatchObject({ evidence: "airodump's CSV summary" });
    expect(pqcText(pqcUnknownNoEvidence)).toMatchObject({ evidence: "none captured" });
  });

  it("Evidence `none captured` is muted", async () => {
    const dd = factValue(pqcFacts(await pqcSection(pqcUnknownNoEvidence)), "Evidence");
    expect(dd.querySelector(".network-detail__muted")?.textContent).toBe("none captured");
  });

  it("PQ bits, figure: aria-hidden figure + muted suffix + visually-hidden spoken", async () => {
    const dd = factValue(pqcFacts(await pqcSection(pqcWeakenedBeacon)), "PQ bits");
    const t = pqcText(pqcWeakenedBeacon);
    if ("absent" in t || t.bits.kind !== "figure") throw new Error("expected a figure");
    expect(dd.querySelector('[aria-hidden="true"]')?.textContent).toBe("64");
    expect(dd.querySelector(".network-detail__muted")?.textContent).toBe(t.bits.detailSuffix);
    expect(dd.querySelector(".visually-hidden")?.textContent).toBe("64 bits");
    expect(dd.querySelector("[title]")?.getAttribute("title")).toBe(t.bits.title);
  });

  it("PQ bits, approximate: ≈64 and its approximate suffix", async () => {
    const dd = factValue(pqcFacts(await pqcSection(pqcWeakenedCsv)), "PQ bits");
    expect(dd.querySelector('[aria-hidden="true"]')?.textContent).toBe("≈64");
    expect(dd.querySelector(".visually-hidden")?.textContent).toBe("about 64 bits");
  });

  it("PQ bits, none: UnknownValue + the muted cause, four causes", async () => {
    const cases: [PqcDetail, string][] = [
      [pqcVulnerableTransition, "falls to Shor"],
      [pqcBrokenOpen, "broken today"],
      [pqcUnknownNoEvidence, "not classified"],
      [pqcWeakenedNullBits, "not reported"],
    ];
    for (const [fixture, cause] of cases) {
      const { unmount } = renderDetail({
        kind: "ok",
        body: detailOf({ observations: [observationOf({ pqc: fixture })] }),
      });
      const section = await waitFor(() => {
        const el = document.querySelector<HTMLElement>(".network-detail__pqc");
        expect(el).not.toBeNull();
        return el as HTMLElement;
      });
      const dd = factValue(pqcFacts(section), "PQ bits");
      expect(dd.querySelector('[role="img"]'), cause).not.toBeNull();
      expect(dd.querySelector(".network-detail__muted")?.textContent).toBe(cause);
      expect(dd.textContent).not.toMatch(/\d/);
      unmount();
    }
  });

  it("≈ NIST level, level: titled span, aria-hidden visible, visually-hidden spoken", async () => {
    const dd = factValue(pqcFacts(await pqcSection(pqcWeakenedBeacon)), "≈ NIST level");
    const t = pqcText(pqcWeakenedBeacon);
    if ("absent" in t || t.nist.kind !== "level") throw new Error("expected a level");
    const span = dd.querySelector("[title]") as HTMLElement;
    expect(span.getAttribute("title")).toBe(t.nist.title);
    expect(span.querySelector('[aria-hidden="true"]')?.textContent).toBe("≈ L1");
    expect(span.querySelector(".visually-hidden")?.textContent).toBe("roughly NIST level 1");
    expect(dd.querySelector(".pqc-nist--none")).toBeNull();
  });

  it("≈ NIST level, none: `— (none)` with the pqc-nist--none class, not an UnknownValue", async () => {
    const dd = factValue(pqcFacts(await pqcSection(pqcVulnerableTransition)), "≈ NIST level");
    const span = dd.querySelector(".pqc-nist--none") as HTMLElement;
    expect(span).not.toBeNull();
    expect(span.querySelector('[aria-hidden="true"]')?.textContent).toBe("— (none)");
    expect(span.querySelector(".visually-hidden")?.textContent).toBe("no NIST equivalent");
    expect(dd.querySelector('[role="img"]')).toBeNull();
  });

  it("≈ NIST level, unknown: UnknownValue with its title", async () => {
    const dd = factValue(pqcFacts(await pqcSection(pqcUnknownNoEvidence)), "≈ NIST level");
    const t = pqcText(pqcUnknownNoEvidence);
    if ("absent" in t) throw new Error("absent");
    expect(dd.querySelector('[role="img"]')?.getAttribute("title")).toBe(t.nist.title);
  });
});

describe("NetworkDetail Post-quantum section: notes, raw line, absence, scope", () => {
  function notesOf(section: HTMLElement): string[] {
    const wrap = section.querySelector(".network-detail__pqc-notes");
    if (wrap === null) return [];
    return [...wrap.querySelectorAll("p.network-detail__muted")].map((p) => p.textContent ?? "");
  }

  it("one muted <p> per pqcText note, in order", async () => {
    for (const fixture of [pqcWeakenedBeacon, pqcWeakenedCsv, pqcVulnerableTransition]) {
      const t = pqcText(fixture);
      if ("absent" in t) throw new Error("absent");
      expect(t.notes.length).toBeGreaterThan(0);
      const { unmount } = renderDetail({
        kind: "ok",
        body: detailOf({ observations: [observationOf({ pqc: fixture })] }),
      });
      const section = await waitFor(() => {
        const el = document.querySelector<HTMLElement>(".network-detail__pqc");
        expect(el).not.toBeNull();
        return el as HTMLElement;
      });
      expect(notesOf(section)).toEqual(t.notes);
      unmount();
    }
  });

  it("no notes: the wrapper is absent", async () => {
    const t = pqcText(pqcUnknownAkmUnrecognised);
    if ("absent" in t) throw new Error("absent");
    expect(t.notes).toEqual([]);
    const section = await pqcSection(pqcUnknownAkmUnrecognised);
    expect(section.querySelector(".network-detail__pqc-notes")).toBeNull();
  });

  it("N2 (forward secrecy) only for quantum_weakened", async () => {
    const weakened = await pqcSection(pqcWeakenedBeacon);
    expect(notesOf(weakened)).toContain(N2_TEXT);
  });

  it("N2 is absent for quantum_vulnerable", async () => {
    const vulnerable = await pqcSection(pqcVulnerableTransition);
    expect(notesOf(vulnerable)).not.toContain(N2_TEXT);
    expect(notesOf(vulnerable)[0]).toMatch(/^Also offers PSK/);
  });

  it("N8 renders for the D-152 conflict", async () => {
    const section = await pqcSection(pqcConflict);
    expect(notesOf(section).some((n) => n.startsWith("airodump's summary says Quantum-weakened; the beacon advertises Quantum-vulnerable."))).toBe(true);
  });

  it("N9 renders for the D-151 ie_kind none conflict", async () => {
    const section = await pqcSection(pqcIeNoneConflict);
    expect(notesOf(section).some((n) => n.startsWith("This session's beacon carried no RSN or WPA information element, but airodump's summary says WPA2."))).toBe(true);
  });

  it("N7 renders when the beacon resolves a blank CSV", async () => {
    const section = await pqcSection(pqcResolvedByIe);
    expect(notesOf(section)).toContain(
      "airodump's CSV summary could not classify this network; this session's beacon names its key establishment, so the beacon decides.",
    );
  });

  it("raw line: the three airodump fields verbatim, each value mono", async () => {
    const section = await pqcSection(pqcVulnerableTransition);
    const raw = section.querySelector("p.network-detail__muted.network-detail__pqc-raw") as HTMLElement;
    expect(raw.textContent).toBe("airodump CSV: privacy WPA3 WPA2 · cipher CCMP · auth SAE PSK");
    expect([...raw.querySelectorAll(".network-detail__mono")].map((s) => s.textContent)).toEqual([
      "WPA3 WPA2",
      "CCMP",
      "SAE PSK",
    ]);
  });

  it("raw line: an empty field reads (empty), muted, not an UnknownValue", async () => {
    const section = await pqcSection(pqcUnknownNoEvidence);
    const raw = section.querySelector(".network-detail__pqc-raw") as HTMLElement;
    expect(raw.textContent).toBe("airodump CSV: privacy (empty) · cipher (empty) · auth (empty)");
    expect(raw.querySelector('[role="img"]')).toBeNull();
  });

  it("raw line: a null field is an UnknownValue with its field-specific title", async () => {
    const section = await pqcSection(pqcDetailOf({ privacy_raw: null }));
    const raw = section.querySelector(".network-detail__pqc-raw") as HTMLElement;
    expect(raw.querySelector('[role="img"]')?.getAttribute("title")).toBe(
      "no privacy field is recorded for this row",
    );
  });

  it("absent pqc: the title + UnknownValue + `not reported`, nothing else", async () => {
    const section = await pqcSection(undefined);
    const title = "the server returned no post-quantum verdict for this observation";
    expect(section.textContent).toBe("Post-quantum— not reported");
    expect(section.querySelector('[role="img"]')?.getAttribute("title")).toBe(title);
    expect(section.querySelector("span.network-detail__muted")?.getAttribute("title")).toBe(title);
    expect(section.querySelector("dl")).toBeNull();
    expect(section.querySelector(".network-detail__pqc-lead")).toBeNull();
    expect(section.querySelector(".network-detail__pqc-raw")).toBeNull();
    expect(section.getAttribute("aria-labelledby")).toBe("network-detail-7-pqc");
  });

  it("D-56: session 2 shows session 2's verdict only", async () => {
    const body = detailOf({
      observations: detailTwoObservations.observations.map((o) =>
        o.session_id === 1 ? { ...o, pqc: pqcWeakenedBeacon } : { ...o, pqc: pqcVulnerableTransition },
      ),
    });
    renderDetail({ kind: "ok", body }, { sessionId: 2 });
    const section = await waitFor(() => {
      const el = document.querySelector<HTMLElement>(".network-detail__pqc");
      expect(el).not.toBeNull();
      return el as HTMLElement;
    });
    expect(section.dataset.pqc).toBe("quantum_vulnerable");
    expect(section.textContent).toContain("Quantum-vulnerable");
    expect(section.textContent).not.toContain("Quantum-weakened");
    expect(section.textContent).not.toContain("Grover");
  });

  it("D-164: no PMF, handshake, EAPOL, group-cipher or management-frame fact inside the section, titles included", async () => {
    const fixtures = [
      pqcWeakenedBeacon,
      pqcWeakenedCsv,
      pqcVulnerableTransition,
      pqcConflict,
      pqcIeNoneConflict,
      pqcResolvedByIe,
      pqcUnknownNoEvidence,
      pqcBrokenOpen,
    ];
    for (const fixture of fixtures) {
      const { unmount } = renderDetail({
        kind: "ok",
        body: detailOf({ observations: [observationOf({ pqc: fixture })] }),
      });
      const section = await waitFor(() => {
        const el = document.querySelector<HTMLElement>(".network-detail__pqc");
        expect(el).not.toBeNull();
        return el as HTMLElement;
      });
      const titles = [...section.querySelectorAll("[title]")].map((e) => e.getAttribute("title"));
      // N2's approved forward-secrecy sentence (UI-SPEC § 7, verbatim) mentions "a
      // handshake" as the recorded artefact; it is not a handshake-capture fact (D-164),
      // so it alone is removed before the census.
      const text = [section.textContent ?? "", ...titles].join("\n").split(N2_TEXT).join("");
      expect(text.length).toBeGreaterThan(0);
      for (const word of ["PMF", "handshake", "EAPOL", "group cipher", "management frame"]) {
        expect(new RegExp(word, "i").test(text), word).toBe(false);
      }
      unmount();
    }
  });

  it("nothing in the section is focusable and it adds no button", async () => {
    const section = await pqcSection(pqcVulnerableTransition);
    expect(within(section).queryAllByRole("button")).toHaveLength(0);
    expect(section.querySelectorAll("a, button, input, select, textarea, [tabindex]")).toHaveLength(0);
  });
});

/* ---------------------------------------------------------------------------------- *
 * Phase 11 (11-08) -- clients as stacked blocks below 640, even tag height (D-304, D-305)
 * ---------------------------------------------------------------------------------- */

/** The body of the FIRST `@media (max-width: 639px)` block, brace-matched. */
function phoneBlock(css: string): string {
  const start = css.indexOf("@media (max-width: 639px)");
  if (start < 0) return "";
  const open = css.indexOf("{", start);
  let depth = 0;
  for (let i = open; i < css.length; i += 1) {
    if (css[i] === "{") depth += 1;
    if (css[i] === "}") {
      depth -= 1;
      if (depth === 0) return css.slice(open + 1, i);
    }
  }
  return "";
}

/** A cell's text with its aria-hidden term removed: the value the column header names. */
function valueText(cell: HTMLTableCellElement): string {
  const clone = cell.cloneNode(true) as HTMLElement;
  clone.querySelectorAll(".network-detail__term").forEach((t) => t.remove());
  return clone.textContent ?? "";
}

describe("NetworkDetail clients as blocks (D-304, D-305)", () => {
  const revealed = detailThreeClients("revealed");
  const [, namedClient] = revealed.observations[0].clients;

  it("D-304: explicit table roles survive a display change", async () => {
    renderDetail({ kind: "ok", body: revealed });
    const table = await clientsTable();
    expect(table.getAttribute("role")).toBe("table");
    expect(table.querySelector("thead")?.getAttribute("role")).toBe("rowgroup");
    expect(table.querySelector("tbody")?.getAttribute("role")).toBe("rowgroup");
    for (const tr of table.querySelectorAll("tr")) expect(tr.getAttribute("role")).toBe("row");
    for (const td of table.querySelectorAll("td")) expect(td.getAttribute("role")).toBe("cell");
    const headers = within(table).getAllByRole("columnheader");
    expect(headers.map((th) => th.getAttribute("role"))).toEqual(
      Array(5).fill("columnheader"),
    );
    expect(headers.map((th) => th.textContent)).toEqual([
      "Client MAC",
      "Vendor",
      "Power",
      "Mobile",
      "Probed SSIDs",
    ]);
  });

  it("D-304: Vendor, Power, Mobile, Probed SSIDs cells lead with an aria-hidden term; the MAC cell has none", async () => {
    renderDetail({ kind: "ok", body: revealed });
    const table = await clientsTable();
    const headerText = [...table.querySelectorAll("thead th")].map((th) => th.textContent);
    for (const row of bodyRows(table)) {
      expect(row.cells).toHaveLength(5);
      expect(row.cells[0].querySelector(".network-detail__term")).toBeNull();
      for (const index of [1, 2, 3, 4]) {
        const first = row.cells[index].firstElementChild;
        expect(first?.classList.contains("network-detail__term")).toBe(true);
        expect(first?.getAttribute("aria-hidden")).toBe("true");
        expect(first?.textContent).toBe(headerText[index]);
      }
    }
  });

  it("D-304: same facts, same order; each cell's accessible name excludes the term", async () => {
    renderDetail({ kind: "ok", body: revealed });
    const table = await clientsTable();
    const row = rowFor(table, namedClient.mac);
    expect(row.cells[0].querySelector(".network-detail__mono")?.textContent).toBe(
      namedClient.mac,
    );
    expect(valueText(row.cells[1])).toBe("Apple, Inc.");
    expect(valueText(row.cells[2])).toBe("-61 dBm");
    expect(valueText(row.cells[4])).toBe("HomeNetOffice-Guest");
    expect(within(row).getByRole("cell", { name: "Apple, Inc." })).toBe(row.cells[1]);
    expect(within(row).getByRole("cell", { name: "-61 dBm" })).toBe(row.cells[2]);
  });

  it("D-305: the rand tag pads inline only, at the body line height", () => {
    const block = ruleBody(detailCss, ".network-detail__tag");
    expect(block).toContain("padding: 0 var(--space-sm)");
    expect(block).toContain("line-height: var(--lh-body)");
    expect(block).not.toContain("padding: var(--space-xs) var(--space-sm)");
    expect(block).not.toContain("line-height: var(--lh-label)");
  });

  it("D-304: terms hidden at >= 640; below 640 the sub-table is blocks with a clip-hidden thead", () => {
    expect(ruleBody(detailCss, ".network-detail__term")).toContain("display: none");
    const phone = phoneBlock(detailCss);
    expect(phone, "no @media (max-width: 639px) block").not.toBe("");
    for (const selector of [
      ".network-detail__clients",
      ".network-detail__clients tbody",
      ".network-detail__clients tr",
      ".network-detail__clients td",
    ]) {
      expect(phone, `${selector} is not display: block`).toMatch(
        new RegExp(`${selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}[^{]*\\{[^}]*display: block`),
      );
    }
    const thead = ruleBody(phone, ".network-detail__clients thead");
    expect(thead).toContain("position: absolute");
    expect(thead).toContain("clip-path: inset(50%)");
    expect(thead).toContain("width: 1px");
    expect(thead).not.toContain("display: none");
    expect(ruleBody(phone, ".network-detail__term")).toMatch(/display: (block|inline|flex)/);
    expect(ruleBody(phone, ".network-detail__term")).toContain("flex: none");
    const row = ruleBody(phone, ".network-detail__clients tbody tr");
    for (const decl of [
      "display: flex",
      "flex-direction: column",
      "gap: var(--space-xs)",
      "padding: var(--space-sm) 0",
      "border-bottom: 1px solid var(--color-border)",
    ]) {
      expect(row).toContain(decl);
    }
    expect(ruleBody(phone, ".network-detail__clients tbody tr:last-child")).toContain(
      "border-bottom: none",
    );
  });
});

/* ---------------------------------------------------------------------------------- *
 * Phase 11 (11-08) -- the detail keeps good data (D-311)
 * ---------------------------------------------------------------------------------- */

describe("NetworkDetail keeps good data (D-311)", () => {
  /** A client this test owns, so it can trigger refetches by key. */
  function renderOwned(disclosure: Disclosure = "redacted") {
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );
    const body = detailOf();
    const view = render(
      <NetworkDetail
        bssid={body.bssid}
        sessionId={1}
        disclosure={disclosure}
        regionId="network-detail-7"
      />,
      { wrapper },
    );
    return { queryClient, body, view, wrapper };
  }

  function detailCalls(fetchMock: ReturnType<typeof vi.fn>): number {
    return fetchMock.mock.calls.filter((c) => String(c[0]).startsWith("/networks/")).length;
  }

  it("a window focus or visibility change never refetches an open detail", async () => {
    const fetchMock = stubFetch({ kind: "ok", body: detailOf() });
    renderOwned();
    await facts();
    const before = detailCalls(fetchMock);
    expect(before).toBe(1);
    try {
      await act(async () => {
        window.dispatchEvent(new Event("focus"));
        window.dispatchEvent(new Event("visibilitychange"));
        document.dispatchEvent(new Event("visibilitychange"));
        focusManager.setFocused(false);
        focusManager.setFocused(true);
        await new Promise((r) => setTimeout(r, 0));
      });
      expect(detailCalls(fetchMock), "the open detail refetched on window focus").toBe(before);
    } finally {
      focusManager.setFocused(undefined);
    }
  });

  it("a failed background refetch leaves the rendered detail: no Refusal, no Skeleton", async () => {
    const body = detailOf();
    let calls = 0;
    const fetchMock = vi.fn(async (_path: string, _init?: RequestInit) => {
      calls += 1;
      if (calls === 1) return { ok: true, status: 200, json: async () => body };
      throw new TypeError("Failed to fetch");
    });
    vi.stubGlobal("fetch", fetchMock);
    const { queryClient, view } = renderOwned();
    await facts();

    await act(async () => {
      await queryClient.refetchQueries({ queryKey: ["network", body.bssid] });
    });
    // Positive control: the refetch ran and failed, so the arm below examined something.
    expect(calls).toBe(2);
    expect(queryClient.getQueryState(["network", body.bssid, "redacted"])?.status).toBe("error");

    const region = view.container.querySelector("#network-detail-7") as HTMLElement;
    // Let the observer's error notification reach the component before reading the DOM.
    await act(async () => {
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(region.querySelector(".network-detail__facts")).not.toBeNull();
    expect(region.querySelector('[aria-busy="true"]')).toBeNull();
    expect(
      within(region).queryByText("Close and reopen this row to request it again."),
    ).toBeNull();
  });

  it("first-load failure (no data yet) still renders the Refusal and the reopen line", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    const { view } = renderOwned();
    const region = view.container.querySelector("#network-detail-7") as HTMLElement;
    await within(region).findByText("Close and reopen this row to request it again.");
    expect(region.querySelector(".network-detail__facts")).toBeNull();
  });

  it("a probe-switch key change still shows the skeleton, not the previous key's data", async () => {
    const body = detailOf();
    let calls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        calls += 1;
        if (calls === 1) return { ok: true, status: 200, json: async () => body };
        return new Promise<never>(() => {});
      }),
    );
    const { view, wrapper } = renderOwned("redacted");
    await facts();
    view.rerender(
      <NetworkDetail
        bssid={body.bssid}
        sessionId={1}
        disclosure="revealed"
        regionId="network-detail-7"
      />,
    );
    void wrapper;
    await waitFor(() => {
      expect(view.container.querySelector('[aria-busy="true"]')).not.toBeNull();
    });
    expect(view.container.querySelector(".network-detail__facts")).toBeNull();
  });
});

/* ---------------------------------------------------------------------------------- *
 * Phase 25 (NAT-03, NAT-04, PAR-02; UI-SPEC 2c, 3c) -- the second fact row
 * ---------------------------------------------------------------------------------- */

function detailWithFields(overrides: Partial<ApObservation>) {
  return detailOf({ observations: [observationOf(overrides)] });
}

/** The collector-fields row: the dl directly after the five-fact strip. */
async function collectorFacts(): Promise<HTMLElement> {
  const strip = await facts();
  const next = strip.nextElementSibling as HTMLElement | null;
  expect(next, "no second fact row").not.toBeNull();
  return next as HTMLElement;
}

describe("NetworkDetail collector-fields row (PMF, Mobile)", () => {
  it("is a separate dl directly under the untouched five-fact strip, before Post-quantum", async () => {
    renderDetail({ kind: "ok", body: detailOf() });
    const strip = await facts();
    expect([...strip.querySelectorAll("dt")].map((d) => d.textContent)).toEqual([
      "BSSID",
      "Band",
      "Best power",
      "Location tier",
      "Uptime",
    ]);
    const row = await collectorFacts();
    expect(row.tagName).toBe("DL");
    expect(row.classList.contains("network-detail__facts")).toBe(true);
    expect([...row.querySelectorAll("dt")].map((d) => d.textContent)).toEqual(["PMF", "Mobile"]);
    const pqc = document.querySelector(".network-detail__pqc");
    expect(row.nextElementSibling).toBe(pqc);
  });

  it("CSS: the row has margin-top var(--space-sm)", () => {
    expect(ruleBody(detailCss, ".network-detail__collector-facts")).toContain(
      "margin-top: var(--space-sm)",
    );
  });

  it("Kismet pmf required: the word with the Kismet-source title", async () => {
    renderDetail({
      kind: "ok",
      body: detailWithFields({
        collector_kind: "kismet",
        pmf: { state: "value", value: "required", reason: null },
      }),
    });
    const dd = factValue(await collectorFacts(), "PMF");
    expect(dd.textContent).toBe("Required");
    expect(dd.querySelector("span")?.getAttribute("title")).toContain(
      "Read from Kismet's advertised SSID record.",
    );
  });

  it("airodump pmf unknown beacons_not_parsed: dash plus the visible cause", async () => {
    renderDetail({ kind: "ok", body: detailOf() });
    const dd = factValue(await collectorFacts(), "PMF");
    expect(dd.querySelectorAll('[role="img"]')).toHaveLength(1);
    expect(dd.textContent).toContain("beacons not parsed");
    expect(dd.textContent).not.toMatch(/not offered|absent/i);
  });

  it("Kismet pmf unknown no_beacon: dash plus 'no advertised SSID record'", async () => {
    renderDetail({
      kind: "ok",
      body: detailWithFields({
        collector_kind: "kismet",
        pmf: { state: "unknown", value: null, reason: "no_beacon" },
      }),
    });
    const dd = factValue(await collectorFacts(), "PMF");
    expect(dd.querySelectorAll('[role="img"]')).toHaveLength(1);
    expect(dd.textContent).toContain("no advertised SSID record");
  });

  it("Mobile Yes at 3,200 m: Yes then the muted detail line with 3.2 km", async () => {
    renderDetail({
      kind: "ok",
      body: detailWithFields({
        collector_kind: "kismet",
        mobile: { state: "value", value: true, reason: null },
        span_m: { state: "value", value: 3200, reason: null },
      }),
    });
    const dd = factValue(await collectorFacts(), "Mobile");
    expect(dd.textContent).toContain("Yes");
    const line = dd.querySelector(".network-detail__muted");
    expect(line?.textContent).toBe(
      "Mobile device: heard across 3.2 km of this drive, so its native position is one strongest-signal point on a moving device.",
    );
  });

  it("Mobile No at 174 m: No then the muted 'heard across 174 m of this drive'", async () => {
    renderDetail({
      kind: "ok",
      body: detailWithFields({
        collector_kind: "kismet",
        mobile: { state: "value", value: false, reason: null },
        span_m: { state: "value", value: 174, reason: null },
      }),
    });
    const dd = factValue(await collectorFacts(), "Mobile");
    expect(dd.textContent).toContain("No");
    expect(dd.querySelector(".network-detail__muted")?.textContent).toBe(
      "heard across 174 m of this drive",
    );
  });

  it("Mobile airodump: the n/a sentence with data-not-captured=airodump", async () => {
    renderDetail({ kind: "ok", body: detailOf() });
    const dd = factValue(await collectorFacts(), "Mobile");
    const cell = dd.querySelector("[data-not-captured]");
    expect(cell?.getAttribute("data-not-captured")).toBe("airodump");
    expect(cell?.textContent).toBe("n/a (not captured by airodump)");
  });

  it("Mobile unknown no_location: dash plus 'no location recorded', never No", async () => {
    renderDetail({
      kind: "ok",
      body: detailWithFields({
        collector_kind: "kismet",
        mobile: { state: "unknown", value: null, reason: "no_location" },
        span_m: { state: "unknown", value: null, reason: "no_location" },
      }),
    });
    const dd = factValue(await collectorFacts(), "Mobile");
    expect(dd.querySelectorAll('[role="img"]')).toHaveLength(1);
    expect(dd.textContent).toContain("no location recorded");
    expect(dd.textContent).not.toMatch(/\bNo\b/);
  });

  it("Mobile Yes with the span not served: no figure is invented", async () => {
    renderDetail({
      kind: "ok",
      body: detailWithFields({
        collector_kind: "kismet",
        mobile: { state: "value", value: true, reason: null },
        span_m: { state: "unknown", value: null, reason: "no_location" },
      }),
    });
    const dd = factValue(await collectorFacts(), "Mobile");
    expect(dd.textContent).toContain("Yes");
    expect(dd.textContent).not.toMatch(/\d/);
  });
});

/*
 * D-748 / S2-D04. jsdom does no layout, so dt and dd positions cannot be read here; the
 * stacked geometry is the rendered measurement on the built bundle (29-24 SUMMARY). This row
 * pins the resolved cascade of the injected sheet: the section's fact list is a two-track grid,
 * its fact wrappers add no box, and the five-fact strip above stays a wrapping flex row.
 */
describe("NetworkDetail Post-quantum facts stack (D-748, resolved cascade)", () => {
  it("the section's list resolves to a label/value grid; the strip stays a horizontal flex row", async () => {
    const sheet = document.createElement("style");
    sheet.textContent = detailCssRaw;
    document.head.appendChild(sheet);
    try {
      const section = await pqcSection(pqcWeakenedBeacon);
      const list = pqcFacts(section);
      const ls = getComputedStyle(list);
      expect(ls.display).toBe("grid");
      expect(ls.gridTemplateColumns.replace(/\s+/g, "")).toBe("max-contentminmax(0,1fr)");
      for (const fact of list.children) expect(getComputedStyle(fact).display).toBe("contents");
      expect(list.querySelectorAll("dt")).toHaveLength(5);
      const strip = (document.querySelector("#network-detail-7") as HTMLElement).children[0] as HTMLElement;
      const ss = getComputedStyle(strip);
      expect(ss.display).toBe("flex");
      expect(ss.flexWrap).toBe("wrap");
    } finally {
      sheet.remove();
    }
  });
});

/*
 * D-769 (S2-D05). jsdom does no layout, so the five label tops cannot be read here; the rendered
 * measurement on the built bundle is in the 29-24 SUMMARY. This row pins the resolved cascade:
 * the Location tier item that carries the cross-check sentence takes the leftover width with a
 * zero flex basis (so the sentence wraps inside it instead of setting the item's width and
 * pushing Uptime to a second row); the other four items keep their content-sized basis.
 */
describe("NetworkDetail fact strip: the cross-check sentence does not set the tier width (D-769)", () => {
  it("only the item holding the basis sentence resolves a zero flex basis", async () => {
    const sheet = document.createElement("style");
    sheet.textContent = detailCssRaw;
    document.head.appendChild(sheet);
    try {
      renderDetail({
        kind: "ok",
        body: detailOf({
          observations: [
            observationOf({
              est_method: "native_peak", err_m: 1, collector_kind: "kismet",
              err_basis: { state: "value", value: "tested", reason: null },
              radius_source_m: 0.08,
            }),
          ],
        }),
      });
      const strip = await facts();
      const items = [...strip.children] as HTMLElement[];
      expect(items).toHaveLength(5);
      const tier = items.find((i) => i.querySelector(".tier-line__basis"))!;
      expect(tier.querySelector("dt")!.textContent).toBe("Location tier");
      expect(getComputedStyle(tier).flexGrow).toBe("1");
      expect(getComputedStyle(tier).flexBasis).toMatch(/^0(px|%)?$/);
      for (const other of items.filter((i) => i !== tier)) {
        expect(getComputedStyle(other).flexGrow, other.textContent ?? "").not.toBe("1");
      }
    } finally {
      sheet.remove();
    }
  });
});

/*
 * D-770. jsdom does no layout, so the wrap itself is the rendered measurement on the built bundle
 * (29-24 SUMMARY). These rows pin the markup and the resolved cascade: the last two words of the
 * cross-check sentence (the closing value and the word before it) sit in one no-wrap span, and
 * the sentence text is unchanged.
 */
describe("NetworkDetail cross-check sentence keeps its closing value attached (D-770)", () => {
  it("the last two words are one no-wrap span; the text content is the formatter's sentence", async () => {
    const sheet = document.createElement("style");
    sheet.textContent = detailCssRaw;
    document.head.appendChild(sheet);
    try {
      renderDetail({
        kind: "ok",
        body: detailOf({
          observations: [
            observationOf({
              est_method: "native_peak", err_m: 4, collector_kind: "kismet",
              err_basis: { state: "value", value: "tested", reason: null },
              radius_source_m: 3.6,
            }),
          ],
        }),
      });
      const dd = factValue(await facts(), "Location tier");
      const basis = dd.querySelector(".tier-line__basis")!;
      const tail = basis.querySelector(".network-detail__basis-tail")!;
      const text = basis.textContent!;
      expect(text).toMatch(/so the radius is [^ ]+\.$/);
      expect(tail.textContent).toBe(text.split(" ").slice(-2).join(" "));
      expect(tail.textContent).toMatch(/^is \S*\d\S*\.$/);
      expect(getComputedStyle(tail).whiteSpace).toBe("nowrap");
      expect(getComputedStyle(basis).whiteSpace).not.toBe("nowrap");
    } finally {
      sheet.remove();
    }
  });

  /*
   * 29-REVIEW WR-03: a residual reads "<n> m" with a plain space, so a fixed two-word tail
   * ("m floor.") let the number end a line apart from its unit. Every figure with a unit
   * (the residuals in m, the window in s) keeps its number and unit together, the tail
   * starts at its figure, and the sentence text is still the formatter's, byte for byte.
   */
  // A radius ("is ±14m") also keeps the word before it when the sentence runs on past it.
  const FIGURE = /\S+ ±[\d,]+m|\d[\d,.]* (?:m|s)(?=[\s.,]|$)/g;

  /** For each character of the sentence: does it render under a no-wrap ancestor? */
  function nowrapMask(basis: Element): boolean[] {
    const mask: boolean[] = [];
    const walker = document.createTreeWalker(basis, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n !== null; n = walker.nextNode()) {
      let held = false;
      for (let el = n.parentElement; el !== null && el !== basis.parentElement; el = el.parentElement) {
        if (getComputedStyle(el).whiteSpace === "nowrap") held = true;
      }
      for (let i = 0; i < n.textContent!.length; i += 1) mask.push(held);
    }
    return mask;
  }

  /** The figures whose inner space can break, plus whether the last space can. */
  function strandable(text: string, mask: boolean[]): string[] {
    const out = [...text.matchAll(FIGURE)]
      .filter((m) => !mask[m.index! + m[0].indexOf(" ")])
      .map((m) => m[0]);
    if (!mask[text.lastIndexOf(" ")]) out.push("<tail>");
    return out;
  }

  it.each([
    ["tested, inside the floor", { err_basis: { state: "value", value: "tested", reason: null }, radius_source_m: 0.4 }, /from the track recorder's nearest point\. The radius is the 1 m floor\.$/],
    ["tested, an outlier", { err_basis: { state: "value", value: "tested", reason: null }, radius_source_m: 12.2 }, /That is more than 10 m, so the map can draw its outlier line\.$/],
    ["session p95", { err_basis: { state: "value", value: "session_p95", reason: null }, radius_source_m: 12.2, crosscheck_reason: "no_track_near" }, /within 30 s of this fix\. .*: 95% within 13 m, never below the 1 m floor\.$/],
    ["floor, untested", { err_basis: { state: "value", value: "floor_untested", reason: null }, radius_source_m: null, crosscheck_reason: "no_track_near" }, /so the radius is the 1 m floor\.$/],
    ["floor, no route", { err_basis: { state: "value", value: "floor_no_route", reason: null }, radius_source_m: null }, /\. The radius is the 1 m floor\.$/],
  ] as const)("%s: no number is stranded from its unit, and the text is the formatter's", async (_n, over, ending) => {
    const sheet = document.createElement("style");
    sheet.textContent = detailCssRaw;
    document.head.appendChild(sheet);
    try {
      renderDetail({
        kind: "ok",
        body: detailOf({
          observations: [
            observationOf({ est_method: "native_peak", err_m: 13, collector_kind: "kismet", ...(over as Partial<ApObservation>) }),
          ],
        }),
      });
      const dd = factValue(await facts(), "Location tier");
      const basis = dd.querySelector(".tier-line__basis")!;
      const text = basis.textContent!;
      expect(text).toMatch(ending);
      expect(text).not.toContain(String.fromCharCode(0xa0));
      expect([...text.matchAll(FIGURE)].length).toBeGreaterThan(0);
      expect(strandable(text, nowrapMask(basis))).toEqual([]);
      expect(getComputedStyle(basis).whiteSpace).not.toBe("nowrap");
    } finally {
      sheet.remove();
    }
  });

  it("the strandable helper bites: a plain sentence reports every figure and the tail (planted control)", () => {
    const text = "Track cross-check: 4 m from the point. The radius is the 1 m floor.";
    expect(strandable(text, Array.from(text, () => false))).toEqual(["4 m", "1 m", "<tail>"]);
    const runOn = "Track cross-check: 14 m from it, so the radius is ±14m. That is more than 10 m, so.";
    expect(strandable(runOn, Array.from(runOn, () => false))).toEqual(["14 m", "is ±14m", "10 m", "<tail>"]);
  });
});

/*
 * N-09 / D-772. jsdom does no layout: "line 2 wraps under the chip" is the rendered measurement on
 * the built bundle (29-25 SUMMARY). This row pins the resolved cascade: the lead is not a flex
 * container, so its chip and sentence flow inline; the notes paragraphs stay uncapped (D-772).
 */
describe("NetworkDetail Post-quantum lead is inline flow (N-09, D-772, resolved cascade)", () => {
  it("the lead resolves display block with an inline sentence; the chip keeps its inline-end margin", async () => {
    const sheet = document.createElement("style");
    sheet.textContent = detailCssRaw;
    document.head.appendChild(sheet);
    try {
      const section = await pqcSection(pqcWeakenedBeacon);
      const lead = section.querySelector(".network-detail__pqc-lead") as HTMLElement;
      const ls = getComputedStyle(lead);
      expect(ls.display).not.toBe("flex");
      expect(ls.display).not.toBe("grid");
      expect(lead.children[1]!.tagName).toBe("SPAN");
      expect(getComputedStyle(lead.children[1]!).display).toBe("inline");
      expect(getComputedStyle(lead.children[0]!).getPropertyValue("margin-inline-end")).toBe(
        "var(--space-sm)",
      );
      // The paragraph stays uncapped (D-772 ruling 2).
      for (const p of section.querySelectorAll(".network-detail__pqc-notes > p")) {
        expect(getComputedStyle(p).maxWidth).not.toMatch(/ch|px/);
      }
    } finally {
      sheet.remove();
    }
  });
});
