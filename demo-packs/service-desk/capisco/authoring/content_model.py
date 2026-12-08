"""Names and definitions of the Service Desk content; the single place install and authoring share."""
from __future__ import annotations

WORKSPACE = {"key": "service-desk", "name": "Service Desk",
             "description": "Tickets, changes, the CMDB and service levels of Valunthi Home's IT department",
             "icon": "Headset", "color": "#6b3fa0", "sortOrder": 50}
# Role of the IT staff: it opens the IT Service Desk application and starts the agent workflows. Staff without it see
# only the IT Help portal.
AGENT_ROLE = "IT_AGENT"
AGENT_ROLE_DESCRIPTION = "Service Desk demo pack: IT staff who work tickets, changes and the CMDB"
# Role of the change advisory board: only its members see and decide CAB approvals (approval node requiredRoles).
CAB_ROLE = "CAB_MEMBER"
# Capisco's conversation store treats holders of this role (app.conversations.external-roles, default EXTERNAL) as
# outsiders: they see only the public messages of conversations they take part in, also through the pack's pages.
PORTAL_ROLE = "EXTERNAL"
PORTAL_ROLE_DESCRIPTION = "Outside the team of a conversation: sees only its public messages (conversation store)"
# The pack's own roles; uninstall removes them (EXTERNAL is Capisco's and stays).
APP_ROLES = {AGENT_ROLE: AGENT_ROLE_DESCRIPTION,
             CAB_ROLE: "Service Desk demo pack: change advisory board, decides normal and emergency changes"}
# Two applications in one workspace: the agents' work queue and the staff portal everybody may open.
DESK_APP = {"name": "IT Service Desk", "slug": "it-service-desk", "icon": "Headset", "color": "#6b3fa0",
            "description": "Work queue, tickets, changes with CAB approval, CMDB and service levels",
            "type": "BUILDER", "active": True, "sortOrder": 10,
            "roles": [AGENT_ROLE]}
PORTAL_APP = {"name": "IT Help", "slug": "it-help", "icon": "LifeBuoy", "color": "#6b3fa0",
              "description": "Ask IT for help or for something new, and follow your own tickets",
              "type": "BUILDER", "active": True, "sortOrder": 11}
APPLICATIONS = [DESK_APP, PORTAL_APP]
MENU = {DESK_APP["name"]: ("Service desk", "Headset"), PORTAL_APP["name"]: ("Help", "LifeBuoy")}

# Connection values travel as ${...} references; each installation sets them as Capisco environment variables.
ENVIRONMENT = {
    "DESK_DB_HOST": "Host of the demo PostgreSQL as Capisco sees it",
    "DESK_DB_PORT": "Port of the demo PostgreSQL",
    "DESK_DB_NAME": "Database name of the demo PostgreSQL",
    "DESK_READER_USER": "Read-only role for the service desk (SELECT on schemas servicedesk, servicedesk_cockpit)",
    "DESK_WRITER_USER": "Role of the workflows: adds tickets, replies, problems and changes, updates ticket fields",
}
JDBC_URL = "jdbc:postgresql://${DESK_DB_HOST}:${DESK_DB_PORT}/${DESK_DB_NAME}"
READER_ROLE = "capisco_desk_reader"
WRITER_ROLE = "capisco_desk_writer"
READER_SOURCE = "Service desk data (demo)"
WRITER_SOURCE = "Service desk records (demo)"
DATA_SOURCES = {
    READER_SOURCE: {"user_variable": "DESK_READER_USER", "role": READER_ROLE},
    WRITER_SOURCE: {"user_variable": "DESK_WRITER_USER", "role": WRITER_ROLE},
}

# People of the fictional IT department and staff that the installer can create as Capisco users (with
# DEMO_USER_PASSWORD); their user names are the ones in the data, so "My work" and "My tickets" find their rows.
# The group of the IT staff: the ontology's object pages (CI 360) show a type only to groups on its dataset's
# access list, and dataset access lists are not part of a staging export, so the installer grants them.
AGENT_GROUP = {"name": "IT service desk", "description": "Service Desk demo pack: IT agents; reads the CMDB objects"}
# The tenant the demo people belong to: without one a plain user sees no data, and an approval reaches only people
# whose tenant covers the run.
TENANT = {"name": "Valunthi Home", "externalKey": "valunthi-home"}
DEMO_USERS = [
    {"username": "narawan.k", "firstName": "Narawan", "lastName": "Kitpon", "agent": True, "team": "SD",
     "what": "first-line agent (Service Desk): My work, the queue, answers by mail, requests a change"},
    {"username": "piyachai.s", "firstName": "Piyachai", "lastName": "Sonrin", "agent": True, "cab": True,
     "team": "INFRA", "what": "lead of Servers and Databases, CAB member, has a personal mail signature"},
    {"username": "lawan.c", "firstName": "Lawan", "lastName": "Chaimo", "agent": False,
     "what": "store manager in Chiang Mai: mails IT and follows her tickets in the IT Help portal"},
]

