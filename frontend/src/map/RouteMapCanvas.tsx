/**
 * RouteMapCanvas (08-07): the one Leaflet instance behind the route map.
 *
 * RESEARCH Patterns 1-4: plain Leaflet, SVG renderer. Paint order is insertion order
 * (circles, track, outlier connectors, dots, then rings; Pitfall 7). The connectors (XCK-04,
 * D-646) are single-session only, off unless the legend toggle is on, never interactive, and
 * painted by the "map-outlier" CSS class alone. They live in their own effect and are moved to
 * sit directly after the track path, so toggling them never rebuilds a marker.
 *
 * Phase 9 lens (D-227, D-228): the lens is ONE `data-lens` attribute on the React-owned
 * `.route-map` root plus four closed-vocabulary `data-lens-*` attributes per marker path,
 * written once at build time, plus a DOM reorder for draw order. Never `setStyle` (it writes
 * presentation attributes that the CSS class rules beat, measured in RESEARCH) and never an
 * inline `--lens-c`. The lens is NOT a dependency of the layers effect, because that effect's
 * cleanup closes the popup and replaces every node. Every honesty rule lives in features.ts / markerStyle.ts; this file only draws (no
 * rounding, no coordinate math). Never a string popup, tooltip or GeoJSON layer (D-214).
 * The only icon markers are the plugin's cluster marks, whose icon is our DOM-node divIcon
 * (D-245); circles and the track are never clustered (D-238); spiderfy is off (D-248); the
 * cut-off is zoom 18 (D-249); keyboard is off on the MarkerCluster prototype (R-10-3); the
 * reorder also runs on the group's animationend (D-252). The host div's props are constant
 * because Leaflet adds its own classes to that element and React rewrites className only when
 * the prop changes. Markers and clusters are not keyboard-reachable and the description says so
 * (Pitfall 11).
 *
 * Phase 19 (D-466, D-481): the same canvas draws a comparison when the compare props are
 * passed (fitKey, tracks, stackTop, statusOf, renderPopup). With none of them the single-drive
 * behaviour is unchanged, and there is ONE draw-order implementation. Each drive's track is one
 * non-interactive polyline classed "map-track map-track--d<i>" (dash by CSS class only, never
 * setStyle), drawn after the radius circles and before the dots, never clustered and never
 * re-appended (applyOrder moves marker paths only). The fit runs once per fitKey over the union
 * of the track bounds (marker bounds when no drive has a track), so status, randomized and
 * hide-self rebuilds never refit (Pitfall 8).
 *
 * D-465, D-474: a badged stack gets one plate + glyph OffsetPath pair in its own SVG pane
 * ("compare-status", pointer-events none, between the overlay and marker panes) offset (+r, -r)
 * from the stack position. The pair is added on the stack's first marker's `add` event and
 * removed on its `remove` event, so a stack absorbed into a cluster shows no badge. A test pins
 * that markercluster fires both events on absorb and release (RESEARCH assumption A3). Cluster
 * members carry their status so the mark shows the plus-minus change pill (D-468).
 *
 * D-210: missing tiles are never an error; positions come from the track. Pitfall 1: a keyless
 * tile is a 200 watermark invisible to tileerror, hence the configuration-time check upstream.
 * D-224: the key exists only in memory and in tile request URLs, never in source or the DOM
 * outside img src.
 *
 * Leaflet defers every addLayer until the map has a view, so the layers effect fits FIRST and
 * writes per-path attributes in each marker's `add` event. RouteMap (08-08) mounts this only
 * when there is something to fit; if bounds are ever invalid the map stays unloaded and draws
 * nothing. No stylesheet import here: RouteMap.tsx imports leaflet.css then RouteMap.css and
 * this canvas renders only inside RouteMap.
 */

