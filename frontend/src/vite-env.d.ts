/**
 * Ambient module declarations for Vite's asset-query imports.
 *
 * Only `?raw` is declared, and only for CSS. A plain side-effect import of a stylesheet
 * (`import "./Button.css";`) already typechecks without any declaration, so adding a
 * blanket `declare module "*.css"` would be noise that also weakens the checker.
 *
 * WHY THIS EXISTS. `CollectorBadge.test.tsx` asserts on the CSS declarations themselves,
 * because jsdom does not apply an imported stylesheet and a `getComputedStyle`
 * assertion there would examine nothing. Reading the file with `node:fs` was the first
 * attempt and was abandoned: `@types/node` is not a dependency of this project, so
 * `node:fs`, `node:path` and `process` all fail `tsc --noEmit` with TS2307/TS2591, and
 * adding a type package to satisfy a test is a heavier change than declaring the one
 * import form Vite already supports. `?raw` also has the property `node:fs` lacked --
 * the path is resolved by the bundler relative to the importing module, so it cannot
 * drift with the runner's working directory.
 */

declare module "*.css?raw" {
  const content: string;
  export default content;
}

/**
 * `?raw` on a module's SOURCE, added in plan 05-12 for exactly one use: `App.test.tsx`
 * reads `main.tsx` as text to assert it mounts the router under `basename="/app"`.
 * That string is a cross-language contract with `backend/app.py::SPA_PREFIX` (D-18)
 * and cannot be observed by rendering — `main.tsx` has module side effects, so
 * importing it would create a second React root during the test run. The plan states
 * the criterion as a grep; a test that fails with the file's name and the missing
 * string is the same check where the rest of the checks live.
 */
declare module "*.tsx?raw" {
  const content: string;
  export default content;
}

/**
 * `?raw` on a plain `.ts` module's SOURCE, added in plan 07.1-02 for one use:
 * `format/networkDetail.test.ts` slices `uptimeFigure`'s body out of its module text to
 * prove it never calls `Math.round` or `Math.ceil` (D-141: an uptime is floored, never
 * overstated), the same census `tierText`'s ceiling is held to.
 */
declare module "*.ts?raw" {
  const content: string;
  export default content;
}

/**
 * `import.meta.glob`, declared narrowly for the ONE form this project uses.
 *
 * Added in plan 06-05 for `components/Refusal.test.tsx`'s T-06-13 scan, which reads every
 * file under `src/` as text to prove no house apology reaches the frontend. `vite/client`
 * would supply this and much else; `tsconfig.json` pins `types` to `["vitest/globals"]`
 * on purpose, so the one signature is declared here instead of widening that list.
 *
 * Only the eager `?raw`/`default` shape is declared. A lazy glob returns loader thunks and
 * nothing here wants them; declaring the overload anyway would type a call no reader can
 * point at.
 */
interface ImportMeta {
  glob(
    pattern: string,
    options: { query: "?raw"; eager: true; import: "default" },
  ): Record<string, string>;
}

/**
 * `import.meta.env`, declared narrowly for the ONE variable this project reads.
 *
 * Phase 08, D-220: the CARTO key is build-time configuration read by `map/tiles.ts` only.
 * It is declared here rather than by adding `vite/client` to `types`, for the same reason
 * the glob is declared above. The names `ImportMetaEnv` / `env` are Vite's own, so a later
 * `vite/client` reference merges instead of conflicting.
 */
interface ImportMetaEnv {
  readonly VITE_CARTO_API_KEY?: string;
  /** Vite sets it; read by ComparabilityBlock for its dev-only unknown-kind warning (D-471). */
  readonly DEV?: boolean;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