# ---- Mail (Capisco's mail module) --------------------------------------------------------------------------------
# The desk's mailbox. The installer connects it to GreenMail (make mail-up) unless DESK_IMAP_HOST and DESK_SMTP_HOST
# name a real mail server (capisco/README.md, "A real mailbox").
DESK_ADDRESS = "it-help@valunthi.example"
DESK_DOMAIN = "valunthi.example"
MAIL_ACCOUNT = "IT help mailbox"
MAIL_PROFILE = "Valunthi IT mail"
MAIL_IDENTITY = {"name": "IT Service Desk", "fromName": "IT Service Desk", "fromAddress": DESK_ADDRESS,
                 "replyTo": DESK_ADDRESS, "allowedDomains": DESK_DOMAIN, "subjectReference": "true"}
MAIL_PASSWORD_VARIABLE = "DESK_MAIL_PASSWORD"
# Signatures: the desk's default, one per team (members of the team's group), and a personal one for one agent.
SIGNATURE_DEFAULT = ("IT Service Desk · Valunthi Home Co., Ltd.\nit-help@valunthi.example · ext. 4357, every day "
                     "07:00 to 22:00\nReference {{conversation.reference}}")
TEAM_SIGNATURE = ("{{user.name}}\n{team} · Valunthi Home IT\nit-help@valunthi.example · ext. 4357\n"
                  "Reference {{conversation.reference}}")
PERSONAL_SIGNATURE = {"username": "piyachai.s",
                      "text": "Piyachai Sonrin\nLead, Servers and Databases · Valunthi Home IT\nOn call this week: "
                              "+66 2 555 0142\nReference {{conversation.reference}}"}
TEAM_GROUP_PREFIX = "IT team "

WF_MAIL_IN = "Mail received"
WF_ASSIGN = "Assign ticket"
WF_TAKE_NEXT = "Take next ticket"
WF_REPLY = "Reply to ticket"
WF_RESOLVE = "Resolve ticket"
WF_REOPEN = "Reopen ticket"
WF_ESCALATE = "Escalate ticket"
WF_LINK = "Link ticket to problem"
WF_RATE = "Rate ticket"
WF_CHANGE = "Request change"
WF_CHANGE_DONE = "Record change outcome"
WF_WAIT = "Wait for requester"
WF_WATCH = "Watch ticket"
WF_SAVE_FIELDS = "Save ticket fields"
WF_AT_RISK = "Target at risk"
WF_BREACHED = "Target missed"
WF_REOPENED = "Ticket reopened"
WORKFLOWS = [WF_MAIL_IN, WF_ASSIGN, WF_TAKE_NEXT, WF_REPLY, WF_RESOLVE, WF_REOPEN, WF_ESCALATE, WF_LINK, WF_RATE,
             WF_CHANGE, WF_CHANGE_DONE, WF_WAIT, WF_WATCH, WF_SAVE_FIELDS, WF_AT_RISK, WF_BREACHED, WF_REOPENED]
# Workflows started by Capisco's workspace events (Messaging > Triggers), not by people. Reopen ticket announces
# ticket.reopened with the node Emit event (custom events are named event.<name>).
REOPENED_EVENT = "ticket.reopened"
EVENT_WORKFLOWS = {WF_AT_RISK: "target.warning", WF_BREACHED: "target.breached",
                   WF_REOPENED: "event." + REOPENED_EVENT}

# ---- Service targets (Capisco's clocks) ---------------------------------------------------------------------------
# The desk answers every day from 07:00 to 22:00 Bangkok time; a critical incident counts around the clock.
CALENDAR = {"name": "Valunthi IT desk hours", "timeZone": "Asia/Bangkok", "weekendDays": "", "holidays": [],
            "active": True, "workingHours": {day: ["07:00-22:00"] for day in
                                             ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY",
                                              "SUNDAY")}}
AROUND_THE_CLOCK = {("incident", "P1")}


def policy_name(kind: str, priority: str) -> str:
    """One policy per kind and priority, e.g. "Incident P2"; Mail received starts the one of a new ticket."""
    return f"{kind.capitalize()} {priority}"


def policies(sla: dict) -> dict:
    """Policy name -> definition from the desk's targets (deskworld.org.SLA: (kind, priority) -> minutes)."""
    out = {}
    for (kind, priority), (response, resolve) in sla.items():
        out[policy_name(kind, priority)] = {
            "calendar": None if (kind, priority) in AROUND_THE_CLOCK else CALENDAR["name"],
            "targets": [{"key": "response", "label": "First response", "minutes": response, "warnPercent": 75,
                         "onReopen": "KEEP"},
                        {"key": "resolution", "label": "Resolution", "minutes": resolve, "warnPercent": 80,
                         "onReopen": "CONTINUE"}]}
    return out


