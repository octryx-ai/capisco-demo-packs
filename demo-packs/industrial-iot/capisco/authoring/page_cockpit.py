"""Plant cockpit page: header (filters, period summary), Cockpit and Health tabs; the rest in page_cockpit_tabs."""
from __future__ import annotations

import json

import cockpit_sql as sql
import cockpit_sql_tabs as tabs_sql
import page_cockpit_tabs
from layout_kit import (badge_column, chart, column_config, filterbar, footnote, grid, heading, page, page_link, query,
                        record, row, scale_column, select_filter)
from page_cockpit_tabs import AMBER, GREEN, RED
from widget_kit import (STATE_COLORS, bignumber, gauge, heatmap, histogram, kpi, lazy, place, sankey, sized,
                        state_timeline, tabbed, treemap)

TABS = [("cockpit", "Cockpit"), ("health", "Health"), ("failures", "Failures"), ("rules", "Rule quality"),
        ("maintenance", "Maintenance"), ("segments", "Segments")]
PERIODS = [("7", "Last 7 days"), ("14", "Last 14 days"), ("28", "All 28 days")]
# The one line of attribution on the page (footer of the cockpit).
FOOTER = "Fictional plant · process data: AI4I 2020 (public, synthetic) · now = last record, 28 Jan 2026"


def header(ds: dict) -> tuple:
    queries = [
        query("site_options", ds["Plant hierarchy"], sql.SITE_OPTIONS, "Sites for the filter"),
        query("line_options", ds["Plant hierarchy"], sql.LINE_OPTIONS, "Lines of the chosen site for the filter"),
        query("period_summary", ds["Machine day facts"], sql.PERIOD_SUMMARY, "Totals of the filtered period"),
    ]
    bar = filterbar("pc-filters", [
        {"name": "site", "label": "Site", "type": "select", "optionsQuery": "site_options", "valueField": "value",
         "labelField": "label"},
        {"name": "line", "label": "Line", "type": "select", "optionsQuery": "line_options", "valueField": "value",
         "labelField": "label"},
        select_filter("type", "Machine type", [("L", "L (low)"), ("M", "M (medium)"), ("H", "H (high)")]),
        select_filter("period", "Period", PERIODS, default="28") | {"allowAll": False}])
    summary = record("pc-period", "", "period_summary", 0, 12, [
        {"field": "period_from", "label": "From", "type": "date"}, {"field": "period_to", "label": "To", "type": "date"},
        {"field": "machines", "label": "Machines", "type": "number"},
        {"field": "records", "label": "Process records", "type": "number"},
        {"field": "oee_pct", "label": "OEE %", "type": "number", "decimals": 1, "emphasis": True},
        {"field": "availability_pct", "label": "Availability %", "type": "number", "decimals": 1},
        {"field": "failures", "label": "Failures", "type": "number"},
        {"field": "breakdowns", "label": "Breakdowns", "type": "number"},
        {"field": "alerts", "label": "Alerts", "type": "number"},
        {"field": "downtime_hours", "label": "Downtime h", "type": "number", "decimals": 1}],
        variant="strip", density="compact")
    bar["columnSpan"] = 9
    title = heading("pc-title", "Plant cockpit", 0, 3, "h1", "Factory")
    container = row("pc-head", place([[title, bar], [summary]]), columnFlow="rows", stackGap=10)
    return container, queries


def cockpit_tab(ds: dict, ids: dict) -> tuple:
    days = ds["Machine day facts"]
    queries = [
        query("kpi_days", days, sql.KPI_DAYS, "Week figures and daily history of the KPI tiles"),
        query("daily_trend", days, sql.DAILY_TREND, "Measurements, failures and alerts per day"),
        query("week_table", days, sql.WEEK_TABLE, "This week against the previous week"),
        query("failure_flow", ds["Failures"], tabs_sql.FAILURE_FLOW, "Failures from site to failure mode"),
        query("alert_hours", ds["Alerts"], tabs_sql.ALERT_HOURS, "Alerts by weekday and hour of the first hit"),
        query("risk_tree", ds["Machine summary"], tabs_sql.RISK_TREE, "Rule hits per machine, by site", limit=100),
    ]
    week = "vs prior 7 d"
    tiles = [
        bignumber("pc-k-avail", "Availability", "kpi_days", 2, "availability_7d", "availability_prev_7d",
                  "availability_day", "day", "percent", compare_label=week),
        bignumber("pc-k-oee", "OEE", "kpi_days", 2, "oee_7d", "oee_prev_7d", "oee_day", "day", "percent",
                  compare_label=week),
        bignumber("pc-k-alerts", "Open alerts", "kpi_days", 2, "open_alerts_now", "open_alerts_week_ago",
                  "open_alerts_day", "day", "integer", compare_label="vs 7 d ago", invert=True),
        bignumber("pc-k-decide", "Orders to decide", "kpi_days", 2, "to_decide_now", "to_decide_week_ago",
                  "to_decide_day", "day", "integer", compare_label="vs 7 d ago", invert=True),
        bignumber("pc-k-failures", "Failures", "kpi_days", 2, "failures_7d", "failures_prev_7d", "failures_day",
                  "day", "integer", compare_label=week, invert=True),
        bignumber("pc-k-mtbf", "MTBF", "kpi_days", 2, "mtbf_7d", "mtbf_prev_7d", "mtbf_day", "day", "decimal",
                  unit="h", compare_label=week),
    ]
    trend = chart("pc-trend", "Daily activity", "daily_trend", 0, 6, "day",
                  "measurements", "bar", y2Fields="failures,alerts", y2ChartType="line", xFormat="date",
                  colors="#9db8d9,#c2410c,#d99a1e", height="410", tooltipTotal="false",
                  seriesLabels=json.dumps({"measurements": "Measurements", "failures": "Failures",
                                           "alerts": "Alerts"}))
    week_grid = grid("pc-week", "Week over week", "week_table", 0, 6, {
        "metric": column_config("Metric", width=190), "this_week": column_config("Last 7 d", "number", 95, decimals=1),
        "previous_week": column_config("Prior 7 d", "number", 100, decimals=1),
        "change_pct": column_config("Change %", "number", 105, decimals=1),
        "verdict": badge_column("Verdict", ["better", "worse", "flat"], 100),
        "metric_order": {"title": "Order", "audience": "internal", "hidden": True}},
        page_size=10, max_height=380, pagination="false", rowHeight="32", headerHeight="34", enableFilter="false")
    flow = sankey("pc-flow", "Failure flow", "failure_flow", 7)
    hours = heatmap("pc-hours", "Alerts by hour", "alert_hours", 5,
                    "hour_label", "weekday_name", "alerts", 380, x_sort="hour", y_sort="weekday")
    tree = treemap("pc-tree", "Risk exposure", "risk_tree", 12, "machine", "exposure", "site_name", 380)
    rows = [tiles, [trend, week_grid], [flow, hours], [tree]]
    return place(rows, "cockpit"), queries


