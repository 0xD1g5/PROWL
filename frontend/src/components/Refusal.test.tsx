/**
 * `Refusal` -- the three arms, and the retry affordance it now may omit.
 *
 * **WHY THIS FILE EXISTS, given `ErrorPanel.test.tsx` already covers both retry arms.**
 * It covers them at `ErrorPanel`'s level. Plan 06-05 makes `Refusal.onRetry` optional so
 * `06-UI-SPEC.md` sections E and F can render a refusal with no retry button, and the
 * plan's stated gate for that change is the typechecker. The typechecker proves every
 * existing CALLER still compiles. It does not prove the PASS-THROUGH is honest: a
 * `Refusal` that ignored the prop and supplied a retry of its own -- `onRetry={onRetry ??
 * (() => {})}`, the obvious way to keep an older required signature working -- typechecks,
 * satisfies every assertion in `ErrorPanel.test.tsx`, and satisfies
 * `SessionList.test.tsx`'s "Try again is offered" case, while making the omitted arm
 * impossible. The omitted direction is the whole point of the widening and nothing
 * asserted it, so it is asserted here (recorded as a Rule 2 addition in
 * `06-05-SUMMARY.md`).
 *
 * The three-arm dispatch is covered in both directions for the same reason: each arm
 * passes `onRetry` separately, so an arm that dropped it is invisible to a test of the
 * other.
 */

import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ApiError } from "../api/client.ts";
import { Refusal } from "./Refusal.tsx";

/** A real `_error_body` payload: the shape `backend/app.py` writes. */
const REFUSAL = {
  error:
    "sort must be one of the accepted columns; 'essidd' is not one of them",
  tier: 2,
  operand: "sort",
};

const parsed = () => new ApiError(422, REFUSAL, JSON.stringify(REFUSAL));
/** Arm 2: something answered with a body this client cannot read as a refusal. */
const unparsed = () => new ApiError(502, null, "<html>Bad Gateway</html>");

