/**
 * `FieldStateValue` -- the one three-state renderer (Phase 25, PAR-02; UI-SPEC Component 1;
 * D-622, D-09, D-19).
 *
 * Every collector-specific field goes through here and is drawn in exactly one of three
 * ways, chosen by the SERVED state (the server decides, the browser only lays out):
 *
 *   value   the value, via `renderValue` (a word or figure, or a CaptureText element).
 *   na      `n/a (not captured by <collector>)` in the existing `network-cell--not-captured`
 *           span with `data-not-captured` and the field's n/a title. Never an UnknownValue.
 *   unknown `UnknownValue` with the reason title. In the `fact` variant the dash is followed
 *           by a visible cause in `--color-ink-muted` carrying the same title.
 *
 * It never renders a blank, `0`, `false` or `No` for unknown. The switch is exhaustive: a
 * new state is a compile error through the `never` check. Served reasons reach only React
 * text and attribute values through the caller's closed copy builders (T-25-19).
 */

import type { ReactNode } from "react";

import type { FieldState } from "../api/types.ts";
import { notCapturedText } from "../format/fieldState.ts";
import { UnknownValue } from "./UnknownValue.tsx";
import "./FieldStateValue.css";

export interface FieldStateValueProps<T> {
  state: FieldState<T>;
  /** `cell`: table and query cells (dash only). `fact`: detail and popup (dash plus cause). */
  variant: "cell" | "fact";
  renderValue: (v: T) => ReactNode;
  valueTitle?: (v: T) => string;
  naTitle: string;
  unknownTitle: (reason: string) => string;
  /** The visible cause; used only in the `fact` variant. */
  unknownCause: (reason: string) => string;
}

export function FieldStateValue<T>({
  state,
  variant,
  renderValue,
  valueTitle,
  naTitle,
  unknownTitle,
  unknownCause,
}: FieldStateValueProps<T>) {
  switch (state.state) {
    case "value": {
      const title = valueTitle?.(state.value);
      return <span title={title}>{renderValue(state.value)}</span>;
    }
    case "na":
      return (
        <span
          className="network-cell network-cell--not-captured"
          data-not-captured={state.reason}
          title={naTitle}
        >
          {notCapturedText(state.reason)}
        </span>
      );
    case "unknown": {
      const title = unknownTitle(state.reason);
      if (variant === "cell") return <UnknownValue title={title} />;
      return (
        <span className="field-state-value__fact">
          <UnknownValue title={title} />
          <span className="field-state-value__cause" title={title}>
            {unknownCause(state.reason)}
          </span>
        </span>
      );
    }
    default: {
      const unreachable: never = state;
      return unreachable;
    }
  }
}
