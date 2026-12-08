/**
 * `SummaryRow` -- SESS-01's DB-wide metric row (UI-SPEC section 2; D-06, D-07, D-08).
 *
 * This is the FOCAL POINT of the populated session list (UI-SPEC section "Focal
 * Point"): the only four values on the page at Display size, in a surface panel above
 * the fold. The session cards below it are deliberately a list of equals and compete
 * for nothing. If a later change gives a card an accent or an elevation, the page has
 * two focal points and this contract is broken.
 */

import type { Summary } from "../api/types.ts";
import { count, percent } from "../format/count.ts";
import { denominatorText } from "../format/collector.ts";
import "./SummaryRow.css";

/**
 * The coverage cell's title states its base (D-575, UI-SPEC section 11). Native counts
 * in the numerator (operator decision 2026-10-16), so the denominator must say whether
 * it is airodump sightings, Kismet logged packets, or both. The single-family forms
 * come from `format/collector.ts` so the card and the headline cannot drift.
 */
const BASE_BOTH_SUFFIX = "sightings and logged packets";

function coverageBase(summary: Summary): string | undefined {
  const kinds = summary.collector_kinds;
  const n = summary.sightings;
  if (kinds.includes("airodump") && kinds.includes("kismet")) {
    return `of ${count(n)} ${BASE_BOTH_SUFFIX}`;
  }
  if (kinds.includes("kismet")) return denominatorText("kismet", n);
  if (kinds.includes("airodump")) return denominatorText("airodump", n);
  return undefined;
}

/**
 * The four labels, exactly as D-06 fixes them.
 *
 * **`Unique APs` and `Unique clients` MUST NOT be shortened to `APs` / `Clients`.**
 * The engine deduplicates access points and clients ACROSS sessions, so these DB-wide
 * figures are distinct-entity counts and are NOT the sum of the per-card `APs` and
 * `Clients` figures in the stat strips below. An operator who adds up the cards and
 * gets a larger number than this row shows has not found a bug; the word `Unique` is
 * the only thing in the UI that tells them so. Dropping it makes the same number a
 * different and false claim, and the shortened form is additionally indistinguishable
 * from the card stat-strip label one scroll further down.
 */
const LABELS = {
  sessions: "Sessions",
  aps: "Unique APs",
  clients: "Unique clients",
  gps_coverage: "GPS coverage",
} as const;

export interface SummaryRowProps {
  summary: Summary;
}

export function SummaryRow({ summary }: SummaryRowProps) {
  /**
   * D-07: GPS coverage is a COMBINED figure -- track-positioned, interpolated and
   * native (Kismet's own fix; native counts in the numerator, operator decision
   * 2026-10-16, and the title states the base) -- and the sub-line discloses the split. The interpolated share is never folded
   * silently into the headline: an estimate presented as a measurement is the one
   * thing this project's core value forbids, and `87.2% coverage` with a quarter of it
   * interpolated is exactly that if nothing says so.
   *
   * D-08: on an empty database the split is not rendered at all. `0.0% track · 0.0%
   * interpolated` is arithmetically defensible and is still a statement about
   * positioning quality that no sighting supports -- there is nothing to have
   * positioned. `no sightings yet` is the honest sub-line, and it is chosen on
   * `sightings === 0` rather than on `sessions === 0`, because a database can hold an
   * ingested session that produced no sightings at all.
   */
  const empty = summary.sightings === 0;

  return (
    <section className="summary-row" data-testid="summary-row" aria-label="Database totals">
      <Cell
        id="sessions"
        label={LABELS.sessions}
        value={count(summary.sessions)}
      />
      <Cell id="aps" label={LABELS.aps} value={count(summary.aps)} />
      <Cell id="clients" label={LABELS.clients} value={count(summary.clients)} />
      <Cell
        id="gps_coverage"
        label={LABELS.gps_coverage}
        value={percent(summary.gps_coverage)}
        valueTitle={empty ? undefined : coverageBase(summary)}
        /*
         * D-08's zeros are DERIVED zeros -- genuine `count(*)`s over an empty set --
         * which is why rendering them is honest and the row is NOT hidden. They are
         * not D-55's invented zeros, the kind that stand in for something nobody
         * measured. `backend/schemas.py::Summary` carries no nullable field for
         * exactly this reason, and `UnknownValue` therefore appears nowhere in this
         * component.
         */
        sub={
          empty
            ? "no sightings yet"
            : `${percent(summary.pct_track)} track · ${percent(summary.pct_interp)} interpolated · ${percent(summary.pct_native)} native`
        }
        /*
         * D-313 / R-11-3, amended FE-WR-03: the headline cannot speak for an
         * airodump session with no GPS track; a Kismet session with no route is
         * placed natively and is not counted. The row says how many there are --
         * only when there are any, and never on an empty database, whose
         * `no sightings yet` already says everything.
         */
        sub2={
          !empty && summary.sessions_without_track > 0
            ? tracklessLine(summary.sessions_without_track, summary.sessions)
            : undefined
        }
      />
    </section>
  );
}

/**
 * The trackless sub-line's three forms (UI-SPEC section 8, Copywriting Contract).
 * Three forms rather than `plural`'s two, because the verb and the noun move
 * independently: `1 of 3 sessions has`, `1 of 1 session has`, `2 of 3 sessions have`.
 */
function tracklessLine(k: number, n: number): string {
  if (k === 1 && n === 1) return "1 of 1 session has no track, so none of its sightings are located";
  if (k === 1) return `1 of ${count(n)} sessions has no track, so none of its sightings are located`;
  return `${count(k)} of ${count(n)} sessions have no track, so none of their sightings are located`;
}

function Cell({
  id,
  label,
  value,
  valueTitle,
  sub,
  sub2,
}: {
  id: string;
  label: string;
  value: string;
  /** Tooltip on the value; the coverage cell uses it to state its base. */
  valueTitle?: string;
  sub?: string;
  /** A second sub-line beneath `sub`; only the GPS coverage cell passes one. */
  sub2?: string;
}) {
  return (
    <div className="metric">
      <div className="metric__label">{label}</div>
      <div className="metric__value" data-testid={`metric-${id}`} title={valueTitle}>
        {value}
      </div>
      {sub !== undefined && (
        <div className="metric__sub" data-testid={`metric-${id}-sub`}>
          {sub}
        </div>
      )}
      {sub2 !== undefined && (
        <div className="metric__sub" data-testid={`metric-${id}-trackless`}>
          {sub2}
        </div>
      )}
    </div>
  );
}
