# Industrial Intelligence for Capisco

This folder turns the pack's `industrial` schema into a Capisco workspace with one command. After the install,
Capisco shows a workspace **Industrial Intelligence** with the application **Plant Operations**:

Character: a **control room**. The pages are different kinds of views, not one cockpit repeated: a wall of
instruments, a map-first site view, an equipment sheet, a planning board, an engineering report, a work queue and an
approval queue. Slate and amber are the accent (workspace colour amber, page theme with an amber/slate chart
palette); machine states keep their colours on every page (down red, high orange, elevated amber, normal green).

| Page | Kind | What it shows |
|---|---|---|
| Control room (start page) | Wall, no tabs | Page filter strip (site, line of that site, machine type, period 7/14/28 days) with **live update** (off, 30 s, 1 min, 5 min). Left, the **plant hierarchy** as an icicle (site → line → machine, sized by rule hits): a click on a machine narrows every instrument to it (cross-filter, shown in the strip). Right, the **healthy hours gauge** (last 7 days), **bullets** for availability, performance, quality and OEE against display targets, and the hourly **state timeline** of every machine. Below: measurements, failures and alerts per day, alerts by weekday × hour, availability and OEE per day, week over week with better/worse badges |
| Sites and lines | Map first | **Site map** (country colours), the **plant tree** site → line → machine, and the **line and asset network**: site, line and machine nodes with icons, the site's country flag, a status ring and edge colour from the machine's latest state, and a node card with a **Machine 360** action. A click on a tree node or a map pin narrows the network and the machine table below |
| Machine 360 | Equipment sheet | Page parameter `asset_id`, reachable from every machine link (without one it lists the machines). Tabs: **Equipment sheet** (equipment details as key-value list, sensor profile radar against the fleet, latest risk gauge, milestones commissioned → latest measurement → last maintenance, hourly state, why at risk and what looks fine, comparison with type and fleet, event lanes), **Sensors and risk** (a **horizon** band per sensor around its mean, then temperature delta, speed, torque, power and tool wear with rule limits and failure markers, risk per rule), **Alerts and work orders** (both tables; **Request approval** on a proposed order, Open approvals beside it) |
| Maintenance plan | Planning board | The open work (approved, planned, in progress) on a **gantt**, one row per machine and a lane per site; backlog and decision figures, backlog age × status, orders per day by status, decisions per person, maintenance carried out |
| Reliability analysis | Report with tabs | Filter bar (site, line, machine type, period). **Health**: fleet condition, a **waterfall** from planned time to OEE (availability, performance and quality losses), risk distribution, a **horizon** row per machine with its daily health index against its own mean, fastest degrading machines. **Failures**: failures per day and mode, sensor values of every failure as **parallel coordinates**, failure flow site → line → machine type → mode, failure rate by type and mode, torque against speed, hits to work done, failure modes, tool wear at failure. **Segments**: site, line, machine type and product type tables with colour-coded OEE, availability, MTBF and failures per 1,000 records. The Failures and Segments queries load when the tab opens |
| Alert triage | Work queue | Filters (site, rule, severity, machine, alert id), the alert table with the evidence of the peak score; a selected alert shows every folded hit with its measured values and the full evidence JSON; alerts per day and per rule below |
| Work orders | Approval queue | Rule-proposed orders by decision (proposed, approved, rejected). **Request approval** starts the approval workflow for the selected order; the decision is made under **Open approvals** on the same page |
| Rule quality | Model report | Split filter (holdout, calibration, all). **ROC curve** of the highest failure-rule risk with its AUC, a confusion matrix with a threshold slider, failures caught per type, precision and recall per rule, precision and recall at risk 0.5/0.7/0.9, confusion counts, and one line noting that the AI4I labels are synthetic |

Layout: every page uses the full window width, widget titles are short, and there are no explanation texts under
titles. The only text lines are the data attribution in the control room footer and the synthetic-label note on the
rule quality page. Every button runs a Capisco workflow: **Request approval** (Work orders, Machine 360) starts
**Approve work order**; the decision is a step of that workflow.

The workflow **Approve work order** reads the order's current status, continues only while it is `proposed`, waits
for a person's decision, then sets `status = approved` and `approved_by`, or `status = rejected`. Expired or repeated
requests change nothing. **Open approvals** names each request ("Approve WO-P-… on MC-021") and shows the work
order, machine, kind, priority and alert.

## Install

