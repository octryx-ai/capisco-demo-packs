"""Customer 360 and Payment desk (page parameter customer_id): live data from the Ledger API, history from SQL."""
from __future__ import annotations

import json

import content_model as model
from layout_kit import (as_json, badge_column, chart, column_config, filterbar, grid, heading, live, page, page_link,
                        query, record, row, text, widget, workflow_button)
from page_operations import BLUE, NAVY, TEAL, graph
from widget_kit import lazy, place, sized, tabbed

C = "banking_cockpit"
CHOSEN = "{{params.customer_id}}"
CUSTOMER = "${param.customer_id}"
FREEZE_REASONS = ["customer_request", "lost", "suspected_fraud", "travel_lock", "bank_review"]
CURRENCIES = ["EUR", "CHF", "USD", "GBP"]


def picker(ds: dict, page_id: int, prefix: str, title: str, icon: str) -> tuple:
    """Without a customer_id the page lists the customers; a click opens the page for that customer."""
    search = ("('${filter.search}' = '' OR display_name ILIKE '%' || '${filter.search}' || '%' "
              "OR customer_id ILIKE '%' || '${filter.search}' || '%')")
    queries = [query("pick_needed", ds["Bank customers"], "SELECT 1 AS needed WHERE '${param.customer_id}' = ''",
                     "One row while no customer is chosen"),
               query("pick", ds["Bank customers"], f"SELECT * FROM {C}.customer_summary WHERE {search} "
                     "ORDER BY deposits_eur DESC", "Customers to choose from", limit=300)]
    link = page_link(page_id, "customer_id", "customer_id")
    table = grid(f"{prefix}-pick-grid", "Customers", "pick", 0, 12, {
        "customer_id": column_config("Customer", width=100), "display_name": column_config("Name", width=230),
        "segment": badge_column("Segment", ["retail", "business"], 100),
        "kyc_status": badge_column("KYC", ["verified", "review_due"], 110),
        "risk_rating": badge_column("Risk rating", ["low", "medium", "high"], 105),
        "accounts": column_config("Accounts", "number", 90, decimals=0),
        "deposits_eur": column_config("Deposits EUR", "number", 130, decimals=2),
        "cards": column_config("Cards", "number", 70, decimals=0),
        "frozen_cards": column_config("Frozen", "number", 75, decimals=0),
        "payments_91d": column_config("Payments 91 d", "number", 120, decimals=0),
        "last_payment_at": column_config("Last payment", "timestamp", 165)}, page_size=30,
        linkColumns={"customer_id": link, "display_name": link})
    container = row(f"{prefix}-pick", [heading(f"{prefix}-pick-title", title, 0, 12, "h1", icon),
                                       filterbar(f"{prefix}-pick-filter", [{"name": "search", "label": "Customer",
                                                                            "type": "text"}]), table],
                    visibleWhen="{{queries.pick_needed.data.length}}")
    return container, queries


def customer_strip(widget_id: str) -> dict:
    return record(widget_id, "", "customer", 0, 12, [
        {"field": "displayName", "label": "Customer", "emphasis": True}, {"field": "customerId", "label": "Id"},
        {"field": "segment", "label": "Segment", "display": "badge"},
        {"field": "kycStatus", "label": "KYC", "display": "badge"},
        {"field": "riskRating", "label": "Risk rating", "display": "badge"},
        {"field": "customerSince", "label": "Customer since"},
        {"field": "accountCount", "label": "Accounts", "type": "number"},
        {"field": "cardCount", "label": "Cards", "type": "number"},
        {"field": "frozenCards", "label": "Frozen", "type": "number"},
        {"field": "totalBalanceEur", "label": "Balance EUR", "type": "number", "decimals": 2}],
        variant="strip", density="compact", emptyText="Customer not found in the Ledger API")


def customer_query() -> dict:
    return lazy(live("customer", "ledger.get-customer", {"customerId": CUSTOMER}, "The customer, live from the Ledger API"))


ACCOUNT_COLUMNS = {
    "accountId": column_config("Account", width=105), "product": column_config("Product", width=130),
    "currency": column_config("Cur.", width=80), "status": badge_column("Status", ["open", "blocked"], 90),
    "bookedBalance": column_config("Booked", "number", 120, decimals=2),
    "availableBalance": column_config("Available", "number", 120, decimals=2),
    "overdraftLimit": column_config("Overdraft", "number", 100, decimals=0),
    "iban": column_config("IBAN", width=235), "balanceEur": column_config("EUR", "number", 115, decimals=2),
    "openedOn": column_config("Opened", width=105)}
