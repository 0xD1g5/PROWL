"""`prowl serve`: the subcommand exists, dispatches, and keeps the D-35 tiers.

Rows V-05, V-06, V-07, V-08 and V-23, plus one row that joins what the other
five leave apart.

**Every row here bounds its runtime, because a `serve` that actually started
would block the suite forever.** Three mechanisms, one per shape:

* the `--help` row and the default-host row never start a server at all --
  argparse answers the first from the parser, and the second reads the parser
  directly, in-process;
* the two subprocess rows that DO invoke `serve` drive it down a failure path
  (a port already bound in-test, a database stamped with an unknown schema
  revision) and additionally pass `run_prowl`'s `timeout`, so "the mutation
  under test accidentally let the server start" becomes a named failure in
  seconds rather than a hung run;
* the mount row runs `cmd_serve` IN-PROCESS with `uvicorn.Server.run`
  monkeypatched to a no-op, so nothing is ever bound.

Assertions read `run_prowl`'s returned mapping and compare against the imported
`cli.EXIT_USAGE`, never the literal `2` -- the same reason
`tests/test_readme_documents_the_cli.py` reaches for `getattr(cli, name)`: a
test that restates the constant stops measuring the contract the moment the
contract moves.
"""

import json
import os
import pathlib
import socket
import sqlite3
import subprocess
import time

import pytest
from conftest import (
    FAKE_DIST_ASSET,
    build_fake_dist,
    run_prowl,
)

import cli

#: Seconds a `serve` invocation that must fail is allowed to take. Generous
#: enough for interpreter start plus the FastAPI import on a cold cache, far
#: short of a hang.
SERVE_TIMEOUT_S = 60


