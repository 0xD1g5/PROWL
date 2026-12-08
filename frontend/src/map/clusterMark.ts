/**
 * The cluster mark: a text-only DOM node.
 *
 * D-245 a node, never a string. It is built with createElement, setAttribute, textContent
 * and appendChild only, and the four data-lens-* keys sit on the ROOT so the Phase 9
 * `--lens-c` rules colour the ring and badge by inheritance. D-240 the badge, D-241 the
 * stripes (mixed band only), R-10-5 the grouped count, R-10-6 the badge glyphs, R-10-8 the
 * stripe order, R-10-10 closed vocabularies: every attribute value comes from a key type
 * or the literal "mixed", so no vendor name or SSID can enter a mark.
 *
 * A fresh node per call: Leaflet's DivIcon moves the node it is given.
 */

import { securityGlyph } from "../components/SecurityChip.tsx";
import { clusterChangesText } from "../format/compare.ts";
import { count } from "../format/count.ts";
import { clusterSize, type ClusterSummary } from "./cluster.ts";

function el(tag: string, className: string): HTMLElement {
  const node = document.createElement(tag);
  node.setAttribute("class", className);
  return node;
}

export function clusterMark(s: ClusterSummary): HTMLElement {
  const root = el("div", "ap-cluster");
  root.setAttribute("aria-hidden", "true");
  root.setAttribute("data-cluster-size", clusterSize(s.count));
  root.setAttribute("data-cluster-tier", s.estimated ? "estimated" : "measured");
  root.setAttribute("data-lens-security", s.security);
  root.setAttribute("data-lens-band", s.band);
  root.setAttribute("data-lens-vendor", s.vendor);
  root.setAttribute("data-lens-signal", s.signal);

  const ring = el("div", "ap-cluster__ring");
  if (s.band === "mixed") {
    const stripes = el("span", "ap-cluster__stripes");
    for (const band of s.bands) {
      const stripe = el("span", "ap-cluster__stripe");
      stripe.setAttribute("data-lens-band", band);
      stripes.appendChild(stripe);
    }
    ring.appendChild(stripes);
  }
  const num = el("span", "ap-cluster__count");
  num.textContent = count(s.count);
  ring.appendChild(num);
  root.appendChild(ring);

  const glyph = securityGlyph(s.security);
  if (glyph !== undefined) {
    const badge = el("span", "ap-cluster__badge");
    badge.textContent = glyph;
    root.appendChild(badge);
  }
  if (s.changes > 0) {
    // U+00B1 plus the count, from format/compare.ts; neutral, never --lens-c (D-468).
    const pill = el("span", "ap-cluster__changes");
    pill.textContent = clusterChangesText(s.changes);
    root.appendChild(pill);
  }
  return root;
}
