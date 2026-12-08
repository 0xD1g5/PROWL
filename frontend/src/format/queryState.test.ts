import { describe, expect, it } from "vitest";
import { underTz } from "../test/tz.ts";
import {
  DEFAULT_QUERY_STATE,
  EMPTY_DRAFT,
  QUERY_DEFAULT_HIDE,
  buildExportParams,
  buildQueryRequest,
  draftEquals,
  draftToWire,
  parseDraftLenient,
  parseQueryState,
  queryUrlParams,
  type Draft,
  type QueryState,
} from "./queryState.ts";

// Synthetic column ids and field types: no capture values.
const HIDEABLE = [
  "session",
  "bssid",
  "vendor",
  "channel",
  "band",
  "security_class",
  "pqc",
  "pqc_bits",
  "pqc_nist",
  "state",
  "tier",
  "first_seen",
  "last_seen",
  "best_power",
];

const TYPES: ReadonlyMap<string, string> = new Map([
  ["ssid", "text"],
  ["channel", "number"],
  ["power", "number"],
  ["security", "enum"],
  ["hidden", "boolean"],
  ["first_seen", "time"],
]);

const VOCAB: ReadonlyMap<string, readonly string[]> = new Map([
  ["security", ["wep", "open", "wpa", "wpa2"]],
]);

const NY = "America/New_York";

function wire(draft: Draft) {
  const r = draftToWire(draft, TYPES, VOCAB);
  if (r.kind !== "ok") throw new Error("expected ok");
  return JSON.parse(r.q);
}

function one(field: string, op: string, value?: string | string[]): Draft {
  return {
    match: "all",
    groups: [{ match: "all", conditions: [{ field, op, ...(value === undefined ? {} : { value }) }] }],
  };
}

describe("URL state", () => {
  it("defaults an empty query string and emits no key for it", () => {
    const s = parseQueryState(new URLSearchParams(""), HIDEABLE);
    expect(s).toEqual({
      q: null,
      sort: "best_power",
      dir: "desc",
      page: 1,
      size: 50,
      hide: QUERY_DEFAULT_HIDE,
    });
    expect(queryUrlParams(s).toString()).toBe("");
  });

  it("round-trips a full state, show-all included", () => {
    const state: QueryState = {
      q: '{"v":1,"match":"all","groups":[{"match":"all","conditions":[{"field":"ssid","op":"contains","value":"a&b=c"}]}]}',
      sort: "essid",
      dir: "asc",
      page: 3,
      size: 100,
      hide: [],
    };
    const params = queryUrlParams(state);
    expect(params.get("hide")).toBe("");
    expect(params.has("hide")).toBe(true);
    expect(parseQueryState(new URLSearchParams(params.toString()), HIDEABLE)).toEqual(state);
  });

  it("round-trips an explicit hide list in column order and the default with no key", () => {
    const state: QueryState = { ...DEFAULT_QUERY_STATE, q: "{}", hide: ["vendor", "pqc"] };
    const p = queryUrlParams(state);
    expect(p.get("hide")).toBe("vendor,pqc");
    expect(parseQueryState(new URLSearchParams(p.toString()), HIDEABLE)).toEqual(state);
    const dflt: QueryState = { ...DEFAULT_QUERY_STATE, q: "{}" };
    expect(queryUrlParams(dflt).has("hide")).toBe(false);
    expect(parseQueryState(new URLSearchParams(queryUrlParams(dflt).toString()), HIDEABLE)).toEqual(dflt);
  });

  it("reads hide allowlisted, canonical, and never every column", () => {
    const hide = (v: string) => parseQueryState(new URLSearchParams({ hide: v }), HIDEABLE).hide;
    expect(hide("pqc,vendor,__proto__,nope")).toEqual(["vendor", "pqc"]);
    expect(hide(HIDEABLE.join(","))).toEqual(HIDEABLE.slice(0, -1));
  });

  it("lets an unparseable or refused page and size travel as written", () => {
    const s = parseQueryState(new URLSearchParams("page=0&size=500"), HIDEABLE);
    expect(s.page).toBe(0);
    expect(s.size).toBe(500);
    const t = parseQueryState(new URLSearchParams("page=abc&size="), HIDEABLE);
    expect(t.page).toBe(1);
    expect(t.size).toBe(50);
    expect(parseQueryState(new URLSearchParams("dir="), HIDEABLE).dir).toBe("");
  });
});

