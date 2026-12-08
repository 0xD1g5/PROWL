/**
 * The planted positive control for `captureTextCensus.test.ts` (D-358 pattern). Test
 * support only; nothing imports it except as raw text through the census's glob.
 *
 * It holds exactly one raw capture-text render of each shape the detector claims to find:
 * a JSX child, a JSX attribute, and a template interpolation, plus the WR-01 shapes: the
 * saved-query `canonical` field, `as_of[i].name`, a `CAPTURE_LOCALS` name in a template
 * and in a child, and a `FILE_LOCALS` name (`key`, listed for this file) in a template.
 * 14-18 adds `PlantedLocals`: the bare `essid` and `collector` locals as a plain child, a
 * parenthesised child, a parenthesised child before colon text, a child before colon text,
 * a multi-line ternary arm (the ClientsTable probe-list shape) and a logical arm, plus a
 * destructured props parameter that is the negative control for the destructuring skip.
 * 261018-px9 (T-24-48) plants a raw kismet_type child and a privacy_raw template. If
 * the detector were narrowed so that it matched nothing, the real tree would still read as clean; this file
 * is the proof that the detector can fail.
 *
 * WHY IT IS A SEPARATE FILE. Vite's `import.meta.glob` excludes the importing module, so
 * the census cannot carry the shapes in its own source, and no application file may hold
 * them (the census would be red). Types are declared locally so it typechecks alone.
 */

interface PlantedRow {
  essid: string;
}
interface PlantedCard {
  name: string;
  session_label: string | null;
}
interface PlantedSession {
  session_key: string;
}
interface PlantedSaved {
  canonical: string;
}
interface PlantedSide {
  as_of: { name: string }[];
}
interface PlantedDevice {
  kismet_type: string;
  privacy_raw: string;
}

export function PlantedRaw(props: {
  row: PlantedRow;
  card: PlantedCard;
  s: PlantedSession;
  saved: PlantedSaved;
  side: PlantedSide;
  dev: PlantedDevice;
  sessionName: string;
  displayedName: string;
  key2: string;
}) {
  const { row, card, s, saved, side, dev, sessionName, displayedName } = props;
  const key = props.key2;
  const label = `${s.session_key}`;
  const asOf = `${side.as_of[0].name}`;
  const caption = `${sessionName}`;
  const title = `${key}`;
  const rawLine = `${dev.privacy_raw}`;
  return (
    <div title={card.name}>
      <span>{row.essid}</span>
      {label}
      {/* 17-13 (D-416): the planted raw session_label render, and its safe twin below */}
      <b>{card.session_label}</b>
      <pre>{saved.canonical}</pre>
      <span>{displayedName}</span>
      {asOf}
      {caption}
      {title}
      <i>{dev.kismet_type}</i>
      {rawLine}
    </div>
  );
}

interface PlantedLocalsProps {
  essid: string;
  collector: string;
  probe: string;
  ready: boolean;
}

export function PlantedLocals({ essid, collector, probe, ready }: PlantedLocalsProps) {
  return (
    <div>
      <span>{essid}</span>
      <span>({essid})</span>
      <span>({essid}: x</span>
      <span>{collector}: x</span>
      {probe === "" ? (
        <b>empty</b>
      ) : (
        // planted multi-line ternary arm
        essid
      )}
      {ready && collector}
    </div>
  );
}
