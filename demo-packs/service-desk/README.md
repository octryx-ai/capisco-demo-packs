# Service Desk demo pack

**[Every page in screenshots: README-VIEW.md](README-VIEW.md)**

An IT service desk for a fictional company, built on [Capisco](https://github.com/octryx-ai/capisco) and installed with
one command. Valunthi Home, a home-goods retailer with a head office in Bangkok, a distribution centre and six
stores across Thailand, wants what large companies get from a service-management suite: a mailbox
`it-help@valunthi.example` where every mail becomes a ticket, answers by mail with signature and ticket number, a
work queue with service level countdowns, changes approved by a change advisory board, a CMDB that knows which server
a till depends on, service level reports and a portal where staff follow their tickets. It cannot afford a licence
per agent. **With Capisco it builds that itself**: from its own tables, App Builder pages, workflows, an ontology,
Capisco's conversation store and its mail module, on an empty Capisco with no change to it. For the demo a local
mail server (GreenMail) receives the requesters' mails; pointing the desk at a real mailbox is a few variables.

Status: **ready** (pack 0.1.0). Needs [Capisco 0.0.5](https://github.com/octryx-ai/capisco/releases/tag/v0.0.5)
or newer (Java 25), which brings the conversation store, record fields, service targets and the workflow node Link
conversation to record, plus the **mail module** `capisco-mail-0.0.4.jar` from
[capisco-modules 0.0.4](https://github.com/octryx-ai/capisco-modules/releases/tag/v0.0.4).

![Ticket: the requester's mail, the confirmation with the due time in desk hours, the agent's question, the clocks paused while waiting and running again after her answer, the service targets, ticket fields and watchers on the right](docs/screenshots/03-ticket.webp)

| | |
|---|---|
| ![My work: the agent's own queue as cards with service level bars](docs/screenshots/01-my-work.webp) | ![CMDB service map with an icon per kind, status rings and site flags](docs/screenshots/06-cmdb.webp) |
| ![Changes: calendar, request form and the CAB approvals of a CAB member](docs/screenshots/05-cab-approval.webp) | ![Portal: the store manager's conversation with IT, her mails and IT's answers, without IT's internal notes](docs/screenshots/11-portal-ticket.webp) |

## What you get

| Piece | What it is |
|---|---|
| **Service targets** | Capisco's clocks, not a timer of the pack: a policy per kind and priority (*Incident P2*: first answer in 1 h, resolved in 8 h) counted in the calendar **Valunthi IT desk hours** (07:00-22:00 Bangkok time; a critical incident around the clock). Mail received starts them, the first mail answer meets the first response, **Wait for requester** pauses them until her answer, Resolve meets them, a reopening runs the resolution on. A target at risk or missed starts a workflow by its event: a note, and an escalation to the team lead or the IT manager. |
| **Ticket fields** | Fields the desk adds without a table column, kept by Capisco on the ontology type Ticket: business impact (a choice), supplier case, loan device (a link to a CI), follow up on, workaround in place, and the cost, which only the workspace's builders see. Saved through a workflow, with history and audit; snippets fill them into answers (`{{record.supplier_case}}`). |
| **Work queue** | **My work** (start page): the signed-in agent's open tickets as cards, most urgent first, with a bar of the resolution time used; **Take next ticket**. **Service desk**: every open ticket with filters, count chips (overdue, due within 1 h / 4 h, unassigned, waiting) and the grid actions Assign and Escalate. |
| **Mail** | Every personal mail to `it-help@valunthi.example` opens a ticket: the subject gives category, configuration item and priority, the database number and team, Capisco its service targets, and the sender gets an automatic confirmation with the ticket number. Agents answer from the ticket page: the mail goes out from *IT Service Desk*, with the agent's team signature (or a personal one), the ticket number and the conversation reference in the subject and the right In-Reply-To. The requester's answer threads back into the same conversation; an answer to a resolved ticket reopens it; absence notices and other automatic mail are filed but never reopen or answer anything. Internal notes are never mailed. |
| **Ticket** | A help-desk conversation, not a dashboard: a short header (number, subject, kind, channel); in the middle (two thirds) the ticket's conversation from Capisco's conversation store, with the requester's mails and the desk's answers as cards, quoted text folded, internal notes tinted, events (triage, assignment, escalation, resolution) as one-liners, and **Reply**, **Reply all**, **Add note** opening a composer under the message; on the right the properties with status, priority and the SLA chip with the working time left (desk hours; a P1 incident around the clock, as its service targets count), the actions Assign, Resolve, Escalate, Link to problem (Reopen once resolved), the watchers, the related CIs as a small graph, the linked problem and change and the other open tickets on the CI. |
| **Changes** | Gantt calendar by team and risk, a request form, the CAB approvals and the change register. Normal and emergency changes need a **second person with the role CAB_MEMBER** (four eyes); standard changes are pre-approved. |
| **CMDB** | 150 configuration items: what a service runs on (service → application → server / database → network) as a graph with an icon per kind, a ring per status and a flag per country, items that need attention, the CI class breakdown and the CI list. Every CI opens **CI 360**, the object page of the workspace's **ontology**. |
| **Service levels** | Per team: resolved within target, first answer within target, satisfaction; week by week; hours to resolve per priority; opened, resolved and open per day; the age of the open tickets. |
| **Self-service portal** | A second application, **IT Help**, for everybody: how to write to IT, one's own tickets with what IT promised, the conversation of a ticket from the requester's side (her mails sent, IT's answers received, no internal notes or events: Capisco shows the role `EXTERNAL` only public messages), reopen, rate. Staff without the role `IT_AGENT` see only this application. |
| **Workflows** | Seventeen: **Mail received** (started by the mail module), assign (the assignee watches the ticket), take next, reply (mail or note), resolve (mails the resolution), reopen, escalate, link to problem, rate, request change (CAB approval), record change outcome, wait for requester, watch ticket, save ticket fields, and three that Capisco's events start: **Target at risk**, **Target missed** and **Ticket reopened**. Every button, grid action, form and the composer run one of them; each writes what it did into the ticket's conversation. |
| **Ontology** | Made with Capisco's ontology detection on the pack's tables: 13 object types (Service, Application, Server, Database, Network device and Location among them), Service to Network device as specialisations of Configuration item, 17 relations, the taxonomies **CI class**, Ticket category and Business impact, and the ticket's record fields. It travels in the staging ZIP and the installer publishes it. |
| **History in PostgreSQL** ([`pipelines/`](pipelines)) | 90 days of the desk as the archive: 1,980 resolved and closed tickets, 40 problems, 135 changes, ending at the moment you load it. The 50 tickets that were still open come in as **seed mails** (`make mail-seed`), with a supplier's mail, two follow-ups and an absence notice. There is no history table: a ticket's messages, notes and events live in its conversation in Capisco. |

Capisco features in use: the conversation store (page data provider **Conversation entries** bound to the ticket row
with `contextQuery`, the nodes **Add message** and **Add note**, visibility for team and external participants), the
mail module (IMAP mailbox, SMTP profile, identity, team and personal signatures, the trigger **Mail received**, the
node **Send mail**, threading, automatic-mail classification and loop protection), service targets (business
calendar with time zone and working hours, versioned policies, the node **Service targets** with start, pause, resume,
meet and reopen, the events `target.warning` and `target.breached`, the widget **Service targets**), record fields
(the widget **Object fields**, a save workflow, readers and editors per field), watchers (node **Watch conversation**,
provider **Conversation watchers**), team snippets with record values, the node **Link conversation to record**, a
custom event (**Emit event**) and event triggers, App Builder pages
with the conversation widget (composer bound to a workflow), cards
repeated per row, lists, timeline, record strip and rows, badges, progress rings and bars, Gantt, calendar heat map, sunburst, box plot, time-series table,
grid with actions and object links, graph with icons, status rings, flags and a focus node, form builder bound to
workflows, approvals panel, rating; workflows with SQL nodes on a separate writer data source, script and branch
nodes, an approval node with `allowSelfApproval: false` and `requiredRoles`, start nodes
with `allowedRoles`; app roles on an application and its menu; the ontology with detection, decisions, taxonomies,
object pages and an object action; scoped staging export and import of a workspace with its ontology; a read-only
and a column-restricted database role.

## Where the data comes from

| Data | Source | Licence | In this repository |
|---|---|---|---|
| Sites, teams, agents, staff, categories, service level targets, the CMDB, the ticket archive, problems, changes, the seed mails and the mail triage rules | Generated by [`deskworld/`](deskworld) with seed 42 | Part of this repository (Apache-2.0) | Code only; the rows and mails are generated locally, never committed |
| Local test mail server | [GreenMail](https://greenmail-mail-test.github.io/greenmail/) container, run by `make mail-up` | Apache-2.0 | Not redistributed; pulled by Docker |

There is no external dataset and nothing to download. Names come from syllables, the company is invented, host
names, addresses (private 10.x ranges) and software versions are made up; Thai cities are only the places of
fictional stores. Details: [DATA-LICENSES.md](DATA-LICENSES.md).

The generator writes a fixed history that ends on 1 December 2026, 10:00 Bangkok time, so its files and checksum
never change. A service desk lives from "now", though: when the history is loaded, every time is moved by the same
whole number of hours so that the last ticket is as old as it was then, and changes are planned for the coming days.
The tickets that were open at that moment arrive by mail when you send the seed mails, and count down to their
targets from then on.

## Quick start

You need Docker, Python 3.9+, `make`, and a Capisco with the conversation store and the mail module (Java 25,
Node.js 22; see Status above).

1. **Prepare this repository** (from its root):

   ```sh
   python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
   cd demo-packs/service-desk
   ```

2. **Load the history and start the mail server** (PostgreSQL 16 on `127.0.0.1:55440`, GreenMail with SMTP on
   `127.0.0.1:55443` and IMAP on `127.0.0.1:55444`):

   ```sh
   make quickstart PYTHON=python
   make mail-up PYTHON=python
   ```

   Expect 150 configuration items, 1,980 archived tickets, 40 problems and 135 changes, every integrity check at 0
   ([all counts](#expected-counts-quickstart-seed-42)), and "mail server ready". The mailbox
   `it-help@valunthi.example` gets a random password in `data/mail/password` (or set `DESK_MAIL_PASSWORD`).
3. **Start Capisco with the mail module**, as described in the
   [Capisco README](https://github.com/octryx-ai/capisco#run-it-locally), with the module jar in its plugins folder
   and the local mail server allowed:

   ```sh
   mkdir -p plugins && cp <capisco-modules>/mail/build/libs/capisco-mail-*.jar plugins/
   APP_MESSAGING_MAIL_PLAIN_HOSTS=127.0.0.1 \
   CONNECTOR_POLICY_JSON='{"loopbackHosts":["127.0.0.1:55443","127.0.0.1:55444"]}' \
   java -Dloader.path=plugins/ -jar capisco-<version>.jar
   ```

4. **Install into Capisco:**

   ```sh
   export CAPISCO_URL=http://localhost:8081
   export CAPISCO_ADMIN_PASSWORD='<admin password>'
   export CAPISCO_ADMIN_INITIAL_PASSWORD='<from the log>'    # only on a fresh Capisco
   export DEMO_USER_PASSWORD='<12+ characters>'              # optional: three demo people
   make capisco-install PYTHON=python
   ```

   The installer creates two database roles (one reads, one may only add and update what the workflows touch), the
   app roles `IT_AGENT`, `CAB_MEMBER` and `EXTERNAL`, imports the workspace with its ontology, connects the mailbox
   (IMAP account, SMTP profile, the identity *IT Service Desk <it-help@valunthi.example>*, the desk's and the teams'
   signatures, a personal signature for `piyachai.s`, the trigger Mail received), the desk-hours calendar, the service target policies, the snippets and the event
   triggers, and checks
   every page query ([details](capisco/README.md)).
5. **Send the requesters' mails:**

   ```sh
   make mail-seed PYTHON=python
   ```

   51 mails arrive (seed 42), Capisco opens 51 tickets within a few seconds and confirms each by mail; then two
   follow-ups thread into their first mail and one requester's absence notice answers the confirmation without
   opening anything.
6. **Open Capisco**, choose the workspace **Service Desk**. With `DEMO_USER_PASSWORD` sign in as:

   | User | Who | Starts on |
   |---|---|---|
   | `narawan.k` | first-line agent of the Service Desk team | My work |
   | `piyachai.s` | lead of Servers and Databases, member of the CAB, with a personal signature | Changes → Waiting for the CAB |
   | `lawan.c` | store manager in Chiang Mai, not in IT (`lawan.c@valunthi.example`) | IT Help (the only application this user sees) |

   The mail itself is in GreenMail: any IMAP client on `127.0.0.1:55444` with the address as user name and as
   password reads a requester's mailbox (e.g. `lawan.c@valunthi.example`), without TLS.

Remove it with `make capisco-uninstall PYTHON=python` (`DROP_ROLES=1` also drops the database roles), `make mail-down`
and `make down VOLUMES=1`. To use **a real mailbox** instead of GreenMail, set `DESK_IMAP_HOST`, `DESK_SMTP_HOST`,
`DESK_IMAP_USER`, `DESK_MAIL_PASSWORD` and `DESK_MAIL_ADDRESS` before `make capisco-install`
([capisco/README.md, "A real mailbox"](capisco/README.md#a-real-mailbox); OAuth for Microsoft 365 and Google is
connected in Capisco afterwards).

### Try it

1. Write to the desk as a requester, from any mail program pointed at GreenMail (SMTP `127.0.0.1:55443`, no login),
   or with Python:

   ```sh
   python - <<'PY'
   import smtplib
   from email.message import EmailMessage
   m = EmailMessage()
   m["From"], m["To"] = "Lawan Chaimo <lawan.c@valunthi.example>", "it-help@valunthi.example"
   m["Subject"] = "Label printer prints blank labels"
   m.set_content("Hi IT,\n\nthe label printer at till 2 prints blank labels since this morning.\n\nLawan")
   smtplib.SMTP("127.0.0.1", 55443).send_message(m)
   PY
   ```

   Within ten seconds the queue has a new ticket and lawan.c's mailbox the confirmation "Re: Label printer prints
   blank labels [INC-…] [C-…]".
2. As **narawan.k**, Service desk → the new ticket → **Assign** to yourself; under lawan.c's mail **Reply**
   ("Please restart the printer once.", Ctrl+Enter sends): the mail goes out with your team signature. **Add note**
   stays inside IT.
3. Answer that mail from lawan.c's mailbox (or as in step 1 with `In-Reply-To` set to its Message-ID): the answer
   appears in the same conversation. As **lawan.c**, IT Help → My tickets shows the conversation without the note.
4. As **narawan.k** on a mailed ticket: the **Service targets** box shows first response and resolution with their due
   times in desk hours; answer by mail (the first response is met), **Wait for requester** (the clocks stop) and let
   lawan.c answer (they run again). Fill in the **Ticket fields** and insert the snippet *Supplier is on it*: it
   carries the supplier case. **Escalate** with "Raise the priority", **Link to problem** with a new problem
   title, **Resolve**: the resolution goes to lawan.c by mail. An absence notice to that mail changes nothing; a
   personal answer reopens the ticket. As **lawan.c**: rate it.
5. As **narawan.k**, Changes → Request a change: a normal change on *Label printing* → **Send to the CAB**. As
   **piyachai.s**, Changes → Waiting for the CAB → **Approve**; his answers on tickets carry his personal signature.
6. CMDB → service *Point of sale* → click a node; in the list, click a CI id to open CI 360.
7. Leave a P1 ticket unanswered: when its first response is at risk and then missed, Capisco's events start Target at
   risk and Target missed, which note it in the conversation and escalate the ticket.

## Reference

### Contents

| Path | What it does |
|---|---|
| `manifest.yaml`, `datasets/sources.yaml`, `DATA-LICENSES.md`, `NOTICE` | Pack identity, the generated dataset and its boundaries |
| `deskworld/` | The fictional company: `org.py` (sites, teams, people, categories, targets), `cmdb.py` (items, classes, dependencies), `tickets.py` (ticket flow, outages, problems, changes), `talk.py` (the wording of messages), `inbox.py` (seed mails and the mail triage rules), `texts.py`, `names.py`, `world.py` |
| `pipelines/` | `schema.sql` (schema `servicedesk`), `generate.py` (CSV files and `mail/seed-mails.json`, standard library only), `load.py` (moves the history to now), `desk_rules.sql` (numbering, targets, status times), `cockpit.sql` (schema `servicedesk_cockpit`), `mail_server.py` (where the mail server is, its password), `send_mail.py` (sends the seed mails) |
| `capisco/` | Installer, page check, the workspace export and how it was authored ([README](capisco/README.md)) |
| `tests/` | pytest suite and `validation.sql` |

### Commands

```sh
make quickstart PYTHON=python      # up, generate, load, cockpit, validate
make mail-up PYTHON=python         # GreenMail with it-help@valunthi.example (mail-down stops it)
make test PYTHON=python            # tests; database tests run while the demo database is up
make capisco-install PYTHON=python # install into Capisco (capisco/README.md)
make mail-seed PYTHON=python       # the requesters' mails (GreenMail only)
make down                          # stop the database and GreenMail (VOLUMES=1 also deletes the data)
```

Variables: `SEED` (42), `PROFILE` (`quickstart` = about 23 tickets a day, `standard` = ten times as many, or a number
of tickets per day; the CMDB stays at 150 items), `DEMO_DB_PORT` (55440), `DATA` (folder for the CSV files, default
`data`), `KEEP_TIME=1` (load without moving the history), `DESK_MAIL_SMTP_PORT` (55443), `DESK_MAIL_IMAP_PORT`
(55444). Scripts connect via `DESK_DSN` if set, otherwise to the
compose database on `127.0.0.1:$DEMO_DB_PORT`. Note that `make test` reloads the quickstart into the demo database;
re-run `make capisco-install` afterwards (it renews the role grants). A reload starts the change numbers where
the history ends, so CAB requests still open in Capisco may name a number that now belongs to another change;
deciding them changes nothing (a CAB decision only touches the change its own request recorded). Reject them or let
them expire after 72 hours.

### The fictional desk

- **Company**: Valunthi Home Co., Ltd.: head office and server room in Bangkok, a distribution centre in Bang Phli,
  a cloud region in Singapore, stores in Bangkok (Sukhumvit), Chiang Mai, Phuket, Khon Kaen, Hat Yai and Pattaya.
  Times are stored in UTC and shown in Bangkok time.
- **Teams**: Service Desk (first line), Workplace and Devices, Network and Connectivity, Store Systems, Business
  Applications, Servers and Databases; 20 agents, four of them on the CAB.
- **Service level targets** (clock hours from opening): incidents P1 4 h, P2 8 h, P3 1 day, P4 3 days; requests
  P2 2 days, P3 5 days, P4 10 days. First answer targets are shorter. A request is never P1.
- **Mailbox**: `it-help@valunthi.example`; staff write from `<user>@valunthi.example`, Monitoring from
  `monitoring@valunthi.example` (no confirmation for it). The triage reads the subject only; a subject no rule knows
  becomes an *Other request*, P4. A requester gets at most three automatic mails an hour (the mail module's loop
  protection); a held-back confirmation is noted in the conversation.
- **Ticket flow**: about 23 tickets a day, fewer at weekends, most between 08:00 and 20:00; triage assigns most
  within the hour (median 55 minutes), agents answer, wait for the requester, route to other teams, escalate, resolve; some tickets are
  reopened, about a third are rated. Three declared outages (a store link, a failed payment-gateway change, an ongoing
  checkout slowdown) bring bursts of incidents and a problem each. About 87 % are resolved within target.
- **Changes**: standard (pre-approved), normal and emergency; a CAB member other than the requester decides; some
  failed changes caused incidents.

### Expected counts (quickstart, seed 42)

| Table | Rows |
|---|---|
| locations / teams / agents / requesters | 10 / 6 / 20 / 162 |
| configuration_items (services / applications / servers / databases / network devices) | 150 (12 / 23 / 38 / 14 / 63) |
| ci_relations / ci_classes | 257 / 20 |
| tickets, the archive (incidents / requests; all resolved or closed) | 1,980 (1,157 / 823) |
| problems / changes / mail_routes | 40 / 135 / 83 |
| seed mails (open tickets / supplier / follow-ups / absence notice) | 54 (50 / 1 / 2 / 1) |

The CSV files and the seed mails have the combined checksum `088534fb03125334…`, pinned in
`tests/test_generator.py`.

### Views (schema `servicedesk_cockpit`)

| View | Used by |
|---|---|
| `ticket_board`, `open_tickets` | every ticket with names, its live service level (state, time left, share used) and its conversation reference |
| `ticket_timeline` | My work: each ticket's milestones from its own times (opened, first answer, escalated, resolved, closed) |
| `ci_kind`, `ci_catalogue`, `cmdb_edges`, `service_reach` | CMDB, Ticket graph, Changes (services touched) |
| `change_board`, `problem_board` | Changes, Ticket |
| `team_service_levels`, `sla_weekly`, `daily_flow`, `backlog_aging` | Service levels, My work |
| `choice_*` | lists of forms and filters |

The Capisco role `capisco_desk_reader` has `SELECT` on both schemas and nothing else; its sessions are read-only.
`capisco_desk_writer` is used only by the workflows.
