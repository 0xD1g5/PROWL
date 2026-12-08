/**
 * CompareMap -- the cross-session comparison map (CMP-05, CMP-06, CMP-11 Arm A for the map).
 *
 * The URL is the single source of truth (D-456): `k`, `lens`, `randomized`, `hide_self` and
 * `hidden` are read by parseCompareMapState and written, through one path, by
 * compareMapUrlParams.
 *
 *     useSearchParams -> parseCompareMapState -> buildCompareMapQuery -> useCompareMap
 *            ^                                                              |
 *            └──────────────── writeMapState (the one write path) ──────────┘
 *
 * `hide_self` and `randomized` are SERVER parameters here: changing them refetches. The single
 * drive map's client-side self filter is never used, because the server classifies "self" per
 * drive (T-19-55). The `lens` and `hidden` keys are client-only: a change rebuilds layers from
 * the same payload and never refetches or refits (the fit is keyed by the ordered key set,
 * Pitfall 8). Every marker is one drive's estimate exactly as served; positions are never
 * averaged and status is a shape on a badge, never a hue (D-465, D-474).
 *
 * States (UI-SPEC 6f): loading, a definitive 4xx (CompareRefusal), a transport failure or 5xx
 * (ErrorPanel with retry), nothing drawable, no drive with a track, every status hidden, and
 * the inherited tile notices. A bare `/compare/map` reaches the server and is refused there
 * (19-07 has no enabled guard), so the page never sits on "Loading map".
 *
 * Track focus (D-466) is local React state reset when the key set changes; it is written to
 * `data-track-focus` on the React-owned `.route-map` root so CSS dims the other tracks, and
 * announced through a role=status node that is mounted from the first render.
 *
 * Stylesheet order matters: leaflet.css first so RouteMap.css's token overrides win.
 */

import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client.ts";
import { useCompareMap } from "../api/queries.ts";
import type { CompareSession, CompareStatus } from "../api/types.ts";
import { compareEntryLink, ComparePopupBlock } from "../components/ComparePopupBlock.tsx";
import { CompareHeader } from "../components/CompareHeader.tsx";
import { RandomizedControl } from "../components/CompareHeadline.tsx";
import { CompareRefusal } from "../components/CompareRefusal.tsx";
import { EmptyState } from "../components/EmptyState.tsx";
import { ErrorPanel } from "../components/ErrorPanel.tsx";
import { initialLegendExpanded, MapLegend } from "../components/MapLegend.tsx";
import { MapPopup } from "../components/MapPopup.tsx";
import { DEFAULT_RADIUS_M } from "../format/compareRadius.ts";
import { escapeCapture } from "../format/captureText.ts";
import {
  ALL_STATUSES_HIDDEN,
  EMPTY_MAP_BODY,
  EMPTY_MAP_HEADING,
  ERROR_COPY,
  HIDE_SELF,
  NO_TRACKS_NOTICE,
  SHOWING_ALL_TRACKS,
  STATUS_ORDER,
  driveRefs,
  highlighting,
  titleFor,
  countsUpdatedAt,
  recomputingAt,
  type RandomizedMode,
} from "../format/compare.ts";
import {
  buildCompareMapQuery,
  compareMapUrlParams,
  parseCompareMapState,
  type CompareMapState,
} from "../format/compareState.ts";
import {
  HIDE_SELF_TITLE,
  LENS_GROUP_LABEL,
  lensButtonLabel,
  LOADING_MAP,
  noticeNotConfigured,
  noticeTilesFailed,
  type MapFamily,
} from "../format/map.ts";
import { readCompareMap } from "../map/compareFeatures.ts";
import { LENSES, vendorRanking, type VendorRanking } from "../map/lens.ts";
import { RouteMapCanvas } from "../map/RouteMapCanvas.tsx";
import { configuredTileKey, type TileHealth } from "../map/tiles.ts";
import "leaflet/dist/leaflet.css";
import "../components/Button.css";
import "./NetworkTable.css";
import "./RouteMap.css";
import "./CompareMap.css";