describe("requests", () => {
  it("always sends q, sort and dir, offsets pages and omits limit at 50", () => {
    const p = buildQueryRequest({ q: "{}", sort: "best_power", dir: "desc", page: 1, size: 50 });
    expect(p.toString()).toBe("q=%7B%7D&sort=best_power&dir=desc");
    const r = buildQueryRequest({ q: "{}", sort: "essid", dir: "asc", page: 3, size: 100 });
    expect(r.get("limit")).toBe("100");
    expect(r.get("offset")).toBe("200");
    expect(r.has("hide")).toBe(false);
  });

  it("export always carries hide: the default state sends the eleven ids explicitly", () => {
    const p = buildExportParams({ ...DEFAULT_QUERY_STATE, q: "{}" });
    expect(p.get("hide")).toBe(QUERY_DEFAULT_HIDE.join(","));
    expect(QUERY_DEFAULT_HIDE).toHaveLength(11);
    // UI-SPEC 5c: the three parity columns are hidden on a fresh URL.
    for (const id of ["pmf", "mobile", "span_m"]) expect(QUERY_DEFAULT_HIDE).toContain(id);
    expect(p.has("name")).toBe(false);
  });

  it("export at show-all carries hide= exactly, and name only when given", () => {
    const p = buildExportParams({ ...DEFAULT_QUERY_STATE, q: "{}", hide: [] }, "My query");
    expect(p.has("hide")).toBe(true);
    expect(p.get("hide")).toBe("");
    expect(p.get("name")).toBe("My query");
    expect(p.get("sort")).toBe("best_power");
    expect(p.get("dir")).toBe("desc");
  });
});

