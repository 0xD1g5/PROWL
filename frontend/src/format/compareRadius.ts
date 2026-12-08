/**
 * Coverage-radius stops for the comparison (D-489, D-492, D-508). No imports on purpose:
 * compare.ts and compareState.ts both need DEFAULT_RADIUS_M and importing either way would
 * form a cycle. Pinned against backend/limits.py by tests/test_compare_radius_stops.py; the
 * first and last stop ARE the backend range.
 */
export const RADIUS_STOPS_M: readonly number[] = Object.freeze([50, 100, 150, 200, 250, 300]);

export const DEFAULT_RADIUS_M = 150;
