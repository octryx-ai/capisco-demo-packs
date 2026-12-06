"""SQL of the Customers, Cohorts, Returns and Countries tabs of the Commerce cockpit (queries load when a tab opens).

RFM segments are scored at "now", so the period filter does not move them; country and category filters apply.
"""
from __future__ import annotations

from cockpit_sql import (AS_OF_DAY, C, PERIOD, SCOPED_ORDERS, SCOPED_RETURNS, category, country, in_period,
                         short_category)

SCOPED_CUSTOMERS = f"(SELECT * FROM {C}.customer_summary WHERE {country()})"
SEGMENT_ORDER = ("Champions", "Loyal", "Potential loyalists", "New", "Promising", "Needs attention", "About to sleep",
                 "At risk", "Hibernating", "Lost")
_ORDER = "array_position(ARRAY[" + ", ".join(f"'{s}'" for s in SEGMENT_ORDER) + "], {col})"


def segment_order(col: str = "segment") -> str:
    return _ORDER.replace("{col}", col)


CUSTOMER_KPIS = f"""SELECT count(*) FILTER (WHERE orders_365 > 0)::int AS active,
       count(*) FILTER (WHERE segment = 'Champions')::int AS champions,
       count(*) FILTER (WHERE segment = 'At risk')::int AS at_risk,
       count(*) FILTER (WHERE churn_risk)::int AS churn_alerts,
       round(100.0 * count(*) FILTER (WHERE orders_365 >= 2) / nullif(count(*) FILTER (WHERE orders_365 > 0), 0), 1)
           ::float8 AS repeat_rate_pct,
       round(sum(revenue_365) / nullif(count(*) FILTER (WHERE orders_365 > 0), 0), 0)::float8 AS revenue_per_customer
FROM {SCOPED_CUSTOMERS} s"""

SEGMENTS = f"""SELECT segment, count(*)::int AS customers, round(sum(revenue_365), 0)::float8 AS revenue_365,
       {segment_order()} AS segment_order
FROM {SCOPED_CUSTOMERS} s GROUP BY segment ORDER BY segment_order"""

RFM_GRID = f"""SELECT 'F' || f_score AS frequency, f_score, 'R' || r_score AS recency, r_score, count(*)::int AS customers
FROM {SCOPED_CUSTOMERS} s GROUP BY f_score, r_score"""

CHURN_RISK = f"""SELECT s.customer_id, s.country, s.segment, s.last_order_at, s.recency_days,
       s.median_gap_days::float8, s.revenue_365::float8, s.orders_365, s.orders, a.severity,
       a.first_seen AS flagged_since
FROM {SCOPED_CUSTOMERS} s JOIN retail.alerts a ON a.subject_kind = 'customer' AND a.subject_id = s.customer_id
     AND a.rule_id = 'RTL-CHURN-HIGH-VALUE' AND a.status = 'open'
ORDER BY a.severity = 'high' DESC, s.revenue_365 DESC"""

NEW_RETURNING = f"""SELECT week, round(sum(revenue) FILTER (WHERE customer_order_no = 1), 0)::float8 AS first_orders,
       round(sum(revenue) FILTER (WHERE customer_order_no > 1), 0)::float8 AS repeat_orders,
       round(sum(revenue) FILTER (WHERE customer_id IS NULL), 0)::float8 AS guest_orders
FROM {SCOPED_ORDERS} s WHERE {in_period()} GROUP BY week ORDER BY week"""

# --- Cohorts -----------------------------------------------------------------------------------------------------
_COHORTS = f"""WITH o AS (SELECT * FROM {SCOPED_ORDERS} s WHERE customer_id IS NOT NULL),
firsts AS (SELECT customer_id, min(month) AS cohort_month FROM o GROUP BY customer_id),
activity AS (
    SELECT f.cohort_month, ((extract(year FROM o.month) - extract(year FROM f.cohort_month)) * 12
           + extract(month FROM o.month) - extract(month FROM f.cohort_month))::int AS months_since,
           count(DISTINCT o.customer_id) AS customers, sum(o.revenue) AS revenue
    FROM o JOIN firsts f USING (customer_id) GROUP BY 1, 2
), sized AS (SELECT a.*, max(customers) FILTER (WHERE months_since = 0) OVER (PARTITION BY cohort_month) AS cohort_size
             FROM activity a)"""

COHORT_GRID = f"""{_COHORTS}
SELECT to_char(cohort_month, 'YYYY-MM') AS cohort, cohort_month, months_since, 'M' || lpad(months_since::text, 2, '0')
       AS month_label, cohort_size::int, customers::int,
       round(100.0 * customers / cohort_size)::int AS retention_pct,
       round(revenue / cohort_size, 0)::float8 AS revenue_per_customer
FROM sized WHERE months_since > 0 ORDER BY cohort_month, months_since"""

