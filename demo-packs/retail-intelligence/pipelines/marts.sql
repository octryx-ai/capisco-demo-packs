-- Analytic tables of schema retail_cockpit, rebuilt from schema retail on every run (make marts).
-- Revenue means goods revenue: product lines of sale invoices with positive quantity and price; postage, fees,
-- discounts and manual lines are left out. "Now" is the last invoice (table clock); days are UTC dates.
SET TIME ZONE 'UTC';
CREATE SCHEMA IF NOT EXISTS retail_cockpit;
SET search_path TO retail_cockpit, retail;

DROP TABLE IF EXISTS clock, orders, order_categories, return_lines, product_week, product_sales, customer_rfm,
    cohort_activity, product_pairs, category_pairs, country_summary CASCADE;

CREATE TABLE clock AS
SELECT max(invoiced_at) AS as_of, max(invoiced_at)::date AS as_of_day, min(invoiced_at)::date AS first_day
FROM retail.order_lines;

-- One row per sale invoice with goods revenue; customer_order_no counts a customer's orders in time order.
CREATE TABLE orders AS
WITH goods AS (
    SELECT l.invoice_no, min(l.invoiced_at) AS invoiced_at, min(l.customer_id) AS customer_id, min(l.country) AS country,
           sum(l.quantity * l.unit_price) AS revenue, sum(l.quantity) AS units, count(*) AS lines
    FROM retail.order_lines l
    WHERE l.invoice_kind = 'sale' AND l.line_kind = 'product' AND l.quantity > 0 AND l.unit_price > 0
    GROUP BY l.invoice_no
)
SELECT g.invoice_no, g.invoiced_at, g.invoiced_at::date AS day, date_trunc('week', g.invoiced_at)::date AS week,
       date_trunc('month', g.invoiced_at)::date AS month, extract(isodow FROM g.invoiced_at)::int AS weekday,
       extract(hour FROM g.invoiced_at)::int AS hour, g.customer_id, g.country, c.iso2, c.region,
       round(g.revenue, 2) AS revenue, g.units::int AS units, g.lines::int AS lines,
       CASE WHEN g.customer_id IS NULL THEN NULL
            ELSE row_number() OVER (PARTITION BY g.customer_id ORDER BY g.invoiced_at, g.invoice_no) END::int
           AS customer_order_no
FROM goods g JOIN retail.countries c USING (country);
CREATE INDEX ON orders (day);
CREATE INDEX ON orders (customer_id);

CREATE TABLE order_categories AS
SELECT l.invoice_no, p.category, round(sum(l.quantity * l.unit_price), 2) AS revenue, sum(l.quantity)::int AS units,
       count(*)::int AS lines
FROM retail.order_lines l JOIN retail.products p USING (stock_code)
WHERE l.invoice_kind = 'sale' AND l.line_kind = 'product' AND l.quantity > 0 AND l.unit_price > 0
GROUP BY l.invoice_no, p.category;
CREATE INDEX ON order_categories (category, invoice_no);

-- Goods lines of cancellation invoices: what came back (or was cancelled), in units and value.
CREATE TABLE return_lines AS
SELECT l.line_id, l.invoice_no, 'RF-' || substr(l.invoice_no, 2) AS refund_id, l.invoiced_at,
       l.invoiced_at::date AS day, date_trunc('week', l.invoiced_at)::date AS week,
       date_trunc('month', l.invoiced_at)::date AS month, l.customer_id, l.country, l.stock_code, p.category,
       -l.quantity AS units, round(-l.quantity * l.unit_price, 2) AS amount
FROM retail.order_lines l JOIN retail.products p USING (stock_code)
WHERE l.invoice_kind = 'cancellation' AND l.line_kind = 'product' AND l.quantity < 0;
CREATE INDEX ON return_lines (stock_code);
CREATE INDEX ON return_lines (day);

CREATE TABLE product_week AS
WITH sold AS (
    SELECT stock_code, date_trunc('week', invoiced_at)::date AS week, sum(quantity) AS units,
           sum(quantity * unit_price) AS revenue, count(DISTINCT invoice_no) AS orders,
           count(DISTINCT customer_id) AS customers
    FROM retail.order_lines
    WHERE invoice_kind = 'sale' AND line_kind = 'product' AND quantity > 0 AND unit_price > 0
    GROUP BY 1, 2
), back AS (
    SELECT stock_code, week, sum(units) AS units, sum(amount) AS amount, count(*) AS lines
    FROM return_lines GROUP BY 1, 2
)
SELECT coalesce(s.stock_code, b.stock_code) AS stock_code, coalesce(s.week, b.week) AS week,
       coalesce(s.units, 0)::int AS units_sold, round(coalesce(s.revenue, 0), 2) AS revenue,
       coalesce(s.orders, 0)::int AS orders, coalesce(s.customers, 0)::int AS customers,
       coalesce(b.units, 0)::int AS units_returned, coalesce(b.amount, 0) AS returned_amount,
       coalesce(b.lines, 0)::int AS return_lines
