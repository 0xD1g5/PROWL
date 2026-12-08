/**
 * `NetworkTable` — the networks route, composing the four regions `06-UI-SPEC.md`
 * § "Page Layout" fixes in document order: the view header, the `FilterBar`, the table
 * panel, the `Pager` (TBL-01, TBL-03, TBL-06).
 *
 * ---------------------------------------------------------------------------
 * **THE URL IS THE SINGLE SOURCE OF TRUTH (D-82).** Component state mirrors it, never
 * the reverse. A header click, a filter change and a page change all WRITE TO THE URL
 * and let the loop re-enter at the top:
 *
 *     useSearchParams  ->  parseTableState  ->  buildNetworksQuery  ->  useNetworks
 *            ^                                                              |
 *            └──────────────  a click, a keystroke, a page  ────────────────┘
 *
 * **If a future reader can trace a path where a click changes what is displayed without
 * re-entering `GET /sessions/…/networks`, D-79 has been broken.** That is the whole
 * claim of this file, and `NetworkTable.test.tsx`'s Arm A is what holds it: the options
 * object below installs the core row model and NOTHING ELSE, so the table has no
 * machinery with which to re-order, re-filter or re-slice the rows it was handed.
 * ---------------------------------------------------------------------------
 *
 * **Why the server does the filtering, sorting and paging (D-79) — and it is NOT
 * speed.** RESEARCH measured the 19-request client-side walk of all 3,706 rows at
 * 0.42 s / 1.26 MiB, which REFUTES the performance argument rather than supporting it
 * (F-3). D-79 stands on CORRECTNESS: `backend/queries.py::networks_page` is the one
 * authority for the filter and sort semantics — the literal-needle substring rule
 * (D-76), the Unicode casefold, `unknown` as a real stored value, and the unconditional
 * `a.bssid` tie-break (D-64) that is the only reason an ordering is total across pages.
 * Two implementations of one contract is how they drift, and the client's copy would be
 * the wrong one.
 *
 * **No client row model of any kind is installed — none for ordering, none for
 * narrowing, none for slicing.** Their ABSENCE is the contract: a client narrowing
 * model sitting alongside `manualFiltering: true` is harmless-looking dead weight today
 * and becomes a silent second filter the day someone flips a flag. (The three option
 * names are deliberately not spelled out anywhere in this file, following `client.ts`
 * and `ErrorPanel.tsx`: the text documenting a rule must not trip the check enforcing
 * it, which is this phase's dominant failure mode.)
 *
 * **Nothing is clamped.** `sort`, `dir`, `size` and `page` go to the API exactly as the
 * URL says. A hand-edited `size=500` earns the API's 422 and the operator reads it
 * (D-93 arm 2); silently correcting it to the real ceiling would hide a refusal and
 * teach a bound that is not the real one. `page` is likewise not held against `total`:
 * `rows: []` with `total > 0` is a state this view RENDERS rather than prevents.
 *
 * **T-06-46 — each `<tr>` carries `data-bssid` ONLY.** `est_lat`, `est_lon`,
 * `est_method` and `err_m` arrive on every row and are never serialised into an
 * attribute. A leaked estimate arrives with no position tier and no error radius beside
 * it, which is the one thing this project exists to prevent.
 *
 * ---------------------------------------------------------------------------
 * **FIVE DISTINCT ZERO AND FAILURE SURFACES, AND THEY ARE NEVER ONE.** D-93 enumerates
 * three; `06-UI-SPEC.md` § D adds a fourth that D-93 could not have foreseen, and § C1 a
 * fifth that the UI-SPEC itself could not — it was found by UAT driving a real 0-AP
 * session in a browser (F-UAT-1), not at design time. Each is selected by its OWN
 * condition, and the conditions are written out rather than collapsed, because the whole
 * content of R-2 is that one surface's copy is FALSE on another:
 *
 *   C1 `total === 0 && activeFilters === null` -> the session is empty (§ C1, F-UAT-1)
 *   C  `total === 0 && activeFilters !== null` -> `EmptyState`, not an error (§ C)
 *   D  `rows.length === 0 && total > 0`       -> past the end (§ D, R-2)
 *   E  the SESSION read refused               -> the whole view, no filter bar (§ E 404)
 *   E/F the NETWORKS read refused             -> the table panel only (§ E 422, § F 500)
 *
 * **C1 is the R-2 lesson learned a second time, and it cost a UAT pass to find.** C's
 * condition used to be the bare `total === 0`, so a session holding nothing rendered "None
 * of them match No filters active. Clear the filters to see the full table." — a filter
 * STATUS substituted where a filter DESCRIPTION belongs, and a button with no filters to
 * clear. `06-14-SUMMARY.md` RAISED that gap and it was not closed; the browser found it.
 * **C1 offers no action at all**, which is why `EmptyState.action` became optional: a
 * control claiming an effect it does not have is worse than no control (D-14).
 *
 * **C is not an error and must not wear one's chrome.** A `200` with `total: 0` is the
 * honest answer to a perfectly good request — `backend/queries.py::networks_page`'s own
 * docstring says so (D-54 / D-71), and 06-04 measured `security=bogus` and `band=6` as
 * `200`/`0` rather than refusals. So: no danger tint, no `role="alert"`, no `Refused`
 * heading. This file writes `role="alert"` nowhere at all; the refusal path carries it,
 * inside `ErrorPanel`, which is a different component on purpose.
 *
 * **D exists because D-82 puts `page` in an editable URL**, and because shrinking `size`
 * while deep in a result set produces the same state (`Pager`'s `onSizeChange` below
 * deliberately preserves that route). C's copy would say the filters matched nothing
 * where they matched 1,254 rows. That is the class of error the design document exists
 * to prevent, so the two are pinned mutually exclusive IN BOTH DIRECTIONS by
 * `NetworkTable.test.tsx`.
 *
 * **THE 500 PARAGRAPH IS GATED ON THE STATUS AND NEVER ON THE SERVER'S WORDS.** See
 * `NetworksRefused` below for the measurement that settles it: the `tier` integer is
 * `cli.EXIT_USAGE` (2) for the 404, for every 422 AND for the 500, because
 * `backend/app.py:236-239`'s `structural_failure_handler` passes that same constant into
 * `_error_body`. `tier` therefore CANNOT discriminate a structural failure, and the
 * alternative the UI-SPEC permits is not available. Sniffing the message string would be
 * a second, untested copy of the backend's exception taxonomy living in a component, and
 * it would fall to a reworded message.
 * ---------------------------------------------------------------------------
 */

import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type PaginationState,
  type Row,
  type SortingState,
  type Updater,
  type VisibilityState,
} from "@tanstack/react-table";
import {
  Fragment,
  memo,
  useCallback,
  useEffect,
  useRef,
  useState,
  type MouseEvent,
} from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client.ts";
import { useNetworks, useSession, type Disclosure } from "../api/queries.ts";
import type { NetworkPage, NetworkRow } from "../api/types.ts";
import { Button } from "../components/Button.tsx";
import { ColumnPicker } from "../components/ColumnPicker.tsx";
import { EmptyState } from "../components/EmptyState.tsx";
import { FilterBar } from "../components/FilterBar.tsx";
import { NetworkDetail } from "../components/NetworkDetail.tsx";
import { Pager, readoutText, type ReadoutFigures } from "../components/Pager.tsx";
import { Refusal } from "../components/Refusal.tsx";
import { Skeleton } from "../components/Skeleton.tsx";
import { UnknownValue } from "../components/UnknownValue.tsx";
import { count } from "../format/count.ts";
import { trackStatesLine, type TrackStatesLineView } from "../format/geo.ts";
import { localDateTime } from "../format/localDateTime.ts";
import { sessionViewHref, withSessionKey } from "../format/crossView.ts";
import { keyTitle } from "../format/session.ts";
import { VIEW_MAP_LINK, VIEW_POSTURE_LINK } from "../format/posture.ts";
import {
  DEFAULT_HIDE,
  DEFAULT_TABLE_STATE,
  buildNetworksQuery,
  filterClause,
  offsetFor,
  pageFromIndex,
  pageIndexOf,
  parseTableState,
  sortDisclosure,
  tableUrlParams,
  toggleHidden,
  type TableState,
} from "../format/tableState.ts";
import { useProbeDisclosure } from "../hooks/useProbeDisclosure.ts";
import {
  COLUMN_LABELS,
  HIDEABLE_COLUMN_IDS,
  networkColumns,
} from "../table/columns.tsx";
// The back link wears `.btn .btn--secondary` and this route mounts no `Button` of its
// own, so the stylesheet is imported here rather than relied on arriving through some
// other component's import graph. Vite deduplicates it.
import "../components/Button.css";
import "./NetworkTable.css";
import { CaptureText } from "../components/CaptureText.tsx";
import { escapeCapture } from "../format/captureText.ts";
import { pageTitle, VIEW_LABEL } from "../format/titles.ts";

