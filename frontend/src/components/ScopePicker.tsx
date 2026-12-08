/**
 * `ScopePicker` -- the scope chooser the report editor and run view share
 * (10.2-UI-SPEC § 4; D-272, D-277, D-278, D-288).
 *
 * A Sessions / Date range kind switch (MatchSwitch's lens idiom, ink fill), then either a
 * session checklist disclosure (ValueAnyOf's idiom, copied) or two date inputs. The caller
 * owns the draft `value`; the picker keeps only the INACTIVE kind's draft so switching back
 * restores it.
 *
 * Session values are `session_key`s, never ids. An empty selection is emitted as is and is
 * never widened to "all sessions" (RESEARCH Pitfall 1). A stored key that names no live
 * session stays visible as a checked `Session not found` row until the operator unchecks it
 * (D-272). There is no client-side date order check: the server is the one validator.
 *
 * Keys and names are React text only; ids come from `useId()` plus an index.
 */

import { useEffect, useId, useRef, useState } from "react";
import type { FocusEvent, KeyboardEvent } from "react";

import type { ReportScope, SessionCard } from "../api/types.ts";
import {
  CHOOSE_SESSIONS,
  DATE_HINT,
  LABEL_FROM,
  LABEL_TO,
  SESSION_NOT_FOUND,
  SESSION_NOT_FOUND_HINT,
  SWITCH_DATE_RANGE,
  SWITCH_SESSIONS,
} from "../format/report.ts";
import { selectorOption } from "../format/posture.ts";
import { escapeCapture } from "../format/captureText.ts";
import { keyTitle } from "../format/session.ts";
import { Button } from "./Button.tsx";
import "./ScopePicker.css";

export interface ScopePickerProps {
  /** The group's accessible name: `Scope`, `Scope A`, `Scope B` or `Default scope`. */
  label: string;
  value: ReportScope;
  /**
   * The live session list, or `undefined` while it is not loaded (pending, or the fetch
   * failed). Liveness is judged only against a loaded list (WR-07): until then every
   * chosen key is shown verbatim and none is called "Session not found".
   */
  sessions: readonly SessionCard[] | undefined;
  onChange: (next: ReportScope) => void;
  invalid?: boolean;
  describedBy?: string;
}

const KIND_LABEL = "Scope kind";

