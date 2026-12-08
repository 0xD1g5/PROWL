/**
 * `tableState.ts` -- and in particular the phase's HIGHEST-RISK defect.
 *
 * **The trap is asserted with `has`, never with `get`.** `expect(params.get("security"))
 * .toBe("")` passes against the exact defect it is supposed to catch: an empty value
 * IS present, and `get` returning `""` is indistinguishable from the bug. Only
 * `expect(params.has("security")).toBe(false)` separates "omitted" from "sent empty",
 * and those are two different servers' answers -- measured over HTTP and pinned in
 * `tests/test_api_networks.py` by plan 06-04: `security=` is `200 / total: 0`, `band=`
 * the same, `hide_self=` is a `422`, and an OMITTED filter is `200 / total: 3706`.
 *
 * Positive values are read with `getAll` rather than `get`, which is strictly
 * stronger: it also fails a key appended twice.
 *
 * **Every absence claim in this file is preceded, in the same `it`, by an assertion
 * that the subject is non-empty.** `IntegrityBadge.test.tsx:88` records the pattern
 * ("guard the guard"); STATE.md records over twenty instances of the failure it
 * prevents -- a check that runs, returns success, and examined nothing. A
 * `buildNetworksQuery` that returned an empty `URLSearchParams` would satisfy all
 * three `has(...) === false` rows on its own.
 *
 * **The trap is NOT proven by grepping the source.** `api/queries.test.ts:5-12`
 * records why that was retired once already: a grep sees a token and cannot see which
 * call site the token sits in. A `new URLSearchParams({...})` can be absent from the
 * file and the key still be appended empty three lines lower.
 */

import { describe, expect, it } from "vitest";

import { PQC_BUCKETS } from "../table/pqcVocabulary.ts";
import { BANDS, bandLabel } from "../table/vocabulary.ts";

import {
  DEFAULT_HIDE,
  DEFAULT_TABLE_STATE as defaults,
  EMPTY_HIDE,
  buildNetworksQuery,
  filterClause,
  offsetFor,
  pageFromIndex,
  pageIndexOf,
  parseTableState,
  sortDisclosure,
  tableUrlParams,
  toggleHidden,
  type TableState,
} from "./tableState.ts";

const sp = (s: string): URLSearchParams => new URLSearchParams(s);

/** The six parameters the URL and the API spell the same way. */
const SHARED = (s: TableState) => ({
  q: s.q,
  security: s.security,
  band: s.band,
  hideSelf: s.hideSelf,
  sort: s.sort,
  dir: s.dir,
});

describe("parseTableState -- D-82's eight parameters", () => {
  it("applies every default to a clean URL, including R-1's best_power desc", () => {
    expect(parseTableState(sp(""))).toEqual({
      q: "",
      security: null,
      // 07.2 D-162: the PQC filter, null by default and never "".
      pqc: null,
      band: null,
      hideSelf: false,
      // R-1: a CLIENT default that differs from the API's own `bssid asc`, because
      // `bssid` has no column in Phase 6 and `essid asc` opens on 1,254 blank rows.
      sort: "best_power",
      dir: "desc",
      page: 1,
      size: 50,
      // 06.1 D-98: the display-only field. 07.2 D-160: an absent key = the default
      // hidden set, the two opt-in PQC figure columns. 24 (D-581): plus Collector and
      // Kismet type, hidden by default in the session table.
      hide: ["pqc_bits", "pqc_nist", "pmf", "collector", "kismet_type", "mobile"],
    });
  });

  it("reads every parameter back when every parameter is present", () => {
    const s = parseTableState(
      sp("q=NETGEAR&security=open&band=5&hide_self=true&sort=channel&dir=asc&page=3&size=100"),
    );
    expect(s).toEqual({
      q: "NETGEAR",
      security: "open",
      pqc: null,
      band: "5",
      hideSelf: true,
      sort: "channel",
      dir: "asc",
      page: 3,
      size: 100,
      // No `hide` key in the URL: D-160's default hidden set (24: plus the collector pair).
      hide: ["pqc_bits", "pqc_nist", "pmf", "collector", "kismet_type", "mobile"],
    });
  });

  it("folds a hand-edited `security=` to null rather than carrying it to the wire", () => {
    // Pitfall 1, arrived at through the parser instead of through the dropdown. The
    // subject is proven non-empty by `q`, which came from the same query string.
    const s = parseTableState(sp("q=cafe&security=&band="));
    expect(s.q).toBe("cafe");
    expect(s.security).toBeNull();
    expect(s.band).toBeNull();
  });

  it("treats hide_self as on for FastAPI's whole true-set, case-insensitively (IN-06)", () => {
    // IN-06. Only `true` used to count, so a URL composed from the API's vocabulary --
    // which D-82 makes likely, because these URLs are a hand-off artefact -- meant the
    // OPPOSITE of what its author intended, silently and with nothing wrong on screen.
    for (const raw of ["true", "1", "on", "yes", "t", "y", "TRUE", "True", "Y", "ON", "Yes"]) {
      expect(parseTableState(sp(`hide_self=${raw}`)).hideSelf, raw).toBe(true);
    }
  });

  it("treats every other hide_self value, and an absent key, as off (D-94)", () => {
    // D-94's default survives IN-06's widening: the true-set grew, the FALLBACK did not
    // move. `false`/`0`/`off` are the API's false-set and must not be mistaken for
    // "present, therefore on"; `maybe` is unrecognised and is folded rather than carried
    // (see `booleanParam`'s docstring for why it does not travel for a 422 like `?dir=`).
    for (const raw of ["false", "0", "off", "no", "f", "n", "maybe", "", "__proto__", "2"]) {
      expect(parseTableState(sp(`hide_self=${raw}`)).hideSelf, raw).toBe(false);
    }
    expect(parseTableState(sp("")).hideSelf).toBe(false);
  });

  it("widens what is ACCEPTED without changing what is EMITTED (IN-06)", () => {
    // The one direction this fix must NOT move. `hide_self=1` arriving in the URL turns the
    // filter on, and the request it produces still carries the client's own spelling --
    // `hide_self=true` -- because the emitted vocabulary is `buildNetworksQuery`'s contract
    // and no wire value changed. The subject is proven non-vacuous by the parse above it.
    const state = parseTableState(sp("hide_self=1"));
    expect(state.hideSelf).toBe(true);
    expect(buildNetworksQuery(state).getAll("hide_self")).toEqual(["true"]);
  });

  it("parses a size the API would refuse VERBATIM -- no clamp to 200", () => {
    expect(parseTableState(sp("size=500")).size).toBe(500);
  });

  it("parses a page past the end VERBATIM -- R-2's fourth zero surface is reachable", () => {
    expect(parseTableState(sp("page=76")).page).toBe(76);
  });

  it("falls back only when a numeric parameter is not a number at all", () => {
    const s = parseTableState(sp("page=banana&size=12.5"));
    expect(s.page).toBe(1);
    expect(s.size).toBe(50);
  });
});

