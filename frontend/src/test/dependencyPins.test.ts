/**
 * Supply-chain pins for the clustering plugin (D-237).
 *
 * Phase 10 research ran a lockfile dry run: installing the two packages adds exactly two
 * lock entries and nothing else. These rows keep that shape from drifting: exact versions
 * (no range prefix), the policy sentence, sha512 integrity, and no install script on
 * either new entry.
 */
import { describe, expect, it } from "vitest";
import pkg from "../../package.json";
import lock from "../../package-lock.json";

const EXACT = /^\d+\.\d+\.\d+$/;
const PLUGIN = "leaflet.markercluster";
const TYPES = "@types/leaflet.markercluster";

const POLICY_SENTENCE =
  "leaflet.markercluster is pinned exactly to 1.5.3 (published 2021-10-18, the latest release; peer leaflet ^1.3.1) and @types/leaflet.markercluster to 1.5.6 (2025-09-03; it depends on @types/leaflet ^1.9, satisfied by the pinned 1.9.22). The plugin writes to the global L that Leaflet 1.x sets, which is why the map stays on the 1.x line; it is imported from its own module, never as a Leaflet named export (Phase 10 research: that form is undefined in the production bundle).";

type Entry = {
  version?: string;
  dev?: boolean;
  hasInstallScript?: boolean;
  integrity?: string;
  peerDependencies?: Record<string, string>;
};
const packages = lock.packages as unknown as Record<string, Entry & {
  dependencies?: Record<string, string>;
  devDependencies?: Record<string, string>;
}>;
const deps = pkg.dependencies as Record<string, string>;
const devDeps = pkg.devDependencies as Record<string, string>;

describe("dependency pins (D-237)", () => {
  it("pins the plugin and its types exactly, each in its own section", () => {
    expect(deps[PLUGIN]).toBe("1.5.3");
    expect(devDeps[TYPES]).toBe("1.5.6");
    expect(devDeps[PLUGIN]).toBeUndefined();
    expect(deps[TYPES]).toBeUndefined();
  });

  it("keeps leaflet and its types exact too", () => {
    for (const v of [deps[PLUGIN], devDeps[TYPES], deps["leaflet"], devDeps["@types/leaflet"]]) {
      expect(v).toMatch(EXACT);
    }
  });

  it("positive control: a ranged version fails the exact check", () => {
    expect("^1.5.3").not.toMatch(EXACT);
    expect("~1.5.3").not.toMatch(EXACT);
  });

  it("extends the version policy with the D-237 sentence and keeps the old tail", () => {
    const policy = (pkg as unknown as { prowlVersionPolicy: string }).prowlVersionPolicy;
    expect(policy).toContain(POLICY_SENTENCE);
    expect(policy).toContain("so the map stays on the 1.x line.");
    expect(policy.endsWith(POLICY_SENTENCE)).toBe(true);
  });

  it("lock entries carry the pinned versions, dev flag, no install script, sha512", () => {
    const plugin = packages[`node_modules/${PLUGIN}`];
    const types = packages[`node_modules/${TYPES}`];
    expect(plugin.version).toBe("1.5.3");
    expect(plugin.dev).toBeUndefined();
    expect(types.version).toBe("1.5.6");
    expect(types.dev).toBe(true);
    expect(plugin.hasInstallScript).toBeUndefined();
    expect(types.hasInstallScript).toBeUndefined();
    expect(plugin.integrity).toMatch(/^sha512-/);
    expect(types.integrity).toMatch(/^sha512-/);
  });

  it("lock root lists both names with the same exact versions", () => {
    const root = packages[""];
    expect(root.dependencies?.[PLUGIN]).toBe("1.5.3");
    expect(root.devDependencies?.[TYPES]).toBe("1.5.6");
  });

  it("plugin peer range and the resolved leaflet agree", () => {
    expect(packages[`node_modules/${PLUGIN}`].peerDependencies?.leaflet).toBe("^1.3.1");
    expect(packages["node_modules/leaflet"].version).toBe("1.9.4");
  });
});
