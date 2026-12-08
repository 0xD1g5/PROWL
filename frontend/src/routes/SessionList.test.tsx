/**
 * `SessionList` — the five states of SESS-01 through SESS-05 composed into one page.
 *
 * **WHAT THIS FILE DOES NOT COVER, said plainly.** The query layer is MOCKED here, so
 * nothing below exercises a fetch, a cache, or an invalidation. In particular it does
 * NOT close SESS-04's "the new card appears in place" clause — `api/queries.test.ts`
 * (plan 05-10) closes that with a behavioural spy on `invalidateQueries`, and a person
 * seeing the card is H-7 in `05-UAT.md`. A reader looking for invalidation coverage
 * should look there and not here.
 *
 * **ON THE ORDERING TEST.** D-12 is a CONTRACT, not an implementation detail, so the
 * assertion compares an ORDERED ARRAY of rendered card names. An unordered
 * `toContain` per name would pass against every permutation, and a permutation is the
 * defect. The fixture set is additionally built so its INGEST order differs from its
 * `local_start` order — and that divergence is itself asserted, so the ordering test
 * cannot quietly become a test of the array it was handed.
 *
 * **ON THE FALLBACK CARD'S POSITION.** `cardNoMeta` has a null `local_start` and is
 * placed by `ingested_utc`. It must land at index 1 of four. Asserting only "it is
 * present" would pass against the sunk-to-the-bottom behaviour D-12 forbids, so the
 * assertion is by INDEX.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import type { UseQueryResult } from "@tanstack/react-query";

import { ApiError } from "../api/client.ts";
import type { SessionCard as SessionCardData, Summary } from "../api/types.ts";
import { cardHappy, cardNoMeta, summaryEmpty, summaryRef, utcMicros } from "../test/fixtures.ts";
import listCss from "./SessionList.css?raw";

/* ------------------------------------------------------------------ mocks */

const useSessionsMock = vi.fn();
const useSummaryMock = vi.fn();

/**
 * The whole query module is replaced, which also covers `UploadControl`'s own
 * `useUploadSession` — it resolves to this same module id, so the control renders its
 * idle arm without a `QueryClientProvider` and without an XHR.
 */
vi.mock("../api/queries.ts", () => ({
  useSessions: () => useSessionsMock(),
  useSummary: () => useSummaryMock(),
  useUploadSession: () => ({
    mutate: vi.fn(),
    reset: vi.fn(),
    cancel: vi.fn(),
    phase: "idle" as const,
    sent: { loaded: 0, total: 0 },
    error: null,
  }),
}));

// Imported AFTER the mock factory is registered; vitest hoists `vi.mock`, but keeping
// the import here makes the dependency order visible to a reader.
const { SessionList } = await import("./SessionList.tsx");

type Q<T> = UseQueryResult<T>;

function sessionsState(partial: Partial<Q<SessionCardData[]>>): Q<SessionCardData[]> {
  return {
    isPending: false,
    isError: false,
    isFetching: false,
    data: undefined,
    error: null,
    refetch: vi.fn(),
    ...partial,
  } as unknown as Q<SessionCardData[]>;
}

function summaryState(partial: Partial<Q<Summary>>): Q<Summary> {
  return {
    isPending: false,
    isError: false,
    isFetching: false,
    data: undefined,
    error: null,
    refetch: vi.fn(),
    ...partial,
  } as unknown as Q<Summary>;
}

function renderList() {
  // `SessionCard` renders react-router `Link`s and throws outside a router (05-09).
  // The basename matches the real mount (D-18) so the hrefs under test are the ones
  // the browser will really see.
  return render(
    <MemoryRouter basename="/app" initialEntries={["/app/sessions"]}>
      <SessionList />
    </MemoryRouter>,
  );
}

function renderedNames(container: HTMLElement): string[] {
  return Array.from(container.querySelectorAll(".session-card__name")).map(
    (node) => node.textContent ?? "",
  );
}

/* --------------------------------------------------- the ordering fixtures */

