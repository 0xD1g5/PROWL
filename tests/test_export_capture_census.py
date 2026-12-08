"""AST census: no export module reads a raw PQC capture field unescaped (folded todo O2).

Folded todo 2026-10-18-pqc-capture-text-outside-the-panel. Sweep result on 2026-10-18:
``backend/report_export.py``, ``backend/report_posture.py`` and ``backend/query_export.py``
read none of ``privacy_raw``, ``cipher_raw`` or ``auth_raw``. This test pins that. The scan
is by ``ast``: a string constant equal to a raw field name (a subscript key) or an attribute
of that name, anywhere outside a docstring.

A later change that must read one of them declares the site in ``DECLARED`` as
``(module, enclosing function) -> escape point`` and routes the value through exactly one
call to ``escape_capture`` or ``capture_bdi`` inside that function. The declared table is
compared both ways, so a stale declaration also fails.

The planted hostile character is built with chr(), never typed.
"""

import ast

from backend import query_export
from tests.codescan import REPO

RAW_FIELDS = ("privacy_raw", "cipher_raw", "auth_raw")
MODULES = (
    "backend/report_export.py",
    "backend/report_posture.py",
    "backend/query_export.py",
)
ESCAPE_POINTS = ("escape_capture", "capture_bdi")

# (module, enclosing function) -> the single escape point. Empty today: the sweep is clean.
DECLARED: dict[tuple[str, str], str] = {}


def _docstring_nodes(tree):
    skip = set()
    for node in ast.walk(tree):
        if isinstance(
            node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
        ):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                skip.add(id(body[0].value))
    return skip


def raw_reads(source):
    """Every (enclosing function, field) where code names a raw PQC field, docstrings aside."""
    tree = ast.parse(source)
    skip = _docstring_nodes(tree)
    found = set()

    def visit(node, scope):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            scope = node.name
        if (
            isinstance(node, ast.Constant)
            and id(node) not in skip
            and isinstance(node.value, str)
            and node.value in RAW_FIELDS
        ):
            found.add((scope, node.value))
        if isinstance(node, ast.Attribute) and node.attr in RAW_FIELDS:
            found.add((scope, node.attr))
        for child in ast.iter_child_nodes(node):
            visit(child, scope)

    visit(tree, "<module>")
    return found


def escape_call_count(source, funcname):
    """How many calls to an escape point the named function's body makes."""
    tree = ast.parse(source)
    count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == funcname:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    fn = sub.func
                    name = (
                        fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", None)
                    )
                    if name in ESCAPE_POINTS:
                        count += 1
    return count


def _census():
    reported = {}
    for rel in MODULES:
        source = (REPO / rel).read_text(encoding="utf-8")
        for func, field in raw_reads(source):
            reported[(rel, func)] = reported.get((rel, func), set()) | {field}
    return reported


def test_modules_exist():
    for rel in MODULES:
        assert (REPO / rel).is_file(), rel


def test_reported_sites_equal_declared_sites():
    reported = set(_census())
    assert reported == set(DECLARED), (
        f"undeclared raw-field reads: {sorted(reported - set(DECLARED))}; "
        f"stale declarations: {sorted(set(DECLARED) - reported)}"
    )


def test_each_declared_site_has_exactly_one_escape_point():
    for (rel, func), point in DECLARED.items():
        assert point in ESCAPE_POINTS
        source = (REPO / rel).read_text(encoding="utf-8")
        assert escape_call_count(source, func) == 1, f"{rel}:{func}"


def test_planted_read_is_reported():
    planted = 'def render(row):\n    return row["cipher_raw"]\n'
    assert raw_reads(planted) == {("render", "cipher_raw")}
    attr = "def render(row):\n    return row.privacy_raw\n"
    assert raw_reads(attr) == {("render", "privacy_raw")}


def test_name_in_docstring_only_is_not_reported():
    text = 'def render(row):\n    """Never reads cipher_raw or auth_raw."""\n    return 1\n'
    assert raw_reads(text) == set()


def test_escape_counter_sees_zero_one_and_two_calls():
    zero = 'def f(r):\n    return r["cipher_raw"]\n'
    one = 'def f(r):\n    return escape_capture(r["cipher_raw"])\n'
    two = 'def f(r):\n    return capture_bdi(escape_capture(r["cipher_raw"]))\n'
    assert [escape_call_count(s, "f") for s in (zero, one, two)] == [0, 1, 2]


def test_csv_export_never_emits_a_raw_bidi_override():
    rlo = chr(0x202E)
    row = {
        "bssid": "02:00" + ":5e:00:00:01",
        "essid": "cafe" + rlo,
        "hidden": False,
        "channel": 6,
        "band": "2.4",
        "security_class": "wpa2",
        "best_power": -60,
        "first_seen_utc": 1_700_000_000.0,
        "last_seen_utc": 1_700_000_100.0,
        "est_method": "strongest_interp",
        "vendor": "Acme",
        "err_m": 16.5,
        "pqc": {
            "bucket": "unknown",
            "bits": None,
            "nist": None,
            "privacy_raw": "WPA2" + rlo,
            "cipher_raw": "CCMP" + rlo,
            "auth_raw": "PSK" + rlo,
        },
        "geo": {"kind": "unknown"},
        "session_id": 1,
        "session_key": "sess" + rlo,
        "session_name": "name" + rlo,
        "collector_kind": "kismet",
        "kismet_type": "Wi-Fi AP" + rlo,
        "pmf": {"state": "value", "value": "capable", "reason": None},
        "mobile": {"state": "value", "value": True, "reason": None},
        "span_m": {"state": "value", "value": 1386.2, "reason": None},
    }
    visible = list(query_export.EXPORT_COLUMNS)
    data = query_export.csv_bytes([row], visible, {}).decode("utf-8")
    assert rlo not in data
    # the planted essid proves the check can fail: it is escaped, not dropped
    assert "cafe" + chr(92) + "u202e" in data
