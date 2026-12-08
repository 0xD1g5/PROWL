/**
 * `SessionList` — the route where SESS-01 through SESS-05 become one working page.
 *
 * Document order is the contract's order (UI-SPEC § 1–3, 6, 8): the metric row, the
 * upload control, then the card list. The metric row is the FOCAL POINT of the
 * populated state — the only four values at Display size — and the cards below it are
 * deliberately a list of equals. No card is featured, elevated or accented, including
 * the newest one. On an empty database the focal point moves to `Upload session`, the
 * only accent fill on the page, and the metric row stays visible but recessive.
 *
 * **Four data states, and the two that are easy to conflate are kept apart.**
 * TanStack Query's `isPending` means "no data yet"; `isFetching` means "a request is
 * in flight", which is also true of a refetch over data that is already on screen.
 * Skeletons belong to the FIRST only. Collapsing the two would clear the list to
 * placeholders every time an upload succeeds and invalidates `/sessions` — the
 * operator would watch their sessions vanish at the exact moment they are most
 * worried about whether the ingest destroyed anything.
 */

import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useSessions, useSummary } from "../api/queries.ts";
import { DeleteSessionsDialog } from "../components/DeleteSessionsDialog.tsx";
import { EmptyState } from "../components/EmptyState.tsx";
import { Refusal } from "../components/Refusal.tsx";
import { SessionCard } from "../components/SessionCard.tsx";
import { SessionSelectBar } from "../components/SessionSelectBar.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { SummaryRow } from "../components/SummaryRow.tsx";
import { UploadControl } from "../components/UploadControl.tsx";
import type { SessionCard as SessionCardData, SessionIdentity } from "../api/types.ts";
import { escapeCapture } from "../format/captureText.ts";
import { compareUrl } from "../format/crossView.ts";
import { LABEL_CLEARED, deletedMany, deletedOne, renamed } from "../format/session.ts";
import { sortKey } from "../format/sortKey.ts";
import "./SessionList.css";
import { pageTitle, VIEW_LABEL } from "../format/titles.ts";

export function SessionList() {
  useEffect(() => {
    document.title = pageTitle("sessions");
  }, []);
  const sessions = useSessions();
  const summary = useSummary();

  /**
   * `EmptyState` restates `UploadControl`'s primary affordance rather than owning a
   * second picker, so there is one upload implementation on the page and not two that
   * can drift. The control publishes its opener through this ref.
   */
  const openPicker = useRef<(() => void) | null>(null);

  return (
    <div className="session-list">
      <h1 className="visually-hidden">{VIEW_LABEL.sessions}</h1>
      {/*
       * SESS-01. D-08: on an empty database this row renders real zeros and is NOT
       * hidden — they are genuine counts over an empty set. While the figures are
       * still in flight nothing is drawn here: a row of placeholder digits would be
       * four numbers this page has not been told.
       */}
      {summary.isError ? (
        <Refusal error={summary.error} onRetry={() => void summary.refetch()} />
      ) : summary.data === undefined ? null : (
        <SummaryRow summary={summary.data} />
      )}

      {/* SESS-04. Self-contained: its own pickers, precheck, two-phase progress and
          verbatim refusals all live inside it (plan 05-10). */}
      <UploadControl openPickerRef={openPicker} />

      <SessionsRegion
        sessions={sessions}
        snapshotsKept={summary.data?.snapshots_kept ?? null}
        onPick={() => openPicker.current?.()}
      />
    </div>
  );
}

/** Where focus goes once the thing it names has rendered (set by an event, spent by an effect). */
type PendingFocus =
  | { kind: "select" }
  | { kind: "checkbox" }
  | { kind: "upload" }
  | { kind: "heading"; id: number }
  | { kind: "element"; el: HTMLElement | null };

