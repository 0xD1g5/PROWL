/**
 * Capture-text render census (ESS-03; D-370; T-14-43, T-14-44).
 *
 * Capture-derived text (an ESSID, a session name or key, a collector) is attacker-
 * authored. It reaches the DOM only through `<CaptureText>` or, where an element cannot
 * be used (attributes, option labels, sentences), through `escapeCapture(...)`. This
 * census reads the comment-stripped application source and fails on any raw render of
 * those fields that is not in a reasoned exemption table, so a new site (a Phase 17
 * dialog, a Phase 19 comparison row) inherits the rule.
 *
 * It is a detector over text, so it has three controls: an exact accessor map (a new
 * reader changes the map and forces review), a planted fixture holding one raw render of
 * each shape (the detector must find exactly those), and a stale check on the exemption
 * table (an entry that no longer matches anything is an error).
 *
 * What it sees: the capture fields in `FIELDS` (including `canonical`, the saved-query
 * text that can carry a session key; CR-01) on any receiver, `.name` on the receivers
 * listed below and on `as_of[i]`, and the local variables listed in `CAPTURE_LOCALS`
 * (names that hold capture text by convention, in every file) and `FILE_LOCALS` (names
 * that hold capture text only in the listed file). WR-01 added the last two. 14-18 added
 * `essid` and `collector` to `CAPTURE_LOCALS`, `key` in `format/query.ts` to `FILE_LOCALS`,
 * the `local-arm` shape (a bare watched local as the whole arm of a ternary or logical
 * expression, across lines: the ClientsTable probe list), a destructuring skip, and
 * count-pinned exemptions (an exempt entry pins how many times its text may appear, so a
 * second raw render with identical text is not masked). 261018-px9 (T-24-48) added
 * `kismet_type` and the raw PQC fields `privacy_raw`, `cipher_raw` and `auth_raw` to
 * `FIELDS` and to the template shape.
 *
 * Watched locals and why (grep over every CaptureText text operand and escapeCapture operand):
 * - `essid` (SsidCell, ClientsTable): AP ESSID; probed ESSID. CAPTURE_LOCALS.
 * - `collector` (CollectorBadge): the .meta collector string. CAPTURE_LOCALS.
 * - `sessionName` (NetworkTable), `displayedName` (PqcPosture): session names. CAPTURE_LOCALS.
 * - `name` (RouteMap, UploadControl): session name; derived upload name. FILE_LOCALS.
 * - `key` (ScopePicker, format/query.ts sessionNotFoundTitle): session key. FILE_LOCALS.
 * Excluded look-alikes, deliberately not watched:
 * - posture.ts `name`: already holds the escapeCapture output.
 * - PqcPosture displayedOption: already holds selectorOption (escapeCapture) output; 17-22, CR-01.
 * - ScopePicker `name`: a fixed switch label from SWITCH_SESSIONS / SWITCH_DATE_RANGE.
 * - SaveQueryForm `name`: the operator-typed saved-query name.
 * - QueryBuilder `key`: an enum value from the served field spec (the session field goes
 *   through selectorOption).
 * - tableState `state.q`: a property, not a local; operator search text, already escaped
 *   and covered by the url_state row.
 *
 * Destructuring skip: for the local-child shape only, a hit is skipped when the local is the
 * first token AND both a signature/declaration opener (a `(` after an identifier character
 * or `=`, or `const`/`let`/`var`, before the brace) AND a `:` or single `=` closer after the
 * brace are present. A `}` followed by `)` alone is never skipped. JSX text can start with
 * `)` or `:`, so the rule needs both ends; planted children prove it.
 *
 * LIMITATION (accepted, WR-01): this is a text detector, not dataflow. It cannot follow
 * capture text through an arbitrary local or property it does not list (for example
 * `const label = card.name` followed by a raw `{label}`), nor through a plain object
 * value such as `label: key`. Residual hole: JSX text of the contrived form `call({essid}: x`
 * (an identifier immediately before a literal `(` in text) would be skipped as a
 * destructure. A new local that holds capture text must be added to
 * `CAPTURE_LOCALS` or `FILE_LOCALS` deliberately; the behavioural site tests
 * (`captureSites.*.test.tsx`) remain the backstop for the rendered DOM.
 */

