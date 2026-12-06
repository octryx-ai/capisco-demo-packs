"""Names and definitions of the Digital Banking content; the single place install and authoring share."""
from __future__ import annotations

WORKSPACE = {"key": "digital-banking", "name": "Digital Banking",
             "description": "Customers, payments, cards and the external services of the fictional demo bank",
             "icon": "Network", "color": "#087c80", "sortOrder": 50}
APPLICATION = {"name": "Banking Operations", "slug": "banking-operations", "icon": "Network", "color": "#087c80",
               "description": "Service topology, payment processing, customer servicing and integration telemetry",
               "type": "BUILDER", "active": True, "sortOrder": 10}
MENU_SECTION = "Banking Operations"

# Connection values of the demo database travel as ${...} references; each installation sets the variables.
ENVIRONMENT = {
    "BANK_DB_HOST": "Host of the demo PostgreSQL as Capisco sees it",
    "BANK_DB_PORT": "Port of the demo PostgreSQL",
    "BANK_DB_NAME": "Database name of the demo PostgreSQL",
    "BANK_READER_USER": "Read-only role for the bank's history (SELECT on schemas banking and banking_cockpit)",
}
JDBC_URL = "jdbc:postgresql://${BANK_DB_HOST}:${BANK_DB_PORT}/${BANK_DB_NAME}"
READER_SOURCE = "Bank history (demo)"
READER_ROLE = "capisco_bank_reader"
DATA_SOURCES = {READER_SOURCE: {"user_variable": "BANK_READER_USER", "role": READER_ROLE}}

# External services. Address and key come from the installer's environment and are stored only in Capisco's
# service connection (the key encrypted); they never travel in the ZIP.
SERVICE_CONNECTIONS = {
    "Ledger API": {"url_env": "LEDGER_API_URL", "key_env": "LEDGER_API_KEY", "default_port": 55441,
                   "description": "Mock core-banking service of the digital-banking demo pack",
                   "header": "X-API-Key", "timeout_ms": 5000, "spec": "/openapi.yaml"},
    "Risk check API": {"url_env": "RISK_API_URL", "key_env": "RISK_API_KEY", "default_port": 55442,
                       "description": "Mock payee-name check and payment risk score of the digital-banking demo pack",
                       "header": "X-API-Key", "timeout_ms": 5000, "spec": "/openapi.yaml"},
}
OPS_PREFIX = "/v1/ops/"
# REST connectors imported from each service's OpenAPI document. The operations endpoints of the mocks (health,
# statistics, journal, fault injection) get their own registration, so only administrators may inject faults.
CONNECTORS = {
    "ledger": {"service": "Ledger API", "label": "Ledger API", "ops": False, "readRoles": ["USER"],
               "writeRoles": ["USER"]},
    "ledger-ops": {"service": "Ledger API", "label": "Ledger API operations", "ops": True, "readRoles": ["USER"],
                   "writeRoles": ["ADMIN"]},
    "risk": {"service": "Risk check API", "label": "Risk check API", "ops": False, "readRoles": ["USER"],
             "writeRoles": ["USER"]},
    "risk-ops": {"service": "Risk check API", "label": "Risk check API operations", "ops": True,
                 "readRoles": ["USER"], "writeRoles": ["ADMIN"]},
}
# Operation ids the pages and workflows use; the installer stops if the import does not produce them.
REQUIRED_OPERATIONS = {
    "ledger": ["list-customers", "get-customer", "list-customer-accounts", "list-cards", "list-beneficiaries",
               "list-standing-orders", "get-account-balance", "list-account-transactions", "freeze-card",
               "unfreeze-card", "list-payments", "initiate-payment", "get-payment", "list-fx-rates"],
    "ledger-ops": ["get-service-health", "list-operation-stats", "list-recent-requests", "get-fault", "set-fault"],
    "risk": ["create-assessment", "list-assessments", "get-assessment", "check-payee"],
    "risk-ops": ["get-service-health", "list-operation-stats", "list-recent-requests", "get-fault", "set-fault"],
}
# Parameter values for the installer's connector check of every READ operation.
SAMPLE_PARAMS = {"customerId": "C-1152", "accountId": "A-200238", "paymentId": "P-10000001",
                 "assessmentId": None, "iban": "ZZ61DEMO040000007919", "name": "Debru Liselnu"}

WORKFLOW_PAYMENT = "Initiate payment"
WORKFLOW_CARD = "Card actions"
WORKFLOW_FAULT = "Set service fault"
WORKFLOW_PAYEE = "Check payee"
WORKFLOWS = [WORKFLOW_PAYMENT, WORKFLOW_CARD, WORKFLOW_FAULT, WORKFLOW_PAYEE]
PAGES = ["Service map", "Payment desk", "Customer 360", "Standing orders", "Service health", "Service calls",
         "Payments and cards"]
START_PAGE = "Service map"
MENU_ICONS = {"Service map": "Network", "Payment desk": "Send", "Customer 360": "UserRound",
              "Standing orders": "CalendarClock", "Service health": "HeartPulse", "Service calls": "Activity",
              "Payments and cards": "ChartNoAxesCombined"}

C = "banking_cockpit"
DATASETS = [
    {"name": "Bank customers", "description": "Fictional customers with accounts, deposits, cards and payment counts.",
     "query": f"SELECT * FROM {C}.customer_summary"},
    {"name": "Accounts", "description": "Accounts of the fictional bank with the balance at the end of the history.",
     "query": "SELECT * FROM banking.accounts"},
    {"name": "Payments", "description": "Outgoing payments of the history with risk score, review and attempts.",
     "query": f"SELECT * FROM {C}.payment_log"},
    {"name": "Cockpit figures", "description": "Daily key figures of the last 12 days with 7-day comparisons.",
     "query": f"SELECT * FROM {C}.kpi_days"},
    {"name": "Balances by day", "description": "End-of-day balance per account and customer in EUR.",
     "query": f"SELECT * FROM {C}.balance_days"},
    {"name": "Card events", "description": "Card freezes and unfreezes with reason and channel.",
     "query": f"SELECT * FROM {C}.card_event_log"},
    {"name": "Service calls", "description": "The integration gateway's calls to the Ledger and Risk check APIs.",
     "query": f"SELECT * FROM {C}.call_log"},
]
