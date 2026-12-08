"""Unit rows for the Phase 16 launcher helpers in ``cli.py``.

Covers the pure decisions behind ``prowl launch`` (D-375): where state lives, which
database is chosen, whether a file is a PROWL database, what every dialog says,
who holds a port. Assertions use ``cli`` constants, never copied literals; hostile
characters are built with ``chr()``.
"""

import ast
import errno
import http.client
import http.server
import json
import logging
import logging.handlers
import os
import queue
import socket
import sqlite3
import subprocess
import sys
import threading

import codescan
import pytest
from conftest import PROWL_BIN, REPO, build_fake_dist, run_prowl
from test_cli_serve import SERVE_TIMEOUT_S

import cli
from backend.capture_text import escape_capture

# --- state file ---------------------------------------------------------------


def test_state_path_is_under_application_support(tmp_path, monkeypatch):
    want = tmp_path / "Library" / "Application Support" / "PROWL" / "launcher.json"
    assert cli.launcher_state_path(home=tmp_path) == want
    monkeypatch.setenv("HOME", str(tmp_path))
    assert cli.launcher_state_path() == want


def test_state_round_trip(tmp_path):
    path = tmp_path / "sub" / "launcher.json"
    db = tmp_path / "x.db"
    cli.write_launcher_state(path, db=db, port=8123)
    assert cli.read_launcher_state(path) == {"db": os.path.realpath(db), "port": 8123}
    assert json.loads(path.read_text())["version"] == cli.LAUNCH_STATE_VERSION


def test_state_write_is_atomic(tmp_path, monkeypatch):
    path = tmp_path / "launcher.json"
    cli.write_launcher_state(path, db=tmp_path / "a.db", port=8000)
    before = path.read_bytes()

    def boom(*_a, **_k):
        raise OSError("replace refused")

    monkeypatch.setattr(cli.os, "replace", boom)
    with pytest.raises(OSError):
        cli.write_launcher_state(path, db=tmp_path / "b.db", port=8001)
    assert path.read_bytes() == before
    assert not list(tmp_path.glob(".launcher-*"))


@pytest.mark.parametrize(
    "content",
    [
        None,
        "{not json",
        "[1, 2]",
        json.dumps({"db": "relative/x.db", "port": 8000}),
        json.dumps({"db": "/abs/x.db", "port": "8000"}),
        json.dumps({"db": "/abs/x.db", "port": 80}),
        json.dumps({"db": "/abs/x.db", "port": 70000}),
    ],
)
def test_state_missing_or_corrupt_reads_empty(tmp_path, content):
    path = tmp_path / "launcher.json"
    if content is not None:
        path.write_text(content)
    got = cli.read_launcher_state(path)
    assert isinstance(got, dict)
    if content is None or content in ("{not json", "[1, 2]"):
        assert got == {}
    else:
        assert "port" not in got or got["port"] == 8000
        assert "db" not in got or os.path.isabs(got["db"])


def test_choose_launch_db_order(tmp_path):
    exists = tmp_path / "default.db"
    exists.write_bytes(b"")
    absent = str(tmp_path / "absent.db")
    assert cli.choose_launch_db("a", "r", str(exists)) == ("a", "argument")
    assert cli.choose_launch_db(None, "r", str(exists)) == ("r", "remembered")
    assert cli.choose_launch_db(None, None, str(exists)) == (
        str(exists),
        "repo-default",
    )
    assert cli.choose_launch_db(None, None, absent) == (None, "none")


# --- pre-checks ---------------------------------------------------------------


def test_precheck_db_missing_path_stays_missing(tmp_path):
    path = tmp_path / "absent.db"
    got = cli.precheck_db(str(path))
    assert got["title"] == cli.TITLE_DB_MISSING
    assert got["actions"] == ["choose_db", "quit"]
    assert escape_capture(str(path)) in got["body"]
    assert "prowl ingest --db" in got["body"]
    assert not path.exists()


def test_precheck_db_non_prowl_file_untouched(tmp_path):
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    junk = tmp_path / "junk.db"
    junk.write_bytes(os.urandom(4096))
    for path in (empty, junk):
        before = (path.read_bytes(), path.stat().st_mtime_ns)
        got = cli.precheck_db(str(path))
        assert got["title"] == cli.TITLE_NOT_PROWL_DB
        assert (path.read_bytes(), path.stat().st_mtime_ns) == before


