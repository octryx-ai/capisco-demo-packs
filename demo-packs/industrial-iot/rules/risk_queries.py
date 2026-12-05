"""Validates rule definitions and turns each ramp rule into SQL that scores every record in asset_features."""
from __future__ import annotations

import hashlib
from decimal import ROUND_HALF_UP, Decimal

FEATURE_COLUMNS = (
    "air_temp_k", "process_temp_k", "temp_delta_k", "speed_rpm", "torque_nm", "power_w", "tool_wear_min",
    "wear_torque", "temp_delta_mean", "temp_delta_std", "torque_mean", "torque_std", "speed_mean", "speed_std",
    "power_mean", "power_std", "tool_wear_slope", "z_temp_delta", "z_torque", "z_speed", "z_power", "max_abs_z",
)
CONTEXT_FEATURES = ("temp_delta_k", "speed_rpm", "torque_nm", "power_w", "tool_wear_min", "wear_torque",
                    "tool_wear_slope", "max_abs_z")
MACHINE_TYPES = ("L", "M", "H")
FAILURE_MODES = ("TWF", "HDF", "PWF", "OSF", "RNF")
SEVERITIES = ("low", "medium", "high")
COMBINE = {"all": "LEAST", "any": "GREATEST"}
PRIORITIES = ("low", "medium", "high")
RISK_STEP = Decimal("0.001")


def is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_factor(rule_id: str, factor: dict) -> None:
    if factor.get("feature") not in FEATURE_COLUMNS:
        raise ValueError(f"rule {rule_id} uses unknown feature {factor.get('feature')!r}")
    if "limit_by_type" in factor:
        limits = factor["limit_by_type"]
        if set(limits) != set(MACHINE_TYPES) or not all(is_number(v) and v > 0 for v in limits.values()):
            raise ValueError(f"rule {rule_id}: limit_by_type needs positive numbers for L, M and H")
        if not is_number(factor.get("safe_ratio")) or not 0 < factor["safe_ratio"] < 1:
            raise ValueError(f"rule {rule_id}: limit_by_type needs safe_ratio between 0 and 1")
    elif not (is_number(factor.get("safe")) and is_number(factor.get("limit"))) or factor["safe"] == factor["limit"]:
        raise ValueError(f"rule {rule_id}: factor {factor} needs numeric safe and limit that differ")


def validate_ruleset(document: dict) -> None:
    """Raises ValueError with a readable message if the rule document is malformed."""
    for key in ("ruleset", "version", "alerting", "evaluation", "rules"):
        if key not in document:
            raise ValueError(f"rule document lacks '{key}'")
    alerting = document["alerting"]
    for key in ("alert_risk", "dedupe_hours", "propose_work_order_risk"):
        if not is_number(alerting.get(key)):
            raise ValueError(f"alerting.{key} must be a number")
    if not 0 < document["evaluation"].get("holdout_fraction", 0) < 1:
        raise ValueError("evaluation.holdout_fraction must be between 0 and 1")
    seen = set()
    for rule in document["rules"]:
        rule_id = rule.get("id", "?")
        if rule_id in seen:
            raise ValueError(f"duplicate rule id {rule_id}")
        seen.add(rule_id)
        for key in ("id", "version", "title", "severity", "kind", "combine", "factors"):
            if key not in rule:
                raise ValueError(f"rule {rule_id} lacks '{key}'")
        if rule["kind"] != "ramp" or rule["combine"] not in COMBINE or rule["severity"] not in SEVERITIES:
            raise ValueError(f"rule {rule_id}: kind must be ramp, combine all|any, severity low|medium|high")
        if rule.get("failure_mode") not in FAILURE_MODES + (None,):
            raise ValueError(f"rule {rule_id} has unknown failure_mode {rule.get('failure_mode')}")
        if not rule["factors"]:
            raise ValueError(f"rule {rule_id} needs at least one factor")
        for factor in rule["factors"]:
            validate_factor(rule_id, factor)
        order = rule.get("work_order")
        if order is not None and (not order.get("kind") or order.get("priority") not in PRIORITIES
                                  or not is_number(order.get("due_hours"))):
            raise ValueError(f"rule {rule_id}: work_order needs kind, priority and due_hours")


