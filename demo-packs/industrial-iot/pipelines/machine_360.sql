-- Machine 360 views: summary, top contributing rules with evidence, event timeline, radar and reference values.
-- Every view has asset_id, so a page filters on one machine with a single parameter.
SET search_path TO industrial_cockpit, industrial;

CREATE VIEW machine_summary AS
WITH latest AS (
    SELECT DISTINCT ON (asset_id) asset_id, event_time AS last_record_at, max_risk AS current_risk
    FROM record_risk ORDER BY asset_id, event_time DESC
),
wear AS (
    SELECT DISTINCT ON (asset_id) asset_id, tool_wear_min FROM industrial.asset_features
    ORDER BY asset_id, event_time DESC
),
state_now AS (
    SELECT DISTINCT ON (asset_id) asset_id, state FROM machine_state_timeline ORDER BY asset_id, started_at DESC
),
recent_alerts AS (
    SELECT a.asset_id, count(*) AS alerts
    FROM industrial.alerts a CROSS JOIN clock c WHERE a.last_seen > c.as_of - interval '7 days' GROUP BY a.asset_id
),
orders AS (
    SELECT w.asset_id,
           count(*) FILTER (WHERE w.status IN ('proposed', 'approved', 'planned', 'in_progress')) AS open_work_orders,
           count(*) FILTER (WHERE w.status = 'proposed') AS proposed_work_orders
    FROM industrial.work_orders w CROSS JOIN clock c WHERE w.created_at <= c.as_of GROUP BY w.asset_id
),
maintained AS (
    SELECT e.asset_id, max(e.ended_at) AS last_maintenance_at
    FROM industrial.maintenance_events e CROSS JOIN clock c WHERE e.ended_at <= c.as_of GROUP BY e.asset_id
)
SELECT t.asset_id, t.name, t.site_id, s.name AS site_name, t.line_id, l.name AS line_name, t.machine_type,
       a.commissioned_on, lt.last_record_at, lt.current_risk,
       CASE WHEN lt.current_risk >= 0.7 THEN 'high' WHEN lt.current_risk >= 0.4 THEN 'elevated'
            ELSE 'normal' END AS health_band,
       sn.state AS state_now, w.tool_wear_min AS tool_wear_now,
       o.oee, o.availability, o.performance, o.quality, r.mtbf_hours, r.mttr_minutes,
       t.breakdowns, t.failures, t.alerts, coalesce(ra.alerts, 0) AS alerts_7d,
       coalesce(od.open_work_orders, 0) AS open_work_orders,
       coalesce(od.proposed_work_orders, 0) AS proposed_work_orders,
       m.last_maintenance_at, t.downtime_minutes, t.produced_units, t.records
FROM machine_totals t
JOIN industrial.assets a USING (asset_id)
JOIN industrial.sites s ON s.site_id = t.site_id
JOIN industrial.lines l ON l.line_id = t.line_id
JOIN kpi_oee_machine o ON o.asset_id = t.asset_id
JOIN kpi_reliability_machine r ON r.asset_id = t.asset_id
LEFT JOIN latest lt ON lt.asset_id = t.asset_id
LEFT JOIN wear w ON w.asset_id = t.asset_id
LEFT JOIN state_now sn ON sn.asset_id = t.asset_id
LEFT JOIN recent_alerts ra ON ra.asset_id = t.asset_id
LEFT JOIN orders od ON od.asset_id = t.asset_id
LEFT JOIN maintained m ON m.asset_id = t.asset_id;

-- Rules ranked per machine by hits, then peak risk; evidence is the factor list of the rule's peak score.
CREATE VIEW machine_reasons AS
WITH titles AS (
    SELECT DISTINCT ON (rule_id) rule_id, evidence -> 'rule' ->> 'title' AS title
    FROM industrial.alerts ORDER BY rule_id, alert_id
),
per_rule AS (
    SELECT r.asset_id, r.rule_id, r.failure_mode, count(*) AS scores,
           count(*) FILTER (WHERE r.risk >= c.alert_risk) AS hits, max(r.risk) AS max_risk,
           max(r.event_time) FILTER (WHERE r.risk >= c.alert_risk) AS last_hit_at
    FROM industrial.risk_scores r CROSS JOIN clock c GROUP BY r.asset_id, r.rule_id, r.failure_mode
),
peaks AS (
    SELECT DISTINCT ON (asset_id, rule_id) asset_id, rule_id, risk_score_id, record_id, event_time,
           evidence -> 'factors' AS factors, evidence -> 'measurement_ids' AS measurement_ids
    FROM industrial.risk_scores ORDER BY asset_id, rule_id, risk DESC, event_time DESC
),
alert_counts AS (SELECT asset_id, rule_id, count(*) AS alerts FROM industrial.alerts GROUP BY asset_id, rule_id)
SELECT p.asset_id,
       row_number() OVER (PARTITION BY p.asset_id ORDER BY p.hits DESC, p.max_risk DESC, p.rule_id) AS rank,
       p.rule_id, t.title, p.failure_mode, p.hits, p.scores, p.max_risk, p.last_hit_at,
       coalesce(ac.alerts, 0) AS alerts, pk.risk_score_id AS peak_risk_score_id, pk.record_id AS peak_record_id,
       pk.event_time AS peak_at, pk.factors AS peak_factors, pk.measurement_ids AS peak_measurement_ids
FROM per_rule p
LEFT JOIN titles t ON t.rule_id = p.rule_id
LEFT JOIN peaks pk ON pk.asset_id = p.asset_id AND pk.rule_id = p.rule_id
LEFT JOIN alert_counts ac ON ac.asset_id = p.asset_id AND ac.rule_id = p.rule_id;