const NO_HIDDEN: ReadonlySet<CompareStatus> = new Set();

/**
 * D-570 / D-598 / NAT-01: the comparison's collector family from each drive's served
 * collector_kind: "mixed" when at least one drive is Kismet and at least one is not,
 * "kismet" when every drive is Kismet, otherwise "airodump". null reads as airodump, as
 * in MapFamily, stackFamily and sessionFamily (FE-WR-01). A closed vocabulary; it only
 * picks copy.
 */
function compareFamily(sessions: readonly CompareSession[]): MapFamily {
  const kismet = sessions.some((s) => s.collector_kind === "kismet");
  const other = sessions.some((s) => s.collector_kind !== "kismet");
  if (kismet && other) return "mixed";
  return kismet ? "kismet" : "airodump";
}

/**
 * One drive's collector family, looked up by the feature's session_key in the served
 * sessions (operator decision 2026-10-17: a comparison popup's stack note follows its
 * members' own drives). Unknown keys give null, which reads as the airodump wording.
 */
function sessionFamily(
  sessions: readonly CompareSession[],
  sessionKey: string | undefined,
): "airodump" | "kismet" | null {
  if (sessionKey === undefined) return null;
  return sessions.find((s) => s.session_key === sessionKey)?.collector_kind ?? null;
}

/** WR-02: a 4xx is the server's definitive answer. */
function isDefinitive(error: unknown): boolean {
  return error instanceof ApiError && error.status < 500;
}