/**
 * Newest by `local_start` (2026-10-05) but the FIRST of the four to be ingested. If
 * the list were ordered by ingest time this card would still be first, which is why
 * the set below also contains `cardMidLocal`.
 */
const cardNewestLocal: SessionCardData = {
  ...cardHappy,
  session_id: 11,
  session_key: "evening-loop",
  name: "Evening loop",
  local_start: "2026-10-05T09:00:00",
  ingested_utc: utcMicros("2026-09-28T10:00:00", "000000"),
};

/**
 * The LAST of the four to be ingested and the third-newest by `local_start`. This is
 * the card that makes the two orders disagree in a way no single-card set could.
 */
const cardMidLocal: SessionCardData = {
  ...cardHappy,
  session_id: 12,
  session_key: "ridge-run",
  name: "Ridge run",
  local_start: "2026-09-20T08:00:00",
  ingested_utc: utcMicros("2026-09-29T09:00:00", "000000"),
};

/** As the API hands them over: neither order, so the sort has real work to do. */
const UNSORTED: SessionCardData[] = [cardHappy, cardMidLocal, cardNoMeta, cardNewestLocal];

/**
 * D-12's answer. `cardNoMeta` (null `local_start`, ingested 2026-09-28T15:10Z) sits at
 * index 1 — between two cards placed by their own local clocks — and NOT at the end.
 */
const EXPECTED_ORDER = ["Evening loop", "no-meta-folder", "Ridge run", "ref-drive"];

/* ------------------------------------------------------------------- tests */

describe("SessionList — the fixture set's two orders disagree", () => {
  it("is ordered differently by ingest time than by local start", () => {
    // `ingested_utc` is typed nullable on the wire; every card in this set carries
    // one, and the throw makes that a checked fact rather than a coalesced 0 that
    // would quietly reorder the comparison set.
    const ingestedAt = (card: SessionCardData): number => {
      if (card.ingested_utc === null) throw new Error(`${card.name} has no ingested_utc`);
      return Date.parse(card.ingested_utc);
    };

    const byIngest = [...UNSORTED]
      .sort((a, b) => ingestedAt(b) - ingestedAt(a))
      .map((card) => card.name);

    expect(byIngest).toEqual(["Ridge run", "no-meta-folder", "ref-drive", "Evening loop"]);
    // The guard that keeps the ordering test below from being a tautology: if the two
    // orders agreed, that test would pass against a component that did not sort at all.
    expect(byIngest).not.toEqual(EXPECTED_ORDER);
  });
});

describe("SessionList — loading", () => {
  it("renders three skeleton cards and no session cards", () => {
    useSessionsMock.mockReturnValue(sessionsState({ isPending: true, isFetching: true }));
    useSummaryMock.mockReturnValue(summaryState({ isPending: true, isFetching: true }));

    const { container } = renderList();

    expect(screen.getByTestId("skeleton")).toBeTruthy();
    expect(container.querySelectorAll(".skeleton__block")).toHaveLength(3);
    expect(renderedNames(container)).toEqual([]);
  });
});

