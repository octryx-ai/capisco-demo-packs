"""Layouts of the Alert triage, Work orders and Rule quality pages."""
from __future__ import annotations

import json

import cockpit_sql_ops as ops_sql
import content_model as model
from layout_kit import (badge_column, chart, column_config, filterbar, footnote, grid, heading, page, page_link,
                        query, record, row, select_filter, widget)
from widget_kit import confusion, sized

SEVERITIES = [("high", "high"), ("medium", "medium"), ("low", "low")]
SITE_OPTIONS = "SELECT site_id AS value, name AS label FROM industrial.sites ORDER BY site_id"
DECISIONS = [("proposed", "proposed"), ("approved", "approved"), ("rejected", "rejected")]


def query_filter(name: str, label: str, options_query: str) -> dict:
    """A select whose options a page query loads when the page opens."""
    return {"name": name, "label": label, "type": "select", "optionsQuery": options_query, "valueField": "value",
            "labelField": "label"}


def optional(filter_name: str, column: str) -> str:
    """A filter condition that is ignored while the filter is empty."""
    return f"('${{filter.{filter_name}}}' = '' OR {column} = '${{filter.{filter_name}}}')"


def alerts(ds: dict, ids: dict) -> dict:
    alert_set = ds["Alerts"]
    where = " AND ".join([optional("site", "site_id"), optional("rule", "rule_id"),
                          optional("severity", "severity"), optional("alert", "alert_id"),
                          "('${filter.machine}' = '' OR asset_id ILIKE '%' || '${filter.machine}' || '%' "
                          "OR asset_name ILIKE '%' || '${filter.machine}' || '%')"])
    filtered = f"SELECT * FROM ({model.ALERTS_SQL}) a WHERE {where}"
    queries = [
        query("site_options", ds["Plant hierarchy"], SITE_OPTIONS, "Sites for the filter"),
        query("rule_options", alert_set, "SELECT DISTINCT rule_id AS value, rule_id AS label FROM industrial.alerts "
              "ORDER BY rule_id", "Rules for the filter"),
        query("alerts", alert_set, filtered + " ORDER BY max_risk DESC, first_seen DESC", "Filtered alerts",
              limit=2000),
        query("per_day", alert_set, f"SELECT date_trunc('day', first_seen) AS day, severity, count(*)::int AS alerts "
              f"FROM ({filtered}) f GROUP BY 1, 2 ORDER BY 1, 2", "Alerts per day and severity"),
        query("per_rule", alert_set, f"SELECT rule_id, count(*)::int AS alerts FROM ({filtered}) f "
              "GROUP BY rule_id ORDER BY alerts DESC", "Alerts per rule"),
        # ${alert_id} is the selected grid row: the query waits until a row is selected.
        query("alert_hits", ds["Risk scores"], "SELECT r.event_time, r.risk::float8 AS risk, f.temp_delta_k, "
              "f.speed_rpm, f.torque_nm, f.power_w, f.tool_wear_min, r.record_id FROM industrial.risk_scores r "
              "JOIN industrial.asset_features f ON f.record_id = r.record_id WHERE r.alert_id = ${alert_id} "
              "ORDER BY r.event_time", "Rule hits folded into the selected alert", limit=200),
    ]
    bar = filterbar("al-filters", [
        query_filter("site", "Site", "site_options"), query_filter("rule", "Rule", "rule_options"),
        select_filter("severity", "Severity", SEVERITIES),
        {"name": "machine", "label": "Machine", "type": "text"},
        {"name": "alert", "label": "Alert id", "type": "text", "urlParam": "alert"}])
    columns = {
        "alert_id": column_config("Alert", width=175, sticky=True),
        "asset_name": column_config("Machine", width=220),
        "rule_id": column_config("Rule", width=205), "severity": badge_column("Severity", ["high", "medium", "low"]),
        "max_risk": column_config("Peak risk", "number", 95, decimals=2),
        "first_seen": column_config("First seen", "timestamp", 150),
        "last_seen": column_config("Last seen", "timestamp", 150),
        "hit_count": column_config("Hits", "number", 65, decimals=0),
        "evidence_summary": column_config("Evidence of the peak score", width=360, wrapText=True),
        "status": badge_column("Status", ["open"], 85),
        "line_name": column_config("Line", audience="optional", hidden=True),
        "asset_id": {"title": "Machine id", "audience": "internal", "hidden": True},
        "evidence_json": {"title": "Evidence", "audience": "internal", "hidden": True, "exportable": False},
    }
    selected = {"visibleWhen": "{{selection && selection.alert_id}}"}
    containers = [
        row("al-head", [heading("al-title", "Alert triage", 0, 12, "h1", "BellRing"), bar]),
        row("al-work", [
            grid("al-grid", "Alerts", "alerts", 0, 8, columns, page_size=15, max_height=640,
                 linkColumns={"asset_name": page_link(ids["Machine 360"], "asset_id", "asset_id")}),
            record("al-facts", "Selected alert", "", 8, 4, [
                {"field": "rule_title", "label": "Rule"}, {"field": "asset_name", "label": "Machine"},
                {"field": "evidence_summary", "label": "Evidence"},
                {"field": "hit_count", "label": "Hits", "type": "number"},
                {"field": "max_risk", "label": "Peak risk", "type": "number", "decimals": 2}],
                variant="rows", emptyText="Select an alert in the table"),
            grid("al-hits", "Alert hits", "alert_hits", 8, 4, {
                "event_time": column_config("Time", "timestamp", 140),
                "risk": column_config("Risk", "number", 70, decimals=2),
                "temp_delta_k": column_config("dT K", "number", 70, decimals=1),
                "speed_rpm": column_config("rpm", "number", 70, decimals=0),
                "torque_nm": column_config("Nm", "number", 65, decimals=1),
                "power_w": column_config("W", "number", 75, decimals=0),
                "tool_wear_min": column_config("Wear", "number", 65, decimals=0),
                "record_id": column_config("Record", width=120)}, page_size=8, max_height=360, **selected),
            widget("al-evidence", "jsonviewer", 8, 4, "Evidence", source="selection", field="evidence_json",
                   initialDepth="2", rootLabel="evidence", emptyText="Select an alert in the table"),
        ]),
        row("al-charts", [
            chart("al-per-day", "Alerts per day", "per_day", 0, 8, "day", "", "bar", seriesField="severity",
                  valueField="alerts", stacked="true", xValueType="timestamp", xFormat="date", height="220",
                  colors="#c2410c,#9db0c4,#ad630e"),
            chart("al-per-rule", "Alerts per rule", "per_rule", 8, 4, "rule_id", "alerts", "bar",
                  orientation="horizontal", height="220", valueLabels="all"),
        ]),
    ]
    return page("Alert triage", containers, queries)