describe("Refusal — arm 1, a parsed API refusal", () => {
  it("offers a retry when one is supplied, and invokes it", async () => {
    const onRetry = vi.fn();
    render(<Refusal error={parsed()} onRetry={onRetry} />);

    expect(screen.getByTestId("error-panel-message").textContent).toBe(
      REFUSAL.error,
    );
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  /**
   * D-93 arms 2 and 3 -- the network table's 404, 422 and 500. Retrying sends the
   * identical failing request again, so the button would be a claim about what the
   * operator can do that the request cannot keep.
   *
   * The server's sentence is still asserted present. Omitting the retry must not be
   * achieved by rendering less of what the server said: "no button" and "no refusal" are
   * different states and a test that only checked for the button's absence would pass
   * against a component that rendered nothing at all.
   */
  it("renders the server's sentence with NO retry button when none is supplied", () => {
    render(<Refusal error={parsed()} />);

    expect(screen.getByTestId("error-panel-message").textContent).toBe(
      REFUSAL.error,
    );
    expect(screen.getByTestId("error-panel-operand").textContent).toBe(
      "operand: sort",
    );
    expect(screen.getByTestId("error-panel-heading").textContent).toContain(
      "422",
    );
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("Refusal — arm 2, an unreadable body", () => {
  it("carries the bytes received through, with a retry when supplied", () => {
    render(<Refusal error={unparsed()} onRetry={() => {}} />);

    expect(screen.getByTestId("error-panel-message").textContent).toBe(
      "<html>Bad Gateway</html>",
    );
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("omits the retry on this arm too when none is supplied", () => {
    render(<Refusal error={unparsed()} />);

    expect(screen.getByTestId("error-panel-message").textContent).toBe(
      "<html>Bad Gateway</html>",
    );
    expect(screen.queryByRole("button")).toBeNull();
  });
});

describe("Refusal — arm 3, no answer arrived", () => {
  /**
   * The transport arm has NO retry affordance and this plan does not add one -- checked,
   * not overlooked (06-05-PLAN task 3 asks the question explicitly). It renders a plain
   * `role="alert"` sentence carrying the transport's own message, and `onRetry` is not
   * reachable from it. Whether the dev-server-is-down case deserves a retry is a copy
   * decision for the view that needs it, not a silent side effect of making a prop
   * optional.
   */
  it("prints the transport's own words and offers nothing, with or without onRetry", () => {
    const { unmount } = render(
      <Refusal error={new TypeError("Failed to fetch")} onRetry={() => {}} />,
    );
    expect(screen.getByTestId("transport-failure").textContent).toBe(
      "Failed to fetch",
    );
    expect(screen.getByTestId("transport-failure").getAttribute("role")).toBe(
      "alert",
    );
    expect(screen.queryByRole("button")).toBeNull();
    unmount();

    render(<Refusal error={new TypeError("Failed to fetch")} />);
    expect(screen.getByTestId("transport-failure").textContent).toBe(
      "Failed to fetch",
    );
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("prints a non-Error rejection as itself", () => {
    render(<Refusal error="the dev server is not running" />);
    expect(screen.getByTestId("transport-failure").textContent).toBe(
      "the dev server is not running",
    );
  });
});

/**
 * T-06-13's mitigation, which did not previously EXIST as a check.
 *
 * `06-05-PLAN.md`'s threat register and `06-UI-SPEC.md` section E both state that the two
 * stock apology phrases "are grep-enforced absent from `frontend/src`". MEASURED at the
 * start of this plan: nothing in this repo enforced that. `tests/test_frontend_is_offline.py`
 * scans the same tree but only for remote URLs, and a plain grep for the first phrase
 * returned ONE hit -- `Refusal.tsx:6`, a comment forbidding it, reviewed and accepted in
 * Phase 5 (`05-UI-REVIEW.md` line 123). So the invariant was asserted in three documents
 * and checked by none, and was false as stated. That comment is reworded (see
 * `Refusal.tsx`'s docstring) and the check lives here.
 *
 * WHY `import.meta.glob` AND NOT `node:fs`. The first draft walked the tree with
 * `readdirSync`, all seven cases went green, and `tsc --noEmit` then failed with TS2307 on
 * `node:path` and TS2591 on `process` -- `@types/node` is deliberately not a dependency.
 * `src/vite-env.d.ts`'s own docstring records this exact attempt and its abandonment from
 * plan 05-12. The glob form is also the more honest one: the pattern is resolved by the
 * bundler relative to THIS module, so it cannot drift with the runner's working directory
 * the way a `process.cwd()`-rooted walk can.
 *
 * ON THE ANTI-VACUITY FLOORS. An absence claim over a glob that matched nothing is the
 * phase's standing hazard in its plainest form, and STATE.md records the measured near
 * miss: a 17-file census passed `assert files` while blind to every `.tsx` and `.css`.
 * The floors below are therefore PER EXTENSION, not a single total -- a pattern that
 * matched only `.ts` modules would clear a combined floor while examining none of the
 * components and none of the stylesheets where operator-facing copy actually lives.
 * Measured at the time of writing: 26 `.tsx`, 19 `.ts`, 16 `.css`.
 *
 * The phrases are built from fragments rather than written as literals, for the same
 * reason this file's subject does not write them: a check whose own source is a hit is
 * not a check.
 */
describe("no house apology reaches the frontend (D-17, T-06-13)", () => {
  /** Assembled at runtime so this file is not itself a hit. */
  const FORBIDDEN = [
    ["Something", "went", "wrong"].join(" "),
    ["An", "error", "occurred"].join(" "),
  ];

  /** Every source file under `src/`, as text. `../` from here is `src/`. */
  const SOURCES = import.meta.glob("../**/*.{ts,tsx,css}", {
    query: "?raw",
    eager: true,
    import: "default",
  });

  it("finds no stock apology in any frontend source file", () => {
    const paths = Object.keys(SOURCES);

    // Per-extension floors. Raise these deliberately; never lower one to make a run pass.
    const count = (ext: string) => paths.filter((p) => p.endsWith(ext)).length;
    expect(count(".tsx"), "no .tsx files were scanned").toBeGreaterThanOrEqual(20);
    expect(count(".ts"), "no .ts files were scanned").toBeGreaterThanOrEqual(8);
    expect(count(".css"), "no .css files were scanned").toBeGreaterThanOrEqual(10);

    const hits: string[] = [];
    for (const [path, text] of Object.entries(SOURCES)) {
      for (const phrase of FORBIDDEN) {
        if (text.toLowerCase().includes(phrase.toLowerCase())) {
          hits.push(`${path} :: ${phrase}`);
        }
      }
    }
    expect(hits, "a stock apology phrase is present in frontend/src").toEqual([]);
  });
});
