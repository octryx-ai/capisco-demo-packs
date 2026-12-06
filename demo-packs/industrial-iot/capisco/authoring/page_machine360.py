"""Machine 360 equipment sheet, sensor traces and maintenance records."""
from __future__ import annotations

import json

import machine_sql as sql
import pages_lists
from layout_kit import (as_json, badge_column, chart, column_config, grid, heading, page, page_link, query, row,
                        time_chart, widget)
from widget_kit import (event_timeline, gauge, lazy, place, radar, reference_comparison, signal_list, sized,
                        state_timeline, tabbed)

TABS = [("overview", "Equipment sheet"), ("sensors", "Sensors and risk"), ("work", "Alerts and work orders")]
CHOSEN = "{{params.asset_id}}"


def picker(ds: dict, ids: dict) -> tuple:
    queries = [query("pick_needed", ds["Machine summary"], sql.PICK_NEEDED, "One row while no machine is chosen"),
               query("pick", ds["Machine summary"], sql.PICK, "Machines to choose from", limit=100)]
    machines = grid("m-pick-grid", "Machines", "pick", 0, 12, {
        "asset_id": column_config("Machine", width=100), "asset_name": column_config("Name", width=230),
        "line_name": column_config("Line", width=260), "machine_type": column_config("Type", width=70),
        "health_band": badge_column("Risk now", ["high", "elevated", "normal"]),
        "state_now": badge_column("State", ["down", "high", "elevated", "normal"]),
        "current_risk": column_config("Risk", "number", 80, decimals=2),
        "oee_pct": column_config("OEE %", "number", 85, decimals=1),
        "alerts_7d": column_config("Alerts 7 d", "number", 95, decimals=0),
        "proposed_work_orders": column_config("To decide", "number", 95, decimals=0)}, page_size=30,
        linkColumns={"asset_id": page_link(ids["Machine 360"], "asset_id", "asset_id"),
                     "asset_name": page_link(ids["Machine 360"], "asset_id", "asset_id")})
    title = heading("m-pick-title", "Machine 360", 0, 12, "h1", "Cpu")
    container = row("m-pick", [title, machines], visibleWhen="{{queries.pick_needed.data.length}}")
    return container, queries


def equipment_sheet() -> list:
    facts = widget("m-profile", "keyvalue", 0, 4, "Equipment details", queryName="profile",
                   fields=as_json([{"field": field, "label": label} for field, label in (
                       ("asset_id", "Asset ID"), ("asset_name", "Equipment"), ("site_name", "Site"),
                       ("line_name", "Line"), ("machine_type", "Type"), ("state_now", "Latest state"),
                       ("current_risk", "Latest risk"), ("tool_wear_now", "Tool wear · min"),
                       ("proposed_work_orders", "Orders to decide")
                   )]), striped="true", labelWidth="42%")
    milestones = widget("m-milestones", "recordtimeline", 0, 3, "Equipment milestones", queryName="profile",
                        timeZone="UTC", density="compact", milestones=as_json([
                            {"field": "commissioned_on", "label": "Commissioned"},
                            {"field": "last_maintenance_at", "label": "Last maintenance"},
                            {"field": "last_record_at", "label": "Latest measurement"},
                        ]))
    profile = radar("m-radar", "Sensor profile", "radar", 5, "sensor", "This machine,Fleet average", 330)
    # Risk bands of the whole pack: normal below 0.4, elevated below 0.7, high from 0.7.
    risk = sized(gauge("m-risk-gauge", "Latest risk", "profile", 3, "risk_pct", unit="%", thresholds=[
        {"max": 40, "status": "good"}, {"max": 70, "status": "warning"}, {"max": 100, "status": "critical"}]), 236)
    risk["properties"]["decimals"] = "0"
    for item in (facts, profile):
        item["columnRowSpan"] = 2
    return [facts, profile, risk, milestones]


