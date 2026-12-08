/**
 * `vocabulary.ts` -- the two closed vocabularies (D-92), the presentation labels (D-88),
 * the `?? v` fallback (RESEARCH Q-1) and the ten-of-thirteen sortable subset (D-89; 07.2 added three PQC ids, 07.3 added `state`).
 *
 * A pure unit test: it issues no request and mounts no component. The live check of the
 * API's nine-key `accepted` array against a running server belongs to plan 06-06; here the
 * array is a MEASURED constant, so this file stays green with no network -- which is what
 * the offline census (`tests/test_frontend_is_offline.py`) requires of it anyway.
 *
 * Anti-vacuity, per the phase's standing hazard: every absence claim below is preceded by
 * a length assertion over the same subject, because an absence claim over an empty array is
 * trivially true. Two of this phase's own plans shipped gates that examined nothing
 * (06-01's live-region tests, 06-02's `row[A-Za-z]*` grep), so the guard is applied here by
 * default rather than where it seems necessary.
 */

import { describe, expect, it } from "vitest";

import {
  BAND_LABEL,
  BANDS,
  SECURITY_CLASSES,
  SECURITY_LABEL,
  SORTABLE_IN_UI,
  bandLabel,
  securityLabel,
} from "./vocabulary.ts";

/**
 * The thirteen keys the API names as acceptable for `sort`.
 *
 * **HISTORY: MEASURED at nine**, not re-typed from `backend/queries.py`:
 * `GET /sessions/1/networks?sort=essidd` answered `422` with
 * `accepted: ["band","best_power","bssid","channel","essid","first_seen","last_seen",
 * "security_class","vendor"]` over HTTP against a live server
 * (`06-RESEARCH.md` Measurement 3, 2026-09-29). The refusal body is the authority because it
 * is the one copy of the list the server keeps current; asserting against a hand-copied
 * nine-name list would be asserting that two of MY lists agree.
 *
 * **THEN: MEASURED at twelve** (07.2-11, 2026-10-01). Plan 07 added the three PQC aliases
 * (`pqc`, `pqc_bits`, `pqc_nist`) to the server allowlist. `GET /sessions/1/networks?sort=essidd`
 * against a live `prowl serve` (over a backfilled scratch copy of the operator database)
 * answered `422` with `accepted: ["band","best_power","bssid","channel","essid","first_seen",
 * "last_seen","pqc","pqc_bits","pqc_nist","security_class","vendor"]` -- exactly that array,
 * in that order.
 *
 * **NOW: 13 (07.3-06, TestClient measurement; live re-measure in 07.3-10).** Plan 07.3-06
 * added the whole-session `state` sort key (D-181) to the server allowlist. The 422 refusal
 * body's `accepted` array is pinned server-side by
 * `test_the_sort_refusals_accepted_array_is_the_sortable_pqc_and_state_allowlist` (FastAPI
 * TestClient): `["band","best_power","bssid","channel","essid","first_seen","last_seen",
 * "pqc","pqc_bits","pqc_nist","security_class","state","vendor"]` -- exactly this array, in
 * this order. Plan 07.3-10 re-measures it against a live `prowl serve`.
 *
 * **LIVE: MEASURED at thirteen** (07.3-10, 2026-10-01). `GET /sessions/1/networks?sort=statee`
 * against a live `prowl serve` (over a `Connection.backup` scratch copy of the operator
 * database) answered `422` with `accepted: ["band","best_power","bssid","channel","essid",
 * "first_seen","last_seen","pqc","pqc_bits","pqc_nist","security_class","state","vendor"]` --
 * exactly the thirteen-key array, in that order.
 *
 * **NOW: 15 (24-10, D-581).** Plan 24-10 added the derived `collector` and `kismet_type`
 * sort keys; the server-side literal is `ACCEPTED_SORT_NAMES` in
 * `tests/test_api_networks.py`, mirrored below in the same sorted order.
 *
 * **NOW: 17 (25-07, D-607, D-619).** Plan 25-07 added the derived `pmf` and `mobile` sorts.
 */
const API_ACCEPTED_SORT_KEYS = [
  "band",
  "best_power",
  "bssid",
  "channel",
  "collector",
  "essid",
  "first_seen",
  "kismet_type",
  "last_seen",
  "mobile",
  "pmf",
  "pqc",
  "pqc_bits",
  "pqc_nist",
  "security_class",
  "state",
  "vendor",
];