def request_approval_action() -> dict:
    """Grid button that starts the approval workflow for the selected proposed work order."""
    return {"id": "request-approval", "label": "Request approval", "icon": "ClipboardCheck",
            "actionType": "workflow", "workflow": model.WORKFLOW_NAME,
            "workflowFields": "work_order_id,asset_id,kind,priority,alert_id,status",
            "requiresSelection": True, "multiSelectAllowed": False, "confirmationRequired": True,
            "confirmationMessage": "Start the approval for the selected work order? It appears under Open "
                                   "approvals on this page, where it can be approved or rejected."}


def work_orders(ds: dict, ids: dict) -> dict:
    orders = ds["Work orders"]
    where = " AND ".join(["origin = 'rule'", optional("status", "status"), optional("kind", "kind"),
                          optional("site", "site_id")])
    queries = [
        query("site_options", ds["Plant hierarchy"], SITE_OPTIONS, "Sites for the filter"),
        query("kind_options", orders, "SELECT DISTINCT kind AS value, replace(kind, '_', ' ') AS label "
              "FROM industrial.work_orders WHERE origin = 'rule' ORDER BY kind", "Kinds for the filter"),
        query("decisions", orders, "SELECT count(*) FILTER (WHERE status = 'proposed')::int AS proposed, "
              "count(*) FILTER (WHERE status = 'approved')::int AS approved, "
              "count(*) FILTER (WHERE status = 'rejected')::int AS rejected "
              "FROM industrial.work_orders WHERE origin = 'rule'", "Rule-proposed orders per decision"),
        query("orders", orders, f"SELECT * FROM ({model.WORK_ORDERS_SQL}) w WHERE {where} "
              "ORDER BY CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, created_at",
              "Rule-proposed work orders", limit=2000),
    ]
    action = request_approval_action()
    columns = {
        "work_order_id": column_config("Work order", width=190, sticky=True),
        "status": badge_column("Status", ["proposed", "approved", "rejected"]),
        "priority": column_config("Priority", width=90), "kind": column_config("Kind", width=120),
        "asset_name": column_config("Machine", width=220), "rule_id": column_config("Proposed by rule", width=205),
        "alert_id": column_config("Alert", width=175), "created_at": column_config("Proposed", "timestamp", 150),
        "due_at": column_config("Due", "timestamp", 150), "approved_by": column_config("Approved by", width=120),
        "description": column_config("Description", audience="optional", hidden=True, wrapText=True),
        "asset_id": {"title": "Machine id", "audience": "internal", "hidden": True},
    }
    containers = [
        row("wo-head", [heading("wo-title", "Work orders", 0, 12, "h1", "ClipboardCheck"),
                        filterbar("wo-filters", [
                            select_filter("status", "Decision", DECISIONS, default="proposed"),
                            query_filter("kind", "Kind", "kind_options"),
                            query_filter("site", "Site", "site_options")])]),
        row("wo-decisions", [record("wo-counts", "", "decisions", 0, 12, [
            {"field": field, "label": label, "type": "number"}
            for field, label in (("proposed", "To decide"), ("approved", "Approved"), ("rejected", "Rejected"))
        ], variant="strip", density="compact")]),
        row("wo-work", [
            grid("wo-grid", "Proposed maintenance", "orders", 0, 8, columns, page_size=15, max_height=640,
                 showActionBar="true", actionButtons=[action],
                 linkColumns={"asset_name": page_link(ids["Machine 360"], "asset_id", "asset_id"),
                              "alert_id": page_link(ids["Alert triage"], "alert", "alert_id")}),
            widget("wo-approvals", "approvalpanel", 8, 4, "Open approvals", refreshSeconds=15, maxItems=10),
            record("wo-selected", "Selected work order", "", 8, 4, [
                {"field": "work_order_id", "label": "Work order"}, {"field": "status", "label": "Status"},
                {"field": "asset_name", "label": "Machine"}, {"field": "description", "label": "Why"}],
                variant="rows", emptyText="Select a work order in the table"),
        ]),
    ]
    return page("Work orders", containers, queries)