import { useEffect, useLayoutEffect, useRef, useState, type ReactElement } from "react";
import { createPortal } from "react-dom";
import {
  circle,
  circleMarker,
  control,
  divIcon,
  latLngBounds,
  layerGroup,
  map as leafletMap,
  polyline,
  popup as leafletPopup,
  tileLayer,
  svg,
  type CircleMarker,
  type Layer,
  type Map as LeafletMap,
  type MarkerCluster as LeafletMarkerCluster,
  type Polyline,
  type Popup,
} from "leaflet";
// Must follow the leaflet import: the plugin reads the global L when it evaluates. The
// leaflet named-export form of the group is undefined in the production bundle.
import { MarkerCluster, MarkerClusterGroup } from "leaflet.markercluster";

import type { CompareStatus, MapApFeature } from "../api/types.ts";
import { MapPopup } from "../components/MapPopup.tsx";
import { MAP_ARIA_LABEL, MAP_DESCRIPTION } from "../format/map.ts";
import {
  CLUSTER_OFF_ZOOM,
  clusterIconSide,
  clusterRadiusPx,
  clusterSummary,
  type ClusterMember,
} from "./cluster.ts";
import type { BadgedStatus } from "../format/compare.ts";
import type { CompareTrack } from "./compareFeatures.ts";
import { BADGE_PANE, OffsetPath, badgeCentre, glyphPath, platePath } from "./statusBadge.ts";
import { clusterMark } from "./clusterMark.ts";
import type { MapModel, MapStack } from "./features.ts";
import { lensKeys, lensRank, type Lens, type LensKeys, type VendorRanking } from "./lens.ts";
import {
  FIT_MAX_ZOOM,
  FIT_PAD,
  POPUP_CONTENT_W,
  RING_R,
  markerStyle,
  SOLID_KINDS,
  type MarkerKind,
} from "./markerStyle.ts";
import {
  TILE_ATTRIBUTION,
  TILE_MAX_ZOOM,
  TILE_REFERRER_POLICY,
  TILE_SUBDOMAINS,
  tileUrl,
  watchTileHealth,
  type TileHealth,
} from "./tiles.ts";

/** --space-md. */
const AUTO_PAN_EDGE = 16;
/** POPUP_CONTENT_W + 32 + 16: keeps an opened popup clear of the expanded legend (304). */
const LEGEND_CLEARANCE = POPUP_CONTENT_W + 32 + 16;
/**
 * Right padding for the initial fit while the legend is expanded on a wide viewport: the legend's
 * width (--popover-w, 288) plus its right inset (--space-sm, 8) plus the usual FIT_PAD edge (24)
 * = 320. LEGEND_CLEARANCE (304) is 16 short of this, so the fit gets its own constant.
 */
const FIT_LEGEND_CLEARANCE = 288 + 8 + FIT_PAD;

/** The wide-viewport breakpoint the legend panel is laid out at (RouteMap.css). */
function isWideViewport(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia("(min-width: 640px)").matches;
}

// Class.extend gives MarkerCluster its own options object, so plain Leaflet markers keep
// keyboard true. Marks would otherwise be 221 to 270 tab stops at zoom 17 and
// MAP_DESCRIPTION would be false (R-10-3).
MarkerCluster.prototype.options.keyboard = false;

interface MarkerEntry {
  layer: CircleMarker;
  tierGroup: 0 | 1;
  served: number;
  keys: LensKeys;
  kind: MarkerKind;
  ap: MapApFeature;
}

interface CanvasBase {
  model: MapModel;
  lens: Lens;
  ranking: VendorRanking;
  legendExpanded: boolean;
  /** The configured CARTO key, or null: no key means no tile layer and no tile request. */
  tileKey: string | null;
  /** Reports tile failure or recovery; only ever called when a tile layer exists. */
  onTileHealth: (health: TileHealth) => void;
  /** Tests capture the instance; production passes nothing. */
  onMapReady?: (map: LeafletMap) => void;
}

/** The single-drive route map (Phases 8-18). None of the compare props may be passed. */
export interface SingleDriveProps extends CanvasBase {
  sessionId: number;
  sessionKey: string | null;
  /** D-290: the map's hide-self, carried onto the popup's table link. */
  hideSelf: boolean;
  /** NAT-01: the session's collector family (served collector_kind), for the popup. */
  collectorKind: "airodump" | "kismet" | null;
  /** XCK-04: draw one connector per served outlier. Toggling never refits (D-235). */
  outlierLines: boolean;
  fitKey?: undefined;
  tracks?: undefined;
  stackTop?: undefined;
  statusOf?: undefined;
  renderPopup?: undefined;
}

