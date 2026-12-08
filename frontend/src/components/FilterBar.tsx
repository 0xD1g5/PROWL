/**
 * `FilterBar` -- the five filter controls and the active-filter disclosure
 * (`06-UI-SPEC.md` § 3 and § 4; TBL-01; 07.2 D-162, UI-SPEC A-07.2-2).
 *
 * Five filter controls plus a trailing slot (06.1-UI-SPEC A-6), left to right, wrapping
 * at narrow widths: a debounced free-text search, a `security_class` dropdown, the PQC
 * bucket dropdown (07.2 D-162), a `band` dropdown, a hide-self checkbox, and whatever the parent puts in `trailing` (the
 * `Columns` picker, which is not a filter). This
 * component builds NO query string and issues NO request. It emits a whole
 * {@link TableState}; the route turns that into a URL (D-82) and `buildNetworksQuery`
 * turns the URL into the request. That separation is T-06-36's mitigation: free text the
 * operator types -- or free text someone else put in a URL -- never reaches a template
 * literal here, so `q = "x&limit=100000"` cannot smuggle a second parameter.
 *
 * ---------------------------------------------------------------------------
 * **THE DEFAULT OPTION CARRIES A SENTINEL, NEVER AN EMPTY VALUE. This is the phase's
 * highest-risk defect reaching its second surface.**
 *
 * Measured over HTTP and pinned in `tests/test_api_networks.py` by plan 06-04:
 *
 *     security=      ->  200, total: 0
 *     band=          ->  200, total: 0
 *     hide_self=     ->  422
 *     (omitted)      ->  200, total: 3706
 *
 * An empty query parameter is a filter VALUE, not an absent filter -- `networks_page`'s
 * guard is `(:security IS NULL OR a.security_class = :security)` and an empty string is
 * not NULL, so it is compared and matches nothing. A default `<option>` with an empty
 * value, fed through `URLSearchParams`, therefore produces a silently empty table
 * wearing D-93 arm 1's honest empty state: the view calmly reporting "no networks match
 * these filters" for a filter the operator never set.
 *
 * So the default option's value is {@link ALL_SENTINEL}, and it is translated to `null`
 * before it leaves this component. `TableState.security` and `.band` are `string | null`
 * and never the empty string, and `buildNetworksQuery` (plan 06-06) appends
 * conditionally. Three layers; this is the FIRST one, the one closest to the markup where
 * the defect is born.
 * ---------------------------------------------------------------------------
 *
 * **The two vocabularies are STATIC, COMPLETE and include `unknown` (D-92).** They come
 * from `table/vocabulary.ts`, typed from `engine/ingest.py:27 security_class()` and
 * `:38 band_of()`. They are NOT derived from the current page -- that would offer only
 * the values that happen to be visible -- and no distinct-values endpoint is added,
 * because both lists are closed and known at build time. `unknown` is a REAL stored
 * value in both columns (`band` on 85 of ref-drive's rows, `security_class` on 145), exactly
 * the mistake `backend/queries.py::networks_page`'s docstring warns about by name:
 * omitting it would make 230 of 3,706 networks unreachable through the UI and the
 * operator's filtered counts would silently stop summing to 3,706.
 *
 * **D-91: the placeholder says `contains` explicitly.** D-76 made the needle LITERAL --
 * `instr` has no wildcard semantics, so `_` and `%` match themselves. RESEARCH
 * reproduced the alternative expectation: a four-character term returning eleven rows of
 * which exactly one was what the operator meant, with nothing in the response to say so.
 * The word is in the placeholder because that is where an expectation is formed, before
 * the first result arrives.
 *
 * **D-94: hide-self defaults OFF**, matching the server-side rule D-66 already set. Only
 * 8 of ref-drive's 3,706 APs are the operator's own kit, so a default-on filter would mean
 * the very first view of the table is already silently incomplete. The checkbox is a
 * NATIVE checkbox and not a styled switch: a switch is a second control idiom and this
 * design system is one phase old.
 *
 * **D-86 stays whole.** This component takes no prop and exposes no callback that could
 * reach `SsidCell`'s `self` tag. The tag says what a row IS; this toggle says what the
 * view CONTAINS. The `title` on the checkbox is where that distinction is disclosed, and
 * its second sentence is what keeps it legible.
 */

