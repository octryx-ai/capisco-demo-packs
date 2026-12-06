"""SQL of the Commerce cockpit header, Overview and Products tabs; the country and category filters apply everywhere.

"Now" is the last invoice (retail_cockpit.clock); the period counts whole days back from it. Key figure tiles
compare the last 28 days with the 28 before and draw twelve 7-day buckets that end at "now".
"""
from __future__ import annotations

C = "retail_cockpit"
AS_OF = f"(SELECT as_of FROM {C}.clock)"
AS_OF_DAY = f"(SELECT as_of_day FROM {C}.clock)"
PERIOD = "coalesce(nullif('${filter.period}', '')::int, 364)"
COUNTRY = "('${filter.country}' = '' OR {col} = '${filter.country}')"
CATEGORY = "('${filter.category}' = '' OR {col} = '${filter.category}')"


def country(col: str = "country") -> str:
    return COUNTRY.replace("{col}", col)


def category(col: str = "category") -> str:
    return CATEGORY.replace("{col}", col)


# Orders in scope: with a category chosen, only orders holding it, with that category's revenue and units.
SCOPED_ORDERS = f"""(SELECT o.invoice_no, o.invoiced_at, o.day, o.week, o.month, o.weekday, o.hour, o.customer_id,
        o.country, o.iso2, o.region, o.customer_order_no, coalesce(c.revenue, o.revenue) AS revenue,
        coalesce(c.units, o.units) AS units
 FROM {C}.orders o LEFT JOIN {C}.order_categories c ON c.invoice_no = o.invoice_no
      AND c.category = '${{filter.category}}'
 WHERE {country('o.country')} AND ('${{filter.category}}' = '' OR c.invoice_no IS NOT NULL))"""
SCOPED_RETURNS = f"(SELECT * FROM {C}.return_lines WHERE {country()} AND {category()})"
SCOPED_PRODUCTS = f"(SELECT * FROM {C}.product_sales WHERE {country()} AND {category()})"


SHORT = {"Kitchen and dining": "Kitchen", "Home decor": "Decor", "Bags and storage": "Bags", "Paper and craft": "Paper",
         "Lights and candles": "Lights", "Toys and kids": "Toys", "Seasonal": "Seasonal", "Garden and outdoor": "Garden",
         "Fashion and accessories": "Fashion", "Other": "Other"}


def short_category(col: str = "category") -> str:
    """One-word category names where labels have little room (chord, heatmap axes)."""
    return "CASE " + col + " " + " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in SHORT.items()) + f" ELSE {col} END"


def in_period(day: str = "day") -> str:
    return f"{day} > {AS_OF_DAY} - {PERIOD}"


COUNTRY_OPTIONS = (f"SELECT country AS value, country AS label FROM {C}.country_summary WHERE revenue_all > 0 "
                   "ORDER BY revenue_all DESC")
CATEGORY_OPTIONS = ("SELECT DISTINCT category AS value, category AS label FROM retail.products "
                    "WHERE line_kind = 'product' ORDER BY category")

PERIOD_SUMMARY = f"""WITH o AS (SELECT * FROM {SCOPED_ORDERS} s WHERE {in_period()}),
r AS (SELECT coalesce(sum(amount), 0) AS returned FROM {SCOPED_RETURNS} x WHERE {in_period()})
SELECT min(o.day) AS period_from, max(o.day) AS period_to, round(sum(o.revenue), 0)::float8 AS revenue,
       count(*)::int AS orders, count(DISTINCT o.customer_id)::int AS customers,
       round(sum(o.revenue) / nullif(count(*), 0), 2)::float8 AS aov, sum(o.units)::int AS units,
       round(100 * max(r.returned) / nullif(sum(o.revenue), 0), 1)::float8 AS return_rate_pct,
       count(*) FILTER (WHERE o.customer_order_no = 1)::int AS new_customers
FROM o CROSS JOIN r"""

