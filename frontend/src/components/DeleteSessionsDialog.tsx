/**
 * `DeleteSessionsDialog` -- 17-UI-SPEC section 3 (D-417, D-410).
 *
 * One native `<dialog>` opened with `showModal()` for both a single and a multi delete.
 * The parent mounts it to open and unmounts it to close. Nothing here is blind: the confirm
 * button stays disabled until the server's impact figures have arrived, and every figure
 * shown is the server's (no client arithmetic beyond formatting).
 *
 * The snapshot footnote renders from the first frame with the count the session list read
 * from GET /summary; the impact's `snapshots_kept` is only the fallback when that prop is
 * null. No retention number is written in this file.
 *
 * The selected-sessions list is given `tabIndex` 0 unconditionally: jsdom cannot measure
 * overflow, so "only when it can scroll" is not testable and a focusable list is harmless.
 */

import { useEffect, useId, useRef } from "react";

import { ApiError } from "../api/client.ts";
import { useDeleteSessions, useSessionImpact } from "../api/queries.ts";
import type { SessionDeleteResult, SessionIdentity } from "../api/types.ts";
import { escapeCapture } from "../format/captureText.ts";
import {
  CLIENTS,
  DELETING,
  DIALOG_TITLE_PREFIX,
  DIALOG_TITLE_SUFFIX,
  IMPACT_LOADING,
  NETWORKS,
  SELECT_CANCEL,
  deleteConfirmLabel,
  dialogTitleMulti,
  footnote,
  impactKept,
  impactRemoved,
  referencedBy,
  reportRef,
  savedQueryRef,
} from "../format/session.ts";
import { Button } from "./Button.tsx";
import { CaptureText } from "./CaptureText.tsx";
import { Refusal } from "./Refusal.tsx";
import "./DeleteSessionsDialog.css";
import { count } from "../format/count.ts";

export interface DeleteSessionsDialogProps {
  sessions: SessionIdentity[];
  /** The server's retention from GET /summary; null until that has loaded. */
  snapshotsKept: number | null;
  onClose: () => void;
  onDeleted: (result: SessionDeleteResult) => void;
  onStale?: () => void;
}

export function DeleteSessionsDialog({
  sessions,
  snapshotsKept,
  onClose,
  onDeleted,
  onStale,
}: DeleteSessionsDialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const titleId = useId();
  const descId = useId();

  const pairs = sessions.map((s) => ({ id: s.session_id, session_key: s.session_key }));
  const impact = useSessionImpact(pairs, true);
  const remove = useDeleteSessions();
  const n = sessions.length;

  useEffect(() => {
    const el = ref.current;
    el?.showModal();
    cancelRef.current?.focus();
    return () => {
      if (el?.hasAttribute("open")) el.close();
    };
  }, []);

  const onCancel = (event: React.SyntheticEvent) => {
    event.preventDefault();
    if (!remove.isPending) onClose();
  };

  const confirm = () => {
    remove.mutate(pairs, {
      onSuccess: (result) => {
        if (result) onDeleted(result);
      },
      onError: (e) => {
        cancelRef.current?.focus();
        if (e instanceof ApiError && e.refusal?.operand === "session_key") onStale?.();
      },
    });
  };

  const data = impact.data;
  const fn = snapshotsKept ?? data?.snapshots_kept ?? null;

  return (
    <dialog
      ref={ref}
      className="delete-dialog"
      aria-labelledby={titleId}
      aria-describedby={descId}
      onCancel={onCancel}
    >
      <h2 id={titleId} className="delete-dialog__title">
        {n === 1 ? (
          <>
            {DIALOG_TITLE_PREFIX}
            <CaptureText text={sessions[0].display_name} />
            {DIALOG_TITLE_SUFFIX}
          </>
        ) : (
          dialogTitleMulti(n)
        )}
      </h2>

      {n > 1 && (
        <ul className="delete-dialog__list" tabIndex={0} aria-label="Selected sessions">
          {sessions.map((s) => (
            <li key={s.session_id} title={escapeCapture(s.display_name)}>
              <CaptureText text={s.display_name} />
            </li>
          ))}
        </ul>
      )}

      <div id={descId} className="delete-dialog__body">
        {impact.isPending && (
          <p role="status" className="delete-dialog__loading">
            {IMPACT_LOADING}
          </p>
        )}
        {impact.isError && <Refusal error={impact.error} onRetry={() => void impact.refetch()} />}
        {data && (
          <>
            <dl className="delete-dialog__impact">
              <div>
                <dt>{NETWORKS}</dt>
                <dd>
                  <span className="delete-dialog__total">{count(data.networks.total)}</span>
                  <span className="delete-dialog__line">{impactRemoved(data.networks.removed, n)}</span>
                  <span className="delete-dialog__line">{impactKept(data.networks.kept)}</span>
                </dd>
              </div>
              <div>
                <dt>{CLIENTS}</dt>
                <dd>
                  <span className="delete-dialog__total">{count(data.clients.total)}</span>
                  <span className="delete-dialog__line">{impactRemoved(data.clients.removed, n)}</span>
                  <span className="delete-dialog__line">{impactKept(data.clients.kept)}</span>
                </dd>
              </div>
            </dl>
            <div className="delete-dialog__refs">
              <p>
                {referencedBy(
                  data.references.reports.length,
                  data.references.saved_queries.length,
                  n,
                )}
              </p>
              {(data.references.reports.length > 0 ||
                data.references.saved_queries.length > 0) && (
                <ul>
                  {data.references.reports.map((r) => (
                    <li key={`r${r.id}`}>
                      {reportRef(r.name)}
                      {r.via_saved_query !== null && <> {savedQueryRef(r.via_saved_query)}</>}
                    </li>
                  ))}
                  {data.references.saved_queries.map((q) => (
                    <li key={`q${q.id}`}>{savedQueryRef(q.name)}</li>
                  ))}
                </ul>
              )}
            </div>
          </>
        )}
        <p className="delete-dialog__footnote">{footnote(fn)}</p>
      </div>

      {remove.isError && <Refusal error={remove.error} />}

      <div className="delete-dialog__buttons">
        <button
          type="button"
          ref={cancelRef}
          className="btn btn--secondary"
          disabled={remove.isPending}
          onClick={onClose}
        >
          {SELECT_CANCEL}
        </button>
        <Button
          variant="danger"
          // WR-06: confirm only against a settled, current impact.
          disabled={!impact.isSuccess || impact.isFetching || remove.isPending}
          onClick={confirm}
        >
          {remove.isPending ? DELETING : deleteConfirmLabel(n)}
        </Button>
      </div>
    </dialog>
  );
}
