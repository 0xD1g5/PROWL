/**
 * `SavedQueries` -- the inline saved-query panel (10.1-UI-SPEC § 13; D-261, R-10.1-12, A-10.1-2).
 *
 * An inline panel, not a popover: each row carries two actions. The panel is rendered only
 * when `open`. Rows appear in the server's order (most recently updated first). One row at a
 * time is in a non-default state (renaming or confirming a delete).
 *
 * **Saved names are untrusted text.** A name is typed by the operator, stored, and returned by
 * the server; it is rendered only as a React text child, or inside an attribute value, and only
 * ever inside the fixed straight quotes the copy functions supply. No id, class or selector is
 * built from a name -- the only things interpolated into attributes are numeric entry ids.
 *
 * **Delete is two steps.** `Delete` swaps the row's actions for the confirmation, with focus on
 * `Keep query`, the safe default; Escape is `Keep query`. A rename never overwrites another
 * entry: the server refuses a duplicate and the refusal is shown under the row verbatim.
 */

import { useEffect, useRef, useState } from "react";
import type { KeyboardEvent } from "react";

import { useDeleteSavedQuery, useRenameSavedQuery } from "../api/queries.ts";
import type { SavedQuerySummary } from "../api/types.ts";
import {
  DELETE,
  DELETE_QUERY,
  KEEP_QUERY,
  RENAME,
  RENAME_KEEP,
  RENAME_LABEL,
  RENAME_SAVE,
  SAVED_EMPTY,
  deleteConfirm,
  deleteName,
  deleted,
  renameName,
  updatedLabel,
} from "../format/query.ts";
import { utcIsoToLocalDisplay } from "../format/queryTime.ts";
import { Button } from "./Button.tsx";
import { Refusal } from "./Refusal.tsx";
import "./SavedQueries.css";

export interface SavedQueriesProps {
  /** The panel's DOM id (the disclosure button's `aria-controls`). */
  id: string;
  open: boolean;
  entries: SavedQuerySummary[] | undefined;
  isPending: boolean;
  error: unknown;
  onRetry: () => void;
  onOpen: (id: number) => void;
  /** The last entry was deleted: the caller returns focus to the disclosure. */
  onEmptied: () => void;
}

type Mode = "idle" | "rename" | "delete";

interface RowProps {
  entry: SavedQuerySummary;
  mode: Mode;
  setMode: (mode: Mode) => void;
  onOpen: (id: number) => void;
  onDeleted: (entry: SavedQuerySummary) => void;
  registerName: (id: number, node: HTMLButtonElement | null) => void;
}

function Row({ entry, mode, setMode, onOpen, onDeleted, registerName }: RowProps) {
  const rename = useRenameSavedQuery();
  const remove = useDeleteSavedQuery();
  const inputRef = useRef<HTMLInputElement>(null);
  const keepRef = useRef<HTMLButtonElement>(null);
  const renameRef = useRef<HTMLButtonElement>(null);
  const deleteRef = useRef<HTMLButtonElement>(null);
  const previous = useRef<Mode>("idle");
  const [value, setValue] = useState(entry.name);

  // Focus follows the mode: into the new control, or back to the action that opened it.
  useEffect(() => {
    const was = previous.current;
    previous.current = mode;
    if (was === mode) return;
    if (mode === "rename") {
      inputRef.current?.focus();
      inputRef.current?.select();
    } else if (mode === "delete") {
      keepRef.current?.focus();
    } else if (was === "rename") {
      renameRef.current?.focus();
    } else if (was === "delete") {
      deleteRef.current?.focus();
    }
  }, [mode]);

  function startRename() {
    rename.reset();
    setValue(entry.name);
    setMode("rename");
  }

  function startDelete() {
    remove.reset();
    setMode("delete");
  }

  function cancel() {
    rename.reset();
    remove.reset();
    setMode("idle");
  }

  function escape(event: KeyboardEvent<HTMLElement>) {
    if (event.key !== "Escape") return;
    event.preventDefault();
    cancel();
  }

  function saveName() {
    rename.mutate(
      { id: entry.id, name: value },
      { onSuccess: () => setMode("idle") },
    );
  }

  function confirmDelete() {
    remove.mutate(entry.id, { onSuccess: () => onDeleted(entry) });
  }

  return (
    <li className="saved-queries__row" data-testid="saved-row">
      {mode === "rename" ? (
        <form
          className="saved-queries__edit"
          onSubmit={(event) => {
            event.preventDefault();
            saveName();
          }}
          onKeyDown={escape}
        >
          <label className="visually-hidden" htmlFor={`saved-rename-${entry.id}`}>
            {RENAME_LABEL}
          </label>
          <input
            id={`saved-rename-${entry.id}`}
            ref={inputRef}
            className="saved-queries__input"
            type="text"
            value={value}
            onChange={(event) => setValue(event.target.value)}
          />
          <Button variant="secondary" type="submit" disabled={rename.isPending}>
            {RENAME_SAVE}
          </Button>
          <Button variant="secondary" onClick={cancel}>
            {RENAME_KEEP}
          </Button>
        </form>
      ) : (
        <>
          <button
            type="button"
            className="saved-queries__name"
            title={entry.name}
            ref={(node) => registerName(entry.id, node)}
            onClick={() => onOpen(entry.id)}
          >
            {entry.name}
          </button>
          <span className="saved-queries__updated">
            {updatedLabel(utcIsoToLocalDisplay(entry.updated_utc))}
          </span>
          {mode === "delete" ? (
            <div className="saved-queries__confirm" onKeyDown={escape}>
              <p className="saved-queries__sentence">{deleteConfirm(entry.name)}</p>
              <Button
                variant="danger"
                disabled={remove.isPending}
                onClick={confirmDelete}
              >
                {DELETE_QUERY}
              </Button>
              <button
                type="button"
                ref={keepRef}
                className="btn btn--secondary"
                onClick={cancel}
              >
                {KEEP_QUERY}
              </button>
            </div>
          ) : (
            <span className="saved-queries__actions">
              <Button
                variant="secondary"
                ref={renameRef}
                data-action="rename"
                aria-label={renameName(entry.name)}
                onClick={startRename}
              >
                {RENAME}
              </Button>
              <Button
                variant="secondary"
                ref={deleteRef}
                data-action="delete"
                aria-label={deleteName(entry.name)}
                onClick={startDelete}
              >
                {DELETE}
              </Button>
            </span>
          )}
        </>
      )}
      {rename.isError && mode === "rename" ? (
        <div className="saved-queries__refusal">
          <Refusal error={rename.error} />
        </div>
      ) : null}
      {remove.isError && mode === "delete" ? (
        <div className="saved-queries__refusal">
          <Refusal error={remove.error} />
        </div>
      ) : null}
    </li>
  );
}

