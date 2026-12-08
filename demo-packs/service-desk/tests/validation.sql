-- Row counts and integrity checks of the service-desk data (make validate).
SELECT 'configuration_items' AS what, count(*) AS n FROM servicedesk.configuration_items
UNION ALL SELECT 'ci_relations', count(*) FROM servicedesk.ci_relations
UNION ALL SELECT 'tickets', count(*) FROM servicedesk.tickets
UNION ALL SELECT 'mail_routes', count(*) FROM servicedesk.mail_routes
UNION ALL SELECT 'problems', count(*) FROM servicedesk.problems
UNION ALL SELECT 'changes', count(*) FROM servicedesk.changes
UNION ALL SELECT 'open tickets', count(*) FROM servicedesk.tickets WHERE status IN ('new', 'assigned', 'in_progress', 'waiting');

SELECT kind, count(*) AS tickets, count(*) FILTER (WHERE resolved_at <= resolve_due_at) AS met,
       count(*) FILTER (WHERE resolved_at > resolve_due_at) AS missed, count(*) FILTER (WHERE resolved_at IS NULL) AS open
FROM servicedesk.tickets GROUP BY kind ORDER BY kind;

SELECT k.kind, count(*) AS items FROM servicedesk_cockpit.ci_kind k GROUP BY 1 ORDER BY 1;

-- Each must be 0.
SELECT 'milestone before its ticket was opened' AS check, count(*) AS problems
FROM servicedesk_cockpit.ticket_timeline e
JOIN servicedesk.tickets t USING (ticket_id) WHERE e.at < t.opened_at
UNION ALL SELECT 'milestone in the future', count(*) FROM servicedesk_cockpit.ticket_timeline WHERE at > now()
UNION ALL SELECT 'archived ticket still open', count(*) FROM servicedesk.tickets
WHERE conversation_ref IS NULL AND status NOT IN ('resolved', 'closed') AND channel <> 'email'
UNION ALL SELECT 'mail route without its category', count(*) FROM servicedesk.mail_routes r
WHERE NOT EXISTS (SELECT 1 FROM servicedesk.categories c WHERE c.category_code = r.category_code)
UNION ALL SELECT 'resolved or closed without resolution time', count(*) FROM servicedesk.tickets
WHERE status IN ('resolved', 'closed') AND resolved_at IS NULL
UNION ALL SELECT 'open with a resolution time', count(*) FROM servicedesk.tickets
WHERE status IN ('new', 'assigned', 'in_progress', 'waiting') AND resolved_at IS NOT NULL
UNION ALL SELECT 'assignee from another team', count(*) FROM servicedesk.tickets t
JOIN servicedesk.agents a ON a.username = t.assignee WHERE a.team_id <> t.team_id
UNION ALL SELECT 'assigned status without assignee', count(*) FROM servicedesk.tickets
WHERE status <> 'new' AND assignee IS NULL
UNION ALL SELECT 'CI without its kind row', count(*) FROM servicedesk.configuration_items ci
WHERE (SELECT count(*) FROM (SELECT ci_id FROM servicedesk.services UNION ALL SELECT ci_id FROM servicedesk.applications
       UNION ALL SELECT ci_id FROM servicedesk.servers UNION ALL SELECT ci_id FROM servicedesk.databases
       UNION ALL SELECT ci_id FROM servicedesk.network_devices) k WHERE k.ci_id = ci.ci_id) <> 1
UNION ALL SELECT 'service that reaches no server', count(*) FROM servicedesk.services s
WHERE NOT EXISTS (SELECT 1 FROM servicedesk_cockpit.service_reach r JOIN servicedesk_cockpit.ci_kind k USING (ci_id)
                  WHERE r.service_ci = s.ci_id AND k.kind IN ('Server', 'Network device'))
UNION ALL SELECT 'change approved by its requester', count(*) FROM servicedesk.changes WHERE approved_by = requested_by
UNION ALL SELECT 'normal change done without approval', count(*) FROM servicedesk.changes
WHERE change_kind <> 'standard' AND status IN ('completed', 'failed', 'in_progress', 'approved') AND approved_by IS NULL;