@pytest.fixture
def bound_port():
    """Hold a listening socket on an ephemeral loopback port and yield the port.

    The socket stays OPEN for the duration of the test, which is the whole
    point: `prowl serve --port <this>` must then fail to bind. Asking the kernel
    for port 0 and reading back what it gave avoids the flakiness of guessing a
    number that some other process on the developer's machine happens to hold.

    `SO_REUSEADDR` is deliberately NOT set. It would let uvicorn bind the same
    port on some platforms and the row would measure nothing.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        yield sock.getsockname()[1]
    finally:
        sock.close()


def _stamp_user_version(db, version):
    """Stamp `PRAGMA user_version` on `db`, as a future schema revision would.

    The same helper `tests/test_cli_ingest.py` uses for the `ingest` side of
    this guard, repeated rather than imported so this module states its own
    setup: a PRAGMA takes no bound parameter, so the version is formatted in,
    and it is an `int` from this module's literals, never from input.
    """
    con = sqlite3.connect(db)
    try:
        con.execute(f"PRAGMA user_version = {int(version)}")
    finally:
        con.close()


def test_serve_is_a_registered_subcommand(tmp_path):
    """V-05. `prowl serve --help` is answered by a real registered subparser.

    **This row is not sufficient on its own, and saying so is the point.**
    argparse answers `--help` from the PARSER, so a `serve` entry added to
    `build_parser` with no corresponding arm in `main`'s dispatch chain passes
    this test unchanged -- and then exits 0 having done nothing when actually
    invoked, because `main` has no `else`. See
    `test_serve_does_not_silently_exit_zero` (V-07), which is the row that
    closes that gap; this one only establishes that the flag surface published
    by the plan is the flag surface the operator gets.
    """
    res = run_prowl("serve", "--help", cwd=tmp_path, timeout=SERVE_TIMEOUT_S)
    assert res["returncode"] == cli.EXIT_OK, res["stderr"]
    for flag in ("--db", "--host", "--port", "--static-dir", "--capture-root"):
        assert flag in res["stdout"], (
            f"`prowl serve --help` does not name {flag}: {res['stdout']}"
        )


def test_the_default_host_is_loopback():
    """V-23 / T-05-28. The parser's DEFAULT host is loopback.

    **The default is the security property, not the existence of `--host`.**
    This API carries no authentication of any kind, so what matters is what an
    operator who typed nothing but `prowl serve` gets: a socket only processes
    on their own machine can reach. `--host` stays available and a deliberate
    `prowl serve --host <wildcard>` remains a visible choice the operator made;
    what must not happen is that choice being made FOR them by a default.

    So this asserts the parsed default, not that the flag is accepted -- a test
    of the latter shape would pass identically against a default that published
    the API to the whole LAN.
    """
    parsed = cli.build_parser().parse_args(["serve"])
    assert parsed.host == "127.0.0.1", (
        f"the default --host is {parsed.host!r}. An unauthenticated API must"
        " not be published beyond loopback by default (T-05-28)."
    )
    assert parsed.port == 8000


def test_serve_does_not_silently_exit_zero(tmp_path, bound_port):
    """V-07. A `serve` invocation that cannot possibly succeed is NOT exit 0.

    **This row exists because of a recurring finding in this project's own
    STATE.md: a command that runs, reports success, and did nothing.**
    `cli.main`'s dispatch is `if args.command == "ingest": ...` with no `else`,
    so a subcommand registered in `build_parser` but missing from the chain
    makes `main` return `None`, which `sys.exit(None)` renders as exit 0. The
    process would print nothing, fail nothing, and start no server.

    `test_serve_is_a_registered_subcommand` passes straight over that, because
    argparse answers `--help` without ever reaching the dispatch. This row
    invokes `serve` for real, against a port already held open, and asserts only
    that the code is NON-ZERO -- the weaker assertion on purpose, so that it
    measures "something happened" independently of V-06's claim about WHICH
    non-zero code. Delete the `elif args.command == "serve"` arm and this goes
    red at 0 while V-05 stays green.
    """
    res = run_prowl(
        "serve",
        "--port",
        bound_port,
        "--db",
        tmp_path / "fresh.db",
        cwd=tmp_path,
        timeout=SERVE_TIMEOUT_S,
    )
    assert res["returncode"] != 0, (
        "`prowl serve` against an already-bound port exited 0. Either the"
        " dispatch arm is missing and main() returned None, or a failure was"
        f" swallowed. stdout={res['stdout']!r} stderr={res['stderr']!r}"
    )


def test_a_bind_failure_exits_with_the_structural_tier(tmp_path, bound_port):
    """V-06 / T-05-29. A bind failure exits `EXIT_USAGE`, never uvicorn's 3.

    uvicorn's `STARTUP_FAILURE` is 3 (`uvicorn/config.py:81`) and `server.py`
    calls `sys.exit` with it from `:192` when the bind fails -- measured on
    0.54.0, and NOT avoided by using `Config`/`Server` instead of `uvicorn.run`,
    because the `sys.exit` is inside `Server` itself. 3 is outside D-35's tier
    set entirely, so a wrapper script branching on PROWL's exit codes would read
    "port already in use" as something the contract never defined.

    `cmd_serve`'s narrow `except SystemExit` backstop is what remaps it. Remove
    that backstop and this row observes 3.
    """
    res = run_prowl(
        "serve",
        "--port",
        bound_port,
        "--db",
        tmp_path / "fresh.db",
        cwd=tmp_path,
        timeout=SERVE_TIMEOUT_S,
    )
    assert res["returncode"] == cli.EXIT_USAGE, (
        f"a bind failure exited {res['returncode']}, not cli.EXIT_USAGE."
        f" stderr={res['stderr']!r}"
    )
    assert "could not start" in res["stderr"]
    assert str(bound_port) in res["stderr"], (
        "the refusal does not name the port it could not bind, so the operator"
        f" cannot act on it: {res['stderr']!r}"
    )


def test_a_schema_mismatch_is_refused_at_the_cli_tier(tmp_path):
    """V-08 / T-05-29. An unknown schema revision exits 2 with the CLI's message.

    `check_schema_version` also runs in `backend.app`'s lifespan, and that is
    exactly the trap: from there the SAME `CliError` -- the one `main` maps to
    `EXIT_USAGE` for `prowl ingest` -- is caught by uvicorn's lifespan handling
    and turned into "Application startup failed" plus exit 3 (measured during
    research on a `user_version = 99` database). `prowl serve` and
    `prowl ingest` would then disagree about what an unknown schema revision
    means to a shell.

    `cmd_serve`'s PRE-FLIGHT call, before the application is even constructed,
    is what keeps them in agreement.

    **Which assertion below actually catches the pre-flight's removal was
    MEASURED, not assumed, and the answer is not the obvious one.** With the
    pre-flight deleted the process still exits 2, because `cmd_serve`'s
    `except SystemExit` backstop remaps the lifespan's exit 3 as readily as it
    remaps a bind failure's; and the schema message is still somewhere in
    stderr, because uvicorn prints the lifespan traceback. So the first two
    assertions are NOT discriminating for that mutation. What the operator
    actually loses is the diagnosis: the headline becomes "the server could not
    start on 127.0.0.1:8000" over a raw Python traceback, which names the wrong
    problem. The last two assertions are the ones that measure it.

    No port is bound for this row and none needs to be: the refusal must happen
    before uvicorn exists. `timeout` is the guard for the case where it does
    not.
    """
    db = tmp_path / "stamped.db"
    sqlite3.connect(db).close()
    _stamp_user_version(db, 99)

    res = run_prowl("serve", "--db", db, cwd=tmp_path, timeout=SERVE_TIMEOUT_S)
    assert res["returncode"] == cli.EXIT_USAGE, (
        f"a v99 database under `serve` exited {res['returncode']}."
        f" stderr={res['stderr']!r}"
    )
    assert "was built by schema v99" in res["stderr"], (
        "the operator was not told what is wrong in the CLI's own words;"
        f" stderr={res['stderr']!r}"
    )
    assert "Application startup failed" not in res["stderr"], (
        "uvicorn's lifespan reported the failure, which means the pre-flight"
        " did not run first"
    )
    assert "Traceback" not in res["stderr"], (
        "the operator was handed a Python traceback. A refusal the CLI"
        " diagnosed is presented by `present_operator_error` as one line, so a"
        " traceback here means the refusal escaped through uvicorn instead;"
        f" stderr={res['stderr']!r}"
    )


def test_serve_hands_uvicorn_an_app_carrying_the_spa_mount(tmp_path, monkeypatch):
    """The join the five rows above cannot see: `cmd_serve` really mounts the bundle.

    V-05, V-06, V-07, V-08 and V-23 all drive `serve` down a FAILURE path or
    stop at the parser, precisely so that nothing blocks. That means a
    `cmd_serve` which silently dropped its `mount_spa(app, static_dir)` call
    leaves every one of them green. `mount_spa` is proven in isolation by plan
    05-05 and the dispatch arm in isolation by V-07; without this row nothing
    joins them except a human opening a browser.

    **Asserting that a route with path `/app/{full_path:path}` exists is NOT
    sufficient, and this was measured rather than assumed.** `create_app`
    already calls `mount_spa(app, None)` on its last line, which registers the
    D-03 diagnostic page at those same three paths -- so the path is present
    whether or not `cmd_serve` ever mounted anything. The route-table assertion
    below therefore pins the D-02 contract (the six locked API paths and
    `/summary` still match, and the SPA did not displace them) while the
    DISCRIMINATING assertion is the one after it: the app actually serves the
    bundle's asset bytes, which only the real-bundle branch of `mount_spa` can
    do. The diagnostic branch answers `text/html`.

    Nothing is ever bound: `uvicorn.Server.run` is replaced with a recorder, so
    `cmd_serve` builds the real `uvicorn.Config` with the real app and returns.
    """
    import uvicorn
    from fastapi.testclient import TestClient

    dist = build_fake_dist(tmp_path / "dist")
    db = tmp_path / "fresh.db"

    captured = {}

    def recording_run(self):
        captured["app"] = self.config.app
        captured["host"] = self.config.host
        captured["port"] = self.config.port

    monkeypatch.setattr(uvicorn.Server, "run", recording_run)

    args = cli.build_parser().parse_args(
        ["serve", "--db", str(db), "--static-dir", str(dist)]
    )
    assert cli.cmd_serve(args) == cli.EXIT_OK

    app = captured["app"]
    assert (captured["host"], captured["port"]) == ("127.0.0.1", 8000)

    paths = {getattr(route, "path", None) for route in app.routes}
    assert "/app/{full_path:path}" in paths
    for locked in (
        "/ingest",
        "/sessions",
        "/sessions/{id}",
        "/sessions/{id}/networks",
        "/networks/{bssid}",
        "/sessions/{id}/map",
        "/summary",
        "/sessions/{id}/pqc",
    ):
        assert locked in paths, (
            f"{locked} is missing from the app `cmd_serve` handed uvicorn;"
            " the SPA mount displaced a D-02 locked path"
        )

    with TestClient(app, raise_server_exceptions=False, base_url="http://127.0.0.1") as client:
        served = client.get(f"/app/{FAKE_DIST_ASSET}")
    assert served.status_code == 200
    # The BYTES of the bundle's own file, read back from the tree `cmd_serve`
    # was pointed at. `FAKE_DIST_MARKER` deliberately is NOT used here:
    # measured, the D-03 diagnostic page also contains the bare string `PROWL`
    # (`<h1>PROWL</h1>`), so matching on it would pass under the very mutation
    # this row exists to catch.
    assert served.text == (dist / FAKE_DIST_ASSET).read_text(encoding="utf-8")
    assert "text/html" not in served.headers["content-type"], (
        "the app `cmd_serve` handed uvicorn answered the bundle's asset path"
        " with HTML, which is the D-03 diagnostic page -- so the bundle was"
        " never mounted and the operator would see a 'not built' notice while"
        " pointing at a built bundle. content-type="
        f"{served.headers['content-type']!r}"
    )


def _free_port():
    """An ephemeral loopback port, released before it is handed back.

    Hardcoding a port makes the row flaky against whatever else the developer is
    running; asking the kernel for 0 and reading it back does not.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
    finally:
        sock.close()


