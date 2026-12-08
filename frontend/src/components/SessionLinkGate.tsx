/**
 * The stale-link gate around the three session routes (SESS-10, D-403, D-404, D-405).
 *
 * `GET /sessions/{id}/link` says which drive an `(id, k)` link means BEFORE the view
 * mounts. The view is never rendered from a resolution fetched before this mount
 * (`isFetchedAfterMount`), so an id another tab or a terminal ingest has since reused
 * cannot show the wrong drive from a cached "live" answer (T-17-102).
 *
 * The state switch is exhaustive over `SessionLinkState`; a future state cannot fall
 * through to rendering the child. `deleted` and `mismatch` never name the session that
 * now holds the id.
 *
 * The `live` arm hands the resolved identity to the per-id reads (CR-01), so the view's
 * cache entries are scoped to the drive the gate verified, and remounts the view if a
 * background re-resolution changes the holder.
 *
 * A legacy k-less link is upgraded in place by a replace navigation before the view
 * mounts, so a view's own URL write can never change the gate key and remount it
 * (WR-01); the view still mounts only from a fresh k-pinned resolution (CR-01).
 */

import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { useSessionLink } from "../api/queries.ts";
import { SessionIdentityContext } from "../api/sessionIdentity.ts";
import { escapeCapture } from "../format/captureText.ts";
import { sessionUrl, type SessionView } from "../format/crossView.ts";
import { utcIsoToLocalDisplay } from "../format/queryTime.ts";
import {
  BACK_TO_SESSIONS,
  DELETED_ON_MIDDLE,
  DELETED_ON_PREFIX,
  DELETED_ON_SUFFIX,
  INTERSTITIAL_HEADING,
  LINK_UNKNOWN_BODY,
  LINK_UNKNOWN_HEADING,
  NOW_IS_PREFIX,
  NOW_IS_SUFFIX,
  OPEN_IT,
  RESTORE_HINT,
  SESSION_DELETED,
  SESSION_LIST,
  openSession,
  reingested,
  restoreCommand,
} from "../format/session.ts";
import { CaptureText } from "./CaptureText.tsx";
import { Refusal } from "./Refusal.tsx";
import "./SessionLinkGate.css";

const LOADING_DELAY_MS = 300;
const LOADING_LINE = "Checking this link…";

/** The panel heading takes focus on mount. */
function PanelHeading({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    ref.current?.focus();
  }, []);
  return (
    <h2 ref={ref} tabIndex={-1} className="session-link__heading">
      {children}
    </h2>
  );
}

function BackToSessions() {
  return (
    <Link className="btn btn--secondary" to="/sessions">
      {BACK_TO_SESSIONS}
    </Link>
  );
}

/** Router state is crafted input (T-17-83): accept only a string. */
function readReingested(state: unknown): string | null {
  if (typeof state !== "object" || state === null) return null;
  const value = (state as { reingested?: unknown }).reingested;
  return typeof value === "string" && value !== "" ? value : null;
}

/** Shows the one-time re-ingested note above the view, then consumes the router state. */
function LiveView({ children }: { children: ReactNode }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [stamp] = useState(() => readReingested(location.state));
  useEffect(() => {
    if (location.state !== null && location.state !== undefined) {
      navigate(location.pathname + location.search, { replace: true, state: null });
    }
    // Once, after first render (Pitfall 3).
  }, []);
  return (
    <>
      {stamp === null ? null : (
        <p className="session-link__note" role="status">
          {reingested(utcIsoToLocalDisplay(stamp))}
        </p>
      )}
      {children}
    </>
  );
}

