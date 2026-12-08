/**
 * `PqcPosture` -- one session's post-quantum posture page (Phase 07.4, PQC-04 / PQC-05;
 * 07.4-UI-SPEC § Page structure, § Every State, § Interaction Contract, § Accessibility).
 *
 * **D-183: this is the canonical per-session page, at `/sessions/:id/pqc`.** It does not
 * live inside the network table; it links to it (the toolbar) and into it (card 1's
 * counts open the table filtered to that bucket, D-187.1).
 *
 * **D-188: the captured card is STRUCTURALLY apart.** Advertised exposure (eight cards,
 * what the access points said about themselves) and captured key-exchange material (what
 * the capture file holds, counted frame by frame) answer different questions. They are
 * two named `<section>`s with their own `h3`, the captured one last, and the captured card
 * is never placed inside the exposure grid -- so no layout can make a frame count read as
 * an exposure share.
 *
 * **D-193: the page renders only server figures.** Every count and percentage comes from
 * `GET /sessions/{id}/pqc` through `format/posture.ts`'s builders; nothing here sums,
 * divides or re-sorts. **D-195: the card order is the server's `card_order`**, never a
 * function of the data, and the header names the session, its date and its AP count so
 * two sessions of the same route can be compared card by card.
 *
 * **D-194 / Pitfall 2: every state is drawn honestly.** While the posture read is in flight
 * the header is not drawn (inventing a name is worse than waiting). A 404 / 422 refusal is
 * the server's sentence verbatim with NO retry (the identical request fails again), the
 * network table's refused arm. A session holding 0 APs shows its header and one empty
 * state and no cards, because eight cards of zeros would be a posture of nothing.
 *
 * **D-199: no redaction control.** The page carries no probe, client or identifier data;
 * it renders aggregates only, so there is nothing for a probe-disclosure switch to hide.
 *
 * **R-07.4-1: the selector is a native `<select>`** whose options are the session list in
 * the session list's own order (`sortKey` descending, over a COPY of the cached array).
 * It renders only when the list loaded -- the page never depends on the list. The
 * displayed session's option is named from the posture read, never from the list (CR-01).
 *
 * Links are router-relative; the `/app` prefix is the router's basename (D-18).
 */

import { useEffect } from "react";
import type { ChangeEvent } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client.ts";
import { usePqcPosture, useSessions } from "../api/queries.ts";
import { useSessionIdentityKey } from "../api/sessionIdentity.ts";
import type { PqcPosture as PqcPostureData, SessionCard } from "../api/types.ts";
import { EmptyState } from "../components/EmptyState.tsx";
import { CaptureText } from "../components/CaptureText.tsx";
import { escapeCapture } from "../format/captureText.ts";
import { PostureCard } from "../components/PostureCard.tsx";
import { Refusal } from "../components/Refusal.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { sessionViewHref } from "../format/crossView.ts";
import { keyTitle } from "../format/session.ts";
import {
  CAPTURED_HEADING,
  CAPTURED_LEAD,
  capturedCard,
  cardCopy,
  contextLine,
  EXPOSURE_HEADING,
  exposureLead,
  GO_TO_SESSIONS,
  INVALID_ID_BODY,
  INVALID_ID_HEADING,
  methodNote,
  NO_SESSIONS_BODY,
  NO_SESSIONS_HEADING,
  notParsedNotice,
  selectorOption,
  SESSION_LABEL,
  subline,
  VIEW_MAP_LINK,
  VIEW_TABLE_LINK,
  ZERO_AP_BODY,
  ZERO_AP_HEADING,
} from "../format/posture.ts";
import { sortKey } from "../format/sortKey.ts";
import { booleanParam } from "../format/tableState.ts";
// The toolbar links wear `.btn .btn--secondary`, and this route can render without any
// `Button` on screen, so the stylesheet is imported here rather than relied on arriving
// through another component's import graph. Vite deduplicates it.
import "../components/Button.css";
// `.filter-bar__field` / `__label` / `__select` are reused for the Session field.
import "../components/FilterBar.css";
// One heading idiom across both session views: `.network-table__heading` / `__subline`.
import "./NetworkTable.css";
import "./PqcPosture.css";
import { pageTitle, VIEW_LABEL } from "../format/titles.ts";

