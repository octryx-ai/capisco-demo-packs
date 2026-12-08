"""Ticket: one record (page parameter ticket_id), conversation first.

A short header (number, subject, a few chips), the conversation in the middle (about two thirds of the width: the
ticket's conversation in Capisco's conversation store - mails from and to the requester, internal notes, one-line
events - with an inline composer that runs the Reply workflow, which mails the answer or adds a note) and a sidebar
with the properties, the actions (each a workflow), the ticket's service targets and record fields (both kept by
Capisco, not in a table), the watchers, the configuration items around the ticket as a small graph, the linked problem
and change and the other open tickets on the same CI. Tickets of the archive predate the
mailbox and have no conversation; the page says so instead."""
from __future__ import annotations

import content_model as model
from desk_kit import PRIORITY_CHIP, STATUS_CHIP, action_button, chip, graph, progress, work_list
from layout_kit import as_json, conversation_entries, heading, page, query, record, row, text, widget

C = model.C
TICKET = "${param.ticket_id}"
FIRST = "queries.ticket.data[0]"
OPEN = "{{" + FIRST + ".is_open}}"
RESOLVED = "{{" + FIRST + ".status === 'resolved'}}"
# Bindings have no functions: whether the reader watches is read from the watchers' rows as text.
WATCHING = "JSON.stringify(queries.watchers.data || []).includes('\"me\":true')"

KIND_CHIP = {"incident": {"text": "Incident", "color": "#b3261e", "icon": "CircleAlert"},
             "request": {"text": "Request", "color": "#2f6fb3", "icon": "Package"}}
CHANNEL_CHIP = {"portal": {"text": "Via the portal", "color": "#6b3fa0", "icon": "Globe"},
                "email": {"text": "By mail", "color": "#6b3fa0", "icon": "Mail"},
                "phone": {"text": "By phone", "color": "#6b3fa0", "icon": "Phone"},
                "walk-in": {"text": "At the IT counter", "color": "#6b3fa0", "icon": "Footprints"},
                "monitoring": {"text": "From monitoring", "color": "#4b5563", "icon": "Activity"}}
# The service level chip shows the live text ("3 h 05 min left", "Overdue 40 min", "Met"); its colour follows the state.
SLA_TONES = [("red", "#b3261e", "AlarmClock", ("breached", "due_1h", "missed")),
             ("amber", "#c27c0e", "Clock3", ("due_4h", "paused")),
             ("green", "#18794e", "Clock", ("on_track", "met"))]


