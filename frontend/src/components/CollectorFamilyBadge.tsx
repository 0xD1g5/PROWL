/**
 * `CollectorFamilyBadge` -- UI-SPEC section 4 (D-574). A sibling of `CollectorBadge`, not
 * a fourth branch of it: that component and its three-variant contract are untouched.
 *
 * | # | Variant | Condition             | Rendering                                          |
 * |---|---------|-----------------------|----------------------------------------------------|
 * | 1 | Unknown | `kind` is `null`      | `UnknownValue`. Defensive; no current ingest.      |
 * | 2 | Family  | `"airodump"`/`"kismet"` | no fill, 1px solid dark border, upright sans     |
 *
 * The text is read from the served `collector_kind` (the recorded capture kind), never
 * parsed from the version string. The two words are static vocabulary, so they need no
 * `CaptureText`. A visually hidden "Collector " prefix gives a screen reader the name.
 */

import {
  FAMILY_SR_PREFIX,
  FAMILY_UNKNOWN_TITLE,
  familyLabel,
  familyTitle,
} from "../format/collector.ts";
import type { CollectorKind } from "../format/collector.ts";
import { UnknownValue } from "./UnknownValue.tsx";
import "./CollectorFamilyBadge.css";

export function CollectorFamilyBadge({ kind }: { kind: CollectorKind | null }) {
  if (kind === null) {
    return <UnknownValue title={FAMILY_UNKNOWN_TITLE} />;
  }
  return (
    <span className="collector-family" title={familyTitle(kind)}>
      <span className="visually-hidden">{FAMILY_SR_PREFIX}</span>
      {familyLabel(kind)}
    </span>
  );
}
