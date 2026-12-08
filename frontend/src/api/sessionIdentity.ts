/**
 * The session identity the stale-link gate resolved, handed to the per-id reads (CR-01).
 *
 * A session id can be reused by a different drive (delete, then ingest). A payload cached
 * under `["map", 2]` for the old holder must never answer a read for the new one, and the
 * map's `staleTime: Infinity` would otherwise serve it with no refetch. So the per-id read
 * keys carry the `session_key` the gate verified: `["map", id, sessionKey]`, and an entry
 * cached for one drive can never be looked up for another.
 *
 * Rules:
 * - Only `SessionLinkGate`'s `live` arm may provide this context. No other component may
 *   render the Provider.
 * - The gate's `missing` arm and its invalid-id early return render the view with no
 *   provider on purpose, so their reads land in the null bucket. That is safe: a missing
 *   id has no live holder whose cache could be confused, and an invalid id makes no request.
 * - The id check in `useSessionIdentityKey` exists because a component inside a gated view
 *   that reads another id must not borrow this identity.
 * - A null key is the ungated bucket (a view rendered outside the gate, such as in a test).
 */

import { createContext, useContext } from "react";

export type SessionIdentity = { id: number; sessionKey: string };

export const SessionIdentityContext = createContext<SessionIdentity | null>(null);

/** The gate-resolved `session_key` for `id`, or null when none applies to this id. */
export function useSessionIdentityKey(id: number): string | null {
  const ctx = useContext(SessionIdentityContext);
  return ctx !== null && ctx.id === id ? ctx.sessionKey : null;
}
