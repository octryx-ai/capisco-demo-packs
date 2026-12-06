"""Evaluates rules.yaml at weekly moments, stores every hit in retail.rule_hits and folds them into retail.alerts.

Usage: python3 rules/evaluate.py [--dry-run]. Needs the marts (pipelines/marts.sql); ids are content hashes, so a
rerun over the same data gives the same alerts.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pipelines"))
sys.path.insert(0, str(HERE))

from db_connection import connect  # noqa: E402
from rule_queries import BY_RULE  # noqa: E402
from stable_ids import stable_id  # noqa: E402

RULES_FILE = HERE / "rules.yaml"
HIT_COLUMNS = ("hit_id", "rule_id", "rule_version", "ruleset_version", "subject_kind", "subject_id", "as_of", "value",
               "threshold", "severity", "evidence", "alert_id")
SEVERITY_ORDER = {"medium": 1, "high": 2}


def load_rules(path: Path = RULES_FILE) -> dict:
    import yaml

    return yaml.safe_load(path.read_text(encoding="utf-8"))


def moments(now, every_days: int, steps: int) -> list:
    """The evaluation moments, newest first: now, now - every_days, ..."""
    return [now - timedelta(days=every_days * k) for k in range(steps)]


def fold(hits: list, every_days: int, latest) -> list:
    """Groups hits of one rule on one subject whose moments follow each other by at most every_days into alerts.

    `hits` are dicts with rule_id, subject_id, as_of, value, severity, evidence; returns alert dicts and sets
    hit['alert_id'].
    """
    alerts, current = [], None
    for hit in sorted(hits, key=lambda h: (h["rule_id"], h["subject_id"], h["as_of"])):
        same = current and current["rule_id"] == hit["rule_id"] and current["subject_id"] == hit["subject_id"]
        if not same or hit["as_of"] - current["last_seen"] > timedelta(days=every_days, hours=1):
            current = {"alert_id": stable_id("AL", hit["rule_id"], hit["subject_id"], hit["as_of"].isoformat()),
                       "rule_id": hit["rule_id"], "subject_id": hit["subject_id"], "first_seen": hit["as_of"],
                       "last_seen": hit["as_of"], "hit_count": 0, "peak": hit, "severity": hit["severity"]}
            alerts.append(current)
        current["last_seen"], current["hit_count"] = hit["as_of"], current["hit_count"] + 1
        if hit["value"] >= current["peak"]["value"]:
            current["peak"] = hit
        if SEVERITY_ORDER[hit["severity"]] > SEVERITY_ORDER[current["severity"]]:
            current["severity"] = hit["severity"]
        hit["alert_id"] = current["alert_id"]
    for alert in alerts:
        alert["status"] = "open" if alert["last_seen"] == latest else "closed"
    return alerts


LABELS = {"product": "SELECT stock_code, coalesce(description, stock_code) FROM retail.products",
          "customer": "SELECT customer_id, 'Customer ' || customer_id || ' (' || country || ')' FROM retail.customers"}


def run(rules_path: Path = RULES_FILE, dry_run: bool = False) -> dict:
    spec = load_rules(rules_path)
    every, steps = spec["evaluation"]["every_days"], spec["evaluation"]["steps"]
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("SET TIME ZONE 'UTC'")
        cursor.execute("SELECT as_of FROM retail_cockpit.clock")
        now = cursor.fetchone()[0]
        when = moments(now, every, steps)
        hits, titles = [], {}
        for rule in spec["rules"]:
            titles[rule["id"]] = rule
            cursor.execute(BY_RULE[rule["id"]], {**rule["params"], "as_ofs": when})
            for subject, as_of, value, threshold, severity, evidence in cursor.fetchall():
                hits.append({"rule_id": rule["id"], "rule_version": rule["version"], "subject_kind": rule["subject"],
                             "subject_id": subject, "as_of": as_of, "value": float(value),
                             "threshold": float(threshold), "severity": severity, "evidence": evidence})
        alerts = fold(hits, every, now)
        labels = {kind: dict(cursor.execute(sql).fetchall()) for kind, sql in LABELS.items()}
        summary = {"moments": len(when), "hits": len(hits), "alerts": len(alerts),
                   "open": sum(a["status"] == "open" for a in alerts),
                   "by_rule": {r: sum(a["rule_id"] == r for a in alerts) for r in titles}}
        if dry_run:
            return summary
        cursor.execute("TRUNCATE retail.rule_hits, retail.alerts")
        with cursor.copy("COPY retail.rule_hits (" + ", ".join(HIT_COLUMNS) + ") FROM STDIN") as copy:
            for h in hits:
                copy.write_row((stable_id("HIT", h["rule_id"], h["subject_id"], h["as_of"].isoformat()), h["rule_id"],
                                h["rule_version"], spec["version"], h["subject_kind"], h["subject_id"], h["as_of"],
                                h["value"], h["threshold"], h["severity"], json.dumps(h["evidence"], default=str),
                                h["alert_id"]))
        with cursor.copy("COPY retail.alerts (alert_id, rule_id, rule_version, title, subject_kind, subject_id, "
                         "subject_label, severity, status, first_seen, last_seen, hit_count, peak_value, evidence) "
                         "FROM STDIN") as copy:
            for a in alerts:
                rule, peak = titles[a["rule_id"]], a["peak"]
                evidence = {"rule": {"id": rule["id"], "version": rule["version"], "title": rule["title"],
                                     "params": rule["params"]},
                            "peak": {"as_of": peak["as_of"].isoformat(), "value": peak["value"],
                                     "threshold": peak["threshold"], **peak["evidence"]}}
                copy.write_row((a["alert_id"], a["rule_id"], rule["version"], rule["title"], rule["subject"],
                                a["subject_id"], labels[rule["subject"]].get(a["subject_id"], a["subject_id"]),
                                a["severity"], a["status"], a["first_seen"], a["last_seen"], a["hit_count"],
                                peak["value"], json.dumps(evidence, default=str)))
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rules", type=Path, default=RULES_FILE)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    print(json.dumps(run(args.rules, args.dry_run), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