describe("buildNetworksQuery -- the empty-parameter trap (Pitfall 1, T-06-19)", () => {
  it("omits `security` entirely, because `security=` is a measured 200 with total 0", () => {
    const params = buildNetworksQuery(defaults);
    // Guard the guard: an empty URLSearchParams would satisfy the absence claim below
    // while sending no request parameters at all.
    expect(params.has("sort")).toBe(true);
    expect(params.has("security")).toBe(false);
  });

  it("omits `band` entirely, because `band=` is a measured 200 with total 0", () => {
    const params = buildNetworksQuery(defaults);
    expect(params.has("dir")).toBe(true);
    expect(params.has("band")).toBe(false);
  });

  it("omits `hide_self` entirely, because `hide_self=` is a measured 422", () => {
    const params = buildNetworksQuery(defaults);
    expect(params.has("sort")).toBe(true);
    expect(params.has("hide_self")).toBe(false);
  });

  it("omits `q` when empty and `limit` at the API's own DEFAULT_PAGE_SIZE", () => {
    const params = buildNetworksQuery(defaults);
    expect(params.getAll("sort")).toEqual(["best_power"]);
    expect(params.has("q")).toBe(false);
    expect(params.has("limit")).toBe(false);
    expect(params.has("offset")).toBe(false);
  });

  it("serialises the default state with no key carrying an empty value", () => {
    const params = buildNetworksQuery(defaults);
    const serialised = params.toString();
    // The would-see-it-if-it-were-there control, BEFORE the absence claim: the string
    // is non-empty and carries the two keys that are always sent.
    expect(serialised.length).toBeGreaterThan(0);
    expect(params.has("sort")).toBe(true);
    expect(serialised).not.toMatch(/(^|&)(security|band|hide_self)=/);
  });
});

describe("buildNetworksQuery -- what IS sent", () => {
  it("ALWAYS sends sort and dir, because R-1 differs from the API's bssid asc", () => {
    const params = buildNetworksQuery(defaults);
    expect(params.getAll("sort")).toEqual(["best_power"]);
    expect(params.getAll("dir")).toEqual(["desc"]);
  });

  it("sends a chosen security and still omits the two untouched filters", () => {
    const params = buildNetworksQuery({ ...defaults, security: "open" });
    expect(params.getAll("security")).toEqual(["open"]);
    expect(params.has("band")).toBe(false);
    expect(params.has("hide_self")).toBe(false);
  });

  it("sends hide_self=true when on, and NOTHING when off -- never hide_self=false", () => {
    expect(buildNetworksQuery({ ...defaults, hideSelf: true }).getAll("hide_self")).toEqual([
      "true",
    ]);
    const off = buildNetworksQuery({ ...defaults, hideSelf: false });
    expect(off.has("sort")).toBe(true);
    expect(off.has("hide_self")).toBe(false);
    expect(off.toString()).not.toContain("hide_self");
  });

  it("sends limit only when the size differs from the server's DEFAULT_PAGE_SIZE", () => {
    expect(buildNetworksQuery({ ...defaults, size: 100 }).getAll("limit")).toEqual(["100"]);
    const atDefault = buildNetworksQuery({ ...defaults, size: 50 });
    expect(atDefault.has("sort")).toBe(true);
    expect(atDefault.has("limit")).toBe(false);
  });

  it("sends offset only past page 1", () => {
    expect(buildNetworksQuery({ ...defaults, page: 3 }).getAll("offset")).toEqual(["100"]);
    const first = buildNetworksQuery({ ...defaults, page: 1 });
    expect(first.has("sort")).toBe(true);
    expect(first.has("offset")).toBe(false);
  });

  it("percent-encodes the search term instead of smuggling a second key (T-06-16)", () => {
    const params = buildNetworksQuery({ ...defaults, q: "x&limit=100000" });
    expect(params.getAll("q")).toEqual(["x&limit=100000"]);
    expect(params.toString()).toContain("q=x%26limit%3D100000");
    // Absence claim, guarded above by a non-empty `q`: the smuggled key did not land.
    expect(params.has("limit")).toBe(false);
  });
});

