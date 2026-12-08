/**
 * The tier line (A-08-4): extracted VERBATIM from NetworkDetail's private `Tier` so the
 * expanded table row and the map popup share one renderer (D-214, "exactly as the table
 * shows it"). It imports its own stylesheet because the map route is lazy-loaded and can
 * be opened by direct URL without NetworkDetail ever rendering. `.network-detail__reason`
 * stays in NetworkDetail.css: the "not located" arm cannot reach the map, where every AP
 * is positioned. Class names are unchanged so NetworkDetail's tests stay green. The radius
 * is ceiled by `tierText` for DISPLAY only (D-115), never for geometry.
 */

import { UNTESTED_TAG } from "../format/crossCheck.ts";
import { errBasisAttr, tierText, type NativeBasis } from "../format/networkDetail.ts";
import { UnknownValue } from "./UnknownValue.tsx";
import "./TierLine.css";

/**
 * The tier (D-115): the spec's word, the raw `est_method` in `data-est-method` and in
 * `title`, and the warning paint ONLY on an interpolated estimate.
 */
export function TierLine({
  estMethod,
  errM,
  compact = false,
  collectorKind,
  errBasis,
}: {
  estMethod: string | null;
  errM: number | null;
  /**
   * A-10.1-4: in a single-line table cell the not-located reason becomes the outer
   * span's `title` instead of a second span. Default false: output is unchanged.
   */
  compact?: boolean;
  /**
   * The row's served `collector_kind` (D-573): words the not-located reason for a Kismet
   * device. It never changes which tier a row shows. REQUIRED (Pitfall 6), so a new call
   * site that forgets it fails typecheck.
   */
  collectorKind: "airodump" | "kismet" | null;
  /**
   * The row's served err_basis / crosscheck_reason / radius_source_m (XCK-03), or null for
   * a row that serves none. REQUIRED (Pitfall 6), so a new call site that forgets it
   * fails typecheck.
   */
  errBasis: NativeBasis | null;
}) {
  const tier = tierText(estMethod, errM, collectorKind, errBasis);
  const foldReason = compact && tier.reason !== null;
  const baseTitle = foldReason
    ? tier.title !== ""
      ? `${tier.title}. ${tier.reason}`
      : (tier.reason as string)
    : tier.title;
  // D-642: a compact cell carries the untested tag in its title only (the column stays 160px).
  const title = compact && tier.untested === true ? `${baseTitle} ${UNTESTED_TAG}` : baseTitle;
  const hasRadiusSlot = tier.kind === "interpolated" || tier.kind === "native";
  const className =
    tier.tone === "warning" ? "network-detail__tier--warning" : undefined;

  return (
    <>
      <span
        className={className}
        data-est-method={tier.raw ?? ""}
        data-err-basis={tier.kind === "native" ? errBasisAttr(errBasis) : undefined}
        title={title}
      >
        {tier.glyph !== null ? (
          // aria-hidden: the SecurityChip glyph precedent. A screen reader hears the word
          // (`native`), never the glyph's name (D-570).
          <span aria-hidden="true" className="tier-line__glyph">
            {tier.glyph}
          </span>
        ) : null}
        {tier.glyph !== null ? " " : null}
        {tier.word}
        {hasRadiusSlot ? " " : null}
        {hasRadiusSlot && tier.radius !== null ? (
          <span className="network-detail__mono">{`±${tier.radius}m`}</span>
        ) : null}
        {hasRadiusSlot && tier.radius === null && tier.radiusTitle !== null ? (
          <UnknownValue title={tier.radiusTitle} />
        ) : null}
        {!compact && tier.untested === true ? (
          <span className="tier-line__untested">{` ${UNTESTED_TAG}`}</span>
        ) : null}
      </span>
      {tier.reason !== null && !compact ? (
        <span className="network-detail__reason">{tier.reason}</span>
      ) : null}
    </>
  );
}