/**
 * The empty page, at MODULE scope and frozen.
 *
 * TanStack Table identity-compares `data` (06-RESEARCH Pitfall 2). A `?? []` written at
 * the call site is a FRESH array on every render, which invalidates the row model on
 * every render — the same defect `table/columns.tsx` avoids by declaring its column
 * array here rather than inside a component.
 */
const EMPTY_ROWS: NetworkRow[] = [];
// Frozen as a second statement rather than inline: the library's `data` option is a
// MUTABLE array type, and an inline freeze would have to be cast back through `unknown`
// to satisfy it — a cast that would also hide a genuinely wrong element type.
Object.freeze(EMPTY_ROWS);

/**
 * No row open (D-112). Module scope for the same reason as `EMPTY_ROWS`: every render
 * whose networks key differs from the one the open set was built under reads THIS set,
 * so a `DataRow`'s `isOpen` stays a stable `false` rather than a fresh empty set's.
 */
const EMPTY_SET: ReadonlySet<string> = new Set();

/** Ten skeleton rows on first load (`06-UI-SPEC.md` § A). */
const SKELETON_ROWS = 10;

/**
 * The columns whose FIRST click sorts descending — `06-UI-SPEC.md` § 8's "most
 * interesting first". Every other column sorts ascending first.
 *
 * Declared rather than inferred. The library's own first-direction guess reads the type
 * of the first row's value, which makes the direction a function of the DATA: a page
 * whose first `essid` happens to be `null` would sort the name column descending, and
 * the behaviour would differ between one fixture and another for no reason the operator
 * could see.
 *
 * 07.2 (UI-SPEC Component Inventory 18k, D-156): the three PQC columns are deliberately
 * NOT here. Their server order puts the weakest network first under `asc`, so an
 * unsorted click on PQC, PQ bits or ≈ NIST level takes the default ascending direction.
 */
const DESC_FIRST: ReadonlySet<string> = new Set(["best_power", "channel"]);

/**
 * Column-scoped class suffixes, keyed by column id (07.3 E-07.3-1).
 *
 * State is the only column padded inline at `--space-sm`: it is fixed at 96 px, and the
 * locked literal `outside US` measures 70.5 px, which the inherited 16 px side padding
 * (a 64 px content box) would truncate. A FIXED table read through `Object.hasOwn`, keyed
 * by the column id this module defines, so the class is never derived from wire text
 * and a prototype member can never be returned (T-07.3-30).
 */
const COLUMN_CLASS: Readonly<Record<string, string>> = Object.freeze({ state: "state" });

/** ` {base}--{suffix}` for a column listed in `COLUMN_CLASS`, `""` for every other. */
function columnClass(base: string, id: string): string {
  return Object.hasOwn(COLUMN_CLASS, id) ? ` ${base}--${COLUMN_CLASS[id]}` : "";
}

/**
 * `06-UI-SPEC.md` § F's paragraph, verbatim from the Copywriting Contract.
 *
 * A string constant rather than JSX text, so the rendered whitespace is exactly what is
 * written here: JSX collapses a wrapped literal's newlines into single spaces, which
 * would make an exact-text assertion a claim about the source's line breaks.
 *
 * **It ADDS TO the server's sentence and never replaces it** — `ErrorPanel` renders the
 * refusal above it, verbatim, so D-17 is intact. Every sentence in it is true of ANY
 * failure of this endpoint, because the blast radius is a property of WHERE
 * `err_for_estimate` is called (inside the loop over the page's rows) and not of which
 * access point tripped it. That is why it is gated on the status alone.
 */
const BLAST_RADIUS =
  "The server refused to build this page. Because the networks query derives an error " +
  "radius for every row it returns, a failure on a single access point refuses this " +
  "session's whole table — every page and every ordering — not only the row that " +
  "caused it. Retrying will not change the result.";

/** The caption's clause when nothing is filtered, from the Copywriting Contract. */
const NO_FILTERS = "No filters active";

/**
 * `06-UI-SPEC.md` § C1 — the zero-AP session. Added by UAT finding F-UAT-1, not at design
 * time: the UI-SPEC enumerated six states and none of them was "the session is empty and
 * nothing is filtered", because every zero surface it wrote assumed something to undo.
 *
 * String constants for `BLAST_RADIUS`'s reason — the rendered whitespace is exactly what is
 * written here, so an exact-text assertion is a claim about the copy and not about where
 * JSX happened to wrap.
 */
/**
 * 06.1 UI-SPEC § 12: the sort-disclosure line's two actions. String constants for
 * `BLAST_RADIUS`'s reason -- an exact-text assertion is a claim about the copy.
 */
const SHOW_COLUMN = "Show column";
const CLEAR_SORT = "Clear sort";

const EMPTY_SESSION_HEADING = "This session holds no networks";
const EMPTY_SESSION_BODY =
  "Nothing was captured in this session, so there is nothing to filter or sort.";

/**
 * Which page the server actually ANSWERED, read from the page it returned.
 *
 * Deliberately not `state.page`. `placeholderData: keepPreviousData` keeps the outgoing
 * rows mounted while the next page is in flight, and `state` is already the NEW URL — so
 * a readout derived from `state` would jump to `51–100` over rows still reading `1–50`,
 * which is `06-UI-SPEC.md` § B's named defect: the table asserting something it has not
 * been told. `offset` and `limit` travel on the wire beside the rows, so they move only
 * when the rows do.
 */
function landedPage(page: NetworkPage): number {
  // The API refuses `limit=0` with a 422 (06-04 measured it), so this guard never fires
  // in practice. It exists because an Infinity in a heading would be worse than a 1.
  return page.limit <= 0 ? 1 : Math.floor(page.offset / page.limit) + 1;
}

/** How many pages `total` rows make at `size` per page. At least one, always. */
function pagesFor(total: number, size: number): number {
  return size <= 0 ? 1 : Math.max(1, Math.ceil(total / size));
}

/**
 * 07.2 criterion 4 (UI-SPEC § Every State, A-07.2-4, R-07.2-3): the one sentence a
 * `pqc=pqc_safe` zero adds, explaining that the bucket is empty BY CONSTRUCTION -- the
 * allowlist of post-quantum key establishments ships empty (D-145 arm 6).
 */
const PQC_SAFE_EMPTY_SENTENCE =
  "No network can be PQC-safe yet: PROWL's allowlist of post-quantum key establishments " +
  "is empty, because no deployed Wi-Fi key establishment qualifies today. ";

/**
 * `06-UI-SPEC.md` § C's body. Unchanged copy, with ONE amendment (07.2 criterion 4,
 * UI-SPEC A-07.2-4, R-07.2-3): when `pqc === "pqc_safe"` AND the server's page states
 * an empty allowlist (WR-04) the allowlist sentence is inserted before the closing
 * instruction, whatever other filters are active. Every
 * other zero-match body is byte-unchanged. Still ONE builder: there is no second
 * function for the variant.
 *
 * **The clause is a REQUIRED `string` parameter, not `figures.activeFilters ?? NO_FILTERS`,
 * and that is the fix for F-UAT-1 rather than a tidy-up.** It used to fall back to the
 * caption's `No filters active`, which substituted a filter STATUS where a filter
 * DESCRIPTION belongs and rendered, in a real browser over a real 0-AP session: "None of
 * them match No filters active." A fallback is now unrepresentable — the compiler requires
 * the caller to have a clause in hand, and the only caller that can is the arm gated on
 * `activeFilters !== null`. The zero-AP case has its own surface (§ C1) instead.
 */
