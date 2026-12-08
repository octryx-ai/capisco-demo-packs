"""Shared test setup: import paths, the seeded world and the optional demo database."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

PACK_DIR = Path(__file__).resolve().parent.parent
for folder in ("", "pipelines", "capisco", "capisco/authoring"):
    sys.path.insert(0, str(PACK_DIR / folder))


@pytest.fixture(scope="session")
def world():
    from deskworld import world as world_module

    return world_module.build(42, "quickstart")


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
