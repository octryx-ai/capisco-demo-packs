-- Summaries for the Capisco pages in schema retail_cockpit, after the marts and the rules (make cockpit).
-- Tables are rebuilt on every run; the views read through to them. Days are UTC dates; "now" is clock.as_of.
SET TIME ZONE 'UTC';
SET search_path TO retail_cockpit, retail;

DROP VIEW IF EXISTS customer_timeline, refund_queue, stock_now;
DROP TABLE IF EXISTS customer_summary, segment_reference, product_summary, campaign_results CASCADE;

CREATE TABLE customer_summary AS
WITH backs AS (
    SELECT customer_id, sum(amount) AS returned_amount, sum(amount) FILTER (WHERE invoiced_at > (SELECT as_of FROM clock)
           - interval '365 days') AS returned_365
    FROM return_lines WHERE customer_id IS NOT NULL GROUP BY customer_id
), asks AS (
    SELECT customer_id, count(*) AS refund_requests, count(*) FILTER (WHERE status = 'requested') AS open_refunds,
           sum(amount) AS refund_amount
    FROM retail.refund_requests GROUP BY customer_id
), flags AS (
    SELECT subject_id AS customer_id, count(*) AS open_alerts,
           bool_or(rule_id = 'RTL-CHURN-HIGH-VALUE') AS churn_risk, bool_or(rule_id = 'RTL-REFUND-REPEAT') AS refund_flag
    FROM retail.alerts WHERE subject_kind = 'customer' AND status = 'open' GROUP BY subject_id
), units AS (SELECT customer_id, sum(units) AS units FROM orders WHERE customer_id IS NOT NULL GROUP BY customer_id),
favourite AS (
    SELECT DISTINCT ON (o.customer_id) o.customer_id, c.category AS top_category
    FROM orders o JOIN order_categories c USING (invoice_no) WHERE o.customer_id IS NOT NULL
    GROUP BY o.customer_id, c.category ORDER BY o.customer_id, sum(c.revenue) DESC, c.category
)
SELECT r.customer_id, 'Customer ' || r.customer_id AS customer_label, c.country, k.iso2, k.region, r.segment,
       r.rfm_code, r.r_score, r.f_score, r.m_score, r.first_order_at, r.last_order_at, r.recency_days,
       r.orders, r.revenue, r.orders_365, r.revenue_365, round(r.revenue / r.orders, 2) AS aov,
       round(u.units::numeric / r.orders, 1) AS units_per_order, round(r.median_gap_days::numeric, 1) AS median_gap_days,
       (r.last_order_at + make_interval(days => coalesce(r.median_gap_days, 30)::int))::date AS next_order_due,
       round(100 * coalesce(b.returned_365, 0) / nullif(r.revenue_365, 0), 1) AS return_rate_pct,
       round(coalesce(b.returned_amount, 0), 2) AS returned_amount, coalesce(a.refund_requests, 0)::int AS refund_requests,
       coalesce(a.open_refunds, 0)::int AS open_refunds, coalesce(f.open_alerts, 0)::int AS open_alerts,
       coalesce(f.churn_risk, false) AS churn_risk, coalesce(f.refund_flag, false) AS refund_flag, v.top_category
FROM customer_rfm r JOIN retail.customers c USING (customer_id) JOIN retail.countries k ON k.country = c.country
JOIN units u USING (customer_id) LEFT JOIN backs b USING (customer_id) LEFT JOIN asks a USING (customer_id)
LEFT JOIN flags f USING (customer_id) LEFT JOIN favourite v USING (customer_id);
CREATE UNIQUE INDEX ON customer_summary (customer_id);

CREATE TABLE segment_reference AS
SELECT segment, count(*)::int AS customers, round(avg(revenue_365), 2) AS revenue_365, round(avg(orders_365), 1)
       AS orders_365, round(avg(aov), 2) AS aov, round(avg(units_per_order), 1) AS units_per_order,
       round(avg(recency_days), 0) AS recency_days, round(avg(coalesce(return_rate_pct, 0)), 1) AS return_rate_pct,
       round(sum(revenue_365), 2) AS segment_revenue_365
FROM customer_summary GROUP BY segment;

