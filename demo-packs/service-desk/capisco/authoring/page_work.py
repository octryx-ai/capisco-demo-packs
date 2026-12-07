"""My work (the agent's own queue, start page) and Service desk (the team queue with assignment)."""
from __future__ import annotations

import content_model as model
from desk_kit import (PRIORITY_CHIP, PURPLE, SLA_CHIP, action_button, chip, place, progress, sized, timeline,
                      work_list)
from layout_kit import (as_json, badge_column, column_config, filterbar, grid, heading, page, query, row,
                        select_filter, text, widget)

C = model.C
# Whose work: the signed-in agent, or the agent chosen in "Show the work of" (team leads, administrators).
ME = "coalesce(nullif('${filter.agent}', ''), '${user.username}')"
TONE = ("CASE sla_state WHEN 'breached' THEN 'critical' WHEN 'due_1h' THEN 'serious' WHEN 'due_4h' THEN 'warning' "
        "ELSE 'good' END AS tone")


def my_work(ds: dict, ids: dict) -> dict:
    tickets = ds["Ticket board"]
    queries = [
        query("me", tickets, f"""SELECT a.username, a.display_name, t.name AS team, a.team_id,
                                        (SELECT count(*) FROM {C}.open_tickets o WHERE o.assignee = a.username) AS open_now
                                 FROM servicedesk.agents a JOIN servicedesk.teams t USING (team_id)
                                 WHERE a.username = {ME}""", "The agent whose work is shown"),
        query("headline", tickets, f"""SELECT coalesce((SELECT display_name FROM servicedesk.agents
                                                 WHERE username = {ME}), 'My work') AS title""",
              "Page title: the agent's name, or My work"),
        query("not_agent", tickets, f"""SELECT 1 AS shown WHERE NOT EXISTS (SELECT 1 FROM servicedesk.agents
                                        WHERE username = {ME})""", "One row when the signed-in person is no agent"),
        query("agents", tickets, f"SELECT value, label FROM {C}.choice_agents ORDER BY label", "Agents to choose from"),
        query("queue", tickets, f"""SELECT *, {TONE} FROM {C}.open_tickets WHERE assignee = {ME}
                                    ORDER BY CASE WHEN status = 'waiting' THEN 1 ELSE 0 END, minutes_left""",
              "My open tickets, most urgent first", limit=60),
        query("waiting", tickets, f"""SELECT *, {TONE} FROM {C}.open_tickets WHERE assignee = {ME}
                                      AND status = 'waiting' ORDER BY minutes_left""", "Mine, waiting for the requester"),
        query("team_new", tickets, f"""SELECT *, {TONE} FROM {C}.open_tickets WHERE assignee IS NULL
                                       AND team_id = (SELECT team_id FROM servicedesk.agents WHERE username = {ME})
                                       ORDER BY priority, minutes_left""", "Unassigned in my team"),
        query("scores", tickets, f"""SELECT count(*) FILTER (WHERE resolved_at IS NOT NULL) AS resolved,
                   coalesce(round(100.0 * count(*) FILTER (WHERE resolved_at <= resolve_due_at)
                                  / nullif(count(*) FILTER (WHERE resolved_at IS NOT NULL), 0)), 0) AS on_time_pct,
                   coalesce(round(100.0 * count(*) FILTER (WHERE first_response_at <= response_due_at)
                                  / nullif(count(*) FILTER (WHERE first_response_at IS NOT NULL), 0)), 0)
                     AS answered_pct,
                   coalesce(round(avg(satisfaction) * 20), 0) AS happy_pct
                 FROM {C}.ticket_board WHERE assignee = {ME} AND opened_at > now() - interval '30 days'""",
              "My last 30 days"),
        query("activity", ds["Ticket timeline"], f"""SELECT e.*, e.ticket_id || ' · ' || e.kind_label AS headline
                 FROM {C}.ticket_timeline e WHERE e.assignee = {ME} ORDER BY e.at DESC LIMIT 25""",
              "Latest milestones of my tickets"),
    ]
    ticket_link = {"pageId": ids["Ticket"], "params": {"ticket_id": "ticket_id"}, "requiredParams": ["ticket_id"]}
    head = row("mw-head", place([
        [heading("mw-title", "{{queries.headline.data[0].title}}", span=7, level="h1", icon="Inbox"),
         widget("mw-filter", "filterbar", 0, 5, "", displayMode="fields", filters=as_json([
             {"name": "agent", "label": "Show the work of", "type": "select", "optionsQuery": "agents",
              "valueField": "value", "labelField": "label"}]))],
        [text("mw-context", "{{queries.me.data[0].team}} · {{queries.me.data[0].open_now}} open tickets assigned · "
                            "times in Bangkok time", span=9),
         action_button("mw-take", "Take next ticket", model.WF_TAKE_NEXT, {}, 0, 3, "HandHelping", "primary",
                       success="Taken. It is now at the top of your list.")],
    ]), columnFlow="rows", stackGap=6)
    for item in head["components"]:
        if item["id"] in ("mw-context", "mw-take"):
            item["properties"]["visibleWhen"] = "{{queries.me.data.length}}"
    hint = row("mw-hint", [widget("mw-hint-card", "card", 0, 12, "<p>You are signed in as someone who is not on an IT "
                                  "team, so nothing is assigned to you. Choose a person under <b>Show the work of</b>, "
                                  "or open the <b>Service desk</b> queue.</p>", title="Not on an IT team",
                                  icon="Info", iconColor=PURPLE, shadow="none", bodyIsHtml="true")],
               visibleWhen="{{queries.not_agent.data.length}}")
    rings = row("mw-rings", place([[
        progress("mw-ring-time", "Resolved within target · 30 days", "{{queries.scores.data[0].on_time_pct}}", span=3,
                 variant="ring", bands=[{"max": 80, "color": "#b3261e"}, {"max": 90, "color": "#c27c0e"},
                                        {"max": 100, "color": "#18794e"}]),
        progress("mw-ring-answer", "First answer within target · 30 days", "{{queries.scores.data[0].answered_pct}}",
                 span=3, variant="ring", bands=[{"max": 80, "color": "#b3261e"}, {"max": 90, "color": "#c27c0e"},
                                                {"max": 100, "color": "#18794e"}]),
        progress("mw-ring-happy", "Requester satisfaction · 30 days", "{{queries.scores.data[0].happy_pct}}", span=3,
                 variant="ring", bands=[{"max": 60, "color": "#b3261e"}, {"max": 80, "color": "#c27c0e"},
                                        {"max": 100, "color": "#18794e"}]),
        work_list("mw-team-new", "Unassigned in my team", "team_new", 0, 3, ticket_link,
                  "Nothing waiting for an owner", subtitleTemplate="${priority_text} · ${age_text} old",
                  valueTemplate=""),
    ]]), columnFlow="rows", visibleWhen="{{queries.me.data.length}}", appearance="panel")
    card = [
        chip("mw-card-priority", "{{row.priority}}", PRIORITY_CHIP, 0, 2, size="sm"),
        widget("mw-card-title", "card", 2, 7,
               "<p><a href=\"/appbuilder/" + str(ids["Ticket"]) + "/view?ticket_id={{row.ticket_id}}\"><b>"
               "{{row.ticket_id}}</b> · {{row.title}}</a></p><p>{{row.requester_name}} · {{row.requester_site}} · "
               "{{row.category}} · opened {{row.opened_local}}</p>",
               title="", shadow="none", borderWidth="0", padding="0", bodyIsHtml="true", background="transparent"),
        chip("mw-card-sla", "{{row.sla_state}}", SLA_CHIP, 9, 3, size="sm"),
        widget("mw-card-status", "badge", 0, 2, "", valueTemplate="{{row.status_text}}",
               mapping=as_json({"*": {"color": "#6b7280"}}), variant="outline", size="sm"),
        progress("mw-card-bar", "{{row.sla_chip}} · due {{row.due_local}}", "{{row.sla_used_pct}}", 2, 10,
                 showPercent="false", barHeight="6"),
    ]
    for item in card[:3]:
        item["columnRow"] = 0
    for item in card[3:]:
        item["columnRow"] = 1
    cards = row("mw-cards", card, repeatQuery="queue", repeatKeyField="ticket_id", repeatLimit=40,
                repeatEmptyText="Nothing assigned. Take the next ticket of your team.", appearance="list-row",
                columnFlow="rows", stackGap=4, visibleWhen="{{queries.me.data.length}}")
    side = row("mw-side", place([
        [heading("mw-queue-title", "My open tickets, most urgent first", span=12, level="h3", icon="ListOrdered")],
    ]), visibleWhen="{{queries.me.data.length}}")
    lists = row("mw-lists", place([[
        work_list("mw-waiting", "Waiting for the requester", "waiting", 0, 6, ticket_link, "Nothing waits for an answer",
                  subtitleTemplate="${requester_name} · since ${age_text}"),
        timeline("mw-activity", "Latest on my tickets", "activity", 0, 6, titleField="${headline}",
                 emptyText="Nothing happened on your tickets lately"),
    ]]), visibleWhen="{{queries.me.data.length}}")
    for item in lists["components"]:
        sized(item, 360)
    return page("My work", [head, hint, rings, side, cards, lists], queries)


