"""Static and compile checks for the PROWL.app Swift stub (scripts/launcher/main.swift).

The stub is tested statically because an NSAlert would block a GUI launch from
pytest forever; the GUI rows live in 16-HUMAN-UAT. What is proven here: it
compiles, its escape table equals the Python one, its own titles are fixed and
disjoint from the Python dialog titles, it signals only the child it started,
it speaks the exact launch protocol, it carries pending db/port on every spawn,
it ignores stale exits and drains output before deciding an exit was a crash,
and it holds no absolute path or identity.
"""

import getpass
import pathlib
import re
import shutil
import subprocess

import pytest
from conftest import REPO, run_prowl
from hookarms import scan_paths

import cli
from backend.capture_text import FORMAT_RANGES

SOURCE = REPO / "scripts" / "launcher" / "main.swift"
FORBIDDEN = (
    "pkill",
    "killall",
    "lsof",
    "osascript",
    "NSAppleScript",
    "/bin/sh",
    "launchPath",
)


def _src():
    return SOURCE.read_text(encoding="utf-8")


def _block(text, start):
    """Body (inside the braces) of the first brace block opening after ``start``."""
    i = text.index(start)
    j = text.index("{", i + len(start) - (1 if start.endswith("{") else 0))
    depth = 0
    for k in range(j, len(text)):
        if text[k] == "{":
            depth += 1
        elif text[k] == "}":
            depth -= 1
            if depth == 0:
                return text[j + 1 : k]
    raise AssertionError(f"unbalanced braces after {start!r}")


def _forbidden_hits(text):
    return [w for w in FORBIDDEN if w in text]


def _literal_only_in(text, func_start, literal):
    body = _block(text, func_start)
    return text.count(literal) == body.count(literal) >= 1


def _drain_ok(body):
    """Drain-before-decision invariants for the terminationHandler body."""
    g = body.find("=== self.child")
    drains = [m.start() for m in re.finditer(r"readDataToEndOfFile\(\)", body)]
    if g < 0 or len(drains) < 2:
        return False
    he = body.find("handledExit")
    nil_at = body.find("child = nil")
    first_handler_nil = body.find("readabilityHandler = nil")
    if not (g < first_handler_nil < drains[0] < he):
        return False
    second = body.find("=== self.child", g + 1)
    if not (drains[-1] < second < he and second < nil_at):
        return False
    return body.find("consumeStderr(") < body.find("consumeStdout(")


def _eof_clear_ok(closure):
    return "isEmpty" in closure and "readabilityHandler = nil" in closure


