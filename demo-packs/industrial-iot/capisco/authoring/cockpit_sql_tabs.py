"""SQL of the cockpit's Cockpit charts and its Health, Failures, Rule quality, Maintenance and Segments tabs."""
from __future__ import annotations

from cockpit_sql import (AS_OF_DAY, DAYS, FLEET, LAST_WEEK, MACHINES, PERIOD, PERIOD_DAYS, SCOPED_DAYS, SUMMARY,
                         THIS_WEEK, in_period, last_week, scope, this_week)

MODE_NAMES = (("TWF", "Tool wear"), ("HDF", "Heat dissipation"), ("PWF", "Power"), ("OSF", "Overstrain"),
              ("RNF", "Random"))
MODE_LABEL = "CASE {col} " + " ".join(f"WHEN '{c}' THEN '{c} {n.lower()}'" for c, n in MODE_NAMES) + " ELSE {col} END"
PERIOD_START = f"({AS_OF_DAY} - {PERIOD} + 1)::timestamptz"
SCOPED_MACHINES = f"(SELECT * FROM {MACHINES} m WHERE {scope('m')})"


def utc_day(column: str) -> str:
    return f"({column} AT TIME ZONE 'UTC')::date"


def mode_label(column: str) -> str:
    return MODE_LABEL.format(col=column)


# --- Cockpit tab ---
FAILURE_FLOW = f"""WITH f AS (
    SELECT s.name AS site, m.line_id || ' ' || l.process AS line, 'Type ' || m.machine_type AS machine_type,
           {mode_label('f.failure_type')} AS mode
    FROM industrial.failures f JOIN {SCOPED_MACHINES} m USING (asset_id)
    JOIN industrial.lines l ON l.line_id = m.line_id JOIN industrial.sites s ON s.site_id = m.site_id
    WHERE {in_period(utc_day('f.event_time'))}
)
SELECT site AS source, line AS target, count(*)::int AS value FROM f GROUP BY 1, 2
UNION ALL SELECT line, machine_type, count(*)::int FROM f GROUP BY 1, 2
UNION ALL SELECT machine_type, mode, count(*)::int FROM f GROUP BY 1, 2
ORDER BY 1, 2"""

ALERT_HOURS = f"""WITH grid AS (SELECT d AS weekday, h AS hour FROM generate_series(1, 7) d CROSS JOIN generate_series(0, 23) h),
counted AS (
    SELECT extract(isodow FROM al.first_seen AT TIME ZONE 'UTC')::int AS weekday,
           extract(hour FROM al.first_seen AT TIME ZONE 'UTC')::int AS hour, count(*) AS alerts
    FROM industrial.alerts al JOIN {SCOPED_MACHINES} m USING (asset_id)
    WHERE {in_period(utc_day('al.first_seen'))} GROUP BY 1, 2
)
SELECT g.weekday, (ARRAY['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'])[g.weekday] AS weekday_name,
       lpad(g.hour::text, 2, '0') || 'h' AS hour_label, g.hour, coalesce(c.alerts, 0)::int AS alerts
FROM grid g LEFT JOIN counted c USING (weekday, hour) ORDER BY g.weekday, g.hour"""

# Tile size = rule hits in the period + 1 (every machine stays visible); the label carries line and risk now.
RISK_TREE = f"""SELECT s.site_name, s.asset_id || ' ' || split_part(s.line_id, '-', 3) AS machine, coalesce(sum(d.rule_hits), 0)::int + 1 AS exposure,
       s.current_risk::float8 AS current_risk
FROM {SUMMARY} s
LEFT JOIN {DAYS} d ON d.asset_id = s.asset_id AND {in_period('d.day')}
WHERE {scope('s')}
GROUP BY s.site_name, s.asset_id, s.line_id, s.current_risk ORDER BY exposure DESC"""