function noMatchBody(
  figures: ReadoutFigures,
  clause: string,
  pqc: string | null,
  pqcSafeAllowlistSize: number | null,
): string {
  // WR-04 (code review 2026-10-01): the allowlist sentence is a fact about
  // `backend/pqc.py::PQC_SAFE_AKMS`, so it renders only when the SERVER's page says the
  // allowlist holds 0 entries (D-149). A missing figure drops the sentence: silence, not
  // an unbacked claim.
  return (
    `This session holds ${count(figures.sessionTotal)} networks. ` +
    `None of them match ${clause}. ` +
    (pqc === "pqc_safe" && pqcSafeAllowlistSize === 0 ? PQC_SAFE_EMPTY_SENTENCE : "") +
    "Clear the filters to see the full table."
  );
}

/** `06-UI-SPEC.md` § D's body — R-2's copy, which names the MATCH count, never zero. */
function pastTheEndBody(figures: ReadoutFigures): string {
  const pages = pagesFor(figures.total, figures.size);
  return (
    `${count(figures.total)} networks match these filters, which is ` +
    `${count(pages)} pages at ${count(figures.size)} rows per page.`
  );
}

/**
 * The clip-hidden `<caption>`: the orientation a sighted user gets from the pager strip.
 *
 * Same three figures as the readout, from the same source, so a screen-reader user and a
 * sighted user are never told two different things about one page.
 *
 * 06.1 D-96/D-106: when no visible header can carry the sort -- its column is hidden, or
 * the sort key has no column in this view -- `disclosure` is `sortDisclosure`'s sentence
 * and is appended as a final clause (`… 3,706 in session. Sorted by Power, descending
 * (column hidden).`). It is the SAME string the visible disclosure line renders, so the
 * two cannot drift. When `disclosure` is `null` the output is byte-identical to Phase 6's
 * caption (criterion 6).
 */
function captionText(
  sessionName: string,
  figures: ReadoutFigures,
  disclosure: string | null,
): string {
  const offset = offsetFor(figures);
  return (
    `Networks in ${escapeCapture(sessionName)}. ${figures.activeFilters ?? NO_FILTERS}. ` +
    `Showing rows ${count(offset + 1)} to ${count(offset + figures.rowsOnPage)} of ` +
    `${count(figures.total)} matching, ${count(figures.sessionTotal)} in session.` +
    (disclosure === null ? "" : ` ${disclosure}.`)
  );
}

/**
 * Did this emission come from the search box?
 *
 * `06-UI-SPEC.md` § 2: a keystroke inside the debounce window REPLACES the history
 * entry and everything else PUSHES, so Back steps through filter changes without
 * stacking one entry per typed character. `FilterBar` emits a whole `TableState` rather
 * than saying which control moved, and this is the discriminator that needs no second
 * channel: only the search box can change `q` while leaving every other field alone.
 * `page` is excluded because every filter emission resets it.
 */
function isSearchKeystroke(current: TableState, next: TableState): boolean {
  return (
    next.q !== current.q &&
    next.security === current.security &&
    // 07.2 D-162: a pqc change is never a keystroke, so it always PUSHES.
    next.pqc === current.pqc &&
    next.band === current.band &&
    next.hideSelf === current.hideSelf &&
    next.sort === current.sort &&
    next.dir === current.dir &&
    next.size === current.size
  );
}

/** `Networks · Tue 16 Sep 2025, 7:42 PM`, or `Networks` when no start time is known. */
function subline(localStart: string | null): string {
  // D-09 / T-03-36: when `local_start` is null the clause is DROPPED — not replaced by
  // a dash, and never back-filled from `start_utc`, which would tell the operator they
  // drove at a time they did not.
  return localStart === null ? "Networks" : `Networks · ${localDateTime(localStart)}`;
}

