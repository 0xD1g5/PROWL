/**
 * `refusalFrom` keeps a refusal's `deleted` only in its three-string shape (T-17-74).
 */

import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, getJson } from "./client.ts";

function stubBody(body: unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body), { status: 422 })),
  );
}

async function refusalOf(body: unknown): Promise<ApiError> {
  stubBody(body);
  try {
    await getJson("/x");
  } catch (e) {
    return e as ApiError;
  }
  throw new Error("expected a rejection");
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ApiError.refusal.deleted", () => {
  it("carries a well-formed deleted field", async () => {
    const err = await refusalOf({
      error: "gone",
      tier: 1,
      deleted: { session_key: "k", label: "L", deleted_utc: "2026-10-05T14:30:00Z" },
    });
    expect(err.refusal?.deleted).toEqual({ session_key: "k", label: "L", deleted_utc: "2026-10-05T14:30:00Z" });
  });

  it("drops a malformed deleted field", async () => {
    const err = await refusalOf({ error: "gone", tier: 1, deleted: { session_key: "k", label: 3 } });
    expect(err.refusal).not.toBeNull();
    expect(err.refusal?.deleted).toBeUndefined();
  });
});
