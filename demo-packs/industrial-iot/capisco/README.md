# Industrial Intelligence for Capisco

This folder turns the pack's `industrial` schema into a Capisco workspace with one command. After the install,
Capisco shows a workspace **Industrial Intelligence** with the application **Plant Operations**:

| Page | What it shows |
|---|---|
| Plant cockpit (start page) | Filter bar (site, line of that site, machine type, period 7/14/28 days) and a period summary strip. Six tabs: **Cockpit** (KPI tiles availability, OEE, open alerts, orders to decide, failures 28 d, MTBF with the change against the previous 7 days; measurements, failures and alerts per day on two axes; week-over-week table with better/worse badges; sankey site → line → machine type → failure mode; alerts by weekday × hour; risk exposure treemap), **Health** (machines per band now, fleet health gauge, risk histogram, machine × day health loss heatmap, hourly state timeline per machine, fastest degrading machines), **Failures** (tiles per failure mode, funnel rule hits → alerts → proposed → approved → done, failure mode table, failure mode × machine type heatmap, torque against speed scatter, tool wear at failure), **Rule quality** (precision and recall per rule at risk 0.5/0.7/0.9, a confusion matrix with a threshold slider, confusion counts of every split, one line noting that the AI4I labels are synthetic), **Maintenance** (backlog figures, backlog age × status heatmap, work orders per day by status, decisions per person, maintenance events), **Segments** (site, line, machine type and product type tables with colour-coded OEE, availability, MTBF and failures per 1,000 records). Queries of the five other tabs load when the tab opens. |
| Machine 360 | Page parameter `asset_id`, reachable from every machine link (without a parameter it lists the machines). Profile strip, OEE, availability, MTBF, MTTR, breakdowns and alerts against the machine type average. Tabs: **Overview** (why at risk: rules ranked by hits with the measured values of the peak score; what looks fine; radar of sensor means against the fleet; comparison with type and fleet; event lanes for failures, downtime, alerts, anomalies, work orders, decisions and maintenance; hourly state), **Sensors and risk** (temperature delta, speed, torque, power and tool wear with the rule limits and failure markers, risk per rule), **Alerts and work orders** (both tables; **Request approval** on a proposed order, Open approvals beside it) |
| Plant overview | Counters (machines, high risk now, open alerts, work orders to decide), the site → line → machine hierarchy sized by open alerts, machines per health band and line, and a machine table that links to Machine 360 |
| Alerts | Filters (site, rule, severity, machine, alert id), alerts per day and per rule, the alert table with the evidence of the peak score; a selected alert shows every folded hit with its measured values and the full evidence JSON |
| Work orders | Rule-proposed orders by decision (proposed, approved, rejected). **Request approval** starts the approval workflow for the selected order; the decision is made under **Open approvals** on the same page |
| Rule quality | Precision and recall per rule for the holdout, calibration or all records, failures caught per failure type, and one line noting that the AI4I labels are synthetic (so the figures say little about real machines) |

Layout: every page uses the full window width, widget titles are short, and there are no explanation texts under
titles. The only text lines are the data attribution in the cockpit footer and the synthetic-label note next to the
rule quality figures.

The workflow **Approve work order** reads the order's current status, continues only while it is `proposed`, waits
for a person's decision, then sets `status = approved` and `approved_by`, or `status = rejected`. Expired or repeated
requests change nothing.

## Install

Needs a running Capisco (admin account), the demo database with the quickstart loaded (`make quickstart`), and the
pack's Python environment (`psycopg`). From `demo-packs/industrial-iot`:

```sh
export CAPISCO_URL=http://localhost:8081
export CAPISCO_ADMIN_PASSWORD='<admin password>'
# Only for a Capisco whose admin still has the initial password: the installer changes it to the one above.
export CAPISCO_ADMIN_INITIAL_PASSWORD='<initial password from the Capisco log>'
make capisco-install PYTHON=python
```

The installer prints each step and ends with a page check. Re-running it is safe: unchanged objects stay as they
are, a newer ZIP updates them, credentials that work are kept. If someone changed the imported objects in
Capisco, it stops and names them; `FORCE=1` overwrites them.

| Variable | Meaning |
|---|---|
| `CAPISCO_URL`, `CAPISCO_ADMIN_USER` (`admin`), `CAPISCO_ADMIN_PASSWORD` | Capisco and the administrator used for the REST calls |
| `CAPISCO_ADMIN_INITIAL_PASSWORD` | Optional: first sign-in of a fresh Capisco |
| `IIOT_DSN` or `DEMO_DB_PORT` | Owner connection to the demo database (default `postgresql://demo:demo@127.0.0.1:55440/demo`) |
| `CAPISCO_DB_HOST`, `CAPISCO_DB_PORT` | Make variables: the demo database as Capisco reaches it, if not the same address (e.g. `host.docker.internal` when Capisco runs in a container) |
| `IIOT_READER_PASSWORD`, `IIOT_WRITER_PASSWORD` | Optional role passwords; without them new roles get random ones. They are never printed and end up only in the database role and, encrypted, in Capisco |