function SessionsRegion({
  sessions,
  snapshotsKept,
  onPick,
}: {
  sessions: ReturnType<typeof useSessions>;
  snapshotsKept: number | null;
  onPick: () => void;
}) {
  /*
   * D-296 / UI-SPEC § 1.4: `← Back to sessions` passes `{ fromSession: id }` as router
   * state, and the list lands on that card: its heading takes focus and is scrolled to
   * the vertical centre, once.
   *
   * Router state lives in `window.history` and is crafted input (T-11-18): it is
   * accepted only as a positive integer, and the heading is found in a ref Map keyed by
   * `session_id`, never by a selector built from it.
   *
   * Pitfall 3: history state survives a reload and a Forward, so it is CONSUMED
   * (replaced with null) right after use, including when no card matches. Browser Back
   * to `/sessions`, a direct load and the header `Sessions` link carry no state and
   * focus nothing. No visual cue is added (R-11-8).
   *
   * Hooks sit above the early returns below (rules of hooks).
   */
  const headings = useRef(new Map<number, HTMLHeadingElement>());

  /*
   * D-417 / D-418 / UI-SPEC sections 4 and 5. The selection holds (id -> session_key)
   * pairs and is pruned against every refetched list (T-17-76). Nothing is hidden
   * optimistically: a deleted card leaves on the refetch that `useDeleteSessions`
   * triggers (T-17-78).
   */
  const [selectMode, setSelectMode] = useState(false);
  const [selected, setSelected] = useState<Map<number, string>>(new Map());
  const [dialog, setDialog] = useState<SessionIdentity[] | null>(null);
  const [status, setStatus] = useState("");
  const opener = useRef<HTMLElement | null>(null);
  const selectRef = useRef<HTMLButtonElement | null>(null);
  const deleteRef = useRef<HTMLButtonElement | null>(null);
  const firstCheckbox = useRef<HTMLInputElement | null>(null);
  const uploadRef = useRef<HTMLButtonElement | null>(null);
  const pending = useRef<PendingFocus | null>(null);

  const cards: SessionCardData[] =
    sessions.data === undefined
      ? []
      : [...sessions.data].sort((a, b) => sortKey(b) - sortKey(a));

  useEffect(() => {
    if (sessions.data === undefined) return;
    const live = new Map(sessions.data.map((c) => [c.session_id, c.session_key]));
    setSelected((prev) => {
      let changed = false;
      const next = new Map<number, string>();
      for (const [id, key] of prev) {
        if (live.get(id) === key) next.set(id, key);
        else changed = true;
      }
      return changed ? next : prev;
    });
  }, [sessions.data]);

  useEffect(() => {
    const want = pending.current;
    if (want === null) return;
    let node: HTMLElement | null | undefined;
    if (want.kind === "select") node = selectRef.current;
    else if (want.kind === "checkbox") node = firstCheckbox.current;
    else if (want.kind === "upload") node = uploadRef.current;
    else if (want.kind === "heading") node = headings.current.get(want.id);
    else node = want.el;
    if (node === null || node === undefined) {
      if (want.kind === "element") pending.current = null;
      return;
    }
    pending.current = null;
    node.focus();
  });

  function enterSelect() {
    setStatus("");
    setSelectMode(true);
    pending.current = { kind: "checkbox" };
  }

  function exitSelect() {
    setSelectMode(false);
    setSelected(new Map());
    pending.current = { kind: "select" };
  }

  function toggle(card: SessionCardData) {
    setSelected((prev) => {
      const next = new Map(prev);
      if (next.has(card.session_id)) next.delete(card.session_id);
      else next.set(card.session_id, card.session_key);
      return next;
    });
  }

  function isSelected(card: SessionCardData): boolean {
    return selected.get(card.session_id) === card.session_key;
  }

  function identity(card: SessionCardData): SessionIdentity {
    return { session_id: card.session_id, session_key: card.session_key, display_name: card.name };
  }

  function openForCard(card: SessionCardData, button: HTMLButtonElement) {
    opener.current = button;
    setStatus("");
    setDialog([identity(card)]);
  }

  function openForSelection() {
    opener.current = deleteRef.current;
    setStatus("");
    setDialog(cards.filter(isSelected).map(identity));
  }

  /*
   * D-454 / D-455 / D-483: Compare… navigates with the selected drives' session_keys ordered
   * by (start_utc, session_key) ascending. Keys only -- never ids, never a baseline (D-456);
   * the URL is built by compareUrl (URLSearchParams-encoded). A null/unparseable start_utc
   * sorts last and is NOT filtered: the compare page shows the server refusal (D-483).
   * Selection state is left untouched.
   */
  function compareSelection() {
    const startMs = (c: SessionCardData): number => {
      const t = c.start_utc === null ? Number.NaN : Date.parse(c.start_utc);
      return Number.isNaN(t) ? Number.POSITIVE_INFINITY : t;
    };
    const keys = cards
      .filter(isSelected)
      .sort((a, b) => {
        const d = startMs(a) - startMs(b);
        if (d !== 0 && !Number.isNaN(d)) return d;
        return a.session_key < b.session_key ? -1 : a.session_key > b.session_key ? 1 : 0;
      })
      .map((c) => c.session_key);
    navigate(compareUrl("table", keys, { randomized: "exclude", hideSelf: false }));
  }

  function closeDialog() {
    setDialog(null);
    pending.current = { kind: "element", el: opener.current };
  }

  function onDeleted(gone: SessionIdentity[]) {
    const goneIds = new Set(gone.map((g) => g.session_id));
    const remaining = cards.filter((c) => !goneIds.has(c.session_id));
    let neighbour: SessionCardData | undefined;
    if (gone.length === 1) {
      const at = cards.findIndex((c) => c.session_id === gone[0].session_id);
      neighbour =
        cards.slice(at + 1).find((c) => !goneIds.has(c.session_id)) ??
        [...cards.slice(0, Math.max(at, 0))].reverse().find((c) => !goneIds.has(c.session_id));
    } else {
      neighbour = remaining[0];
    }
    setStatus(
      gone.length === 1
        ? deletedOne(escapeCapture(gone[0].display_name))
        : deletedMany(gone.length),
    );
    setDialog(null);
    setSelectMode(false);
    setSelected(new Map());
    pending.current =
      neighbour === undefined ? { kind: "upload" } : { kind: "heading", id: neighbour.session_id };
  }

  const location = useLocation();
  const navigate = useNavigate();
  const raw = (location.state as { fromSession?: unknown } | null)?.fromSession;
  // 11-REVIEW WR-02: a PRESENT value is consumed whether or not it is valid, and once the
  // query has SETTLED either way (success or error). Only a valid id on success focuses.
  // Otherwise a Back arrival onto a Refusal would leave the state in history and a reload
  // after the backend recovers would re-fire the focus on what reads as a fresh load.
  const hasState = raw !== undefined;
  const fromSession =
    typeof raw === "number" && Number.isInteger(raw) && raw > 0 ? raw : null;
  const settled = !sessions.isPending;
  const loaded = sessions.isSuccess;

  useEffect(() => {
    if (!hasState || !settled) return;
    if (fromSession !== null && loaded) {
      const h = headings.current.get(fromSession);
      if (h !== undefined) {
        h.focus({ preventScroll: true });
        if (typeof h.scrollIntoView === "function") h.scrollIntoView({ block: "center" });
      }
    }
    navigate(location.pathname, { replace: true, state: null });
  }, [hasState, settled, fromSession, loaded, navigate, location.pathname]);

  function renderBody(): ReactNode {
    // (1) First load. Skeletons rather than a spinner: the layout is known before the
    //     data is, so a skeleton avoids the jump a spinner would cause.
    if (sessions.isPending) return <Skeleton count={3} />;

    // (2) Refused. D-17: the server's own sentence, never a message of this page's own.
    //     A failed GET is the one place a retry can succeed, so one is offered here and
    //     nowhere in the upload path.
    if (sessions.isError) {
      return (
        <Refusal error={sessions.error} onRetry={() => void sessions.refetch()} />
      );
    }

    /*
     * D-12 — newest first, and the fallback card takes its PLACE rather than sinking.
     *
     * `sortKey` returns epoch milliseconds from `local_start` when it is present and
     * from `ingested_utc` when it is not. Those two timestamps are on DIFFERENT CLOCKS
     * — a session's own wall clock and the machine's UTC ingest moment — so the
     * resulting order is an APPROXIMATION and D-12 accepts it as one. The fallback
     * exists so a card is placed by the best timestamp available, not so the order is
     * exact across the two. An unknown start time is a missing `.meta`, not a lesser
     * session: the card is neither sunk to the bottom nor marked as different.
     *
     * There is NO sort control in this phase, so the order is never labelled or
     * explained in the UI — the page makes no claim about it that it cannot keep.
     *
     * The copy is deliberate: `Array.prototype.sort` mutates, and mutating the query
     * cache's own array would reorder data TanStack Query hands to every other reader.
     */

    // (3) Empty. The metric row above stays on screen (D-08); this panel sits beneath it
    //     and points back at the upload control.
    //
    //     THE COPY LIVES HERE, not in `EmptyState`. Plan 06-05 generalised that component
    //     to `{heading, body, action}` so Phase 6's network table can reuse the layout for
    //     its own two zero surfaces (`06-UI-SPEC.md` sections C and D). These three
    //     strings are UI-SPEC section 8's, moved verbatim out of the component; the body
    //     names the two things a session folder must contain, because the commonest
    //     first-run failure is selecting only the airodump increments and getting a
    //     session that cannot position anything. `SessionList.test.tsx`'s D-08 case pins
    //     all three off the rendered route, so changing a word here reddens.
    if (cards.length === 0) {
      return (
        <EmptyState
          heading="No sessions yet"
          body="PROWL reads a session folder: the airodump-ng increments plus the gpspipe .gpsjson track from the same drive. Pick that folder to ingest your first session."
          action={{ label: "Upload session", onClick: onPick, actionRef: uploadRef }}
        />
      );
    }

    // (4) Populated — and (5), the refetch, which is the same list at reduced opacity.
    //     `isFetching` is true here only when data is ALREADY present, because the
    //     pending arm returned above.
    return (
      <>
        {status === "" ? null : (
          <p className="session-list__status" data-testid="session-status" aria-hidden="true">
            {status}
          </p>
        )}
        <SessionSelectBar
          on={selectMode}
          count={selected.size}
          onEnter={enterSelect}
          onExit={exitSelect}
          onDelete={openForSelection}
          onCompare={compareSelection}
          selectRef={selectRef}
          deleteRef={deleteRef}
        />
        <div
          className={`session-list__cards${
            sessions.isFetching ? " session-list__cards--stale" : ""
          }`}
          data-testid="session-cards"
          aria-busy={sessions.isFetching}
          onKeyDown={(event) => {
            if (selectMode && event.key === "Escape") {
              event.preventDefault();
              exitSelect();
            }
          }}
        >
          {cards.map((card, index) => (
            <SessionCard
              // WR-07: a reused id is a different session; a fresh card drops any rename draft.
              key={card.session_id + ":" + card.session_key}
              card={card}
              headingRef={(el) => {
                if (el === null) headings.current.delete(card.session_id);
                else headings.current.set(card.session_id, el);
              }}
              selectMode={selectMode}
              selected={isSelected(card)}
              onToggleSelect={toggle}
              onDelete={openForCard}
              checkboxRef={index === 0 ? firstCheckbox : undefined}
              onRenamed={(result) =>
                setStatus(
                  result.session_label === null
                    ? LABEL_CLEARED
                    : renamed(escapeCapture(result.session_label)),
                )
              }
            />
          ))}
        </div>
      </>
    );
  }

  return (
    <>
      {/* Mounted from the first render, in every arm, so the announcement is heard. */}
      <p className="visually-hidden" role="status" data-testid="session-list-status">
        {status}
      </p>
      {renderBody()}
      {dialog === null ? null : (
        <DeleteSessionsDialog
          sessions={dialog}
          snapshotsKept={snapshotsKept}
          onClose={closeDialog}
          onDeleted={() => onDeleted(dialog)}
          onStale={() => void sessions.refetch()}
        />
      )}
    </>
  );
}