export function NetworkTable() {
  useEffect(() => {
    document.title = pageTitle("networks");
  }, []);
  const { id } = useParams();
  // IN-04 / 11 Pitfall 5 / T-11-11, mirrored from RouteMap.tsx: only a run of digits is an
  // id. `abc`, `1.5` and `-1` are refused too and stay NaN, so neither query fetches (both
  // refuse a non-finite id, T-06-45) and no cross-view link or Back state is built from
  // junk: a `/sessions/NaN/...` href is never rendered.
  const valid = /^\d+$/.test(id ?? "");
  const sessionId = valid ? Number(id) : Number.NaN;
  const session = useSession(sessionId);

  const [searchParams, setSearchParams] = useSearchParams();
  const state = parseTableState(searchParams);
  // D-403: the key the URL carries, else the loaded card's; every URL write re-adds it.
  const sessionKey = searchParams.get("k") ?? session.data?.card.session_key ?? null;
  // The probed-SSID preference (TBL-08, D-122..D-124). NOT URL state and not part of the
  // networks query key; named `probeDisclosure` because `disclosure` below is the sort
  // disclosure. 07-08 hands it to the detail rows.
  const [probeDisclosure, setProbeDisclosure] = useProbeDisclosure();
  const networksQuery = buildNetworksQuery(state);
  const networks = useNetworks(sessionId, networksQuery);

  /*
   * Row expansion (D-110..D-113), OUTSIDE TanStack: the options object below carries no
   * expansion machinery, which is what keeps Arm A1's subject unchanged.
   *
   * The open set is tagged with the networks query it was opened under, and a render
   * whose `networksKey` differs reads it as EMPTY (D-112, RESEARCH Pattern 2). That is
   * the reset, with no effect and so no committed frame showing stale open rows over a
   * new page (T-07-28). The key is built from the REQUEST params, never from the URL
   * string: `buildNetworksQuery` takes the state without `hide`, so hiding a column keeps
   * rows open, and the probe switch is not in it either. Keyed by BSSID, not `row.id`:
   * `row.id` is the row's index on the page.
   */
  const networksKey = `${sessionId}?${networksQuery.toString()}`;
  const [expanded, setExpanded] = useState<{ key: string; open: ReadonlySet<string> }>(
    () => ({ key: networksKey, open: EMPTY_SET }),
  );
  // The derivation alone would only HIDE a stale set: Back to the query it was opened
  // under would re-open those rows, which is D-112 broken (measured, 07-08 M14 guard). So
  // the set is also DROPPED, by React's render-phase "adjust state when an input changes"
  // idiom — still no effect, and React re-renders before committing, so the derivation
  // above and this reset agree on every committed frame.
  if (expanded.key !== networksKey) {
    setExpanded({ key: networksKey, open: EMPTY_SET });
  }
  const open = expanded.key === networksKey ? expanded.open : EMPTY_SET;
  /*
   * Review finding WR-02: while the new key's page loads, `keepPreviousData` keeps the
   * OUTGOING rows mounted and clickable. A toggle there would be recorded under the NEW
   * key, so the row would arrive already open on the incoming page (if its BSSID is on
   * it) and a detail request would fire for a row of the previous query — the stale-open
   * state D-112 / T-07-28 exists to prevent. Placeholder rows therefore toggle nothing.
   *
   * It RETURNS whether it acted (review finding WR-02, iteration 2), so a row's
   * double-click guard can remember that its first click did nothing and not "undo" a
   * toggle that never happened on whatever page has landed by the second click.
   */
  const isPlaceholderRows = networks.isPlaceholderData;
  const toggle = useCallback(
    (bssid: string): boolean => {
      if (isPlaceholderRows) return false;
      setExpanded((prev) => {
        const base = prev.key === networksKey ? prev.open : EMPTY_SET;
        const next = new Set(base);
        if (next.has(bssid)) next.delete(bssid);
        else next.add(bssid);
        return { key: networksKey, open: next };
      });
      return true;
    },
    [networksKey, isPlaceholderRows],
  );
  /*
   * WHICH BSSID the current click burst's single click actually toggled (null if it
   * toggled nothing), so the second click of a double-click undoes exactly that toggle
   * and no other (guard 4, WR-03). It lives on the TABLE, not on each row (review
   * finding WR-01, iteration 3): click 1 and click 2 of a double-click can land on
   * different row instances when the page swaps under a stationary pointer, and a
   * BSSID-keyed row keeps its instance across the swap. A per-row marker therefore
   * outlived its burst, and click 2 re-opened a row the operator had opened earlier.
   * Every click on any row, the chevron button included, clears or resets it. The ref
   * object is stable, so passing it down leaves the memoized rows alone.
   */
  const clickBurst = useRef<string | null>(null);

  /** The one write path. Everything that changes the view comes through here. */
  function writeState(next: TableState, replace: boolean) {
    setSearchParams(withSessionKey(tableUrlParams(next), sessionKey), { replace });
  }

  // TanStack's two controlled slices, derived from the URL on every render. The
  // ordering array has length 1 by construction, and the multi-sort option is disabled
  // below to keep it there: a two-element array is an ordering the API cannot express,
  // and a shift-click is all it would take. (The option is named once, in the options
  // object, and not a second time in this comment -- the idiom `client.ts` and
  // `ErrorPanel.tsx` record, because a criterion its own explanation can fail is not a
  // criterion.)
  const sorting: SortingState = [{ id: state.sort, desc: state.dir === "desc" }];
  const pagination: PaginationState = {
    pageIndex: pageIndexOf(state),
    pageSize: state.size,
  };
  // The third controlled slice (06.1 D-82/D-102): READ-ONLY, derived from the URL on
  // every render, and never written back through the table. `state.hide` is already
  // allowlisted by the parser, so no URL string becomes a key here, and `fromEntries`
  // creates own properties even for a `__proto__` id (RESEARCH F-4). TanStack does NOT
  // enforce a column's no-hiding flag against controlled state (F-2d), so the parser is
  // the guard that keeps SSID on screen. The picker writes the URL; a visibility handler
  // installed here would be dead code nothing calls.
  const columnVisibility: VisibilityState = Object.fromEntries(
    state.hide.map((columnId) => [columnId, false]),
  );

  const table = useReactTable<NetworkRow>({
    data: networks.data?.rows ?? EMPTY_ROWS,
    columns: networkColumns,
    getCoreRowModel: getCoreRowModel(),

    // Fully manual: the table computes the column model and renders. It computes no
    // rows. See the docstring — this is D-79 expressed as configuration.
    manualSorting: true,
    manualFiltering: true,
    manualPagination: true,

    // The row-count option, not the page-count one: the latter is DERIVED from this and
    // the page size, and `NetworkPage.total` is the filter count, which is exactly what
    // a pager needs.
    rowCount: networks.data?.total ?? 0,

    enableMultiSort: false,

    state: { sorting, pagination, columnVisibility },

    // Both `Updater` branches — a value and a function — are handled in each handler,
    // or a `table.nextPage()` call silently does nothing. And both write to the URL
    // rather than to a local setter: a local setter is the version of this component in
    // which a click changes the display without re-entering the fetch.
    onSortingChange: (updater: Updater<SortingState>) => {
      const next = typeof updater === "function" ? updater(sorting) : updater;
      const column = next[0];
      if (column === undefined) return;
      // Sorting resets `page` to 1 — otherwise page 7 of the new ordering is a place
      // the operator never asked to be.
      writeState(
        {
          ...state,
          sort: column.id,
          dir: column.desc ? "desc" : "asc",
          page: 1,
        },
        false,
      );
    },
    onPaginationChange: (updater: Updater<PaginationState>) => {
      const next = typeof updater === "function" ? updater(pagination) : updater;
      writeState(
        { ...state, page: pageFromIndex(next.pageIndex), size: next.pageSize },
        false,
      );
    },
  });

  // 06.1: ONE derivation of what the header row can show, consumed by the caption clause
  // and the visible disclosure line alike. The VISIBLE leaf ids, not the hidden list: a
  // sort key with no column at all (`bssid`) is as invisible as a hidden one (D-106).
  const visibleIds = table.getVisibleLeafColumns().map((column) => column.id);
  const disclosure = sortDisclosure(state, visibleIds);

  // UI-SPEC "Actions that unmount the focused control": `Show column` always unmounts the
  // disclosure line and `Clear sort` can, and focus must never drop to `<body>`. The
  // handlers raise this flag; the effect below runs once the URL they wrote has rendered.
  const sortActionFocus = useRef(false);
  const panelRef = useRef<HTMLDivElement>(null);
  const urlKey = searchParams.toString();
  useEffect(() => {
    if (!sortActionFocus.current) return;
    sortActionFocus.current = false;
    const panel = panelRef.current;
    if (panel === null) return;
    // The header's sort button when the sorted column is rendered. `state.sort` is URL
    // text, so it reaches a selector ONLY once it is known to be a visible column id --
    // an allowlisted value, never raw input (T-06.1-03).
    const header = visibleIds.includes(state.sort)
      ? panel.querySelector<HTMLElement>(`[data-testid="sort-${state.sort}"]`)
      : null;
    const target =
      header ??
      panel.querySelector<HTMLElement>('[data-testid="sort-disclosure"] button');
    target?.focus();
    // Keyed on the URL alone: that is what the two actions change.
  }, [urlKey]);

  // A 404 on the session refuses the WHOLE view: there is nothing to show networks OF,
  // and this is `PlaceholderPane`'s WR-06 trap reached through the table. A view that
  // rendered its chrome, its filter bar and an empty body for session 999999 would be
  // telling the operator that session exists and holds nothing.
  //
  // NO RETRY. The 404 is `no session with id 999999 in this database` and the identical
  // request cannot succeed; offering the button would spend the operator's next minute
  // proving it. The one affordance that CAN change the outcome is the back link, and it
  // follows the panel rather than preceding it, per § E.
  if (session.isError) {
    return (
      <section className="network-table" data-testid="network-table">
        <div className="network-table__refused" data-testid="network-refused">
          <Refusal error={session.error} />
          <BackLink />
        </div>
      </section>
    );
  }

  const clause = filterClause(state);
  const landed = networks.data;
  /**
   * The session card, read ONCE.
   *
   * One binding rather than `session.data?.…` at each site, because the sites are what
   * drifted: the header waited for it and the body coalesced it, and the two then
   * disagreed about whether the session's population was known.
   */
  const card = session.data?.card;
  /**
   * 07.3 (D-177, D-178): the track's state set, read ONCE beside `card` for the same
   * reason. It renders only inside the header's `card` guard, so the in-flight window
   * draws nothing rather than the defensive "no track state set" arm.
   */
  const trackStates = session.data?.track_states;

  /**
   * The readout figures. `null` until BOTH reads have landed.
   *
   * Derived from the page the server ANSWERED — see `landedPage` — and from the session
   * card, and it waits for both because every field here is a MEASUREMENT and there is no
   * honest value for one that has not been taken yet.
   *
   * **`sessionTotal` is why the gate is on both, and `?? 0` was the defect (CR-02).** The
   * two reads are independent requests; `session.data` is undefined for the whole first
   * paint of every load of this route and for however long the race lasts after the page
   * arrives. A `0` there is not a missing figure, it is a FALSE ONE: § C's body reads
   * "This session holds 0 networks" over a session holding 3,706, the caption reads
   * "0 in session", and the `role="status"` region announces it aloud. D-55 states the
   * rule this broke — `api/types.ts`: "Unknown is `null`, never `0`" — and `columns.tsx`
   * refuses the identical shortcut for `best_power` ("An absence, never a zero").
   *
   * A different number would not have fixed it, and neither would `sessionTotal: number |
   * null` plus a D-09 unknown treatment in three consumers: the honest thing is that there
   * is no readout to give yet. So the body now waits exactly as long as the header at
   * `card === undefined` below already did, and the two can no longer disagree. The rows
   * still render throughout; it is the FIGURES that wait.
   *
   * `rowCount: networks.data?.total ?? 0` above is deliberately NOT this case: the library
   * uses it for page arithmetic the Pager does not read, and no operator-facing string
   * derives from it.
   */
  const figures: ReadoutFigures | null =
    landed === undefined || card === undefined
      ? null
      : {
          page: landedPage(landed),
          size: landed.limit,
          rowsOnPage: landed.rows.length,
          total: landed.total,
          // D-81's second figure, already fetched for the view header. Plan 06-04 pinned
          // the two counts as ONE population over a real ref-drive ingest, which is why no
          // second unfiltered networks query exists.
          sessionTotal: card.aps,
          activeFilters: clause,
          // D-349: the session's excluded null-BSSID pseudo-APs, from the card.
          placeholderExcluded: card.placeholder_aps,
        };

  return (
    <section className="network-table" data-testid="network-table">
      <h1 className="visually-hidden">{VIEW_LABEL.networks}</h1>
      {/*
       * D-185 / A-07.4-3: the posture page is one click from the table it summarises. The
       * populated view only -- a refused arm keeps the back link alone, because a session
       * that could not be read has no posture to show either.
       */}
      {/*
       * 11 D-294 / D-290: the same session's route map and posture page, hide-self carried
       * from this URL and nothing else (D-292, D-293). Only for a valid id (T-11-11); the
       * back link carries the session in router state (D-296) under the same gate.
       */}
      <div className="network-table__links">
        <BackLink sessionId={valid ? sessionId : undefined} />
        {valid && (
          <>
            <Link
              className="btn btn--secondary"
              to={sessionViewHref(sessionId, "map", { hideSelf: state.hideSelf, key: sessionKey })}
            >
              {VIEW_MAP_LINK}
            </Link>
            <Link
              className="btn btn--secondary"
              to={sessionViewHref(sessionId, "pqc", { hideSelf: state.hideSelf, key: sessionKey })}
            >
              {VIEW_POSTURE_LINK}
            </Link>
          </>
        )}
      </div>

      {/*
       * The announcement, and it is its OWN node.
       *
       * `UploadControl`'s WR-04 lesson, applied before it is learned again: putting these
       * attributes on the VISIBLE readout read a running number aloud several times a
       * second. This node is clip-hidden (so it stays in the accessibility tree — not
       * `display: none`, which removes it), it is mounted from the first render so a
       * later text change is an UPDATE a screen reader will voice, and its text is a
       * function of the LANDED page only. A keystroke cannot move it: the search box
       * debounces 250 ms and `keepPreviousData` holds the outgoing page until the new one
       * arrives, so this changes when a fetch SETTLES and at no other moment.
       */}
      <p
        className="visually-hidden"
        role="status"
        aria-live="polite"
        data-testid="table-announce"
      >
        {figures === null ? "" : readoutText(figures)}
      </p>

      {/* While the session read is in flight the heading renders NOTHING: it is one
          short line, and inventing a name is worse than waiting for it. */}
      {card === undefined ? null : (
        <header className="network-table__header" data-testid="network-table-header">
          {/* D-370: session name is capture text. */}
          <h2 className="network-table__heading" title={escapeCapture(keyTitle(card.session_key))}>
            <CaptureText text={card.name} />
          </h2>
          <p className="network-table__subline">{subline(card.local_start)}</p>
          <TrackStatesHeading view={trackStatesLine(trackStates, card.collector_kind)} />
        </header>
      )}

      <FilterBar
        state={state}
        onChange={(next) => writeState(next, isSearchKeystroke(state, next))}
        // The Columns control (TBL-07). Display-only (D-79): `hide` never reaches the
        // request. Each toggle PUSHES and resets nothing (D-101), so it writes here
        // directly rather than through FilterBar's onChange/commit, which forces page 1.
        // The URL is the only store (D-102).
        trailing={
          <ColumnPicker
            columns={networkColumns}
            labels={COLUMN_LABELS}
            hideable={HIDEABLE_COLUMN_IDS}
            defaultHide={DEFAULT_HIDE}
            hide={state.hide}
            onChange={(hide) => writeState({ ...state, hide }, false)}
          />
        }
        // The probe switch (TBL-08) is not a filter and not URL state (D-123, D-124). It
        // writes one browser-storage key through the hook, never through FilterBar's
        // onChange/commit (which forces page 1), and it is not part of the networks
        // query key, so flipping it never refetches the page.
        probeDisclosure={{
          revealed: probeDisclosure === "revealed",
          onChange: (revealed) =>
            setProbeDisclosure(revealed ? "revealed" : "redacted"),
        }}
      />

      {/*
       * THE FIVE-BRANCH SELECTION. Each condition is written out rather than collapsed
       * (see the docstring): the whole content of R-2 is that one surface's copy is FALSE
       * on another, so a reader must be able to see which condition selects which words.
       *
       * It became five with F-UAT-1. The fifth arm is not a variant of the no-match arm; it
       * is the case where the no-match copy was measured saying something untrue, so
       * collapsing the two back together is the defect, not a simplification.
       */}
      {networks.isError ? (
        // § E 422 and § F 500 — the table panel is replaced; the header and the filter
        // bar stay, because there is still something to filter.
        <NetworksRefused
          error={networks.error}
          // D-107: every table setting goes back to its default EXCEPT `hide`. `hide`
          // never reaches the server, so it cannot be what the 422 refused, and resetting
          // it would move the view without being asked.
          onReset={() => writeState({ ...DEFAULT_TABLE_STATE, hide: state.hide }, false)}
        />
      ) : figures !== null && figures.total === 0 && figures.activeFilters === null ? (
        /*
         * § C1 (F-UAT-1) — the SESSION is empty, and nothing is filtered.
         *
         * A FIFTH zero surface rather than a patched § C, because § C's every sentence is
         * false here: no filter matched nothing, there is no filter to describe, and there
         * is nothing to clear. Measured in a browser over `uat.db` session 2, § C rendered
         * "None of them match No filters active. Clear the filters to see the full table."
         *
         * **No action, deliberately** (`EmptyState`'s `action` is optional for exactly this
         * surface). A `Clear filters` button here claims an effect it does not have, which
         * is D-14's objection to an upload cancel button reached from the other direction.
         * Nothing the operator can press changes an empty capture; the honest surface says
         * what is true and offers nothing.
         *
         * Distinguished from § C by `activeFilters === null` and from § D by `total === 0`,
         * and each condition is spelled out at its own arm — see the selection note below.
         */
        <div
          className="network-table__panel network-table__zero"
          data-testid="zero-empty-session"
        >
          <EmptyState heading={EMPTY_SESSION_HEADING} body={EMPTY_SESSION_BODY} />
        </div>
      ) : figures !== null && figures.total === 0 && figures.activeFilters !== null ? (
        // § C (D-93 arm 1) — the filters match nothing. A 200, not a refusal. The
        // `activeFilters !== null` half is NOT redundant with the arm above it: written out,
        // it is what narrows the clause to a `string` for `noMatchBody`, so the F-UAT-1
        // substitution cannot return by someone reordering these two arms.
        <div className="network-table__panel network-table__zero" data-testid="zero-no-match">
          <EmptyState
            heading="No networks match these filters"
            body={noMatchBody(
              figures,
              figures.activeFilters,
              state.pqc,
              landed?.pqc_safe_allowlist_size ?? null,
            )}
            action={{
              label: "Clear filters",
              // The sort, the direction and the page size are the operator's; only the
              // five filters are cleared (07.2 D-162 adds pqc), and `page` goes back to 1
              // because page 7 of the unfiltered result is a place nobody asked to be.
              onClick: () =>
                writeState(
                  { ...state, q: "", security: null, band: null, pqc: null, hideSelf: false, page: 1 },
                  false,
                ),
              // `--primary`: the only accent fill on the page in this state.
            }}
          />
        </div>
      ) : figures !== null && figures.rowsOnPage === 0 && figures.total > 0 ? (
        // § D (R-2) — past the end. Distinguished from § C by `total > 0` and by nothing
        // else: inspecting the filters here would make this branch a second, disagreeing
        // answer to a question `total` already answers.
        <div className="network-table__panel network-table__zero" data-testid="zero-past-end">
          <EmptyState
            heading={`Page ${count(figures.page)} is past the end of this result`}
            body={pastTheEndBody(figures)}
            action={{
              label: "Go to the last page",
              onClick: () =>
                writeState(
                  { ...state, page: pagesFor(figures.total, figures.size) },
                  false,
                ),
              // `--secondary`: a page past the end is a navigational slip, not the
              // page's purpose.
              variant: "secondary",
            }}
          />
        </div>
      ) : (
        <div className="network-table__panel" data-testid="network-panel" ref={panelRef}>
          {/*
           * `tabindex="0"` is not optional: a scrollable region that cannot be reached
           * by keyboard is unusable by keyboard. Rows are not focusable and not
           * clickable in Phase 6, so this is the only tab stop in the table.
           *
           * AMENDED BY PHASE 07 (A-07-7): rows are now clickable (a click toggles the
           * row's detail), and each row's expand button is a tab stop, in row order,
           * after this region. The rows themselves remain unfocusable.
           */}
          <div
            className="network-table__scroll network-table__scroll--sticky"
            role="region"
            aria-label="Networks"
            tabIndex={0}
          >
            {/* A real `<table>`, not divs wearing a role. */}
            <table className="network-table__grid">
              {/*
               * Clip-hidden, and it must be the table's FIRST child. Rendered only once a
               * page has landed: on first load there are no rows to describe and the
               * `Skeleton`'s own `aria-label` is what announces the wait.
               */}
              {/* IN-04: no `?? ""` on the session name. `figures` is non-null only once
                  `card` is too, so the empty-name caption — `Networks in . No filters
                  active. …` — is now unrepresentable rather than merely unlikely. The
                  second clause is what narrows `card` for the compiler; it cannot fire on
                  its own, since `figures` is built from `card`. */}
              {figures === null || card === undefined ? null : (
                <caption className="visually-hidden" data-testid="table-caption">
                  {captionText(card.name, figures, disclosure?.text ?? null)}
                </caption>
              )}

              {/* F-3 (06.1): the VISIBLE leaf columns, like the head and the body. The
                  all-columns accessor, which includes hidden columns, would emit six
                  `<col>`s over five cells, and under a fixed table layout every width
                  after the hidden one would shift onto its neighbour. */}
              <colgroup>
                {table.getVisibleLeafColumns().map((column) => {
                  // The geometry comes from the column definition (plan 06-10), so the
                  // route does not keep a second copy of the widths that can drift.
                  // jsdom loads no stylesheet, so the TOKEN NAME in this attribute is
                  // the assertable artefact.
                  const meta = column.columnDef.meta;
                  const width = `var(${meta?.widthVar ?? ""})`;
                  return (
                    <col
                      key={column.id}
                      data-column={column.id}
                      style={
                        meta?.widthMode === "min"
                          ? { minWidth: width }
                          : { width }
                      }
                    />
                  );
                })}
              </colgroup>

              <thead className="network-table__head">
                {table.getHeaderGroups().map((group) => (
                  <tr key={group.id}>
                    {group.headers.map((header) => {
                      const sorted = header.column.getIsSorted();
                      const align = header.column.columnDef.meta?.align ?? "left";
                      // The direction a first click would take, so the hover hint
                      // points where the click goes.
                      const hintDesc = DESC_FIRST.has(header.column.id);
                      return (
                        <th
                          key={header.id}
                          scope="col"
                          className={`network-table__th network-table__th--${align}${columnClass("network-table__th", header.column.id)}`}
                          // Exactly one `<th>` carries a non-`none` value when the
                          // sort key is a visible column, and zero otherwise; the
                          // caption carries the sort clause if and only if that count
                          // is zero (D-96, clarified by D-106).
                          aria-sort={
                            sorted === "asc"
                              ? "ascending"
                              : sorted === "desc"
                                ? "descending"
                                : "none"
                          }
                          data-sort-id={header.column.id}
                        >
                          {/*
                           * A REAL `<button type="button">` filling the cell, so Enter
                           * and Space sort with no hand-written key handler. The click
                           * goes through the table's own ordering setter, which is the
                           * handler above, which writes the URL.
                           */}
                          <button
                            type="button"
                            className="network-table__sort"
                            data-testid={`sort-${header.column.id}`}
                            // UI-SPEC § 2: the header title rides on the column
                            // definition (only the three PQC columns set one), so the
                            // route holds no second table of titles (D-158, D-161).
                            title={header.column.columnDef.meta?.headerTitle}
                            onClick={() =>
                              header.column.toggleSorting(
                                sorted === false ? hintDesc : sorted !== "desc",
                              )
                            }
                          >
                            <span className="network-table__label">
                              {flexRender(
                                header.column.columnDef.header,
                                header.getContext(),
                              )}
                            </span>
                            {sorted === false ? (
                              // No PERSISTENT caret on an unsorted header: eight of
                              // them would turn the header into noise and compete with
                              // the one caret that means something. The stylesheet
                              // reveals this on hover and focus only.
                              <span
                                className="network-table__caret network-table__caret--hint"
                                aria-hidden="true"
                              >
                                {hintDesc ? "▼" : "▲"}
                              </span>
                            ) : (
                              <span
                                className="network-table__caret network-table__caret--on"
                                aria-hidden="true"
                              >
                                {sorted === "desc" ? "▼" : "▲"}
                              </span>
                            )}
                          </button>
                        </th>
                      );
                    })}
                  </tr>
                ))}
              </thead>

              <NetworkRows
                table={table}
                isPending={networks.isPending}
                isFetching={networks.isFetching}
                open={open}
                isPlaceholderRows={isPlaceholderRows}
                onToggle={toggle}
                clickBurst={clickBurst}
                visibleKey={visibleIds.join(",")}
                sessionId={sessionId}
                probeDisclosure={probeDisclosure}
              />
            </table>
          </div>

          {/* First load only. The real header row is drawn above it, because the
              columns are known before the data is. */}
          {networks.isPending ? (
            <Skeleton
              count={SKELETON_ROWS}
              label="Loading networks"
              variant="rows"
            />
          ) : null}

          {/* 06.1 D-95/D-109: the sort no header can show, disclosed as the panel's LAST
              child -- attached to the table, not to the pager. NOT a live region: the
              caption already carries the same sentence for assistive technology, and an
              announcement on every hide would be noise. The sentence is React text only,
              so a hand-edited sort key prints as text (T-06.1-04). */}
          {disclosure === null ? null : (
            <div className="network-table__sort-note" data-testid="sort-disclosure">
              <p id="sort-disclosure-text" className="network-table__sort-text">
                {disclosure.text}
              </p>
              {disclosure.showColumnId === null ? null : (
                <Button
                  variant="secondary"
                  data-testid="sort-disclosure-show"
                  aria-describedby="sort-disclosure-text"
                  onClick={() => {
                    const columnId = disclosure.showColumnId;
                    if (columnId === null) return;
                    sortActionFocus.current = true;
                    // D-95: that id leaves `hide`; sort, dir and page are untouched.
                    writeState({ ...state, hide: toggleHidden(state.hide, columnId) }, false);
                  }}
                >
                  {SHOW_COLUMN}
                </Button>
              )}
              {disclosure.offerClear && (
                <Button
                  variant="secondary"
                  data-testid="sort-disclosure-clear"
                  aria-describedby="sort-disclosure-text"
                  onClick={() => {
                    sortActionFocus.current = true;
                    // D-97 + D-108: back to the default ordering, page 1; `hide` kept.
                    writeState(
                      {
                        ...state,
                        sort: DEFAULT_TABLE_STATE.sort,
                        dir: DEFAULT_TABLE_STATE.dir,
                        page: 1,
                      },
                      false,
                    );
                  }}
                >
                  {CLEAR_SORT}
                </Button>
              )}
            </div>
          )}
        </div>
      )}

      {/*
       * The pager strip. Rendered over a page that HAS rows: in § C and § D the way out
       * is the zero surface's own action, and a strip reading `1951–1950 of 1,254` beneath
       * a panel explaining that you are past the end would be the readout contradicting
       * the words above it.
       *
       * Every figure comes from `figures` — the LANDED page — which is what holds § B's
       * rule that the readout does not move until the new page arrives.
       */}
      {figures === null || figures.rowsOnPage === 0 ? null : (
        <Pager
          {...figures}
          /*
           * WR-03. `figures.page` is the LANDED page and drives the readout, which must
           * not move until the rows do (§ B). The BUTTONS step from here instead -- where
           * the operator has asked to be -- because `keepPreviousData` holds the outgoing
           * page, so a second Next inside the request window used to re-emit the page
           * already requested: one advance for two clicks, plus a duplicate history entry
           * that made the first Back appear to do nothing.
           */
          requestedPage={state.page}
          // A page change goes through the table's own setter, so `onPaginationChange`
          // above is the single path and a programmatic page step behaves identically.
          onPageChange={(page) => table.setPageIndex(pageIndexOf({ page }))}
          /*
           * A size change is written DIRECTLY, and it deliberately leaves `page` alone.
           *
           * Two things are being avoided. The library's own page-size setter recomputes
           * which page you are on from the row you were looking at, which moves the
           * operator's view without being asked. And resetting to page 1 here would
           * REMOVE a state the view must be able to reach: `format/tableState.ts`'s
           * boundary table names shrinking `size` while deep in the result set as one of
           * the two routes to R-2 (`rows: []` with `total > 0`), and plan 06-12 recorded
           * the same decision for the `Pager` itself. Plan 06-14 RENDERS that state
           * honestly; this handler must not quietly make it unreachable.
           */
          onSizeChange={(size) => writeState({ ...state, size }, false)}
        />
      )}
    </section>
  );
}

