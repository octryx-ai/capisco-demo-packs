-- Views the Service Desk pages read (schema servicedesk_cockpit). Plain views: every ticket a workflow writes shows
-- at once. Times are stored in UTC and shown in the company's time zone, Asia/Bangkok.
DROP SCHEMA IF EXISTS servicedesk_cockpit CASCADE;
CREATE SCHEMA servicedesk_cockpit;
SET search_path = servicedesk_cockpit, servicedesk;

-- "3 h 05 min", "2 d 4 h", "12 min" for a number of minutes (sign ignored).
CREATE FUNCTION servicedesk_cockpit.span_text(minutes numeric) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN minutes IS NULL THEN NULL
              WHEN abs(minutes) < 60 THEN round(abs(minutes))::int || ' min'
              WHEN abs(minutes) < 1440 THEN floor(abs(minutes) / 60)::int || ' h '
                                            || lpad((round(abs(minutes))::int % 60)::text, 2, '0') || ' min'
              ELSE floor(abs(minutes) / 1440)::int || ' d ' || floor((round(abs(minutes))::int % 1440) / 60)::int
                   || ' h' END
$$;

CREATE FUNCTION servicedesk_cockpit.local_text(ts timestamptz) RETURNS text
LANGUAGE sql STABLE AS $$ SELECT to_char(ts AT TIME ZONE 'Asia/Bangkok', 'DD Mon HH24:MI') $$;

-- Working minutes between two moments in the desk's hours (07:00-22:00 every day, Asia/Bangkok), the calendar the
-- service target clocks count in; negative when b is before a.
CREATE FUNCTION servicedesk_cockpit.working_minutes(a timestamptz, b timestamptz) RETURNS numeric
LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN a IS NULL OR b IS NULL THEN NULL
              ELSE sign(extract(epoch FROM b - a)) * coalesce((
                SELECT sum(greatest(0, extract(epoch FROM least(greatest(a, b), d + interval '22 hours')
                                                     - greatest(least(a, b), d + interval '7 hours')) / 60))
                FROM generate_series(date_trunc('day', least(a, b) AT TIME ZONE 'Asia/Bangkok'),
                                     date_trunc('day', greatest(a, b) AT TIME ZONE 'Asia/Bangkok'), interval '1 day') g(day),
                     LATERAL (SELECT g.day AT TIME ZONE 'Asia/Bangkok' AS d) x), 0) END
$$;

-- The minutes a ticket's targets count: a critical incident (P1) around the clock, every other ticket in desk hours.
CREATE FUNCTION servicedesk_cockpit.target_minutes(kind text, priority text, a timestamptz, b timestamptz)
RETURNS numeric LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN kind = 'incident' AND priority = 'P1' THEN extract(epoch FROM b - a) / 60
              ELSE servicedesk_cockpit.working_minutes(a, b) END
$$;

-- Working time as "3 h 05 min" or "12 min"; never days, a working day is not 24 hours.
CREATE FUNCTION servicedesk_cockpit.work_text(minutes numeric) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN minutes IS NULL THEN NULL
              WHEN abs(minutes) < 60 THEN round(abs(minutes))::int || ' min'
              ELSE floor(abs(minutes) / 60)::int || ' h ' || lpad((round(abs(minutes))::int % 60)::text, 2, '0') || ' min' END
$$;

-- The kind of a configuration item, from the top of its class tree.
CREATE VIEW ci_kind AS
SELECT ci.ci_id, coalesce(parent.class_code, cls.class_code) AS root_class,
       CASE coalesce(parent.class_code, cls.class_code)
         WHEN 'service' THEN 'Service' WHEN 'application' THEN 'Application' WHEN 'server' THEN 'Server'
         WHEN 'database' THEN 'Database' ELSE 'Network device' END AS kind
FROM configuration_items ci
JOIN ci_classes cls ON cls.class_code = ci.class_code
LEFT JOIN ci_classes parent ON parent.class_code = cls.parent_code;

