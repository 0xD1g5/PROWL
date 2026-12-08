/**
 * MapLegend (08-UI-SPEC § Legend; D-209, D-216, D-218, D-219, D-223, D-211).
 *
 * The legend is real text and the accessible statement of every count on the map. The
 * three unplaced figures are props read from the payload's top-level members, never
 * computed from features (D-80), and all three always render, 0 included (D-223).
 * Swatches use the map's own classes so they cannot drift from its paint. No class or id
 * is built from wire data.
 *
 * D-234 the lens section names every category of the active lens with a count of drawn
 * markers; the counts sum to the markers drawn. Lens row keys come from closed vocabularies.
 * Vendor names are React text, never attributes. Lens swatches carry the same
 * `data-lens-{lens}` attribute as a map path, so they paint from RouteMap.css and cannot
 * drift; the tier swatches carry none and take the neutral fallback (R-09-19).
 *
 * D-235 the positions line, tier rows and lens rows count drawn markers; group 2 is
 * whole-session (top-level members, never filtered) and is labelled so when hide-self is on.
 *
 * D-251 the lens group ends with the active lens's cluster rule and the dashed-outline row,
 * only when the drawn model holds two or more networks. The swatch paints from RouteMap.css.
 */

import type { KeyboardEvent, ReactNode } from "react";

import type { CompareOmitted, CompareStatus } from "../api/types.ts";
import { count } from "../format/count.ts";
import {
  BADGE_NOTE,
  CLUSTER_CHANGES_NOTE,
  DRIVES,
  HIDDEN,
  MAP_COUNTS_NOTE,
  NOT_DRAWN,
  NO_BADGE,
  NO_GPS_TRACK,
  STATUS_ON_MAP,
  STATUS_ORDER,
  notDrawnLine,
  placedElsewhereLine,
  statusWord,
  type DriveRef,
} from "../format/compare.ts";
import {
  CROSSCHECK_OUTLIER_M,
  OUTLIER_SECTION_LABEL,
  OUTLIER_UNKNOWN_NOTE,
  outlierLabel,
  outlierNote,
} from "../format/crossCheck.ts";
import { CaptureText } from "./CaptureText.tsx";
import { StatusGlyph } from "./StatusGlyph.tsx";

import type { MapModel, MapOutliers } from "../map/features.ts";
import {
  lensCounts,
  lensOrder,
  rankedVendors,
  type Lens,
  type LensKey,
  type VendorRanking,
} from "../map/lens.ts";
import { securityGlyph } from "./SecurityChip.tsx";
import { DOT_R, RING_R } from "../map/markerStyle.ts";
import {
  CLUSTER_TIER_ROW,
  KISMET_NO_ROUTE_NOTE,
  LEGEND_TOGGLE,
  PRIVACY_LINE,
  SIGNAL_NOTE,
  STACK_NOTE,
  WHOLE_SESSION_LABEL,
  hiddenSelfLine,
  clusterNote,
  lensRow,
  lensSectionLabel,
  vendorNote,
  legendRow,
  positionsLine,
  trackRow,
  type LegendRowKind,
  type MapFamily,
} from "../format/map.ts";
import "./MapLegend.css";

/** The interpolated swatch's radius circle: 11 of the 12px half-width of the 24px swatch (UI-SPEC § Legend swatches). */
const SWATCH_RADIUS_R = 11;

/**
 * Read once at mount by the caller, never on resize (D-218). Expanded only when the screen is
 * both wide and tall enough, so a landscape phone starts collapsed and keeps its map (D-299, A-11-11).
 */
export function initialLegendExpanded(): boolean {
  return typeof window.matchMedia === "function"
    ? window.matchMedia("(min-width: 640px) and (min-height: 480px)").matches
    : true;
}

function Swatch({ children }: { children?: ReactNode }) {
  return (
    <svg className="map-legend__swatch" aria-hidden="true" viewBox="0 0 24 24">
      {children}
    </svg>
  );
}