PAYMENT_COLUMNS = {
    "paymentId": column_config("Payment", width=130),
    "status": badge_column("Status", ["executed", "rejected", "failed"], 120),
    "createdAt": column_config("Created", "timestamp", 165), "creditorName": column_config("Payee", width=180),
    "amount": column_config("Amount", "number", 110, decimals=2), "currency": column_config("Cur.", width=80),
    "channel": column_config("Channel", width=110), "riskBand": badge_column("Risk", ["low", "medium", "high"], 85),
    "reviewedBy": column_config("Released by", width=140), "debtorAccountId": column_config("Account", width=105),
    "creditorIban": column_config("IBAN", width=235), "failureReason": column_config("Failure", width=200)}


def card_controls() -> list:
    controls = []
    for action, label, status, icon in (("freeze", "Freeze", "active", "Snowflake"),
                                       ("unfreeze", "Unfreeze", "frozen", "Unlock")):
        button = workflow_button(f"c3-{action}", label, model.WORKFLOW_CARD,
                                 {"cardId": "{{row.cardId}}", "action": action}, 10, 2, icon,
                                 "secondary", confirmationRequired=True,
                                 confirmationMessage=f"{label} card " + "{{row.maskedNumber}}?")
        if action == "freeze":
            button["properties"]["mainAction"]["requestFields"] = as_json([
                {"name": "reason", "label": "Reason", "type": "select", "mandatory": True,
                 "default": "customer_request",
                 "options": [{"value": r, "label": r.replace("_", " ")} for r in FREEZE_REASONS]}])
        button["properties"]["visibleWhen"] = "{{row.status === '" + status + "'}}"
        controls.append(button)
    return controls


def relationship_queries(ds):
    edges = f"""
    WITH selected AS (
      SELECT * FROM banking.customers WHERE customer_id = '{CUSTOMER}'
    ), links AS (
      SELECT DISTINCT ON (p.account_id, b.beneficiary_id)
             p.account_id, b.beneficiary_id, b.name, b.iban, p.status, p.created_at
      FROM banking.payments p JOIN selected s ON s.customer_id = p.customer_id
      JOIN banking.beneficiaries b ON b.beneficiary_id = p.beneficiary_id
      ORDER BY p.account_id, b.beneficiary_id, p.created_at DESC
    )
    SELECT s.customer_id AS source, s.display_name AS source_label, 'Customer' AS source_group,
           s.kyc_status AS source_status, null::text AS source_country,
           a.account_id AS target, a.account_id AS target_label, 'Account' AS target_group,
           a.status AS target_status, nullif(left(a.iban, 2), 'ZZ') AS target_country,
           a.status AS outcome, s.customer_id AS customer_id
      FROM selected s JOIN banking.accounts a USING (customer_id)
    UNION ALL
    SELECT a.account_id, a.account_id, 'Account', a.status, nullif(left(a.iban, 2), 'ZZ'),
           p.beneficiary_id, p.name, 'Payee', null::text, nullif(left(p.iban, 2), 'ZZ'),
           p.status, a.customer_id
      FROM (SELECT * FROM links ORDER BY created_at DESC LIMIT 10) p
      JOIN banking.accounts a USING (account_id)
    """
    milestones = f"""
    SELECT c.customer_since AS onboarded,
           (SELECT min(opened_on) FROM banking.accounts a WHERE a.customer_id = c.customer_id) AS first_account,
           (SELECT min(created_on) FROM banking.beneficiaries b WHERE b.customer_id = c.customer_id) AS first_payee,
           (SELECT max(created_at) FROM banking.payments p WHERE p.customer_id = c.customer_id
              AND p.status = 'executed') AS latest_booking
      FROM banking.customers c WHERE c.customer_id = '{CUSTOMER}'
    """
    return [query("relationships", ds["Bank customers"], edges, "Accounts and most recent saved-payee links"),
            query("milestones", ds["Bank customers"], milestones, "Customer milestones from the bank history")]


