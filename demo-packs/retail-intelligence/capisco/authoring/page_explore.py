"""The studio's analytical workbench: a sales pivot and daily calendar, the basket graph, journeys, cohorts, returns
and markets. Every tab shows at most four visuals; the tables behind them sit on the Details tab."""
from __future__ import annotations

import cockpit_sql as sql
import cockpit_sql_tabs as tabs_sql
import page_cockpit as legacy
import page_cockpit_tabs as analytics
from layout_kit import as_json, filterbar, footnote, heading, page, query, row, select_filter, widget
from widget_kit import affinity_graph, lazy, place, sized, tabbed, world_map

C = sql.C
TABS = [("overview", "Sales"), ("products", "Baskets"), ("customers", "Journeys"), ("cohorts", "Cohorts"),
        ("returns", "Returns analysis"), ("countries", "Markets"), ("details", "Details")]

SALES = f"""SELECT c.category, to_char(o.day, 'YYYY "Q"Q') AS quarter,
       sum(c.revenue)::float8 AS revenue, sum(c.units)::int AS units
FROM {C}.orders o JOIN {C}.order_categories c USING (invoice_no)
WHERE {sql.in_period('o.day')} AND {sql.country('o.country')} AND {sql.category('c.category')}
GROUP BY 1, 2"""

CALENDAR = f"""WITH days AS (
    SELECT generate_series(greatest({sql.AS_OF_DAY} - {sql.PERIOD} + 1, (SELECT first_day FROM {C}.clock)),
                           {sql.AS_OF_DAY}, interval '1 day')::date AS day
), sales AS (
    SELECT day, sum(revenue)::float8 AS revenue FROM {sql.SCOPED_ORDERS} o
    WHERE {sql.in_period()} GROUP BY day
)
SELECT d.day, coalesce(s.revenue, 0) AS revenue FROM days d LEFT JOIN sales s USING (day) ORDER BY d.day"""

# Use actual purchase ordinals. A third order before the data cutoff is observed repeat, and the
# 90-day window avoids calling customers with incomplete follow-up churned.
JOURNEY = f"""WITH firsts AS (
    SELECT o.customer_id, o.invoice_no, o.day FROM {C}.orders o
    WHERE o.customer_order_no = 1 AND {sql.in_period('o.day')} AND {sql.country('o.country')}
), purchases AS (
    SELECT f.customer_id, f.invoice_no AS first_invoice, f.day AS first_day,
           s.invoice_no AS second_invoice, s.day AS second_day, t.invoice_no AS third_invoice
    FROM firsts f
    LEFT JOIN {C}.orders s ON s.customer_id = f.customer_id AND s.customer_order_no = 2
    LEFT JOIN {C}.orders t ON t.customer_id = f.customer_id AND t.customer_order_no = 3
), needed AS (
    SELECT first_invoice AS invoice_no FROM purchases
    UNION
    SELECT second_invoice FROM purchases WHERE second_invoice IS NOT NULL
), dominant AS (
    SELECT DISTINCT ON (c.invoice_no) c.invoice_no, c.category
    FROM {C}.order_categories c JOIN needed USING (invoice_no)
    ORDER BY c.invoice_no, c.revenue DESC, c.category
), steps AS (
    SELECT 'First · ' || {sql.short_category('a.category')} AS first, CASE WHEN b.category IS NULL
                THEN 'No second order' ELSE 'Second · ' || {sql.short_category('b.category')} END AS second,
           CASE WHEN p.third_invoice IS NOT NULL THEN 'Repeat · 3+ orders'
                WHEN {sql.AS_OF_DAY} - coalesce(p.second_day, p.first_day) >= 90 THEN 'Churn proxy · 90+ days'
                ELSE 'Under 90 days observed' END AS outcome
    FROM purchases p
    JOIN dominant a ON a.invoice_no = p.first_invoice
    LEFT JOIN dominant b ON b.invoice_no = p.second_invoice
    WHERE {sql.category('a.category')}
)
SELECT first AS source, second AS target, count(*)::int AS customers FROM steps GROUP BY 1, 2
UNION ALL
SELECT second, outcome, count(*)::int FROM steps GROUP BY 1, 2
ORDER BY 1, 2"""