QUEUE_COLUMNS = {
    "ticket_id": column_config("Ticket", width=125),
    "sla_state": badge_column("SLA", ["breached", "due_1h", "due_4h", "on_track"], 110),
    "sla_chip": column_config("Working time left", width=170),
    "priority": badge_column("Priority", ["P1", "P2", "P3", "P4"], 135),
    "title": column_config("Title", width=280),
    "status": badge_column("Status", ["new", "assigned", "in_progress", "waiting"], 115),
    "assignee_name": column_config("Assignee", width=150),
    "team": column_config("Team", width=170),
    "kind": badge_column("Kind", ["incident", "request"], 95),
    "category": column_config("Category", width=170),
    "requester_name": column_config("Requester", width=150),
    "requester_site": column_config("Site", width=140),
    "ci_name": column_config("CI", width=130),
    "opened_at": column_config("Opened", "timestamp", 120),
    "escalation_level": column_config("Escalated", "number", 95, decimals=0),
    "problem_id": column_config("Problem", width=95),
}


def service_desk(ds: dict, ids: dict) -> dict:
    tickets = ds["Ticket board"]
    where = """('${filter.team}' = '' OR team_id = '${filter.team}')
       AND ('${filter.priority}' = '' OR priority = '${filter.priority}')
       AND ('${filter.sla}' = '' OR sla_state = '${filter.sla}')
       AND ('${filter.kind}' = '' OR kind = '${filter.kind}')
       AND ('${filter.owner}' = '' OR ('${filter.owner}' = 'none' AND assignee IS NULL)
            OR ('${filter.owner}' = 'me' AND assignee = '${user.username}'))
       AND ('${param.ci_id}' = '' OR ci_id = '${param.ci_id}')
       AND ('${filter.search}' = '' OR ticket_id ILIKE '%' || '${filter.search}' || '%'
            OR title ILIKE '%' || '${filter.search}' || '%' OR requester_name ILIKE '%' || '${filter.search}' || '%')"""
    queries = [
        query("queue", tickets, f"SELECT * FROM {C}.open_tickets WHERE {where} ORDER BY minutes_left",
              "Open tickets matching the filters, most urgent first", limit=500),
        query("counts", tickets, f"""SELECT count(*) FILTER (WHERE sla_state = 'breached') || ' overdue' AS overdue,
                   count(*) FILTER (WHERE sla_state = 'due_1h') || ' due within 1 h' AS within_1h,
                   count(*) FILTER (WHERE sla_state = 'due_4h') || ' due within 4 h' AS within_4h,
                   count(*) FILTER (WHERE assignee IS NULL) || ' unassigned' AS unassigned,
                   count(*) FILTER (WHERE status = 'waiting') || ' waiting for requester' AS waiting,
                   count(*) || ' open' AS open_count
                 FROM {C}.open_tickets WHERE {where}""", "Counts for the chips"),
        query("agents", tickets, f"SELECT value, label FROM {C}.choice_agents ORDER BY label", "Agents"),
        query("teams", tickets, "SELECT team_id AS value, name AS label FROM servicedesk.teams ORDER BY name", "Teams"),
        query("mix", tickets, f"""SELECT team, category_group, category, count(*) AS tickets FROM {C}.open_tickets
                                  WHERE {where} GROUP BY 1, 2, 3""", "Open work by team and category"),
    ]
    filters = [
        {"name": "search", "label": "Search", "type": "text", "placeholder": "Ticket, title or requester"},
        {"name": "team", "label": "Team", "type": "select", "optionsQuery": "teams", "valueField": "value",
         "labelField": "label"},
        select_filter("priority", "Priority", [("P1", "P1 Critical"), ("P2", "P2 High"), ("P3", "P3 Moderate"),
                                               ("P4", "P4 Low")]),
        select_filter("sla", "SLA", [("breached", "Overdue"), ("due_1h", "Under 1 h"), ("due_4h", "Under 4 h"),
                                     ("on_track", "On track")]),
        select_filter("kind", "Kind", [("incident", "Incidents"), ("request", "Requests")]),
        select_filter("owner", "Owner", [("none", "Unassigned"), ("me", "Mine")]),
    ]
    chips = [chip("sd-chip-overdue", "{{queries.counts.data[0].overdue}}", {"*": {"color": "#b3261e",
                                                                                   "icon": "Siren"}}, span=2),
             chip("sd-chip-1h", "{{queries.counts.data[0].within_1h}}", {"*": {"color": "#b3261e",
                                                                               "icon": "AlarmClock"}}, span=2),
             chip("sd-chip-4h", "{{queries.counts.data[0].within_4h}}", {"*": {"color": "#c27c0e",
                                                                               "icon": "Clock3"}}, span=2),
             chip("sd-chip-unassigned", "{{queries.counts.data[0].unassigned}}", {"*": {"color": PURPLE,
                                                                                        "icon": "UserX"}}, span=2),
             chip("sd-chip-waiting", "{{queries.counts.data[0].waiting}}", {"*": {"color": "#6b7280",
                                                                                  "icon": "Hourglass"}}, span=2),
             chip("sd-chip-open", "{{queries.counts.data[0].open_count}}", {"*": {"color": "#2f6fb3",
                                                                                  "icon": "Inbox"}}, span=2)]
    actions = [
        {"id": "assign", "label": "Assign", "icon": "UserCheck", "actionType": "workflow",
         "workflow": model.WF_ASSIGN, "workflowFields": "ticket_id", "requiresSelection": True,
         "multiSelectAllowed": False, "requestFields": as_json([
             {"name": "assignee", "label": "Assign to", "type": "select", "optionsQuery": "agents",
              "mandatory": True},
             {"name": "note", "label": "Note for the assignee", "type": "text", "mandatory": False}]),
         "successMessage": "Assigned. The ticket's conversation shows who assigned it to whom."},
        {"id": "escalate", "label": "Escalate", "icon": "Siren", "actionType": "workflow",
         "workflow": model.WF_ESCALATE, "workflowFields": "ticket_id", "requiresSelection": True,
         "multiSelectAllowed": False, "requestFields": as_json([
             {"name": "reason", "label": "Why", "type": "text", "mandatory": True},
             {"name": "raise_priority", "label": "Raise the priority by one step", "type": "select",
              "options": [{"value": "no", "label": "No"}, {"value": "yes", "label": "Yes"}], "default": "no",
              "mandatory": True}]),
         "confirmationRequired": True, "confirmationMessage": "Escalate the selected ticket?"},
    ]
    queue = grid("sd-queue", "Open tickets", "queue", 0, 12, QUEUE_COLUMNS, page_size=30, max_height=700,
                 showActionBar="true", actionButtons=actions,
                 linkColumns={"ticket_id": {"pageId": ids["Ticket"], "params": {"ticket_id": "ticket_id"},
                                            "requiredParams": ["ticket_id"]}})
    mix = sized(widget("sd-mix", "sunburst", 0, 12, "Open work by team and category", queryName="mix",
                       levelFields="team,category_group,category", valueField="tickets", valueFormat="integer",
                       colorScheme="stable", exportMenu="false", showNotes="false", chartHeight="340"), 460)
    return page("Service desk", [
        row("sd-head", [heading("sd-title", "Service desk queue", level="h1", icon="ListChecks"),
                        text("sd-context", "Every open ticket, most urgent first. Select a row to assign or "
                                           "escalate it; the ticket number opens the ticket.")],
            columnFlow="rows", stackGap=4),
        row("sd-filters", [filterbar("sd-filterbar", filters)]),
        row("sd-chips", place([chips]), columnFlow="rows"),
        row("sd-body", place([[queue], [mix]]), columnFlow="rows"),
    ], queries)