def customer_360(ds: dict, ids: dict) -> dict:
    pick, queries = picker(ds, ids["Customer 360"], "c3", "Customer 360", "UserRound")
    queries += [
        customer_query(),
        lazy(live("accounts", "ledger.list-customer-accounts", {"customerId": CUSTOMER},
                  "Accounts with balances, live from the Ledger API")),
        live("transactions", "ledger.list-account-transactions", {"accountId": "${accountId}", "limit": "100"},
             "Bookings of the selected account, live"),
        query("balance_trend", ds["Balances by day"], f"SELECT day, balance_eur, paid_out_eur FROM {C}.customer_days "
              f"WHERE customer_id = '{CUSTOMER}' ORDER BY day", "Balance and payments per day (history)"),
        lazy(live("cards", "ledger.list-cards", {"customerId": CUSTOMER}, "Cards, live from the Ledger API")),
        lazy(live("payees", "ledger.list-beneficiaries", {"customerId": CUSTOMER}, "Saved payees, live")),
        lazy(live("standing_orders", "ledger.list-standing-orders", {"customerId": CUSTOMER},
                  "Standing orders, live")),
        lazy(live("payments_live", "ledger.list-payments", {"customerId": CUSTOMER, "limit": "50"},
                  "The customer's latest payments, live")),
        lazy(query("history", ds["Payments"], f"SELECT * FROM {C}.payment_log WHERE customer_id = '{CUSTOMER}' "
                   "ORDER BY created_at DESC", "Payments of the history", limit=500)),
    ]
    queries += relationship_queries(ds)
    tabs = [("accounts", "Transactions"), ("cards", "Card register"), ("payees", "Payees and standing orders"),
            ("payments", "Payments")]
    components = place([
        [grid("c3-accounts", "Accounts (Ledger API, live)", "accounts", 0, 7, ACCOUNT_COLUMNS, page_size=10,
              max_height=320, enableFilter="false", pagination="false", selectionParam="account",
              selectionParamField="accountId"),
         chart("c3-trend", "Balance and payments, EUR (history)", "balance_trend", 0, 5, "day", "balance_eur", "line",
               y2Fields="paid_out_eur", y2ChartType="bar", colors="#1d5c8a,#c47a1d", xValueType="timestamp",
               xFormat="date", height="280", seriesLabels=json.dumps({"balance_eur": "Balance", "paid_out_eur": "Paid out"}))],
        [grid("c3-transactions", "Transactions of the selected account (live)", "transactions", 0, 12, {
            "bookedAt": column_config("Booked", "timestamp", 165),
            "amount": column_config("Amount", "number", 110, decimals=2), "currency": column_config("Cur.", width=80),
            "kind": column_config("Kind", width=150), "counterpartyName": column_config("Counterparty", width=220),
            "description": column_config("Text", width=170), "counterpartyIban": column_config("IBAN", width=235),
            "paymentId": column_config("Payment", width=130), "transactionId": column_config("Booking", width=120)},
            page_size=15, max_height=520, emptyText="Select an account above")],
    ], "accounts") + place([
        [grid("c3-cards", "Cards (Ledger API, live)", "cards", 0, 12, {
            "cardId": column_config("Card", width=100), "maskedNumber": column_config("Number", width=105),
            "cardType": column_config("Type", width=80), "status": badge_column("Status", ["active", "frozen",
                                                                                           "expired"], 95),
            "frozenReason": column_config("Frozen because", width=150),
            "statusChangedAt": column_config("Status since", "timestamp", 165),
            "accountId": column_config("Account", width=105), "expires": column_config("Expires", width=90),
            "dailyLimit": column_config("Daily limit", "number", 100, decimals=0)}, page_size=10, max_height=420,
            enableFilter="false")],
    ], "cards") + place([
        [grid("c3-payees", "Saved payees (live)", "payees", 0, 6, {
            "name": column_config("Payee", width=200), "iban": column_config("IBAN", width=235),
            "lastPaidAt": column_config("Last paid", "timestamp", 165),
            "createdOn": column_config("Saved", width=105)}, page_size=15, max_height=520),
         grid("c3-orders", "Standing orders (live)", "standing_orders", 0, 6, {
             "creditorName": column_config("Payee", width=180), "amount": column_config("Amount", "number", 100,
                                                                                        decimals=2),
             "currency": column_config("Cur.", width=80), "dayOfMonth": column_config("Day", "number", 65, decimals=0),
             "nextExecution": column_config("Next", width=105),
             "status": badge_column("Status", ["active", "paused"], 90), "accountId": column_config("Account",
                                                                                                    width=105)},
             page_size=15, max_height=520)],
    ], "payees") + place([
        [grid("c3-live-payments", "Latest payments (Ledger API, live)", "payments_live", 0, 12, PAYMENT_COLUMNS,
              page_size=10, max_height=420)],
        [grid("c3-history", "Payments of the history", "history", 0, 12, {
            "payment_id": column_config("Payment", width=130), "created_at": column_config("Created", "timestamp", 165),
            "status": badge_column("Status", ["executed", "rejected", "failed"], 120),
            "creditor_name": column_config("Payee", width=180), "amount": column_config("Amount", "number", 110,
                                                                                        decimals=2),
            "currency": column_config("Cur.", width=80), "channel": column_config("Channel", width=110),
            "risk_score": column_config("Risk", "number", 70, decimals=0),
            "payee_match": badge_column("Payee name", ["match", "close_match", "no_match", "unknown"], 130),
            "review_decision": badge_column("Review", ["approved", "rejected"], 95),
            "attempts": column_config("Attempts", "number", 85, decimals=0),
            "failure_reason": column_config("Failure", width=220)}, page_size=15, max_height=560)],
    ], "payments")
    profile = customer_strip("c3-profile")
    profile["content"] = ""
    profile["columnSpan"] = 12
    profile["properties"].update(variant="grid", density="comfortable")
    profile["properties"]["fields"] = as_json([
        {"field": "segment", "label": "Segment", "display": "badge"},
        {"field": "kycStatus", "label": "KYC", "display": "badge"},
        {"field": "riskRating", "label": "Risk rating", "display": "badge"},
        {"field": "totalBalanceEur", "label": "Balance EUR", "type": "number", "decimals": 2},
    ])
    title = heading("c3-title", "{{queries.customer.data[0].displayName || 'Customer 360'}}", 0, 12, "h1", "UserRound")
    head = row("c3-head", place([[title],
                                [text("c3-id", "Customer 360 · " + CHOSEN)],
                                [profile]]), columnFlow="rows", stackGap=6, visibleWhen=CHOSEN)
    accounts = widget("c3-account-list", "list", 0, 5, "Accounts · live", queryName="accounts",
                      titleTemplate="${accountId} · ${product}", subtitleTemplate="${iban} · ${status}",
                      valueTemplate="${availableBalance} ${currency}", showDividers="true")
    milestones = widget("c3-milestones", "recordtimeline", 0, 5, "Customer milestones", queryName="milestones",
                        density="compact", timeZone="UTC", milestones=as_json([
                            {"field": "onboarded", "label": "Customer since"},
                            {"field": "first_account", "label": "First account"},
                            {"field": "first_payee", "label": "First saved payee"},
                            {"field": "latest_booking", "label": "Latest payment booked in history"},
                        ]))
    network = graph("c3-network", "relationships", 7, 395,
                    {"Customer": ("person", TEAL), "Account": ("bank", NAVY), "Payee": ("wallet", BLUE)},
                    {"open": "#138c82", "executed": "#3576a0", "rejected": "#ad6814",
                     "failed": "#b63743", "blocked": "#b63743"},
                    focusNode=CHOSEN, densityDefault="compact", badgeKind="flag", sourceBadgeField="source_country", targetBadgeField="target_country",
                    nodeDetailFields=as_json([{"field": "source_status", "targetField": "target_status", "label": "Status"}]),
                    nodeActions=as_json([{"label": "Open Customer 360", "groups": ["Customer", "Account", "Payee"],
                                          "link": page_link(ids["Customer 360"], "customer_id", "customer_id")}]))
    network["content"] = "Accounts and recent saved payees"
    network["column"] = 5
    profile_body = row("c3-profile-body", [accounts, milestones, network], visibleWhen=CHOSEN)
    card_heading = row("c3-card-heading", [heading("c3-card-title", "Cards · live", level="h3", icon="CreditCard")],
                       visibleWhen=CHOSEN)
    cards = row("c3-card-list", [
        text("c3-card-number", "{{row.maskedNumber}} · {{row.cardType}}", 0, 4, "default"),
        text("c3-card-account", "{{row.accountId}} · expires {{row.expires}}", 4, 3),
        text("c3-card-status", "{{row.status}} {{row.frozenReason}}", 7, 3),
        *card_controls(),
    ], repeatQuery="cards", repeatKeyField="cardId", appearance="list-row",
        repeatEmptyText="No cards available", visibleWhen=CHOSEN)
    body = tabbed("c3-tabs", tabs, components, "accounts")
    body["visibleWhen"] = CHOSEN
    return page("Customer 360", [pick, head, profile_body, card_heading, cards, body], queries)


