/**
 * `ConditionRow` -- one condition of the query builder (10.1-UI-SPEC § 4-8; D-254, D-255,
 * D-256, D-260, D-262, D-266, D-271, D-272).
 *
 * Presentation only: the row renders the field list it is GIVEN (the server's allowlist),
 * holds no state, fetches nothing and edits a draft through `onChange`. Option values are
 * server keys; ids come from `useId()`; every label is React text. A key the vocabulary
 * does not know (a partly loaded URL) is displayed as such and never dropped.
 *
 * `groupIndex` and `index` are zero-based; the row shows them one-based.
 */

import { useId } from "react";
import type { ReactNode, Ref } from "react";

import type { DeletedSessionRef } from "../api/types.ts";
import type { DraftCondition, DraftValue } from "../format/queryState.ts";
import { utcIsoToLocalDisplay, zoneLabel } from "../format/queryTime.ts";
import { SESSION_DELETED_CONDITION, conditionDeletedParts } from "../format/session.ts";
import {
  BETWEEN_JOINER,
  CHOOSE_FIELD,
  CHOOSE_FIELD_FIRST,
  CHOOSE_VALUE,
  CONNECTOR_AND,
  CONNECTOR_OR,
  CONNECTOR_WHERE,
  LABEL_FIELD,
  LABEL_FROM,
  LABEL_OPERATOR,
  LABEL_TO,
  LABEL_VALUE,
  NOT_AN_OPERATOR,
  NOT_A_FIELD,
  NOT_A_VALUE,
  POWER_HINT,
  POWER_UNIT,
  REFUSED_MARK,
  REMOVE,
  SESSION_NOT_FOUND,
  SESSION_NOT_FOUND_HINT,
  STATE_HINT,
  conditionLabel,
  fieldLabel,
  nonexistentTime,
  opLabel,
  removeConditionName,
  sessionNotFoundTitle,
  timeHint,
} from "../format/query.ts";
import { Button } from "./Button.tsx";
import { CaptureText } from "./CaptureText.tsx";
import { ValueAnyOf } from "./ValueAnyOf.tsx";
import "./ConditionRow.css";

/** One field of the server's allowlist, as the route maps it from GET /query/fields. */
export interface FieldSpecView {
  key: string;
  type: "text" | "number" | "enum" | "boolean" | "time";
  ops: readonly string[];
  values: readonly { key: string; label: string; title?: string }[] | null;
}

export interface ConditionRowProps {
  groupIndex: number;
  index: number;
  connector: "where" | "and" | "or";
  condition: DraftCondition;
  fields: readonly FieldSpecView[];
  onChange: (next: DraftCondition) => void;
  onRemove?: () => void;
  refused?: "field" | "op" | "value" | null;
  errorId?: string;
  nonexistent?: boolean;
  /** Which input of a two-input time value is nonexistent; absent marks every time input. */
  nonexistentIndex?: number;
  fieldSelectRef?: Ref<HTMLSelectElement>;
  /** Tombstoned sessions from /query/fields; a missing key found here reads 'Session deleted'. */
  deletedSessions?: readonly DeletedSessionRef[];
}

type Shape = "none" | "single" | "pair" | "list";

const NO_VALUE_OPS: ReadonlySet<string> = new Set([
  "is_empty",
  "is_not_empty",
  "no_reading",
  "is_true",
  "is_false",
]);

function shapeOf(field: FieldSpecView | undefined, op: string): Shape {
  if (field === undefined || op === "" || NO_VALUE_OPS.has(op) || field.type === "boolean") {
    return "none";
  }
  if (op === "between") return "pair";
  if (op === "any_of") return "list";
  return "single";
}

function asText(value: DraftValue | undefined): string {
  return typeof value === "string" ? value : "";
}

function asPair(value: DraftValue | undefined): [string, string] {
  return Array.isArray(value) && value.length === 2 && !Array.isArray(value[0])
    ? [String(value[0]), String(value[1])]
    : ["", ""];
}

