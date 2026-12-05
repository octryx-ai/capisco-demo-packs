"""SQL of the Machine 360 page; every query reads the page parameter asset_id."""
from __future__ import annotations

FLEET = "industrial_cockpit"
ASSET = "${param.asset_id}"
RULE_COLUMNS = (("IOT-HDF-HEAT-DISSIPATION", "hdf"), ("IOT-PWF-POWER-BAND", "pwf"), ("IOT-OSF-OVERSTRAIN", "osf"),
                ("IOT-TWF-TOOL-END-OF-LIFE", "twf"), ("IOT-SENSOR-ANOMALY", "anomaly"))

# One row while no machine is chosen: shows the machine list instead of an empty profile.
PICK_NEEDED = "SELECT 1 AS needed WHERE '${param.asset_id}' = ''"
PICK = f"""SELECT s.asset_id, s.name AS asset_name, s.line_name, s.machine_type, s.health_band, s.state_now,
       round(s.current_risk, 2)::float8 AS current_risk, round((100 * s.oee)::numeric, 1)::float8 AS oee_pct, s.alerts_7d,
       s.proposed_work_orders
FROM {FLEET}.machine_summary s ORDER BY s.current_risk DESC, s.alerts_7d DESC, s.asset_id"""

PROFILE = f"""SELECT s.asset_id, s.name AS asset_name, s.site_name, s.line_name, s.machine_type, s.commissioned_on,
       s.state_now, s.health_band, round(s.current_risk, 2)::float8 AS current_risk, s.tool_wear_now,
       s.last_record_at, s.last_maintenance_at, s.open_work_orders, s.proposed_work_orders, s.alerts_7d, s.records
FROM {FLEET}.machine_summary s WHERE s.asset_id = {ASSET}"""

_REFERENCE = ", ".join(
    f"max(machine_value) FILTER (WHERE metric = '{m}') AS {m}, max(type_average) FILTER (WHERE metric = '{m}') "
    f"AS {m}_type, max(fleet_average) FILTER (WHERE metric = '{m}') AS {m}_fleet"
    for m in ("oee", "availability", "mtbf_hours", "mttr_minutes", "breakdowns", "alerts"))

# Daily values for the sparklines; the machine's whole-period figures and its type averages on every row.
TILES = f"""WITH ref AS (SELECT {_REFERENCE} FROM {FLEET}.machine_reference WHERE asset_id = {ASSET}),
days AS (
    SELECT day, run_minutes::float8 / nullif(planned_minutes, 0) AS availability_day,
           run_minutes::float8 / nullif(planned_minutes, 0) * produced_units / nullif(ideal_units, 0)
           * good_units / nullif(produced_units, 0) AS oee_day, failures AS failures_day, alerts AS alerts_day,
           health_index::float8 AS health_day
    FROM {FLEET}.machine_day WHERE asset_id = {ASSET} AND day > (SELECT as_of_day FROM {FLEET}.clock) - 12
)
SELECT d.*, r.* FROM days d CROSS JOIN ref r ORDER BY d.day"""

_FACTORS = ("(SELECT string_agg((x->>'feature') || ' ' || round((x->>'value')::numeric, 1) || ' (limit ' "
            "|| round((x->>'limit')::numeric, 1) || ')', '; ') FROM jsonb_array_elements(r.peak_factors) x "
            "WHERE (x->>'score')::numeric > 0)")
_TOP = ", ".join(f"max(headline) FILTER (WHERE rank = {n}) AS reason_{n}, max(detail) FILTER (WHERE rank = {n}) "
                 f"AS detail_{n}" for n in range(1, 6))
# Rules ranked by hits on this machine; the detail names the measured values of the rule's peak score.
REASONS = f"""WITH r AS (
    SELECT rank, coalesce(title, rule_id) || ': ' || hits || ' hits, ' || alerts || ' alerts' AS headline,
           'Peak risk ' || to_char(max_risk, 'FM0.00') || ' at ' || to_char(peak_at AT TIME ZONE 'UTC',
           'YYYY-MM-DD HH24:MI') || ' UTC - ' || coalesce({_FACTORS}, 'no factor above its safe value')
           || ' - last hit ' || to_char(last_hit_at AT TIME ZONE 'UTC', 'YYYY-MM-DD') AS detail
    FROM {FLEET}.machine_reasons r WHERE r.asset_id = {ASSET} AND r.hits > 0
)
SELECT {_TOP} FROM r"""