describe("round-trip: parse -> build -> parse (Pattern 2)", () => {
  const URLS = [
    "",
    "q=cafe",
    "security=open&band=5",
    "hide_self=true",
    "sort=channel&dir=asc",
    "q=NETGEAR&security=wpa3_transition&band=2.4&hide_self=true&sort=vendor&dir=asc",
  ];

  it.each(URLS)("is identity over the six shared parameters for `?%s`", (url) => {
    const first = parseTableState(sp(url));
    const again = parseTableState(buildNetworksQuery(first));
    expect(SHARED(again)).toEqual(SHARED(first));
  });

  it("changes representation for exactly two parameters, and they are asserted as a mapping", () => {
    // URL `page` (1-based) becomes API `offset` (rows) and URL `size` becomes API
    // `limit`. Those two CANNOT round-trip as identity, and asserting identity over
    // the whole state would either fail or have to be loosened until it meant nothing.
    const first = parseTableState(sp("page=3&size=100"));
    const params = buildNetworksQuery(first);
    expect(params.getAll("offset")).toEqual([String(offsetFor(first))]);
    expect(params.getAll("limit")).toEqual([String(first.size)]);
    // And the re-parse does NOT see them, because `offset`/`limit` are API spellings.
    const again = parseTableState(params);
    expect(again.sort).toBe(first.sort);
    expect(again.page).toBe(1);
    expect(again.size).toBe(50);
  });
});

describe("page <-> offset -- Pitfall 6's three representations", () => {
  it("page 1 asks for offset 0", () => {
    expect(offsetFor({ page: 1, size: 50 })).toBe(0);
  });

  it("page 2 at size 50 asks for offset 50", () => {
    expect(offsetFor({ page: 2, size: 50 })).toBe(50);
  });

  it("page 75 at size 50 is the last page of ref-drive's 3,706 -- offset 3700", () => {
    expect(offsetFor({ page: 75, size: 50 })).toBe(3700);
  });

  it("page 76 asks for offset 3750 and is NOT clamped back to 75 (R-2, D-82)", () => {
    const past = offsetFor({ page: 76, size: 50 });
    expect(past).toBe(3750);
    // The clamp this asserts the absence of would produce the last page's offset.
    expect(past).not.toBe(offsetFor({ page: 75, size: 50 }));
    expect(buildNetworksQuery({ ...defaults, page: 76 }).getAll("offset")).toEqual(["3750"]);
  });

  it("converts to and from TanStack's 0-based pageIndex", () => {
    expect(pageIndexOf({ page: 1 })).toBe(0);
    expect(pageIndexOf({ page: 76 })).toBe(75);
    expect(pageFromIndex(0)).toBe(1);
    expect(pageFromIndex(75)).toBe(76);
  });
});

