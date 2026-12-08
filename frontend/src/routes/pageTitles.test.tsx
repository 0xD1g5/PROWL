/**
 * W5 / W6 (D-781, D-792): every non-compare route renders exactly one h1 (visually hidden, the
 * view label) and sets document.title from `format/titles.ts`. The compare routes keep their
 * own titles (`compare.ts`) and are not covered here.
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactElement } from "react";

import { pageTitle, VIEW_LABEL } from "../format/titles.ts";
import { NetworkTable } from "./NetworkTable.tsx";
import { PlaceholderDetail } from "./PlaceholderDetail.tsx";
import { PqcPosture } from "./PqcPosture.tsx";
import { QueryBuilder } from "./QueryBuilder.tsx";
import { ReportEditor } from "./ReportEditor.tsx";
import { ReportRun } from "./ReportRun.tsx";
import { Reports } from "./Reports.tsx";
import { RouteMap } from "./RouteMap.tsx";
import { SessionList } from "./SessionList.tsx";

const fetchMock = vi.fn();
globalThis.fetch = fetchMock as unknown as typeof fetch;

afterEach(() => {
  cleanup();
  fetchMock.mockReset();
  document.title = "";
});

const json = (body: unknown) =>
  Promise.resolve(
    new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } }),
  );

/** Reports list, sessions list, limits and one report detail answer; everything else stays in flight. */
function serve() {
  fetchMock.mockImplementation((input: RequestInfo | URL) => {
    const path = String(input).split("?")[0].replace(/^\/api/, "");
    if (path === "/reports" || path === "/sessions") return json([]);
    if (path === "/reports/limits") return json({ max_sections: 20, max_text_chars: 2000, max_name_chars: 80 });
    if (path === "/reports/3") {
      return json({
        id: 3,
        name: "Audit",
        definition: JSON.stringify({ v: 1, default_scope: { kind: "sessions", sessions: [] }, sections: [] }),
        created_utc: "2026-10-01T00:00:00Z",
        updated_utc: "2026-10-02T00:00:00Z",
        valid: true,
        refusal: null,
      });
    }
    return new Promise<Response>(() => {});
  });
}

function renderAt(path: string, pattern: string, element: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path={pattern} element={element} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

type View = keyof typeof VIEW_LABEL;

const CASES: [View, string, string, ReactElement][] = [
  ["sessions", "/sessions", "/sessions", <SessionList />],
  ["networks", "/sessions/1/networks", "/sessions/:id/networks", <NetworkTable />],
  ["map", "/sessions/1/map", "/sessions/:id/map", <RouteMap />],
  ["pqc", "/sessions/1/pqc", "/sessions/:id/pqc", <PqcPosture />],
  ["query", "/query", "/query", <QueryBuilder />],
  ["reports", "/reports", "/reports", <Reports />],
  ["reportRun", "/reports/3", "/reports/:id", <ReportRun />],
  ["reportEditor", "/reports/new", "/reports/new", <ReportEditor mode="create" />],
  ["placeholder", "/networks/00:00:00:00:00:00", "/networks/:bssid", <PlaceholderDetail />],
];

describe("per-route h1 and document.title", () => {
  for (const [view, path, pattern, element] of CASES) {
    it(`${view}: one h1 named for the view, and the view title`, async () => {
      serve();
      renderAt(path, pattern, element);
      const h1 = await screen.findAllByRole("heading", { level: 1 });
      expect(h1).toHaveLength(1);
      expect(h1[0].textContent).toBe(VIEW_LABEL[view]);
      expect(h1[0].classList.contains("visually-hidden")).toBe(true);
      await waitFor(() => expect(document.title).toBe(pageTitle(view)));
    });
  }
});
