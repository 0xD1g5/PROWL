// Capture the documentation screenshots listed in docs/screenshots/MANIFEST.md (D-787).
//
// Node >= 22, built-ins only (global WebSocket and fetch): no package, no package.json change.
// It drives an installed Chrome over the DevTools protocol. It serves nothing: point it at a
// running `prowl serve` over the docs database (scripts/screenshots.py starts one).
//
//   node scripts/take_screenshots.mjs --list [--only a.png,b.png] [--build key|none]
//   node scripts/take_screenshots.mjs --base-url http://127.0.0.1:8765 --out DIR
//        [--only a.png,b.png] [--build key|none] [--chrome PATH]
//
// Every row is shot in a fresh Chrome profile made with mkdtemp under os.tmpdir() (never inside
// the repository), removed afterwards. Only the Chrome this script spawned is stopped, by its PID.
// The dark twin is `prefers-color-scheme: dark` emulation set BEFORE the page loads; the stored
// `prowl.theme` choice is never seeded. The time zone is the demo's UTC-4 offset.
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const MANIFEST = resolve(HERE, "..", "docs", "screenshots", "MANIFEST.md");
const MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const TIME_ZONE = "Etc/GMT+4";

const argv = process.argv.slice(2);
const flag = (name) => argv.includes("--" + name);
const value = (name, fallback) => {
  const i = argv.indexOf("--" + name);
  if (i < 0) return fallback;
  const v = argv[i + 1];
  if (v === undefined || v.startsWith("--")) return fallback;
  return v;
};

// ---- the manifest ------------------------------------------------------------------------

/** One object per `| name.png | ... |` row, in file order. */
function parseManifest(text) {
  const rows = [];
  for (const line of text.split("\n")) {
    const cells = line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
    if (cells.length < 8 || !cells[0].endsWith(".png")) continue;
    const [name, theme, route, query, viewport, build] = cells;
    const [w, h] = viewport.split("x").map(Number);
    rows.push({
      name,
      theme,
      route: route.replace(/^`|`$/g, ""),
      queryCell: query,
      queryString: queryString(query),
      width: w,
      height: h,
      noTiles: /^no key/.test(build),
    });
  }
  return rows;
}

/** The address-bar query of a manifest Query cell: the text before the first ", " or the end. */
function queryString(cell) {
  if (/^none\b/.test(cell)) return "";
  let q = cell;
  const comma = q.indexOf(", ");
  if (comma >= 0) q = q.slice(0, comma);
  q = q.replace(/^`|`$/g, "");
  if (q.startsWith("q=")) return "q=" + encodeURIComponent(q.slice(2));
  return q;
}

const target = (row) => row.route + (row.queryString ? "?" + row.queryString : "");

// ---- selection ---------------------------------------------------------------------------

function select(rows) {
  let chosen = rows;
  const only = value("only", null);
  if (only) {
    const names = only.split(",").filter(Boolean);
    const known = new Set(rows.map((r) => r.name));
    const unknown = names.filter((n) => !known.has(n));
    if (unknown.length) {
      console.error(`unknown --only name: ${unknown.join(", ")}`);
      process.exit(2);
    }
    chosen = rows.filter((r) => names.includes(r.name));
  }
  const build = value("build", "all");
  if (build === "key") chosen = chosen.filter((r) => !r.noTiles);
  else if (build === "none") chosen = chosen.filter((r) => r.noTiles);
  else if (build !== "all") {
    console.error(`--build must be key, none or all, not ${build}`);
    process.exit(2);
  }
  return chosen;
}

const rows = select(parseManifest(readFileSync(MANIFEST, "utf8")));

const WORD_NUMBERS = { one: 1, two: 2, three: 3, four: 4, five: 5 };

