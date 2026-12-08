/**
 * Bundle entry point: the provider stack and the router mount.
 *
 * Order matters and is not arbitrary. `QueryClientProvider` is outermost because
 * `UploadControl` and `SessionList` both read the cache through hooks; `BrowserRouter`
 * is inside it because `SessionCard`'s action links and the nav are router-aware.
 */

import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router-dom";

import { App, outsideBasenameRedirect } from "./App.tsx";
import { applyTheme, readTheme } from "./hooks/useTheme.ts";
import "./styles/fonts.css";
import "./styles/tokens.css";
import "./styles/tokens-dark.css";
import "./styles/global.css";

const container = document.getElementById("root");
if (!container) {
  // index.html always ships <div id="root">, so this cannot fire from the real page.
  // It stays as a named failure rather than a `!` assertion so that a hand-edited or
  // partially-served index.html says what is wrong instead of throwing on `null`.
  throw new Error("index.html is missing its #root element");
}

/**
 * The server answers `/` with `index.html` too, and a router with a basename renders
 * NOTHING when the location sits outside it — a blank white page, with no error in
 * the console. This rewrites the address before React mounts, so `/` lands on the
 * session list exactly as UI-SPEC § 1 says it should. `replaceState`, not `assign`:
 * the bundle is already downloaded and a second request for the same document would
 * be a visible reload of a page that is about to render anyway.
 */
const redirect = outsideBasenameRedirect(window.location.pathname);
if (redirect !== null) {
  window.history.replaceState(null, "", redirect + window.location.search);
}

/** G1-14: an explicit theme override is set before the first React paint. */
applyTheme(readTheme());

const queryClient = new QueryClient();

createRoot(container).render(
  <QueryClientProvider client={queryClient}>
    {/*
     * D-18 — THE CONTRACT LINE IS THE ONE DIRECTLY BELOW. The router's base path
     * must agree with the server's SPA mount (`backend/app.py::SPA_PREFIX`,
     * catch-all `/app/{full_path:path}`), and
     * V-20 asserts that agreement from the server side. Changing this string breaks
     * V-20 and every deep link.
     *
     * WHY THE PREFIX EXISTS. The original SPA route strings were byte-identical to
     * the API routes registered at `backend/app.py:957` and `:959`, so a browser
     * navigating to `/sessions/3/map` received GeoJSON and the SPA route was
     * unreachable. Registration order cannot resolve it, because D-02 requires the
     * API routes to win. `HashRouter` was considered and rejected; so was
     * `Accept`-header negotiation on the two colliding routes — negotiation makes
     * two routes behave differently by header, invisibly to the route table, and a
     * future `fetch` sending `Accept: text/html` would silently receive HTML.
     *
     * Moving the SPA under `/app` also buys an honest 404: an unknown API path such
     * as `/typo` is no longer swallowed into a `200 text/html` SPA response.
     */}
    <BrowserRouter basename="/app">
      <App />
    </BrowserRouter>
  </QueryClientProvider>,
);