-- Every ticket with names, labels and its live service level.
CREATE VIEW ticket_board AS
SELECT t.ticket_id, t.kind, initcap(t.kind) AS kind_text, t.title, t.description, t.priority,
       p.priority_label, t.priority || ' ' || p.priority_label AS priority_text,
       substr(t.priority, 2)::int AS priority_rank, t.status, replace(t.status, '_', ' ') AS status_text,
       t.channel, t.category_code, c.label AS category, coalesce(pc.label, c.label) AS category_group,
       t.team_id, tm.name AS team, t.assignee, coalesce(a.display_name, 'Unassigned') AS assignee_name,
       t.requester, r.display_name AS requester_name, r.department AS requester_department,
       rl.name AS requester_site, r.vip AS requester_vip,
       t.ci_id, ci.name AS ci_name, k.kind AS ci_kind, ci.status AS ci_status,
       t.problem_id, pr.title AS problem_title, pr.status AS problem_status,
       t.change_id, ch.title AS change_title, ch.status AS change_status,
       t.opened_at, t.response_due_at, t.resolve_due_at, t.first_response_at, t.resolved_at, t.closed_at,
       local_text(t.opened_at) AS opened_local, local_text(t.resolve_due_at) AS due_local,
       local_text(t.resolved_at) AS resolved_local,
       t.escalation_level, t.escalated_at, t.reopened_count, t.resolution_code, t.resolution_note, t.satisfaction,
       t.conversation_ref, t.conversation_ref IS NOT NULL AS has_conversation, s.is_open,
       CASE WHEN s.is_open AND NOT s.paused THEN round(target_minutes(t.kind, t.priority, now(), t.resolve_due_at))
       END AS minutes_left,
       CASE WHEN NOT s.is_open THEN CASE WHEN t.resolved_at <= t.resolve_due_at THEN 'met' ELSE 'missed' END
            WHEN s.paused THEN 'paused'
            WHEN now() > t.resolve_due_at THEN 'breached'
            WHEN target_minutes(t.kind, t.priority, now(), t.resolve_due_at) < 60 THEN 'due_1h'
            WHEN target_minutes(t.kind, t.priority, now(), t.resolve_due_at) < 240 THEN 'due_4h'
            ELSE 'on_track' END AS sla_state,
       CASE WHEN NOT s.is_open THEN CASE WHEN t.resolved_at <= t.resolve_due_at THEN 'Met'
                                         ELSE 'Missed by ' || work_text(target_minutes(t.kind, t.priority, t.resolve_due_at, t.resolved_at)) END
            WHEN s.paused THEN 'Paused, waiting for the requester'
            WHEN now() > t.resolve_due_at THEN 'Overdue ' || work_text(target_minutes(t.kind, t.priority, t.resolve_due_at, now()))
            ELSE work_text(target_minutes(t.kind, t.priority, now(), t.resolve_due_at)) || ' left' END AS sla_chip,
       CASE WHEN t.first_response_at IS NOT NULL THEN
                 CASE WHEN t.first_response_at <= t.response_due_at THEN 'met' ELSE 'missed' END
            WHEN now() > t.response_due_at THEN 'overdue' ELSE 'pending' END AS response_state,
       least(999, round(100 * target_minutes(t.kind, t.priority, t.opened_at, coalesce(t.resolved_at, now()))
                        / nullif(target_minutes(t.kind, t.priority, t.opened_at, t.resolve_due_at), 0)))::int AS sla_used_pct,
       round(extract(epoch FROM coalesce(t.resolved_at, now()) - t.opened_at) / 3600, 1) AS age_hours,
       span_text(extract(epoch FROM now() - t.opened_at) / 60) AS age_text,
       round(extract(epoch FROM t.resolved_at - t.opened_at) / 3600, 1) AS resolution_hours
FROM tickets t
-- A ticket with a conversation has its clocks in Capisco: they stand still while it waits for the requester, and the
-- workflows write the due times Capisco counted (desk hours) into the row. Archive tickets keep their clock times.
CROSS JOIN LATERAL (SELECT t.status IN ('new', 'assigned', 'in_progress', 'waiting') AS is_open,
                           t.status = 'waiting' AND t.conversation_ref IS NOT NULL AS paused) s
JOIN sla_policies p ON p.ticket_kind = t.kind AND p.priority = t.priority
JOIN categories c ON c.category_code = t.category_code
LEFT JOIN categories pc ON pc.category_code = c.parent_code
JOIN teams tm ON tm.team_id = t.team_id
LEFT JOIN agents a ON a.username = t.assignee
JOIN requesters r ON r.username = t.requester
LEFT JOIN locations rl ON rl.location_id = r.location_id
LEFT JOIN configuration_items ci ON ci.ci_id = t.ci_id
LEFT JOIN ci_kind k ON k.ci_id = t.ci_id
LEFT JOIN problems pr ON pr.problem_id = t.problem_id
LEFT JOIN changes ch ON ch.change_id = t.change_id;