# Average retention per month after the first order for groups of cohorts (first month of the data stands alone:
# it also holds every customer who had ordered before December 2009).
RETENTION_CURVES = f"""{_COHORTS}, grouped AS (
    SELECT months_since, CASE WHEN cohort_month = (SELECT min(cohort_month) FROM sized) THEN 'first_month'
                              WHEN cohort_month < date '2010-07-01' THEN 'h1_2010'
                              WHEN cohort_month < date '2011-01-01' THEN 'h2_2010' ELSE 'y2011' END AS cohort_group,
           sum(customers)::float8 / sum(cohort_size) AS retention
    FROM sized WHERE months_since BETWEEN 1 AND 18 GROUP BY 1, 2
)
SELECT months_since, max(retention) FILTER (WHERE cohort_group = 'first_month') AS first_month,
       max(retention) FILTER (WHERE cohort_group = 'h1_2010') AS h1_2010,
       max(retention) FILTER (WHERE cohort_group = 'h2_2010') AS h2_2010,
       max(retention) FILTER (WHERE cohort_group = 'y2011') AS y2011
FROM grouped GROUP BY months_since ORDER BY months_since"""

COHORT_SIZES = f"""{_COHORTS}
SELECT cohort_month AS month, cohort_size::int AS new_customers,
       round(sum(revenue) FILTER (WHERE months_since = 0), 0)::float8 AS first_month_revenue
FROM sized GROUP BY cohort_month, cohort_size ORDER BY cohort_month"""

# --- Returns -----------------------------------------------------------------------------------------------------
REFUNDS = f"(SELECT * FROM {C}.refund_queue WHERE {country()})"

RETURN_KPIS = f"""WITH q AS (SELECT r.*, ({AS_OF_DAY} - r.requested_at::date) / 7 AS bucket FROM {REFUNDS} r
                WHERE r.requested_at::date > {AS_OF_DAY} - 84),
weeks AS (SELECT {AS_OF_DAY} - 7 * bucket AS week_end, count(*) AS requests_week, sum(amount) AS amount_week
          FROM q GROUP BY bucket),
m AS (SELECT count(*) FILTER (WHERE bucket < 4) AS requests_28, count(*) FILTER (WHERE bucket BETWEEN 4 AND 7)
             AS requests_prev_28, sum(amount) FILTER (WHERE bucket < 4) AS amount_28,
             sum(amount) FILTER (WHERE bucket BETWEEN 4 AND 7) AS amount_prev_28 FROM q),
d AS (SELECT count(*) FILTER (WHERE status = 'requested') AS to_decide,
             round(100.0 * count(*) FILTER (WHERE decided_at IS NOT NULL AND approver IS NOT NULL AND approver <> '')
                   / nullif(count(*) FILTER (WHERE decided_at IS NOT NULL), 0), 1) AS approval_rate_pct,
             percentile_cont(0.5) WITHIN GROUP (ORDER BY lead_hours) AS median_decision_hours
      FROM {REFUNDS} r WHERE r.requested_at::date > {AS_OF_DAY} - 365 OR r.status = 'requested')
SELECT w.week_end, w.requests_week, w.amount_week::float8, m.requests_28, m.requests_prev_28, m.amount_28::float8,
       m.amount_prev_28::float8, d.to_decide, d.approval_rate_pct::float8, d.median_decision_hours::float8
FROM weeks w CROSS JOIN m CROSS JOIN d ORDER BY w.week_end"""

RETURNS_WEEKLY = f"""WITH r AS (SELECT week, sum(amount) AS returned FROM {SCOPED_RETURNS} x WHERE {in_period()} GROUP BY week),
s AS (SELECT week, sum(revenue) AS revenue FROM {SCOPED_ORDERS} o WHERE {in_period()} GROUP BY week)
SELECT s.week, round(coalesce(r.returned, 0), 0)::float8 AS returned,
       round(100 * coalesce(r.returned, 0) / nullif(s.revenue, 0), 1)::float8 AS return_rate_pct
FROM s LEFT JOIN r USING (week) ORDER BY s.week"""

REASONS = f"""SELECT reason, count(*)::int AS requests, round(sum(amount), 0)::float8 AS amount
FROM {REFUNDS} r WHERE {in_period('requested_at::date')} GROUP BY reason ORDER BY requests DESC"""

CATEGORY_RETURN_GRID = f"""WITH r AS (SELECT category, month, sum(amount) AS returned FROM {C}.return_lines
           WHERE {country()} AND month > {AS_OF_DAY} - 365 GROUP BY 1, 2),
s AS (SELECT c.category, o.month, sum(c.revenue) AS revenue FROM {C}.orders o
      JOIN {C}.order_categories c USING (invoice_no) WHERE {country('o.country')} AND o.month > {AS_OF_DAY} - 365
      GROUP BY 1, 2)
SELECT {short_category('s.category')} AS category, to_char(s.month, 'YYYY-MM') AS month_label, s.month,
       round(100 * coalesce(r.returned, 0) / nullif(s.revenue, 0), 1)::float8 AS return_rate_pct
FROM s LEFT JOIN r USING (category, month) WHERE s.category <> 'Other' AND {category('s.category')}"""

