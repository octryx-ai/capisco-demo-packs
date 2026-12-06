"""Database tests on the loaded fallback: validation checks, marts, and every page query with and without filters."""
from __future__ import annotations

import json
import re
import sys

import pytest

from conftest import PACK_DIR

sys.path.insert(0, str(PACK_DIR / "capisco"))
sys.path.insert(0, str(PACK_DIR / "capisco" / "authoring"))

import content_model as model  # noqa: E402
import pages  # noqa: E402

PLACEHOLDER = re.compile(r"\$\{([^}]+)}")


def page_queries() -> list:
    ids = {name: n for n, name in enumerate(model.PAGES, 1)}
    built = pages.layouts({d["name"]: d["name"] for d in model.DATASETS}, ids)
    return [(name, q) for name, text in built.items() for q in json.loads(text)["queries"]]


def fill(sql: str, values: dict) -> str:
    """Fills placeholders as Capisco does for a value inside a literal (the pack quotes all of them)."""
    return PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), "")).replace("'", "''"), sql)


def test_validation_checks_pass(loaded_fallback, demo_db):
    text = (PACK_DIR / "tests" / "validation.sql").read_text(encoding="utf-8")
    checks = text.split("SELECT 'order revenue", 1)[1]
    demo_db.execute("SET search_path TO retail, retail_cockpit")
    try:
        rows = demo_db.execute("SELECT 'order revenue" + checks).fetchall()
    finally:
        demo_db.execute("RESET search_path")
    assert rows and all(ok for _, ok in rows), [name for name, ok in rows if not ok]


def test_load_counts_and_marts(loaded_fallback, demo_db):
    counts = loaded_fallback["load"]["counts"]
    assert loaded_fallback["load"]["source"] == "synthetic" and counts["order_lines"] > 100_000
    assert counts["refund_requests"] > 100 and counts["stock_levels"] > 1000
    segments = dict(demo_db.execute("SELECT segment, count(*) FROM retail_cockpit.customer_rfm GROUP BY 1").fetchall())
    assert {"Champions", "At risk", "Lost"} <= set(segments)
    assert demo_db.execute("SELECT count(*) FROM retail_cockpit.product_pairs").fetchone()[0] > 0
    assert demo_db.execute("SELECT count(*) FROM retail.refund_requests WHERE status = 'requested'").fetchone()[0] > 0


@pytest.mark.parametrize("filters", [
    {}, {"filter.country": "Germany", "filter.period": "91"}, {"filter.category": "Kitchen and dining",
                                                              "filter.period": "9999"}])
def test_every_page_query_runs(loaded_fallback, demo_db, filters):
    sample = demo_db.execute("SELECT c.customer_id, p.stock_code, r.invoice_no FROM retail_cockpit.customer_summary c "
                             "CROSS JOIN (SELECT stock_code FROM retail_cockpit.product_summary ORDER BY revenue_rank "
                             "LIMIT 1) p CROSS JOIN (SELECT invoice_no FROM retail.refund_requests LIMIT 1) r "
                             "ORDER BY c.revenue DESC LIMIT 1").fetchone()
    values = {"filter.period": "364", "filter.status": "requested", "param.customer_id": sample[0],
              "param.stock_code": sample[1], "invoice_no": sample[2], **filters}
    empty = []
    for page, q in page_queries():
        rows = demo_db.execute(fill(q["sql"], values)).fetchall()
        if not rows and not filters and q["name"] not in ("pick_needed", "churn_risk"):
            empty.append(f"{page}/{q['name']}")
    assert empty == []
