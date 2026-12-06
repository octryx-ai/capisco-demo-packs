# Steps of the digital-banking pack. Run from this directory: make quickstart
PYTHON ?= python3
SEED ?= 42
PROFILE ?= quickstart
# Folder for the generated CSV files (git-ignored).
DATA ?= data
DEMO_DB_PORT ?= 55440
COMPOSE = docker compose -f ../../docker-compose.yml
export DEMO_DB_PORT

.PHONY: up generate load cockpit validate test quickstart down mocks mocks-stop mocks-status \
        capisco-install capisco-uninstall capisco-check capisco-author

up:  ## start the demo PostgreSQL and wait until it accepts connections
	$(COMPOSE) up -d --wait demo-db

generate:  ## write the fictional bank's history (customers, accounts, bookings, payments, card events, service calls)
	$(PYTHON) pipelines/generate.py --seed $(SEED) --profile $(PROFILE) --out $(DATA)

load:  ## create schema banking and load data/ in one transaction
	$(PYTHON) pipelines/load.py --data $(DATA)

cockpit:  ## (re)create the cockpit, Customer 360 and call log views in schema banking_cockpit
	$(PYTHON) pipelines/run_sql.py pipelines/cockpit.sql

validate:  ## print row counts and integrity checks
	$(PYTHON) pipelines/run_sql.py tests/validation.sql

test:  ## run the test suite (database tests run only if the demo database is reachable)
	$(PYTHON) -m pytest -q tests

quickstart: up generate load cockpit validate

down:  ## stop the demo PostgreSQL; add VOLUMES=1 to delete its data volume
	$(COMPOSE) down $(if $(VOLUMES),--volumes,)

# The mock services (services/README.md). MOCK_HOST, LEDGER_API_PORT, RISK_API_PORT and MOCK_ARGS are passed on.
mocks:  ## start the Ledger API and the Risk check API in the background (keys in data/mocks/keys.env)
	$(PYTHON) services/mocks.py start

mocks-stop:  ## stop both mock services (by their recorded process ids)
	$(PYTHON) services/mocks.py stop

mocks-status:  ## show whether the mock services run and where
	$(PYTHON) services/mocks.py status

# Capisco content (capisco/README.md). Needs CAPISCO_URL and CAPISCO_ADMIN_PASSWORD; CAPISCO_DB_HOST/PORT only
# when Capisco reaches the demo database under another address than this machine (e.g. from a container).
CAPISCO_ARGS = $(if $(CAPISCO_DB_HOST),--db-host $(CAPISCO_DB_HOST),) $(if $(CAPISCO_DB_PORT),--db-port $(CAPISCO_DB_PORT),)

capisco-install:  ## DB role, service connections, connectors from the OpenAPI specs, Digital Banking content, checks
	$(PYTHON) capisco/install.py install $(CAPISCO_ARGS) $(if $(FORCE),--force,)

capisco-uninstall:  ## remove the Digital Banking content, connectors and service connections (DROP_ROLES=1: DB role)
	$(PYTHON) capisco/install.py uninstall $(if $(DROP_ROLES),--drop-db-roles,)

capisco-check:  ## run the connector and page checks of the installed content
	$(PYTHON) capisco/install.py check

capisco-author:  ## maintainers: rebuild the content on a development Capisco and export it into capisco/
	$(PYTHON) capisco/authoring/build_content.py $(CAPISCO_ARGS)
	$(PYTHON) capisco/authoring/export_content.py
