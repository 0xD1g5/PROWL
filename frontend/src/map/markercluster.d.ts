/**
 * Module augmentation for the clustering plugin's own module.
 *
 * WHY. The plugin's UMD build really exports `MarkerClusterGroup` and `MarkerCluster`
 * (with `__esModule`), but `@types/leaflet.markercluster` only augments the "leaflet"
 * module and declares nothing for "leaflet.markercluster" itself. Importing the
 * class from "leaflet" (the factory function or the namespace member) typechecks and
 * passes vitest, yet is undefined in the Vite production bundle (measured in Phase 10
 * research). So the classes are imported from the plugin module, and this block types
 * that import from the augmented Leaflet namespace.
 *
 * ORDER. Because this file has an import it is a module, so the declare block below
 * is an augmentation and the real @types package still loads. At runtime the plugin
 * module must be imported after a "leaflet" import: its body reads the global L that
 * Leaflet sets.
 */
import type * as L from "leaflet";

declare module "leaflet.markercluster" {
  export const MarkerClusterGroup: typeof L.MarkerClusterGroup;
  export const MarkerCluster: typeof L.MarkerCluster;
}
