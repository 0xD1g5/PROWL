/**
 * `CompareHeader` and `ComparabilityBlock` (D-455, D-456, D-458, D-471, D-472, D-484).
 */

import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CompareHeader } from "./CompareHeader.tsx";
import headerCss from "./CompareHeader.css?raw";
import { ComparabilityBlock } from "./ComparabilityBlock.tsx";
import type { CompareComparability, CompareSession, SessionCard } from "../api/types.ts";
import { compareKeys, compareSessions, cardHappy, hostileRlo } from "../test/fixtures.ts";

afterEach(() => {
  vi.unstubAllGlobals();
});

const carry = { randomized: "exclude" as const, hideSelf: false };
const keys = [...compareKeys];

function cardFor(key: string, id: number, localStart: string): SessionCard {
  return { ...cardHappy, session_id: id, session_key: key, local_start: localStart };
}

const liveCards = [
  cardFor(compareKeys[0], 11, "2025-09-25T19:42:00"),
  cardFor(compareKeys[1], 12, "2025-09-26T08:10:00"),
  cardFor(compareKeys[2], 13, "2025-09-30T17:05:00"),
];

function mount(ui: ReactNode, cards: SessionCard[] = liveCards) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, status: 200, json: async () => cards })),
  );
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <MemoryRouter>
      <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>
    </MemoryRouter>,
  );
}

const header = (over: Partial<Parameters<typeof CompareHeader>[0]> = {}) => (
  <CompareHeader
    sessions={compareSessions}
    view="table"
    keys={keys}
    carry={carry}
    comparability={[]}
    radiusM={150}
    radiusIsDefault
    {...over}
  />
);