/**
 * `PlaceholderPane`'s back link, verbatim — same element, same class, same
 * router-relative path — so there is ONE back link in this app and not two.
 */
/**
 * The track-state heading line (07.3 D-178, the operator-confirmed wireframe 8.2
 * addition; A-07.3-7; 07.3-UI-SPEC § The view header, § 3).
 *
 * Lays out `trackStatesLine`'s view and decides nothing: entries arrive in the server's
 * order (first entry along the track) and are rendered in that order. Every server
 * string is React TEXT or a `data-*` attribute VALUE (React-escaped, T-07.3-30);
 * `data-track-states` carries the builder's closed `kind`, never the wire's word, and no
 * class name is derived from wire text. A plain `<p>`: no role, no tab stop.
 */
function TrackStatesHeading({ view }: { view: TrackStatesLineView }) {
  const dash = view.kind === "empty" || view.kind === "absent";
  return (
    <p
      className="network-table__subline network-table__states"
      data-testid="track-states"
      data-track-states={view.kind}
      title={view.title}
    >
      {view.glyph === null ? null : (
        <>
          <span aria-hidden="true">{view.glyph}</span>{" "}
        </>
      )}
      {view.prefix}
      {dash ? (
        <UnknownValue title={view.title} />
      ) : (
        view.entries.map((entry, index) => (
          <Fragment key={index}>
            {index === 0 ? null : ", "}
            <span
              className={entry.near ? "network-table__states-near" : undefined}
              data-code={entry.code ?? ""}
              data-near-boundary={entry.near ? "true" : undefined}
            >
              {entry.text}
            </span>
          </Fragment>
        ))
      )}
    </p>
  );
}