def queries(ds: dict) -> list:
    tickets = ds["Ticket board"]
    neighbourhood = f"""
    WITH RECURSIVE start AS (SELECT ci_id FROM servicedesk.tickets WHERE ticket_id = '{TICKET}' AND ci_id IS NOT NULL),
    up(ci, depth) AS (SELECT ci_id, 0 FROM start
                      UNION SELECT r.source_ci, up.depth + 1 FROM up JOIN servicedesk.ci_relations r
                            ON r.target_ci = up.ci WHERE up.depth < 2),
    down(ci, depth) AS (SELECT ci_id, 0 FROM start
                        UNION SELECT r.target_ci, down.depth + 1 FROM down JOIN servicedesk.ci_relations r
                              ON r.source_ci = down.ci WHERE down.depth < 2)
    SELECT t.ticket_id AS source, t.ci_id AS target, t.ticket_id AS source_label, ci.name AS target_label,
           'Ticket' AS source_group, k.kind AS target_group, t.status AS source_status, ci.status AS target_status,
           NULL AS source_country, l.country_code AS target_country, 'raised on' AS outcome,
           NULL AS source_location, l.name AS target_location
    FROM servicedesk.tickets t JOIN servicedesk.configuration_items ci USING (ci_id)
    JOIN {C}.ci_kind k USING (ci_id) JOIN servicedesk.locations l USING (location_id)
    WHERE t.ticket_id = '{TICKET}'
    UNION ALL
    SELECT e.source, e.target, e.source_label, e.target_label, e.source_group, e.target_group, e.source_status,
           e.target_status, e.source_country, e.target_country, e.outcome, e.source_location, e.target_location
    FROM {C}.cmdb_edges e
    WHERE (e.source IN (SELECT ci FROM up) AND e.target IN (SELECT ci FROM up))
       OR (e.source IN (SELECT ci FROM down) AND e.target IN (SELECT ci FROM down))
    """
    return [
        query("ticket", tickets, f"""SELECT b.*,
                                           coalesce(b.ci_name || ' (' || b.ci_kind || ')', 'none recorded') AS ci_text,
                                           b.requester_name || ' · ' || b.requester_department
                                             || coalesce(', ' || b.requester_site, '') AS requester_text,
                                           CASE WHEN b.is_open THEN 'resolve by ' || b.due_local
                                                ELSE 'resolved ' || b.resolved_local END AS due_text,
                                           CASE WHEN b.escalation_level > 0
                                                THEN 'Escalated, level ' || b.escalation_level END AS escalation_text
                                     FROM {C}.ticket_board b WHERE b.ticket_id = '{TICKET}'""",
              "The ticket with names and its live service level"),
        conversation_entries("conversation", "ticket", "The ticket's conversation in Capisco: mails, internal notes "
                                                       "and events (the IT team sees everything)", limit=500),
        {"name": "watchers", "kind": "provider", "providerId": "conversation.watchers", "contextQuery": "ticket",
         "params": {"conversation": "${conversation_ref}"}, "requiredParams": ["conversation"],
         "description": "Who watches the ticket's conversation (Capisco's watchers; the bell tells them about new "
                        "messages)", "runOnLoad": True, "datasetId": "", "sql": ""},
        query("around", ds["CI dependencies"], neighbourhood, "Configuration items around the ticket's CI"),
        query("related", tickets, f"""SELECT 'Problem ' || p.problem_id AS headline, p.title AS line,
                                             replace(p.status, '_', ' ') || coalesce(' · workaround: ' || p.workaround,
                                                                                    '') AS detail,
                                             CASE p.status WHEN 'resolved' THEN 'good' ELSE 'warning' END AS tone, 1 AS n
                                      FROM servicedesk.tickets t JOIN servicedesk.problems p USING (problem_id)
                                      WHERE t.ticket_id = '{TICKET}'
                                      UNION ALL
                                      SELECT 'Change ' || c.change_id, c.title,
                                             replace(c.status, '_', ' ') || ' · ' || c.window_local,
                                             CASE c.status WHEN 'failed' THEN 'critical' WHEN 'completed' THEN 'good'
                                                           ELSE 'neutral' END, 2
                                      FROM servicedesk.tickets t JOIN {C}.change_board c USING (change_id)
                                      WHERE t.ticket_id = '{TICKET}' ORDER BY n""",
              "The problem and the change linked to the ticket"),
        query("same_ci", tickets, f"""SELECT o.*, CASE o.sla_state WHEN 'breached' THEN 'critical' WHEN 'due_1h'
                                             THEN 'serious' WHEN 'due_4h' THEN 'warning' ELSE 'good' END AS tone
                                      FROM {C}.open_tickets o
                                      WHERE o.ci_id = (SELECT ci_id FROM servicedesk.tickets WHERE ticket_id = '{TICKET}')
                                        AND o.ticket_id <> '{TICKET}' ORDER BY o.minutes_left""",
              "Other open tickets on the same CI"),
        query("agents", tickets, f"SELECT value, label FROM {C}.choice_agents ORDER BY label", "Agents"),
        query("problems", ds["Problem board"], f"SELECT value, label FROM {C}.choice_problems ORDER BY value DESC",
              "Open problems"),
    ]