describe("CompareHeader", () => {
  it("states the baseline, focuses the heading and dates each drive at its own offset", async () => {
    mount(header());
    const h1 = screen.getByRole("heading", { level: 1, name: "Comparing 3 drives" });
    expect(document.activeElement).toBe(h1);
    await screen.findAllByRole("link", { name: /network table/ });
    const rows = screen.getAllByRole("listitem");
    expect(rows[0].textContent).toContain("Baseline");
    expect(rows[0].textContent).toContain("Bref-drive run (Thu)");
    expect(rows[0].textContent).toContain("(earliest)");
    expect(rows[0].textContent).toContain("The earliest drive is always the baseline.");
    expect(rows[0].textContent).toContain("7:42");
    expect(rows[1].textContent).toContain("Then");
    expect(rows[1].textContent).toContain("2ref-drive return");
    expect(rows[2].textContent).toContain("3Airport loop");
    expect(rows[2].textContent).not.toContain("Then");
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("links each drive with its key and omits links for an unresolved drive", async () => {
    mount(header(), liveCards.slice(0, 2));
    await screen.findByRole("link", { name: 'Open "ref-drive run (Thu)" network table' });
    const net = screen.getByRole("link", { name: 'Open "ref-drive run (Thu)" network table' });
    expect(net.getAttribute("href")).toBe(`/sessions/11/networks?k=${compareKeys[0]}`);
    const map = screen.getByRole("link", { name: 'Open "ref-drive run (Thu)" map' });
    expect(map.getAttribute("href")).toBe(`/sessions/11/map?k=${compareKeys[0]}`);
    expect(screen.queryByRole("link", { name: /Airport loop/ })).toBeNull();
  });

  it("switches views carrying k, randomized and hide_self only", () => {
    const { unmount } = mount(header({ carry: { randomized: "include", hideSelf: true } }));
    const toMap = screen.getByRole("link", { name: "Comparison map" });
    const q = new URLSearchParams(toMap.getAttribute("href")!.split("?")[1]);
    expect(toMap.getAttribute("href")!.startsWith("/compare/map?")).toBe(true);
    expect(q.getAll("k")).toEqual(keys);
    expect(q.get("randomized")).toBe("include");
    expect(q.get("hide_self")).toBe("true");
    unmount();
    mount(header({ view: "map" }));
    const toTable = screen.getByRole("link", { name: "Comparison table" });
    expect(toTable.getAttribute("href")!.startsWith("/compare?")).toBe(true);
  });

  it("renders a hostile label without a live bidi code point and titles the key", () => {
    const sessions: CompareSession[] = compareSessions.map((s, i) =>
      i === 1 ? { ...s, label: hostileRlo } : s,
    );
    const { container } = mount(header({ sessions }));
    expect(container.textContent).not.toContain(String.fromCodePoint(0x202e));
    expect(container.querySelector('[title="session_key: demo-harbor-loop-b"]')).not.toBeNull();
  });

  it("shows the key in code for an empty label", () => {
    const sessions: CompareSession[] = compareSessions.map((s, i) =>
      i === 2 ? { ...s, label: "" } : s,
    );
    const { container } = mount(header({ sessions }));
    expect(container.querySelector("code")?.textContent).toBe(compareKeys[2]);
  });
});

describe("ComparabilityBlock", () => {
  const entries: CompareComparability[] = [
    { kind: "coverage_radius", session_keys: [], detail: "r", fields: [] },
    { kind: "band_differs", session_keys: [compareKeys[2]], detail: "", fields: [] },
    { kind: "no_track", session_keys: [compareKeys[1]], detail: "", fields: [] },
    { kind: "bogus_kind", session_keys: [compareKeys[0]], detail: "", fields: [] },
  ];

  const block = (over: Partial<Parameters<typeof ComparabilityBlock>[0]> = {}) => (
    <ComparabilityBlock
      comparability={[]}
      radiusM={150}
      radiusIsDefault
      sessions={compareSessions}
      {...over}
    />
  );

  it("default: 150 checked, (default) note, no Reset, need sentence names 150", () => {
    mount(block());
    expect((screen.getByRole("radio", { name: "150 m, default" }) as HTMLInputElement).checked).toBe(true);
    expect(screen.getByText("(default)")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Reset to default" })).toBeNull();
    expect(screen.getByText(/need the other drive's GPS track within 150 m\./)).toBeTruthy();
  });

  it("the default note is nowrap so its text never breaks across lines (m12)", () => {
    expect(headerCss).toMatch(/\.compare-comparability__note\s*\{[^}]*white-space:\s*nowrap/);
  });

  it("the unit shares one flex item with the stops and bottom-aligns to the last row (m12, D-803)", () => {
    const { container } = mount(block());
    const unit = container.querySelector(".compare-comparability__unit");
    expect(unit?.textContent).toBe("m");
    expect(unit?.parentElement?.className).toBe("compare-comparability__stops");
    expect(unit?.parentElement?.querySelector("fieldset.radius-stops")).not.toBeNull();
    expect(headerCss).toMatch(/\.compare-comparability__stops\s*\{[^}]*display:\s*flex/);
    expect(headerCss).toMatch(/\.compare-comparability__unit\s*\{[^}]*align-self:\s*flex-end/);
  });

  it("chosen 200: checked, (default 150 m) note, Reset calls onRadius(null) and focuses 150", async () => {
    const onRadius = vi.fn();
    mount(block({ radiusM: 200, radiusIsDefault: false, requestedRadius: "200", onRadius }));
    expect((screen.getByRole("radio", { name: "200 m" }) as HTMLInputElement).checked).toBe(true);
    expect(screen.getByText("(default 150 m)")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Reset to default" }));
    expect(onRadius).toHaveBeenCalledWith(null);
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("radio", { name: "150 m, default" })));
  });

  it("recomputing: checked follows the request, served text dims, visible aria-hidden line", () => {
    const { container } = mount(block({ requestedRadius: "200", recomputing: true }));
    expect((screen.getByRole("radio", { name: "200 m" }) as HTMLInputElement).checked).toBe(true);
    const line = screen.getByText("Recomputing at 200 m\u2026");
    expect(line.getAttribute("aria-hidden")).toBe("true");
    expect(screen.getByText("(default)").className).toContain("compare-comparability--stale");
    expect(screen.getByText(/within 150 m\./).className).toContain("compare-comparability--stale");
    expect(container.querySelector(".radius-stops")?.className).not.toContain("stale");
    expect(container.querySelector(".radius-stops__stop")?.className).not.toContain("stale");
  });

  it("not recomputing: no recompute line and no stale class", () => {
    mount(block());
    expect(screen.queryByText(/Recomputing/)).toBeNull();
    expect(screen.getByText("(default)").className).not.toContain("stale");
  });

  it("an off-stop served radius equal to the request shows the custom stop checked", () => {
    mount(block({ radiusM: 175, radiusIsDefault: false, requestedRadius: "175" }));
    expect((screen.getByRole("radio", { name: "175 m (custom)" }) as HTMLInputElement).checked).toBe(true);
  });

  it("choosing a stop writes its value, and 150 writes null", () => {
    const onRadius = vi.fn();
    mount(block({ radiusM: 200, radiusIsDefault: false, requestedRadius: "200", onRadius }));
    fireEvent.click(screen.getByRole("radio", { name: "250 m" }));
    expect(onRadius).toHaveBeenLastCalledWith("250");
    fireEvent.click(screen.getByRole("radio", { name: "150 m, default" }));
    expect(onRadius).toHaveBeenLastCalledWith(null);
  });

  it("writes nothing to storage", () => {
    const set = vi.spyOn(Storage.prototype, "setItem");
    mount(block({ radiusM: 200, radiusIsDefault: false, requestedRadius: "200" }));
    fireEvent.click(screen.getByRole("button", { name: "Reset to default" }));
    expect(set).not.toHaveBeenCalled();
    set.mockRestore();
  });

  it("renders one warning per known non-radius kind, naming drives, never an alert", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    mount(
      <ComparabilityBlock
        comparability={entries}
        radiusM={150}
        radiusIsDefault
        sessions={compareSessions}
      />,
    );
    const items = await screen.findAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0].textContent).toContain("Airport loop captured different bands");
    expect(items[1].textContent).toContain("ref-drive return has no GPS track");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(within(items[0]).getByText("⚠").getAttribute("aria-hidden")).toBe("true");
    warn.mockRestore();
  });
});

describe("ComparabilityBlock capture-setup rows (D-534, D-539)", () => {
  const rows = (list: CompareComparability[]) =>
    mount(
      <ComparabilityBlock comparability={list} radiusM={150} radiusIsDefault sessions={compareSessions} />,
    );
  it("renders the setup_differs detail inside the row", async () => {
    const detail = "hop interval: 250 ms in the baseline, 200 ms in Bravo";
    rows([{ kind: "setup_differs", session_keys: [compareKeys[1]], detail, fields: [] }]);
    const items = await screen.findAllByRole("listitem");
    expect(items).toHaveLength(1);
    expect(items[0].textContent).toContain(`(${detail}).`);
  });
  it("an entry without detail keeps today's sentence", async () => {
    rows([{ kind: "setup_differs", session_keys: [compareKeys[1]] } as unknown as CompareComparability]);
    const items = await screen.findAllByRole("listitem");
    expect(items[0].textContent).toContain("different capture setup from the baseline. Some differences");
  });
  it("renders collector_differs as the first warning row with the warning glyph (D-578)", async () => {
    rows([
      { kind: "collector_differs", session_keys: [compareKeys[1]], detail: "", fields: ["mobile", "kismet_type"] },
      { kind: "band_differs", session_keys: [compareKeys[2]], detail: "", fields: [] },
    ]);
    const items = await screen.findAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0].textContent).toContain(
      "ref-drive return used a different collector from the baseline. Fields only one collector captures are not compared across them: Mobile flag and Kismet type. PMF is compared only where both drives hold a value, and security only by its normalised class.",
    );
    expect(within(items[0]).getByText("⚠").getAttribute("aria-hidden")).toBe("true");
    expect(screen.queryByRole("alert")).toBeNull();
  });
  it("renders bands_from_channels and bands_not_recorded rows", async () => {
    rows([
      { kind: "bands_from_channels", session_keys: [compareKeys[1]], detail: "", fields: [] },
      { kind: "bands_not_recorded", session_keys: [compareKeys[2]], detail: "", fields: [] },
    ]);
    const items = await screen.findAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0].textContent).toContain("worked out from the channels.");
    expect(items[1].textContent).toContain("didn't record which bands it captured");
  });
});

