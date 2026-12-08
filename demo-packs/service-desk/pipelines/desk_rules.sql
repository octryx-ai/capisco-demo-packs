-- Rules of the service desk that hold for every write, wherever it comes from (Capisco workflows included).
-- load.py runs this after the CSV files are loaded:
--   * a new ticket gets its number, team, status and SLA targets;
--   * a change of priority moves the targets of an archive ticket (live tickets have Capisco's clocks); an escalation, a resolution, a closure and a reopening set their times
--     and counters.
-- What happened on a ticket (messages, notes, events) is not logged here: the workflows write it into the ticket's
-- conversation in Capisco. The functions run as their owner (SECURITY DEFINER).
SET search_path = servicedesk;

SELECT setval('servicedesk.incident_no', coalesce((SELECT max(substr(ticket_id, 5)::int) FROM servicedesk.tickets
                                                  WHERE kind = 'incident'), 24000));
SELECT setval('servicedesk.request_no', coalesce((SELECT max(substr(ticket_id, 5)::int) FROM servicedesk.tickets
                                                 WHERE kind = 'request'), 51000));
SELECT setval('servicedesk.problem_no', coalesce((SELECT max(substr(problem_id, 5)::int) FROM servicedesk.problems),
                                                 300));
SELECT setval('servicedesk.change_no', coalesce((SELECT max(substr(change_id, 5)::int) FROM servicedesk.changes),
                                                4100));

CREATE OR REPLACE FUNCTION servicedesk.prepare_ticket() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = servicedesk, pg_temp AS $$
DECLARE
  policy servicedesk.sla_policies%ROWTYPE;
BEGIN
  NEW.priority := coalesce(NEW.priority, 'P3');
  IF NEW.kind = 'request' AND NEW.priority = 'P1' THEN
    NEW.priority := 'P2';    -- a request is never critical
  END IF;
  NEW.ticket_id := coalesce(NEW.ticket_id, CASE NEW.kind WHEN 'incident' THEN 'INC-' || nextval('servicedesk.incident_no')
                                                     ELSE 'REQ-' || nextval('servicedesk.request_no') END);
  NEW.opened_at := coalesce(NEW.opened_at, now());
  NEW.status := coalesce(NEW.status, CASE WHEN NEW.assignee IS NULL THEN 'new' ELSE 'assigned' END);
  NEW.team_id := coalesce(NEW.team_id, (SELECT team_id FROM categories WHERE category_code = NEW.category_code), 'SD');
  SELECT * INTO policy FROM sla_policies WHERE ticket_kind = NEW.kind AND priority = NEW.priority;
  NEW.response_due_at := coalesce(NEW.response_due_at, NEW.opened_at + make_interval(mins => policy.response_minutes));
  NEW.resolve_due_at := coalesce(NEW.resolve_due_at, NEW.opened_at + make_interval(mins => policy.resolve_minutes));
  RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION servicedesk.apply_ticket_change() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = servicedesk, pg_temp AS $$
DECLARE
  policy servicedesk.sla_policies%ROWTYPE;
BEGIN
  IF NEW.assignee IS DISTINCT FROM OLD.assignee AND NEW.assignee IS NOT NULL AND NEW.status = 'new' THEN
    NEW.status := 'assigned';
  END IF;
  IF NEW.priority IS DISTINCT FROM OLD.priority AND NEW.conversation_ref IS NULL THEN
    -- The targets follow the new priority, counted from when the ticket was opened. A ticket with a conversation has
    -- its clocks in Capisco, which keep the policy they were started with; the workflows write their due times.
    SELECT * INTO policy FROM sla_policies WHERE ticket_kind = NEW.kind AND priority = NEW.priority;
    NEW.response_due_at := NEW.opened_at + make_interval(mins => policy.response_minutes);
    NEW.resolve_due_at := NEW.opened_at + make_interval(mins => policy.resolve_minutes);
  END IF;
  IF NEW.escalation_level > OLD.escalation_level THEN
    NEW.escalated_at := now();
  END IF;
  IF NEW.status IS DISTINCT FROM OLD.status THEN
    IF NEW.status = 'resolved' THEN
      NEW.resolved_at := coalesce(NEW.resolved_at, now());
    ELSIF NEW.status = 'closed' THEN
      NEW.closed_at := coalesce(NEW.closed_at, now());
    ELSIF OLD.status IN ('resolved', 'closed') THEN
      NEW.reopened_count := OLD.reopened_count + 1;
      NEW.resolved_at := NULL;
      NEW.closed_at := NULL;
      NEW.resolution_code := NULL;
    END IF;
  END IF;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS prepare_ticket ON servicedesk.tickets;
DROP TRIGGER IF EXISTS apply_ticket_change ON servicedesk.tickets;
CREATE TRIGGER prepare_ticket BEFORE INSERT ON servicedesk.tickets FOR EACH ROW EXECUTE FUNCTION servicedesk.prepare_ticket();
CREATE TRIGGER apply_ticket_change BEFORE UPDATE ON servicedesk.tickets FOR EACH ROW
  EXECUTE FUNCTION servicedesk.apply_ticket_change();
