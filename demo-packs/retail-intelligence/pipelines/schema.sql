-- Schema retail: invoice lines of Online Retail II (or the synthetic fallback), reference tables derived from them,
-- the pack's synthetic operations (stock, replenishment, campaigns, refunds) and the rule results.
-- Idempotent: load.py runs it before every load. All times are stored as timestamptz in UTC.
CREATE SCHEMA IF NOT EXISTS retail;
SET search_path TO retail;

CREATE TABLE IF NOT EXISTS countries (
    country text PRIMARY KEY,
    iso2 text,
    region text NOT NULL CHECK (region IN ('United Kingdom', 'Europe', 'Rest of world', 'Unknown')),
    is_home boolean NOT NULL,
    source text NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    stock_code text PRIMARY KEY,
    description text,
    category text NOT NULL,
    line_kind text NOT NULL,
    list_price numeric,
    first_sold timestamptz,
    last_sold timestamptz,
    source text NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    customer_id text PRIMARY KEY,
    country text NOT NULL REFERENCES countries,
    first_seen timestamptz NOT NULL,
    source text NOT NULL
);

CREATE TABLE IF NOT EXISTS order_lines (
    line_id text PRIMARY KEY,
    invoice_no text NOT NULL,
    line_no integer NOT NULL,
    invoice_kind text NOT NULL CHECK (invoice_kind IN ('sale', 'cancellation', 'adjustment')),
    stock_code text NOT NULL REFERENCES products,
    description text,
    quantity integer NOT NULL,
    unit_price numeric NOT NULL,
    invoiced_at timestamptz NOT NULL,
    customer_id text REFERENCES customers,
    country text NOT NULL REFERENCES countries,
    line_kind text NOT NULL,
    source text NOT NULL
);
CREATE INDEX IF NOT EXISTS order_lines_invoice ON order_lines (invoice_no);
CREATE INDEX IF NOT EXISTS order_lines_customer ON order_lines (customer_id);
CREATE INDEX IF NOT EXISTS order_lines_product ON order_lines (stock_code);
CREATE INDEX IF NOT EXISTS order_lines_time ON order_lines (invoiced_at);

-- Synthetic operations (pipelines/stock_simulation.py, campaigns.py, refunds.py; seed 42).
CREATE TABLE IF NOT EXISTS warehouses (
    warehouse_id text PRIMARY KEY,
    name text NOT NULL,
    role text NOT NULL,
    country_iso2 text NOT NULL,
    serves text NOT NULL,
    source text NOT NULL
);

CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id text PRIMARY KEY,
    name text NOT NULL,
    lead_time_days integer NOT NULL,
    reliability numeric NOT NULL,
    source text NOT NULL
);

CREATE TABLE IF NOT EXISTS stock_levels (
    warehouse_id text NOT NULL REFERENCES warehouses,
    stock_code text NOT NULL REFERENCES products,
    week_start date NOT NULL,
    opening_units integer NOT NULL,
    demand_units integer NOT NULL,
    received_units integer NOT NULL,
    closing_units integer NOT NULL,
    backorder_units integer NOT NULL,
    stockout_days integer NOT NULL,
    forecast_daily_units numeric NOT NULL,
    reorder_point integer NOT NULL,
    source text NOT NULL,
    PRIMARY KEY (warehouse_id, stock_code, week_start)
);

CREATE TABLE IF NOT EXISTS replenishment_orders (
    po_id text PRIMARY KEY,
    warehouse_id text NOT NULL REFERENCES warehouses,
    stock_code text NOT NULL REFERENCES products,
    supplier_id text NOT NULL REFERENCES suppliers,
    ordered_on date NOT NULL,
    expected_on date NOT NULL,
    received_on date,
    units integer NOT NULL,
    status text NOT NULL CHECK (status IN ('received', 'open', 'late')),
    source text NOT NULL
);

CREATE TABLE IF NOT EXISTS campaigns (
    campaign_id text PRIMARY KEY,
    name text NOT NULL,
    channel text NOT NULL,
    starts_on date NOT NULL,
    ends_on date NOT NULL,
    target_region text NOT NULL,
    target_segment text NOT NULL,
    budget numeric NOT NULL,
    source text NOT NULL
);

CREATE TABLE IF NOT EXISTS staff (
    person_id text PRIMARY KEY,
    name text NOT NULL,
    role text NOT NULL,
    team text NOT NULL,
    is_fictional boolean NOT NULL,
    source text NOT NULL
);

-- One refund request per cancellation invoice (rule refund-per-cancellation/v1). The approval workflow may change
-- only status and approver; a request leaves 'requested' only through a decision.
CREATE TABLE IF NOT EXISTS refund_requests (
    refund_id text PRIMARY KEY,
    invoice_no text NOT NULL UNIQUE,
    customer_id text NOT NULL REFERENCES customers,
    country text NOT NULL REFERENCES countries,
    requested_at timestamptz NOT NULL,
    amount numeric(12, 2) NOT NULL CHECK (amount > 0),
    lines integer NOT NULL,
    units integer NOT NULL,
    reason text NOT NULL,
    channel text NOT NULL,
    policy text NOT NULL CHECK (policy IN ('auto', 'manual')),
    status text NOT NULL CHECK (status IN ('requested', 'approved', 'rejected', 'refunded')),
    approver text,
    refunded_at timestamptz,
    source text NOT NULL,
    CHECK (status NOT IN ('approved', 'refunded') OR approver IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS refund_requests_customer ON refund_requests (customer_id);

CREATE TABLE IF NOT EXISTS refund_decisions (
    refund_id text PRIMARY KEY REFERENCES refund_requests,
    decision text NOT NULL CHECK (decision IN ('approved', 'rejected')),
    decided_by text NOT NULL REFERENCES staff,
    decided_at timestamptz NOT NULL,
    lead_hours numeric NOT NULL,
    note text NOT NULL,
    source text NOT NULL
);

-- Rule results (rules/evaluate.py): one row per weekly evaluation that hit, folded into alerts.
CREATE TABLE IF NOT EXISTS rule_hits (
    hit_id text PRIMARY KEY,
    rule_id text NOT NULL,
    rule_version text NOT NULL,
    ruleset_version text NOT NULL,
    subject_kind text NOT NULL CHECK (subject_kind IN ('product', 'customer')),
    subject_id text NOT NULL,
    as_of timestamptz NOT NULL,
    value numeric NOT NULL,
    threshold numeric NOT NULL,
    severity text NOT NULL CHECK (severity IN ('high', 'medium')),
    evidence jsonb NOT NULL,
    alert_id text
);

CREATE TABLE IF NOT EXISTS alerts (
    alert_id text PRIMARY KEY,
    rule_id text NOT NULL,
    rule_version text NOT NULL,
    title text NOT NULL,
    subject_kind text NOT NULL,
    subject_id text NOT NULL,
    subject_label text NOT NULL,
    severity text NOT NULL,
    status text NOT NULL CHECK (status IN ('open', 'closed')),
    first_seen timestamptz NOT NULL,
    last_seen timestamptz NOT NULL,
    hit_count integer NOT NULL,
    peak_value numeric NOT NULL,
    evidence jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS alerts_subject ON alerts (subject_kind, subject_id);