function Row({
  kind,
  fig,
  text,
  title,
  glyph,
  swatch,
}: {
  kind: string;
  fig: string;
  text: string;
  title?: string | null;
  glyph?: string | null;
  swatch: ReactNode;
}) {
  return (
    <p className="map-legend__row" data-row={kind} title={title ?? undefined}>
      {swatch}
      <span className="map-legend__fig">{fig}</span>
      {" "}
      <span className="map-legend__text">
        {glyph === null || glyph === undefined ? null : (
          <>
            <span aria-hidden="true">{glyph}</span>{" "}
          </>
        )}
        {text}
      </span>
    </p>
  );
}

function CountRow({
  kind,
  n,
  swatch,
  family = null,
  floorM = null,
}: {
  kind: LegendRowKind;
  n: number;
  swatch: ReactNode;
  family?: MapFamily;
  floorM?: number | null;
}) {
  const copy = legendRow(kind, n, family, floorM);
  return (
    <Row
      kind={kind}
      fig={copy.fig}
      text={copy.text}
      title={copy.title}
      glyph={copy.glyph}
      swatch={swatch}
    />
  );
}

function LensRow({
  lens,
  lensKey,
  n,
  ranking,
}: {
  lens: Lens;
  lensKey: LensKey;
  n: number;
  ranking: VendorRanking;
}) {
  const rank = lens === "vendor" && /^v[0-7]$/.test(lensKey) ? Number(lensKey.slice(1)) : -1;
  const vendorName = rank >= 0 ? rankedVendors(ranking)[rank] : undefined;
  const copy = lensRow(lens, lensKey, n, vendorName);
  const glyph = lens === "security" ? securityGlyph(lensKey) : undefined;
  const swatchAttr = { [`data-lens-${lens}`]: lensKey };
  return (
    <p className="map-legend__row" data-row="lens" data-lens-key={lensKey} title={copy.title ?? undefined}>
      <Swatch>
        <circle
          className="ap-marker ap-marker--measured"
          cx="12"
          cy="12"
          r={DOT_R}
          {...swatchAttr}
        />
      </Swatch>
      <span className="map-legend__fig">{copy.fig}</span>
      {" "}
      <span className="map-legend__text">
        {glyph === undefined ? null : (
          <>
            <span aria-hidden="true">{glyph}</span>{" "}
          </>
        )}
        {copy.text}
      </span>
    </p>
  );
}

/** The comparison legend's inputs (D-465..D-470). Counts are map counts, never headline figures. */
export interface CompareLegendProps {
  legendCounts: Record<CompareStatus, number>;
  hidden: ReadonlySet<CompareStatus>;
  onToggleStatus: (s: CompareStatus) => void;
  drives: DriveRef[];
  tracked: boolean[];
  focus: number | null;
  onFocus: (i: number | null) => void;
  omitted: Record<string, CompareOmitted>;
  placedElsewhere: Record<string, number>;
  /** D-491: the counts shown were computed at the previous radius. */
  recomputing?: boolean;
}

const own = <T,>(rec: Record<string, T>, key: string): T | undefined =>
  Object.prototype.hasOwnProperty.call(rec, key) ? rec[key] : undefined;

/**
 * XCK-04 / D-645: the Track cross-check group on a Kismet single-session map. Never hidden:
 * at zero outliers, n/a and unknown the checkbox stays in the page, aria-disabled (no native
 * disabled attribute, so it keeps focus and its place in the reading order) and activation is
 * ignored. The count and state are served; the browser decides neither.
 */
