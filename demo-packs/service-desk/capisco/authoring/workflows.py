"""The Service Desk workflows. Every button, form, grid action and the conversation's composer runs one of them; all
writes to the desk's database go through the writer data source, and what happened on a ticket is written into the
ticket's conversation in Capisco (an event, a note or a mail), never into a table of the pack.

Workflows meant for IT staff name the role IT_AGENT on their start node, so Capisco refuses anybody else before a
node runs; they then also check that the caller is an active agent in servicedesk.agents. The portal workflows
(reopen, rate) are open to every signed-in user and check that the caller is the ticket's requester. Mail received
is started only by the mail module. The caller is ${_context.username}, which a payload cannot overwrite.
"""
from __future__ import annotations

import change_flows
import content_model as model
import mail_flows
import record_flows
from flow_kit import (CALLER, OPEN, add_event, agent_check, branch, clock, edge, extension, flow, keep_due, refused,
                      respond, script, sql, start, watch)


def logged(nodes: list, edges: list, step: str, text: str, done: str, x: int, y: int) -> None:
    """After the SQL node `step` changed one ticket (RETURNING conversation_ref, ...), write an event into the
    ticket's conversation, then answer `done`; no row means the node "unchanged" answers.

    A ticket of the archive has no conversation; its change is answered without the event. A failed event write
    does not undo the change: the answer comes all the same."""
    changed = f"{step}.rowCount === 1"
    nodes += [branch("logged", "Changed?", x, y, ("with", f"{changed} && !!{step}.data[0].conversation_ref"),
                     ("without", changed)),
              add_event("event", "Note it in the conversation", x + 220, y - 80,
                        "${" + step + ".data.0.conversation_ref}", text)]
    edges += [edge(step, "logged"), edge("logged", "event", "branch-0"), edge("logged", done, "branch-1"),
              edge("logged", "unchanged", "else"), edge("event", done), edge("event", done, "error")]


# ---- Assign, take next -------------------------------------------------------------------------------------------
def assign(writer: int) -> dict:
    nodes = [start("Started from the queue or the ticket page: ticket_id, assignee, note."), *agent_check(writer),
             sql("assign", "Assign", 660, 120, writer,
                 f"""UPDATE servicedesk.tickets SET assignee = ?,
                     team_id = (SELECT team_id FROM servicedesk.agents WHERE username = ?), last_actor = ?
                     WHERE ticket_id = ? AND status IN {OPEN}
                       AND EXISTS (SELECT 1 FROM servicedesk.agents WHERE username = ? AND active)
                     RETURNING conversation_ref,
                       (SELECT a.display_name || ' (' || t.name || ')' FROM servicedesk.agents a
                        JOIN servicedesk.teams t ON t.team_id = a.team_id WHERE a.username = tickets.assignee) AS who,
                       coalesce(': ' || NULLIF(trim(?), ''), '') AS note""",
                 ["${assignee}", "${assignee}", CALLER, "${ticket_id}", "${assignee}", "${note}"]),
             watch("watch", "The assignee watches", 1320, 260, "${assign.data.0.conversation_ref}", "${assignee}"),
             respond("done", "Assigned", 1540, 120, "${ticket_id} assigned to ${assignee}"),
             respond("unchanged", "Not assigned", 880, 300,
                     "not changed: the ticket is closed or the person is not an active agent"),
             refused(440, 340)]
    edges = [edge("start", "who"), edge("who", "is_agent"), edge("is_agent", "assign", "branch-0"),
             edge("is_agent", "refused", "else"), edge("assign", "unchanged", "error"), edge("watch", "done"),
             edge("watch", "done", "error")]
    logged(nodes, edges, "assign", "Assigned to ${assign.data.0.who} by ${_context.username}${assign.data.0.note}",
           "watch", 880, 120)
    return flow(model.WF_ASSIGN, "Gives an open ticket to an agent, moves it to the agent's team and makes the agent "
                "a watcher of its conversation.", nodes, edges)


def take_next(writer: int) -> dict:
    nodes = [start("Started from My work: no input."), *agent_check(writer),
             sql("take", "Take the most urgent unassigned ticket of my team", 660, 120, writer,
                 """UPDATE servicedesk.tickets SET assignee = ?, last_actor = ?
                    WHERE ticket_id = (SELECT ticket_id FROM servicedesk.tickets
                                        WHERE assignee IS NULL AND status = 'new'
                                          AND team_id = (SELECT team_id FROM servicedesk.agents WHERE username = ?)
                                        ORDER BY priority, resolve_due_at LIMIT 1 FOR UPDATE SKIP LOCKED)
                    RETURNING ticket_id, title, conversation_ref""", [CALLER, CALLER, CALLER]),
             watch("watch", "Watch it", 1320, 260, "${take.data.0.conversation_ref}"),
             respond("done", "Taken", 1540, 40, "You now work on ${take.data.0.ticket_id}: ${take.data.0.title}",
                     ticketId="${take.data.0.ticket_id}"),
             respond("unchanged", "Nothing waiting", 880, 300, "Nothing unassigned in your team's queue right now"),
             refused(440, 340)]
    edges = [edge("start", "who"), edge("who", "is_agent"), edge("is_agent", "take", "branch-0"),
             edge("is_agent", "refused", "else"), edge("take", "unchanged", "error"), edge("watch", "done"),
             edge("watch", "done", "error")]
    logged(nodes, edges, "take", "Taken from the queue by ${_context.username}", "watch", 880, 120)
    return flow(model.WF_TAKE_NEXT, "Assigns the most urgent new ticket of the caller's team to the caller.",
                nodes, edges)