/**
 * `← Back to sessions`. With a `sessionId` (the populated view, valid id only) it passes
 * `{ fromSession: id }` in router location state (11 D-296) so the list can mark where the
 * operator came from; the refused and 5xx arms pass none.
 */
function BackLink({ sessionId }: { sessionId?: number } = {}) {
  return (
    <Link
      className="btn btn--secondary"
      to="/sessions"
      state={sessionId === undefined ? undefined : { fromSession: sessionId }}
    >
      ← Back to sessions
    </Link>
  );
}

/**
 * A refused NETWORKS read: `06-UI-SPEC.md` § E's 422 and § F's 500, in one place because
 * they differ in exactly one thing — which affordance follows the server's sentence.
 *
 * The server's `{error, operand, tier}` is rendered VERBATIM through `Refusal` ->
 * `ErrorPanel` (D-17) and no message of this view's own replaces it. Neither arm offers a
 * retry: `sort=essidd` sends the same bad parameter again, and a structural failure is
 * refusing every page and every ordering of this session.
 *
 * ---------------------------------------------------------------------------
 * **THE GATE IS THE STATUS, AND THE ALTERNATIVE WAS MEASURED AND REJECTED.**
 *
 * `06-UI-SPEC.md` § F permits gating the paragraph on a stable `tier` integer instead of
 * on the status — a measured discriminator rather than a string match. That integer does
 * not exist: `backend/app.py:236-239`'s `structural_failure_handler` builds its body with
 * `_error_body(exc, cli.EXIT_USAGE)`, and `cli.py:43` puts `EXIT_USAGE` at 2 — the SAME
 * tier the 404 (`app.py:516`) and every `_refused_parameter` 422 carry. So `tier` is 2 on
 * all three surfaces and cannot tell them apart.
 *
 * What is left is the status, and it is enough. Gating on the message text was never an
 * option: it would be a second, untested copy of the backend's exception taxonomy living
 * in a component, and it would fall silently to a reworded message. The paragraph is true
 * of ANY structural failure of this endpoint anyway, so there is nothing to narrow.
 * ---------------------------------------------------------------------------
 */
