-- KPI views of the plant cockpit in schema industrial_cockpit: OEE at every grain, MTBF/MTTR and segments.
-- OEE = availability x performance x quality, each a ratio of sums, so the product is exact at every grain.
SET search_path TO industrial_cockpit, industrial;

-- Recreate every view on each run; dropping views one by one keeps the schema and its grants.
DO $$
DECLARE v record;
BEGIN
    FOR v IN SELECT viewname FROM pg_views WHERE schemaname = 'industrial_cockpit' LOOP
        EXECUTE format('DROP VIEW IF EXISTS industrial_cockpit.%I CASCADE', v.viewname);
    END LOOP;
END $$;

-- "Now" of the demo is the last record; days are UTC calendar days. alert_risk is the rule set's hit threshold.
CREATE VIEW clock AS
SELECT max(event_time) AS as_of, (max(event_time) AT TIME ZONE 'UTC')::date AS as_of_day,
       min(event_time) AS first_event, (min(event_time) AT TIME ZONE 'UTC')::date AS first_day,
       coalesce((SELECT max(alert_risk) FROM industrial.rule_metrics), 0.7) AS alert_risk
FROM industrial.asset_mapping;

-- One row per machine and hour with the plant hierarchy and the ideal output of the run time.
CREATE VIEW production_facts AS
SELECT p.asset_id, a.line_id, l.site_id, a.machine_type, p.hour_start,
       (p.hour_start AT TIME ZONE 'UTC')::date AS day, p.shift_date, p.shift_code,
       p.planned_minutes, p.downtime_minutes, p.run_minutes, p.produced_units, p.rejected_units, p.scrapped_units,
       p.produced_units - p.rejected_units AS good_units,
       p.run_minutes * p.ideal_units_per_hour / 60.0 AS ideal_units
FROM industrial.production_hours p
JOIN industrial.assets a USING (asset_id)
JOIN industrial.lines l USING (line_id);

-- All OEE grains in one place; the kpi_oee_* views below pick one grain each.
CREATE VIEW oee_rollup AS
WITH sums AS (
    SELECT CASE
               WHEN GROUPING(shift_code) = 0 AND GROUPING(shift_date) = 0 THEN 'site_shift'
               WHEN GROUPING(shift_code) = 0 THEN 'shift'
               WHEN GROUPING(asset_id) = 0 AND GROUPING(day) = 0 THEN 'machine_day'
               WHEN GROUPING(asset_id) = 0 THEN 'machine'
               WHEN GROUPING(line_id) = 0 AND GROUPING(day) = 0 THEN 'line_day'
               WHEN GROUPING(line_id) = 0 THEN 'line'
               WHEN GROUPING(site_id) = 0 AND GROUPING(day) = 0 THEN 'site_day'
               WHEN GROUPING(site_id) = 0 THEN 'site'
               WHEN GROUPING(machine_type) = 0 THEN 'machine_type'
               WHEN GROUPING(day) = 0 THEN 'fleet_day'
               ELSE 'fleet' END AS grain,
           asset_id, line_id, site_id, machine_type, day, shift_date, shift_code,
           sum(planned_minutes) AS planned_minutes, sum(downtime_minutes) AS downtime_minutes,
           sum(run_minutes) AS run_minutes, sum(ideal_units)::float8 AS ideal_units,
           sum(produced_units) AS produced_units, sum(good_units) AS good_units,
           sum(rejected_units) AS rejected_units, sum(scrapped_units) AS scrapped_units
    FROM production_facts
    GROUP BY GROUPING SETS (
        (asset_id, line_id, site_id, machine_type, day), (line_id, site_id, day), (site_id, day), (day),
        (site_id, shift_date, shift_code), (shift_code),
        (asset_id, line_id, site_id, machine_type), (line_id, site_id), (site_id), (machine_type), ())
),
parts AS (
    SELECT s.*,
           s.run_minutes::float8 / nullif(s.planned_minutes, 0) AS availability,
           s.produced_units::float8 / nullif(s.ideal_units, 0) AS performance,
           s.good_units::float8 / nullif(s.produced_units, 0) AS quality,
           (s.produced_units - s.scrapped_units)::float8 / nullif(s.produced_units, 0) AS final_yield
    FROM sums s
)
SELECT p.*, p.quality AS first_pass_yield,
       coalesce(p.availability, 0) * coalesce(p.performance, 0) * coalesce(p.quality, 0) AS oee
FROM parts p;

