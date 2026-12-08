/**
 * `ColumnPicker` -- the `Columns` control (06.1-UI-SPEC § 11; TBL-07).
 *
 * A button that discloses a panel of native checkboxes, one per column in
 * column-definition order. The component knows nothing about routes or URLs: it is handed
 * `hide` (already allowlisted and canonical, by `parseTableState`) and publishes a whole
 * new `hide` array. The route writes it to the URL. Nothing here reads `searchParams`.
 *
 * **D-103: each toggle applies immediately.** There is no Apply and no Cancel, and a
 * toggle does not close the panel, so three columns take three clicks. The button and
 * its panel are a RAISED addition to BUILD-SPEC 8.2's approved wireframe (06-UI-SPEC
 * A-4); they remove nothing and move nothing.
 *
 * **D-104: SSID cannot be hidden, and says why.** Its checkbox is checked and NATIVELY
 * `disabled` -- never `aria-disabled`, because an aria-disabled control is still
 * clickable and "nothing clickable that fails" is the rule. The reason is visible text,
 * linked by `aria-describedby`, and is never carried by a `title` alone: 06.1-RESEARCH
 * finding 5 measured that `getByRole({ description })` is satisfied by a bare `title`, so
 * a tooltip-only reason would pass that query while being invisible to a sighted
 * operator and to touch. Which column is the row header is read from `meta.rowHeader`,
 * never from a hard-coded id, so 07.2's columns join the list without an edit here.
 *
 * **D-100: the table can never be emptied of data columns, and there are TWO guards.**
 * The first is here: the only hideable column still shown renders checked, disabled and
 * explained. The second is `toggleHidden`, which returns its input unchanged for a
 * non-hideable id or for a toggle that would hide every hideable column. Every row --
 * the SSID row included -- carries the SAME handler, so a crafted event that gets past
 * the disabled attribute still reaches the second guard rather than a missing handler.
 * A refused toggle (same reference back) emits nothing, so it pushes no duplicate
 * history entry.
 *
 * **D-105: the narrowing is readable while the panel is closed.** The button reads
 * `Columns · N hidden` whenever anything is hidden, and that label is also its accessible
 * name. The figure goes through `count()`, like every figure in this application's copy.
 *
 * **07.2 (D-159, D-160, D-161; A-07.2-6, R-07.2-2).** Three PQC columns join the list
 * from `networkColumns` with no code change here. A fresh table's `hide` is
 * `DEFAULT_HIDE` (`pqc_bits`, `pqc_nist`), so the button reads `Columns · 2 hidden` on
 * first load and `Show all columns` is offered: counting only "non-default" hidden
 * columns would hide D-105's disclosure. `Show all columns` still publishes the empty
 * list; under D-160 the URL writer turns that into `?hide=` (key present, empty value),
 * because an absent key now means the default hidden set. 06.1's sentence "removes the
 * `hide` key from the URL" is amended accordingly. The PQC chip column is hideable like
 * any other non-SSID column, and D-100 / D-104 are unchanged: `best_power` is still the
 * last hideable column, so Power is still the survivor.
 *
 * **D-102: no storage.** The URL is the only store; this component writes nothing to
 * `localStorage` or `sessionStorage`, and has no state beyond whether it is open.
 *
 * **The panel is conditionally RENDERED, not hidden by CSS.** jsdom loads no stylesheet,
 * so a panel hidden by a class would be present and "visible" to every test, and every
 * closed-state assertion would examine nothing. Unmounting makes open and closed two
 * different DOMs.
 *
 * **Dismissal follows the APG disclosure pattern** (06.1-UI-SPEC Interaction Contract;
 * no in-repo analog existed). Escape closes and returns focus to the button. A
 * `mousedown` outside the root closes without moving focus; the `document` listener
 * exists only while the panel is open. Focus leaving the root for an element outside it
 * closes too -- but a focusout with NO `relatedTarget` is left alone, because clicking a
 * disabled row's label blurs the checkbox to nowhere and must not dismiss the panel.
 * `Show all columns` unmounts itself, so focus is moved to the first enabled checkbox
 * rather than being dropped to `<body>`.
 */

import { useEffect, useRef, useState } from "react";
import type { FocusEvent, KeyboardEvent } from "react";

import { EMPTY_HIDE, toggleHidden } from "../format/tableState.ts";
import { count } from "../format/count.ts";
import type { ColumnDef } from "@tanstack/react-table";
import { Button } from "./Button.tsx";
import "./ColumnPicker.css";

/** D-104's reason for the row-header column. */
const ROW_HEADER_REASON = "Always shown: identifies each row";

/** D-100's reason for the only hideable column still shown. */
const LAST_VISIBLE_REASON = "Stays shown: last visible data column";

export interface ColumnPickerProps {
  /** The hidden column ids, already allowlisted and in canonical order. */
  hide: readonly string[];
  /** Publish a whole new `hide`. The parent writes it to the URL. */
  onChange: (next: readonly string[]) => void;
  /**
   * The column model (10.1-UI-SPEC A-10.1-5, D-263). The picker no longer knows the
   * network table: every route hands it its own columns, labels and hideable ids.
   */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  columns: readonly ColumnDef<any, any>[];
  /** Column id -> the label the operator reads. */
  labels: ReadonlyMap<string, string>;
  /** The ids a toggle may hide, in canonical order. */
  hideable: readonly string[];
  /**
   * The default-hidden set. Accepted for parity: the picker's `N hidden` label counts
   * every hidden column (D-105), so it is not consulted yet; the query view supplies it
   * so a future reset can use it without a prop change.
   */
  defaultHide: readonly string[];
}

