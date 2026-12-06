"""SQL of each rule: one row per hit (subject_id, as_of, value, threshold, severity, evidence) for all evaluation moments.

Parameters come from rules.yaml (%(name)s) plus %(as_ofs)s, the list of evaluation moments.
"""
from __future__ import annotations

EVALS = "evals AS (SELECT as_of, date_trunc('week', as_of)::date AS week FROM unnest(%(as_ofs)s::timestamptz[]) AS as_of)"

RETURN_RATE_SPIKE = f"""WITH {EVALS},
windows AS (
    SELECT e.as_of, w.stock_code,
           sum(w.units_sold) FILTER (WHERE w.week > e.week - 7 * %(window_weeks)s) AS sold,
           sum(w.units_returned) FILTER (WHERE w.week > e.week - 7 * %(window_weeks)s) AS returned,
           sum(w.return_lines) FILTER (WHERE w.week > e.week - 7 * %(window_weeks)s) AS return_lines,
           sum(w.units_sold) FILTER (WHERE w.week <= e.week - 7 * %(window_weeks)s) AS base_sold,
           sum(w.units_returned) FILTER (WHERE w.week <= e.week - 7 * %(window_weeks)s) AS base_returned
    FROM evals e JOIN retail_cockpit.product_week w
      ON w.week <= e.week AND w.week > e.week - 7 * (%(window_weeks)s + %(baseline_weeks)s)
    GROUP BY e.as_of, w.stock_code
), rated AS (
    SELECT *, 100.0 * returned / nullif(sold, 0) AS rate,
           coalesce(100.0 * base_returned / nullif(base_sold, 0), 0) AS base_rate
    FROM windows WHERE sold >= %(min_units_sold)s AND return_lines >= %(min_return_lines)s
)
SELECT r.stock_code AS subject_id, r.as_of, round(r.rate, 1) AS value,
       round(greatest(%(min_ratio)s * r.base_rate, r.base_rate + %(min_gap_points)s)::numeric, 1) AS threshold,
       CASE WHEN r.rate >= %(high_ratio)s * greatest(r.base_rate, 1) THEN 'high' ELSE 'medium' END AS severity,
       jsonb_build_object('units_sold', r.sold, 'units_returned', r.returned, 'return_lines', r.return_lines,
                          'rate_pct', round(r.rate, 1), 'baseline_rate_pct', round(r.base_rate, 1),
                          'baseline_units_sold', coalesce(r.base_sold, 0)) AS evidence
FROM rated r JOIN retail.products p USING (stock_code)
WHERE p.line_kind = 'product'
  AND r.rate >= greatest(%(min_ratio)s * r.base_rate, r.base_rate + %(min_gap_points)s)"""

CHURN_HIGH_VALUE = f"""WITH {EVALS},
hist AS (
    SELECT e.as_of, o.customer_id, o.day, o.invoiced_at, o.revenue
    FROM evals e JOIN retail_cockpit.orders o ON o.invoiced_at <= e.as_of AND o.customer_id IS NOT NULL
), per AS (
    SELECT as_of, customer_id, count(*) AS orders, max(invoiced_at) AS last_order,
           sum(revenue) FILTER (WHERE invoiced_at > as_of - interval '365 days') AS revenue_365
    FROM hist GROUP BY as_of, customer_id
), gaps AS (
    SELECT as_of, customer_id, percentile_cont(0.5) WITHIN GROUP (ORDER BY gap) AS median_gap
    FROM (SELECT as_of, customer_id, day - lag(day) OVER (PARTITION BY as_of, customer_id ORDER BY invoiced_at) AS gap
          FROM hist) g
    WHERE gap > 0 GROUP BY as_of, customer_id
), ranked AS (
    SELECT p.*, g.median_gap, percent_rank() OVER (PARTITION BY p.as_of ORDER BY p.revenue_365) AS value_rank,
           p.as_of::date - p.last_order::date AS days_since,
           greatest(%(min_days)s, %(gap_factor)s * coalesce(g.median_gap, %(min_days)s)) AS overdue_after
    FROM per p LEFT JOIN gaps g USING (as_of, customer_id) WHERE p.revenue_365 > 0
)
SELECT customer_id AS subject_id, as_of, days_since AS value, round(overdue_after::numeric, 0) AS threshold,
       CASE WHEN value_rank >= %(high_percentile)s THEN 'high' ELSE 'medium' END AS severity,
       jsonb_build_object('orders', orders, 'last_order', last_order, 'days_since_last_order', days_since,
                          'median_gap_days', median_gap, 'revenue_365', round(revenue_365, 2),
                          'value_percentile', round((100 * value_rank)::numeric, 1)) AS evidence
FROM ranked
WHERE orders >= %(min_orders)s AND value_rank >= %(value_percentile)s AND days_since > overdue_after"""

