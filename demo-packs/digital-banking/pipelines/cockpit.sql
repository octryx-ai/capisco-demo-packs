-- Views of the Banking cockpit, Customer 360 and the service call log (schema banking_cockpit).
-- "Now" is the end of the history (view clock); days are UTC dates. Amounts in other currencies are converted with
-- the pack's synthetic demo rates (banking.fx_rates). Re-running drops and recreates the views, keeps the schema
-- (and with it the reader's default grants). The history does not change after loading, so the four views every
-- page needs at once are materialized.
CREATE SCHEMA IF NOT EXISTS banking_cockpit;
SET search_path = banking_cockpit, banking;

-- Drops every view of the schema, plain or materialized, so a rerun also removes views this file no longer has.
DO $$
DECLARE r record;
BEGIN
    FOR r IN SELECT c.relname, c.relkind FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
             WHERE n.nspname = 'banking_cockpit' AND c.relkind IN ('v', 'm') LOOP
        EXECUTE format('DROP %s IF EXISTS banking_cockpit.%I CASCADE',
                       CASE r.relkind WHEN 'm' THEN 'MATERIALIZED VIEW' ELSE 'VIEW' END, r.relname);
    END LOOP;
END $$;

CREATE VIEW clock AS
SELECT g.value::timestamptz AS as_of, (g.value::timestamptz AT TIME ZONE 'UTC')::date AS last_day,
       s.value::timestamptz AS history_start
FROM banking.generation g, banking.generation s WHERE g.key = 'as_of' AND s.key = 'history_start';

-- End-of-day balance of every account on every day of the history.
CREATE MATERIALIZED VIEW balance_days AS
WITH days AS (
    SELECT d::date AS day FROM clock c,
           generate_series((c.history_start AT TIME ZONE 'UTC')::date, c.last_day, interval '1 day') d
), moves AS (
    SELECT account_id, (booked_at AT TIME ZONE 'UTC')::date AS day, sum(amount) AS amount
    FROM banking.transactions GROUP BY 1, 2
)
SELECT a.account_id, a.customer_id, a.product, a.currency, d.day,
       (a.opening_balance + coalesce(sum(m.amount) OVER (PARTITION BY a.account_id ORDER BY d.day), 0))::numeric(14, 2)
           AS balance,
       round((a.opening_balance + coalesce(sum(m.amount) OVER (PARTITION BY a.account_id ORDER BY d.day), 0))
             / f.rate_per_eur, 2)::float8 AS balance_eur
FROM banking.accounts a
CROSS JOIN days d
JOIN banking.fx_rates f ON f.currency = a.currency
LEFT JOIN moves m ON m.account_id = a.account_id AND m.day = d.day;
CREATE INDEX ON balance_days (customer_id, day);

CREATE MATERIALIZED VIEW deposits_daily AS
SELECT day, round(sum(balance_eur)::numeric, 2)::float8 AS deposits_eur,
       round(sum(balance_eur) FILTER (WHERE product = 'current')::numeric, 2)::float8 AS current_eur,
       round(sum(balance_eur) FILTER (WHERE product = 'business_current')::numeric, 2)::float8 AS business_eur,
       round(sum(balance_eur) FILTER (WHERE product = 'savings')::numeric, 2)::float8 AS savings_eur
FROM balance_days GROUP BY day;

CREATE VIEW deposits_by_product AS
SELECT a.product, a.currency, count(*)::int AS accounts, round(sum(a.balance_end / f.rate_per_eur), 2)::float8 AS balance_eur
FROM banking.accounts a JOIN banking.fx_rates f USING (currency) GROUP BY 1, 2;

CREATE VIEW payments_daily AS
SELECT (p.created_at AT TIME ZONE 'UTC')::date AS day,
       count(*) FILTER (WHERE status = 'executed')::int AS executed,
       count(*) FILTER (WHERE status = 'rejected')::int AS rejected,
       count(*) FILTER (WHERE status = 'failed')::int AS failed,
       round(coalesce(sum(amount / f.rate_per_eur) FILTER (WHERE status = 'executed'), 0), 2)::float8 AS volume_eur,
       count(*) FILTER (WHERE review_required)::int AS reviewed,
       count(*) FILTER (WHERE attempts > 1)::int AS retried
FROM banking.payments p JOIN banking.fx_rates f USING (currency) GROUP BY 1;

CREATE VIEW payments_by_channel AS
SELECT (created_at AT TIME ZONE 'UTC')::date AS day, channel, count(*)::int AS payments
FROM banking.payments GROUP BY 1, 2;

CREATE VIEW risk_histogram AS
SELECT (created_at AT TIME ZONE 'UTC')::date AS day, risk_score, risk_band, payee_match
FROM banking.payments WHERE risk_score IS NOT NULL;

-- Payments checked by the risk service -> needing a second person -> approved -> executed (per day).
CREATE VIEW review_funnel AS
SELECT (created_at AT TIME ZONE 'UTC')::date AS day,
       count(*) FILTER (WHERE risk_score IS NOT NULL)::int AS assessed,
       count(*) FILTER (WHERE review_required)::int AS review_needed,
       count(*) FILTER (WHERE review_decision = 'approved')::int AS approved,
       count(*) FILTER (WHERE review_required AND status = 'executed')::int AS executed
FROM banking.payments GROUP BY 1;

CREATE VIEW review_decisions AS
SELECT payment_id, (reviewed_at AT TIME ZONE 'UTC')::date AS day, reviewed_by, review_decision, risk_band, payee_match,
       round(extract(epoch FROM reviewed_at - created_at) / 60.0)::int AS minutes_to_decide, amount::float8, currency
FROM banking.payments WHERE review_required;

CREATE VIEW payment_attempts AS
SELECT (created_at AT TIME ZONE 'UTC')::date AS day, attempts, status, count(*)::int AS payments
FROM banking.payments WHERE channel <> 'standing_order' GROUP BY 1, 2, 3;

CREATE VIEW service_days AS
SELECT (called_at AT TIME ZONE 'UTC')::date AS day, service, count(*)::int AS calls,
       count(*) FILTER (WHERE outcome IN ('server_error', 'timeout', 'rate_limited'))::int AS failed,
       round(count(*) FILTER (WHERE outcome IN ('server_error', 'timeout', 'rate_limited'))::numeric
             / count(*), 4)::float8 AS error_rate,
       percentile_disc(0.5) WITHIN GROUP (ORDER BY latency_ms)::int AS p50_ms,
       percentile_disc(0.95) WITHIN GROUP (ORDER BY latency_ms)::int AS p95_ms
FROM banking.service_calls GROUP BY 1, 2;

CREATE VIEW service_hours AS
SELECT date_trunc('hour', called_at) AS hour, service, count(*)::int AS calls,
       count(*) FILTER (WHERE outcome IN ('server_error', 'timeout', 'rate_limited'))::int AS failed,
       percentile_disc(0.95) WITHIN GROUP (ORDER BY latency_ms)::int AS p95_ms
FROM banking.service_calls GROUP BY 1, 2;

CREATE VIEW service_outcomes AS
SELECT service, outcome, (called_at AT TIME ZONE 'UTC')::date AS day, count(*)::int AS calls
FROM banking.service_calls GROUP BY 1, 2, 3;

CREATE VIEW operation_summary AS
SELECT s.service, s.operation, count(*)::int AS calls_28d,
       count(*) FILTER (WHERE outcome IN ('server_error', 'timeout', 'rate_limited'))::int AS failed_28d,
       round(count(*) FILTER (WHERE outcome IN ('server_error', 'timeout', 'rate_limited'))::numeric / count(*), 4)::float8
           AS error_rate_28d,
       percentile_disc(0.5) WITHIN GROUP (ORDER BY latency_ms)::int AS p50_ms,
       percentile_disc(0.95) WITHIN GROUP (ORDER BY latency_ms)::int AS p95_ms,
       count(*) FILTER (WHERE called_at > c.as_of - interval '7 days')::int AS calls_7d,
       count(*) FILTER (WHERE called_at > c.as_of - interval '7 days'
                        AND outcome IN ('server_error', 'timeout', 'rate_limited'))::int AS failed_7d,
       max(called_at) FILTER (WHERE outcome IN ('server_error', 'timeout', 'rate_limited')) AS last_failure_at
FROM banking.service_calls s CROSS JOIN clock c GROUP BY 1, 2;

-- Hours in which at least 5 % of a service's calls failed or p95 latency passed 1 s.
CREATE VIEW incident_hours AS
SELECT hour, service, calls, failed, p95_ms,
       CASE WHEN failed::numeric / calls >= 0.05 THEN 'failures' ELSE 'slow' END AS kind
FROM service_hours WHERE failed::numeric / calls >= 0.05 OR p95_ms > 1000;

-- Every call of the last 7 days that failed or took over 300 ms, plus every 20th other call: enough for a latency
-- histogram without shipping all rows to the browser.
CREATE VIEW latency_sample AS
SELECT s.service, s.operation, s.latency_ms, s.outcome, s.called_at
FROM banking.service_calls s CROSS JOIN clock c
WHERE s.called_at > c.as_of - interval '7 days' AND (s.latency_ms > 300 OR s.outcome <> 'ok' OR s.call_id % 20 = 0);

CREATE MATERIALIZED VIEW kpi_days AS
WITH c AS (SELECT * FROM clock),
pay AS (SELECT * FROM payments_daily),
svc AS (
    SELECT (called_at AT TIME ZONE 'UTC')::date AS day, latency_ms,
           outcome IN ('server_error', 'timeout', 'rate_limited') AS failed
    FROM banking.service_calls
),
svc_day AS (
    SELECT day, count(*) FILTER (WHERE failed)::int AS failed_calls_day,
           percentile_disc(0.95) WITHIN GROUP (ORDER BY latency_ms)::int AS p95_day
    FROM svc GROUP BY day
),
frozen AS (
    SELECT d.day, (SELECT count(*) FROM (
               SELECT DISTINCT ON (card_id) card_id, event FROM banking.card_events
               WHERE (at AT TIME ZONE 'UTC')::date <= d.day ORDER BY card_id, at DESC) last
           WHERE last.event = 'freeze')::int AS frozen_day
    FROM (SELECT DISTINCT day FROM pay) d
),
weeks AS (
    SELECT sum(p.executed) FILTER (WHERE p.day > c.last_day - 7)::int AS payments_7d,
           sum(p.executed) FILTER (WHERE p.day <= c.last_day - 7 AND p.day > c.last_day - 14)::int AS payments_prev_7d,
           sum(p.volume_eur) FILTER (WHERE p.day > c.last_day - 7)::float8 AS volume_7d,
           sum(p.volume_eur) FILTER (WHERE p.day <= c.last_day - 7 AND p.day > c.last_day - 14)::float8 AS volume_prev_7d,
           sum(p.reviewed) FILTER (WHERE p.day > c.last_day - 7)::int AS reviews_7d,
           sum(p.reviewed) FILTER (WHERE p.day <= c.last_day - 7 AND p.day > c.last_day - 14)::int AS reviews_prev_7d
    FROM pay p, c
),
svc_weeks AS (
    SELECT count(*) FILTER (WHERE failed AND s.day > c.last_day - 7)::int AS failed_calls_7d,
           count(*) FILTER (WHERE failed AND s.day <= c.last_day - 7 AND s.day > c.last_day - 14)::int
               AS failed_calls_prev_7d,
           percentile_disc(0.95) WITHIN GROUP (ORDER BY latency_ms) FILTER (WHERE s.day > c.last_day - 7)::int AS p95_7d,
           percentile_disc(0.95) WITHIN GROUP (ORDER BY latency_ms)
               FILTER (WHERE s.day <= c.last_day - 7 AND s.day > c.last_day - 14)::int AS p95_prev_7d
    FROM svc s, c
)
SELECT p.day, dd.deposits_eur AS deposits_day, p.executed AS payments_day, p.volume_eur AS volume_day,
       p.reviewed AS reviews_day, coalesce(s.failed_calls_day, 0) AS failed_calls_day, s.p95_day,
       f.frozen_day,
       (SELECT deposits_eur FROM deposits_daily WHERE day = c.last_day) AS deposits_now,
       (SELECT deposits_eur FROM deposits_daily WHERE day = c.last_day - 7) AS deposits_week_ago,
       (SELECT frozen_day FROM frozen WHERE day = c.last_day) AS frozen_now,
       (SELECT frozen_day FROM frozen WHERE day = c.last_day - 7) AS frozen_week_ago,
       w.*, sw.*
FROM pay p CROSS JOIN c CROSS JOIN weeks w CROSS JOIN svc_weeks sw
JOIN deposits_daily dd ON dd.day = p.day
LEFT JOIN svc_day s ON s.day = p.day
LEFT JOIN frozen f ON f.day = p.day
WHERE p.day > c.last_day - 12;

CREATE VIEW cards_by_status AS
SELECT card_type, status_end AS status, count(*)::int AS cards FROM banking.cards GROUP BY 1, 2;

CREATE VIEW card_events_daily AS
SELECT (at AT TIME ZONE 'UTC')::date AS day, count(*) FILTER (WHERE event = 'freeze')::int AS freezes,
       count(*) FILTER (WHERE event = 'unfreeze')::int AS unfreezes
FROM banking.card_events GROUP BY 1;

CREATE VIEW freeze_reasons AS
SELECT reason, channel, count(*)::int AS freezes FROM banking.card_events WHERE event = 'freeze' GROUP BY 1, 2;

CREATE VIEW card_event_log AS
SELECT e.at, e.card_id, k.masked_number, k.card_type, e.customer_id, c.display_name, e.event, e.reason, e.channel,
       k.status_end AS status_now
FROM banking.card_events e JOIN banking.cards k USING (card_id) JOIN banking.customers c ON c.customer_id = e.customer_id;

CREATE VIEW customer_summary AS
SELECT c.customer_id, c.display_name, c.segment, c.kyc_status, c.risk_rating, c.customer_since, c.preferred_channel,
       (SELECT count(*) FROM banking.accounts a WHERE a.customer_id = c.customer_id)::int AS accounts,
       (SELECT round(sum(a.balance_end / f.rate_per_eur), 2) FROM banking.accounts a JOIN banking.fx_rates f USING (currency)
        WHERE a.customer_id = c.customer_id)::float8 AS deposits_eur,
       (SELECT count(*) FROM banking.cards k WHERE k.customer_id = c.customer_id)::int AS cards,
       (SELECT count(*) FROM banking.cards k WHERE k.customer_id = c.customer_id AND k.status_end = 'frozen')::int
           AS frozen_cards,
       (SELECT count(*) FROM banking.payments p WHERE p.customer_id = c.customer_id)::int AS payments_91d,
       (SELECT count(*) FROM banking.payments p WHERE p.customer_id = c.customer_id AND p.review_required)::int
           AS reviewed_payments,
       (SELECT max(created_at) FROM banking.payments p WHERE p.customer_id = c.customer_id) AS last_payment_at
FROM banking.customers c;

CREATE MATERIALIZED VIEW customer_days AS
SELECT b.customer_id, b.day, round(sum(b.balance_eur)::numeric, 2)::float8 AS balance_eur,
       coalesce((SELECT round(sum(p.amount / f.rate_per_eur), 2) FROM banking.payments p
                 JOIN banking.fx_rates f USING (currency)
                 WHERE p.customer_id = b.customer_id AND p.status = 'executed'
                   AND (p.created_at AT TIME ZONE 'UTC')::date = b.day), 0)::float8 AS paid_out_eur
FROM balance_days b GROUP BY b.customer_id, b.day;

CREATE VIEW payment_log AS
SELECT p.payment_id, p.created_at, p.executed_at, p.customer_id, c.display_name, p.account_id, p.creditor_name,
       p.creditor_iban, p.amount::float8, p.currency, p.channel, p.status, p.failure_reason, p.risk_score, p.risk_band,
       p.payee_match, p.review_required, p.review_decision, p.reviewed_by, p.attempts
FROM banking.payments p JOIN banking.customers c USING (customer_id);

CREATE VIEW call_log AS
SELECT call_id, called_at, service, operation, method, http_status, outcome, latency_ms, caller, attempt, payment_id
FROM banking.service_calls;
