/**
 * `QueryBuilder` -- the `/query` route (10.1-UI-SPEC § Page Layout; D-253, D-258, D-260,
 * D-265, D-266, R-10.1-1, R-10.1-2, R-10.1-5).
 *
 * **The URL is the record of the last run; the draft is what the operator is editing.**
 * The builder edits a local draft and nothing is requested on a keystroke. `Run query`
 * serialises the draft (`draftToWire`) and PUSHES the URL; the results request follows the
 * URL's `q`, so Back and Forward restore earlier queries. Sort and page push, size
 * replaces, `Clear query` pushes `/query` without `q`. There is one write path,
 * `writeState`.
 *
 * **The draft is never built from an empty field-type map (D-266).** A time condition can
 * only be shown in local time once the real type map is known, so the draft is `null`
 * until `/query/fields` succeeds, is derived when the fields first resolve, and is
 * re-derived whenever the URL's `q` changes. A later background refetch of the fields
 * cannot clobber an edit, because the effect is keyed on a boolean, not on the data.
 *
 * **No second validator (R-10.1-5, QRY-03).** The URL's `q` is sent as it stands, whether
 * or not it parses in the browser; the builder loads whatever parses.
 */

import { useEffect, useId, useMemo, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent, RefObject } from "react";
import { useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client.ts";
import {
  exportQuery,
  useQueryFields,
  useQueryResults,
  useSavedQueries,
  useSavedQuery,
} from "../api/queries.ts";
import type { QueryFields } from "../api/types.ts";
import { Button } from "../components/Button.tsx";
import { EmptyState } from "../components/EmptyState.tsx";
import type { FieldSpecView } from "../components/ConditionRow.tsx";
import { MatchSwitch } from "../components/MatchSwitch.tsx";
import { QueryGroup } from "../components/QueryGroup.tsx";
import { QueryResults } from "../components/QueryResults.tsx";
import { Refusal } from "../components/Refusal.tsx";
import { SavedQueries } from "../components/SavedQueries.tsx";
import { SaveQueryForm } from "../components/SaveQueryForm.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import {
  ADD_GROUP,
  CLEAR_QUERY,
  EDITED_NOTICE,
  EXPORTING,
  EXPORT_CSV,
  EXPORT_NOTE,
  GROUP_CONNECTOR_AND,
  GROUP_CONNECTOR_OR,
  NO_QUERY_BODY,
  NO_QUERY_HEADING,
  QUERY_HEADING,
  QUERY_SUBLINE,
  RUN_QUERY,
  SAVE_QUERY,
  SKELETON_FIELDS,
  TOP_SENTENCE_AFTER,
  TOP_SENTENCE_BEFORE,
  TOP_SWITCH_LABEL,
  exportDone,
  groupLimitReason,
  savedAs,
  savedQueriesLabel,
  stateValueLabel,
  valueLabel,
} from "../format/query.ts";
import {
  EMPTY_DRAFT,
  buildExportParams,
  buildQueryRequest,
  draftEquals,
  draftToWire,
  parseDraftLenient,
  parseQueryState,
  queryUrlParams,
} from "../format/queryState.ts";
import type { Draft, DraftGroup, QueryState } from "../format/queryState.ts";
import { selectorOption } from "../format/posture.ts";
import { QUERY_HIDEABLE_COLUMN_IDS } from "../table/queryColumns.tsx";
import "./NetworkTable.css";
import "./QueryBuilder.css";
import { pageTitle, VIEW_LABEL } from "../format/titles.ts";

type FieldType = FieldSpecView["type"];

/** The operand paths the server names a row by (UI-SPEC § Marking the refused row). */
const ROW_OPERAND = /^groups\[(\d+)\]\.conditions\[(\d+)\]\.(field|op|value)/;

interface RefusedRow {
  group: number;
  condition: number;
  part: "field" | "op" | "value";
}

/** The row an operand names, or `null` for any operand that marks no row. */
function refusedRowOf(error: unknown): RefusedRow | null {
  if (!(error instanceof ApiError)) return null;
  const operand = error.refusal?.operand;
  if (typeof operand !== "string") return null;
  const m = ROW_OPERAND.exec(operand);
  if (m === null) return null;
  return { group: Number(m[1]), condition: Number(m[2]), part: m[3] as RefusedRow["part"] };
}

