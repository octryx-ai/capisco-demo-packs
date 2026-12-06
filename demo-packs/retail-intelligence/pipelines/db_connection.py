"""Opens a connection to the demo PostgreSQL from RETAIL_DSN or the compose defaults."""
from __future__ import annotations

import os
from pathlib import Path


def demo_dsn() -> str:
    port = os.environ.get("DEMO_DB_PORT", "55440")
    return os.environ.get("RETAIL_DSN", f"postgresql://demo:demo@127.0.0.1:{port}/demo")


def connect(**options):
    import psycopg  # imported lazily so the generator and its tests need no driver

    return psycopg.connect(demo_dsn(), **options)


def run_sql_file(connection, path: Path) -> None:
    """Executes a SQL file as one script inside the caller's transaction."""
    with connection.cursor() as cursor:
        cursor.execute(path.read_text(encoding="utf-8"))