# Twelve 7-day buckets ending at "now" (sparklines) with the 28-day figures and their prior 28 days on every row.
KPI_WEEKS = f"""WITH o AS (SELECT s.*, ({AS_OF_DAY} - s.day) / 7 AS bucket FROM {SCOPED_ORDERS} s
                WHERE s.day > {AS_OF_DAY} - 84),
r AS (SELECT ({AS_OF_DAY} - day) / 7 AS bucket, sum(amount) AS returned FROM {SCOPED_RETURNS} x
      WHERE day > {AS_OF_DAY} - 84 GROUP BY 1),
weeks AS (
    SELECT bucket, {AS_OF_DAY} - 7 * bucket AS week_end, sum(revenue) AS revenue_week, count(*) AS orders_week,
           sum(revenue) / count(*) AS aov_week, count(DISTINCT customer_id) AS customers_week,
           count(*) FILTER (WHERE customer_order_no = 1) AS new_week
    FROM o GROUP BY bucket
), m AS (
    SELECT sum(revenue) FILTER (WHERE bucket < 4) AS revenue_28, sum(revenue) FILTER (WHERE bucket BETWEEN 4 AND 7)
           AS revenue_prev_28, count(*) FILTER (WHERE bucket < 4) AS orders_28,
           count(*) FILTER (WHERE bucket BETWEEN 4 AND 7) AS orders_prev_28,
           count(DISTINCT customer_id) FILTER (WHERE bucket < 4) AS customers_28,
           count(DISTINCT customer_id) FILTER (WHERE bucket BETWEEN 4 AND 7) AS customers_prev_28,
           count(*) FILTER (WHERE bucket < 4 AND customer_order_no = 1) AS new_28,
           count(*) FILTER (WHERE bucket BETWEEN 4 AND 7 AND customer_order_no = 1) AS new_prev_28
    FROM o
), rr AS (SELECT sum(returned) FILTER (WHERE bucket < 4) AS returned_28,
                 sum(returned) FILTER (WHERE bucket BETWEEN 4 AND 7) AS returned_prev_28 FROM r)
SELECT w.week_end, w.revenue_week::float8, w.orders_week, w.aov_week::float8, w.customers_week, w.new_week,
       (coalesce(r.returned, 0) / nullif(w.revenue_week, 0))::float8 AS return_rate_week,
       m.revenue_28::float8, m.revenue_prev_28::float8, m.orders_28, m.orders_prev_28,
       (m.revenue_28 / nullif(m.orders_28, 0))::float8 AS aov_28,
       (m.revenue_prev_28 / nullif(m.orders_prev_28, 0))::float8 AS aov_prev_28,
       m.customers_28, m.customers_prev_28, m.new_28, m.new_prev_28,
       (rr.returned_28 / nullif(m.revenue_28, 0))::float8 AS return_rate_28,
       (rr.returned_prev_28 / nullif(m.revenue_prev_28, 0))::float8 AS return_rate_prev_28
FROM weeks w LEFT JOIN r USING (bucket) CROSS JOIN m CROSS JOIN rr ORDER BY w.week_end"""

WEEKLY_REVENUE = f"""SELECT week, round(sum(revenue), 0)::float8 AS revenue, count(*)::int AS orders,
       count(DISTINCT customer_id)::int AS customers
FROM {SCOPED_ORDERS} s WHERE {in_period()} GROUP BY week ORDER BY week"""

WEEKDAY_HOURS = f"""SELECT hour, lpad(hour::text, 2, '0') AS hour_label, weekday,
       (ARRAY['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'])[weekday] AS weekday_name, count(*)::int AS orders
FROM {SCOPED_ORDERS} s WHERE {in_period()} GROUP BY hour, weekday"""

# Revenue per calendar month, one column per year (the period filter does not apply: always both years).
YEAR_OVER_YEAR = f"""SELECT extract(month FROM month)::int AS month_no, to_char(month, 'Mon') AS month_label,
       round(sum(revenue) FILTER (WHERE extract(year FROM month) = 2010), 0)::float8 AS y2010,
       round(sum(revenue) FILTER (WHERE extract(year FROM month) = 2011), 0)::float8 AS y2011
FROM {SCOPED_ORDERS} s GROUP BY 1, 2 ORDER BY 1"""

