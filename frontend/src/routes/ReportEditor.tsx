/**
 * `ReportEditor` -- the report editor at `/reports/new` and `/reports/:id/edit`
 * (10.2-UI-SPEC § 2; D-274, D-275, D-276, D-287, D-288, R-10.2-17, A-10.2-6).
 *
 * **The editor edits a local draft; nothing is written on a keystroke.** The draft is the
 * report's name, default scope and an ordered list of typed sections. The baseline is the
 * last loaded or saved state, held as the canonical wire text, so `edited` is a plain
 * comparison and a revert returns `Save report` to secondary.
 *
 * **The server is the only validator.** Text is counted in code points for the counter and
 * never capped, truncated, trimmed or `maxlength`-limited here: an over-cap section is
 * marked and the server refuses on save. A refusal's `operand` selects which block or
 * field to mark through a fixed pattern into an index, never into a selector or markup.
 *
 * **Reordering is explicit.** Move up / Move down swap with a neighbour; the end buttons keep
 * their slot with `visibility: hidden`. There is no drag-and-drop.
 *
 * **Replace targets the server's `existing_id`**, read from the refusal of the create; a
 * rename never overwrites. Names, headings and text are React text only.
 */

import { useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";

import { ApiError } from "../api/client.ts";
import {
  useCreateReport,
  useOverwriteReport,
  useRenameReport,
  useReport,
  useReportLimits,
  useSavedQueries,
  useSessions,
} from "../api/queries.ts";
import type {
  ReportDefinition,
  ReportRefusal,
  ReportScope,
  ReportSectionDef,
  SavedQuerySummary,
} from "../api/types.ts";
import { Button } from "../components/Button.tsx";
import { EmptyState } from "../components/EmptyState.tsx";
import { ErrorPanel } from "../components/ErrorPanel.tsx";
import { Refusal } from "../components/Refusal.tsx";
import { ScopePicker } from "../components/ScopePicker.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { RadiusStops } from "../components/RadiusStops.tsx";
import {
  COMPARE_SECTION_HINT,
  RADIUS_SAVED_HINT,
  RADIUS_UNIT,
  radiusDefaultNote,
} from "../format/compare.ts";
import { DEFAULT_RADIUS_M, RADIUS_STOPS_M } from "../format/compareRadius.ts";
import {
  ADD_COMPARE,
  ADD_PQC,
  ADD_SAVED_QUERY,
  ADD_SUMMARY,
  ADD_TEXT,
  BACK_TO_REPORTS,
  CLOSE_EDITOR,
  DEFAULT_SCOPE_HINT,
  DISCARD_CHANGES,
  DISCARD_CONFIRM,
  DUPLICATE_NAME_OFFER,
  EDITED_NOTICE,
  LOSSY_NOTICE,
  EDITOR_HEADING_EDIT,
  EDITOR_HEADING_NEW,
  GO_TO_QUERY,
  GO_TO_REPORTS,
  HEADING_HINT,
  INVALID_ID_BODY,
  INVALID_ID_HEADING,
  KEEP_EDITING,
  KEEP_EXISTING,
  LABEL_ADD_SECTION,
  LABEL_DEFAULT_SCOPE,
  LABEL_HEADING,
  LABEL_NAME,
  LABEL_SAVED_QUERY,
  LABEL_TEXT,
  MOVE_DOWN,
  MOVE_UP,
  NOT_FOUND_BODY,
  NOT_FOUND_HEADING,
  NO_SAVED_QUERIES,
  PQC_SECTION_DESCRIPTION,
  REMOVE_SECTION,
  RUN_REPORT,
  SAVED_QUERY_MISSING_HINT,
  SAVED_QUERY_NOT_FOUND,
  SAVED_QUERY_PLACEHOLDER,
  SAVE_REPORT,
  SECTIONS_HEADING,
  SKELETON_REPORT,
  SUMMARY_SECTION_DESCRIPTION,
  movedStatus,
  removedStatus,
  replaceLabel,
  savedStatus,
  sectionLegend,
  sectionLimitReason,
  sectionTypeLabel,
  textCounter,
} from "../format/report.ts";
import { sortKey } from "../format/sortKey.ts";
import "./ReportEditor.css";
import { pageTitle, VIEW_LABEL } from "../format/titles.ts";

// --- The draft ---

interface Block {
  /** Stable client key for React keys and focus refs; never wire text. */
  key: number;
  def: ReportSectionDef;
}

interface Draft {
  name: string;
  scope: ReportScope;
  blocks: Block[];
}

/** The last loaded or saved state, as the canonical wire text. */
interface Baseline {
  name: string;
  definition: string;
}

interface Form {
  /**
   * The route states this form belongs to: `new` or `edit:{id}`. A create that succeeds
   * adopts both, so the route replace keeps this same draft instead of reloading it.
   */
  keys: string[];
  draft: Draft;
  baseline: Baseline;
  /**
   * WR-09: the stored definition held something the draft cannot represent (a section of
   * an unrecognised type, a field of the wrong kind, an unreadable scope). Set only on
   * load; a successful save replaces the form and clears it.
   */
  lossy?: boolean;
}

const EMPTY_SCOPE: ReportScope = { kind: "sessions", sessions: [] };

function sectionToWire(def: ReportSectionDef): ReportSectionDef {
  switch (def.type) {
    case "text":
      return { type: "text", text: def.text };
    case "query":
      return { type: "query", saved_query_id: def.saved_query_id, heading: def.heading };
    case "pqc":
      return { type: "pqc" };
    case "compare":
      return { type: "compare", radius_m: def.radius_m };
    case "summary":
      return { type: "summary" };
    default: {
      const unreachable: never = def;
      return unreachable;
    }
  }
}

function scopeToWire(scope: ReportScope): ReportScope {
  return scope.kind === "sessions"
    ? { kind: "sessions", sessions: [...scope.sessions] }
    : { kind: "dates", from: scope.from, to: scope.to };
}

/** The definition text sent on save, and the text the baseline is compared through. */
function definitionText(draft: Draft): string {
  const definition: ReportDefinition = {
    v: 1,
    default_scope: scopeToWire(draft.scope),
    sections: draft.blocks.map((b) => sectionToWire(b.def)),
  };
  return JSON.stringify(definition);
}

const isObject = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

/**
 * Each parser below is tolerant (an invalid stored definition still opens) but never
 * silent: it reports `lossy` whenever the draft it returns cannot represent the stored
 * value exactly, so the editor can say so before a save overwrites it (WR-09, D-276).
 */
function parseScope(value: unknown): { scope: ReportScope; lossy: boolean } {
  if (isObject(value)) {
    if (value.kind === "sessions" && Array.isArray(value.sessions)) {
      const sessions = value.sessions.filter((s): s is string => typeof s === "string");
      return {
        scope: { kind: "sessions", sessions },
        lossy: sessions.length !== value.sessions.length,
      };
    }
    if (value.kind === "dates" && typeof value.from === "string" && typeof value.to === "string") {
      return { scope: { kind: "dates", from: value.from, to: value.to }, lossy: false };
    }
  }
  return { scope: EMPTY_SCOPE, lossy: true };
}

function parseSection(value: unknown): { def: ReportSectionDef | null; lossy: boolean } {
  if (!isObject(value)) return { def: null, lossy: true };
  switch (value.type) {
    case "text":
      return {
        def: { type: "text", text: typeof value.text === "string" ? value.text : "" },
        lossy: typeof value.text !== "string",
      };
    case "query": {
      const idOk = typeof value.saved_query_id === "number";
      const headingOk =
        value.heading === null || (typeof value.heading === "string" && value.heading !== "");
      return {
        def: {
          type: "query",
          saved_query_id: idOk ? (value.saved_query_id as number) : 0,
          heading: typeof value.heading === "string" && value.heading !== "" ? value.heading : null,
        },
        lossy: !idOk || !headingOk,
      };
    }
    case "pqc":
      return { def: { type: "pqc" }, lossy: false };
    case "summary":
      return { def: { type: "summary" }, lossy: false };
    case "compare": {
      const r = value.radius_m;
      const ok =
        typeof r === "number" &&
        Number.isInteger(r) &&
        r >= RADIUS_STOPS_M[0]! &&
        r <= RADIUS_STOPS_M[RADIUS_STOPS_M.length - 1]!;
      return {
        def: { type: "compare", radius_m: ok ? (r as number) : DEFAULT_RADIUS_M },
        lossy: !ok,
      };
    }
    default:
      return { def: null, lossy: true };
  }
}

/** A stored definition into scope and sections, and whether anything could not be kept. */
function parseDefinition(text: string): {
  scope: ReportScope;
  sections: ReportSectionDef[];
  lossy: boolean;
} {
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return { scope: EMPTY_SCOPE, sections: [], lossy: true };
  }
  if (!isObject(parsed)) return { scope: EMPTY_SCOPE, sections: [], lossy: true };
  const raw = Array.isArray(parsed.sections) ? parsed.sections : [];
  const scope = parseScope(parsed.default_scope);
  const sections = raw.map(parseSection);
  return {
    scope: scope.scope,
    sections: sections
      .map((s) => s.def)
      .filter((s): s is ReportSectionDef => s !== null),
    lossy: !Array.isArray(parsed.sections) || scope.lossy || sections.some((s) => s.lossy),
  };
}