export function SavedQueries({
  id,
  open,
  entries,
  isPending,
  error,
  onRetry,
  onOpen,
  onEmptied,
}: SavedQueriesProps) {
  const [active, setActive] = useState<{ id: number; mode: Mode } | null>(null);
  // Ids removed from THIS list, hidden at once so the list does not wait on the refetch.
  // Review CR-01: the set belongs to the `entries` it was recorded against and lapses as
  // soon as a new list arrives, so an id the server issues again is never hidden.
  const [gone, setGone] = useState<{
    of: SavedQuerySummary[] | undefined;
    ids: ReadonlySet<number>;
  }>({ of: undefined, ids: new Set() });
  const [status, setStatus] = useState("");
  const names = useRef(new Map<number, HTMLButtonElement>());
  const focusNext = useRef<number | null>(null);

  const goneIds = gone.of === entries ? gone.ids : null;
  const visible = (entries ?? []).filter((e) => goneIds === null || !goneIds.has(e.id));

  useEffect(() => {
    const at = focusNext.current;
    if (at === null) return;
    const node = names.current.get(at);
    if (node === undefined) return;
    focusNext.current = null;
    node.focus();
  });

  if (!open) return null;

  function registerName(entryId: number, node: HTMLButtonElement | null) {
    if (node === null) names.current.delete(entryId);
    else names.current.set(entryId, node);
  }

  function onDeleted(entry: SavedQuerySummary) {
    const at = visible.findIndex((e) => e.id === entry.id);
    const neighbour = visible[at + 1] ?? visible[at - 1];
    setGone((was) => ({
      of: entries,
      ids: new Set(was.of === entries ? was.ids : []).add(entry.id),
    }));
    setActive(null);
    setStatus(deleted(entry.name));
    if (neighbour === undefined) onEmptied();
    else focusNext.current = neighbour.id;
  }

  let body;
  if (error !== null && error !== undefined) {
    body = <Refusal error={error} onRetry={onRetry} />;
  } else if (isPending && entries === undefined) {
    // Nothing yet: the empty line must not flash before the list has answered.
    body = null;
  } else if (visible.length === 0) {
    body = <p className="saved-queries__empty">{SAVED_EMPTY}</p>;
  } else {
    body = (
      <ul className="saved-queries__list">
        {visible.map((entry) => (
          <Row
            key={entry.id}
            entry={entry}
            mode={active !== null && active.id === entry.id ? active.mode : "idle"}
            setMode={(mode) => setActive(mode === "idle" ? null : { id: entry.id, mode })}
            onOpen={onOpen}
            onDeleted={onDeleted}
            registerName={registerName}
          />
        ))}
      </ul>
    );
  }

  return (
    <section id={id} className="saved-queries" data-testid="saved-queries-panel">
      {body}
      <p className="saved-queries__status" role="status" data-testid="saved-status">
        {status}
      </p>
    </section>
  );
}