CREATE TABLE product_summary AS
WITH c AS (SELECT as_of, date_trunc('week', as_of)::date AS week FROM clock), recent AS (
    SELECT w.stock_code, sum(w.revenue) AS revenue_365, sum(w.units_sold) AS units_365, sum(w.orders) AS orders_365,
           sum(w.units_returned) AS returned_365, sum(w.revenue - w.returned_amount) AS net_revenue_365,
           sum(w.revenue) FILTER (WHERE w.week > c.week - 28) AS revenue_28,
           sum(w.revenue) FILTER (WHERE w.week <= c.week - 28 AND w.week > c.week - 56) AS revenue_prev_28
    FROM product_week w CROSS JOIN c WHERE w.week > c.week - 364 GROUP BY w.stock_code
), buyers AS (
    SELECT l.stock_code, count(DISTINCT l.customer_id) AS customers_365 FROM retail.order_lines l CROSS JOIN c
    WHERE l.invoice_kind = 'sale' AND l.line_kind = 'product' AND l.quantity > 0 AND l.invoiced_at > c.as_of - interval '365 days'
    GROUP BY l.stock_code
), stock AS (
    SELECT s.stock_code, sum(s.closing_units) AS stock_units, sum(s.forecast_daily_units) AS forecast_daily,
           sum(s.backorder_units) AS backorder_units
    FROM retail.stock_levels s CROSS JOIN c WHERE s.week_start = c.week GROUP BY s.stock_code
), outs AS (
    SELECT s.stock_code, sum(s.stockout_days) AS stockout_days_28 FROM retail.stock_levels s CROSS JOIN c
    WHERE s.week_start > c.week - 28 GROUP BY s.stock_code
), pos AS (SELECT stock_code, count(*) AS open_orders FROM retail.replenishment_orders WHERE status <> 'received'
           GROUP BY stock_code),
flags AS (SELECT subject_id AS stock_code, count(*) AS open_alerts FROM retail.alerts
          WHERE subject_kind = 'product' AND status = 'open' GROUP BY subject_id)
SELECT p.stock_code, coalesce(p.description, p.stock_code) AS description, p.category, p.list_price, p.first_sold,
       p.last_sold, round(coalesce(r.revenue_365, 0), 2) AS revenue_365, coalesce(r.units_365, 0)::int AS units_365,
       coalesce(r.orders_365, 0)::int AS orders_365, coalesce(b.customers_365, 0)::int AS customers_365,
       round(100.0 * coalesce(r.returned_365, 0) / nullif(r.units_365, 0), 1) AS return_rate_pct,
       round(coalesce(r.net_revenue_365, 0), 2) AS net_revenue_365, round(coalesce(r.revenue_28, 0), 2) AS revenue_28,
       round(100 * (r.revenue_28 - r.revenue_prev_28) / nullif(r.revenue_prev_28, 0), 1) AS change_28_pct,
       rank() OVER (ORDER BY coalesce(r.net_revenue_365, 0) DESC)::int AS revenue_rank,
       s.stock_units, round(s.forecast_daily, 1) AS forecast_daily_units,
       round(s.stock_units / nullif(s.forecast_daily, 0), 0) AS cover_days, s.backorder_units,
       coalesce(o.stockout_days_28, 0)::int AS stockout_days_28, coalesce(q.open_orders, 0)::int AS open_replenishments,
       coalesce(f.open_alerts, 0)::int AS open_alerts, s.stock_code IS NOT NULL AS stock_tracked
FROM retail.products p LEFT JOIN recent r USING (stock_code) LEFT JOIN buyers b USING (stock_code)
LEFT JOIN stock s USING (stock_code) LEFT JOIN outs o USING (stock_code) LEFT JOIN pos q USING (stock_code)
LEFT JOIN flags f USING (stock_code)
WHERE p.line_kind = 'product';
CREATE UNIQUE INDEX ON product_summary (stock_code);

-- Invented campaigns against real revenue: the window's daily revenue in the target against the 28 days before.
CREATE TABLE campaign_results AS
WITH targeted AS (
    SELECT m.campaign_id, o.invoiced_at, o.day, o.revenue, o.customer_id
    FROM retail.campaigns m JOIN orders o
      ON o.day BETWEEN m.starts_on - 28 AND m.ends_on AND (m.target_region = 'all' OR o.region = m.target_region)
    WHERE m.target_segment = 'all'
       OR (m.target_segment = 'loyal' AND (SELECT count(*) FROM orders p WHERE p.customer_id = o.customer_id
                                           AND p.day < m.starts_on) >= 5)
       OR (m.target_segment = 'lapsed' AND NOT EXISTS (SELECT 1 FROM orders p WHERE p.customer_id = o.customer_id
                                                        AND p.day BETWEEN m.starts_on - 90 AND m.starts_on - 1)
           AND EXISTS (SELECT 1 FROM orders p WHERE p.customer_id = o.customer_id AND p.day < m.starts_on - 90))
)
SELECT m.campaign_id, m.name, m.channel, m.starts_on, m.ends_on, m.target_region, m.target_segment, m.budget,
       (m.ends_on - m.starts_on + 1) AS days,
       count(*) FILTER (WHERE t.day >= m.starts_on)::int AS orders,
       count(DISTINCT t.customer_id) FILTER (WHERE t.day >= m.starts_on)::int AS customers,
       round(coalesce(sum(t.revenue) FILTER (WHERE t.day >= m.starts_on), 0), 2) AS revenue,
       round(coalesce(sum(t.revenue) FILTER (WHERE t.day < m.starts_on), 0) / 28 * (m.ends_on - m.starts_on + 1), 2)
           AS baseline_revenue,
       round(100 * (coalesce(sum(t.revenue) FILTER (WHERE t.day >= m.starts_on), 0)
                    / nullif(coalesce(sum(t.revenue) FILTER (WHERE t.day < m.starts_on), 0) / 28
                             * (m.ends_on - m.starts_on + 1), 0) - 1), 1) AS uplift_pct
