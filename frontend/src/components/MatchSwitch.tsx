/**
 * `MatchSwitch` -- the `all` / `any` grouping switch (10.1-UI-SPEC § 3; A-10.1-8, D-258).
 *
 * A role=group of two aria-pressed buttons in the map lens idiom. Pressing the already
 * pressed option does nothing; pressing the other reports the new key. The component
 * holds no state: the caller owns the draft. Every button is type="button", so inside a
 * form it can never submit.
 */

import { useId } from "react";

import { SWITCH_ALL, SWITCH_ANY } from "../format/query.ts";
import "./MatchSwitch.css";

const OPTIONS = [SWITCH_ALL, SWITCH_ANY] as const;

export interface MatchSwitchProps {
  /** The visually hidden group name, e.g. `Group 2 match`. */
  label: string;
  value: string;
  onChange: (next: "all" | "any") => void;
}

export function MatchSwitch({ label, value, onChange }: MatchSwitchProps) {
  const labelId = useId();
  return (
    <>
      <span id={labelId} className="visually-hidden">
        {label}
      </span>
      <div className="match-switch" role="group" aria-labelledby={labelId}>
        {OPTIONS.map((option) => (
          <button
            key={option}
            type="button"
            className="match-switch__btn"
            data-match-option={option}
            aria-pressed={option === value}
            onClick={() => {
              if (option !== value) onChange(option);
            }}
          >
            {option}
          </button>
        ))}
      </div>
    </>
  );
}
