# Retail Intelligence for Capisco

This folder turns the pack's `retail` and `retail_cockpit` schemas into a Capisco workspace with one command. After
the install, Capisco shows a workspace **Retail Intelligence** with the application **Commerce**:

| Page | What it shows |
|---|---|
| Explore (start page) | **Sales** opens with a category × quarter pivot and a daily revenue calendar. **Baskets** draws the strongest product pairs by lift across the full width; **Pairs shown** sets how many (8 to 30, default 12), and a node's card links to Product 360. A revenue treemap and the category affinity chord sit below. **Journeys** shows a Sankey from the dominant category of each customer's first order through the second order and follow-up outcome. **Cohorts** shows the retention triangle, curves and cohort size. **Returns analysis** shows weekly returns, reasons, rates by category and the refund funnel. **Markets** pairs a choropleth with an export flow map. Each analysis tab keeps four visuals at most; **Details** holds the worklists: open alerts, low stock, return-rate spikes, churn risk and campaigns. |
| Product catalogue | Search by name or stock code, filter by category and sort by revenue or name. The catalogue pages through the first 96 matches. The product name on each card opens Product 360. |
| Customer 360 | Profile card and account details, monthly revenue, purchase timeline, a comparison with the customer's segment, basket composition, and orders and refunds. Open a customer using the `customer_id` parameter or the picker. |
| Product 360 | Detail card for `stock_code` with weekly sales, buyers by segment, the twelve strongest companions (each node card links to its own Product 360), countries and alerts. The other tabs show stock by hub, replenishment and returns. |
| Returns queue | Refund requests and workload on the left, open approvals and the selected refund on the right. Choose **Request approval** to start the workflow. |

Explore filters apply where the analysis has matching country, category or time dimensions. The retention
triangle shows full-history cohorts and leaves future cells blank. For journeys, a third order means observed repeat,
and the churn proxy indicates at least 90 days without reaching the next purchase. Customers observed for fewer than
90 days without that next purchase stay in the short-follow-up outcome.

The workflow **Approve refund** reads the request's current status, continues only while it is `requested`, waits
for a person's decision, then sets `status = approved` and `approver`, or `status = rejected`. Expired or repeated
requests change nothing. **Open approvals** names each request ("Refund RF-573268 of 907 GBP") and shows the
refund, customer, amount, reason, segment and flag.

## Install

