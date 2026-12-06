"""Maintenance plan: a planning board with the open work on a gantt, backlog and decisions below it."""
from __future__ import annotations

import json

import cockpit_sql as sql
import cockpit_sql_ops as ops_sql
from layout_kit import (chart, column_config, filterbar, grid, heading, page, page_link, query, record, row,
                        select_filter, widget)
from widget_kit import heatmap, place, sized

PERIODS = [("7", "Last 7 days"), ("14", "Last 14 days"), ("28", "All 28 days")]


def maintenance_plan(ds: dict, ids: dict) -> dict:
    hierarchy = ds["Plant hierarchy"]
    queries = [
        query("site_options", hierarchy, sql.SITE_OPTIONS, "Sites for the filter"),
        query("line_options", hierarchy, sql.LINE_OPTIONS, "Lines of the chosen site for the filter"),
        query("maintenance_kpis", ds["Work orders"], ops_sql.MAINTENANCE_KPIS, "Backlog and decision figures"),
        query("maintenance_plan", ds["Work orders"], ops_sql.MAINTENANCE_PLAN,
              "Approved, planned and running work by site", limit=80),
        query("backlog", ds["Work orders"], ops_sql.BACKLOG, "Open work orders by age and status"),
        query("orders_daily", ds["Work orders"], ops_sql.ORDERS_DAILY, "Work orders per creation day and status"),
        query("approvers", ds["Maintenance events"], ops_sql.APPROVERS, "Decisions per person"),
        query("maintenance_events", ds["Maintenance events"], ops_sql.MAINTENANCE_EVENTS, "Maintenance carried out",
              limit=2000)]
    schedule = sized(widget("pm-plan", "gantt", 0, 12, "Open work by site", queryName="maintenance_plan",
                            labelField="task", startField="created_at", endField="due_at", laneField="site",
                            colorField="status", showToday="false", showSummary="false",
                            maxRows="80", exportMenu="false", emptyText="No open work in this scope"), 900)
    backlog_facts = record("pm-facts", "Backlog and decisions", "maintenance_kpis", 0, 3, [
        {"field": field, "label": label, "type": "number", "decimals": decimals}
        for field, label, decimals in (
            ("open_orders", "Open orders", 0), ("to_decide", "To decide", 0),
            ("avg_open_age_hours", "Avg open age · h", 1), ("median_decision_hours", "Decision time · h", 1),
            ("approval_rate_pct", "Approval rate · %", 1), ("maintenance_hours", "Downtime · h", 0)
        )
    ], variant="rows", density="compact")
    backlog = heatmap("pm-backlog", "Backlog by age", "backlog", 4, "age_bucket", "status",
                      "work_orders", 300, x_sort="bucket_order", y_sort="status_order")
    daily = chart("pm-daily", "Orders per day", "orders_daily", 0, 5, "day",
                  ",".join(s for s, _, _ in ops_sql.ORDER_STATUSES), "bar", stacked="true", xFormat="date",
                  height="270", colors=",".join(c for _, _, c in ops_sql.ORDER_STATUSES),
                  seriesLabels=json.dumps({s: label for s, label, _ in ops_sql.ORDER_STATUSES}))
    people = chart("pm-people", "Decisions by person", "approvers", 0, 4, "person",
                   "approved,rejected", "bar", orientation="horizontal", stacked="true", height="430",
                   colors="#3f8f6b,#c0392b", seriesLabels=json.dumps({"approved": "Approved", "rejected": "Rejected"}))
    events = grid("pm-events", "Maintenance carried out", "maintenance_events", 0, 8, {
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
    bar = filterbar("pm-filters", [
        {"name": "site", "label": "Site", "type": "select", "optionsQuery": "site_options", "valueField": "value",
         "labelField": "label"},
        {"name": "line", "label": "Line", "type": "select", "optionsQuery": "line_options", "valueField": "value",
         "labelField": "label"},
        select_filter("type", "Machine type", [("L", "L (low)"), ("M", "M (medium)"), ("H", "H (high)")]),
        select_filter("period", "Period", PERIODS, default="28") | {"allowAll": False}], 4, 8)
    head = row("pm-head", [heading("pm-title", "Maintenance plan", 0, 4, "h1", "CalendarRange"), bar])
    board = row("pm-board", place([[schedule], [backlog_facts, backlog, daily], [people, events]]), columnFlow="rows",
                stackGap=14)
    return page("Maintenance plan", [head, board], queries)