describe("no client-side clamping (UI-SPEC § 2)", () => {
  it("sends size=500 through as limit=500, so the operator sees the API's 422", () => {
    const state = parseTableState(sp("size=500"));
    expect(state.size).toBe(500);
    expect(buildNetworksQuery(state).getAll("limit")).toEqual(["500"]);
  });

  it("sends an unknown sort key verbatim -- the server's allowlist is the only gate", () => {
    const params = buildNetworksQuery({ ...defaults, sort: "essidd" });
    expect(params.getAll("sort")).toEqual(["essidd"]);
  });

  /**
   * WR-05. `sort: sp.get("sort") || DEFAULT` used `||`, which treats `""` as absent, so
   * `?dir=` was SILENTLY REWRITTEN to `desc` and a normal table rendered.
   *
   * That contradicts this module's own rule, stated without exception: *"No client-side
   * clamping of `sort`, `dir`, `size` or `page`. UI-SPEC § 2 forbids it by name: silently
   * correcting `size=500` to 200 hides a refusal … and makes D-93 arm 2 unreachable."*
   * `?dir=` is a 422 from the server carrying an `accepted: ["asc","desc"]` array the
   * operator could read -- `test_each_other_refusal_names_exactly_what_it_would_have_accepted`
   * pins that body -- and the rewrite meant the refusal never happened.
   *
   * `integerParam`'s non-integer fallback is a DOCUMENTED exception; these two were not
   * documented anywhere and read as an accident of `||` versus `??`. Distinct from
   * `filterParam`, which folds `""` to `null` for the opposite and documented reason: an
   * empty FILTER is a wire value that matches 0 of 3,706 rows, whereas an empty `dir` is
   * a refusal worth surfacing.
   */
  it("WR-05: an EMPTY sort or dir travels and earns its 422, rather than being rewritten", () => {
    const emptyDir = parseTableState(sp("dir="));
    expect(emptyDir.dir).toBe("");
    expect(buildNetworksQuery(emptyDir).getAll("dir")).toEqual([""]);

    const emptySort = parseTableState(sp("sort="));
    expect(emptySort.sort).toBe("");
    expect(buildNetworksQuery(emptySort).getAll("sort")).toEqual([""]);

    // An ABSENT parameter still takes the default -- the two cases stay distinct, which is
    // the whole point. Without this row the assertions above are satisfied by a parser
    // that has stopped applying defaults at all.
    expect(parseTableState(sp("")).dir).toBe(defaults.dir);
    expect(parseTableState(sp("")).sort).toBe(defaults.sort);
    expect(defaults.dir).not.toBe("");
  });
});

describe("parseTableState -- hide (D-98, D-99, D-100)", () => {
  // Every expected list is a LITERAL, and the D-100 rows name `best_power` by name:
  // `HIDEABLE_COLUMN_IDS.at(-1)` would recompute the answer from the code under test.
  const hideOf = (s: string): readonly string[] => parseTableState(sp(s)).hide;

  it("D-160: an ABSENT key is the default hidden set, a PRESENT EMPTY key is nothing hidden", () => {
    // Guard: the parser does produce a non-empty `hide` for a real id, so the results
    // below are decisions about these inputs, not an inert field.
    expect(hideOf("hide=vendor")).toEqual(["vendor"]);
    expect(hideOf("")).toEqual(["pqc_bits", "pqc_nist", "pmf", "collector", "kismet_type", "mobile"]);
    expect(hideOf("q=cafe")).toEqual(["pqc_bits", "pqc_nist", "pmf", "collector", "kismet_type", "mobile"]);
    // `hide=` (key present, value empty) is show-all: what `Show all columns` writes.
    expect(hideOf("hide=")).toEqual([]);
  });

  it("D-160: a pre-07.2 explicit list SHOWS bits and NIST (D-98's intent, right failure direction)", () => {
    // A link shared before 07.2 that hid Vendor: exactly that set, nothing added.
    expect(hideOf("hide=vendor")).toEqual(["vendor"]);
    expect(hideOf("hide=vendor")).not.toContain("pqc_bits");
    expect(hideOf("hide=vendor")).not.toContain("pqc_nist");
  });

  it("D-160: a list of only non-hideable ids hides nothing (it is present, so not the default)", () => {
    expect(hideOf("hide=essid,__proto__")).toEqual([]);
  });

  it("DEFAULT_HIDE is frozen, is the two PQC figure columns plus the collector pair, and is the default state's value", () => {
    expect([...DEFAULT_HIDE]).toEqual(["pqc_bits", "pqc_nist", "pmf", "collector", "kismet_type", "mobile"]);
    expect(Object.isFrozen(DEFAULT_HIDE)).toBe(true);
    expect(defaults.hide).toBe(DEFAULT_HIDE);
    // The absent-key parse hands back the shared frozen value, not a fresh copy.
    expect(hideOf("")).toBe(DEFAULT_HIDE);
    expect(hideOf("hide=")).toBe(EMPTY_HIDE);
  });

  it("returns ids in canonical column-definition order, not URL order (D-98)", () => {
    expect(hideOf("hide=band,vendor")).toEqual(["vendor", "band"]);
  });

  it("dedupes, and reads an encoded comma the same as a literal one (F-8)", () => {
    expect(hideOf("hide=vendor,vendor")).toEqual(["vendor"]);
    expect(hideOf("hide=vendor%2Cband")).toEqual(["vendor", "band"]);
  });

  it("drops unknown ids, essid, empty segments, wrong case and duplicates quietly (D-99)", () => {
    // Non-empty subject: the one valid id survives, so the drops are selective.
    expect(hideOf("hide=bogus,,essid,VENDOR,vendor,vendor")).toEqual(["vendor"]);
    // T-06.1-01: the row header can never be hidden through the URL.
    expect(hideOf("hide=essid")).toEqual([]);
  });

  it("drops prototype keys -- the allowlist is a Set/Array, never an object lookup (T-06.1-02)", () => {
    expect(hideOf("hide=vendor,__proto__")).toEqual(["vendor"]);
    expect(hideOf("hide=__proto__,constructor,toString")).toEqual([]);
  });

  it("keeps best_power visible when every hideable column is named (D-100)", () => {
    // 07.3: the canonical order now carries `state` between pqc_nist and best_power
    // (A-07.3-1); 24 adds `collector` and `kismet_type` after State, so "every hideable
    // column" is eleven ids and the survivor is still Power.
    expect(
      hideOf(
        "hide=vendor,channel,band,security_class,pqc,pqc_bits,pqc_nist,pmf,state,collector,kismet_type,mobile,best_power",
      ),
    ).toEqual([
      "vendor",
      "channel",
      "band",
      "security_class",
      "pqc",
      "pqc_bits",
      "pqc_nist",
      "pmf",
      "state",
      "collector",
      "kismet_type",
      "mobile",
    ]);
    // URL order does not choose the survivor: definition order does. Power stays last.
    expect(
      hideOf(
        "hide=best_power,mobile,kismet_type,pqc_nist,pmf,band,state,pqc,collector,vendor,security_class,pqc_bits,channel",
      ),
    ).toEqual([
      "vendor",
      "channel",
      "band",
      "security_class",
      "pqc",
      "pqc_bits",
      "pqc_nist",
      "pmf",
      "state",
      "collector",
      "kismet_type",
      "mobile",
    ]);
  });

  it("07.3: `hide=state` parses to [state]; DEFAULT_HIDE does not name State (D-180)", () => {
    expect(hideOf("hide=state")).toEqual(["state"]);
    // Canonical order places state after the PQC block, before best_power.
    expect(hideOf("hide=state,pqc_nist,pqc_bits")).toEqual(["pqc_bits", "pqc_nist", "state"]);
    // State is visible by default: the default set does not name it.
    expect([...DEFAULT_HIDE]).toEqual(["pqc_bits", "pqc_nist", "pmf", "collector", "kismet_type", "mobile"]);
    expect(hideOf("")).not.toContain("state");
  });

  it("allows four hidden -- including best_power -- when one other column stays visible", () => {
    expect(hideOf("hide=channel,band,security_class,best_power")).toEqual([
      "channel",
      "band",
      "security_class",
      "best_power",
    ]);
  });
});

