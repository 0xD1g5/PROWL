/**
 * The CLOSED post-quantum bucket vocabulary (PQC-02, D-165) and the labels over it.
 *
 * **The values are typed from the server source, not sampled from a page of data.**
 * `backend/pqc.py::PQC_BUCKETS` was read: `broken_today`, `quantum_vulnerable`,
 * `quantum_weakened`, `pqc_safe`, `unknown` -- five, in weakest-first order. That order
 * is the server's tuple order, the PQC filter's display order and the sort ordinal's
 * order (D-156, D-162), so it is held here as an ORDERED array and tested as one.
 *
 * ref-drive populates `broken_today`, `quantum_vulnerable`, `quantum_weakened` and
 * `unknown`; `pqc_safe` holds **0**.
 *
 * **`pqc_safe` holds ZERO rows on ref-drive and is FIXTURE-ONLY** -- the `wpa3` precedent in
 * `vocabulary.ts`. It is in the list because the rule can emit it (through an allowlist
 * that ships empty, D-145 arm 6), not because the capture exercises it. No ref-drive-backed
 * test may claim to exercise the `PQC-safe` chip.
 *
 * **`unknown` is a REAL populated value, never an absence** (D-92): ref-drive rows carry
 * it. It is distinct from a null verdict, which renders `UnknownValue`, never this label.
 *
 * This module holds labels and order ONLY. It never maps selectors, CSV tokens or the
 * engine's security class to a bucket: the server decides every bucket (D-149, RESEARCH
 * Anti-Patterns) and the browser lays out what it decided. D-88: the label is what the
 * operator reads; the server's verbatim bucket travels in `data-pqc` and `title`.
 *
 * Pure: no React, no DOM, no network. Its one import is the shared `ownLabel` (WR-01).
 */
import { ownLabel } from "./vocabulary.ts";

/** The five values `backend/pqc.py::PQC_BUCKETS` holds, in the server's order. */
export const PQC_BUCKETS = [
  "broken_today",
  "quantum_vulnerable",
  "quantum_weakened",
  "pqc_safe",
  "unknown",
] as const;

/**
 * The five labels, locked by D-165. Pairwise distinct (asserted as a set-size check), and
 * none reads as an endorsement. Typed `Record<string, string>` because an arbitrary string
 * can arrive here from the wire or the URL, as with `SECURITY_LABEL`.
 */
export const PQC_LABEL: Record<string, string> = {
  broken_today: "Broken today",
  quantum_vulnerable: "Quantum-vulnerable",
  quantum_weakened: "Quantum-weakened",
  pqc_safe: "PQC-safe",
  unknown: "Unknown",
};

/**
 * A bucket's label; an unrecognised value (including any `Object.prototype` member name)
 * renders as itself through {@link ownLabel}. Returns TEXT, never a class name.
 */
export const pqcLabel = (v: string): string => ownLabel(PQC_LABEL, v);