CREATE VIEW kpi_oee_machine_day AS
SELECT asset_id, line_id, site_id, machine_type, day, planned_minutes, downtime_minutes, run_minutes,
       produced_units, good_units, scrapped_units, availability, performance, quality, first_pass_yield, oee
FROM oee_rollup WHERE grain = 'machine_day';

CREATE VIEW kpi_oee_line_day AS
SELECT line_id, site_id, day, planned_minutes, downtime_minutes, run_minutes, produced_units, good_units,
       scrapped_units, availability, performance, quality, first_pass_yield, oee
FROM oee_rollup WHERE grain = 'line_day';

CREATE VIEW kpi_oee_site_day AS
SELECT site_id, day, planned_minutes, downtime_minutes, run_minutes, produced_units, good_units, scrapped_units,
       availability, performance, quality, first_pass_yield, oee
FROM oee_rollup WHERE grain = 'site_day';

CREATE VIEW kpi_oee_fleet_day AS
SELECT day, planned_minutes, downtime_minutes, run_minutes, produced_units, good_units, scrapped_units,
       availability, performance, quality, first_pass_yield, oee
FROM oee_rollup WHERE grain = 'fleet_day';

-- One row per site and shift worked, with the shift lead on duty.
CREATE VIEW kpi_oee_site_shift AS
SELECT r.site_id, r.shift_date, r.shift_code, lead.crew, lead.person_id AS shift_lead_id, p.name AS shift_lead,
       r.planned_minutes, r.downtime_minutes, r.run_minutes, r.produced_units, r.good_units, r.availability,
       r.performance, r.quality, r.first_pass_yield, r.oee
FROM oee_rollup r
LEFT JOIN industrial.shift_roster lead ON lead.site_id = r.site_id AND lead.shift_date = r.shift_date
     AND lead.shift_code = r.shift_code AND lead.role = 'shift_lead'
LEFT JOIN industrial.people p ON p.person_id = lead.person_id
WHERE r.grain = 'site_shift';

-- Early, late and night shift compared over the whole period and all sites.
CREATE VIEW kpi_oee_by_shift AS
SELECT r.shift_code, s.name AS shift_name, s.starts_at, r.planned_minutes, r.downtime_minutes, r.run_minutes,
       r.produced_units, r.good_units, r.availability, r.performance, r.quality, r.first_pass_yield, r.oee
FROM oee_rollup r JOIN industrial.shifts s USING (shift_code)
WHERE r.grain = 'shift';

CREATE VIEW kpi_oee_machine AS
SELECT asset_id, line_id, site_id, machine_type, planned_minutes, downtime_minutes, run_minutes, produced_units,
       good_units, scrapped_units, availability, performance, quality, first_pass_yield, final_yield, oee
FROM oee_rollup WHERE grain = 'machine';

-- Per machine totals that the reliability, segment and Machine 360 views share.
-- A breakdown is one failure record (it may carry several modes); repair time is its whole downtime interval.
CREATE VIEW machine_totals AS
WITH breakdowns AS (
    SELECT asset_id, count(*) AS breakdowns,
           sum(extract(epoch FROM ended_at - started_at) / 60)::float8 AS repair_minutes
    FROM industrial.downtime_events WHERE reason = 'failure' GROUP BY asset_id
),
records AS (
    SELECT asset_id, count(*) AS records, min(product_type) AS product_type
    FROM industrial.asset_mapping GROUP BY asset_id
),
failure_rows AS (SELECT asset_id, count(*) AS failures FROM industrial.failures GROUP BY asset_id),
alert_rows AS (SELECT asset_id, count(*) AS alerts FROM industrial.alerts GROUP BY asset_id)
SELECT a.asset_id, a.name, a.line_id, l.site_id, a.machine_type, r.product_type, r.records,
       o.planned_minutes, o.downtime_minutes, o.run_minutes, o.ideal_units, o.produced_units, o.good_units,
       o.scrapped_units, coalesce(b.breakdowns, 0) AS breakdowns, coalesce(b.repair_minutes, 0) AS repair_minutes,
       coalesce(f.failures, 0) AS failures, coalesce(al.alerts, 0) AS alerts
FROM industrial.assets a
JOIN industrial.lines l USING (line_id)
JOIN records r USING (asset_id)
JOIN oee_rollup o ON o.grain = 'machine' AND o.asset_id = a.asset_id
LEFT JOIN breakdowns b ON b.asset_id = a.asset_id
LEFT JOIN failure_rows f ON f.asset_id = a.asset_id
LEFT JOIN alert_rows al ON al.asset_id = a.asset_id;