export function SessionLinkGate({ view, children }: { view: SessionView; children: ReactNode }) {
  const { id: rawId } = useParams();
  const [search] = useSearchParams();
  const k = search.get("k");
  const location = useLocation();
  const validId = rawId !== undefined && /^\d+$/.test(rawId);
  const id = validId ? Number(rawId) : Number.NaN;
  const link = useSessionLink(id, k);

  const resolving = link.isPending || !link.isFetchedAfterMount;
  const [showLoading, setShowLoading] = useState(false);
  useEffect(() => {
    if (!resolving) {
      setShowLoading(false);
      return;
    }
    const t = setTimeout(() => setShowLoading(true), LOADING_DELAY_MS);
    return () => clearTimeout(t);
  }, [resolving]);

  // A non-numeric id is the view's own WR-04 handling.
  if (!validId) return <>{children}</>;

  if (link.isError) {
    return <Refusal error={link.error} onRetry={() => void link.refetch()} />;
  }
  if (resolving || link.data === undefined) {
    return showLoading ? (
      <p className="session-link__loading" role="status">
        {LOADING_LINE}
      </p>
    ) : null;
  }

  const data = link.data;
  switch (data.state) {
    case "live": {
      const identityKey = data.session?.session_key ?? null;
      if (k === null && identityKey !== null) {
        const rest = new URLSearchParams(search);
        rest.delete("k");
        return <Navigate replace to={sessionUrl(id, view, rest, identityKey)} state={location.state} />;
      }
      return (
        <SessionIdentityContext.Provider
          value={identityKey === null ? null : { id, sessionKey: identityKey }}
        >
          <LiveView key={identityKey ?? ""}>{children}</LiveView>
        </SessionIdentityContext.Provider>
      );
    }
    case "missing":
      return <>{children}</>;
    case "moved": {
      if (data.session === null) return null;
      const rest = new URLSearchParams(search);
      rest.delete("k");
      return (
        <Navigate
          replace
          to={sessionUrl(data.session.session_id, view, rest, k)}
          state={{ reingested: data.session.ingested_utc }}
        />
      );
    }
    case "deleted": {
      const t = data.tombstone;
      if (t === null) return null;
      return (
        <div className="session-link__panel" data-testid="session-deleted">
          <PanelHeading>{SESSION_DELETED}</PanelHeading>
          <p className="session-link__body">
            {t.label === "" ? (
              <code className="session-link__key">
                <CaptureText text={t.session_key} />
              </code>
            ) : (
              <>
                {DELETED_ON_PREFIX}
                <CaptureText text={t.label} />
                {DELETED_ON_MIDDLE}
              </>
            )}
            {t.label === "" ? " was deleted on " : ""}
            {utcIsoToLocalDisplay(t.deleted_utc)}
            {DELETED_ON_SUFFIX}
          </p>
          <p className="session-link__body">
            {RESTORE_HINT} <code>{restoreCommand(data.db)}</code>
          </p>
          <div className="session-link__actions">
            <BackToSessions />
          </div>
        </div>
      );
    }
    case "interstitial": {
      const s = data.session;
      if (s === null) return null;
      const rest = new URLSearchParams(search);
      rest.delete("k");
      return (
        <div className="session-link__panel" data-testid="session-interstitial">
          <PanelHeading>{INTERSTITIAL_HEADING}</PanelHeading>
          <p className="session-link__body">
            {NOW_IS_PREFIX(s.session_id)}
            <CaptureText text={s.display_name} />
            {NOW_IS_SUFFIX}
          </p>
          <div className="session-link__actions">
            <Link
              replace
              className="btn btn--primary"
              to={sessionUrl(s.session_id, view, rest, s.session_key)}
              aria-label={openSession(s.session_id, escapeCapture(s.display_name))}
            >
              {OPEN_IT}
            </Link>
            <Link className="btn btn--secondary" to="/sessions">
              {SESSION_LIST}
            </Link>
          </div>
        </div>
      );
    }
    case "mismatch":
      return (
        <div className="session-link__panel" data-testid="session-link-unknown">
          <PanelHeading>{LINK_UNKNOWN_HEADING}</PanelHeading>
          <p className="session-link__body">{LINK_UNKNOWN_BODY}</p>
          <div className="session-link__actions">
            <BackToSessions />
          </div>
        </div>
      );
    default: {
      const unreachable: never = data.state;
      return unreachable;
    }
  }
}
