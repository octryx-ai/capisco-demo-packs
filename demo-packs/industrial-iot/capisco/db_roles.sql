-- Database roles for Capisco; install.py creates the roles, sets their passwords and CONNECT, then runs this file.
-- Safe to run repeatedly. Revokes first so a re-run never leaves wider grants behind.

-- capisco_reader: the "Plant data (demo)" data source. SELECT on schema industrial and nothing else.
REVOKE ALL ON ALL TABLES IN SCHEMA industrial FROM capisco_reader;
REVOKE ALL ON SCHEMA public FROM capisco_reader;
GRANT USAGE ON SCHEMA industrial TO capisco_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA industrial TO capisco_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA industrial GRANT SELECT ON TABLES TO capisco_reader;
-- The plant cockpit and Machine 360 views (schema industrial_cockpit): SELECT only.
REVOKE ALL ON ALL TABLES IN SCHEMA industrial_cockpit FROM capisco_reader;
GRANT USAGE ON SCHEMA industrial_cockpit TO capisco_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA industrial_cockpit TO capisco_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA industrial_cockpit GRANT SELECT ON TABLES TO capisco_reader;
-- Even a statement that slips through the application cannot write in this role's sessions.
ALTER ROLE capisco_reader SET default_transaction_read_only = on;
ALTER ROLE capisco_reader SET search_path = industrial, industrial_cockpit;
-- The cockpit views over-estimate their rows, so JIT compiling would cost more (about 0.8 s) than running them.
ALTER ROLE capisco_reader SET jit = off;

-- capisco_wo_writer: the "Work order decisions (demo)" data source used only by the approval workflow.
-- It reads work_orders and may change only status and approved_by there; no other table, no INSERT or DELETE.
REVOKE ALL ON ALL TABLES IN SCHEMA industrial FROM capisco_wo_writer;
REVOKE ALL ON SCHEMA public FROM capisco_wo_writer;
REVOKE ALL ON ALL TABLES IN SCHEMA industrial_cockpit FROM capisco_wo_writer;
REVOKE ALL ON SCHEMA industrial_cockpit FROM capisco_wo_writer;
GRANT USAGE ON SCHEMA industrial TO capisco_wo_writer;
GRANT SELECT ON industrial.work_orders TO capisco_wo_writer;
GRANT UPDATE (status, approved_by) ON industrial.work_orders TO capisco_wo_writer;
ALTER ROLE capisco_wo_writer SET search_path = industrial;
