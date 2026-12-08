/**
 * `ComparabilityBlock` (D-471, D-472): the radius line, always, then one warning row per other
 * comparability entry. Never `role="alert"`, never blocking, no dismiss. A kind this build has
 * no sentence for renders nothing (dev-only console.warn, never a raw code). The warning
 * glyph is U+26A0, aria-hidden; drive names go through `CaptureText`.
 */

import { Fragment, useRef } from "react";

import type { CompareComparability, CompareSession } from "../api/types.ts";
import {
  RADIUS_UNIT,
  RESET_RADIUS,
  WARNING_GLYPH,
  comparabilitySentence,
  radiusDefaultNote,
  radiusNeed,
  recomputingAt,
} from "../format/compare.ts";
import { DEFAULT_RADIUS_M, RADIUS_STOPS_M } from "../format/compareRadius.ts";
import { Button } from "./Button.tsx";
import { CaptureText } from "./CaptureText.tsx";
import { RadiusStops } from "./RadiusStops.tsx";
import "./Button.css";
import "./CompareHeader.css";

export interface ComparabilityBlockProps {
  comparability: CompareComparability[];
  radiusM: number;
  radiusIsDefault: boolean;
  sessions: CompareSession[];
  /** The raw `radius_m` URL value, or null when absent. Optional until the pages wire it (20-13). */
  requestedRadius?: string | null;
  /** True while the served radius differs from the requested one (D-491). */
  recomputing?: boolean;
  /** Set the radius; null clears it (the default is never written to the URL). */
  onRadius?: (next: string | null) => void;
}

const noop = () => undefined;

/** A drive's name: its label, or the session key in `<code>` when the label is empty. */
export function DriveName({ label, sessionKey }: { label: string | null; sessionKey: string }) {
  if (label === null || label === "") {
    return (
      <code className="compare-header__key">
        <CaptureText text={sessionKey} />
      </code>
    );
  }
  return <CaptureText text={label} />;
}

export function ComparabilityBlock({
  comparability,
  radiusM,
  radiusIsDefault,
  sessions,
  requestedRadius = null,
  recomputing = false,
  onRadius = noop,
}: ComparabilityBlockProps) {
  const defaultRef = useRef<HTMLInputElement>(null);
  // The checked stop follows the request (D-490); a request that is not a whole number falls
  // back to the served radius. An off-stop value is shown as a custom stop only when served.
  const asked = Number(requestedRadius ?? DEFAULT_RADIUS_M);
  const checked = Number.isInteger(asked) ? asked : radiusM;
  const showCustom = !RADIUS_STOPS_M.includes(radiusM) && radiusM === checked;
  const stale = recomputing ? " compare-comparability--stale network-table__body--stale" : "";
  const labelOf = new Map(sessions.map((s) => [s.session_key, s.label] as const));
  const rows = comparability.flatMap((entry, i) => {
    if (entry.kind === "coverage_radius") return [];
    const parts = comparabilitySentence(
      entry.kind,
      entry.session_keys.map((k) => labelOf.get(k) ?? ""),
      entry.detail,
      entry.fields,
    );
    if (parts === null) {
      if (import.meta.env.DEV) console.warn("unknown comparability kind", entry.kind);
      return [];
    }
    return [{ i, entry, parts }];
  });
  return (
    <div className="compare-comparability">
      <div className="compare-comparability__control">
        <div className="compare-comparability__stops">
          <RadiusStops
            value={checked}
            showCustom={showCustom}
            firstRef={defaultRef}
            onChange={(r) => onRadius(r === DEFAULT_RADIUS_M ? null : String(r))}
          />
          <span className="compare-comparability__unit">{RADIUS_UNIT}</span>
        </div>
        <span className={`compare-comparability__note${stale}`}>
          {radiusDefaultNote(radiusIsDefault)}
        </span>
        {radiusIsDefault ? null : (
          <Button
            variant="secondary"
            type="button"
            onClick={() => {
              onRadius(null);
              defaultRef.current?.focus();
            }}
          >
            {RESET_RADIUS}
          </Button>
        )}
      </div>
      {recomputing ? (
        <p className="compare-comparability__recomputing" aria-hidden="true">
          {recomputingAt(asked)}
        </p>
      ) : null}
      <p className={`compare-comparability__radius${stale}`}>{radiusNeed(radiusM)}</p>
      {rows.length === 0 ? null : (
        <ul className="compare-comparability__list">
          {rows.map(({ i, entry, parts }) => (
            <li key={i} className="compare-comparability__row">
              <span className="compare-comparability__glyph" aria-hidden="true">
                {WARNING_GLYPH}
              </span>
              <span>
                {entry.session_keys.map((k, n) => (
                  <Fragment key={n}>
                    <DriveName label={labelOf.get(k) ?? null} sessionKey={k} />
                    {n < parts.separators.length ? parts.separators[n] : ""}
                  </Fragment>
                ))}
                {parts.text}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
