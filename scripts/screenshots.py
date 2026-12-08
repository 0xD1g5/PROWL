"""Reproduce the documentation screenshots from the harbor-loop generator (D-787, D-791).

Behind ``make screenshots``. It builds the docs database from ``scripts/make_demo_session.py``,
serves a copy of it through the clock-pinning launcher (``scripts/screenshot_server.py``), drives
Chrome with ``scripts/take_screenshots.mjs`` for every manifest row, and runs the PNG metadata
strip on each shot. Standard library only; Chrome and Node 22 are the only outside tools.

    make screenshots                                   # every manifest row into docs/screenshots/
    make screenshots ONLY=session-list.png OUT=DIR     # one row into DIR

It never prints the CARTO key: the key lives in ``frontend/.env.local``, is read by Vite at build
time, and the two no-tiles rows rebuild the bundle with the variable empty and rebuild it again
with the key afterwards. Each server and each browser it starts is stopped by the PID it recorded.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# `scripts/` is sys.path[0] when this file is run as a script (the make target).
import make_demo_session  # the generator's own constants: DOCS_DB, the session names
import screenshot_server  # resolve_db: the only way a --db reaches a server
import strip_png_metadata

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
DEMO = ROOT / "demo-session"
DIST = ROOT / "frontend" / "dist"
SRC = ROOT / "frontend" / "src"
DEFAULT_OUT = ROOT / "docs" / "screenshots"
PINNED_INGEST = "2026-09-26T15:30:00+00:00"
KISMET_SESSION = "demo-harbor-loop-kismet"

SAVED_QUERY_NAME = "Open and weak demo networks"
SAVED_QUERY = {
    "v": 1,
    "match": "all",
    "groups": [
        {
            "match": "all",
            "conditions": [
                {"field": "security", "op": "any_of", "value": ["wep", "open", "wpa2"]},
                {"field": "ssid", "op": "contains", "value": "PROWL-DEMO"},
            ],
        }
    ],
}
SAVED_QUERY_VIEW = {"hide": [], "sort": "essid", "dir": "asc"}
REPORT_NAME = "Harbor loop report"


def report_sections(saved_query_id):
    """The report's three sections, in the order the committed report-run shots show (D-810)."""
    return [
        {"type": "summary"},
        {"type": "query", "saved_query_id": saved_query_id, "heading": "Open and weak networks"},
        {"type": "pqc"},
    ]


class ScreenshotError(Exception):
    """A refusal or a failed step; ``main`` prints it and exits 1."""


def run(cmd, *, env=None, quiet=False):
    """Run ``cmd`` to completion. Output is shown only on failure when ``quiet``."""
    done = subprocess.run(
        cmd, cwd=ROOT, env=env, capture_output=quiet, text=True, check=False
    )
    if done.returncode:
        if quiet:
            tail = "\n".join((done.stdout + done.stderr).splitlines()[-20:])
            print(tail, file=sys.stderr)
        raise ScreenshotError(f"{Path(cmd[0]).name} failed with exit {done.returncode}")


def build_demo_database():
    """Generator into ``demo-session/``, then the documented ingest order into docs.db."""
    prowl = ROOT / ".venv" / "bin" / "prowl"
    if not prowl.exists():
        raise ScreenshotError(f"{prowl} is missing; run `make setup`")
    run([sys.executable, str(SCRIPTS / "make_demo_session.py"), str(DEMO)])
    db = DEMO / make_demo_session.DOCS_DB
    for name, strict in (
        (make_demo_session.DRIVE1_NAME, True),
        (make_demo_session.DRIVE2_NAME, True),
        (make_demo_session.BROKEN_NAME, False),
    ):
        cmd = [str(prowl), "ingest", str(DEMO / name), "--db", str(db)]
        run(cmd + (["--strict"] if strict else []), quiet=True)
    con = sqlite3.connect(db)
    try:
        with con:
            con.execute("UPDATE session SET ingested_utc = ?", (PINNED_INGEST,))
    finally:
        con.close()
    return db


def dist_bundle():
    """The ``index-*.js`` name the built bundle's index page references (R10)."""
    index = DIST / "index.html"
    if not index.is_file():
        raise ScreenshotError("frontend/dist is missing: run `npm --prefix frontend run build`")
    names = re.findall(r"index-[A-Za-z0-9_-]+\.js", index.read_text())
    if not names:
        raise ScreenshotError("frontend/dist/index.html names no index-*.js")
    return names[0]


def require_fresh_dist():
    """Refuse a bundle older than any source file: never shoot a stale build (R10)."""
    index = DIST / "index.html"
    dist_bundle()
    newest = max((p.stat().st_mtime for p in SRC.rglob("*") if p.is_file()), default=0)
    if index.stat().st_mtime < newest:
        raise ScreenshotError(
            "frontend/dist is older than frontend/src: run `npm --prefix frontend run build`"
        )


