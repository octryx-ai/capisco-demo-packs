-- Validation queries for a loaded industrial-iot pack; every check row should show ok = true.
-- Expects the full quickstart order: load, features, rules, operations, cockpit.
SET search_path TO industrial;

SELECT table_name, row_count FROM (
    SELECT 1 AS ord, 'sites' AS table_name, count(*) AS row_count FROM sites
    UNION ALL SELECT 2, 'lines', count(*) FROM lines
    UNION ALL SELECT 3, 'assets', count(*) FROM assets
    UNION ALL SELECT 4, 'sensors', count(*) FROM sensors
    UNION ALL SELECT 5, 'asset_mapping', count(*) FROM asset_mapping
    UNION ALL SELECT 6, 'measurements', count(*) FROM measurements
    UNION ALL SELECT 7, 'failures', count(*) FROM failures
    UNION ALL SELECT 8, 'asset_features', count(*) FROM asset_features
    UNION ALL SELECT 9, 'risk_scores', count(*) FROM risk_scores
    UNION ALL SELECT 10, 'alerts', count(*) FROM alerts
    UNION ALL SELECT 11, 'work_orders', count(*) FROM work_orders
    UNION ALL SELECT 12, 'maintenance_events', count(*) FROM maintenance_events
    UNION ALL SELECT 13, 'rule_metrics', count(*) FROM rule_metrics
    UNION ALL SELECT 14, 'measurements_stream', count(*) FROM measurements_stream
    UNION ALL SELECT 15, 'shifts', count(*) FROM shifts
    UNION ALL SELECT 16, 'people', count(*) FROM people
    UNION ALL SELECT 17, 'site_assignments', count(*) FROM site_assignments
    UNION ALL SELECT 18, 'shift_roster', count(*) FROM shift_roster
    UNION ALL SELECT 19, 'work_order_decisions', count(*) FROM work_order_decisions
    UNION ALL SELECT 20, 'downtime_events', count(*) FROM downtime_events
    UNION ALL SELECT 21, 'hourly_downtime', count(*) FROM hourly_downtime
    UNION ALL SELECT 22, 'production_hours', count(*) FROM production_hours
) counts ORDER BY ord;

SELECT 'every mapped record has five measurements' AS check_name,
       bool_and(n = 5) AS ok
FROM (SELECT am.record_id, count(m.measurement_id) AS n
      FROM asset_mapping am LEFT JOIN measurements m USING (record_id) GROUP BY am.record_id) per_record
UNION ALL
SELECT 'measurements sit on the mapped machine and time',
       count(*) FILTER (WHERE s.asset_id <> am.asset_id OR m.event_time <> am.event_time) = 0
FROM measurements m JOIN sensors s USING (sensor_id) JOIN asset_mapping am USING (record_id)
UNION ALL
SELECT 'product type equals machine type',
       count(*) FILTER (WHERE am.product_type <> a.machine_type) = 0
FROM asset_mapping am JOIN assets a USING (asset_id)
UNION ALL
SELECT 'every mapping row is labelled synthetic', bool_and(is_synthetic_mapping) FROM asset_mapping
UNION ALL
SELECT 'one source dataset per load', count(DISTINCT source_dataset) = 1 FROM asset_mapping
UNION ALL
SELECT 'failures sit on the mapped machine and time',
       count(*) FILTER (WHERE f.asset_id <> am.asset_id OR f.event_time <> am.event_time) = 0
FROM failures f JOIN asset_mapping am USING (record_id)
UNION ALL
SELECT 'every record has features', (SELECT count(*) FROM asset_features) = (SELECT count(*) FROM asset_mapping)
UNION ALL
SELECT 'risk scores lie in (0, 1] and carry evidence',
       count(*) FILTER (WHERE risk <= 0 OR risk > 1 OR evidence = '{}'::jsonb) = 0
FROM risk_scores
UNION ALL
SELECT 'every alert has evidence and at least one score',
       count(*) FILTER (WHERE evidence = '{}'::jsonb
                        OR NOT EXISTS (SELECT 1 FROM risk_scores r WHERE r.alert_id = a.alert_id)) = 0