describe("filterClause -- one sentence, three consumers (Pattern 3)", () => {
  it("returns null when nothing is filtered, so no consumer prints the word `none`", () => {
    // Guarded: the function demonstrably produces a sentence for a filtered state, so
    // a null here is a decision about THIS state rather than a function that is inert.
    expect(filterClause({ ...defaults, q: "cafe" })).not.toBeNull();
    expect(filterClause(defaults)).toBeNull();
  });

  it("quotes the search term", () => {
    expect(filterClause({ ...defaults, q: "cafe" })).toBe('Search "cafe"');
  });

  it("joins clauses in control order with a middle dot", () => {
    expect(filterClause({ ...defaults, q: "cafe", security: "open" })).toBe(
      'Search "cafe" · Security = Open',
    );
  });

  it("names the hide-self toggle by what it does to the view (D-94)", () => {
    expect(filterClause({ ...defaults, hideSelf: true })).toBe("Hiding my own APs");
  });

  it("prints a junk security value as itself -- Q-1's fallback, never undefined", () => {
    expect(filterClause({ ...defaults, security: "bogus" })).toBe("Security = bogus");
  });

  it("prints the band LABEL, not the stored value", () => {
    expect(filterClause({ ...defaults, band: "5" })).toBe("Band = 5 GHz");
    expect(filterClause({ ...defaults, band: "unknown" })).toBe("Band = Unknown");
  });

  it("never mentions sort, dir, page or size -- they are not filters", () => {
    const clause = filterClause({
      ...defaults,
      q: "cafe",
      sort: "channel",
      dir: "asc",
      page: 76,
      size: 500,
    });
    // Non-empty subject first: the clause exists and carries the one real filter.
    expect(clause).toBe('Search "cafe"');
    expect(clause).not.toContain("channel");
    expect(clause).not.toContain("76");
  });

  it("never mentions hidden columns -- hiding is not filtering (D-101)", () => {
    // Guard: the function is live and does report a real filter.
    expect(filterClause({ ...defaults, q: "x" })).not.toBeNull();
    expect(filterClause({ ...defaults, hide: ["vendor"] })).toBeNull();
  });

  it("builds the full four-clause sentence in control order", () => {
    expect(
      filterClause({
        ...defaults,
        q: "cafe",
        security: "open",
        band: "5",
        hideSelf: true,
      }),
    ).toBe('Search "cafe" · Security = Open · Band = 5 GHz · Hiding my own APs');
  });
});