def test_stub_compiles(tmp_path):
    if shutil.which("swiftc") is None:
        pytest.skip("swiftc is not installed")
    out = tmp_path / "PROWL"
    proc = subprocess.run(
        [
            "swiftc",
            "-O",
            "-swift-version",
            "5",
            "-target",
            "arm64-apple-macos14.0",
            "-o",
            str(out),
            str(SOURCE),
        ],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert out.exists()


def test_stub_format_ranges_match_capture_text():
    text = _src()
    start = text.index("let formatRanges")
    block = text[start : text.index("\n]", start)]
    pairs = [
        (int(a, 16), int(b, 16))
        for a, b in re.findall(r"\(0x([0-9A-Fa-f]+), 0x([0-9A-Fa-f]+)\)", block)
    ]
    assert len(pairs) == 22
    assert pairs == list(FORMAT_RANGES)


def test_stub_escape_covers_cc_and_backslash():
    body = _block(_src(), "func escapeLine")
    for token in (
        '"\\\\\\\\"',
        "0x5C",
        "0x1F",
        "0x7F",
        "0x9F",
        "prefix(300)",
        '"\\\\x"',
        '"\\\\u"',
        '"\\\\U"',
    ):
        assert token in body, token


def test_stub_titles_are_fixed_distinct_and_disjoint():
    body = _block(_src(), "enum StubTitle")
    titles = re.findall(r'static let \w+ = "([^"]*)"', body)
    assert len(titles) == 6
    assert len(set(titles)) == 6
    assert not set(titles) & set(cli.LAUNCH_DIALOG_TITLES)


def test_stub_signals_only_its_own_child():
    text = _src()
    assert text.count("kill(pid, SIGKILL)") == 1
    at = text.index("kill(pid, SIGKILL)")
    enclosing = text[text.rindex("asyncAfter", 0, at) : at]
    assert "processIdentifier == pid" in enclosing
    assert _forbidden_hits(text) == []
    assert _forbidden_hits("run pkill -f prowl") == ["pkill"]


def test_stub_speaks_the_launch_protocol(tmp_path):
    text = _src()
    for token in (
        '"ready"',
        '"attached"',
        '"dialog"',
        "suggested_port",
        "PROWLRepo",
        "Library/Logs/PROWL",
        "NSOpenPanel",
        "applicationShouldHandleReopen",
        "terminateLater",
        "reply(toApplicationShouldTerminate",
        '"launch"',
        *(f'"{a}"' for a in cli.ACTION_LABELS),
    ):
        assert token in text, token
    help_text = run_prowl("launch", "--help", cwd=tmp_path)["stdout"]
    offered = set(re.findall(r"--[a-z][a-z-]*", help_text))
    used = set(re.findall(r'"(--[a-z][a-z-]*)"', text))
    assert len(used) == 4
    assert used <= offered


def test_stub_opens_only_loopback_urls():
    text = _src()
    assert '"http://127.0.0.1:"' in text
    calls = [m.start() for m in re.finditer(r"NSWorkspace\.shared\.open\(", text)]
    assert 1 <= len(calls) <= 2
    allowed = (_block(text, "func openBrowser"), _block(text, "func showLogs"))
    assert sum(b.count("NSWorkspace.shared.open(") for b in allowed) == len(calls)


def test_stub_respawn_carries_pending_db_and_port():
    text = _src()
    assert text.count("func spawn(") == 1
    assert "func spawn()" in text
    body = _block(text, "func spawn()")
    assert "pendingDb" in body and "pendingPort" in body
    assert _literal_only_in(text, "func spawn()", '"--db"')
    assert _literal_only_in(text, "func spawn()", '"--port"')
    dlg = _block(text, "func showDialog")
    use_port = dlg[dlg.index('case "use_port"') : dlg.index('case "show_logs"')]
    assert "pendingPort =" in use_port and "spawn()" in use_port
    choose = _block(text, "func chooseDatabase")
    assert "pendingDb =" in choose and "isRunning" in choose
    for ev in ('case "ready"', 'case "attached"'):
        branch = _block(text, "func handle(_ ev")
        part = branch[branch.index(ev) : branch.index('case "', branch.index(ev) + 6)]
        assert "pendingDb = nil" in part and "pendingPort = nil" in part
    assert "restartArgs" not in text
    bad = 'func a() { x("--db") }\nfunc spawn() { y("--port") }\nfunc b() { z("--port") }\n'
    assert not _literal_only_in(bad, "func spawn()", '"--port"')


def test_stub_ignores_stale_child_exits():
    text = _src()
    spawn = _block(text, "func spawn()")
    handler = _block(spawn, "p.terminationHandler =")
    assert "proc in" in spawn[spawn.index("p.terminationHandler =") :][:80]
    assert handler.index("=== self.child") < handler.index("child = nil")
    assert text.count("child = nil") == 1
    first = handler.index("=== self.child")
    second = handler.index("=== self.child", first + 1)
    assert second < handler.index("child = nil")


def test_stub_drains_output_before_exit_decision():
    text = _src()
    spawn = _block(text, "func spawn()")
    body = _block(spawn, "p.terminationHandler =")
    assert _drain_ok(body)
    assert '"(no output; see Show Logs)"' in text
    for name in (
        "o.fileHandleForReading.readabilityHandler =",
        "e.fileHandleForReading.readabilityHandler =",
    ):
        assert _eof_clear_ok(_block(spawn, name))
    assert 'lastStderr = ""' in spawn and "stdoutBuffer = Data()" in spawn
    handle = _block(text, "func handle(_ ev")
    assert "quitting" in handle[handle.index('case "dialog"') :]
    # Planted controls: each broken variant must be rejected by the same checks.
    assert not _drain_ok(body.replace("readDataToEndOfFile()", "handledExit; x", 1))
    first = body.index("=== self.child")
    second = body.index("=== self.child", first + 1)
    assert not _drain_ok(
        body[:second] + "== other" + body[second + len("=== self.child") :]
    )
    assert not _eof_clear_ok(
        "{ h in let d = h.availableData; h.readabilityHandler = nil }"
    )


def test_stub_has_no_absolute_path_or_identity():
    text = _src()
    for derived in (str(REPO), str(pathlib.Path.home()), getpass.getuser()):
        assert derived not in text
    assert scan_paths(["scripts/launcher/main.swift"]) == {}


def _spawn_guard_ok(body):
    """WR-05: spawn() first stops a live child and defers to its termination."""
    proc_at = body.find("let p = Process()")
    m = re.search(
        r"if let c = child, c\.isRunning \{\s*restartPending = true\s*"
        r"c\.terminate\(\)\s*return\s*\}",
        body,
    )
    if m is None or proc_at < 0 or m.start() > proc_at:
        return False
    clear = body.find("restartPending = false", m.end())
    return 0 <= clear < proc_at


def test_stub_spawn_never_orphans_a_live_child():
    body = _block(_src(), "func spawn()")
    assert _spawn_guard_ok(body)
    # Planted controls: no guard, a guard that skips terminate, a guard after the
    # Process is built, and a guard that never clears a stale restartPending.
    assert not _spawn_guard_ok(body.replace("c.terminate()", "c.interrupt()", 1))
    assert not _spawn_guard_ok("let p = Process()\n" + body)
    assert not _spawn_guard_ok(body.replace("restartPending = false", "x = 1"))
    assert not _spawn_guard_ok("owned = false\nlet p = Process()\n")


def _attached_liveness_ok(body):
    """WR-06: the attached refusal applies only while the foreign pid is alive."""
    refuse = body.find("StubTitle.attached")
    alive = body.find("kill(pid, 0) == 0 || errno == EPERM")
    cleared = body.find("attachedPid = nil")
    hidden = body.find("attachedItem.isHidden = true")
    panel = body.find("NSOpenPanel()")
    return 0 <= alive < refuse < cleared < panel and 0 <= hidden < panel


def test_stub_attached_refusal_clears_once_the_server_is_gone():
    text = _src()
    body = _block(text, "func chooseDatabase")
    assert _attached_liveness_ok(body)
    assert text.count("kill(pid, 0)") == 1
    assert not _attached_liveness_ok(
        body.replace("kill(pid, 0) == 0 || errno == EPERM", "true", 1)
    )
    assert not _attached_liveness_ok(body.replace("attachedPid = nil", "x = 1", 1))