Needs a running [Capisco 0.0.3](https://github.com/octryx-ai/capisco/releases/tag/v0.0.3) or newer (admin account), the demo database with the quickstart loaded (`make quickstart`), and the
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
   publish. Workspace, application, pages, menu, datasets and workflow arrive with their references resolved by
   name or uuid; the workspace opens the Control room. Pages of pack 0.1 keep their uuid: Plant cockpit,
   Plant overview and Alerts are renamed in place to Control room, Sites and lines and Alert triage.
3. Sets the connection values as Capisco environment variables (`IIOT_DB_HOST`, `IIOT_DB_PORT`, `IIOT_DB_NAME`,
   `IIOT_READER_USER`, `IIOT_WRITER_USER`) and the passwords on the two data sources, and tests both connections.
4. Removes retired pages of the application with their menu entries (Asset detail, replaced by Machine 360), makes
   sure the workflow is published and active, and checks that the workspace arrived with its start page (an older
   Capisco cannot carry it and the installer stops with a message).
5. Runs the static page check of every page and every page query through `POST /api/appbuilder/v2/pages/{id}/run`,
   the same path the browser uses, with realistic parameter values.

## Data sources and the read-only principle

| Data source | Role | May |
|---|---|---|
| Plant data (demo) | `capisco_reader` | `SELECT` on schemas `industrial` and `industrial_cockpit` (KPI, cockpit and Machine 360 views); every page and dataset uses it |
| Work order decisions (demo) | `capisco_wo_writer` | `SELECT` on `industrial.work_orders`, `UPDATE (status, approved_by)` on it; used only by the workflow |

The JDBC URL (`jdbc:postgresql://${IIOT_DB_HOST}:${IIOT_DB_PORT}/${IIOT_DB_NAME}`) and the user travel as `${...}`
references, so the ZIP holds no address and no password. The
export step refuses to write a ZIP that contains a configured secret, a filled password or key field, or anything
marked to travel with its secret (`tests/test_capisco_content.py` repeats these checks).

The approval step allows the requester to decide (`allowSelfApproval`), so a single admin can try the whole flow.
For four-eyes approval set it to `false` in Capisco's workflow editor or in `authoring/workflow_approve.py`.

## Files

| Path | Purpose |
|---|---|
| `install.py`, `install_db.py`, `db_roles.sql` | Installer, database roles and grants |
| `page_check.py`, `capisco_api.py` | Page check through the viewer path; small REST client (standard library) |
| `industrial-intelligence.zip` | Capisco staging export of the workspace and what it uses |
| `content/` | The same files unpacked for review (page layouts are JSON text inside the JSON, as Capisco stores them) |
| `authoring/` | How the content was made: `build_content.py` creates it through the REST API on a development Capisco, `export_content.py` exports it; `content_model.py` (names, datasets), `page_control_room.py`, `pages.py` (Sites and lines), `page_machine360.py`, `page_maintenance.py`, `page_reliability.py`, `pages_lists.py` (layouts), `cockpit_sql*.py`, `machine_sql.py` (page queries), `layout_kit.py`, `widget_kit.py` (widget builders), `workflow_approve.py` hold the definitions |

Maintainers: `make capisco-author` (with `CAPISCO_URL`, `CAPISCO_ADMIN_PASSWORD`, `IIOT_READER_PASSWORD`,
`IIOT_WRITER_PASSWORD` of a development Capisco whose roles use these passwords) rebuilds the content and rewrites
the ZIP and `content/`. The export is scoped to the workspace: Capisco brings its application, pages and menu, the
workflow the **Request approval** button runs, and the datasets, data sources and variables they use, nothing else.
`export_content.py` refuses a ZIP with anything foreign or secret in it.

## Known limits (Capisco 0.0.3)

- The sankey, the parallel coordinates and the gantt colour by first appearance or by value and have no colour
  map, so their failure-mode and status colours do not match the charts that fix them.
- Graph nodes draw only the built-in icons of the icon library (location, network, electronics, computer, target
  here); icon picker names such as `Factory` or `Cog` stay empty discs, and the library has no industrial icons.
- The page theme colours tiles and charts only: the application header and navigation follow the instance design,
  so the control room cannot bring its own dark shell; the site map's outline basemap does not take the page's map
  colours either.
- The static page check does not know cross-filter values (`${filter.cf.x}`); the Control room and Sites and lines
  declare them in a hidden filter bar.
- The gauge always prints its legend line (status, utilisation, limit), and the event timeline its tone counts.
- A decision made under **Open approvals** does not reload the work order table beside it; its refresh button
  shows the new status.
