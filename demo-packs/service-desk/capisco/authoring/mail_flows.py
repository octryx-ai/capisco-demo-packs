"""The workflows that talk to the requester: mail in, answers and notes from the ticket page, the resolution mail.

Mail received runs for every personal mail the desk's mailbox receives (the mail module's trigger; absence notices,
bulk mail and delivery reports never start it). A mail that starts a conversation opens a ticket and gets an
automatic confirmation; an answer to a resolved ticket opens it again. Answers of agents go out with Send mail from
the desk's identity (signature, ticket number and conversation reference in the subject); internal notes are entries
of the conversation that never reach the outbox.
"""
from __future__ import annotations

import content_model as model
from flow_kit import (CALLER, OPEN, add_event, add_note, agent_check, branch, clock, edge, flow, identity, keep_due,
                      link_record, refused, respond, script, send_mail, sql, start)

# ---- Mail received ------------------------------------------------------------------------------------------------
MAIL_READ = r"""function text(v) { return v === undefined || v === null ? '' : String(v); }
var from = text(input.from).trim().toLowerCase();
output.from_value = /^[^@\s<>,;]{1,64}@[^@\s<>,;]+\.[^@\s<>,;]+$/.test(from) && from.length <= 254 ? from : '';
var name = text(input.fromName).replace(/[\u0000-\u001f\u007f]/g, ' ').trim().slice(0, 120);
output.name_value = name || from;
var subject = text(input.subject).replace(/[\u0000-\u001f\u007f]/g, ' ')
  .replace(/\[[A-Z][A-Z0-9]{0,9}-[A-Z0-9]{4,20}\]/g, ' ').replace(/^\s*((re|aw|fwd?|wg)\s*:\s*)+/i, '')
  .replace(/\s+/g, ' ').trim();
output.title_value = (subject || 'Mail without a subject').slice(0, 120);
output.reference = text(input.conversation).trim();
output.is_new = text(input.newConversation) === 'true';
var at = from.indexOf('@');
output.username = /@valunthi\.example$/.test(from) ? from.slice(0, at) : from;
output.confirm = !/^(monitoring|no-?reply|mailer-daemon|postmaster)@/.test(from);"""

# One statement that starts with INSERT (Capisco runs a statement starting with WITH or SELECT read-only).
TRIAGE = """INSERT INTO servicedesk.tickets (kind, title, category_code, priority, channel, requester, ci_id,
                                     conversation_ref, last_actor)
  SELECT c.ticket_kind, ?, c.category_code,
         CASE WHEN c.ticket_kind = 'incident'
                   AND lower(?) ~ '(store is offline|internet down|declines all cards|checkout errors)' THEN 'P1'
              WHEN c.ticket_kind = 'incident'
                   AND (c.category_code IN ('network.link', 'hardware.till', 'software.pos') OR lower(?) ~ 'urgent'
                        OR coalesce((SELECT vip FROM servicedesk.requesters WHERE username = ?), false)) THEN 'P2'
              WHEN c.ticket_kind = 'request'
                   AND c.category_code IN ('request.report', 'request.other', 'request.software') THEN 'P4'
              ELSE 'P3' END,
         'email', ?, route.ci_id, ?, 'mail'
  FROM (SELECT 1) one
  LEFT JOIN LATERAL (SELECT r.category_code, r.ci_id FROM servicedesk.mail_routes r
                     WHERE lower(?) LIKE '%' || r.pattern || '%'
                     ORDER BY r.weight DESC, length(r.pattern) DESC LIMIT 1) route ON true
  JOIN servicedesk.categories c ON c.category_code = coalesce(route.category_code, 'request.other')
  ON CONFLICT (conversation_ref) DO NOTHING
  RETURNING ticket_id, initcap(kind) || ' ' || priority AS policy"""
FACTS = """SELECT t.ticket_id, c.label AS category, tm.name AS team,
         t.priority || ' ' || p.priority_label AS priority_text,
         to_char(t.resolve_due_at AT TIME ZONE 'Asia/Bangkok', 'DD Mon HH24:MI') AS due,
         split_part(r.display_name, ' ', 1) AS first_name
  FROM servicedesk.tickets t JOIN servicedesk.categories c ON c.category_code = t.category_code
  JOIN servicedesk.teams tm ON tm.team_id = t.team_id
  JOIN servicedesk.sla_policies p ON p.ticket_kind = t.kind AND p.priority = t.priority
  JOIN servicedesk.requesters r ON r.username = t.requester WHERE t.ticket_id = ?"""