describe("SECURITY_CLASSES / BANDS -- the closed vocabularies (D-92)", () => {
  it("holds exactly the eight classes engine/ingest.py:27 security_class() can emit", () => {
    expect(SECURITY_CLASSES.length).toBe(8);
    expect([...SECURITY_CLASSES].sort()).toEqual([
      "enterprise",
      "open",
      "unknown",
      "wep",
      "wpa",
      "wpa2",
      "wpa3",
      "wpa3_transition",
    ]);
  });

  it("holds exactly the three bands engine/ingest.py:38 band_of() can emit", () => {
    expect(BANDS.length).toBe(3);
    expect([...BANDS].sort()).toEqual(["2.4", "5", "unknown"]);
  });

  it("D-92: `unknown` is a MEMBER of the security vocabulary, not an absence", () => {
    // 145 of ref-drive's 3,706 rows carry the stored string `unknown` in security_class.
    // Omitting it here is the specific mistake networks_page's docstring warns about.
    expect(SECURITY_CLASSES).toContain("unknown");
  });

  it("D-92: `unknown` is a MEMBER of the band vocabulary, not an absence", () => {
    // 85 rows. Together with the 145 above: 230 networks unreachable if either is dropped.
    expect(BANDS).toContain("unknown");
  });

  it("`wpa3` is present even though ref-drive holds ZERO rows of it", () => {
    // The list is closed by what the engine CAN return, not by what the fixture contains.
    // Recorded so no ref-drive-backed test is written for this arm believing it is reachable.
    expect(SECURITY_CLASSES).toContain("wpa3");
    expect(SECURITY_CLASSES).toContain("wpa3_transition");
    // The two are distinct members, not one string matching a loose pattern.
    expect(new Set(SECURITY_CLASSES).size).toBe(8);
  });
});

describe("SECURITY_LABEL / BAND_LABEL -- the presentation layer (D-88)", () => {
  it("gives every security class a label, so no value can reach a dropdown unlabelled", () => {
    expect(SECURITY_CLASSES.length).toBeGreaterThan(0);
    for (const c of SECURITY_CLASSES) {
      expect(SECURITY_LABEL[c], `no label for security class ${c}`).toBeTruthy();
    }
  });

  it("gives every band a label", () => {
    expect(BANDS.length).toBeGreaterThan(0);
    for (const b of BANDS) {
      expect(BAND_LABEL[b], `no label for band ${b}`).toBeTruthy();
    }
  });

  it("matches UI-SPEC's chip table exactly", () => {
    expect(SECURITY_LABEL).toMatchObject({
      wep: "WEP",
      open: "Open",
      wpa: "WPA",
      wpa2: "WPA2",
      wpa3: "WPA3",
      wpa3_transition: "WPA3-transition",
      enterprise: "Enterprise",
      unknown: "Unknown",
    });
    expect(BAND_LABEL).toMatchObject({
      "2.4": "2.4 GHz",
      "5": "5 GHz",
      unknown: "Unknown",
    });
  });

  it("THE GREYSCALE CLAIM: all eight labels are pairwise distinct strings", () => {
    // UI-SPEC states it as a falsifiable claim, so it is asserted as one. WPA / WPA2 /
    // WPA3 share a colour and are separated by one character each: strip every colour
    // from the page and no chip can become any other chip.
    expect(Object.keys(SECURITY_LABEL).length).toBe(8);
    expect(new Set(Object.values(SECURITY_LABEL)).size).toBe(8);
  });

  it("keeps the band labels distinct too", () => {
    expect(Object.keys(BAND_LABEL).length).toBe(3);
    expect(new Set(Object.values(BAND_LABEL)).size).toBe(3);
  });
});