# --- Health tab ---
# Fleet health = share of machine hours of the last 7 days without high risk and without downtime.
FLEET_HEALTH = f"""WITH window_ AS (SELECT as_of - interval '7 days' AS since, as_of FROM {FLEET}.clock),
hours AS (
    SELECT t.state, sum(greatest(0, extract(epoch FROM least(t.ended_at, w.as_of) - greatest(t.started_at, w.since))))
           / 3600.0 AS hours
    FROM {FLEET}.machine_state_timeline t JOIN {SCOPED_MACHINES} m USING (asset_id) CROSS JOIN window_ w
    WHERE t.ended_at > w.since GROUP BY t.state
),
bands AS (
    SELECT count(*) FILTER (WHERE health_band = 'high')::int AS high_now,
           count(*) FILTER (WHERE health_band = 'elevated')::int AS elevated_now,
           count(*) FILTER (WHERE health_band = 'normal')::int AS normal_now,
           count(*) FILTER (WHERE state_now = 'down')::int AS down_now
    FROM {SUMMARY} s WHERE {scope('s')}
)
SELECT round((100 * sum(hours) FILTER (WHERE state IN ('normal', 'elevated')) / nullif(sum(hours), 0))::numeric, 1)::float8
           AS healthy_hours_pct,
       round(sum(hours) FILTER (WHERE state = 'high')::numeric, 0)::int AS high_risk_hours,
       round(sum(hours) FILTER (WHERE state = 'down')::numeric, 0)::int AS down_hours, b.*
FROM hours CROSS JOIN bands b GROUP BY b.high_now, b.elevated_now, b.normal_now, b.down_now"""

RISK_VALUES = f"""SELECT r.max_risk::float8 AS risk,
       CASE WHEN EXISTS (SELECT 1 FROM industrial.failures f WHERE f.record_id = r.record_id)
            THEN 'failure on the record' ELSE 'no failure' END AS outcome
FROM {FLEET}.record_risk r JOIN {SCOPED_MACHINES} m USING (asset_id)
WHERE r.max_risk > 0 AND {in_period(utc_day('r.event_time'))}"""

HEALTH_GRID = f"""SELECT asset_id || ' ' || machine_type AS machine, to_char(day, 'MM-DD') AS day_label, (day - {AS_OF_DAY})::int AS day_order,
       round(100 - health_index, 1)::float8 AS health_loss
FROM ({PERIOD_DAYS}) d"""

STATES = f"""SELECT t.asset_id, t.asset_id || ' ' || m.machine_type AS machine, t.state,
       greatest(t.started_at, {PERIOD_START}) AS started_at, t.hours
FROM {FLEET}.machine_state_timeline t JOIN {SCOPED_MACHINES} m USING (asset_id)
WHERE t.ended_at > {PERIOD_START}
ORDER BY t.asset_id, t.started_at"""

# Materialised once each: as plain subqueries the planner rescans the machine summary for every filtered row.
DEGRADING = f"""WITH d AS MATERIALIZED ({SCOPED_DAYS}), s AS MATERIALIZED (SELECT * FROM {SUMMARY} x)
SELECT d.asset_id, s.name AS asset_name, s.line_id, s.machine_type, s.state_now, s.health_band,
       round(avg(d.health_index) FILTER (WHERE {THIS_WEEK}), 1)::float8 AS health_7d,
       round(avg(d.health_index) FILTER (WHERE {LAST_WEEK}), 1)::float8 AS health_prev_7d,
       round(avg(d.health_index) FILTER (WHERE {THIS_WEEK}) - avg(d.health_index) FILTER (WHERE {LAST_WEEK}), 1)::float8
           AS health_change,
       sum(d.failures) FILTER (WHERE {THIS_WEEK})::int AS failures_7d,
       sum(d.alerts) FILTER (WHERE {THIS_WEEK})::int AS alerts_7d, round(s.current_risk, 2)::float8 AS current_risk,
       round(s.tool_wear_now)::int AS tool_wear_now
FROM d JOIN s USING (asset_id)
GROUP BY d.asset_id, s.name, s.line_id, s.machine_type, s.state_now, s.health_band, s.current_risk, s.tool_wear_now
ORDER BY health_change NULLS LAST, failures_7d DESC"""

