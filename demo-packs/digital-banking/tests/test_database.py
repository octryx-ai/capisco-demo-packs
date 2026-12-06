"""Loads the quickstart into the demo database (skipped without one) and checks the views the pages read."""
from __future__ import annotations

from pathlib import Path

import pytest

import generate
import load
from conftest import PACK_DIR


@pytest.fixture(scope="module")
def loaded(demo_db, tmp_path_factory):
    out = tmp_path_factory.mktemp("bank-db")
    generate.generate(42, "quickstart", out)
    load.load(out)
    with demo_db.cursor() as cursor:
        cursor.execute((PACK_DIR / "pipelines" / "cockpit.sql").read_text(encoding="utf-8"))
    return demo_db


def scalar(connection, sql):
    with connection.cursor() as cursor:
        cursor.execute(sql)
        return cursor.fetchone()[0]


def test_integrity_checks_are_zero(loaded):
    text = Path(PACK_DIR / "tests" / "validation.sql").read_text(encoding="utf-8")
    checks = text.split("-- Each must be 0.", 1)[1]
    with loaded.cursor() as cursor:
        cursor.execute(checks)
        assert all(problems == 0 for _check, problems in cursor.fetchall())


def test_cockpit_views(loaded):
    assert scalar(loaded, "SELECT count(*) FROM banking_cockpit.kpi_days") == 12
    assert scalar(loaded, "SELECT payments_7d FROM banking_cockpit.kpi_days LIMIT 1") == 609
    assert scalar(loaded, "SELECT count(*) FROM banking_cockpit.balance_days") == 376 * 91
    assert scalar(loaded, "SELECT count(*) FROM banking_cockpit.incident_hours WHERE kind = 'failures'") >= 5
    assert scalar(loaded, "SELECT count(*) FROM banking_cockpit.customer_summary") == 240
    assert scalar(loaded, "SELECT sum(calls_28d) FROM banking_cockpit.operation_summary") == 53597
