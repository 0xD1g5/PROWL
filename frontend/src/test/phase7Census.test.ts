/**
 * Phase 7 confinement censuses (07-09; T-07-32, T-07-33, T-07-34).
 *
 * Three properties that are invisible in the DOM when broken, and so are checked over the
 * SOURCE, comment-stripped:
 *
 *   1. the probe-reveal query parameter is spelled in exactly one place, `api/queries.ts`
 *      (a second spelling is a second reveal site nobody purges — D-125);
 *   2. browser storage is touched only by `hooks/useProbeDisclosure.ts` and
 *      `hooks/useTheme.ts`, and only local storage (D-102, D-124, G1-2: one key each);
 *   3. React's raw-HTML prop appears nowhere in `frontend/src`, tests included (every
 *      wire string is attacker-authored; text children are the only rendering path).
 *
 * WHY STRIPPED, AND WHY STRING-AWARE. The standing rule from Phase 6 (`06-VALIDATION.md`):
 * an absence criterion is evaluated on comment-stripped source, because the prose that
 * FORBIDS a construct names it, and a census reddened by its own explanation can only be
 * satisfied by deleting that explanation. But a naive block-comment regex is worse than no
 * stripping: a block-comment opener inside a STRING, with a real comment after it, makes a
 * naive strip delete all the code in between, and the census silently scans LESS. (The
 * glob literal below only gets MANGLED by a naive strip, not swallowed -- measured; the
 * swallowing shape lives in `stripSwallowFixture.ts`.) `stripComments` is a left-to-right
 * scanner that only recognises comment openers in code, and rows (5) and (6) prove it.
 *
 * WHY `import.meta.glob`: the one declared form (`src/vite-env.d.ts`); `@types/node` is not
 * a dependency, see `Refusal.test.tsx`'s census for the recorded attempt.
 *
 * The forbidden tokens are assembled from fragments so this file is not itself a hit.
 */

import { describe, expect, it } from "vitest";

import { stripComments } from "./stripComments.ts";

/** Every source file under `src/`, as text. `../` from here is `src/`. */
const SOURCES = import.meta.glob("../**/*.{ts,tsx,css}", {
  query: "?raw",
  eager: true,
  import: "default",
});

const REVEAL = ["reveal", "probes"].join("_");
const LOCAL_STORAGE = ["local", "Storage"].join("");
const SESSION_STORAGE = ["session", "Storage"].join("");
const RAW_HTML = ["dangerously", "Set", "Inner", "HTML"].join("");

const PATHS = Object.keys(SOURCES);
const STRIPPED: Record<string, string> = Object.fromEntries(
  PATHS.map((path) => [path, stripComments(SOURCES[path])]),
);

/**
 * Application source: not a test file and not under `src/test/`. MEASURED: the glob keys
 * files in this module's OWN directory as `./name`, not `../test/name`, so both spellings
 * of `src/test/` are excluded.
 */
function isNonTest(path: string): boolean {
  return (
    !path.includes(".test.") && !path.startsWith("../test/") && !path.startsWith("./")
  );
}

/**
 * The swallow fixture's key (see `stripSwallowFixture.ts` for why it is a separate file).
 * MEASURED: Vite's glob EXCLUDES the importing module, so this census never scans itself;
 * the fixture is a sibling the glob does reach.
 */
const FIXTURE = "./stripSwallowFixture.ts";
const NON_TEST = PATHS.filter(isNonTest);

/** Occurrences of `needle` in `text`. */
function occurrences(text: string, needle: string): number {
  return text.split(needle).length - 1;
}

/** Every scanned path whose STRIPPED text contains `needle`, with its count. */
function hitsIn(paths: string[], needle: string): Record<string, number> {
  return Object.fromEntries(
    paths
      .map((path) => [path, occurrences(STRIPPED[path], needle)] as const)
      .filter(([, n]) => n > 0),
  );
}