-- Open tickets only, the queue and My work.
CREATE VIEW open_tickets AS SELECT * FROM ticket_board WHERE is_open;

-- Milestones of every ticket, read from the ticket's own times (the conversation itself lives in Capisco's
-- conversation store): opened, first answer, escalations, resolved, closed and the rating, with who was assigned.
CREATE VIEW ticket_timeline AS
SELECT t.ticket_id, m.at, to_char(m.at AT TIME ZONE 'Asia/Bangkok', 'YYYY-MM-DD HH24:MI') AS at_local, m.kind,
       m.kind_label, t.assignee, coalesce(a.display_name, 'Unassigned') AS assignee_name, t.requester,
       t.title || coalesce(' · ' || m.detail, '') AS body,
       CASE m.kind WHEN 'opened' THEN 'CirclePlus' WHEN 'answered' THEN 'MessageSquare' WHEN 'escalated' THEN 'Siren'
                   WHEN 'resolved' THEN 'CircleCheck' WHEN 'closed' THEN 'Archive' WHEN 'rated' THEN 'Star'
                   ELSE 'Circle' END AS icon,
       CASE m.kind WHEN 'escalated' THEN '#b3261e' WHEN 'resolved' THEN '#18794e' WHEN 'closed' THEN '#5b6472'
                   WHEN 'answered' THEN '#7a3fb0' WHEN 'opened' THEN '#1f5fa8' ELSE '#4f5b93' END AS color
FROM tickets t
CROSS JOIN LATERAL (VALUES
  ('opened', 'Opened', t.opened_at, CASE t.channel WHEN 'email' THEN 'by mail' ELSE 'via ' || t.channel END),
  ('answered', 'First answer', t.first_response_at, NULL),
  ('escalated', 'Escalated', t.escalated_at, 'level ' || t.escalation_level),
  ('resolved', 'Resolved', t.resolved_at, replace(t.resolution_code, '_', ' ')),
  ('closed', 'Closed', t.closed_at, NULL)) AS m(kind, kind_label, at, detail)
LEFT JOIN agents a ON a.username = t.assignee
WHERE m.at IS NOT NULL;

-- What each service reaches downwards (application, server, database, network), with the depth.
CREATE VIEW service_reach AS
WITH RECURSIVE reach(service_ci, ci_id, depth, path) AS (
  SELECT s.ci_id, s.ci_id, 0, ARRAY[s.ci_id] FROM services s
  UNION ALL
  SELECT reach.service_ci, r.target_ci, reach.depth + 1, reach.path || r.target_ci
  FROM reach JOIN ci_relations r ON r.source_ci = reach.ci_id
  WHERE reach.depth < 6 AND NOT r.target_ci = ANY (reach.path)
)
SELECT service_ci, ci_id, min(depth) AS depth FROM reach GROUP BY 1, 2;

-- Every configuration item with its kind, place and what is going on with it.
CREATE VIEW ci_catalogue AS
SELECT ci.ci_id, ci.name, ci.class_code, cls.label AS ci_class, k.kind, ci.status, ci.location_id,
       l.name AS location, l.city, l.country_code, ci.owner_team, tm.name AS team, ci.criticality,
       ci.environment, ci.installed_on,
       (SELECT count(*) FROM tickets t WHERE t.ci_id = ci.ci_id
          AND t.status IN ('new', 'assigned', 'in_progress', 'waiting')) AS open_tickets,
       (SELECT count(*) FROM tickets t WHERE t.ci_id = ci.ci_id AND t.opened_at > now() - interval '30 days')
         AS tickets_30d,
       (SELECT count(*) FROM changes c WHERE c.ci_id = ci.ci_id AND c.planned_start BETWEEN now()
          AND now() + interval '14 days' AND c.status IN ('approved', 'awaiting_approval')) AS changes_14d,
       (SELECT string_agg(DISTINCT sv.name, ', ') FROM service_reach sr
          JOIN configuration_items sv ON sv.ci_id = sr.service_ci
         WHERE sr.ci_id = ci.ci_id AND sr.service_ci <> ci.ci_id) AS used_by_services
FROM configuration_items ci
JOIN ci_classes cls ON cls.class_code = ci.class_code
JOIN ci_kind k ON k.ci_id = ci.ci_id
JOIN locations l ON l.location_id = ci.location_id
JOIN teams tm ON tm.team_id = ci.owner_team;