# Reassuring facts, each NULL when it does not hold for this machine.
STRENGTHS = f"""WITH s AS (SELECT * FROM {FLEET}.machine_summary WHERE asset_id = {ASSET}),
ref AS (SELECT {_REFERENCE} FROM {FLEET}.machine_reference WHERE asset_id = {ASSET}),
quiet AS (
    SELECT string_agg(DISTINCT r.rule_id, ', ') AS rules FROM industrial.risk_scores r
    WHERE NOT EXISTS (SELECT 1 FROM industrial.risk_scores x CROSS JOIN {FLEET}.clock c
                      WHERE x.asset_id = {ASSET} AND x.rule_id = r.rule_id AND x.risk >= c.alert_risk
                        AND x.event_time > c.as_of - interval '7 days')
),
maintained AS (
    SELECT replace(action, '_', ' ') AS action, ended_at FROM industrial.maintenance_events
    WHERE asset_id = {ASSET} AND ended_at <= (SELECT as_of FROM {FLEET}.clock) ORDER BY ended_at DESC LIMIT 1
)
SELECT CASE WHEN s.health_band = 'normal' THEN 'Risk on the latest record is normal ('
            || to_char(s.current_risk, 'FM0.00') || ')' END AS fine_1,
       CASE WHEN q.rules IS NOT NULL THEN 'No rule hit in the last 7 days from ' || q.rules END AS fine_2,
       'Last maintenance: ' || m.action || ' on ' || to_char(m.ended_at AT TIME ZONE 'UTC', 'YYYY-MM-DD') AS fine_3,
       CASE WHEN ref.mtbf_hours >= ref.mtbf_hours_type THEN 'MTBF ' || round(ref.mtbf_hours::numeric, 1)
            || ' h, above the type average of ' || round(ref.mtbf_hours_type::numeric, 1) || ' h' END AS fine_4,
       CASE WHEN ref.oee >= ref.oee_type THEN 'OEE ' || round(100 * ref.oee::numeric, 1) || ' %, above the type '
            || 'average of ' || round(100 * ref.oee_type::numeric, 1) || ' %' END AS fine_5
FROM s CROSS JOIN ref CROSS JOIN quiet q LEFT JOIN maintained m ON true"""

RADAR = f"""SELECT CASE axis WHEN 'air_temp_k' THEN 'Air temperature' WHEN 'process_temp_k' THEN 'Process temperature'
            WHEN 'temp_delta_k' THEN 'Temperature delta' WHEN 'speed_rpm' THEN 'Speed' WHEN 'torque_nm' THEN 'Torque'
            WHEN 'power_w' THEN 'Power' ELSE 'Tool wear' END AS sensor,
       round(machine_normalised::numeric, 3)::float8 AS "This machine",
       round(fleet_normalised::numeric, 3)::float8 AS "Fleet average"
FROM {FLEET}.machine_radar WHERE asset_id = {ASSET} ORDER BY axis_order"""

REFERENCE = f"""SELECT r.*, (SELECT count(*) FROM industrial.assets a WHERE a.machine_type = s.machine_type)::int
       AS type_machines, 'Type ' || s.machine_type AS type_label
FROM (SELECT {_REFERENCE} FROM {FLEET}.machine_reference WHERE asset_id = {ASSET}) r
CROSS JOIN {FLEET}.machine_summary s WHERE s.asset_id = {ASSET}"""

# Tone per event: failures and high alerts critical, warnings amber, carried-out work good, the rest informative.
EVENTS = f"""SELECT t.started_at, t.ended_at, t.ref_id, t.title, coalesce(t.detail, '') AS detail,
       CASE t.event_kind WHEN 'work_order' THEN 'Work order' WHEN 'anomaly' THEN 'Sensor anomaly'
            ELSE initcap(t.event_kind) END AS event_kind,
       CASE WHEN t.event_kind = 'failure' OR (t.event_kind IN ('alert', 'downtime') AND t.severity = 'high')
                 THEN 'critical'
            WHEN t.event_kind = 'anomaly' OR t.severity = 'medium' OR t.title LIKE 'rejected%' THEN 'warning'
            WHEN t.event_kind = 'maintenance' OR t.title LIKE 'approved%' THEN 'good'
            ELSE 'info' END AS tone
FROM {FLEET}.machine_timeline t WHERE t.asset_id = {ASSET} ORDER BY t.started_at"""

STATES = f"""SELECT t.asset_id || ' ' || a.machine_type AS machine, t.state, t.started_at, t.hours
FROM {FLEET}.machine_state_timeline t JOIN industrial.assets a USING (asset_id)
WHERE t.asset_id = {ASSET} ORDER BY t.started_at"""

SERIES = f"""SELECT event_time, temp_delta_k, torque_nm, speed_rpm, power_w, tool_wear_min
FROM industrial.asset_features WHERE asset_id = {ASSET} ORDER BY event_time"""

FAILURE_MARKS = f"""SELECT f.event_time, f.failure_type AS mode, 'critical' AS tone
FROM industrial.failures f WHERE f.asset_id = {ASSET} ORDER BY f.event_time"""

RISK = ("SELECT f.event_time, "
        + ", ".join(f"coalesce(max(r.risk) FILTER (WHERE r.rule_id = '{rule}'), 0)::float8 AS {col}"
                    for rule, col in RULE_COLUMNS)
        + " FROM industrial.asset_features f LEFT JOIN industrial.risk_scores r ON r.record_id = f.record_id"
        f" WHERE f.asset_id = {ASSET} GROUP BY f.event_time ORDER BY f.event_time")
