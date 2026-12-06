"""SQL of the Customer 360 page; every query reads the page parameter customer_id (always quoted: ids are digits)."""
from __future__ import annotations

from cockpit_sql import short_category

C = "retail_cockpit"
CUSTOMER = "'${param.customer_id}'"
AS_OF_DAY = f"(SELECT as_of_day FROM {C}.clock)"

# One row while no customer is chosen: shows the customer list instead of an empty profile.
PICK_NEEDED = "SELECT 1 AS needed WHERE '${param.customer_id}' = ''"
PICK = f"""SELECT customer_id, country, segment, revenue_365::float8, orders, last_order_at, recency_days, churn_risk,
       open_refunds, top_category
FROM {C}.customer_summary ORDER BY revenue_365 DESC, revenue DESC LIMIT 250"""

PROFILE = f"""SELECT s.*, s.first_order_at::date AS customer_since, r.customers AS segment_customers
FROM {C}.customer_summary s JOIN {C}.segment_reference r USING (segment) WHERE s.customer_id = {CUSTOMER}"""

# Twelve months of history for the sparklines, the customer's 365-day figures and the segment averages on every row.
TILES = f"""WITH months AS (
    SELECT generate_series(date_trunc('month', {AS_OF_DAY}) - interval '11 months', date_trunc('month', {AS_OF_DAY}),
                           interval '1 month')::date AS month
), mine AS (
    SELECT month, sum(revenue) AS revenue, count(*) AS orders, sum(units) AS units
    FROM {C}.orders WHERE customer_id = {CUSTOMER} GROUP BY month
), backs AS (SELECT month, sum(amount) AS returned FROM {C}.return_lines WHERE customer_id = {CUSTOMER} GROUP BY month)
SELECT m.month, coalesce(x.revenue, 0)::float8 AS revenue_month, coalesce(x.orders, 0) AS orders_month,
       (x.revenue / nullif(x.orders, 0))::float8 AS aov_month, (x.units::numeric / nullif(x.orders, 0))::float8
       AS units_month, (coalesce(b.returned, 0) / nullif(x.revenue, 0))::float8 AS returned_month,
       s.revenue_365::float8, r.revenue_365::float8 AS revenue_365_segment, s.orders_365, r.orders_365::float8
       AS orders_365_segment, s.aov::float8, r.aov::float8 AS aov_segment, s.units_per_order::float8,
       r.units_per_order::float8 AS units_per_order_segment, s.recency_days, r.recency_days::float8 AS
       recency_days_segment, (s.return_rate_pct / 100)::float8 AS return_rate,
       (r.return_rate_pct / 100)::float8 AS return_rate_segment
FROM months m LEFT JOIN mine x USING (month) LEFT JOIN backs b USING (month)
CROSS JOIN {C}.customer_summary s JOIN {C}.segment_reference r USING (segment)
WHERE s.customer_id = {CUSTOMER} ORDER BY m.month"""

EVENTS = f"""SELECT started_at, ended_at, ref_id, lane, title, detail, tone FROM {C}.customer_timeline
WHERE customer_id = {CUSTOMER} ORDER BY started_at"""

MONTHLY = f"""SELECT month, round(sum(revenue), 0)::float8 AS revenue, count(*)::int AS orders
FROM {C}.orders WHERE customer_id = {CUSTOMER} GROUP BY month ORDER BY month"""

REFERENCE = f"""SELECT s.revenue_365::float8, r.revenue_365::float8 AS revenue_365_segment, s.orders_365,
       r.orders_365::float8 AS orders_365_segment, s.aov::float8, r.aov::float8 AS aov_segment,
       s.units_per_order::float8, r.units_per_order::float8 AS units_per_order_segment, s.recency_days,
       r.recency_days::float8 AS recency_days_segment, s.return_rate_pct::float8,
       r.return_rate_pct::float8 AS return_rate_pct_segment, r.customers AS segment_customers
FROM {C}.customer_summary s JOIN {C}.segment_reference r USING (segment) WHERE s.customer_id = {CUSTOMER}"""

