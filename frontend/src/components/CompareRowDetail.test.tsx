/**
 * `CompareRowDetail` (D-462, D-475): per-drive evidence from the lazy redacted network read,
 * plus the varies, security-change and position-source lines.
 */

import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CompareRowDetail } from "./CompareRowDetail.tsx";
import rowDetailCss from "./CompareRowDetail.css?raw";
import type { CompareRow, NetworkDetail } from "../api/types.ts";
import { driveRefs } from "../format/compare.ts";
import type { CompareObservation } from "../api/types.ts";
import {
  clientOf,
  compareExplainedRowSample,
  compareKeys,
  comparePageSample,
  compareSessions,
  detailOf,
  hostileRlo,
  observationOf,
} from "../test/fixtures.ts";

afterEach(() => {
  vi.unstubAllGlobals();
});

const drives = driveRefs(compareSessions);
const [keyA, keyB] = compareKeys;

function rowNamed(status: string, over: Partial<CompareRow> = {}): CompareRow {
  const base = comparePageSample().rows.find((r) => r.status === status);
  if (base === undefined) throw new Error(`no ${status} row in the fixture`);
  return { ...base, ...over };
}

type Answer =
  | { kind: "ok"; body: NetworkDetail }
  | { kind: "refused"; status: number }
  | { kind: "pending" };