Needs a running [Capisco 0.0.3](https://github.com/octryx-ai/capisco/releases/tag/v0.0.3) or newer (admin account),
the demo database with the quickstart loaded (`make quickstart`), and the pack's Python environment (`psycopg`).
From `demo-packs/retail-intelligence`:

```sh
export CAPISCO_URL=http://localhost:8081
export CAPISCO_ADMIN_PASSWORD='<admin password>'
# Only for a Capisco whose admin still has the initial password: the installer changes it to the one above.
export CAPISCO_ADMIN_INITIAL_PASSWORD='<initial password from the Capisco log>'
make capisco-install PYTHON=python
```

The installer prints each step and ends with a page check. Re-running it is safe: unchanged objects stay as they
are, a newer ZIP updates them, credentials that work are kept. If someone changed the imported objects in Capisco,
it stops and names them; `FORCE=1` overwrites them. The Industrial Intelligence pack can be installed into the
same Capisco and the same demo database: both use their own schemas, roles, variables and names.

| Variable | Meaning |
|---|---|
| `CAPISCO_URL`, `CAPISCO_ADMIN_USER` (`admin`), `CAPISCO_ADMIN_PASSWORD` | Capisco and the administrator used for the REST calls |
| `CAPISCO_ADMIN_INITIAL_PASSWORD` | Optional: first sign-in of a fresh Capisco |
| `RETAIL_DSN` or `DEMO_DB_PORT` | Owner connection to the demo database (default `postgresql://demo:demo@127.0.0.1:55440/demo`) |
| `CAPISCO_DB_HOST`, `CAPISCO_DB_PORT` | Make variables: the demo database as Capisco reaches it, if not the same address (e.g. `host.docker.internal` when Capisco runs in a container) |
| `RETAIL_READER_PASSWORD`, `RETAIL_WRITER_PASSWORD` | Optional role passwords; without them new roles get random ones. They are never printed and end up only in the database role and, encrypted, in Capisco |

`make capisco-check` repeats the page check. `make capisco-uninstall` removes the workspace, application, pages,
menu, workflow, datasets, data sources and variables; `DROP_ROLES=1` also drops the two database roles.

## What the installer does

1. Creates or updates the roles `capisco_retail_reader` and `capisco_refund_writer` and applies `db_roles.sql`, then
   checks the grants in the catalogue: the reader may only read (its sessions are read-only by default), the writer
   may read `refund_requests` and change only its `status` and `approver` columns, nothing else.
2. Uploads `retail-intelligence.zip` to Capisco's staging import: first the preview, then the import with publish.
   Workspace, application, pages, menu, datasets and workflow arrive with their references resolved by name or
   uuid; the workspace opens Explore.
3. Sets the connection values as Capisco environment variables (`RETAIL_DB_HOST`, `RETAIL_DB_PORT`,
   `RETAIL_DB_NAME`, `RETAIL_READER_USER`, `RETAIL_WRITER_USER`) and the passwords on the two data sources, and
   tests both connections.
4. Makes sure the workflow is published and active, and checks that the workspace arrived with its start page.
5. Runs the static page check of every page and every page query through `POST /api/appbuilder/v2/pages/{id}/run`,
   the same path the browser uses, with realistic parameter values.

## Data sources and the read-only principle

| Data source | Role | May |
|---|---|---|
| Retail data (demo) | `capisco_retail_reader` | `SELECT` on schemas `retail` and `retail_cockpit`; every page and dataset uses it |
| Refund decisions (demo) | `capisco_refund_writer` | `SELECT` on `retail.refund_requests`, `UPDATE (status, approver)` on it; used only by the workflow |

The JDBC URL (`jdbc:postgresql://${RETAIL_DB_HOST}:${RETAIL_DB_PORT}/${RETAIL_DB_NAME}`) and the user travel as
`${...}` references, so the ZIP holds no address and no password. The export step refuses to write a ZIP that
contains a configured secret, a filled password or key field, or anything marked to travel with its secret
(`tests/test_capisco_content.py` repeats these checks).

Customer ids are digits. Capisco writes a bare placeholder whose value looks like a number as a number, so every
page query quotes them (`'${param.customer_id}'`); a test enforces it.

The approval step allows the requester to decide (`allowSelfApproval`), so a single admin can try the whole flow.
For four-eyes approval set it to `false` in Capisco's workflow editor or in `authoring/workflow_refund.py`.

## Files

| Path | Purpose |
|---|---|
| `install.py`, `install_db.py`, `db_roles.sql` | Installer, database roles and grants |
| `page_check.py`, `capisco_api.py` | Page check through the viewer path; small REST client (standard library) |
| `retail-intelligence.zip` | Capisco staging export of the workspace and what it uses |
| `content/` | The same files unpacked for review (page layouts are JSON text inside the JSON, as Capisco stores them) |
| `authoring/` | How the content was made: `build_content.py` creates it through the REST API on a development Capisco, `export_content.py` exports it; `content_model.py` (names, datasets), `page_explore.py`, `page_catalogue.py`, `page_cockpit*.py`, `page_customer360.py`, `page_product360.py`, `page_returns.py`, `pages.py` (layouts), `cockpit_sql*.py`, `customer_sql.py`, `product_sql.py` (page queries), `layout_kit.py`, `widget_kit.py` (widget builders), `workflow_refund.py` |

Maintainers: `make capisco-author` (with `CAPISCO_URL`, `CAPISCO_ADMIN_PASSWORD`, `RETAIL_READER_PASSWORD`,
`RETAIL_WRITER_PASSWORD` of a development Capisco whose roles use these passwords) rebuilds the content and rewrites
the ZIP and `content/`. The export is scoped to the workspace; `export_content.py` refuses a ZIP with anything
foreign or secret in it.

## Known limits (Capisco 0.0.3)

- Graph node diameter follows node degree. The node card shows annual net sales, but without the requested currency
  format.
- Graph node cards offer link entries (used here for Product 360) and view actions, but no workflow action type. The
  links are drawn in the same style as buttons.
- Graph captions use a fixed 11 px font and are cut at about 110 px, so the queries shorten product names to three
  words. Node icons must come from the built-in line set: a Lucide name is rendered after the drawing and never
  reaches the node.
- Pivot and calendar heat colours use the built-in sequential ramp.

- The treemap colours its groups from the palette and has no colour setting, so its category colours differ from
  the stacked bars and the basket graph.
- The heatmap has no number format: it prints values as delivered, so the queries round them (retention in whole
  percent and currency amounts).
- The event timeline always shows its tone counts above the lanes.
- A decision made under **Open approvals** does not reload the refund table beside it; its refresh button shows the
  new status.
- Datasets, data sources, workflows and variables are matched by name across workspaces on import. All names of this
  content are unique among the packs of this repository (a test checks it); a same-named object of another
  workspace would be re-pointed by the import without a conflict.
