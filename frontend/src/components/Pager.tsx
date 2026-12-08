/**
 * `Pager` -- the rows-per-page selector, the position readout, and the two boundary
 * buttons (`06-UI-SPEC.md` § 10; D-80, D-81; TBL-01).
 *
 * **Not infinite scroll, and that is D-80 rather than a preference.** An operator
 * reviewing a drive needs to know where they are in thousands of rows and be able to RETURN to
 * it -- to say "the row I want was near the bottom of page 12" and go back there. A
 * scroll position is not a location: it is not in the URL (D-82), it is not quotable, and
 * it does not survive a reload. Anyone tempted to "improve" this into an infinite list is
 * removing the only way this view lets an operator hold a place in a result thousands of rows long.
 *
 * ---------------------------------------------------------------------------
 * **THE READOUT SHOWS TWO FIGURES WHENEVER A FILTER IS ACTIVE (D-81), AND THAT IS THE
 * WHOLE POINT OF THIS COMPONENT.**
 *
 *     no filter active  ->  1-50 of {total}
 *     any filter active ->  1-50 of {total} matching{SESSION_CLAUSE-and-the-session-figure}
 *
 * The second form is spelled out by {@link readoutSegments} below, whose prose fragments
 * are declared as named constants; the form is not written out a second time in this
 * docstring because the criterion proving the clause is present is a grep for it, and
 * text documenting a rule must not trip the check enforcing it (the idiom `tokens.css`
 * and `Button.css` already use).
 *
 * `NetworkPage.total` is the count of rows THE FILTERS MATCH. `backend/schemas.py`'s own
 * schema docstring names the exact failure of conflating it with the session's
 * population -- *"how a table reports 50 networks for a session holding thousands"*. Showing
 * the filtered count alone would let a narrowed view silently assert the session is
 * smaller than it is, which is D-56's separation of measurement from selection reached
 * through the table instead of through a coordinate.
 *
 * **Where the session figure comes from: `SessionCard.aps`, already on screen in the view
 * header, passed in as {@link PagerProps.sessionTotal}. This component issues no request
 * of its own.** The UI-SPEC's contingency -- a second unfiltered `limit=1` networks query
 * purely to obtain a denominator from the same statement as the numerator -- is
 * deliberately NOT built, because the equality it hedged against was measured and is
 * STRUCTURAL:
 *
 *   - `queries.session_card` counts `count(*) FROM ap_session WHERE session_id = ?`;
 *     `queries.networks_page` counts `ap_session a JOIN ap p ON p.bssid = a.bssid`.
 *   - `ap_session.bssid` is `TEXT NOT NULL REFERENCES ap(bssid)` and
 *     `engine/schema.sql:2` executes `PRAGMA foreign_keys = ON` on the very connection
 *     every insert runs through -- proven in `06-RESEARCH.md` Measurement 1 by an orphan
 *     `INSERT` being refused with `FOREIGN KEY constraint failed`.
 *   - Pinned in pytest over a real ref-drive ingest by plan 06-04:
 *     `test_the_card_aps_and_the_unfiltered_session_total_are_one_population` asserts
 *     `total > 0` FIRST (an equality between two zeros proves nothing), then both figures
 *     against the pinned literal, then the equality, then the directional bound.
 *
 * **The bound worth knowing:** an INNER JOIN can only ever DROP rows, so
 * `unfiltered total <= card.aps` always. If a future writer ever bypassed the FK pragma
 * and let a parentless `ap_session` row exist, this readout would UNDER-report the
 * session's population, never over-report it -- and
 * `tests/test_api_networks.py`'s session-total test is what would redden, on the day the
 * premise broke rather than on the day someone noticed the numbers.
 * ---------------------------------------------------------------------------
 *
 * **Nothing here is clamped.** No ceiling is re-declared: `MAX_PAGE_SIZE = 200` lives
 * once, in `backend/queries.py`, enforced at the route and again inside `networks_page`.
 * The three options below are UI COPY, not a bound (T-06-43) -- a second ceiling in the
 * client is how a bound drifts without anything failing, and it would hide the 422 that
 * D-93 arm 2 exists to render. `page` is not clamped against `total` either: page 76 of a
 * 75-page result is reachable by hand-editing the URL, and 06-14 RENDERS that state
 * (R-2's fourth zero surface) rather than this component preventing it.
 *
 * Every integer rendered here goes through `format/count.ts`'s `count`, never the
 * locale-dependent built-in it exists to replace: under a `de-DE` default locale that
 * built-in renders `28990` as `28.990`, a period where the contract requires a comma,
 * which a reader can take for a decimal point. A figure whose meaning shifts by a factor
 * of a thousand with the viewer's locale is the same class of error as a timestamp that
 * shifts with the viewer's clock.
 */