describe("Phase 7 confinement censuses (T-07-32..T-07-34)", () => {
  it("scans every extension (per-extension floors, measured)", () => {
    // Floors MEASURED at 07-09 (the glob excludes this file; the fixture is counted) and
    // set AT the measured value: 42 `.tsx`, 29 `.ts`, 23 `.css`. Raise deliberately; never lower one to make a run pass.
    const count = (ext: string) => PATHS.filter((p) => p.endsWith(ext)).length;
    expect(count(".tsx"), "too few .tsx files were scanned").toBeGreaterThanOrEqual(42);
    expect(count(".ts"), "too few .ts files were scanned").toBeGreaterThanOrEqual(29);
    expect(count(".css"), "too few .css files were scanned").toBeGreaterThanOrEqual(23);
    // The partition has both halves.
    expect(NON_TEST.length).toBeGreaterThan(0);
    expect(NON_TEST.length).toBeLessThan(PATHS.length);
    expect(NON_TEST).not.toContain(FIXTURE);
  });

  it("(1) the reveal parameter is spelled once, in api/queries.ts, among application sources", () => {
    expect(hitsIn(NON_TEST, REVEAL)).toEqual({ "../api/queries.ts": 1 });
  });

  it("(2) local storage is reached only from hooks/useProbeDisclosure.ts and hooks/useTheme.ts; session storage nowhere", () => {
    expect(Object.keys(hitsIn(NON_TEST, LOCAL_STORAGE)).sort()).toEqual([
      "../hooks/useProbeDisclosure.ts",
      "../hooks/useTheme.ts",
    ]);
    expect(hitsIn(NON_TEST, SESSION_STORAGE)).toEqual({});
  });

  it("(3) the raw-HTML prop appears in no file under src, tests included", () => {
    expect(hitsIn(PATHS, RAW_HTML)).toEqual({});
  });

  it("(4) anti-vacuity: the two sanctioned files are in the scan, and strings survive stripping", () => {
    expect(PATHS).toContain("../api/queries.ts");
    expect(PATHS).toContain("../hooks/useProbeDisclosure.ts");
    expect(PATHS).toContain("../hooks/useTheme.ts");
    // The positive halves of rows (1) and (2): the tokens ARE found where they belong.
    expect(occurrences(STRIPPED["../api/queries.ts"], REVEAL)).toBe(1);
    expect(
      occurrences(STRIPPED["../hooks/useProbeDisclosure.ts"], LOCAL_STORAGE),
    ).toBeGreaterThan(0);
    expect(occurrences(STRIPPED["../hooks/useTheme.ts"], LOCAL_STORAGE)).toBeGreaterThan(0);
    const kept = stripComments('const a = "x"; // c');
    expect(kept).toContain('"x"');
    expect(kept.trim()).toBe('const a = "x";');
  });

  it("(5) the stripper is string-aware: no comment opener inside a string opens a comment", () => {
    const inString = stripComments('"a/*b"; x');
    expect(inString).toContain('"a/*b"');
    expect(inString).toContain("x");
    expect(stripComments("'../**/*.{ts,tsx,css}'; y")).toContain("y");
    // Not an http(s) scheme: tests/test_frontend_is_offline.py scans raw source for those.
    expect(stripComments('"ftp://h"; z')).toContain("z");
    const block = stripComments("a /* c */ b");
    expect(block).toContain("a");
    expect(block).toContain("b");
    expect(block).not.toContain("c");
    // JSX comment form.
    expect(stripComments("<p>{/* note */}text</p>")).toBe("<p>{}text</p>");
    // Strings are kept VERBATIM, not merely "something after them survives": a naive
    // strip turns the glob literal into `'..*.{ts,tsx,css}'`.
    const glob = "'../**/*.{ts,tsx,css}'; y";
    expect(stripComments(glob)).toBe(glob);
    // An opener in a string followed by a real comment: the code between survives.
    const between = stripComments('f("a/*b"); keep(); /* real */ z');
    expect(between).toBe('f("a/*b"); keep();  z');
    // And the same shape in a real, scanned file.
    expect(SOURCES[FIXTURE]).toContain('OPENER_IN_STRING = "a /* not a comment";');
    expect(STRIPPED[FIXTURE]).toContain(
      'export const SURVIVES_STRIPPING = "the statement between must survive";',
    );
  });

  it("(6) stripping never swallows a file: every statement line survives, in every file", () => {
    /*
     * The non-narrowing control for row (3). A false comment opener deletes CODE, so the
     * check is over statement lines: a trimmed line ending in `;`, `{` or `}` that holds no
     * comment token and does not start with `*`. Each must appear verbatim in its file's
     * stripped text. MEASURED at 07-09: 9,299 such lines across the tree, 0 missing.
     *
     * The plan's first form -- stripped length >= 50% of raw -- was MEASURED unusable: this
     * codebase is comment-dense and correctly stripped files run as low as 6%
     * (`components/UnknownValue.css`), so the "expected empty" exemption set would have
     * held most of the tree. Statement-line retention keeps the intent (a swallow reddens a
     * row) without failing correct, well-documented code.
     */
    const EXEMPT = new Set<string>([]); // MEASURED at 07-09: empty.
    const statements = (raw: string) =>
      raw
        .split("\n")
        .map((line) => line.trim())
        .filter(
          (line) =>
            /[;{}]$/.test(line) &&
            !line.startsWith("*") &&
            !["//", "/*", "*/"].some((token) => line.includes(token)),
        );

    for (const named of ["../components/Refusal.test.tsx", FIXTURE]) {
      expect(PATHS, `${named} is not in the scan`).toContain(named);
      expect(EXEMPT.has(named), `${named} must not be exempted`).toBe(false);
      expect(
        statements(SOURCES[named]).length,
        `${named} has no statement lines`,
      ).toBeGreaterThan(0);
    }

    let checked = 0;
    const lost: string[] = [];
    for (const path of PATHS) {
      if (EXEMPT.has(path)) continue;
      for (const line of statements(SOURCES[path])) {
        checked++;
        if (!STRIPPED[path].includes(line)) lost.push(`${path} :: ${line}`);
      }
    }
    expect(checked, "too few statement lines checked").toBeGreaterThanOrEqual(9000);
    expect(lost).toEqual([]);
  });
});