def build_bundle(*, tiles):
    """``npm run build``, with the CARTO key emptied for the no-tiles bundle. Never prints env."""
    env = dict(os.environ)
    if not tiles:
        env["VITE_CARTO_API_KEY"] = ""
    run(["npm", "--prefix", str(ROOT / "frontend"), "run", "build"], env=env, quiet=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def fetch(url, *, data=None):
    request = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.status, response.read()


class Server:
    """One ``screenshot_server.py`` on a free localhost port, over its own copy of docs.db."""

    def __init__(self, number, source):
        self.copy = DEMO / f"docs-{number}.db"
        for suffix in ("", "-wal", "-shm"):
            Path(str(self.copy) + suffix).unlink(missing_ok=True)
        shutil.copyfile(source, self.copy)
        # the only way a --db reaches the launcher: through its own resolver
        db = screenshot_server.resolve_db(str(self.copy))
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.proc = subprocess.Popen(
            [sys.executable, str(SCRIPTS / "screenshot_server.py"), "--db", db,
             "--port", str(self.port)],
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.pid = self.proc.pid
        print(f"started the screenshot server (pid {self.pid}) on port {self.port}")

    def wait_ready(self, bundle):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise ScreenshotError("the screenshot server exited early")
            try:
                status, body = fetch(self.url + "/app/")
            except (urllib.error.URLError, ConnectionError, OSError):
                time.sleep(0.3)
                continue
            if status == 200:
                if bundle.encode() not in body:
                    raise ScreenshotError(
                        f"the served /app/ does not name the built {bundle}: a stale server or build"
                    )
                return
            time.sleep(0.3)
        raise ScreenshotError("the screenshot server did not come up")

    def post(self, path, payload):
        status, body = fetch(self.url + path, data=json.dumps(payload).encode())
        if status != 201:
            raise ScreenshotError(f"POST {path} answered {status}")
        return json.loads(body)

    def seed_saved_query_and_report(self):
        """Create the saved query and the report the manifest rows show (ids 1 and 1)."""
        _, body = fetch(self.url + "/sessions")
        cards = json.loads(body)
        cards = cards["sessions"] if isinstance(cards, dict) else cards
        key = next(c["session_key"] for c in cards if c["name"] == KISMET_SESSION)
        saved = self.post(
            "/saved-queries",
            {"name": SAVED_QUERY_NAME, "query": json.dumps(SAVED_QUERY), "view": SAVED_QUERY_VIEW},
        )
        definition = {
            "v": 1,
            "default_scope": {"kind": "sessions", "sessions": [key]},
            "sections": report_sections(saved["id"]),
        }
        self.post("/reports", {"name": REPORT_NAME, "definition": json.dumps(definition)})

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        print(f"stopped the screenshot server (pid {self.pid})")
        for suffix in ("", "-wal", "-shm"):
            Path(str(self.copy) + suffix).unlink(missing_ok=True)


def drive(server, out, build, only):
    """Run the Node driver for the rows of one bundle kind. Returns the written names."""
    cmd = ["node", str(SCRIPTS / "take_screenshots.mjs"), "--base-url", server.url,
           "--out", str(out), "--build", build]
    if only:
        cmd += ["--only", ",".join(only)]
    listed = subprocess.run(cmd + ["--list"], cwd=ROOT, capture_output=True, text=True, check=True)
    names = [line.split("\t")[0] for line in listed.stdout.splitlines()]
    if not names:
        return []
    child = subprocess.Popen(cmd, cwd=ROOT)
    try:
        if child.wait() != 0:
            raise ScreenshotError("the browser driver reported a failed shot")
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait()
    return names


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", default="", help="comma-separated manifest file names")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="directory for the PNGs")
    ap.add_argument("--keep-db", action="store_true", help="leave the per-server database copies")
    args = ap.parse_args(argv)
    only = [n for n in args.only.split(",") if n]
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)

    try:
        require_fresh_dist()
        bundle = dist_bundle()
        source = build_demo_database()
        written = []

        key_rows = subprocess.run(
            ["node", str(SCRIPTS / "take_screenshots.mjs"), "--list", "--build", "key",
             *(["--only", ",".join(only)] if only else [])],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout.splitlines()
        none_rows = subprocess.run(
            ["node", str(SCRIPTS / "take_screenshots.mjs"), "--list", "--build", "none",
             *(["--only", ",".join(only)] if only else [])],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout.splitlines()

        if key_rows:
            server = Server(1, source)
            try:
                server.wait_ready(bundle)
                server.seed_saved_query_and_report()
                written += drive(server, out, "key", only)
            finally:
                server.stop()

        if none_rows:
            build_bundle(tiles=False)
            try:
                bundle = dist_bundle()
                server = Server(2, source)
                try:
                    server.wait_ready(bundle)
                    written += drive(server, out, "none", only)
                finally:
                    server.stop()
            finally:
                build_bundle(tiles=True)

        pngs = [out / name for name in written]
        if strip_png_metadata.main([str(p) for p in pngs]) != 0:
            raise ScreenshotError("the PNG metadata strip refused a shot")
        for png in pngs:
            print(f"{png.name}  {hashlib.sha256(png.read_bytes()).hexdigest()}")
    except ScreenshotError as exc:
        print(f"screenshots: {exc}", file=sys.stderr)
        return 1
    finally:
        if not args.keep_db:
            for copy in DEMO.glob("docs-[0-9]*.db*"):
                with contextlib.suppress(OSError):
                    copy.unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main())