def test_precheck_db_corrupt_prowl_file_is_unusable_not_foreign(tmp_path):
    """WR-02: a damaged SQLite file is "could not open", never "not a PROWL database"."""
    path = tmp_path / "corrupt.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE session (id INTEGER)")
    for i in range(30):
        con.execute(f"CREATE TABLE t{i} (x)")
    con.commit()
    con.close()
    raw = bytearray(path.read_bytes())
    raw[100:112] = b"\xff" * 12  # page 1's b-tree header: SQLITE_CORRUPT on read
    path.write_bytes(bytes(raw))
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    got = cli.precheck_db(str(path))
    assert got["title"] == cli.TITLE_DB_UNUSABLE
    assert "choose_db" in got["actions"]
    assert escape_capture(str(path)) in got["body"]
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


def _only_for(real, target, exc):
    def wrapper(path, *a, **k):
        if os.fspath(path) == os.fspath(target):
            raise exc
        return real(path, *a, **k)

    return wrapper


@pytest.mark.parametrize(
    ("code", "title"),
    [(errno.EPERM, cli.TITLE_PRIVACY), (errno.EACCES, cli.TITLE_UNREADABLE)],
)
def test_precheck_db_stat_denied(tmp_path, monkeypatch, code, title):
    target = tmp_path / "x.db"
    err = PermissionError(code, os.strerror(code))
    monkeypatch.setattr(cli.os, "stat", _only_for(os.stat, str(target), err))
    got = cli.precheck_db(str(target))
    assert got["title"] == title
    if code == errno.EPERM:
        assert "System Settings" in got["body"]
        assert "Privacy & Security" in got["body"]
        assert "Operation not permitted" in got["body"]


def test_precheck_static_dir_without_index(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    got = cli.precheck_static_dir(str(empty))
    assert got["title"] == cli.TITLE_NOT_BUILT
    assert "npm --prefix frontend ci" in got["body"]
    assert "npm --prefix frontend run build" in got["body"]
    assert cli.precheck_static_dir(str(build_fake_dist(tmp_path / "dist"))) is None


def test_precheck_capture_root_missing(tmp_path):
    missing = tmp_path / "uploads"
    got = cli.precheck_capture_root(str(missing))
    assert got["title"] == cli.TITLE_UPLOADS_MISSING
    assert "mkdir" in got["body"]
    assert escape_capture(str(missing)) in got["body"]
    missing.mkdir()
    assert cli.precheck_capture_root(str(missing)) is None


def test_dialog_bodies_escape_hostile_paths(tmp_path):
    bad = chr(0x1B) + "d" + chr(0x202E)
    path = tmp_path / bad / "x.db"
    got = cli.precheck_db(str(path))
    assert escape_capture(str(path)) in got["body"]
    assert chr(0x1B) not in got["body"]
    assert chr(0x202E) not in got["body"]


@pytest.mark.parametrize("case", ["version", "drift"])
def test_schema_refusal_dialog_escapes_hostile_text(tmp_path, case):
    """T-16-09: the schema-refusal body carries the realpath and column names escaped."""
    hostile_dir = tmp_path / ("d" + chr(0x1B) + chr(0x202E))
    hostile_dir.mkdir()
    db = hostile_dir / "x.db"
    bad_col = "c" + chr(0x202E) + "x"
    con = sqlite3.connect(str(db))
    try:
        if case == "version":
            con.execute("CREATE TABLE session (id INTEGER)")
            con.execute("PRAGMA user_version = 7")
        else:
            con.execute(f'CREATE TABLE session (id INTEGER, "{bad_col}" TEXT)')
        con.commit()
    finally:
        con.close()
    res = run_prowl(
        "launch",
        *_launch_args(tmp_path, db, _free_port()),
        cwd=tmp_path,
        env=_launch_env(tmp_path),
        timeout=SERVE_TIMEOUT_S,
    )
    assert res["returncode"] == cli.EXIT_USAGE, res
    events = [json.loads(line) for line in res["stdout"].splitlines() if line]
    assert [e["event"] for e in events] == ["dialog"]
    body = events[0]["body"]
    assert events[0]["title"] == cli.TITLE_DB_UNUSABLE
    assert escape_capture(os.path.realpath(str(db))) in body
    assert chr(0x1B) not in body
    assert chr(0x202E) not in body
    assert "choose_db" in events[0]["actions"]
    if case == "version":
        assert "schema v7" in body
    else:
        assert escape_capture(bad_col) in body
    assert "Traceback" not in res["stderr"]


def test_dialog_shape():
    d = cli.dialog("T", "B", ["choose_db", "quit"])
    assert d["buttons"] == [cli.ACTION_LABELS[a] for a in d["actions"]]
    assert "suggested_port" not in d
    d = cli.dialog("T", "B", ["use_port", "quit"], suggested_port=8003)
    assert d["suggested_port"] == 8003
    assert d["event"] == "dialog"
    assert len(cli.LAUNCH_DIALOG_TITLES) == 11
    assert len(set(cli.LAUNCH_DIALOG_TITLES)) == 11


def test_no_database_dialog_names_the_fix():
    d = cli.no_database_dialog()
    assert d["title"] == cli.TITLE_NO_DB
    assert d["actions"] == ["choose_db", "quit"]
    assert "prowl ingest --db" in d["body"]


# --- port probe, classification, bind -----------------------------------------


def _free_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
    finally:
        sock.close()


class _FakeServer:
    """A loopback HTTP server answering /health with a fixed status and body."""

    def __init__(self, status, body):
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                payload = json.dumps(outer.body).encode()
                self.send_response(outer.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_a):
                pass

        self.status = status
        self.body = body
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_a):
        self.httpd.shutdown()
        self.httpd.server_close()