-- Dependencies as graph edges: labels, kinds (node icons), status (rings), countries (flags), relation (edge colour).
CREATE VIEW cmdb_edges AS
SELECT r.source_ci AS source, r.target_ci AS target, s.name AS source_label, t.name AS target_label,
       sk.kind AS source_group, tk.kind AS target_group, s.status AS source_status, t.status AS target_status,
       sl.country_code AS source_country, tl.country_code AS target_country, r.relation_kind AS outcome,
       s.class_code AS source_class, t.class_code AS target_class, sl.name AS source_location,
       tl.name AS target_location
FROM ci_relations r
JOIN configuration_items s ON s.ci_id = r.source_ci
JOIN configuration_items t ON t.ci_id = r.target_ci
JOIN ci_kind sk ON sk.ci_id = s.ci_id
JOIN ci_kind tk ON tk.ci_id = t.ci_id
JOIN locations sl ON sl.location_id = s.location_id
JOIN locations tl ON tl.location_id = t.location_id;

-- Changes with names, window in local time and the services they touch.
CREATE VIEW change_board AS
SELECT c.change_id, c.title, c.change_kind, initcap(c.change_kind) AS kind_text, c.risk, c.status,
       replace(c.status, '_', ' ') AS status_text, c.ci_id, ci.name AS ci_name, k.kind AS ci_kind,
       c.team_id, tm.name AS team, c.requested_by, coalesce(ra.display_name, c.requested_by) AS requested_by_name,
       c.requested_at, c.approved_by, coalesce(aa.display_name, c.approved_by) AS approved_by_name, c.approved_at,
       c.planned_start, c.planned_end, c.finished_at, c.description, c.backout_plan, c.problem_id,
       (c.planned_start AT TIME ZONE 'Asia/Bangkok')::date AS start_day,
       local_text(c.planned_start) || ' - ' || to_char(c.planned_end AT TIME ZONE 'Asia/Bangkok', 'HH24:MI')
         AS window_local,
       round(extract(epoch FROM c.planned_end - c.planned_start) / 3600, 1) AS duration_hours,
       c.planned_start > now() AS upcoming,
       CASE c.change_kind WHEN 'standard' THEN 'pre-approved' ELSE coalesce(c.approved_by, 'waiting for CAB') END
         AS approval,
       (SELECT string_agg(DISTINCT sv.name, ', ') FROM service_reach sr
          JOIN configuration_items sv ON sv.ci_id = sr.service_ci
         WHERE sr.ci_id = c.ci_id AND sr.service_ci <> c.ci_id) AS services,
       (SELECT count(*) FROM tickets t WHERE t.change_id = c.change_id) AS incidents
FROM changes c
JOIN configuration_items ci ON ci.ci_id = c.ci_id
JOIN ci_kind k ON k.ci_id = c.ci_id
JOIN teams tm ON tm.team_id = c.team_id
LEFT JOIN agents ra ON ra.username = c.requested_by
LEFT JOIN agents aa ON aa.username = c.approved_by;

CREATE VIEW problem_board AS
SELECT p.problem_id, p.title, p.status, replace(p.status, '_', ' ') AS status_text, p.category_code,
       c.label AS category, p.ci_id, ci.name AS ci_name, p.team_id, tm.name AS team, p.owner,
       a.display_name AS owner_name, p.root_cause, p.workaround, p.opened_at, p.resolved_at,
       local_text(p.opened_at) AS opened_local,
       (SELECT count(*) FROM tickets t WHERE t.problem_id = p.problem_id) AS incidents,
       (SELECT count(*) FROM tickets t WHERE t.problem_id = p.problem_id
          AND t.status IN ('new', 'assigned', 'in_progress', 'waiting')) AS open_incidents
FROM problems p
LEFT JOIN categories c ON c.category_code = p.category_code
LEFT JOIN configuration_items ci ON ci.ci_id = p.ci_id
JOIN teams tm ON tm.team_id = p.team_id
LEFT JOIN agents a ON a.username = p.owner;

