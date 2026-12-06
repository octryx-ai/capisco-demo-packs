-- Schema banking: the history of the fictional bank, a copy of what the Ledger API starts from (seeded, synthetic).
-- load.py runs this file, then loads the CSV files of generate.py. Live changes made through the mock services stay
-- in the services; the analytics read this history.
CREATE SCHEMA IF NOT EXISTS banking;
SET search_path = banking;

DROP TABLE IF EXISTS service_calls, card_events, payments, transactions, standing_orders, beneficiaries, cards,
    accounts, customers, staff, fx_rates, generation CASCADE;

CREATE TABLE generation (key text PRIMARY KEY, value text NOT NULL);

CREATE TABLE customers (
    customer_id       text PRIMARY KEY,
    display_name      text NOT NULL,
    segment           text NOT NULL CHECK (segment IN ('retail', 'business')),
    kyc_status        text NOT NULL,
    risk_rating       text NOT NULL,
    customer_since    date NOT NULL,
    preferred_channel text NOT NULL,
    source            text NOT NULL DEFAULT 'synthetic'
);

CREATE TABLE accounts (
    account_id      text PRIMARY KEY,
    customer_id     text NOT NULL REFERENCES customers,
    iban            text NOT NULL UNIQUE,
    product         text NOT NULL,
    currency        text NOT NULL,
    status          text NOT NULL,
    opened_on       date NOT NULL,
    overdraft_limit numeric(14, 2) NOT NULL,
    opening_balance numeric(14, 2) NOT NULL,
    balance_end     numeric(14, 2) NOT NULL
);

CREATE TABLE cards (
    card_id           text PRIMARY KEY,
    account_id        text NOT NULL REFERENCES accounts,
    customer_id       text NOT NULL REFERENCES customers,
    card_type         text NOT NULL,
    masked_number     text NOT NULL CHECK (masked_number ~ '^\*\*\*\* [0-9]{4}$'),
    expires           text NOT NULL,
    daily_limit       numeric(12, 2) NOT NULL,
    status_end        text NOT NULL,
    frozen_reason_end text
);

CREATE TABLE beneficiaries (
    beneficiary_id text PRIMARY KEY,
    customer_id    text NOT NULL REFERENCES customers,
    name           text NOT NULL,
    iban           text NOT NULL,
    created_on     date NOT NULL,
    holder_name    text NOT NULL
);

CREATE TABLE standing_orders (
    standing_order_id text PRIMARY KEY,
    account_id        text NOT NULL REFERENCES accounts,
    beneficiary_id    text REFERENCES beneficiaries,
    creditor_name     text NOT NULL,
    creditor_iban     text NOT NULL,
    amount            numeric(14, 2) NOT NULL,
    currency          text NOT NULL,
    frequency         text NOT NULL,
    day_of_month      int NOT NULL,
    status            text NOT NULL
);

CREATE TABLE transactions (
    transaction_id    text PRIMARY KEY,
    account_id        text NOT NULL REFERENCES accounts,
    booked_at         timestamptz NOT NULL,
    amount            numeric(14, 2) NOT NULL,
    currency          text NOT NULL,
    kind              text NOT NULL,
    counterparty_name text,
    counterparty_iban text,
    description       text,
    payment_id        text
);
CREATE INDEX ON transactions (account_id, booked_at);

CREATE TABLE payments (
    payment_id        text PRIMARY KEY,
    account_id        text NOT NULL REFERENCES accounts,
    customer_id       text NOT NULL REFERENCES customers,
    creditor_name     text NOT NULL,
    creditor_iban     text NOT NULL,
    amount            numeric(14, 2) NOT NULL CHECK (amount > 0),
    currency          text NOT NULL,
    remittance        text,
    channel           text NOT NULL,
    beneficiary_id    text,
    standing_order_id text,
    created_at        timestamptz NOT NULL,
    executed_at       timestamptz,
    status            text NOT NULL CHECK (status IN ('executed', 'rejected', 'failed')),
    failure_reason    text,
    risk_score        int,
    risk_band         text,
    payee_match       text,
    review_required   boolean NOT NULL,
    review_decision   text,
    reviewed_by       text,
    reviewed_at       timestamptz,
    attempts          int NOT NULL,
    idempotency_key   text NOT NULL UNIQUE,
    source            text NOT NULL DEFAULT 'synthetic',
    -- A payment that needed a second person is executed only after an approval.
    CHECK (NOT review_required OR status <> 'executed' OR review_decision = 'approved')
);
CREATE INDEX ON payments (created_at);
CREATE INDEX ON payments (customer_id);

CREATE TABLE card_events (
    card_event_id serial PRIMARY KEY,
    card_id       text NOT NULL REFERENCES cards,
    customer_id   text NOT NULL REFERENCES customers,
    event         text NOT NULL CHECK (event IN ('freeze', 'unfreeze')),
    reason        text NOT NULL,
    channel       text NOT NULL,
    at            timestamptz NOT NULL
);

CREATE TABLE service_calls (
    call_id     bigint PRIMARY KEY,
    called_at   timestamptz NOT NULL,
    service     text NOT NULL,
    operation   text NOT NULL,
    method      text NOT NULL,
    http_status int NOT NULL,
    outcome     text NOT NULL,
    latency_ms  int NOT NULL,
    caller      text NOT NULL,
    attempt     int NOT NULL,
    payment_id  text,
    source      text NOT NULL DEFAULT 'synthetic'
);
CREATE INDEX ON service_calls (called_at);

CREATE TABLE staff (staff_id text PRIMARY KEY, name text NOT NULL, team text NOT NULL);
CREATE TABLE fx_rates (currency text PRIMARY KEY, rate_per_eur numeric(12, 6) NOT NULL, source text NOT NULL);