CAMPAIGNS = f"""SELECT campaign_id, name, channel, starts_on, days, target_region, target_segment, orders, customers,
       revenue::float8, baseline_revenue::float8, uplift_pct::float8, budget::float8
FROM {C}.campaign_results ORDER BY starts_on DESC"""

OPEN_ALERTS = f"""SELECT a.alert_id, a.title, a.subject_label, a.severity, a.first_seen, a.last_seen, a.hit_count,
       round(a.peak_value, 1)::float8 AS peak_value, a.rule_id,
       CASE WHEN a.subject_kind = 'product' THEN a.subject_id END AS stock_code,
       CASE WHEN a.subject_kind = 'customer' THEN a.subject_id END AS customer_id
FROM retail.alerts a
LEFT JOIN retail.customers c ON a.subject_kind = 'customer' AND c.customer_id = a.subject_id
LEFT JOIN retail.products p ON a.subject_kind = 'product' AND p.stock_code = a.subject_id
WHERE a.status = 'open' AND {country('coalesce(c.country, ' + "'${filter.country}'" + ')')}
  AND ('${{filter.category}}' = '' OR a.subject_kind = 'customer' OR p.category = '${{filter.category}}')
ORDER BY a.severity = 'high' DESC, a.last_seen - a.first_seen DESC, a.peak_value DESC"""

# --- Products tab -------------------------------------------------------------------------------------------------
PRODUCT_KPIS = f"""WITH p AS (SELECT s.*, ({AS_OF_DAY} - s.week) / 7 AS bucket FROM {SCOPED_PRODUCTS} s
                WHERE s.week > {AS_OF_DAY} - 91),
weeks AS (SELECT week, count(DISTINCT stock_code) FILTER (WHERE units_sold > 0) AS products_week,
                 sum(units_sold) AS units_week, sum(revenue) / nullif(sum(units_sold), 0) AS price_week,
                 sum(units_returned)::float8 / nullif(sum(units_sold), 0) AS unit_return_week
          FROM p GROUP BY week),
m AS (SELECT count(DISTINCT stock_code) FILTER (WHERE units_sold > 0 AND bucket < 4) AS products_28,
             count(DISTINCT stock_code) FILTER (WHERE units_sold > 0 AND bucket BETWEEN 4 AND 7) AS products_prev_28,
             sum(units_sold) FILTER (WHERE bucket < 4) AS units_28,
             sum(units_sold) FILTER (WHERE bucket BETWEEN 4 AND 7) AS units_prev_28,
             sum(revenue) FILTER (WHERE bucket < 4) / nullif(sum(units_sold) FILTER (WHERE bucket < 4), 0)
                 AS price_28,
             sum(revenue) FILTER (WHERE bucket BETWEEN 4 AND 7)
                 / nullif(sum(units_sold) FILTER (WHERE bucket BETWEEN 4 AND 7), 0) AS price_prev_28,
             sum(units_returned) FILTER (WHERE bucket < 4)::float8
                 / nullif(sum(units_sold) FILTER (WHERE bucket < 4), 0) AS unit_return_28,
             sum(units_returned) FILTER (WHERE bucket BETWEEN 4 AND 7)::float8
                 / nullif(sum(units_sold) FILTER (WHERE bucket BETWEEN 4 AND 7), 0) AS unit_return_prev_28
      FROM p),
stock AS (SELECT count(*) FILTER (WHERE stockout_days_28 > 0) AS out_of_stock,
                 count(*) FILTER (WHERE cover_days < 14) AS low_cover, sum(open_replenishments) AS open_orders
          FROM {C}.product_summary WHERE stock_tracked AND {category()})
SELECT w.week, w.products_week, w.units_week, w.price_week::float8, w.unit_return_week, m.products_28,
       m.products_prev_28, m.units_28, m.units_prev_28, m.price_28::float8, m.price_prev_28::float8,
       m.unit_return_28, m.unit_return_prev_28, s.out_of_stock, s.low_cover, s.open_orders
FROM weeks w CROSS JOIN m CROSS JOIN stock s WHERE w.week > {AS_OF_DAY} - 84 ORDER BY w.week"""

