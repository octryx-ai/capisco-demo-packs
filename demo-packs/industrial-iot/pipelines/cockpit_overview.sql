-- Cockpit and Maintenance tab views: daily activity, week over week, failure flow, alert heatmap, funnel, backlog.
-- Runs after cockpit_kpis.sql, which drops and recreates the schema's views.
SET search_path TO industrial_cockpit, industrial;

CREATE VIEW daily_activity AS
WITH days AS (SELECT generate_series(first_day, as_of_day, interval '1 day')::date AS day FROM clock),
records AS (
    SELECT (event_time AT TIME ZONE 'UTC')::date AS day, count(*) AS records,
           count(*) FILTER (WHERE cardinality(anomaly_flags) > 0) AS anomaly_records
    FROM industrial.asset_features GROUP BY 1
),
measured AS (SELECT (event_time AT TIME ZONE 'UTC')::date AS day, count(*) AS measurements
             FROM industrial.measurements GROUP BY 1),
failed AS (SELECT (event_time AT TIME ZONE 'UTC')::date AS day, count(*) AS failures,
                  count(DISTINCT record_id) AS breakdowns
           FROM industrial.failures GROUP BY 1),
alerted AS (SELECT (first_seen AT TIME ZONE 'UTC')::date AS day, count(*) AS alerts,
                   count(*) FILTER (WHERE severity = 'high') AS high_alerts
            FROM industrial.alerts GROUP BY 1),
hits AS (SELECT (r.event_time AT TIME ZONE 'UTC')::date AS day, count(*) AS rule_hits
         FROM industrial.risk_scores r CROSS JOIN clock c WHERE r.risk >= c.alert_risk GROUP BY 1),
ordered AS (SELECT (created_at AT TIME ZONE 'UTC')::date AS day, count(*) AS work_orders_created,
                   count(*) FILTER (WHERE origin = 'rule') AS work_orders_proposed
            FROM industrial.work_orders GROUP BY 1)
SELECT d.day, extract(isodow FROM d.day)::int AS weekday, to_char(d.day, 'Dy') AS weekday_name,
       coalesce(m.measurements, 0) AS measurements, coalesce(r.records, 0) AS records,
       coalesce(r.anomaly_records, 0) AS anomaly_records, coalesce(h.rule_hits, 0) AS rule_hits,
       coalesce(a.alerts, 0) AS alerts, coalesce(a.high_alerts, 0) AS high_alerts,
       coalesce(f.failures, 0) AS failures, coalesce(f.breakdowns, 0) AS breakdowns,
       coalesce(o.work_orders_created, 0) AS work_orders_created,
       coalesce(o.work_orders_proposed, 0) AS work_orders_proposed,
       coalesce(k.downtime_minutes, 0) AS downtime_minutes, k.availability, k.oee
FROM days d
LEFT JOIN measured m USING (day)
LEFT JOIN records r USING (day)
LEFT JOIN hits h USING (day)
LEFT JOIN alerted a USING (day)
LEFT JOIN failed f USING (day)
LEFT JOIN ordered o USING (day)
LEFT JOIN kpi_oee_fleet_day k USING (day);

-- The last seven days next to the same weekday one week earlier.
CREATE VIEW week_over_week AS
SELECT cur.day, cur.weekday, cur.weekday_name, prev.day AS previous_day,
       cur.measurements, prev.measurements AS measurements_previous,
       cur.failures, prev.failures AS failures_previous,
       cur.alerts, prev.alerts AS alerts_previous,
       cur.downtime_minutes, prev.downtime_minutes AS downtime_minutes_previous,
       cur.oee, prev.oee AS oee_previous
FROM daily_activity cur
JOIN daily_activity prev ON prev.day = cur.day - 7
CROSS JOIN clock c
WHERE cur.day > c.as_of_day - 7;

