-- Operations layer of the industrial-iot pack: shifts, fictional staff, decisions on rule-made work orders,
-- downtime and hourly production. Runs after schema.sql and is safe to run repeatedly.
SET search_path TO industrial;

-- Views for the plant cockpit and the Machine 360 page live here (pipelines/cockpit_*.sql).
CREATE SCHEMA IF NOT EXISTS industrial_cockpit;

-- The three shifts; the plant clock is UTC for every site.
CREATE TABLE IF NOT EXISTS shifts (
    shift_code      text PRIMARY KEY CHECK (shift_code IN ('early', 'late', 'night')),
    name            text NOT NULL,
    starts_at       time NOT NULL,
    ends_at         time NOT NULL,
    break_starts_at time NOT NULL,
    break_minutes   integer NOT NULL,
    planned_minutes integer NOT NULL,
    source          text NOT NULL
);

-- Generated technicians and shift leads; names are syllable words and name no real person.
CREATE TABLE IF NOT EXISTS people (
    person_id    text PRIMARY KEY,
    name         text NOT NULL UNIQUE,
    role         text NOT NULL CHECK (role IN ('technician', 'shift_lead')),
    site_id      text NOT NULL REFERENCES sites,
    crew         text NOT NULL,
    is_fictional boolean NOT NULL DEFAULT true CHECK (is_fictional),
    source       text NOT NULL
);

CREATE TABLE IF NOT EXISTS site_assignments (
    person_id  text NOT NULL REFERENCES people,
    site_id    text NOT NULL REFERENCES sites,
    assignment text NOT NULL CHECK (assignment IN ('home', 'support')),
    valid_from date NOT NULL,
    source     text NOT NULL,
    PRIMARY KEY (person_id, site_id)
);

-- Who is on duty: one row per person and shift; a night shift belongs to the date it started.
CREATE TABLE IF NOT EXISTS shift_roster (
    site_id    text NOT NULL REFERENCES sites,
    shift_date date NOT NULL,
    shift_code text NOT NULL REFERENCES shifts,
    crew       text NOT NULL,
    person_id  text NOT NULL REFERENCES people,
    role       text NOT NULL CHECK (role IN ('technician', 'shift_lead')),
    source     text NOT NULL,
    PRIMARY KEY (site_id, shift_date, shift_code, person_id)
);

-- Who carried out the work, and for repairs the failure record that caused it.
ALTER TABLE maintenance_events ADD COLUMN IF NOT EXISTS technician_id text REFERENCES people;
ALTER TABLE maintenance_events ADD COLUMN IF NOT EXISTS failure_record_id text REFERENCES asset_mapping;

-- Synthetic decision history on rule-made work orders; recent proposals stay open for the live demo.
CREATE TABLE IF NOT EXISTS work_order_decisions (
    decision_id     text PRIMARY KEY,
    work_order_id   text NOT NULL UNIQUE REFERENCES work_orders ON DELETE CASCADE,
    decision        text NOT NULL CHECK (decision IN ('approved', 'rejected')),
    decided_by      text NOT NULL REFERENCES people,
    decided_at      timestamptz NOT NULL,
    lead_time_hours numeric(7, 2) NOT NULL CHECK (lead_time_hours >= 0),
    note            text,
    source          text NOT NULL
);

-- Intervals in which a machine did not produce, each with its cause.
CREATE TABLE IF NOT EXISTS downtime_events (
    downtime_event_id    text PRIMARY KEY,
    asset_id             text NOT NULL REFERENCES assets,
    reason               text NOT NULL CHECK (reason IN ('failure', 'planned_maintenance', 'changeover', 'idle')),
    failure_mode         text CHECK (failure_mode IN ('TWF', 'HDF', 'PWF', 'OSF', 'RNF')),
    started_at           timestamptz NOT NULL,
    ended_at             timestamptz NOT NULL,
    cause                text NOT NULL,
    maintenance_event_id text REFERENCES maintenance_events ON DELETE CASCADE,
    failure_record_id    text REFERENCES asset_mapping,
    source               text NOT NULL,
    CHECK (ended_at > started_at),
    CHECK ((reason = 'failure') = (failure_record_id IS NOT NULL AND failure_mode IS NOT NULL)),
    CHECK ((reason IN ('failure', 'planned_maintenance')) = (maintenance_event_id IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS downtime_events_asset_idx ON downtime_events (asset_id, started_at);

-- One row per machine and clock hour (UTC). Planned time excludes breaks; run time is planned minus downtime.
CREATE TABLE IF NOT EXISTS production_hours (
    asset_id             text NOT NULL REFERENCES assets,
    hour_start           timestamptz NOT NULL,
    shift_date           date NOT NULL,
    shift_code           text NOT NULL REFERENCES shifts,
    planned_minutes      integer NOT NULL CHECK (planned_minutes BETWEEN 0 AND 60),
    downtime_minutes     integer NOT NULL CHECK (downtime_minutes >= 0),
    run_minutes          integer NOT NULL CHECK (run_minutes >= 0),
    ideal_units_per_hour integer NOT NULL CHECK (ideal_units_per_hour > 0),
    produced_units       integer NOT NULL,
    rejected_units       integer NOT NULL,
    scrapped_units       integer NOT NULL,
    source               text NOT NULL,
    PRIMARY KEY (asset_id, hour_start),
    CHECK (run_minutes = planned_minutes - downtime_minutes),
    CHECK (produced_units * 60 <= run_minutes * ideal_units_per_hour),
    CHECK (rejected_units BETWEEN 0 AND produced_units),
    CHECK (scrapped_units BETWEEN 0 AND rejected_units)
);
CREATE INDEX IF NOT EXISTS production_hours_shift_idx ON production_hours (shift_date, shift_code);

-- Downtime minutes of one hour split by the event that caused them; they sum to production_hours.downtime_minutes.
CREATE TABLE IF NOT EXISTS hourly_downtime (
    asset_id          text NOT NULL,
    hour_start        timestamptz NOT NULL,
    downtime_event_id text NOT NULL REFERENCES downtime_events ON DELETE CASCADE,
    reason            text NOT NULL,
    failure_mode      text,
    minutes           integer NOT NULL CHECK (minutes > 0),
    PRIMARY KEY (asset_id, hour_start, downtime_event_id),
    FOREIGN KEY (asset_id, hour_start) REFERENCES production_hours ON DELETE CASCADE
);
