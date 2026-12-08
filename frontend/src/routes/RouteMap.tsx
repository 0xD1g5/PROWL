/**
 * RouteMap (08-08): the /sessions/:id/map page (D-217).
 *
 * States (OQ-5, UI-SPEC Every State): junk id, session pending, session or map refused,
 * map pending, no track and no APs, and the drawn map. D-210/D-220 notice precedence:
 * `not-configured` (no key) always wins; `tiles-failed` shows only when a tile layer
 * exists. At most one notice is ever shown, and the track and every marker stay drawn
 * either way, because positions come from the GPS track, never from tiles.
 *
 * WR-03: a failed refetch of the session or map read with cached data keeps the map, its
 * view, lens and popup, and shows the `stale` notice (precedence stale > not-configured >
 * tiles-failed); the Refusal shows only when the failed query has no cached data. The map
 * payload still never refetches on focus.
 *
 * WR-04: a disabled query is pending forever, so a junk id is answered here and no link
 * carries NaN. The map read waits until the session read has data, so a refused session
 * makes no map request.
 *
 * CR-01 (09-REVIEW): the map read is gated on the session HAVING data, not on its status
 * being `success`. A cached session whose refetch fails has status `error` with data; a
 * status gate would leave an uncached map disabled and pending forever ("Loading map" with
 * no way out). Gated on data, the map read runs and ends drawn or refused.
 *
 * WR-02 (09-REVIEW): a 4xx is the server's definitive answer (the session or its map no
 * longer exists, for example after a `--replace` re-ingest), so it shows the Refusal with
 * the server's own text even over a cached map, and hides the controls and the table and
 * posture links as a first-load refusal does. The `stale` notice ("could not reach its
 * server") is kept for what it says: a transport failure or a 5xx with cached data.
 *
 * Phase 9 (D-225, D-226, D-227): the lens and hide-self travel in the URL (`?lens=`,
 * `?hide_self=`), read by parseMapState and written by mapUrlParams with a PUSH so Back and
 * Forward restore them. The lens is ONE `data-lens` attribute on the root; a lens click
 * repaints by CSS and hands the canvas the same model object. The toolbar links and the popup
 * link do not carry either key (UX-02 is Phase 11).
 *
 * RouteMapCanvas renders only here: it relies on the stylesheets imported below (leaflet.css
 * first so RouteMap.css's token overrides win, Pitfall 6). Links are router-relative; the
 * `/app` prefix is the router's basename.
 */

import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client.ts";
import { useSession, useSessionMap } from "../api/queries.ts";
import { EmptyState } from "../components/EmptyState.tsx";
import { initialLegendExpanded, MapLegend } from "../components/MapLegend.tsx";
import { Refusal } from "../components/Refusal.tsx";
import {
  HIDE_SELF_LABEL,
  HIDE_SELF_TITLE,
  LENS_GROUP_LABEL,
  lensButtonLabel,
  LOADING_MAP,
  MAP_INVALID_ID_BODY,
  NO_TRACK_HEADING,
  KISMET_NO_ROUTE_EMPTY_BODY,
  fixesBody,
  noTrackBody,
  NO_TRACK_LINE_HEADING,
  NOTICE_STALE,
  noticeNotConfigured,
  noticeTilesFailed,
} from "../format/map.ts";
import { sessionViewHref, withSessionKey } from "../format/crossView.ts";
import { keyTitle } from "../format/session.ts";
import { mapUrlParams, parseMapState, type MapState } from "../format/mapState.ts";
import { INVALID_ID_HEADING, VIEW_POSTURE_LINK, VIEW_TABLE_LINK } from "../format/posture.ts";
import { readMap, withoutSelf } from "../map/features.ts";
import { LENSES, vendorRanking, type VendorRanking } from "../map/lens.ts";
import { RouteMapCanvas } from "../map/RouteMapCanvas.tsx";
import { configuredTileKey, type TileHealth } from "../map/tiles.ts";
import "leaflet/dist/leaflet.css";
import "../components/Button.css";
import "./NetworkTable.css";
import "./RouteMap.css";
import { CaptureText } from "../components/CaptureText.tsx";
import { escapeCapture } from "../format/captureText.ts";
import { pageTitle, VIEW_LABEL } from "../format/titles.ts";

/** WR-02: a 4xx is the server's definitive answer, never a reason to keep a stale copy. */
function isDefinitive(error: unknown): boolean {
  return error instanceof ApiError && error.status < 500;
}

