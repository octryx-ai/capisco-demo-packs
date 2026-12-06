"""SQL of the Product 360 page; every query reads the page parameter stock_code (always quoted)."""
from __future__ import annotations

from cockpit_sql import caption, clean_name

C = "retail_cockpit"
PRODUCT = "'${param.stock_code}'"
AS_OF_DAY = f"(SELECT as_of_day FROM {C}.clock)"
HUBS = (("WH-N", "north"), ("WH-S", "south"), ("WH-EU", "continental"))

PICK_NEEDED = "SELECT 1 AS needed WHERE '${param.stock_code}' = ''"
PICK = f"""SELECT stock_code, description, category, net_revenue_365::float8, units_365, orders_365,
       return_rate_pct::float8, change_28_pct::float8, cover_days::float8, open_alerts
FROM {C}.product_summary ORDER BY revenue_rank LIMIT 250"""

PROFILE = f"""SELECT p.*, p.first_sold::date AS on_sale_since, p.last_sold::date AS last_sale
FROM {C}.product_summary p WHERE p.stock_code = {PRODUCT}"""

# Twelve weeks for the sparklines; 28-day figures and the 28 days before on every row.
TILES = f"""WITH w AS (
    SELECT week, ({AS_OF_DAY} - week) / 7 AS bucket, revenue, units_sold, orders, customers, units_returned
    FROM {C}.product_week WHERE stock_code = {PRODUCT} AND week > {AS_OF_DAY} - 91
), weeks AS (
    SELECT generate_series(date_trunc('week', {AS_OF_DAY}) - interval '11 weeks', date_trunc('week', {AS_OF_DAY}),
                           interval '1 week')::date AS week
), m AS (
    SELECT sum(revenue) FILTER (WHERE bucket < 4) AS revenue_28, sum(revenue) FILTER (WHERE bucket BETWEEN 4 AND 7)
           AS revenue_prev_28, sum(units_sold) FILTER (WHERE bucket < 4) AS units_28,
           sum(units_sold) FILTER (WHERE bucket BETWEEN 4 AND 7) AS units_prev_28,
           sum(orders) FILTER (WHERE bucket < 4) AS orders_28, sum(orders) FILTER (WHERE bucket BETWEEN 4 AND 7)
           AS orders_prev_28,
           sum(units_returned) FILTER (WHERE bucket < 4)::float8 / nullif(sum(units_sold) FILTER (WHERE bucket < 4), 0)
           AS returned_28,
           sum(units_returned) FILTER (WHERE bucket BETWEEN 4 AND 7)::float8
           / nullif(sum(units_sold) FILTER (WHERE bucket BETWEEN 4 AND 7), 0) AS returned_prev_28
    FROM w
), stock AS (
    SELECT week_start, sum(closing_units) AS stock_week FROM retail.stock_levels WHERE stock_code = {PRODUCT}
    GROUP BY week_start
)
SELECT k.week, coalesce(w.revenue, 0)::float8 AS revenue_week, coalesce(w.units_sold, 0) AS units_week,
       coalesce(w.orders, 0) AS orders_week, coalesce(w.customers, 0) AS customers_week,
       (w.units_returned::float8 / nullif(w.units_sold, 0)) AS returned_week, s.stock_week,
       m.revenue_28::float8, m.revenue_prev_28::float8, m.units_28, m.units_prev_28, m.orders_28, m.orders_prev_28,
       m.returned_28, m.returned_prev_28, (SELECT stock_units FROM {C}.product_summary WHERE stock_code = {PRODUCT})
       AS stock_now, (SELECT stock_week FROM stock WHERE week_start = date_trunc('week', {AS_OF_DAY})::date - 28)
       AS stock_4_weeks_ago
FROM weeks k LEFT JOIN w USING (week) LEFT JOIN stock s ON s.week_start = k.week CROSS JOIN m ORDER BY k.week"""

WEEKLY = f"""SELECT week, units_sold, revenue::float8, units_returned FROM {C}.product_week
WHERE stock_code = {PRODUCT} ORDER BY week"""

COUNTRIES = f"""SELECT k.iso2, s.country, round(sum(s.revenue), 0)::float8 AS revenue, sum(s.units_sold)::int AS units
FROM {C}.product_sales s JOIN retail.countries k USING (country)
WHERE s.stock_code = {PRODUCT} AND s.week > {AS_OF_DAY} - 365 GROUP BY k.iso2, s.country ORDER BY revenue DESC"""