def overview_tab(ds: dict, ids: dict) -> tuple:
    queries = [
        query("profile", ds["Machine summary"], sql.PROFILE, "The chosen machine", limit=1),
        query("reasons", ds["Risk scores"], sql.REASONS, "Rules ranked by hits with the evidence of the peak score"),
        query("strengths", ds["Machine summary"], sql.STRENGTHS, "What looks fine on this machine"),
        query("radar", ds["Machine measurements"], sql.RADAR, "Mean sensor values against the fleet"),
        query("reference", ds["Machine reference values"], sql.REFERENCE, "Machine against type and fleet"),
        query("events", ds["Machine events"], sql.EVENTS, "Everything that happened on the machine", limit=2000),
        query("machine_states", ds["Machine states"], sql.STATES, "State intervals of the machine", limit=2000)]
    why = signal_list("m-why", "Why at risk", "reasons", 7, [
        # An empty source hides the per-entry chip (without one the widget shows the column name).
        {"field": f"reason_{n}", "detailField": f"detail_{n}", "icon": "alert", "source": ""} for n in range(1, 6)],
        "concern",
        "No rule hits on this machine")
    fine = signal_list("m-fine", "Looks fine", "strengths", 5, [
        {"field": f"fine_{n}", "icon": "check", "source": ""} for n in range(1, 6)],
        "support", "Nothing stands out as better than the type")
    pct = {"type": "number", "decimals": 3}
    compare = reference_comparison("m-reference", "Type comparison",
                                   "reference", 12, "type_machines", [
                                       {"field": "oee", "label": "OEE", **pct},
                                       {"field": "oee_type", "label": "OEE type", **pct},
                                       {"field": "oee_fleet", "label": "OEE fleet", **pct},
                                       {"field": "availability", "label": "Availability", **pct},
                                       {"field": "availability_type", "label": "Availability type", **pct},
                                       {"field": "mtbf_hours", "label": "MTBF h", "type": "number", "decimals": 1},
                                       {"field": "mtbf_hours_type", "label": "MTBF type", "type": "number",
                                        "decimals": 1},
                                       {"field": "mttr_minutes", "label": "MTTR min", "type": "number", "decimals": 0},
                                       {"field": "mttr_minutes_type", "label": "MTTR type", "type": "number",
                                        "decimals": 0},
                                       {"field": "breakdowns", "label": "Breakdowns", "type": "number"},
                                       {"field": "breakdowns_type", "label": "Breakdowns type", "type": "number",
                                        "decimals": 1},
                                       {"field": "alerts", "label": "Alerts", "type": "number"},
                                       {"field": "alerts_type", "label": "Alerts type", "type": "number",
                                        "decimals": 1},
                                       {"field": "type_machines", "label": "Machines of the type", "type": "number"}])
    lanes = "Failure,Downtime,Alert,Sensor anomaly,Work order,Decision,Maintenance"
    events = event_timeline("m-events", "Events", "events", 12, 440, laneOrder=lanes, defaultDays="7")
    states = state_timeline("m-states", "Hourly state", "machine_states", 12,
                            "machine", "state", "started_at", 150)
    facts, profile, risk, milestones = equipment_sheet()
    placed = place([[facts, profile, risk], [milestones], [states], [why, fine], [compare], [events]], "overview")
    # The milestones sit under the risk gauge, right of the two tall sheet tiles.
    milestones.update(column=9, columnRow=1)
    return placed, queries


def sensors_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("series", ds["Machine measurements"], sql.SERIES, "Sensor values per record", limit=2000),
        query("sensor_bands", ds["Machine measurements"], sql.SENSOR_BANDS, "Sensor bands by record", limit=2000),
        query("risk", ds["Risk scores"], sql.RISK, "Risk per rule and record", limit=2000),
        query("failure_marks", ds["Failures"], sql.FAILURE_MARKS, "Failures as chart markers", limit=500))]
    bands = sized(widget("m-bands", "horizon", 0, 12, "Sensor deviations from mean",
                         queryName="sensor_bands", timeField="event_time",
                         valueFields="Temperature delta · K,Speed · rpm,Torque · Nm,Power · W,Tool wear · min",
                         baseline="mean", scale="row", bands="3", rowHeight="32", showSummary="false"), 270)
    # Failure markers without text: 20 and more failures per machine would make labels unreadable.
    marks = dict(eventsQuery="failure_marks", eventsTimeField="event_time", eventsToneField="tone", zoom="drag",
                 height="250")
    charts = [
        time_chart("m-temp", "Temperature delta", "series", 0, 6, "temp_delta_k", "K",
                   [(8.6, "HDF limit 8.6 K", "critical"), (9.6, "HDF warning 9.6 K", "warning")], **marks),
        time_chart("m-speed", "Speed", "series", 0, 6, "speed_rpm", "rpm",
                   [(1380, "HDF limit 1380 rpm", "critical")], **marks),
        time_chart("m-torque", "Torque", "series", 0, 6, "torque_nm", "Nm", **marks),
        time_chart("m-power", "Power", "series", 0, 6, "power_w", "W",
                   [(3500, "PWF lower limit", "critical"), (9000, "PWF upper limit", "critical")], **marks),
        time_chart("m-wear", "Tool wear", "series", 0, 6, "tool_wear_min", "min",
                   [(180, "TWF warning 180 min", "warning"), (220, "TWF limit 220 min", "critical")], **marks),
        chart("m-risk", "Risk by rule", "risk", 0, 6, "event_time",
              ",".join(col for _, col in sql.RULE_COLUMNS), "line", xValueType="timestamp", xFormat="datetime",
              yMin="0", yMax="1", lineInterpolation="step", height="250", zoom="drag", referenceLines=json.dumps(
                  [{"axis": "y", "value": 0.7, "label": "alert", "tone": "warning"},
                   {"axis": "y", "value": 0.9, "label": "proposal", "tone": "critical"}]),
              seriesLabels=json.dumps({"hdf": "Heat dissipation", "pwf": "Power band", "osf": "Overstrain",
                                       "twf": "Tool end of life", "anomaly": "Sensor anomaly"})),
    ]
    rows = [[bands], charts[:2], charts[2:4], charts[4:]]
    return place(rows, "sensors"), queries


