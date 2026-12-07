-- Schema servicedesk: the CMDB and the service desk of the fictional Valunthi Home Co., Ltd.
-- One schema on purpose: Capisco's ontology detection reads the data source's schema, and the keys, foreign keys,
-- shared keys (is-a) and the self-referencing class tree below are what it turns into types, relations and
-- taxonomies. load.py runs this file, loads the CSV files, then runs desk_rules.sql (sequences and triggers).
-- There is no history table: a ticket's messages, notes and events are its conversation in Capisco.
DROP SCHEMA IF EXISTS servicedesk_cockpit CASCADE;
DROP SCHEMA IF EXISTS servicedesk CASCADE;
CREATE SCHEMA servicedesk;
SET search_path = servicedesk;

-- ---- organisation -------------------------------------------------------------------------------------------
CREATE TABLE locations (
  location_id   text PRIMARY KEY,
  name          text NOT NULL,
  kind          text NOT NULL,
  city          text NOT NULL,
  province      text NOT NULL,
  country_code  char(2) NOT NULL
);
CREATE TABLE teams (
  team_id      text PRIMARY KEY,
  name         text NOT NULL,
  description  text NOT NULL
);
CREATE TABLE agents (
  username      text PRIMARY KEY,
  display_name  text NOT NULL,
  team_id       text NOT NULL REFERENCES teams,
  is_lead       boolean NOT NULL,
  cab_member    boolean NOT NULL,
  active        boolean NOT NULL
);
CREATE TABLE requesters (
  username      text PRIMARY KEY,
  display_name  text NOT NULL,
  department    text NOT NULL,
  job_title     text,
  location_id   text REFERENCES locations,
  vip           boolean NOT NULL DEFAULT false
);
-- Ticket categories: a tree (parent_code), the "Ticket category" taxonomy.
CREATE TABLE categories (
  category_code  text PRIMARY KEY,
  label          text NOT NULL,
  parent_code    text REFERENCES categories,
  ticket_kind    text CHECK (ticket_kind IN ('incident', 'request')),
  team_id        text REFERENCES teams
);
CREATE TABLE sla_policies (
  policy_id         text PRIMARY KEY,
  ticket_kind       text NOT NULL,
  priority          text NOT NULL,
  priority_label    text NOT NULL,
  response_minutes  integer NOT NULL,
  resolve_minutes   integer NOT NULL,
  UNIQUE (ticket_kind, priority)
);

-- ---- CMDB ---------------------------------------------------------------------------------------------------
-- CI classes: a tree (parent_code), the "CI class" taxonomy.
CREATE TABLE ci_classes (
  class_code   text PRIMARY KEY,
  label        text NOT NULL,
  parent_code  text REFERENCES ci_classes
);
CREATE TABLE configuration_items (
  ci_id         text PRIMARY KEY,
  name          text NOT NULL UNIQUE,
  class_code    text NOT NULL REFERENCES ci_classes,
  status        text NOT NULL CHECK (status IN ('operational', 'degraded', 'down', 'maintenance', 'retired')),
  location_id   text NOT NULL REFERENCES locations,
  owner_team    text NOT NULL REFERENCES teams,
  criticality   smallint NOT NULL CHECK (criticality BETWEEN 1 AND 3),
  environment   text NOT NULL,
  installed_on  date NOT NULL
);
-- One table per kind of item; each shares the key of configuration_items (is-a).
CREATE TABLE services (
  ci_id            text PRIMARY KEY REFERENCES configuration_items,
  service_hours    text NOT NULL,
  customer_facing  boolean NOT NULL
);
CREATE TABLE applications (
  ci_id     text PRIMARY KEY REFERENCES configuration_items,
  platform  text NOT NULL,
  version   text NOT NULL
);
CREATE TABLE servers (
  ci_id       text PRIMARY KEY REFERENCES configuration_items,
  os_family   text NOT NULL,
  cpu_cores   integer NOT NULL,
  memory_gb   integer NOT NULL,
  hosting     text NOT NULL,
  ip_address  text NOT NULL
);
CREATE TABLE databases (
  ci_id          text PRIMARY KEY REFERENCES configuration_items,
  engine         text NOT NULL,
  size_gb        integer NOT NULL,
  backup_policy  text NOT NULL
);
CREATE TABLE network_devices (
  ci_id        text PRIMARY KEY REFERENCES configuration_items,
  device_kind  text NOT NULL,
  ip_address   text NOT NULL,
  port_count   integer NOT NULL,
  firmware     text NOT NULL
);
-- Dependencies, always from the item that needs to the item it needs.
CREATE TABLE ci_relations (
  source_ci      text NOT NULL REFERENCES configuration_items,
  target_ci      text NOT NULL REFERENCES configuration_items,
  relation_kind  text NOT NULL,
  PRIMARY KEY (source_ci, target_ci)
);