describe("SessionList — error (D-17)", () => {
  /** A real `_error_body` payload shape: `{error, tier, operand}`. */
  const refusal = {
    error:
      "session_key 'ref-drive 2025' contains a space; session keys are used as directory names and must match [A-Za-z0-9._-]+",
    tier: 2,
    operand: "SESSION_KEY",
  };

  it("renders the server's own sentence through ErrorPanel, verbatim", () => {
    useSessionsMock.mockReturnValue(
      sessionsState({
        isError: true,
        error: new ApiError(400, refusal, JSON.stringify(refusal)),
      }),
    );
    useSummaryMock.mockReturnValue(summaryState({ data: summaryRef }));

    renderList();

    expect(screen.getByTestId("error-panel")).toBeTruthy();
    // Strict equality, not `toContain`: a truncation that kept the first clause would
    // satisfy containment while discarding the part naming the allowed characters.
    expect(screen.getByTestId("error-panel-message").textContent).toBe(refusal.error);
    expect(screen.getByTestId("error-panel-heading").textContent).toContain("400");
    expect(screen.getByTestId("error-panel-operand").textContent).toBe(
      "operand: SESSION_KEY",
    );
    // A failed GET is the one case where retrying can succeed (UI-SPEC § 7).
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("renders no skeletons and no cards while the list is refused", () => {
    useSessionsMock.mockReturnValue(
      sessionsState({
        isError: true,
        error: new ApiError(400, refusal, JSON.stringify(refusal)),
      }),
    );
    useSummaryMock.mockReturnValue(summaryState({ data: summaryRef }));

    const { container } = renderList();

    expect(container.querySelectorAll('[data-testid="skeleton"]')).toHaveLength(0);
    expect(renderedNames(container)).toEqual([]);
  });
});

describe("SessionList — empty database (D-08)", () => {
  it("keeps the metric row on screen, with real zeros, beside the empty-state panel", () => {
    useSessionsMock.mockReturnValue(sessionsState({ data: [] }));
    useSummaryMock.mockReturnValue(summaryState({ data: summaryEmpty }));

    const { container } = renderList();

    // The row is NOT hidden. This is the assertion D-08 exists for: an implementation
    // that swapped the row out for the panel would still render the panel.
    expect(screen.getByTestId("summary-row")).toBeTruthy();
    expect(screen.getByTestId("empty-state")).toBeTruthy();

    // Real zeros — counts over an empty set, not invented values.
    expect(screen.getByTestId("metric-sessions").textContent).toBe("0");
    expect(screen.getByTestId("metric-aps").textContent).toBe("0");
    expect(screen.getByTestId("metric-clients").textContent).toBe("0");

    // The panel points at the upload control, which is on the page above it.
    expect(screen.getByTestId("upload-control")).toBeTruthy();
    expect(renderedNames(container)).toEqual([]);
  });

  /**
   * THE THREE STRINGS, PINNED AT THE CALL SITE (plan 06-05).
   *
   * `EmptyState` was generalised to take `{heading, body, action}` so the network table
   * could reuse it, which moved these three strings out of the component and into
   * `SessionList.tsx`. They used to be pinned in `components/SummaryRow.test.tsx`
   * against the component's own literals; that form cannot survive the widening, and
   * would not have been the right guard afterwards either -- it asserted what the
   * component hard-codes, not what this route asks for. Here they are read off the real
   * rendered route, so a call site that passed different copy reddens.
   *
   * Exact strings, not `toContain` on a fragment: a truncation that kept the first
   * clause would satisfy containment while dropping the part that names the `.gpsjson`
   * track, which is the commonest first-run failure the sentence exists to prevent.
   */
  it("passes the UI-SPEC section 8 copy into the generalised EmptyState verbatim", () => {
    useSessionsMock.mockReturnValue(sessionsState({ data: [] }));
    useSummaryMock.mockReturnValue(summaryState({ data: summaryEmpty }));

    renderList();

    const panel = screen.getByTestId("empty-state");
    expect(
      screen.getByRole("heading", { name: "No sessions yet" }),
    ).toBeTruthy();
    expect(panel.querySelector(".empty-state__heading")?.textContent).toBe(
      "No sessions yet",
    );
    expect(panel.querySelector(".empty-state__body")?.textContent).toBe(
      "PROWL reads a session folder: the airodump-ng increments plus the gpspipe " +
        ".gpsjson track from the same drive. Pick that folder to ingest your first " +
        "session.",
    );
    // Two buttons on the page read `Upload session` once the panel restates
    // `UploadControl`'s affordance, so the panel's own is scoped to the panel.
    expect(
      panel.querySelector("button.btn.btn--primary")?.textContent,
    ).toBe("Upload session");
  });
});

describe("SessionList — populated (D-12)", () => {
  it("renders the cards newest-first by local_start, in that exact order", () => {
    useSessionsMock.mockReturnValue(sessionsState({ data: UNSORTED }));
    useSummaryMock.mockReturnValue(summaryState({ data: summaryRef }));

    const { container } = renderList();

    expect(renderedNames(container)).toEqual(EXPECTED_ORDER);
  });

  it("places the null-local_start card at its ingested_utc position, not last", () => {
    useSessionsMock.mockReturnValue(sessionsState({ data: UNSORTED }));
    useSummaryMock.mockReturnValue(summaryState({ data: summaryRef }));

    const { container } = renderList();
    const names = renderedNames(container);

    expect(names.indexOf("no-meta-folder")).toBe(1);
    expect(names.indexOf("no-meta-folder")).not.toBe(names.length - 1);
  });

  it("gives the newest card no marker the others lack (UI-SPEC: a list of equals)", () => {
    useSessionsMock.mockReturnValue(sessionsState({ data: UNSORTED }));
    useSummaryMock.mockReturnValue(summaryState({ data: summaryRef }));

    const { container } = renderList();
    const classes = Array.from(container.querySelectorAll("article")).map(
      (node) => node.getAttribute("class") ?? "",
    );

    expect(classes).toHaveLength(4);
    expect(new Set(classes).size).toBe(1);
  });
});

describe("SessionList — refetching (UI-SPEC Loading States)", () => {
  it("keeps the stale cards and renders no skeletons", () => {
    useSessionsMock.mockReturnValue(
      sessionsState({ data: UNSORTED, isFetching: true, isPending: false }),
    );
    useSummaryMock.mockReturnValue(summaryState({ data: summaryRef, isFetching: true }));

    const { container } = renderList();

    // The whole point: the operator's sessions do not vanish mid-upload.
    expect(container.querySelectorAll('[data-testid="skeleton"]')).toHaveLength(0);
    expect(container.querySelectorAll(".skeleton__block")).toHaveLength(0);
    expect(renderedNames(container)).toEqual(EXPECTED_ORDER);

    const cards = screen.getByTestId("session-cards");
    expect(cards.className).toContain("session-list__cards--stale");
  });
});

/**
 * The stale class is read as CSS TEXT. jsdom does not apply an imported stylesheet, so
 * `getComputedStyle` would report nothing either way; `cssBlock` fails BY NAME on an
 * absent selector, and the length floor catches vitest's empty-string CSS stub (which
 * `test.css: true` in vite.config.ts is what disables).
 */
function cssBlock(selector: string): string {
  expect(listCss.length, "SessionList.css imported as an empty string").toBeGreaterThan(
    100,
  );
  const start = listCss.indexOf(`${selector} {`);
  expect(start, `${selector} is not declared in SessionList.css`).toBeGreaterThan(-1);
  return listCss.slice(start, listCss.indexOf("}", start));
}

describe("SessionList.css", () => {
  it("dims the stale list to 0.6 rather than removing it", () => {
    expect(cssBlock(".session-list__cards--stale")).toMatch(/opacity:\s*0\.6/);
  });
});

describe("SessionList — one bad local_start does not blank the list (WR-03)", () => {
  /**
   * A non-null `local_start` the `localDateTime` pattern cannot parse.
   *
   * `localDateTime` throws on it, deliberately. Before WR-03 that throw was uncaught:
   * `SessionCard` called it unguarded, every card renders in one tree, and there is no
   * error boundary in `main.tsx` or `App.tsx` -- so this ONE row unmounted the whole
   * list and the operator saw a blank page. `format/sortKey.ts` already falls through
   * gracefully on the same input.
   */
  const cardBadLocalStart: SessionCardData = {
    ...cardHappy,
    session_id: 21,
    session_key: "malformed-local-start",
    name: "Malformed start",
    local_start: "not-a-timestamp",
  };

  it("renders every OTHER card, and does not blank the page", () => {
    useSessionsMock.mockReturnValue(
      sessionsState({ data: [cardHappy, cardBadLocalStart, cardNoMeta] }),
    );
    useSummaryMock.mockReturnValue(summaryState({ data: summaryRef }));

    const { container } = renderList();

    // THE ASSERTION WR-03 NAMES: the list survives. Before the fix this was zero.
    expect(renderedNames(container)).toHaveLength(3);
    expect(renderedNames(container)).toContain(cardHappy.name);
    expect(renderedNames(container)).toContain(cardNoMeta.name);
  });

  it("says the value is UNREADABLE, which is not the same fact as ABSENT", () => {
    useSessionsMock.mockReturnValue(
      sessionsState({ data: [cardBadLocalStart, cardNoMeta] }),
    );
    useSummaryMock.mockReturnValue(summaryState({ data: summaryRef }));

    const { container } = renderList();

    const cards = Array.from(container.querySelectorAll(".session-card"));
    const bad = cards.find((c) =>
      (c.querySelector(".session-card__name")?.textContent ?? "").includes(
        "Malformed start",
      ),
    );
    expect(bad).toBeDefined();

    // The raw bytes are shown rather than a plausible wrong time, and the reason is
    // distinct from the null card's `no .meta in this session folder`.
    const titles = Array.from(bad!.querySelectorAll("[title]")).map((n) =>
      n.getAttribute("title"),
    );
    expect(titles).toContain("unreadable local_start: not-a-timestamp");
    expect(titles).not.toContain("no .meta in this session folder");

    // ...and no formatted time was invented for it.
    expect(bad!.querySelector(".session-card__when")).toBeNull();
  });
});

/* ------------------------------------------ Back-to-sessions arrival (D-296) */

/** Sessions 1..4, so "card 3" is one of several and the wrong card is observable. */
const FOUR: SessionCardData[] = [1, 2, 3, 4].map((n) => ({
  ...cardHappy,
  session_id: n,
  session_key: `drive-${n}`,
  name: `Drive ${n}`,
  local_start: `2026-10-0${n}T09:00:00`,
}));

function LocationProbe() {
  const location = useLocation();
  return (
    <span data-testid="url-state">{location.state === null ? "null" : JSON.stringify(location.state)}</span>
  );
}

function arrivalTree(state: unknown) {
  return (
    <MemoryRouter
      basename="/app"
      initialEntries={[state === undefined ? "/app/sessions" : { pathname: "/app/sessions", state }]}
    >
      <Routes>
        <Route
          path="/sessions"
          element={
            <>
              <SessionList />
              <LocationProbe />
            </>
          }
        />
      </Routes>
    </MemoryRouter>
  );
}

function headingOf(container: HTMLElement, id: number): HTMLElement {
  const h = container.querySelector<HTMLElement>(
    `[data-testid="session-card-${id}"] h3.session-card__name`,
  );
  if (h === null) throw new Error(`no heading for card ${id}`);
  return h;
}

/**
 * jsdom has no `scrollIntoView` (Pitfall 7). It is stubbed per test here and removed in
 * afterEach -- never globally -- so the "undefined does not throw" row sees jsdom's default.
 */
function stubScroll() {
  const scroll = vi.fn();
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
    configurable: true,
    writable: true,
    value: scroll,
  });
  return scroll;
}

