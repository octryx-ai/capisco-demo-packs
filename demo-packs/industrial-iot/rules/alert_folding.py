"""Folds rule hits into alerts per machine and rule, and proposes work orders for high-risk alerts."""
from __future__ import annotations

from datetime import timedelta

from risk_queries import content_id

EVIDENCE_LIST_LIMIT = 25


def hits(scores: list, alert_risk: float) -> list:
    return sorted((s for s in scores if s["risk"] >= alert_risk),
                  key=lambda s: (s["rule_id"], s["asset_id"], s["event_time"], s["record_id"]))


def new_alert(score: dict) -> dict:
    return {"rule_id": score["rule_id"], "rule_version": score["rule_version"],
            "failure_mode": score["failure_mode"], "asset_id": score["asset_id"],
            "first_seen": score["event_time"], "last_seen": score["event_time"], "scores": [score]}


def fold_into_alerts(scores: list, rules_by_id: dict, ruleset: dict) -> list:
    """Groups hits of one rule on one machine while each hit is within dedupe_hours of the previous one."""
    alerting = ruleset["alerting"]
    gap = timedelta(hours=alerting["dedupe_hours"])
    alerts = []
    current = None
    for score in hits(scores, alerting["alert_risk"]):
        same_group = (current and current["rule_id"] == score["rule_id"]
                      and current["asset_id"] == score["asset_id"]
                      and score["event_time"] - current["last_seen"] <= gap)
        if same_group:
            current["scores"].append(score)
            current["last_seen"] = score["event_time"]
        else:
            current = new_alert(score)
            alerts.append(current)
    for alert in alerts:
        finish_alert(alert, rules_by_id[alert["rule_id"]], ruleset)
    return alerts


def finish_alert(alert: dict, rule: dict, ruleset: dict) -> None:
    """Sets id, severity, peak risk and evidence, and links the alert's scores to it."""
    alert["alert_id"] = content_id("AL", alert["rule_id"], alert["rule_version"], alert["asset_id"],
                                   alert["first_seen"].isoformat())
    peak = max(alert["scores"], key=lambda s: (s["risk"], -s["event_time"].timestamp()))
    alert["severity"] = rule["severity"]
    alert["max_risk"] = peak["risk"]
    alert["peak"] = peak
    alert["evidence"] = {
        "rule": {"id": rule["id"], "version": str(rule["version"]), "title": rule["title"],
                 "failure_mode": rule.get("failure_mode"), "ruleset": f"{ruleset['ruleset']}@{ruleset['version']}"},
        "alert_risk": ruleset["alerting"]["alert_risk"],
        "hit_count": len(alert["scores"]),
        "peak": {"risk_score_id": peak["risk_score_id"], "record_id": peak["record_id"],
                 "event_time": peak["event_time"].isoformat(), "risk": float(peak["risk"]),
                 "factors": peak["evidence"]["factors"], "measurement_ids": peak["evidence"]["measurement_ids"]},
        "risk_score_ids": [s["risk_score_id"] for s in alert["scores"][:EVIDENCE_LIST_LIMIT]],
        "record_ids": [s["record_id"] for s in alert["scores"][:EVIDENCE_LIST_LIMIT]],
    }
    for score in alert["scores"]:
        score["alert_id"] = alert["alert_id"]


def propose_work_orders(alerts: list, rules_by_id: dict, ruleset: dict) -> list:
    """One proposed work order per alert whose peak reaches propose_work_order_risk and whose rule has a template."""
    threshold = ruleset["alerting"]["propose_work_order_risk"]
    proposals = []
    for alert in alerts:
        rule = rules_by_id[alert["rule_id"]]
        template = rule.get("work_order")
        if not template or alert["max_risk"] < threshold:
            continue
        trigger = next(s for s in alert["scores"] if s["risk"] >= threshold)
        created = trigger["event_time"]
        description = (f"{rule['title']}: risk {alert['max_risk']} on {alert['asset_id']} at "
                       f"{alert['peak']['event_time'].isoformat()} (rule {rule['id']} {rule['version']}). "
                       f"Proposed automatically; a person must approve it before it is scheduled.")
        proposals.append({
            "work_order_id": content_id("WO-P", alert["alert_id"]), "asset_id": alert["asset_id"],
            "kind": template["kind"], "status": "proposed", "priority": template["priority"], "origin": "rule",
            "alert_id": alert["alert_id"], "needs_approval": True, "created_at": created,
            "due_at": created + timedelta(hours=template["due_hours"]), "description": description})
    return proposals