-- ---- service desk -------------------------------------------------------------------------------------------
CREATE SEQUENCE problem_no;
CREATE SEQUENCE change_no;
CREATE SEQUENCE incident_no;
CREATE SEQUENCE request_no;
CREATE TABLE problems (
  problem_id     text PRIMARY KEY DEFAULT 'PRB-' || nextval('servicedesk.problem_no'),
  title          text NOT NULL,
  status         text NOT NULL CHECK (status IN ('open', 'known_error', 'resolved')),
  category_code  text REFERENCES categories,
  ci_id          text REFERENCES configuration_items,
  team_id        text NOT NULL REFERENCES teams,
  owner          text REFERENCES agents,
  root_cause     text,
  workaround     text,
  opened_at      timestamptz NOT NULL DEFAULT now(),
  resolved_at    timestamptz
);
CREATE TABLE changes (
  change_id      text PRIMARY KEY DEFAULT 'CHG-' || nextval('servicedesk.change_no'),
  title          text NOT NULL,
  change_kind    text NOT NULL CHECK (change_kind IN ('standard', 'normal', 'emergency')),
  risk           text NOT NULL CHECK (risk IN ('low', 'medium', 'high')),
  status         text NOT NULL CHECK (status IN ('awaiting_approval', 'approved', 'rejected', 'in_progress',
                                                 'completed', 'failed', 'cancelled')),
  ci_id          text NOT NULL REFERENCES configuration_items,
  team_id        text NOT NULL REFERENCES teams,
  requested_by   text NOT NULL,   -- a Capisco user name; live requests may come from anybody signed in
  requested_at   timestamptz NOT NULL DEFAULT now(),
  approved_by    text,
  approved_at    timestamptz,
  planned_start  timestamptz NOT NULL,
  planned_end    timestamptz NOT NULL CHECK (planned_end > planned_start),
  finished_at    timestamptz,
  description    text,
  backout_plan   text,
  problem_id     text REFERENCES problems
);
CREATE TABLE tickets (
  ticket_id          text PRIMARY KEY,
  kind               text NOT NULL CHECK (kind IN ('incident', 'request')),
  title              text NOT NULL,
  description        text,
  category_code      text NOT NULL REFERENCES categories,
  priority           text NOT NULL CHECK (priority IN ('P1', 'P2', 'P3', 'P4')),
  status             text NOT NULL CHECK (status IN ('new', 'assigned', 'in_progress', 'waiting', 'resolved',
                                                     'closed')),
  channel            text NOT NULL,
  requester          text NOT NULL REFERENCES requesters,
  team_id            text NOT NULL REFERENCES teams,
  assignee           text REFERENCES agents,
  ci_id              text REFERENCES configuration_items,
  problem_id         text REFERENCES problems,
  change_id          text REFERENCES changes,
  opened_at          timestamptz NOT NULL,
  response_due_at    timestamptz NOT NULL,
  resolve_due_at     timestamptz NOT NULL,
  first_response_at  timestamptz,
  resolved_at        timestamptz,
  closed_at          timestamptz,
  escalation_level   smallint NOT NULL DEFAULT 0,
  escalated_at       timestamptz,
  reopened_count     smallint NOT NULL DEFAULT 0,
  resolution_code    text,
  resolution_note    text,
  satisfaction       smallint CHECK (satisfaction BETWEEN 1 AND 5),
  -- The ticket's conversation in Capisco's conversation store (its public reference, e.g. C-7KQ2M4XD): messages,
  -- internal notes and events live there. Empty for the archive, which predates the mailbox.
  conversation_ref   text UNIQUE,
  -- Who made the latest change (a Capisco user name, 'mail' or 'sla-watch').
  last_actor         text
);
-- Triage of incoming mail (deskworld/inbox.py): the first matching LIKE pattern of the highest weight (then the
-- longest) gives a new mail ticket its category and, where it does not depend on the site, its configuration item.
CREATE TABLE mail_routes (
  pattern        text PRIMARY KEY,
  category_code  text NOT NULL REFERENCES categories,
  weight         smallint NOT NULL DEFAULT 1,
  ci_id          text REFERENCES configuration_items
);
-- Values the installer notes for the workflows, e.g. the id of the desk's mail identity in Capisco.
CREATE TABLE desk_settings (
  name   text PRIMARY KEY,
  value  text NOT NULL
);
CREATE INDEX ON tickets (status);
CREATE INDEX ON tickets (assignee);
CREATE INDEX ON tickets (requester);
CREATE INDEX ON tickets (ci_id);
CREATE INDEX ON ci_relations (target_ci);