import { count } from "../format/count.ts";
import { placeholderClauseText, PLACEHOLDER_CLAUSE_SEPARATOR } from "../format/placeholder.ts";
import { offsetFor } from "../format/tableState.ts";
import { Button } from "./Button.tsx";
import "./Pager.css";

/**
 * The three rows-per-page options, as UI COPY.
 *
 * `200` is `backend/queries.py:221 MAX_PAGE_SIZE` and `50` is its `DEFAULT_PAGE_SIZE` --
 * but neither figure is re-declared as a frontend bound. `50` is expressed by
 * `buildNetworksQuery` sending NO `limit` at all (plan 06-06), so the page size the
 * server applies by default has exactly one declaration, and it is the server's.
 */
const PAGE_SIZE_OPTIONS = [50, 100, 200] as const;

/** The prose between the two D-81 figures. */
const MATCHING_CLAUSE = " matching · ";

/** D-81's trailing clause; the filtered form's own docstring above points here. */
const SESSION_CLAUSE = " in session";

/** The prose joining the row range to its denominator. */
const OF_CLAUSE = " of ";

/**
 * One run of readout text, and whether it is a FIGURE or prose.
 *
 * Split this way because the two are set differently and the reason is in
 * `IntegrityBadge.css`'s precedent: a figure the operator compares -- page against page,
 * here -- is set in `--font-mono` with `tabular-nums` so digits occupy equal width and a
 * number does not shuffle sideways as the page changes. The words around it are prose and
 * stay in `--font-sans` at `--color-ink-muted`.
 */
export interface ReadoutSegment {
  text: string;
  /** `true` for a figure: mono, tabular. `false` for prose: sans, muted. */
  mono: boolean;
}

export interface ReadoutFigures {
  /** 1-based page, the URL's own representation (D-82). */
  page: number;
  /** Rows per page, as asked. Not necessarily a value the selector offers. */
  size: number;
  /** `rows.length` on the page actually returned -- NOT `size`, and not assumed equal. */
  rowsOnPage: number;
  /** `NetworkPage.total`: the count of rows THE FILTERS MATCH. */
  total: number;
  /** `SessionCard.aps`: the session's whole AP population. */
  sessionTotal: number;
  /**
   * `filterClause(state)` -- the sentence the FilterBar's disclosure line renders, or
   * `null` when nothing is filtered.
   *
   * The two-figure form appears exactly when that line does, because both read the one
   * builder (`format/tableState.ts::filterClause`, Pattern 3: one builder, three
   * consumers). A separate `filtered: boolean` prop would be a second answer to "is this
   * view narrowed?" and the two could disagree -- a readout claiming the session holds
   * the filtered count while the line above it says it is filtered, or the reverse.
   */
  activeFilters: string | null;
  /**
   * The trailing clause of the filtered readout (10.1-UI-SPEC A-10.1-3). Defaults to
   * `SESSION_CLAUSE` (" in session"), so the network table is unchanged; the query view
   * passes " in all sessions".
   */
  scopeClause?: string;
  /**
   * Null-BSSID pseudo-APs the session excluded (D-349, R-13-5). Optional, default 0; only
   * the network table passes it. At 0 the readout is byte-identical to before.
   */
  placeholderExcluded?: number;
  /**
   * Hide the Rows per page select (10.2-05, R-10.2-2): the report's client pages are a
   * fixed 50 rows. Nothing else changes.
   */
  hideSize?: boolean;
}