import { describe, expect, it } from "vitest";

import { stripComments } from "./stripComments.ts";

const SOURCES = import.meta.glob("../**/*.{ts,tsx,css}", {
  query: "?raw",
  eager: true,
  import: "default",
});

const PATHS = Object.keys(SOURCES);
const STRIPPED: Record<string, string> = Object.fromEntries(
  PATHS.map((path) => [path, stripComments(SOURCES[path])]),
);

/** Application source: not a test file and not under `src/test/` (keyed `./name` here). */
function isNonTest(path: string): boolean {
  return (
    !path.includes(".test.") && !path.startsWith("../test/") && !path.startsWith("./")
  );
}

const NON_TEST = PATHS.filter(isNonTest);
const FIXTURE = "./captureTextCensusFixture.tsx";

const COMPONENT = "../components/CaptureText.tsx";
const HELPER = "../format/captureText.ts";
const REPORT = "../format/report.ts";

function occurrences(text: string, needle: string): number {
  return text.split(needle).length - 1;
}

function hitsIn(paths: string[], needle: string): Record<string, number> {
  return Object.fromEntries(
    paths
      .map((path) => [path, occurrences(STRIPPED[path], needle)] as const)
      .filter(([, n]) => n > 0),
  );
}

// session_label added by plan 17-13 (D-416): the operator's label, rendered as capture text.
// 261018-px9 (T-24-48): kismet_type (Kismet device type, from the .kismet file) and the three raw PQC fields (privacy_raw, cipher_raw, auth_raw; T-24-38) are capture text.
const FIELDS = "(?:essid|session_name|session_key|session_label|collector|canonical|kismet_type|privacy_raw|cipher_raw|auth_raw)";

/** Locals that hold capture text in every file (WR-01). */
const CAPTURE_LOCALS = ["sessionName", "displayedName", "essid", "collector"];

/** Locals that hold capture text only in the named file (WR-01); too generic elsewhere. */
const FILE_LOCALS: Record<string, string[]> = {
  "../routes/RouteMap.tsx": ["name"],
  "../components/ScopePicker.tsx": ["key"],
  "../components/UploadControl.tsx": ["name"],
  "./captureTextCensusFixture.tsx": ["key"],
  "../format/query.ts": ["key"],
  // Phase 19 (19-19): a compare drive's label is operator-set capture text. `label` is far too
  // generic to be global, so it is pinned per compare module that holds a drive label.
  "../components/CompareHeader.tsx": ["label", "name"],
  "../components/ComparabilityBlock.tsx": ["label"],
  "../components/CompareRowDetail.tsx": ["label"],
  "../components/ComparePopupBlock.tsx": ["label"],
  "../components/CompareRefusal.tsx": ["label"],
  "../components/MapLegend.tsx": ["label"],
  "../routes/CompareTable.tsx": ["name"],
  "../table/compareColumns.tsx": ["name"],
  "../routes/CompareMap.tsx": ["label"],
};

/**
 * The child, attribute and template shapes of a bare local as the first token. A local
 * followed by `:` is an object key or a type member (`{ key: ... }`), not a render.
 */
function localDetectors(names: string[]): { shape: string; re: RegExp }[] {
  if (names.length === 0) return [];
  const id = `(?:${names.join("|")})\\b(?!\\s*:)[^{}\\n]*`;
  const n = `(?:${names.join("|")})`;
  return [
    { shape: "local-child", re: new RegExp(String.raw`(?<![=$])\{\s*` + id + String.raw`\}`, "g") },
    { shape: "local-attr", re: new RegExp(String.raw`=\{\s*` + id + String.raw`\}`, "g") },
    { shape: "local-template", re: new RegExp(String.raw`\$\{\s*` + id + String.raw`\}`, "g") },
    // A bare local as the whole arm of a ternary / logical expression, across lines. `?` must
    // not be optional chaining or `??`'s first char; `,` and `;` are not valid followers, so
    // `?? key;` returns stay silent.
    {
      shape: "local-arm",
      re: new RegExp(
        String.raw`(?:\?(?![.?])|:|&&|\|\||\?\?)\s*\(?\s*` + n + String.raw`\b\s*\)?(?=[)}:])`,
        "g",
      ),
    },
  ];
}

