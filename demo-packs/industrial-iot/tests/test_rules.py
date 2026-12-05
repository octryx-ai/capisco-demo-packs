"""Checks rule definitions, alert folding, proposals, metrics and, with a running database, full evaluation."""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

import evaluate
import load
from alert_folding import fold_into_alerts, propose_work_orders
from conftest import PACK_DIR
from risk_queries import factor_bounds, validate_ruleset
from rule_metrics import ANY_RULE, confusion

RULES_FILE = PACK_DIR / "rules" / "rules.yaml"
T0 = datetime(2026, 1, 5, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def ruleset():
    return evaluate.load_ruleset(RULES_FILE)


def test_rules_are_versioned_and_cover_the_physical_failure_modes(ruleset):
    assert ruleset["version"] and all(r["version"] for r in ruleset["rules"])
    assert {r["failure_mode"] for r in ruleset["rules"]} == {"HDF", "PWF", "OSF", "TWF", None}
    assert all(r.get("work_order") for r in ruleset["rules"] if r["failure_mode"])
    assert 0 < ruleset["alerting"]["alert_risk"] <= ruleset["alerting"]["propose_work_order_risk"] <= 1


def test_overstrain_limits_depend_on_machine_type(ruleset):
    factor = next(r for r in ruleset["rules"] if r["failure_mode"] == "OSF")["factors"][0]
    assert [factor_bounds(factor, t)[1] for t in "LMH"] == [11000.0, 12000.0, 13000.0]


@pytest.mark.parametrize("change", [
    lambda r: r["rules"][0]["factors"][0].update(feature="favourite_colour"),
    lambda r: r["rules"][0]["factors"][0].update(safe=8.6),
    lambda r: r["rules"][2]["factors"][0]["limit_by_type"].pop("H"),
    lambda r: r["rules"][0].update(failure_mode="XYZ"),
    lambda r: r["evaluation"].update(holdout_fraction=0),
])
def test_malformed_rules_are_rejected(ruleset, change):
    broken = copy.deepcopy(ruleset)
    change(broken)
    with pytest.raises(ValueError):
        validate_ruleset(broken)


def fake_score(rule_id, asset, hours, risk, mode="HDF"):
    record_id = f"rec-{asset}-{hours}"
    return {"risk_score_id": f"RS-{rule_id}-{record_id}", "rule_id": rule_id, "rule_version": "1.0.0",
            "ruleset_version": "test@1", "failure_mode": mode, "asset_id": asset, "record_id": record_id,
            "event_time": T0 + timedelta(hours=hours), "risk": Decimal(risk),
            "evidence": {"factors": [], "measurement_ids": [1]}, "alert_id": None}


def sample_scores():
    return [fake_score("IOT-HDF-HEAT-DISSIPATION", "MC-001", h, r)
            for h, r in ((0, "0.750"), (10, "0.950"), (60, "0.800"), (61, "0.400"))] + \
           [fake_score("IOT-HDF-HEAT-DISSIPATION", "MC-002", 5, "0.700")]


def test_hits_fold_into_alerts_and_high_risk_proposes_work(ruleset):
    rules = {r["id"]: r for r in ruleset["rules"]}
    alerts = fold_into_alerts(sample_scores(), rules, ruleset)
    assert sorted((a["asset_id"], len(a["scores"])) for a in alerts) == [("MC-001", 1), ("MC-001", 2), ("MC-002", 1)]
    first = next(a for a in alerts if len(a["scores"]) == 2)
    assert first["max_risk"] == Decimal("0.950") and first["evidence"]["peak"]["record_id"] == "rec-MC-001-10"
    assert first["evidence"]["rule"]["version"] == "1.0.0"
    proposals = propose_work_orders(alerts, rules, ruleset)
    assert len(proposals) == 1 and proposals[0]["alert_id"] == first["alert_id"]
    assert proposals[0]["status"] == "proposed" and proposals[0]["needs_approval"] is True
    assert proposals[0]["created_at"] == T0 + timedelta(hours=10)


def test_alert_ids_do_not_depend_on_input_order(ruleset):
    rules = {r["id"]: r for r in ruleset["rules"]}
    forward = sorted(a["alert_id"] for a in fold_into_alerts(sample_scores(), rules, ruleset))
    backward = sorted(a["alert_id"] for a in fold_into_alerts(list(reversed(sample_scores())), rules, ruleset))
    assert forward == backward


def test_confusion_counts_per_record():
    assert confusion({"a", "b", "c"}, {"b", "c", "d"}, {"a", "b", "d"}) == (1, 1, 1)


def test_fallback_evaluation_produces_evidence(demo_db, loaded_fallback, fallback_dir):
    assert loaded_fallback["counts"]["measurements"] == {"synthetic": 50_000}
    assert load.load(fallback_dir)["measurements"] == {"synthetic": 50_000}
    from run_sql import run_file

    run_file(PACK_DIR / "pipelines" / "features.sql")
    summary = evaluate.run(RULES_FILE, dry_run=False)
    assert set(summary["alerts"]) == {r["id"] for r in evaluate.load_ruleset(RULES_FILE)["rules"]}
    with demo_db.cursor() as cursor:
        cursor.execute("SELECT rule_id, rule_version, evidence FROM industrial.risk_scores")
        scores = cursor.fetchall()
        cursor.execute("SELECT measurement_id FROM industrial.measurements")
        known = {row[0] for row in cursor.fetchall()}
        cursor.execute("SELECT alert_id, rule_id, evidence FROM industrial.alerts")
        alerts = cursor.fetchall()
        cursor.execute("SELECT status, needs_approval, alert_id FROM industrial.work_orders WHERE origin = 'rule'")
        proposals = cursor.fetchall()
        cursor.execute("SELECT DISTINCT rule_id FROM industrial.rule_metrics")
        metric_rules = {row[0] for row in cursor.fetchall()}
    assert scores and all(version == "1.0.0" for _, version, _ in scores)
    for _, _, evidence in scores:
        assert evidence["factors"] and set(evidence["measurement_ids"]) <= known
        assert len(evidence["measurement_ids"]) == 5
    for _, rule_id, evidence in alerts:
        assert evidence["rule"]["id"] == rule_id and evidence["peak"]["risk_score_id"] in evidence["risk_score_ids"]
    assert proposals and all(status == "proposed" and approval and alert for status, approval, alert in proposals)
    assert ANY_RULE in metric_rules and "IOT-HDF-HEAT-DISSIPATION" in metric_rules


def test_evaluation_is_repeatable(demo_db, loaded_fallback):
    def ids():
        with demo_db.cursor() as cursor:
            cursor.execute("SELECT md5(string_agg(alert_id, ',' ORDER BY alert_id)) FROM industrial.alerts")
            alerts = cursor.fetchone()[0]
            cursor.execute("SELECT md5(string_agg(risk_score_id || risk::text, ',' ORDER BY risk_score_id)) "
                           "FROM industrial.risk_scores")
            return alerts, cursor.fetchone()[0]

    evaluate.run(RULES_FILE, dry_run=False)
    first = ids()
    evaluate.run(RULES_FILE, dry_run=False)
    assert ids() == first
