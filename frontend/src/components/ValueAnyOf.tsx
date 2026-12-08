/**
 * `ValueAnyOf` -- the `is any of` checkbox disclosure (10.1-UI-SPEC § 5; D-255).
 *
 * A secondary button that discloses a fieldset of native checkboxes, one per option in
 * vocabulary order. Open state, root ref, listeners and the conditionally RENDERED panel
 * are copied from `ColumnPicker`: Escape closes and returns focus to the trigger, a
 * mousedown outside closes, focus moving to an element outside closes, and a blur with no
 * relatedTarget is left alone.
 *
 * Checkbox ids are `useId()` plus the option's index, never the option key (T-10.1-26);
 * labels render as React text. The selection published is always in vocabulary order.
 *
 * **A selected key the vocabulary does not know is shown and kept (review WR-02).** It is
 * listed after the vocabulary as a checked option labelled `unknownLabel` (the key itself in
 * `title`), it is named in the trigger text, and toggling another option never drops it.
 * Only unchecking it removes it. This is `ConditionRow`'s contract for the single select.
 */

import { useEffect, useId, useRef, useState } from "react";
import type { FocusEvent, KeyboardEvent } from "react";

import { CHOOSE_VALUES, NOT_A_VALUE } from "../format/query.ts";
import { Button } from "./Button.tsx";
import "./ValueAnyOf.css";

export interface ValueAnyOfProps {
  options: readonly { key: string; label: string }[];
  selected: readonly string[];
  onChange: (next: string[]) => void;
  describedBy?: string;
  /** Marks the trigger aria-invalid (the refused-row marking). */
  invalid?: boolean;
  /** The label a selected key outside `options` is shown with (`Not a value for this field`). */
  unknownLabel?: string;
  /** The `title` for such a key; the key itself when absent. */
  unknownTitle?: (key: string) => string;
}

export function ValueAnyOf({
  options,
  selected,
  onChange,
  describedBy,
  invalid,
  unknownLabel = NOT_A_VALUE,
  unknownTitle,
}: ValueAnyOfProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const prefix = useId();
  const panelId = `${prefix}-panel`;

  useEffect(() => {
    if (!open) return undefined;
    function onMouseDown(event: MouseEvent) {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onMouseDown);
    return () => document.removeEventListener("mousedown", onMouseDown);
  }, [open]);

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== "Escape" || !open) return;
    setOpen(false);
    rootRef.current?.querySelector<HTMLButtonElement>("button.value-any-of__button")?.focus();
  }

  function onBlur(event: FocusEvent<HTMLDivElement>) {
    const to = event.relatedTarget;
    if (to !== null && !rootRef.current?.contains(to as Node)) setOpen(false);
  }

  const chosen = new Set(selected);
  const known = new Set(options.map((o) => o.key));
  const unknown = [...new Set(selected.filter((k) => !known.has(k)))];
  const listed: readonly { key: string; label: string; title?: string }[] = [
    ...options,
    ...unknown.map((key) => ({
      key,
      label: unknownLabel,
      title: unknownTitle === undefined ? key : unknownTitle(key),
    })),
  ];
  const text =
    listed
      .filter((o) => chosen.has(o.key))
      .map((o) => o.label)
      .join(", ") || CHOOSE_VALUES;

  function toggle(key: string) {
    const next = new Set(chosen);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    onChange(listed.filter((o) => next.has(o.key)).map((o) => o.key));
  }

  return (
    <div className="value-any-of" ref={rootRef} onKeyDown={onKeyDown} onBlur={onBlur}>
      <Button
        variant="secondary"
        type="button"
        className="value-any-of__button"
        title={text}
        aria-expanded={open}
        aria-controls={panelId}
        aria-describedby={describedBy}
        aria-invalid={invalid ? true : undefined}
        onClick={() => setOpen((was) => !was)}
      >
        {text}
      </Button>
      {open ? (
        <div id={panelId} className="value-any-of__panel">
          <fieldset className="value-any-of__fieldset">
            <legend className="visually-hidden">{CHOOSE_VALUES}</legend>
            <div className="value-any-of__list">
              {listed.map((option, index) => (
                <label className="value-any-of__option" key={option.key} title={option.title}>
                  <input
                    id={`${prefix}-opt-${index}`}
                    type="checkbox"
                    className="value-any-of__checkbox"
                    checked={chosen.has(option.key)}
                    onChange={() => toggle(option.key)}
                  />
                  {option.label}
                </label>
              ))}
            </div>
          </fieldset>
        </div>
      ) : null}
    </div>
  );
}