def header() -> dict:
    """Number and subject, then what kind of ticket it is and how it came in."""
    title = heading("tk-title", "{{" + FIRST + ".ticket_id}} · {{" + FIRST + ".title}}", span=12, level="h1",
                    icon="Ticket")
    title["columnRow"] = 0
    chips = [chip("tk-kind", "{{" + FIRST + ".kind}}", KIND_CHIP),
             chip("tk-channel", "{{" + FIRST + ".channel}}", CHANNEL_CHIP),
             chip("tk-problem-chip", "{{" + FIRST + ".problem_id}}", {"*": {"color": "#6b3fa0", "icon": "Bug"}},
                  visibleWhen="{{!!" + FIRST + ".problem_id}}"),
             chip("tk-escalation", "{{" + FIRST + ".escalation_text}}", {"*": {"color": "#b3261e", "icon": "Siren"}},
                  visibleWhen="{{" + FIRST + ".escalation_level > 0}}"),
             chip("tk-vip", "VIP requester", {"*": {"color": "#9a5b13", "icon": "Star"}},
                  visibleWhen="{{" + FIRST + ".requester_vip}}")]
    # Narrow cells side by side, the conditional chips last (a hidden chip leaves a gap only after the others).
    column = 0
    for item, span in zip(chips, (1, 2, 2, 2, 2)):
        item.update(column=column, columnSpan=span, columnRow=1)
        column += span
    return row("tk-head", [title] + chips, columnFlow="rows", stackGap=4, sticky="top", appearance="panel",
               collapseOnScroll=True, visibleWhen="{{queries.ticket.data.length}}")


def conversation() -> list:
    """The centre: the conversation widget; Send and Add note run the Reply to ticket workflow. A closed ticket shows
    the same conversation without composer (the workflow would refuse it anyway)."""
    send = {"ticket_id": "${param.ticket_id}", "action": "${composer.action}", "visibility": "${composer.visibility}",
            "message": "${composer.text}", "subject": "${composer.subject}", "recipients": "${composer.recipients}",
            "reply_to": "${entry.id}"}
    closed = FIRST + ".status === 'closed'"
    linked = FIRST + ".has_conversation"
    items = []
    for widget_id, actions, visible in (("tk-conversation", "reply,replyAll,note",
                                         "{{" + linked + " && !(" + closed + ")}}"),
                                        ("tk-conversation-closed", "none", "{{" + linked + " && " + closed + "}}")):
        item = widget(widget_id, "conversation", 0, 8, "Conversation", queryName="conversation",
                      bodyFormat="text", sortOrder="asc", collapseLines="14", density="standard",
                      emptyText="Nothing in this conversation yet", workflowName=model.WF_REPLY,
                      workflowInput=as_json(send), entryActions=actions, newMessage=actions != "none",
                      refreshQueries=True, maxLength="4000", hideInternalForRoles="", visibleWhen=visible)
        item["columnRow"] = 0
        items.append(item)
    archive = text("tk-archive", "From the archive: this ticket was handled before the desk's mailbox was connected, so "
                                 "no conversation is stored for it. Its facts are on the right; new tickets come in by "
                                 "mail to it-help@valunthi.example.", 0, 8)
    archive["columnRow"] = 0
    archive["properties"]["visibleWhen"] = "{{!" + linked + "}}"
    return items + [archive]


