/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const API = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],

  // `base` is ROOT-ABSOLUTE and carries the SPA prefix (D-18). It is not "./" and it
  // is not the default "/".
  //
  // Measured (vite 8.3.1), all three forms, against the real `mount_spa`:
  //   "./"     -> `src="./assets/index-<hash>.js"`. A browser at the deep link
  //               /app/sessions/3/map resolves that against /app/sessions/3/ and asks
  //               for /app/sessions/3/assets/index-<hash>.js -> 404, blank page.
  //   "/"      -> `src="/assets/index-<hash>.js"`. The SPA is mounted under /app and
  //               the API owns the root, so that URL answers an honest JSON 404 --
  //               MEASURED in plan 05-12 against this repo's own dist. Every page under
  //               /app served its HTML and then failed to load a single byte of script.
  //   "/app/"  -> `src="/app/assets/index-<hash>.js"`, which the deep-link branch of
  //               `backend/app.py::mount_spa` serves from disk. This one.
  //
  // `base` and the server's SPA_PREFIX are therefore the SAME contract as the router's
  // basename, in a third place. Changing one without the other two produces a page that
  // loads and then does nothing.
  base: "/app/",

  // D-751: Vite 8 minifies CSS with lightningcss. With no CSS target it lowers every
  // `light-dark()` to `--lightningcss-light` / `--lightningcss-dark` var() fallbacks, which
  // resolve each theme token once on :root, so a pane's `color-scheme: light` can no longer
  // flip them and the map paints rendered dark in the dark theme (measured over CDP on the
  // built bundle; the dev server does not minify, so dev and production differed). Targeting
  // browsers with native `light-dark()` (Chrome and Edge 123, Firefox 120, Safari 17.5) keeps
  // the function in the built CSS. The browser floor rises, accepted for a local single-user
  // tool. tests/test_theme_tokens.py pins this target and scans a built dist for the rewrite.
  build: {
    outDir: "dist",
    cssTarget: ["chrome123", "edge123", "firefox120", "safari17.5"],
  },

  server: {
    port: 5173,
    // Without strictPort, Vite silently moves to 5174 when 5173 is taken and the whole
    // proxy story drifts away from what is written here.
    strictPort: true,

    // D-04: the dev loop reaches the API through this proxy, and therefore NO CORS
    // middleware is added to FastAPI anywhere. Production is same-origin by construction
    // (D-01: one uvicorn process serves both the bundle and the API on one port), so a
    // permissive Access-Control-Allow-Origin would exist solely to serve the dev loop
    // while shipping in the built artifact. The proxy keeps that trade off the table.
    proxy: {
      "/ingest": { target: API, changeOrigin: false },
      "/networks": { target: API, changeOrigin: false },
      "/summary": { target: API, changeOrigin: false },
      // Proxying /sessions is unambiguous only because the SPA lives under /app (D-18).
      // The SPA's own routes are /app/sessions/:id/..., which is NOT proxied, so this
      // entry can forward every /sessions request to the API without swallowing a
      // client-side route. D-02 pins the API's /sessions paths at the root; D-18 moved
      // the SPA out of the way rather than moving the API.
      "/sessions": { target: API, changeOrigin: false },
      // /query and /saved-queries (Phase 10.1) are unambiguous for the same reason as
      // /sessions: the SPA lives under /app (D-18) and no API path starts with /app.
      "/query": { target: API, changeOrigin: false },
      "/saved-queries": { target: API, changeOrigin: false },
      // /reports (Phase 10.2) is unambiguous for the same reason: the SPA's report routes
      // live under /app/reports (D-18) and no API path starts with /app.
      "/reports": { target: API, changeOrigin: false },
      // /compare (Phase 18) is unambiguous for the same reason: the SPA's compare routes
      // will live under /app (D-18) and no API path starts with /app.
      "/compare": { target: API, changeOrigin: false },
    },
  },

  test: {
    // Vitest stubs CSS imports to an EMPTY STRING by default, which is invisible until
    // something actually reads one: `CollectorBadge.test.tsx` imports its stylesheet
    // with `?raw` to assert that the two collector variants differ on a NON-COLOUR
    // property, and with the default that import arrived as `""` and every assertion
    // in it would have been vacuous. Measured: `css.length` was 0 with this flag off
    // and 1785 with it on. The test carries its own named guard for the empty case
    // too, but the flag is what makes the check examine anything at all.
    css: true,
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    globals: true,
  },
});
