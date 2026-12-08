/**
 * The two CLOSED vocabularies this view filters and colours by, plus the presentation
 * labels that sit over them.
 *
 * **The values are typed from the engine source, not sampled from a page of data.**
 * `engine/ingest.py:27 security_class()` was read and its returned literals enumerated:
 * `enterprise`, `wpa3_transition`, `wpa3`, `wpa2`, `wpa`, `wep`, `open`, `unknown` --
 * eight, and the function has no other `return`. `engine/ingest.py:38 band_of()` the same:
 * `unknown`, `5`, `2.4` -- three. Sampling a page would have found whatever ref-drive happens
 * to contain, which is SEVEN of the eight (see the `wpa3` note below); reading the two
 * functions is what makes the lists closed rather than merely observed. `engine/` is frozen
 * (D-37), so these two functions are the stable authority and this module is the mirror.
 *
 * ref-drive's per-value counts, measured 2026-09-29:
 *   security_class: `wpa2` 1005 · `wpa3_transition` 937 · `enterprise` 869 · `open` 648 ·
 *                   `unknown` 135 · `wpa` 111 · `wep` 1 · `wpa3` **0**
 *   band:           `2.4` 2898 · `5` 793 · `unknown` 15
 *
 * **`wpa3` holds ZERO rows on ref-drive.** It is in the list because the engine can emit it
 * (`SAE` in AUTH, or `WPA3` in PRIV without `WPA2`), not because the fixture exercises it.
 * Recorded here so nobody writes a ref-drive-backed test for the plain-`wpa3` arm believing it
 * is reachable -- it is not, and such a test would assert over an empty subject.
 *
 * **`unknown` is a REAL populated value in BOTH columns, never an absence.**
 * `backend/queries.py::networks_page`'s docstring warns about this mistake by name: `band`
 * is `unknown` on 15 of ref-drive's rows and `security_class` on 135 so a vocabulary built on
 * the natural reading that "unknown means unset" would make 150 of 3,706 networks
 * unreachable through the UI, and the operator's filtered counts would silently stop
 * summing to 3,706. `unknown` is therefore a member of both lists and carries a label
 * (D-92). Distinct from `null`, which is a separate state with its own rendering -- an
 * ink-subtle `—`, never the word `Unknown` (06-02 landed `rowNullBand` for exactly that
 * pair).
 *
 * D-88: the LABEL is what the operator reads; the engine's verbatim value travels in
 * `title` and `data-security-class` so that a value on screen greps back to the module
 * that wrote it (D-60). This module owns only the mapping -- it builds no class name, no
 * selector and no style from any of these strings (T-06-07); the tone-to-class table lives
 * in plan 06-08.
 *
 * This module is pure: no React import, no DOM, no network. It imports nothing at all.
 */

/**
 * The eight values `engine/ingest.py:27 security_class()` can return. Order follows
 * UI-SPEC's chip table (weakest first), which is also the dropdown's display order.
 */
export const SECURITY_CLASSES = [
  "wep",
  "open",
  "wpa",
  "wpa2",
  "wpa3",
  "wpa3_transition",
  "enterprise",
  "unknown",
] as const;

/** The three values `engine/ingest.py:38 band_of()` can return. */
export const BANDS = ["2.4", "5", "unknown"] as const;

/**
 * The eight labels, verbatim from `06-UI-SPEC.md` § "The eight chips".
 *
 * They are pairwise distinct strings, and that is a load-bearing property rather than a
 * coincidence: strip every colour from the page and no chip becomes any other chip.
 * `WPA`, `WPA2` and `WPA3` share a colour and are separated by a single character each,
 * which is why they are never abbreviated, truncated or allowed to wrap. The distinctness
 * is asserted as a set-size check in `vocabulary.test.ts` and has been shown RED.
 *
 * Typed `Record<string, string>` rather than keyed to `SECURITY_CLASSES` on purpose: an
 * arbitrary string arrives here from the URL (see `securityLabel`), so the index signature
 * is honest about what can be looked up.
 */
export const SECURITY_LABEL: Record<string, string> = {
  wep: "WEP",
  open: "Open",
  wpa: "WPA",
  wpa2: "WPA2",
  wpa3: "WPA3",
  wpa3_transition: "WPA3-transition",
  enterprise: "Enterprise",
  unknown: "Unknown",
};

/** The three band labels. UI-SPEC's copywriting contract writes the unit out. */
export const BAND_LABEL: Record<string, string> = {
  "2.4": "2.4 GHz",
  "5": "5 GHz",
  unknown: "Unknown",
};

