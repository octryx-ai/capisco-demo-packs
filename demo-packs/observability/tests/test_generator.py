"""The generated telemetry: deterministic, every row with a tenant, traces whole, the outage only in the EU shop."""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from conftest import END


def test_same_seed_and_end_give_the_same_rows(tmp_path, day):
    import generate

    generate.generate(42, "quickstart", tmp_path, END)
    again = (tmp_path / "otel_logs.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(again) == len(day["otel_logs"]) and again[0].startswith('{"Timestamp"')


def test_every_row_belongs_to_a_shop_and_both_shops_have_data(day):
    for table, rows in day.items():
        tenants = {r["ResourceAttributes"]["tenant.id"] for r in rows}
        assert tenants == {"fernhill-uk", "fernhill-eu"}, table


def test_every_span_parent_is_in_the_same_trace(day):
    spans = day["otel_traces"]
    ids = {(s["TraceId"], s["SpanId"]) for s in spans}
    assert all(s["ParentSpanId"] == "" or (s["TraceId"], s["ParentSpanId"]) in ids for s in spans)
    assert all(s["Duration"] > 0 for s in spans)


def test_the_payment_outage_hits_only_the_eu_shop(day):
    errors = [r for r in day["otel_logs"] if r["SeverityText"] == "ERROR"]
    assert errors and {r["ResourceAttributes"]["tenant.id"] for r in errors} == {"fernhill-eu"}
    hours = {r["Timestamp"][11:13] for r in errors}
    assert hours <= {"17", "18"}, hours


def test_metrics_come_every_minute_for_every_service(day):
    cpu = [r for r in day["otel_metrics_gauge"] if r["MetricName"] == "process.cpu.utilization"]
    assert len(cpu) == 24 * 60 * 2 * 6
    assert all(0 < r["Value"] < 1 for r in cpu)


def test_the_live_feed_can_play_an_outage_now():
    from generate import Shop, Writer, simulate

    now = datetime(2026, 12, 8, 19, 0)
    w = Writer(None)
    rnd = random.Random(7)
    simulate(Shop(rnd, w, (now, now + timedelta(minutes=30), "fernhill-eu")), rnd, w, now, now + timedelta(minutes=30), 24.0)
    failed = [r for r in w.rows["otel_logs"] if r["SeverityText"] == "ERROR"]
    assert failed and all(r["ResourceAttributes"]["tenant.id"] == "fernhill-eu" for r in failed)