export function PqcPosture() {
  useEffect(() => {
    document.title = pageTitle("pqc");
  }, []);
  const { id } = useParams();
  // `Number(undefined)` and `Number("abc")` are NaN; `usePqcPosture` refuses to fetch on
  // a non-finite id, so a junk path segment produces no request (T-07.4-31).
  const sessionId = Number(id);
  // WR-04: a disabled query is pending forever, so a junk id must be answered here, not
  // left to the loading skeleton; and no link or selector may carry `NaN`.
  const valid = Number.isFinite(sessionId);
  const posture = usePqcPosture(sessionId);
  const sessions = useSessions();
  const resolvedKey = useSessionIdentityKey(sessionId);

  // A 404 names a session that does not exist, so a link to its table would be a link
  // to a second refusal.
  const notFound = posture.error instanceof ApiError && posture.error.status === 404;
  // IN-04 / T-11-17: what a LINK or router state may carry is narrower than what may be
  // fetched. `Number.isFinite` accepts `1.5` and `-1`; only a run of digits is an id a
  // sibling link or the Back state may name (the RouteMap gate).
  const linkable = valid && /^\d+$/.test(id ?? "") && !notFound;
  // D-290 / R-11-17: hide-self is read only to re-emit it on the sibling links and the
  // select. The posture figures do not move with it, and the card-1 bucket links never
  // carry it (their counts include self APs, R-11-2 / Pitfall 2).
  const [searchParams] = useSearchParams();
  const hideSelf = booleanParam(searchParams.get("hide_self"));
  // CR-01: the `["sessions"]` list carries no identity, so after id reuse it can name the
  // previous holder. The displayed option is named only by the identity-keyed posture read.
  const displayedOption = posture.data === undefined ? "" : selectorOption(posture.data);
  // D-403: the URL's key, else the key the gate resolved (CR-01), else the session list's
  // card for this id.
  const sessionKey =
    searchParams.get("k") ??
    resolvedKey ??
    sessions.data?.find((c) => c.session_id === sessionId)?.session_key ??
    null;

  return (
    <div className="pqc-posture" data-testid="pqc-posture">
      <h1 className="visually-hidden">{VIEW_LABEL.pqc}</h1>
      <div className="pqc-posture__toolbar">
        <Link
          className="btn btn--secondary"
          to="/sessions"
          state={linkable ? { fromSession: sessionId } : undefined}
        >
          ← Back to sessions
        </Link>
        {linkable ? (
          <>
            <Link className="btn btn--secondary" to={sessionViewHref(sessionId, "networks", { hideSelf, key: sessionKey })}>
              {VIEW_TABLE_LINK}
            </Link>
            <Link className="btn btn--secondary" to={sessionViewHref(sessionId, "map", { hideSelf, key: sessionKey })}>
              {VIEW_MAP_LINK}
            </Link>
          </>
        ) : null}
        {sessions.isSuccess && valid ? (
          <SessionSelect
            sessionId={sessionId}
            hideSelf={hideSelf}
            sessions={sessions.data}
            displayedName={posture.data?.name ?? null}
            displayedOption={displayedOption}
          />
        ) : null}
      </div>
      {valid ? (
        <PostureBody posture={posture} sessionKey={sessionKey} />
      ) : (
        <EmptyState heading={INVALID_ID_HEADING} body={INVALID_ID_BODY} />
      )}
    </div>
  );
}

/** The Session field: the session list's order, the displayed session selected. */
function SessionSelect({
  sessionId,
  hideSelf,
  sessions,
  displayedName,
  displayedOption,
}: {
  sessionId: number;
  /** D-290: re-emitted on the next session's posture URL. */
  hideSelf: boolean;
  sessions: SessionCard[];
  displayedName: string | null;
  /** The displayed id's option label: selectorOption of the posture read, "" while pending. */
  displayedOption: string;
}) {
  const navigate = useNavigate();
  // A COPY: `sort` mutates, and the cached array is shared with every other reader.
  const ordered = [...sessions].sort((a, b) => sortKey(b) - sortKey(a));
  // A stale list may not hold the displayed id. Its first option then names the session
  // ON SCREEN (from the posture header), so the select never names a different one.
  const listed = ordered.some((card) => card.session_id === sessionId);

  function onChange(event: ChangeEvent<HTMLSelectElement>) {
    const next = Number(event.target.value);
    if (Number.isFinite(next)) navigate(
        sessionViewHref(next, "pqc", {
          hideSelf,
          key: ordered.find((c) => c.session_id === next)?.session_key ?? null,
        }),
      );
  }

  return (
    <div className="filter-bar__field pqc-posture__session">
      <label className="filter-bar__label" htmlFor="pqc-session">
        {SESSION_LABEL}
      </label>
      <select
        id="pqc-session"
        className="filter-bar__select"
        value={String(sessionId)}
        onChange={onChange}
      >
        {listed ? null : <option value={String(sessionId)}>{escapeCapture(displayedName ?? "")}</option>}
        {ordered.map((card) => (
          <option key={card.session_id} value={String(card.session_id)}>
            {card.session_id === sessionId ? displayedOption : selectorOption(card)}
          </option>
        ))}
      </select>
    </div>
  );
}