/** What a row asks for beyond "open the page", read from its Query cell (D-809). */
function plan(row) {
  const c = row.queryCell;
  const steps = {
    bottom: false,
    headingAtTop: null,
    tableHeaderAtTop: false,
    expandRow: null,
    zoomWheelSteps: 0,
    legendToClusterNote: false,
    bssidUnderHeader: false,
    notes: [],
  };
  if (/scrolled to the bottom/.test(c)) steps.bottom = true;
  if (/table header is at the top/.test(c)) steps.tableHeaderAtTop = true;
  if (/Results heading is at the top/.test(c)) steps.headingAtTop = "Results";
  if (/"Post-quantum buckets" card is at the top/.test(c)) steps.headingAtTop = "Post-quantum buckets";
  const expand = c.match(/the (PROWL-DEMO-[A-Za-z0-9-]+) row expanded/);
  if (expand) steps.expandRow = expand[1];
  const wheel = c.match(/\b(one|two|three|four|five) wheel steps\b/);
  if (wheel) steps.zoomWheelSteps = WORD_NUMBERS[wheel[1]];
  if (/legend scrolled so it starts at the cluster note/.test(c)) steps.legendToClusterNote = true;
  if (/BSSID line sits under the header/.test(c)) steps.bssidUnderHeader = true;
  if (/end of the saved-query section/.test(c)) steps.notes.push("scroll is approximated at the posture heading");
  return steps;
}

if (flag("plan")) {
  for (const r of rows) console.log(r.name + "\t" + JSON.stringify(plan(r)));
  process.exit(0);
}

if (flag("list")) {
  for (const r of rows) console.log([r.name, r.theme, `${r.width}x${r.height}`, target(r)].join("\t"));
  process.exit(0);
}

// ---- the capture -------------------------------------------------------------------------

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const baseUrl = value("base-url", null);
const outDir = value("out", null);
if (!baseUrl || !outDir) {
  console.error("--base-url and --out are required (or use --list)");
  process.exit(2);
}
const chromePath = value("chrome", process.env.CHROME || MAC_CHROME);
if (!existsSync(chromePath)) {
  console.error(`Chrome not found at ${chromePath}; pass --chrome or set CHROME`);
  process.exit(2);
}
mkdirSync(outDir, { recursive: true });

/** Pixels between the sticky header's bottom edge and the BSSID line in the detail shot. */
const BSSID_GAP_PX = 6;
/** Wheel notch sent to Leaflet per zoom step (a negative deltaY zooms in). */
const WHEEL_DELTA_Y = -120;

function startChrome() {
  const here = resolve(tmpdir());
  const repo = resolve(HERE, "..");
  if (here === repo || here.startsWith(repo + sep)) {
    console.error("TMPDIR is inside the repository: a Chrome profile there would hold the tile key; set TMPDIR elsewhere");
    process.exit(2);
  }
  const profile = mkdtempSync(join(tmpdir(), "prowl-shot-"));
  const child = spawn(
    chromePath,
    [
      "--headless=new",
      "--remote-debugging-port=0",
      `--user-data-dir=${profile}`,
      "--no-first-run",
      "--no-default-browser-check",
      "--hide-scrollbars",
      "about:blank",
    ],
    { stdio: "ignore" },
  );
  return { child, profile };
}

async function devtoolsPort(profile) {
  const file = join(profile, "DevToolsActivePort");
  for (let i = 0; i < 100; i++) {
    if (existsSync(file)) {
      const port = Number(readFileSync(file, "utf8").split("\n")[0]);
      if (port) return port;
    }
    await sleep(100);
  }
  throw new Error("Chrome did not publish its DevTools port");
}

/**
 * D-809: where an interpolated AP is on the map, found by its marker class (and, while it is
 * still folded into a cluster, by that cluster's estimated-tier attribute). Never by coordinate.
 * `free` is the part of the map not covered by the legend.
 */
const LOCATE = `(() => {
  const map = document.querySelector(".leaflet-container");
  const legend = document.querySelector(".map-legend");
  if (!map) throw new Error("map not found");
  const mr = map.getBoundingClientRect();
  const lr = legend ? legend.getBoundingClientRect() : null;
  const free = { left: mr.left, top: mr.top, right: lr ? lr.left : mr.right, bottom: mr.bottom };
  const pick = (sel) =>
    [...document.querySelectorAll(sel)]
      .map((e) => { const r = e.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; })
      .find((p) => p.x > free.left + 24 && p.x < free.right - 24 && p.y > free.top + 24 && p.y < free.bottom - 24);
  const marker = pick(".leaflet-overlay-pane .ap-marker--interpolated");
  const cluster = marker ? undefined : pick('.leaflet-marker-pane .ap-cluster[data-cluster-tier="estimated"]');
  return { free, point: marker || cluster || null, isMarker: Boolean(marker) };
})()`;

