"""Names and dataset definitions of the Industrial Intelligence content; the single place install and authoring share."""
from __future__ import annotations

WORKSPACE = {"key": "industrial-intelligence", "name": "Industrial Intelligence",
             "description": "Control room for machine health, site operations and maintenance decisions",
             "icon": "RadioTower", "color": "#ad630e", "sortOrder": 40}
APPLICATION = {"name": "Plant Operations", "slug": "plant-operations", "icon": "Gauge", "color": "#344156",
               "description": "Control room, site map, equipment sheets, maintenance plan, alert triage and approvals",
               "type": "BUILDER", "active": True, "sortOrder": 10}
MENU_SECTION = "Plant operations"

# Connection values travel as ${...} references; each installation sets them as Capisco environment variables.
ENVIRONMENT = {
    "IIOT_DB_HOST": "Host of the demo PostgreSQL as Capisco sees it",
    "IIOT_DB_PORT": "Port of the demo PostgreSQL",
    "IIOT_DB_NAME": "Database name of the demo PostgreSQL",
    "IIOT_READER_USER": "Read-only role for plant data (SELECT on schema industrial)",
    "IIOT_WRITER_USER": "Role that may only change status and approved_by of industrial.work_orders",
}
JDBC_URL = "jdbc:postgresql://${IIOT_DB_HOST}:${IIOT_DB_PORT}/${IIOT_DB_NAME}"
READER_SOURCE = "Plant data (demo)"
WRITER_SOURCE = "Work order decisions (demo)"
DATA_SOURCES = {
    READER_SOURCE: {"user_variable": "IIOT_READER_USER", "role": "capisco_reader"},
    WRITER_SOURCE: {"user_variable": "IIOT_WRITER_USER", "role": "capisco_wo_writer"},
}

WORKFLOW_NAME = "Approve work order"
# Menu order with the menu icon of each page. Machine 360 replaced Asset detail, which install and authoring remove
# where it still exists.
PAGE_ICONS = {"Control room": "RadioTower", "Sites and lines": "Map", "Machine 360": "Cpu",
              "Maintenance plan": "CalendarRange", "Reliability analysis": "Microscope", "Alert triage": "BellRing",
              "Work orders": "ClipboardCheck", "Rule quality": "Target"}
PAGES = list(PAGE_ICONS)
# Pages of pack 0.1 that keep their uuid under a new name (authoring renames them; the import does it by uuid).
RENAMED_PAGES = {"Plant cockpit": "Control room", "Plant overview": "Sites and lines", "Alerts": "Alert triage"}
RETIRED_PAGES = ["Asset detail"]
START_PAGE = "Control room"

