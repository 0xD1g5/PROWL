/**
 * `QueryGroup` -- one group block of the query builder (10.1-UI-SPEC § 2; D-258).
 *
 * A `<fieldset>` holding the group sentence with its `MatchSwitch`, one `ConditionRow` per
 * condition, `Add condition` and (with two or more groups) `Remove group`. It edits the
 * draft through `onChange` only. The condition limit arrives as a prop from the server's
 * `GET /query/fields`; this file holds no copy of it. `index` is zero-based.
 *
 * Focus: after `Add condition` the new row's Field select; after removing a row the
 * previous row's Field select, else the next one's. Moves run in an effect, after the
 * parent has applied the new draft.
 */

import { useEffect, useId, useRef } from "react";
import type { Ref } from "react";

import type { DraftGroup } from "../format/queryState.ts";
import {
  ADD_CONDITION,
  CONNECTOR_AND,
  CONNECTOR_OR,
  CONNECTOR_WHERE,
  GROUP_SENTENCE_AFTER,
  GROUP_SENTENCE_BEFORE,
  LABEL_FIELD,
  LABEL_OPERATOR,
  LABEL_VALUE,
  REMOVE_GROUP,
  conditionLimitReason,
  groupLegend,
  groupSwitchLabel,
} from "../format/query.ts";
import { Button } from "./Button.tsx";
import type { DeletedSessionRef } from "../api/types.ts";
import { ConditionRow } from "./ConditionRow.tsx";
import type { FieldSpecView } from "./ConditionRow.tsx";
import { MatchSwitch } from "./MatchSwitch.tsx";
import "./QueryGroup.css";

export interface QueryGroupProps {
  index: number;
  group: DraftGroup;
  fields: readonly FieldSpecView[];
  onChange: (next: DraftGroup) => void;
  onRemoveGroup?: () => void;
  canRemoveGroup: boolean;
  totalConditions: number;
  maxConditions: number;
  refused?: { condition: number; part: "field" | "op" | "value" } | null;
  errorId?: string;
  nonexistent?: { condition: number; index: number } | null;
  firstFieldRef?: Ref<HTMLSelectElement>;
  deletedSessions?: readonly DeletedSessionRef[];
}

function assign<T>(ref: Ref<T> | undefined, node: T | null): void {
  if (typeof ref === "function") ref(node);
  else if (ref) (ref as { current: T | null }).current = node;
}

export function QueryGroup({
  index,
  group,
  fields,
  onChange,
  onRemoveGroup,
  canRemoveGroup,
  totalConditions,
  maxConditions,
  refused = null,
  errorId,
  nonexistent = null,
  firstFieldRef,
  deletedSessions = [],
}: QueryGroupProps) {
  const reasonId = useId();
  const rowRefs = useRef<(HTMLSelectElement | null)[]>([]);
  const pendingFocus = useRef<number | null>(null);

  useEffect(() => {
    const target = pendingFocus.current;
    if (target === null) return;
    pendingFocus.current = null;
    rowRefs.current[target]?.focus();
  });

  const atLimit = totalConditions >= maxConditions;
  const rows = group.conditions;
  const connectorAfterFirst = group.match === "any" ? CONNECTOR_OR : CONNECTOR_AND;

  function addCondition() {
    pendingFocus.current = rows.length;
    onChange({ ...group, conditions: [...rows, { field: "", op: "" }] });
  }

  function removeRow(at: number) {
    if (rows.length === 1) {
      onRemoveGroup?.();
      return;
    }
    pendingFocus.current = at > 0 ? at - 1 : 0;
    onChange({ ...group, conditions: rows.filter((_, i) => i !== at) });
  }

  return (
    <fieldset className="query-group">
      <legend className="query-group__legend">{groupLegend(index + 1)}</legend>
      <div className="query-group__header">
        <span className="query-group__sentence">
          <span className="query-group__words">{GROUP_SENTENCE_BEFORE}</span>
          <MatchSwitch
            label={groupSwitchLabel(index + 1)}
            value={group.match}
            onChange={(match) => onChange({ ...group, match })}
          />
          <span className="query-group__words">{GROUP_SENTENCE_AFTER}</span>
        </span>
        {canRemoveGroup ? (
          <Button variant="secondary" onClick={() => onRemoveGroup?.()}>
            {REMOVE_GROUP}
          </Button>
        ) : null}
      </div>
      <div className="query-group__heads" aria-hidden="true">
        <span className="query-group__head query-group__head--prefix" />
        <span className="query-group__head query-group__head--field">{LABEL_FIELD}</span>
        <span className="query-group__head query-group__head--op">{LABEL_OPERATOR}</span>
        <span className="query-group__head query-group__head--value">{LABEL_VALUE}</span>
      </div>
      <div className="query-group__rows">
        {rows.map((condition, at) => {
          const isRefused = refused !== null && refused.condition === at;
          const isNonexistent = nonexistent !== null && nonexistent.condition === at;
          return (
            <ConditionRow
              key={at}
              groupIndex={index}
              index={at}
              connector={at === 0 ? CONNECTOR_WHERE : connectorAfterFirst}
              condition={condition}
              fields={fields}
              deletedSessions={deletedSessions}
              onChange={(next) =>
                onChange({
                  ...group,
                  conditions: rows.map((c, i) => (i === at ? next : c)),
                })
              }
              onRemove={rows.length > 1 || canRemoveGroup ? () => removeRow(at) : undefined}
              refused={isRefused ? refused.part : null}
              errorId={isRefused ? errorId : undefined}
              nonexistent={isNonexistent}
              nonexistentIndex={isNonexistent ? nonexistent.index : undefined}
              fieldSelectRef={(node) => {
                rowRefs.current[at] = node;
                if (at === 0) assign(firstFieldRef, node);
              }}
            />
          );
        })}
      </div>
      <div className="query-group__footer">
        <Button
          variant="secondary"
          disabled={atLimit}
          aria-describedby={atLimit ? reasonId : undefined}
          onClick={addCondition}
        >
          {ADD_CONDITION}
        </Button>
        {atLimit ? (
          <p id={reasonId} className="query-group__reason">
            {conditionLimitReason(maxConditions)}
          </p>
        ) : null}
      </div>
    </fieldset>
  );
}
