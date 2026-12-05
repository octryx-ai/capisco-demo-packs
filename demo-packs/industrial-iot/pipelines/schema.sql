-- Schema for the industrial-iot demo pack; safe to run repeatedly.
CREATE SCHEMA IF NOT EXISTS industrial;
SET search_path TO industrial;

CREATE TABLE IF NOT EXISTS sites (
    site_id   text PRIMARY KEY,
    name      text NOT NULL,
    country   text,
    timezone  text,
    source    text NOT NULL
);

CREATE TABLE IF NOT EXISTS lines (
    line_id   text PRIMARY KEY,
    site_id   text NOT NULL REFERENCES sites,
    name      text NOT NULL,
    process   text,
    source    text NOT NULL
);

-- Machines. machine_type is the product quality variant (L, M, H) the machine runs; it selects limits.
CREATE TABLE IF NOT EXISTS assets (
    asset_id        text PRIMARY KEY,
    line_id         text NOT NULL REFERENCES lines,
    name            text NOT NULL,
    asset_class     text NOT NULL,
    machine_type    text NOT NULL CHECK (machine_type IN ('L', 'M', 'H')),
    commissioned_on date,
    source          text NOT NULL
);

CREATE TABLE IF NOT EXISTS sensors (
    sensor_id  text PRIMARY KEY,
    asset_id   text NOT NULL REFERENCES assets,
    quantity   text NOT NULL,
    unit       text NOT NULL,
    source     text NOT NULL
);
CREATE INDEX IF NOT EXISTS sensors_asset_idx ON sensors (asset_id);

-- Declared SYNTHETIC mapping: places each source record on a machine and a time of the fictional plant.
-- AI4I does not depict this plant; machine and time come from mapping_rule, never from the dataset.
CREATE TABLE IF NOT EXISTS asset_mapping (
    record_id            text PRIMARY KEY,
    source_dataset       text NOT NULL,
    source_row_key       integer NOT NULL,
    product_type         text NOT NULL CHECK (product_type IN ('L', 'M', 'H')),
    asset_id             text NOT NULL REFERENCES assets,
    event_time           timestamptz NOT NULL,
    mapping_rule         text NOT NULL,
    is_synthetic_mapping boolean NOT NULL DEFAULT true CHECK (is_synthetic_mapping),
    UNIQUE (source_dataset, source_row_key),
    UNIQUE (asset_id, event_time)
);

-- One value of one sensor; the measurements of a source record share record_id and event_time.
CREATE TABLE IF NOT EXISTS measurements (
    measurement_id bigint PRIMARY KEY,
    sensor_id      text NOT NULL REFERENCES sensors,
    event_time     timestamptz NOT NULL,
    value          double precision NOT NULL,
    record_id      text NOT NULL REFERENCES asset_mapping,
    source         text NOT NULL
);
CREATE INDEX IF NOT EXISTS measurements_time_idx ON measurements (event_time, measurement_id);
CREATE INDEX IF NOT EXISTS measurements_sensor_time_idx ON measurements (sensor_id, event_time);
CREATE INDEX IF NOT EXISTS measurements_record_idx ON measurements (record_id);

-- One row per failure mode flagged on a record; machine_failure repeats the record's overall flag.
CREATE TABLE IF NOT EXISTS failures (
    failure_id      text PRIMARY KEY,
    asset_id        text NOT NULL REFERENCES assets,
    event_time      timestamptz NOT NULL,
    failure_type    text NOT NULL CHECK (failure_type IN ('TWF', 'HDF', 'PWF', 'OSF', 'RNF')),
    record_id       text NOT NULL REFERENCES asset_mapping,
    machine_failure boolean NOT NULL,
    source          text NOT NULL
);
CREATE INDEX IF NOT EXISTS failures_asset_time_idx ON failures (asset_id, event_time);