CONFIRMATION = ("Hello ${facts.data.0.first_name},\n\nthank you for your mail. We have opened ticket "
                "${facts.data.0.ticket_id} for it: ${facts.data.0.category}, priority ${facts.data.0.priority_text}. "
                "The ${facts.data.0.team} team takes care of it and aims to solve it by ${facts.data.0.due} (Bangkok "
                "time).\n\nTo add something, just answer this mail and keep the ticket number in the subject.")


def mail_received(writer: int) -> dict:
    ticket = "${facts.data.0.ticket_id}"
    nodes = [
        start("Started by the mail module (trigger Mail received) for each personal mail to the desk: conversation, "
              "entryId, from, fromName, subject, newConversation. People cannot start it.", roles=("ADMIN",)),
        script("read", "Read the mail", 220, 160, MAIL_READ),
        branch("route", "New or an answer?", 440, 160, ("new", "is_new === true && from_value !== ''"),
               ("answer", "is_new !== true && reference !== ''")),
        respond("ignored", "Not for a ticket", 440, 380, "ignored: no sender or no conversation"),
        sql("known", "Known person?", 660, 60, writer, "SELECT username FROM servicedesk.requesters WHERE username = ?",
            ["${username}"], max_rows=1),
        branch("is_known", "In the staff list?", 880, 60, ("known", "known.rowCount === 1")),
        sql("add_person", "Add the sender", 880, 240, writer,
            """INSERT INTO servicedesk.requesters (username, display_name, department, location_id)
               VALUES (?, ?, 'Not in the staff list', NULL) ON CONFLICT (username) DO NOTHING""",
            ["${username}", "${name_value}"], write=True),
        sql("open", "Open the ticket (triage by subject)", 1100, 60, writer, TRIAGE,
            ["${title_value}", "${title_value}", "${title_value}", "${username}", "${username}", "${reference}",
             "${title_value}"]),
        branch("opened", "Opened?", 1320, 60, ("yes", "open.rowCount === 1")),
        respond("known_conversation", "Already a ticket", 1320, 260, "unchanged: this conversation has a ticket"),
        link_record("link", "About this ticket", 1320, -120, "${reference}", "${open.data.0.ticket_id}"),
        clock("targets", "Start the service targets", 1540, -120, "start", "${open.data.0.ticket_id}",
              policy="${open.data.0.policy}"),
        keep_due("due", "Keep the due times", 1760, -120, writer, "${open.data.0.ticket_id}", "targets"),
        sql("facts", "Ticket facts", 1540, 60, writer, FACTS, ["${open.data.0.ticket_id}"], max_rows=1),
        add_event("triage_event", "Note the triage", 1760, 60, "${reference}",
                  f"Ticket {ticket} opened from this mail: ${{facts.data.0.category}}, "
                  "${facts.data.0.priority_text}, team ${facts.data.0.team}."),
        branch("should_confirm", "Confirm?", 1980, 60, ("yes", "confirm === true")),
        identity(writer, 2200, 0),
        send_mail("confirm", "Confirm by mail (automatic)", 2420, 0, "${reference}", CONFIRMATION,
                  f"Re: ${{title_value}} [{ticket}]", to="${from_value}", automatic=True),
        branch("mailed", "Confirmation sent?", 2640, 0, ("sent", "confirm.sent === true")),
        add_event("held_event", "Note why not", 2640, 160, "${reference}",
                  "No confirmation mailed: ${confirm.skipped} (the mail module holds back automatic mail that could "
                  "loop)."),
        respond("confirmed", "Ticket opened", 2880, 60, f"{ticket} opened from the mail of ${{from_value}}",
                ticketId=ticket),
        respond("no_confirmation", "Opened, not confirmed", 2880, 260,
                f"{ticket} opened; the confirmation was not sent", error="${_lastError}"),
        respond("failed", "Not opened", 1100, 380, "not opened: the ticket could not be saved", error="${_lastError}"),
        # An answer to an existing conversation: reopen a resolved ticket, note a mail on a closed one.
        sql("ticket", "Which ticket?", 660, 520, writer,
            "SELECT ticket_id, status FROM servicedesk.tickets WHERE conversation_ref = ?", ["${reference}"],
            max_rows=1),
        branch("state", "Ticket state?", 880, 520, ("none", "ticket.rowCount !== 1"),
               ("resolved", "ticket.data[0].status === 'resolved'"), ("closed", "ticket.data[0].status === 'closed'"),
               ("waiting", "ticket.data[0].status === 'waiting'")),
        sql("answered", "Back to work", 1100, 780, writer,
            "UPDATE servicedesk.tickets SET status = 'in_progress', last_actor = 'mail' WHERE ticket_id = ? "
            "AND status = 'waiting'", ["${ticket.data.0.ticket_id}"], write=True),
        clock("resume", "Run the clocks again", 1320, 780, "resume", "${ticket.data.0.ticket_id}"),
        keep_due("resume_due", "Keep the due times", 1540, 780, writer, "${ticket.data.0.ticket_id}", "resume"),
        add_event("resume_event", "Note the answer", 1760, 780, "${reference}",
                  "${name_value} answered; the service target clocks run again."),
        clock("reopen_clock", "Reopen the targets", 1320, 360, "reopen", "${ticket.data.0.ticket_id}"),
        keep_due("reopen_due", "Keep the due times", 1540, 360, writer, "${ticket.data.0.ticket_id}", "reopen_clock"),
        respond("no_ticket", "No ticket", 1100, 700, "ignored: the conversation belongs to no ticket"),
        sql("reopen", "Open it again", 1100, 460, writer,
            "UPDATE servicedesk.tickets SET status = 'in_progress', last_actor = 'mail' WHERE ticket_id = ? "
            "AND status = 'resolved'", ["${ticket.data.0.ticket_id}"], write=True),
        add_event("reopen_event", "Note the reopening", 1320, 460, "${reference}",
                  "Reopened: ${name_value} answered by mail after the resolution."),
        add_event("closed_event", "Note the late mail", 1100, 600, "${reference}",
                  "Mail from ${name_value} on a closed ticket; it stays closed. If this is a new issue, ask for a "
                  "new mail without the ticket number."),
        respond("reopened", "Reopened", 1540, 460, "${ticket.data.0.ticket_id} reopened by a mail"),
        respond("added", "Added", 1320, 600, "mail added to ${ticket.data.0.ticket_id}"),
    ]
    edges = [edge("start", "read"), edge("read", "route"), edge("route", "known", "branch-0"),
             edge("route", "ticket", "branch-1"), edge("route", "ignored", "else"), edge("known", "is_known"),
             edge("is_known", "open", "branch-0"), edge("is_known", "add_person", "else"), edge("add_person", "open"),
             edge("add_person", "failed", "error"), edge("open", "opened"), edge("open", "failed", "error"),
             edge("opened", "link", "branch-0"), edge("opened", "known_conversation", "else"),
             edge("link", "targets"), edge("link", "targets", "error"), edge("targets", "due"),
             edge("targets", "facts", "error"), edge("due", "facts"), edge("due", "facts", "error"),
             edge("facts", "triage_event"), edge("triage_event", "should_confirm"),
             edge("triage_event", "should_confirm", "error"),
             edge("should_confirm", "identity", "branch-0"), edge("should_confirm", "confirmed", "else"),
             edge("identity", "confirm"), edge("confirm", "mailed"), edge("confirm", "no_confirmation", "error"),
             edge("mailed", "confirmed", "branch-0"), edge("mailed", "held_event", "else"),
             edge("held_event", "confirmed"), edge("held_event", "confirmed", "error"),
             edge("identity", "no_confirmation", "error"),
             edge("ticket", "state"), edge("state", "no_ticket", "branch-0"), edge("state", "reopen", "branch-1"),
             edge("state", "closed_event", "branch-2"), edge("state", "answered", "branch-3"),
             edge("state", "added", "else"),
             edge("answered", "resume"), edge("answered", "added", "error"), edge("resume", "resume_due"),
             edge("resume", "resume_event", "error"), edge("resume_due", "resume_event"),
             edge("resume_due", "resume_event", "error"), edge("resume_event", "added"),
             edge("resume_event", "added", "error"),
             edge("reopen", "reopen_clock"), edge("reopen_clock", "reopen_due"),
             edge("reopen_clock", "reopen_event", "error"), edge("reopen_due", "reopen_event"),
             edge("reopen_due", "reopen_event", "error"), edge("reopen_event", "reopened"),
             edge("reopen_event", "reopened", "error"),
             edge("closed_event", "added"), edge("closed_event", "added", "error")]
    return flow(model.WF_MAIL_IN, "Opens a ticket for a new mail to the desk (category, priority and CI from the "
                "subject, team from the database), ties the conversation to it, starts its service targets in "
                "Capisco, notes the triage and confirms by an automatic mail. An answer to a waiting ticket runs "
                "the clocks again, one to a resolved ticket opens it again; automatic mail never gets here.",
                nodes, edges)