# ---- Reopen, escalate, rate --------------------------------------------------------------------------------------
def reopen(writer: int) -> dict:
    nodes = [start("Started from the ticket page or the portal: ticket_id, reason.", roles=()),
             sql("reopen", "Reopen", 300, 160, writer,
                 """UPDATE servicedesk.tickets SET status = 'in_progress', last_actor = ?
                    WHERE ticket_id = ? AND status = 'resolved'
                      AND (requester = ? OR EXISTS (SELECT 1 FROM servicedesk.agents WHERE username = ? AND active))
                    RETURNING conversation_ref,
                              left(coalesce(NULLIF(trim(?), ''), 'no reason given'), 500) AS reason""",
                 [CALLER, "${ticket_id}", CALLER, CALLER, "${reason}"]),
             extension("announce", "Announce ticket.reopened", 960, 240, "event.emit",
                       {"name": model.REOPENED_EVENT, "record": "${ticket_id}", "conversation": "", "data": "{}"},
                       ("name",)),
             respond("done", "Reopened", 1180, 80, "${ticket_id} is open again"),
             respond("unchanged", "Not reopened", 520, 320,
                     "not changed: only a resolved ticket can be reopened, by its requester or IT staff")]
    edges = [edge("start", "reopen"), edge("reopen", "unchanged", "error"), edge("announce", "done"),
             edge("announce", "done", "error")]
    # The requester may reopen from the portal but cannot reach the ticket's clocks; the workflow Ticket reopened,
    # started by the event without a user, reopens them for the workspace.
    logged(nodes, edges, "reopen", "Reopened by ${_context.username}: ${reopen.data.0.reason}", "announce", 520, 160)
    return flow(model.WF_REOPEN, "Reopens a resolved ticket (requester or IT staff).", nodes, edges)


def escalate(writer: int) -> dict:
    nodes = [start("Started from the ticket page or the ticket's object page: ticket_id, reason, raise_priority."),
             *agent_check(writer),
             sql("escalate", "Escalate", 660, 120, writer,
                 f"""UPDATE servicedesk.tickets SET escalation_level = escalation_level + 1,
                     priority = CASE WHEN ? = 'yes' AND priority <> 'P1' AND NOT (kind = 'request' AND priority = 'P2')
                                     THEN 'P' || (substr(priority, 2)::int - 1) ELSE priority END,
                     last_actor = ?
                     WHERE ticket_id = ? AND status IN {OPEN} AND escalation_level < 3
                     RETURNING conversation_ref, escalation_level, priority, initcap(kind) || ' ' || priority AS policy,
                       to_char(resolve_due_at AT TIME ZONE 'Asia/Bangkok', 'DD Mon HH24:MI') AS due,
                       left(coalesce(NULLIF(trim(?), ''), 'escalated by hand'), 500) AS reason""",
                 ["${raise_priority}", CALLER, "${ticket_id}", "${reason}"]),
             branch("mailed", "From the mailbox?", 1320, 40, ("yes", "!!escalate.data[0].conversation_ref")),
             clock("retarget", "Targets of the priority", 1540, -60, "change", "${ticket_id}",
                   policy="${escalate.data.0.policy}"),
             keep_due("due", "Keep the due times", 1760, -60, writer, "${ticket_id}", "retarget"),
             respond("done", "Escalated", 1980, 40, "${ticket_id} escalated"),
             respond("unchanged", "Not escalated", 880, 300,
                     "not changed: the ticket is not open or already at the highest level"),
             refused(440, 340)]
    edges = [edge("start", "who"), edge("who", "is_agent"), edge("is_agent", "escalate", "branch-0"),
             edge("is_agent", "refused", "else"), edge("escalate", "unchanged", "error"),
             edge("mailed", "retarget", "branch-0"), edge("mailed", "done", "else"), edge("retarget", "due"),
             edge("retarget", "done", "error"), edge("due", "done"), edge("due", "done", "error")]
    logged(nodes, edges, "escalate", "Escalated to level ${escalate.data.0.escalation_level} by ${_context.username}: "
           "${escalate.data.0.reason}. Priority ${escalate.data.0.priority}.", "mailed", 880, 120)
    return flow(model.WF_ESCALATE, "Escalates an open ticket one level, optionally one priority up; a ticket from the "
                "mailbox moves its service targets to the policy of the new priority (time used so far is kept).",
                nodes, edges)


