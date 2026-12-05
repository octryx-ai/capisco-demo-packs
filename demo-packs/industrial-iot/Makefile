# Steps of the industrial-iot pack. Run from this directory: make quickstart
PYTHON ?= python3
SEED ?= 42
PROFILE ?= quickstart
# auto uses the AI4I file if it is at AI4I_CSV or the default path, otherwise the synthetic fallback.
SOURCE ?= auto
# Folder for the generated CSV files (git-ignored).
DATA ?= data
SPEED ?= 3600
TICK ?= 1
DEMO_DB_PORT ?= 55440
COMPOSE = docker compose -f ../../docker-compose.yml
COCKPIT_SQL = pipelines/cockpit_kpis.sql pipelines/cockpit_overview.sql pipelines/cockpit_health.sql \
              pipelines/cockpit_quality.sql pipelines/machine_360.sql \
              pipelines/cockpit_machine_day.sql
export DEMO_DB_PORT

.PHONY: fetch-data up generate load features rules operations cockpit replay validate test quickstart down \
        capisco-install capisco-uninstall capisco-check capisco-author

up:  ## start the demo PostgreSQL and wait until it accepts connections
	$(COMPOSE) up -d --wait demo-db

generate:  ## write the synthetic plant, the declared mapping and maintenance history into data/
	$(PYTHON) pipelines/generate.py --seed $(SEED) --profile $(PROFILE) --source $(SOURCE) --out $(DATA)

load:  ## create the schema and load data/ plus the AI4I rows (licence gate and sha256 check)
	$(PYTHON) pipelines/load.py --data $(DATA)

features:  ## refresh per-record features and 24h rolling statistics
	$(PYTHON) pipelines/run_sql.py pipelines/features.sql

rules:  ## score rules.yaml; write risk scores, alerts, proposed work orders and rule metrics
	$(PYTHON) rules/evaluate.py

operations:  ## decision history of rule-made work orders, downtime events with causes, hourly production
	$(PYTHON) pipelines/operations.py --seed $(SEED)

cockpit:  ## (re)create the KPI, cockpit and Machine 360 views in schema industrial_cockpit
	$(PYTHON) pipelines/run_sql.py $(COCKPIT_SQL)

replay:  ## re-emit measurements into measurements_stream (SPEED event s per s, one batch per TICK s; Ctrl-C stops)
	$(PYTHON) replay/replay.py --speed $(SPEED) --tick-seconds $(TICK) $(REPLAY_ARGS)

validate:  ## print row counts, integrity checks and rule metrics
	$(PYTHON) pipelines/run_sql.py tests/validation.sql

test:  ## run the test suite (database tests run only if the demo database is reachable)
	$(PYTHON) -m pytest -q tests

fetch-data:  ## download AI4I 2020 from UCI into data/external/ai4i-2020 and verify both checksums
	sh scripts/fetch_ai4i.sh

quickstart: up generate load features rules operations cockpit validate

down:  ## stop the demo PostgreSQL; add VOLUMES=1 to delete its data volume
	$(COMPOSE) down $(if $(VOLUMES),--volumes,)

# Capisco content (capisco/README.md). Needs CAPISCO_URL and CAPISCO_ADMIN_PASSWORD; CAPISCO_DB_HOST/PORT only
# when Capisco reaches the demo database under another address than this machine (e.g. from a container).
CAPISCO_ARGS = $(if $(CAPISCO_DB_HOST),--db-host $(CAPISCO_DB_HOST),) $(if $(CAPISCO_DB_PORT),--db-port $(CAPISCO_DB_PORT),)

capisco-install:  ## create the DB roles, import the Industrial Intelligence content, set credentials, check pages
	$(PYTHON) capisco/install.py install $(CAPISCO_ARGS) $(if $(FORCE),--force,)

capisco-uninstall:  ## remove the Industrial Intelligence content from Capisco (DROP_ROLES=1 also drops the DB roles)
	$(PYTHON) capisco/install.py uninstall $(if $(DROP_ROLES),--drop-db-roles,)

capisco-check:  ## run the page check of the installed content
	$(PYTHON) capisco/install.py check

capisco-author:  ## maintainers: rebuild the content on a development Capisco and export it into capisco/
	$(PYTHON) capisco/authoring/build_content.py $(CAPISCO_ARGS)
	$(PYTHON) capisco/authoring/export_content.py
