/**
 * `PostureCard` `idPrefix` (10.2-21): omitted, the generated ids are what they have always
 * been (so `/pqc` is unchanged); given, every generated id carries the prefix and the
 * `aria-labelledby` / `aria-describedby` targets follow.
 */

import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { cardCopy } from "../format/posture.ts";
import { postureRef } from "../test/fixtures.ts";
import { PostureCard } from "./PostureCard.tsx";

function show(idPrefix?: string) {
  const view = cardCopy("buckets", postureRef, { sessionKey: "k1" });
  if (view === null) throw new Error("fixture has no buckets card");
  return render(
    <MemoryRouter>
      <PostureCard view={view} idPrefix={idPrefix} />
    </MemoryRouter>,
  );
}

const ids = (c: HTMLElement) => Array.from(c.querySelectorAll("[id]")).map((e) => e.id);

describe("PostureCard idPrefix", () => {
  it("omitted: ids are the unprefixed card-key ids", () => {
    const { container } = show();
    expect(ids(container)).toContain("posture-buckets-title");
    expect(ids(container)).toContain("posture-buckets-denom");
    expect(container.querySelector(".posture-card")?.getAttribute("aria-labelledby")).toBe(
      "posture-buckets-title",
    );
  });

  it("an empty prefix is the same as none", () => {
    expect(ids(show("").container)).toEqual(ids(show().container));
  });

  it("given: every generated id carries the prefix and the references follow", () => {
    const { container } = show("side-a");
    expect(ids(container)).toEqual(["side-a-posture-buckets-title", "side-a-posture-buckets-denom"]);
    expect(container.querySelector(".posture-card")?.getAttribute("aria-labelledby")).toBe(
      "side-a-posture-buckets-title",
    );
    expect(container.querySelector("table")?.getAttribute("aria-describedby")).toBe(
      "side-a-posture-buckets-denom",
    );
  });
});
