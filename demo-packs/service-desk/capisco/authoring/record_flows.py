"""Workflows on what Capisco keeps for a ticket besides the pack's tables: its service target clocks, its record
fields and the watchers of its conversation.

People start Wait for requester, Watch ticket and Save ticket fields from the ticket page. Capisco starts the other
three by workspace events (Messaging > Triggers): Target at risk and Target missed when a clock warns or breaches,
Ticket reopened when the Reopen workflow announces a reopening. Those runs have no user behind them, so their clock
steps act for the workspace; a requester reopening from the portal could not reach the ticket's clocks herself.
"""
from __future__ import annotations

import content_model as model
from flow_kit import (CALLER, OPEN, add_event, agent_check, branch, clock, edge, extension, flow, keep_due, refused,
                      respond, sql, start, watch)

# The event payload (target.warning / target.breached): objectType, objectId, target, label, policy, dueAt.
EVENT_TICKET = "${input.objectId}"


def event_start(description: str) -> dict:
    """Start node of a workflow that only Capisco's events start: no person may run it."""
    return start(description, roles=("ADMIN",))


def wait_for_requester(writer: int) -> dict:
    nodes = [start("Started from the ticket page: ticket_id, reason."), *agent_check(writer),
             sql("wait", "Waiting for the requester", 660, 120, writer,
                 f"""UPDATE servicedesk.tickets SET status = 'waiting', last_actor = ?
                     WHERE ticket_id = ? AND status IN {OPEN} AND status <> 'waiting' AND conversation_ref IS NOT NULL
                     RETURNING conversation_ref, left(coalesce(NULLIF(trim(?), ''), 'an answer'), 300) AS reason""",
                 [CALLER, "${ticket_id}", "${reason}"]),
             branch("changed", "Changed?", 880, 120, ("yes", "wait.rowCount === 1")),
             clock("pause", "Pause the clocks", 1100, 40, "pause", "${ticket_id}",
                   reason="Waiting for the requester: ${wait.data.0.reason}"),
             add_event("event", "Note it", 1320, 40, "${wait.data.0.conversation_ref}",
                       "Waiting for the requester (${wait.data.0.reason}); the service target clocks stand still "
                       "until the requester answers."),
             respond("done", "Waiting", 1540, 40, "${ticket_id} waits for the requester; its clocks are paused"),
             respond("unchanged", "Not changed", 880, 300,
                     "not changed: only an open ticket from the mailbox that is not waiting already"),
             refused(440, 340)]
    edges = [edge("start", "who"), edge("who", "is_agent"), edge("is_agent", "wait", "branch-0"),
             edge("is_agent", "refused", "else"), edge("wait", "changed"), edge("wait", "unchanged", "error"),
             edge("changed", "pause", "branch-0"), edge("changed", "unchanged", "else"), edge("pause", "event"),
             edge("pause", "event", "error"), edge("event", "done"), edge("event", "done", "error")]
    return flow(model.WF_WAIT, "Sets a ticket to waiting for the requester and pauses its service targets; the "
                "requester's answer by mail (Mail received) runs them again.", nodes, edges)


def watch_ticket(writer: int) -> dict:
    stop = "watch === 'no'"
    nodes = [start("Started from the ticket page: ticket_id, watch (yes or no)."), *agent_check(writer),
             sql("ticket", "The ticket's conversation", 660, 120, writer,
                 "SELECT conversation_ref FROM servicedesk.tickets "
                 "WHERE ticket_id = ? AND conversation_ref IS NOT NULL",
                 ["${ticket_id}"], max_rows=1),
             branch("which", "Watch or stop?", 880, 120, ("none", "ticket.rowCount !== 1"), ("stop", stop)),
             watch("on", "Watch", 1100, 40, "${ticket.data.0.conversation_ref}"),
             watch("off", "Stop watching", 1100, 200, "${ticket.data.0.conversation_ref}", stop=True),
             respond("watching", "Watching", 1320, 40, "You watch ${ticket_id}: the bell tells you about new mails "
                                                         "and notes"),
             respond("stopped", "Stopped", 1320, 200, "You no longer watch ${ticket_id}"),
             respond("archive", "Archive", 880, 340, "not changed: this ticket has no conversation to watch"),
             respond("failed", "Not changed", 1320, 340, "not changed: ${_lastError}"),
             refused(440, 340)]
    edges = [edge("start", "who"), edge("who", "is_agent"), edge("is_agent", "ticket", "branch-0"),
             edge("is_agent", "refused", "else"), edge("ticket", "which"), edge("which", "archive", "branch-0"),
             edge("which", "off", "branch-1"), edge("which", "on", "else"), edge("on", "watching"),
             edge("on", "failed", "error"), edge("off", "stopped"), edge("off", "failed", "error")]
    return flow(model.WF_WATCH, "Adds the caller as a watcher of the ticket's conversation, or removes them.",
                nodes, edges)


