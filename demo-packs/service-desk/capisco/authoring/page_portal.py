"""Self-service portal (application IT Help): how to reach IT by mail, your own tickets, the conversation of one of
them, reopen and rate. Every query reads only the signed-in person's rows (${user.username} is filled by the server);
the conversation comes from Capisco's conversation store, which shows a portal user (role EXTERNAL) only the public
messages of conversations they take part in."""
from __future__ import annotations

import content_model as model
from desk_kit import PURPLE, SLA_CHIP, STATUS_CHIP, action_button, chip, sized
from layout_kit import as_json, conversation_entries, heading, page, query, record, row, text, widget

C = model.C
MINE = "requester = '${user.username}'"
CHOSEN = "${param.ticket}"
# Seen from the requester, IT's mails are received and their own mails sent.
REQUESTER_VIEW = {"in": "out", "out": "in"}


def conversation_widget(widget_id: str, visible: str) -> dict:
    """The requester's view of the conversation, read only: they answer IT's mail, which threads back here."""
    return widget(widget_id, "conversation", 0, 8, "Conversation", queryName="conversation", bodyFormat="text",
                  sortOrder="asc", collapseLines="16", density="standard", emptyText="No message yet",
                  kindMap=as_json(REQUESTER_VIEW), entryActions="none", newMessage=False, refreshQueries=True,
                  hideInternalForRoles=model.PORTAL_ROLE, visibleWhen=visible)


def portal(ds: dict, ids: dict) -> dict:
    tickets = ds["Ticket board"]
    queries = [
        query("me", tickets, """SELECT coalesce((SELECT display_name FROM servicedesk.requesters
                                          WHERE username = '${user.username}'), '${user.username}') AS display_name""",
              "Who is signed in (the name from the staff list, else the user name)"),
        query("mine", tickets, f"""SELECT ticket_id, title, kind_text, status, status_text, priority_text,
                                          opened_local, resolved_local, team, assignee_name,
                                          CASE WHEN status IN ('resolved', 'closed') THEN 'good'
                                               WHEN status = 'waiting' THEN 'warning' ELSE 'neutral' END AS tone,
                                          CASE WHEN status = 'waiting' THEN 'IT waits for your answer'
                                               WHEN is_open THEN 'IT promised by ' || due_local
                                               ELSE 'resolved ' || resolved_local END AS promise
                                   FROM {C}.ticket_board WHERE {MINE}
                                   ORDER BY is_open DESC, opened_at DESC""", "My tickets", limit=100),
        query("chosen", tickets, f"""SELECT b.* FROM {C}.ticket_board b WHERE b.ticket_id = '{CHOSEN}' AND b.{MINE}""",
              "The ticket I opened from my list"),
        conversation_entries("conversation", "chosen", "What I and IT wrote on it (Capisco shows me the public "
                                                       "messages only)", limit=500),
    ]
    hello = widget("pt-mail", "card", 0, 7,
                   "<p>Hello {{queries.me.data[0].display_name}}. Write to <a href=\"mailto:"
                   f"{model.DESK_ADDRESS}\"><b>{model.DESK_ADDRESS}</b></a>: every mail becomes a ticket. IT "
                   "confirms it with the ticket number, answers by mail, and you follow it here.</p><ul>"
                   "<li>One mail per issue: what is broken or what you need, where, and since when.</li>"
                   "<li>To add something, answer IT's mail and keep the ticket number in the subject.</li>"
                   "<li>Urgent, and a whole store or site is affected? Call the IT hotline (ext. 4357) as well.</li>"
                   "</ul>", title="Ask IT by mail", subtitle="Service desk staffed every day 07:00 to 22:00",
                   icon="Mail", iconColor=PURPLE, shadow="none", bodyIsHtml="true")
    mine = widget("pt-mine", "list", 7, 5, "My tickets", queryName="mine",
                  titleTemplate="${ticket_id} · ${title}", subtitleTemplate="${status_text} · ${promise}",
                  valueTemplate="${kind_text}", toneField="tone", showDividers="true",
                  emptyText="You have not written to IT yet", dataLimit="100",
                  link=as_json({"pageId": ids["Self-service portal"], "params": {"ticket": "ticket_id"},
                                "requiredParams": ["ticket"]}))
    sized(mine, 360)
    for item in (hello, mine):
        item["columnRow"] = 0
    top = row("pt-top", [hello, mine], columnFlow="rows")
    detail_head = [
        heading("pt-detail-title", "{{queries.chosen.data[0].ticket_id}} · {{queries.chosen.data[0].title}}",
                span=8, level="h2", icon="Ticket"),
        chip("pt-detail-status", "{{queries.chosen.data[0].status}}", STATUS_CHIP, 8, 2),
        chip("pt-detail-sla", "{{queries.chosen.data[0].sla_state}}", SLA_CHIP, 10, 2),
        record("pt-detail-facts", "", "chosen", 0, 12, [
            {"field": "kind_text", "label": "Kind"}, {"field": "category", "label": "Topic"},
            {"field": "team", "label": "Handled by"}, {"field": "assignee_name", "label": "Person"},
            {"field": "opened_local", "label": "Opened"}, {"field": "due_local", "label": "IT promised by"}],
            variant="strip", density="compact"),
    ]
    for item in detail_head[:3]:
        item["columnRow"] = 0
    detail_head[3]["columnRow"] = 1
    linked = "queries.chosen.data[0].has_conversation"
    talk = conversation_widget("pt-conversation", "{{" + linked + "}}")
    archive = text("pt-archive", "This ticket is from before IT read its mailbox here, so its messages are not shown. "
                                 "Its status and dates are above.", 0, 8)
    archive["properties"]["visibleWhen"] = "{{!" + linked + "}}"
    reopen = action_button("pt-reopen", "Not fixed: reopen", model.WF_REOPEN, {"ticket_id": "{{params.ticket}}"}, 8,
                           4, "RotateCcw", fields=[{"name": "reason", "label": "What is still wrong", "type": "text",
                                                    "mandatory": True}],
                           visibleWhen="{{queries.chosen.data[0].status === 'resolved'}}")
    stars = widget("pt-stars", "rating", 8, 4, "", label="How did IT do?", stateName="rating", maxRating="5",
                   starSize="24", color="#c27c0e", defaultValue="0", showValue="false",
                   visibleWhen="{{['resolved', 'closed'].includes(queries.chosen.data[0].status)}}")
    rate = action_button("pt-rate", "Send rating", model.WF_RATE,
                         {"ticket_id": "{{params.ticket}}", "rating": "{{inputs.rating}}", "comment": ""}, 8, 4,
                         "Star", visibleWhen="{{['resolved', 'closed'].includes(queries.chosen.data[0].status)}}")
    tip = text("pt-tip", "To answer IT, reply to their mail: your answer shows up here. Notes IT writes for itself "
                         "are not shown.", 8, 4)
    detail_side = [tip, reopen, stars, rate]
    for index, item in enumerate(detail_side):
        item["columnRow"] = 2 + index
    for item in (talk, archive):
        item.update(columnRow=2, columnRowSpan=5)
    detail = row("pt-detail", detail_head + [talk, archive] + detail_side, columnFlow="rows", appearance="panel",
                 visibleWhen="{{queries.chosen.data.length}}")
    return page("Self-service portal", [
        row("pt-head", [heading("pt-title", "IT help", level="h1", icon="LifeBuoy"),
                        text("pt-context", "For everyone at Valunthi Home: write to IT, then follow your tickets "
                                           "here.")],
            columnFlow="rows", stackGap=4),
        top, detail,
    ], queries)