FROM retail.campaigns m LEFT JOIN targeted t USING (campaign_id)
GROUP BY m.campaign_id, m.name, m.channel, m.starts_on, m.ends_on, m.target_region, m.target_segment, m.budget;

-- Refund requests with what the queue needs to decide: customer segment, flags and the goods involved.
CREATE VIEW refund_queue AS
SELECT q.refund_id, q.invoice_no, q.customer_id, q.country, q.requested_at, q.amount, q.lines, q.units, q.reason,
       q.channel, q.policy, q.status, q.approver, q.refunded_at, s.segment, s.revenue_365, s.return_rate_pct,
       s.refund_requests AS customer_refunds, s.refund_flag,
       CASE WHEN s.refund_flag THEN 'repeat refunds' WHEN q.amount >= 500 THEN 'large amount' ELSE '' END AS flag,
       (SELECT c.as_of_day FROM clock c) - q.requested_at::date AS age_days,
       d.decided_by, p.name AS decided_by_name, d.decided_at, d.lead_hours
FROM retail.refund_requests q LEFT JOIN customer_summary s USING (customer_id)
LEFT JOIN retail.refund_decisions d USING (refund_id) LEFT JOIN retail.staff p ON p.person_id = d.decided_by;

-- Everything that happened with one customer: orders, refund requests, campaigns aimed at them, alerts.
CREATE VIEW customer_timeline AS
SELECT o.customer_id, o.invoiced_at AS started_at, NULL::timestamptz AS ended_at, o.invoice_no AS ref_id, 'Order' AS lane,
       'Order ' || o.invoice_no AS title, to_char(o.revenue, 'FM999G999D00') || ' GBP, ' || o.lines || ' lines' AS detail,
       CASE WHEN o.customer_order_no = 1 THEN 'good' ELSE 'info' END AS tone
FROM orders o WHERE o.customer_id IS NOT NULL
UNION ALL
SELECT q.customer_id, q.requested_at, NULL, q.refund_id, 'Refund', 'Refund ' || q.refund_id || ' ' || q.status,
       q.amount || ' GBP, ' || q.reason,
       CASE q.status WHEN 'rejected' THEN 'critical' WHEN 'requested' THEN 'warning' ELSE 'info' END
FROM retail.refund_requests q
UNION ALL
SELECT c.customer_id, m.starts_on::timestamptz, (m.ends_on + 1)::timestamptz, m.campaign_id, 'Campaign', m.name,
       m.channel || ', ' || m.target_region, 'info'
FROM retail.customers c JOIN retail.countries k USING (country)
JOIN retail.campaigns m ON (m.target_region = 'all' OR m.target_region = k.region) AND m.target_segment = 'all'
UNION ALL
SELECT a.subject_id, a.first_seen, a.last_seen, a.alert_id, 'Alert', a.title,
       a.hit_count || ' weekly hits, ' || a.status, CASE a.severity WHEN 'high' THEN 'critical' ELSE 'warning' END
FROM retail.alerts a WHERE a.subject_kind = 'customer';

-- Stock of every tracked product and hub in the week of "now".
CREATE VIEW stock_now AS
SELECT s.*, w.name AS warehouse_name, round(s.closing_units / nullif(s.forecast_daily_units, 0), 0) AS cover_days
FROM retail.stock_levels s JOIN retail.warehouses w USING (warehouse_id)
WHERE s.week_start = (SELECT date_trunc('week', as_of)::date FROM clock);

ANALYZE customer_summary, product_summary, segment_reference, campaign_results;