def test_probe_free_port():
    assert cli.probe_port(_free_port()) == ("free", None)


def test_classify_plain_socket_listener_is_foreign():
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", 0))
        sock.listen(5)
        assert cli.classify_port(sock.getsockname()[1], "/x/a.db")[0] == "foreign"
    finally:
        sock.close()


def test_classify_http_404_is_foreign():
    with _FakeServer(404, {"detail": "nope"}) as srv:
        assert cli.classify_port(srv.port, "/x/a.db")[0] == "foreign"


def test_classify_wrong_app_is_foreign():
    with _FakeServer(200, {"app": "other", "db": "/x/a.db"}) as srv:
        assert cli.classify_port(srv.port, "/x/a.db")[0] == "foreign"


def _health(db, version=None):
    from backend.report_export import prowl_version

    return {
        "app": "prowl",
        "version": version or prowl_version(),
        "db": db,
        "pid": 1,
    }


def test_classify_same_db_attaches(tmp_path):
    db = tmp_path / "a.db"
    health = _health(os.path.realpath(db))
    with _FakeServer(200, health) as srv:
        assert cli.classify_port(srv.port, str(db)) == ("attach", health)


def test_classify_case_variant_attaches(tmp_path):
    db = tmp_path / "a.db"
    db.write_bytes(b"")
    variant = tmp_path / "A.DB"
    if not variant.exists():
        pytest.skip("case-sensitive volume")
    health = _health(os.path.realpath(db))
    with _FakeServer(200, health) as srv:
        assert cli.classify_port(srv.port, str(variant)) == ("attach", health)


def test_classify_other_db(tmp_path):
    health = _health(os.path.realpath(tmp_path / "other.db"))
    with _FakeServer(200, health) as srv:
        assert cli.classify_port(srv.port, str(tmp_path / "a.db")) == (
            "other_db",
            health,
        )


def test_classify_version_mismatch_still_attaches_and_logs_both(tmp_path, caplog):
    from backend.report_export import prowl_version

    db = tmp_path / "a.db"
    health = _health(os.path.realpath(db), version="0.0.0-older")
    with (
        caplog.at_level(logging.INFO, logger="prowl.launcher"),
        _FakeServer(200, health) as srv,
    ):
        kind, _ = cli.classify_port(srv.port, str(db))
    assert kind == "attach"
    records = [r for r in caplog.records if r.name == "prowl.launcher"]
    assert len(records) == 1
    text = records[0].getMessage()
    assert "0.0.0-older" in text
    assert prowl_version() in text


def test_wildcard_listener_is_not_free(tmp_path):
    wild = socket.socket()
    try:
        wild.bind(("", 0))
        wild.listen(5)
        port = wild.getsockname()[1]
        assert cli.probe_port(port)[0] != "free"
        assert cli.classify_port(port, str(tmp_path / "a.db"))[0] == "foreign"
        # Positive control: the hole the probe closes (D-375 amended).
        probe = socket.socket()
        try:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", port))
        finally:
            probe.close()
    finally:
        wild.close()


