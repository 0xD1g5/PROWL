/**
 * `PqcPosture` / `PqcLanding` -- the posture page and its `/pqc` landing (Phase 07.4,
 * PQC-04 / PQC-05; 07.4-UI-SPEC § Page structure, § Every State, § Interaction Contract,
 * § Accessibility).
 *
 * The FETCH is stubbed, not the hooks (the `PlaceholderPane.test.tsx` idiom): the real
 * `getJson`, `ApiError` and TanStack queries stay in the path. The page makes two GETs,
 * `/sessions` and `/sessions/{id}/pqc`, so the mock routes by URL.
 *
 * The page is rendered inside a real `Routes` with the SAME `:id` segment `App.tsx`
 * registers (Plan 10), so `useParams` sees the id; a bare render would read `{}` and
 * every assertion about the request would be vacuous.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation, useNavigationType } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import type { PqcPosture as PqcPostureT, SessionCard } from "../api/types.ts";
import {
  cardHappy,
  postureRef,
  posturePre71,
  postureServedPctDiffers,
  postureTrackless,
  postureTruncated,
  postureUnread,
  postureZeroAp,
} from "../test/fixtures.ts";
import {
  BUCKET_TONE,
  contextLine,
  INVALID_ID_BODY,
  INVALID_ID_HEADING,
  NO_SESSIONS_BODY,
  NO_SESSIONS_HEADING,
  selectorOption,
  TRUNCATED_NOTE,
  UNREAD_NOTE,
  ZERO_AP_BODY,
  ZERO_AP_HEADING,
} from "../format/posture.ts";
import { PQC_BUCKETS } from "../table/pqcVocabulary.ts";
import { PQC_TONE } from "../components/PqcChip.tsx";
import { PqcLanding, PqcPosture } from "./PqcPosture.tsx";
import pageCss from "./PqcPosture.css?raw";
import tokensCss from "../styles/tokens.css?raw";

const fetchMock = vi.fn();
globalThis.fetch = fetchMock as unknown as typeof fetch;

afterEach(() => {
  fetchMock.mockReset();
});

/** The real 404 body from `backend/app.py`, verbatim. */
const REFUSAL_404 = {
  error: "no session with id 999999 in this database",
  operand: "session_id",
  tier: 2,
};

type Reply = { status: number; body: unknown } | "pending";

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/** Route the fetch mock by URL: `/sessions` and `/sessions/{id}/pqc`. */
function serve({ sessions, posture }: { sessions: Reply; posture?: Reply }) {
  fetchMock.mockImplementation((url: string) => {
    const reply = url.endsWith("/pqc") ? posture : url.endsWith("/sessions") ? sessions : undefined;
    if (reply === undefined) return Promise.reject(new Error(`unexpected GET ${url}`));
    if (reply === "pending") return new Promise<Response>(() => {});
    return Promise.resolve(json(reply.status, reply.body));
  });
}

const ok = (body: unknown): Reply => ({ status: 200, body });

/** Three session cards; id 3 is the sortKey-newest, id 1 the oldest. */
const cardsThree: SessionCard[] = [
  { ...cardHappy, session_id: 1, name: "ref-drive", local_start: "2025-09-16T19:42:00" },
  { ...cardHappy, session_id: 3, name: "fictional-run", local_start: "2025-09-20T09:00:00" },
  { ...cardHappy, session_id: 2, name: "parked-no-aps", local_start: "2025-09-18T08:05:00" },
];

/** The current location and how it was reached, so navigation is observable. */
function LocationProbe() {
  const location = useLocation();
  const type = useNavigationType();
  return (
    <p data-testid="location" data-type={type} data-state={JSON.stringify(location.state ?? null)}>
      {location.pathname + location.search}
    </p>
  );
}