PAY_FIELDS = [
    {"name": "debtorAccountId", "label": "From account", "type": "select", "optionsQuery": "pay_accounts",
     "mandatory": True},
    {"name": "amount", "label": "Amount", "type": "number", "mandatory": True},
    {"name": "currency", "label": "Currency", "type": "select", "options": CURRENCIES, "default": "EUR",
     "mandatory": True},
    {"name": "remittance", "label": "Reference", "type": "text"}]


def pay_payee_action() -> dict:
    return {"id": "pay-payee", "label": "Pay this payee", "icon": "Send", "actionType": "workflow",
            "workflow": model.WORKFLOW_PAYMENT, "workflowFields": "beneficiaryId,name,iban",
            "requiresSelection": True, "multiSelectAllowed": False, "requestFields": as_json(PAY_FIELDS),
            "confirmationRequired": True,
            "confirmationMessage": "Send the payment? The Risk check API scores it first; a high score or a payee "
                                   "name that does not match waits for a second person.",
            "successMessage": "Done. Latest payments shows the result of the Ledger API."}


def payment_form():
    fields = [
        {"id": "debtorAccountId", "label": "Debit account", "type": "select", "required": True,
         "optionsQuery": "pay_accounts", "optionsValueField": "value", "optionsLabelField": "label"},
        {"id": "currency", "label": "Currency", "type": "select", "required": True,
         "defaultValue": "EUR", "options": [{"label": v, "value": v} for v in CURRENCIES]},
        {"id": "name", "label": "Payee name", "type": "text", "required": True, "maxLength": 70},
        {"id": "iban", "label": "IBAN", "type": "text", "required": True, "maxLength": 34},
        {"id": "amount", "label": "Amount", "type": "number", "required": True, "min": 0.01,
         "max": 1000000, "step": 0.01},
        {"id": "remittance", "label": "Reference", "type": "text", "maxLength": 140},
    ]
    return widget("pd-form", "formbuilder", 0, 7, "", schema=as_json({
        "title": "Send to a new payee", "submitLabel": "Assess and submit payment", "columns": 2,
        "workflowName": model.WORKFLOW_PAYMENT, "fields": fields,
        "refreshQueries": ["payments_live", "payment_result", "accounts", "assessments"],
    }))