# Current risk is the highest rule risk on each machine's latest record; the demo data ends in January 2026.
ASSET_HEALTH_SQL = """WITH last_record AS (
    SELECT asset_id, max(event_time) AS last_measurement FROM industrial.asset_features GROUP BY asset_id
), latest AS (
    SELECT f.* FROM industrial.asset_features f
    JOIN last_record r ON r.asset_id = f.asset_id AND r.last_measurement = f.event_time
), current_risk AS (
    SELECT DISTINCT ON (s.asset_id) s.asset_id, s.risk, s.rule_id
    FROM industrial.risk_scores s JOIN last_record r ON r.asset_id = s.asset_id AND s.event_time = r.last_measurement
    ORDER BY s.asset_id, s.risk DESC, s.rule_id
), peak_day AS (
    SELECT s.asset_id, max(s.risk) AS risk FROM industrial.risk_scores s JOIN last_record r ON r.asset_id = s.asset_id
    WHERE s.event_time > r.last_measurement - interval '24 hours' AND s.failure_mode IS NOT NULL
    GROUP BY s.asset_id
), alert_counts AS (
    SELECT asset_id, count(*) FILTER (WHERE status = 'open') AS open_alerts,
           count(*) FILTER (WHERE status = 'open' AND severity = 'high') AS open_high_alerts
    FROM industrial.alerts GROUP BY asset_id
), order_counts AS (
    SELECT asset_id, count(*) FILTER (WHERE status = 'proposed') AS proposed_work_orders
    FROM industrial.work_orders GROUP BY asset_id
)
SELECT a.asset_id, a.name AS asset_name, a.asset_class, a.machine_type, l.line_id, l.name AS line_name,
       s.site_id, s.name AS site_name, r.last_measurement,
       round(x.temp_delta_k::numeric, 1)::float8 AS temp_delta_k, round(x.torque_nm::numeric, 1)::float8 AS torque_nm,
       round(x.speed_rpm::numeric)::float8 AS speed_rpm, round(x.power_w::numeric)::float8 AS power_w,
       round(x.tool_wear_min::numeric)::float8 AS tool_wear_min,
       coalesce(k.risk, 0)::float8 AS current_risk, k.rule_id AS current_risk_rule,
       coalesce(p.risk, 0)::float8 AS peak_failure_risk_24h,
       CASE WHEN coalesce(k.risk, 0) >= 0.7 THEN 'high' WHEN coalesce(k.risk, 0) >= 0.4 THEN 'elevated'
            ELSE 'normal' END AS health_band,
       coalesce(c.open_alerts, 0) AS open_alerts, coalesce(c.open_high_alerts, 0) AS open_high_alerts,
       coalesce(o.proposed_work_orders, 0) AS proposed_work_orders
FROM industrial.assets a
JOIN industrial.lines l ON l.line_id = a.line_id
JOIN industrial.sites s ON s.site_id = l.site_id
LEFT JOIN last_record r ON r.asset_id = a.asset_id
LEFT JOIN latest x ON x.asset_id = a.asset_id
LEFT JOIN current_risk k ON k.asset_id = a.asset_id
LEFT JOIN peak_day p ON p.asset_id = a.asset_id
LEFT JOIN alert_counts c ON c.asset_id = a.asset_id
LEFT JOIN order_counts o ON o.asset_id = a.asset_id"""

# Evidence of an alert in one line: each factor of the peak score with value and limit.
EVIDENCE_TEXT = ("(SELECT string_agg(f->>'feature' || ' ' || (f->>'value') || ' (limit ' || (f->>'limit') || ')', '; ')"
                 " FROM jsonb_array_elements(al.evidence->'peak'->'factors') f)")

ALERTS_SQL = f"""SELECT al.alert_id, al.rule_id, al.rule_version, coalesce(al.failure_mode, 'anomaly') AS failure_mode,
       al.severity, al.status, al.asset_id, a.name AS asset_name, l.line_id, l.name AS line_name, s.site_id,
       s.name AS site_name,
       al.first_seen, al.last_seen, al.hit_count, al.max_risk::float8 AS max_risk,
       {EVIDENCE_TEXT} AS evidence_summary, al.evidence->'rule'->>'title' AS rule_title,
       al.evidence::text AS evidence_json
FROM industrial.alerts al
JOIN industrial.assets a ON a.asset_id = al.asset_id
JOIN industrial.lines l ON l.line_id = a.line_id
JOIN industrial.sites s ON s.site_id = l.site_id"""

WORK_ORDERS_SQL = """SELECT w.work_order_id, w.asset_id, a.name AS asset_name, l.line_id, l.name AS line_name, l.site_id,
       w.kind, w.status,
       w.priority, w.origin, w.alert_id, al.rule_id, w.needs_approval, w.approved_by, w.created_at, w.due_at,
       w.completed_at, w.description
FROM industrial.work_orders w
JOIN industrial.assets a ON a.asset_id = w.asset_id
JOIN industrial.lines l ON l.line_id = a.line_id
LEFT JOIN industrial.alerts al ON al.alert_id = w.alert_id"""