/** One checkbox row's state, derived from `hide` and the column model. */
interface RowState {
  id: string;
  label: string;
  checked: boolean;
  disabled: boolean;
  reason: string | null;
}

function rowStates(
  hide: readonly string[],
  columns: ColumnPickerProps["columns"],
  labels: ReadonlyMap<string, string>,
): RowState[] {
  const hidden = new Set(hide);
  const shownHideable = columns.filter(
    (c) => c.meta?.rowHeader !== true && !hidden.has(c.id as string),
  );
  return columns.map((column) => {
    const id = column.id as string;
    const label = labels.get(id) ?? id;
    if (column.meta?.rowHeader === true) {
      return { id, label, checked: true, disabled: true, reason: ROW_HEADER_REASON };
    }
    const checked = !hidden.has(id);
    // D-100's first guard: the ONLY hideable column still shown. Derived from the
    // count, never from a named column, so whichever column survives is the one held.
    const survivor = checked && shownHideable.length === 1;
    return {
      id,
      label,
      checked,
      disabled: survivor,
      reason: survivor ? LAST_VISIBLE_REASON : null,
    };
  });
}

export function ColumnPicker({
  hide,
  onChange,
  columns,
  labels,
  hideable,
}: ColumnPickerProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  // Set by `Show all columns`, consumed once the new `hide` has been adopted.
  const focusAfterShowAll = useRef(false);

  // Outside mousedown closes. Registered ONLY while open, so a closed picker costs the
  // document nothing, and removed on close and on unmount.
  useEffect(() => {
    if (!open) return undefined;
    function onMouseDown(event: MouseEvent) {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onMouseDown);
    return () => document.removeEventListener("mousedown", onMouseDown);
  }, [open]);

  // After `Show all columns` its own button has unmounted. Focus the first ENABLED
  // checkbox (SSID is disabled and is not a tab stop), never leaving it on `<body>`.
  const hideKey = hide.join(",");
  useEffect(() => {
    if (!focusAfterShowAll.current) return;
    focusAfterShowAll.current = false;
    rootRef.current
      ?.querySelector<HTMLInputElement>('input[type="checkbox"]:not(:disabled)')
      ?.focus();
  }, [hideKey]);

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "Escape" || !open) return;
    setOpen(false);
    // `Button` does not forward refs, so the button is found through the root.
    rootRef.current
      ?.querySelector<HTMLButtonElement>('[data-testid="columns-button"]')
      ?.focus();
  }

  // React's onBlur is focusout, and it bubbles from every control in the root.
  function onBlur(event: FocusEvent<HTMLDivElement>) {
    const to = event.relatedTarget;
    if (to !== null && !rootRef.current?.contains(to as Node)) setOpen(false);
  }

  // The one handler every row carries. A refused toggle returns the SAME reference, and
  // emitting it would push a history entry identical to the current one.
  function toggle(id: string) {
    const next = toggleHidden(hide, id, hideable);
    if (next !== hide) onChange(next);
  }

  const label =
    hide.length === 0 ? "Columns" : `Columns · ${count(hide.length)} hidden`;

  return (
    <div
      className="column-picker"
      data-testid="column-picker"
      ref={rootRef}
      onKeyDown={onKeyDown}
      onBlur={onBlur}
    >
      <Button
        variant="secondary"
        className="column-picker__button"
        data-testid="columns-button"
        aria-expanded={open}
        aria-controls="column-picker-panel"
        onClick={() => setOpen((was) => !was)}
      >
        {label}
      </Button>
      {open ? (
        <fieldset
          id="column-picker-panel"
          className="column-picker__panel"
          data-testid="columns-panel"
        >
          <legend className="column-picker__legend">Show columns</legend>
          {rowStates(hide, columns, labels).map((column) => {
            // Only a column id from the supplied column model is ever interpolated into an id,
            // test id or aria attribute -- never text from the URL (T-06.1-03).
            const reasonId = `column-picker-reason-${column.id}`;
            return (
              <div className="column-picker__row" key={column.id}>
                <label className="column-picker__option">
                  <input
                    type="checkbox"
                    className="column-picker__checkbox"
                    data-testid={`columns-option-${column.id}`}
                    checked={column.checked}
                    disabled={column.disabled}
                    aria-describedby={column.reason === null ? undefined : reasonId}
                    onChange={() => toggle(column.id)}
                  />
                  {column.label}
                </label>
                {column.reason === null ? null : (
                  <span
                    id={reasonId}
                    className="column-picker__reason"
                    data-testid={`columns-reason-${column.id}`}
                  >
                    {column.reason}
                  </span>
                )}
              </div>
            );
          })}
          {hide.length === 0 ? null : (
            <Button
              variant="secondary"
              className="column-picker__show-all"
              data-testid="columns-show-all"
              onClick={() => {
                focusAfterShowAll.current = true;
                onChange(EMPTY_HIDE);
              }}
            >
              Show all columns
            </Button>
          )}
        </fieldset>
      ) : null}
    </div>
  );
}