/** The comparison map (D-481): no session id; the fit is keyed by the drive set. */
export interface CompareCanvasProps extends CanvasBase {
  sessionId?: undefined;
  sessionKey?: undefined;
  hideSelf?: undefined;
  collectorKind?: undefined;
  outlierLines?: undefined;
  fitKey: string;
  /** One entry per drive in start order; null where the drive has no track. */
  tracks: Array<CompareTrack | null>;
  /** Aligned with model.stacks. */
  stackTop: Array<BadgedStatus | null>;
  statusOf: (ap: MapApFeature) => CompareStatus | undefined;
  renderPopup: (aps: MapApFeature[]) => ReactElement;
}

export type RouteMapCanvasProps = SingleDriveProps | CompareCanvasProps;

export function RouteMapCanvas(props: RouteMapCanvasProps): ReactElement {
  const {
    sessionId,
    sessionKey,
    model,
    lens,
    hideSelf,
    ranking,
    legendExpanded,
    tileKey,
    onTileHealth,
    onMapReady,
    tracks,
    stackTop,
    statusOf,
    renderPopup,
    outlierLines,
  } = props;
  const fitKey = props.fitKey ?? String(sessionId);
  const statusOfRef = useRef(statusOf);
  statusOfRef.current = statusOf;
  const badgeRendererRef = useRef<ReturnType<typeof svg> | null>(null);
  const hostRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<LeafletMap | null>(null);
  const popupRef = useRef<Popup | null>(null);
  const fittedFor = useRef<string | null>(null);
  const modelRef = useRef(model);
  const legendExpandedRef = useRef(legendExpanded);
  const onTileHealthRef = useRef(onTileHealth);
  const rankingRef = useRef(ranking);
  const markersRef = useRef<MarkerEntry[]>([]);
  /** The single-session track path, the anchor the outlier connectors sit directly above. */
  const trackLayerRef = useRef<Polyline | null>(null);
  const lensRef = useRef(lens);
  lensRef.current = lens;
  const applyOrderRef = useRef<() => void>(() => undefined);
  modelRef.current = model;
  rankingRef.current = ranking;
  onTileHealthRef.current = onTileHealth;
  legendExpandedRef.current = legendExpanded;
  const popupNode = useRef<HTMLDivElement | null>(null);
  if (popupNode.current === null) popupNode.current = document.createElement("div");

  // CR-01: a selection belongs to the model it was opened on. The layers-effect cleanup closes
  // the popup only AFTER the render that carries a new model, so during that render the stack is
  // stale; it is dropped here rather than handed to renderPopup.
  const [selection, setSelected] = useState<{ model: MapModel; stack: MapStack } | null>(null);
  const selected = selection !== null && selection.model === model ? selection.stack : null;

  // Leaflet 1.9.4 has no top-right auto-pan padding option (_adjustPan reads only
  // autoPanPaddingTopLeft and autoPanPaddingBottomRight, leaflet-src.js L10370-10374), so the
  // legend's right inset is applied through bottom-right at every height.
  const openStackRef = useRef<(s: number) => void>(() => undefined);
  openStackRef.current = (s: number) => {
    const m = mapRef.current;
    const p = popupRef.current;
    const stack = modelRef.current.stacks[s];
    if (m === null || p === null || stack === undefined) return;
    const wide = isWideViewport();
    p.options.autoPanPaddingTopLeft = [AUTO_PAN_EDGE, AUTO_PAN_EDGE];
    p.options.autoPanPaddingBottomRight =
      wide && legendExpandedRef.current
        ? [LEGEND_CLEARANCE, AUTO_PAN_EDGE]
        : [AUTO_PAN_EDGE, AUTO_PAN_EDGE];
    setSelected({ model: modelRef.current, stack });
    p.setLatLng(stack.latLng).openOn(m);
  };

  useEffect(() => {
    const reduced =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const m = leafletMap(hostRef.current as HTMLElement, {
      preferCanvas: false,
      zoomControl: true,
      attributionControl: false,
      fadeAnimation: false,
      zoomAnimation: !reduced,
      markerZoomAnimation: !reduced,
      maxZoom: TILE_MAX_ZOOM,
    });
    control.attribution({ prefix: false }).addTo(m);
    mapRef.current = m;
    // D-465/D-474: the badge pane, created once; its CSS (z-index, pointer-events none) is in
    // RouteMap.css. Harmless on the single map: nothing is ever added to it.
    m.createPane(BADGE_PANE);
    m.getPane(BADGE_PANE)?.classList.add("leaflet-compare-status-pane");
    badgeRendererRef.current = svg({ pane: BADGE_PANE });

    // D-210/D-220: tiles are optional. With no key nothing tile-related happens at all (no
    // layer, no onLine check), so the not-configured notice upstream always wins.
    let detachTiles: (() => void) | null = null;
    if (tileKey !== null) {
      const layer = tileLayer(tileUrl(tileKey), {
        subdomains: TILE_SUBDOMAINS,
        maxZoom: TILE_MAX_ZOOM,
        attribution: TILE_ATTRIBUTION,
        referrerPolicy: TILE_REFERRER_POLICY,
      });
      // Attach BEFORE addTo so the first loading cycle is observed.
      detachTiles = watchTileHealth(layer, (h) => onTileHealthRef.current(h));
      layer.addTo(m);
      if (navigator.onLine === false) onTileHealthRef.current("failed");
    }
    popupRef.current = leafletPopup({
      closeButton: true,
      autoPan: true,
      minWidth: POPUP_CONTENT_W,
      maxWidth: POPUP_CONTENT_W,
    }).setContent(popupNode.current as HTMLElement);

    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      observer = new ResizeObserver(() => m.invalidateSize());
      observer.observe(hostRef.current as HTMLElement);
    }
    m.on("popupclose", () => setSelected(null));
    onMapReady?.(m);

    return () => {
      observer?.disconnect();
      detachTiles?.();
      m.remove();
      mapRef.current = null;
      popupRef.current = null;
      fittedFor.current = null;
    };
    // The map is created once per mounted canvas.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const m = mapRef.current;
    if (m === null) return undefined;

    // STEP A: fit first (once per fit key: the session id, or the drive set).
    if (fittedFor.current !== fitKey) {
      let bounds;
      if (tracks !== undefined) {
        const drawn = tracks.filter((t): t is CompareTrack => t !== null);
        bounds =
          drawn.length > 0
            ? drawn.reduce(
                (acc, t) => acc.extend(polyline(t.segments).getBounds()),
                latLngBounds([]),
              )
            : latLngBounds(model.stacks.map((st) => st.latLng));
      } else {
        bounds =
          model.track !== null
            ? polyline(model.track.segments).getBounds()
            : latLngBounds(model.stacks.map((st) => st.latLng));
      }
      if (bounds.isValid()) {
        m.fitBounds(bounds, {
          paddingTopLeft: [FIT_PAD, FIT_PAD],
          paddingBottomRight: [
            isWideViewport() && legendExpandedRef.current ? FIT_LEGEND_CLEARANCE : FIT_PAD,
            FIT_PAD,
          ],
          maxZoom: FIT_MAX_ZOOM,
        });
        // Recorded only when the fit ran: a session first drawn with nothing to fit (hide-self
        // over a trackless all-self session) fits once when markers appear, and a fitted
        // session is never refitted (D-235).
        fittedFor.current = fitKey;
      }
    }

    // STEP B: build and add in paint order.
    const group = layerGroup().addTo(m);
    for (const c of model.circles) {
      circle(c.latLng, { radius: c.radiusM, interactive: false, className: "ap-radius" }).addTo(
        group,
      );
    }
    if (tracks !== undefined) {
      // D-466: one polyline per drive in array order; the dash is the CSS class (Pitfall 3).
      for (const t of tracks) {
        if (t === null) continue;
        polyline(t.segments, {
          interactive: false,
          className: "map-track map-track--d" + t.index,
        }).addTo(group);
      }
    } else if (model.track !== null) {
      trackLayerRef.current = polyline(model.track.segments, {
        interactive: false,
        className: "map-track",
      }).addTo(group);
    }

    // D-465/D-474: badges live outside the cluster group, in their own pane.
    const badgeGroup = layerGroup().addTo(m);
    const badgeRenderer = badgeRendererRef.current;
    const badgedFirst = new Set<number>();
    markersRef.current = [];
    const entryOf = new Map<Layer, MarkerEntry>();
    const layers: Layer[] = [];
    let served = 0;
    const addMarkers = (wantMeasured: boolean): void => {
      model.stacks.forEach((stack, s) => {
        for (const ap of stack.aps) {
          const style = markerStyle(ap.properties.est_method, ap.properties.err_m);
          // UI-SPEC section 2: native draws in the measured pass.
          if (SOLID_KINDS.has(style.kind) !== wantMeasured) continue;
          const keys = lensKeys(ap.properties, rankingRef.current);
          const layer = circleMarker(stack.latLng, {
            radius: style.radiusPx,
            className: style.className,
            fill: true,
          })
            .on("add", (e) => {
              const el = (e.target as CircleMarker).getElement();
              if (el === undefined) return;
              el.setAttribute("data-stack-index", String(s));
              el.setAttribute("data-lens-security", keys.security);
              el.setAttribute("data-lens-band", keys.band);
              el.setAttribute("data-lens-vendor", keys.vendor);
              el.setAttribute("data-lens-signal", keys.signal);
            })
            .on("click", () => openStackRef.current(s));
          const top = stackTop?.[s] ?? null;
          if (top !== null && badgeRenderer !== null && !badgedFirst.has(s)) {
            badgedFirst.add(s);
            let r = 0;
            for (const a of stack.aps) {
              const rp = markerStyle(a.properties.est_method, a.properties.err_m).radiusPx;
              r = rp > r ? rp : r;
            }
            const { dx, dy } = badgeCentre(r > 0 ? r : RING_R);
            let pair: OffsetPath[] | null = null;
            layer
              .on("add", () => {
                if (pair === null) {
                  const opts = { renderer: badgeRenderer, pane: BADGE_PANE };
                  pair = [
                    new OffsetPath(stack.latLng, (x, y) => platePath(x + dx, y + dy), {
                      ...opts,
                      className: "status-badge__plate",
                    }),
                    new OffsetPath(stack.latLng, (x, y) => glyphPath(top, x + dx, y + dy), {
                      ...opts,
                      className: "status-badge__glyph status-badge__glyph--" + top,
                    }),
                  ];
                }
                for (const l of pair) badgeGroup.addLayer(l);
              })
              .on("remove", () => {
                if (pair !== null) for (const l of pair) badgeGroup.removeLayer(l);
              });
          }
          const entry: MarkerEntry = {
            layer,
            // UI-SPEC section 2: native shares the measured tierGroup.
            tierGroup: SOLID_KINDS.has(style.kind) ? 0 : 1,
            served,
            keys,
            kind: style.kind,
            ap,
          };
          markersRef.current.push(entry);
          entryOf.set(layer, entry);
          layers.push(layer);
          served += 1;
        }
      });
    };
    addMarkers(true);
    addMarkers(false);

    const clusters = new MarkerClusterGroup({
      maxClusterRadius: clusterRadiusPx,
      disableClusteringAtZoom: CLUSTER_OFF_ZOOM,
      spiderfyOnMaxZoom: false,
      showCoverageOnHover: false,
      zoomToBoundsOnClick: true,
      removeOutsideVisibleBounds: false,
      animate: false,
      iconCreateFunction: (c: LeafletMarkerCluster) => {
        const members: ClusterMember[] = [];
        for (const child of c.getAllChildMarkers()) {
          const entry = entryOf.get(child);
          if (entry !== undefined) {
            members.push({
              keys: entry.keys,
              kind: entry.kind,
              status: statusOfRef.current?.(entry.ap),
            });
          }
        }
        const side = clusterIconSide(members.length);
        return divIcon({
          html: clusterMark(clusterSummary(members)),
          className: "ap-cluster-icon",
          iconSize: [side, side],
        });
      },
    });
    clusters.on("animationend", () => applyOrderRef.current());
    clusters.addLayers(layers);
    clusters.addTo(group);

    return () => {
      m.closePopup();
      group.remove();
      badgeGroup.remove();
      markersRef.current = [];
      trackLayerRef.current = null;
    };
  }, [model, fitKey, tracks, stackTop]);

  // XCK-04 / D-646 (26 review CR-01): the connectors have their own group and effect, so the
  // toggle never rebuilds a marker, never closes the popup and never disturbs the lens order.
  // DECLARED AFTER the layers effect so the track path exists, and keyed on every layers-effect
  // dependency so a rebuild re-places them. Each path is moved to sit directly after the track
  // path in the shared SVG: above the track, below every dot (Pitfall 7); marker paths that the
  // clusters or applyOrder append later still land above them. Single session only.
  useEffect(() => {
    const m = mapRef.current;
    if (m === null || tracks !== undefined || outlierLines !== true) return undefined;
    const lines = layerGroup().addTo(m);
    let after: Element | null = trackLayerRef.current?.getElement() ?? null;
    for (const o of model.outliers.lines) {
      const line = polyline([o.from, o.to], { interactive: false, className: "map-outlier" });
      line.addTo(lines);
      const el = line.getElement();
      if (el === undefined) continue;
      const parent = after?.parentNode ?? null;
      if (after !== null && parent !== null) {
        parent.insertBefore(el, after.nextSibling);
        after = el;
      } else {
        // No track path (outliers are only served with a track): still below every dot.
        line.bringToBack();
      }
    }
    return () => {
      lines.remove();
    };
  }, [model, fitKey, tracks, stackTop, outlierLines]);

  // Draw order (D-230, D-232, R-09-1). DECLARED AFTER the layers effect so the paths exist
  // (Pitfall 10). The highest rank paints last (on top): Security by spec section 8.3 severity
  // (wep highest; unknown and null lowest), Signal by strength bin; Band and Vendor ranks are
  // constant so served order returns exactly. appendChild is Leaflet's own bringToFront move;
  // only marker paths move, all to the end, so circles, track, dots, rings still holds.
  applyOrderRef.current = () => {
    const ordered = markersRef.current
      .map((e) => ({ e, r: lensRank(lensRef.current, e.keys) }))
      .sort((a, b) => a.e.tierGroup - b.e.tierGroup || a.r - b.r || a.e.served - b.e.served);
    for (const { e } of ordered) {
      const el = e.layer.getElement();
      el?.parentNode?.appendChild(el);
    }
  };
  useEffect(() => applyOrderRef.current(), [lens, model]);

  // Pitfall 5: re-measure after React has filled the node.
  useLayoutEffect(() => {
    if (selected) popupRef.current?.update();
  }, [selected, lens]);

  return (
    <>
      <div
        ref={hostRef}
        className="route-map__canvas"
        data-testid="route-map-canvas"
        role="region"
        aria-label={MAP_ARIA_LABEL}
        aria-describedby="route-map-description"
        tabIndex={0}
      />
      <p id="route-map-description" className="visually-hidden">
        {MAP_DESCRIPTION}
      </p>
      {selected
        ? createPortal(
            renderPopup !== undefined ? (
              renderPopup(selected.aps)
            ) : (
              <MapPopup
                sessionId={sessionId}
                sessionKey={sessionKey}
                aps={selected.aps}
                lens={lens}
                hideSelf={hideSelf}
                collectorKind={props.collectorKind ?? null}
              />
            ),
            popupNode.current,
          )
        : null}
    </>
  );
}