/** Everything below the toolbar, by the posture read's state. */
function PostureBody({
  posture,
  sessionKey,
}: {
  posture: ReturnType<typeof usePqcPosture>;
  sessionKey: string | null;
}) {
  if (posture.isError) {
    // NO RETRY: a 404 / 422 is refused again identically (the network table's refused
    // arm); the back link above is the affordance that can change the outcome.
    return (
      <div className="pqc-posture__refused" data-testid="pqc-refused">
        <Refusal error={posture.error} />
      </div>
    );
  }
  if (posture.data === undefined) {
    return <Skeleton variant="cards" count={3} label="Loading PQC posture" />;
  }

  const p = posture.data;
  if (p.aps === 0) {
    // Pitfall 2: no cards and no method note -- there is nothing for it to describe. The
    // selector above is the way out, so the empty state carries no action (F-UAT-1).
    return (
      <>
        <PostureHeader p={p} sessionKey={sessionKey} />
        <EmptyState heading={ZERO_AP_HEADING} body={ZERO_AP_BODY} />
      </>
    );
  }

  const method = methodNote(p);
  return (
    <>
      <PostureHeader p={p} sessionKey={sessionKey} />
      <p className="pqc-posture__method" title={method.title ?? undefined}>
        {method.text}
      </p>
      {p.beacons === "not_parsed" ? (
        <p className="pqc-posture__notice" data-testid="pqc-not-parsed-notice">
          {notParsedNotice(p)}
        </p>
      ) : null}

      <section
        className="pqc-posture__section"
        aria-labelledby="pqc-exposure-heading"
        data-section="exposure"
      >
        <h3 id="pqc-exposure-heading" className="pqc-posture__section-heading">
          {EXPOSURE_HEADING}
        </h3>
        <p className="pqc-posture__lead">{exposureLead(p)}</p>
        <div className="pqc-posture__grid">
          {p.card_order.map((key) => {
            const view = cardCopy(key, p, { sessionKey });
            return view === null ? null : <PostureCard key={key} view={view} />;
          })}
        </div>
      </section>

      {/* D-188: its own section, last, never inside the exposure grid. */}
      <section
        className="pqc-posture__section pqc-posture__section--captured posture-captured"
        aria-labelledby="pqc-captured-heading"
        data-section="captured"
      >
        <h3 id="pqc-captured-heading" className="pqc-posture__section-heading">
          {CAPTURED_HEADING}
        </h3>
        <p className="pqc-posture__lead">{CAPTURED_LEAD}</p>
        <PostureCard view={capturedCard(p, { sessionKey })} />
      </section>
    </>
  );
}

/** The session name, `PQC posture · {date}`, and the D-195 / D-201 context line. */
function PostureHeader({ p, sessionKey }: { p: PqcPostureData; sessionKey: string | null }) {
  const context = contextLine(p);
  return (
    <header className="pqc-posture__header" data-testid="pqc-posture-header">
      <h2
        className="network-table__heading"
        title={sessionKey === null ? undefined : escapeCapture(keyTitle(sessionKey))}
      >
        <CaptureText text={p.name} />
      </h2>
      <p className="network-table__subline">{subline(p.local_start)}</p>
      <p className="network-table__subline" data-testid="pqc-context" title={context.title}>
        {context.text}
      </p>
    </header>
  );
}

/**
 * `PqcLanding` -- `/pqc` (D-184, R-07.4-1). The session list's ladder: pending -> refused
 * -> empty -> the newest session by `sortKey`. It renders no page of its own: it
 * redirects to the canonical per-session URL, so a bookmark of `/app/pqc` always lands on
 * the newest session and a copied URL always reopens the same one. `replace` keeps Back
 * from bouncing between `/pqc` and the session it resolved to.
 */
export function PqcLanding() {
  const sessions = useSessions();
  const navigate = useNavigate();

  if (sessions.isPending) {
    return <Skeleton variant="cards" count={3} label="Loading sessions" />;
  }
  if (sessions.isError) {
    // A GET that can fail transiently: the one place a retry can succeed.
    return <Refusal error={sessions.error} onRetry={() => void sessions.refetch()} />;
  }

  // A COPY: `sort` mutates, and the cached array is shared with every other reader.
  const ordered = [...sessions.data].sort((a, b) => sortKey(b) - sortKey(a));
  if (ordered.length === 0) {
    return (
      <EmptyState
        heading={NO_SESSIONS_HEADING}
        body={NO_SESSIONS_BODY}
        action={{
          label: GO_TO_SESSIONS,
          variant: "secondary",
          onClick: () => navigate("/sessions"),
        }}
      />
    );
  }
  const newest = ordered[0];
  const landing = sessionViewHref(newest.session_id, "pqc", {
    hideSelf: false,
    key: newest.session_key,
  });
  return <Navigate to={landing} replace />;
}
