"""Control room (start page): plant hierarchy as navigation beside the live instruments of the fleet.

No tabs and no KPI tiles: a wall of instruments. The page filter strip (site, line, machine type, period, live update)
sits at the top; a click on a machine in the plant hierarchy narrows every instrument to that machine (cross-filter
cf.asset_id).
"""
from __future__ import annotations

import json

import cockpit_sql as sql
import cockpit_sql_tabs as tabs_sql
from layout_kit import (AMBER, SLATE, as_json, badge_column, chart, column_config, footnote, grid, heading, page, query,
                        row, widget)
from widget_kit import gauge, heatmap, place, sized, state_timeline

PERIODS = [("7", "Last 7 days"), ("14", "Last 14 days"), ("28", "All 28 days")]
# The one line of attribution on the page.
FOOTER = "Fictional plant · demo clock follows the last record · process data: AI4I 2020 (synthetic)"
LIVE = "live"
# Page filter strip: the same filter names as before (site, line, type, period), so the SQL reads ${filter.x}.
PAGE_FILTERS = {
    "filters": [
        {"name": "site", "label": "Site", "type": "select", "optionsQuery": "site_options", "valueField": "value",
         "labelField": "label"},
        {"name": "line", "label": "Line", "type": "select", "optionsQuery": "line_options", "valueField": "value",
         "labelField": "label"},
        {"name": "type", "label": "Machine type", "type": "select",
         "options": [{"value": "L", "label": "L (low)"}, {"value": "M", "label": "M (medium)"},
                     {"value": "H", "label": "H (high)"}]},
        {"name": "period", "label": "Period", "type": "select", "defaultValue": "28", "allowAll": False,
         "options": [{"value": v, "label": label} for v, label in PERIODS]},
    ],
    "live": {"name": LIVE, "defaultValue": "off", "options": ["off", "30s", "1m", "5m"]},
}
QUIET_CLICK = {"crossFilterEmit": "off"}


def live(name: str, dataset: int, text: str, description: str, **extra) -> dict:
    """A control room query: narrowed by the clicked machine and re-run by the live update of the filter strip."""
    return query(name, dataset, sql.with_machine_pick(text), description, refreshFrom=LIVE, **extra)


def control_room(ds: dict, ids: dict) -> dict:
    days, states_ds = ds["Machine day facts"], ds["Machine states"]
    queries = [
        query("site_options", ds["Plant hierarchy"], sql.SITE_OPTIONS, "Sites for the filter"),
        query("line_options", ds["Plant hierarchy"], sql.LINE_OPTIONS, "Lines of the chosen site for the filter"),
        query("plant_tree", ds["Machine summary"], sql.PLANT_TREE,
              "Site, line and machine with rule hits in the period"),
        live("fleet_health", states_ds, tabs_sql.FLEET_HEALTH, "Healthy machine hours in the last 7 days"),
        live("health_targets", days, sql.HEALTH_TARGETS, "Parts of OEE in the last 7 days against display targets"),
        live("states", states_ds, tabs_sql.STATES, "State intervals per machine", limit=8000),
        live("daily_trend", days, sql.DAILY_TREND, "Measurements, failures and alerts per day"),
        live("alert_hours", ds["Alerts"], tabs_sql.ALERT_HOURS, "Alerts by weekday and hour of the first hit"),
        live("performance_trend", days, sql.PERFORMANCE_TREND, "Daily availability and OEE"),
        live("week_table", days, sql.WEEK_TABLE, "This week against the previous week"),
    ]
    hierarchy = sized(widget("cr-plant", "partition", 0, 3, "Plant hierarchy", queryName="plant_tree",
                             levelFields="site_name,line_label,asset_id", valueField="exposure",
                             valueFormat="integer", colorScheme="position", exportMenu="false",
                             emptyText="No machines in this scope"), 760)
    hierarchy["columnRowSpan"] = 2
    health = sized(gauge("cr-health", "Healthy hours · 7 d", "fleet_health", 3, "healthy_hours_pct", unit="%"), 230)
    targets = sized(widget("cr-targets", "bullet", 0, 6, "OEE against targets", queryName="health_targets",
                           labelField="metric", valueField="actual", targetField="goal",
                           rangeFields="watch,goal,ceiling", valueFormat="percent:1", sharedScale="true",
                           direction="higherIsBetter", showSummary="false", exportMenu="false", **QUIET_CLICK), 230)
    states = state_timeline("cr-states", "Machine states", "states", 9, "machine", "state", "started_at", 516)
    states["properties"].update(QUIET_CLICK)
    activity = chart("cr-activity", "Daily activity", "daily_trend", 0, 7, "day", "measurements", "bar",
                     y2Fields="failures,alerts", y2ChartType="line", xFormat="date", height="300",
                     colors="#b1bdcb,#b84f31," + AMBER, tooltipTotal="false", **QUIET_CLICK,
                     seriesLabels=json.dumps({"measurements": "Measurements", "failures": "Failures",
                                              "alerts": "Alerts"}))
    hours = heatmap("cr-hours", "Alerts by hour", "alert_hours", 5, "hour_label", "weekday_name", "alerts", 348,
                    x_sort="hour", y_sort="weekday")
    hours["properties"].update(QUIET_CLICK)
    pulse = chart("cr-pulse", "Availability and OEE", "performance_trend", 0, 6, "day", "availability_day,oee_day",
                  xFormat="date", yFormat="percent:0", yMin="0.6", yMax="1", height="300", colors=SLATE + "," + AMBER,
                  **QUIET_CLICK, seriesLabels=json.dumps({"availability_day": "Availability", "oee_day": "OEE"}))
    week = grid("cr-week", "Week over week", "week_table", 0, 6, {
        "metric": column_config("Metric", width=190), "this_week": column_config("Last 7 d", "number", 95, decimals=1),
        "previous_week": column_config("Prior 7 d", "number", 100, decimals=1),
        "change_pct": column_config("Change %", "number", 100, decimals=1),
        "verdict": badge_column("Verdict", ["better", "worse", "flat"], 95),
        "metric_order": {"title": "Order", "audience": "internal", "hidden": True}},
        page_size=10, max_height=380, pagination="false", rowHeight="30", headerHeight="34", enableFilter="false")
    wall = row("cr-wall", place([[hierarchy, health, targets], [states], [activity, hours], [pulse, week]]),
               columnFlow="rows", stackGap=14)
    # place() puts the second row at column 0; the state timeline sits right of the hierarchy column.
    states["column"] = 3
    # Capisco's static page check knows filter bars, page filters and input tiles as sources of ${filter.x}, not the
    # cross-filter: the hidden bar declares cf.asset_id (the strip under the header shows the clicked machine).
    pick = widget("cr-pick", "filterbar", 0, 12, "", visibleWhen="{{ false }}",
                  filters=as_json([{"name": "cf.asset_id", "label": "Machine", "type": "text"}]))
    head = row("cr-head", [heading("cr-title", "Control room", 0, 12, "h1", "RadioTower"), pick])
    foot = row("cr-foot", [footnote("cr-footer", FOOTER)])
    return page("Control room", [head, wall, foot], queries, crossFilter="on", pageFilters=PAGE_FILTERS)