function NetworksRefused({
  error,
  onReset,
}: {
  error: unknown;
  onReset: () => void;
}) {
  const status = error instanceof ApiError ? error.status : null;
  // `>= 500` rather than `=== 500`: a 502 or a 503 from something in front of this API is
  // equally not the operator's parameter to fix, and `Reset table settings` would be the
  // wrong button to hand them.
  const wholeTableRefused = status !== null && status >= 500;

  return (
    <div className="network-table__refused" data-testid="network-refused">
      <Refusal error={error} />

      {wholeTableRefused ? (
        <>
          <p className="network-table__blast" data-testid="blast-radius">
            {BLAST_RADIUS}
          </p>
          <BackLink />
        </>
      ) : (
        // § E's one button that CAN change the outcome: back to the URL-contract
        // defaults, which is a request the server has never refused.
        <Button variant="secondary" onClick={onReset}>
          Reset table settings
        </Button>
      )}
    </div>
  );
}

/** The table-level click-burst marker; see `clickBurst` in `NetworkTable`. */
type ClickBurst = { current: string | null };

/**
 * The table body, as an ordered state machine.
 *
 * The pending arm returns BEFORE `isFetching` is read, which is `SessionList.tsx`'s
 * idiom and the reason it exists: `isPending` means "no data yet" and `isFetching` is
 * also true of a refetch over rows already on screen. Collapsing them would blank the
 * table on every page click, at the exact moment the operator is reading it.
 */