function stubFetch(answer: Answer) {
  const fetchMock = vi.fn(async (_path: string, _init?: RequestInit) => {
    if (answer.kind === "pending") return new Promise<never>(() => {});
    if (answer.kind === "refused") {
      const body = JSON.stringify({ error: "nope", tier: 1 });
      return { ok: false, status: answer.status, text: async () => body };
    }
    return { ok: true, status: 200, json: async () => answer.body };
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderDetail(row: CompareRow, answer: Answer) {
  const fetchMock = stubFetch(answer);
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <MemoryRouter>
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    </MemoryRouter>
  );
  render(<CompareRowDetail row={row} drives={drives} radiusM={150} regionId="cmp-detail-1" />, {
    wrapper,
  });
  return fetchMock;
}

const driveLine = (letter: string): HTMLElement => {
  const li = screen.getByText(letter, { selector: ".compare-row-detail__letter" }).closest("li");
  if (li === null) throw new Error(`no line for ${letter}`);
  return li;
};

describe("CompareRowDetail drive lines", () => {
  const row = rowNamed("gone", {
    seen_in: [keyA],
    coverage: {
      reason: "covered",
      radius_m: 150,
      tested_at: null,
      by_session: { [keyB]: "covered" },
    },
  });
  const body = detailOf({
    bssid: row.bssid,
    observations: [
      observationOf({ session_id: 41, session_key: keyA, channel: 11, security_class: "wpa2", best_power: -48 }),
      observationOf({ session_id: 99, session_key: "unrelated-z", channel: 1 }),
    ],
  });

  it("fetches once, redacted, and shows seen and absent lines by session_key", async () => {
    const fetchMock = renderDetail(row, { kind: "ok", body });
    await waitFor(() => expect(driveLine("B").textContent).toContain("seen"));
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const url = String(fetchMock.mock.calls[0]?.[0]);
    expect(url).toContain(`/networks/${encodeURIComponent(row.bssid)}`);
    expect(url).not.toContain("reveal");

    const b = driveLine("B");
    expect(b.textContent).toContain("channel 11");
    expect(b.textContent).toContain("-48 dBm");
    expect(driveLine("2").textContent).toContain("not seen; its GPS track passed within 150 m");
    expect(driveLine("3").textContent).toContain("not seen; this status doesn't depend on this drive");
    expect(screen.queryByText(/channel 1\b(?!1)/)).toBeNull();
  });

  it("links to the drive by the fresh session_id and its key", async () => {
    renderDetail(row, { kind: "ok", body });
    const link = await within(await waitFor(() => driveLine("B"))).findByRole("link");
    expect(link.getAttribute("href")).toBe(
      `/sessions/41/networks?q=${encodeURIComponent(row.bssid)}&k=${keyA}`,
    );
    expect(link.getAttribute("aria-label")).toContain("Open");
  });

  it("falls back for every absent drive when coverage is null", async () => {
    renderDetail({ ...row, coverage: null }, { kind: "ok", body });
    await waitFor(() => expect(driveLine("2").textContent).toContain("doesn't depend"));
    expect(driveLine("3").textContent).toContain("doesn't depend");
  });

  it("shows a skeleton while pending", async () => {
    renderDetail(row, { kind: "pending" });
    expect(screen.getByLabelText("Loading drive detail")).toBeTruthy();
  });

  it("refuses in place of the drive lines only", async () => {
    renderDetail(rowNamed("changed"), { kind: "refused", status: 404 });
    await waitFor(() => expect(screen.queryByLabelText("Loading drive detail")).toBeNull());
    expect(document.querySelector(".compare-row-detail__drives")).toBeNull();
    expect(screen.getByText(/Position from:|Not placed/)).toBeTruthy();
  });

  it("renders no client or probe data", async () => {
    const client = clientOf({ essid_probes: ["ProbeSecretName"] } as never);
    const seeded = detailOf({
      bssid: row.bssid,
      observations: [observationOf({ session_id: 41, session_key: keyA, clients: [client] })],
    });
    renderDetail(row, { kind: "ok", body: seeded });
    await waitFor(() => expect(driveLine("B").textContent).toContain("seen"));
    expect(document.body.textContent).not.toContain("ProbeSecretName");
    expect(document.body.textContent).not.toContain(client.mac);
  });
});

describe("CompareRowDetail seen without a detail observation (WR-05)", () => {
  it("a drive in seen_in with no matching observation reads seen, never not seen", async () => {
    const row = rowNamed("persisting", { seen_in: [keyA, keyB], coverage: null });
    const body = detailOf({
      bssid: row.bssid,
      observations: [observationOf({ session_id: 41, session_key: keyA, channel: 11 })],
    });
    renderDetail(row, { kind: "ok", body });
    await waitFor(() => expect(driveLine("B").textContent).toContain("channel 11"));
    const two = driveLine("2");
    expect(two.textContent).toContain("seen");
    expect(two.textContent).not.toContain("not seen");
    // No observation, so no link to a drive id is invented.
    expect(within(two).queryByRole("link")).toBeNull();
  });
});

describe("CompareRowDetail row-level reason (WR-03)", () => {
  it("states the row reason when a row-level doubt overrides a covered drive", () => {
    const row = rowNamed("persisting", {
      status: "not_re_surveyed",
      seen_in: [keyA],
      coverage: {
        reason: "position_uncertain",
        radius_m: 150,
        tested_at: null,
        by_session: { [keyB]: "covered" },
      },
    });
    renderDetail(row, { kind: "pending" });
    expect(screen.getByText("Not checked: the position is too uncertain.")).toBeTruthy();
  });

  it("states the covered reason on gone", () => {
    renderDetail(
      rowNamed("gone", {
        coverage: { reason: "covered", radius_m: 150, tested_at: null, by_session: { [keyB]: "covered" } },
      }),
      { kind: "pending" },
    );
    expect(
      screen.getByText("Checked: the track of the drive that missed it passed within 150 m."),
    ).toBeTruthy();
  });

  it("has no reason line for persisting or changed", () => {
    renderDetail(rowNamed("persisting", { coverage: null }), { kind: "pending" });
    expect(document.body.textContent).not.toMatch(/Not checked|Checked:/);
  });
});

describe("CompareRowDetail summary lines", () => {
  it("shows varies, security change and the position source while the read is pending", () => {
    const row = rowNamed("changed", {
      varies: ["channel", "security_class"],
      security_from: "wpa2",
      security_to: "open",
      observation: { session_key: keyB, est_lat: 1, est_lon: 2, est_method: "strongest_interp", err_m: 16, err_basis: { state: "value", value: "interpolation", reason: null }, crosscheck_reason: null, radius_source_m: null, collector_kind: "airodump", pmf: { state: "value", value: "capable", reason: null }, mobile: { state: "na", value: null, reason: "airodump" }, span_m: { state: "na", value: null, reason: "airodump" } },
    });
    renderDetail(row, { kind: "pending" });
    expect(screen.getByText("Varies across drives: channel, security")).toBeTruthy();
    const text = document.body.textContent ?? "";
    expect(text).toContain("Security changed: ");
    expect(text).toContain("→");
    expect(text).toContain("Position from: ");
    expect(text).toContain("±16m");
  });

  // XCK-03 supersedes D-571: the unknown basis shows an explicit unknown radius, not an empty slot.
  it("a native observation reads Position from: <drive>, then the glyph, the word native and an unknown radius (D-570; XCK-03 supersedes D-571)", () => {
    const row = rowNamed("changed", {
      observation: { session_key: keyB, est_lat: 1, est_lon: 2, est_method: "native_peak", err_m: null, err_basis: { state: "unknown", value: null, reason: "not_cross_checked" }, crosscheck_reason: null, radius_source_m: null, collector_kind: "kismet", pmf: { state: "value", value: "required", reason: null }, mobile: { state: "value", value: true, reason: null }, span_m: { state: "value", value: 12, reason: null } },
    });
    renderDetail(row, { kind: "pending" });
    const tier = document.querySelector<HTMLElement>('[data-est-method="native_peak"]');
    expect(tier).not.toBeNull();
    expect(tier!.textContent).toBe(`${String.fromCodePoint(0x25c6)} native —`);
    expect(tier!.querySelector('[role="img"]')).not.toBeNull();
    expect(tier!.querySelector('.tier-line__glyph[aria-hidden="true"]')).not.toBeNull();
    expect(document.body.textContent).toContain("Position from: ");
    expect(tier!.textContent).not.toContain("±");
  });

  it("the changed line carries the served direction in words", () => {
    const row = rowNamed("changed", {
      security_from: "wpa2",
      security_to: "open",
      security_direction: "downgrade",
    });
    renderDetail(row, { kind: "pending" });
    const hid = Array.from(document.querySelectorAll(".visually-hidden")).map((e) => e.textContent);
    expect(hid).toContain("Security changed: WPA2 to Open, downgrade");
    expect(document.body.textContent).toContain("Downgrade");
  });

  it("omits varies and security lines for other statuses and says not placed without an observation", () => {
    renderDetail(rowNamed("persisting", { varies: [], observation: null }), { kind: "pending" });
    const text = document.body.textContent ?? "";
    expect(text).not.toContain("Varies across drives");
    expect(text).not.toContain("Security changed");
    expect(text).toContain("Not placed on the map: no drive could position it.");
  });
});

describe("CompareRowDetail not-comparable line (D-625)", () => {
  const nc = (field: "pmf" | "mobile", reason: string, key: string) => ({ field, reason, session_key: key });
  const lines = () =>
    Array.from(document.querySelectorAll<HTMLElement>(".compare-row-detail__line")).map((e) => e.textContent ?? "");

  it("reads after the varies line, in the compare-row-detail__line paragraph", () => {
    const row = rowNamed("persisting", {
      varies: ["channel"],
      not_comparable: [nc("mobile", "airodump", keyA), nc("pmf", "no_beacon", keyB)],
    });
    renderDetail(row, { kind: "pending" });
    const all = lines();
    const at = all.findIndex((t) => t.startsWith("Not comparable: "));
    expect(at).toBeGreaterThan(0);
    expect(all[at - 1]).toBe("Varies across drives: channel");
    expect(all[at]).toBe(
      "Not comparable: Mobile flag not captured by airodump on ref-drive run (Thu); PMF unknown on ref-drive return (no beacon parsed).",
    );
    const p = screen.getByText(/^Not comparable: /);
    expect(p.tagName).toBe("P");
    expect(p.className).toBe("compare-row-detail__line compare-row-detail__line--notcomparable");
  });

  it("only the not-comparable clause is muted (D-693)", () => {
    const m = rowDetailCss.match(/\.compare-row-detail__line--notcomparable\s*\{([^}]*)\}/);
    expect(m).not.toBeNull();
    expect(m![1]).toMatch(/color:\s*var\(--color-ink-muted\)/);
    expect(rowDetailCss).not.toMatch(/\.compare-row-detail__line\s*\{[^}]*color:/);
    renderDetail(rowNamed("persisting", { varies: ["channel"], not_comparable: [nc("mobile", "airodump", keyA)] }), {
      kind: "pending",
    });
    const muted = document.querySelectorAll(".compare-row-detail__line--notcomparable");
    expect(muted).toHaveLength(1);
    expect(muted[0]!.textContent).toMatch(/^Not comparable: /);
  });

  it("an explained row reads the security clause after the Mobile clause and shows no change mark (D-656)", () => {
    const base = compareExplainedRowSample();
    renderDetail(rowNamed("persisting", { varies: [], not_comparable: base.not_comparable }), { kind: "pending" });
    expect(lines().find((t) => t.startsWith("Not comparable: "))).toBe(
      "Not comparable: Mobile flag not captured by airodump on ref-drive run (Thu); Security, because Kismet recorded SAE only on ref-drive return, while airodump recorded both WPA3 and WPA2.",
    );
    expect(document.querySelector(".security-change")).toBeNull();
  });

  it("stands alone when nothing varies, and is absent when the list is empty", () => {
    renderDetail(rowNamed("persisting", { varies: [], not_comparable: [nc("mobile", "airodump", keyA)] }), {
      kind: "pending",
    });
    expect(lines().some((t) => t.startsWith("Not comparable: "))).toBe(true);
    cleanup();
    renderDetail(rowNamed("persisting", { varies: [], not_comparable: [] }), { kind: "pending" });
    expect(document.body.textContent).not.toContain("Not comparable");
  });

  it("escapes a hostile drive label exactly once", () => {
    const hostile = driveRefs(compareSessions.map((s, i) => (i === 0 ? { ...s, label: hostileRlo } : s)));
    const fetchMock = stubFetch({ kind: "pending" });
    void fetchMock;
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <MemoryRouter>
        <QueryClientProvider client={queryClient}>
          <CompareRowDetail
            row={rowNamed("persisting", { not_comparable: [nc("mobile", "airodump", keyA)] })}
            drives={hostile}
            radiusM={150}
            regionId="cmp-hostile"
          />
        </QueryClientProvider>
      </MemoryRouter>,
    );
    const line = screen.getByText(/^Not comparable: /);
    expect(line.textContent).not.toContain(String.fromCodePoint(0x202e));
    expect(line.querySelectorAll(".capture-text__esc").length).toBe(1);
  });
});