# ---- Reply (composer of the ticket page) --------------------------------------------------------------------------
# The composer sends message, visibility, action (reply, replyAll, note, new), subject, recipients (a list) and
# reply_to (the conversation entry answered). Everything is checked here, nothing is trusted from the page.
REPLY_CHECK = r"""function text(v) { return v === undefined || v === null ? '' : String(v); }
var body = text(input.message).replace(/\r\n/g, '\n').trim();
output.message_value = body;
output.message_ok = body.length >= 2 && body.length <= 4000;
output.internal = text(input.visibility) === 'internal' || text(input.action) === 'note';
output.subject_value = text(input.subject).replace(/[\u0000-\u001f\u007f]/g, ' ').trim()
  .replace(/^((re|aw|sv|antw)\s*:\s*)+/i, 'Re: ').slice(0, 200);
var raw = input.recipients;
var list = [];
if (raw !== undefined && raw !== null) {
  if (Array.isArray(raw)) { list = raw; }
  else { list = String(raw).replace(/^\s*\[|\]\s*$/g, '').split(/[,;]/); }
}
var clean = [];
var wrong = 0;
for (var i = 0; i < list.length; i++) {
  var one = text(list[i]).trim().toLowerCase();
  if (one === '') { continue; }
  if (one.length <= 254 && /^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$/.test(one)) {
    if (clean.indexOf(one) < 0) { clean.push(one); }
  } else { wrong++; }
}
output.recipients_ok = wrong === 0 && clean.length >= 1 && clean.length <= 20;
output.recipients_value = clean.join(', ');
var parent = text(input.reply_to).trim();
output.reply_value = /^[0-9a-fA-F-]{8,64}$/.test(parent) ? parent : '';"""
REPLY_WHO = """SELECT a.agent, t.status, t.conversation_ref, t.ticket_id,
         s.base || CASE WHEN position('[' || t.ticket_id || ']' IN s.base) > 0 THEN ''
                        ELSE ' [' || t.ticket_id || ']' END AS subject
  FROM servicedesk.tickets t
  CROSS JOIN LATERAL (SELECT coalesce(nullif(?, ''), 'Re: ' || t.title) AS base) s
  CROSS JOIN LATERAL (SELECT count(*) AS agent FROM servicedesk.agents WHERE username = ? AND active) a
  WHERE t.ticket_id = ?"""