# --- Failures tab ---
_MODE_COUNTS = ", ".join(
    f"count(f.mode) FILTER (WHERE f.mode = '{c}')::int AS {c.lower()}_day, "
    f"(SELECT count(*) FROM f x WHERE x.mode = '{c}' AND {this_week('x')})::int AS {c.lower()}_7d, "
    f"(SELECT count(*) FROM f x WHERE x.mode = '{c}' AND {last_week('x')})::int "
    f"AS {c.lower()}_prev_7d" for c, _ in MODE_NAMES)
MODE_DAYS = f"""WITH f AS (
    SELECT {utc_day('f.event_time')} AS day, f.failure_type AS mode
    FROM industrial.failures f JOIN {SCOPED_MACHINES} m USING (asset_id)
),
days AS (SELECT generate_series({AS_OF_DAY} - 11, {AS_OF_DAY}, interval '1 day')::date AS day)
SELECT d.day, {_MODE_COUNTS}
FROM days d LEFT JOIN f ON f.day = d.day GROUP BY d.day ORDER BY d.day"""

FUNNEL = f"""WITH m AS {SCOPED_MACHINES},
orders AS (
    SELECT w.status FROM industrial.work_orders w JOIN m USING (asset_id)
    WHERE w.origin = 'rule' AND {in_period(utc_day('w.created_at'))}
)
SELECT 1 AS stage_order, 'Hits' AS label, count(*)::int AS items
FROM industrial.risk_scores r JOIN m USING (asset_id) CROSS JOIN {FLEET}.clock c
WHERE r.risk >= c.alert_risk AND {in_period(utc_day('r.event_time'))}
UNION ALL SELECT 2, 'Alerts', count(*)::int FROM industrial.alerts al JOIN m USING (asset_id)
WHERE {in_period(utc_day('al.first_seen'))}
UNION ALL SELECT 3, 'Proposed', count(*)::int FROM orders
UNION ALL SELECT 4, 'Approved', count(*) FILTER (WHERE status IN ('approved', 'completed'))::int FROM orders
UNION ALL SELECT 5, 'Done', count(*) FILTER (WHERE status = 'completed')::int FROM orders
ORDER BY stage_order"""

MODE_TYPE_GRID = f"""WITH records AS (
    SELECT m.machine_type, count(*) AS records FROM industrial.asset_mapping am JOIN {SCOPED_MACHINES} m USING (asset_id)
    WHERE {in_period(utc_day('am.event_time'))} GROUP BY 1
),
counted AS (
    SELECT m.machine_type, f.failure_type, count(*) AS failures
    FROM industrial.failures f JOIN {SCOPED_MACHINES} m USING (asset_id)
    WHERE {in_period(utc_day('f.event_time'))} GROUP BY 1, 2
),
modes (mode_order, failure_type) AS (VALUES (1, 'TWF'), (2, 'HDF'), (3, 'PWF'), (4, 'OSF'), (5, 'RNF'))
SELECT r.machine_type || CASE r.machine_type WHEN 'L' THEN ' (low)' WHEN 'M' THEN ' (medium)' ELSE ' (high)' END
       AS machine_type, CASE r.machine_type WHEN 'L' THEN 1 WHEN 'M' THEN 2 ELSE 3 END
       AS type_order, x.failure_type AS mode, x.mode_order, coalesce(c.failures, 0)::int AS failures,
       round(1000.0 * coalesce(c.failures, 0) / r.records, 2)::float8 AS failures_per_1000_records
FROM records r CROSS JOIN modes x
LEFT JOIN counted c ON c.machine_type = r.machine_type AND c.failure_type = x.failure_type"""

TORQUE_SPEED = f"""SELECT s.speed_rpm::float8 AS speed_rpm, s.torque_nm::float8 AS torque_nm,
       coalesce({mode_label("nullif(split_part(s.failure_modes, ',', 1), '')")}, 'no failure') AS outcome
FROM {FLEET}.torque_speed_sample s JOIN {SCOPED_MACHINES} m USING (asset_id)
WHERE {in_period(utc_day('s.event_time'))}"""