# ---- Ticket fields (record fields of the ontology type Ticket; no table column) ---------------------------------
IMPACT_TAXONOMY = {"key": "business_impact", "name": "Business impact", "status": "ACCEPTED", "concepts": [
    {"code": "store_down", "label": "A store cannot sell", "altLabels": ["store down"]},
    {"code": "several", "label": "Several people or tills", "altLabels": []},
    {"code": "one", "label": "One person", "altLabels": []},
    {"code": "none", "label": "No business impact", "altLabels": []}]}
TICKET_FIELDS = [
    {"key": "business_impact", "label": "Business impact", "kind": "CHOICE", "taxonomy": "business_impact",
     "help": "Who cannot work while this is open"},
    {"key": "supplier_case", "label": "Supplier case", "kind": "TEXT",
     "help": "The supplier's own case number, e.g. of the till vendor"},
    {"key": "loan_device", "label": "Loan device", "kind": "OBJECT", "targetType": "configuration_item",
     "help": "A spare device handed over until the ticket is solved"},
    {"key": "follow_up_on", "label": "Follow up on", "kind": "DATE"},
    {"key": "workaround_in_place", "label": "Workaround in place", "kind": "FLAG"},
    {"key": "cost_thb", "label": "Cost THB", "kind": "NUMBER", "readers": "BUILDERS", "editors": "BUILDERS",
     "help": "Parts and supplier cost; only the workspace's builders see it"},
]

# ---- Snippets of the team (conversation composer) -----------------------------------------------------------------
SNIPPETS = [
    {"name": "Ask for details", "body": "Hello {{requester.name}},\n\nto go on with this we need {{prompt.what}}. "
                                       "Just answer this mail; the ticket waits for you until then.\n\n{{me.name}}",
     "prompts": ["what"]},
    {"name": "Supplier is on it", "body": "Hello {{requester.name}},\n\nwe have passed this to the supplier; their "
                                          "case number is {{record.supplier_case}}. We follow up on "
                                          "{{record.follow_up_on}}.\n\n{{me.name}}", "prompts": []},
    {"name": "Loan device", "body": "Hello {{requester.name}},\n\nuntil your device is back, please use "
                                    "{{record.loan_device}}. Give it back at the store office when we close "
                                    "{{conversation.reference}}.\n\n{{me.name}}", "prompts": []},
]

DESK_PAGES = ["My work", "Service desk", "Ticket", "Changes", "CMDB", "Service levels"]
PORTAL_PAGES = ["Self-service portal"]
PAGES = DESK_PAGES + PORTAL_PAGES
PAGE_APP = {**{name: DESK_APP["name"] for name in DESK_PAGES}, **{name: PORTAL_APP["name"] for name in PORTAL_PAGES}}
START_PAGE = "My work"
# Pages that are reached from a link only (no menu entry).
HIDDEN_PAGES = {"Ticket"}
MENU_ICONS = {"My work": "Inbox", "Service desk": "ListChecks", "Ticket": "Ticket", "Changes": "CalendarRange",
              "CMDB": "Network", "Service levels": "Gauge", "Self-service portal": "LifeBuoy"}

C = "servicedesk_cockpit"
S = "servicedesk"
DATASETS = [
    {"name": "Ticket board", "description": "Every ticket with names, labels and its live service level (SLA state, "
                                       "time left, response).", "query": f"SELECT * FROM {C}.ticket_board"},
    {"name": "Ticket timeline", "description": "Milestones of every ticket from its own times: opened, first answer, "
                                               "escalated, resolved, closed.",
     "query": f"SELECT * FROM {C}.ticket_timeline"},
    {"name": "CI catalogue", "description": "Every CI with kind, class, site, status, open tickets and the "
                                                   "services that use it.", "query": f"SELECT * FROM {C}.ci_catalogue"},
    {"name": "CI dependencies", "description": "Dependencies between CIs as graph edges, with kind, status and "
                                               "country of both ends.", "query": f"SELECT * FROM {C}.cmdb_edges"},
    {"name": "Change schedule", "description": "Changes with window in Bangkok time, CAB decision and the services "
                                               "they touch.", "query": f"SELECT * FROM {C}.change_board"},
    {"name": "Problem board", "description": "Problems with root cause, workaround and their linked incidents.",
     "query": f"SELECT * FROM {C}.problem_board"},
    {"name": "Team service levels", "description": "Last 30 days per team: resolution within target, response, "
                                                   "MTTR, satisfaction, open backlog.",
     "query": f"SELECT * FROM {C}.team_service_levels"},
    {"name": "Service levels by week", "description": "Share of tickets resolved within target and MTTR per week "
                                                      "and team.", "query": f"SELECT * FROM {C}.sla_weekly"},
    {"name": "Daily ticket flow", "description": "Tickets opened, resolved and still open per day (Bangkok time).",
     "query": f"SELECT * FROM {C}.daily_flow"},
    {"name": "Choices", "description": "Choice lists for forms: agents, categories, services, problems, CIs.",
     "query": f"SELECT value, label, 'agent' AS list FROM {C}.choice_agents"},
]