-- Service levels of the last 30 days per team (resolved tickets) and the open backlog now.
CREATE VIEW team_service_levels AS
WITH resolved AS (
  SELECT team_id, count(*) AS resolved, count(*) FILTER (WHERE resolved_at <= resolve_due_at) AS met,
         count(*) FILTER (WHERE first_response_at <= response_due_at) AS response_met,
         percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM resolved_at - opened_at) / 3600)
           AS median_hours,
         avg(extract(epoch FROM resolved_at - opened_at) / 3600) AS mean_hours,
         avg(satisfaction) AS satisfaction
  FROM tickets WHERE resolved_at > now() - interval '30 days' GROUP BY team_id
), backlog AS (
  SELECT team_id, count(*) AS open_now, count(*) FILTER (WHERE resolve_due_at < now()) AS overdue_now
  FROM tickets WHERE status IN ('new', 'assigned', 'in_progress', 'waiting') GROUP BY team_id
)
SELECT tm.team_id, tm.name AS team, coalesce(r.resolved, 0) AS resolved_30d,
       round(100.0 * r.met / nullif(r.resolved, 0), 1) AS attainment_pct,
       round(100.0 * r.response_met / nullif(r.resolved, 0), 1) AS response_pct,
       round(r.median_hours::numeric, 1) AS median_hours, round(r.mean_hours::numeric, 1) AS mttr_hours,
       round(r.satisfaction::numeric, 2) AS satisfaction, coalesce(b.open_now, 0) AS open_now,
       coalesce(b.overdue_now, 0) AS overdue_now, 90 AS target_pct
FROM teams tm LEFT JOIN resolved r USING (team_id) LEFT JOIN backlog b USING (team_id);

-- Week by week: share of tickets resolved within target, per team and overall.
CREATE VIEW sla_weekly AS
SELECT date_trunc('week', resolved_at AT TIME ZONE 'Asia/Bangkok')::date AS week, t.team_id, tm.name AS team,
       count(*) AS resolved, round(100.0 * count(*) FILTER (WHERE resolved_at <= resolve_due_at) / count(*), 1)
         AS attainment_pct,
       round(avg(extract(epoch FROM resolved_at - opened_at) / 3600)::numeric, 1) AS mttr_hours
FROM tickets t JOIN teams tm USING (team_id)
WHERE resolved_at IS NOT NULL AND resolved_at > now() - interval '91 days'
GROUP BY 1, 2, 3;

-- Day by day: tickets opened, resolved and still open at the end of the day (Bangkok time).
CREATE VIEW daily_flow AS
WITH days AS (
  SELECT d::date AS day FROM generate_series((now() AT TIME ZONE 'Asia/Bangkok')::date - 89,
                                             (now() AT TIME ZONE 'Asia/Bangkok')::date, interval '1 day') d
)
SELECT days.day,
       (SELECT count(*) FROM tickets t WHERE (t.opened_at AT TIME ZONE 'Asia/Bangkok')::date = days.day) AS opened,
       (SELECT count(*) FROM tickets t WHERE (t.resolved_at AT TIME ZONE 'Asia/Bangkok')::date = days.day)
         AS resolved,
       (SELECT count(*) FROM tickets t WHERE t.opened_at < (days.day + 1) AT TIME ZONE 'Asia/Bangkok'
          AND (t.resolved_at IS NULL OR t.resolved_at >= (days.day + 1) AT TIME ZONE 'Asia/Bangkok')) AS open_at_end
FROM days;

-- Open tickets by age.
CREATE VIEW backlog_aging AS
SELECT ticket_id, team, priority, kind_text, category_group, round(age_hours / 24, 2) AS age_days,
       CASE WHEN age_hours < 24 THEN '1 under a day' WHEN age_hours < 72 THEN '2 one to three days'
            WHEN age_hours < 168 THEN '3 three to seven days' WHEN age_hours < 336 THEN '4 one to two weeks'
            ELSE '5 over two weeks' END AS age_bucket
FROM open_tickets;

-- Choice lists for forms and filters.
CREATE VIEW choice_agents AS
SELECT a.username AS value, a.display_name || ' · ' || t.name AS label, a.team_id, a.cab_member
FROM agents a JOIN teams t USING (team_id) WHERE a.active;
CREATE VIEW choice_categories AS
SELECT c.category_code AS value, coalesce(p.label || ' › ', '') || c.label AS label, c.ticket_kind, c.team_id
FROM categories c LEFT JOIN categories p ON p.category_code = c.parent_code WHERE c.ticket_kind IS NOT NULL;
CREATE VIEW choice_services AS
SELECT ci.ci_id AS value, ci.name AS label FROM services s JOIN configuration_items ci USING (ci_id);
CREATE VIEW choice_problems AS
SELECT problem_id AS value, problem_id || ' · ' || title AS label, status FROM problems WHERE status <> 'resolved';
CREATE VIEW choice_cis AS
SELECT ci.ci_id AS value, ci.name || ' · ' || k.kind AS label, k.kind FROM configuration_items ci
JOIN ci_kind k USING (ci_id);