/**
 * (8) Phase 8's text-only popup and payload rules (D-214, D-80), evaluated on
 * comment-stripped application source like rows 1-3. A string popup, a tooltip, an HTML
 * sink or a GeoJSON layer would reopen the ESSID XSS boundary; the one `setContent` call
 * is handed a DOM node; there is no icon marker of our own. Phase 10 (D-245) amends this
 * openly: the cluster marks are plugin Marker subclasses whose only icon is our DOM-node
 * divIcon (see 8c, 8e and 8f). Every negative half has a positive half.
 */
const BIND_POPUP = ["bind", "Popup("].join("");
const BIND_TOOLTIP = ["bind", "Tooltip("].join("");
const INNER_HTML = ["inner", "HTML"].join("");
const OUTER_HTML = ["outer", "HTML"].join("");
const INSERT_ADJACENT = ["insertAdjacent", "HTML"].join("");
const GEOJSON_LAYER = ["geo", "JSON("].join("");
const SET_CONTENT = [".set", "Content("].join("");
const CANVAS = "../map/RouteMapCanvas.tsx";

describe("Phase 8 map censuses (D-214, D-80)", () => {
  it("(8a) no HTML sink and no string popup in application source", () => {
    for (const token of [
      BIND_POPUP,
      BIND_TOOLTIP,
      INNER_HTML,
      OUTER_HTML,
      INSERT_ADJACENT,
      GEOJSON_LAYER,
    ]) {
      expect(hitsIn(NON_TEST, token), `${token} in application source`).toEqual({});
    }
  });

  it("(8b) setContent is called once, in the canvas, with a node", () => {
    expect(hitsIn(NON_TEST, SET_CONTENT)).toEqual({ [CANVAS]: 1 });
    const text = STRIPPED[CANVAS];
    expect(text.match(/\.setContent\(\s*[A-Za-z_$]/g) ?? []).toHaveLength(1);
    expect(text.match(/\.setContent\(\s*['"\x60]/g) ?? []).toHaveLength(0);
  });

  it("(8c) no icon marker of our own; the cluster group is the plugin class", () => {
    const all = NON_TEST.map((path) => STRIPPED[path]).join("\n");
    expect(all.match(/(?<![A-Za-z])marker\(/g) ?? []).toHaveLength(0);
    // Positive half: the scan sees Leaflet calls.
    expect(occurrences(STRIPPED[CANVAS], "circleMarker(")).toBeGreaterThanOrEqual(1);
    // The factory spelling typechecks and passes vitest but is undefined in the production
    // bundle, so only the class from the plugin module may be used.
    const FACTORY = ["marker", "ClusterGroup"].join("");
    expect(hitsIn(NON_TEST, FACTORY)).toEqual({});
    expect(occurrences(STRIPPED[CANVAS], "new MarkerClusterGroup(")).toBe(1);
    expect(occurrences("L." + FACTORY + "({})", FACTORY)).toBe(1);
  });

  it("(8e) one divIcon, handed a node; iconCreateFunction is supplied", () => {
    const DIV_ICON = ["div", "Icon("].join("");
    expect(hitsIn(NON_TEST, DIV_ICON)).toEqual({ [CANVAS]: 1 });
    const text = STRIPPED[CANVAS];
    expect(text.match(/html:\s*[A-Za-z_$]/g) ?? []).toHaveLength(1);
    expect(text.match(/html:\s*['"\x60]/g) ?? []).toHaveLength(0);
    expect(occurrences(text, "iconCreateFunction")).toBe(1);
    // Positive halves: the string-form pattern sees a planted string, and the node
    // builder is in the scan and builds text with textContent.
    expect("x({ html: \"<b>1</b>\" })".match(/html:\s*['"\x60]/g) ?? []).toHaveLength(1);
    expect(PATHS).toContain("../map/clusterMark.ts");
    expect(occurrences(STRIPPED["../map/clusterMark.ts"], ".textContent")).toBeGreaterThanOrEqual(1);
  });

  it("(8f) the plugin is imported from its module, after leaflet, without its css", () => {
    const text = STRIPPED[CANVAS];
    expect(occurrences(text, 'from "leaflet.markercluster"')).toBe(1);
    expect(text.indexOf('from "leaflet.markercluster"')).toBeGreaterThan(text.indexOf('from "leaflet"'));
    expect(text.indexOf('from "leaflet"')).toBeGreaterThanOrEqual(0);
    expect(hitsIn(NON_TEST, "leaflet.markercluster/dist")).toEqual({});
  });

  it("(8d) anti-vacuity", () => {
    for (const path of [
      CANVAS,
      "../map/tiles.ts",
      "../components/MapPopup.tsx",
      "../routes/RouteMap.tsx",
      "../map/cluster.ts",
      "../map/clusterMark.ts",
      "../map/markercluster.d.ts",
    ]) {
      expect(PATHS, `${path} is not in the scan`).toContain(path);
    }
    expect(occurrences("x." + BIND_POPUP + "y)", BIND_POPUP)).toBe(1);
    expect(occurrences("a." + INNER_HTML + " = b", INNER_HTML)).toBe(1);
    expect(occurrences("a" + SET_CONTENT + "n)", SET_CONTENT)).toBe(1);
    expect(STRIPPED[CANVAS].length).toBeGreaterThan(0);
  });
});