function asList(value: DraftValue | undefined): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}

export function ConditionRow({
  groupIndex,
  index,
  connector,
  condition,
  fields,
  onChange,
  onRemove,
  refused = null,
  errorId,
  nonexistent = false,
  nonexistentIndex,
  fieldSelectRef,
  deletedSessions = [],
}: ConditionRowProps) {
  const prefix = useId();
  const hintId = `${prefix}-hint`;
  const timeId = `${prefix}-time`;

  const field = fields.find((f) => f.key === condition.field);
  const fieldKnown = field !== undefined;
  const opKnown = field?.ops.includes(condition.op) ?? false;
  const shape = shapeOf(field, condition.op);
  const connectorWord =
    connector === "where" ? CONNECTOR_WHERE : connector === "and" ? CONNECTOR_AND : CONNECTOR_OR;

  const sessionField = condition.field === "session";
  const rawValue = asText(condition.value);
  const enumValues = field?.values ?? [];
  const enumKnown = rawValue === "" || enumValues.some((v) => v.key === rawValue);
  const sessionMissing =
    sessionField &&
    field?.type === "enum" &&
    (shape === "single"
      ? !enumKnown
      : shape === "list" &&
        asList(condition.value).some((k) => !enumValues.some((v) => v.key === k)));

  const missingKey = !sessionMissing
    ? null
    : shape === "single"
      ? rawValue
      : (asList(condition.value).find((k) => !enumValues.some((v) => v.key === k)) ?? null);
  const deletedRef =
    missingKey === null ? null : (deletedSessions.find((d) => d.session_key === missingKey) ?? null);
  const missingLabel = deletedRef !== null ? SESSION_DELETED_CONDITION : SESSION_NOT_FOUND;

  const timeValues =
    shape === "pair" ? asPair(condition.value) : shape === "single" ? [asText(condition.value)] : [];

  // --- Hints, in the order the spec lists them ---
  // UI-SPEC § 8 (review WR-06): the offset is computed for the value shown (the first of a
  // pair), or for now when empty. A `datetime-local` string with no offset parses as local.
  const shownTime = timeValues.find((t) => t !== "");
  const shownAt = shownTime === undefined ? null : new Date(shownTime);
  const zone = zoneLabel(
    shownAt === null || Number.isNaN(shownAt.getTime()) ? undefined : shownAt,
  );
  const hints: { id: string; text: string; node?: ReactNode }[] = [];
  if (condition.field === "power") hints.push({ id: hintId, text: POWER_HINT });
  if (condition.field === "state") hints.push({ id: hintId, text: STATE_HINT });
  if (sessionMissing && deletedRef !== null) {
    const parts = conditionDeletedParts(utcIsoToLocalDisplay(deletedRef.deleted_utc));
    hints.push({
      id: hintId,
      text: `${parts.before}${deletedRef.label}${parts.after}`,
      node: (
        <>
          {parts.before}
          <CaptureText text={deletedRef.label} />
          {parts.after}
        </>
      ),
    });
  } else if (sessionMissing) hints.push({ id: hintId, text: SESSION_NOT_FOUND_HINT });
  if (field?.type === "time") {
    hints.push({ id: hintId, text: timeHint(zone.zone, zone.offset) });
  }
  const nonexistentLocal =
    nonexistent && field?.type === "time"
      ? nonexistentIndex !== undefined
        ? (timeValues[nonexistentIndex] ?? "")
        : (timeValues.find((t) => t !== "") ?? "")
      : null;
  const hintTexts = hints.map((h) => h.text);
  const hasHint = hints.length > 0;

  const valueDescribed = [
    hasHint ? hintId : null,
    nonexistentLocal !== null ? timeId : null,
    refused === "value" && errorId ? errorId : null,
  ]
    .filter((x): x is string => x !== null)
    .join(" ");
  const fieldDescribedBy = [
    shape === "none" && hasHint ? hintId : null,
    refused === "field" && errorId ? errorId : null,
  ]
    .filter((x): x is string => x !== null)
    .join(" ");
  const opDescribedBy = refused === "op" && errorId ? errorId : "";

  function changeField(key: string) {
    const next = fields.find((f) => f.key === key);
    onChange({ field: key, op: next?.ops[0] ?? "" });
  }

  function changeOp(op: string) {
    const keep = shapeOf(field, op) === shape && shape !== "none";
    onChange(
      keep && condition.value !== undefined
        ? { field: condition.field, op, value: condition.value }
        : { field: condition.field, op },
    );
  }

  function setValue(value: DraftValue) {
    onChange({ field: condition.field, op: condition.op, value });
  }

  const valueProps = {
    "aria-invalid": refused === "value" ? (true as const) : undefined,
    "aria-describedby": valueDescribed === "" ? undefined : valueDescribed,
  };

  function textInput(label: string, value: string, set: (v: string) => void, numeric: boolean) {
    return (
      <input
        type="text"
        className="condition-row__input"
        aria-label={label}
        value={value}
        inputMode={numeric ? "numeric" : undefined}
        spellCheck={false}
        autoComplete="off"
        onChange={(e) => set(e.target.value)}
        {...valueProps}
      />
    );
  }

  function timeInput(label: string, value: string, set: (v: string) => void, at: number) {
    const bad =
      nonexistentLocal !== null && (nonexistentIndex === undefined || nonexistentIndex === at);
    return (
      <input
        type="datetime-local"
        step="60"
        className="condition-row__input"
        aria-label={label}
        value={value}
        onChange={(e) => set(e.target.value)}
        aria-invalid={bad || refused === "value" ? true : undefined}
        aria-describedby={valueDescribed === "" ? undefined : valueDescribed}
      />
    );
  }

  function valueControl() {
    if (field === undefined || shape === "none") return null;
    if (field.type === "enum") {
      if (shape === "list") {
        return (
          <ValueAnyOf
            options={enumValues}
            selected={asList(condition.value)}
            onChange={(next) => setValue(next)}
            describedBy={valueDescribed === "" ? undefined : valueDescribed}
            invalid={refused === "value"}
            unknownLabel={sessionField ? missingLabel : NOT_A_VALUE}
            unknownTitle={sessionField ? sessionNotFoundTitle : undefined}
          />
        );
      }
      return (
        <select
          className="condition-row__select"
          aria-label={LABEL_VALUE}
          value={rawValue}
          title={sessionMissing ? sessionNotFoundTitle(rawValue) : undefined}
          onChange={(e) => setValue(e.target.value)}
          {...valueProps}
        >
          {rawValue === "" ? <option value="">{CHOOSE_VALUE}</option> : null}
          {!enumKnown ? (
            <option
              value={rawValue}
              title={sessionMissing ? sessionNotFoundTitle(rawValue) : undefined}
            >
              {sessionMissing ? missingLabel : NOT_A_VALUE}
            </option>
          ) : null}
          {enumValues.map((v) => (
            <option key={v.key} value={v.key} title={v.title}>
              {v.label}
            </option>
          ))}
        </select>
      );
    }
    if (field.type === "time") {
      if (shape === "pair") {
        const [from, to] = asPair(condition.value);
        return (
          <>
            {timeInput(LABEL_FROM, from, (v) => setValue([v, to]), 0)}
            <span className="condition-row__word">{BETWEEN_JOINER}</span>
            {timeInput(LABEL_TO, to, (v) => setValue([from, v]), 1)}
          </>
        );
      }
      return timeInput(LABEL_VALUE, asText(condition.value), (v) => setValue(v), 0);
    }
    const numeric = field.type === "number";
    const unit =
      condition.field === "power" ? (
        <span className="condition-row__word">{POWER_UNIT}</span>
      ) : null;
    if (shape === "pair") {
      const [from, to] = asPair(condition.value);
      return (
        <>
          {textInput(LABEL_FROM, from, (v) => setValue([v, to]), numeric)}
          <span className="condition-row__word">{BETWEEN_JOINER}</span>
          {textInput(LABEL_TO, to, (v) => setValue([from, v]), numeric)}
          {unit}
        </>
      );
    }
    return (
      <>
        {textInput(LABEL_VALUE, asText(condition.value), (v) => setValue(v), numeric)}
        {unit}
      </>
    );
  }

  const [glyph, ...markRest] = REFUSED_MARK.split(" ");
  const control = valueControl();
  const rowClass = `condition-row${refused ? " condition-row--refused" : ""}`;

  return (
    <div
      className={rowClass}
      role="group"
      aria-label={conditionLabel(index + 1, groupIndex + 1)}
    >
      <div className="condition-row__line">
        <span className="condition-row__connector">
          {refused ? (
            <span className="condition-row__refused">
              <span aria-hidden="true">{glyph}</span> {markRest.join(" ")}
            </span>
          ) : (
            <span aria-hidden="true">{connectorWord}</span>
          )}
        </span>
        <select
          ref={fieldSelectRef}
          className="condition-row__select condition-row__select--field"
          aria-label={LABEL_FIELD}
          value={condition.field}
          aria-invalid={refused === "field" ? true : undefined}
          aria-describedby={fieldDescribedBy === "" ? undefined : fieldDescribedBy}
          onChange={(e) => changeField(e.target.value)}
        >
          {condition.field === "" ? <option value="">{CHOOSE_FIELD}</option> : null}
          {!fieldKnown && condition.field !== "" ? (
            <option value={condition.field}>{NOT_A_FIELD}</option>
          ) : null}
          {fields.map((f) => (
            <option key={f.key} value={f.key}>
              {fieldLabel(f.key)}
            </option>
          ))}
        </select>
        <select
          className="condition-row__select condition-row__select--op"
          aria-label={LABEL_OPERATOR}
          value={condition.op}
          disabled={condition.field === ""}
          aria-invalid={refused === "op" ? true : undefined}
          aria-describedby={opDescribedBy === "" ? undefined : opDescribedBy}
          onChange={(e) => changeOp(e.target.value)}
        >
          {condition.field === "" ? (
            <option value="">{CHOOSE_FIELD_FIRST}</option>
          ) : null}
          {condition.field !== "" && fieldKnown && condition.op !== "" && !opKnown ? (
            <option value={condition.op}>{NOT_AN_OPERATOR}</option>
          ) : null}
          {condition.field !== "" && !fieldKnown ? (
            <option value={condition.op}>{NOT_AN_OPERATOR}</option>
          ) : null}
          {(field?.ops ?? []).map((op) => (
            <option key={op} value={op}>
              {opLabel(op)}
            </option>
          ))}
        </select>
        {control !== null ? <div className="condition-row__value">{control}</div> : null}
        {onRemove ? (
          <Button
            variant="secondary"
            className="condition-row__remove"
            onClick={onRemove}
          >
            {REMOVE}{" "}
            <span className="visually-hidden">
              {removeConditionName(index + 1, groupIndex + 1).slice(REMOVE.length + 1)}
            </span>
          </Button>
        ) : null}
      </div>
      {hasHint || nonexistentLocal !== null ? (
        <div className="condition-row__hints">
          {hasHint ? (
            <p id={hintId} className="condition-row__hint">
              {hints.some((h) => h.node !== undefined)
                ? hints.map((h, i) => (
                    <span key={i}>
                      {i > 0 ? " " : ""}
                      {h.node ?? h.text}
                    </span>
                  ))
                : hintTexts.join(" ")}
            </p>
          ) : null}
          {nonexistentLocal !== null ? (
            <p id={timeId} className="condition-row__hint condition-row__hint--bad">
              {nonexistentTime(nonexistentLocal, zone.zone)}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
