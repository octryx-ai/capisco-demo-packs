"""Failures, Rule quality, Maintenance and Segments tabs of the Plant cockpit; their queries load when a tab opens."""
from __future__ import annotations

import json

import cockpit_sql_ops as ops_sql
import cockpit_sql_tabs as tabs_sql
from layout_kit import chart, column_config, footnote, grid, page_link, query, scale_column
from widget_kit import MODE_COLORS, bignumber, confusion, funnel, heatmap, histogram, kpi, lazy, place, scatter

RED, AMBER, GREEN = "#e8a29b", "#f3d38c", "#9fd4b5"
# The one info line of the Rule quality tab: without it the high recall would read as real-world evidence.
SYNTHETIC_NOTE = "AI4I labels are synthetic and follow the same limits as the rules · holdout split, whole fleet"


def failures_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("mode_days", ds["Failures"], tabs_sql.MODE_DAYS, "Failures per day and mode, last 12 days"),
        query("funnel", ds["Work orders"], tabs_sql.FUNNEL, "From rule hits to work carried out"),
        query("mode_table", ds["Failures"], tabs_sql.MODE_TABLE, "Failures, stops and downtime per mode"),
        query("mode_type_grid", ds["Failures"], tabs_sql.MODE_TYPE_GRID, "Failures per 1,000 records by type"),
        query("torque_speed", ds["Machine measurements"], tabs_sql.TORQUE_SPEED, "Torque and speed sample",
              limit=3000),
        query("wear_at_failure", ds["Failures"], tabs_sql.WEAR_AT_FAILURE, "Tool wear on each failed record",
              limit=3000))]
    tiles = [bignumber(f"pf-{code.lower()}", f"{code} {name.lower()}", "mode_days", 2, f"{code.lower()}_7d",
                       f"{code.lower()}_prev_7d", f"{code.lower()}_day", "day", "integer",
                       compare_label="vs prior 7 d", invert=True)
             for code, name in tabs_sql.MODE_NAMES]
    # Sixth tile: all failures (the cockpit tile, page-load query), so the five mode tiles fill the row.
    tiles.append(bignumber("pf-all", "All failures", "kpi_days", 2, "failures_7d", "failures_prev_7d", "failures_day",
                           "day", "integer", compare_label="vs prior 7 d", invert=True))
    stages = funnel("pf-funnel", "Hits to work done", "funnel", 4, 300)
    modes = grid("pf-modes", "Failure modes", "mode_table", 0, 8, {
        "mode": column_config("Mode", width=190), "failures": column_config("Failures", "number", 85, decimals=0),
        "share_pct": column_config("Share %", "number", 85, decimals=1),
        "machines": column_config("Machines", "number", 90, decimals=0),
        "stops": column_config("Stops", "number", 75, decimals=0),
        "downtime_hours": scale_column("Downtime h", [(0, GREEN), (100, AMBER), (200, RED)], 110),
        "minutes_per_stop": column_config("Min / stop", "number", 90, decimals=0),
        "median_tool_wear": column_config("Wear min", "number", 90, decimals=0)},
        page_size=10, max_height=330, pagination="false", enableFilter="false")
    matrix = heatmap("pf-matrix", "Failure rate by type",
                     "mode_type_grid", 5, "mode", "machine_type", "failures_per_1000_records", 340,
                     x_sort="mode_order", y_sort="type_order")
    cloud = scatter("pf-scatter", "Torque vs speed",
                    "torque_speed", 7, "speed_rpm", "torque_nm", "outcome", 340, colors=MODE_COLORS)
    wear = histogram("pf-wear", "Tool wear at failure", "wear_at_failure", 12, "tool_wear_min", group="mode",
                     bin_width="10", height=280, colors=MODE_COLORS)
    rows = [tiles, [stages, modes], [matrix, cloud], [wear]]
    return place(rows, "failures"), queries