describe("CompareHeader radius carry", () => {
  it("the table-map link carries radius_m when set and omits it otherwise", () => {
    const { unmount } = mount(header({ carry: { ...carry, radiusM: "200" } }));
    const link = screen.getAllByRole("link").find((l) => l.getAttribute("href")?.includes("/map"));
    expect(link?.getAttribute("href")).toContain("radius_m=200");
    unmount();
    mount(header({ carry: { ...carry, radiusM: null } }));
    const link2 = screen.getAllByRole("link").find((l) => l.getAttribute("href")?.includes("/map"));
    expect(link2?.getAttribute("href")).not.toContain("radius_m");
  });
});

describe("CompareHeader.css (29-14)", () => {
  it("carries no pixel type literal; the caption and letter read the label token", () => {
    expect(headerCss).not.toContain("13px");
    expect(headerCss).toMatch(/\.compare-header__letter\s*\{[^}]*font-size:\s*var\(--text-label\)/);
  });

  it("the view-switch link button is bare at rest and underlined on hover and focus (D-750)", () => {
    expect(headerCss).toMatch(/\.compare-header__top a\.btn\s*\{[^}]*text-decoration:\s*none/);
    expect(headerCss).toMatch(
      /\.compare-header__top a\.btn:hover,\s*\.compare-header__top a\.btn:focus-visible\s*\{[^}]*text-decoration:\s*underline/,
    );
  });
});
