"""Shared test setup: import paths, a generated fallback dataset, the optional workbook and the database."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

PACK_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PACK_DIR / "pipelines"))
sys.path.insert(0, str(PACK_DIR / "rules"))

import generate  # noqa: E402
import retail_source  # noqa: E402


def read_csv(path: Path) -> list:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture(scope="session")
def fallback_dir(tmp_path_factory) -> Path:
    """Quickstart data in fallback mode: synthetic invoice lines, no workbook involved."""
    out = tmp_path_factory.mktemp("fallback")
    generate.generate(42, "quickstart", out, source="synthetic")
    return out


@pytest.fixture(scope="session")
def retail_file() -> Path:
    """The owner's workbook after the licence gate and sha256 check, or a skip if it is not present."""
    if not retail_source.available():
        pytest.skip("Online Retail II workbook not present at its configured location")
    path, _ = retail_source.open_verified()
    return path


@pytest.fixture(scope="session")
def demo_db():
    """A connection to the demo database, or a skip if it is not running."""
    psycopg = pytest.importorskip("psycopg")
    from db_connection import demo_dsn

    try:
        connection = psycopg.connect(demo_dsn(), connect_timeout=2, autocommit=True)
    except psycopg.OperationalError:
        pytest.skip("demo database not reachable; start it with `make up`")
    connection.execute("SET TIME ZONE 'UTC'")
    yield connection
    connection.close()


@pytest.fixture(scope="session")
def loaded_fallback(demo_db, fallback_dir):
    """Loads the fallback data and builds marts, rules and page summaries once for all database tests."""
    import evaluate
    import load
    from run_sql import run_file

    result = load.load(fallback_dir)
    run_file(PACK_DIR / "pipelines" / "marts.sql")
    summary = evaluate.run()
    run_file(PACK_DIR / "pipelines" / "cockpit.sql")
    return {"load": result, "rules": summary}