describe("draftToWire", () => {
  it("sends an empty-field row as it stands", () => {
    expect(wire(EMPTY_DRAFT)).toEqual({
      v: 1,
      match: "all",
      groups: [{ match: "all", conditions: [{ field: "", op: "" }] }],
    });
  });

  it("emits keys in the documented order", () => {
    const r = draftToWire(one("ssid", "is", "x"), TYPES, VOCAB);
    expect(r).toEqual({
      kind: "ok",
      q: '{"v":1,"match":"all","groups":[{"match":"all","conditions":[{"field":"ssid","op":"is","value":"x"}]}]}',
    });
  });

  it("does not filter a value-taking row with no value", () => {
    expect(wire(one("ssid", "contains")).groups[0].conditions[0]).toEqual({
      field: "ssid",
      op: "contains",
    });
  });

  it("turns integer text into an integer and leaves other text a string", () => {
    const v = (t: string) => wire(one("power", "lt", t)).groups[0].conditions[0].value;
    expect(v("-60")).toBe(-60);
    expect(v("11")).toBe(11);
    expect(v("1e3")).toBe("1e3");
    expect(v("abc")).toBe("abc");
    expect(v("")).toBe("");
    expect(v("1.5")).toBe("1.5");
    expect(v(" 7")).toBe(" 7");
  });

  it("does not coerce text fields that look like numbers", () => {
    expect(wire(one("ssid", "is", "123")).groups[0].conditions[0].value).toBe("123");
  });

  it("carries a number between as [lo, hi]", () => {
    expect(wire(one("channel", "between", ["1", "11"])).groups[0].conditions[0].value).toEqual([1, 11]);
    expect(wire(one("channel", "between", ["1", "x"])).groups[0].conditions[0].value).toEqual([1, "x"]);
  });

  it("gives boolean and no-value operators no value key", () => {
    expect(wire(one("hidden", "is_true")).groups[0].conditions[0]).toEqual({ field: "hidden", op: "is_true" });
    expect(wire(one("power", "no_reading", "5")).groups[0].conditions[0]).toEqual({
      field: "power",
      op: "no_reading",
    });
  });

  it("carries any_of in vocabulary order", () => {
    const v = wire(one("security", "any_of", ["wpa2", "wep", "open"])).groups[0].conditions[0].value;
    expect(v).toEqual(["wep", "open", "wpa2"]);
    const u = wire(one("security", "any_of", ["zzz", "wep"])).groups[0].conditions[0].value;
    expect(u).toEqual(["wep", "zzz"]);
  });

  it("converts time values through localInputToIso", () => {
    underTz(NY, () => {
      expect(wire(one("first_seen", "after", "2025-09-16T19:42")).groups[0].conditions[0].value).toBe(
        "2025-09-16T19:42:00-04:00",
      );
      expect(
        wire(one("first_seen", "between", ["2025-01-16T19:42", "2025-09-16T19:42"])).groups[0].conditions[0].value,
      ).toEqual(["2025-01-16T19:42:00-05:00", "2025-09-16T19:42:00-04:00"]);
    });
  });

  it("reports a nonexistent local time and produces no wire string", () => {
    underTz(NY, () => {
      const d: Draft = {
        match: "all",
        groups: [
          { match: "all", conditions: [{ field: "ssid", op: "is", value: "x" }] },
          {
            match: "any",
            conditions: [
              { field: "ssid", op: "is", value: "y" },
              { field: "first_seen", op: "between", value: ["2025-09-16T19:42", "2025-03-09T02:30"] },
            ],
          },
        ],
      };
      const r = draftToWire(d, TYPES, VOCAB);
      expect(r).toEqual({ kind: "nonexistent", group: 1, condition: 1, index: 1 });
      expect("q" in r).toBe(false);
    });
  });

  it("sends a malformed time as typed for the server to refuse", () => {
    underTz(NY, () => {
      expect(wire(one("first_seen", "after", "soon")).groups[0].conditions[0].value).toBe("soon");
    });
  });
});

describe("parseDraftLenient", () => {
  it("keeps an unknown field verbatim beside a valid condition", () => {
    const q = JSON.stringify({
      v: 1,
      match: "any",
      groups: [
        {
          match: "all",
          conditions: [
            { field: "bogus", op: "zz", value: 5 },
            { field: "ssid", op: "is", value: "x" },
          ],
        },
      ],
    });
    const d = parseDraftLenient(q, TYPES);
    expect(d.match).toBe("any");
    expect(d.groups[0].conditions).toEqual([
      { field: "bogus", op: "zz", value: "5" },
      { field: "ssid", op: "is", value: "x" },
    ]);
  });

  it("gives the empty builder for non-JSON, null and a non-tree", () => {
    expect(parseDraftLenient("not json", TYPES)).toBe(EMPTY_DRAFT);
    expect(parseDraftLenient(null, TYPES)).toBe(EMPTY_DRAFT);
    expect(parseDraftLenient("[1]", TYPES)).toBe(EMPTY_DRAFT);
    expect(parseDraftLenient('{"v":1,"groups":[]}', TYPES)).toBe(EMPTY_DRAFT);
  });

  it("shows number values as decimal text and time values in local time", () => {
    underTz(NY, () => {
      const q = JSON.stringify({
        v: 1,
        match: "all",
        groups: [
          {
            match: "all",
            conditions: [
              { field: "channel", op: "between", value: [1, 11] },
              { field: "first_seen", op: "after", value: "2025-09-16T23:42:00Z" },
            ],
          },
        ],
      });
      const c = parseDraftLenient(q, TYPES).groups[0].conditions;
      expect(c[0].value).toEqual(["1", "11"]);
      expect(c[1].value).toBe("2025-09-16T19:42");
    });
  });

  it("skips non-object groups and conditions and never crashes on junk", () => {
    const d = parseDraftLenient(
      '{"groups":[7,{"match":"any","conditions":[null,{"field":"ssid","op":"is_empty"}]},{"conditions":"x"}]}',
      TYPES,
    );
    expect(d.groups).toHaveLength(2);
    expect(d.groups[0].conditions).toEqual([{ field: "ssid", op: "is_empty" }]);
    expect(d.groups[1].conditions).toEqual([{ field: "", op: "" }]);
  });
});