function CrossCheckSection({
  outliers,
  on,
  onToggle,
}: {
  outliers: MapOutliers;
  on: boolean;
  onToggle: () => void;
}) {
  const state = outliers.state === "value" || outliers.state === "na" ? outliers.state : "unknown";
  const n = state === "value" ? outliers.count : null;
  const disabled = state !== "value" || n === null || n === 0;
  const toggleText = outlierLabel(state, n);
  // The figure is set in mono: split the label at the count, copy stays in crossCheck.ts.
  const parts = state === "value" && n !== null ? /^(.*\()([\d,]+)( .*)$/.exec(toggleText) : null;
  return (
    <div className="map-legend__rows map-legend__group" data-section="cross-check">
      <p className="map-legend__section">{OUTLIER_SECTION_LABEL}</p>
      <label className={`map-legend__status-row map-legend__outlier-row${disabled ? " map-legend__outlier-row--disabled" : ""}`}
        data-row="outlier-lines">
        <input
          type="checkbox"
          checked={on && !disabled}
          aria-disabled={disabled ? "true" : undefined}
          onChange={() => {
            if (!disabled) onToggle();
          }}
        />
        <span className="map-legend__status-swatch">
          <svg className="map-legend__swatch" aria-hidden="true" viewBox="0 0 24 24">
            <line className="map-outlier" x1="2" y1="12" x2="22" y2="12" />
          </svg>
        </span>
        <span className="map-legend__text">
          {parts !== null ? (
            <>
              {parts[1]}
              <span className="map-legend__fig">{parts[2]}</span>
              {parts[3]}
            </>
          ) : (
            toggleText
          )}
        </span>
      </label>
      {state === "value" ? (
        <p className="map-legend__note map-legend__section-note">
          {outlierNote(outliers.outlierM ?? CROSSCHECK_OUTLIER_M)}
        </p>
      ) : null}
      {state === "unknown" ? (
        <p className="map-legend__note map-legend__section-note">{OUTLIER_UNKNOWN_NOTE}</p>
      ) : null}
    </div>
  );
}

function DriveName({ drive }: { drive: DriveRef }) {
  return drive.label === null ? (
    <code>
      <CaptureText text={drive.key} />
    </code>
  ) : (
    <CaptureText text={drive.label} />
  );
}

function StatusSection({ compare }: { compare: CompareLegendProps }) {
  return (
    <div
      className={`map-legend__rows map-legend__group${
        compare.recomputing === true ? " map-legend__group--stale network-table__body--stale" : ""
      }`}
      data-section="status"
      aria-busy={compare.recomputing === true ? true : undefined}
    >
      <p className="map-legend__section">{STATUS_ON_MAP}</p>
      {STATUS_ORDER.map((s) => {
        const n = compare.legendCounts[s] ?? 0;
        const hidden = compare.hidden.has(s);
        return (
          <label key={s} className="map-legend__status-row" data-status-row={s}>
            <input
              type="checkbox"
              checked={!hidden}
              onChange={() => compare.onToggleStatus(s)}
            />
            <span className="map-legend__status-swatch">
              <StatusGlyph status={s} plate />
            </span>
            <span className="map-legend__text">{statusWord(s)}</span>
            <span className="map-legend__fig map-legend__status-count">{count(n)}</span>
            <span className="map-legend__status-suffix">
              {hidden ? HIDDEN : s === "persisting" ? NO_BADGE : ""}
            </span>
          </label>
        );
      })}
      <p className="map-legend__note map-legend__section-note">{BADGE_NOTE}</p>
      <p className="map-legend__note map-legend__section-note">{CLUSTER_CHANGES_NOTE}</p>
      <p className="map-legend__note map-legend__section-note">{MAP_COUNTS_NOTE}</p>
    </div>
  );
}

function DrivesSection({ compare }: { compare: CompareLegendProps }) {
  return (
    <div className="map-legend__rows map-legend__group" data-section="drives">
      <p className="map-legend__section">{DRIVES}</p>
      {compare.drives.map((d) => {
        const ok = compare.tracked[d.index] === true;
        return (
          <button
            key={d.index}
            type="button"
            className="map-legend__drive"
            aria-pressed={compare.focus === d.index}
            aria-disabled={ok ? undefined : "true"}
            onClick={() => {
              if (!ok) return;
              compare.onFocus(compare.focus === d.index ? null : d.index);
            }}
          >
            <svg className="map-legend__drive-sample" aria-hidden="true" viewBox="0 0 40 8" width="40" height="8">
              <line className={`map-track map-track--d${d.index}`} x1="2" y1="4" x2="38" y2="4" />
            </svg>
            <span className="map-legend__drive-letter">{d.letter}</span>
            <span className="map-legend__text">
              <DriveName drive={d} />
            </span>
            {ok ? null : <span className="map-legend__drive-note">{NO_GPS_TRACK}</span>}
          </button>
        );
      })}
    </div>
  );
}

function NotDrawnSection({ compare }: { compare: CompareLegendProps }) {
  return (
    <div className="map-legend__rows map-legend__group" data-section="not-drawn">
      <p className="map-legend__section">{NOT_DRAWN}</p>
      {compare.drives.map((d) => {
        const o = own(compare.omitted, d.key);
        const elsewhere = own(compare.placedElsewhere, d.key) ?? 0;
        return (
          <div key={d.index} className="map-legend__not-drawn" data-drive={d.index}>
            <span className="map-legend__drive-letter">{d.letter}</span>{" "}
            <span className="map-legend__fig">
              {notDrawnLine(o?.unpositioned ?? 0, o?.ambiguous ?? 0, o?.placeholder ?? 0)}
            </span>
            {elsewhere > 0 ? (
              <span className="map-legend__note map-legend__not-drawn-extra">
                {placedElsewhereLine(elsewhere)}
              </span>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}

const EMPTY_SWATCH = <span className="map-legend__swatch map-legend__swatch--blank" aria-hidden="true" />;

export function MapLegend({
  model,
  tilesRequested,
  expanded,
  onToggle,
  lens,
  ranking,
  hiddenSelf,
  compare,
  collectorKind,
  noRoute = false,
  outliers,
  outlierLinesOn = false,
  onToggleOutliers,
}: {
  model: MapModel;
  tilesRequested: boolean;
  expanded: boolean;
  onToggle: () => void;
  lens: Lens;
  ranking: VendorRanking;
  hiddenSelf: number | null;
  compare?: CompareLegendProps;
  /**
   * D-570 / D-598: the map's collector family (the session's served collector_kind, or the
   * comparison's: "mixed" when its drives differ). Picks the native row and the unplaced
   * row's wording; it is a closed vocabulary, never wire text in the DOM.
   */
  collectorKind: MapFamily;
  /**
   * Pitfall 4: the session ingested no GPS route (zero fixes). On a Kismet map the legend
   * then says why no track line is drawn. Single-session maps only.
   */
  noRoute?: boolean;
  /** XCK-04: the served cross-check members; optional so the compare call site is unchanged. */
  outliers?: MapOutliers;
  outlierLinesOn?: boolean;
  onToggleOutliers?: () => void;
}) {
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (compare !== undefined && e.key === "Escape" && compare.focus !== null) {
      compare.onFocus(null);
    }
  };
  const counts = lensCounts(model.aps, lens, ranking);
  const keys = lensOrder(lens, ranking).filter(
    (k) =>
      !(
        ((lens === "security" && k === "none") || (lens === "band" && k === "6")) &&
        (counts.get(k) ?? 0) === 0
      ),
  );
  return (
    <section
      className="map-legend"
      aria-labelledby="map-legend-heading"
      data-expanded={String(expanded)}
    >
      <h3 id="map-legend-heading" className="map-legend__heading">
        <button
          type="button"
          className="map-legend__toggle"
          aria-expanded={expanded}
          aria-controls="map-legend-body"
          onClick={onToggle}
        >
          {LEGEND_TOGGLE}{" "}
          <span className="map-legend__chevron" aria-hidden="true">
            ›
          </span>
        </button>
      </h3>
      <div
        id="map-legend-body"
        className="map-legend__body"
        hidden={!expanded}
        onKeyDown={onKeyDown}
      >
        <p className="map-legend__summary">
          {positionsLine(model.aps.length, model.positions).map((s, i) =>
            s.mono ? (
              <span key={i} className="map-legend__fig">
                {s.text}
              </span>
            ) : (
              s.text
            ),
          )}
        </p>
        {hiddenSelf !== null ? (
          <p className="map-legend__note" data-line="hidden-self">
            {hiddenSelfLine(hiddenSelf).map((s, i) =>
              s.mono ? (
                <span key={i} className="map-legend__fig">
                  {s.text}
                </span>
              ) : (
                s.text
              ),
            )}
          </p>
        ) : null}
        {model.positions < model.aps.length ? (
          <p className="map-legend__note">{STACK_NOTE}</p>
        ) : null}
        <div className="map-legend__rows map-legend__group" data-section="lens" data-lens-section={lens}>
          <p className="map-legend__section">{lensSectionLabel(lens)}</p>
          {lens === "vendor" ? (
            <p className="map-legend__note map-legend__section-note">{vendorNote(ranking.size)}</p>
          ) : null}
          {lens === "signal" ? (
            <p className="map-legend__note map-legend__section-note">{SIGNAL_NOTE}</p>
          ) : null}
          {keys.map((k) => (
            <LensRow key={k} lens={lens} lensKey={k} n={counts.get(k) ?? 0} ranking={ranking} />
          ))}
          {model.aps.length >= 2 ? (
            <>
              <p className="map-legend__note map-legend__section-note" data-line="cluster-rule">
                {clusterNote(lens)}
              </p>
              <Row
                kind="cluster-estimated"
                fig=""
                text={CLUSTER_TIER_ROW}
                swatch={
                  <span className="map-legend__swatch" aria-hidden="true">
                    <span className="ap-cluster ap-cluster--swatch" data-cluster-tier="estimated">
                      <span className="ap-cluster__ring" />
                    </span>
                  </span>
                }
              />
            </>
          ) : null}
        </div>
        <div className="map-legend__rows map-legend__group">
          <CountRow
            kind="measured"
            n={model.tally.measured}
            swatch={
              <Swatch>
                <circle className="ap-marker ap-marker--measured" cx="12" cy="12" r={DOT_R} />
              </Swatch>
            }
          />
          <CountRow
            kind="interpolated"
            n={model.tally.interpolated}
            swatch={
              <Swatch>
                <circle className="ap-radius" cx="12" cy="12" r={SWATCH_RADIUS_R} />
                <circle
                  className="ap-marker ap-marker--interpolated"
                  cx="12"
                  cy="12"
                  r={RING_R}
                />
              </Swatch>
            }
          />
          {model.tally.native > 0 || collectorKind === "kismet" || collectorKind === "mixed" ? (
            <CountRow
              kind="native"
              n={model.tally.native}
              floorM={model.floorM ?? null}
              swatch={
                <Swatch>
                  <circle className="ap-marker ap-marker--native" cx="12" cy="12" r={DOT_R} />
                </Swatch>
              }
            />
          ) : null}
          {model.tally.other > 0 ? (
            <CountRow
              kind="other"
              n={model.tally.other}
              swatch={
                <Swatch>
                  <circle className="ap-marker ap-marker--other" cx="12" cy="12" r={RING_R} />
                </Swatch>
              }
            />
          ) : null}
          {compare === undefined && model.track !== null ? (
            <Row
              kind="track"
              fig={trackRow(model.track.segmentCount).fig}
              text={trackRow(model.track.segmentCount).text}
              swatch={
                <Swatch>
                  <line className="map-track" x1="2" y1="12" x2="22" y2="12" />
                </Swatch>
              }
            />
          ) : null}
          {compare === undefined && model.track === null && noRoute && collectorKind === "kismet" ? (
            <p className="map-legend__note" data-line="no-route">
              {KISMET_NO_ROUTE_NOTE}
            </p>
          ) : null}
        </div>
        {compare === undefined && collectorKind === "kismet" && outliers !== undefined ? (
          <CrossCheckSection
            outliers={outliers}
            on={outlierLinesOn}
            onToggle={onToggleOutliers ?? (() => undefined)}
          />
        ) : null}
        {hiddenSelf !== null ? (
          <p className="map-legend__section" data-line="whole-session">
            {WHOLE_SESSION_LABEL}
          </p>
        ) : null}
        {compare !== undefined ? (
          <>
            <StatusSection compare={compare} />
            <DrivesSection compare={compare} />
            <NotDrawnSection compare={compare} />
          </>
        ) : null}
        {compare === undefined ? (
        <div className="map-legend__rows map-legend__group">
          <CountRow kind="unpositioned" n={model.counts.unpositionedAps} swatch={EMPTY_SWATCH} />
          <CountRow
            kind="unplaced-sightings"
            n={model.counts.unlocatedSightings}
            swatch={EMPTY_SWATCH}
            family={collectorKind}
          />
          <CountRow kind="ambiguous" n={model.counts.ambiguousAps} swatch={EMPTY_SWATCH} />
        </div>
        ) : null}
        {tilesRequested ? (
          <p className="map-legend__privacy map-legend__group">{PRIVACY_LINE}</p>
        ) : null}
      </div>
    </section>
  );
}