`make capisco-check` repeats the page check. `make capisco-uninstall` removes the workspace, application, pages,
menu, workflow, datasets, data sources and variables; `DROP_ROLES=1` also drops the two database roles.

## What the installer does

1. Creates or updates the roles `capisco_reader` and `capisco_wo_writer` and applies `db_roles.sql`, then checks
   the grants in the catalogue: the reader may only read (its sessions are read-only by default), the writer may
   read `work_orders` and change only its `status` and `approved_by` columns, nothing else.
2. Uploads `industrial-intelligence.zip` to Capisco's staging import: first the preview, then the import with
   publish. Pages, datasets, menu, application and workflow arrive with their references resolved by name or uuid.
3. Sets the connection values as Capisco environment variables (`IIOT_DB_HOST`, `IIOT_DB_PORT`, `IIOT_DB_NAME`,
   `IIOT_READER_USER`, `IIOT_WRITER_USER`) and the passwords on the two data sources, and tests both connections.
4. Removes retired pages of the application with their menu entries (Asset detail, replaced by Machine 360), makes
   sure the workflow is published and active, and creates or updates the workspace (staging does not carry
   workspaces). The workspace opens the application's start page, the Plant cockpit.
5. Runs the static page check of every page and every page query through `POST /api/appbuilder/v2/pages/{id}/run`,
   the same path the browser uses, with realistic parameter values.

## Data sources and the read-only principle

| Data source | Role | May |
|---|---|---|
| Plant data (demo) | `capisco_reader` | `SELECT` on schemas `industrial` and `industrial_cockpit` (KPI, cockpit and Machine 360 views); every page and dataset uses it |
| Work order decisions (demo) | `capisco_wo_writer` | `SELECT` on `industrial.work_orders`, `UPDATE (status, approved_by)` on it; used only by the workflow |

Host, port, database and user travel as `${...}` references, so the ZIP holds no address and no password. The
export step refuses to write a ZIP that contains a configured secret, a filled password or key field, or anything
marked to travel with its secret (`tests/test_capisco_content.py` repeats these checks).

The approval step allows the requester to decide (`allowSelfApproval`), so a single admin can try the whole flow.
For four-eyes approval set it to `false` in Capisco's workflow editor or in `authoring/workflow_approve.py`.

## Files

| Path | Purpose |
|---|---|
| `install.py`, `install_db.py`, `db_roles.sql` | Installer, database roles and grants |
| `page_check.py`, `capisco_api.py` | Page check through the viewer path; small REST client (standard library) |
| `industrial-intelligence.zip` | Capisco staging export, narrowed to this pack's objects |
| `content/` | The same files unpacked for review (page layouts are JSON text inside the JSON, as Capisco stores them) |
| `authoring/` | How the content was made: `build_content.py` creates it through the REST API on a development Capisco, `export_content.py` exports and narrows it; `content_model.py` (names, datasets), `page_cockpit.py`, `page_cockpit_tabs.py`, `page_machine360.py`, `pages.py`, `pages_lists.py` (layouts), `cockpit_sql*.py`, `machine_sql.py` (page queries), `layout_kit.py`, `widget_kit.py` (widget builders), `workflow_approve.py` hold the definitions |

Maintainers: `make capisco-author` (with `CAPISCO_URL`, `CAPISCO_ADMIN_PASSWORD`, `IIOT_READER_PASSWORD`,
`IIOT_WRITER_PASSWORD` of a development Capisco whose roles use these passwords) rebuilds the content and rewrites
the ZIP and `content/`. Capisco exports a whole installation; `export_content.py` keeps only this pack's objects,
because built-in roles, menus and translations would otherwise overwrite those of the target installation.

## Known limits (Capisco 0.0.1)

- Workflow conditions must read variables as `input.<name>`: a bare name is not resolved, the JavaScript check
  fails and a simple fallback evaluates `a && b === 'x'` wrongly.
- An approval's title and description are fixed texts, so **Open approvals** cannot name the work order; the
  request is made from the selected row, and the order id is in the approval's input data.
- A data source with query-log entries cannot be deleted (HTTP 500); uninstall keeps the two data sources until
  Capisco's housekeeping has removed their log entries (14 days) and says so.
- Capisco keeps the write connection of a data source until it restarts; if the writer's password changes on a
  data source that already existed, restart Capisco before approving (the installer prints a note).
- Workspaces are not part of staging exports; the installer creates the workspace through the API.
- The filter bar widget takes fixed option lists, so the site, rule and kind options were read from the demo
  data when the content was authored (the page-level filter strip could load them from a query instead).
- A workflow started from a table button does not reload the table; press the table's refresh after a decision.
