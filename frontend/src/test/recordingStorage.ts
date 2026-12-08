/**
 * Storage stand-ins shared across the frontend suite (D-102, D-124).
 *
 * Hoisted out of `routes/NetworkTable.test.tsx` in 07-03 so the Phase 07 disclosure
 * tests (07-05) can seed a read and record writes with the SAME stand-in the D-102 test
 * already proved reaches the application.
 */

/**
 * A Storage stand-in that records every write. NOT `vi.spyOn(Storage.prototype, …)`:
 * measured under Node 26 + vitest 4.1.11 + jsdom, the global `Storage` is Node's own
 * webstorage class, NOT the prototype of jsdom's `sessionStorage` (a direct
 * `sessionStorage.setItem` recorded 0 spy calls), and `localStorage` is Node's
 * experimental getter, which is `undefined` without `--localstorage-file`. A prototype
 * spy therefore observes nothing here, so both globals are replaced instead. The
 * harness's `afterEach` `vi.unstubAllGlobals()` restores them.
 *
 * `seed` makes reads answerable: `getItem(key)` returns `seed[key]` when `seed` OWNS
 * that key (`Object.hasOwn`, so `getItem("__proto__")` or `getItem("toString")` is
 * `null`, never a prototype member), else `null`. Reads are NOT recorded — `writes`
 * lists writes only, so a test asserting "no writes" is not reddened by a read. Writes
 * do not update `seed`; the stand-in records intent, it does not emulate persistence.
 */
export function recordingStorage(
  name: string,
  writes: string[],
  seed?: Record<string, string>,
): Storage {
  return {
    length: 0,
    key: () => null,
    getItem: (key: string) =>
      seed !== undefined && Object.hasOwn(seed, key) ? (seed[key] ?? null) : null,
    setItem: (key: string) => {
      writes.push(`${name}.setItem(${key})`);
    },
    removeItem: (key: string) => {
      writes.push(`${name}.removeItem(${key})`);
    },
    clear: () => {
      writes.push(`${name}.clear()`);
    },
  };
}

/**
 * A Storage whose every member throws — what a browser with storage disabled (or a
 * quota / security refusal) presents. For the fallback rows in 07-05: a disclosure
 * preference that cannot be read or written must degrade to the revealed default
 * (D-122 / D-124), not crash the route.
 */
export function throwingStorage(): Storage {
  const refuse = (): never => {
    throw new DOMException("storage unavailable", "SecurityError");
  };
  return {
    get length(): number {
      return refuse();
    },
    key: refuse,
    getItem: refuse,
    setItem: refuse,
    removeItem: refuse,
    clear: refuse,
  };
}