def reply(writer: int) -> dict:
    ref = "${who.data.0.conversation_ref}"
    nodes = [
        start("Started from the conversation on the ticket page: ticket_id, message, visibility (public or "
              "internal), action, subject, recipients, reply_to."),
        script("check", "Check the message", 220, 160, REPLY_CHECK),
        sql("who", "Who and which ticket?", 440, 160, writer, REPLY_WHO,
            ["${subject_value}", CALLER, "${ticket_id}"], max_rows=1),
        branch("route", "What to do?", 660, 160,
               ("empty", "message_ok !== true"),
               ("closed", "who.rowCount !== 1 || who.data[0].status === 'closed'"),
               ("not_agent", "who.data[0].agent < 1"),
               ("archive", "!who.data[0].conversation_ref"),
               ("note", "internal === true"),
               ("mail", "recipients_ok === true")),
        respond("too_short", "Empty", 660, 420, "not sent: write between 2 and 4,000 characters"),
        respond("closed", "Closed", 880, 420, "not sent: the ticket is closed or unknown"),
        refused(1100, 420),
        respond("archive", "Archive", 1320, 420, "not sent: this ticket is from the archive and has no conversation"),
        respond("bad_recipients", "Recipients", 1540, 420,
                "not sent: give 1 to 20 recipients, each a mail address"),
        add_note("note", "Internal note", 900, 0, ref, "${message_value}", "${reply_value}"),
        respond("noted", "Noted", 1140, 0, "Internal note added to ${ticket_id}; it is never mailed"),
        identity(writer, 900, 160),
        send_mail("send", "Mail the answer", 1120, 160, ref, "${message_value}", "${who.data.0.subject}",
                  to="${recipients_value}", answers="${reply_value}"),
        branch("went", "Queued?", 1340, 160, ("sent", "send.sent === true")),
        sql("answered", "First answer and status", 1560, 100, writer,
            """UPDATE servicedesk.tickets SET first_response_at = coalesce(first_response_at, now()),
               status = CASE WHEN status IN ('new', 'assigned') THEN 'in_progress' ELSE status END, last_actor = ?
               WHERE ticket_id = ?""", [CALLER, "${ticket_id}"], write=True),
        clock("met", "First response met", 1780, 0, "meet", "${ticket_id}", targets="response"),
        respond("sent", "Mailed", 2000, 100, "Mailed to ${recipients_value} from the desk's mailbox",
                messageId="${send.messageId}"),
        respond("skipped", "Not mailed", 1560, 280, "not sent: no recipient left (${send.skipped})"),
        respond("failed", "Not sent", 1340, 340, "not sent: ${_lastError}"),
    ]
    edges = [edge("start", "check"), edge("check", "who"), edge("who", "route"),
             edge("route", "too_short", "branch-0"), edge("route", "closed", "branch-1"),
             edge("route", "refused", "branch-2"), edge("route", "archive", "branch-3"),
             edge("route", "note", "branch-4"), edge("route", "identity", "branch-5"),
             edge("route", "bad_recipients", "else"), edge("note", "noted"), edge("note", "failed", "error"),
             edge("identity", "send"), edge("identity", "failed", "error"), edge("send", "went"),
             edge("send", "failed", "error"), edge("went", "answered", "branch-0"), edge("went", "skipped", "else"),
             edge("answered", "met"), edge("answered", "sent", "error"), edge("met", "sent"),
             edge("met", "sent", "error")]
    return flow(model.WF_REPLY, "Answers the requester by mail from the desk's mailbox (signature, ticket number and "
                "conversation reference in the subject, threaded to the message answered) or adds an internal note, "
                "which is never mailed. An agent's first answer is the first response.", nodes, edges)