function renderAt(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const utils = render(
    <QueryClientProvider client={client}>
      <MemoryRouter basename="/app" initialEntries={[path]}>
        <Routes>
          <Route path="/sessions/:id/pqc" element={<PqcPosture />} />
          <Route path="/pqc" element={<PqcLanding />} />
          <Route path="*" element={null} />
        </Routes>
        <LocationProbe />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return utils.container;
}

const location = () => screen.getByTestId("location");

async function loaded(posture: PqcPostureT, sessions: Reply = ok(cardsThree)) {
  serve({ sessions, posture: ok(posture) });
  const container = renderAt(`/app/sessions/${posture.session_id}/pqc`);
  await waitFor(() => expect(screen.getByTestId("pqc-posture-header")).toBeTruthy());
  return container;
}

const section = (c: HTMLElement, name: string) =>
  c.querySelector<HTMLElement>(`section[data-section="${name}"]`);
const cardOf = (c: HTMLElement, key: string) =>
  c.querySelector<HTMLElement>(`[data-card="${key}"]`);

describe("PqcPosture -- ref-drive, populated (D-183, D-188, D-195, D-201)", () => {
  it("renders toolbar, header, method note and the two sections in order", async () => {
    const c = await loaded(postureRef);
    expect(screen.getByTestId("pqc-posture")).toBeTruthy();
    const back = screen.getByRole("link", { name: "← Back to sessions" });
    expect(back.getAttribute("href")).toBe("/app/sessions");
    const table = screen.getByRole("link", { name: "View network table" });
    expect(table.getAttribute("href")).toBe("/app/sessions/1/networks?k=ref-drive-2025-09-16");
    await waitFor(() => expect(screen.getByLabelText("Session")).toBeTruthy());

    expect(c.querySelector("h2")?.textContent).toBe("ref-drive");
    const sub = c.querySelector(".pqc-posture__header .network-table__subline");
    expect(sub?.textContent?.startsWith("PQC posture")).toBe(true);
    expect(screen.getByTestId("pqc-context").textContent).toBe(contextLine(postureRef).text);
    expect(screen.getByTestId("pqc-context").textContent).toBe(
      // UPDATED BECAUSE THE CONTRACT MOVED, NOT TO MAKE A TEST PASS (D-351): re-dumped posture
      "3,705 access points in this session · includes 8 of your own APs",
    );
    const method = c.querySelector(".pqc-posture__method");
    expect(method?.textContent?.startsWith("Percentages are computed by the server")).toBe(true);
    expect(method?.getAttribute("title")?.startsWith("Rounding: ")).toBe(true);
    expect(screen.queryByTestId("pqc-not-parsed-notice")).toBeNull();
  });

  it("the exposure section holds the eight cards in served card_order, captured apart and last", async () => {
    const c = await loaded(postureRef);
    const exposure = section(c, "exposure")!;
    const cards = Array.from(exposure.querySelectorAll("[data-card]")).map((e) =>
      e.getAttribute("data-card"),
    );
    expect(cards).toEqual(postureRef.card_order);
    expect(cards).toHaveLength(8);
    expect(exposure.querySelector('[data-card="captured"]')).toBeNull();

    const sections = Array.from(c.querySelectorAll("section[data-section]"));
    expect(sections.map((s) => s.getAttribute("data-section"))).toEqual(["exposure", "captured"]);
    const captured = sections[sections.length - 1] as HTMLElement;
    const inCaptured = Array.from(captured.querySelectorAll("[data-card]"));
    expect(inCaptured).toHaveLength(1);
    expect(inCaptured[0].getAttribute("data-card")).toBe("captured");
    expect(captured.getAttribute("aria-labelledby")).toBe("pqc-captured-heading");
    expect(exposure.getAttribute("aria-labelledby")).toBe("pqc-exposure-heading");
    expect(captured.classList.contains("posture-captured")).toBe(true);
  });

  it("every exposure card states its denominator (criterion 4)", async () => {
    const c = await loaded(postureRef);
    const exposure = section(c, "exposure")!;
    const denoms = Array.from(exposure.querySelectorAll(".posture-card__denominator"));
    expect(denoms).toHaveLength(8);
    for (const d of denoms) expect((d.textContent ?? "").trim()).not.toBe("");
  });

  it("card 1 shows the Unknown row at 150, PQC-safe at 0 and the allowlist note", async () => {
    const c = await loaded(postureRef);
    const buckets = cardOf(c, "buckets")!;
    const rowOf = (bucket: string) =>
      buckets.querySelector(`[data-pqc="${bucket}"]`)?.closest("tr") ?? null;
    expect(rowOf("unknown")?.querySelector("td")?.textContent).toContain("150");
    // WR-06: the link's VISIBLE text node, exactly: `toContain("0")` would pass for 10,
    // 2,300 or a digit in the visually hidden suffix. D-186 requires a measured 0.
    const visible = (bucket: string) =>
      rowOf(bucket)?.querySelector("td a")?.firstChild?.textContent ?? null;
    expect(visible("pqc_safe")).toBe("0");
    expect(visible("unknown")).toBe("150");
    expect(buckets.textContent).toContain("No access point can be PQC-safe yet");
  });

  it("card-1 counts link to the network table filtered by bucket (D-187.1)", async () => {
    const c = await loaded(postureRef);
    const hrefs = Array.from(
      cardOf(c, "buckets")!.querySelectorAll<HTMLAnchorElement>("a.posture-table__link"),
    ).map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual(PQC_BUCKETS.map((b) => `/app/sessions/1/networks?pqc=${b}&k=ref-drive-2025-09-16`));
  });

  it("heading order: one h2, two h3, nine h4", async () => {
    const c = await loaded(postureRef);
    expect(c.querySelectorAll("h2")).toHaveLength(1);
    expect(Array.from(c.querySelectorAll("h3")).map((h) => h.textContent)).toEqual([
      "Advertised exposure",
      "Captured key-exchange material",
    ]);
    expect(c.querySelectorAll("h4")).toHaveLength(9);
  });

  it("the captured section carries no percentage (PQC-05)", async () => {
    const c = await loaded(postureRef);
    const captured = section(c, "captured")!;
    expect(captured.textContent!.length).toBeGreaterThan(50);
    expect(captured.textContent).not.toContain("%");
  });
});

describe("PqcPosture -- served figures and data states", () => {
  it("renders the SERVED pct even when it disagrees with count / denominator (D-193)", async () => {
    const c = await loaded(postureServedPctDiffers);
    const row = cardOf(c, "buckets")!
      .querySelector('[data-pqc="quantum_vulnerable"]')!
      .closest("tr")!;
    const cells = row.querySelectorAll("td");
    expect(cells[1].textContent).toBe("100.0%");
    expect(row.textContent).not.toContain("22.6%");
  });

  it("pre-7.1: the notice shows and PMF / captured are in their not-parsed form (D-194)", async () => {
    const c = await loaded(posturePre71);
    expect(screen.getByTestId("pqc-not-parsed-notice").textContent).toContain(
      "beacon frames were not parsed",
    );
    for (const key of ["pmf", "captured"]) {
      const card = cardOf(c, key)!;
      const np = card.querySelector(".posture-card__not-parsed");
      expect(np?.textContent).toContain("not parsed");
      expect(np?.textContent).not.toMatch(/\b0\b/);
      expect(card.querySelector(".posture-table")).toBeNull();
      expect(card.querySelector(".posture-stat__value")).toBeNull();
    }
  });

  it("trackless: only card 8 changes, to one no-track row", async () => {
    const refDrive = await loaded(postureRef);
    const refBuckets = cardOf(refDrive, "buckets")!.innerHTML;
    cleanup();
    const c = await loaded(postureTrackless);
    const states = cardOf(c, "states")!;
    expect(states.querySelector(".posture-card__context")).not.toBeNull();
    const rows = Array.from(states.querySelectorAll("tbody th, tfoot th")).filter(
      (th) => th.textContent === "Not located: this session has no GPS track",
    );
    expect(rows).toHaveLength(1);
    expect(cardOf(c, "buckets")!.innerHTML).toBe(refBuckets);
  });

  it("truncated: the note appears exactly twice, on PMF and captured (D-202)", async () => {
    const c = await loaded(postureTruncated);
    const hits = Array.from(c.querySelectorAll("p")).filter((p) => p.textContent === TRUNCATED_NOTE);
    expect(hits).toHaveLength(2);
    expect(hits.map((p) => p.closest("[data-card]")?.getAttribute("data-card")).sort()).toEqual([
      "captured",
      "pmf",
    ]);
  });

  it("caps not read: the unread note on PMF and captured, no absolute zero claim (CR-01)", async () => {
    const c = await loaded(postureUnread);
    const hits = Array.from(c.querySelectorAll("p")).filter((p) => p.textContent === UNREAD_NOTE);
    expect(hits.map((p) => p.closest("[data-card]")?.getAttribute("data-card")).sort()).toEqual([
      "captured",
      "pmf",
    ]);
    expect(c.textContent).not.toContain("this capture holds no");
    expect(c.textContent).toContain(
      "No EAPOL-Key frames were counted in the capture files that were read.",
    );
  });

  it("0 APs: EmptyState, no cards, no method note, selector kept (Pitfall 2)", async () => {
    const c = await loaded(postureZeroAp);
    await waitFor(() => expect(screen.getByLabelText("Session")).toBeTruthy());
    expect(screen.getByText(ZERO_AP_HEADING)).toBeTruthy();
    expect(screen.getByText(ZERO_AP_BODY)).toBeTruthy();
    expect(c.querySelector("[data-card]")).toBeNull();
    expect(c.querySelector(".pqc-posture__method")).toBeNull();
    expect(c.querySelector("section[data-section]")).toBeNull();
    expect(c.querySelector(".empty-state button")).toBeNull();
    expect(screen.getByTestId("pqc-context").textContent).toBe(
      "0 access points in this session · includes 0 of your own APs",
    );
  });

  it("loading: a cards skeleton labelled Loading PQC posture, no header", async () => {
    serve({ sessions: ok(cardsThree), posture: "pending" });
    const c = renderAt("/app/sessions/1/pqc");
    expect(c.querySelector('[aria-label="Loading PQC posture"]')).not.toBeNull();
    expect(screen.queryByTestId("pqc-posture-header")).toBeNull();
    expect(screen.getByRole("link", { name: "← Back to sessions" })).toBeTruthy();
  });

  it("a non-numeric id: no skeleton, no NaN link, no request, a fixed sentence (WR-04)", async () => {
    serve({ sessions: ok(cardsThree), posture: "pending" });
    const c = renderAt("/app/sessions/abc/pqc");
    await waitFor(() => expect(screen.getByText(INVALID_ID_HEADING)).toBeTruthy());
    expect(screen.getByText(INVALID_ID_BODY)).toBeTruthy();
    expect(c.querySelector('[aria-label="Loading PQC posture"]')).toBeNull();
    const hrefs = Array.from(c.querySelectorAll("a")).map((a) => a.getAttribute("href") ?? "");
    expect(hrefs.filter((h) => h.includes("NaN"))).toEqual([]);
    expect(screen.queryByRole("link", { name: "View network table" })).toBeNull();
    expect(screen.getByRole("link", { name: "← Back to sessions" })).toBeTruthy();
    expect(screen.queryByLabelText("Session")).toBeNull();
    expect(fetchMock.mock.calls.map(([url]) => String(url)).filter((u) => u.endsWith("/pqc")))
      .toEqual([]);
  });

  it("refused 404: the server's words verbatim, no retry, back link kept, no table link", async () => {
    serve({ sessions: ok(cardsThree), posture: { status: 404, body: REFUSAL_404 } });
    const c = renderAt("/app/sessions/999999/pqc");
    await waitFor(() => expect(screen.getByText(REFUSAL_404.error)).toBeTruthy());
    expect(c.querySelector("button")).toBeNull();
    expect(screen.getByRole("link", { name: "← Back to sessions" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "View network table" })).toBeNull();
    expect(screen.queryByTestId("pqc-posture-header")).toBeNull();
    expect(c.querySelector("[data-card]")).toBeNull();
  });

  it("session list refused: the page still renders, without the selector", async () => {
    const c = await loaded(postureRef, { status: 500, body: { error: "boom", tier: 3 } });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    expect(c.querySelectorAll("[data-card]")).toHaveLength(9);
    expect(c.querySelector("select")).toBeNull();
  });
});

describe("PqcPosture -- the Session selector", () => {
  it("lists sessions in sortKey order and navigates (push) on change", async () => {
    await loaded(postureRef);
    const select = (await screen.findByLabelText("Session")) as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.value)).toEqual(["3", "2", "1"]);
    expect(select.value).toBe("1");
    fireEvent.change(select, { target: { value: "3" } });
    await waitFor(() => expect(location().textContent).toBe("/sessions/3/pqc?k=ref-drive-2025-09-16"));
    expect(location().getAttribute("data-type")).toBe("PUSH");
  });

  it("a displayed id missing from the list gets a first selected option named from the header", async () => {
    const stale = { ...postureRef, session_id: 7, name: "not-in-the-list" };
    await loaded(stale);
    const select = (await screen.findByLabelText("Session")) as HTMLSelectElement;
    expect(select.options[0].textContent).toBe("not-in-the-list");
    expect(select.options[0].value).toBe("7");
    expect(select.value).toBe("7");
    expect(select.options).toHaveLength(4);
  });

  it("the displayed id's option is named from the posture read, not the list card (CR-01)", async () => {
    const cards = cardsThree.map((c) =>
      c.session_id === 1 ? { ...c, name: "list-card-name" } : c,
    );
    await loaded(postureRef, ok(cards));
    const select = (await screen.findByLabelText("Session")) as HTMLSelectElement;
    const text = (id: string) =>
      Array.from(select.options).find((o) => o.value === id)?.textContent;
    expect(text("1")).toBe(selectorOption(postureRef));
    expect(text("1")).not.toContain("list-card-name");
    for (const card of cards.filter((c) => c.session_id !== 1)) {
      expect(text(String(card.session_id))).toBe(selectorOption(card));
    }
  });

  it("while the posture is pending, the displayed id's option is empty and the others are listed (CR-01)", async () => {
    serve({ sessions: ok(cardsThree), posture: "pending" });
    renderAt("/app/sessions/1/pqc");
    const select = (await screen.findByLabelText("Session")) as HTMLSelectElement;
    const text = (id: string) =>
      Array.from(select.options).find((o) => o.value === id)?.textContent;
    expect(text("1")).toBe("");
    expect(select.value).toBe("1");
    expect(text("3")).toBe(selectorOption(cardsThree[1]));
    expect(text("2")).toBe(selectorOption(cardsThree[2]));
  });
});