def save_fields(writer: int) -> dict:
    """The type Ticket's save workflow: the object fields widget and the object page run it with objectType,
    objectId and fields. IT staff and administrators may start it; Capisco then checks every value and, per field,
    whether the caller may write it (the cost only for the workspace's builders)."""
    nodes = [start("Started by Capisco when someone saves the ticket fields: objectType, objectId, fields.",
                   roles=(model.AGENT_ROLE, "ADMIN")),
             extension("save", "Set the fields", 220, 160, "object.set-fields", {}),
             respond("done", "Saved", 440, 160, "Ticket fields saved"),
             respond("failed", "Not saved", 440, 320, "not saved: ${_lastError}")]
    edges = [edge("start", "save"), edge("save", "done"), edge("save", "failed", "error")]
    return flow(model.WF_SAVE_FIELDS, "Saves the record fields of a ticket (IT staff and administrators); every "
                "change is kept in the fields' history and the audit trail.", nodes, edges)


TARGET_FACTS = """SELECT conversation_ref, to_char(?::timestamptz AT TIME ZONE 'Asia/Bangkok', 'DD Mon HH24:MI') AS due
  FROM servicedesk.tickets WHERE ticket_id = ? AND status IN """ + OPEN


def at_risk(writer: int) -> dict:
    nodes = [event_start("Started by Capisco when a target of a ticket has used its warning share (target.warning)."),
             sql("ticket", "Which ticket?", 220, 160, writer, TARGET_FACTS, ["${input.dueAt}", EVENT_TICKET],
                 max_rows=1),
             branch("open", "Still open?", 440, 160, ("yes", "ticket.rowCount === 1")),
             add_event("event", "Note it", 660, 80, "${ticket.data.0.conversation_ref}",
                       "${input.label} at risk: due ${ticket.data.0.due} (Bangkok time)."),
             respond("done", "Noted", 880, 80, "${input.objectId}: ${input.label} at risk"),
             respond("skip", "Nothing to do", 660, 300, "ignored: the ticket is not open")]
    edges = [edge("start", "ticket"), edge("ticket", "open"), edge("ticket", "skip", "error"),
             edge("open", "event", "branch-0"), edge("open", "skip", "else"), edge("event", "done"),
             edge("event", "done", "error")]
    return flow(model.WF_AT_RISK, "Notes in the ticket's conversation that a service target is at risk.", nodes,
                edges)


MISSED = f"""UPDATE servicedesk.tickets SET escalation_level = least(escalation_level + 1, 3), last_actor = 'targets'
    WHERE ticket_id = ? AND status IN {OPEN}
    RETURNING conversation_ref, escalation_level,
      CASE WHEN ? = 'response' THEN 'First response missed; escalated to the team lead'
           ELSE 'Resolution target missed; escalated to the IT manager' END AS note"""


def missed(writer: int) -> dict:
    nodes = [event_start("Started by Capisco once per missed target of a ticket (target.breached)."),
             sql("escalate", "Escalate", 220, 160, writer, MISSED, [EVENT_TICKET, "${input.target}"]),
             branch("open", "Still open?", 440, 160, ("yes", "escalate.rowCount === 1")),
             add_event("event", "Note it", 660, 80, "${escalate.data.0.conversation_ref}",
                       "${escalate.data.0.note} (level ${escalate.data.0.escalation_level})."),
             respond("done", "Escalated", 880, 80, "${input.objectId} escalated: ${input.label} missed"),
             respond("skip", "Nothing to do", 660, 300, "ignored: the ticket is not open")]
    edges = [edge("start", "escalate"), edge("escalate", "open"), edge("escalate", "skip", "error"),
             edge("open", "event", "branch-0"), edge("open", "skip", "else"), edge("event", "done"),
             edge("event", "done", "error")]
    return flow(model.WF_BREACHED, "Escalates a ticket one level when a service target is missed (the first "
                "response to the team lead, the resolution to the IT manager) and notes it in its conversation.",
                nodes, edges)


def reopened(writer: int) -> dict:
    nodes = [event_start("Started by Capisco when Reopen ticket announces ticket.reopened (record = ticket id)."),
             clock("again", "Reopen the targets", 220, 160, "reopen", "${input.record}"),
             keep_due("due", "Keep the due times", 440, 160, writer, "${input.record}", "again"),
             respond("done", "Targets reopened", 660, 160, "${input.record}: targets reopened"),
             respond("failed", "Not changed", 440, 320, "not changed: ${_lastError}")]
    edges = [edge("start", "again"), edge("again", "due"), edge("again", "failed", "error"), edge("due", "done"),
             edge("due", "failed", "error")]
    return flow(model.WF_REOPENED, "Reopens the service targets of a reopened ticket by each target's rule (a met "
                "first response stays met, the resolution runs on) and keeps the new due times.", nodes, edges)


def definitions(writer: int) -> list:
    return [wait_for_requester(writer), watch_ticket(writer), save_fields(writer), at_risk(writer), missed(writer),
            reopened(writer)]