/**
 * The ONE lookup both label functions go through, and the fallback rule in one place.
 *
 * **`Object.hasOwn`, not `MAP[v] ?? v` (WR-01).** Both maps are object literals, so plain
 * indexing walks the prototype chain: for any `Object.prototype` member name the result is
 * not nullish, a `??` fallback never fires, and the function returns something that is not
 * a string. Measured in node against the previous form:
 *
 *     ?security=constructor  ->  Security = function Object() { [native code] }
 *     ?security=toString     ->  Security = function toString() { [native code] }
 *     ?band=__proto__        ->  Band = [object Object]
 *     ?band=valueOf          ->  Band = function valueOf() { [native code] }
 *
 * That is not a cosmetic slip. `security` and `band` sit in a hand-editable, shareable URL
 * (D-82) and the API answers ANY value with 200/total-0 rather than a 422 -- which is the
 * whole reason the fallback exists -- so `/app/sessions/1/networks?band=__proto__` put
 * `Band = [object Object]` into the active-filter line, the § C empty-state body and the
 * clip-hidden caption, over an empty table, leaving the operator no way to tell what was
 * actually sent. An own-property test is the only shape that closes it; a different
 * nullish operator does not.
 *
 * One helper rather than the check written twice, so the rule cannot be reinstated at one
 * call site and not the other. The eight inherited names are enumerated in
 * `vocabulary.test.ts`.
 *
 * Exported from 07.2 so `pqcVocabulary.ts` shares it: the WR-01 rule lives in ONE place
 * for every closed vocabulary, rather than a second copy that could regress alone.
 */
export function ownLabel(map: Record<string, string>, v: string): string {
  return Object.hasOwn(map, v) ? map[v] : v;
}

/**
 * An unrecognised value renders as itself, through {@link ownLabel}.
 *
 * `security` and `band` sit in an editable URL and the API answers ANY value for them with
 * `200 / total: 0` rather than a 422 -- measured over HTTP, `06-RESEARCH.md` Measurement 3,
 * where even `security=` (the empty string) is a real filter value matching nothing. So a
 * hand-edited `security=bogus` reaches the active-filter line and the empty-state body,
 * and something has to be printed there. The raw value is the honest rendering: it names
 * what was actually sent. `undefined` is not, and a crash is worse.
 *
 * **This fallback is Claude's discretion, adopted from `06-RESEARCH.md` Q-1's
 * recommendation -- it is NOT an upstream specification.** UI-SPEC and BUILD-SPEC are both
 * silent on it. A later reader may revisit it (validating the two parameters against these
 * closed lists the way `sort` and `dir` already are is the obvious alternative, raised as
 * RESEARCH F-2); it is a choice, not a contract.
 *
 * The fallback returns TEXT. It is never used to build a class name or a selector.
 */
export const securityLabel = (v: string): string => ownLabel(SECURITY_LABEL, v);

/** Same reason, same discretion -- see `securityLabel`. */
export const bandLabel = (v: string): string => ownLabel(BAND_LABEL, v);

/**
 * The twelve sort keys this view exposes, in column order (one per column).
 *
 * The API accepts SEVENTEEN: `backend/queries.py` `SORTABLE_COLUMNS` holds `essid`, `bssid`,
 * `security_class`, `band`, `channel`, `best_power`, `vendor`, `first_seen`, `last_seen`,
 * plus 07.2-07's three PQC aliases of one ordinal, `pqc`, `pqc_bits`, `pqc_nist` (D-156,
 * D-158), plus 07.3-06's whole-session `state` sort (D-181), plus 24-10's derived
 * `collector` and `kismet_type` sorts (D-581), plus 25-07's `pmf` and `mobile` (D-607, D-619). This view exposes fourteen because `bssid`, `first_seen` and `last_seen` have no
 * column in BUILD-SPEC § 8.2, and a header button is the only way to reach a sort key here.
 *
 * The subset relationship is proven in `vocabulary.test.ts` against **the API's own 422
 * `accepted` array**, measured from a live refusal, rather than against a re-typed
 * name list. Two lists that must agree is exactly how an allowlist drifts, and the
 * API's refusal body is the one copy the server itself will keep current.
 *
 * No value from this tuple is ever concatenated into SQL, a class name or a selector; the
 * server's membership allowlist (plan 04-05) remains the only gate that matters, and this
 * adds no second path to it.
 */
export const SORTABLE_IN_UI = [
  "essid",
  "vendor",
  "channel",
  "band",
  "security_class",
  "pqc",
  "pqc_bits",
  "pqc_nist",
  "pmf",
  "state",
  "collector",
  "kismet_type",
  "mobile",
  "best_power",
] as const;
