"""Measures each rule's hits against the failure labels per record, on a time-based calibration/holdout split."""
from __future__ import annotations

from decimal import Decimal

ANY_RULE = "ANY-FAILURE-RULE"
ANY_MODE = "ANY"


def split_bounds(cursor, holdout_fraction: float) -> dict:
    """Returns {split: (from, to)}; calibration ends where holdout starts, at a fixed share of the time span."""
    cursor.execute("SELECT min(event_time), max(event_time) FROM industrial.asset_mapping")
    first, last = cursor.fetchone()
    boundary = first + (last - first) * (1 - holdout_fraction)
    return {"calibration": (first, boundary), "holdout": (boundary, last), "all": (first, last)}


def in_split(moment, split: str, bounds: dict) -> bool:
    start, end = bounds[split]
    if split == "calibration":
        return start <= moment < end
    return start <= moment <= end


def ratio(numerator: int, denominator: int):
    return None if denominator == 0 else (Decimal(numerator) / Decimal(denominator)).quantize(Decimal("0.0001"))


def confusion(flagged: set, positives: set, records: set) -> tuple:
    tp = len(flagged & positives & records)
    fp = len((flagged & records) - positives)
    fn = len((positives & records) - flagged)
    return tp, fp, fn


def compute(cursor, scores: list, ruleset: dict) -> list:
    """Returns rule_metrics rows; a record counts as flagged when the rule's risk reaches alert_risk."""
    alert_risk = ruleset["alerting"]["alert_risk"]
    bounds = split_bounds(cursor, ruleset["evaluation"]["holdout_fraction"])
    cursor.execute("SELECT record_id, event_time FROM industrial.asset_mapping")
    times = dict(cursor.fetchall())
    cursor.execute("SELECT record_id, failure_type FROM industrial.failures")
    positives = {}
    for record_id, failure_type in cursor.fetchall():
        positives.setdefault(failure_type, set()).add(record_id)
    split_records = {split: {r for r, t in times.items() if in_split(t, split, bounds)} for split in bounds}
    targets = []
    for rule in ruleset["rules"]:
        if rule.get("failure_mode"):
            flagged = {s["record_id"] for s in scores if s["rule_id"] == rule["id"] and s["risk"] >= alert_risk}
            targets.append((rule["id"], rule["failure_mode"], flagged, positives.get(rule["failure_mode"], set())))
    any_flagged = set().union(*(t[2] for t in targets)) if targets else set()
    targets.append((ANY_RULE, ANY_MODE, any_flagged, set().union(*positives.values()) if positives else set()))
    version = str(ruleset["version"])
    rows = []
    for rule_id, mode, flagged, labelled in targets:
        for split, (start, end) in bounds.items():
            tp, fp, fn = confusion(flagged, labelled, split_records[split])
            rows.append({"ruleset_version": version, "rule_id": rule_id, "failure_mode": mode, "split": split,
                         "split_from": start, "split_to": end, "alert_risk": alert_risk,
                         "records": len(split_records[split]), "true_positives": tp, "false_positives": fp,
                         "false_negatives": fn, "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn)})
    return rows