describe("buildNetworksQuery ignores hide (D-79)", () => {
  // The subject is non-empty FIRST (guard the guard). Every state is bound to a variable
  // typed `TableState` before the call: a fresh `{ ...base, hide }` literal passed
  // straight in is an excess-property error against the narrowed parameter type, and
  // that narrow type IS the D-79 isolation -- it is not to be widened to make this compile.
  const STATES = [
    "",
    "q=cafe&security=open",
    "sort=vendor&dir=asc&page=3&size=100",
    "hide_self=true",
  ];
  const HIDES: (readonly string[])[] = [
    [],
    ["vendor"],
    ["best_power"],
    ["vendor", "channel", "band", "security_class"],
  ];

  it.each(STATES)("sends byte-identical params for every hide value on `?%s`", (url) => {
    const base = parseTableState(sp(url));
    const ref: TableState = { ...base, hide: [] };
    const reference = buildNetworksQuery(ref).toString();
    expect(
      reference.length,
      "empty request string: the comparison below would be vacuous",
    ).toBeGreaterThan(0);
    for (const hide of HIDES) {
      const s: TableState = { ...base, hide };
      const params = buildNetworksQuery(s);
      expect(params.toString(), hide.join(",")).toBe(reference);
      expect(params.has("hide")).toBe(false);
    }
  });
});

describe("tableUrlParams -- the browser URL (D-82, D-98)", () => {
  it("emits nothing at all for the default state, and no `hide` key", () => {
    // Guard: the serializer is live and does emit for a non-default state.
    expect(tableUrlParams({ ...defaults, q: "x" }).toString()).not.toBe("");
    expect(tableUrlParams(defaults).toString()).toBe("");
    expect(tableUrlParams(defaults).has("hide")).toBe(false);
  });

  it("emits `hide` in canonical order even from non-canonical input", () => {
    expect(tableUrlParams({ ...defaults, hide: ["band", "vendor"] }).getAll("hide")).toEqual([
      "vendor,band",
    ]);
  });

  it("never emits a non-hideable id", () => {
    expect(tableUrlParams({ ...defaults, hide: ["essid", "vendor"] }).getAll("hide")).toEqual([
      "vendor",
    ]);
  });

  it("writes every parameter in the fixed order, `hide` last", () => {
    const url =
      "q=NETGEAR&security=open&band=5&hide_self=true&sort=channel&dir=asc&page=3&size=100&hide=vendor";
    expect(tableUrlParams(parseTableState(sp(url))).toString()).toBe(url);
  });

  it("percent-encodes the comma in the address bar (F-8), and decodes back to it", () => {
    // The ONE raw-string row: it exists to pin `%2C`. Every other row reads decoded.
    const params = tableUrlParams({ ...defaults, hide: ["vendor", "band"] });
    expect(params.toString()).toBe("hide=vendor%2Cband");
    expect(params.get("hide")).toBe("vendor,band");
  });

  it("D-160: emits no `hide` key when the hidden set equals the default", () => {
    expect(tableUrlParams({ ...defaults, hide: DEFAULT_HIDE }).has("hide")).toBe(false);
    // Element-wise, not by reference: a fresh, non-canonical copy of the default too.
    expect(
      tableUrlParams({ ...defaults, hide: ["kismet_type", "mobile", "pqc_nist", "pmf", "collector", "pqc_bits"] }).has(
        "hide",
      ),
    ).toBe(false);
  });

  it("D-160: hiding Vendor on a fresh table emits `hide=vendor,pqc_bits,pqc_nist`", () => {
    expect(
      tableUrlParams({ ...defaults, hide: ["vendor", "pqc_bits", "pqc_nist"] }).getAll("hide"),
    ).toEqual(["vendor,pqc_bits,pqc_nist"]);
  });

  it("07.3: the State column's URL effects -- default writes nothing, hiding it writes the list", () => {
    // Compared via get/has: URLSearchParams encodes the comma as %2C in toString().
    expect(tableUrlParams({ ...defaults, hide: DEFAULT_HIDE }).has("hide")).toBe(false);
    expect(
      tableUrlParams({
        ...defaults,
        hide: ["pqc_bits", "pqc_nist", "state", "collector", "kismet_type"],
      }).get("hide"),
    ).toBe("pqc_bits,pqc_nist,state,collector,kismet_type");
    expect(tableUrlParams({ ...defaults, hide: ["state"] }).get("hide")).toBe("state");
    const all = tableUrlParams({ ...defaults, hide: [] });
    expect(all.has("hide")).toBe(true);
    expect(all.get("hide")).toBe("");
  });

  it("D-160: show-all emits `hide=` -- the key PRESENT with an empty value (Pitfall 7)", () => {
    const params = tableUrlParams({ ...defaults, hide: [] });
    expect(params.has("hide")).toBe(true);
    expect(params.getAll("hide")).toEqual([""]);
    expect(params.toString()).toBe("hide=");
  });

  it("D-160: round-trips the default, show-all and explicit sets", () => {
    const sets: readonly (readonly string[])[] = [
      DEFAULT_HIDE,
      [],
      ["vendor", "pqc_bits", "pqc_nist"],
      ["vendor"],
      ["pqc"],
    ];
    for (const hide of sets) {
      const s: TableState = { ...defaults, hide };
      expect(parseTableState(tableUrlParams(s)).hide, hide.join(",") || "(empty)").toEqual(hide);
    }
  });

  it("round-trips through parseTableState", () => {
    const every: TableState = {
      q: "NETGEAR",
      security: "open",
      pqc: "quantum_weakened",
      band: "5",
      hideSelf: true,
      sort: "channel",
      dir: "asc",
      page: 3,
      size: 100,
      hide: ["vendor", "best_power"],
    };
    for (const s of [defaults, { ...defaults, hide: ["channel"] }, every]) {
      expect(parseTableState(tableUrlParams(s))).toEqual(s);
    }
  });
});