-- This week against the previous week as KPI tiles; OEE is recomputed from the sums of each week.
CREATE VIEW week_over_week_totals AS
WITH weeks AS (
    SELECT CASE WHEN p.day > c.as_of_day - 7 THEN 'this_week' ELSE 'previous_week' END AS week,
           sum(p.run_minutes)::float8 / nullif(sum(p.planned_minutes), 0)
           * sum(p.produced_units)::float8 / nullif(sum(p.ideal_units), 0)
           * sum(p.good_units)::float8 / nullif(sum(p.produced_units), 0) AS oee
    FROM production_facts p CROSS JOIN clock c
    WHERE p.day > c.as_of_day - 14 AND p.day <= c.as_of_day
    GROUP BY 1
),
totals AS (
    SELECT sum(measurements) AS m1, sum(measurements_previous) AS m0, sum(failures) AS f1,
           sum(failures_previous) AS f0, sum(alerts) AS a1, sum(alerts_previous) AS a0,
           sum(downtime_minutes) AS d1, sum(downtime_minutes_previous) AS d0
    FROM week_over_week
)
SELECT v.metric_order, v.metric, v.this_week, v.previous_week, v.this_week - v.previous_week AS change,
       (v.this_week - v.previous_week) / nullif(v.previous_week, 0) AS change_ratio
FROM totals t
CROSS JOIN LATERAL (VALUES
    (1, 'measurements', t.m1::float8, t.m0::float8),
    (2, 'failures', t.f1::float8, t.f0::float8),
    (3, 'alerts', t.a1::float8, t.a0::float8),
    (4, 'downtime_minutes', t.d1::float8, t.d0::float8),
    (5, 'oee', (SELECT oee FROM weeks WHERE week = 'this_week'), (SELECT oee FROM weeks WHERE week = 'previous_week'))
) AS v(metric_order, metric, this_week, previous_week);

-- Sankey links site -> line -> machine type -> failure mode, counted in failure rows.
CREATE VIEW failure_flow AS
WITH f AS (
    SELECT s.name AS site, l.name AS line, 'Type ' || a.machine_type AS machine_type, f.failure_type
    FROM industrial.failures f
    JOIN industrial.assets a USING (asset_id)
    JOIN industrial.lines l USING (line_id)
    JOIN industrial.sites s ON s.site_id = l.site_id
)
SELECT 1 AS step, site AS source, line AS target, count(*) AS value FROM f GROUP BY site, line
UNION ALL
SELECT 2, line, machine_type, count(*) FROM f GROUP BY line, machine_type
UNION ALL
SELECT 3, machine_type, failure_type, count(*) FROM f GROUP BY machine_type, failure_type
ORDER BY step, source, target;

-- Alerts by weekday (1 = Monday) and hour of their first hit, with zeros for empty cells.
CREATE VIEW alerts_weekday_hour AS
WITH grid AS (SELECT d AS weekday, h AS hour FROM generate_series(1, 7) d CROSS JOIN generate_series(0, 23) h),
counted AS (
    SELECT extract(isodow FROM first_seen AT TIME ZONE 'UTC')::int AS weekday,
           extract(hour FROM first_seen AT TIME ZONE 'UTC')::int AS hour,
           count(*) AS alerts, count(*) FILTER (WHERE severity = 'high') AS high_alerts
    FROM industrial.alerts GROUP BY 1, 2
)
SELECT g.weekday, (ARRAY['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'])[g.weekday] AS weekday_name, g.hour,
       coalesce(c.alerts, 0) AS alerts, coalesce(c.high_alerts, 0) AS high_alerts
FROM grid g LEFT JOIN counted c USING (weekday, hour);

-- Anomalies (rule hits) -> alerts -> proposed -> approved -> done; each stage is a subset of the one before.
CREATE VIEW alert_funnel AS
WITH rule_orders AS (SELECT status FROM industrial.work_orders WHERE origin = 'rule'),
stages AS (
    SELECT 1 AS stage_order, 'anomalies' AS stage, 'Rule hits (risk at or above the alert threshold)' AS label,
           (SELECT count(*) FROM industrial.risk_scores r CROSS JOIN clock c WHERE r.risk >= c.alert_risk) AS items
    UNION ALL SELECT 2, 'alerts', 'Alerts (hits folded per rule and machine)', (SELECT count(*) FROM industrial.alerts)
    UNION ALL SELECT 3, 'proposed', 'Work orders proposed by rules', (SELECT count(*) FROM rule_orders)
    UNION ALL SELECT 4, 'approved', 'Approved by a person',
              (SELECT count(*) FROM rule_orders WHERE status IN ('approved', 'completed'))
    UNION ALL SELECT 5, 'done', 'Work carried out', (SELECT count(*) FROM rule_orders WHERE status = 'completed')
)
SELECT stage_order, stage, label, items,
       items::float8 / nullif(lag(items) OVER (ORDER BY stage_order), 0) AS share_of_previous,
       items::float8 / nullif(first_value(items) OVER (ORDER BY stage_order), 0) AS share_of_first