export function RouteMap() {
  useEffect(() => {
    document.title = pageTitle("map");
  }, []);
  const { id } = useParams();
  // IN-04: only a run of digits is an id; anything else stays NaN so no hook fetches.
  const valid = /^\d+$/.test(id ?? "");
  const sessionId = valid ? Number(id) : Number.NaN;
  const session = useSession(sessionId);
  // WR-02: a 4xx is definitive; only a transport failure or a 5xx can be "stale".
  const sessionDefinitive = session.isError && isDefinitive(session.error);
  const mapQuery = useSessionMap(sessionId, session.data !== undefined && !sessionDefinitive);
  const mapDefinitive = mapQuery.isError && isDefinitive(mapQuery.error);
  const tileKey = useMemo(() => configuredTileKey(), []);
  const [tileHealth, setTileHealth] = useState<TileHealth>("ok");
  const [legendExpanded, setLegendExpanded] = useState(initialLegendExpanded);
  // XCK-04 / D-646: the outlier connectors are off on every mount and every session change,
  // and are never written to the URL. The state is keyed by session (26 review IN-04), so a
  // session change reads as off on its very first render, with no effect in between.
  const [outlierFor, setOutlierFor] = useState<number | null>(null);
  // Adjust state while rendering: React discards this render and re-renders before any child
  // renders, so RouteMapCanvas never sees a stale value. The clear drops the old key on every
  // session change, so a return to an earlier session is off too.
  if (outlierFor !== null && outlierFor !== sessionId) setOutlierFor(null);
  const outlierLines = outlierFor === sessionId;
  const [searchParams, setSearchParams] = useSearchParams();
  const { lens, hideSelf } = parseMapState(searchParams);
  // D-403: the key the URL carries, else the loaded card's; every URL write re-adds it.
  const sessionKey = searchParams.get("k") ?? session.data?.card.session_key ?? null;
  function writeMapState(next: MapState) {
    setSearchParams(withSessionKey(mapUrlParams(next), sessionKey), { replace: false });
  }
  // D-235 / R-09-17: `full` is the unfiltered payload. drawable, the empty state, the vendor
  // ranking and the hidden-self figure come from it; only the canvas and legend see `drawn`.
  const full = useMemo(() => (mapQuery.data ? readMap(mapQuery.data) : null), [mapQuery.data]);
  // D-570 / NAT-01: the session's collector family, served on the map response (D-591).
  const collectorKind = mapQuery.data?.collector_kind ?? null;
  // Pitfall 4 (operator decision 2026-10-17): a Kismet session's GPS fixes come only from
  // its ingested route, so zero fixes means no route was ingested.
  const noRoute = session.data?.card.gps_fixes === 0;
  const drawn = useMemo(
    () => (mapQuery.data && hideSelf ? readMap(withoutSelf(mapQuery.data)) : full),
    [mapQuery.data, hideSelf, full],
  );
  const ranking = useMemo<VendorRanking>(
    () => (full ? vendorRanking(full.aps) : new Map()),
    [full],
  );
  const hiddenSelf =
    hideSelf && full ? full.aps.filter((a) => a.properties.is_self).length : null;

  const sessionRefused = sessionDefinitive;
  // The Refusal shows for a failure with nothing cached (WR-03) or a definitive one (WR-02).
  const sessionFailed = session.isError && (session.data === undefined || sessionDefinitive);
  const mapFailed = mapQuery.isError && (mapQuery.data === undefined || mapDefinitive);
  const failed = valid && (sessionFailed || mapFailed);
  // WR-03: a failed refetch with cached data keeps the drawn map and shows a stale notice.
  const stale =
    (session.isError && session.data !== undefined) ||
    (mapQuery.isError && mapQuery.data !== undefined);
  const drawable = !failed && full !== null && (full.track !== null || full.aps.length > 0);
  const notice: "stale" | "not-configured" | "tiles-failed" | null = !drawable
    ? null
    : stale
      ? "stale"
      : tileKey === null
        ? "not-configured"
        : tileHealth === "failed"
          ? "tiles-failed"
          : null;

  const name = sessionRefused ? undefined : session.data?.card.name;
  const showLinks = valid && !sessionRefused;

  function stage() {
    if (!valid) {
      return (
        <div className="route-map__stage route-map__stage--message">
          <EmptyState heading={INVALID_ID_HEADING} body={MAP_INVALID_ID_BODY} />
        </div>
      );
    }
    if (failed) {
      const err = sessionFailed ? session.error : mapQuery.error;
      const refetch = sessionFailed ? session.refetch : mapQuery.refetch;
      return (
        <div className="route-map__stage route-map__stage--message">
          <Refusal
            error={err}
            onRetry={err instanceof ApiError ? undefined : () => void refetch()}
          />
        </div>
      );
    }
    if (full === null || drawn === null) {
      return (
        <div className="route-map__stage route-map__stage--message">
          <p className="route-map__loading" role="status">
            {LOADING_MAP}
          </p>
        </div>
      );
    }
    if (!drawable) {
      // WR-02: recorded fixes that form no line must not be reported as "no track recorded".
      const fixes = session.data!.card.gps_fixes;
      const { unpositionedAps, unlocatedSightings, ambiguousAps } = full.counts;
      return (
        <div className="route-map__stage route-map__stage--message">
          <EmptyState
            heading={fixes === 0 ? NO_TRACK_HEADING : NO_TRACK_LINE_HEADING}
            body={
              fixes === 0
                ? collectorKind === "kismet"
                  ? KISMET_NO_ROUTE_EMPTY_BODY
                  : noTrackBody(full.counts.unpositionedAps, full.counts.unlocatedSightings, full.counts.ambiguousAps)
                : fixesBody(
                    fixes,
                    unpositionedAps,
                    unlocatedSightings,
                    ambiguousAps,
                    collectorKind === "kismet" ? "kismet" : null,
                  )
            }
          />
        </div>
      );
    }
    return (
      <div className="route-map__stage">
        <MapLegend
          model={drawn}
          lens={lens}
          ranking={ranking}
          hiddenSelf={hiddenSelf}
          collectorKind={collectorKind}
          noRoute={noRoute}
          outliers={drawn.outliers}
          outlierLinesOn={outlierLines}
          onToggleOutliers={() => setOutlierFor(outlierLines ? null : sessionId)}
          tilesRequested={tileKey !== null}
          expanded={legendExpanded}
          onToggle={() => setLegendExpanded((e) => !e)}
        />
        <RouteMapCanvas
          sessionId={sessionId}
          sessionKey={sessionKey}
          collectorKind={collectorKind}
          outlierLines={outlierLines}
          model={drawn}
          lens={lens}
          hideSelf={hideSelf}
          ranking={ranking}
          legendExpanded={legendExpanded}
          tileKey={tileKey}
          onTileHealth={setTileHealth}
        />
      </div>
    );
  }

  return (
    <div className="route-map" data-testid="route-map" data-lens={lens}>
      <h1 className="visually-hidden">{VIEW_LABEL.map}</h1>
      <div className="route-map__toolbar">
        <div className="route-map__links">
          {/* D-296: Back names the session it came from, only for a digits-only id. */}
          <Link
            className="btn btn--secondary"
            to="/sessions"
            state={valid ? { fromSession: sessionId } : undefined}
          >
            ← Back to sessions
          </Link>
          {showLinks ? (
            <>
              {/* D-290 / D-292 / D-293: hide-self rides along; the lens and table state never do. */}
              <Link className="btn btn--secondary" to={sessionViewHref(sessionId, "networks", { hideSelf, key: sessionKey })}>
                {VIEW_TABLE_LINK}
              </Link>
              <Link className="btn btn--secondary" to={sessionViewHref(sessionId, "pqc", { hideSelf, key: sessionKey })}>
                {VIEW_POSTURE_LINK}
              </Link>
            </>
          ) : null}
        </div>
        {/* D-299 / A-11-11: after the links, so below 640 it folds into their row; >= 640 the
            grid areas still place it beside the controls. */}
        {name !== undefined ? (
          // D-370: session name is capture text -- escaped title, isolated child.
          <h2 className="network-table__heading route-map__name" title={sessionKey === null ? undefined : escapeCapture(keyTitle(sessionKey))}>
            <CaptureText text={name} />
          </h2>
        ) : null}
        {drawable ? (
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
                      if (option !== lens) writeMapState({ lens: option, hideSelf });
                    }}
                  >
                    {lensButtonLabel(option)}
                  </button>
                ))}
              </div>
            </div>
            <label className="route-map__toggle" data-testid="map-hide-self" title={HIDE_SELF_TITLE}>
              <input
                type="checkbox"
                className="route-map__checkbox"
                data-testid="map-hide-self-input"
                checked={hideSelf}
                onChange={(event) => writeMapState({ lens, hideSelf: event.target.checked })}
              />
              {HIDE_SELF_LABEL}
            </label>
          </div>
        ) : null}
      </div>
      {notice !== null ? (
        <p className="route-map__notice" role="status" data-notice={notice}>
          {notice === "stale"
            ? NOTICE_STALE
            : notice === "not-configured"
              ? noticeNotConfigured(collectorKind)
              : noticeTilesFailed(collectorKind)}
        </p>
      ) : null}
      {stage()}
    </div>
  );
}