function NetworkRows({
  table,
  isPending,
  isFetching,
  open,
  isPlaceholderRows,
  onToggle,
  clickBurst,
  visibleKey,
  sessionId,
  probeDisclosure,
}: {
  table: ReturnType<typeof useReactTable<NetworkRow>>;
  isPending: boolean;
  isFetching: boolean;
  /** The BSSIDs open under the CURRENT networks key (D-112). */
  open: ReadonlySet<string>;
  /** The rows on screen are a superseded page's placeholders (D-310): toggles are inert. */
  isPlaceholderRows: boolean;
  onToggle: (bssid: string) => boolean;
  /** The table's click-burst marker (WR-01, iteration 3): a stable ref object. */
  clickBurst: ClickBurst;
  /** The visible column ids, joined: a primitive that changes exactly when they do. */
  visibleKey: string;
  sessionId: number;
  probeDisclosure: Disclosure;
}) {
  // (1) First load. The skeleton is drawn beside the table, not inside it.
  if (isPending) return null;

  // The detail cell spans every VISIBLE column, so a hide/show follows it (D-112).
  const colSpan = table.getVisibleLeafColumns().length;

  // (2) Populated — and the refetch, which is the same rows at reduced opacity. The
  //     `aria-busy` + `--stale` class + `data-testid` triple is SessionList's, not a
  //     second spelling of it.
  return (
    <tbody
      className={`network-table__body${
        isFetching ? " network-table__body--stale" : ""
      }${isPlaceholderRows ? " network-table__body--superseded" : ""}`}
      data-testid="network-rows"
      aria-busy={isFetching}
    >
      {table.getRowModel().rows.map((row) => {
        const isOpen = open.has(row.original.bssid);
        return (
          // Keyed by BSSID, not `row.id` (the row's INDEX on the page; WR-02,
          // iteration 2): an index key carries a row instance across a page swap onto
          // a different AP. The double-click marker is no longer per row but per table
          // (`clickBurst`, WR-01 iteration 3). `row.id` still names the `expand-N` /
          // `detail-N` test ids and the region id.
          <Fragment key={row.original.bssid}>
            <DataRow
              row={row}
              isOpen={isOpen}
              isPlaceholderRows={isPlaceholderRows}
              onToggle={onToggle}
              clickBurst={clickBurst}
              visibleKey={visibleKey}
            />
            {/* Conditionally RENDERED, never CSS-hidden: a closed row has no detail in
                the DOM and has issued no detail request (D-113). */}
            {isOpen ? (
              <DetailRow
                rowId={row.id}
                bssid={row.original.bssid}
                sessionId={sessionId}
                probeDisclosure={probeDisclosure}
                colSpan={colSpan}
              />
            ) : null}
          </Fragment>
        );
      })}
    </tbody>
  );
}

/**
 * One data row, memoized so a toggle re-renders only the row whose `isOpen` changed
 * (TBL-06's lag contract, T-07-29). Every prop is a stable reference or a primitive:
 * `row` is stable while the page's `data` is, `onToggle` is a `useCallback`, and
 * `isOpen` is a boolean. Passing the table, the probe disclosure, an inline callback or
 * the visible-id ARRAY would re-render every row on every toggle (RESEARCH Pitfall 8).
 *
 * **`visibleKey` is read by nothing in this body, and it is NOT dead.** The cells come
 * from `row.getVisibleCells()`, which reads the table's column visibility at call time;
 * without a prop that changes when visibility does, `memo` would keep the old cells on
 * screen after a column is hidden. Do not remove it.
 */
const DataRow = memo(function DataRow({
  row,
  isOpen,
  isPlaceholderRows,
  onToggle,
  clickBurst,
  visibleKey: _visibleKey,
}: {
  row: Row<NetworkRow>;
  isOpen: boolean;
  isPlaceholderRows: boolean;
  onToggle: (bssid: string) => boolean;
  clickBurst: ClickBurst;
  visibleKey: string;
}) {
  const bssid = row.original.bssid;

  /*
   * A click anywhere on the row toggles it (D-110), behind three guards. The row stays a
   * plain <tr> — no tabindex, role or key handler (guard 3): the keyboard path is the
   * button, and a focusable row would be a second, unlabelled tab stop.
   */
  function onRowClick(event: MouseEvent<HTMLTableRowElement>) {
    // Guard 1: the button already toggled; letting the click bubble here would undo it.
    // It still ends the click burst: a row opened by a click and closed here must not
    // be re-opened by a later lone second click (WR-01, iteration 3).
    if ((event.target as Element).closest(".network-table__expand")) {
      clickBurst.current = null;
      return;
    }
    // Guard 4 (review finding WR-03): a double- or triple-click is how a word or a MAC
    // is selected for copying. Its FIRST click arrives with no selection yet and passes
    // guard 2, so it has toggled the row; the second click undoes that toggle, and any
    // later click in the same burst does nothing. `detail` is the browser's click count
    // (0 for a synthetic click, which is treated as a single click).
    if (event.detail > 1) {
      if (event.detail === 2 && clickBurst.current === bssid) onToggle(bssid);
      clickBurst.current = null;
      return;
    }
    clickBurst.current = null;
    // Guard 2: a click that ends a text selection inside this row is someone copying a
    // BSSID or an SSID, not asking to expand. The RANGE's intersection test, not the
    // selection's containment test: a selection lying INSIDE the row is neither
    // contained nor partially contained by the DOM spec, so the containment test reads
    // false for exactly this case (measured in jsdom, RESEARCH Pattern 3).
    const selection = window.getSelection();
    if (
      selection !== null &&
      !selection.isCollapsed &&
      selection.rangeCount > 0 &&
      selection.getRangeAt(0).intersectsNode(event.currentTarget)
    ) {
      return;
    }
    clickBurst.current = onToggle(bssid) ? bssid : null;
  }

  return (
    // `data-bssid` ONLY. No row is spread into an attribute (T-06-46); `data-open` is a
    // boolean presence flag for the stylesheet, not wire text.
    <tr
      className="network-table__row"
      data-bssid={bssid}
      data-open={isOpen || undefined}
      onClick={onRowClick}
    >
      {row.getVisibleCells().map((cell) => {
        const meta = cell.column.columnDef.meta;
        const align = meta?.align ?? "left";
        const className = `network-table__td network-table__td--${align}${columnClass("network-table__td", cell.column.id)}`;
        const content = flexRender(cell.column.columnDef.cell, cell.getContext());
        // `meta.rowHeader` holds for exactly one column, and the ELEMENT is
        // emitted here because a `ColumnDef` renders a cell's contents and not the
        // cell. Weight 400 (see the stylesheet) so it reads as content.
        return meta?.rowHeader === true ? (
          <th key={cell.id} scope="row" className={`${className} network-table__rowhead`}>
            {/* The flex layout lives on this wrapper: a flex <th> leaves table-cell
                layout. The disclosure button is emitted HERE rather than from
                `columns.tsx`, so the column definitions stay pure and module-scoped.
                Its ids come from `row.id` only, never wire text (T-06-29, T-07-27). */}
            <div className="network-table__rowhead-inner">
              <button
                type="button"
                className="network-table__expand"
                aria-expanded={isOpen}
                aria-controls={`network-detail-${row.id}`}
                // D-310 / R-11-15: on a superseded page the button stays FOCUSABLE and
                // announces itself unavailable; `toggle` is what makes the click inert.
                // Never the `disabled` attribute, which would drop it from the tab order
                // and strand focus mid-table while a page lands.
                aria-disabled={isPlaceholderRows || undefined}
                data-testid={`expand-${row.id}`}
                onClick={() => onToggle(bssid)}
              >
                <span aria-hidden="true" className="network-table__chevron">
                  ›
                </span>
                <span className="visually-hidden">{`Details for ${bssid}`}</span>
              </button>
              {content}
            </div>
          </th>
        ) : (
          <td key={cell.id} className={className}>
            {content}
          </td>
        );
      })}
    </tr>
  );
});

/**
 * The expanded row's detail, a sibling `<tr>` rendered only while open (D-113). Mounting
 * `NetworkDetail` is what issues the one `GET /networks/{bssid}`; nothing here touches
 * the networks page. No click handler: a click inside the detail does nothing (D-110).
 */
function DetailRow({
  rowId,
  bssid,
  sessionId,
  probeDisclosure,
  colSpan,
}: {
  rowId: string;
  bssid: string;
  sessionId: number;
  probeDisclosure: Disclosure;
  colSpan: number;
}) {
  return (
    <tr className="network-table__detail-row" data-testid={`detail-${rowId}`}>
      <td colSpan={colSpan} className="network-table__detail-cell">
        <NetworkDetail
          bssid={bssid}
          sessionId={sessionId}
          disclosure={probeDisclosure}
          regionId={`network-detail-${rowId}`}
        />
      </td>
    </tr>
  );
}
