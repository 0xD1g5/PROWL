/**
 * Running an assertion under a chosen timezone — the mechanism V-14 is built on.
 *
 * **Why `process` is declared here rather than pulled in from `@types/node`.**
 * `tsconfig.json` types `src/` for the BROWSER (`lib: ["ES2022", "DOM", ...]`,
 * `types: ["vitest/globals"]`), and `process` is not part of that surface. Adding
 * `@types/node` to make one test helper typecheck would widen the ambient types for
 * every file under `src/`, including the application code, so a component could
 * reference `process.env` or `Buffer` and still typecheck — while failing in the
 * browser it actually ships to. A narrow local declaration of exactly the one
 * property this helper touches keeps that surface closed. It is confined to `src/test/`
 * for the same reason.
 *
 * **Verified in this Node (v26.10.0), not assumed:** a runtime assignment to
 * `process.env.TZ` IS honoured by subsequent `Date` construction and formatting.
 *
 *     process.env.TZ = "UTC";        new Date("2025-09-16T19:42:00").toString()
 *       -> Tue Sep 16 2025 19:42:00 GMT+0000
 *     process.env.TZ = "Asia/Tokyo"; new Date("2025-09-16T19:42:00").toString()
 *       -> Tue Sep 16 2025 19:42:00 GMT+0900
 *
 * That measurement is what makes the in-process arm meaningful. `npm run test:tz`
 * additionally runs the file as two separate PROCESSES with `TZ` in the environment,
 * which covers anything that reads the zone once at module load and would therefore
 * be blind to a later reassignment.
 */

declare const process: { env: Record<string, string | undefined> };

/**
 * The zones V-14 runs every assertion under.
 *
 * `UTC` and `Asia/Tokyo` are the two the validation row names: nine hours apart and
 * neither observes DST, so a viewer-clock leak shows up as a clean reproducible
 * offset rather than a seasonal one that only reproduces half the year.
 *
 * **`America/Denver` is a THIRD zone added during execution, because the two named
 * ones are provably not sufficient on their own.** Measured: a `Date`-based
 * implementation that parses the naive string in the viewer's zone AND reads it back
 * with LOCAL getters round-trips the digits exactly, so it renders identically under
 * `UTC` and `Asia/Tokyo` and the two-zone arm passes it. That is not a gap in the
 * arm; it is the "coincidence" 05-RESEARCH names, and it is why such an
 * implementation is dangerous rather than merely wrong.
 *
 * A DST-OBSERVING zone breaks the coincidence, which is the research's own predicted
 * failure mode made into a test. Measured in Node v26.10.0:
 *
 *     TZ=UTC            new Date("2025-03-09T02:30:00").getHours()  ->  2
 *     TZ=Asia/Tokyo     new Date("2025-03-09T02:30:00").getHours()  ->  2
 *     TZ=America/Denver new Date("2025-03-09T02:30:00").getHours()  ->  3
 *
 * 02:30 on 2025-03-09 does not exist in Denver -- the clocks jump 02:00 to 03:00 --
 * so the parse silently relocates it and the card would report a drive starting an
 * hour after it did. Denver is also the zone the ref-drive regression drive was actually
 * recorded in, so this is the operator's real clock and not a contrived one.
 */
export const ZONES = ["UTC", "Asia/Tokyo", "America/Denver"] as const;

/** Run `fn` with `process.env.TZ` set to `tz`, restoring the previous value after. */
export function underTz<T>(tz: string, fn: () => T): T {
  const previous = process.env.TZ;
  process.env.TZ = tz;
  try {
    return fn();
  } finally {
    process.env.TZ = previous;
  }
}