def health_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("fleet_health", ds["Machine states"], tabs_sql.FLEET_HEALTH, "Healthy machine hours and bands now"),
        query("risk_values", ds["Risk scores"], tabs_sql.RISK_VALUES, "Risk of every scored record", limit=12000),
        query("health_grid", ds["Machine day facts"], tabs_sql.HEALTH_GRID, "Daily health loss per machine",
              limit=2000),
        query("states", ds["Machine states"], tabs_sql.STATES, "State intervals per machine", limit=8000),
        query("degrading", ds["Machine day facts"], tabs_sql.DEGRADING, "Health index this week against last"))]
    link = {"asset_id": page_link(ids["Machine 360"], "asset_id", "asset_id")}
    bands = [kpi("ph-high", "High risk", "fleet_health", 3, "high_now", icon="TriangleAlert"),
             kpi("ph-elevated", "Elevated", "fleet_health", 3, "elevated_now", icon="CircleAlert"),
             kpi("ph-normal", "Normal", "fleet_health", 3, "normal_now", icon="CircleCheck"),
             kpi("ph-down", "Down hours 7 d", "fleet_health", 3, "down_hours", icon="PowerOff")]
    fleet = gauge("ph-gauge", "Fleet health", "fleet_health", 4, "healthy_hours_pct", target="90", unit="%")
    spread = histogram("ph-risk", "Risk distribution", "risk_values", 8, "risk", group="outcome", bin_width="0.05",
                       log=True, height=250, colors={"failure on the record": STATE_COLORS["down"],
                                                     "no failure": "#9db8d9"})
    grid_map = heatmap("ph-grid", "Health by machine and day", "health_grid",
                       12, "day_label", "machine", "health_loss", 640, x_sort="day_order", agg="avg")
    timeline = state_timeline("ph-states", "Machine states",
                              "states", 12, "machine", "state", "started_at", 640,
                              link={"pageId": ids["Machine 360"], "params": {"asset_id": "asset_id"}})
    worst = grid("ph-degrading", "Degrading machines",
                 "degrading", 0, 12, {
                     "asset_id": column_config("Machine", width=100, sticky=True),
                     "asset_name": {"title": "Name", "audience": "optional", "hidden": True},
                     "line_id": column_config("Line", width=115),
                     "machine_type": column_config("Type", width=72),
                     "health_change": scale_column("Change", [(-20, RED), (-5, AMBER), (0, GREEN)], 90),
                     "health_7d": column_config("Health 7 d", "number", 100, decimals=1),
                     "health_prev_7d": column_config("Prior 7 d", "number", 95, decimals=1),
                     "failures_7d": column_config("Failures 7 d", "number", 105, decimals=0),
                     "alerts_7d": column_config("Alerts 7 d", "number", 95, decimals=0),
                     "current_risk": column_config("Risk now", "number", 85, decimals=2),
                     "state_now": badge_column("State now", ["down", "high", "elevated", "normal"], 100),
                     "tool_wear_now": column_config("Wear min", "number", 90, decimals=0),
                     "health_band": {"title": "Band", "audience": "internal", "hidden": True}},
                 page_size=30, max_height=440, pagination="false", linkColumns=link, enableFilter="false")
    rows = [bands, [fleet, spread], [grid_map], [sized(timeline, 640)], [worst]]
    return place(rows, "health"), queries


def cockpit(ds: dict, ids: dict) -> dict:
    head, queries = header(ds)
    components = []
    for build in (cockpit_tab, health_tab, *page_cockpit_tabs.BUILDERS):
        placed, tab_queries = build(ds, ids)
        components += placed
        queries += tab_queries
    body = tabbed("pc-tabs", TABS, components, "cockpit")
    foot = row("pc-foot", [footnote("pc-footer", FOOTER)])
    return page("Plant cockpit", [head, body, foot], queries)
