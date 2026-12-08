/**
 * The n/a copy shared by the three-state fields and the Uptime fact (Phase 25, D-622, D-630).
 *
 * A leaf module on purpose: it imports nothing at run time, so `networkDetail.ts` can use it
 * without the cycle `fieldState.ts -> posture.ts -> networkDetail.ts` that would leave
 * `BACKFILL_COMMAND` undefined while `posture.ts` builds its notices. `fieldState.ts`
 * re-exports both names, so every other importer is unchanged.
 */

import type { CollectorKind } from "./collector.ts";

const COLLECTOR_WORD: Record<CollectorKind, string> = { airodump: "airodump", kismet: "Kismet" };

/** `n/a (not captured by airodump)` / `n/a (not captured by Kismet)` (LOCKED D-622). */
export function notCapturedText(collector: CollectorKind): string {
  return `n/a (not captured by ${COLLECTOR_WORD[collector]})`;
}

export const NA_TITLE_UPTIME =
  "Uptime is read from beacon timestamps, which are not part of a Kismet capture.";