def rules_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("thresholds", ds["Rule confusion"], ops_sql.THRESHOLDS, "Holdout precision and recall per threshold"),
        query("confusion_all", ds["Rule confusion"], ops_sql.CONFUSION_ALL, "Confusion counts of every split"),
        query("holdout_scores", ds["Risk scores"], ops_sql.HOLDOUT_SCORES, "Risk and label of each holdout record",
              limit=5000))]
    by_threshold = dict(xField="rule", seriesField="threshold_label", stacked="false", yMin="0", yMax="1",
                        yFormat="percent:0", height="300", xLabelAngle="-20", colors="#9db8d9,#3b6fb6,#1f3f73")
    precision = chart("pr-precision", "Precision by rule", "thresholds", 0, 6, "rule", "",
                      "bar", valueField="precision", **{k: v for k, v in by_threshold.items() if k != "xField"})
    recall = chart("pr-recall", "Recall by rule", "thresholds", 0, 6, "rule", "", "bar",
                   valueField="recall", **{k: v for k, v in by_threshold.items() if k != "xField"})
    matrix = confusion("pr-matrix", "Confusion matrix", "holdout_scores", 5,
                       "failed", "risk", "0.7", 380)
    counts = grid("pr-counts", "Holdout counts", "thresholds", 0, 7, {
        "rule": column_config("Rule", width=120), "threshold": column_config("Risk from", "number", 90, decimals=1),
        "true_positives": column_config("TP", "number", 65, decimals=0),
        "false_positives": column_config("FP", "number", 65, decimals=0),
        "false_negatives": column_config("FN", "number", 65, decimals=0),
        "true_negatives": column_config("TN", "number", 75, decimals=0),
        "precision": column_config("Precision", "number", 95, decimals=3),
        "recall": column_config("Recall", "number", 85, decimals=3),
        "rule_id": {"title": "Rule id", "audience": "optional", "hidden": True},
        "threshold_label": {"title": "Threshold", "audience": "internal", "hidden": True},
        "failure_mode": {"title": "Mode", "audience": "optional", "hidden": True}},
        page_size=15, max_height=380, pagination="false", rowHeight="30", headerHeight="34", enableFilter="false")
    pct = [(0, RED), (50, AMBER), (90, GREEN)]
    every = grid("pr-all", "All splits", "confusion_all", 0,
                 12, {"split": column_config("Split", width=110), "rule_id": column_config("Rule", width=230),
                      "failure_mode": column_config("Mode", width=80),
                      "threshold": column_config("Risk from", "number", 95, decimals=1),
                      "true_positives": column_config("True pos.", "number", 95, decimals=0),
                      "false_positives": column_config("False pos.", "number", 100, decimals=0),
                      "false_negatives": column_config("False neg.", "number", 100, decimals=0),
                      "true_negatives": column_config("True neg.", "number", 100, decimals=0),
                      "precision_pct": scale_column("Precision %", pct, 115),
                      "recall_pct": scale_column("Recall %", pct, 105)}, page_size=15, max_height=520,
                 enableFilter="false")
    rows = [[precision, recall], [matrix, counts], [every], [footnote("pr-note", SYNTHETIC_NOTE)]]
    return place(rows, "rules"), queries