export function ScopePicker({
  label,
  value,
  sessions,
  onChange,
  invalid = false,
  describedBy,
}: ScopePickerProps) {
  const prefix = useId();
  const panelId = `${prefix}-panel`;
  const hintId = `${prefix}-hint`;
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const [keysDraft, setKeysDraft] = useState<string[]>([]);
  const [datesDraft, setDatesDraft] = useState<{ from: string; to: string }>({ from: "", to: "" });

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
    rootRef.current?.querySelector<HTMLButtonElement>("button.scope-picker__button")?.focus();
  }

  function onBlur(event: FocusEvent<HTMLDivElement>) {
    const to = event.relatedTarget;
    if (to !== null && !rootRef.current?.contains(to as Node)) setOpen(false);
  }

  function switchTo(kind: "sessions" | "dates") {
    if (kind === value.kind) return;
    setOpen(false);
    if (value.kind === "sessions") {
      setKeysDraft(value.sessions);
      onChange({ kind: "dates", from: datesDraft.from, to: datesDraft.to });
    } else {
      setDatesDraft({ from: value.from, to: value.to });
      onChange({ kind: "sessions", sessions: keysDraft });
    }
  }

  const chosenKeys = value.kind === "sessions" ? value.sessions : [];
  const chosen = new Set(chosenKeys);
  const loaded = sessions !== undefined;
  const live = new Set((sessions ?? []).map((s) => s.session_key));
  const unlisted = [...new Set(chosenKeys.filter((k) => !live.has(k)))];
  // Only a LOADED list can say a key names no session (WR-07).
  const missing = loaded ? unlisted : [];
  const listed: readonly { key: string; label: string; title?: string }[] = [
    ...unlisted.map((key) => ({
      key,
      // D-369/D-370: a raw session key is capture text; escape it for label and title.
      label: loaded ? SESSION_NOT_FOUND : escapeCapture(key),
      title: `session_key: ${escapeCapture(key)}`,
    })),
    ...(sessions ?? []).map((s) => ({
      key: s.session_key,
      label: selectorOption(s),
      title: keyTitle(escapeCapture(s.session_key)),
    })),
  ];
  const text =
    listed
      .filter((o) => chosen.has(o.key))
      .map((o) => o.label)
      .join(", ") || CHOOSE_SESSIONS;

  function toggle(key: string) {
    const next = new Set(chosen);
    if (next.has(key)) next.delete(key);
    else next.add(key);
    onChange({ kind: "sessions", sessions: listed.filter((o) => next.has(o.key)).map((o) => o.key) });
  }

  const dateHintId = `${prefix}-date-hint`;
  const datesDescribed = [describedBy, dateHintId].filter((x): x is string => x !== undefined).join(" ");
  const kindId = `${prefix}-kind`;
  const rule = invalid ? " scope-picker--invalid" : "";
  const described = [describedBy, value.kind === "sessions" && missing.length > 0 ? hintId : undefined]
    .filter((x): x is string => x !== undefined)
    .join(" ");

  return (
    <div className={`scope-picker${rule}`} role="group" aria-label={label}>
      <span id={kindId} className="visually-hidden">
        {KIND_LABEL}
      </span>
      <div className="scope-picker__kinds" role="group" aria-labelledby={kindId}>
        {(
          [
            ["sessions", SWITCH_SESSIONS],
            ["dates", SWITCH_DATE_RANGE],
          ] as const
        ).map(([kind, name]) => (
          <button
            key={kind}
            type="button"
            className="scope-picker__kind"
            aria-pressed={value.kind === kind}
            onClick={() => switchTo(kind)}
          >
            {name}
          </button>
        ))}
      </div>
      {value.kind === "sessions" ? (
        <div className="scope-picker__sessions" ref={rootRef} onKeyDown={onKeyDown} onBlur={onBlur}>
          <Button
            variant="secondary"
            type="button"
            className="scope-picker__button"
            title={text}
            aria-expanded={open}
            aria-controls={panelId}
            aria-describedby={described === "" ? undefined : described}
            aria-invalid={invalid ? true : undefined}
            onClick={() => setOpen((was) => !was)}
          >
            {text}
          </Button>
          {open ? (
            <div id={panelId} className="scope-picker__panel">
              <fieldset className="scope-picker__fieldset">
                <legend className="visually-hidden">{CHOOSE_SESSIONS}</legend>
                <div className="scope-picker__list">
                  {listed.map((option, index) => (
                    <label className="scope-picker__option" key={option.key} title={option.title}>
                      <input
                        id={`${prefix}-opt-${index}`}
                        type="checkbox"
                        className="scope-picker__checkbox"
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
          {missing.length > 0 ? (
            <p id={hintId} className="scope-picker__hint">
              {SESSION_NOT_FOUND_HINT}
            </p>
          ) : null}
        </div>
      ) : (
        <div className="scope-picker__dates">
          <label className="scope-picker__date">
            <span className="scope-picker__date-label">{LABEL_FROM}</span>
            <input
              type="date"
              className="scope-picker__input"
              value={value.from}
              aria-describedby={datesDescribed}
              aria-invalid={invalid ? true : undefined}
              onChange={(e) => onChange({ kind: "dates", from: e.target.value, to: value.to })}
            />
          </label>
          <label className="scope-picker__date">
            <span className="scope-picker__date-label">{LABEL_TO}</span>
            <input
              type="date"
              className="scope-picker__input"
              value={value.to}
              aria-describedby={datesDescribed}
              aria-invalid={invalid ? true : undefined}
              onChange={(e) => onChange({ kind: "dates", from: value.from, to: e.target.value })}
            />
          </label>
          <p id={dateHintId} className="scope-picker__hint scope-picker__date-hint">
            {DATE_HINT}
          </p>
        </div>
      )}
    </div>
  );
}
