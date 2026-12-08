/**
 * `RadiusStops` (D-489, D-508): the coverage-radius control, one native radio per stop in a
 * fieldset. Shared by the comparison pages and the report editor. The checked stop is ink
 * filled, never an accent. A served off-stop radius that equals the request appears as one
 * extra "custom" stop at its numeric position; nothing is snapped here.
 */
import { useId, type Ref } from "react";

import {
  RADIUS_CAPTION,
  customStopLabel,
  customStopName,
  radiusStopName,
} from "../format/compare.ts";
import { count } from "../format/count.ts";
import { DEFAULT_RADIUS_M, RADIUS_STOPS_M } from "../format/compareRadius.ts";
import "./CompareHeader.css";

export interface RadiusStopsProps {
  value: number;
  onChange: (r: number) => void;
  /** Show `value` as a checked custom stop when it is not one of the stops. */
  showCustom: boolean;
  name?: string;
  /** Ref for the default stop's input (focus target after a reset). */
  firstRef?: Ref<HTMLInputElement>;
  describedBy?: string;
  invalid?: boolean;
}

export function RadiusStops({
  value,
  onChange,
  showCustom,
  name,
  firstRef,
  describedBy,
  invalid,
}: RadiusStopsProps) {
  const id = useId();
  const group = name ?? `radius-${id}`;
  const stops: { r: number; custom: boolean }[] = RADIUS_STOPS_M.map((r) => ({ r, custom: false }));
  if (showCustom && Number.isFinite(value) && !RADIUS_STOPS_M.includes(value)) {
    stops.push({ r: value, custom: true });
    stops.sort((a, b) => a.r - b.r);
  }
  return (
    <fieldset
      className="radius-stops"
      aria-describedby={describedBy}
      aria-invalid={invalid ? true : undefined}
    >
      <legend className="radius-stops__caption">{RADIUS_CAPTION}</legend>
      <div className="radius-stops__group">
        {stops.map(({ r, custom }) => (
          <label key={`${r}${custom ? "c" : ""}`} className="radius-stops__stop">
            <input
              type="radio"
              className="radius-stops__input"
              name={group}
              value={r}
              checked={r === value}
              ref={r === DEFAULT_RADIUS_M ? firstRef : undefined}
              aria-label={custom ? customStopName(r) : radiusStopName(r, r === DEFAULT_RADIUS_M)}
              onChange={() => onChange(r)}
            />
            <span className="radius-stops__figure">{custom ? customStopLabel(r) : count(r)}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
