/**
 * `useProbeDisclosure()` -- the operator's probed-SSID disclosure preference, and the
 * module that owns the probe storage key. (`useTheme.ts` owns the separate
 * presentation-only theme key, G1-2.)
 *
 * **This is the first sanctioned storage write in the frontend (D-124).** D-102 still
 * holds for everything else: column visibility and row expansion persist nowhere. The
 * exemption for this hook is scoped to exactly one key, {@link PROBE_DISCLOSURE_KEY}, written only
 * when the operator CHANGES the preference -- never on mount, so merely opening the
 * table writes nothing and D-102's no-write test stays green.
 *
 * **The fallback is revealed, not redacted (D-122 / D-124).** Absent storage, a storage
 * that throws, and any stored value other than the exact string `"redacted"` all read
 * as revealed. That is the operator's decided default; a tampered value can only
 * produce the default (T-07-17), and the copy never claims the screen is safe (D-123).
 *
 * **Switching to redacted purges revealed detail entries FIRST (D-125, T-07-16)**, in
 * the change handler, before the state update -- so no render in redacted state can
 * find a revealed entry in the cache. A purge deferred to an effect would run after
 * such a render. Switching to revealed purges nothing.
 *
 * No `storage` event listener: there is no cross-tab sync in v1 (UI-SPEC).
 *
 * ---------------------------------------------------------------------------
 * **THE HARNESS, MEASURED.** Under vitest 4.1.11 + Node 26 + jsdom 30.1.1,
 * `globalThis.localStorage` is `undefined` (Node's experimental getter without
 * `--localstorage-file`), and a `Storage.prototype` spy observes nothing (RESEARCH
 * Pitfall 2; `test/recordingStorage.ts`). Two consequences shape this file:
 * storage is reached at CALL time through `globalThis`, never captured at import, so
 * `vi.stubGlobal("localStorage", …)` stand-ins reach it; and every read and write sits
 * in `try`/`catch`, because in that environment `undefined.getItem` throws a TypeError
 * that is exactly the "no storage" case.
 * ---------------------------------------------------------------------------
 */

import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useState } from "react";

import { purgeRevealed } from "../api/queries.ts";
import type { Disclosure } from "../api/queries.ts";

/** The probe-disclosure storage key (D-124); the theme key lives in useTheme.ts (G1-2). */
export const PROBE_DISCLOSURE_KEY = "prowl.probeDisclosure";

/** Read the stored preference. Only the exact string `"redacted"` reads as redacted. */
export function readDisclosure(): Disclosure {
  try {
    const stored = globalThis.localStorage.getItem(PROBE_DISCLOSURE_KEY);
    return stored === "redacted" ? "redacted" : "revealed";
  } catch {
    return "revealed";
  }
}

/** Persist the preference; on failure keep the in-memory state silently (UI-SPEC § 17). */
function writeDisclosure(next: Disclosure): void {
  try {
    globalThis.localStorage.setItem(PROBE_DISCLOSURE_KEY, next);
  } catch {
    // Storage refused; the in-memory preference still governs this page.
  }
}

export function useProbeDisclosure(): readonly [
  Disclosure,
  (next: Disclosure) => void,
] {
  const client = useQueryClient();
  // Lazy initialiser: storage is read ONCE, on mount.
  const [disclosure, setDisclosure] = useState<Disclosure>(readDisclosure);

  const change = useCallback(
    (next: Disclosure) => {
      if (next === "redacted") purgeRevealed(client);
      writeDisclosure(next);
      setDisclosure(next);
    },
    [client],
  );

  return [disclosure, change] as const;
}