def work_tab(ds: dict, ids: dict) -> tuple:
    where = "WHERE asset_id = ${param.asset_id}"
    queries = [lazy(q) for q in (
        query("machine_alerts", ds["Alerts"], "SELECT alert_id, rule_id, severity, first_seen, hit_count, max_risk, "
              f"evidence_summary FROM ({pages_lists.model.ALERTS_SQL}) a {where} "
              "ORDER BY first_seen DESC", "Alerts of the machine", limit=500),
        query("machine_orders", ds["Work orders"], "SELECT work_order_id, asset_id, kind, status, priority, origin, "
              "alert_id, rule_id, created_at, due_at, approved_by, description "
              f"FROM ({pages_lists.model.WORK_ORDERS_SQL}) w {where} "
              "ORDER BY status = 'proposed' DESC, created_at DESC", "Work orders of the machine", limit=500))]
    alerts = grid("m-alerts-grid", "Alerts", "machine_alerts", 0, 8, {
        "alert_id": column_config("Alert", width=175), "rule_id": column_config("Rule", width=210),
        "severity": badge_column("Severity", ["high", "medium", "low"]),
        "first_seen": column_config("First seen", "timestamp", 145),
        "hit_count": column_config("Hits", "number", 65, decimals=0),
        "max_risk": column_config("Peak risk", "number", 90, decimals=2),
        "evidence_summary": column_config("Evidence (peak score)", width=300)}, page_size=10,
        max_height=520, enableFilter="false",
        linkColumns={"alert_id": page_link(ids["Alert triage"], "alert", "alert_id")})
    approvals = widget("m-approvals", "approvalpanel", 0, 4, "Open approvals", refreshSeconds=15, maxItems=8)
    orders = grid("m-orders-grid", "Work orders", "machine_orders", 0, 12, {
        "work_order_id": column_config("Work order", width=190, sticky=True),
        "status": badge_column("Status", ["proposed", "approved", "rejected", "completed", "planned", "in_progress"],
                               120),
        "kind": column_config("Kind", width=130), "priority": column_config("Priority", width=90),
        "origin": column_config("Origin", width=90), "rule_id": column_config("Proposed by rule", width=205),
        "created_at": column_config("Created", "timestamp", 145), "due_at": column_config("Due", "timestamp", 145),
        "approved_by": column_config("Approved by", width=115),
        "description": column_config("Description", width=420),
        "alert_id": column_config("Alert", width=170),
        "asset_id": {"title": "Machine id", "audience": "internal", "hidden": True}},
        page_size=10, max_height=560, enableFilter="false", showActionBar="true",
        actionButtons=[pages_lists.request_approval_action()],
        linkColumns={"alert_id": page_link(ids["Alert triage"], "alert", "alert_id")})
    return place([[alerts, sized(approvals, 520)], [orders]], "work"), queries


def machine_360(ds: dict, ids: dict) -> dict:
    pick, queries = picker(ds, ids)
    head = row("m-head", [heading("m-title", "Machine 360 · {{params.asset_id}}", 0, 12, "h1", "Cpu")],
               visibleWhen=CHOSEN)
    components = []
    for build in (overview_tab, sensors_tab, work_tab):
        placed, tab_queries = build(ds, ids)
        components += placed
        queries += tab_queries
    body = tabbed("m-tabs", TABS, components, "overview")
    body["visibleWhen"] = CHOSEN
    return page("Machine 360", [pick, head, body], queries, sidebarTabTitleTemplate="Machine 360 · ${param.asset_id}",
                sidebarTabIcon="Cpu")
