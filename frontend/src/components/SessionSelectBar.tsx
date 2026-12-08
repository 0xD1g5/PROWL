/**
 * `SessionSelectBar` -- the Select toggle and the sticky select bar (17-UI-SPEC section 4,
 * D-418).
 *
 * Off: one secondary `Select` button, right-aligned, and nothing else. On: the bar with the
 * `N selected` count (polite live region), `Compare…`, `Delete…` (disabled at zero) and
 * `Cancel`. Compare… is unavailable outside 2..8 selected via aria-disabled, never the
 * `disabled` attribute (D-454): it stays focusable and a visible reason line describes it.
 * No button is danger (D-415). Escape pressed
 * inside the bar leaves select mode.
 */

import { useId } from "react";
import type { KeyboardEvent, Ref } from "react";

import { COMPARE_UNAVAILABLE_REASON, SELECT_COMPARE } from "../format/compare.ts";
import { SELECT, SELECT_CANCEL, SELECT_DELETE, selectedCount } from "../format/session.ts";
import { Button } from "./Button.tsx";
import "./SessionSelectBar.css";

/** D-454: Compare is available for 2..8 drives (backend MIN/MAX_COMPARE_SESSIONS). */
const MIN_COMPARE = 2;
const MAX_COMPARE = 8;

export interface SessionSelectBarProps {
  on: boolean;
  count: number;
  onEnter: () => void;
  onExit: () => void;
  onDelete: () => void;
  onCompare: () => void;
  selectRef?: Ref<HTMLButtonElement>;
  deleteRef?: Ref<HTMLButtonElement>;
  compareRef?: Ref<HTMLButtonElement>;
}

export function SessionSelectBar({
  on,
  count,
  onEnter,
  onExit,
  onDelete,
  onCompare,
  selectRef,
  deleteRef,
  compareRef,
}: SessionSelectBarProps) {
  const reasonId = useId();
  if (!on) {
    return (
      <div className="session-select-bar session-select-bar--off" data-testid="select-toggle">
        <Button variant="secondary" onClick={onEnter} ref={selectRef}>
          {SELECT}
        </Button>
      </div>
    );
  }

  const compareAvailable = count >= MIN_COMPARE && count <= MAX_COMPARE;

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === "Escape") {
      event.preventDefault();
      onExit();
    }
  }

  return (
    <div
      className="session-select-bar session-select-bar--on"
      data-testid="select-bar"
      onKeyDown={onKeyDown}
    >
      <span className="session-select-bar__count" aria-live="polite">
        {selectedCount(count)}
      </span>
      {compareAvailable ? null : (
        <span id={reasonId} className="session-select-bar__reason">
          {COMPARE_UNAVAILABLE_REASON}
        </span>
      )}
      <div className="session-select-bar__actions">
        <Button
          variant="secondary"
          aria-disabled={compareAvailable ? undefined : "true"}
          aria-describedby={compareAvailable ? undefined : reasonId}
          onClick={() => {
            if (compareAvailable) onCompare();
          }}
          ref={compareRef}
        >
          {SELECT_COMPARE}
        </Button>
        <Button variant="secondary" disabled={count === 0} onClick={onDelete} ref={deleteRef}>
          {SELECT_DELETE}
        </Button>
        <Button variant="secondary" onClick={onExit}>
          {SELECT_CANCEL}
        </Button>
      </div>
    </div>
  );
}
