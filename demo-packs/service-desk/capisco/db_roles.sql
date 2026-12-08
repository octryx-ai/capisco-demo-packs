-- Database roles for Capisco; install.py creates the roles, sets their passwords and CONNECT, then runs this file.
-- Safe to run repeatedly. Revokes first so a re-run never leaves wider grants behind.

-- capisco_desk_reader: the "Service desk data (demo)" data source of the pages and of ontology detection.
-- SELECT on schemas servicedesk and servicedesk_cockpit only; its sessions cannot write.
REVOKE ALL ON ALL TABLES IN SCHEMA servicedesk FROM capisco_desk_reader;
REVOKE ALL ON SCHEMA public FROM capisco_desk_reader;
GRANT USAGE ON SCHEMA servicedesk TO capisco_desk_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA servicedesk TO capisco_desk_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA servicedesk GRANT SELECT ON TABLES TO capisco_desk_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA servicedesk_cockpit FROM capisco_desk_reader;
GRANT USAGE ON SCHEMA servicedesk_cockpit TO capisco_desk_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA servicedesk_cockpit TO capisco_desk_reader;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA servicedesk_cockpit TO capisco_desk_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA servicedesk_cockpit GRANT SELECT ON TABLES TO capisco_desk_reader;
ALTER ROLE capisco_desk_reader SET default_transaction_read_only = on;
ALTER ROLE capisco_desk_reader SET search_path = servicedesk_cockpit, servicedesk;
ALTER ROLE capisco_desk_reader SET jit = off;

-- capisco_desk_writer: the "Service desk records (demo)" data source, used only by the workflows.
-- It reads what the workflows check, adds tickets (from mail), staff, problems and changes, and changes only the
-- columns a ticket action touches. No DELETE anywhere, nothing on the CMDB, nothing on the cockpit views. Messages,
-- notes and events are not written here: they go to the ticket's conversation in Capisco.
REVOKE ALL ON ALL TABLES IN SCHEMA servicedesk FROM capisco_desk_writer;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA servicedesk FROM capisco_desk_writer;
REVOKE ALL ON SCHEMA public FROM capisco_desk_writer;
REVOKE ALL ON ALL TABLES IN SCHEMA servicedesk_cockpit FROM capisco_desk_writer;
REVOKE ALL ON SCHEMA servicedesk_cockpit FROM capisco_desk_writer;
GRANT USAGE ON SCHEMA servicedesk TO capisco_desk_writer;
GRANT SELECT ON servicedesk.tickets, servicedesk.agents, servicedesk.requesters, servicedesk.categories,
  servicedesk.sla_policies, servicedesk.problems, servicedesk.changes, servicedesk.configuration_items,
  servicedesk.teams, servicedesk.mail_routes, servicedesk.desk_settings TO capisco_desk_writer;
GRANT INSERT (kind, title, description, category_code, priority, channel, requester, assignee, ci_id,
  conversation_ref, last_actor) ON servicedesk.tickets TO capisco_desk_writer;
GRANT UPDATE (status, assignee, team_id, priority, escalation_level, problem_id, resolution_code, resolution_note,
  satisfaction, first_response_at, response_due_at, resolve_due_at, last_actor) ON servicedesk.tickets
  TO capisco_desk_writer;
GRANT INSERT (username, display_name, department, location_id) ON servicedesk.requesters TO capisco_desk_writer;
GRANT INSERT (title, status, category_code, ci_id, team_id, owner, workaround) ON servicedesk.problems
  TO capisco_desk_writer;
GRANT INSERT (title, change_kind, risk, status, ci_id, team_id, requested_by, approved_by, approved_at,
  planned_start, planned_end, description, backout_plan) ON servicedesk.changes TO capisco_desk_writer;
GRANT UPDATE (status, approved_by, approved_at, finished_at) ON servicedesk.changes TO capisco_desk_writer;
GRANT USAGE ON SEQUENCE servicedesk.problem_no, servicedesk.change_no, servicedesk.incident_no,
  servicedesk.request_no TO capisco_desk_writer;
ALTER ROLE capisco_desk_writer SET search_path = servicedesk;