-- Snapshot of per-record values and 24-hour rolling statistics per machine; filled by features.sql.
CREATE TABLE IF NOT EXISTS asset_features (
    record_id        text PRIMARY KEY REFERENCES asset_mapping,
    asset_id         text NOT NULL REFERENCES assets,
    event_time       timestamptz NOT NULL,
    machine_type     text NOT NULL,
    air_temp_k       double precision NOT NULL,
    process_temp_k   double precision NOT NULL,
    temp_delta_k     double precision NOT NULL,
    speed_rpm        double precision NOT NULL,
    torque_nm        double precision NOT NULL,
    power_w          double precision NOT NULL,
    tool_wear_min    double precision NOT NULL,
    wear_torque      double precision NOT NULL,
    prior_count      integer NOT NULL,
    temp_delta_mean  double precision,
    temp_delta_std   double precision,
    torque_mean      double precision,
    torque_std       double precision,
    speed_mean       double precision,
    speed_std        double precision,
    power_mean       double precision,
    power_std        double precision,
    tool_wear_slope  double precision,
    z_temp_delta     double precision,
    z_torque         double precision,
    z_speed          double precision,
    z_power          double precision,
    max_abs_z        double precision NOT NULL,
    anomaly_flags    text[] NOT NULL,
    computed_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS asset_features_asset_time_idx ON asset_features (asset_id, event_time);

CREATE TABLE IF NOT EXISTS alerts (
    alert_id      text PRIMARY KEY,
    rule_id       text NOT NULL,
    rule_version  text NOT NULL,
    failure_mode  text,
    severity      text NOT NULL,
    asset_id      text NOT NULL REFERENCES assets,
    first_seen    timestamptz NOT NULL,
    last_seen     timestamptz NOT NULL,
    hit_count     integer NOT NULL,
    max_risk      numeric(4, 3) NOT NULL,
    status        text NOT NULL DEFAULT 'open',
    evidence      jsonb NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS alerts_asset_idx ON alerts (asset_id, first_seen);

-- One score of one versioned rule on one record; scores of zero are not stored.
CREATE TABLE IF NOT EXISTS risk_scores (
    risk_score_id   text PRIMARY KEY,
    rule_id         text NOT NULL,
    rule_version    text NOT NULL,
    ruleset_version text NOT NULL,
    failure_mode    text,
    asset_id        text NOT NULL REFERENCES assets,
    record_id       text NOT NULL REFERENCES asset_mapping,
    event_time      timestamptz NOT NULL,
    risk            numeric(4, 3) NOT NULL CHECK (risk > 0 AND risk <= 1),
    evidence        jsonb NOT NULL,
    alert_id        text REFERENCES alerts,
    computed_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS risk_scores_asset_time_idx ON risk_scores (asset_id, event_time);
CREATE INDEX IF NOT EXISTS risk_scores_alert_idx ON risk_scores (alert_id);

-- Rule-made work orders stay 'proposed' with needs_approval until a person approves or rejects them.
CREATE TABLE IF NOT EXISTS work_orders (
    work_order_id  text PRIMARY KEY,
    asset_id       text NOT NULL REFERENCES assets,
    kind           text NOT NULL,
    status         text NOT NULL CHECK (status IN ('planned', 'in_progress', 'completed', 'cancelled',
                                                   'proposed', 'approved', 'rejected')),
    priority       text NOT NULL CHECK (priority IN ('low', 'medium', 'high')),
    origin         text NOT NULL CHECK (origin IN ('schedule', 'operator', 'rule')),
    alert_id       text REFERENCES alerts,
    needs_approval boolean NOT NULL DEFAULT false,
    approved_by    text,
    created_at     timestamptz NOT NULL,
    due_at         timestamptz,
    completed_at   timestamptz,
    description    text,
    source         text NOT NULL,
    CHECK (origin <> 'rule' OR (alert_id IS NOT NULL AND needs_approval)),
    CHECK (status <> 'proposed' OR approved_by IS NULL)
);
CREATE INDEX IF NOT EXISTS work_orders_asset_idx ON work_orders (asset_id, created_at);

CREATE TABLE IF NOT EXISTS maintenance_events (
    event_id         text PRIMARY KEY,
    work_order_id    text NOT NULL REFERENCES work_orders,
    asset_id         text NOT NULL REFERENCES assets,
    action           text NOT NULL,
    started_at       timestamptz NOT NULL,
    ended_at         timestamptz NOT NULL,
    downtime_minutes integer NOT NULL,
    crew             text,
    source           text NOT NULL,
    CHECK (ended_at >= started_at)
);
CREATE INDEX IF NOT EXISTS maintenance_events_asset_idx ON maintenance_events (asset_id, started_at);

-- Precision and recall of each rule against the failure labels, per time-based split.
CREATE TABLE IF NOT EXISTS rule_metrics (
    ruleset_version text NOT NULL,
    rule_id         text NOT NULL,
    failure_mode    text NOT NULL,
    split           text NOT NULL CHECK (split IN ('calibration', 'holdout', 'all')),
    split_from      timestamptz NOT NULL,
    split_to        timestamptz NOT NULL,
    alert_risk      numeric(4, 3) NOT NULL,
    records         integer NOT NULL,
    true_positives  integer NOT NULL,
    false_positives integer NOT NULL,
    false_negatives integer NOT NULL,
    precision       numeric(5, 4),
    recall          numeric(5, 4),
    PRIMARY KEY (ruleset_version, rule_id, failure_mode, split)
);

-- Measurements re-emitted in event-time order by replay/replay.py; one batch per replay tick.
CREATE TABLE IF NOT EXISTS measurements_stream (
    measurement_id bigint PRIMARY KEY,
    replay_tick    integer NOT NULL,
    sensor_id      text NOT NULL,
    event_time     timestamptz NOT NULL,
    value          double precision NOT NULL,
    source         text NOT NULL,
    emitted_at     timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS measurements_stream_time_idx ON measurements_stream (event_time);
