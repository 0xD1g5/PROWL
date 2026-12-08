/**
 * `ThemeControl` -- the header's three-way theme choice: System, Light, Dark (D-675).
 *
 * A role=group of three aria-pressed buttons on the MatchSwitch pattern, drawn as F4
 * draws it (D-737): a bordered, rounded container with an inset pill on the pressed
 * option. The component holds no state and never reads storage; `useTheme` owns both.
 * Pressing the already pressed option does nothing. Every button is type="button".
 */

import { useId } from "react";

import type { ThemeChoice } from "../hooks/useTheme.ts";
import "./ThemeControl.css";

const OPTIONS: readonly { value: ThemeChoice; label: string }[] = [
  { value: "system", label: "System" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

export interface ThemeControlProps {
  value: ThemeChoice;
  onChange: (next: ThemeChoice) => void;
}

export function ThemeControl({ value, onChange }: ThemeControlProps) {
  const labelId = useId();
  return (
    <>
      <span id={labelId} className="visually-hidden">
        Theme
      </span>
      <div className="theme-control" role="group" aria-labelledby={labelId}>
        {OPTIONS.map((option) => (
          <button
            key={option.value}
            type="button"
            className="theme-control__btn"
            data-theme-option={option.value}
            aria-pressed={option.value === value}
            onClick={() => {
              if (option.value !== value) onChange(option.value);
            }}
          >
            {option.label}
          </button>
        ))}
      </div>
    </>
  );
}