const DETECTORS: { shape: string; re: RegExp }[] = [
  { shape: "child", re: new RegExp(String.raw`(?<![=$])\{\s*[\w.?]*\.${FIELDS}\s*\}`, "g") },
  { shape: "child", re: /(?<![=$])\{\s*(?:card|p|session)\.name\s*\}/g },
  { shape: "attr", re: new RegExp(String.raw`=\{[^}]*\.${FIELDS}[^}]*\}`, "g") },
  { shape: "attr", re: /=\{\s*(?:card|p|session)\.name\s*\}/g },
  {
    shape: "template",
    re: /\$\{[^}]*\.(?:essid|session_key|session_name|collector|canonical|name|kismet_type|privacy_raw|cipher_raw|auth_raw)\}/g,
  },
];

/**
 * True when a local-child match is a destructuring pattern (`({ essid }: Props)`,
 * `const { key } = props`). Both ends are required: a signature/declaration opener before
 * the brace and a `:` or single `=` after it. JSX text can begin with `)` or `:`
 * (`<span>({essid})</span>`, `<b>{essid}: x</b>`), so one end alone is never enough, and a
 * `(` that follows `>` is JSX text, not a signature.
 */
function isDestructure(text: string, index: number, length: number): boolean {
  let i = index - 1;
  while (i >= 0 && /\s/.test(text[i])) i--;
  let opener = false;
  if (text[i] === "(") {
    let j = i - 1;
    while (j >= 0 && /\s/.test(text[j])) j--;
    opener = j >= 0 && /[\w$=]/.test(text[j]);
  } else {
    opener = /\b(?:const|let|var)$/.test(text.slice(0, i + 1));
  }
  if (!opener) return false;
  let k = index + length;
  while (k < text.length && /\s/.test(text[k])) k++;
  if (text[k] === ":") return true;
  return text[k] === "=" && text[k + 1] !== "=" && text[k + 1] !== ">";
}

/** `path:matched text` -> occurrence count for every raw-render hit in the given paths. */
function rawHitCounts(paths: string[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const path of paths) {
    const text = STRIPPED[path];
    const detectors = [
      ...DETECTORS,
      ...localDetectors([...CAPTURE_LOCALS, ...(FILE_LOCALS[path] ?? [])]),
    ];
    const seen = new Set<number>(); // two detectors on the same span count once
    for (const { shape, re } of detectors) {
      for (const m of text.matchAll(re)) {
        let hit = m[0];
        if (hit.includes("escapeCapture(") || hit.includes("CaptureText")) continue;
        // A React `key=` attribute is an identity, not a render.
        const before = text.slice(Math.max(0, m.index - 6), m.index);
        if (hit.startsWith("=") && /\bkey$/.test(before)) continue;
        // `text=` is the `<CaptureText>` prop: the sanctioned path.
        if (hit.startsWith("=") && /\btext$/.test(before)) continue;
        // Destructuring patterns are declarations, not renders (both ends required; see above).
        if (shape === "local-child" && isDestructure(text, m.index, hit.length)) continue;
        if (shape === "local-arm") hit = hit.replace(/\s+/g, " ");
        if (seen.has(m.index)) continue;
        seen.add(m.index);
        const key = `${path}:${hit}`;
        out[key] = (out[key] ?? 0) + 1;
      }
    }
  }
  return Object.fromEntries(Object.entries(out).sort(([a], [b]) => (a < b ? -1 : 1)));
}

