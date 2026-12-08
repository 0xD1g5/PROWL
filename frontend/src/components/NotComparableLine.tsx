/**
 * `NotComparableLine` (D-625, UI-SPEC 6a): the one paragraph that says which collector fields
 * could not be compared and on which drive. The words come from `format/compare.ts`
 * (`notComparableParts`); this component only lays them out. Drive names are capture text and
 * render through `DriveName` (CaptureText); a drive the page does not list shows its key.
 * Renders nothing when no entry has a word.
 */

import { Fragment } from "react";

import type { CompareNotComparable } from "../api/types.ts";
import {
  NOT_COMPARABLE_PREFIX,
  notComparableParts,
  type DriveRef,
  type NotComparableItem,
} from "../format/compare.ts";
import { DriveName } from "./ComparabilityBlock.tsx";

export function NotComparableLine({
  entries,
  drives,
  className,
}: {
  entries: readonly CompareNotComparable[];
  drives: readonly DriveRef[];
  className: string;
}) {
  const byKey = new Map(drives.map((d) => [d.key, d] as const));
  const items: NotComparableItem[] = entries.map((e) => {
    const drive = byKey.get(e.session_key);
    return {
      field: e.field,
      reason: e.reason,
      drive: drive?.label ?? e.session_key,
      family: drive?.family ?? null,
    };
  });
  const named = entries.map((e) => ({ key: e.session_key, label: byKey.get(e.session_key)?.label ?? null }));
  const parts = notComparableParts(items);
  if (parts.length === 0) return null;
  return (
    <p className={className}>
      {NOT_COMPARABLE_PREFIX}
      {parts.map((p, n) => {
        const one = named[p.index];
        return (
          <Fragment key={n}>
            {n > 0 ? "; " : ""}
            {p.lead}
            <DriveName label={one?.label ?? null} sessionKey={one?.key ?? ""} />
            {p.tail}
          </Fragment>
        );
      })}
      {"."}
    </p>
  );
}
