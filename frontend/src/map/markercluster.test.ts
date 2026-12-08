import { FeatureGroup, Marker } from "leaflet";
import { MarkerCluster, MarkerClusterGroup } from "leaflet.markercluster";
import { describe, expect, it } from "vitest";
import dtsSource from "./markercluster.d.ts?raw";
// Side effect under test: RouteMapCanvas sets MarkerCluster.prototype.options.keyboard = false
// at module load (R-10-3).
import "./RouteMapCanvas";

/**
 * Import-form smoke rows (D-237, Phase 10 research Pattern 1): the plugin's own module
 * resolves under vitest to the same class the plugin writes onto the global L.
 */
const stripComments = (s: string) => s.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "");
const SCHEMES = [["http", "://"].join(""), ["https", "://"].join("")];
const FACTORY = ["marker", "ClusterGroup"].join("");

describe("leaflet.markercluster import form", () => {
  it("exports both classes as functions", () => {
    expect(typeof MarkerClusterGroup).toBe("function");
    expect(typeof MarkerCluster).toBe("function");
  });

  it("is the same class the plugin writes onto the global L", () => {
    const g = (window as unknown as { L: { MarkerClusterGroup: unknown } }).L;
    expect(MarkerClusterGroup).toBe(g.MarkerClusterGroup);
  });

  it("builds a FeatureGroup", () => {
    expect(new MarkerClusterGroup()).toBeInstanceOf(FeatureGroup);
  });

  it("RouteMapCanvas turns keyboard off on MarkerCluster only, and the non-animated class inherits it", () => {
    // MarkerCluster's options inherit from Marker's (Class.extend uses Util.create), which is
    // why the flag is set on MarkerCluster's own options and not on Marker's.
    expect(Object.getPrototypeOf(MarkerCluster.prototype.options)).toBe(Marker.prototype.options);
    expect(Object.prototype.hasOwnProperty.call(MarkerCluster.prototype.options, "keyboard")).toBe(true);
    expect(MarkerCluster.prototype.options.keyboard).toBe(false);
    expect(Marker.prototype.options.keyboard).toBe(true);
    // animate: false builds L.MarkerClusterNonAnimated, which must see the flag through its chain.
    const g = (window as unknown as { L: { MarkerClusterNonAnimated: { prototype: { options: { keyboard?: boolean } } } } }).L;
    expect(g.MarkerClusterNonAnimated.prototype.options.keyboard).toBe(false);
  });

  it("augmentation source: one declare block, no URL, no factory spelling", () => {
    const code = stripComments(dtsSource);
    expect(code.split('declare module "leaflet.markercluster"').length - 1).toBe(1);
    expect(SCHEMES.some((n) => code.includes(n))).toBe(false);
    expect(code.includes(FACTORY)).toBe(false);
    expect(`x ${FACTORY}() y`.includes(FACTORY)).toBe(true);
  });
});