/**
 * The row range, or a bare `0` when the page returned nothing (F-UAT-1).
 *
 * `offset + 1` .. `offset + rowsOnPage` degenerates to `1–0` at zero rows: a range whose
 * first number names a row that was not returned, reading `1–0 of 0` over a session that
 * holds nothing. **This was measured in a browser, and `06-REVIEW.md` had recorded the same
 * degenerate range as UNREACHABLE from the network table — correctly about the VISIBLE
 * strip, which `NetworkTable.tsx` hides at `rowsOnPage === 0`, and wrongly about the route
 * as a whole.** The clip-hidden `role="status"` live region reads `readoutText`, is mounted
 * from the first render, and is not gated on the row count — so the one consumer left at
 * zero rows is the announcement, which is the consumer a sighted reviewer cannot see.
 *
 * Fixed in the ONE range builder rather than at a call site: `0` is correct for every
 * caller, and `0 of {total}` is the honest reading of a page past the end too.
 *
 * AMENDED BY PHASE 11 (D-312, R-11-9, A-11-3): F-UAT-1 settled the range at `0 of 0` for an
 * empty session, which is honest but reads as a ratio over nothing. An UNFILTERED empty
 * session (`total === 0 && sessionTotal === 0 && activeFilters === null`) now announces
 * `0 networks` instead -- an early arm in {@link readoutSegments}, not a change here. The
 * filtered-empty form (`0 of 0 matching · N in session`) and a page past the end
 * (`0 of {total}`) still go through this builder unchanged. Neither the query results nor
 * the report run view can reach that arm: both always pass a non-null `activeFilters`
 * except the report's capped form, and both mount the pager only over a non-empty page.
 */
function rangeText(figures: ReadoutFigures, offset: number): string {
  if (figures.rowsOnPage === 0) return count(0);
  return `${count(offset + 1)}–${count(offset + figures.rowsOnPage)}`;
}

/**
 * The readout, as segments. Exported so the clip-hidden `role="status"` live region the
 * UI-SPEC's Announcements section requires can carry the SAME words as the visible line
 * without either being written twice.
 */
export function readoutSegments(figures: ReadoutFigures): ReadoutSegment[] {
  const body = readoutBody(figures);
  const n = figures.placeholderExcluded ?? 0;
  if (n <= 0) return body;
  // D-349: ONE tail for every arm (including the D-312 empty arm).
  return [
    ...body,
    { text: PLACEHOLDER_CLAUSE_SEPARATOR, mono: false },
    { text: count(n), mono: true },
    { text: placeholderClauseText(n), mono: false },
  ];
}

function readoutBody(figures: ReadoutFigures): ReadoutSegment[] {
  // D-312 / A-11-3: an unfiltered empty session announces itself plainly. See `rangeText`.
  if (figures.total === 0 && figures.sessionTotal === 0 && figures.activeFilters === null) {
    return [
      { text: count(0), mono: true },
      { text: " networks", mono: false },
    ];
  }
  const offset = offsetFor(figures);
  const segments: ReadoutSegment[] = [
    // `offset + 1` .. `offset + rowsOnPage`, from the ONE page->offset conversion
    // (`offsetFor`). Pitfall 6: `pageIndex` (0-based) / URL `page` (1-based) / API
    // `offset` (rows) are three representations of which page, and a second conversion
    // here is how the readout starts disagreeing with the request that produced it.
    { text: rangeText(figures, offset), mono: true },
    { text: OF_CLAUSE, mono: false },
    { text: count(figures.total), mono: true },
  ];
  if (figures.activeFilters === null) return segments;
  return [
    ...segments,
    { text: MATCHING_CLAUSE, mono: false },
    { text: count(figures.sessionTotal), mono: true },
    { text: figures.scopeClause ?? SESSION_CLAUSE, mono: false },
  ];
}

/** The readout as one plain string, for the live region and for `aria-label`s. */
export function readoutText(figures: ReadoutFigures): string {
  return readoutSegments(figures)
    .map((segment) => segment.text)
    .join("");
}