describe("securityLabel / bandLabel -- the `?? v` fallback (Q-1, discretionary)", () => {
  it("prints an unrecognised security value as itself, not `undefined`", () => {
    // A hand-edited `security=bogus` is answered 200 / total: 0 by the API (measured), so
    // the value reaches the active-filter line and the empty-state body. The raw value is
    // the honest rendering of what was actually sent.
    expect(securityLabel("bogus")).toBe("bogus");
  });

  it("prints an unrecognised band value as itself", () => {
    expect(bandLabel("6")).toBe("6");
  });

  it("still maps the recognised values through the table", () => {
    expect(securityLabel("wpa3_transition")).toBe("WPA3-transition");
    expect(bandLabel("2.4")).toBe("2.4 GHz");
  });

  it("returns the empty string for the empty string rather than `undefined`", () => {
    // `security=` is a REAL filter value matching nothing (Measurement 3), so it too can
    // reach the label function. `?? v` is the arm that covers it.
    expect(securityLabel("")).toBe("");
    expect(bandLabel("")).toBe("");
  });

  /**
   * WR-01. The maps are object literals, so `MAP[v]` walks the prototype chain. For any
   * `Object.prototype` member name the lookup is NOT nullish, so a `??` fallback never
   * fires and the function returns something that is not a string at all -- in the very
   * sentence whose documented job is to name what was actually sent:
   *
   *     ?security=constructor  ->  Security = function Object() { [native code] }
   *     ?band=__proto__        ->  Band = [object Object]
   *     ?band=valueOf          ->  Band = function valueOf() { [native code] }
   *
   * Reachable because `security` and `band` sit in a hand-editable, shareable URL (D-82)
   * and the API answers ANY value with 200/total-0 rather than a 422 -- which is the exact
   * reason the fallback exists. `??` cannot fix it; the lookup has to be own-property.
   *
   * The names are written out one per row rather than looped, so a RED names which member
   * leaked. `toBe` on a string also pins the RETURN TYPE: the defect returns a function.
   */
  it("WR-01: an inherited `Object.prototype` name prints as itself, not as its member", () => {
    for (const inherited of [
      "__proto__",
      "constructor",
      "toString",
      "valueOf",
      "hasOwnProperty",
      "isPrototypeOf",
      "propertyIsEnumerable",
      "toLocaleString",
    ]) {
      expect(securityLabel(inherited)).toBe(inherited);
      expect(bandLabel(inherited)).toBe(inherited);
    }
    // Non-empty subject: the same two functions still map a real value, so the rows above
    // are not passing over a function that returns its argument unconditionally.
    expect(securityLabel("wep")).toBe("WEP");
    expect(bandLabel("5")).toBe("5 GHz");
  });
});

describe("SORTABLE_IN_UI -- fourteen of the API's seventeen keys (D-89, 07.2 D-156/D-158, 07.3 D-181, 24 D-581, 25 D-607/D-619)", () => {
  it("exposes fourteen keys, in column order", () => {
    expect(SORTABLE_IN_UI.length).toBe(14);
    expect([...SORTABLE_IN_UI]).toEqual([
      "essid",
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
      "best_power",
    ]);
  });

  it("is a strict subset of the API's own measured `accepted` array", () => {
    // Anti-vacuity: both subjects are non-empty before the containment claim.
    expect(SORTABLE_IN_UI.length).toBeGreaterThan(0);
    expect(API_ACCEPTED_SORT_KEYS.length).toBe(17);
    // Sorted, as the server emits it (`sorted(SORTABLE_COLUMNS)`).
    expect([...API_ACCEPTED_SORT_KEYS].sort()).toEqual(API_ACCEPTED_SORT_KEYS);
    for (const k of SORTABLE_IN_UI) {
      expect(API_ACCEPTED_SORT_KEYS, `${k} is not a key the API accepts`).toContain(k);
    }
    expect(SORTABLE_IN_UI.length).toBeLessThan(API_ACCEPTED_SORT_KEYS.length);
  });

  it("omits exactly bssid, first_seen and last_seen -- the three with no 8.2 column", () => {
    // The DIFFERENCE, not merely the subset. A subset assertion alone stays green if
    // someone deletes five of the six UI columns; this one does not.
    const omitted = API_ACCEPTED_SORT_KEYS.filter(
      (k) => !(SORTABLE_IN_UI as readonly string[]).includes(k),
    );
    expect(omitted.sort()).toEqual(["bssid", "first_seen", "last_seen"]);
  });

  it("does not offer bssid, first_seen or last_seen as a sortable column", () => {
    // Anti-vacuity guard, mandatory: an absence claim over an empty array is trivially
    // true, so the subject's size is pinned first.
    expect(SORTABLE_IN_UI.length).toBe(14);
    expect(SORTABLE_IN_UI).not.toContain("bssid");
    expect(SORTABLE_IN_UI).not.toContain("first_seen");
    expect(SORTABLE_IN_UI).not.toContain("last_seen");
  });
});