FROM stages;

-- Open work orders created up to the end of the data, by age and status, with zeros for empty cells.
CREATE VIEW backlog_heatmap AS
WITH buckets (bucket_order, age_bucket, from_days, to_days) AS (
    VALUES (1, '< 1 d', 0, 1), (2, '1-3 d', 1, 3), (3, '3-7 d', 3, 7), (4, '7-14 d', 7, 14), (5, '> 14 d', 14, NULL)
),
statuses (status_order, status) AS (VALUES (1, 'proposed'), (2, 'approved'), (3, 'planned'), (4, 'in_progress')),
open_orders AS (
    SELECT w.status, extract(epoch FROM c.as_of - w.created_at) / 86400 AS age_days
    FROM industrial.work_orders w CROSS JOIN clock c
    WHERE w.created_at <= c.as_of AND w.status IN ('proposed', 'approved', 'planned', 'in_progress')
)
SELECT b.bucket_order, b.age_bucket, s.status_order, s.status, count(o.status) AS work_orders
FROM buckets b
CROSS JOIN statuses s
LEFT JOIN open_orders o ON o.status = s.status AND o.age_days >= b.from_days
     AND (b.to_days IS NULL OR o.age_days < b.to_days)
GROUP BY b.bucket_order, b.age_bucket, s.status_order, s.status;

CREATE VIEW backlog_age AS
SELECT w.status, count(*) AS open_work_orders,
       round(avg(extract(epoch FROM c.as_of - w.created_at) / 3600)::numeric, 1) AS avg_age_hours,
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM c.as_of - w.created_at) / 3600))::numeric,
             1) AS median_age_hours,
       round(max(extract(epoch FROM c.as_of - w.created_at) / 3600)::numeric, 1) AS max_age_hours,
       min(w.created_at) AS oldest_created_at
FROM industrial.work_orders w CROSS JOIN clock c
WHERE w.created_at <= c.as_of AND w.status IN ('proposed', 'approved', 'planned', 'in_progress')
GROUP BY w.status;

-- Work orders per creation day by their current status and origin.
CREATE VIEW work_orders_daily AS
SELECT (w.created_at AT TIME ZONE 'UTC')::date AS day, w.status, w.origin, count(*) AS work_orders
FROM industrial.work_orders w CROSS JOIN clock c
WHERE w.created_at <= c.as_of
GROUP BY 1, 2, 3;

-- Decisions per person; live approvals made in Capisco count through work_orders.approved_by.
CREATE VIEW approvals_by_technician AS
WITH decisions AS (
    SELECT decided_by AS person_id, decision, lead_time_hours::float8 AS lead_time_hours
    FROM industrial.work_order_decisions
    UNION ALL
    SELECT w.approved_by, 'approved', NULL
    FROM industrial.work_orders w
    WHERE w.origin = 'rule' AND w.approved_by IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM industrial.work_order_decisions d WHERE d.work_order_id = w.work_order_id)
)
SELECT d.person_id, coalesce(p.name, d.person_id) AS name, p.role, p.site_id,
       count(*) FILTER (WHERE d.decision = 'approved') AS approved,
       count(*) FILTER (WHERE d.decision = 'rejected') AS rejected, count(*) AS decisions,
       round(avg(d.lead_time_hours)::numeric, 2) AS avg_lead_time_hours,
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY d.lead_time_hours))::numeric, 2) AS median_lead_time_hours
FROM decisions d LEFT JOIN industrial.people p USING (person_id)
GROUP BY d.person_id, p.name, p.role, p.site_id;