STOCKOUT = f"""WITH {EVALS},
weeks AS (
    SELECT e.as_of, s.stock_code, sum(s.stockout_days) AS stockout_days,
           count(*) FILTER (WHERE s.stockout_days > 0) AS hubs_out, sum(s.backorder_units) AS backorder_units,
           jsonb_agg(jsonb_build_object('warehouse', s.warehouse_id, 'stockout_days', s.stockout_days,
                                        'closing_units', s.closing_units, 'backorder_units', s.backorder_units,
                                        'reorder_point', s.reorder_point) ORDER BY s.warehouse_id) AS hubs
    FROM evals e JOIN retail.stock_levels s ON s.week_start = e.week
    GROUP BY e.as_of, s.stock_code
)
SELECT stock_code AS subject_id, as_of, stockout_days AS value, %(min_stockout_days)s AS threshold,
       CASE WHEN stockout_days >= %(high_stockout_days)s OR hubs_out >= 2 THEN 'high' ELSE 'medium' END AS severity,
       jsonb_build_object('stockout_days', stockout_days, 'hubs_out', hubs_out, 'backorder_units', backorder_units,
                          'hubs', hubs) AS evidence
FROM weeks WHERE stockout_days >= %(min_stockout_days)s"""

REFUND_REPEAT = f"""WITH {EVALS},
asked AS (
    SELECT e.as_of, r.customer_id, count(*) AS requests, sum(r.amount) AS amount,
           jsonb_agg(r.refund_id ORDER BY r.requested_at) AS refund_ids
    FROM evals e JOIN retail.refund_requests r
      ON r.requested_at <= e.as_of AND r.requested_at > e.as_of - make_interval(days => %(window_days)s)
    GROUP BY e.as_of, r.customer_id
), bought AS (
    SELECT a.as_of, a.customer_id, coalesce(sum(o.revenue), 0) AS revenue
    FROM asked a LEFT JOIN retail_cockpit.orders o ON o.customer_id = a.customer_id AND o.invoiced_at <= a.as_of
         AND o.invoiced_at > a.as_of - make_interval(days => %(window_days)s)
    GROUP BY a.as_of, a.customer_id
)
SELECT a.customer_id AS subject_id, a.as_of, a.amount AS value, %(min_amount)s AS threshold,
       CASE WHEN a.requests >= %(high_requests)s THEN 'high' ELSE 'medium' END AS severity,
       jsonb_build_object('requests', a.requests, 'refund_amount', a.amount, 'goods_revenue', round(b.revenue, 2),
                          'refund_ids', a.refund_ids) AS evidence
FROM asked a JOIN bought b USING (as_of, customer_id)
WHERE a.requests >= %(min_requests)s
   OR (a.amount >= %(min_amount)s AND a.amount >= %(min_share)s * b.revenue)"""

BY_RULE = {"RTL-RETURN-RATE-SPIKE": RETURN_RATE_SPIKE, "RTL-CHURN-HIGH-VALUE": CHURN_HIGH_VALUE,
           "RTL-STOCKOUT": STOCKOUT, "RTL-REFUND-REPEAT": REFUND_REPEAT}
