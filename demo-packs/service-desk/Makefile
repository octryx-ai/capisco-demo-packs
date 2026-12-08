# Steps of the service-desk pack. Run from this directory: make quickstart
PYTHON ?= python3
SEED ?= 42
PROFILE ?= quickstart
# Folder for the generated CSV files (git-ignored).
DATA ?= data
DEMO_DB_PORT ?= 55440
# GreenMail, the local test mail server (make mail-up): SMTP and IMAP on 127.0.0.1.
DESK_MAIL_SMTP_PORT ?= 55443
DESK_MAIL_IMAP_PORT ?= 55444
COMPOSE = docker compose -f ../../docker-compose.yml
export DEMO_DB_PORT DESK_MAIL_SMTP_PORT DESK_MAIL_IMAP_PORT

.PHONY: up generate load cockpit validate test quickstart down mail-up mail-down mail-seed capisco-install \
        capisco-uninstall capisco-check capisco-author

up:  ## start the demo PostgreSQL and wait until it accepts connections
	$(COMPOSE) up -d --wait demo-db

generate:  ## write the CMDB and 90 days of the service desk of the fictional company
	$(PYTHON) pipelines/generate.py --seed $(SEED) --profile $(PROFILE) --out $(DATA)

load:  ## create schema servicedesk, load data/, move the history to now, add the history triggers
	$(PYTHON) pipelines/load.py --data $(DATA) $(if $(KEEP_TIME),--keep-time,)

cockpit:  ## (re)create the views of the pages in schema servicedesk_cockpit
	$(PYTHON) pipelines/run_sql.py pipelines/cockpit.sql

validate:  ## print row counts and integrity checks
	$(PYTHON) pipelines/run_sql.py tests/validation.sql

test:  ## run the test suite (database tests run only if the demo database is reachable)
	$(PYTHON) -m pytest -q tests

quickstart: up generate load cockpit validate

down:  ## stop the demo PostgreSQL (and GreenMail); add VOLUMES=1 to delete the database volume
	$(COMPOSE) --profile mail down $(if $(VOLUMES),--volumes,)

# Mail (capisco/README.md, "Mail"). GreenMail keeps mail in memory only; the password of it-help@ is
# DESK_MAIL_PASSWORD or a random one kept in data/mail/password.
mail-up:  ## start GreenMail with the mailbox it-help@valunthi.example and wait until it answers
	$(PYTHON) pipelines/mail_server.py ensure-password >/dev/null
	DESK_MAIL_PASSWORD="$${DESK_MAIL_PASSWORD:-$$(cat data/mail/password)}" $(COMPOSE) --profile mail up -d desk-mail
	$(PYTHON) pipelines/mail_server.py wait

mail-down:  ## stop GreenMail (the mail in it is gone)
	$(COMPOSE) --profile mail stop desk-mail

mail-seed:  ## send the requesters' mails (seed $(SEED)) to the desk; needs capisco-install and a running Capisco
	$(PYTHON) pipelines/send_mail.py --data $(DATA)

# Capisco content (capisco/README.md). Needs CAPISCO_URL and CAPISCO_ADMIN_PASSWORD; CAPISCO_DB_HOST/PORT only
# when Capisco reaches the demo database under another address than this machine (e.g. from a container).
CAPISCO_ARGS = $(if $(CAPISCO_DB_HOST),--db-host $(CAPISCO_DB_HOST),) $(if $(CAPISCO_DB_PORT),--db-port $(CAPISCO_DB_PORT),)

capisco-install:  ## DB roles, Service Desk workspace with ontology, demo people, mail, SLA watch, checks
	$(PYTHON) capisco/install.py install $(CAPISCO_ARGS) $(if $(FORCE),--force,)

capisco-uninstall:  ## remove the Service Desk content (DROP_ROLES=1: also the database roles)
	$(PYTHON) capisco/install.py uninstall $(if $(DROP_ROLES),--drop-db-roles,)

capisco-check:  ## run the page checks of the installed content
	$(PYTHON) capisco/install.py check

capisco-author:  ## maintainers: rebuild the content on a development Capisco and export it into capisco/
	$(PYTHON) capisco/authoring/build_content.py $(CAPISCO_ARGS)
	$(PYTHON) capisco/authoring/export_content.py