function fieldViewsOf(fields: QueryFields): FieldSpecView[] {
  return fields.fields.map((f) => {
    let values: FieldSpecView["values"] = null;
    if (f.key === "session") {
      values = fields.sessions.map((s) => ({
        key: s.session_key,
        // D-369: the label is escaped by selectorOption (the session name is capture text).
        label: selectorOption({ name: s.name, local_start: s.local_start }),
      }));
    } else if (f.values !== null) {
      values = f.values.map((key) => ({
        key,
        label:
          f.key === "state"
            ? stateValueLabel(key, fields.state_names)
            : valueLabel(f.key, key),
      }));
    }
    return { key: f.key, type: f.type as FieldType, ops: f.ops, values };
  });
}

interface Nonexistent {
  group: number;
  condition: number;
  index: number;
}

export function QueryBuilder() {
  useEffect(() => {
    document.title = pageTitle("query");
  }, []);
  const [searchParams, setSearchParams] = useSearchParams();
  const state = parseQueryState(searchParams, QUERY_HIDEABLE_COLUMN_IDS);

  const headingId = useId();
  const fieldsQuery = useQueryFields();
  const fields = fieldsQuery.data;

  const views = useMemo(() => (fields === undefined ? null : fieldViewsOf(fields)), [fields]);
  const fieldTypes = useMemo(
    () => (views === null ? null : new Map<string, string>(views.map((v) => [v.key, v.type]))),
    [views],
  );
  const vocabularies = useMemo(
    () =>
      views === null
        ? null
        : new Map<string, readonly string[]>(
            views.flatMap((v) =>
              v.values === null ? [] : [[v.key, v.values.map((x) => x.key)] as const],
            ),
          ),
    [views],
  );
  const sortable = useMemo(
    () => new Set((fields?.columns ?? []).filter((c) => c.sortable).map((c) => c.id)),
    [fields],
  );

  // --- The draft: null until the real type map exists (D-266) ---
  const fieldsReady = fieldTypes !== null;
  const fieldTypesRef = useRef(fieldTypes);
  fieldTypesRef.current = fieldTypes;
  const [draft, setDraft] = useState<Draft | null>(null);
  const [nonexistent, setNonexistent] = useState<Nonexistent | null>(null);

  useEffect(() => {
    const types = fieldTypesRef.current;
    if (types === null) return;
    setDraft(parseDraftLenient(state.q, types));
    setNonexistent(null);
  }, [state.q, fieldsReady]);

  const baseline = useMemo(
    () => (fieldTypes === null ? null : parseDraftLenient(state.q, fieldTypes)),
    [state.q, fieldTypes],
  );
  const edited = draft !== null && baseline !== null && !draftEquals(draft, baseline);

  // --- Saved queries (D-261, D-264) ---
  // `saved` is the opened entry, with the q it belongs to. It is cleared by every edit, every
  // Run and every Clear, and it only counts while the URL still carries that q.
  const [saved, setSaved] = useState<{ name: string; q: string } | null>(null);
  const savedName = saved !== null && state.q === saved.q ? saved.name : null;
  const [savedOpen, setSavedOpen] = useState(false);
  const [savedWanted, setSavedWanted] = useState(false);
  const savedList = useSavedQueries(savedWanted);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const selected = useSavedQuery(selectedId);
  const [openError, setOpenError] = useState<unknown>(null);
  const [saveOpen, setSaveOpen] = useState(false);
  const [saveStatus, setSaveStatus] = useState("");
  const savedButtonRef = useRef<HTMLButtonElement>(null);
  const saveButtonRef = useRef<HTMLButtonElement>(null);
  const resultsHeadingRef = useRef<HTMLHeadingElement>(null);
  const focusResults = useRef(false);
  // A control to focus once the render that removes the focused control has committed.
  // Refs, not DOM lookups by id or class (review WR-08).
  const focusLater = useRef<RefObject<HTMLElement | null> | null>(null);

  function editDraft(next: Draft) {
    setDraft(next);
    setNonexistent(null);
    setSaved(null);
  }

  // --- Results follow the URL, independently of the fields (D-260) ---
  const results = useQueryResults(state.q === null ? null : buildQueryRequest(state));
  const resultsError: unknown = results.error;

  // --- The one write path ---
  function writeState(next: QueryState, replace: boolean) {
    setSearchParams(queryUrlParams(next), { replace });
  }

  // --- Refusal marking (D-262, D-17) ---
  // The refusal panel carries this id through `QueryResults` -> `Refusal` -> `ErrorPanel`,
  // so the id and every `aria-describedby` naming it land in the same commit (review WR-08).
  const errorId = useId();

  // Opening a saved entry: act when the read for the selected id arrives. The entry is opened
  // even when it no longer validates; the run then shows the server's refusal (D-261).
  // Review CR-01: only a read made for THIS selection counts. A cached detail for the same
  // id may describe an entry that has since been deleted, so it never opens anything.
  useEffect(() => {
    if (selectedId === null) return;
    const entry = selected.data;
    if (entry !== undefined && entry.id === selectedId && selected.isFetchedAfterMount) {
      setSelectedId(null);
      setOpenError(null);
      setSavedOpen(false);
      setNonexistent(null);
      setExportError(null);
      setSaveOpen(false);
      setSaveStatus("");
      setSaved({ name: entry.name, q: entry.query });
      focusResults.current = true;
      writeState(
        {
          q: entry.query,
          hide: entry.view.hide,
          sort: entry.view.sort,
          dir: entry.view.dir,
          page: 1,
          size: state.size,
        },
        false,
      );
    } else if (selected.isError) {
      setSelectedId(null);
      setOpenError(selected.error);
    }
  }, [selectedId, selected.data, selected.isError, selected.isFetchedAfterMount]);

  useEffect(() => {
    const target = focusLater.current;
    if (target === null) return;
    focusLater.current = null;
    target.current?.focus();
  });

  // Focus the Results heading once it exists (it renders in the pass that follows the push).
  useEffect(() => {
    if (!focusResults.current) return;
    const heading = resultsHeadingRef.current;
    if (heading === null) return;
    focusResults.current = false;
    heading.focus();
  });

  const operandRow = refusedRowOf(resultsError);
  const refusedRow =
    operandRow !== null &&
    !edited &&
    draft !== null &&
    draft.groups[operandRow.group]?.conditions[operandRow.condition] !== undefined
      ? operandRow
      : null;

  // --- Add group / focus ---
  const groupRefs = useRef<(HTMLSelectElement | null)[]>([]);
  const pendingGroupFocus = useRef<number | null>(null);
  useEffect(() => {
    const at = pendingGroupFocus.current;
    if (at === null) return;
    pendingGroupFocus.current = null;
    groupRefs.current[at]?.focus();
  });

  // --- Export CSV (D-264, D-270): the URL's query, never the unrun draft ---
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<unknown>(null);
  const [exported, setExported] = useState<string | null>(null);

  // --- Commands ---
  function run(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (draft === null || fieldTypes === null || vocabularies === null) return;
    if (!edited && state.q !== null) {
      // Review WR-01 (QRY-03): an unedited draft is only the lenient DISPLAY of the URL's
      // q, so Run sends that q exactly as it stands instead of re-serialising the display.
      setNonexistent(null);
      setExportError(null);
      setSaveStatus("");
      writeState({ ...state, page: 1 }, false);
      return;
    }
    const wire = draftToWire(draft, fieldTypes, vocabularies);
    if (wire.kind === "nonexistent") {
      setNonexistent({ group: wire.group, condition: wire.condition, index: wire.index });
      return;
    }
    setNonexistent(null);
    setExportError(null);
    setSaved(null);
    setSaveStatus("");
    writeState({ ...state, q: wire.q, page: 1 }, false);
  }

  function clearQuery() {
    setDraft(EMPTY_DRAFT);
    setNonexistent(null);
    setExportError(null);
    setSaved(null);
    setSaveOpen(false);
    setSaveStatus("");
    writeState({ ...state, q: null, page: 1 }, false);
  }

  async function exportCsv() {
    setExporting(true);
    setExportError(null);
    setExported(null);
    try {
      const { blob, filename } = await exportQuery(buildExportParams(state, savedName));
      const name = filename ?? "query.csv";
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = name;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      // Review WR-09: Safari (and some Firefox versions) start the download after this
      // task; revoking in the same task can cancel it or write an empty file.
      setTimeout(() => URL.revokeObjectURL(objectUrl), 0);
      setExported(exportDone(results.data?.total ?? 0, name));
    } catch (err) {
      setExportError(err);
    } finally {
      setExporting(false);
    }
  }

  function closeSavedOnEscape(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "Escape" || event.defaultPrevented || !savedOpen) return;
    setSavedOpen(false);
    savedButtonRef.current?.focus();
  }

  // --- Render ---
  const maxGroups = fields?.limits.max_groups ?? 0;
  const maxConditions = fields?.limits.max_conditions ?? 0;
  const groupReasonId = useId();

  let builder;
  if (fieldsQuery.isPending) {
    builder = (
      <div className="query-builder__panel" data-testid="query-fields-pending">
        <Skeleton variant="rows" count={3} label={SKELETON_FIELDS} />
      </div>
    );
  } else if (fieldsQuery.isError || views === null || draft === null) {
    builder = (
      <div className="query-builder__panel" data-testid="query-fields-refused">
        <Refusal error={fieldsQuery.error} onRetry={() => void fieldsQuery.refetch()} />
      </div>
    );
  } else {
    const totalConditions = draft.groups.reduce((n, g) => n + g.conditions.length, 0);
    const atGroupLimit = draft.groups.length >= maxGroups;
    const connector = draft.match === "any" ? GROUP_CONNECTOR_OR : GROUP_CONNECTOR_AND;

    const setGroup = (at: number, next: DraftGroup) =>
      editDraft({ ...draft, groups: draft.groups.map((g, i) => (i === at ? next : g)) });

    const removeGroup = (at: number) => {
      pendingGroupFocus.current = Math.max(0, at - 1);
      editDraft({ ...draft, groups: draft.groups.filter((_, i) => i !== at) });
    };

    const addGroup = () => {
      pendingGroupFocus.current = draft.groups.length;
      editDraft({
        ...draft,
        groups: [...draft.groups, { match: "all", conditions: [{ field: "", op: "" }] }],
      });
    };

    const nonEmpty = !draftEquals(draft, EMPTY_DRAFT) || state.q !== null;

    builder = (
      <form
        className="query-builder__panel query-builder__form"
        aria-labelledby={headingId}
        onSubmit={run}
        noValidate
      >
        {draft.groups.length >= 2 ? (
          <div className="query-builder__top">
            <span className="query-builder__words">{TOP_SENTENCE_BEFORE}</span>
            <MatchSwitch
              label={TOP_SWITCH_LABEL}
              value={draft.match}
              onChange={(match) => editDraft({ ...draft, match })}
            />
            <span className="query-builder__words">{TOP_SENTENCE_AFTER}</span>
          </div>
        ) : null}

        {draft.groups.map((group, at) => (
          <div key={at} className="query-builder__group">
            {at > 0 ? (
              <span className="query-builder__connector" aria-hidden="true">
                {connector}
              </span>
            ) : null}
            <QueryGroup
              index={at}
              group={group}
              fields={views}
              deletedSessions={fields?.deleted_sessions ?? []}
              onChange={(next) => setGroup(at, next)}
              onRemoveGroup={() => removeGroup(at)}
              canRemoveGroup={draft.groups.length >= 2}
              totalConditions={totalConditions}
              maxConditions={maxConditions}
              refused={
                refusedRow !== null && refusedRow.group === at
                  ? { condition: refusedRow.condition, part: refusedRow.part }
                  : null
              }
              errorId={errorId}
              nonexistent={
                nonexistent !== null && nonexistent.group === at
                  ? { condition: nonexistent.condition, index: nonexistent.index }
                  : null
              }
              firstFieldRef={(node) => {
                groupRefs.current[at] = node;
              }}
            />
          </div>
        ))}

        <div className="query-builder__add">
          <Button
            variant="secondary"
            disabled={atGroupLimit}
            aria-describedby={atGroupLimit ? groupReasonId : undefined}
            onClick={addGroup}
          >
            {ADD_GROUP}
          </Button>
          {atGroupLimit ? (
            <p id={groupReasonId} className="query-builder__reason">
              {groupLimitReason(maxGroups)}
            </p>
          ) : null}
        </div>

        <div className="query-builder__commands">
          <Button variant={edited ? "primary" : "secondary"} type="submit">
            {RUN_QUERY}
          </Button>
          {state.q !== null ? (
            <Button
              variant="secondary"
              ref={saveButtonRef}
              aria-expanded={saveOpen}
              onClick={() => {
                setSaveStatus("");
                setSaveOpen(true);
              }}
            >
              {SAVE_QUERY}
            </Button>
          ) : null}
          {state.q !== null ? (
            <Button
              variant="secondary"
              disabled={exporting}
              aria-busy={exporting}
              onClick={() => void exportCsv()}
            >
              {exporting ? EXPORTING : EXPORT_CSV}
            </Button>
          ) : null}
          {nonEmpty ? (
            <Button variant="secondary" onClick={clearQuery}>
              {CLEAR_QUERY}
            </Button>
          ) : null}
        </div>
        {edited ? (
          <p className="query-builder__note" data-testid="query-edited">
            {EDITED_NOTICE}
          </p>
        ) : null}
        <p className="query-builder__note">{EXPORT_NOTE}</p>
        {exported !== null ? (
          <p className="query-builder__note" role="status" data-testid="export-status">
            {exported}
          </p>
        ) : null}
        {saveStatus !== "" ? (
          <p className="query-builder__note" role="status" data-testid="save-status">
            {saveStatus}
          </p>
        ) : null}
      </form>
    );
    if (saveOpen && state.q !== null) {
      builder = (
        <>
          {builder}
          <SaveQueryForm
            q={state.q}
            view={{ hide: [...state.hide], sort: state.sort, dir: state.dir }}
            initialName={savedName ?? ""}
            onSaved={(name) => {
              setSaveOpen(false);
              setSavedWanted(true);
              setSaveStatus(savedAs(name));
              focusLater.current = saveButtonRef;
            }}
            onClose={() => {
              setSaveOpen(false);
              focusLater.current = saveButtonRef;
            }}
          />
        </>
      );
    }
  }

  const fieldsSettled = fieldsQuery.isSuccess && draft !== null;
  let resultsRegion = null;
  if (fieldsSettled) {
    if (exportError !== null) {
      resultsRegion = (
        <ExportRefused error={exportError} onClear={clearQuery} />
      );
    } else if (state.q === null) {
      resultsRegion = (
        <div className="network-table__panel network-table__zero" data-testid="zero-no-query">
          <EmptyState heading={NO_QUERY_HEADING} body={NO_QUERY_BODY} />
        </div>
      );
    } else {
      resultsRegion = (
        <QueryResults
          state={state}
          data={results.data}
          isPending={results.isPending}
          isFetching={results.isFetching}
          error={resultsError}
          sortable={sortable}
          onSort={(sort, dir) => writeState({ ...state, sort, dir, page: 1 }, false)}
          onPage={(page) => writeState({ ...state, page }, false)}
          onSize={(size) => writeState({ ...state, size, page: 1 }, true)}
          onHide={(hide) => writeState({ ...state, hide }, false)}
          onClear={clearQuery}
          onRetry={() => void results.refetch()}
          errorId={errorId}
          headingRef={resultsHeadingRef}
        />
      );
    }
  }

  return (
    <div className="query-builder">
      <h1 className="visually-hidden">{VIEW_LABEL.query}</h1>
      <header className="query-builder__header">
        <div className="query-builder__title">
          <h2 id={headingId} className="query-builder__heading">
            {QUERY_HEADING}
          </h2>
          <p className="query-builder__subline">{QUERY_SUBLINE}</p>
        </div>
        <Button
          variant="secondary"
          ref={savedButtonRef}
          aria-expanded={savedOpen}
          aria-controls="saved-queries-panel"
          onClick={() => {
            setSavedWanted(true);
            setSavedOpen((was) => !was);
          }}
        >
          {savedQueriesLabel(savedList.data?.length ?? 0)}
        </Button>
      </header>
      <div onKeyDown={closeSavedOnEscape}>
        <SavedQueries
          id="saved-queries-panel"
          open={savedOpen}
          entries={savedList.data}
          isPending={savedList.isPending}
          error={savedList.error}
          onRetry={() => void savedList.refetch()}
          onOpen={(id) => {
            setOpenError(null);
            setSelectedId(id);
          }}
          onEmptied={() => {
            focusLater.current = savedButtonRef;
          }}
        />
      </div>
      {openError !== null ? (
        <div data-testid="saved-open-refused">
          <Refusal error={openError} />
        </div>
      ) : null}
      {builder}
      <div>{resultsRegion}</div>
    </div>
  );
}

function ExportRefused({ error, onClear }: { error: unknown; onClear: () => void }) {
  return (
    <div className="query-results__refused" data-testid="export-refused">
      <Refusal error={error} />
      <Button variant="secondary" onClick={onClear}>
        {CLEAR_QUERY}
      </Button>
    </div>
  );
}
