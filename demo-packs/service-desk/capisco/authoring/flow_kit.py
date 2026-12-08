"""Builders for workflow graphs: nodes, edges, SQL and script steps, and the conversation and mail nodes.

The conversation nodes come with Capisco (Add message, Add note); Send mail comes with the mail module. They act for
the workflow's workspace, so every flow of the pack lives in the Service Desk workspace.
"""
from __future__ import annotations

import content_model as model

OPEN = "('new', 'assigned', 'in_progress', 'waiting')"
CALLER = "${_context.username}"
# The id of the desk's mail identity: a node setting cannot read a Capisco variable, so the installer notes it here.
IDENTITY_SQL = "SELECT value FROM servicedesk.desk_settings WHERE name = 'mail_identity'"


def node(node_id: str, kind: str, label: str, x: int, y: int, configuration: dict | None = None, **data) -> dict:
    payload = {"label": label, "configuration": configuration or {}}
    payload.update(data)
    return {"id": node_id, "type": kind, "position": {"x": x, "y": y}, "data": payload}


def edge(source: str, target: str, handle: str | None = None) -> dict:
    item = {"id": f"e-{source}-{target}" + (f"-{handle}" if handle else ""), "source": source, "target": target}
    if handle:
        item["sourceHandle"] = handle
    return item


def respond(node_id: str, label: str, x: int, y: int, outcome: str, **fields) -> dict:
    return node(node_id, "responseNode", label, x, y, {"responseTemplate": {"outcome": outcome, **fields}})


def sql(node_id, label, x, y, source, statement, parameters, write=False, max_rows=0):
    configuration = {"dataSourceId": source, "query": " ".join(statement.split()), "parameters": parameters}
    if write:
        configuration["mode"] = "write"
    if max_rows:
        configuration["maxRows"] = max_rows
    return node(node_id, "dataQueryNode", label, x, y, configuration)


def script(node_id, label, x, y, code):
    return node(node_id, "scriptNode", label, x, y, {}, scriptContent=code, language="javascript")


def branch(node_id, label, x, y, *conditions):
    return node(node_id, "conditionalNode", label, x, y,
                {"branches": [{"label": name, "condition": condition} for name, condition in conditions]})


def start(description: str, roles=(model.AGENT_ROLE,)) -> dict:
    """The start node; Capisco refuses a start by anyone without one of `roles` (empty: every signed-in user)."""
    return node("start", "startNode", "Started from a page", 0, 160, {"description": description},
                allowedRoles=list(roles))


def agent_check(source, x=220, y=160):
    """Two nodes: read the caller's agent row, then branch on it. Next node ids: 'is_agent' branch-0 / else."""
    return [sql("who", "Who is asking?", x, y, source,
                "SELECT username, team_id, cab_member FROM servicedesk.agents WHERE username = ? AND active",
                [CALLER], max_rows=1),
            branch("is_agent", "IT agent?", x + 220, y, ("agent", "who.rowCount === 1"))]


def refused(x, y):
    return respond("refused", "Not for you", x, y, "not changed: only IT staff of the service desk may do this")


def flow(name: str, description: str, nodes: list, edges: list) -> dict:
    return {"name": name, "entryPoint": "start", "active": True, "nodes": nodes, "edges": edges,
            "description": description, "comment": "Service Desk demo pack"}


def extension(node_id: str, label: str, x: int, y: int, kind: str, settings: dict, required=()) -> dict:
    return node(node_id, "extensionNode", label, x, y, settings, extensionType=kind, requiredSettings=list(required))


def add_event(node_id: str, label: str, x: int, y: int, conversation: str, text: str,
              visibility: str = "internal") -> dict:
    """A one-line event in the ticket's conversation (core node Add message, kind event).

    The event line shows an entry's subject first, and an entry without one gets the conversation's subject, so the
    event's text is its subject as well."""
    return extension(node_id, label, x, y, "conversation.add-message",
                     {"conversation": conversation, "kind": "event", "visibility": visibility, "subject": text,
                      "text": text}, ("text",))


def add_note(node_id: str, label: str, x: int, y: int, conversation: str, text: str, answers: str = "") -> dict:
    return extension(node_id, label, x, y, "conversation.add-note",
                     {"conversation": conversation, "entryId": answers, "text": text}, ("text",))


def send_mail(node_id: str, label: str, x: int, y: int, conversation: str, text: str, subject: str, to: str = "",
              automatic: bool = False, answers: str = "") -> dict:
    """Send mail (mail module): the desk's identity, the signature chosen by the module, one Message-ID per mail."""
    return extension(node_id, label, x, y, "mail.send",
                     {"conversation": conversation, "identity": "${identity.data.0.value}", "signature": "auto",
                      "to": to, "cc": "", "subject": subject, "text": text, "attachments": "",
                      "automatic": "true" if automatic else "false", "parentEntryId": answers},
                     ("conversation", "identity", "text"))


def identity(source, x, y) -> dict:
    return sql("identity", "The desk's mail identity", x, y, source, IDENTITY_SQL, [], max_rows=1)


# ---- Capisco's records: service target clocks, record fields, conversation link and watchers -----------------------
TICKET_TYPE = "ticket"


def clock(node_id: str, label: str, x: int, y: int, operation: str, ticket: str, policy: str = "",
          targets: str = "", reason: str = "") -> dict:
    """Service targets (core node targets.clock) on the ticket's object; returns `clocks` by target with dueAt."""
    return extension(node_id, label, x, y, "targets.clock",
                     {"operation": operation, "policy": policy, "objectType": TICKET_TYPE, "objectId": ticket,
                      "targets": targets, "reason": reason}, ("operation",))


def keep_due(node_id: str, label: str, x: int, y: int, source, ticket: str, step: str) -> dict:
    """Writes the due times the clock node `step` counted (desk hours) into the ticket row the queue pages read.

    A target without a due time (met, paused or unknown) leaves the column as it is."""
    due = "CASE WHEN ? ~ '^[0-9]{4}-' THEN ?::timestamptz ELSE COL END"
    response = "${" + step + ".clocks.response.dueAt}"
    resolution = "${" + step + ".clocks.resolution.dueAt}"
    return sql(node_id, label, x, y, source,
               f"""UPDATE servicedesk.tickets SET response_due_at = {due.replace('COL', 'response_due_at')},
                   resolve_due_at = {due.replace('COL', 'resolve_due_at')} WHERE ticket_id = ?""",
               [response, response, resolution, resolution, ticket], write=True)


def link_record(node_id: str, label: str, x: int, y: int, conversation: str, ticket: str) -> dict:
    """Ties the mail's conversation to the ticket object, so snippets can fill {{record.<field>}}."""
    return extension(node_id, label, x, y, "conversation.link-record",
                     {"conversation": conversation, "recordKind": "OBJECT", "recordType": TICKET_TYPE,
                      "recordKey": ticket}, ("conversation", "recordType", "recordKey"))


def watch(node_id: str, label: str, x: int, y: int, conversation: str, user: str = "", stop: bool = False) -> dict:
    return extension(node_id, label, x, y, "conversation.watch",
                     {"conversation": conversation, "user": user, "action": "stop" if stop else "watch",
                      "level": "all"}, ("conversation",))
