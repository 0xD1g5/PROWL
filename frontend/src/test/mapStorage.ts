/**
 * A persisting Storage stand-in (11 Pitfall 6, the D-291 round trip).
 *
 * `recordingStorage` records intent and deliberately does NOT persist, so a table that is
 * unmounted and remounted under it re-reads its seed, never what it wrote. The cross-view
 * round-trip tests need the second mount to see the first mount's writes, so this stand-in
 * keeps them in a `Map`.
 *
 * Same contract as `recordingStorage` otherwise: every write is pushed into `writes` as
 * `${name}.setItem(${key})` / `${name}.removeItem(${key})` / `${name}.clear()`, reads are
 * not recorded, and the seed is copied in by OWNED keys only (`Object.hasOwn`), so
 * `getItem("__proto__")` or `getItem("toString")` is `null`, never a prototype member.
 * The seed object itself is never mutated.
 */
export function mapStorage(
  name: string,
  writes: string[],
  seed?: Record<string, string>,
): Storage {
  const store = new Map<string, string>();
  if (seed !== undefined) {
    for (const key of Object.keys(seed)) {
      if (Object.hasOwn(seed, key)) store.set(key, String(seed[key]));
    }
  }
  return {
    get length(): number {
      return store.size;
    },
    key: (index: number) => [...store.keys()][index] ?? null,
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => {
      writes.push(`${name}.setItem(${key})`);
      store.set(key, String(value));
    },
    removeItem: (key: string) => {
      writes.push(`${name}.removeItem(${key})`);
      store.delete(key);
    },
    clear: () => {
      writes.push(`${name}.clear()`);
      store.clear();
    },
  };
}