# Observed calendar months without activity are zero. Right-censored months have no cell.
TRIANGLE = f"""WITH starts AS (
    SELECT cohort_month, customers FROM {C}.cohort_activity WHERE months_since = 0
), months AS (
    SELECT s.*, m.month::date AS month FROM starts s CROSS JOIN LATERAL
    generate_series(s.cohort_month, date_trunc('month', {sql.AS_OF_DAY}), interval '1 month') AS m(month)
)
SELECT to_char(m.cohort_month, 'YYYY-MM') AS cohort, to_char(
       (extract(year FROM age(m.month, m.cohort_month)) * 12
        + extract(month FROM age(m.month, m.cohort_month))), 'FM00') AS month_index,
       (coalesce(a.customers, 0)::numeric / m.customers)::float8 AS retention
FROM months m LEFT JOIN {C}.cohort_activity a USING (cohort_month, month)
ORDER BY m.cohort_month, m.month"""

EXPORT_FLOWS = f"""SELECT 'GB' AS origin, iso2 AS destination, revenue, 54.0::float8 AS lat, -2.0::float8 AS lon FROM ({tabs_sql.EXPORT_MAP}) e
ORDER BY revenue DESC LIMIT 15"""

# The analysis tabs keep at most four visuals; every other widget of the former tabs moves to Details.
# Each entry: tab id, the builder of the former tab, its rows as [(widget id, column span)], the ids that move.
PLAN = [
    ("overview", legacy.overview_tab, [[("co-weekly", 7), ("co-yoy", 5)]], ["co-campaigns", "co-alerts"]),
    ("products", legacy.products_tab, [[("cp-tree", 6), ("cp-chord", 6)]], ["cp-low-stock"]),
    ("customers", analytics.customers_tab, [[("cu-segments", 4), ("cu-rfm", 4), ("cu-value-tree", 4)]],
     ["cu-churn-grid"]),
    ("cohorts", analytics.cohorts_tab, [[("ch-curves", 6), ("ch-sizes", 6)]], []),
    ("returns", analytics.returns_tab, [[("cr-weekly", 8), ("cr-reasons", 4)], [("cr-categories", 7), ("cr-funnel", 5)]],
     ["cr-spikes"]),
    ("countries", analytics.countries_tab, [[("cn-regions", 6), ("cn-mix", 6)]], []),
]
# The Details tab holds the five worklists, two per row under the alerts. The country table and the order mix
# chart are gone: the choropleth and the region chart carry the same figures, and each has its Table view.
DETAILS = [[("co-alerts", 12)], [("cp-low-stock", 6), ("cr-spikes", 6)], [("cu-churn-grid", 6), ("co-campaigns", 6)]]
# The limit filter of the basket graph: how many of the strongest pairs the query returns.
PAIR_LIMITS = [("8", "8 pairs"), ("12", "12 pairs"), ("20", "20 pairs"), ("30", "30 pairs")]


def pivot(widget_id, title, name, rows, cols, measures, **extra):
    return widget(widget_id, "pivot", 0, 12, title, queryName=name, rows=rows, cols=cols,
                  measures=as_json(measures), showSubtotals="false", heat="true", **extra)


def pairs_filter():
    """A dropdown beside the graph; the choice is the page parameter the pair query reads."""
    return widget("basket-pairs", "select", 0, 3, "", label="Pairs shown", labelPosition="inline",
                  pageParam="pairs", defaultValue="12", options=as_json([{"value": v, "label": l} for v, l in PAIR_LIMITS]))


def split(builder, ds, ids, keep, detail):
    """The former tab's widgets: the rows of the analysis tab, the ones that move to Details, all its queries."""
    widgets, queries = builder(ds, ids)
    by_id = {w["id"]: w for w in widgets}
    rows = [[dict(by_id[i], columnSpan=span) for i, span in row] for row in keep]
    return rows, [by_id[i] for i in detail], queries


