/**
 * Test-support for capture-text rendering (Phase 14, ESS-03). The category check here is
 * an independent oracle: it is NOT how the escape is implemented (that is an explicit
 * range table in format/captureText.ts).
 */

import { expect } from "vitest";

import { escapeCapture } from "../format/captureText.ts";

const LIVE = /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\p{Cs}]/u;

/** True when the string still holds a control, format, separator or surrogate code point. */
export function hasLiveCaptureChar(s: string): boolean {
  return LIVE.test(s);
}

/**
 * Assert an element renders `raw` as escaped, isolated capture text: textContent equals
 * the escape, nothing live remains, and a bdi wraps it (the element itself or a descendant).
 */
export function expectCaptureRendered(el: Element, raw: string): void {
  const text = el.textContent ?? "";
  expect(text).toBe(escapeCapture(raw));
  expect(hasLiveCaptureChar(text)).toBe(false);
  const bdi = el.tagName.toLowerCase() === "bdi" ? el : el.querySelector("bdi");
  expect(bdi).not.toBeNull();
}