PRODUCT_TREE = f"""SELECT p.stock_code, left(s.description, 34) AS product, s.category,
       round(sum(p.revenue) - sum(p.returned_amount), 0)::float8 AS net_revenue
FROM {SCOPED_PRODUCTS} p JOIN {C}.product_summary s USING (stock_code) WHERE {in_period('p.week')}
GROUP BY p.stock_code, s.description, s.category HAVING sum(p.revenue) - sum(p.returned_amount) > 0
ORDER BY net_revenue DESC LIMIT 80"""

CATEGORIES = ("Kitchen and dining", "Home decor", "Bags and storage", "Paper and craft", "Lights and candles",
              "Toys and kids", "Seasonal", "Garden and outdoor", "Fashion and accessories", "Other")


def column_of(category_name: str) -> str:
    return category_name.lower().replace(" ", "_")


# One column per category (wide), so every category keeps its colour in the stacked chart.
CATEGORY_MONTHS = ("SELECT date_trunc('month', week)::date AS month, "
                   + ", ".join(f"round(sum(revenue) FILTER (WHERE category = '{c}'), 0)::float8 AS {column_of(c)}"
                               for c in CATEGORIES)
                   + f" FROM {SCOPED_PRODUCTS} p WHERE {in_period('week')} GROUP BY 1 ORDER BY 1")

TOP_PRODUCTS = f"""WITH cur AS (
    SELECT stock_code, sum(revenue) AS revenue, sum(returned_amount) AS returned, sum(units_sold) AS units,
           sum(orders) AS orders, sum(units_returned) AS units_returned
    FROM {SCOPED_PRODUCTS} p WHERE {in_period('week')} GROUP BY stock_code
), prev AS (
    SELECT stock_code, sum(revenue) AS revenue FROM {SCOPED_PRODUCTS} p
    WHERE week <= {AS_OF_DAY} - {PERIOD} AND week > {AS_OF_DAY} - 2 * {PERIOD} GROUP BY stock_code
)
SELECT c.stock_code, s.description, s.category, round(c.revenue - c.returned, 0)::float8 AS net_revenue,
       c.units::int, c.orders::int, round(100.0 * c.units_returned / nullif(c.units, 0), 1)::float8 AS return_rate_pct,
       round(100 * (c.revenue - p.revenue) / nullif(p.revenue, 0), 1)::float8 AS change_pct,
       s.cover_days::float8, s.stockout_days_28, s.open_alerts
FROM cur c JOIN {C}.product_summary s USING (stock_code) LEFT JOIN prev p USING (stock_code)
ORDER BY net_revenue DESC LIMIT 150"""

def clean_name(col: str) -> str:
    """A product name reduced to its words: no digits, no punctuation, no filler words, Christmas as Xmas."""
    words = f"regexp_replace(regexp_replace(upper({col}), 'CHRISTMAS', 'XMAS', 'g'), '[^A-Z ]+', ' ', 'g')"
    filler = f"regexp_replace({words}, '\\m(OF|IN|THE|AND|WITH|FOR|A|AN|S|T)\\M', ' ', 'g')"
    return f"btrim(regexp_replace({filler}, '\\s+', ' ', 'g'))"


def words(alias: str, *positions: int) -> str:
    """The given words of a cleaned name, in title case."""
    return "initcap(concat_ws(' ', " + ", ".join(f"split_part({alias}, ' ', {n})" for n in positions) + "))"


def caption(alias: str) -> str:
    """The node caption of a cleaned name: its first three words, or the last two of them when three run over 22
    characters."""
    parts = [f"split_part({alias}, ' ', {n})" for n in (1, 2, 3)]
    three = "concat_ws(' ', " + ", ".join(parts) + ")"
    two = "concat_ws(' ', " + ", ".join(parts[1:]) + ")"
    return f"initcap(CASE WHEN length({three}) > 22 THEN {two} ELSE {three} END)"


