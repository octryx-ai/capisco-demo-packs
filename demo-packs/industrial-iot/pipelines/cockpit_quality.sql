-- Failures and Rule quality tab views: failure mode matrix, torque/speed scatter, tool wear at failure, confusion.
-- AI4I labels come from the same physical limits as the rules, so these figures describe the rules, not real machines.
SET search_path TO industrial_cockpit, industrial;

-- Failure rows per machine type and mode (all five modes, zeros included) and per 1,000 records of that type.
CREATE VIEW failure_mode_matrix AS
WITH types AS (
    SELECT a.machine_type, count(*) AS records
    FROM industrial.asset_mapping m JOIN industrial.assets a USING (asset_id) GROUP BY a.machine_type
),
modes AS (SELECT unnest(ARRAY['TWF', 'HDF', 'PWF', 'OSF', 'RNF']) AS failure_mode),
counted AS (
    SELECT a.machine_type, f.failure_type AS failure_mode, count(*) AS failures
    FROM industrial.failures f JOIN industrial.assets a USING (asset_id) GROUP BY 1, 2
)
SELECT t.machine_type, m.failure_mode, coalesce(c.failures, 0) AS failures, t.records,
       1000.0 * coalesce(c.failures, 0) / t.records AS failures_per_1000_records
FROM types t
CROSS JOIN modes m
LEFT JOIN counted c ON c.machine_type = t.machine_type AND c.failure_mode = m.failure_mode;

-- Every failed record plus an even sample of about 1,000 other records, for a torque vs speed scatter.
CREATE VIEW torque_speed_sample AS
WITH numbered AS (
    SELECT f.*, row_number() OVER (ORDER BY f.event_time, f.record_id) AS position,
           greatest(1, count(*) OVER () / 1000) AS sample_every
    FROM industrial.asset_features f
),
labels AS (
    SELECT record_id, string_agg(failure_type, ',' ORDER BY failure_type) AS failure_modes
    FROM industrial.failures GROUP BY record_id
)
SELECT n.record_id, n.asset_id, n.machine_type, n.event_time, n.speed_rpm, n.torque_nm, n.power_w, n.tool_wear_min,
       l.record_id IS NOT NULL AS failed, l.failure_modes
FROM numbered n LEFT JOIN labels l USING (record_id)
WHERE l.record_id IS NOT NULL OR n.position % n.sample_every = 0;

-- Tool wear of the record on which each failure was flagged, with a 20-minute bucket.
CREATE VIEW tool_wear_at_failure AS
SELECT f.failure_id, f.failure_type, f.asset_id, a.machine_type, f.event_time, x.tool_wear_min,
       (floor(x.tool_wear_min / 20) * 20)::int AS wear_bucket_from,
       (floor(x.tool_wear_min / 20) * 20 + 20)::int AS wear_bucket_to
FROM industrial.failures f
JOIN industrial.assets a USING (asset_id)
JOIN industrial.asset_features x USING (record_id);

-- Per record confusion counts of each failure rule at risk thresholds 0.5, 0.7 and 0.9, on the rule_metrics splits.
-- At 0.7 the counts equal rule_metrics; calibration excludes its end, the other splits include it.
CREATE VIEW rule_confusion AS
WITH rules AS (SELECT DISTINCT rule_id, failure_mode FROM industrial.rule_metrics),
splits AS (SELECT DISTINCT split, split_from, split_to FROM industrial.rule_metrics),
thresholds AS (SELECT unnest(ARRAY[0.5, 0.7, 0.9]) AS threshold),
rule_risk AS (
    SELECT record_id, rule_id, risk FROM industrial.risk_scores WHERE failure_mode IS NOT NULL
    UNION ALL
    SELECT record_id, 'ANY-FAILURE-RULE', max(risk) FROM industrial.risk_scores WHERE failure_mode IS NOT NULL
    GROUP BY record_id
),
labels AS (
    SELECT DISTINCT record_id, failure_type AS mode FROM industrial.failures
    UNION SELECT record_id, 'ANY' FROM industrial.failures
),
judged AS (
    SELECT u.rule_id, u.failure_mode, m.event_time, coalesce(r.risk, 0) AS risk, l.record_id IS NOT NULL AS failed
    FROM rules u
    CROSS JOIN industrial.asset_mapping m
    LEFT JOIN rule_risk r ON r.rule_id = u.rule_id AND r.record_id = m.record_id
    LEFT JOIN labels l ON l.record_id = m.record_id AND l.mode = u.failure_mode
),
counted AS (
    SELECT j.rule_id, j.failure_mode, s.split, t.threshold,
           count(*) FILTER (WHERE j.risk >= t.threshold AND j.failed) AS true_positives,
           count(*) FILTER (WHERE j.risk >= t.threshold AND NOT j.failed) AS false_positives,
           count(*) FILTER (WHERE j.risk < t.threshold AND j.failed) AS false_negatives,
           count(*) FILTER (WHERE j.risk < t.threshold AND NOT j.failed) AS true_negatives
    FROM judged j
    JOIN splits s ON j.event_time >= s.split_from
         AND (j.event_time < s.split_to OR (s.split <> 'calibration' AND j.event_time = s.split_to))
    CROSS JOIN thresholds t
    GROUP BY 1, 2, 3, 4
)
SELECT c.*,
       c.true_positives::float8 / nullif(c.true_positives + c.false_positives, 0) AS precision,
       c.true_positives::float8 / nullif(c.true_positives + c.false_negatives, 0) AS recall
FROM counted c;
