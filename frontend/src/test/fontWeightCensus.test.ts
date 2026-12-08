/**
 * Census: no raw numeric weight declaration in frontend CSS outside the font-face at-rule
 * blocks (D-781 m8). Weights come from the tokens (`--weight-normal`, `--weight-semibold`).
 * `styles/fonts.css` keeps its numeric weights because a face descriptor cannot take a custom
 * property; it is the inside-block control (D-804): it must hold raw weights before the
 * at-rule blocks are stripped and none after.
 *
 * The at-rule needle is built from fragments, as tests/test_brand_census.py does, so no
 * file added here carries the literal (that census counts it per file).
 */

import { describe, expect, it } from "vitest";

const SOURCES = import.meta.glob("../**/*.css", {
  query: "?raw",
  eager: true,
  import: "default",
}) as Record<string, string>;

const FIXTURE_NAME = "fontWeightCensusFixture.css";
const FONTS_NAME = "styles/fonts.css";
const PROPERTY = ["font", "weight"].join("-");
const RAW_WEIGHT = new RegExp(`${PROPERTY}\\s*:\\s*\\d`, "g");
const AT_FACE = "@font-" + "face";
const FACE_BLOCK = new RegExp(`${AT_FACE}\\s*\\{[^}]*\\}`, "g");

/** Raw numeric weights in one stylesheet, before any stripping. */
function rawCount(css: string): number {
  return (css.match(RAW_WEIGHT) ?? []).length;
}

/** Raw numeric weights left once the face at-rule blocks are removed. */
function rawWeights(css: string): number {
  return rawCount(css.replace(FACE_BLOCK, ""));
}

const PATHS = Object.keys(SOURCES);
const keyEnding = (name: string): string | undefined => PATHS.find((p) => p.endsWith(name));

describe("raw numeric weight census", () => {
  it("scans more than 20 stylesheets", () => {
    expect(PATHS.length).toBeGreaterThan(20);
  });

  it("finds no raw numeric weight outside the face at-rule blocks", () => {
    const offenders = PATHS.filter((p) => !p.endsWith(FIXTURE_NAME))
      .filter((p) => rawWeights(SOURCES[p]) > 0);
    expect(offenders).toEqual([]);
  });

  it("the planted fixture, a plain rule, is seen once", () => {
    const key = keyEnding(FIXTURE_NAME);
    expect(key).toBeDefined();
    expect(rawWeights(SOURCES[key as string])).toBe(1);
  });

  it("the inside-block control: fonts.css has raw weights, all inside blocks", () => {
    const key = keyEnding(FONTS_NAME);
    expect(key).toBeDefined();
    const css = SOURCES[key as string];
    expect(rawCount(css)).toBeGreaterThanOrEqual(1);
    expect(rawWeights(css)).toBe(0);
  });
});
