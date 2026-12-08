/**
 * `AppShell` — UI-SPEC § 1. The header bar, the nav, and the centred main column.
 *
 * **Four things the UI-SPEC lists as out of scope are deliberately absent**: the
 * left-hand navigation rail, the bottom bar, the account menu and the preferences
 * screen. Nothing in this phase — or in the single-user, single-machine product the
 * BUILD-SPEC describes — needs any of them: there is no account to manage and no
 * second machine to configure. They are named by description rather than by their
 * usual element and class names, because the scan that enforces their absence greps
 * this file for those names and a comment asserting the rule must not be what trips
 * the check enforcing it (the measured failure mode recorded in 05-08 and 05-09).
 *
 * **Four nav entries: `Sessions`, `PQC posture`, `Query` and `Reports`** (D-185, A-07.4-1, D-265,
 * A-10.1-1, D-288, A-10.2-1; `Query` is active on `/query` only, `Reports` on `/reports` and `/reports/*` only, and neither matches another entry). The network table
 * and the route map are not top-level destinations -- both are reached from a session
 * card and both are about ONE session. The posture page is per-session too, but it is
 * also a destination of its own (`/pqc` lands on the newest session, D-184).
 *
 * **Exactly one entry is active on every route.** `/sessions/3/pqc` sits under BOTH
 * `/sessions/*` and the posture page, so prefix matching alone would light both. The
 * rule: `PQC posture` is active on `/pqc` and `/sessions/:id/pqc`; `Sessions` is active
 * on the rest of `/sessions/*` and on the comparison routes `/compare` and `/compare/map`
 * (N-06, D-771: a comparison is a view over sessions, and the S7, S8 and S9 artboards draw
 * Sessions as the active entry there; without this branch no entry was active on them).
 * Both entries are plain router `Link`s with the class and
 * `aria-current` computed here from `useMatch`, because the router's active-aware nav
 * link derives `aria-current` from its own match and falls back to `"page"` when the
 * prop is undefined -- it cannot say "not active" under a matching prefix (Pitfall 12).
 * On a plain `Link`, an undefined `aria-current` renders no attribute at all.
 *
 * **`PQC posture` follows the session in context** (D-295): on `/sessions/:id/*` with a
 * digits-only id it targets `/sessions/:id/pqc`; anywhere else, and on a junk id such as
 * `/sessions/abc/...`, it targets the `/pqc` landing. Only `to` moves; it stays a `Link`.
 *
 * **The map routes fill the viewport** (D-217, A-08-2; `/compare/map` since 19-20). On `/sessions/:id/map` and `/compare/map` only, the
 * shell and main take the `--fill` modifiers so the map owns the screen below the header.
 * There is no `calc(100vh - header)`: the header height is not tokenised and changes at
 * the 640px breakpoint, so a flex column sized to the dynamic viewport is used instead.
 *
 * The header wordmark is the inline brand SVG (Phase 15, D-01), not text and not a link.
 */

import type { ReactNode } from "react";
import { Link, useMatch, useSearchParams } from "react-router-dom";
import { sessionViewHref } from "../format/crossView.ts";
import { NAV_LABEL } from "../format/posture.ts";
import { QUERY_NAV_LABEL } from "../format/query.ts";
import { REPORTS_NAV_LABEL } from "../format/report.ts";
import { useTheme } from "../hooks/useTheme.ts";
import { ThemeControl } from "./ThemeControl.tsx";
import { Wordmark } from "./Wordmark.tsx";
import "./AppShell.css";

export interface AppShellProps {
  children: ReactNode;
}

const LINK = "app-header__link";
const LINK_ACTIVE = "app-header__link app-header__link--active";

export function AppShell({ children }: AppShellProps) {
  // Every hook unconditionally, at the top (rules of hooks).
  const onPqcLanding = useMatch("/pqc") !== null;
  const onSessionPqc = useMatch("/sessions/:id/pqc") !== null;
  // The comparison map is a map route too (19-20): without the fill modifiers its stage
  // collapsed to --map-min-h (200px at 1440x900) inside the centred column.
  const onSessionMap = useMatch("/sessions/:id/map") !== null;
  const onCompareMap = useMatch("/compare/map") !== null;
  const onMap = onSessionMap || onCompareMap;
  const onSessionsTree = useMatch("/sessions/*") !== null;
  // N-06 / D-771: `/compare/*` matches `/compare` and `/compare/map`, and never a posture route.
  const onCompare = useMatch("/compare/*") !== null;
  const onQuery = useMatch("/query") !== null;
  const onReports = useMatch("/reports/*") !== null;
  const [theme, changeTheme] = useTheme();
  const onPosture = onPqcLanding || onSessionPqc;
  const onSessions = (onSessionsTree && !onPosture) || onCompare;
  // D-295: the digits-only gate keeps a junk `:id` out of the href (T-11-19).
  const sid = useMatch("/sessions/:id/*")?.params.id;
  // D-403: the link carries the current URL's `k`; hide-self rides nowhere here, as before.
  const [searchParams] = useSearchParams();
  const sessionKey = searchParams.get("k");
  const pqcTo =
    sid !== undefined && /^\d+$/.test(sid)
      ? sessionViewHref(Number(sid), "pqc", { hideSelf: false, key: sessionKey })
      : "/pqc";

  return (
    <div className={onMap ? "app-shell app-shell--fill" : "app-shell"}>
      <header className="app-header" data-testid="app-header">
        <div className="app-header__inner">
          <span className="app-header__wordmark"><Wordmark /></span>
          <nav className="app-header__nav" aria-label="Primary">
            {/*
             * Router-relative. The `/app` prefix comes from the router's basename
             * (D-18, main.tsx); writing it here as well would render
             * `/app/app/sessions`, which is measured and recorded in SessionCard.tsx.
             */}
            <Link
              to="/sessions"
              className={onSessions ? LINK_ACTIVE : LINK}
              aria-current={onSessions ? "page" : undefined}
            >
              Sessions
            </Link>
            <Link
              to={pqcTo}
              className={onPosture ? LINK_ACTIVE : LINK}
              aria-current={onPosture ? "page" : undefined}
            >
              {NAV_LABEL}
            </Link>
            <Link
              to="/query"
              className={onQuery ? LINK_ACTIVE : LINK}
              aria-current={onQuery ? "page" : undefined}
            >
              {QUERY_NAV_LABEL}
            </Link>
            <Link
              to="/reports"
              className={onReports ? LINK_ACTIVE : LINK}
              aria-current={onReports ? "page" : undefined}
            >
              {REPORTS_NAV_LABEL}
            </Link>
          </nav>
          <span className="app-header__theme">
            <ThemeControl value={theme} onChange={changeTheme} />
          </span>
        </div>
      </header>
      <main className={onMap ? "app-main app-main--fill" : "app-main"} data-testid="app-main">
        {children}
      </main>
    </div>
  );
}
