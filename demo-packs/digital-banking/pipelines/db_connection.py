"""Opens a connection to the demo PostgreSQL from BANK_DSN or the compose defaults."""
from __future__ import annotations

import os


def demo_dsn() -> str:
    port = os.environ.get("DEMO_DB_PORT", "55440")
    return os.environ.get("BANK_DSN", f"postgresql://demo:demo@127.0.0.1:{port}/demo")


def connect(**options):
    import psycopg  # imported lazily so the generator and its tests need no driver

    return psycopg.connect(demo_dsn(), **options)