DATASETS = [
    {"name": "Plant hierarchy", "description": "Sites, production lines and machines of the fictional demo plant.",
     "query": """SELECT s.site_id, s.name AS site_name, s.country, l.line_id, l.name AS line_name, l.process,
       a.asset_id, a.name AS asset_name, a.asset_class, a.machine_type, a.commissioned_on
FROM industrial.assets a
JOIN industrial.lines l ON l.line_id = a.line_id
JOIN industrial.sites s ON s.site_id = l.site_id"""},
    {"name": "Asset health (latest)",
     "description": "One row per machine: latest measurement, rule risk on that record, peak failure-rule risk of "
                    "the last 24 h, open alerts and proposed work orders.",
     "query": ASSET_HEALTH_SQL},
    {"name": "Machine measurements",
     "description": "Per-record sensor values and derived features per machine (temperature delta, torque, speed, "
                    "power, tool wear) from asset_features.",
     "query": """SELECT f.record_id, f.asset_id, f.event_time, f.temp_delta_k, f.torque_nm, f.speed_rpm, f.power_w,
       f.tool_wear_min, f.wear_torque, f.max_abs_z, array_to_string(f.anomaly_flags, ', ') AS anomaly_flags
FROM industrial.asset_features f"""},
    {"name": "Risk scores", "description": "Every non-zero score of a versioned rule on one record.",
     "query": """SELECT r.risk_score_id, r.asset_id, r.event_time, r.rule_id, r.rule_version,
       coalesce(r.failure_mode, 'anomaly') AS failure_mode, r.risk::float8 AS risk, r.alert_id
FROM industrial.risk_scores r"""},
    {"name": "Alerts", "description": "Folded rule hits with severity, peak risk and the evidence of the peak score.",
     "query": ALERTS_SQL},
    {"name": "Work orders",
     "description": "Scheduled, operator and rule-proposed work orders; proposed ones wait for a person's decision.",
     "query": WORK_ORDERS_SQL},
    {"name": "Rule metrics",
     "description": "Precision and recall per rule against the AI4I failure labels, per time-based split.",
     "query": """SELECT ruleset_version, rule_id, failure_mode, split, split_from, split_to, alert_risk::float8 AS alert_risk,
       records, true_positives, false_positives, false_negatives,
       precision::float8 AS precision, recall::float8 AS recall
FROM industrial.rule_metrics"""},
]

# Datasets over the cockpit views (schema industrial_cockpit, pipelines/cockpit_*.sql and machine_360.sql).
DATASETS += [
    {"name": "Machine day facts",
     "description": "One row per machine and UTC day: records, rule hits, alerts, failures, breakdowns, planned and "
                    "run minutes, produced and good units, health index; with site, line, machine and product type.",
     "query": "SELECT * FROM industrial_cockpit.machine_day"},
    {"name": "Machine summary",
     "description": "One row per machine: place in the plant, state and risk now, OEE parts, MTBF, MTTR, alerts, open "
                    "work orders and last maintenance.",
     "query": "SELECT * FROM industrial_cockpit.machine_summary"},
    {"name": "Machine reference values",
     "description": "Each machine's OEE, availability, MTBF, MTTR, breakdowns and alerts next to the average of its "
                    "machine type and of the fleet.",
     "query": "SELECT * FROM industrial_cockpit.machine_reference"},
    {"name": "Machine events",
     "description": "Everything that happened on a machine: anomalies, failures, alerts, work orders, decisions, "
                    "maintenance and downtime.",
     "query": "SELECT * FROM industrial_cockpit.machine_timeline"},
    {"name": "Machine states",
     "description": "Hour-based intervals per machine in one state: down, high, elevated or normal risk.",
     "query": "SELECT * FROM industrial_cockpit.machine_state_timeline"},
    {"name": "Failures",
     "description": "AI4I failure labels placed on the fictional machines, with the tool wear of the failed record.",
     "query": """SELECT f.*, x.tool_wear_min, x.torque_nm, x.speed_rpm
FROM industrial.failures f JOIN industrial.asset_features x USING (record_id)"""},
    {"name": "Rule confusion",
     "description": "Confusion counts, precision and recall of each failure rule at risk 0.5, 0.7 and 0.9 per split.",
     "query": "SELECT * FROM industrial_cockpit.rule_confusion"},
    {"name": "Maintenance events",
     "description": "Maintenance carried out per machine with action, downtime, crew and technician.",
     "query": """SELECT e.*, p.name AS technician
FROM industrial.maintenance_events e LEFT JOIN industrial.people p ON p.person_id = e.technician_id"""},
]