describe("draftToWire over a lenient parse (review WR-01)", () => {
  const RAW_TIME = { field: "first_seen", op: "after", value: "2025-09-16T23:42:30Z" };
  const RAW_NO_VALUE = { field: "ssid", op: "is_empty", value: "stray" };
  const RAW_BOOL_VALUE = { field: "ssid", op: "is", value: true, extra: 1 };
  const treeText = JSON.stringify({
    v: 1,
    match: "all",
    groups: [
      { match: "all", conditions: [RAW_TIME, RAW_NO_VALUE, RAW_BOOL_VALUE, { field: "ssid", op: "is", value: "a" }] },
      { match: "any", note: "kept", conditions: [7, { field: "ssid", op: "is", value: "b" }] },
    ],
  });

  it("re-emits every untouched condition and group as the URL's own JSON", () => {
    underTz(NY, () => {
      const d = parseDraftLenient(treeText, TYPES);
      const edited: Draft = {
        ...d,
        groups: [
          {
            ...d.groups[0],
            conditions: d.groups[0].conditions.map((c, i) =>
              i === 3 ? { ...c, value: "edited" } : c,
            ),
          },
          d.groups[1],
        ],
      };
      const sent = wire(edited);
      expect(sent.groups[0].conditions).toEqual([
        RAW_TIME,
        RAW_NO_VALUE,
        RAW_BOOL_VALUE,
        { field: "ssid", op: "is", value: "edited" },
      ]);
      expect(sent.groups[1]).toEqual({
        match: "any",
        note: "kept",
        conditions: [7, { field: "ssid", op: "is", value: "b" }],
      });
    });
  });

  it("re-serialises a condition once an edit has replaced it", () => {
    underTz(NY, () => {
      const d = parseDraftLenient(treeText, TYPES);
      const time = d.groups[0].conditions[0];
      expect(time.value).toBe("2025-09-16T19:42");
      const replaced: Draft = {
        ...d,
        groups: [{ ...d.groups[0], conditions: [{ ...time }] }],
      };
      expect(wire(replaced).groups[0].conditions[0]).toEqual({
        field: "first_seen",
        op: "after",
        value: "2025-09-16T19:42:00-04:00",
      });
    });
  });
});

describe("draftEquals", () => {
  it("is true across the server's alphabetical key order", () => {
    const canonical =
      '{"groups":[{"conditions":[{"field":"power","op":"lt","value":-60},{"field":"ssid","op":"is_empty"}],"match":"all"}],"match":"all","v":1}';
    const built: Draft = {
      match: "all",
      groups: [
        {
          match: "all",
          conditions: [
            { field: "power", op: "lt", value: "-60" },
            { field: "ssid", op: "is_empty" },
          ],
        },
      ],
    };
    expect(draftEquals(parseDraftLenient(canonical, TYPES), built)).toBe(true);
  });

  it("is false for any difference", () => {
    const a = one("ssid", "is", "x");
    expect(draftEquals(a, one("ssid", "is", "y"))).toBe(false);
    expect(draftEquals(a, one("ssid", "is_not", "x"))).toBe(false);
    expect(draftEquals(a, one("ssid", "is"))).toBe(false);
    expect(draftEquals(a, { ...a, match: "any" })).toBe(false);
    expect(draftEquals(one("security", "any_of", ["a", "b"]), one("security", "any_of", ["b", "a"]))).toBe(false);
    expect(draftEquals(EMPTY_DRAFT, a)).toBe(false);
  });
});
