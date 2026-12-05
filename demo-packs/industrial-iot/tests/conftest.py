"""Shared test setup: import paths, a generated fallback dataset, the optional AI4I file and database."""
from __future__ import annotations

import csv
import sys
from datetime import datetime
from pathlib import Path

import pytest

PACK_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PACK_DIR / "pipelines"))
sys.path.insert(0, str(PACK_DIR / "rules"))
sys.path.insert(0, str(PACK_DIR / "replay"))

import ai4i_source  # noqa: E402
import generate  # noqa: E402

START = datetime(2026, 1, 1)
DAYS = 28


def read_csv(path: Path) -> list:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture(scope="session")
def fallback_dir(tmp_path_factory) -> Path:
    """Quickstart data in fallback mode: synthetic process records, no AI4I file involved."""
    out = tmp_path_factory.mktemp("fallback")
    generate.generate(42, "quickstart", out, START, DAYS, source="synthetic")
    return out


@pytest.fixture(scope="session")
def ai4i_file() -> Path:
    """The owner's AI4I file after the licence gate and sha256 check, or a skip if it is not present."""
    if not ai4i_source.available():
        pytest.skip("AI4I file not present at its configured location")
    path, _ = ai4i_source.open_verified()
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
    yield connection
    connection.close()


@pytest.fixture(scope="session")
def loaded_fallback(demo_db, fallback_dir):
    """Loads the fallback data and runs features and rules once for all database tests."""
    import evaluate
    import load
    from run_sql import run_file

    counts = load.load(fallback_dir)
    run_file(PACK_DIR / "pipelines" / "features.sql")
    summary = evaluate.run(PACK_DIR / "rules" / "rules.yaml", dry_run=False)
    return {"counts": counts, "summary": summary}
