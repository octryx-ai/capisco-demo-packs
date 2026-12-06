"""Reliability analysis: a report page behind tabs (health, failures, segments) for engineers, not the wall.

Filter bar (site, line, machine type, period) at the top; the queries of the Failures and Segments tabs load when the
tab opens.
"""
from __future__ import annotations

import json

import cockpit_sql as sql
import cockpit_sql_ops as ops_sql
import cockpit_sql_tabs as tabs_sql
from layout_kit import (badge_column, chart, column_config, filterbar, grid, heading, page, page_link, query, record,
                        row, scale_column, select_filter, widget)
from widget_kit import (MODE_COLORS, STATE_COLORS, funnel, heatmap, histogram, lazy, place, sankey, scatter, sized,
                        tabbed)

RED, AMBER, GREEN = "#e8a29b", "#f3d38c", "#9fd4b5"
TABS = [("health", "Health"), ("failures", "Failures"), ("segments", "Segments")]
PERIODS = [("7", "Last 7 days"), ("14", "Last 14 days"), ("28", "All 28 days")]
SENSOR_AXES = ("Temp delta · K", "Speed · rpm", "Torque · Nm", "Power · W", "Tool wear · min")


def health_tab(ds: dict, ids: dict) -> tuple:
    queries = [q for q in (
        query("risk_values", ds["Risk scores"], tabs_sql.RISK_VALUES, "Risk of every scored record", limit=12000),
        query("fleet_health", ds["Machine states"], tabs_sql.FLEET_HEALTH, "Machines per band now, down hours"),
        query("health_bands", ds["Machine day facts"], tabs_sql.HEALTH_BANDS, "Daily health index per machine",
              limit=2000),
        query("oee_losses", ds["Machine day facts"], tabs_sql.OEE_LOSSES, "Planned time down to OEE"),
        query("degrading", ds["Machine day facts"], tabs_sql.DEGRADING, "Health index this week against last"))]
    link = {"asset_id": page_link(ids["Machine 360"], "asset_id", "asset_id")}
    bands = record("ph-bands", "Fleet condition", "fleet_health", 0, 3, [
        {"field": "normal_now", "label": "Normal", "type": "number"},
        {"field": "elevated_now", "label": "Elevated", "type": "number"},
        {"field": "high_now", "label": "High risk", "type": "number"},
        {"field": "down_now", "label": "Down", "type": "number"},
        {"field": "down_hours", "label": "Down hours · 7 d", "type": "number"},
    ], variant="rows", density="compact")
    spread = histogram("ph-risk", "Risk distribution", "risk_values", 4, "risk", group="outcome", bin_width="0.05",
                       log=True, height=300, colors={"failure on the record": STATE_COLORS["down"],
                                                     "no failure": "#9db8d9"})
    bands_chart = sized(widget("ph-horizon", "horizon", 0, 12, "Health index by machine", queryName="health_bands",
                               timeField="day", seriesField="machine", valueFields="health_index",
                               baseline="mean", scale="shared", bands="3", rowHeight="24", maxSeries="30",
                               valueFormat="decimal:0", showSummary="false", exportMenu="false"), 830)
    losses = sized(widget("ph-losses", "waterfall", 0, 5, "Where OEE is lost · %", queryName="oee_losses",
                          labelField="step", valueField="share_pct", isTotalField="is_total",
                          showSummary="false", exportMenu="false"), 300)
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
    rows = [[bands, losses, spread], [bands_chart], [worst]]
    return place(rows, "health"), queries


def failures_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("mode_days", ds["Failures"], tabs_sql.MODE_DAYS, "Failures per day and mode, last 12 days"),
        query("funnel", ds["Work orders"], tabs_sql.FUNNEL, "From rule hits to work carried out"),
        query("mode_table", ds["Failures"], tabs_sql.MODE_TABLE, "Failures, stops and downtime per mode"),
        query("mode_type_grid", ds["Failures"], tabs_sql.MODE_TYPE_GRID, "Failures per 1,000 records by type"),
        query("torque_speed", ds["Machine measurements"], tabs_sql.TORQUE_SPEED, "Torque and speed sample",
              limit=3000),
        query("wear_at_failure", ds["Failures"], tabs_sql.WEAR_AT_FAILURE, "Tool wear on each failed record",
              limit=3000),
        query("failure_flow", ds["Failures"], tabs_sql.FAILURE_FLOW, "Failures from site to failure mode"),
        query("failure_profile", ds["Failures"], tabs_sql.FAILURE_PROFILE, "Sensor values of every failed record",
              limit=1000))]
    modes_daily = chart("pf-daily", "Failures by day and mode", "mode_days", 0, 12, "day",
                        ",".join(f"{code.lower()}_day" for code, _ in tabs_sql.MODE_NAMES), "bar",
                        stacked="true", xFormat="date", height="250",
                        seriesLabels=json.dumps({f"{code.lower()}_day": code for code, _ in tabs_sql.MODE_NAMES}),
                        colors=",".join(MODE_COLORS[f"{code} {name.lower()}"] for code, name in tabs_sql.MODE_NAMES))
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
    flow = sankey("pf-flow", "Failure flow", "failure_flow", 12, 400)
    profile = sized(widget("pf-profile", "parcoords", 0, 12, "Sensor values at failure", queryName="failure_profile",
                           valueFields=",".join(SENSOR_AXES), colorField="mode", dataLimit="1000",
                           showSummary="false"), 360)
    rows = [[modes_daily], [profile], [flow], [matrix, cloud], [stages, modes], [wear]]
    return place(rows, "failures"), queries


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


def reliability(ds: dict, ids: dict) -> dict:
    hierarchy = ds["Plant hierarchy"]
    queries = [query("site_options", hierarchy, sql.SITE_OPTIONS, "Sites for the filter"),
               query("line_options", hierarchy, sql.LINE_OPTIONS, "Lines of the chosen site for the filter")]
    bar = filterbar("ra-filters", [
        {"name": "site", "label": "Site", "type": "select", "optionsQuery": "site_options", "valueField": "value",
         "labelField": "label"},
        {"name": "line", "label": "Line", "type": "select", "optionsQuery": "line_options", "valueField": "value",
         "labelField": "label"},
        select_filter("type", "Machine type", [("L", "L (low)"), ("M", "M (medium)"), ("H", "H (high)")]),
        select_filter("period", "Period", PERIODS, default="28") | {"allowAll": False}], 4, 8)
    head = row("ra-head", [heading("ra-title", "Reliability analysis", 0, 4, "h1", "Microscope"), bar])
    components = []
    for build in (health_tab, failures_tab, segments_tab):
        placed, tab_queries = build(ds, ids)
        components += placed
        queries += tab_queries
    body = tabbed("ra-tabs", TABS, components, "health")
    return page("Reliability analysis", [head, body], queries)
