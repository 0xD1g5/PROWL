/**
 * `useTheme()` -- the operator's colour-theme preference (system, light or dark).
 *
 * This owns the SECOND sanctioned storage key in the frontend, {@link THEME_KEY}, under
 * the G1-2 presentation-only exception to D-102 (the first is the probe-disclosure key
 * owned by `useProbeDisclosure.ts`). The two are separate keys on purpose: changing the
 * theme can never alter the probe disclosure state (T-29-04-02).
 *
 * The contract copies `readDisclosure`: storage is reached at CALL time through
 * `globalThis` (never captured at import), every read and write sits in `try`/`catch`,
 * and only the exact strings `"light"` and `"dark"` are accepted. Anything else, absent
 * storage, or a throw reads as `"system"`, so a tampered value can only produce the
 * default (T-29-04-01). The key is written only on CHANGE, never on mount, and there is
 * no `storage` event listener and no `matchMedia`: the CSS media query handles System,
 * and jsdom has no `matchMedia`.
 *
 * Choosing System removes the key and the `data-theme` attribute; Light and Dark write
 * exactly that string and set the attribute.
 */

import { useCallback, useState } from "react";

/** The theme preference key (G1-2). */
export const THEME_KEY = "prowl.theme";

export type ThemeChoice = "system" | "light" | "dark";

/** Read the stored preference. Only the exact strings `"light"` and `"dark"` count. */
export function readTheme(): ThemeChoice {
  try {
    const stored = globalThis.localStorage.getItem(THEME_KEY);
    return stored === "light" || stored === "dark" ? stored : "system";
  } catch {
    return "system";
  }
}

/** Reflect the choice on the document element; System removes the override. */
export function applyTheme(choice: ThemeChoice): void {
  if (choice === "system") {
    delete document.documentElement.dataset.theme;
  } else {
    document.documentElement.dataset.theme = choice;
  }
}

/** Persist the choice; on failure keep the in-memory state silently. */
function writeTheme(next: ThemeChoice): void {
  try {
    if (next === "system") {
      globalThis.localStorage.removeItem(THEME_KEY);
    } else {
      globalThis.localStorage.setItem(THEME_KEY, next);
    }
  } catch {
    // Storage refused; the in-memory choice still governs this page.
  }
}

export function useTheme(): readonly [ThemeChoice, (next: ThemeChoice) => void] {
  // Lazy initialiser: storage is read ONCE, on mount. No write happens on mount.
  const [choice, setChoice] = useState<ThemeChoice>(readTheme);

  const change = useCallback((next: ThemeChoice) => {
    writeTheme(next);
    applyTheme(next);
    setChoice(next);
  }, []);

  return [choice, change] as const;
}