FROM sold s FULL JOIN back b ON b.stock_code = s.stock_code AND b.week = s.week;
CREATE INDEX ON product_week (stock_code, week);

-- The same per product, week and country, for the filtered Products tab of the cockpit.
CREATE TABLE product_sales AS
SELECT l.stock_code, p.category, date_trunc('week', l.invoiced_at)::date AS week, l.country,
       coalesce(sum(l.quantity) FILTER (WHERE l.invoice_kind = 'sale'), 0)::int AS units_sold,
       round(coalesce(sum(l.quantity * l.unit_price) FILTER (WHERE l.invoice_kind = 'sale'), 0), 2) AS revenue,
       count(DISTINCT l.invoice_no) FILTER (WHERE l.invoice_kind = 'sale')::int AS orders,
       coalesce(-sum(l.quantity) FILTER (WHERE l.invoice_kind = 'cancellation'), 0)::int AS units_returned,
       round(coalesce(-sum(l.quantity * l.unit_price) FILTER (WHERE l.invoice_kind = 'cancellation'), 0), 2)
           AS returned_amount
FROM retail.order_lines l JOIN retail.products p USING (stock_code)
WHERE l.line_kind = 'product' AND ((l.invoice_kind = 'sale' AND l.quantity > 0 AND l.unit_price > 0)
                                   OR (l.invoice_kind = 'cancellation' AND l.quantity < 0))
GROUP BY 1, 2, 3, 4;
CREATE INDEX ON product_sales (week);

-- RFM at "now": recency in days, frequency and monetary over the whole history, scores 1-5 by quintile.
CREATE TABLE customer_rfm AS
WITH base AS (
    SELECT customer_id, min(invoiced_at) AS first_order_at, max(invoiced_at) AS last_order_at, count(*) AS orders,
           sum(revenue) AS revenue,
           count(*) FILTER (WHERE invoiced_at > (SELECT as_of FROM clock) - interval '365 days') AS orders_365,
           coalesce(sum(revenue) FILTER (WHERE invoiced_at > (SELECT as_of FROM clock) - interval '365 days'), 0)
               AS revenue_365
    FROM orders WHERE customer_id IS NOT NULL GROUP BY customer_id
), gaps AS (
    SELECT customer_id, percentile_cont(0.5) WITHIN GROUP (ORDER BY gap) AS median_gap_days
    FROM (SELECT customer_id, day - lag(day) OVER (PARTITION BY customer_id ORDER BY invoiced_at) AS gap
          FROM orders WHERE customer_id IS NOT NULL) g
    WHERE gap > 0 GROUP BY customer_id
), scored AS (
    SELECT b.*, (SELECT as_of_day FROM clock) - b.last_order_at::date AS recency_days, g.median_gap_days,
           ntile(5) OVER (ORDER BY b.last_order_at) AS r_score,
           ntile(5) OVER (ORDER BY b.orders, b.revenue) AS f_score,
           ntile(5) OVER (ORDER BY b.revenue) AS m_score
    FROM base b LEFT JOIN gaps g USING (customer_id)
)
SELECT s.customer_id, s.first_order_at, s.last_order_at, s.recency_days, s.orders::int AS orders,
       round(s.revenue, 2) AS revenue, s.orders_365::int AS orders_365, round(s.revenue_365, 2) AS revenue_365,
       s.median_gap_days, s.r_score, s.f_score, s.m_score,
       s.r_score::text || s.f_score::text || s.m_score::text AS rfm_code,
       CASE WHEN s.r_score >= 4 AND s.f_score >= 4 THEN 'Champions'
            WHEN s.r_score = 3 AND s.f_score >= 4 THEN 'Loyal'
            WHEN s.r_score >= 4 AND s.f_score IN (2, 3) THEN 'Potential loyalists'
            WHEN s.r_score = 5 AND s.f_score = 1 THEN 'New'
            WHEN s.r_score = 4 AND s.f_score = 1 THEN 'Promising'
            WHEN s.r_score = 3 AND s.f_score = 3 THEN 'Needs attention'
            WHEN s.r_score = 3 THEN 'About to sleep'
            WHEN s.r_score <= 2 AND s.f_score >= 3 THEN 'At risk'
            WHEN s.r_score = 2 THEN 'Hibernating'
            ELSE 'Lost' END AS segment
FROM scored s;
CREATE UNIQUE INDEX ON customer_rfm (customer_id);

-- Customers active per first-order month (cohort) and month of activity.
CREATE TABLE cohort_activity AS
WITH firsts AS (SELECT customer_id, min(month) AS cohort_month FROM orders WHERE customer_id IS NOT NULL
                GROUP BY customer_id)