def payment_desk(ds: dict, ids: dict) -> dict:
    pick, queries = picker(ds, ids["Payment desk"], "pd", "Payment desk", "Send")
    queries += [
        customer_query(),
        live("payees", "ledger.list-beneficiaries", {"customerId": CUSTOMER}, "Saved payees, live"),
        query("pay_accounts", ds["Accounts"], "SELECT account_id AS value, account_id || ' · ' || "
              "replace(product, '_', ' ') || ' · ' || currency AS label FROM banking.accounts "
              f"WHERE customer_id = '{CUSTOMER}' AND status = 'open' ORDER BY account_id", "Accounts to pay from"),
        live("accounts", "ledger.list-customer-accounts", {"customerId": CUSTOMER}, "Balances, live",
             refreshIntervalMs=15000),
        live("payments_live", "ledger.list-payments", {"customerId": CUSTOMER, "limit": "20"},
             "The customer's latest payments, live", refreshIntervalMs=15000),
        live("payment_result", "ledger.list-payments", {"customerId": CUSTOMER, "limit": "1"},
             "Latest booking for the selected customer", refreshIntervalMs=15000),
        live("assessments", "risk.list-assessments", {"limit": "20"},
             "Risk assessments made since the Risk check API started, live", refreshIntervalMs=15000),
        query("payee_check", ds["Bank customers"], """
              SELECT nullif('{{variables.payeeCheckResult.outcome}}', '') AS outcome,
                     nullif('{{variables.payeeCheckResult.registeredName}}', '') AS registered_name,
                     nullif('{{variables.payeeCheckResult.ibanValid}}', '') AS iban_valid
              WHERE '{{variables.payeeCheckResult.customerId}}' = '${param.customer_id}'
                AND '${param.customer_id}' <> ''
              """, "Latest preflight result for the selected customer"),

    ]
    for definition in queries:
        if definition["kind"] == "provider" and "customerId" in definition.get("params", {}):
            lazy(definition)
    payees = grid("pd-payees", "Saved payees (Ledger API, live)", "payees", 0, 7, {
        "name": column_config("Payee", width=210), "iban": column_config("IBAN", width=235),
        "lastPaidAt": column_config("Last paid", "timestamp", 165),
        "beneficiaryId": column_config("Payee id", width=100)}, page_size=10, max_height=420, enableFilter="false",
        showActionBar="true", actionButtons=[pay_payee_action()])
    approvals = widget("pd-approvals", "approvalpanel", 0, 5, "Waiting for a second person",
                       refreshSeconds=10, maxItems=8)
    result = widget("pd-result", "keyvalue", 0, 5, "Latest booking for this customer",
                    queryName="payment_result", emptyText="No payment booked",
                    fields=as_json([{"field": "paymentId", "label": "Payment"},
                                    {"field": "status", "label": "Status"},
                                    {"field": "creditorName", "label": "Payee"},
                                    {"field": "amount", "label": "Amount", "template": "${amount} ${currency}"},
                                    {"field": "reviewedBy", "label": "Released by"}]))
    preflight = widget("pd-preflight-form", "parameterform", 0, 7, "", mode="values",
                       label="Check a payee", stateName="payeeDetails", resetKey=CHOSEN, schema=as_json([
                           {"name": "iban", "label": "IBAN to check", "type": "string", "required": True, "maxLength": 34},
                           {"name": "name", "label": "Name to check", "type": "string", "required": True, "maxLength": 70},
                       ]))
    check = workflow_button("pd-run-check", "Run name check", model.WORKFLOW_PAYEE,
                            {"payeeDetails": "{{inputs.payeeDetails}}", "customerId": CHOSEN},
                            0, 7, "Search", "secondary", resultVariable="payeeCheckResult")
    check["properties"]["enabledWhen"] = "{{vars.payeeDetailsValid}}"
    check["properties"]["mainAction"]["showResultDialog"] = False
    check_result = widget("pd-check", "keyvalue", 7, 5, "Payee check result", queryName="payee_check",
                          emptyText="Run a name check to see the result",
                          fields=as_json([{"field": "outcome", "label": "Result"},
                                          {"field": "registered_name", "label": "Registered name"},
                                          {"field": "iban_valid", "label": "IBAN valid"}]))
    preflight_row = row("pd-preflight", [preflight, check, check_result], stackGap=8, visibleWhen=CHOSEN)
    steps = row("pd-work", [
        heading("pd-step-details", "Payment details", 0, 7, "h2", "Send"),
        payment_form(), payees,
        heading("pd-step-release", "Release and booking", 7, 5, "h2", "ShieldCheck"),
        text("pd-release-note", "Risk checks run on submission. Payments flagged for review wait for a second operator.", 7, 5),
        {**approvals, "column": 7}, {**result, "column": 7},
    ], stackGap=10, visibleWhen=CHOSEN)
    components = place([
        [grid("pd-accounts", "Balances (live)", "accounts", 0, 5, {k: ACCOUNT_COLUMNS[k] for k in (
            "accountId", "product", "currency", "availableBalance", "bookedBalance", "status")}, page_size=8,
            max_height=300, enableFilter="false", pagination="false"),
         grid("pd-payments", "Latest payments of this customer (live)", "payments_live", 0, 7,
              {k: PAYMENT_COLUMNS[k] for k in ("paymentId", "status", "createdAt", "creditorName", "amount",
                                                "currency", "riskBand", "reviewedBy", "channel")},
              page_size=8, max_height=300, enableFilter="false")],
        [grid("pd-assessments", "Risk assessments (Risk check API, live)", "assessments", 0, 12, {
            "assessmentId": column_config("Assessment", width=115),
            "assessedAt": column_config("When", "timestamp", 165),
            "band": badge_column("Band", ["low", "medium", "high"], 85),
            "score": column_config("Score", "number", 70, decimals=0),
            "payeeMatch": badge_column("Payee name", ["match", "close_match", "no_match", "unknown"], 130),
            "recommendation": badge_column("Recommendation", ["release", "review", "block"], 135),
            "creditorName": column_config("Payee", width=180),
            "amount": column_config("Amount", "number", 110, decimals=2), "currency": column_config("Cur.", width=80),
            "reasons": column_config("Reasons", width=360)}, page_size=8, max_height=360, enableFilter="false")],
    ])
    customer_context = record("pd-profile", "", "customer", 0, 12, [
        {"field": "displayName", "label": "Customer"},
        {"field": "customerId", "label": "Customer ID"},
        {"field": "kycStatus", "label": "KYC", "display": "badge"},
    ], variant="strip", density="compact")
    head = row("pd-head", [heading("pd-title", "Payment desk", level="h1", icon="Send"), customer_context],
               stackGap=8, visibleWhen=CHOSEN)
    body = row("pd-body", components, columnFlow="rows", stackGap=14, visibleWhen=CHOSEN)
    return page("Payment desk", [pick, head, preflight_row, steps, body], queries)
