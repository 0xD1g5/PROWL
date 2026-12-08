/**
 * Session-key link census (D-403, research Pitfall 2, T-17-96, T-17-97, T-17-103).
 *
 * D-403: every link the app generates carries `?k=<session_key>`, so a bookmark outlives
 * the session it names and cannot silently resolve to a reused id. The only builder that
 * writes a `/sessions/${...}` router path is `format/crossView.ts`; a future link builder
 * that forgets the key must fail the build, which is what this census does over the
 * comment-stripped application source.
 *
 * Checks:
 *   1. the template path segment appears only in crossView.ts and under API_FETCH_EXEMPT;
 *   2. every `setSearchParams(` call in routes/NetworkTable.tsx and routes/RouteMap.tsx
 *      passes `withSessionKey(` as its first argument;
 *   2b. no non-test call of sessionUrl / sessionViewHref / withSessionKey passes a literal
 *      null key (the key must come from a variable the caller derived);
 *   3. anti-vacuity counts, so none of the above passes by scanning nothing;
 *   4. a positive control over planted in-memory source.
 *
 * WHY src/api/ IS EXEMPT (declared, not silently skipped): its `/sessions/${...}`
 * templates are JSON API fetch paths handed to getJson / sendJson. They are never a
 * router `to=`, `<Navigate to>` or `navigate(...)` target, so they never become a
 * bookmark. Pages are key-checked by the SessionLinkGate (17-20), and every write carries
 * its key to the server, which verifies it.
 *
 * The planted strings are assembled from fragments so this file holds no live match.
 */

import { describe, expect, it } from "vitest";

import { stripComments } from "./stripComments.ts";

const SOURCES = import.meta.glob("../**/*.{ts,tsx}", {
  query: "?raw",
  eager: true,
  import: "default",
});