SELECT f.cohort_month, o.month,
       ((extract(year FROM o.month) - extract(year FROM f.cohort_month)) * 12
        + extract(month FROM o.month) - extract(month FROM f.cohort_month))::int AS months_since,
       count(DISTINCT o.customer_id)::int AS customers, round(sum(o.revenue), 2) AS revenue
FROM orders o JOIN firsts f USING (customer_id)
GROUP BY f.cohort_month, o.month;

-- Products bought together in the last 365 days among the 250 most ordered products (support, confidence, lift).
CREATE TABLE product_pairs AS
WITH recent AS (SELECT invoice_no FROM orders WHERE invoiced_at > (SELECT as_of FROM clock) - interval '365 days'),
lines AS (
    SELECT DISTINCT l.invoice_no, l.stock_code FROM retail.order_lines l JOIN recent USING (invoice_no)
    WHERE l.line_kind = 'product' AND l.quantity > 0 AND l.unit_price > 0
), counts AS (SELECT stock_code, count(*) AS orders FROM lines GROUP BY stock_code),
top AS (SELECT stock_code, orders FROM counts ORDER BY orders DESC, stock_code LIMIT 250),
pairs AS (
    SELECT a.stock_code AS product_a, b.stock_code AS product_b, count(*) AS together
    FROM lines a JOIN lines b ON b.invoice_no = a.invoice_no AND a.stock_code < b.stock_code
    WHERE a.stock_code IN (SELECT stock_code FROM top) AND b.stock_code IN (SELECT stock_code FROM top)
    GROUP BY 1, 2
)
SELECT p.product_a, p.product_b, p.together::int AS together, ta.orders::int AS orders_a, tb.orders::int AS orders_b,
       (SELECT count(*) FROM recent)::int AS orders_all,
       round(p.together::numeric / (SELECT count(*) FROM recent), 5) AS support,
       round(p.together::numeric / ta.orders, 3) AS confidence_ab, round(p.together::numeric / tb.orders, 3)
           AS confidence_ba,
       round(p.together::numeric * (SELECT count(*) FROM recent) / (ta.orders * tb.orders), 2) AS lift
FROM pairs p JOIN top ta ON ta.stock_code = p.product_a JOIN top tb ON tb.stock_code = p.product_b
WHERE p.together >= 15;

-- Orders in the last 365 days that hold both categories (one row per unordered pair, a < b).
CREATE TABLE category_pairs AS
SELECT a.category AS category_a, b.category AS category_b, count(*)::int AS orders
FROM order_categories a JOIN order_categories b ON b.invoice_no = a.invoice_no AND a.category < b.category
JOIN orders o ON o.invoice_no = a.invoice_no
WHERE o.invoiced_at > (SELECT as_of FROM clock) - interval '365 days'
GROUP BY 1, 2;

CREATE TABLE country_summary AS
WITH c AS (SELECT as_of FROM clock), sold AS (
    SELECT country, sum(revenue) FILTER (WHERE invoiced_at > c.as_of - interval '365 days') AS revenue_365,
           sum(revenue) FILTER (WHERE invoiced_at <= c.as_of - interval '365 days'
                                  AND invoiced_at > c.as_of - interval '730 days') AS revenue_prev_365,
           count(*) FILTER (WHERE invoiced_at > c.as_of - interval '365 days') AS orders_365,
           count(DISTINCT customer_id) FILTER (WHERE invoiced_at > c.as_of - interval '365 days') AS customers_365,
           sum(revenue) AS revenue_all, count(*) AS orders_all
    FROM orders CROSS JOIN c GROUP BY country
), back AS (
    SELECT country, sum(amount) FILTER (WHERE invoiced_at > c.as_of - interval '365 days') AS returned_365
    FROM return_lines CROSS JOIN c GROUP BY country
)
SELECT k.country, k.iso2, k.region, round(coalesce(s.revenue_365, 0), 2) AS revenue_365,
       round(coalesce(s.revenue_prev_365, 0), 2) AS revenue_prev_365,
       round(100 * (s.revenue_365 - s.revenue_prev_365) / nullif(s.revenue_prev_365, 0), 1) AS growth_pct,
       coalesce(s.orders_365, 0)::int AS orders_365, coalesce(s.customers_365, 0)::int AS customers_365,
       round(s.revenue_365 / nullif(s.orders_365, 0), 2) AS aov_365,
       round(100 * coalesce(b.returned_365, 0) / nullif(s.revenue_365, 0), 1) AS return_rate_pct,
       round(coalesce(s.revenue_all, 0), 2) AS revenue_all, coalesce(s.orders_all, 0)::int AS orders_all
FROM retail.countries k LEFT JOIN sold s USING (country) LEFT JOIN back b USING (country);

ANALYZE orders, order_categories, return_lines, product_week, product_sales, customer_rfm, cohort_activity;
