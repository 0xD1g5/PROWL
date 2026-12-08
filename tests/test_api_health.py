"""``GET /health``: server identity for the launcher (Phase 16, D-383, D-384).

The launcher reuses a running server only when ``app == "prowl"`` AND ``db`` equals its
own database's realpath, and uses ``pid`` for readiness. These rows pin that contract:
exactly four keys, no capture-derived text, and ``db`` as a realpath.
"""

import importlib.metadata
import os

import pytest

from tests.conftest import build_client, client_over

KEYS = {"app", "version", "db", "pid"}


def test_health_returns_exactly_the_four_identity_keys(tmp_path):
    with build_client(tmp_path) as client:
        r = client.get("/health")
    assert r.status_code == 200
    assert set(r.json()) == KEYS
    assert r.json()["app"] == "prowl"


def test_health_db_is_the_realpath_of_the_server_database(tmp_path):
    with build_client(tmp_path) as first:
        assert first.get("/health").status_code == 200
    target = tmp_path / "api.db"
    assert target.exists()
    link = tmp_path / "link.db"
    os.symlink(target, link)
    with client_over(link, tmp_path) as client:
        db = client.get("/health").json()["db"]
    assert db == os.path.realpath(target)
    assert db != str(link)


def test_health_pid_is_this_process(tmp_path):
    with build_client(tmp_path) as client:
        assert client.get("/health").json()["pid"] == os.getpid()


def test_health_version_is_the_package_metadata(tmp_path):
    with build_client(tmp_path) as client:
        assert client.get("/health").json()["version"] == importlib.metadata.version(
            "prowl"
        )


def test_health_version_falls_back_to_unknown(tmp_path, monkeypatch):
    def missing(name):
        raise importlib.metadata.PackageNotFoundError(name)

    with build_client(tmp_path) as client:
        monkeypatch.setattr(importlib.metadata, "version", missing)
        assert client.get("/health").json()["version"] == "unknown"


def test_health_is_not_under_the_spa_prefix(tmp_path):
    with build_client(tmp_path) as client:
        r = client.get("/app/health")
        try:
            body = r.json()
        except ValueError:
            body = None
        assert not (isinstance(body, dict) and set(body) == KEYS)
        paths = [getattr(route, "path", None) for route in client.app.routes]
    assert paths.count("/health") == 1


# --- WR-07: the Host-header allow-list (DNS-rebinding guard) -------------------


def test_foreign_host_header_is_refused(tmp_path):
    """A page that rebinds its own name to 127.0.0.1 still sends that name as Host."""
    with build_client(tmp_path) as client:
        r = client.get("/health", headers={"host": "attacker.example:8000"})
        assert r.status_code == 400
        assert "prowl" not in r.text
        assert client.get("/sessions", headers={"host": "evil.test"}).status_code == 400


def test_loopback_host_headers_are_served(tmp_path):
    with build_client(tmp_path) as client:
        for host in ("127.0.0.1", "127.0.0.1:8000", "localhost:5173", "[::1]:8000"):
            r = client.get("/health", headers={"host": host})
            assert r.status_code == 200, host
            assert r.json()["app"] == "prowl"


def test_the_allow_list_is_loopback_only_and_never_wildcard():
    from backend.app import LOOPBACK_HOSTS

    assert set(LOOPBACK_HOSTS) == {"127.0.0.1", "localhost", "[::1]"}
    assert not any("*" in h for h in LOOPBACK_HOSTS)


@pytest.mark.parametrize(
    ("bind", "foreign_status"),
    [("127.0.0.1", 400), ("localhost", 400), ("::1", 400), ("192.0.2.10", 200)],
)
def test_serve_keeps_the_host_check_unless_the_operator_publishes(
    tmp_path, monkeypatch, bind, foreign_status
):
    """``prowl serve`` on loopback refuses foreign Host headers; ``--host <LAN>`` does not.

    Binding a non-loopback interface is the operator publishing the API on purpose,
    and its clients then send that interface's own name, so the check is lifted only
    there. Nothing is bound: ``uvicorn.Server.run`` is replaced with a recorder.
    """
    import uvicorn
    from fastapi.testclient import TestClient

    import cli

    captured = {}
    monkeypatch.setattr(
        uvicorn.Server, "run", lambda self: captured.setdefault("app", self.config.app)
    )
    args = cli.build_parser().parse_args(
        ["serve", "--db", str(tmp_path / "fresh.db"), "--host", bind]
    )
    assert cli.cmd_serve(args) == cli.EXIT_OK
    with TestClient(captured["app"], base_url="http://127.0.0.1") as client:
        assert client.get("/health").status_code == 200
        r = client.get("/health", headers={"host": "attacker.example"})
    assert r.status_code == foreign_status
