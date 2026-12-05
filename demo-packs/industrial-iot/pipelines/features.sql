-- Per-record machine features and 24-hour rolling statistics per machine, then a snapshot for the rules.
-- Rolling means and deviations use the machine's earlier records only, so a record is never its own baseline.
SET search_path TO industrial;

-- Rebuilt on every run so a changed definition always takes effect.
DROP MATERIALIZED VIEW IF EXISTS asset_window_features;
CREATE MATERIALIZED VIEW asset_window_features AS
WITH records AS (
    SELECT m.record_id, s.asset_id, m.event_time,
           max(m.value) FILTER (WHERE s.quantity = 'air_temperature')     AS air_temp_k,
           max(m.value) FILTER (WHERE s.quantity = 'process_temperature') AS process_temp_k,
           max(m.value) FILTER (WHERE s.quantity = 'rotational_speed')    AS speed_rpm,
           max(m.value) FILTER (WHERE s.quantity = 'torque')              AS torque_nm,
           max(m.value) FILTER (WHERE s.quantity = 'tool_wear')           AS tool_wear_min
    FROM measurements m
    JOIN sensors s USING (sensor_id)
    GROUP BY m.record_id, s.asset_id, m.event_time
),
derived AS (
    SELECT r.*, a.machine_type,
           r.process_temp_k - r.air_temp_k           AS temp_delta_k,
           r.torque_nm * r.speed_rpm * 2 * pi() / 60 AS power_w,
           r.tool_wear_min * r.torque_nm             AS wear_torque,
           extract(epoch FROM r.event_time)          AS event_second
    FROM records r
    JOIN assets a USING (asset_id)
),
-- Running numeric sums over the window; PostgreSQL updates them incrementally, and numeric keeps them exact.
sums AS (
    SELECT d.*,
           count(*) OVER w                                   AS n,
           sum(temp_delta_k::numeric) OVER w                 AS s_delta,
           sum((temp_delta_k * temp_delta_k)::numeric) OVER w AS q_delta,
           sum(torque_nm::numeric) OVER w                    AS s_torque,
           sum((torque_nm * torque_nm)::numeric) OVER w      AS q_torque,
           sum(speed_rpm::numeric) OVER w                    AS s_speed,
           sum((speed_rpm * speed_rpm)::numeric) OVER w      AS q_speed,
           sum(power_w::numeric) OVER w                      AS s_power,
           sum((power_w * power_w)::numeric) OVER w          AS q_power,
           sum(event_second) OVER w                          AS s_x,
           sum(event_second * event_second) OVER w           AS q_x,
           sum(tool_wear_min::numeric) OVER w                AS s_wear,
           sum(event_second * tool_wear_min::numeric) OVER w AS s_x_wear
    FROM derived d
    WINDOW w AS (PARTITION BY asset_id ORDER BY event_time RANGE BETWEEN interval '24 hours' PRECEDING AND CURRENT ROW)
),
-- Window statistics without the current record: its own value is taken out of each sum.
prior AS (
    SELECT s.*, n - 1 AS prior_count,
           (s_delta - temp_delta_k::numeric) / nullif(n - 1, 0)  AS m_delta,
           (s_torque - torque_nm::numeric) / nullif(n - 1, 0)    AS m_torque,
           (s_speed - speed_rpm::numeric) / nullif(n - 1, 0)     AS m_speed,
           (s_power - power_w::numeric) / nullif(n - 1, 0)       AS m_power
    FROM sums s
),
windowed AS (
    SELECT p.*,
           m_delta::float8 AS temp_delta_mean, m_torque::float8 AS torque_mean,
           m_speed::float8 AS speed_mean, m_power::float8 AS power_mean,
           CASE WHEN prior_count >= 2 THEN sqrt(greatest(((q_delta - (temp_delta_k * temp_delta_k)::numeric)
                - prior_count * m_delta * m_delta) / (prior_count - 1), 0))::float8 END AS temp_delta_std,
           CASE WHEN prior_count >= 2 THEN sqrt(greatest(((q_torque - (torque_nm * torque_nm)::numeric)
                - prior_count * m_torque * m_torque) / (prior_count - 1), 0))::float8 END AS torque_std,
           CASE WHEN prior_count >= 2 THEN sqrt(greatest(((q_speed - (speed_rpm * speed_rpm)::numeric)
                - prior_count * m_speed * m_speed) / (prior_count - 1), 0))::float8 END AS speed_std,
           CASE WHEN prior_count >= 2 THEN sqrt(greatest(((q_power - (power_w * power_w)::numeric)
                - prior_count * m_power * m_power) / (prior_count - 1), 0))::float8 END AS power_std,
           -- Least-squares slope of tool wear over the window including the current record, per hour.
           (3600 * (n * s_x_wear - s_x * s_wear) / nullif(n * q_x - s_x * s_x, 0))::float8 AS tool_wear_slope
    FROM prior p
),
scored AS (
    -- z-scores need at least six earlier records in the window and a deviation clearly above zero.
    SELECT w.*,
           CASE WHEN prior_count >= 6 AND temp_delta_std > 1e-9
                THEN (temp_delta_k - temp_delta_mean) / temp_delta_std END AS z_temp_delta,
           CASE WHEN prior_count >= 6 AND torque_std > 1e-9 THEN (torque_nm - torque_mean) / torque_std END AS z_torque,
           CASE WHEN prior_count >= 6 AND speed_std > 1e-9 THEN (speed_rpm - speed_mean) / speed_std END AS z_speed,
           CASE WHEN prior_count >= 6 AND power_std > 1e-9 THEN (power_w - power_mean) / power_std END AS z_power
    FROM windowed w
)
SELECT record_id, asset_id, event_time, machine_type, air_temp_k, process_temp_k, temp_delta_k, speed_rpm,
       torque_nm, power_w, tool_wear_min, wear_torque, prior_count::integer AS prior_count, temp_delta_mean,
       temp_delta_std, torque_mean, torque_std, speed_mean, speed_std, power_mean, power_std, tool_wear_slope,
       z_temp_delta, z_torque, z_speed, z_power,
       coalesce(greatest(abs(z_temp_delta), abs(z_torque), abs(z_speed), abs(z_power)), 0) AS max_abs_z,
       array_remove(ARRAY[
           CASE WHEN abs(z_temp_delta) >= 3 THEN 'temp_delta' END,
           CASE WHEN abs(z_torque) >= 3 THEN 'torque' END,
           CASE WHEN abs(z_speed) >= 3 THEN 'speed' END,
           CASE WHEN abs(z_power) >= 3 THEN 'power' END], NULL) AS anomaly_flags
FROM scored;

CREATE UNIQUE INDEX IF NOT EXISTS asset_window_features_key ON asset_window_features (record_id);

TRUNCATE asset_features;
INSERT INTO asset_features (
    record_id, asset_id, event_time, machine_type, air_temp_k, process_temp_k, temp_delta_k, speed_rpm,
    torque_nm, power_w, tool_wear_min, wear_torque, prior_count, temp_delta_mean, temp_delta_std,
    torque_mean, torque_std, speed_mean, speed_std, power_mean, power_std, tool_wear_slope,
    z_temp_delta, z_torque, z_speed, z_power, max_abs_z, anomaly_flags)
SELECT record_id, asset_id, event_time, machine_type, air_temp_k, process_temp_k, temp_delta_k, speed_rpm,
       torque_nm, power_w, tool_wear_min, wear_torque, prior_count, temp_delta_mean, temp_delta_std,
       torque_mean, torque_std, speed_mean, speed_std, power_mean, power_std, tool_wear_slope,
       z_temp_delta, z_torque, z_speed, z_power, max_abs_z, anomaly_flags
FROM asset_window_features;