FROM alerts a
UNION ALL
SELECT 'rule work orders need approval; approved and completed ones name their approver',
       count(*) FILTER (WHERE origin = 'rule' AND (NOT needs_approval OR alert_id IS NULL
                        OR status NOT IN ('proposed', 'approved', 'rejected', 'completed')
                        OR (status IN ('approved', 'completed') AND approved_by IS NULL))) = 0
FROM work_orders
UNION ALL
SELECT 'maintenance events belong to completed work orders or to repairs still running',
       count(*) FILTER (WHERE NOT (w.status = 'completed' OR (w.status = 'in_progress' AND w.kind = 'repair'))) = 0
FROM maintenance_events e JOIN work_orders w USING (work_order_id)
UNION ALL
SELECT 'every failure record caused exactly one repair',
       (SELECT count(DISTINCT record_id) FROM failures)
       = (SELECT count(*) FROM maintenance_events WHERE failure_record_id IS NOT NULL)
UNION ALL
SELECT 'hourly downtime adds up to production_hours.downtime_minutes',
       count(*) FILTER (WHERE p.downtime_minutes <> coalesce(h.minutes, 0)) = 0
FROM production_hours p
LEFT JOIN (SELECT asset_id, hour_start, sum(minutes) AS minutes FROM hourly_downtime GROUP BY 1, 2) h
     USING (asset_id, hour_start)
UNION ALL
SELECT 'downtime minutes lie inside their event',
       count(*) FILTER (WHERE e.started_at >= h.hour_start + interval '1 hour'
                        OR e.ended_at <= h.hour_start) = 0
FROM hourly_downtime h JOIN downtime_events e USING (downtime_event_id)
UNION ALL
SELECT 'failure downtime starts at a failure of the same machine',
       count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM failures f WHERE f.record_id = e.failure_record_id
                                          AND f.asset_id = e.asset_id AND f.event_time = e.started_at)) = 0
FROM downtime_events e WHERE e.reason = 'failure'
UNION ALL
SELECT 'every roster shift has one shift lead and a technician',
       bool_and(leads = 1 AND technicians >= 1)
FROM (SELECT count(*) FILTER (WHERE role = 'shift_lead') AS leads,
             count(*) FILTER (WHERE role = 'technician') AS technicians
      FROM shift_roster GROUP BY site_id, shift_date, shift_code) per_shift;

SELECT source_dataset, mapping_rule, count(*) AS records, min(event_time) AS first_event,
       max(event_time) AS last_event, count(DISTINCT asset_id) AS machines
FROM asset_mapping GROUP BY source_dataset, mapping_rule;

SELECT failure_type, count(*) AS failures,
       count(*) FILTER (WHERE EXISTS (
           SELECT 1 FROM risk_scores r
           WHERE r.record_id = f.record_id AND r.failure_mode IS NOT NULL
             AND r.risk >= (SELECT max(alert_risk) FROM rule_metrics))) AS caught_by_any_failure_rule
FROM failures f GROUP BY failure_type ORDER BY failure_type;

SELECT rule_id, severity, count(*) AS alerts, sum(hit_count) AS hits, max(max_risk) AS peak_risk
FROM alerts GROUP BY rule_id, severity ORDER BY rule_id;

SELECT origin, status, count(*) AS work_orders FROM work_orders GROUP BY origin, status ORDER BY origin, status;

SELECT rule_id, failure_mode, split, records, true_positives AS tp, false_positives AS fp,
       false_negatives AS fn, precision, recall
FROM rule_metrics ORDER BY rule_id, split;

SELECT stage_order, stage, items FROM industrial_cockpit.alert_funnel ORDER BY stage_order;

SELECT grain, coalesce(shift_code, 'all') AS shift_code, round(oee::numeric, 3) AS oee, round(availability::numeric, 3) AS availability,
       round(performance::numeric, 3) AS performance, round(quality::numeric, 3) AS quality
FROM industrial_cockpit.oee_rollup WHERE grain IN ('fleet', 'shift') ORDER BY grain, shift_code;

SELECT machine_type, breakdowns, round(mtbf_hours::numeric, 1) AS mtbf_hours,
       round(mttr_minutes::numeric, 1) AS mttr_minutes
FROM industrial_cockpit.kpi_reliability_type ORDER BY machine_type;