WEAR_AT_FAILURE = f"""SELECT t.tool_wear_min::float8 AS tool_wear_min, {mode_label('t.failure_type')} AS mode
FROM {FLEET}.tool_wear_at_failure t JOIN {SCOPED_MACHINES} m USING (asset_id)
WHERE {in_period(utc_day('t.event_time'))}"""

MODE_TABLE = f"""WITH f AS (
    SELECT f.failure_type, f.asset_id, x.tool_wear_min FROM industrial.failures f
    JOIN {SCOPED_MACHINES} m USING (asset_id) JOIN industrial.asset_features x USING (record_id)
    WHERE {in_period(utc_day('f.event_time'))}
),
stops AS (
    SELECT e.failure_mode, count(*) AS stops, sum(extract(epoch FROM e.ended_at - e.started_at) / 60) AS minutes
    FROM industrial.downtime_events e JOIN {SCOPED_MACHINES} m USING (asset_id)
    WHERE e.reason = 'failure' AND {in_period(utc_day('e.started_at'))} GROUP BY 1
)
SELECT {mode_label('f.failure_type')} AS mode, count(*)::int AS failures, count(DISTINCT f.asset_id)::int AS machines,
       round(100.0 * count(*) / sum(count(*)) OVER (), 1)::float8 AS share_pct, coalesce(s.stops, 0)::int AS stops,
       round(coalesce(s.minutes, 0) / 60.0, 1)::float8 AS downtime_hours,
       round(s.minutes / nullif(s.stops, 0))::int AS minutes_per_stop,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY f.tool_wear_min))::int AS median_tool_wear
FROM f LEFT JOIN stops s ON s.failure_mode = f.failure_type
GROUP BY f.failure_type, s.stops, s.minutes ORDER BY failures DESC"""

# --- Reliability analysis additions ---
# Where OEE is lost in the period, in % of planned time: minus the availability, performance and quality losses.
OEE_LOSSES = f"""WITH parts AS (
    SELECT sum(run_minutes)::float8 / nullif(sum(planned_minutes), 0) AS a,
           sum(produced_units)::float8 / nullif(sum(ideal_units), 0) AS p,
           sum(good_units)::float8 / nullif(sum(produced_units), 0) AS q
    FROM ({PERIOD_DAYS}) d
)
SELECT v.* FROM parts CROSS JOIN LATERAL (VALUES
    (1, 'Planned', 100.0, true), (2, 'Availability', -100 * (1 - a), false),
    (3, 'Performance', -100 * a * (1 - p), false), (4, 'Quality', -100 * a * p * (1 - q), false),
    (5, 'OEE', 100 * a * p * q, true)
) AS v(step_order, step, share_pct, is_total)
WHERE a IS NOT NULL ORDER BY step_order"""

# Daily health index per machine for the horizon chart (deviation from each machine's own mean).
HEALTH_BANDS = f"""SELECT day, asset_id || ' ' || machine_type AS machine, health_index::float8 AS health_index
FROM ({PERIOD_DAYS}) d ORDER BY asset_id, day"""

# Sensor values of every failed record: one line per failure across the five measurements.
FAILURE_PROFILE = f"""SELECT x.temp_delta_k::float8 AS "Temp delta · K", x.speed_rpm::float8 AS "Speed · rpm",
       x.torque_nm::float8 AS "Torque · Nm", x.power_w::float8 AS "Power · W",
       x.tool_wear_min::float8 AS "Tool wear · min", {mode_label('f.failure_type')} AS mode
FROM industrial.failures f JOIN industrial.asset_features x USING (record_id)
JOIN {SCOPED_MACHINES} m ON m.asset_id = f.asset_id
WHERE {in_period(utc_day('f.event_time'))}
ORDER BY f.failure_type, f.event_time"""