def test_suggest_port_skips_held_ports():
    assert cli.SUGGEST_PORTS == range(8001, 8010)
    ports = [_free_port() for _ in range(3)]
    while len(set(ports)) < 3:
        ports = [_free_port() for _ in range(3)]
    held = socket.socket()
    try:
        held.bind(("127.0.0.1", ports[0]))
        held.listen(1)
        assert cli.suggest_port(ports) == ports[1]
        socks = [held]
        try:
            for p in ports[1:]:
                s = socket.socket()
                s.bind(("127.0.0.1", p))
                s.listen(1)
                socks.append(s)
            assert cli.suggest_port(ports) is None
        finally:
            for s in socks[1:]:
                s.close()
    finally:
        held.close()


def test_bind_loopback_sets_reuse_and_listens():
    port = _free_port()
    sock = cli.bind_loopback(port)
    try:
        assert sock.getsockname()[0] == cli.LAUNCH_HOST
        assert sock.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) != 0
        client = socket.create_connection((cli.LAUNCH_HOST, port), timeout=2)
        client.close()
        with pytest.raises(OSError) as exc:
            cli.bind_loopback(port)
        assert exc.value.errno == errno.EADDRINUSE
    finally:
        sock.close()


def test_port_dialogs():
    d = cli.port_held_dialog(8000, 8003)
    assert d["title"] == cli.TITLE_PORT_HELD
    assert d["actions"] == ["use_port", "quit"]
    assert d["suggested_port"] == 8003
    assert "8000" in d["body"]
    assert "do not carry over" in d["body"]
    d = cli.port_held_dialog(8000, None)
    assert d["suggested_port"] is None
    assert "8001-8009" in d["body"]
    d = cli.other_db_dialog(8000, "/x/other.db", None)
    assert d["title"] == cli.TITLE_OTHER_DB
    assert "/x/other.db" in d["body"]
    assert "will not stop" in d["body"]


def test_launcher_log_config_shape(tmp_path):
    log_dir = tmp_path / "logs"
    cfg = cli.launcher_log_config(log_dir)
    handlers = [
        h
        for h in cfg["handlers"].values()
        if h["class"] == "logging.handlers.RotatingFileHandler"
    ]
    assert len(handlers) == 1
    h = handlers[0]
    assert h["filename"] == str(log_dir / "prowl.log")
    assert 0 < h["maxBytes"] <= 1_000_000
    assert h["backupCount"] == 3
    assert h["encoding"] == "utf-8"
    assert cfg["loggers"]["uvicorn.access"]["handlers"] == []
    assert cfg["loggers"]["uvicorn.access"]["propagate"] is False
    name = next(k for k, v in cfg["handlers"].items() if v is h)
    for logger in ("uvicorn", "uvicorn.error", "prowl.launcher", "backend"):
        assert name in cfg["loggers"][logger]["handlers"]


def test_emit_survives_a_broken_pipe(monkeypatch, capsys):
    cli._emit({"event": "ready"})
    line = capsys.readouterr().out
    assert line.endswith("\n")
    assert json.loads(line) == {"event": "ready"}

    class Broken:
        def write(self, _s):
            raise BrokenPipeError

        def flush(self):
            raise BrokenPipeError

    broken = Broken()
    monkeypatch.setattr(sys, "stdout", broken)
    assert cli._emit({"event": "ready"}) is None
    assert sys.stdout is not broken
    sys.stdout.close()


# --- registration and the AST rows (16-03 Task 1 and 2) -------------------------


def _launch_env(tmp_path):
    env = dict(os.environ)
    env["HOME"] = str(tmp_path)
    for k in ("PROWL_DB", "PROWL_STATIC_DIR", "PROWL_CAPTURE_ROOT"):
        env.pop(k, None)
    return env


def test_launch_does_not_silently_exit_zero(tmp_path):
    dist = build_fake_dist(tmp_path / "dist")
    caps = tmp_path / "caps"
    caps.mkdir()
    res = run_prowl(
        "launch",
        "--db",
        tmp_path / "absent.db",
        "--static-dir",
        dist,
        "--capture-root",
        caps,
        cwd=tmp_path,
        env=_launch_env(tmp_path),
        timeout=SERVE_TIMEOUT_S,
    )
    assert res["returncode"] != 0


@pytest.mark.parametrize("bad", ["80", "x", "70000"])
def test_launch_port_type_rejects_out_of_range(bad):
    with pytest.raises(SystemExit) as exc:
        cli.build_parser().parse_args(["launch", "--port", bad])
    assert exc.value.code == cli.EXIT_USAGE