describe("toggleHidden (D-98, D-100)", () => {
  it("adds and removes an id, keeping canonical order", () => {
    expect(toggleHidden([], "vendor")).toEqual(["vendor"]);
    expect(toggleHidden(["band"], "vendor")).toEqual(["vendor", "band"]);
    expect(toggleHidden(["vendor"], "vendor")).toEqual([]);
  });

  it("refuses to hide the last visible hideable column: returns the SAME array (D-100)", () => {
    // 24: the twelve-column canonical list, so every hideable id but Power is ten ids.
    const h10: readonly string[] = [
      "vendor",
      "channel",
      "band",
      "security_class",
      "pqc",
      "pqc_bits",
      "pqc_nist",
      "pmf",
      "state",
      "collector",
      "kismet_type",
      "mobile",
    ];
    // best_power is still the survivor: Power stays last (07.2 / 07.3 § Page Layout).
    expect(toggleHidden(h10, "best_power")).toBe(h10);
  });

  it("07.3: toggling State on a fresh state yields `pqc_bits, pqc_nist, state, collector, kismet_type`, and back", () => {
    const withState = ["pqc_bits", "pqc_nist", "pmf", "state", "collector", "kismet_type", "mobile"];
    expect(toggleHidden(DEFAULT_HIDE, "state")).toEqual(withState);
    expect(toggleHidden(withState, "state")).toEqual([
      "pqc_bits",
      "pqc_nist",
      "pmf",
      "collector",
      "kismet_type",
      "mobile",
    ]);
  });

  it("D-160: toggling Vendor on a fresh state yields `vendor, pqc_bits, pqc_nist, collector, kismet_type`", () => {
    expect(toggleHidden(DEFAULT_HIDE, "vendor")).toEqual([
      "vendor",
      "pqc_bits",
      "pqc_nist",
      "pmf",
      "collector",
      "kismet_type",
      "mobile",
    ]);
    // And showing one default-hidden column leaves the others hidden.
    expect(toggleHidden(DEFAULT_HIDE, "pqc_bits")).toEqual(["pqc_nist", "pmf", "collector", "kismet_type", "mobile"]);
  });

  it("returns the input unchanged for a non-hideable id", () => {
    const h: readonly string[] = ["vendor"];
    expect(toggleHidden(h, "essid")).toBe(h);
    expect(toggleHidden(h, "__proto__")).toBe(h);
  });
});

describe("sortDisclosure -- one sentence, two consumers (D-95, D-96, D-97, D-106)", () => {
  const ALL: readonly string[] = ["essid", "vendor", "channel", "band", "security_class", "best_power"];
  const without = (id: string): readonly string[] => ALL.filter((c) => c !== id);

  it("is null for the default sort with every column visible", () => {
    expect(sortDisclosure({ sort: "best_power", dir: "desc" }, ALL)).toBeNull();
  });

  it("names the hidden sorted column, and offers no Clear sort at the default (D-95, D-97)", () => {
    expect(sortDisclosure({ sort: "best_power", dir: "desc" }, without("best_power"))).toEqual({
      text: "Sorted by Power, descending (column hidden)",
      showColumnId: "best_power",
      offerClear: false,
    });
  });

  it("offers Clear sort when only the direction differs from the default (D-97)", () => {
    expect(sortDisclosure({ sort: "best_power", dir: "asc" }, without("best_power"))).toEqual({
      text: "Sorted by Power, ascending (column hidden)",
      showColumnId: "best_power",
      offerClear: true,
    });
  });

  it("names a hidden non-default sorted column", () => {
    expect(sortDisclosure({ sort: "vendor", dir: "asc" }, without("vendor"))).toEqual({
      text: "Sorted by Vendor, ascending (column hidden)",
      showColumnId: "vendor",
      offerClear: true,
    });
  });

  it("is null when a DIFFERENT column is hidden", () => {
    expect(sortDisclosure({ sort: "vendor", dir: "asc" }, without("channel"))).toBeNull();
  });

  it("discloses a sort key with no column in this view (D-106)", () => {
    expect(sortDisclosure({ sort: "bssid", dir: "asc" }, ALL)).toEqual({
      text: "Sorted by bssid, ascending (no column in this view)",
      showColumnId: null,
      offerClear: true,
    });
    expect(sortDisclosure({ sort: "first_seen", dir: "desc" }, ALL)).toEqual({
      text: "Sorted by first_seen, descending (no column in this view)",
      showColumnId: null,
      offerClear: true,
    });
  });

  it("treats __proto__ as an unknown key: the Map lookup is prototype-inert (T-06.1-02)", () => {
    expect(sortDisclosure({ sort: "__proto__", dir: "desc" }, ALL)).toEqual({
      text: "Sorted by __proto__, descending (no column in this view)",
      showColumnId: null,
      offerClear: true,
    });
  });

  it("decides `(column hidden)` from the column model, not from whether the column has a string label (WR-01)", () => {
    // A hideable column whose header is JSX has NO `COLUMN_LABELS` entry. It is still a
    // column, merely hidden: the sentence says so, falls back to the id as its label, and
    // offers Show column. Branching on the label would call it `(no column in this view)`
    // and withhold the one control that brings it back.
    const hideable: readonly string[] = ["vendor", "pqc_verdict"];
    const labels: ReadonlyMap<string, string> = new Map([["vendor", "Vendor"]]);
    // Guard: the labelled column still takes the label path, so the fixture is live.
    expect(
      sortDisclosure({ sort: "vendor", dir: "asc" }, ["essid"], hideable, labels),
    ).toEqual({
      text: "Sorted by Vendor, ascending (column hidden)",
      showColumnId: "vendor",
      offerClear: true,
    });
    expect(
      sortDisclosure({ sort: "pqc_verdict", dir: "desc" }, ["essid", "vendor"], hideable, labels),
    ).toEqual({
      text: "Sorted by pqc_verdict, descending (column hidden)",
      showColumnId: "pqc_verdict",
      offerClear: true,
    });
  });

  // "SSID is always visible, so an SSID sort never discloses" is NOT a property of this
  // function: with `essid` in `visibleIds` it returns null at its first line, as it does
  // for any visible id. The claim belongs to the parser and the route, and is tested there
  // (NetworkTable.test.tsx, `?sort=essid&dir=asc&hide=essid`; 06.1 review WR-03).
});

