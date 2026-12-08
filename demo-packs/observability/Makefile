# Steps of the observability pack. Run from this directory: make quickstart
PYTHON ?= python3
SEED ?= 42
PROFILE ?= quickstart
# Folder for the generated JSON lines (git-ignored).
DATA ?= data/telemetry
TELEMETRY_DB_HTTP_PORT ?= 55446
# Minutes of payment timeouts for the EU shop when the live feed starts (0 = none).
INCIDENT ?= 0
COMPOSE = docker compose -f ../../docker-compose.yml --profile observability
STACK = docker compose -f ../../docker-compose.yml --profile observability-sources
export TELEMETRY_DB_HTTP_PORT

.PHONY: up generate load validate test quickstart live down capisco-install sources-up sources-load sources-down

up:  ## start ClickHouse with the OpenTelemetry tables and wait until it answers
	$(COMPOSE) up -d --wait telemetry-db

generate:  ## write the last 24 hours (quickstart) or 7 days (standard) of the shop's logs, traces and metrics
	$(PYTHON) pipelines/generate.py --seed $(SEED) --profile $(PROFILE) --out $(DATA)

load:  ## create the OpenTelemetry tables and load data/telemetry
	$(PYTHON) pipelines/load.py $(DATA)

validate:  ## print row counts per table and tenant
	$(PYTHON) pipelines/validate.py

test:  ## run the test suite (database tests run only if ClickHouse is reachable)
	$(PYTHON) -m pytest -q tests

quickstart: up generate load validate

live:  ## keep the data current: fill up to now, then add every minute (INCIDENT=20 for an outage, SOURCES=1 for the stack)
	$(PYTHON) pipelines/live.py $(if $(filter-out 0,$(INCIDENT)),--incident $(INCIDENT),) $(if $(SOURCES),--sources,)

# The open-source stack (README, "The open-source stack"): the same telemetry in Loki, Tempo, Prometheus, OpenSearch.
sources-up:  ## start Loki, Tempo, Prometheus and OpenSearch and wait until they answer
	$(STACK) up -d --wait loki opensearch
	$(STACK) up -d tempo prometheus

sources-load:  ## logs to Loki and OpenSearch, spans to Tempo, 24 hours of metrics into Prometheus (promtool backfill)
	$(PYTHON) pipelines/sources.py load $(DATA)
	$(PYTHON) pipelines/sources.py openmetrics $(DATA) > $(DATA)/backfill.om
	$(STACK) run --rm --no-deps --user 65534 -v $(abspath $(DATA)):/in:ro --entrypoint promtool prometheus \
		tsdb create-blocks-from openmetrics /in/backfill.om /prometheus
	$(STACK) restart prometheus

sources-down:  ## stop the stack; add VOLUMES=1 to delete its data
	$(STACK) down $(if $(VOLUMES),--volumes,)

down:  ## stop ClickHouse; add VOLUMES=1 to delete its volume
	$(COMPOSE) down $(if $(VOLUMES),--volumes,)

# Capisco content (README, "Install into Capisco"). Needs CAPISCO_URL and CAPISCO_ADMIN_PASSWORD.
capisco-install:  ## tenants, workspace, data source, datasets with telemetry shapes, users, workflow, pages
	$(PYTHON) capisco/install.py $(if $(SOURCES),--with-sources,)