import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";

import { filterClause } from "../format/tableState.ts";
import type { TableState } from "../format/tableState.ts";
import { useDebouncedValue } from "../hooks/useDebouncedValue.ts";
import {
  BANDS,
  SECURITY_CLASSES,
  bandLabel,
  securityLabel,
} from "../table/vocabulary.ts";
import { PQC_BUCKETS, pqcLabel } from "../table/pqcVocabulary.ts";
import { Button } from "./Button.tsx";
import "./FilterBar.css";

/** The probe-disclosure note, shared with the null-BSSID pseudo-AP page (Phase 13, D-354). */
export const PROBE_DISCLOSURE_NOTE =
  "Probed SSIDs are the only field this redacts; <hidden> names and randomized clients are unaffected. Exports stay redacted by default either way.";

/**
 * The default option's value for both selects.
 *
 * A sentinel rather than an empty string, and rather than branching on the select's own
 * index: a `<select>`'s value is a string either way, and the one string that must never
 * appear is the one the API answers `200 / total: 0` for. Translated to `null` in
 * {@link selectedFilter} before it reaches `TableState`.
 *
 * It is never sent anywhere. `selectedFilter` is the only reader.
 */
const ALL_SENTINEL = "__all__";

/** D-91's figure. The debounce applies to the search input and to nothing else. */
const SEARCH_DEBOUNCE_MS = 250;

/** A select's raw value -> the `TableState` field. The sentinel becomes `null`. */
function selectedFilter(raw: string): string | null {
  return raw === ALL_SENTINEL ? null : raw;
}

/**
 * The value to offer as an EXTRA option, or `null` when the closed list already has it.
 *
 * **`Pager.tsx`'s remedy, deliberately the same one rather than a second invention
 * (WR-02).** That component identified the browser behaviour and defended `size` against
 * it: a controlled `<select>` whose `value` matches no `<option>` leaves `selectedIndex`
 * at 0 and therefore DISPLAYS ITS FIRST OPTION. Here that first option is "All security
 * classes", so `/app/sessions/1/networks?security=bogus` -- a 200 with total 0, measured,
 * not a refusal -- emptied the table while the dropdown calmly reported that no security
 * filter was applied. `filterClause` mitigated it by rendering `Security = bogus` in the
 * disclosure line, which made it worse in one respect: two controls on one screen then
 * disagreed about whether a filter was active.
 *
 * Nothing is CORRECTED here, in either component: the value the URL carries is shown, so
 * the control states what was actually sent. Clamping it back to the default would hide
 * the fact that a filter is emptying the table, which is the same rule
 * `format/tableState.ts` states for `sort`, `dir`, `size` and `page`.
 *
 * Returns `null` for a recognised value so a legal choice gains no duplicate option.
 */
function unofferedValue(
  current: string | null,
  closed: readonly string[],
): string | null {
  return current !== null && !closed.includes(current) ? current : null;
}

export interface FilterBarProps {
  /** The current state, mirroring the URL (D-82). The URL is the source of truth. */
  state: TableState;
  /**
   * Publish a whole new state. The parent writes it to the URL.
   *
   * A whole state rather than per-field callbacks, following `TableState`'s
   * signature-as-enforcement rule: every emission here also carries `page: 1`, and four
   * separate callbacks are four places that can forget to.
   */
  onChange: (next: TableState) => void;
  /**
   * A slot for a NON-filter control, rendered last in the controls row: the `Columns`
   * picker (06.1 D-103). `filterClause` never describes it, and it never routes through
   * `commit()` -- `commit()` forces `page: 1`, and a column toggle that moved the page
   * would violate D-101. The parent owns its writes.
   */
  trailing?: ReactNode;
  /**
   * The probed-SSID disclosure switch (TBL-08, D-122..D-124), rendered between the
   * hide-self toggle and `trailing`. NOT a filter, for the same reasons as `trailing`:
   * it is not part of `TableState`, `filterClause` never describes it, and it never
   * routes through `commit()` -- `commit()` forces `page: 1`, and a preference flip that
   * moved the page would be a filter in disguise. Because it is not in the state,
   * `Clear filters` leaves it as it was by construction (A-07-10). The parent owns its
   * write (one storage key, through `useProbeDisclosure`).
   */
  probeDisclosure: { revealed: boolean; onChange: (next: boolean) => void };
}