def _listening(port, deadline_s=45):
    """True once something accepts a loopback connection on ``port``."""
    end = time.time() + deadline_s
    while time.time() < end:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.5)
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.25)
    return False


def _live_holder_lock(db):
    """A live child pid plus a dead port, written as ``db``'s serve lockfile."""
    import sys

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    dead = _free_port()
    lock = pathlib.Path(os.path.realpath(db) + ".prowl-serve")
    lock.write_text(json.dumps({"pid": child.pid, "port": dead}))
    return child, lock


def _reap(child):
    child.kill()
    child.wait(timeout=10)


def test_serve_lock_refuses_live_holder_and_leaves_lock_intact(tmp_path):
    db = tmp_path / "s.db"
    db.write_bytes(b"")
    child, lock = _live_holder_lock(db)
    try:
        before = lock.read_bytes()
        with (
            pytest.raises(cli.ServeLockHeld) as exc,
            cli.serve_lock(str(db), _free_port()),
        ):
            pytest.fail("entered")
        assert "PROWL is serving" in str(exc.value)
        assert str(child.pid) in str(exc.value)
        assert lock.read_bytes() == before
        assert not list(tmp_path.glob(".prowl-serve-*.tmp"))
    finally:
        _reap(child)


def test_serve_lock_replaces_stale_lock(tmp_path):
    import sys

    db = tmp_path / "s.db"
    db.write_bytes(b"")
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(timeout=30)
    lock = pathlib.Path(os.path.realpath(db) + ".prowl-serve")
    lock.write_text(json.dumps({"pid": child.pid, "port": 9}))
    port = _free_port()
    with cli.serve_lock(str(db), port):
        assert json.loads(lock.read_text()) == {"pid": os.getpid(), "port": port}
    assert not lock.exists()