/** Wheel-zoom `count` steps at the interpolated AP, then pan it to the middle of the free map. */
async function zoomAtInterpolated(send, ev, count) {
  for (let i = 0; i < count; i++) {
    const found = await ev(LOCATE);
    if (!found.point) throw new Error("no interpolated AP marker in view");
    await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: found.point.x, y: found.point.y });
    await send("Input.dispatchMouseEvent", {
      type: "mouseWheel", x: found.point.x, y: found.point.y, deltaX: 0, deltaY: WHEEL_DELTA_Y,
    });
    await sleep(1200);
  }
  const at = await ev(LOCATE);
  if (!at.point || !at.isMarker) throw new Error("the interpolated AP marker is not on the map after zooming");
  const cx = (at.free.left + at.free.right) / 2;
  const cy = (at.free.top + at.free.bottom) / 2;
  // A drag, paused before release so the map keeps no inertia; the same inputs give the same frame.
  await send("Input.dispatchMouseEvent", { type: "mousePressed", x: at.point.x, y: at.point.y, button: "left", clickCount: 1 });
  for (let k = 1; k <= 8; k++) {
    await send("Input.dispatchMouseEvent", {
      type: "mouseMoved", button: "left", buttons: 1,
      x: at.point.x + ((cx - at.point.x) * k) / 8, y: at.point.y + ((cy - at.point.y) * k) / 8,
    });
    await sleep(30);
  }
  await sleep(250);
  await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: cx, y: cy, button: "left", clickCount: 1 });
  await sleep(800);
  const done = await ev(LOCATE);
  if (!done.point || !done.isMarker) throw new Error("the interpolated AP marker left the frame after panning");
}

