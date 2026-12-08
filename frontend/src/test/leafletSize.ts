/**
 * jsdom has no layout, so Leaflet's getSize() reads clientWidth / clientHeight as 0 x 0 and
 * fitBounds lands at zoom 0 (RESEARCH Pitfall 2). Stub both on HTMLElement.prototype for a
 * test and call the returned function to restore.
 */
export function stubContainerSize(width: number, height: number): () => void {
  const saved = {
    clientWidth: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientWidth"),
    clientHeight: Object.getOwnPropertyDescriptor(HTMLElement.prototype, "clientHeight"),
  };
  Object.defineProperty(HTMLElement.prototype, "clientWidth", {
    configurable: true,
    get: () => width,
  });
  Object.defineProperty(HTMLElement.prototype, "clientHeight", {
    configurable: true,
    get: () => height,
  });
  return () => {
    for (const key of ["clientWidth", "clientHeight"] as const) {
      const d = saved[key];
      if (d) Object.defineProperty(HTMLElement.prototype, key, d);
      else delete (HTMLElement.prototype as unknown as Record<string, unknown>)[key];
    }
  };
}
