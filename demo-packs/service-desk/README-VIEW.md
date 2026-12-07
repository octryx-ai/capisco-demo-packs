# Service Desk: every page

Every page of the [Service Desk pack](README.md) in the order an IT agent, a CAB member, a store manager and the
administrator meet them, taken on a fresh Capisco (conversation store and mail module) after `make quickstart`,
`make mail-up`, `make capisco-install`, `make mail-seed` and one run through the workflows. Times are Bangkok time.

**1. My work** (start page, as the agent `narawan.k`): the agent's open tickets as cards, most urgent first, each with
priority, SLA chip and the share of the resolution time used; the last 30 days as rings; unassigned tickets of the
team, which came in by mail; the latest milestones of the agent's tickets; **Take next ticket**.

![My work](docs/screenshots/01-my-work.webp)

**2. Service desk**: the queue of every open ticket with filters and count chips; select a row to **Assign** or
**Escalate**; the ticket number opens the ticket; open work by team and category.

![Service desk queue](docs/screenshots/02-service-desk.webp)

**3. Ticket** (a store's mail about a receipt printer): a short header (number, subject, kind, *By mail*); in the
middle the ticket's conversation from Capisco's conversation store: her mail, the events "About ticket" (the
conversation was linked to the ticket object) and the triage, the automatic confirmation that names the resolution
due time in desk hours, the assignment, the agent's question by mail, "Waiting for the requester" (the clocks stop),
her answer that threaded back, "the service target clocks run again" and an internal note. On the right status,
priority and the SLA chip, the properties, **Assign**, **Resolve**, **Escalate**, **Link to problem**, **Wait for
requester**; **Service targets** (first response met, resolution running with 8 h of desk time left, policy
*Incident P2* in *Valunthi IT desk hours*); the **ticket fields** (business impact, supplier case, follow-up date,
workaround; the cost is hidden from agents); the watchers with **Stop watching**; the related CIs.

![Ticket](docs/screenshots/03-ticket.webp)

**3b. Answering from the conversation**: **Reply** opens the composer under the requester's mail, with her address,
the subject and *Public* or *Internal*; **Send** (or Ctrl+Enter) runs the workflow Reply to ticket, which mails the
answer from the desk's mailbox, threaded to the mail answered (or stores an internal note, never mailed).

![Reply composer](docs/screenshots/03b-ticket-reply-composer.webp)

**4. Changes**: the change calendar by team and risk, **Request a change**, the CAB approvals (none for the requester's
own), changes per day and the change register with **Start**, **Completed**, **Failed, backed out**, **Cancel**.

![Changes](docs/screenshots/04-changes.webp)

**5. Changes as the CAB member `piyachai.s`**: the same page with the request waiting for the CAB (replace the
stockroom access point), with **Approve** and **Reject** (four eyes: only `CAB_MEMBER`, never the requester).

![CAB approval](docs/screenshots/05-cab-approval.webp)

**6. CMDB**: what the service *Point of sale* runs on, with an icon per kind, a status ring and a country flag per
node, edge colours per relation; items that need attention; items by kind, class and status; the CI list.

![CMDB](docs/screenshots/06-cmdb.webp)

**7. CI 360**: the ontology's object page of a configuration item (here the service *Point of sale*): its place in
the CI class taxonomy, properties, what it depends on and what needs it, tickets, changes, problems, site and owner
team.

![CI 360](docs/screenshots/07-ci-360.webp)

**8. Ticket as an object**: the same ticket on the ontology's object page, with its properties (the conversation
reference among them), its relations and the object action **Escalate**, which runs the workflow Escalate ticket.

![Ticket object page](docs/screenshots/08-ticket-object.webp)

**9. Service levels**: desk-wide rings, every team against its 90 % goal, week by week, hours to resolve per
priority, opened and resolved per day with the open backlog, the age of the open tickets.

![Service levels](docs/screenshots/09-service-levels.webp)

**10. IT Help portal** (as the store manager `lawan.c`, who sees only this application): **Ask IT by mail** with the
desk's address, and the tickets her mails opened, with what IT promised.

![Self-service portal](docs/screenshots/10-portal.webp)

**11. A ticket in the portal** (as `lawan.c`): the same conversation from her side, read only: her mails sent, IT's
mails received, no internal notes and no internal events (Capisco shows her role `EXTERNAL` only the public messages
of conversations she takes part in) and the file she attached; she answers IT's mail and the answer shows up here; **Not fixed: reopen** and
the rating appear once the ticket is resolved.

![Portal ticket](docs/screenshots/11-portal-ticket.webp)

**12. The agents' pages are closed to staff**: opening the Service desk queue as `lawan.c` ends in Capisco's
permission notice; the menu shows only IT Help.

![Agent page refused](docs/screenshots/12-staff-cannot-open-desk.webp)

**13. The desk's mailbox** (as the administrator, Administration → Messaging → Inbound accounts): *IT help mailbox*,
adapter Mailbox (IMAP), running, with the mails it received; **Test** connects and lists the folders.

![Mailbox](docs/screenshots/13-mailbox.webp)

**14. Signatures** (Messaging → Mail → Signatures): the desk's default (personal signatures allowed) and one rule per
team for the members of its group; next to it the SMTP profile, the identity *IT Service Desk
<it-help@valunthi.example>*, review and diagnostics of the mail module.

![Mail signatures](docs/screenshots/14-mail-signatures.webp)