export function FilterBar({
  state,
  onChange,
  trailing,
  probeDisclosure,
}: FilterBarProps) {
  // What is IN the box. Distinct from `state.q`, which is what has been ASKED. Seeded
  // from the state so a shared or reloaded URL shows its own search term in the field.
  const [typed, setTyped] = useState(state.q);
  // The 250 ms debounce applies to THIS control and to no other in the bar: the two
  // selects and the checkbox commit immediately through `commit`, since they are
  // discrete choices from closed vocabularies and there is nothing to wait for.
  const debouncedQ = useDebouncedValue(typed, SEARCH_DEBOUNCE_MS);

  // The latest props, read inside the debounce effect below. The effect's dependency
  // list is deliberately NARROW -- `debouncedQ` alone -- because widening it to `state`
  // re-runs the emission on every unrelated state change (a page click, a sort) and
  // re-emits a search that was already asked. A ref is how the narrow effect still reads
  // current props instead of the ones captured when the timer started.
  const latest = useRef({ state, onChange });
  latest.current = { state, onChange };

  /**
   * The last `q` THIS COMPONENT put into the state -- the discriminator the resync below
   * needs, and the reason it is a ref rather than a second piece of state.
   *
   * `state.q` changes for two different reasons and the box must answer them opposite
   * ways: an EXTERNAL change is something to follow, and the component's own debounce
   * echo is something to ignore. Nothing in `state` says which one arrived, so the
   * emission records itself here.
   */
  const emitted = useRef(state.q);

  useEffect(() => {
    const { state: current, onChange: emit } = latest.current;
    // Guarded: on mount `debouncedQ` already equals `state.q`. Emitting unconditionally
    // would push a state identical to the one just received, which is a URL entry the
    // operator did not create.
    //
    // It is also what suppresses the echo of the resync below: after an external change
    // sets `typed`, `debouncedQ` catches up 250 ms later and lands on a `q` that already
    // equals it, so no refetch and no history entry follow a Back.
    if (debouncedQ !== current.q) {
      emitted.current = debouncedQ;
      emit({ ...current, q: debouncedQ, page: 1 });
    }
  }, [debouncedQ]);

  /**
   * D-82: the URL is the source of truth, so the box MIRRORS `q` rather than merely
   * being seeded from it.
   *
   * `q` changes without a keystroke in four ways -- Back, Forward, a shared link, and the
   * zero surface's own `Clear filters` button, which is a SECOND clear this phase shipped
   * (`NetworkTable.tsx`'s § C action) and which cannot reach `setTyped`. Without this
   * effect the box goes on displaying a term the table is not filtered by, and the same
   * click unmounts the active-filter line that would have disclosed it.
   *
   * **The `emitted.current` guard, and an honest account of what it is worth.** The
   * debounce writes `state.q` FROM `typed`, so an unguarded `setTyped(state.q)` also fires
   * on the component's own echo. Against the CURRENT route that is harmless, and it was
   * measured rather than assumed: the unguarded form was written in, its presence grepped,
   * and `FilterBar.test.tsx` stayed at 23 passed. The reason is flush ordering --
   * `useDebouncedValue`'s `setTimeout` callback drives `setSettled` -> the effect above ->
   * the parent's `setState` -> this effect in ONE flush, and a keystroke is a separate
   * macrotask that cannot interleave, so the echo always observes a `typed` it still
   * equals.
   *
   * The guard is kept because that ordering is a property of the parent, not of this
   * component: an adoption deferred past the next keystroke -- a transition, a batched
   * router write -- rewinds the box mid-word, and three lines here is cheaper than the
   * next author re-deriving the argument above. `FilterBar.test.tsx`'s CR-01 pair pins
   * both directions, the second against a deliberately deferred parent, and says so.
   */
  useEffect(() => {
    if (state.q === emitted.current) return;
    emitted.current = state.q;
    setTyped(state.q);
  }, [state.q]);

  // Every filter change resets to page 1. Nothing else is touched: `sort`, `dir` and
  // `size` are not filters, and moving them here would move the operator's view without
  // being asked (UI-SPEC § 4).
  function commit(patch: Partial<TableState>) {
    onChange({ ...state, ...patch, page: 1 });
  }

  const clause = filterClause(state);
  // WR-02. See `unofferedValue`: `null` whenever the closed vocabulary already offers the
  // URL's value, which is every case but a hand-edited one.
  const extraSecurity = unofferedValue(state.security, SECURITY_CLASSES);
  const extraPqc = unofferedValue(state.pqc, PQC_BUCKETS);
  const extraBand = unofferedValue(state.band, BANDS);

  return (
    <div className="filter-bar" data-testid="filter-bar">
      <div className="filter-bar__controls">
        <div className="filter-bar__field filter-bar__field--search">
          <label className="filter-bar__label" htmlFor="filter-search">
            Search
          </label>
          <input
            id="filter-search"
            className="filter-bar__input"
            data-testid="filter-search"
            type="search"
            // D-91, verbatim, parenthesis included. The needle is literal (D-76): `_`
            // and `%` match themselves, and the word `contains` is what stops the
            // operator forming a wildcard expectation before the first result lands.
            placeholder="Search SSID, BSSID or vendor (contains)"
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
          />
        </div>

        <div className="filter-bar__field">
          <label className="filter-bar__label" htmlFor="filter-security">
            Security
          </label>
          <select
            id="filter-security"
            className="filter-bar__select"
            data-testid="filter-security"
            // The SENTINEL, not an empty string. See the module docstring: the empty
            // string is the wire value that matches 0 of 3,706 rows.
            value={state.security ?? ALL_SENTINEL}
            onChange={(event) =>
              commit({ security: selectedFilter(event.target.value) })
            }
          >
            <option value={ALL_SENTINEL}>All security classes</option>
            {/* All security classes, from the module, in its order -- weakest first,
                `unknown` LAST and PRESENT (D-92). Eight options, not seven. */}
            {SECURITY_CLASSES.map((value) => (
              <option key={value} value={value}>
                {securityLabel(value)}
              </option>
            ))}
            {/* APPENDED, so the closed list keeps its weakest-first order and a
                hand-edited value is visibly last rather than smuggled inside it. Its
                label goes through `securityLabel`, which since WR-01 returns the raw
                string for an unrecognised value rather than a prototype member. */}
            {extraSecurity === null ? null : (
              <option value={extraSecurity}>{securityLabel(extraSecurity)}</option>
            )}
          </select>
        </div>

        {/* 07.2 D-162: the PQC bucket filter, the Security field's idiom exactly. Its
            options are STATIC, typed from the server's closed tuple and never derived
            from the page (D-92); `Unknown` and `PQC-safe` are always offered, so no
            row is unreachable (T-07.2-20). */}
        <div className="filter-bar__field">
          <label className="filter-bar__label" htmlFor="filter-pqc">
            PQC
          </label>
          <select
            id="filter-pqc"
            className="filter-bar__select"
            data-testid="filter-pqc"
            // The SENTINEL, never "": `pqc=` is a wire VALUE (RESEARCH Pitfall 8).
            value={state.pqc ?? ALL_SENTINEL}
            onChange={(event) => commit({ pqc: selectedFilter(event.target.value) })}
          >
            <option value={ALL_SENTINEL}>All PQC buckets</option>
            {/* Weakest first, the vocabulary's order and the sort ordinal's (D-156). */}
            {PQC_BUCKETS.map((value) => (
              <option key={value} value={value}>
                {pqcLabel(value)}
              </option>
            ))}
            {/* WR-02's remedy: a hand-edited value is shown, appended, through
                `pqcLabel` (ownLabel), so `__proto__` prints as itself. */}
            {extraPqc === null ? null : (
              <option value={extraPqc}>{pqcLabel(extraPqc)}</option>
            )}
          </select>
        </div>

        <div className="filter-bar__field">
          <label className="filter-bar__label" htmlFor="filter-band">
            Band
          </label>
          <select
            id="filter-band"
            className="filter-bar__select"
            data-testid="filter-band"
            value={state.band ?? ALL_SENTINEL}
            onChange={(event) => commit({ band: selectedFilter(event.target.value) })}
          >
            <option value={ALL_SENTINEL}>All bands</option>
            {/* `2.4 GHz`, `5 GHz`, `Unknown` -- three, `unknown` included for the same
                reason and for 85 measured ref-drive rows. */}
            {BANDS.map((value) => (
              <option key={value} value={value}>
                {bandLabel(value)}
              </option>
            ))}
            {/* Same remedy, same reason -- `?band=6` is the other measured 200/total-0. */}
            {extraBand === null ? null : (
              <option value={extraBand}>{bandLabel(extraBand)}</option>
            )}
          </select>
        </div>

        {/* The LABEL is the hit target and the pair is padded to --touch-min. A native
            checkbox: a styled switch would be a second control idiom, and this design
            system is one phase old. */}
        <label
          className="filter-bar__toggle"
          data-testid="filter-hide-self"
          title="Hides APs the collector recorded as its own kit. When shown, those rows still carry the self tag."
        >
          <input
            type="checkbox"
            className="filter-bar__checkbox"
            data-testid="filter-hide-self-input"
            // D-94: OFF on a clean URL. 8 of 3,706 APs are the operator's own kit, and
            // a default-on filter means the first view is already silently incomplete.
            checked={state.hideSelf}
            onChange={(event) => commit({ hideSelf: event.target.checked })}
          />
          Hide my own APs
        </label>
        {/* The probe switch (UI-SPEC section 17): the hide-self idiom exactly, and the
            same native checkbox. Checked means revealed, the default (D-122). Its
            `onChange` goes to the parent's preference, never through `commit()`. The
            description is the VISIBLE note below, not a `title` (06.1's lesson). */}
        <label className="filter-bar__toggle" data-testid="probe-disclosure">
          <input
            type="checkbox"
            className="filter-bar__checkbox"
            data-testid="probe-disclosure-input"
            aria-describedby="probe-disclosure-note"
            checked={probeDisclosure.revealed}
            onChange={(event) => probeDisclosure.onChange(event.target.checked)}
          />
          Show probed SSIDs
        </label>
        {trailing}
      </div>

      {/* Rendered ONLY when at least one filter differs from its default -- `clause` is
          `null` otherwise. The sentence comes from `filterClause`: one builder, three
          consumers (this line, the empty-state body, the clip-hidden caption), because
          three hand-written variants are three places that can stop describing the
          filters actually applied. Rendered as React text, so a hand-edited
          `security=<script>` prints as text (T-06-39). */}
      {clause === null ? null : (
        <div className="filter-bar__active" data-testid="filter-bar-active">
          <p className="filter-bar__clause">{`Filtered by: ${clause}`}</p>
          <Button
            variant="secondary"
            data-testid="filter-clear"
            onClick={() => {
              setTyped("");
              commit({ q: "", security: null, band: null, pqc: null, hideSelf: false });
            }}
          >
            Clear filters
          </Button>
        </div>
      )}

      {/* ALWAYS rendered, filtered or not (D-123, TBL-08), and placed AFTER the
          `Filtered by` line (11 D-309) so the filter summary sits directly under the
          filters it describes. It says where the switch's effect lands and
          what it does NOT cover. It claims safety only for exports --
          the views default to revealed, so no copy here may say the screen is safe.
          React text, so `<hidden>` prints literally. */}
      <p id="probe-disclosure-note" className="filter-bar__note">
        {PROBE_DISCLOSURE_NOTE}
      </p>
    </div>
  );
}
