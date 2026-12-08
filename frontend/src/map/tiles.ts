/**
 * The map's tile constants -- the ONE file under frontend/ allowed to name a remote URL.
 *
 * D-212: the offline scan (tests/test_frontend_is_offline.py) allows exactly the three
 * strings below, in exactly this path, and nothing else anywhere.
 *
 * D-220: the CARTO key is build-time configuration, read from VITE_CARTO_API_KEY in the
 * gitignored frontend/.env.local. With no key no tile layer is added and the route shows
 * the not-configured notice.
 *
 * D-224: the template holds a `{key}` placeholder. This file never holds a key or a
 * filled-in tile URL. The built bundle embeds the key, which is why frontend/dist is
 * gitignored.
 *
 * Pitfall 1: a keyless tile is an HTTP 200 watermark, invisible to `tileerror`, so a
 * missing key is detected here, at configuration time, not by watching tile loads.
 */
import type { TileLayer } from "leaflet";

export const TILE_URL_TEMPLATE =
  "https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png?key={key}";
export const TILE_SUBDOMAINS = "abcd";
export const TILE_MAX_ZOOM = 20;
export const TILE_REFERRER_POLICY = "no-referrer";

/**
 * A TRUSTED constant: the only HTML Leaflet parses in this app (it writes the attribution
 * with innerHTML). Wire data never reaches it.
 */
export const TILE_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>';

/**
 * The configured key, trimmed, or null when absent or blank. The default is evaluated at
 * CALL time, so `vi.stubEnv` and a rebuild both take effect.
 */
export function configuredTileKey(
  raw: string | undefined = import.meta.env.VITE_CARTO_API_KEY,
): string | null {
  if (raw === undefined) return null;
  const trimmed = raw.trim();
  return trimmed === "" ? null : trimmed;
}

/**
 * Leaflet's template throws on an unknown placeholder, so the key is substituted here,
 * before Leaflet sees the URL.
 */
export function tileUrl(key: string): string {
  return TILE_URL_TEMPLATE.replace("{key}", encodeURIComponent(key));
}

export type TileHealth = "ok" | "failed";

/**
 * A pure watcher over a tile layer. A `tileerror` inside a load cycle reports "failed";
 * a later load cycle with no error reports "ok". Returns a function that detaches it.
 */
export function watchTileHealth(
  layer: TileLayer,
  onChange: (health: TileHealth) => void,
): () => void {
  let failed = false;
  const onLoading = () => {
    failed = false;
  };
  const onError = () => {
    failed = true;
    onChange("failed");
  };
  const onLoad = () => {
    if (!failed) onChange("ok");
  };
  layer.on("loading", onLoading);
  layer.on("tileerror", onError);
  layer.on("load", onLoad);
  return () => {
    layer.off("loading", onLoading);
    layer.off("tileerror", onError);
    layer.off("load", onLoad);
  };
}