-- Everything that happened on a machine, newest first when ordered by started_at DESC.
CREATE VIEW machine_timeline AS
SELECT asset_id, event_time AS started_at, NULL::timestamptz AS ended_at, 'anomaly' AS event_kind, record_id AS ref_id,
       'Anomaly: ' || array_to_string(anomaly_flags, ', ') AS title,
       'largest |z| ' || round(max_abs_z::numeric, 2) AS detail, 'low' AS severity
FROM industrial.asset_features WHERE cardinality(anomaly_flags) > 0
UNION ALL
SELECT asset_id, event_time, NULL, 'failure', failure_id, failure_type || ' failure', 'record ' || record_id, 'high'
FROM industrial.failures
UNION ALL
SELECT a.asset_id, a.first_seen, a.last_seen, 'alert', a.alert_id, a.evidence -> 'rule' ->> 'title',
       'peak risk ' || a.max_risk || ', ' || a.hit_count || ' hits', a.severity
FROM industrial.alerts a
UNION ALL
SELECT asset_id, created_at, completed_at, 'work_order', work_order_id, kind || ' (' || status || ')', description,
       priority
FROM industrial.work_orders
UNION ALL
SELECT w.asset_id, d.decided_at, NULL, 'decision', d.work_order_id, d.decision || ' by ' || p.name,
       d.note || ' (lead time ' || d.lead_time_hours || ' h)', NULL
FROM industrial.work_order_decisions d
JOIN industrial.work_orders w USING (work_order_id)
JOIN industrial.people p ON p.person_id = d.decided_by
UNION ALL
SELECT e.asset_id, e.started_at, e.ended_at, 'maintenance', e.event_id, replace(e.action, '_', ' '),
       coalesce('by ' || p.name || ', ', '') || 'downtime ' || e.downtime_minutes || ' min', NULL
FROM industrial.maintenance_events e LEFT JOIN industrial.people p ON p.person_id = e.technician_id
UNION ALL
SELECT asset_id, started_at, ended_at, 'downtime', downtime_event_id,
       replace(reason, '_', ' ') || coalesce(' ' || failure_mode, ''), cause,
       CASE WHEN reason = 'failure' THEN 'high' ELSE 'low' END
FROM industrial.downtime_events;

-- Mean sensor and derived values per machine against the fleet (mean of machine means), min-max normalised.
CREATE VIEW machine_radar AS
WITH means AS (
    SELECT asset_id, avg(air_temp_k) AS air_temp_k, avg(process_temp_k) AS process_temp_k,
           avg(temp_delta_k) AS temp_delta_k, avg(speed_rpm) AS speed_rpm, avg(torque_nm) AS torque_nm,
           avg(power_w) AS power_w, avg(tool_wear_min) AS tool_wear_min
    FROM industrial.asset_features GROUP BY asset_id
),
axes AS (
    SELECT m.asset_id, v.axis_order, v.axis, v.value
    FROM means m
    CROSS JOIN LATERAL (VALUES (1, 'air_temp_k', m.air_temp_k), (2, 'process_temp_k', m.process_temp_k),
                               (3, 'temp_delta_k', m.temp_delta_k), (4, 'speed_rpm', m.speed_rpm),
                               (5, 'torque_nm', m.torque_nm), (6, 'power_w', m.power_w),
                               (7, 'tool_wear_min', m.tool_wear_min)) AS v(axis_order, axis, value)
),
fleet AS (
    SELECT axis, avg(value) AS fleet_mean, min(value) AS fleet_min, max(value) AS fleet_max FROM axes GROUP BY axis
)
SELECT x.asset_id, x.axis_order, x.axis, x.value AS machine_mean, f.fleet_mean, f.fleet_min, f.fleet_max,
       (x.value - f.fleet_min) / nullif(f.fleet_max - f.fleet_min, 0) AS machine_normalised,
       (f.fleet_mean - f.fleet_min) / nullif(f.fleet_max - f.fleet_min, 0) AS fleet_normalised,
       x.value / nullif(f.fleet_mean, 0) AS ratio_to_fleet
FROM axes x JOIN fleet f USING (axis);

-- KPI of each machine next to its type average, the fleet average and the best machine of its type.
CREATE VIEW machine_reference AS
WITH metrics AS (
    SELECT s.asset_id, s.machine_type, v.metric_order, v.metric, v.value, v.higher_is_better
    FROM machine_summary s
    CROSS JOIN LATERAL (VALUES
        (1, 'oee', s.oee, true), (2, 'availability', s.availability, true),
        (3, 'performance', s.performance, true), (4, 'quality', s.quality, true),
        (5, 'mtbf_hours', s.mtbf_hours::float8, true), (6, 'mttr_minutes', s.mttr_minutes, false),
        (7, 'breakdowns', s.breakdowns::float8, false), (8, 'alerts', s.alerts::float8, false),
        (9, 'downtime_minutes', s.downtime_minutes::float8, false)) AS v(metric_order, metric, value, higher_is_better)
)
SELECT asset_id, machine_type, metric_order, metric, higher_is_better, value AS machine_value,
       avg(value) OVER (PARTITION BY machine_type, metric) AS type_average,
       avg(value) OVER (PARTITION BY metric) AS fleet_average,
       CASE WHEN higher_is_better THEN max(value) OVER (PARTITION BY machine_type, metric)
            ELSE min(value) OVER (PARTITION BY machine_type, metric) END AS best_in_type,
       percent_rank() OVER (PARTITION BY metric ORDER BY CASE WHEN higher_is_better THEN value ELSE -value END
                            NULLS FIRST) AS fleet_percentile
FROM metrics;
