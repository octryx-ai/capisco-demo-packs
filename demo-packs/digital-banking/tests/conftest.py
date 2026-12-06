"""Shared test setup: import paths, the seeded world, in-process mock services and the optional demo database."""
from __future__ import annotations

import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

PACK_DIR = Path(__file__).resolve().parent.parent
for folder in ("", "pipelines", "services", "capisco", "capisco/authoring"):
    sys.path.insert(0, str(PACK_DIR / folder))

# Obviously fake keys, used only against the in-process mocks of these tests.
TEST_KEYS = {"LEDGER_API_KEY": "test-ledger-key", "RISK_API_KEY": "test-risk-key"}


@pytest.fixture(scope="session")
def world():
    from bankworld import world as world_module

    return world_module.build(42, "quickstart")


class Running:
    def __init__(self, service, server):
        self.service, self.server = service, server
        self.base = f"http://127.0.0.1:{server.server_address[1]}"


def _start(module, key_env, monkeypatch_env, extra=()):
    import mockkit

    monkeypatch_env.setenv(key_env, TEST_KEYS[key_env])
    options = mockkit.arguments(module.__name__, 0, key_env,
                                ["--host", "127.0.0.1", "--port", "0", "--latency-scale", "0",
                                 "--timeout-seconds", "0.2", *extra])
    service = module.build_service(options)
    server = ThreadingHTTPServer(("127.0.0.1", 0), mockkit.make_handler(service))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return Running(service, server)


@pytest.fixture()
def ledger(monkeypatch):
    import ledger_api

    running = _start(ledger_api, "LEDGER_API_KEY", monkeypatch)
    yield running
    running.server.shutdown()
    running.server.server_close()


@pytest.fixture()
def risk(monkeypatch):
    import risk_api

    running = _start(risk_api, "RISK_API_KEY", monkeypatch)
    yield running
    running.server.shutdown()
    running.server.server_close()


@pytest.fixture(scope="session")
def demo_db():
    """A connection to the demo database, or a skip if it is not running."""
    psycopg = pytest.importorskip("psycopg")
    from db_connection import demo_dsn

    try:
        connection = psycopg.connect(demo_dsn(), connect_timeout=2, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("demo database not reachable; start it with `make up`")
    yield connection
    connection.close()
