"""Scores asset_features with rules.yaml and writes risk scores, alerts, proposed work orders and rule metrics.

Usage: python3 rules/evaluate.py [--rules rules/rules.yaml] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

RULES_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(RULES_DIR))
sys.path.insert(0, str(RULES_DIR.parent / "pipelines"))

import rule_metrics  # noqa: E402
from alert_folding import fold_into_alerts, propose_work_orders  # noqa: E402
from db_connection import connect  # noqa: E402
from operations import clear_operations  # noqa: E402
from risk_queries import score_rule, validate_ruleset  # noqa: E402


def load_ruleset(path: Path) -> dict:
    import yaml

    with path.open(encoding="utf-8") as handle:
        document = yaml.safe_load(handle)
    validate_ruleset(document)
    return document


def evaluate(cursor, ruleset: dict) -> dict:
    """Returns scores, alerts, proposals and metrics for the whole rule set without writing anything."""
    version = f"{ruleset['ruleset']}@{ruleset['version']}"
    rules_by_id = {rule["id"]: rule for rule in ruleset["rules"]}
    scores = []
    for rule in ruleset["rules"]:
        scores.extend(score_rule(cursor, rule, version))
    alerts = fold_into_alerts(scores, rules_by_id, ruleset)
    proposals = propose_work_orders(alerts, rules_by_id, ruleset)
    metrics = rule_metrics.compute(cursor, scores, ruleset)
    return {"scores": scores, "alerts": alerts, "proposals": proposals, "metrics": metrics}


def to_json(value) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def write_results(cursor, result: dict) -> None:
    """Replaces earlier rule output; scheduled and operator work orders stay untouched.

    The operations layer depends on the rule-made orders, so it is cleared too; `make operations` rebuilds it.
    """
    clear_operations(cursor)
    cursor.execute("DELETE FROM industrial.work_orders WHERE origin = 'rule'")
    cursor.execute("DELETE FROM industrial.risk_scores")
    cursor.execute("DELETE FROM industrial.alerts")
    cursor.execute("DELETE FROM industrial.rule_metrics")
    with cursor.copy("COPY industrial.alerts (alert_id, rule_id, rule_version, failure_mode, severity, asset_id, "
                     "first_seen, last_seen, hit_count, max_risk, evidence) FROM STDIN") as copy:
        for a in result["alerts"]:
            copy.write_row((a["alert_id"], a["rule_id"], a["rule_version"], a["failure_mode"], a["severity"],
                            a["asset_id"], a["first_seen"], a["last_seen"], len(a["scores"]), a["max_risk"],
                            to_json(a["evidence"])))
    with cursor.copy("COPY industrial.risk_scores (risk_score_id, rule_id, rule_version, ruleset_version, "
                     "failure_mode, asset_id, record_id, event_time, risk, evidence, alert_id) FROM STDIN") as copy:
        for s in result["scores"]:
            copy.write_row((s["risk_score_id"], s["rule_id"], s["rule_version"], s["ruleset_version"],
                            s["failure_mode"], s["asset_id"], s["record_id"], s["event_time"], s["risk"],
                            to_json(s["evidence"]), s["alert_id"]))
    cursor.executemany(
        "INSERT INTO industrial.work_orders (work_order_id, asset_id, kind, status, priority, origin, alert_id, "
        "needs_approval, created_at, due_at, description, source) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'rule')",
        [(p["work_order_id"], p["asset_id"], p["kind"], p["status"], p["priority"], p["origin"], p["alert_id"],
          p["needs_approval"], p["created_at"], p["due_at"], p["description"]) for p in result["proposals"]])
    columns = ("ruleset_version", "rule_id", "failure_mode", "split", "split_from", "split_to", "alert_risk",
               "records", "true_positives", "false_positives", "false_negatives", "precision", "recall")
    cursor.executemany(
        f"INSERT INTO industrial.rule_metrics ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})",
        [tuple(m[c] for c in columns) for m in result["metrics"]])


def run(rules_path: Path, dry_run: bool) -> dict:
    ruleset = load_ruleset(rules_path)
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("SET TIME ZONE 'UTC'")
        result = evaluate(cursor, ruleset)
        if not dry_run:
            write_results(cursor, result)
    return {
        "ruleset": f"{ruleset['ruleset']}@{ruleset['version']}",
        "scores": Counter(s["rule_id"] for s in result["scores"]),
        "alerts": Counter(a["rule_id"] for a in result["alerts"]),
        "proposals": Counter(p["kind"] for p in result["proposals"]),
        "metrics": result["metrics"],
    }


def format_ratio(value) -> str:
    return "  n/a " if value is None else f"{float(value):6.3f}"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rules", type=Path, default=RULES_DIR / "rules.yaml")
    parser.add_argument("--dry-run", action="store_true", help="evaluate without writing results")
    args = parser.parse_args(argv)
    summary = run(args.rules, args.dry_run)
    print(f"rule set {summary['ruleset']}")
    for rule_id in sorted(summary["scores"]):
        print(f"{rule_id:<26} risk scores {summary['scores'][rule_id]:>6}  alerts {summary['alerts'][rule_id]:>5}")
    print(f"alerts {sum(summary['alerts'].values())}, proposed work orders {sum(summary['proposals'].values())} "
          f"({', '.join(f'{k}={v}' for k, v in sorted(summary['proposals'].items()))})")
    print("precision / recall per record at alert_risk (tp, fp, fn):")
    for m in summary["metrics"]:
        print(f"  {m['rule_id']:<26} {m['failure_mode']:<4} {m['split']:<11} precision {format_ratio(m['precision'])}"
              f"  recall {format_ratio(m['recall'])}  ({m['true_positives']}, {m['false_positives']}, "
              f"{m['false_negatives']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