describe("PqcPosture -- cross-view (D-290, D-294, D-296, R-11-2, R-11-17)", () => {
  const posture7 = { ...postureRef, session_id: 7 };
  const cards79: SessionCard[] = [
    { ...cardHappy, session_id: 7, name: "ref-drive", local_start: "2025-09-16T19:42:00" },
    { ...cardHappy, session_id: 9, name: "fictional-run", local_start: "2025-09-20T09:00:00" },
  ];

  async function at(path: string, posture: Reply = ok(posture7)) {
    serve({ sessions: ok(cards79), posture });
    const c = renderAt(path);
    await waitFor(() => expect(screen.getByTestId("pqc-posture-header")).toBeTruthy());
    await screen.findByLabelText("Session");
    return c;
  }
  const toolbarLinks = (c: HTMLElement) =>
    Array.from(c.querySelectorAll<HTMLAnchorElement>(".pqc-posture__toolbar a"));
  const allHrefs = (c: HTMLElement) =>
    Array.from(c.querySelectorAll("a")).map((a) => a.getAttribute("href") ?? "");
  const backState = () => {
    fireEvent.click(screen.getByRole("link", { name: "← Back to sessions" }));
    expect(location().textContent).toBe("/sessions");
    return JSON.parse(location().getAttribute("data-state")!);
  };

  it("toolbar: Back, View network table, View route map, then the Session select", async () => {
    const c = await at("/app/sessions/7/pqc");
    const links = toolbarLinks(c);
    expect(links.map((a) => a.textContent)).toEqual([
      "← Back to sessions",
      "View network table",
      "View route map",
    ]);
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      "/app/sessions",
      "/app/sessions/7/networks?k=ref-drive-2025-09-16",
      "/app/sessions/7/map?k=ref-drive-2025-09-16",
    ]);
    expect(links[2]!.className).toBe("btn btn--secondary");
    const kids = Array.from(c.querySelector(".pqc-posture__toolbar")!.children);
    expect(kids.indexOf(links[2]!)).toBe(2);
    expect(kids[3]!.querySelector("select")).not.toBeNull();
  });

  it("hide_self=true: both sibling links carry it and the select keeps it", async () => {
    const c = await at("/app/sessions/7/pqc?hide_self=true");
    const hrefs = toolbarLinks(c).map((a) => a.getAttribute("href"));
    expect(hrefs.slice(1)).toEqual([
      "/app/sessions/7/networks?hide_self=true&k=ref-drive-2025-09-16",
      "/app/sessions/7/map?hide_self=true&k=ref-drive-2025-09-16",
    ]);
    fireEvent.change(screen.getByLabelText("Session"), { target: { value: "9" } });
    await waitFor(() => expect(location().textContent).toBe("/sessions/9/pqc?hide_self=true&k=ref-drive-2025-09-16"));
  });

  it("without hide_self the select navigates to the bare posture URL", async () => {
    await at("/app/sessions/7/pqc");
    fireEvent.change(screen.getByLabelText("Session"), { target: { value: "9" } });
    await waitFor(() => expect(location().textContent).toBe("/sessions/9/pqc?k=ref-drive-2025-09-16"));
  });

  it("D-403: the URL's k wins and rides the links; the heading titles itself with the key (D-416)", async () => {
    const c = await at("/app/sessions/7/pqc?k=other-key");
    expect(toolbarLinks(c).map((a) => a.getAttribute("href")).slice(1)).toEqual([
      "/app/sessions/7/networks?k=other-key",
      "/app/sessions/7/map?k=other-key",
    ]);
    expect(c.querySelector("h2")?.getAttribute("title")).toBe("session_key: other-key");
  });

  it("Pitfall 2: card-1 bucket links never carry hide_self", async () => {
    const c = await at("/app/sessions/7/pqc?hide_self=true");
    const hrefs = Array.from(
      cardOf(c, "buckets")!.querySelectorAll<HTMLAnchorElement>("a.posture-table__link"),
    ).map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual(PQC_BUCKETS.map((b) => `/app/sessions/7/networks?pqc=${b}&k=ref-drive-2025-09-16`));
  });

  it("R-11-17: the posture request is identical with and without hide_self", async () => {
    const pqcUrls = () =>
      fetchMock.mock.calls.map(([url]) => String(url)).filter((u) => u.endsWith("/pqc"));
    await at("/app/sessions/7/pqc");
    const plain = pqcUrls();
    cleanup();
    fetchMock.mockReset();
    await at("/app/sessions/7/pqc?hide_self=true");
    expect(pqcUrls()).toEqual(plain);
    expect(plain).toHaveLength(1);
  });

  it("Back passes { fromSession: 7 } in router state", async () => {
    await at("/app/sessions/7/pqc");
    expect(backState()).toEqual({ fromSession: 7 });
  });

  it("404: no sibling link, no Back state, no NaN", async () => {
    serve({ sessions: ok(cards79), posture: { status: 404, body: REFUSAL_404 } });
    const c = renderAt("/app/sessions/999999/pqc?hide_self=true");
    await waitFor(() => expect(screen.getByText(REFUSAL_404.error)).toBeTruthy());
    expect(toolbarLinks(c)).toHaveLength(1);
    expect(allHrefs(c).some((h) => h.includes("NaN"))).toBe(false);
    expect(backState()).toBeNull();
  });

  it("abc: no sibling link, no Back state, no NaN", async () => {
    serve({ sessions: ok(cards79), posture: "pending" });
    const c = renderAt("/app/sessions/abc/pqc?hide_self=true");
    await waitFor(() => expect(screen.getByText(INVALID_ID_HEADING)).toBeTruthy());
    expect(toolbarLinks(c)).toHaveLength(1);
    expect(allHrefs(c).some((h) => h.includes("NaN"))).toBe(false);
    expect(backState()).toBeNull();
  });

  for (const junk of ["1.5", "-1"]) {
    it(`T-11-17: /sessions/${junk}/pqc with a loaded posture renders no sibling link and no Back state`, async () => {
      const c = await at(`/app/sessions/${junk}/pqc?hide_self=true`);
      expect(screen.queryByRole("link", { name: "View network table" })).toBeNull();
      expect(screen.queryByRole("link", { name: "View route map" })).toBeNull();
      expect(toolbarLinks(c)).toHaveLength(1);
      for (const bad of ["1.5", "-1", "NaN"]) {
        expect(allHrefs(c).filter((h) => h.includes(bad))).toEqual([]);
      }
      expect(backState()).toBeNull();
    });
  }
});

