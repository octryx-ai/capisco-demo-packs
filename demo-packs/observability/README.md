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

## The open-source stack

The same telemetry also lives in Loki, Tempo, Prometheus and OpenSearch, and a second application, **Operations
(open source stack)**, shows it with the same widgets through the Capisco modules of
[capisco-modules 0.0.5](https://github.com/octryx-ai/capisco-modules) (`loki`, `tempo`, `prometheus`, `search`).
The page queries name `connector:fernhill-loki` instead of a dataset; nothing else changes. That is the point of
the demo: one set of pages, any source, side by side.

| Store | Port | What it holds | Capisco reads it with |
| --- | --- | --- | --- |
| Loki 3.5 | 55447 | log lines, labels `tenant`, `service_name`, `level`, `host`, the rest as structured metadata | module `loki` (tenant label) |
| Tempo 2.8 | 55448 (OTLP 55449) | spans over OTLP, the shop in `resource.tenant.id` | module `tempo` (tenant attribute) |
| Prometheus 3.5 | 55450 | `http_server_requests_total` and `process_cpu_utilization` per shop and service | module `prometheus` (tenant label) |
| OpenSearch 2.19 | 55451 | log documents in ECS names, the shop in `tenant.id` | module `search` (tenant filter) |

```bash
make quickstart                 # ClickHouse and one day of data, as above
make sources-up sources-load    # the four stores with the same day (Prometheus through promtool backfill)
make live SOURCES=1             # keep ClickHouse and the stores current; Prometheus scrapes 127.0.0.1:55452
make capisco-install SOURCES=1  # also the connectors and the application Operations (open source stack)
```

The four module jars go into Capisco's plugins folder (`-Dloader.path=plugins/`), and Capisco needs these settings
(environment of the Capisco process):

```bash
CONNECTOR_POLICY_JSON='{"loopbackHosts":["127.0.0.1:55447","127.0.0.1:55448","127.0.0.1:55450","127.0.0.1:55451"]}'
SPRING_APPLICATION_JSON='{"app":{"connectors":{"prometheus":{"tenant-metrics":"http_server_requests_total,process_cpu_utilization","labels":"service,outcome,job,instance"},"loki":{"severity-label":"level","stream-labels":"service_name,level,host"},"search":{"index":"logs-fernhill"}}}}'
```

Tempo does not answer service edges or rates, so this application has no service map; Prometheus counts requests,
so it shows request and failure rates instead of latency percentiles. On Linux, Prometheus reaches the live feed's
metrics only when `host.docker.internal` resolves inside the container (Docker Desktop does that); otherwise add
`extra_hosts: ["host.docker.internal:host-gateway"]` to the `prometheus` service. OpenSearch runs without its
security plugin and without disk watermarks: a local demo only.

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
| `make sources-up` / `sources-load` / `sources-down` | the open-source stack: start, fill with the same data, stop |

### Expected counts (quickstart, seed 42)

For a day ending 2026-12-08 12:00 UTC: 9,190 log lines, 25,805 spans, 17,280 gauge points and 34,560 sum points.
Other end minutes give similar numbers; the metrics always come every minute for each of the six services in both
shops.