def maintenance_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("maintenance_kpis", ds["Work orders"], ops_sql.MAINTENANCE_KPIS, "Backlog and decision figures"),
        query("backlog", ds["Work orders"], ops_sql.BACKLOG, "Open work orders by age and status"),
        query("orders_daily", ds["Work orders"], ops_sql.ORDERS_DAILY, "Work orders per creation day and status"),
        query("approvers", ds["Maintenance events"], ops_sql.APPROVERS, "Decisions per person"),
        query("maintenance_events", ds["Maintenance events"], ops_sql.MAINTENANCE_EVENTS, "Maintenance carried out",
              limit=2000))]
    tiles = [kpi("pm-open", "Open orders", "maintenance_kpis", 2, "open_orders", icon="ClipboardList"),
             kpi("pm-decide", "To decide", "maintenance_kpis", 2, "to_decide", icon="Hourglass"),
             kpi("pm-age", "Avg open age", "maintenance_kpis", 2, "avg_open_age_hours", unit="h", decimals="1",
                 icon="Clock"),
             kpi("pm-lead", "Decision time", "maintenance_kpis", 2, "median_decision_hours", unit="h",
                 decimals="1", icon="Timer"),
             kpi("pm-rate", "Approval rate", "maintenance_kpis", 2, "approval_rate_pct", unit="%", decimals="1",
                 icon="CircleCheck"),
             kpi("pm-hours", "Downtime", "maintenance_kpis", 2, "maintenance_hours", unit="h",
                 decimals="0", icon="Wrench")]
    backlog = heatmap("pm-backlog", "Backlog by age", "backlog", 5, "age_bucket", "status",
                      "work_orders", 300, x_sort="bucket_order", y_sort="status_order")
    daily = chart("pm-daily", "Orders per day", "orders_daily", 0, 7, "day",
                  ",".join(s for s, _, _ in ops_sql.ORDER_STATUSES), "bar", stacked="true", xFormat="date",
                  height="270", colors=",".join(c for _, _, c in ops_sql.ORDER_STATUSES),
                  seriesLabels=json.dumps({s: label for s, label, _ in ops_sql.ORDER_STATUSES}))
    people = chart("pm-people", "Decisions by person", "approvers", 0, 5, "person",
                   "approved,rejected", "bar", orientation="horizontal", stacked="true", height="430",
                   colors="#3f8f6b,#c0392b", seriesLabels=json.dumps({"approved": "Approved", "rejected": "Rejected"}))
    events = grid("pm-events", "Maintenance events", "maintenance_events", 0, 7, {
        "started_at": column_config("Started", "timestamp", 150), "asset_id": column_config("Machine", width=95),
        "line_label": column_config("Line", width=100), "action": column_config("Action", width=165),
        "downtime_minutes": column_config("Down min", "number", 90, decimals=0),
        "technician": column_config("Technician", width=150), "origin": column_config("Origin", width=90),
        "work_order_id": column_config("Work order", width=120),
        "crew": {"title": "Crew", "audience": "optional", "hidden": True},
        "asset_name": {"title": "Machine name", "audience": "optional", "hidden": True},
        "failure_record_id": {"title": "Failure record", "audience": "optional", "hidden": True}},
        page_size=10, max_height=480, enableFilter="false",
        linkColumns={"asset_id": page_link(ids["Machine 360"], "asset_id", "asset_id")})
    rows = [tiles, [backlog, daily], [people, events]]
    return place(rows, "maintenance"), queries


def segment_grid(widget_id: str, title: str, query_name: str) -> dict:
    return grid(widget_id, title, query_name, 0, 12, {
        "segment": column_config("Segment", width=200, sticky=True),
        "machines": column_config("Machines", "number", 90, decimals=0),
        "oee_pct": scale_column("OEE %", [(76, RED), (79.5, AMBER), (82, GREEN)], 95),
        "availability_pct": scale_column("Availability %", [(90, RED), (92.5, AMBER), (94, GREEN)], 120),
        "mtbf_hours": scale_column("MTBF h", [(40, RED), (55, AMBER), (70, GREEN)], 95),
        "mttr_minutes": column_config("MTTR min", "number", 95, decimals=0),
        "failures": column_config("Failures", "number", 90, decimals=0),
        "failures_per_1000_records": scale_column("Failures / 1,000 rec.", [(25, GREEN), (35, AMBER), (45, RED)], 160),
        "alerts": column_config("Alerts", "number", 80, decimals=0),
        "downtime_hours": column_config("Downtime h", "number", 105, decimals=0),
        "produced_units": column_config("Produced units", "number", 130, decimals=0)},
        page_size=10, max_height=420, pagination="false", rowHeight="34", headerHeight="36", enableFilter="false")


def segments_tab(ds: dict, ids: dict) -> tuple:
    days = ds["Machine day facts"]
    queries = [lazy(query(name, days, sql_text, f"Segment table by {label}")) for name, sql_text, label in (
        ("segment_site", ops_sql.SEGMENT_SITE, "site"), ("segment_line", ops_sql.SEGMENT_LINE, "line"),
        ("segment_type", ops_sql.SEGMENT_TYPE, "machine type"),
        ("segment_product", ops_sql.SEGMENT_PRODUCT, "product type"))]
    rows = [[segment_grid("ps-site", "By site", "segment_site")],
            [segment_grid("ps-line", "By line", "segment_line")],
            [segment_grid("ps-type", "By machine type", "segment_type")],
            [segment_grid("ps-product", "By product type", "segment_product")]]
    return place(rows, "segments"), queries


BUILDERS = (failures_tab, rules_tab, maintenance_tab, segments_tab)