async function shoot(row) {
  const { child, profile } = startChrome();
  let ws;
  try {
    const port = await devtoolsPort(profile);
    let targets = [];
    for (let i = 0; i < 50 && !targets.length; i++) {
      try {
        targets = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).filter((t) => t.type === "page");
      } catch {
        /* Chrome is still starting */
      }
      if (!targets.length) await sleep(100);
    }
    if (!targets.length) throw new Error("no page target");
    ws = new WebSocket(targets[0].webSocketDebuggerUrl);
    await new Promise((res, rej) => {
      ws.onopen = res;
      ws.onerror = () => rej(new Error("DevTools socket failed"));
    });
    let id = 0;
    const pending = new Map();
    let idle = false;
    ws.onmessage = (m) => {
      const d = JSON.parse(m.data);
      if (d.id && pending.has(d.id)) {
        const p = pending.get(d.id);
        pending.delete(d.id);
        if (d.error) p.rej(new Error(JSON.stringify(d.error)));
        else p.res(d.result);
      } else if (d.method === "Page.lifecycleEvent" && d.params.name === "networkIdle") idle = true;
    };
    const send = (method, params = {}) =>
      new Promise((res, rej) => {
        const i = ++id;
        pending.set(i, { res, rej });
        ws.send(JSON.stringify({ id: i, method, params }));
      });
    const ev = async (expression) => {
      const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
      if (r.exceptionDetails) throw new Error("page script failed");
      return r.result.value;
    };

    await send("Page.enable");
    await send("Runtime.enable");
    await send("Page.setLifecycleEventsEnabled", { enabled: true });
    const phone = row.width < 500;
    await send("Emulation.setDeviceMetricsOverride", {
      width: row.width,
      height: row.height,
      deviceScaleFactor: 1,
      mobile: phone,
    });
    await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: row.theme }] });
    await send("Emulation.setTimezoneOverride", { timezoneId: TIME_ZONE });

    idle = false;
    await send("Page.navigate", { url: baseUrl.replace(/\/$/, "") + target(row) });
    for (let i = 0; i < 300 && !idle; i++) await sleep(50);
    await ev(`document.fonts.ready.then(() => true)`);
    await sleep(1200);

    const steps = plan(row);
    if (steps.expandRow) {
      await ev(`(() => {
        const name = ${JSON.stringify(steps.expandRow)};
        const el = [...document.querySelectorAll("tr")].find((t) => t.textContent.includes(name));
        if (!el) throw new Error("row not found");
        el.click();
        return true;
      })()`);
      await sleep(800);
      if (steps.bssidUnderHeader) {
        // D-809: the panel sits at the foot of the viewport, then the table's own scroll region
        // moves so the BSSID line is just under the sticky header and the clients show below.
        await ev(`(() => {
          const scroller = document.querySelector('[data-testid="network-detail"]')?.closest(".network-table__scroll");
          if (!scroller) throw new Error("detail scroll region not found");
          const dt = [...scroller.querySelectorAll('[data-testid="network-detail"] dt')].find((d) => d.textContent.trim() === "BSSID");
          const head = scroller.querySelector("thead");
          if (!dt || !head) throw new Error("BSSID line or header not found");
          scroller.scrollTop += dt.getBoundingClientRect().top - (head.getBoundingClientRect().bottom + ${BSSID_GAP_PX});
          const r = scroller.getBoundingClientRect();
          window.scrollBy(0, r.bottom - (window.innerHeight - 8));
          return true;
        })()`);
      } else {
        await ev(`(() => {
          const p = document.querySelector('[data-testid*="detail"]') || document.querySelector("tr + tr");
          if (p) p.scrollIntoView({ block: "start" });
          return true;
        })()`);
      }
      await sleep(300);
    }
    if (steps.zoomWheelSteps > 0) await zoomAtInterpolated(send, ev, steps.zoomWheelSteps);
    if (steps.legendToClusterNote) {
      await ev(`(() => {
        const legend = document.querySelector(".map-legend");
        const note = legend?.querySelector('[data-line="cluster-rule"]');
        if (!legend || !note) throw new Error("legend cluster note not found");
        const pad = parseFloat(getComputedStyle(legend).paddingTop) || 0;
        legend.scrollTop += note.getBoundingClientRect().top - legend.getBoundingClientRect().top - pad;
        return true;
      })()`);
      await sleep(300);
    }
    if (steps.tableHeaderAtTop) {
      await ev(`(() => { const t = document.querySelector("thead") || document.querySelector("table"); if (t) t.scrollIntoView({ block: "start" }); return true; })()`);
    }
    if (steps.headingAtTop) {
      await ev(`(() => {
        const text = ${JSON.stringify(steps.headingAtTop)};
        const h = [...document.querySelectorAll("h1,h2,h3,h4")].find((e) => e.textContent.trim().startsWith(text));
        if (!h) throw new Error("heading not found");
        h.scrollIntoView({ block: "start" });
        return true;
      })()`);
    }
    if (steps.bottom) await ev(`(() => { window.scrollTo(0, document.documentElement.scrollHeight); return true; })()`);
    if (/^\/app\/reports\//.test(row.route) && /-lower/.test(row.name)) {
      await ev(`(() => {
        const h = [...document.querySelectorAll("h1,h2,h3,h4")].find((e) => /posture/i.test(e.textContent));
        if (h) window.scrollTo(0, Math.max(0, h.getBoundingClientRect().top + window.scrollY - 360));
        return true;
      })()`);
    }
    await sleep(500);

    const shot = await send("Page.captureScreenshot", { format: "png" });
    writeFileSync(join(outDir, row.name), Buffer.from(shot.data, "base64"));
    for (const note of steps.notes) console.error(`NOTE ${row.name}: ${note}`);
    console.log(`shot ${row.name}`);
  } finally {
    try {
      ws?.close();
    } catch {
      /* already closed */
    }
    const exited = new Promise((r) => child.once("exit", r));
    child.kill("SIGTERM");
    await Promise.race([exited, sleep(5000)]);
    if (child.exitCode === null && child.signalCode === null) child.kill("SIGKILL");
    rmSync(profile, { recursive: true, force: true });
  }
}

let failed = 0;
for (const row of rows) {
  try {
    await shoot(row);
  } catch (e) {
    failed += 1;
    console.error(`FAILED ${row.name}: ${e.message}`);
  }
}
process.exit(failed ? 1 : 0);