describe("the pqc filter key (07.2 D-162)", () => {
  it("parses a bucket, folds `pqc=` to null, and defaults to null", () => {
    expect(parseTableState(sp("pqc=quantum_vulnerable")).pqc).toBe("quantum_vulnerable");
    // Guard: the same query string carries a live `q`, so the fold is not a dead parser.
    const folded = parseTableState(sp("q=cafe&pqc="));
    expect(folded.q).toBe("cafe");
    expect(folded.pqc).toBeNull();
    expect(parseTableState(sp("")).pqc).toBeNull();
    expect(defaults.pqc).toBeNull();
  });

  it("sends `pqc` to the API when set and omits the key entirely when null", () => {
    expect(buildNetworksQuery({ ...defaults, pqc: "unknown" }).getAll("pqc")).toEqual([
      "unknown",
    ]);
    const off = buildNetworksQuery({ ...defaults, q: "x" });
    expect(off.has("q")).toBe(true);
    expect(off.has("pqc")).toBe(false);
    // An unchecked-cast "" still never reaches the wire.
    expect(buildNetworksQuery({ ...defaults, pqc: "" }).has("pqc")).toBe(false);
  });

  it("sends `pqc` after `security` and before `band` to the API", () => {
    const keys = [
      ...buildNetworksQuery({ ...defaults, security: "wpa2", pqc: "unknown", band: "5" }).keys(),
    ];
    expect(keys.slice(0, 3)).toEqual(["security", "pqc", "band"]);
  });

  it("writes `pqc` into the browser URL after `security` and before `band`, never empty", () => {
    const keys = [
      ...tableUrlParams({
        ...defaults,
        q: "a",
        security: "wpa2",
        pqc: "broken_today",
        band: "5",
        hideSelf: true,
      }).keys(),
    ];
    expect(keys).toEqual(["q", "security", "pqc", "band", "hide_self"]);
    const blank = tableUrlParams({ ...defaults, q: "a", pqc: "" });
    expect(blank.has("q")).toBe(true);
    expect(blank.has("pqc")).toBe(false);
    expect(tableUrlParams({ ...defaults, q: "a" }).has("pqc")).toBe(false);
  });

  it("names PQC in control order in the shared clause", () => {
    const band = BANDS[1];
    expect(
      filterClause({ ...defaults, security: "wpa2", pqc: "quantum_weakened", band }),
    ).toBe(`Security = WPA2 · PQC = Quantum-weakened · Band = ${bandLabel(band)}`);
  });

  it("prints a hand-edited `pqc=__proto__` as itself (ownLabel, T-07.2-19)", () => {
    expect(filterClause(parseTableState(sp("pqc=__proto__")))).toBe("PQC = __proto__");
  });

  it.each(PQC_BUCKETS.map((b) => [b]))("round-trips pqc=%s through the browser URL", (b) => {
    const s: TableState = { ...defaults, pqc: b };
    expect(parseTableState(tableUrlParams(s)).pqc).toBe(b);
    expect(parseTableState(buildNetworksQuery(s)).pqc).toBe(b);
  });
});
