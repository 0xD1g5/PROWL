/**
 * Wordmark -- 15-UI-SPEC Component Inventory 1; D-01 full logo, D-02 exact geometry copied
 * from docs/brand/prowl-logo.svg (don't redraw), D-03 colours by class through the brand
 * tokens, D-04 non-interactive, D-06 inline JSX with no namespace attribute and an
 * aria-label.
 */

import { useId } from "react";

import "./Wordmark.css";

const FIXES: ReadonlyArray<readonly [number, number]> = [
  [62, 160], [62, 154.92], [62, 149.84], [62, 144.76], [62, 139.68], [62, 134.6],
  [62, 129.52], [62, 124.44], [62, 119.36], [62, 114.28], [62, 109.2], [62, 104.12],
  [62, 99.03], [62, 93.95], [62, 88.87], [62, 83.79], [62, 78.71], [62, 73.63],
  [62, 68.55], [62, 63.47], [62, 58.39], [62, 53.31], [64.27, 50.5], [69.35, 50.5],
  [74.43, 50.5], [79.51, 50.5], [84.59, 50.5], [89.67, 50.5], [94.75, 50.5], [99.83, 50.5],
  [104.91, 50.5], [109.99, 50.5], [115.05, 50.93], [119.96, 52.2], [124.59, 54.29], [128.8, 57.12],
  [132.47, 60.62], [135.5, 64.69], [137.8, 69.22], [139.3, 74.06], [139.97, 79.1], [139.78, 84.17],
  [138.73, 89.13], [136.86, 93.85], [134.23, 98.19], [130.9, 102.02], [126.98, 105.23], [122.57, 107.74],
  [117.79, 109.47], [112.8, 110.37], [107.72, 110.5], [102.64, 110.5], [97.56, 110.5], [92.48, 110.5],
  [87.4, 110.5], [82.32, 110.5], [77.24, 110.5], [72.16, 110.5], [67.08, 110.5], [62, 110.5],
];

const TRACK_D =
  "M62 160 L62 154.92 L62 149.84 L62 144.76 L62 139.68 L62 134.6 L62 129.52 L62 124.44 L62 119.36 L62 114.28 L62 109.2 L62 104.12 L62 99.03 L62 93.95 L62 88.87 L62 83.79 L62 78.71 L62 73.63 L62 68.55 L62 63.47 L62 58.39 L62 53.31 L64.27 50.5 L69.35 50.5 L74.43 50.5 L79.51 50.5 L84.59 50.5 L89.67 50.5 L94.75 50.5 L99.83 50.5 L104.91 50.5 L109.99 50.5 L115.05 50.93 L119.96 52.2 L124.59 54.29 L128.8 57.12 L132.47 60.62 L135.5 64.69 L137.8 69.22 L139.3 74.06 L139.97 79.1 L139.78 84.17 L138.73 89.13 L136.86 93.85 L134.23 98.19 L130.9 102.02 L126.98 105.23 L122.57 107.74 L117.79 109.47 L112.8 110.37 L107.72 110.5 L102.64 110.5 L97.56 110.5 L92.48 110.5 L87.4 110.5 L82.32 110.5 L77.24 110.5 L72.16 110.5 L67.08 110.5 L62 110.5";
const R_BOWL_D = "M183 160 V50.5 H231.3 A19.5 19.5 0 0 1 231.3 89.5 H183";
const R_LEG_D = "M228.37 89.5 L263.3 164";
const W_D = "M442.22 10 L449.72 40 L479.72 160 L509.72 40 L539.72 160 L569.72 40 L577.22 10";
const L_D = "M613.04 40 V149.5 H665.04";

export function Wordmark() {
  const uid = useId();
  return (
    <svg className="wordmark" viewBox="0 0 716.54 210" role="img" aria-label="PROWL">
      <g>
        <mask id={`${uid}-fixes`} maskUnits="userSpaceOnUse" x="0" y="0" width="400" height="400">
          <rect width="400" height="400" fill="#fff" />
          {FIXES.map(([cx, cy]) => (
            <circle key={`${cx}-${cy}`} cx={cx} cy={cy} r="1.7" fill="#000" />
          ))}
        </mask>
        <path
          className="wordmark__ink"
          d={TRACK_D}
          fill="none"
          strokeWidth="21"
          strokeLinejoin="round"
          strokeLinecap="butt"
          mask={`url(#${uid}-fixes)`}
        />
        <circle className="wordmark__ink" cx="82" cy="90" r="4.11" fill="none" strokeWidth="1.46" opacity=".5" />
        <circle className="wordmark__ink" cx="106" cy="80.5" r="15" fill="none" strokeWidth="2.2" strokeDasharray="4.2 3.0" />
        <circle className="wordmark__fix" cx="106" cy="80.5" r="6" />
      </g>
      <clipPath id={`${uid}-cap40`}>
        <rect x="0" y="40" width="4000" height="120" />
      </clipPath>
      <g clipPath={`url(#${uid}-cap40)`}>
        <path className="wordmark__ink" d={R_BOWL_D} fill="none" strokeWidth="21" strokeLinejoin="miter" />
        <path className="wordmark__ink" d={R_LEG_D} strokeWidth="21" />
        <circle className="wordmark__ink" cx="356.9" cy="100" r="49.5" fill="none" strokeWidth="21" />
        <path className="wordmark__ink" d={W_D} fill="none" strokeWidth="21" strokeLinejoin="miter" strokeMiterlimit="12" />
        <path className="wordmark__ink" d={L_D} fill="none" strokeWidth="21" strokeLinejoin="miter" />
      </g>
    </svg>
  );
}