/** Declared exemption: JSON API fetch paths, never router link targets (see header). */
const API_FETCH_EXEMPT = ["api/"];
const BUILDER = "format/crossView.ts";
const TEMPLATE = "/sessions/" + "${";
/** A string or template literal that opens with a compare router path (Phase 19, D-456). */
// Ledger (19-07, narrowed by the wave-2 gate): the server reads `/compare/networks` and
// `/compare/map` in api/queries.ts are exempt by FILE (API_FETCH_EXEMPT), never by path,
// because `/compare/map` is also the comparison map's router path (D-456) and a path
// exclusion would let a hand-built map link through.
const COMPARE_PATH = /["'`]\/compare/;

/** App source keyed relative to src/: not a test file and not under src/test/. */
const NON_TEST: Record<string, string> = Object.fromEntries(
  Object.entries(SOURCES)
    .map(([path, text]) => [path.replace(/^\.\.\//, ""), text as string] as const)
    .filter(([rel]) => !rel.includes(".test.") && !rel.startsWith("test/"))
    .map(([rel, text]) => [rel, stripComments(text)]),
);

const isExempt = (rel: string) => API_FETCH_EXEMPT.some((prefix) => rel.startsWith(prefix));

/** Files holding the router-path template outside the builder and the declared exemption. */
function templateOffenders(files: Record<string, string>): string[] {
  return Object.entries(files)
    .filter(([rel, text]) => text.includes(TEMPLATE) && rel !== BUILDER && !isExempt(rel))
    .map(([rel]) => rel);
}

/** Files building a `/compare` path outside the builder (compareUrl owns them, D-456). */
/**
 * 19-19: the route table declares the two compare patterns. `App.tsx` is exempt by FILE and
 * only for those two exact `<Route path="...">` attributes (removed before scanning), so a
 * hand-built `/compare` link added to App.tsx is still an offender.
 */
const ROUTE_TABLE = "App.tsx";
const ROUTE_DECLARATION = /\bpath="\/compare(?:\/map)?"/g;
/**
 * 19-20: AppShell matches (never builds) the comparison map route to give it the viewport-fill
 * modifiers. Exempt by FILE and only for that one exact `useMatch` call, removed before scanning.
 * D-773 (29-25, N-06): widened by exactly one more call, `useMatch("/compare/*")`, which gives
 * Sessions its active state on the comparison routes. A bare "/compare" match is not exempt.
 */
const SHELL_FILE = "components/AppShell.tsx";
const SHELL_MATCH = /\buseMatch\("\/compare(?:\/map|\/\*)"\)/g;

function compareOffenders(files: Record<string, string>): string[] {
  return Object.entries(files)
    .filter(([rel, text]) => {
      const scanned =
        rel === ROUTE_TABLE
          ? text.replace(ROUTE_DECLARATION, "")
          : rel === SHELL_FILE
            ? text.replace(SHELL_MATCH, "")
            : text;
      return COMPARE_PATH.test(scanned) && rel !== BUILDER && !isExempt(rel);
    })
    .map(([rel]) => rel);
}

/** The text between the balanced parentheses opening at `open` (index of "("). */
function balanced(text: string, open: number): string {
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    if (text[i] === "(") depth++;
    else if (text[i] === ")" && --depth === 0) return text.slice(open + 1, i);
  }
  return text.slice(open + 1);
}

/** Top-level comma split (ignores commas nested in (), [] and {}). */
function topLevelArgs(args: string): string[] {
  const out: string[] = [];
  let depth = 0;
  let cur = "";
  for (const c of args) {
    if ("([{".includes(c)) depth++;
    else if (")]}".includes(c)) depth--;
    if (c === "," && depth === 0) {
      out.push(cur);
      cur = "";
    } else cur += c;
  }
  if (cur.trim() !== "") out.push(cur);
  return out.map((a) => a.trim());
}

function callsOf(text: string, name: string): string[] {
  const out: string[] = [];
  const re = new RegExp(`(?<![\\w.])${name}\\(`, "g");
  for (const m of text.matchAll(re)) {
    const start = m.index ?? 0;
    // A declaration (`function sessionUrl(`) is not a call.
    if (/function\s+$/.test(text.slice(Math.max(0, start - 12), start))) continue;
    out.push(balanced(text, start + m[0].length - 1));
  }
  return out;
}

/** Every call of the three link builders that passes a literal null key. */
function literalNullKeyCalls(files: Record<string, string>): string[] {
  const hits: string[] = [];
  for (const [rel, text] of Object.entries(files)) {
    for (const args of callsOf(text, "sessionViewHref")) {
      if (/\bkey:\s*null\b/.test(args)) hits.push(`${rel}: sessionViewHref(${args.trim()})`);
    }
    for (const name of ["sessionUrl", "withSessionKey"]) {
      for (const args of callsOf(text, name)) {
        const parts = topLevelArgs(args);
        if (parts[parts.length - 1] === "null") hits.push(`${rel}: ${name}(${args.trim()})`);
      }
    }
  }
  return hits;
}

/** setSearchParams( calls whose first argument is not a withSessionKey( call. */
function unkeyedSetSearchParams(text: string): string[] {
  return callsOf(text, "setSearchParams")
    .map((args) => topLevelArgs(args)[0] ?? "")
    .filter((first) => !first.startsWith("withSessionKey("));
}

describe("session key link census (D-403)", () => {
  it("only crossView builds a /sessions/ router template outside the declared API exemption", () => {
    expect(templateOffenders(NON_TEST)).toEqual([]);
  });

  it("only crossView builds a /compare router path (D-456)", () => {
    expect(compareOffenders(NON_TEST)).toEqual([]);
    expect(COMPARE_PATH.test(NON_TEST[BUILDER])).toBe(true);
  });

  it("D-773: AppShell may match /compare/* but a built /compare/* link or a bare /compare match still fails", () => {
    const shell = "components/AppShell.tsx";
    const matchCall = 'const on = useMatch("/compare/*") !== null;';
    expect(compareOffenders({ [shell]: matchCall })).toEqual([]);
    expect(compareOffenders({ [shell]: 'const on = useMatch("/compare/map") !== null;' })).toEqual([]);
    // Planted offenders: a hand-built link string, and a bare match, in the exempt file.
    expect(compareOffenders({ [shell]: matchCall + '\nconst to = "/compare/*";' })).toEqual([shell]);
    expect(compareOffenders({ [shell]: matchCall + '\n<Link to="/compare/*" />' })).toEqual([shell]);
    expect(compareOffenders({ [shell]: 'const on = useMatch("/compare") !== null;' })).toEqual([shell]);
    // The exemption is by file: the same call elsewhere is an offender.
    expect(compareOffenders({ "components/Other.tsx": matchCall })).toEqual(["components/Other.tsx"]);
  });

  it("the keyed URL writers pass withSessionKey( to setSearchParams( first", () => {
    for (const rel of ["routes/NetworkTable.tsx", "routes/RouteMap.tsx"]) {
      expect(NON_TEST[rel], `${rel} is scanned`).toBeDefined();
      expect(unkeyedSetSearchParams(NON_TEST[rel]), rel).toEqual([]);
    }
  });

  it("no non-test link-builder call passes a literal null key", () => {
    expect(literalNullKeyCalls(NON_TEST)).toEqual([]);
  });

  it("anti-vacuity: the builder, the exemption and the writers are all really scanned", () => {
    expect(NON_TEST[BUILDER]).toContain(TEMPLATE);
    const apiTemplates = Object.entries(NON_TEST)
      .filter(([rel]) => isExempt(rel))
      .reduce((n, [, text]) => n + text.split(TEMPLATE).length - 1, 0);
    expect(apiTemplates).toBeGreaterThanOrEqual(5);
    // The exemption matches exactly one directory, so it cannot grow silently.
    expect(API_FETCH_EXEMPT).toEqual(["api/"]);
    for (const rel of ["routes/NetworkTable.tsx", "routes/RouteMap.tsx"]) {
      expect(callsOf(NON_TEST[rel], "setSearchParams").length, rel).toBeGreaterThanOrEqual(1);
    }
    const allCalls = Object.values(NON_TEST).reduce(
      (n, text) =>
        n +
        callsOf(text, "sessionUrl").length +
        callsOf(text, "sessionViewHref").length +
        callsOf(text, "withSessionKey").length,
      0,
    );
    expect(allCalls).toBeGreaterThanOrEqual(10);
  });

  it("positive control: planted offenders are reported, planted good source is not", () => {
    const rawTemplate = "const to = `/sessions/" + "${id}/map`;";
    const planted: Record<string, string> = {
      "components/Raw.tsx": rawTemplate,
      "api/fetch.ts": rawTemplate,
      "components/Good.tsx": "const to = " + 'sessionUrl(1, "networks", q, sessionKey);',
    };
    expect(templateOffenders(planted)).toEqual(["components/Raw.tsx"]);

    expect(unkeyedSetSearchParams("setSearchParams(params, { replace: true });")).toHaveLength(1);
    expect(
      unkeyedSetSearchParams("setSearchParams(withSessionKey(p, sessionKey), { replace });"),
    ).toEqual([]);

    const rawCompare = "const to = '/compare" + "?k=a';";
    expect(compareOffenders({ "components/X.tsx": rawCompare, [BUILDER]: rawCompare })).toEqual([
      "components/X.tsx",
    ]);

    const decl = '<Route path="/compare' + '/map" />';
    expect(compareOffenders({ "App.tsx": decl })).toEqual([]);
    expect(compareOffenders({ "App.tsx": decl + " to='/compare" + "?k=a'" })).toEqual(["App.tsx"]);

    const apiRead = "getJson('/compare" + "/map?x');";
    expect(compareOffenders({ "api/X.ts": apiRead })).toEqual([]);
    // The same text outside api/ is a hand-built map router path and stays an offender.
    expect(compareOffenders({ "components/X.tsx": apiRead })).toEqual(["components/X.tsx"]);

    const badView = "sessionViewHref(1, " + '"map", { hideSelf: false, key: ' + "null });";
    const badUrl = "sessionUrl(1, " + '"networks", q, ' + "null);";
    const goodUrl = "sessionUrl(1, " + '"networks", q, sessionKey);';
    expect(literalNullKeyCalls({ "a.tsx": badView })).toHaveLength(1);
    expect(literalNullKeyCalls({ "b.tsx": badUrl })).toHaveLength(1);
    expect(literalNullKeyCalls({ "c.tsx": goodUrl })).toEqual([]);
  });
});