BUYER_SEGMENTS = f"""SELECT c.segment, count(DISTINCT l.customer_id)::int AS customers,
       round(sum(l.quantity * l.unit_price), 0)::float8 AS revenue
FROM retail.order_lines l JOIN {C}.customer_summary c USING (customer_id)
WHERE l.stock_code = {PRODUCT} AND l.invoice_kind = 'sale' AND l.quantity > 0
  AND l.invoiced_at > (SELECT as_of FROM {C}.clock) - interval '365 days'
GROUP BY c.segment ORDER BY customers DESC"""

# The twelve strongest pairs with this product, each row an edge from it to a companion; the product itself carries
# the focus ring.
COMPANIONS = f"""SELECT CASE WHEN p.product_a = {PRODUCT} THEN p.product_a ELSE p.product_b END AS source,
       CASE WHEN p.product_a = {PRODUCT} THEN p.product_b ELSE p.product_a END AS target,
       {caption('n.a_name')} AS source_label, {caption('n.b_name')} AS target_label,
       a.description AS source_title, b.description AS target_title, a.category AS source_group,
       b.category AS target_group, p.lift::float8 AS weight, p.lift::float8 AS lift, p.together,
       (CASE WHEN p.product_a = {PRODUCT} THEN p.confidence_ab ELSE p.confidence_ba END)::float8 AS confidence_ab,
       p.lift || 'x' AS edge_label,
       CASE WHEN p.lift >= 6 THEN 'Strong lift' ELSE 'Regular lift' END AS affinity,
       CASE WHEN a.open_alerts > 0 THEN 'alert' END AS source_state,
       CASE WHEN b.open_alerts > 0 THEN 'alert' END AS target_state,
       a.net_revenue_365::float8 AS source_revenue, b.net_revenue_365::float8 AS target_revenue
FROM {C}.product_pairs p
JOIN {C}.product_summary a ON a.stock_code = {PRODUCT}
JOIN {C}.product_summary b ON b.stock_code = CASE WHEN p.product_a = {PRODUCT} THEN p.product_b ELSE p.product_a END
CROSS JOIN LATERAL (SELECT {clean_name('a.description')} AS a_name, {clean_name('b.description')} AS b_name) n
WHERE {PRODUCT} IN (p.product_a, p.product_b) ORDER BY p.lift DESC LIMIT 12"""

ALERTS = f"""SELECT alert_id, title, severity, status, first_seen, last_seen, hit_count,
       round(peak_value, 1)::float8 AS peak_value
FROM retail.alerts WHERE subject_kind = 'product' AND subject_id = {PRODUCT} ORDER BY last_seen DESC"""

STOCK = ("SELECT week_start, " + ", ".join(
    f"sum(closing_units) FILTER (WHERE warehouse_id = '{hub}') AS {name}" for hub, name in HUBS)
    + ", sum(reorder_point) AS reorder_point_total, sum(demand_units) AS demand, sum(received_units) AS received "
    f"FROM retail.stock_levels WHERE stock_code = {PRODUCT} AND week_start > {AS_OF_DAY} - 364 "
    "GROUP BY week_start ORDER BY week_start")

HUBS_NOW = f"""SELECT warehouse_name, closing_units, backorder_units, forecast_daily_units::float8, cover_days::float8,
       reorder_point, stockout_days
FROM {C}.stock_now WHERE stock_code = {PRODUCT} ORDER BY warehouse_id"""

REPLENISHMENTS = f"""SELECT r.po_id, w.name AS warehouse_name, s.name AS supplier_name, r.ordered_on, r.expected_on,
       r.received_on, r.units, r.status,
       CASE WHEN r.status <> 'open' THEN coalesce(r.received_on, {AS_OF_DAY}) - r.expected_on END AS days_late
FROM retail.replenishment_orders r JOIN retail.warehouses w USING (warehouse_id)
JOIN retail.suppliers s USING (supplier_id) WHERE r.stock_code = {PRODUCT} ORDER BY r.ordered_on DESC"""

RETURN_WEEKS = f"""SELECT week, units_returned, (100.0 * units_returned / nullif(units_sold, 0))::float8 AS returned_pct
FROM {C}.product_week WHERE stock_code = {PRODUCT} ORDER BY week"""

RETURN_REASONS = f"""SELECT q.reason, count(DISTINCT q.refund_id)::int AS requests, sum(r.units)::int AS units
FROM {C}.return_lines r JOIN retail.refund_requests q USING (refund_id) WHERE r.stock_code = {PRODUCT}
GROUP BY q.reason ORDER BY units DESC"""

REFUNDS = f"""SELECT q.refund_id, q.requested_at, q.customer_id, q.country, r.units, r.amount::float8 AS line_amount,
       q.reason, q.status
FROM {C}.return_lines r JOIN retail.refund_requests q USING (refund_id) WHERE r.stock_code = {PRODUCT}
ORDER BY q.requested_at DESC"""
