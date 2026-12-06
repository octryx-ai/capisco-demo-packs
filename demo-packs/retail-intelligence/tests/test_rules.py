"""Checks rule definitions, alert folding, and the rule results in the database."""
from __future__ import annotations

from datetime import datetime, timedelta

import evaluate
from rule_queries import BY_RULE

NOW = datetime(2011, 12, 9, 12, 50)


def hit(rule, subject, weeks_ago, value=1.0, severity="medium"):
    return {"rule_id": rule, "subject_id": subject, "as_of": NOW - timedelta(days=7 * weeks_ago), "value": value,
            "severity": severity, "evidence": {}}


def test_every_rule_has_its_query_and_parameters():
    spec = evaluate.load_rules()
    assert {r["id"] for r in spec["rules"]} == set(BY_RULE)
    for rule in spec["rules"]:
        assert rule["subject"] in ("product", "customer") and rule["version"] and rule["title"]
        names = {part.split(")s")[0] for part in BY_RULE[rule["id"]].split("%(")[1:]}
        assert names - {"as_ofs"} <= set(rule["params"]), rule["id"]


def test_moments_go_back_weekly_from_now():
    when = evaluate.moments(NOW, 7, 3)
    assert when == [NOW, NOW - timedelta(days=7), NOW - timedelta(days=14)]


def test_consecutive_weeks_fold_into_one_alert():
    hits = [hit("R", "A", 3), hit("R", "A", 2, 5.0, "high"), hit("R", "A", 1), hit("R", "A", 0)]
    [alert] = evaluate.fold(hits, 7, NOW)
    assert alert["hit_count"] == 4 and alert["status"] == "open" and alert["severity"] == "high"
    assert alert["peak"]["value"] == 5.0 and {h["alert_id"] for h in hits} == {alert["alert_id"]}


def test_a_gap_starts_a_new_alert_and_old_ones_close():
    hits = [hit("R", "A", 5), hit("R", "A", 4), hit("R", "A", 1), hit("R", "B", 3)]
    alerts = evaluate.fold(hits, 7, NOW)
    assert [(a["subject_id"], a["hit_count"], a["status"]) for a in alerts] == \
        [("A", 2, "closed"), ("A", 1, "closed"), ("B", 1, "closed")]


def test_alert_ids_are_stable():
    first = evaluate.fold([hit("R", "A", 2), hit("R", "A", 1)], 7, NOW)
    second = evaluate.fold([hit("R", "A", 1), hit("R", "A", 2)], 7, NOW)
    assert first[0]["alert_id"] == second[0]["alert_id"]


def test_rules_raise_alerts_on_the_fallback(loaded_fallback, demo_db):
    summary = loaded_fallback["rules"]
    assert summary["moments"] == 26 and summary["alerts"] > 0 and summary["open"] > 0
    rows = dict(demo_db.execute("SELECT rule_id, count(*) FROM retail.alerts GROUP BY rule_id").fetchall())
    assert rows.get("RTL-RETURN-RATE-SPIKE", 0) > 0, "the fallback's defect windows must trigger the spike rule"
    assert rows.get("RTL-STOCKOUT", 0) > 0
    bad = demo_db.execute("SELECT count(*) FROM retail.alerts WHERE status = 'open' AND last_seen <> "
                          "(SELECT as_of FROM retail_cockpit.clock)").fetchone()[0]
    assert bad == 0


def test_rerun_gives_the_same_alerts(loaded_fallback, demo_db):
    before = demo_db.execute("SELECT array_agg(alert_id ORDER BY alert_id) FROM retail.alerts").fetchone()[0]
    evaluate.run()
    after = demo_db.execute("SELECT array_agg(alert_id ORDER BY alert_id) FROM retail.alerts").fetchone()[0]
    assert before == after