describe("one palette (D-198)", () => {
  it("BUCKET_TONE agrees with PqcChip's PQC_TONE for every bucket", () => {
    expect(PQC_BUCKETS.length).toBe(5);
    for (const b of PQC_BUCKETS) expect(BUCKET_TONE[b]).toBe(PQC_TONE[b]);
  });
});

describe("PqcLanding (D-184, R-07.4-1)", () => {
  it("shows a skeleton while sessions load", () => {
    serve({ sessions: "pending" });
    const c = renderAt("/app/pqc");
    expect(c.querySelector('[aria-label="Loading sessions"]')).not.toBeNull();
  });

  it("a refused list shows Refusal with a retry that refetches", async () => {
    serve({ sessions: { status: 500, body: { error: "database is locked", tier: 3 } } });
    renderAt("/app/pqc");
    await waitFor(() => expect(screen.getByText("database is locked")).toBeTruthy());
    const before = fetchMock.mock.calls.length;
    fireEvent.click(screen.getByRole("button"));
    await waitFor(() => expect(fetchMock.mock.calls.length).toBe(before + 1));
  });

  it("no sessions: the EmptyState, whose action goes to sessions", async () => {
    serve({ sessions: ok([]) });
    renderAt("/app/pqc");
    await waitFor(() => expect(screen.getByText(NO_SESSIONS_HEADING)).toBeTruthy());
    expect(screen.getByText(NO_SESSIONS_BODY)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Go to sessions" }));
    await waitFor(() => expect(location().textContent).toBe("/sessions"));
  });

  it("lands on the sortKey-newest session with replace", async () => {
    serve({ sessions: ok(cardsThree), posture: "pending" });
    renderAt("/app/pqc");
    await waitFor(() => expect(location().textContent).toBe("/sessions/3/pqc?k=ref-drive-2025-09-16"));
    expect(location().getAttribute("data-type")).toBe("REPLACE");
  });
});

/** The page stylesheet with every comment removed, so a token named in a comment cannot count. */
const css = pageCss.replace(/\/\*[\s\S]*?\*\//g, "");

/** Every `selector { body }` rule in the stripped stylesheet (inner rules of @media too). */
const rules = Array.from(css.matchAll(/([^{}]+)\{([^{}]*)\}/g)).map((m) => ({
  selector: m[1].trim(),
  body: m[2],
}));

/** The body of the `@media (min-width: 1024px)` block, by brace counting. */
function mediaBlock(query: RegExp): string {
  const start = css.search(query);
  expect(start, `missing @media block ${query}`).toBeGreaterThanOrEqual(0);
  const open = css.indexOf("{", start);
  let depth = 0;
  for (let i = open; i < css.length; i++) {
    if (css[i] === "{") depth++;
    if (css[i] === "}") depth--;
    if (depth === 0) return css.slice(open + 1, i);
  }
  throw new Error("unbalanced @media block");
}

const FORBIDDEN_IN_CAPTURED = [
  "--color-danger",
  "--color-warning",
  "--color-success",
  "--color-neutral",
  "--color-data-blue",
  "--color-accent",
];

describe("PqcPosture.css -- layout and colour census (D-188, D-198)", () => {
  it("is not empty (jsdom cannot see paint)", () => {
    expect(pageCss.length).toBeGreaterThan(100);
    expect(rules.length).toBeGreaterThan(0);
  });

  it("rule 1: no --color-data-blue; and no --color-success at all", () => {
    expect(rules.length).toBeGreaterThan(0);
    expect((css.match(/--color-data-blue/g) ?? []).length).toBe(0);
    expect((css.match(/--color-success/g) ?? []).length).toBe(0);
  });

  it("rule 3: every .posture-captured rule uses ink, surface and border tokens only", () => {
    const captured = rules.filter((r) => r.selector.includes(".posture-captured"));
    expect(captured.length).toBeGreaterThan(0);
    for (const r of captured) {
      for (const token of FORBIDDEN_IN_CAPTURED) {
        expect(r.body, `${r.selector} uses ${token}`).not.toContain(token);
      }
    }
  });

  it("every px literal outside an @media prelude is 1px", () => {
    const noPreludes = css.replace(/@media[^{]*\{/g, "{");
    const px = noPreludes.match(/\d+(\.\d+)?px/g) ?? [];
    expect(px.filter((v) => v !== "1px")).toEqual([]);
  });

  it("uses tokens only: no hex colour literal, and every var() names a real token", () => {
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    const used = Array.from(css.matchAll(/var\((--[a-z0-9-]+)\)/g)).map((m) => m[1]);
    expect(used.length).toBeGreaterThan(0);
    for (const token of used) expect(tokensCss, token).toContain(`${token}:`);
  });

  it("D-750: toolbar link buttons are bare at rest and underline on hover and focus", () => {
    const rest = rules.filter((r) => r.selector === ".pqc-posture__toolbar a.btn");
    expect(rest).toHaveLength(1);
    expect(rest[0].body).toContain("text-decoration: none");
    const hover = rules.filter((r) => r.selector.includes(".pqc-posture__toolbar a.btn:hover"));
    expect(hover).toHaveLength(1);
    expect(hover[0].selector).toContain(".pqc-posture__toolbar a.btn:focus-visible");
    expect(hover[0].body).toContain("text-decoration: underline");
  });

  it("the captured section is set apart by --space-2xl (72px with the gap)", () => {
    const hit = rules.filter((r) => r.selector === ".pqc-posture__section--captured");
    expect(hit).toHaveLength(1);
    expect(hit[0].body).toMatch(/margin-top:\s*var\(--space-2xl\)/);
  });

  it("at 1024px the grid has two tracks and cards 1 and 8 span both", () => {
    const block = mediaBlock(/@media\s*\(min-width:\s*1024px\)/);
    const inner = Array.from(block.matchAll(/([^{}]+)\{([^{}]*)\}/g)).map((m) => ({
      selector: m[1].trim(),
      body: m[2],
    }));
    const grid = inner.filter((r) => r.selector === ".pqc-posture__grid");
    expect(grid).toHaveLength(1);
    expect(grid[0].body).toMatch(/grid-template-columns:\s*repeat\(2, minmax\(0, 1fr\)\)/);
    const span = inner.filter((r) => /grid-column:\s*1 \/ -1/.test(r.body));
    expect(span).toHaveLength(1);
    expect(span[0].selector).toContain('[data-card="buckets"]');
    expect(span[0].selector).toContain('[data-card="states"]');
  });
});