def sidebar(ids: dict) -> list:
    """Properties with the actions, then the people and records around the ticket (columns 8 to 11)."""
    payload = {"ticket_id": "{{params.ticket_id}}"}
    status = chip("tk-status", "{{" + FIRST + ".status}}", STATUS_CHIP, size="md")
    priority = chip("tk-priority", "{{" + FIRST + ".priority}}", PRIORITY_CHIP, size="md")
    sla = [chip(f"tk-sla-{tone}", "{{" + FIRST + ".sla_chip}}", {"*": {"color": color, "icon": icon}},
                visibleWhen="{{" + str(list(states)).replace(" ", "") + ".includes(" + FIRST + ".sla_state)}}")
           for tone, color, icon, states in SLA_TONES]
    rows = [[(status, 2), (priority, 2)], [(sla[0], 4)]]
    properties = record("tk-properties", "", "ticket", 8, 4, [
        {"field": "assignee_name", "label": "Assignee", "icon": "UserCheck"},
        {"field": "team", "label": "Team", "icon": "Users"},
        {"field": "requester_text", "label": "Requester", "icon": "User"},
        {"field": "category", "label": "Category", "icon": "FolderTree", "secondaryField": "category_group"},
        {"field": "ci_text", "label": "Configuration item", "icon": "Server"},
        {"field": "due_text", "label": "Service level", "icon": "Timer"},
        {"field": "opened_local", "label": "Opened", "icon": "CalendarClock"},
        {"field": "conversation_ref", "label": "Conversation", "icon": "Mail"}],
        variant="rows", density="compact", emptyText="No ticket with this number")
    used = progress("tk-used", "Working time used", "{{" + FIRST + ".sla_used_pct}}", 8, 4, barHeight="6")
    rows += [[(properties, 4)], [(used, 4)]]
    assign = action_button("tk-assign", "Assign", model.WF_ASSIGN, payload, 8, 2, "UserCheck", fields=[
        {"name": "assignee", "label": "Assign to", "type": "select", "optionsQuery": "agents", "mandatory": True},
        {"name": "note", "label": "Note for the assignee", "type": "text", "mandatory": False}], visibleWhen=OPEN)
    resolve = action_button("tk-resolve", "Resolve", model.WF_RESOLVE, payload, 10, 2, "CircleCheck", "primary", fields=[
        {"name": "resolution_code", "label": "Resolution", "type": "select", "mandatory": True, "default": "fixed",
         "options": [{"value": v, "label": label} for v, label in (
             ("fixed", "Fixed"), ("advice", "Advice given"), ("fulfilled", "Request fulfilled"),
             ("no_fault", "No fault found"), ("duplicate", "Duplicate"))]},
        {"name": "resolution_note", "label": "What was done (the requester gets it as a message)", "type": "text",
         "mandatory": True}], visibleWhen=OPEN)
    escalate = action_button("tk-escalate", "Escalate", model.WF_ESCALATE, payload, 8, 2, "Siren", fields=[
        {"name": "reason", "label": "Why", "type": "text", "mandatory": True},
        {"name": "raise_priority", "label": "Raise the priority by one step", "type": "select", "mandatory": True,
         "default": "no", "options": [{"value": "no", "label": "No"}, {"value": "yes", "label": "Yes"}]}],
        visibleWhen=OPEN)
    link = action_button("tk-link", "Link to problem", model.WF_LINK, payload, 10, 2, "Link", fields=[
        {"name": "problem_id", "label": "Open problem", "type": "select", "optionsQuery": "problems",
         "mandatory": False},
        {"name": "new_problem_title", "label": "or open a new problem with this title", "type": "text",
         "mandatory": False}], visibleWhen=OPEN)
    reopen = action_button("tk-reopen", "Reopen", model.WF_REOPEN, payload, 8, 4, "RotateCcw", fields=[
        {"name": "reason", "label": "Why", "type": "text", "mandatory": True}], visibleWhen=RESOLVED)
    waiting = FIRST + ".status === 'waiting'"
    wait = action_button("tk-wait", "Wait for requester", model.WF_WAIT, payload, 8, 4, "Hourglass", fields=[
        {"name": "reason", "label": "What you wait for", "type": "text", "mandatory": True}],
        visibleWhen="{{" + FIRST + ".is_open && !(" + waiting + ") && " + FIRST + ".has_conversation}}")
    rows += [[(assign, 2), (resolve, 2)], [(escalate, 2), (link, 2)], [(wait, 4)], [(reopen, 4)]]
    linked = "{{" + FIRST + ".has_conversation}}"
    targets = widget("tk-targets", "servicetargets", 8, 4, "Service targets", objectType="ticket",
                     objectId="{{params.ticket_id}}", workspace=model.WORKSPACE["key"], visibleWhen=linked)
    fields = widget("tk-fields", "objectfields", 8, 4, "Ticket fields", objectType="ticket",
                    objectId="{{params.ticket_id}}",
                    workspace=model.WORKSPACE["key"], visibleWhen=linked)
    rows += [[(targets, 4)], [(fields, 4)]]
    watchers = widget("tk-watchers", "list", 8, 4, "Watchers", queryName="watchers", titleTemplate="${name}",
                      subtitleTemplate="${level}", showDividers="true", dataLimit="20",
                      emptyText="Nobody watches this ticket yet", visibleWhen=linked)
    watch = {**payload, "watch": "yes"}
    rows += [[(watchers, 4)],
             [(action_button("tk-watch", "Watch", model.WF_WATCH, watch, 8, 2, "Bell",
                             visibleWhen="{{" + FIRST + ".has_conversation && !" + WATCHING + "}}"),
               2),
              (action_button("tk-unwatch", "Stop watching", model.WF_WATCH, {**payload, "watch": "no"}, 10, 2,
                             "BellOff", visibleWhen="{{" + WATCHING + "}}"), 2)]]
    network = graph("tk-graph", "around", 4, 340, layout="radial", focusNode="${param.ticket_id}",
                    densityDefault="compact", toolbar="basic", legendFilter="false",
                    nodeDetailFields=as_json([{"field": "source_status", "targetField": "target_status",
                                               "label": "Status"},
                                              {"field": "source_location", "targetField": "target_location",
                                               "label": "Site"}]),
                    nodeActions=as_json([{"label": "Open tickets on this CI", "icon": "ListChecks",
                                          "link": {"pageId": ids["Service desk"], "params": {"ci_id": "id"}}},
                                         {"action": "isolate", "label": "Only its neighbours"}]),
                    emptyText="No configuration item recorded on this ticket",
                    visibleWhen="{{!!" + FIRST + ".ci_id}}")
    network.update(content="Related configuration items", column=8)
    related = widget("tk-related", "list", 8, 4, "Problem and change", queryName="related",
                     titleTemplate="${headline} · ${line}", subtitleTemplate="${detail}", toneField="tone",
                     showDividers="true", emptyText="No problem or change linked", dataLimit="5")
    others = work_list("tk-same-ci", "Other open tickets on this CI", "same_ci", 8, 4,
                       {"pageId": ids["Ticket"], "params": {"ticket_id": "ticket_id"}, "requiredParams": ["ticket_id"]},
                       "No other open ticket on this CI", subtitleTemplate="${requester_name} · ${status_text}",
                       visibleWhen="{{!!" + FIRST + ".ci_id}}")
    rows += [[(network, 4)], [(related, 4)], [(others, 4)]]
    placed = []
    for index, items in enumerate(rows):
        column = 8
        for item, span in items:
            item.update(column=column, columnSpan=span, columnRow=index)
            column = 8 if column + span >= 12 else column + span
            placed.append(item)
    # The three SLA chips are alternatives on one place: the page shows the one whose state matches.
    for item in sla[1:]:
        item.update(column=8, columnSpan=4, columnRow=sla[0]["columnRow"])
        placed.append(item)
    return placed


def ticket(ds: dict, ids: dict) -> dict:
    body = row("tk-body", conversation() + sidebar(ids), columnFlow="regions", contextColumn=8, columnGap=18,
               visibleWhen="{{queries.ticket.data.length}}")
    missing = row("tk-missing", [text("tk-missing-text", "No ticket with the number {{params.ticket_id}}. Open a "
                                                         "ticket from My work or the Service desk queue.")],
                  visibleWhen="{{!queries.ticket.data.length}}")
    return page("Ticket", [header(), missing, body], queries(ds), requiredPageParameters="ticket_id",
                missingContextMessage="Open a ticket from My work or the Service desk queue.")
