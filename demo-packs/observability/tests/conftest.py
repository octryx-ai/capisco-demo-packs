"""Shared test setup: import paths, one generated day and the optional telemetry database."""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

PACK_DIR = Path(__file__).resolve().parent.parent
for folder in ("pipelines", "capisco"):
    sys.path.insert(0, str(PACK_DIR / folder))

END = datetime(2026, 12, 8, 12, 0)


@pytest.fixture(scope="session")
def day(tmp_path_factory):
    """The quickstart profile for a fixed end: table name -> rows."""
    import generate

    out = tmp_path_factory.mktemp("telemetry")
    generate.generate(42, "quickstart", out, END)
    return {f.stem: [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines()] for f in out.glob("*.jsonl")}


@pytest.fixture(scope="session")
def clickhouse():
    """The load module when the telemetry database answers, else a skip."""
    import load

    try:
        load.call("SELECT 1")
    except (OSError, SystemExit):
        pytest.skip("telemetry database not reachable; start it with `make up`")
    return load