def explore(ds: dict, ids: dict) -> dict:
    queries = [
        query("country_options", ds["Countries"], sql.COUNTRY_OPTIONS, "Countries for Explore"),
        query("category_options", ds["Products"], sql.CATEGORY_OPTIONS, "Merchandise categories"),
        query("sales_pivot", ds["Order categories"], SALES, "Goods sales by category and quarter"),
        query("daily_revenue", ds["Orders"], CALENDAR, "Daily goods revenue in the selected period", limit=800),
        lazy(query("journey", ds["Orders"], JOURNEY, "Customers by first, second and follow-up purchase")),
        lazy(query("cohort_triangle", ds["Cohorts"], TRIANGLE, "Retention by cohort and observed month", limit=800)),
        lazy(query("export_flows", ds["Orders"], EXPORT_FLOWS, "Fifteen largest export markets")),
    ]
    filters = filterbar("explore-scope", [
        {"name": name, "label": label, "type": "select", "optionsQuery": name + "_options",
         "valueField": "value", "labelField": "label"} for name, label in (("country", "Country"), ("category", "Category"))
    ] + [select_filter("period", "Period", legacy.PERIODS, "364") | {"allowAll": False}])
    leads = {
        "overview": [
            [pivot("sales-pivot", "Sales by category & quarter", "sales_pivot", "category", "quarter", [
                {"field": "revenue", "label": "Revenue GBP", "agg": "sum", "format": "integer"},
                {"field": "units", "label": "Units", "agg": "sum", "format": "integer"}])],
            [sized(widget("daily-revenue", "calendarheatmap", 0, 12, "Daily revenue", queryName="daily_revenue",
                          dateField="day", valueField="revenue", valueFormat="currency:GBP:0", colorSteps="7"), 274)],
        ],
        "products": [
            [pairs_filter()],
            [affinity_graph("basket-network", "Products bought together", "pair_graph", 12, 1000,
                            page_id=ids["Product 360"], wide=True, edge_labels=True, style="solid")],
        ],
        "customers": [
            [sized(widget("customer-journey", "sankey", 0, 12, "First to third purchase", queryName="journey",
                          sourceField="source", targetField="target", valueField="customers", chartHeight="420"), 480)],
        ],
        "cohorts": [
            [pivot("cohort-triangle", "Retention by cohort", "cohort_triangle", "cohort", "month_index",
                   [{"field": "retention", "label": "Active", "agg": "max", "format": "percent"}],
                   showRowTotals="false", showColumnTotals="false")],
        ],
        "countries": [
            [world_map("cn-map", "Export revenue", "export_map", 6, "iso2", "revenue", "europe", "compact", 460),
             sized(widget("export-flows", "geomap", 6, 6, "Export destinations", queryName="export_flows",
                          mapLayer="flows", basemap="outline", fromField="origin", toField="destination",
                          valueField="revenue", valueFormat="currency:GBP:0"), 460)],
        ],
    }
    body, moved, tab_queries = [], {}, []
    for tab, builder, keep, detail in PLAN:
        rows, extra, queries_of_tab = split(builder, ds, ids, keep, detail)
        body += place(leads.get(tab, []) + rows, tab)
        tab_queries += queries_of_tab
        for widget_def in extra:
            moved[widget_def["id"]] = widget_def
    details = [[dict(moved[i], columnSpan=span) for i, span in row] for row in DETAILS]
    body += place(details, "details")
    # Only the queries a placed widget reads travel with the page; a query no Sales widget reads waits for its tab.
    used = {w["properties"].get("queryName") for w in body}
    on_sales = {w["properties"].get("queryName") for w in body if w["properties"].get("sectionTab") == "overview"}
    queries += [q if q["name"] in on_sales else lazy(q) for q in tab_queries if q["name"] in used]
    head = row("explore-head", [heading("explore-title", "Explore", level="h1", icon="Table2"), filters],
               columnFlow="stack")
    return page("Explore", [head, tabbed("explore-tabs", TABS, body, "overview"),
                           row("explore-foot", [footnote("cc-footer", legacy.FOOTER)])], queries)
