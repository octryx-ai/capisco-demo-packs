# Observability demo pack

**[Every page in screenshots: README-VIEW.md](README-VIEW.md)**

Monitoring for a fictional online bookshop, built on [Capisco](https://github.com/octryx-ai/capisco) and installed
with one command. Fernhill Books runs two shops, UK and EU, on six services (web frontend, catalog, inventory,
checkout, payment, shipping). Its logs, traces and metrics are written in the OpenTelemetry layout to ClickHouse,
the table layout ClickStack uses. **Instead of a separate monitoring tool, Fernhill watches them in Capisco**:
- an operations overview with request rate, failed calls, latency and CPU per service, a service map and the latest
  errors;
- log search with facets and a side window per line;
- traces as points and waterfalls;
- one time range for the whole page, zoomed by dragging across any chart.

A user of the UK shop sees only the UK shop. An error line opens an incident through a workflow.

![Operations overview: values, request rate and failed calls per service with a shared crosshair, latency and CPU](docs/screenshots/01-overview.webp)

## What you get

- **ClickHouse with the OpenTelemetry tables** (`otel_logs`, `otel_traces`, `otel_metrics_gauge`,
  `otel_metrics_sum`). Each row carries its shop in `ResourceAttributes['tenant.id']`, and a materialised column
  `TenantId` holds it for Capisco's tenant rule.
- **A seeded day of telemetry.** Shoppers browse and check out, with evening peaks and quiet nights, slow catalog
  queries now and then. The EU shop's payment provider times out for 40 minutes at the evening peak.
- **A live feed** (`make live`). It fills the gap up to now and then adds every finished minute; `INCIDENT=20` plays a
  payment outage you can watch arrive.
- **Capisco content** (`make capisco-install`):
  - the two shops as tenants and the workspace Operations;
  - the data source with its tenant column, and one dataset per table with its telemetry shape;
  - the users `ops.uk` and `ops.eu`;
  - the workflow "Open incident from log line";
  - the application Operations with four pages:
    - **Overview**: values, time series, service map, errors and a metric as bars;
    - **Logs**: search line, volume, facets, table and side window with the trace;
    - **Traces**: points, list and waterfall with the trace's logs;
    - **Trace**: one trace from a link.

## Where the data comes from

Nothing is downloaded. Every row is generated on this machine by `pipelines/generate.py` (seed 42, standard library
only); the live feed uses the same code. Names, orders and hosts are made up. See [DATA-LICENSES.md](DATA-LICENSES.md).

## Quick start

Needs Docker, Python 3.10 or newer and, for the Capisco part, a running Capisco 0.0.6 or newer.

```bash
cd demo-packs/observability
make quickstart          # ClickHouse on 127.0.0.1:55446, one day of telemetry, row counts
make live INCIDENT=20    # optional: keep it current and play an outage (Ctrl-C stops it)
```

Install into Capisco (the admin password is read from the environment, never printed):

```bash
export CAPISCO_URL=http://127.0.0.1:8080
export CAPISCO_ADMIN_PASSWORD=...        # the admin's current password
export DEMO_USER_PASSWORD=...            # password for ops.uk and ops.eu (without it no users are made)
make capisco-install
```

Capisco must reach ClickHouse at the address the installer registers, `127.0.0.1:55446` (user and password `demo`,
local only). Open the application **Operations**:

- As `admin` you see both shops.
- As `ops.eu` you see only the EU shop, with the outage.
- As `ops.uk` you see only the UK shop, without errors.

### Try it

1. On **Overview**, drag across the spike in "Failed requests (%)": every panel switches to those minutes, and the
   address keeps the range.
2. On **Logs**, type `severity:ERROR service:payment` and press Enter.
3. Open a line: the side window shows its fields, the lines around it and its trace. Press **Open incident**, and the
   workflow answers with the incident it opened.
4. On **Traces**, click a red point to see the slow trace as a waterfall, then open the tab with its log lines.

## Reference

### Commands

| Command | Does |
| --- | --- |
| `make up` | start ClickHouse (compose profile `observability`) |
| `make generate` | write `data/telemetry/*.jsonl` (`PROFILE=standard` for 7 days) |
| `make load` | create the tables and load the files |
| `make validate` | rows per table and shop; fails on empty tables or rows without a shop |
| `make live` | keep the data current (`INCIDENT=<minutes>` for an outage) |
| `make test` | tests; the database tests run when ClickHouse answers |
| `make capisco-install` | install the Capisco content (safe to repeat) |
| `make down` | stop ClickHouse (`VOLUMES=1` also deletes its data) |

### Expected counts (quickstart, seed 42)

For a day ending 2026-12-08 12:00 UTC: 9,190 log lines, 25,805 spans, 17,280 gauge points and 34,560 sum points.
Other end minutes give similar numbers; the metrics always come every minute for each of the six services in both
shops.
