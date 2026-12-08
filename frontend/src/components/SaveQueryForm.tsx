/**
 * `SaveQueryForm` -- name and save the URL's query (10.1-UI-SPEC § 14; D-261, D-262, R-10.1-8).
 *
 * What is saved is exactly what the caller passes: the URL's `q` and the view (`hide`,
 * `sort`, `dir`), never an unrun draft. The name is sent as typed -- no `maxlength`, no
 * trimming: the server refuses a name, it is never altered here.
 *
 * **The overwrite targets the entry the SERVER named.** A duplicate name comes back as a 422
 * whose refusal carries `existing_id`; `Replace` issues `PUT /saved-queries/{existing_id}`
 * with that id and nothing else. The browser never compares names (JavaScript has no
 * casefold, and a client-side match could pick the wrong entry), and without an id there is
 * no `Replace` button at all.
 *
 * Names are untrusted text: the stored name appears only as a React text child inside the
 * fixed quotes `replaceLabel` supplies.
 */

import { useEffect, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";

import { ApiError } from "../api/client.ts";
import { useCreateSavedQuery, useOverwriteSavedQuery } from "../api/queries.ts";
import type { SavedQueryView } from "../api/types.ts";
import {
  KEEP_EXISTING,
  OVERWRITE_NOTICE,
  SAVE_CLOSE,
  SAVE_NAMED,
  SAVE_NAME_LABEL,
  replaceLabel,
} from "../format/query.ts";
import { Button } from "./Button.tsx";
import { Refusal } from "./Refusal.tsx";
import "./SaveQueryForm.css";

export interface SaveQueryFormProps {
  /** The URL's `q`, exactly as it is in the URL. */
  q: string;
  /** The URL's view. `hide` is the effective list: `[]` is "show every column". */
  view: SavedQueryView;
  /** The opened saved query's name when the run came from one and was not edited, else "". */
  initialName: string;
  onSaved: (name: string) => void;
  onClose: () => void;
}

export function SaveQueryForm({ q, view, initialName, onSaved, onClose }: SaveQueryFormProps) {
  const create = useCreateSavedQuery();
  const overwrite = useOverwriteSavedQuery();
  const inputRef = useRef<HTMLInputElement>(null);
  const [name, setName] = useState(initialName);
  const [kept, setKept] = useState(false);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  const body = { q, view: { hide: [...view.hide], sort: view.sort, dir: view.dir } };

  // The id comes from the server's refusal and from nowhere else.
  const createError: unknown = create.error;
  const existingId =
    createError instanceof ApiError && typeof createError.refusal?.existing_id === "number"
      ? createError.refusal.existing_id
      : null;
  const offerReplace = existingId !== null && !kept;
  const storedName =
    createError instanceof ApiError ? (createError.refusal?.existing_name ?? "") : "";

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setKept(false);
    overwrite.reset();
    create.mutate(
      { name, query: body.q, view: body.view },
      { onSuccess: () => onSaved(name) },
    );
  }

  function replace() {
    if (existingId === null) return;
    overwrite.mutate(
      { id: existingId, query: body.q, view: body.view },
      { onSuccess: (data) => onSaved(data?.name ?? (storedName === "" ? name : storedName)) },
    );
  }

  function keepExisting() {
    setKept(true);
    inputRef.current?.focus();
  }

  function onKeyDown(event: KeyboardEvent<HTMLFormElement>) {
    if (event.key !== "Escape") return;
    event.preventDefault();
    if (offerReplace) keepExisting();
    else onClose();
  }

  return (
    <form
      className="save-query"
      data-testid="save-query-form"
      onSubmit={submit}
      onKeyDown={onKeyDown}
    >
      <div className="save-query__field">
        <label className="save-query__label" htmlFor="save-query-name">
          {SAVE_NAME_LABEL}
        </label>
        <input
          id="save-query-name"
          ref={inputRef}
          className="save-query__input"
          type="text"
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
      </div>
      <div className="save-query__actions">
        <Button variant="secondary" type="submit" disabled={create.isPending}>
          {SAVE_NAMED}
        </Button>
        <Button variant="secondary" onClick={onClose}>
          {SAVE_CLOSE}
        </Button>
      </div>
      {create.isError ? (
        <div className="save-query__refusal">
          <Refusal error={create.error} />
        </div>
      ) : null}
      {offerReplace ? (
        <div className="save-query__overwrite" data-testid="save-overwrite">
          <p className="save-query__sentence">{OVERWRITE_NOTICE}</p>
          <div className="save-query__actions">
            <Button variant="danger" disabled={overwrite.isPending} onClick={replace}>
              {replaceLabel(storedName)}
            </Button>
            <Button variant="secondary" onClick={keepExisting}>
              {KEEP_EXISTING}
            </Button>
          </div>
        </div>
      ) : null}
      {overwrite.isError ? (
        <div className="save-query__refusal">
          <Refusal error={overwrite.error} />
        </div>
      ) : null}
    </form>
  );
}
