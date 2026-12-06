-- Database roles for Capisco; install.py creates the roles, sets their passwords and CONNECT, then runs this file.
-- Safe to run repeatedly. Revokes first so a re-run never leaves wider grants behind.

-- capisco_retail_reader: the "Retail data (demo)" data source. SELECT on schemas retail and retail_cockpit only.
REVOKE ALL ON ALL TABLES IN SCHEMA retail FROM capisco_retail_reader;
REVOKE ALL ON SCHEMA public FROM capisco_retail_reader;
GRANT USAGE ON SCHEMA retail TO capisco_retail_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA retail TO capisco_retail_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA retail GRANT SELECT ON TABLES TO capisco_retail_reader;
-- The cockpit tables and views (schema retail_cockpit): SELECT only.
REVOKE ALL ON ALL TABLES IN SCHEMA retail_cockpit FROM capisco_retail_reader;
GRANT USAGE ON SCHEMA retail_cockpit TO capisco_retail_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA retail_cockpit TO capisco_retail_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA retail_cockpit GRANT SELECT ON TABLES TO capisco_retail_reader;
-- Even a statement that slips through the application cannot write in this role's sessions.
ALTER ROLE capisco_retail_reader SET default_transaction_read_only = on;
ALTER ROLE capisco_retail_reader SET search_path = retail_cockpit, retail;
ALTER ROLE capisco_retail_reader SET jit = off;

-- capisco_refund_writer: the "Refund decisions (demo)" data source used only by the approval workflow.
-- It reads refund_requests and may change only status and approver there; no other table, no INSERT or DELETE.
REVOKE ALL ON ALL TABLES IN SCHEMA retail FROM capisco_refund_writer;
REVOKE ALL ON SCHEMA public FROM capisco_refund_writer;
REVOKE ALL ON ALL TABLES IN SCHEMA retail_cockpit FROM capisco_refund_writer;
REVOKE ALL ON SCHEMA retail_cockpit FROM capisco_refund_writer;
GRANT USAGE ON SCHEMA retail TO capisco_refund_writer;
GRANT SELECT ON retail.refund_requests TO capisco_refund_writer;
GRANT UPDATE (status, approver) ON retail.refund_requests TO capisco_refund_writer;
ALTER ROLE capisco_refund_writer SET search_path = retail;