describe("CompareRowDetail chosen observation PMF and Mobile (D-635)", () => {
  const obs = (over: Partial<CompareObservation>): CompareObservation => ({
    session_key: keyB,
    est_lat: 1,
    est_lon: 2,
    est_method: "strongest_interp",
    err_m: 16,
    err_basis: { state: "value", value: "interpolation", reason: null },
    crosscheck_reason: null,
    radius_source_m: null,
    collector_kind: "airodump",
    pmf: { state: "value", value: "capable", reason: null },
    mobile: { state: "na", value: null, reason: "airodump" },
    span_m: { state: "na", value: null, reason: "airodump" },
    ...over,
  });

  it("an airodump observation: lead names its drive, PMF value, Mobile n/a", () => {
    renderDetail(rowNamed("persisting", { observation: obs({}) }), { kind: "pending" });
    const lead = screen.getByText(/^PMF and Mobile from:/);
    expect(lead.className).toBe("compare-row-detail__line");
    expect(lead.textContent).toBe("PMF and Mobile from: ref-drive return");
    expect(screen.getByText("Capable, not required")).toBeTruthy();
    const na = document.querySelector<HTMLElement>('[data-not-captured="airodump"]');
    expect(na?.textContent).toBe("n/a (not captured by airodump)");
  });

  it("a Kismet observation: Yes with the span in the Mobile title", () => {
    renderDetail(
      rowNamed("persisting", {
        observation: obs({
          session_key: keyA,
          collector_kind: "kismet",
          mobile: { state: "value", value: true, reason: null },
          span_m: { state: "value", value: 3200, reason: null },
        }),
      }),
      { kind: "pending" },
    );
    const yes = screen.getByText("Yes");
    expect(yes.getAttribute("title")).toContain("3.2 km");
  });

  it("an unknown PMF is the dash plus its visible cause", () => {
    renderDetail(
      rowNamed("persisting", {
        observation: obs({ collector_kind: "kismet", pmf: { state: "unknown", value: null, reason: "no_beacon" } }),
      }),
      { kind: "pending" },
    );
    expect(document.querySelector(".field-state-value__cause")?.textContent).toBe("no advertised SSID record");
  });

  it("no observation: no lead line and no facts", () => {
    renderDetail(rowNamed("persisting", { observation: null }), { kind: "pending" });
    expect(document.body.textContent).not.toContain("PMF and Mobile from");
    expect(document.querySelector(".compare-row-detail__facts")).toBeNull();
  });
});