def rate(writer: int) -> dict:
    nodes = [start("Started from the portal: ticket_id, rating (1 to 5), comment.", roles=()),
             sql("rate", "Save the rating", 300, 160, writer,
                 """UPDATE servicedesk.tickets SET satisfaction = ?::smallint, last_actor = ?
                    WHERE ticket_id = ? AND requester = ? AND status IN ('resolved', 'closed')
                      AND ?::int BETWEEN 1 AND 5
                    RETURNING conversation_ref, satisfaction, coalesce(': ' || NULLIF(trim(?), ''), '') AS comment""",
                 ["${rating}", CALLER, "${ticket_id}", CALLER, "${rating}", "${comment}"]),
             respond("done", "Thanks", 960, 80, "Thank you for rating ${ticket_id}"),
             respond("unchanged", "Not saved", 520, 320,
                     "not saved: rate one of your own resolved tickets with 1 to 5 stars")]
    edges = [edge("start", "rate"), edge("rate", "unchanged", "error")]
    logged(nodes, edges, "rate", "Rated ${rate.data.0.satisfaction} of 5 by the requester${rate.data.0.comment}",
           "done", 520, 160)
    return flow(model.WF_RATE, "The requester rates a resolved ticket.", nodes, edges)


# ---- Problems -----------------------------------------------------------------------------------------------------
LINK_CHOICE = """var existing = String(input.problem_id || '').trim();
var title = String(input.new_problem_title || '').trim();
output.use_existing = existing !== '';
output.new_ok = title.length >= 8 && title.length <= 160;
output.new_title = title;"""
LINKED = """RETURNING conversation_ref, problem_id,
  (SELECT p.title FROM servicedesk.problems p WHERE p.problem_id = tickets.problem_id) AS problem_title"""


def link_problem(writer: int) -> dict:
    nodes = [start("Started from the ticket page: ticket_id, problem_id or new_problem_title."),
             *agent_check(writer),
             script("choice", "Existing or new problem?", 660, 120, LINK_CHOICE),
             branch("which", "Which?", 880, 120, ("existing", "use_existing === true"), ("new", "new_ok === true")),
             sql("create", "Open a problem", 1100, 220, writer,
                 """INSERT INTO servicedesk.problems (title, status, category_code, ci_id, team_id, owner)
                    SELECT ?, 'open', category_code, ci_id, team_id, ? FROM servicedesk.tickets WHERE ticket_id = ?
                    RETURNING problem_id""", ["${new_title}", CALLER, "${ticket_id}"]),
             sql("link", "Link to the problem", 1340, 120, writer,
                 f"""UPDATE servicedesk.tickets SET problem_id = coalesce(NULLIF(?, ''), ?), last_actor = ?
                    WHERE ticket_id = ? AND EXISTS (SELECT 1 FROM servicedesk.problems
                                                    WHERE problem_id = coalesce(NULLIF(?, ''), ?)
                                                      AND status <> 'resolved') {LINKED}""",
                 ["${create.data.0.problem_id}", "${problem_id}", CALLER, "${ticket_id}",
                  "${create.data.0.problem_id}", "${problem_id}"]),
             respond("done", "Linked", 1980, 120, "${ticket_id} linked to ${link.data.0.problem_id}",
                     problemId="${link.data.0.problem_id}"),
             respond("missing", "Nothing chosen", 880, 340,
                     "not changed: choose an open problem or give a new problem a title of 8 characters or more"),
             respond("unchanged", "Not linked", 1340, 400, "not changed: the link could not be saved",
                     error="${_lastError}"),
             refused(440, 340)]
    edges = [edge("start", "who"), edge("who", "is_agent"), edge("is_agent", "choice", "branch-0"),
             edge("is_agent", "refused", "else"), edge("choice", "which"), edge("which", "link", "branch-0"),
             edge("which", "create", "branch-1"), edge("which", "missing", "else"), edge("create", "link"),
             edge("create", "unchanged", "error"), edge("link", "unchanged", "error")]
    logged(nodes, edges, "link", "Linked to problem ${link.data.0.problem_id}: ${link.data.0.problem_title}",
           "done", 1560, 120)
    return flow(model.WF_LINK, "Links an incident to an open problem, or opens a new problem from it.", nodes, edges)


def definitions(writer: int) -> list:
    return [mail_flows.mail_received(writer), assign(writer), take_next(writer), mail_flows.reply(writer),
            mail_flows.resolve(writer), reopen(writer), escalate(writer), link_problem(writer), rate(writer),
            change_flows.request_change(writer), change_flows.change_outcome(writer), *record_flows.definitions(writer)]