/**
 * Reasoned exemptions, key `path:matched text`, pinned by count. Each is measured, not
 * guessed. Nothing that is capture text rendered raw may be listed.
 */
const EXEMPT: Record<string, { count: number; reason: string }> = {
  "../components/SessionLinkGate.tsx:={sessionUrl(s.session_id, view, rest, s.session_key)}": {
    count: 1,
    reason:
      "17-20: the key goes into a router link target through sessionUrl (URLSearchParams-encoded); never displayed. The displayed label and tombstone text go through CaptureText",
  },
  "../components/MapPopup.tsx:={p.essid}": {
    count: 1,
    reason: "prop to SsidCell, which renders CaptureText and escapeCapture for the title",
  },
  "../table/columns.tsx:={row.original.essid}": {
    count: 1,
    reason: "prop to SsidCell, which renders CaptureText and escapeCapture for the title",
  },
  "../table/compareColumns.tsx:={row.original.essid}": {
    count: 1,
    reason:
      "19-16: prop to SsidCell (the same cell the network table renders), which renders CaptureText and escapeCapture for the title",
  },
  "../components/SessionCard.tsx:={card.collector_kind}": {
    count: 1,
    reason:
      "24-11: prop to CollectorFamilyBadge; collector_kind is a closed vocabulary (airodump or kismet) validated against COLLECTOR_KINDS on the server, rendered as static label text, not capture text",
  },
  "../routes/NetworkTable.tsx:={trackStatesLine(trackStates, card.collector_kind)}": {
    count: 1,
    reason:
      "24-15 addendum: argument to trackStatesLine; collector_kind is a closed vocabulary (airodump or kismet) that picks the no-route wording, not capture text",
  },
  "../components/CompareRowDetail.tsx:={row.observation.collector_kind}": {
    count: 1,
    reason:
      "24-17: TierLine collectorKind prop; collector_kind is a closed vocabulary (airodump or kismet) that picks the not-located reason wording (D-573), not capture text",
  },
  "../components/NetworkDetail.tsx:={observation.collector_kind}": {
    count: 1,
    reason:
      "24-17: TierLine collectorKind prop; collector_kind is a closed vocabulary (airodump or kismet) that picks the not-located reason wording (D-573), not capture text",
  },
  "../table/queryColumns.tsx:={row.original.collector_kind}": {
    count: 1,
    reason:
      "24-17: TierLine collectorKind prop; collector_kind is a closed vocabulary (airodump or kismet) that picks the not-located reason wording (D-573), not capture text",
  },
  "../map/RouteMapCanvas.tsx:={props.collectorKind ?? null}": {
    count: 1,
    reason:
      "24-18: MapPopup collectorKind prop; collector_kind is a closed vocabulary (airodump or kismet) that picks the stack note and the tier line wording (NAT-01), not capture text",
  },
  "../routes/CompareMap.tsx:={(ap) => sessionFamily(data.sessions, cmp.compareOf(ap)?.session_key)}": {
    count: 1,
    reason:
      "24-18: MapPopup collectorKind prop; a lookup by session_key returning the drive's closed-vocabulary collector_kind (airodump or kismet), never rendered as text",
  },
  "../components/ReportSection.tsx:={c.essid}": {
    count: 1,
    reason: "20-19: prop to SsidCell (CaptureText and escapeCapture inside), the changes table ESSID cell",
  },
  "../components/ReportSection.tsx:={d.session_key}": {
    count: 1,
    reason: "20-19: prop to DriveName, which renders the key through CaptureText when the label is empty",
  },
  "../components/ReportSection.tsx:={un.session_key ?? \"\"}": {
    count: 1,
    reason: "20-19: prop to DriveName for the unordered notice; rendered through CaptureText",
  },
  "../components/SessionCard.tsx:={card.collector}": {
    count: 1,
    reason: "prop to CollectorBadge, which renders CaptureText",
  },
  "../components/UploadControl.tsx:={name}": {
    count: 1,
    reason:
      "the editable name box: the submitted value must stay raw; the escaped form is shown beside it through CaptureText (WR-02)",
  },
  "../format/posture.ts:${r.name}": {
    count: 1,
    reason: "US state name from the served geography table, not capture text",
  },
  "../components/CollectorBadge.tsx:{collector}": {
    count: 1,
    reason:
      'the branch guard collector === "legacy airodump" proves the value equals that fixed literal; the version branch renders CaptureText',
  },
};