export function CompareMap() {
  const [searchParams, setSearchParams] = useSearchParams();
  const state = parseCompareMapState(searchParams);
  const { lens, hideSelf, randomized, hidden } = state;
  const result = useCompareMap(state.keys, buildCompareMapQuery(state));
  const data = result.data;

  const tileKey = useMemo(() => configuredTileKey(), []);
  const [tileHealth, setTileHealth] = useState<TileHealth>("ok");
  const [legendExpanded, setLegendExpanded] = useState(initialLegendExpanded);

  /** The one write path. Everything that changes the view comes through here. */
  function writeMapState(next: CompareMapState) {
    setSearchParams(compareMapUrlParams(next), { replace: false });
  }

  const drives = useMemo(() => driveRefs(data?.sessions ?? []), [data]);
  const cmp = useMemo(() => (data ? readCompareMap(data, hidden) : null), [data, hidden]);
  // R-09-17: the vendor ranking comes from the whole payload, not the status-filtered set.
  const ranking = useMemo<VendorRanking>(
    () => (data ? vendorRanking(readCompareMap(data, NO_HIDDEN).model.aps) : new Map()),
    [data],
  );

  // Track focus: local state keyed by the ordered key set, so a different set starts clean.
  const fitKey = state.keys.join("\n");
  const [focusState, setFocusState] = useState<{
    key: string;
    focus: number | null;
    text: string;
  }>({ key: fitKey, focus: null, text: "" });
  const focus = focusState.key === fitKey ? focusState.focus : null;
  const announce = focusState.key === fitKey ? focusState.text : "";
  function onFocus(next: number | null) {
    // A later focus announcement replaces the radius one in the shared live region.
    setLanded((prev) => (prev.text === "" ? prev : { ...prev, text: "" }));
    const drive = next === null ? undefined : drives[next];
    setFocusState({
      key: fitKey,
      focus: next,
      text:
        drive === undefined
          ? SHOWING_ALL_TRACKS
          : highlighting(escapeCapture(drive.label === null ? drive.key : drive.label)),
    });
  }

  const titleCount = data?.sessions.length ?? state.keys.length;
  useEffect(() => {
    document.title = titleFor(titleCount, "map");
  }, [titleCount]);

  const carry = { randomized, hideSelf, radiusM: state.radiusM };

  // D-491: the radius the URL asks for against the radius the shown answer was computed at.
  const requested = state.radiusM ?? String(DEFAULT_RADIUS_M);
  const recomputing =
    result.isPlaceholderData && data !== undefined && String(data.coverage_radius_m) !== requested;
  const [landed, setLanded] = useState<{ radius: number | undefined; text: string }>({
    radius: undefined,
    text: "",
  });
  if (data !== undefined && !result.isPlaceholderData && landed.radius !== data.coverage_radius_m) {
    setLanded({
      radius: data.coverage_radius_m,
      // The first landing announces nothing: the operator did not change anything.
      text: landed.radius === undefined ? "" : countsUpdatedAt(data.coverage_radius_m),
    });
  }
  const radiusAnnounce = recomputing ? recomputingAt(Number(requested)) : landed.text;

  if (result.isError) {
    const error = result.error;
    if (isDefinitive(error)) {
      return (
        <div className="route-map" data-testid="compare-map" data-lens={lens}>
          <div className="route-map__stage route-map__stage--message">
            <CompareRefusal error={error} urlKeys={state.keys} view="map" carry={carry} />
          </div>
        </div>
      );
    }
    return (
      <div className="route-map" data-testid="compare-map" data-lens={lens}>
        <div className="route-map__stage route-map__stage--message">
          <ErrorPanel
            status={error instanceof ApiError ? error.status : 0}
            refusal={{ error: ERROR_COPY }}
            onRetry={() => void result.refetch()}
          />
        </div>
      </div>
    );
  }

  const hasAps = data?.features.some((f) => f.properties.kind === "ap") ?? false;
  const tracked = cmp?.tracks.some((t) => t !== null) ?? false;
  const drawable = data !== undefined && cmp !== null && (hasAps || tracked);
  const allHidden = hasAps && STATUS_ORDER.every((s) => hidden.has(s as CompareStatus));

  const notice: "no-tracks" | "all-hidden" | null = !drawable
    ? null
    : allHidden
      ? "all-hidden"
      : !tracked
        ? "no-tracks"
        : null;
  const tileNotice =
    drawable && tileKey === null
      ? "not-configured"
      : drawable && tileHealth === "failed"
        ? "tiles-failed"
        : null;

  function toggleStatus(s: CompareStatus) {
    const next = new Set(hidden);
    if (next.has(s)) next.delete(s);
    else next.add(s);
    writeMapState({ ...state, hidden: next });
  }

  function stage() {
    if (data === undefined || cmp === null) {
      return (
        <div className="route-map__stage route-map__stage--message">
          <p className="route-map__loading" role="status">
            {LOADING_MAP}
          </p>
        </div>
      );
    }
    const legend = (expanded: boolean, onToggle: () => void) => (
      <MapLegend
        model={cmp.model}
        lens={lens}
        ranking={ranking}
        hiddenSelf={null}
        collectorKind={compareFamily(data.sessions)}
        tilesRequested={tileKey !== null}
        expanded={expanded}
        onToggle={onToggle}
        compare={{
          legendCounts: cmp.legendCounts,
          hidden,
          onToggleStatus: toggleStatus,
          drives,
          tracked: drives.map((d) => cmp.tracks[d.index] !== null && cmp.tracks[d.index] !== undefined),
          focus,
          onFocus,
          omitted: data.omitted,
          placedElsewhere: data.ambiguous_placed_elsewhere,
          recomputing,
        }}
      />
    );
    if (!drawable) {
      return (
        <div className="route-map__stage">
          {legend(true, () => undefined)}
          <div className="route-map__stage route-map__stage--message">
            <EmptyState heading={EMPTY_MAP_HEADING} body={EMPTY_MAP_BODY} />
          </div>
        </div>
      );
    }
    return (
      <div className="route-map__stage">
        {legend(legendExpanded, () => setLegendExpanded((e) => !e))}
        <RouteMapCanvas
          model={cmp.model}
          lens={lens}
          ranking={ranking}
          legendExpanded={legendExpanded}
          tileKey={tileKey}
          onTileHealth={setTileHealth}
          fitKey={fitKey}
          tracks={cmp.tracks}
          stackTop={cmp.stackTop}
          statusOf={(ap) => cmp.compareOf(ap)?.status}
          renderPopup={(aps) => (
            <MapPopup
              aps={aps}
              lens={lens}
              collectorKind={(ap) => sessionFamily(data.sessions, cmp.compareOf(ap)?.session_key)}
              renderEntryExtra={(ap) => (
                <ComparePopupBlock
                  props={cmp.compareOf(ap)}
                  drives={drives}
                  radiusM={data.coverage_radius_m}
                />
              )}
              renderEntryLink={compareEntryLink(state.keys, carry)}
            />
          )}
        />
      </div>
    );
  }

  return (
    <div
      className="route-map"
      data-testid="compare-map"
      data-lens={lens}
      data-track-focus={focus ?? undefined}
      data-recomputing={recomputing || undefined}
    >
      <p className="visually-hidden" role="status" aria-live="polite" data-testid="compare-map-announce">
        {radiusAnnounce !== "" ? radiusAnnounce : announce}
      </p>

      {data === undefined ? null : (
        <div className="compare-map__header">
          <CompareHeader
            sessions={data.sessions}
            view="map"
            keys={state.keys}
            carry={carry}
            comparability={data.comparability}
            radiusM={data.coverage_radius_m}
            radiusIsDefault={data.radius_is_default}
            requestedRadius={state.radiusM}
            recomputing={recomputing}
            onRadius={(next) => writeMapState({ ...state, radiusM: next })}
          />
        </div>
      )}

      {/* The toolbar does not wait for the answer: a control change refetches, and the
          controls must stay mounted (and focused) while the new comparison loads. */}
      <div className="route-map__toolbar compare-map__toolbar">
        <div className="route-map__controls">
          <div className="route-map__lens">
            <span id="map-lens-label" className="route-map__lens-label">
              {LENS_GROUP_LABEL}
            </span>
            <div className="route-map__lens-group" role="group" aria-labelledby="map-lens-label">
              {LENSES.map((option) => (
                <button
                  key={option}
                  type="button"
                  className="route-map__lens-btn"
                  data-lens-option={option}
                  aria-pressed={option === lens}
                  onClick={() => {
                    if (option !== lens) writeMapState({ ...state, lens: option });
                  }}
                >
                  {lensButtonLabel(option)}
                </button>
              ))}
            </div>
          </div>
          <RandomizedControl
            value={randomized as RandomizedMode}
            onChange={(next) => writeMapState({ ...state, randomized: next })}
          />
          <label className="route-map__toggle" data-testid="compare-map-hide-self" title={HIDE_SELF_TITLE}>
            <input
              type="checkbox"
              className="route-map__checkbox"
              data-testid="compare-map-hide-self-input"
              checked={hideSelf}
              onChange={(event) => writeMapState({ ...state, hideSelf: event.target.checked })}
            />
            {HIDE_SELF}
          </label>
        </div>
      </div>

      {notice === "no-tracks" ? (
        <p className="route-map__notice" role="status" data-notice="no-tracks">
          {NO_TRACKS_NOTICE}
        </p>
      ) : null}
      {notice === "all-hidden" ? (
        <p className="route-map__notice" role="status" data-notice="all-hidden">
          {ALL_STATUSES_HIDDEN}
        </p>
      ) : null}
      {tileNotice !== null && notice !== "all-hidden" ? (
        <p className="route-map__notice" role="status" data-notice={tileNotice}>
          {tileNotice === "not-configured"
            ? noticeNotConfigured(compareFamily(data?.sessions ?? []))
            : noticeTilesFailed(compareFamily(data?.sessions ?? []))}
        </p>
      ) : null}
      {stage()}
    </div>
  );
}