// --- Refusal operands (a fixed pattern into an index, T-10.2-72) ---

const SECTION_OPERAND = /^sections\[(\d+)\](?:\.(saved_query_id|heading|text|radius_m))?/;

type Mark =
  | { kind: "name" }
  | { kind: "scope" }
  | { kind: "section"; index: number; part: "saved_query_id" | "heading" | "text" | "radius_m" | null };

function markOf(operand: string | undefined): Mark | null {
  if (typeof operand !== "string") return null;
  if (operand === "name") return { kind: "name" };
  if (operand.startsWith("default_scope")) return { kind: "scope" };
  const m = SECTION_OPERAND.exec(operand);
  if (m === null) return null;
  return {
    kind: "section",
    index: Number(m[1]),
    part: (m[2] as "saved_query_id" | "heading" | "text" | "radius_m" | undefined) ?? null,
  };
}

const operandOf = (error: unknown): string | undefined =>
  error instanceof ApiError ? error.refusal?.operand : undefined;

// --- Focus targets ---

type FocusTarget =
  | { to: "first" | "remove" | "up" | "down"; key: number }
  | { to: "add" | "save" | "name" | "keep" | "close" };

// --- The component ---

export function ReportEditor({ mode }: { mode: "create" | "edit" }) {
  useEffect(() => {
    document.title = pageTitle("reportEditor");
  }, []);
  const params = useParams();
  const navigate = useNavigate();
  // A create replaces the route with the edit route, which may mount a fresh editor; the
  // saved name rides in the navigation state so the status line and the focus survive it.
  const arrived = (useLocation().state as { savedName?: unknown } | null)?.savedName;
  const arrivedName = typeof arrived === "string" ? arrived : null;
  const idText = params.id;
  const idValid = mode === "edit" && idText !== undefined && /^\d+$/.test(idText);
  const id = idValid ? Number(idText) : Number.NaN;
  const formKey = mode === "create" ? "new" : `edit:${idText ?? ""}`;

  const report = useReport(id, idValid);
  const limits = useReportLimits();
  const saved = useSavedQueries(true);
  const sessions = useSessions();
  const create = useCreateReport();
  const overwrite = useOverwriteReport();
  const rename = useRenameReport();

  const headingId = useId();
  const nameId = useId();
  const scopeHintId = useId();
  const noticeId = useId();
  const lossyId = useId();
  const loadErrorId = useId();
  const saveErrorId = useId();
  const limitReasonId = useId();

  const [form, setForm] = useState<Form | null>(null);
  const live = form !== null && form.keys.includes(formKey) ? form : null;
  const nextKey = useRef(1);
  const justSaved = useRef(false);

  const [saveError, setSaveError] = useState<unknown>(null);
  const [offer, setOffer] = useState<{ id: number; name: string } | null>(null);
  const [savedOnce, setSavedOnce] = useState(false);
  const [saving, setSaving] = useState(false);
  const [confirmClose, setConfirmClose] = useState(false);
  const [status, setStatus] = useState(arrivedName === null ? "" : savedStatus(arrivedName));

  const refs = useRef(new Map<string, HTMLElement>());
  const pending = useRef<FocusTarget | null>(arrivedName === null ? null : { to: "save" });
  const nameRef = useRef<HTMLInputElement>(null);
  const addRef = useRef<HTMLButtonElement>(null);
  const saveRef = useRef<HTMLButtonElement>(null);
  const keepRef = useRef<HTMLButtonElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);

  // --- Build the draft once its inputs exist; later refetches never clobber an edit ---
  const reportData = report.data;
  const sessionList = sessions.data;
  const sessionsPending = sessions.isPending;
  useEffect(() => {
    if (form !== null && form.keys.includes(formKey)) return;
    if (mode === "edit") {
      if (reportData === undefined || reportData.id !== id) return;
      const parsed = parseDefinition(reportData.definition);
      const blocks = parsed.sections.map((def) => ({ key: nextKey.current++, def }));
      const draft: Draft = { name: reportData.name, scope: parsed.scope, blocks };
      setForm({
        keys: [formKey],
        draft,
        // WR-09: a lossy load keeps the STORED text as the baseline, so the draft reads
        // as edited (it does differ from the stored report) and Save sends it in full.
        baseline: {
          name: draft.name,
          definition: parsed.lossy ? reportData.definition : definitionText(draft),
        },
        lossy: parsed.lossy,
      });
      return;
    }
    if (sessionsPending) return;
    const newest = [...(sessionList ?? [])].sort((a, b) => sortKey(b) - sortKey(a))[0];
    const draft: Draft = {
      name: "",
      scope: { kind: "sessions", sessions: newest === undefined ? [] : [newest.session_key] },
      blocks: [],
    };
    setForm({
      keys: [formKey],
      draft,
      baseline: { name: "", definition: definitionText(draft) },
    });
  }, [form, formKey, mode, id, reportData, sessionList, sessionsPending]);

  // Focus after the render that created or removed the control (refs, never DOM lookups).
  useEffect(() => {
    const target = pending.current;
    if (target === null) return;
    let node: HTMLElement | null | undefined;
    switch (target.to) {
      case "add":
        node = addRef.current;
        break;
      case "save":
        node = saveRef.current;
        break;
      case "name":
        node = nameRef.current;
        break;
      case "keep":
        node = keepRef.current;
        break;
      case "close":
        node = closeRef.current;
        break;
      default:
        node = refs.current.get(`${target.key}:${target.to}`);
    }
    if (node === null || node === undefined) return;
    pending.current = null;
    node.focus();
  });

  const reg = (key: number, part: string) => (node: HTMLElement | null) => {
    if (node === null) refs.current.delete(`${key}:${part}`);
    else refs.current.set(`${key}:${part}`, node);
  };

  // --- Early states ---
  if (mode === "edit" && !idValid) {
    return (
      <section className="report-editor" data-testid="report-invalid-id">
        <EmptyState
          heading={INVALID_ID_HEADING}
          body={INVALID_ID_BODY}
          action={{ label: GO_TO_REPORTS, onClick: () => void navigate("/reports") }}
        />
      </section>
    );
  }
  if (mode === "edit" && report.error !== null && report.error !== undefined && live === null) {
    if (report.error instanceof ApiError && report.error.status === 404) {
      return (
        <section className="report-editor" data-testid="report-not-found">
          <EmptyState
            heading={NOT_FOUND_HEADING}
            body={NOT_FOUND_BODY}
            action={{ label: GO_TO_REPORTS, onClick: () => void navigate("/reports") }}
          />
        </section>
      );
    }
    return (
      <section className="report-editor">
        <Refusal error={report.error} onRetry={() => void report.refetch()} />
      </section>
    );
  }
  if (live === null) {
    return (
      <section className="report-editor">
        <Skeleton variant="rows" count={4} label={SKELETON_REPORT} />
      </section>
    );
  }

  // --- Derived state ---
  const { draft, baseline } = live;
  const lossy = live.lossy === true;
  const edited = draft.name !== baseline.name || definitionText(draft) !== baseline.definition;
  const maxSections = limits.data?.max_sections ?? Number.POSITIVE_INFINITY;
  const maxText = limits.data?.max_text_chars;
  const atLimit = draft.blocks.length >= maxSections;
  const savedList: SavedQuerySummary[] | undefined = saved.data;
  const loadRefusal: ReportRefusal | null =
    mode === "edit" && !savedOnce && report.data?.valid === false ? report.data.refusal : null;

  const saveMark = markOf(operandOf(saveError));
  const loadMark = !edited && saveError === null ? markOf(loadRefusal?.operand) : null;
  const mark = saveMark ?? loadMark;
  const markId = saveMark !== null ? saveErrorId : loadErrorId;
  const sectionMark =
    mark !== null && mark.kind === "section" && mark.index < draft.blocks.length ? mark : null;
  const nameMarked = mark?.kind === "name";
  const scopeMarked = mark?.kind === "scope";
  const errorInName = saveMark?.kind === "name";

  // --- Edits ---
  function setDraft(next: Draft) {
    setForm((f) => (f === null ? f : { ...f, draft: next }));
  }

  function edit(next: Draft) {
    setDraft(next);
    setSaveError(null);
    setOffer(null);
    setConfirmClose(false);
    setStatus("");
  }

  function setBlock(at: number, def: ReportSectionDef) {
    edit({ ...draft, blocks: draft.blocks.map((b, i) => (i === at ? { ...b, def } : b)) });
  }

  function add(def: ReportSectionDef) {
    const key = nextKey.current++;
    edit({ ...draft, blocks: [...draft.blocks, { key, def }] });
    pending.current = { to: "first", key };
  }

  function move(at: number, by: -1 | 1, pressed: "up" | "down") {
    const to = at + by;
    if (to < 0 || to >= draft.blocks.length) return;
    const blocks = [...draft.blocks];
    [blocks[at], blocks[to]] = [blocks[to], blocks[at]];
    const moved = blocks[to];
    edit({ ...draft, blocks });
    const hiddenNow = (pressed === "up" && to === 0) || (pressed === "down" && to === blocks.length - 1);
    const other = pressed === "up" ? "down" : "up";
    pending.current = { to: hiddenNow ? other : pressed, key: moved.key };
    setStatus(movedStatus(sectionTypeLabel(moved.def.type), to + 1, blocks.length));
  }

  function remove(at: number) {
    const next = draft.blocks.filter((_, i) => i !== at);
    const neighbour = draft.blocks[at + 1] ?? draft.blocks[at - 1];
    edit({ ...draft, blocks: next });
    pending.current = neighbour === undefined ? { to: "add" } : { to: "remove", key: neighbour.key };
    setStatus(removedStatus(at + 1));
  }

  // --- Save ---
  function settled(reportId: number, name: string, next: Draft) {
    setForm({
      keys: mode === "create" ? [formKey, `edit:${reportId}`] : [formKey],
      draft: next,
      baseline: { name: next.name, definition: definitionText(next) },
    });
    setSavedOnce(true);
    justSaved.current = true;
    setSaveError(null);
    setOffer(null);
    setStatus(savedStatus(name));
    if (mode === "create") void navigate(`/reports/${reportId}/edit`, { replace: true, state: { savedName: name } });
  }

  // Save is disabled while a save runs and a disabled button cannot take focus, so the
  // focus request is made as the busy flag clears, in the same batch.
  function focusSaveIfSettled() {
    if (!justSaved.current) return;
    justSaved.current = false;
    pending.current = { to: "save" };
  }

  async function save() {
    if (saving) return;
    setSaving(true);
    setSaveError(null);
    setOffer(null);
    setStatus("");
    const sent = draft;
    const definition = definitionText(sent);
    try {
      if (mode === "create") {
        let made;
        try {
          made = await create.mutateAsync({ name: sent.name, definition });
        } catch (error) {
          setSaveError(error);
          if (error instanceof ApiError && typeof error.refusal?.existing_id === "number") {
            setOffer({ id: error.refusal.existing_id, name: error.refusal.existing_name ?? "" });
          }
          return;
        }
        settled(made?.id ?? Number.NaN, made?.name ?? sent.name, sent);
        return;
      }
      let current = baseline;
      if (sent.name !== baseline.name) {
        try {
          await rename.mutateAsync({ id, name: sent.name });
        } catch (error) {
          setSaveError(error);
          return;
        }
        current = { ...baseline, name: sent.name };
        setForm((f) => (f === null ? f : { ...f, baseline: current }));
      }
      if (definition !== baseline.definition) {
        try {
          await overwrite.mutateAsync({ id, definition });
        } catch (error) {
          setSaveError(error);
          return;
        }
      }
      settled(id, sent.name, sent);
    } finally {
      setSaving(false);
      focusSaveIfSettled();
    }
  }

  async function replace() {
    if (offer === null || saving) return;
    setSaving(true);
    const sent = draft;
    const target = offer;
    setOffer(null);
    try {
      const done = await overwrite.mutateAsync({ id: target.id, definition: definitionText(sent) });
      const name = done?.name ?? (target.name === "" ? sent.name : target.name);
      settled(target.id, name, { ...sent, name });
    } catch (error) {
      setSaveError(error);
    } finally {
      setSaving(false);
      focusSaveIfSettled();
    }
  }

  function keepExisting() {
    setOffer(null);
    pending.current = { to: "name" };
    setStatus("");
  }

  // --- Close ---
  const closeTarget = mode === "edit" ? `/reports/${id}` : "/reports";

  function close() {
    if (!edited) {
      void navigate(closeTarget);
      return;
    }
    setConfirmClose(true);
    pending.current = { to: "keep" };
  }

  function keepEditing() {
    setConfirmClose(false);
    pending.current = { to: "close" };
  }

  function onKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (event.key !== "Escape" || event.defaultPrevented) return;
    if (offer !== null) {
      event.preventDefault();
      keepExisting();
    } else if (confirmClose) {
      event.preventDefault();
      keepEditing();
    }
  }

  // --- Render ---
  const savedUsable = saved.isSuccess && savedList !== undefined && savedList.length > 0;

  return (
    <section className="report-editor" onKeyDown={onKeyDown}>
      <h1 className="visually-hidden">{VIEW_LABEL.reportEditor}</h1>
      <Link to="/reports" className="report-editor__back">
        {BACK_TO_REPORTS}
      </Link>
      <h2 id={headingId} className="report-editor__heading">
        {mode === "create" ? EDITOR_HEADING_NEW : EDITOR_HEADING_EDIT}
      </h2>

      {loadRefusal !== null ? (
        <ErrorPanel id={loadErrorId} status={422} refusal={loadRefusal} />
      ) : null}
      {lossy ? (
        <p id={lossyId} className="report-editor__lossy" data-testid="report-lossy">
          {LOSSY_NOTICE}
        </p>
      ) : null}

      <div className="report-editor__panel">
        <div className="report-editor__field">
          <label className="report-editor__label" htmlFor={nameId}>
            {LABEL_NAME}
          </label>
          <input
            id={nameId}
            ref={nameRef}
            type="text"
            className="report-editor__input"
            value={draft.name}
            aria-invalid={nameMarked ? true : undefined}
            aria-describedby={nameMarked ? markId : undefined}
            onChange={(event) => edit({ ...draft, name: event.target.value })}
          />
          {errorInName && saveError !== null ? (
            <div className="report-editor__refusal">
              <Refusal error={saveError} id={saveErrorId} />
            </div>
          ) : null}
          {offer !== null ? (
            <div className="report-editor__offer" data-testid="report-overwrite">
              <p className="report-editor__sentence">{DUPLICATE_NAME_OFFER}</p>
              <div className="report-editor__actions">
                <Button variant="danger" disabled={saving} onClick={() => void replace()}>
                  {replaceLabel(offer.name)}
                </Button>
                <Button variant="secondary" onClick={keepExisting}>
                  {KEEP_EXISTING}
                </Button>
              </div>
            </div>
          ) : null}
        </div>
        <div className="report-editor__field">
          <ScopePicker
            label={LABEL_DEFAULT_SCOPE}
            value={draft.scope}
            sessions={sessions.data}
            invalid={scopeMarked}
            describedBy={scopeMarked ? `${scopeHintId} ${markId}` : scopeHintId}
            onChange={(scope) => edit({ ...draft, scope })}
          />
          <p id={scopeHintId} className="report-editor__hint">
            {DEFAULT_SCOPE_HINT}
          </p>
        </div>
      </div>

      <h3 className="report-editor__sections-heading">{SECTIONS_HEADING}</h3>

      {saved.isError ? (
        <div data-testid="saved-queries-refused">
          <Refusal error={saved.error} onRetry={() => void saved.refetch()} />
        </div>
      ) : null}

      <div className="report-editor__blocks">
        {draft.blocks.map((block, at) => {
          const n = at + 1;
          const def = block.def;
          const marked = sectionMark !== null && sectionMark.index === at ? sectionMark : null;
          const first = at === 0;
          const last = at === draft.blocks.length - 1;
          const controlId = `${headingId}-s${block.key}`;
          const missing =
            def.type === "query" &&
            saved.isSuccess &&
            savedList !== undefined &&
            def.saved_query_id !== 0 &&
            !savedList.some((q) => q.id === def.saved_query_id);
          const describe = (part: "saved_query_id" | "heading" | "text" | "radius_m") =>
            marked !== null && marked.part === part ? markId : undefined;
          const textLength = def.type === "text" ? Array.from(def.text).length : 0;
          const over = def.type === "text" && maxText !== undefined && textLength > maxText;
          return (
            <fieldset
              key={block.key}
              className={`report-section-editor${marked !== null ? " report-section-editor--refused" : ""}`}
            >
              <legend className="report-section-editor__legend">
                {sectionLegend(n, def.type)}
                {marked !== null ? (
                  <span className="report-section-editor__refused">
                    {" "}
                    <span aria-hidden="true">✕</span> Refused
                  </span>
                ) : null}
              </legend>
              <div className="report-section-editor__actions">
                <Button
                  variant="secondary"
                  ref={reg(block.key, "up")}
                  style={first ? { visibility: "hidden" } : undefined}
                  onClick={() => move(at, -1, "up")}
                >
                  {MOVE_UP}{" "}
                  <span className="visually-hidden">{`section ${n}`}</span>
                </Button>
                <Button
                  variant="secondary"
                  ref={reg(block.key, "down")}
                  style={last ? { visibility: "hidden" } : undefined}
                  onClick={() => move(at, 1, "down")}
                >
                  {MOVE_DOWN}{" "}
                  <span className="visually-hidden">{`section ${n}`}</span>
                </Button>
                <Button
                  variant="secondary"
                  ref={(node) => {
                    reg(block.key, "remove")(node);
                    if (def.type === "pqc" || def.type === "summary") reg(block.key, "first")(node);
                  }}
                  onClick={() => remove(at)}
                >
                  {REMOVE_SECTION}{" "}
                  <span className="visually-hidden">{n}</span>
                </Button>
              </div>

              {def.type === "query" ? (
                <div className="report-section-editor__body">
                  <div className="report-section-editor__field">
                    <label className="report-editor__label" htmlFor={`${controlId}-q`}>
                      {LABEL_SAVED_QUERY}
                    </label>
                    <select
                      id={`${controlId}-q`}
                      ref={reg(block.key, "first")}
                      className="report-editor__input"
                      disabled={!savedUsable}
                      value={missing ? "missing" : def.saved_query_id === 0 ? "" : String(def.saved_query_id)}
                      aria-invalid={marked !== null && marked.part === "saved_query_id" ? true : undefined}
                      aria-describedby={
                        [
                          describe("saved_query_id"),
                          missing ? `${controlId}-missing` : undefined,
                          saved.isSuccess && savedList?.length === 0 ? `${controlId}-none` : undefined,
                        ]
                          .filter((x): x is string => x !== undefined)
                          .join(" ") || undefined
                      }
                      onChange={(event) => {
                        const value = event.target.value;
                        setBlock(at, {
                          ...def,
                          saved_query_id: value === "" || value === "missing" ? 0 : Number(value),
                        });
                      }}
                    >
                      {missing ? (
                        <option value="missing" title={`saved query id ${def.saved_query_id}`}>
                          {SAVED_QUERY_NOT_FOUND}
                        </option>
                      ) : null}
                      <option value="">{SAVED_QUERY_PLACEHOLDER}</option>
                      {(savedList ?? []).map((q) => (
                        <option key={q.id} value={String(q.id)}>
                          {q.name}
                        </option>
                      ))}
                    </select>
                    {missing ? (
                      <p id={`${controlId}-missing`} className="report-editor__hint">
                        {SAVED_QUERY_MISSING_HINT}
                      </p>
                    ) : null}
                    {saved.isSuccess && savedList?.length === 0 ? (
                      <p id={`${controlId}-none`} className="report-editor__hint">
                        {NO_SAVED_QUERIES} <Link to="/query">{GO_TO_QUERY}</Link>
                      </p>
                    ) : null}
                  </div>
                  <div className="report-section-editor__field">
                    <label className="report-editor__label" htmlFor={`${controlId}-h`}>
                      {LABEL_HEADING}
                    </label>
                    <input
                      id={`${controlId}-h`}
                      type="text"
                      className="report-editor__input"
                      value={def.heading ?? ""}
                      aria-invalid={marked !== null && marked.part === "heading" ? true : undefined}
                      aria-describedby={[describe("heading"), `${controlId}-hh`]
                        .filter((x): x is string => x !== undefined)
                        .join(" ")}
                      onChange={(event) =>
                        setBlock(at, {
                          ...def,
                          heading: event.target.value === "" ? null : event.target.value,
                        })
                      }
                    />
                    <p id={`${controlId}-hh`} className="report-editor__hint">
                      {HEADING_HINT}
                    </p>
                  </div>
                </div>
              ) : null}

              {def.type === "pqc" ? (
                <p className="report-editor__hint">{PQC_SECTION_DESCRIPTION}</p>
              ) : null}
              {def.type === "summary" ? (
                <p className="report-editor__hint">{SUMMARY_SECTION_DESCRIPTION}</p>
              ) : null}

              {def.type === "compare" ? (
                <div className="report-section-editor__body">
                  <p className="report-editor__hint">{COMPARE_SECTION_HINT}</p>
                  <RadiusStops
                    value={def.radius_m}
                    showCustom={!RADIUS_STOPS_M.includes(def.radius_m)}
                    onChange={(r) => setBlock(at, { type: "compare", radius_m: r })}
                    firstRef={reg(block.key, "first")}
                    invalid={marked !== null && marked.part === "radius_m"}
                    describedBy={describe("radius_m")}
                  />
                  <p className="report-editor__hint report-section-editor__radius-note">
                    <span>{RADIUS_UNIT}</span>{" "}
                    <span>{radiusDefaultNote(def.radius_m === DEFAULT_RADIUS_M)}</span>
                  </p>
                  <p className="report-editor__hint">{RADIUS_SAVED_HINT}</p>
                </div>
              ) : null}

              {def.type === "text" ? (
                <div className="report-section-editor__body">
                  <label className="report-editor__label" htmlFor={`${controlId}-t`}>
                    {LABEL_TEXT}
                  </label>
                  <textarea
                    id={`${controlId}-t`}
                    ref={reg(block.key, "first")}
                    className="report-editor__input report-editor__textarea"
                    rows={8}
                    spellCheck={true}
                    value={def.text}
                    aria-invalid={over || (marked !== null && marked.part === "text") ? true : undefined}
                    aria-describedby={[describe("text"), maxText === undefined ? undefined : `${controlId}-c`]
                      .filter((x): x is string => x !== undefined)
                      .join(" ") || undefined}
                    onChange={(event) => setBlock(at, { type: "text", text: event.target.value })}
                  />
                  {maxText !== undefined ? (
                    <p
                      id={`${controlId}-c`}
                      className={`report-section-editor__counter${over ? " report-section-editor__counter--over" : ""}`}
                    >
                      {textCounter(textLength, maxText)}
                    </p>
                  ) : null}
                </div>
              ) : null}
            </fieldset>
          );
        })}
      </div>

      <div className="report-editor__add" role="group" aria-label={LABEL_ADD_SECTION}>
        <span className="report-editor__label" aria-hidden="true">
          {LABEL_ADD_SECTION}
        </span>
        {(
          [
            [ADD_SAVED_QUERY, { type: "query", saved_query_id: 0, heading: null }],
            [ADD_PQC, { type: "pqc" }],
            [ADD_SUMMARY, { type: "summary" }],
            [ADD_COMPARE, { type: "compare", radius_m: DEFAULT_RADIUS_M }],
            [ADD_TEXT, { type: "text", text: "" }],
          ] as const
        ).map(([label, def], index) => (
          <Button
            key={label}
            variant="secondary"
            ref={index === 0 ? addRef : undefined}
            disabled={atLimit}
            aria-describedby={atLimit ? limitReasonId : undefined}
            onClick={() => add({ ...def })}
          >
            {label}
          </Button>
        ))}
        {atLimit ? (
          <p id={limitReasonId} className="report-editor__hint">
            {sectionLimitReason(maxSections)}
          </p>
        ) : null}
      </div>

      <div className="report-editor__commands">
        <Button
          variant={edited ? "primary" : "secondary"}
          ref={saveRef}
          disabled={saving}
          aria-describedby={lossy ? lossyId : undefined}
          onClick={() => void save()}
        >
          {SAVE_REPORT}
        </Button>
        {mode === "edit" ? (
          edited ? (
            <Button variant="secondary" disabled aria-describedby={noticeId}>
              {RUN_REPORT}
            </Button>
          ) : (
            <Link to={`/reports/${id}`} className="btn btn--secondary">
              {RUN_REPORT}
            </Link>
          )
        ) : null}
        <Button variant="secondary" ref={closeRef} onClick={close}>
          {CLOSE_EDITOR}
        </Button>
      </div>

      {edited ? (
        <p id={noticeId} className="report-editor__hint" data-testid="report-edited">
          {EDITED_NOTICE}
        </p>
      ) : null}

      {confirmClose ? (
        <div className="report-editor__confirm" data-testid="report-discard">
          <p className="report-editor__sentence">{DISCARD_CONFIRM}</p>
          <div className="report-editor__actions">
            <Button variant="danger" onClick={() => void navigate(closeTarget)}>
              {DISCARD_CHANGES}
            </Button>
            <Button variant="secondary" ref={keepRef} onClick={keepEditing}>
              {KEEP_EDITING}
            </Button>
          </div>
        </div>
      ) : null}

      {saveError !== null && !errorInName ? (
        <div className="report-editor__refusal" data-testid="report-save-refused">
          <Refusal error={saveError} id={saveErrorId} />
        </div>
      ) : null}

      <p className="visually-hidden" role="status" data-testid="report-status">
        {status}
      </p>
    </section>
  );
}