# ---- Resolve ------------------------------------------------------------------------------------------------------
RESOLVED_MAIL = ("Hello ${resolve.data.0.first_name},\n\nyour ticket ${ticket_id} is resolved: "
                 "${resolve.data.0.resolution_note}\n\nIf it is not fixed, just answer this mail within three days "
                 "and the ticket opens again.")


def resolve(writer: int) -> dict:
    ref = "${resolve.data.0.conversation_ref}"
    nodes = [
        start("Started from the ticket page: ticket_id, resolution_code, resolution_note."), *agent_check(writer),
        sql("resolve", "Resolve", 660, 120, writer,
            f"""UPDATE servicedesk.tickets SET status = 'resolved', resolution_code = ?,
                resolution_note = left(NULLIF(trim(?), ''), 2000),
                first_response_at = coalesce(first_response_at, now()), last_actor = ?
                WHERE ticket_id = ? AND status IN {OPEN} AND length(trim(?)) >= 5
                RETURNING ticket_id, conversation_ref, title, resolution_note,
                          replace(resolution_code, '_', ' ') AS code_text,
                          (SELECT split_part(r.display_name, ' ', 1) FROM servicedesk.requesters r
                           WHERE r.username = tickets.requester) AS first_name""",
            ["${resolution_code}", "${resolution_note}", CALLER, "${ticket_id}", "${resolution_note}"]),
        branch("changed", "Resolved?", 880, 120,
               ("mail", "resolve.rowCount === 1 && !!resolve.data[0].conversation_ref"),
               ("archive", "resolve.rowCount === 1")),
        clock("met", "Targets met", 1100, -100, "meet", "${ticket_id}"),
        identity(writer, 1100, 40),
        send_mail("tell", "Tell the requester", 1320, 40, ref, RESOLVED_MAIL,
                  "Re: ${resolve.data.0.title} [${ticket_id}]"),
        add_event("event", "Note the resolution", 1540, 40, ref, "Resolved (${resolve.data.0.code_text})."),
        respond("done", "Resolved", 1760, 40, "${ticket_id} resolved and the requester told by mail; an answer "
                                              "within three days opens it again"),
        respond("done_quiet", "Resolved, no mail", 1100, 220, "${ticket_id} resolved"),
        respond("unmailed", "Resolved, mail failed", 1540, 220, "${ticket_id} resolved; the mail was not sent",
                error="${_lastError}"),
        respond("unchanged", "Not resolved", 880, 340,
                "not changed: the ticket is not open, or the note is shorter than 5 characters"),
        refused(440, 340)]
    edges = [edge("start", "who"), edge("who", "is_agent"), edge("is_agent", "resolve", "branch-0"),
             edge("is_agent", "refused", "else"), edge("resolve", "changed"), edge("resolve", "unchanged", "error"),
             edge("changed", "met", "branch-0"), edge("changed", "done_quiet", "branch-1"),
             edge("met", "identity"), edge("met", "identity", "error"),
             edge("changed", "unchanged", "else"), edge("identity", "tell"), edge("identity", "unmailed", "error"),
             edge("tell", "event"), edge("tell", "unmailed", "error"), edge("event", "done"),
             edge("event", "done", "error")]
    return flow(model.WF_RESOLVE, "Resolves an open ticket with a resolution code and note and mails the note to "
                "the requester; an answer within three days opens the ticket again.", nodes, edges)
