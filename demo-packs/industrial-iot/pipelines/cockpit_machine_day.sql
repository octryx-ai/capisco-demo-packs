-- Machine x day facts behind the Capisco plant cockpit: every daily figure in one row per machine and UTC day,
-- with site, line, machine type and product type, so pages can filter and roll up without touching raw tables.
-- Runs after machine_360.sql; sums over the days equal the totals of machine_totals and the OEE rollup.
SET search_path TO industrial_cockpit, industrial;

CREATE VIEW machine_day AS
WITH machines AS (
    SELECT a.asset_id, a.name, a.line_id, l.site_id, a.machine_type,
           (SELECT min(m.product_type) FROM industrial.asset_mapping m WHERE m.asset_id = a.asset_id) AS product_type
    FROM industrial.assets a JOIN industrial.lines l USING (line_id)
),
records AS (
    SELECT asset_id, (event_time AT TIME ZONE 'UTC')::date AS day, count(*) AS records,
           count(*) FILTER (WHERE cardinality(anomaly_flags) > 0) AS anomaly_records
    FROM industrial.asset_features GROUP BY 1, 2
),
measured AS (
    SELECT m.asset_id, (x.event_time AT TIME ZONE 'UTC')::date AS day, count(*) AS measurements
    FROM industrial.measurements x JOIN industrial.asset_mapping m USING (record_id) GROUP BY 1, 2
),
hits AS (
    SELECT r.asset_id, (r.event_time AT TIME ZONE 'UTC')::date AS day, count(*) AS rule_hits
    FROM industrial.risk_scores r CROSS JOIN clock c WHERE r.risk >= c.alert_risk GROUP BY 1, 2
),
alerted AS (
    SELECT asset_id, (first_seen AT TIME ZONE 'UTC')::date AS day, count(*) AS alerts,
           count(*) FILTER (WHERE severity = 'high') AS high_alerts
    FROM industrial.alerts GROUP BY 1, 2
),
-- A breakdown is one failure downtime interval (one failure record), counted on the day it starts.
breakdowns AS (
    SELECT asset_id, (started_at AT TIME ZONE 'UTC')::date AS day, count(*) AS breakdowns,
           sum(extract(epoch FROM ended_at - started_at) / 60)::float8 AS repair_minutes
    FROM industrial.downtime_events WHERE reason = 'failure' GROUP BY 1, 2
),
ordered AS (
    SELECT asset_id, (created_at AT TIME ZONE 'UTC')::date AS day, count(*) AS work_orders_created,
           count(*) FILTER (WHERE origin = 'rule') AS work_orders_proposed
    FROM industrial.work_orders GROUP BY 1, 2
)
SELECT m.asset_id, m.name AS asset_name, m.line_id, m.site_id, m.machine_type, m.product_type, h.day,
       extract(isodow FROM h.day)::int AS weekday,
       coalesce(ms.measurements, 0) AS measurements, coalesce(r.records, 0) AS records,
       coalesce(r.anomaly_records, 0) AS anomaly_records, coalesce(rh.rule_hits, 0) AS rule_hits,
       coalesce(al.alerts, 0) AS alerts, coalesce(al.high_alerts, 0) AS high_alerts,
       h.failures, coalesce(b.breakdowns, 0) AS breakdowns, coalesce(b.repair_minutes, 0) AS repair_minutes,
       coalesce(o.work_orders_created, 0) AS work_orders_created,
       coalesce(o.work_orders_proposed, 0) AS work_orders_proposed,
       coalesce(u.planned_minutes, 0) AS planned_minutes, coalesce(u.downtime_minutes, 0) AS downtime_minutes,
       coalesce(u.run_minutes, 0) AS run_minutes, coalesce(u.ideal_units, 0) AS ideal_units,
       coalesce(u.produced_units, 0) AS produced_units, coalesce(u.good_units, 0) AS good_units,
       h.failure_risk, h.max_risk, h.health_index
FROM machines m
JOIN health_heatmap h ON h.asset_id = m.asset_id
LEFT JOIN measured ms ON ms.asset_id = m.asset_id AND ms.day = h.day
LEFT JOIN records r ON r.asset_id = m.asset_id AND r.day = h.day
LEFT JOIN hits rh ON rh.asset_id = m.asset_id AND rh.day = h.day
LEFT JOIN alerted al ON al.asset_id = m.asset_id AND al.day = h.day
LEFT JOIN breakdowns b ON b.asset_id = m.asset_id AND b.day = h.day
LEFT JOIN ordered o ON o.asset_id = m.asset_id AND o.day = h.day
LEFT JOIN oee_rollup u ON u.grain = 'machine_day' AND u.asset_id = m.asset_id AND u.day = h.day;
