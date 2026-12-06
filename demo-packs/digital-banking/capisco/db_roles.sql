-- Database role for Capisco; install.py creates the role, sets its password and CONNECT, then runs this file.
-- Safe to run repeatedly. Revokes first so a re-run never leaves wider grants behind.
-- capisco_bank_reader: the "Bank history (demo)" data source. SELECT on the history and the cockpit views only;
-- every live change (payments, card freezes) goes through the external services, never through the database.
REVOKE ALL ON ALL TABLES IN SCHEMA banking FROM capisco_bank_reader;
REVOKE ALL ON SCHEMA public FROM capisco_bank_reader;
GRANT USAGE ON SCHEMA banking TO capisco_bank_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA banking TO capisco_bank_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA banking GRANT SELECT ON TABLES TO capisco_bank_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA banking_cockpit FROM capisco_bank_reader;
GRANT USAGE ON SCHEMA banking_cockpit TO capisco_bank_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA banking_cockpit TO capisco_bank_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA banking_cockpit GRANT SELECT ON TABLES TO capisco_bank_reader;
-- Even a statement that slips through the application cannot write in this role's sessions.
ALTER ROLE capisco_bank_reader SET default_transaction_read_only = on;
ALTER ROLE capisco_bank_reader SET search_path = banking_cockpit, banking;
ALTER ROLE capisco_bank_reader SET jit = off;
