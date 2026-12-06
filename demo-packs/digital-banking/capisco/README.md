# Digital Banking for Capisco

This folder connects Capisco to the pack's two external services and installs the workspace **Digital Banking**
with the application **Banking Operations**. The point of the pack is how Capisco works with services it does not
own: service connections, REST connectors imported from OpenAPI documents, connector operations as page data and workflow nodes, a four-eyes approval, and the egress policy that decides which hosts Capisco may call.

| Page | What it shows | Where the data comes from |
|---|---|---|
| Service map (start page) | Integration graph from Capisco to REST connectors, external services and banking operations. Status rings follow live health and edge colours show the 15-minute error-rate band. Node details link to the relevant desk or health page. | Ledger and Risk check health providers and registered topology query |
| Payment desk | Pick a customer, run a payee name check, enter payment details or pick a saved payee, and see the latest booking and approvals. | Live Ledger and Risk check APIs, account choices from PostgreSQL |
| Customer 360 | Pick a customer or open with `customer_id`. The profile has an account list, record timeline, relationship graph and per-card freeze or unfreeze. Detail tabs cover transactions, cards, payees and standing orders, and payments. | Ledger API for live data and PostgreSQL for relationships, milestones and history |
| Standing orders | Calendar of next executions and a linked order register. Paused orders have no next execution. | Seeded Ledger schedule projected in UTC from PostgreSQL |
| Service health | Live p95 gauges, historical bullet chart against the 250 ms target, hourly latency horizon, and live operation statistics. Administrators can exercise six fault scenarios. | Live connector health and statistics, historical gateway calls from PostgreSQL |
| Service calls | Live service journals and a historical gateway call log with non-success outcomes. | Live connector journals and PostgreSQL history |
| Payments and cards | Compact payment risk, decisions and retries, and card events grouped by reason and channel. | Live Ledger payments and PostgreSQL history |

## External services in Capisco

**Service connections** (Administration → Integrations): `Ledger API` and `Risk check API`. Each holds the base URL
and the API key (auth mode HEADER, header `X-API-Key`, stored encrypted, never sent back to the browser) and a
5-second timeout. The installer sets them from `LEDGER_API_URL` / `LEDGER_API_KEY` and `RISK_API_URL` /
`RISK_API_KEY`; without the variables it uses `http://127.0.0.1:55441` / `:55442` and the keys that `make mocks`
wrote to `data/mocks/keys.env`. Nothing of this is in the ZIP.

**REST connectors from OpenAPI.** The installer asks Capisco's OpenAPI import
(`POST /api/connectors/openapi/preview`) to load each service's `/openapi.yaml` through its service connection.
Capisco proposes one operation per path and method: READ for GET with the row list and typed columns taken from the
answer schema, WRITE for POST with a body template and up to five result fields, parameters with the spec's
patterns, enums and lengths (`customerId` must match `^C-[0-9]{4,6}$`, so a page cannot send anything else). The
pack keeps the proposals as they are, turns column names into labels and saves four registrations:

| Connector | Operations | Read / write rights |
|---|---|---|
| `ledger` | 12 READ (customers, accounts, balance, transactions, cards, payees, standing orders, payments, rates), 3 WRITE (`initiate-payment`, `freeze-card`, `unfreeze-card`) | USER / USER |
| `ledger-ops` | health, statistics, journal, fault (READ); `set-fault` (WRITE) | USER / ADMIN |
| `risk` | assessments, payee check (READ); `create-assessment` (WRITE) | USER / USER |
| `risk-ops` | as `ledger-ops` | USER / ADMIN |

The operations then appear as `connector.<registration>.<operation>`:

- **Page data**: page queries of kind `provider` (Customer 360 reads accounts, transactions, cards and payees live; the
  map and health pages read each service's health every 15 seconds).
- **Workflow nodes**: `connectorNode` in **Initiate payment**, **Card actions**, **Check payee** and **Set service fault**.
  The latter invokes the administrator-only operations connectors, including when someone calls the workflow directly.

Capisco writes every connector write (and failed write) into its audit trail with the operation and parameter
names, never values (Administration → Audit log). The **Service calls** page shows the other side: what each service
received.

## Workflows

**Initiate payment** (Payment desk): prepare the amount and a fresh idempotency key → `connector.risk.create-assessment`
→ by recommendation:

- *block* (IBAN check digits wrong): not sent.
- *release*: `connector.ledger.initiate-payment` with 2 retries (exponential back-off) and the same idempotency key, so
  a retry after a lost answer learns the first result instead of paying twice.
- *review* (risk band high, or the payee name does not match the account): an approval **Release <amount> <currency>
  to <payee>** that the requester cannot decide (`allowSelfApproval: false`). Approved → `POST /v1/payments` through
  the service connection `Ledger API` (HTTP node, header `Idempotency-Key`, 2 retries) and an audit record
  `PAYMENT_RELEASED`. Rejected → audit record `PAYMENT_STOPPED`. Unanswered after 24 hours → expired.
- If the risk check fails, the payment is not sent (fail closed).

**Card actions** (Customer 360, Cards): freeze with a reason, or unfreeze, through `connector.ledger.freeze-card` /
`unfreeze-card`; a failure ends in a "not changed" answer.

**Four eyes.** Someone other than the requester decides. Set `DEMO_APPROVER_PASSWORD` (12 characters or more) and
the installer creates the user `payments.approver` with roles USER and ALL_TENANTS; sign in as that user and open
Payment desk → Waiting for a second person. (Capisco lists an approval only for users whose tenants cover the run;
ALL_TENANTS covers runs an administrator started.)

## Egress policy

Capisco checks every outbound address before connecting (Capisco README, "Outbound HTTP"): by default only public
https hosts; private networks (RFC 1918, carrier-grade NAT, IPv6 ULA) only when allowed; loopback, link-local and
metadata addresses never, except loopback with a test flag. The policy is operator configuration
(`CONNECTOR_POLICY_JSON`, read when Capisco starts), so the pack cannot ship it. The installer prints the policy and
stops with a hint when a service's host is not allowed.

| Where the mocks run | Start the mocks | Start Capisco with |
|---|---|---|
| A private address: another machine, a VM, a container network or a private interface of this machine (recommended) | `MOCK_HOST=10.0.0.5 make mocks` | `CONNECTOR_POLICY_JSON='{"allowedHosts":["10.0.0.5"]}'`, which allows exactly that host for every connector of this Capisco; plain http is accepted inside private networks |
| This machine, `127.0.0.1` (a single-laptop demo only) | `make mocks` | `--app.connectors.test-loopback-enabled=true` (environment `APP_CONNECTORS_TESTLOOPBACKENABLED=true`). This opens loopback to all connectors and workflow HTTP nodes: never on a shared Capisco |

Then pass the same addresses to the installer: `LEDGER_API_URL=http://10.0.0.5:55441 RISK_API_URL=http://10.0.0.5:55442`.
Real services would be public https hosts: list them in `allowedHosts` and leave private networks closed.

## Install

Needs a running [Capisco 0.0.3](https://github.com/octryx-ai/capisco/releases/tag/v0.0.3) or newer (admin account)
started with an egress policy that allows the services (above), the demo database with the quickstart loaded
(`make quickstart`), the mock services (`make mocks`), and the pack's Python environment (`psycopg`). From
`demo-packs/digital-banking`:

```sh
export CAPISCO_URL=http://localhost:8081
export CAPISCO_ADMIN_PASSWORD='<admin password>'
export CAPISCO_ADMIN_INITIAL_PASSWORD='<initial password from the Capisco log>'   # only on a fresh Capisco
export DEMO_APPROVER_PASSWORD='<a password for payments.approver>'                  # optional, for four eyes
make capisco-install PYTHON=python
```

| Variable | Meaning |
|---|---|
| `CAPISCO_URL`, `CAPISCO_ADMIN_USER` (`admin`), `CAPISCO_ADMIN_PASSWORD` | Capisco and the administrator used for the REST calls |
| `CAPISCO_ADMIN_INITIAL_PASSWORD` | Optional: first sign-in of a fresh Capisco |
| `LEDGER_API_URL`, `RISK_API_URL` | The services as Capisco reaches them (default `http://127.0.0.1:55441` and `:55442`) |
| `LEDGER_API_KEY`, `RISK_API_KEY` | The services' keys (default: `data/mocks/keys.env`) |
| `BANK_DSN` or `DEMO_DB_PORT` | Owner connection to the demo database (default `postgresql://demo:demo@127.0.0.1:55440/demo`) |
| `CAPISCO_DB_HOST`, `CAPISCO_DB_PORT` | Make variables: the demo database as Capisco reaches it, if not the same address |
| `BANK_READER_PASSWORD` | Optional password of the database role; without it a new role gets a random one |
| `DEMO_APPROVER_PASSWORD` | Optional: creates `payments.approver` for the four-eyes release |

Secrets are never printed. Re-running is safe: connectors are saved again with the same operations, unchanged
objects stay as they are, a working database password is kept. `make capisco-check` repeats the checks;
`make capisco-uninstall` removes everything the installer added (`DROP_ROLES=1` also the database role).

## What the installer does

1. Creates or updates the role `capisco_bank_reader` (`db_roles.sql`) and proves from the catalogue that it can only
   read the schemas `banking` and `banking_cockpit` (its sessions are read-only by default). Live changes never go
   through the database: payments and card freezes go through the services.
2. Prints the egress policy and checks that the services' hosts are on the allow list.
3. Creates or updates the two service connections with address and key.
4. Imports the four connectors from the services' OpenAPI documents (above) and stops if an operation the pages or
   workflows use is missing.
5. Imports `digital-banking.zip` through Capisco's staging import (preview, then import with publish): workspace,
   application, pages, menu, datasets, the data source and the four workflows.
6. Sets the database variables (`BANK_DB_HOST`, `BANK_DB_PORT`, `BANK_DB_NAME`, `BANK_READER_USER`) and the data
   source password, and tests the connection; publishes and activates the four workflows; checks that the workspace opens
   Service map; optionally creates the second person.
7. Runs every READ operation of the connectors once (`POST /api/connectors/test`) and every query of every page as a
   viewer runs it: SQL through `POST /api/appbuilder/v2/pages/{id}/run`, connector queries through
   `POST /api/page-providers/{id}/query`.

## Files

| Path | Purpose |
|---|---|
| `install.py`, `install_db.py`, `db_roles.sql` | Installer, database role and grants |
| `connectors.py` | Service connections, OpenAPI import of the connectors, connector check |
| `page_check.py`, `capisco_api.py` | Page check through the viewer paths; small REST client (standard library) |
| `digital-banking.zip`, `content/` | Capisco staging export of the workspace and what it uses, and the same files unpacked |
| `authoring/` | How the content was made: `build_content.py` builds it on a development Capisco, `export_content.py` exports it; `content_model.py` (names, connectors, datasets), `page_operations.py`, `page_cockpit.py`, `page_customer.py`, `page_calls.py`, `pages.py` (layouts), `workflows.py`, `layout_kit.py`, `widget_kit.py` |

Maintainers: `make capisco-author` (with `CAPISCO_URL`, `CAPISCO_ADMIN_PASSWORD`, `BANK_READER_PASSWORD` and the
mocks running) rebuilds the content and rewrites the ZIP and `content/`. The export is scoped to the workspace;
`export_content.py` refuses a ZIP with anything foreign, a service key or a password in it.

## Known limits (Capisco 0.0.3)

- **Connector node after an approval.** An approved run continues on a background thread without the signed-in
  user, and a connector node needs one (it fails with `connector.denied: Not signed in`). The release after the
  approval therefore uses the workflow HTTP node with the service connection `Ledger API`: same address, key, egress
  policy and idempotency key, but no connector rights check and no automatic `CONNECTOR_WRITE` audit entry (the
  workflow writes `PAYMENT_RELEASED` itself).
- **Connectors do not travel in a scoped export.** `GET /api/staging/export?workspace=...` follows datasets, data
  sources and workflows, not connector registrations or service connections, and a service connection exports its
  address only as a `${...}` reference, which connectors do not resolve (the HTTP node does). The installer registers
  them in each installation instead.
- **No per-call headers on REST connector operations.** The Ledger API takes the idempotency key also as body field
  `idempotencyKey`, because a connector operation cannot set `Idempotency-Key` per call (the OpenAPI import notes
  the header as not mapped).
- **Body templates send text.** Every body value a connector fills in is a JSON string (`"amount": "120.50"`); the
  mocks accept numbers as text.
- **Approvals and tenants.** A plain user sees an approval only when the user's tenants cover the run; for runs an
  administrator started that takes ALL_TENANTS (or ADMIN).
- **Reads are not audited.** Capisco's audit trail records connector writes and tests, not reads; the call history
  of reads is in the services' journals (Service calls page).
- **Connector queries with an empty required parameter are still sent** and answer 400; the payee check waits for
  three typed characters (`inputMinChars`).
- **Grid action results.** After a grid button runs a workflow, the result dialog shows the action's success text
  and "0 record(s) changed": connector writes are not counted, and the workflow's response node is not shown. The
  grids reload, so Latest payments and the card list show the outcome.
- **A failing connector query in a grid** leaves the grid empty without the error text (record strips and charts
  show it), for example during an injected Ledger fault.
