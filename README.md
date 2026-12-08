# Capisco Demo Packs

Demo packs show what can be built on [Capisco](https://github.com/octryx-ai/capisco), an empty low-code
framework (data sources, App Builder pages, workflows, staging import/export). Capisco itself ships
with no domain content. Each pack here adds one domain: data pipelines, an ontology, rules, and later
dashboards, workflows and agents. Packs use only public or synthetic data.

Each pack has a `README-VIEW.md` that shows every page of it in one place: [industrial-iot](demo-packs/industrial-iot/README-VIEW.md), [retail-intelligence](demo-packs/retail-intelligence/README-VIEW.md), [digital-banking](demo-packs/digital-banking/README-VIEW.md), [service-desk](demo-packs/service-desk/README-VIEW.md), [observability](demo-packs/observability/README-VIEW.md).

| Pack | Status | Data |
|---|---|---|
| [industrial-iot](demo-packs/industrial-iot) | **ready**: plant control room, sites and lines, Machine 360 equipment sheets, alert triage, work orders, maintenance plan, approval workflow, one-command install into Capisco | AI4I 2020 (UCI, CC BY 4.0, downloaded by you) + synthetic plant |
| [retail-intelligence](demo-packs/retail-intelligence) | **ready**: analysis studio (pivot, baskets graph, customer journeys, cohorts, returns, markets), product catalogue, Customer 360, Product 360, refund approval workflow, one-command install into Capisco | Online Retail II (UCI, CC BY 4.0, downloaded by you) + synthetic stock, campaigns and refunds |
| [digital-banking](demo-packs/digital-banking) | **ready**: back-office app on external services (service map, payment desk with risk check and four-eyes approval, Customer 360 with live balances, standing orders, service health), REST connectors from OpenAPI, one-command install into Capisco | synthetic bank and two mock services shipped with the pack |
| [service-desk](demo-packs/service-desk) ([every page](demo-packs/service-desk/README-VIEW.md)) | **ready**: IT service desk that works with real mail: tickets come in by mail (IMAP; GreenMail as local test mail server), agents answer by mail with signature and ticket number from the conversation on the ticket page (Capisco's conversation store), replies thread back, internal notes stay internal, absence notices reopen nothing; work queue with SLA countdowns, changes with CAB four-eyes approval, CMDB with an ontology and CI 360, service levels, portal for staff, recurring SLA watch, one-command install into Capisco | synthetic company, CMDB, 90 days of ticket archive and seed mails |
| [observability](demo-packs/observability) ([every page](demo-packs/observability/README-VIEW.md)) | **ready**: monitoring of a fictional online bookshop in Capisco instead of a separate tool: OpenTelemetry logs, traces and metrics in ClickHouse (ClickStack layout), overview with request rate, failed calls, latency and CPU per service, service map, log search with facets and a side window per line, trace points and waterfalls, one time range for the whole page with zoom by dragging, a live feed that can play an outage, users who see only their shop, an incident workflow from an error line; the same pages again on Loki, Tempo, Prometheus and OpenSearch through the Capisco modules | synthetic telemetry of two shops and six services, one day plus live |

All packs run on the same empty Capisco core with no change to it, and can share one Capisco and one demo database.
Each pack is a different kind of application, built only from Capisco's widgets, workflows and connectors. Each pack
README walks from an empty Capisco to the finished pages and explains where every piece of data comes from. The packs
need [Capisco 0.0.3](https://github.com/octryx-ai/capisco/releases/tag/v0.0.3) or newer; service-desk needs [Capisco 0.0.5](https://github.com/octryx-ai/capisco/releases/tag/v0.0.5) and the mail module of [capisco-modules 0.0.4](https://github.com/octryx-ai/capisco-modules/releases/tag/v0.0.4); observability needs [Capisco 0.0.6](https://github.com/octryx-ai/capisco/releases/tag/v0.0.6), and its open-source stack the telemetry modules of [capisco-modules 0.0.5](https://github.com/octryx-ai/capisco-modules/releases/tag/v0.0.5).

## Releases and versions

The current release is [v0.4.0](https://github.com/octryx-ai/capisco-demo-packs/releases/tag/v0.4.0) (changes:
[CHANGELOG.md](CHANGELOG.md)). Each pack names the Capisco and module releases it was checked with:

| Pack | Pack version | Capisco | capisco-modules |
| --- | --- | --- | --- |
| observability | 0.2.0 | [v0.0.6](https://github.com/octryx-ai/capisco/releases/tag/v0.0.6) | [v0.0.5](https://github.com/octryx-ai/capisco-modules/releases/tag/v0.0.5) (`loki`, `tempo`, `search`, `prometheus`), only for the open-source stack |
| service-desk | 0.1.0 | v0.0.5 or newer | v0.0.4 or newer (`mail`) |
| industrial-iot, retail-intelligence, digital-banking | see their manifests | v0.0.3 or newer | - |

The Capisco release offers the backend jar and the module API; the modules release offers one jar per module. Put
module jars into Capisco's `plugins/` folder (`java -Dloader.path=plugins/ -jar capisco-<version>.jar`).

## Compare sources side by side

The observability pack shows the same pages on two stacks: the application **Operations** reads ClickHouse with the
OpenTelemetry tables, the application **Operations (open source stack)** reads Loki, Tempo, Prometheus and
OpenSearch through the Capisco modules. Both get the same data and stay current with one live feed:

```sh
cd demo-packs/observability
make quickstart sources-up sources-load
make live SOURCES=1 INCIDENT=20 &          # both stacks current, an outage in the EU shop for 20 minutes
make capisco-install SOURCES=1             # both applications (needs CAPISCO_URL and the passwords)
```

Open both applications in two tabs, choose the same time range and watch the outage arrive in each. Sign in as
`ops.eu` to see that each source answers only for its shop. Settings for the modules: the pack's README, "The
open-source stack".

## Pack layout

```
demo-packs/<pack>/
  manifest.yaml       id, version, datasets with licence state, profiles, components
  README.md           what the pack shows and how to run it
  DATA-LICENSES.md    licence per dataset and the owner's verification log
  datasets/sources.yaml
  pipelines/  ontology/  rules/  models/  dashboards/  agents/  workflows/  replay/  tests/
  services/           mock external services a pack talks to (digital-banking), with their OpenAPI documents
```

Profiles size the data: `quickstart` (small enough for a laptop and CI), `standard` (about 1,000,000 records or
lines) and `full` (every row of an external dataset); each pack's manifest gives its numbers.

## Running a pack

Needs Docker, Python 3.9+ and `make`; installing a pack into Capisco also needs a running
[Capisco](https://github.com/octryx-ai/capisco). One local PostgreSQL 16 serves all packs; it listens on `127.0.0.1`
only, on port `DEMO_DB_PORT` (default 55440).

```sh
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
cd demo-packs/industrial-iot
make quickstart PYTHON=python
make down
```

Each pack README lists its steps and the row counts the quickstart should produce.

## Data rule: downloaded from its source, never bundled

- No dataset is committed. `data/`, `*.csv` and `*.parquet` are ignored by git.
- Public datasets are fetched by the repository owner from the original source, into the pack's
  `data/external/`. Synthetic data is generated locally with a fixed seed.
- Nothing derived from an external dataset (CSV extracts, database dumps, staging ZIPs with rows) is
  published from here unless that dataset's licence allows it.

## Licence gate

Every external dataset is listed in `datasets/sources.yaml` with `license_expected`, `license_status`,
`redistribution` and `acquisition`. New entries start as `license_status: pending_verification` and
`redistribution: disabled`. Fetch and import scripts refuse a dataset until the owner has read its
licence at the source, recorded the result in `DATA-LICENSES.md`, and set `license_status: verified`.

## Content rules

- Everything is designed fresh for these packs. Screens, page names, texts, layouts and data are never
  copied from an existing product.
- No real company, bank or customer names, apart from naming public dataset sources. Synthetic names
  are generated from syllables.
- No synthetic accusation against a real person or organisation. Real-world lists (for example
  sanctions lists) stay separate screening inputs and are never merged into synthetic parties.

## Security and contributing

See [SECURITY.md](SECURITY.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

Code and documentation: Apache License 2.0 (see `LICENSE` and `NOTICE`). Datasets keep their own
licences; see each pack's `DATA-LICENSES.md`.
