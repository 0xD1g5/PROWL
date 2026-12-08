/**
 * `CompareRefusal` (D-457, D-483): the stale-key and unknown-key refusals of the comparison
 * pages. Phase 17 deleted-page panel markup; no error chrome, never `role="alert"`.
 *
 * - 422 with `refusal.deleted`: names the drive (label through `CaptureText`, the key in
 *   `<code>` when the label is empty) and its local deletion date. The remaining drives are
 *   URL keys that are still live in `useSessions()`, in (start_utc, session_key) order; with
 *   two or more an explicit link compares them, otherwise only the session list is offered.
 *   A deleted or unknown key is never re-sent.
 * - 404 on `scope.sessions[i]`: the drive is named by ordinal only. The backend never echoes
 *   the URL text and neither does this component (T-19-41).
 * - any other 422: the server sentence verbatim through `Refusal`.
 */

import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";

import { useSessions } from "../api/queries.ts";
import { ApiError } from "../api/client.ts";
import {
  CANNOT_SHOW_HEADING,
  DELETED_HEADING,
  DELETED_INCLUDES_MIDDLE,
  DELETED_INCLUDES_PREFIX,
  DELETED_INCLUDES_SUFFIX,
  FEWER_THAN_TWO,
  NOT_FOUND_HEADING,
  SESSION_LIST,
  USE_DEFAULT_RADIUS,
  compareRemaining,
  notFoundBody,
  ordinal,
  refusalPlainSentence,
  stillHere,
} from "../format/compare.ts";
import { compareUrl } from "../format/crossView.ts";
import { utcIsoToLocalDisplay } from "../format/queryTime.ts";
import { CaptureText } from "./CaptureText.tsx";
import { ErrorPanel } from "./ErrorPanel.tsx";
import { Refusal } from "./Refusal.tsx";
import "./Button.css";
import "./SessionLinkGate.css";

export interface CompareRefusalProps {
  error: unknown;
  urlKeys: string[];
  view: "table" | "map";
  carry: {
    randomized: "exclude" | "include" | "only";
    hideSelf: boolean;
    radiusM?: string | null;
  };
}

const OPERAND = /^scope\.sessions\[(\d+)\]$/;

function Heading({ children }: { children: string }) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    ref.current?.focus();
  }, []);
  return (
    <h1 ref={ref} tabIndex={-1} className="session-link__heading">
      {children}
    </h1>
  );
}

function SessionListLink() {
  return (
    <Link className="btn btn--secondary" to="/sessions">
      {SESSION_LIST}
    </Link>
  );
}

function safeDate(utc: string): string {
  try {
    return utcIsoToLocalDisplay(utc);
  } catch {
    return utc;
  }
}

export function CompareRefusal({ error, urlKeys, view, carry }: CompareRefusalProps) {
  const sessions = useSessions();
  if (!(error instanceof ApiError)) return <Refusal error={error} />;

  const deleted = error.status === 422 ? (error.refusal?.deleted ?? null) : null;
  if (deleted !== null) {
    const live = new Map((sessions.data ?? []).map((c) => [c.session_key, c] as const));
    // WR-06: the named key is excluded explicitly. `["sessions"]` is purged only by deletes made
    // in this tab, so after a delete elsewhere the cached list can still hold the deleted drive.
    const remaining = [...new Set(urlKeys)]
      .filter((k) => live.has(k) && k !== deleted.session_key)
      .sort((a, b) => {
        const ca = live.get(a)!;
        const cb = live.get(b)!;
        const sa = ca.start_utc ?? "￿";
        const sb = cb.start_utc ?? "￿";
        return sa < sb ? -1 : sa > sb ? 1 : a < b ? -1 : a > b ? 1 : 0;
      });
    // WR-06: and the action waits for a background refetch of the list to land.
    const listSettled = sessions.data !== undefined && !sessions.isFetching;
    return (
      <div className="session-link__panel" data-testid="compare-deleted">
        <Heading>{DELETED_HEADING}</Heading>
        <p className="session-link__body">
          {DELETED_INCLUDES_PREFIX}
          {deleted.label === "" ? (
            <code className="session-link__key">
              <CaptureText text={deleted.session_key} />
            </code>
          ) : (
            <CaptureText text={deleted.label} />
          )}
          {DELETED_INCLUDES_MIDDLE}
          {safeDate(deleted.deleted_utc)}
          {DELETED_INCLUDES_SUFFIX}
        </p>
        {!listSettled ? null : remaining.length >= 2 ? (
          <p className="session-link__body">{stillHere(remaining.length)}</p>
        ) : (
          <p className="session-link__body">{FEWER_THAN_TWO}</p>
        )}
        <div className="session-link__actions">
          {listSettled && remaining.length >= 2 ? (
            <Link className="btn btn--secondary" to={compareUrl(view, remaining, carry)}>
              {compareRemaining(remaining.length)}
            </Link>
          ) : null}
          <SessionListLink />
        </div>
      </div>
    );
  }

  const match = error.status === 404 ? OPERAND.exec(error.refusal?.operand ?? "") : null;
  if (match !== null) {
    return (
      <div className="session-link__panel" data-testid="compare-not-found">
        <Heading>{NOT_FOUND_HEADING}</Heading>
        <p className="session-link__body">{notFoundBody(ordinal(Number(match[1])))}</p>
        <div className="session-link__actions">
          <SessionListLink />
        </div>
      </div>
    );
  }

  // m11 (D-781): the server's sentence stays verbatim; the internal tier and operand fields
  // are dropped from this panel's copy (a fresh object, `error` is never mutated) and a plain
  // sentence names the setting in user words. The API contract is unchanged.
  return (
    <div className="session-link__panel" data-testid="compare-cannot-show">
      <Heading>{CANNOT_SHOW_HEADING}</Heading>
      {error.refusal === null ? (
        <Refusal error={error} />
      ) : (
        <ErrorPanel status={error.status} refusal={{ error: error.refusal.error }} />
      )}
      {error.refusal === null ? null : (
        <p className="session-link__body">{refusalPlainSentence(error.refusal.operand)}</p>
      )}
      <div className="session-link__actions">
        {error.status === 422 && error.refusal?.operand === "radius_m" ? (
          <Link
            className="btn btn--secondary"
            to={compareUrl(view, urlKeys, { ...carry, radiusM: null })}
          >
            {USE_DEFAULT_RADIUS}
          </Link>
        ) : null}
        <SessionListLink />
      </div>
    </div>
  );
}
