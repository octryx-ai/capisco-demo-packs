-- Health tab views: risk per record, risk treemap, health heatmap, machine state timeline and risk histogram.
-- Health bands match the Capisco pages: high from risk 0.7, elevated from 0.4.
SET search_path TO industrial_cockpit, industrial;

-- Highest risk of any rule and of the failure rules on each record; records without a score have risk 0.
CREATE VIEW record_risk AS
SELECT f.record_id, f.asset_id, f.event_time, f.machine_type,
       coalesce(max(r.risk), 0) AS max_risk,
       coalesce(max(r.risk) FILTER (WHERE r.failure_mode IS NOT NULL), 0) AS failure_risk
FROM industrial.asset_features f
LEFT JOIN industrial.risk_scores r USING (record_id)
GROUP BY f.record_id, f.asset_id, f.event_time, f.machine_type;

-- Treemap nodes site -> line -> machine. Size is alerts in the last 7 days plus one; colour is the current risk.
CREATE VIEW risk_treemap AS
WITH latest AS (
    SELECT DISTINCT ON (asset_id) asset_id, max_risk FROM record_risk ORDER BY asset_id, event_time DESC
),
recent_alerts AS (
    SELECT a.asset_id, count(*) AS alerts
    FROM industrial.alerts a CROSS JOIN clock c WHERE a.last_seen > c.as_of - interval '7 days' GROUP BY a.asset_id
),
machines AS (
    SELECT a.asset_id, a.name, a.line_id, l.site_id, coalesce(lt.max_risk, 0) AS current_risk,
           coalesce(ra.alerts, 0) AS alerts_7d
    FROM industrial.assets a
    JOIN industrial.lines l USING (line_id)
    LEFT JOIN latest lt ON lt.asset_id = a.asset_id
    LEFT JOIN recent_alerts ra ON ra.asset_id = a.asset_id
),
nodes AS (
    SELECT 3 AS level, 'machine' AS node_kind, asset_id AS node_id, line_id AS parent_id, name AS label, 1 AS machines,
           alerts_7d, current_risk, current_risk::float8 AS mean_risk, alerts_7d + 1 AS size_value
    FROM machines
    UNION ALL
    SELECT 2, 'line', m.line_id, min(m.site_id), min(l.name), count(*), sum(m.alerts_7d), max(m.current_risk),
           avg(m.current_risk)::float8, sum(m.alerts_7d + 1)
    FROM machines m JOIN industrial.lines l USING (line_id) GROUP BY m.line_id
    UNION ALL
    SELECT 1, 'site', m.site_id, NULL, min(s.name), count(*), sum(m.alerts_7d), max(m.current_risk),
           avg(m.current_risk)::float8, sum(m.alerts_7d + 1)
    FROM machines m JOIN industrial.sites s USING (site_id) GROUP BY m.site_id
)
SELECT n.*, CASE WHEN current_risk >= 0.7 THEN 'high' WHEN current_risk >= 0.4 THEN 'elevated'
                 ELSE 'normal' END AS health_band
FROM nodes n;

-- Machine x day: health index = 100 x (1 - highest failure-rule risk of the day) x availability of the day.
CREATE VIEW health_heatmap AS
WITH days AS (SELECT generate_series(first_day, as_of_day, interval '1 day')::date AS day FROM clock),
daily_risk AS (
    SELECT asset_id, (event_time AT TIME ZONE 'UTC')::date AS day, max(failure_risk) AS failure_risk,
           max(max_risk) AS max_risk
    FROM record_risk GROUP BY 1, 2
),
daily_failures AS (
    SELECT asset_id, (event_time AT TIME ZONE 'UTC')::date AS day, count(*) AS failures
    FROM industrial.failures GROUP BY 1, 2
)
SELECT a.asset_id, a.line_id, d.day, coalesce(r.failure_risk, 0) AS failure_risk, coalesce(r.max_risk, 0) AS max_risk,
       coalesce(f.failures, 0) AS failures, coalesce(o.downtime_minutes, 0) AS downtime_minutes, o.availability,
       round((100 * (1 - coalesce(r.failure_risk, 0)) * coalesce(o.availability, 1))::numeric, 1) AS health_index