def rule_quality(ds: dict, ids: dict) -> dict:
    metrics = ds["Rule metrics"]
    queries = [
        query("metrics", metrics, "SELECT replace(rule_id, 'IOT-', '') AS rule, rule_id, failure_mode, split, "
              "records, true_positives, false_positives, false_negatives, precision::float8 AS precision, "
              "recall::float8 AS recall, split_from, split_to FROM industrial.rule_metrics "
              "WHERE split = '${filter.split}' ORDER BY rule_id = 'ANY-FAILURE-RULE', rule_id",
              "Precision and recall of the chosen split"),
        query("caught", metrics, "SELECT f.failure_type, count(*)::int AS failures, count(*) FILTER (WHERE EXISTS ("
              "SELECT 1 FROM industrial.risk_scores r WHERE r.record_id = f.record_id AND r.failure_mode IS NOT NULL "
              "AND r.risk >= 0.7))::int AS caught FROM industrial.failures f GROUP BY f.failure_type "
              "ORDER BY f.failure_type", "Labelled failures caught by any failure rule (all records)"),
        query("thresholds", ds["Rule confusion"], ops_sql.THRESHOLDS, "Precision and recall per risk threshold"),
        query("split_scores", ds["Risk scores"], ops_sql.SPLIT_SCORES, "Risk and label of each record of the split",
              limit=12000),
    ]
    # One info line: without it a recall near 1 would read as evidence on real machines.
    explanation = "AI4I labels are synthetic and follow the same limits as the rules · flagged = risk at least 0.7"
    by_threshold = dict(seriesField="threshold_label", stacked="false", yMin="0", yMax="1", yFormat="percent:0",
                        height="280", xLabelAngle="-20", colors="#c9b08a,#ad630e,#5c3407")
    containers = [
        row("rq-head", [heading("rq-title", "Rule quality", 0, 12, "h1", "Target"),
                        filterbar("rq-filters", [select_filter("split", "Split", [
                            ("holdout", "holdout (last 30%)"), ("calibration", "calibration (first 70%)"),
                            ("all", "all records")], default="holdout") | {"allowAll": False}])]),
        row("rq-scores", [
            sized(widget("rq-roc", "roc", 0, 4, "ROC of the failure rules", queryName="split_scores",
                         labelField="failed", scoreField="risk", positiveValue="1", seriesLabel="Highest failure risk",
                         maxPoints="200", dataLimit="12000", showSummary="false"), 360),
            confusion("rq-matrix", "Confusion matrix", "split_scores", 4, "failed", "risk", "0.7", 360) | {"column": 4},
            chart("rq-caught", "Failures caught", "caught", 8, 4,
                  "failure_type", "failures,caught", "bar", height="290", valueLabels="all",
                  colors="#9aa3ad,#ad630e", seriesLabels=json.dumps({"failures": "Failures", "caught": "Caught"})),
        ]),
        row("rq-charts", [
            chart("rq-pr", "Precision and recall", "metrics", 0, 4, "rule", "precision,recall", "bar",
                  yMin="0", yMax="1", yFormat="percent:0", valueLabels="all", height="280", xLabelAngle="-20",
                  colors="#ad630e,#526984", seriesLabels=json.dumps({"precision": "Precision", "recall": "Recall"})),
            chart("rq-precision", "Precision by threshold", "thresholds", 4, 4, "rule", "", "bar",
                  valueField="precision", **by_threshold),
            chart("rq-recall", "Recall by threshold", "thresholds", 8, 4, "rule", "", "bar",
                  valueField="recall", **by_threshold),
        ]),
        row("rq-table", [grid("rq-grid", "Confusion counts", "metrics", 0, 12, {
            "rule_id": column_config("Rule", width=230), "failure_mode": column_config("Failure mode", width=110),
            "records": column_config("Records", "number", 95, decimals=0),
            "true_positives": column_config("True positives", "number", 120, decimals=0),
            "false_positives": column_config("False positives", "number", 125, decimals=0),
            "false_negatives": column_config("False negatives", "number", 125, decimals=0),
            "precision": column_config("Precision", "number", 100, decimals=3),
            "recall": column_config("Recall", "number", 90, decimals=3),
            "split_from": column_config("From", "timestamp", 150), "split_to": column_config("To", "timestamp", 150),
            "rule": {"title": "Short", "audience": "internal", "hidden": True},
            "split": {"title": "Split", "audience": "internal", "hidden": True}}, page_size=10, pagination="false",
            enableFilter="false"),
            footnote("rq-explain", explanation)]),
    ]
    return page("Rule quality", containers, queries)


def build(ds: dict, ids: dict) -> dict:
    return {"Alert triage": alerts(ds, ids), "Work orders": work_orders(ds, ids), "Rule quality": rule_quality(ds, ids)}