def told_apart(alias: str) -> str:
    """The first two words and the last one: the caption of a product whose caption is shared with another."""
    return (f"initcap(concat_ws(' ', split_part({alias}, ' ', 1), split_part({alias}, ' ', 2), "
            f"regexp_replace({alias}, '^.* ', '')))")


# The strongest product pairs by lift; the page parameter `pairs` (the limit filter beside the graph) bounds the
# drawing, the category filter keeps pairs touching the chosen category. The limit sits in a subquery because the
# server appends its own row limit to a statement that does not end in a plain number. Two products of one family
# (picnic basket large and small) would share a three-word caption: such a caption swaps its third word for the
# fourth, so no two nodes read alike.
PAIR_GRAPH = f"""WITH pairs AS (
    SELECT p.product_a AS source, p.product_b AS target, n.a_name, n.b_name, a.description AS source_title,
           b.description AS target_title, a.category AS source_group, b.category AS target_group,
           p.lift::float8 AS weight, p.lift::float8 AS lift, p.together, p.confidence_ab::float8 AS confidence_ab,
           p.lift || 'x' AS edge_label,
           CASE WHEN p.lift >= 6 THEN 'Strong lift' ELSE 'Regular lift' END AS affinity,
           CASE WHEN a.open_alerts > 0 THEN 'alert' END AS source_state,
           CASE WHEN b.open_alerts > 0 THEN 'alert' END AS target_state,
           a.net_revenue_365::float8 AS source_revenue, b.net_revenue_365::float8 AS target_revenue
    FROM {C}.product_pairs p JOIN {C}.product_summary a ON a.stock_code = p.product_a
    JOIN {C}.product_summary b ON b.stock_code = p.product_b
    CROSS JOIN LATERAL (SELECT {clean_name('a.description')} AS a_name, {clean_name('b.description')} AS b_name) n
    WHERE p.lift >= 3 AND ({category('a.category')} OR {category('b.category')})
    ORDER BY p.lift DESC, p.together DESC
    LIMIT least(coalesce(nullif('${{param.pairs}}', '')::int, 12), 60)
), names AS (
    SELECT source AS code, {caption('a_name')} AS label FROM pairs
    UNION ALL
    SELECT target, {caption('b_name')} FROM pairs
), twice AS (SELECT label FROM names GROUP BY label HAVING count(DISTINCT code) > 1)
SELECT p.source, p.target,
       CASE WHEN t.label IS NOT NULL THEN {told_apart('p.a_name')} ELSE {caption('p.a_name')} END AS source_label,
       CASE WHEN u.label IS NOT NULL THEN {told_apart('p.b_name')} ELSE {caption('p.b_name')} END AS target_label,
       p.source_title, p.target_title, p.source_group, p.target_group, p.weight, p.lift, p.together, p.confidence_ab,
       p.edge_label, p.affinity, p.source_state, p.target_state, p.source_revenue, p.target_revenue
FROM pairs p LEFT JOIN twice t ON t.label = {caption('p.a_name')} LEFT JOIN twice u ON u.label = {caption('p.b_name')}"""

CATEGORY_CHORD = f"""SELECT {short_category('category_a')} AS source, {short_category('category_b')} AS target,
       orders AS value
FROM {C}.category_pairs WHERE category_a <> 'Other' AND category_b <> 'Other' ORDER BY orders DESC"""

LOW_STOCK = f"""SELECT s.stock_code, p.description, s.warehouse_name, s.closing_units, s.backorder_units,
       s.forecast_daily_units::float8, s.cover_days::float8, s.reorder_point, s.stockout_days,
       (SELECT count(*) FROM retail.replenishment_orders r WHERE r.stock_code = s.stock_code
         AND r.warehouse_id = s.warehouse_id AND r.status <> 'received')::int AS open_orders
FROM {C}.stock_now s JOIN {C}.product_summary p USING (stock_code)
WHERE (s.stockout_days > 0 OR s.cover_days < 14) AND {category('p.category')}
ORDER BY s.stockout_days DESC, s.cover_days NULLS FIRST LIMIT 150"""