def test_cmd_launch_passes_access_log_false():
    path = REPO / "cli.py"
    fn = codescan._function(path, "cmd_launch")
    calls = [
        n
        for n in ast.walk(fn)
        if isinstance(n, ast.Call) and codescan._dotted(n.func) == "uvicorn.Config"
    ]
    assert len(calls) == 1
    kws = {k.arg: k.value for k in calls[0].keywords}
    assert isinstance(kws.get("access_log"), ast.Constant)
    assert kws["access_log"].value is False
    assert "log_config" in kws
    assert "log_level" not in kws

    order = codescan.call_order(path, "cmd_launch")
    run = order.index("server.run")
    assert order.index("bind_loopback") < run
    assert order.index("signal.signal") < run
    assert (
        order.index("precheck_db")
        < order.index("check_schema_version")
        < order.index("create_app")
    )


# --- lifecycle rows (16-03 Task 3) ---------------------------------------------


def _spawn_launch(tmp_path, *extra, env=None):
    proc = subprocess.Popen(
        [str(PROWL_BIN), "launch", *extra],
        cwd="/",
        env=env or _launch_env(tmp_path),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    q = queue.Queue()

    def pump():
        for line in proc.stdout:
            q.put(line)

    threading.Thread(target=pump, daemon=True).start()
    return proc, q


def _next_event(q, deadline_s=SERVE_TIMEOUT_S):
    return json.loads(q.get(timeout=deadline_s))


def _stop(proc):
    if proc.poll() is None:
        proc.kill()
    proc.communicate(timeout=10)


def _launch_args(tmp_path, db, port=None):
    dist = build_fake_dist(tmp_path / "dist")
    caps = tmp_path / "caps"
    caps.mkdir(exist_ok=True)
    args = ["--db", str(db), "--static-dir", str(dist), "--capture-root", str(caps)]
    if port is not None:
        args += ["--port", str(port)]
    return args


def test_launch_writes_no_state_before_ready(tmp_path):
    empty = tmp_path / "empty-dist"
    empty.mkdir()
    caps = tmp_path / "caps"
    caps.mkdir()
    proc, q = _spawn_launch(
        tmp_path,
        "--db",
        str(tmp_path / "x.db"),
        "--static-dir",
        str(empty),
        "--capture-root",
        str(caps),
    )
    try:
        ev = _next_event(q)
        proc.communicate(timeout=SERVE_TIMEOUT_S)
    finally:
        _stop(proc)
    assert ev["event"] == "dialog"
    assert ev["title"] == cli.TITLE_NOT_BUILT
    assert proc.returncode == cli.EXIT_USAGE
    assert not cli.launcher_state_path(home=tmp_path).exists()


def test_launch_no_empty_db_end_to_end(tmp_path):
    absent = tmp_path / "absent.db"
    proc, q = _spawn_launch(tmp_path, *_launch_args(tmp_path, absent))
    try:
        ev = _next_event(q)
        proc.communicate(timeout=SERVE_TIMEOUT_S)
    finally:
        _stop(proc)
    assert ev["title"] == cli.TITLE_DB_MISSING
    assert proc.returncode == cli.EXIT_USAGE
    assert not absent.exists()
    assert not list(tmp_path.glob("absent.db*"))

    plain = tmp_path / "plain.db"
    con = sqlite3.connect(plain)
    con.execute("CREATE TABLE unrelated (x)")
    con.commit()
    con.close()
    before = plain.read_bytes()
    proc, q = _spawn_launch(tmp_path, *_launch_args(tmp_path, plain))
    try:
        ev = _next_event(q)
        proc.communicate(timeout=SERVE_TIMEOUT_S)
    finally:
        _stop(proc)
    assert ev["title"] == cli.TITLE_NOT_PROWL_DB
    assert proc.returncode == cli.EXIT_USAGE
    assert plain.read_bytes() == before


# --- reuse and conflict rows (16-04) ---------------------------------------------


def _run_inside_serve_lock(funcname, run_attr):
    fn = codescan._function(REPO / "cli.py", funcname)
    for node in ast.walk(fn):
        if not isinstance(node, ast.With):
            continue
        guards = [
            i.context_expr
            for i in node.items
            if isinstance(i.context_expr, ast.Call)
            and codescan._dotted(i.context_expr.func) == "serve_lock"
        ]
        if not guards:
            continue
        for inner in ast.walk(node):
            if (
                isinstance(inner, ast.Call)
                and codescan._dotted(inner.func) == run_attr
            ):
                return True
    return False


def test_launch_wraps_server_run_in_serve_lock():
    assert _run_inside_serve_lock("cmd_launch", "server.run")
    assert _run_inside_serve_lock("cmd_serve", "server.run")