def factor_bounds(factor: dict, machine_type: str) -> tuple:
    """Returns (safe, limit) for one machine type."""
    if "limit_by_type" in factor:
        limit = float(factor["limit_by_type"][machine_type])
        return limit * float(factor["safe_ratio"]), limit
    return float(factor["safe"]), float(factor["limit"])


def bound_sql(factor: dict, which: int) -> str:
    """SQL for the safe (which=0) or limit (which=1) value; numbers are validated, so inlining is safe."""
    if "limit_by_type" not in factor:
        return repr(factor_bounds(factor, "L")[which])
    cases = " ".join(f"WHEN '{t}' THEN {factor_bounds(factor, t)[which]!r}" for t in MACHINE_TYPES)
    return f"(CASE f.machine_type {cases} END)"


def factor_sql(factor: dict) -> str:
    safe, limit = bound_sql(factor, 0), bound_sql(factor, 1)
    return f"LEAST(GREATEST((f.{factor['feature']} - {safe}) / ({limit} - {safe}), 0), 1)"


def score_sql(rule: dict) -> tuple:
    factors = [f"coalesce({factor_sql(f)}, 0)" for f in rule["factors"]]
    combined = factors[0] if len(factors) == 1 else f"{COMBINE[rule['combine']]}({', '.join(factors)})"
    features = list(dict.fromkeys([f["feature"] for f in rule["factors"]] + list(CONTEXT_FEATURES)))
    return f"""
        SELECT record_id, asset_id, event_time, machine_type, risk, factor_scores, {", ".join(features)},
               anomaly_flags,
               ARRAY(SELECT measurement_id FROM industrial.measurements m
                     WHERE m.record_id = scored.record_id ORDER BY measurement_id) AS measurement_ids
        FROM (SELECT f.*, {combined} AS risk, ARRAY[{", ".join(factors)}] AS factor_scores
              FROM industrial.asset_features f) scored
        WHERE risk >= 0.0005
        ORDER BY asset_id, event_time""", features


def plain(value):
    if isinstance(value, float):
        return round(value, 4)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def content_id(prefix: str, *parts) -> str:
    return f"{prefix}-" + hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


def score_rule(cursor, rule: dict, ruleset_version: str) -> list:
    """Returns one score per record with non-zero risk, with the values and factor scores as evidence."""
    sql, features = score_sql(rule)
    cursor.execute(sql)
    scores = []
    for row in cursor.fetchall():
        record_id, asset_id, event_time, machine_type, risk, factor_scores = row[:6]
        values = dict(zip(features, (plain(v) for v in row[6:6 + len(features)])))
        anomaly_flags, measurement_ids = row[-2], row[-1]
        factors = []
        for factor, score in zip(rule["factors"], factor_scores):
            safe, limit = factor_bounds(factor, machine_type)
            factors.append({"feature": factor["feature"], "value": values[factor["feature"]], "safe": safe,
                            "limit": limit, "score": round(score, 4)})
        evidence = {"record_id": record_id, "machine_type": machine_type, "combine": rule["combine"],
                    "factors": factors, "features": values, "anomaly_flags": list(anomaly_flags),
                    "measurement_ids": list(measurement_ids)}
        scores.append({
            "risk_score_id": content_id("RS", rule["id"], rule["version"], record_id),
            "rule_id": rule["id"], "rule_version": str(rule["version"]), "ruleset_version": ruleset_version,
            "failure_mode": rule.get("failure_mode"), "asset_id": asset_id, "record_id": record_id,
            "event_time": event_time,
            "risk": Decimal(str(risk)).quantize(RISK_STEP, rounding=ROUND_HALF_UP),
            "evidence": evidence, "alert_id": None})
    return scores
