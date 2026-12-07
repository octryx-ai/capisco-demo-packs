# Service Desk for Capisco

This folder installs the workspace **Service Desk** with two applications: **IT Service Desk** for the IT staff and
**IT Help**, the self-service portal for everybody else, and connects the desk's mailbox `it-help@valunthi.example`.
The content is built only from Capisco's widgets, workflows, data sources, ontology, conversation store and mail
module; nothing in Capisco was changed for it.

| Page | Application | What it shows | Where the data comes from |
|---|---|---|---|
| My work (start page) | IT Service Desk | The signed-in agent's open tickets as cards, most urgent first, each with priority, SLA chip and a bar of the resolution time used; rings for the last 30 days (within target, first answer, satisfaction); unassigned tickets of the agent's team; tickets waiting for the requester; the latest milestones of the agent's tickets. **Take next ticket**. Team leads can show another agent's work. | `servicedesk_cockpit.open_tickets`, `ticket_board`, `ticket_timeline` |
| Service desk | IT Service Desk | The queue of every open ticket with search and filters (team, priority, SLA, kind, owner), count chips (overdue, due within 1 h / 4 h, unassigned, waiting), grid actions **Assign** and **Escalate**, and open work by team and category as a sunburst. | `open_tickets` |
| Ticket | IT Service Desk (opened from a link) | One ticket, conversation first: a short header (number, subject, kind, channel, problem, escalation, VIP); the **Conversation** widget over two thirds of the width, reading the ticket's conversation from Capisco's conversation store (the requester's mails, the desk's mails, internal notes, events; **Reply**, **Reply all**, **Add note** open a composer that runs Reply to ticket, which mails the answer or stores the note; read-only once the ticket is closed); a sidebar with status, priority and SLA chip (time left), properties with the conversation reference, resolution time used, **Assign**, **Resolve**, **Escalate**, **Link to problem**, **Wait for requester** (**Reopen** when resolved), the **Service targets** widget (first response and resolution: state, due time, working time left, history), the **Ticket fields** widget (record fields: business impact, supplier case, loan device, follow-up date, workaround; the cost only for builders), the watchers with **Watch** / **Stop watching**, the configuration items around the ticket's CI as a small graph, the linked problem and change, other open tickets on the same CI. A ticket of the archive (before the mailbox) has no conversation; the page says so. | `ticket_board`, provider **Conversation entries** (bound to the ticket row's `conversation_ref`), provider **Conversation watchers**, `cmdb_edges` |
| Changes | IT Service Desk | A Gantt chart of the changes from a week back to two weeks ahead, lanes per team, coloured by risk; the request form; the open CAB approvals; changes per day; the change register with the grid actions **Start**, **Completed**, **Failed, backed out**, **Cancel**. | `change_board`, Capisco approvals |
| CMDB | IT Service Desk | What a service runs on (service → application → server / database → network) as a graph with an icon per kind, a ring per status and a flag per country; items that need attention; items by kind, class and status; the CI list whose ids open the ontology's object page (CI 360). | `cmdb_edges`, `service_reach`, `ci_catalogue`, the ontology |
| Service levels | IT Service Desk | Desk-wide rings; per team: resolved within target, first answer within target, satisfaction; week by week per team; hours to resolve per priority; opened, resolved and open per day; the age of the open tickets. | `team_service_levels`, `sla_weekly`, `daily_flow`, `backlog_aging` |
| Self-service portal | IT Help | **Ask IT by mail** (the desk's address and how to write), the signed-in person's own tickets, and for a chosen ticket its conversation, read only and seen from the requester (her mails sent, IT's received), **Not fixed: reopen** and a star rating. The requester answers IT's mail; the answer shows up here. | `ticket_board` filtered by `${user.username}`; provider **Conversation entries**, where Capisco shows a user with the role `EXTERNAL` only the public messages of conversations they take part in |

## Who sees what

| Person | Capisco roles | Sees |
|---|---|---|
| IT agent (`narawan.k`, `piyachai.s` in the demo) | `USER`, `IT_AGENT` | both applications; may start the agent workflows |
| Anybody else (`lawan.c`) | `USER`, `EXTERNAL` | only IT Help: the application **IT Service Desk** and its menu carry the role `IT_AGENT`; in a conversation only its public messages, and only of conversations whose participant is the user's mail address |
| CAB member (`piyachai.s`) | `USER`, `IT_AGENT`, `CAB_MEMBER` | as an agent, plus the CAB approvals on Changes |
| Administrator | `ADMIN` | everything; is not an agent, so the agent workflows refuse to start for the administrator |

The installer creates the app roles `IT_AGENT` and `CAB_MEMBER` (roles are not part of a staging export), the role
`EXTERNAL` if it is missing (Capisco's conversation store treats its holders as outsiders, also when they read through
a page of the workspace), a group per team (the mail signature of the team) and the tenant **Valunthi Home**.
Every demo person belongs to that tenant: without a tenant a plain user sees a "No data visible"
notice, and a Capisco approval reaches only people whose tenant covers the run.

## Workflows

Every button, grid action, form submit and the conversation's composer start one of these workflows; Mail received
is started by the mail module. The database's rules (`pipelines/desk_rules.sql`) number new tickets and changes, set
the service level targets from the priority and keep the times of a resolution, closure, escalation and reopening.
What happened on a ticket is written into the ticket's conversation by the workflows (core nodes **Add message**
with kind `event`, **Add note**, and the mail module's **Send mail**), with the caller (`${_context.username}`, which
a payload cannot overwrite) as author; the pack has no history table.

| Workflow | Started from | Who | What it does |
|---|---|---|---|
| Mail received | the mail module's trigger **Mail received** (personal mail only: absence notices, bulk mail and delivery reports never start it) | the mail module (start role `ADMIN`, so no person starts it by hand) | a mail that starts a conversation opens a ticket: an unknown sender joins the staff list ("Not in the staff list"), the subject gives category, configuration item and priority (`servicedesk.mail_routes`, `deskworld/inbox.py`), the database the number and team; **Link conversation to record** ties the mail's conversation to the ticket object, **Service targets** starts the policy of its kind and priority (e.g. *Incident P2*) and the due times Capisco counted go into the ticket row; an internal event notes the triage and an automatic confirmation (Auto-Submitted) with the ticket number goes to the sender, or an internal event says why the mail module held it back. An answer to a ticket waiting for the requester sets it to in progress and runs its clocks again; a personal answer to a resolved ticket opens it again and reopens its targets; one to a closed ticket stays outside (internal event) |
| Assign ticket | Queue grid, Ticket | `IT_AGENT` | gives an open ticket to an active agent, moves it to the agent's team and makes the agent a **watcher** of the conversation |
| Take next ticket | My work | `IT_AGENT` | assigns the most urgent new ticket of the caller's team to the caller (`FOR UPDATE SKIP LOCKED`), who then watches it |
| Reply to ticket | the conversation composer on Ticket | `IT_AGENT` | a public answer goes out with **Send mail**: from IT Service Desk <it-help@valunthi.example>, the sender's signature, the ticket number and the conversation reference in the subject, In-Reply-To and References of the mail answered; the first answer is the first response and **meets** the target `response`. **Add note** (or *Internal*) stores an internal note, which is never mailed. Refused: fewer than 1 or more than 20 recipients, anything that is not a mail address, a closed ticket, a ticket of the archive |
| Resolve ticket | Ticket | `IT_AGENT` | resolution code and a note of 5+ characters, mailed to the requester ("answer within three days and the ticket opens again"), plus an internal event; meets every target |
| Reopen ticket | Ticket, portal | requester or agent | only a resolved ticket; counts the reopening and announces the custom event `ticket.reopened` (**Emit event**) |
| Escalate ticket | Queue grid, Ticket, the Ticket object page | `IT_AGENT` | one level up, optionally one priority up; an archive ticket's targets follow the new priority; a mailed ticket's clocks move to the policy of the new priority (**Change policy**: the working time used so far is kept) |
| Link ticket to problem | Ticket | `IT_AGENT` | to an open problem, or opens a new problem from the ticket |
| Rate ticket | Portal | the requester | 1 to 5 stars on an own resolved ticket |
| Request change | Changes form | `IT_AGENT` | checks the request; a standard low-risk change is pre-approved; a normal or emergency change waits for the CAB in an approval node with `allowSelfApproval: false` (four eyes) and `requiredRoles: [CAB_MEMBER]`, so only CAB members see and decide it. The workflow also checks that the decider is a CAB member in `servicedesk.agents`; otherwise, or without a decision within 72 hours, the change is cancelled. Rejected → `rejected`. |
| Record change outcome | Change register grid | `IT_AGENT` | starts an approved change, records completed, failed (backed out) or cancelled |
| Wait for requester | Ticket | `IT_AGENT` | sets a mailed ticket to waiting and **pauses** its clocks with the reason; the requester's answer by mail runs them again |
| Watch ticket | Ticket (Watch, Stop watching) | `IT_AGENT` | adds or removes the caller as watcher of the conversation; the bell tells watchers about new mails and notes |
| Save ticket fields | the **Ticket fields** widget and the Ticket object page (the type's save workflow) | `IT_AGENT`, `ADMIN` | **Set object fields**: Capisco checks each value and whether the caller may write the field |
| Target at risk | trigger `target.warning` | Capisco (start role `ADMIN`) | notes in the conversation that a target is at risk, with its due time in Bangkok time |
| Target missed | trigger `target.breached` | Capisco | escalates one level (a missed first response to the team lead, a missed resolution to the IT manager) and notes it |
| Ticket reopened | trigger `event.ticket.reopened` | Capisco | reopens the ticket's targets by their rules (a met first response stays met, the resolution runs on) and keeps the new due times; a requester reopening from the portal cannot reach the clocks herself, a run started by an event acts for the workspace |

Agent workflows name `IT_AGENT` in their start node's `allowedRoles`, so Capisco refuses a start by anybody else
before a node runs; they then also check that the caller is an active agent of the desk. All writes go through the
data source **Service desk records (demo)** (role `capisco_desk_writer`), the pages read through **Service desk data
(demo)** (role `capisco_desk_reader`).

## Ontology (CMDB and CI 360)

The ontology of the workspace was made with Capisco's ontology detection on the pack's database (reader data
source, schema `servicedesk`), then decided and named by `authoring/ontology.py`:

- **Object types** (13): Configuration item, Service, Application, Server, Database, Network device, Location, Team,
  IT agent, Staff member, Ticket, Problem, Change, each with a Lucide icon and labelled properties.
- **Is-a**: Service, Application, Server, Database and Network device share the key of Configuration item
  (`ci_id`), which detection proposes as specialisations.
- **Relations** (17): Depends on / Needed by (the n:m table `ci_relations`), Site, Owner team, the ticket's
  Configuration item, Problem, Related change, Assignee, Requester, and those of problems and changes.
- **Taxonomies**: **CI class** (`ci_classes`, a tree by `parent_code`) and **Ticket category**.
- **No time event**: a ticket's history is its conversation in Capisco, not a table.
- **Object action**: Escalate on a ticket (runs the workflow Escalate ticket).

Capisco's staging export carries the published ontology as `ontology/service-desk.json`; the installer's import
publishes it, and the object types read the datasets named after the tables (`configuration_items`, `tickets`, ...),
which travel in the same ZIP. The CMDB page's CI list links each id to the object page
(`/objects/configuration_item/<id>?workspace=service-desk`: properties, CI class, related items, tickets, changes).
Under Administration → Ontology the workspace's model can be read and changed. A new detection run keeps an accepted
type as it was, so `ontology.py` brings the types' properties in line with their tables and imports the model again
as an ontology file (see Known limits).

## Mail

The mail comes from Capisco's **mail module** (`capisco-mail-<version>.jar`, repository capisco-modules). The
installer (`install_mail.py`) configures, each found by name and updated on a re-run:

| What | Setting |
|---|---|
| Password | the secret variable `DESK_MAIL_PASSWORD` (from the environment, or the GreenMail password of `make mail-up`); forms hold only `${DESK_MAIL_PASSWORD}` |
| Mailbox (Messaging → Inbound accounts) | **IT help mailbox**, adapter Mailbox (IMAP), folder INBOX, every 10 s (60 s for a real server), mark as seen after intake, new conversations allowed, domain `valunthi.example` may answer; workspace Service Desk, tenant Valunthi Home; connection test, then started |
| SMTP profile (Messaging → Mail) | **Valunthi IT mail**, the same server |
| Identity | **IT Service Desk** `<it-help@valunthi.example>`, Reply-To the same, allowed domain `valunthi.example`, **reference in the subject** on (the conversation reference `[C-…]`; the workflows add the ticket number `[INC-…]`) |
| Signatures | the desk's default; one per team for the members of the group `IT team <team>`; the personal signature of `piyachai.s` (saved as him on his profile screen, with `DEMO_USER_PASSWORD`). The mail module uses the personal one unless the default locks them, then the team's, then the default |
| Trigger (Messaging → Triggers) | **Mail received** → workflow Mail received, for this mailbox |
| `servicedesk.desk_settings` | `mail_identity`: the identity's id, which the workflows read (a node setting cannot read a Capisco variable) |

Capisco must load the module and be allowed to reach the mail server: start it with the jar in its plugins folder
(`-Dloader.path=plugins/`) and, for GreenMail on this machine, `APP_MESSAGING_MAIL_PLAIN_HOSTS=127.0.0.1` (GreenMail's
test ports have no TLS) and `CONNECTOR_POLICY_JSON={"loopbackHosts":["127.0.0.1:55443","127.0.0.1:55444"]}`
(loopback hosts are refused unless listed).

### A real mailbox

Point the installer at your mail server instead of GreenMail; nothing else changes:

| Variable | Meaning (default for a real server) |
|---|---|
| `DESK_IMAP_HOST`, `DESK_IMAP_PORT` (993), `DESK_IMAP_SECURITY` (`tls`; or `starttls`) | the mailbox's IMAP server |
| `DESK_IMAP_USER`, `DESK_IMAP_FOLDER` (`INBOX`) | the login and the folder the desk reads (one folder per account) |
| `DESK_SMTP_HOST`, `DESK_SMTP_PORT`, `DESK_SMTP_SECURITY` (`starttls`; or `tls`), `DESK_SMTP_USER` (the IMAP user) | sending |
| `DESK_MAIL_PASSWORD` | the mailbox password; stored once as a secret Capisco variable |
| `DESK_MAIL_ADDRESS` | the desk's address (From and Reply-To; its domain becomes the identity's allowed domain) |

Use a test mailbox: every personal mail in its folder becomes a ticket and gets an automatic confirmation. Public
hosts pass the egress policy by default; a host in a private network must be listed in `CONNECTOR_POLICY_JSON`, and an
internal certificate authority goes into `app.messaging.mail.trust-store`. For **Microsoft 365** or **Google** use
OAuth instead of a password: after the install, Messaging → Mail → **OAuth connections** → New → **Connect**, then set
the account's and the SMTP profile's login to `oauth` with that connection (Capisco's `docs/mail-setup.md`). The staff
list knows people by `<user>@valunthi.example`; senders of other domains join it as "Not in the staff list" under
their address, and a portal user sees a conversation when their Capisco mail address is a participant. `make
mail-seed` refuses to write to a real server.

## Install

Needs a running Capisco with the conversation store and the mail module (newer than 0.0.4, see the pack README), the
demo database with the quickstart loaded (`make quickstart`), a mail server (`make mail-up`, or a real one) and the
pack's Python environment (`psycopg`). From `demo-packs/service-desk`:

```sh
export CAPISCO_URL=http://localhost:8081
export CAPISCO_ADMIN_PASSWORD='<admin password>'
export CAPISCO_ADMIN_INITIAL_PASSWORD='<initial password from the Capisco log>'   # only on a fresh Capisco
export DEMO_USER_PASSWORD='<12+ characters>'                                     # optional: the demo people
make capisco-install PYTHON=python
```

| Variable | Meaning |
|---|---|
| `CAPISCO_URL`, `CAPISCO_ADMIN_USER` (`admin`), `CAPISCO_ADMIN_PASSWORD` | Capisco and the administrator used for the REST calls |
| `CAPISCO_ADMIN_INITIAL_PASSWORD` | Optional: first sign-in of a fresh Capisco |
| `DESK_DSN` or `DEMO_DB_PORT` | Owner connection to the demo database (default `postgresql://demo:demo@127.0.0.1:55440/demo`) |
| `CAPISCO_DB_HOST`, `CAPISCO_DB_PORT` | Make variables: the demo database as Capisco reaches it, if not the same address |
| `DESK_READER_PASSWORD`, `DESK_WRITER_PASSWORD` | Optional passwords of the database roles; without them new roles get random ones |
| `DEMO_USER_PASSWORD` | Optional: creates `narawan.k` (agent), `piyachai.s` (agent, `CAB_MEMBER`) and `lawan.c` (store manager, `EXTERNAL`) with this password and their `@valunthi.example` addresses |
| `DESK_MAIL_PASSWORD`, `DESK_IMAP_*`, `DESK_SMTP_*`, `DESK_MAIL_ADDRESS` | The mailbox (see Mail); by default GreenMail of `make mail-up` |

Secrets are never printed. Re-running is safe: the import reports everything unchanged, a working database password
is kept, existing people keep their passwords, the mail settings are updated in place (one account, one trigger), an
unchanged policy stays at its version, and snippets and event triggers are kept.
`make capisco-check` repeats the page checks; `make capisco-uninstall` removes everything the installer added except the
published ontology record (see Known limits; `DROP_ROLES=1` also drops the database roles).

## What the installer does

1. Creates or updates the roles `capisco_desk_reader` and `capisco_desk_writer` (`db_roles.sql`) and proves from the
   catalogue that the reader only reads and that the writer can only add tickets, staff, problems and changes and
   update the ticket and change columns the workflows touch (no `DELETE`, nothing on the CMDB).
2. Creates the app roles `IT_AGENT` and `CAB_MEMBER`, and `EXTERNAL` if missing.
3. Imports `service-desk.zip` through Capisco's staging import (preview, then import with publish): workspace, both
   applications, pages, menu, datasets, both data sources, the seventeen workflows and the published ontology with the ticket fields.
4. Sets the database variables (`DESK_DB_HOST`, `DESK_DB_PORT`, `DESK_DB_NAME`, `DESK_READER_USER`,
   `DESK_WRITER_USER`) and both data source passwords, and tests both connections.
5. Publishes and activates the workflows, checks that the workspace opens My work, that **IT Service Desk** carries
   its role, and that the ontology arrived (13 object types, the taxonomies CI class, Ticket category and Business
   impact).
6. Creates the team groups; with `DEMO_USER_PASSWORD` the tenant Valunthi Home and the three demo people in it.
7. Configures the mail (section Mail), tests the mailbox and the SMTP server and starts the mailbox.
8. Checks what the ZIP brought besides pages and workflows (`install_records.py`; it sets anything missing or
   different): the business calendar **Valunthi IT desk
   hours** (Asia/Bangkok, 07:00-22:00 every day), one service target policy per kind and priority (*Incident P1* counts
   around the clock, the others in desk hours; first response and resolution from `deskworld/org.py`), the team's
   snippets (*Ask for details*, *Supplier is on it*, *Loan device*) and the triggers of the three event workflows.
9. Runs every query of every page as a viewer runs it (SQL through `POST /api/appbuilder/v2/pages/{id}/run`, the
   conversation through `POST /api/page-providers/conversation.entries/query`, bound to its ticket row).

## Files

| Path | Purpose |
|---|---|
| `install.py`, `install_db.py`, `db_roles.sql`, `install_mail.py`, `install_records.py` | Installer, database roles and grants, the mail settings, calendar, policies, snippets and event triggers |
| `page_check.py`, `capisco_api.py` | Page check through the viewer path; small REST client (standard library) |
| `service-desk.zip`, `content/` | Capisco staging export of the workspace and what it uses, and the same files unpacked |
| `authoring/` | How the content was made: `build_content.py` builds it on a development Capisco, `export_content.py` exports it; `content_model.py` (names), `ontology.py` (detection and decisions), `workflows.py` with `mail_flows.py`, `change_flows.py`, `record_flows.py` and the node builders `flow_kit.py`, `pages.py` with `page_work.py`, `page_ticket.py`, `page_changes.py`, `page_cmdb.py`, `page_levels.py`, `page_portal.py`, and the builders `layout_kit.py`, `desk_kit.py` |

Maintainers: `make capisco-author` (with `CAPISCO_URL`, `CAPISCO_ADMIN_PASSWORD`, `DESK_READER_PASSWORD` and
`DESK_WRITER_PASSWORD`) rebuilds the content and rewrites the ZIP and `content/`. The export is scoped to the
workspace; `export_content.py` refuses a ZIP with anything foreign, a secret, or two files whose names differ only in
case.

## Known limits (Capisco with the conversation store and the mail module)

What a commercial service-management suite has and this pack does not, because Capisco has no building block for it
yet; none of it was worked around inside Capisco.

- **History before the mailbox.** The conversation store dates every entry when it is written and has no import of
  older entries, so the 90 days of generated history stay facts of the tickets (the archive); only tickets that come
  in by mail have a conversation. The tickets that were open at the end of the history are sent again as mail.
- **No conversation from a workflow.** No workflow node starts a conversation, so a ticket is opened from a mail (the
  mail module starts the conversation, **Link conversation to record** ties it to the ticket); a portal form or a phone
  ticket without a mail cannot get a conversation. The portal therefore asks people to write a mail.
- **Authors of workflow entries.** Notes and events written by a workflow, and `{{me.name}}` in a snippet, carry the
  user name (`narawan.k`), not the display name; events written without a subject show the conversation's subject on their line, so the pack gives
  every event its text as subject.
- **Identity by id.** The Send mail node takes the identity's id, and node settings cannot read Capisco variables;
  the installer notes the id in `servicedesk.desk_settings`.
- **Trigger input.** Mail received hands over sender, subject and references but not the text, so the triage reads
  only the subject.
- **Notifications.** Assignment, escalation or a CAB request notify nobody inside Capisco; people see them on My
  work, the queue and the approvals panel, and the requester gets mail.
- **Two clocks for one ticket.** The archive keeps its clock-hour targets in the ticket table; a mailed ticket's
  targets are Capisco's clocks (desk hours, paused while waiting), and the workflows copy their due times into the
  row so the queue pages, written in SQL, can sort by them. Policies, snippets and trigger subscriptions travel in the
  ZIP; the installer checks them.
- **Reloading the database.** `make load` numbers tickets from the archive again, while Capisco keeps the clocks,
  fields and conversations of the mailed tickets under their numbers. Run `make capisco-uninstall` before reloading a
  desk that has received mail, or a new ticket may show an old ticket's targets and fields.
- **Uploads in the composer.** Files that come with a mail are stored with it; agents cannot attach files from the
  composer.
- **Reply all** puts every address of the message into the composer, the desk's own included; the mail module never
  sends to its own mailboxes, so nothing loops.
- **Knowledge base, approver groups, simplified portal.** No articles; an approval node requires a role, not a group
  or quorum; a portal user still sees Capisco's shell.
- **Ontology after a schema change.** A new detection keeps an accepted type as it was and a draft edit cannot add or
  remove properties; `ontology.py` imports the corrected model again as an ontology file.
- **Uninstall.** Capisco cannot delete a published ontology, and it keeps conversations and sent mail as business
  data; both stay after `make capisco-uninstall`.
- **Approval answers.** For an unknown approval id the approval API answers "outside your tenants" instead of "not
  found".