const DETECTOR_PATHS = NON_TEST.filter(
  (p) => (p.endsWith(".tsx") || p.endsWith(".ts")) && p !== COMPONENT && p !== HELPER,
);

describe("capture-text render census (ESS-03, D-370)", () => {
  it("the planted fixture's raw shapes are found, and only those", () => {
    expect(PATHS).toContain(FIXTURE);
    expect(NON_TEST).not.toContain(FIXTURE);
    const expected: Record<string, number> = {
      [`${FIXTURE}:{row.essid}`]: 1,
      [`${FIXTURE}:={card.name}`]: 1,
      [`${FIXTURE}:\${s.session_key}`]: 1,
      [`${FIXTURE}:{card.session_label}`]: 1,
      // WR-01 shapes
      [`${FIXTURE}:{saved.canonical}`]: 1,
      [`${FIXTURE}:\${side.as_of[0].name}`]: 1,
      [`${FIXTURE}:\${sessionName}`]: 1,
      [`${FIXTURE}:{displayedName}`]: 1,
      [`${FIXTURE}:\${key}`]: 1,
      // 14-18 shapes: three essid children (plain, parenthesised, parenthesised before
      // colon text), one collector child before colon text, a multi-line ternary arm and a
      // logical arm. The destructured props parameter is the negative control (no hit).
      [`${FIXTURE}:{essid}`]: 3,
      [`${FIXTURE}:{collector}`]: 1,
      [`${FIXTURE}:: ( essid )`]: 1,
      [`${FIXTURE}:&& collector`]: 1,
      // 261018-px9 (T-24-48): the Kismet type and the raw PQC security string.
      [`${FIXTURE}:{dev.kismet_type}`]: 1,
      [`${FIXTURE}:\${dev.privacy_raw}`]: 1,
    };
    expect(rawHitCounts([FIXTURE])).toEqual(expected);
  });

  it("every FILE_LOCALS path exists, so a renamed file cannot silently drop its locals", () => {
    for (const path of Object.keys(FILE_LOCALS)) expect(PATHS).toContain(path);
  });

  it("every raw render in application source is exempt, and no exemption is stale", () => {
    const hits = rawHitCounts(DETECTOR_PATHS);
    expect(Object.keys(hits).filter((h) => !(h in EXEMPT))).toEqual([]);
    expect(Object.keys(EXEMPT).filter((k) => !(k in hits))).toEqual([]);
    // Count-pinned: a second raw render with the same text as an exempt entry is not masked.
    expect(
      Object.fromEntries(Object.keys(EXEMPT).map((k) => [k, hits[k]])),
    ).toEqual(Object.fromEntries(Object.entries(EXEMPT).map(([k, v]) => [k, v.count])));
  });

  it("the accessor map is pinned (a new reader forces review)", () => {
    const map: Record<string, Record<string, number>> = {};
    for (const a of [
      ".essid",
      ".essids",
      ".session_key",
      ".session_name",
      ".collector",
      "card.name",
      "as_of.",
      "as_of[",
      ".canonical",
      ".kismet_type",
      ".privacy_raw",
      ".cipher_raw",
      ".auth_raw",
    ]) {
      map[a] = hitsIn(NON_TEST, a);
    }
    expect(map).toEqual({
      ".essid": {
        "../components/ClientsTable.tsx": 1,
        "../components/MapPopup.tsx": 1,
        // 20-19: the changes table passes the served essid to SsidCell (CaptureText inside).
        "../components/ReportSection.tsx": 1,
        // 19-10: adapt() copies the served essid into the MapApFeature slot readMap and lensKeys
        // read; the model is data, never rendered here (MapPopup renders through CaptureText).
        "../map/compareFeatures.ts": 1,
        "../format/networkDetail.ts": 3,
        "../table/columns.tsx": 1,
        // 19-16: the compare ESSID cell passes the served essid to SsidCell (CaptureText inside).
        "../table/compareColumns.tsx": 1,
      },
      ".essids": { "../components/ClientsTable.tsx": 1, "../format/networkDetail.ts": 2 },
      ".session_key": {
        // 17-16: the validated shape of a refusal's deleted field (T-17-74); never rendered.
        "../api/client.ts": 2,
        "../api/upload.ts": 3,
        // 17-16: matches a missing condition key against the tombstones.
        // 17-23: the delete-impact cache key pairs each id with its session_key (WR-06); never rendered.
        "../api/queries.ts": 1,
        "../components/ConditionRow.tsx": 1,
        "../components/DeleteSessionsDialog.tsx": 1,
        // 20-19: the cross-session arm reads session_key to key list items, build the compare
        // link and the key -> label map, and to hand the key to DriveName (CaptureText); never raw.
        "../components/ReportSection.tsx": 9,
        "../components/ScopePicker.tsx": 3,
        // 19-15: CompareRowDetail matches each observation to its drive by session_key (three reads,
        // lookup identity), resolves the position drive by the row observation key, and renders
        // that key through CaptureText when no drive label is found; never rendered raw.
        // 19-13: ComparePopupBlock reads props.session_key twice: once to find the position drive
        // by identity, once as the CaptureText fallback when no drive matches; never raw.
        // 19-14: ComparabilityBlock reads s.session_key to build the key -> label map and
        // k.session_keys entries as lookup keys, falling back to CaptureText in <code> (3 reads);
        // CompareHeader reads d.key via the card lookup only (1); CompareRefusal reads
        // deleted.session_key (rendered through CaptureText when the label is empty) and the
        // live cards' session_key for the intersection (2). Never rendered raw.
        // WR-06 (19 review fix): CompareRefusal also compares deleted.session_key against each
        // live key to exclude it from "Compare the remaining" (a lookup identity, never rendered).
        "../components/ComparabilityBlock.tsx": 3,
        "../components/CompareHeader.tsx": 1,
        "../components/CompareRefusal.tsx": 3,
        "../components/ComparePopupBlock.tsx": 2,
        // 25-20: the observed-facts lead names the observation's drive (DriveName /
        // CaptureText); the key is never rendered raw.
        "../components/CompareRowDetail.tsx": 6,
        // 25-20: the not-comparable line resolves each entry's drive by key and renders the
        // name through DriveName (CaptureText); the key is never rendered raw.
        "../components/NotComparableLine.tsx": 4,
        // 17-20: the interstitial's link target (encoded by sessionUrl) and the tombstone key
        // shown when the label is empty, through CaptureText.
        // 17-22: the live arm's resolved identity, handed to the per-id read keys through
        // SessionIdentityContext (CR-01); never rendered.
        "../components/SessionLinkGate.tsx": 3,
        // 17-13: key line (title + CaptureText), two keyed view links, the rename body.
        "../components/SessionCard.tsx": 5,
        "../components/UploadControl.tsx": 2,
        // 19-05: driveRefs copies each served session_key into DriveRef.key (link and
        // lookup identity); never rendered here, callers render labels through CaptureText.
        "../format/compare.ts": 1,
        // 17-15: the key a view carries on its links and URL writes (card fallback), plus the
        // heading title built through keyTitle + escapeCapture; never rendered raw.
        "../routes/NetworkTable.tsx": 2,
        "../routes/PqcPosture.tsx": 3,
        "../routes/QueryBuilder.tsx": 1,
        "../routes/ReportEditor.tsx": 1,
        // 17-16: the scope line title, built through keyTitle + escapeCapture.
        "../routes/ReportRun.tsx": 1,
        "../routes/RouteMap.tsx": 1,
        // 17-17: selection and delete identity pairs (prune, toggle, compare, dialog payload); never rendered.
        // 17-23: the card's React key includes the session_key so a reused id remounts (WR-07); never rendered.
        // 19-08: compareSelection reads session_key 5 times (tie-break comparator x4, key map x1) to build the
        // compare URL via compareUrl/URLSearchParams; never rendered. 5 -> 10.
        "../routes/SessionList.tsx": 10,
        // 19-10: readCompareMap matches each served session_key to its drive's track and keeps
        // it on the track entry (identity for lookup and links); never rendered here.
        "../map/compareFeatures.ts": 4,
        // 24-18: sessionFamily matches a popup feature's session_key to its served drive
        // (lookup identity for the drive's collector family); never rendered.
        "../routes/CompareMap.tsx": 2,
        // 19-17: CompareTable joins the session cards to the served drives by session_key (one read, a
        // Map key for the per-drive header dates, D-484); never rendered.
        "../routes/CompareTable.tsx": 1,
        // 17-18: query session cell: key into sessionUrl (URL-encoded) and the keyTitle +
        // escapeCapture title; never rendered raw.
        "../table/queryColumns.tsx": 2,
      },
      ".session_name": { "../routes/PlaceholderDetail.tsx": 1, "../table/queryColumns.tsx": 2 },
      ".collector": {
        "../components/CollectorBadge.css": 3,
        "../components/CollectorFamilyBadge.css": 1,
        // 24-17: observation.collector_kind (closed vocabulary) is the TierLine
        // collectorKind prop that picks the not-located reason (D-573).
        // 25-20: a second read, in the observed facts: the closed vocabulary picks the PMF
        // source clause (not capture text).
        "../components/CompareRowDetail.tsx": 2,
        // 25-20: driveRefs copies the served collector_kind (closed vocabulary) into
        // DriveRef.family to word a PMF cause; never rendered raw.
        "../format/compare.ts": 1,
        // 25-17: a second read, in the collector-fields row, where the closed vocabulary
        // picks the PMF source clause and unknown wording (not capture text).
        "../components/NetworkDetail.tsx": 2,
        // 24-11: collector_kind (a closed vocabulary, not capture text) is read twice:
        // the Kismet-family test and the CollectorFamilyBadge prop.
        "../components/SessionCard.tsx": 3,
        // 24-12: summary.collector_kinds (closed vocabulary) picks the coverage base.
        "../components/SummaryRow.tsx": 1,
        // 24-15: posture.collector_kind (closed vocabulary) picks the Kismet posture copy.
        // 24-15 addendum: a second read picks the Kismet states card wording.
        "../format/posture.ts": 2,
        // 25-11: the disclosure segment's collector (closed vocabulary: airodump or kismet)
        // picks the collector word, the cause table and the session-level tail; never rendered raw.
        "../format/query.ts": 5,
        // 24-12: card.collector_kind (closed vocabulary) picks the Kismet summary arms.
        "../format/report.ts": 1,
        // 24-18: RouteMapCanvas hands its collectorKind prop (closed vocabulary) to MapPopup.
        "../map/RouteMapCanvas.tsx": 1,
        // 24-18: compareFamily reads each drive's collector_kind (closed vocabulary) twice,
        // the every-airodump and every-Kismet tests that pick the legend and notice family;
        // sessionFamily reads it once more to give each popup entry its own drive's family.
        "../routes/CompareMap.tsx": 3,
        // 24-15 addendum: card.collector_kind picks the no-route track-states line.
        "../routes/NetworkTable.tsx": 1,
        // 24-18: the map response's collector_kind (closed vocabulary) picks the legend's
        // native row, the unplaced wording and the notice family (D-570, D-598, NAT-01).
        "../routes/RouteMap.tsx": 1,
        // 24-17: row.original.collector_kind (closed vocabulary) is the stateCell
        // argument that picks the Kismet not_placed title (D-598).
        // 24-19: three more reads of the same closed vocabulary (airodump or kismet): the
        // Collector column's sort accessor, its cell (a COLLECTOR_LABEL lookup rendering a
        // static label), and the Kismet type cell's family test that picks the n/a arm
        // (D-581). None renders the value as text. 25-09: the PMF and Mobile cells read the
        // same closed collector_kind once more (the PMF source-clause pick); still not text.
        "../table/columns.tsx": 5,
        // 24-17: row.original.collector_kind (closed vocabulary) is the TierLine
        // collectorKind prop that picks the not-located reason (D-573).
        "../table/queryColumns.tsx": 1,
      },
      "card.name": {
        // 17-13: heading title/text, checkbox, rename and delete names, rename prefill.
        "../components/SessionCard.tsx": 6,
        "../format/posture.ts": 1,
        "../routes/NetworkTable.tsx": 2,
        "../routes/RouteMap.tsx": 1,
        // 17-17: the dialog identity's display_name; the dialog renders it through CaptureText.
        "../routes/SessionList.tsx": 1,
      },
      "as_of.": {
        "../components/ReportQueryTable.tsx": 1,
        "../components/ReportSection.tsx": 2,
        "../format/report.ts": 1,
      },
      "as_of[": { "../format/report.ts": 2 },
      ".canonical": { "../components/ReportSection.tsx": 1 },
      ".kismet_type": {
        // 261018-px9: the remainder-row dedupe compares kismet_type with the previous row and
        // copies it into the merged row (3 reads); data only, the caller renders it through
        // CaptureText.
        "../format/collector.ts": 3,
        // 261018-px9: the Kismet type column's sort accessor, the two null checks for the n/a
        // arm, and the CaptureText text prop (D-581, T-24-48); never rendered raw.
        // 25-09: the cell adapts the legacy value into a FieldState once (one read) and
        // renders it through FieldStateValue's CaptureText arm: now 2 reads, the accessor
        // and the adapter (the CaptureText prop is the renderValue argument).
        "../table/columns.tsx": 2,
      },
      ".privacy_raw": {
        // 261018-px9: the N9 note's local (a sentence piece; quick-task sweep row 4) and
        // pqcRawLine's verbatim copy, which reaches the DOM only through CaptureText in
        // RawValue (T-24-38).
        "../format/networkDetail.ts": 2,
      },
      ".cipher_raw": {
        // 261018-px9: pqcOfferedCiphers' CSV return (a basis sentence piece; sweep row 5),
        // pqcRawLine's verbatim copy (CaptureText in RawValue, T-24-38), and pqcText's
        // csvCiphers guard (two reads) and value (the Ciphers offered span; sweep row 3).
        "../format/networkDetail.ts": 5,
      },
      ".auth_raw": {
        // 261018-px9: pqcRawLine's verbatim copy, which reaches the DOM only through
        // CaptureText in RawValue (T-24-38).
        "../format/networkDetail.ts": 1,
      },
    });
  });

  it("floors and partition", () => {
    const count = (ext: string) => PATHS.filter((p) => p.endsWith(ext)).length;
    expect(count(".tsx")).toBeGreaterThanOrEqual(42);
    expect(count(".ts")).toBeGreaterThanOrEqual(29);
    expect(count(".css")).toBeGreaterThanOrEqual(23);
    expect(NON_TEST.length).toBeGreaterThan(0);
    expect(NON_TEST.length).toBeLessThan(PATHS.length);
    expect(DETECTOR_PATHS.length).toBeGreaterThan(0);
  });

  it("structure: no property escapes in captureText.ts; bdi only in CaptureText.tsx; report uses escapeCapture", () => {
    expect(PATHS).toContain(HELPER);
    expect(STRIPPED[HELPER]).not.toContain("p{");
    expect(Object.keys(hitsIn(NON_TEST, "<bdi"))).toEqual([COMPONENT]);
    expect(occurrences(STRIPPED[REPORT], "escapeCapture")).toBeGreaterThan(0);
  });
});