-- MTBF = run time per breakdown; MTTR = repair minutes per breakdown. Without breakdowns both are NULL.
CREATE VIEW kpi_reliability_machine AS
SELECT asset_id, line_id, site_id, machine_type, breakdowns, failures, round(run_minutes / 60.0, 2) AS run_hours,
       run_minutes / 60.0 / nullif(breakdowns, 0) AS mtbf_hours, repair_minutes / nullif(breakdowns, 0) AS mttr_minutes,
       run_minutes::float8 / nullif(planned_minutes, 0) AS availability
FROM machine_totals;

CREATE VIEW kpi_reliability_type AS
SELECT coalesce(machine_type, 'all') AS machine_type, count(*) AS machines, sum(breakdowns) AS breakdowns,
       sum(failures) AS failures, round(sum(run_minutes) / 60.0, 2) AS run_hours,
       sum(run_minutes) / 60.0 / nullif(sum(breakdowns), 0) AS mtbf_hours,
       sum(repair_minutes) / nullif(sum(breakdowns), 0) AS mttr_minutes,
       sum(run_minutes)::float8 / nullif(sum(planned_minutes), 0) AS availability
FROM machine_totals
GROUP BY GROUPING SETS ((machine_type), ())
ORDER BY machine_type;

-- Segment tables for the Segments tab; product type equals machine type by mapping rule step 2.
CREATE VIEW segments AS
WITH grouped AS (
    SELECT 'site' AS segment_kind, t.site_id AS segment_id, s.name AS label, t.*
    FROM machine_totals t JOIN industrial.sites s USING (site_id)
    UNION ALL
    SELECT 'line', t.line_id, l.name, t.* FROM machine_totals t JOIN industrial.lines l USING (line_id)
    UNION ALL
    SELECT 'machine_type', t.machine_type, 'Type ' || t.machine_type, t.* FROM machine_totals t
    UNION ALL
    SELECT 'product_type', t.product_type, 'Product ' || t.product_type, t.* FROM machine_totals t
)
SELECT segment_kind, segment_id, label, machines, records, breakdowns, failures, alerts, downtime_minutes,
       produced_units, availability, performance, quality,
       coalesce(availability, 0) * coalesce(performance, 0) * coalesce(quality, 0) AS oee,
       run_minutes / 60.0 / nullif(breakdowns, 0) AS mtbf_hours, repair_minutes / nullif(breakdowns, 0) AS mttr_minutes,
       1000.0 * failures / nullif(records, 0) AS failures_per_1000_records
FROM (
    SELECT segment_kind, segment_id, min(label) AS label, count(*) AS machines, sum(records) AS records,
           sum(breakdowns) AS breakdowns, sum(failures) AS failures, sum(alerts) AS alerts,
           sum(downtime_minutes) AS downtime_minutes, sum(produced_units) AS produced_units,
           sum(run_minutes) AS run_minutes, sum(repair_minutes) AS repair_minutes,
           sum(run_minutes)::float8 / nullif(sum(planned_minutes), 0) AS availability,
           sum(produced_units)::float8 / nullif(sum(ideal_units), 0) AS performance,
           sum(good_units)::float8 / nullif(sum(produced_units), 0) AS quality
    FROM grouped GROUP BY segment_kind, segment_id
) totals;

CREATE VIEW segment_site AS SELECT * FROM segments WHERE segment_kind = 'site';
CREATE VIEW segment_line AS SELECT * FROM segments WHERE segment_kind = 'line';
CREATE VIEW segment_machine_type AS SELECT * FROM segments WHERE segment_kind = 'machine_type';
CREATE VIEW segment_product_type AS SELECT * FROM segments WHERE segment_kind = 'product_type';

-- Downtime minutes per day, machine and reason (failure modes kept apart).
CREATE VIEW downtime_by_reason_day AS
SELECT (h.hour_start AT TIME ZONE 'UTC')::date AS day, l.site_id, a.line_id, h.asset_id, h.reason, h.failure_mode,
       sum(h.minutes) AS minutes, count(DISTINCT h.downtime_event_id) AS events
FROM industrial.hourly_downtime h
JOIN industrial.assets a USING (asset_id)
JOIN industrial.lines l USING (line_id)
GROUP BY 1, 2, 3, 4, 5, 6;