describe("SessionList — Back to sessions arrival (D-296)", () => {
  afterEach(() => {
    delete (HTMLElement.prototype as { scrollIntoView?: unknown }).scrollIntoView;
    vi.restoreAllMocks();
  });

  function populated() {
    useSessionsMock.mockReturnValue(sessionsState({ data: FOUR, isSuccess: true }));
    useSummaryMock.mockReturnValue(summaryState({ data: summaryRef }));
  }

  it("focuses card 3's heading and scrolls it to the centre once", () => {
    populated();
    const scroll = stubScroll();
    const focus = vi.spyOn(HTMLElement.prototype, "focus");
    const { container } = render(arrivalTree({ fromSession: 3 }));
    const h = headingOf(container, 3);
    expect(document.activeElement).toBe(h);
    expect(scroll).toHaveBeenCalledTimes(1);
    expect(scroll).toHaveBeenCalledWith({ block: "center" });
    expect(scroll.mock.contexts[0]).toBe(h);
    expect(focus).toHaveBeenCalledWith({ preventScroll: true });
  });

  it("consumes the router state after arrival (reload and Forward do not re-fire)", () => {
    populated();
    stubScroll();
    render(arrivalTree({ fromSession: 3 }));
    expect(screen.getByTestId("url-state").textContent).toBe("null");
  });

  it("waits for the sessions to load, then focuses once", async () => {
    useSessionsMock.mockReturnValue(sessionsState({ isPending: true }));
    useSummaryMock.mockReturnValue(summaryState({ data: summaryRef }));
    const scroll = stubScroll();
    const { container, rerender } = render(arrivalTree({ fromSession: 3 }));
    expect(document.activeElement).toBe(document.body);
    expect(scroll).not.toHaveBeenCalled();
    // Still pending: the state must survive until the cards exist.
    expect(screen.getByTestId("url-state").textContent).toBe('{"fromSession":3}');
    populated();
    rerender(arrivalTree({ fromSession: 3 }));
    await waitFor(() => expect(document.activeElement).toBe(headingOf(container, 3)));
    rerender(arrivalTree({ fromSession: 3 }));
    expect(scroll).toHaveBeenCalledTimes(1);
  });

  for (const bad of ["3", 3.5, -1, 0]) {
    it(`ignores a crafted fromSession ${JSON.stringify(bad)} (T-11-18)`, () => {
      populated();
      const scroll = stubScroll();
      render(arrivalTree({ fromSession: bad }));
      expect(document.activeElement).toBe(document.body);
      expect(scroll).not.toHaveBeenCalled();
    });
  }

  for (const bad of ["3", 3.5, -1, 0, null]) {
    it(`WR-02: consumes a present but invalid fromSession ${JSON.stringify(bad)} once settled`, () => {
      populated();
      const scroll = stubScroll();
      render(arrivalTree({ fromSession: bad }));
      expect(document.activeElement).toBe(document.body);
      expect(scroll).not.toHaveBeenCalled();
      expect(screen.getByTestId("url-state").textContent).toBe("null");
    });
  }

  it("WR-02: a failed sessions query consumes the state; a later success does not focus", () => {
    useSessionsMock.mockReturnValue(
      sessionsState({
        isError: true,
        error: new ApiError(503, {
          refused: "the server is unavailable",
          tier: 1,
          operand: "SESSIONS",
        } as never, "{}"),
      }),
    );
    useSummaryMock.mockReturnValue(summaryState({ data: summaryRef }));
    const scroll = stubScroll();
    const { rerender } = render(arrivalTree({ fromSession: 3 }));
    expect(screen.getByTestId("error-panel")).toBeTruthy();
    // Settled (in error): the entry no longer carries the state, so a reload cannot re-fire.
    expect(screen.getByTestId("url-state").textContent).toBe("null");
    expect(scroll).not.toHaveBeenCalled();
    // The retry lands: the operator experiences this as a fresh load, so nothing is focused.
    populated();
    rerender(arrivalTree({ fromSession: 3 }));
    expect(document.activeElement).toBe(document.body);
    expect(scroll).not.toHaveBeenCalled();
  });

  it("WR-02: other router state without fromSession is left alone", () => {
    populated();
    render(arrivalTree({ unrelated: 1 }));
    expect(screen.getByTestId("url-state").textContent).toBe('{"unrelated":1}');
  });

  it("focuses nothing for an unknown session but still consumes the state", () => {
    populated();
    const scroll = stubScroll();
    render(arrivalTree({ fromSession: 99 }));
    expect(document.activeElement).toBe(document.body);
    expect(scroll).not.toHaveBeenCalled();
    expect(screen.getByTestId("url-state").textContent).toBe("null");
  });

  it("focuses nothing on a direct load with no state", () => {
    populated();
    const scroll = stubScroll();
    render(arrivalTree(undefined));
    expect(document.activeElement).toBe(document.body);
    expect(scroll).not.toHaveBeenCalled();
  });

  it("does not throw when scrollIntoView is missing (jsdom default)", () => {
    populated();
    expect(typeof (HTMLElement.prototype as { scrollIntoView?: unknown }).scrollIntoView).toBe(
      "undefined",
    );
    const { container } = render(arrivalTree({ fromSession: 2 }));
    expect(document.activeElement).toBe(headingOf(container, 2));
  });
});
