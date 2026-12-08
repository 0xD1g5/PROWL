/**
 * The route table, all inside `AppShell`: thirteen routes -- the session list, the network
 * table, the route map, the PQC posture page and its landing, the query
 * builder (Phase 10.1, D-265), the four report routes (Phase 10.2, D-288), and the
 * null-BSSID pseudo-AP page (Phase 13, D-341) -- the two Phase 19 compare pages (`/compare`, `/compare/map`) -- plus the
 * catch-all redirect (A-07.4-5).
 *
 * **Every path here is written WITHOUT the `/app` prefix, and that is not an
 * omission.** The prefix is the router's `basename` (`main.tsx`), which React Router
 * prepends to every path it matches and every link it renders. Writing `/app` again
 * here would match `/app/app/...`. The measurement is recorded in `main.tsx` and in
 * `SessionCard.tsx`.
 *
 * The catch-all redirects to `/sessions` rather than rendering a not-found pane, and
 * the scope of that redirect is worth being precise about: it applies ONLY inside the
 * `/app` basename. A path outside it never reaches this router at all — the server
 * answers `/typo` with an honest JSON 404 (D-18, V-20's third arm), which is exactly
 * what a root-level SPA catch-all would have destroyed by answering `200 text/html`.
 */

import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell.tsx";
import { SessionLinkGate } from "./components/SessionLinkGate.tsx";
import { LOADING_MAP } from "./format/map.ts";
import { CompareTable } from "./routes/CompareTable.tsx";
import { NetworkTable } from "./routes/NetworkTable.tsx";
import { PlaceholderDetail } from "./routes/PlaceholderDetail.tsx";
import { PqcLanding, PqcPosture } from "./routes/PqcPosture.tsx";
import { QueryBuilder } from "./routes/QueryBuilder.tsx";
import { ReportEditor } from "./routes/ReportEditor.tsx";
import { ReportRun } from "./routes/ReportRun.tsx";
import { Reports } from "./routes/Reports.tsx";
import { SessionList } from "./routes/SessionList.tsx";

/**
 * React.lazy needs a default export and every route module here uses named exports, so
 * the named one is adapted. The chunk is local (offline-safe) and keeps Leaflet out of
 * the session-list load (Pitfall 10, R-08-12).
 */
const RouteMap = lazy(() =>
  import("./routes/RouteMap.tsx").then((m) => ({ default: m.RouteMap })),
);

/** Phase 19: keeps Leaflet out of the session-list load, as RouteMap does. */
const CompareMap = lazy(() =>
  import("./routes/CompareMap.tsx").then((m) => ({ default: m.CompareMap })),
);

/**
 * The prefix the SPA is mounted under, server-side and client-side.
 *
 * `main.tsx` writes the literal `basename="/app"` rather than reading this constant,
 * because the string is a cross-language contract with `backend/app.py`'s
 * `SPA_PREFIX` and is grep-checked on both sides. This constant exists for the guard
 * below, and `App.test.tsx` asserts the two agree.
 */
export const SPA_BASENAME = "/app";

/**
 * Where to send a browser that is sitting OUTSIDE the basename, or `null` if it is
 * already inside.
 *
 * This exists because the server answers `/` with `index.html` (D-03/D-18,
 * `backend/app.py::_register_spa`) while the router only matches paths under `/app`.
 * React Router renders NOTHING when the location is outside its basename — not a
 * redirect, not an error, a blank page — so without this the app's own front door
 * would be white. UI-SPEC § 1 says `/app` and `/` both lead to the session list; this
 * is the half of that sentence the route table cannot express.
 */
export function outsideBasenameRedirect(pathname: string): string | null {
  if (pathname === SPA_BASENAME || pathname.startsWith(`${SPA_BASENAME}/`)) {
    return null;
  }
  return `${SPA_BASENAME}/sessions`;
}

export function App() {
  return (
    <AppShell>
      <Routes>
        <Route path="/sessions" element={<SessionList />} />

        {/*
         * D-16: real routes, not disabled buttons and not 404s. A route that was not yet
         * built NAMED the phase that builds it. Phase 8 replaced the last placeholder, so
         * no route names a future phase any more.
         *
         * Phase 6 replaced ONE element here. The path did not change and no route was
         * added: `SessionCard` has linked to it since Phase 5.
         */}
        {/* Phase 17 (SESS-10, D-403): the gate resolves (id, k) before the view mounts; no route added. */}
        <Route
          path="/sessions/:id/networks"
          element={
            <SessionLinkGate view="networks">
              <NetworkTable />
            </SessionLinkGate>
          }
        />
        <Route
          path="/sessions/:id/map"
          element={
            <SessionLinkGate view="map">
              <Suspense
                fallback={
                  <p className="route-map__loading" role="status">
                    {LOADING_MAP}
                  </p>
                }
              >
                <RouteMap />
              </Suspense>
            </SessionLinkGate>
          }
        />

        {/*
         * Phase 07.4. D-183: the posture page is its own per-session route, not a pane
         * inside the network table. D-184: `/pqc` resolves to the newest session's
         * posture by redirecting to the canonical URL. Both sit before the catch-all.
         */}
        <Route path="/pqc" element={<PqcLanding />} />
        <Route
          path="/sessions/:id/pqc"
          element={
            <SessionLinkGate view="pqc">
              <PqcPosture />
            </SessionLinkGate>
          }
        />

        {/* Phase 10.1 (D-265): the query builder, a top-level view of its own. */}
        <Route path="/query" element={<QueryBuilder />} />

        {/* Phase 10.2 (D-288): reports. `/reports/new` is declared before `/reports/:id`
            so "new" is never read as an id; all sit before the catch-all. */}
        <Route path="/reports" element={<Reports />} />
        <Route path="/reports/new" element={<ReportEditor mode="create" />} />
        <Route path="/reports/:id/edit" element={<ReportEditor mode="edit" />} />
        <Route path="/reports/:id" element={<ReportRun />} />

        {/* Phase 19 (D-456, D-458): the comparison pages. Router-relative, no
            SessionLinkGate (the keys are in the URL), no header nav item. */}
        <Route path="/compare" element={<CompareTable />} />
        <Route
          path="/compare/map"
          element={
            <Suspense
              fallback={
                <p className="route-map__loading" role="status">
                  {LOADING_MAP}
                </p>
              }
            >
              <CompareMap />
            </Suspense>
          }
        />

        {/* Phase 13 (D-341, D-352): the null-BSSID pseudo-AP page the session-card note
            links to. Not lazy: small, and it imports no Leaflet. */}
        <Route path="/networks/:bssid" element={<PlaceholderDetail />} />

        {/* `/app` itself and anything unmatched under it. `replace`, so the operator's
            Back button does not bounce them off the page they just arrived at. */}
        <Route path="*" element={<Navigate to="/sessions" replace />} />
      </Routes>
    </AppShell>
  );
}
