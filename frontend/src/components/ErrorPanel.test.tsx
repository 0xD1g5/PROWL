/**
 * `ErrorPanel` — D-17's one refusal renderer, and T-05-45's XSS arm.
 *
 * The bodies below are REAL. The 413 string was generated from `backend/limits.py`
 * (`RequestSizeLimitMiddleware._refuse`) against the module's own resolved ceiling,
 * not transcribed from memory; the 400 is `post_ingest`'s `OPERAND_NEITHER_SUPPLIED`
 * guard, copied from `backend/app.py`. A paraphrased fixture would make the verbatim
 * claim a test of this file's own prose rather than of the server's.
 */

import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ErrorPanel } from "./ErrorPanel.tsx";
import { refusalFromBody } from "../api/upload.ts";

/**
 * `backend/limits.py`'s 413, exactly as the ASGI middleware writes it. Note there is
 * NO `error` key and NO `tier`: the ceiling is enforced below the framework and never
 * reaches `backend/app.py::_error_body`.
 */
const BODY_413 = {
  detail:
    "request body is 5368709120 bytes, above the 4294967296 this server accepts -- upload one session at a time, or ingest the folder in place with the folder route",
  measured_bytes: 5368709120,
  max_bytes: 4294967296,
};

/** `post_ingest`'s neither-supplied guard, through `_error_body`. */
const BODY_400 = {
  error:
    "this request supplied NEITHER a server-side folder nor any uploaded file; exactly one of them is required -- send 'folder' to ingest a capture the server can already see, or send 'files' to upload one",
  tier: 2,
  operand: "OPERAND_NEITHER_SUPPLIED",
};

describe("ErrorPanel", () => {
  it("renders the 413's sentence character-for-character", () => {
    const refusal = refusalFromBody(BODY_413);
    expect(refusal, "the 413 body was not recognised as a refusal").not.toBeNull();

    render(<ErrorPanel status={413} refusal={refusal!} />);

    // STRICT EQUALITY against the full server string, not a substring of a prefix:
    // a truncation that kept the first clause would satisfy `toContain` and would be
    // exactly the defect D-15 forbids.
    expect(screen.getByTestId("error-panel-message").textContent).toBe(
      BODY_413.detail,
    );
  });

  it("renders the guard refusal verbatim with its operand and tier", () => {
    const refusal = refusalFromBody(BODY_400);
    render(<ErrorPanel status={400} refusal={refusal!} />);

    expect(screen.getByTestId("error-panel-message").textContent).toBe(
      BODY_400.error,
    );
    expect(screen.getByTestId("error-panel-operand").textContent).toBe(
      "operand: OPERAND_NEITHER_SUPPLIED",
    );
    // The heading carries the status and the tier the server actually assigned.
    const heading = screen.getByTestId("error-panel-heading").textContent ?? "";
    expect(heading).toContain("400");
    expect(heading).toContain("tier: 2");
  });

  it("omits the tier from the heading when the server assigned none", () => {
    // The 413 has no tier. Printing one would be fabricating a value on the very
    // payload D-15 says must arrive unaltered.
    const refusal = refusalFromBody(BODY_413);
    render(<ErrorPanel status={413} refusal={refusal!} />);
    const heading = screen.getByTestId("error-panel-heading").textContent ?? "";
    expect(heading).toContain("413");
    expect(heading).not.toContain("tier");
  });

  it("omits the operand line when the refusal carries no operand", () => {
    const refusal = refusalFromBody(BODY_413);
    render(<ErrorPanel status={413} refusal={refusal!} />);
    expect(screen.queryByTestId("error-panel-operand")).toBeNull();
  });

  it("offers no retry button unless one is supplied", () => {
    // A 413 or a GuardError from an upload gets NO retry: retrying the identical
    // request cannot succeed, and the button would be a lie about what the operator
    // can do.
    const refusal = refusalFromBody(BODY_413);
    render(<ErrorPanel status={413} refusal={refusal!} />);
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("offers a retry button when one is supplied, and calls it", async () => {
    const onRetry = vi.fn();
    const refusal = refusalFromBody(BODY_400);
    render(<ErrorPanel status={500} refusal={refusal!} onRetry={onRetry} />);

    const button = screen.getByRole("button", { name: "Try again" });
    await userEvent.click(button);
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("renders script markup in a refusal as literal text, creating no element", () => {
    // T-05-45. "Verbatim" means AS TEXT. The string below is a server-controlled
    // value reaching the DOM; React escapes a text child, and the assertion proves
    // the escaping rather than assuming it.
    const hostile = "<script>alert(1)</script> refused";
    const { container } = render(
      <ErrorPanel status={400} refusal={{ error: hostile, tier: 2 }} />,
    );

    // The literal text is present, angle brackets and all...
    expect(screen.getByTestId("error-panel-message").textContent).toBe(hostile);
    // ...and no element was created from it, inside the panel or in the document.
    expect(container.querySelector("script")).toBeNull();
    expect(document.querySelector("script")).toBeNull();
  });
});