export interface PagerProps extends ReadoutFigures {
  /**
   * The page the operator has ASKED for -- `state.page`, the URL's own value -- which is
   * not always the page `figures.page` describes.
   *
   * **The readout and the buttons are different roles and read different sources (WR-03),
   * and conflating them swallowed a click.** `figures.page` is `landedPage(landed)`, the
   * page the SERVER answered, and that is right for the readout: § B's rule is that the
   * readout must not move until the rows do. But an ACTION is about where the operator has
   * asked to go. Stepping from the landed page meant that on page 1, two Next clicks
   * inside the request window both emitted 2 -- `keepPreviousData` holds the outgoing rows,
   * so `figures.page` was still 1 for the second click. The operator clicked twice and
   * advanced one page, and `setSearchParams` pushed a DUPLICATE history entry, so the
   * first press of Back appeared to do nothing. Prev had the mirror-image bug.
   *
   * A settled view has `requestedPage === page`. Required rather than defaulted, following
   * this module's signature-as-enforcement rule: a caller that forgets it is a compile
   * error, not a silent reversion to the defect.
   */
  requestedPage: number;
  /** A new rows-per-page value. The parent writes it to the URL (D-82). */
  onSizeChange: (size: number) => void;
  /** A new 1-based page. The parent writes it to the URL. */
  onPageChange: (page: number) => void;
  /**
   * Omit the readout paragraph (Phase 19): the comparison table states its own readout
   * above the table, in its own words, and a second one here would disagree with it.
   */
  hideReadout?: boolean;
}

export function Pager({
  onSizeChange,
  onPageChange,
  requestedPage,
  hideSize = false,
  hideReadout = false,
  ...figures
}: PagerProps) {
  const { page, size, rowsOnPage, total } = figures;
  const offset = offsetFor(figures);

  // The first genuinely disabled buttons in this application. `Button.css`'s `:disabled`
  // rule was written in Phase 5 for exactly this moment -- its comment reserves itself
  // for it by name -- so these read as disabled rather than merely unresponsive.
  //
  // These stay on the LANDED figures deliberately, and it is not an oversight left over
  // from WR-03: they are claims about the result that EXISTS, not about where the operator
  // is heading. Landed on the last page, Next is disabled even if a further page has been
  // requested, because no such result exists to step into.
  const atFirstPage = page <= 1;
  const atLastPage = offset + rowsOnPage >= total;

  // A `size` the selector does not offer is NOT corrected -- see the docstring. It is
  // shown as an extra option so the control states what the URL actually says: a select
  // whose value matches no option displays its FIRST option, which would have this
  // control calmly reporting 50 for a `?size=500` that the server refused.
  const offered: number[] = (PAGE_SIZE_OPTIONS as readonly number[]).includes(size)
    ? [...PAGE_SIZE_OPTIONS]
    : [...PAGE_SIZE_OPTIONS, size];

  return (
    <div className="pager" data-testid="pager">
      {hideSize ? null : (
        <div className="pager__field">
          <label className="pager__label" htmlFor="pager-size">
            Rows per page
          </label>
          <select
            id="pager-size"
            className="pager__select"
            data-testid="pager-size"
            value={size}
            onChange={(event) => onSizeChange(Number(event.target.value))}
          >
            {offered.map((option) => (
              <option key={option} value={option}>
                {count(option)}
              </option>
            ))}
          </select>
        </div>
      )}

      {/* Scoped by `data-testid` so every assertion about this text addresses THIS node.
          A table page is dense with figures and a container-wide text assertion would
          pass on a number that came from somewhere else entirely. */}
      {hideReadout ? null : (
        <p className="pager__readout" data-testid="pager-readout">
          {readoutSegments(figures).map((segment, index) => (
            <span
              key={index}
              className={segment.mono ? "pager__figure" : "pager__prose"}
            >
              {segment.text}
            </span>
          ))}
        </p>
      )}

      <div className="pager__buttons">
        <Button
          variant="secondary"
          data-testid="pager-prev"
          disabled={atFirstPage}
          // WR-03: the REQUESTED page, not the landed one. See `requestedPage`.
          onClick={() => onPageChange(requestedPage - 1)}
        >
          ← Previous
        </Button>
        <Button
          variant="secondary"
          data-testid="pager-next"
          disabled={atLastPage}
          // WR-03: the REQUESTED page, not the landed one. See `requestedPage`.
          onClick={() => onPageChange(requestedPage + 1)}
        >
          Next →
        </Button>
      </div>
    </div>
  );
}
