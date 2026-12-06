# Steps of the retail-intelligence pack. Run from this directory: make quickstart
PYTHON ?= python3
SEED ?= 42
PROFILE ?= quickstart
# auto uses the Online Retail II workbook if it is at ONLINE_RETAIL_XLSX or the default path, otherwise the fallback.
SOURCE ?= auto
# Folder for the generated CSV files (git-ignored).
DATA ?= data
DEMO_DB_PORT ?= 55440
COMPOSE = docker compose -f ../../docker-compose.yml
export DEMO_DB_PORT

.PHONY: fetch-data up generate load marts rules cockpit validate test quickstart down \
        capisco-install capisco-uninstall capisco-check capisco-author

up:  ## start the demo PostgreSQL and wait until it accepts connections
	$(COMPOSE) up -d --wait demo-db

generate:  ## read the workbook (licence gate, sha256) or make the fallback; write lines and synthetic tables to data/
	$(PYTHON) pipelines/generate.py --seed $(SEED) --profile $(PROFILE) --source $(SOURCE) --out $(DATA)

load:  ## create schema retail and load data/ in one transaction
	$(PYTHON) pipelines/load.py --data $(DATA)

marts:  ## (re)build the analytic tables of schema retail_cockpit: orders, returns, product weeks, RFM, cohorts, pairs
	$(PYTHON) pipelines/run_sql.py pipelines/marts.sql

rules:  ## evaluate rules.yaml weekly over the last 26 weeks; write rule hits and alerts
	$(PYTHON) rules/evaluate.py

cockpit:  ## (re)build the page summaries: customers, segments, products, campaigns, refund queue, timeline
	$(PYTHON) pipelines/run_sql.py pipelines/cockpit.sql

validate:  ## print row counts and integrity checks
	$(PYTHON) pipelines/run_sql.py tests/validation.sql

test:  ## run the test suite (database tests run only if the demo database is reachable)
	$(PYTHON) -m pytest -q tests

fetch-data:  ## download Online Retail II from UCI into data/external/online-retail-ii and verify both checksums
	sh scripts/fetch_online_retail.sh

quickstart: up generate load marts rules cockpit validate

down:  ## stop the demo PostgreSQL; add VOLUMES=1 to delete its data volume
	$(COMPOSE) down $(if $(VOLUMES),--volumes,)

# Capisco content (capisco/README.md). Needs CAPISCO_URL and CAPISCO_ADMIN_PASSWORD; CAPISCO_DB_HOST/PORT only
# when Capisco reaches the demo database under another address than this machine (e.g. from a container).
CAPISCO_ARGS = $(if $(CAPISCO_DB_HOST),--db-host $(CAPISCO_DB_HOST),) $(if $(CAPISCO_DB_PORT),--db-port $(CAPISCO_DB_PORT),)

capisco-install:  ## create the DB roles, import the Retail Intelligence content, set credentials, check pages
	$(PYTHON) capisco/install.py install $(CAPISCO_ARGS) $(if $(FORCE),--force,)

capisco-uninstall:  ## remove the Retail Intelligence content from Capisco (DROP_ROLES=1 also drops the DB roles)
	$(PYTHON) capisco/install.py uninstall $(if $(DROP_ROLES),--drop-db-roles,)

capisco-check:  ## run the page check of the installed content
	$(PYTHON) capisco/install.py check

capisco-author:  ## maintainers: rebuild the content on a development Capisco and export it into capisco/
	$(PYTHON) capisco/authoring/build_content.py $(CAPISCO_ARGS)
	$(PYTHON) capisco/authoring/export_content.py