FROM industrial.assets a
CROSS JOIN days d
LEFT JOIN daily_risk r ON r.asset_id = a.asset_id AND r.day = d.day
LEFT JOIN daily_failures f ON f.asset_id = a.asset_id AND f.day = d.day
LEFT JOIN kpi_oee_machine_day o ON o.asset_id = a.asset_id AND o.day = d.day;

-- Intervals of one state per machine, built hour by hour: 'down' when failure or maintenance downtime takes
-- at least 30 minutes of the hour, otherwise the band of the latest record's risk at the end of the hour.
CREATE VIEW machine_state_timeline AS
WITH down AS (
    SELECT asset_id, hour_start, sum(minutes) AS minutes
    FROM industrial.hourly_downtime WHERE reason IN ('failure', 'planned_maintenance') GROUP BY 1, 2
),
points AS (
    SELECT asset_id, event_time AS t, 0 AS is_hour, max_risk AS risk, NULL::timestamptz AS hour_start
    FROM record_risk
    UNION ALL
    SELECT asset_id, hour_start + interval '1 hour', 1, NULL, hour_start FROM industrial.production_hours
),
grouped AS (SELECT p.*, count(risk) OVER (PARTITION BY asset_id ORDER BY t, is_hour) AS record_group FROM points p),
carried AS (SELECT g.*, max(risk) OVER (PARTITION BY asset_id, record_group) AS carried_risk FROM grouped g),
states AS (
    SELECT c.asset_id, c.hour_start, coalesce(c.carried_risk, 0) AS risk,
           CASE WHEN coalesce(d.minutes, 0) >= 30 THEN 'down'
                WHEN coalesce(c.carried_risk, 0) >= 0.7 THEN 'high'
                WHEN coalesce(c.carried_risk, 0) >= 0.4 THEN 'elevated'
                ELSE 'normal' END AS state
    FROM carried c LEFT JOIN down d ON d.asset_id = c.asset_id AND d.hour_start = c.hour_start
    WHERE c.is_hour = 1
),
islands AS (
    SELECT s.*, row_number() OVER (PARTITION BY asset_id ORDER BY hour_start)
                - row_number() OVER (PARTITION BY asset_id, state ORDER BY hour_start) AS island
    FROM states s
)
SELECT asset_id, state, min(hour_start) AS started_at, max(hour_start) + interval '1 hour' AS ended_at,
       count(*) AS hours, max(risk) AS peak_risk
FROM islands
GROUP BY asset_id, state, island;

-- Records per risk bucket of width 0.1 for each rule and for the best failure rule; failed = a matching label.
CREATE VIEW risk_histogram AS
WITH rules AS (
    SELECT DISTINCT rule_id, failure_mode FROM industrial.risk_scores
    UNION ALL SELECT 'ANY-FAILURE-RULE', 'ANY'
),
labels AS (
    SELECT record_id, failure_type AS mode FROM industrial.failures
    UNION SELECT record_id, 'ANY' FROM industrial.failures
),
scored AS (
    SELECT u.rule_id, u.failure_mode, m.record_id,
           CASE WHEN u.rule_id = 'ANY-FAILURE-RULE' THEN rr.failure_risk ELSE coalesce(s.risk, 0) END AS risk
    FROM rules u
    CROSS JOIN industrial.asset_mapping m
    LEFT JOIN industrial.risk_scores s ON s.rule_id = u.rule_id AND s.record_id = m.record_id
    LEFT JOIN record_risk rr ON u.rule_id = 'ANY-FAILURE-RULE' AND rr.record_id = m.record_id
)
SELECT s.rule_id, s.failure_mode, least(floor(s.risk * 10), 9)::int AS bucket,
       least(floor(s.risk * 10), 9) / 10.0 AS bucket_from, (least(floor(s.risk * 10), 9) + 1) / 10.0 AS bucket_to,
       count(*) AS records,
       count(l.record_id) AS failed_records
FROM scored s
LEFT JOIN labels l ON l.record_id = s.record_id AND l.mode = coalesce(s.failure_mode, 'ANY')
GROUP BY 1, 2, 3, 4, 5;
