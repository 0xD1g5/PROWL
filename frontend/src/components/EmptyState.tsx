/**
 * `EmptyState` -- a zero surface with its copy supplied by the caller.
 *
 * **Phase 5 shape, and why it changed.** This was written for exactly one call site:
 * the session list's D-08 panel, with UI-SPEC section 8's heading, body and
 * `Upload session` button hard-coded inside it. Phase 6's network table has two more
 * zero surfaces -- `06-UI-SPEC.md` section C, filters matching nothing, and section D,
 * a page past the end of the result -- and neither is an error. A component that owns
 * its own copy cannot serve three call sites, and a second copy of this panel with
 * different words in it is how a layout drifts. So the copy moved OUT, to the three
 * callers, and the layout stayed here.
 *
 * The session list's three strings now live at `routes/SessionList.tsx`'s call site,
 * and the assertions that pinned them moved to `routes/SessionList.test.tsx`'s D-08
 * case -- which reads the real rendered route, so a call site passing different copy
 * reddens. That is a stronger guard than the one it replaced: the old assertions read
 * this component's literals and would have stayed green against a route that asked for
 * something else.
 *
 * **What this component still owns, and what it deliberately does not.** It owns the
 * layout: centred, `max-width: 480px`, `--space-2xl` vertical, heading at `--text-head`
 * over body at `--text-body`/muted, one button beneath. It owns no sentence. A reader
 * looking for the words on screen looks at the caller.
 *
 * **It never wears an error's chrome.** No `role="alert"`, no danger tint, no
 * `Refused` heading -- on all three surfaces this panel is the honest answer to a
 * perfectly good request (`06-UI-SPEC.md` section C says so in as many words). The
 * refusal path is `Refusal` -> `ErrorPanel`, and it is a different component on
 * purpose.
 *
 * **D-08 still holds at the session list's call site**: this panel sits BELOW the
 * metric row and never replaces it. The zeros stay on screen, honestly showing that
 * the database has nothing in it, while this panel carries the affordance. That rule
 * is the route's to keep -- `SessionList.test.tsx` asserts the row and the panel in one
 * render -- because it is a statement about composition, not about this element.
 */

import type { ReactNode, Ref } from "react";

import { Button } from "./Button.tsx";
import "./EmptyState.css";

export interface EmptyStateProps {
  /**
   * One sentence naming what is empty. A `string` and not a `ReactNode`, because a
   * heading is a sentence and nothing in any of the three surfaces wants markup in it.
   */
  heading: string;

  /**
   * What the operator can do about it, and the figures that make the zero legible.
   *
   * `ReactNode` rather than `string` because `06-UI-SPEC.md` section C's body embeds
   * the active-filter clause -- the same string the filter disclosure builds -- and
   * that clause may want emphasis inside an otherwise plain sentence.
   */
  body: ReactNode;

  /**
   * **OPTIONAL since F-UAT-1, and it was REQUIRED for a reason worth reading before this
   * is treated as a relaxation.**
   *
   * The original rule: all three surfaces have a way out -- `Upload session`,
   * `Clear filters`, `Go to the last page` -- and an optional action would invite a fourth
   * that strands the operator in a zero state with nothing to press. That hazard is real
   * and unchanged.
   *
   * What the rule did not foresee is a surface where the way out DOES NOT EXIST. UAT drove
   * a session holding 0 APs with no filter active and read this, on screen, in a browser:
   *
   *     "No networks match these filters. This session holds 0 networks. None of them
   *      match No filters active. Clear the filters to see the full table."
   *
   * The required action forced `Clear filters` onto a view with no filters to clear -- a
   * control claiming an effect it does not have, which is exactly the objection D-14 raised
   * against a cancel button during Phase B of an upload, reached from the other direction.
   * A button that does nothing is a WORSE answer than no button, so the requirement is
   * lifted rather than satisfied with a lie. `06-UI-SPEC.md` § C1 is the one surface that
   * omits it, and it omits it deliberately: there is nothing to filter and nothing to reset.
   *
   * `variant` defaults to `primary`: the session list's button and section C's
   * `Clear filters` are both the only accent fill on their page. Section D's
   * `Go to the last page` passes `secondary`, because a page past the end is a
   * navigational slip and not the page's purpose.
   */
  action?: {
    label: string;
    onClick: () => void;
    variant?: "primary" | "secondary";
    /** Reaches the button without a DOM selector (the session list focuses it after a delete). */
    actionRef?: Ref<HTMLButtonElement>;
  };
}

export function EmptyState({ heading, body, action }: EmptyStateProps) {
  return (
    <div className="empty-state" data-testid="empty-state">
      <h2 className="empty-state__heading">{heading}</h2>
      <p className="empty-state__body">{body}</p>
      {action === undefined ? null : (
        <Button
          variant={action.variant ?? "primary"}
          onClick={action.onClick}
          ref={action.actionRef}
        >
          {action.label}
        </Button>
      )}
    </div>
  );
}
