/**
 * vitest global setup, loaded via `test.setupFiles` in vite.config.ts.
 *
 * Kept deliberately small. Every shim below is commented with why it exists, because
 * an unexplained jsdom polyfill is indistinguishable from one that is no longer needed.
 */
import { afterEach } from "vitest";
import { cleanup } from "@testing-library/react";

// RTL's auto-cleanup only registers itself when a global `afterEach` exists at import
// time under certain runner configurations. Registering it explicitly is cheap and
// makes the guarantee independent of that detection: without it, components from one
// test stay mounted in `document.body` and the next test's `getByText` can match a
// node the test under examination never rendered -- a passing assertion about the
// wrong DOM, which is this project's recurring failure mode in a new costume.
afterEach(() => {
  cleanup();
});

// jsdom 30.1.1 has no HTMLDialogElement.showModal / close (measured 2026-10-12:
// `typeof el.showModal === "undefined"`). Production never falls back to a non-modal
// render; this stub only lets a component's native-dialog calls run under test. It marks
// the dialog open, and close() sets returnValue when given and dispatches a "close" Event.
// Escape is simulated in tests with a cancelable "cancel" Event.
const dialogProto = (globalThis as { HTMLDialogElement?: { prototype: HTMLDialogElement } })
  .HTMLDialogElement?.prototype;
if (dialogProto && typeof dialogProto.showModal !== "function") {
  dialogProto.showModal = function showModal(this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  dialogProto.close = function close(this: HTMLDialogElement, returnValue?: string) {
    if (returnValue !== undefined) this.returnValue = returnValue;
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };
}