# Concerns, each NULL when it does not hold for this customer.
WATCH = f"""WITH s AS (SELECT * FROM {C}.customer_summary WHERE customer_id = {CUSTOMER}),
r AS (SELECT r.* FROM {C}.segment_reference r JOIN s USING (segment))
SELECT CASE WHEN s.churn_risk THEN 'Overdue: ' || s.recency_days || ' days since the last order, usually '
            || round(s.median_gap_days) || ' days' END AS watch_1,
       CASE WHEN s.refund_flag THEN 'Repeated or large refund requests' END AS watch_2,
       CASE WHEN s.return_rate_pct > greatest(2 * r.return_rate_pct, 5) THEN 'Returns ' || s.return_rate_pct
            || ' % of revenue, segment ' || r.return_rate_pct || ' %' END AS watch_3,
       CASE WHEN s.open_refunds > 0 THEN s.open_refunds || ' refund request(s) waiting for a decision' END AS watch_4
FROM s CROSS JOIN r"""

STRENGTHS = f"""WITH s AS (SELECT * FROM {C}.customer_summary WHERE customer_id = {CUSTOMER}),
r AS (SELECT r.* FROM {C}.segment_reference r JOIN s USING (segment))
SELECT CASE WHEN s.revenue_365 > r.revenue_365 THEN 'Revenue 365 d ' || round(s.revenue_365) || ' GBP, segment '
            || round(r.revenue_365) || ' GBP' END AS fine_1,
       CASE WHEN s.orders_365 >= 2 THEN s.orders_365 || ' orders in the last 365 days' END AS fine_2,
       CASE WHEN coalesce(s.return_rate_pct, 0) <= r.return_rate_pct THEN 'Returns at or below the segment' END
           AS fine_3,
       CASE WHEN s.recency_days <= 30 THEN 'Ordered ' || s.recency_days || ' days ago' END AS fine_4,
       'Customer since ' || to_char(s.first_order_at, 'YYYY-MM') || ', favourite: ' || s.top_category AS fine_5
FROM s CROSS JOIN r"""

TOP_PRODUCTS = f"""SELECT l.stock_code, max(p.description) AS description, max(p.category) AS category,
       sum(l.quantity)::int AS units, round(sum(l.quantity * l.unit_price), 0)::float8 AS revenue,
       count(DISTINCT l.invoice_no)::int AS orders, max(l.invoiced_at) AS last_bought
FROM retail.order_lines l JOIN retail.products p USING (stock_code)
WHERE l.customer_id = {CUSTOMER} AND l.invoice_kind = 'sale' AND l.line_kind = 'product' AND l.quantity > 0
GROUP BY l.stock_code ORDER BY revenue DESC LIMIT 150"""

CATEGORY_TREE = f"""SELECT c.category, round(sum(c.revenue), 0)::float8 AS revenue
FROM {C}.orders o JOIN {C}.order_categories c USING (invoice_no) WHERE o.customer_id = {CUSTOMER}
GROUP BY c.category"""

# The customer's category shares next to the shares of the whole segment (last 365 days).
CATEGORY_VS_SEGMENT = f"""WITH me AS (SELECT segment FROM {C}.customer_summary WHERE customer_id = {CUSTOMER}),
recent AS (SELECT o.customer_id, c.category, c.revenue FROM {C}.orders o JOIN {C}.order_categories c USING (invoice_no)
           WHERE o.day > {AS_OF_DAY} - 365),
mine AS (SELECT category, sum(revenue) AS revenue FROM recent WHERE customer_id = {CUSTOMER} GROUP BY category),
seg AS (SELECT r.category, sum(r.revenue) AS revenue FROM recent r JOIN {C}.customer_summary s USING (customer_id)
        WHERE s.segment = (SELECT segment FROM me) GROUP BY r.category)
SELECT {short_category('g.category')} AS category,
       (coalesce(m.revenue, 0) / nullif(sum(m.revenue) OVER (), 0))::float8 AS customer_share,
       (g.revenue / sum(g.revenue) OVER ())::float8 AS segment_share
FROM seg g LEFT JOIN mine m USING (category) ORDER BY segment_share DESC"""

ORDERS = f"""SELECT invoice_no, invoiced_at, lines, units, revenue::float8, country, customer_order_no
FROM {C}.orders WHERE customer_id = {CUSTOMER} ORDER BY invoiced_at DESC"""

REFUNDS = f"""SELECT refund_id, requested_at, amount::float8, reason, channel, status, approver, decided_by_name, lines,
       invoice_no
FROM {C}.refund_queue WHERE customer_id = {CUSTOMER} ORDER BY requested_at DESC"""