RETURN_SPIKES = f"""SELECT a.subject_id AS stock_code, p.description, p.category, a.severity, a.status, a.first_seen,
       a.last_seen, a.hit_count, (a.evidence->'peak'->>'rate_pct')::float8 AS rate_pct,
       (a.evidence->'peak'->>'baseline_rate_pct')::float8 AS baseline_pct,
       (a.evidence->'peak'->>'units_returned')::int AS units_returned
FROM retail.alerts a JOIN {C}.product_summary p ON p.stock_code = a.subject_id
WHERE a.rule_id = 'RTL-RETURN-RATE-SPIKE' AND {category('p.category')}
ORDER BY a.status = 'open' DESC, a.last_seen DESC, rate_pct DESC LIMIT 100"""

DECIDERS = f"""SELECT coalesce(decided_by_name, 'Capisco approval') AS person,
       count(*) FILTER (WHERE approver IS NOT NULL AND approver <> '')::int AS approved,
       count(*) FILTER (WHERE status = 'rejected')::int AS rejected
FROM {REFUNDS} r WHERE decided_at IS NOT NULL AND {in_period('requested_at::date')}
GROUP BY 1 ORDER BY count(*) DESC"""

REFUND_FUNNEL = f"""WITH r AS (SELECT * FROM {REFUNDS} x WHERE {in_period('requested_at::date')} AND policy = 'manual')
SELECT * FROM (VALUES
    (1, 'Requested', (SELECT count(*) FROM r)), (2, 'Decided', (SELECT count(*) FROM r WHERE status <> 'requested')),
    (3, 'Approved', (SELECT count(*) FROM r WHERE status IN ('approved', 'refunded'))),
    (4, 'Refunded', (SELECT count(*) FROM r WHERE status = 'refunded'))) AS v(stage, label, items)
ORDER BY stage"""

# --- Countries ---------------------------------------------------------------------------------------------------
COUNTRY_TABLE = f"""WITH cur AS (SELECT country, sum(revenue) AS revenue, count(*) AS orders,
                         count(DISTINCT customer_id) AS customers FROM {SCOPED_ORDERS} o WHERE {in_period()}
                  GROUP BY country),
prev AS (SELECT country, sum(revenue) AS revenue FROM {SCOPED_ORDERS} o
         WHERE day <= {AS_OF_DAY} - {PERIOD} AND day > {AS_OF_DAY} - 2 * {PERIOD} GROUP BY country),
back AS (SELECT country, sum(amount) AS returned FROM {SCOPED_RETURNS} r WHERE {in_period()} GROUP BY country)
SELECT k.country, k.iso2, k.region, round(c.revenue, 0)::float8 AS revenue,
       round(100 * (c.revenue - p.revenue) / nullif(p.revenue, 0), 1)::float8 AS growth_pct, c.orders::int,
       c.customers::int, round(c.revenue / c.orders, 0)::float8 AS aov,
       round(100 * coalesce(b.returned, 0) / c.revenue, 1)::float8 AS return_rate_pct,
       round(100 * c.revenue / sum(c.revenue) OVER (), 2)::float8 AS share_pct
FROM cur c JOIN retail.countries k USING (country) LEFT JOIN prev p USING (country) LEFT JOIN back b USING (country)
ORDER BY c.revenue DESC"""

EXPORT_MAP = f"""SELECT iso2, country, round(sum(revenue), 0)::float8 AS revenue FROM {SCOPED_ORDERS} o
WHERE {in_period()} AND iso2 IS NOT NULL AND iso2 <> '' AND region <> 'United Kingdom' GROUP BY iso2, country"""

REGION_MONTHS = f"""SELECT month, round(sum(revenue) FILTER (WHERE region = 'United Kingdom'), 0)::float8 AS uk,
       round(sum(revenue) FILTER (WHERE region = 'Europe'), 0)::float8 AS europe,
       round(sum(revenue) FILTER (WHERE region IN ('Rest of world', 'Unknown')), 0)::float8 AS rest
FROM {SCOPED_ORDERS} o WHERE {in_period()} GROUP BY month ORDER BY month"""

COUNTRY_CATEGORY = f"""WITH top AS (SELECT country FROM {SCOPED_ORDERS} o WHERE {in_period()} AND region <> 'United Kingdom'
             GROUP BY country ORDER BY sum(revenue) DESC LIMIT 12),
mix AS (SELECT o.country, c.category, sum(c.revenue) AS revenue FROM {C}.orders o
        JOIN {C}.order_categories c USING (invoice_no)
        WHERE {in_period('o.day')} AND (o.country IN (SELECT country FROM top) OR o.country = 'United Kingdom')
        GROUP BY 1, 2)
SELECT country, {short_category()} AS category,
       round(100 * revenue / sum(revenue) OVER (PARTITION BY country))::int AS share_pct,
       CASE WHEN country = 'United Kingdom' THEN 0 ELSE 1 END AS home_first
FROM mix WHERE category <> 'Other'"""
