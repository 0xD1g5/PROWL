/**
 * `Button` -- UI-SPEC section 10. **Exactly three variants and no others.**
 *
 * `primary`, `secondary` and `danger`. No ghost variant, no size variants. `danger`
 * exists only for the query view's `Delete query` and `Replace "{name}"` confirmations
 * (10.1-UI-SPEC A-10.1-2) and the session `DeleteSessionsDialog` confirm (17-UI-SPEC); it is built from the danger tokens, is not an accent, and
 * no other control may wear it. Before Phase 10.1 the app had no destructive action, so
 * `--color-danger` was only a DATA colour (integrity mismatch) and an error accent.
 *
 * Focus is always visible: `outline: 2px solid var(--color-accent); outline-offset: 2px`,
 * declared in Button.css. Suppressing that outline without supplying a replacement
 * indicator is an accessibility-floor contract violation, and the suppressing
 * declaration appears nowhere in frontend/src -- a repo-wide grep enforces it, so this
 * comment states the rule without spelling the forbidden literal out.
 */

import type { ComponentPropsWithRef } from "react";
import "./Button.css";

/** The complete set. Widening this union is a UI-SPEC amendment, not a refactor. */
export type ButtonVariant = "primary" | "secondary" | "danger";

/**
 * `ref` is accepted (React 19 passes it as a prop) and lands on the `<button>`, so a caller
 * can move focus to a Button without looking it up in the DOM (review WR-08).
 */
export interface ButtonProps extends ComponentPropsWithRef<"button"> {
  variant: ButtonVariant;
}

export function Button({ variant, className, type, ...rest }: ButtonProps) {
  return (
    <button
      // Default to "button", not the HTML default "submit". A bare <button> inside a
      // form submits it; none of this phase's buttons are submit buttons, and an
      // accidental submit would be a navigation the operator did not ask for.
      type={type ?? "button"}
      className={`btn btn--${variant}${className ? ` ${className}` : ""}`}
      {...rest}
    />
  );
}
