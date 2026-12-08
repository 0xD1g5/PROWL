import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { tileLayer } from "leaflet";

import {
  TILE_ATTRIBUTION,
  TILE_MAX_ZOOM,
  TILE_REFERRER_POLICY,
  TILE_SUBDOMAINS,
  TILE_URL_TEMPLATE,
  configuredTileKey,
  tileUrl,
  watchTileHealth,
} from "./tiles.ts";

// Vite loads frontend/.env.local in test mode too, and that file holds a real key. Every
// test runs with the variable stubbed blank, and every assertion touching a key or a tile
// URL is a boolean, so a failure can never print either (D-224).
beforeEach(() => {
  vi.stubEnv("VITE_CARTO_API_KEY", "");
});
afterEach(() => {
  vi.unstubAllEnvs();
});

describe("configuredTileKey", () => {
  it.each([
    ["", null],
    ["   ", null],
    [" abc ", "abc"],
  ])("explicit argument %j", (raw, expected) => {
    expect(configuredTileKey(raw) === expected).toBe(true);
  });

  it("blank env gives null", () => {
    expect(configuredTileKey() === null).toBe(true);
  });

  it("reads the env at call time", () => {
    vi.stubEnv("VITE_CARTO_API_KEY", "planted-test-key");
    expect(configuredTileKey() === "planted-test-key").toBe(true);
  });
});

describe("tileUrl", () => {
  it("substitutes the key, encoded, and keeps Leaflet's placeholders", () => {
    const url = tileUrl("a b/c");
    expect(url === TILE_URL_TEMPLATE.replace("{key}", "a%20b%2Fc")).toBe(true);
    expect(url.includes("{key}")).toBe(false);
    for (const p of ["{s}", "{z}", "{x}", "{y}", "{r}"]) {
      expect(url.includes(p)).toBe(true);
    }
  });

  it("the template carries the placeholder exactly once", () => {
    expect(TILE_URL_TEMPLATE.split("?key={key}").length === 2).toBe(true);
  });
});

describe("constants", () => {
  it("attribution holds exactly the two anchors", () => {
    const doc = new DOMParser().parseFromString(TILE_ATTRIBUTION, "text/html");
    const anchors = Array.from(doc.querySelectorAll("a")).map((a) => a.textContent);
    expect(anchors.length === 2).toBe(true);
    expect(anchors[0] === "OpenStreetMap").toBe(true);
    expect(anchors[1] === "CARTO").toBe(true);
  });

  it("subdomains, zoom and referrer policy", () => {
    expect(TILE_SUBDOMAINS).toBe("abcd");
    expect(TILE_MAX_ZOOM).toBe(20);
    expect(TILE_REFERRER_POLICY).toBe("no-referrer");
  });
});

describe("watchTileHealth", () => {
  it("reports failed on a tileerror, ok only after a clean cycle, and detaches", () => {
    const layer = tileLayer(tileUrl("planted-test-key"));
    const onChange = vi.fn();
    const detach = watchTileHealth(layer, onChange);

    layer.fire("loading");
    layer.fire("tileerror", {});
    expect(onChange.mock.calls.some((c) => c[0] === "failed")).toBe(true);

    layer.fire("load");
    expect(onChange.mock.calls.some((c) => c[0] === "ok")).toBe(false);

    layer.fire("loading");
    layer.fire("load");
    expect(onChange.mock.calls.some((c) => c[0] === "ok")).toBe(true);

    const calls = onChange.mock.calls.length;
    detach();
    layer.fire("loading");
    layer.fire("tileerror", {});
    layer.fire("load");
    expect(onChange.mock.calls.length === calls).toBe(true);
  });
});
