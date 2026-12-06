"""Sales and basket analyses used by Explore."""
from __future__ import annotations

import json

import cockpit_sql as sql
from layout_kit import (badge_column, chart, column_config, grid, page_link, query, scale_column)
from widget_kit import (CATEGORY_COLORS, affinity_graph, bignumber, chord, heatmap, kpi, lazy, place,
                        treemap)

PERIODS = [("28", "Last 4 weeks"), ("91", "Last 13 weeks"), ("364", "Last 52 weeks"), ("9999", "All 2 years")]
# The one line of attribution on the page (footer of the cockpit).
FOOTER = "Invoices: Online Retail II (UCI, CC BY 4.0) · stock, campaigns, refunds synthetic · now = 9 Dec 2011"
RED, AMBER, GREEN = "#e8a29b", "#f3d38c", "#9fd4b5"
WEEK = "vs prior 28 d"


def overview_tab(ds: dict, ids: dict) -> tuple:
    queries = [
        query("kpi_weeks", ds["Orders"], sql.KPI_WEEKS, "28-day figures and 12 weekly buckets for the tiles"),
        query("weekly_revenue", ds["Orders"], sql.WEEKLY_REVENUE, "Revenue and orders per week"),
        query("weekday_hours", ds["Orders"], sql.WEEKDAY_HOURS, "Orders by weekday and hour"),
        query("year_over_year", ds["Orders"], sql.YEAR_OVER_YEAR, "Revenue per month, 2010 against 2011"),
        query("campaigns", ds["Campaign results"], sql.CAMPAIGNS, "Campaign windows against the 28 days before"),
        query("open_alerts", ds["Retail alerts"], sql.OPEN_ALERTS, "Open rule alerts", limit=500),
    ]
    tiles = [
        bignumber("co-revenue", "Revenue", "kpi_weeks", 2, "revenue_28", "revenue_prev_28", "revenue_week",
                  "week_end", "currency:GBP:0", compare_label=WEEK),
        bignumber("co-orders", "Orders", "kpi_weeks", 2, "orders_28", "orders_prev_28", "orders_week", "week_end",
                  "integer", compare_label=WEEK),
        bignumber("co-aov", "Avg order", "kpi_weeks", 2, "aov_28", "aov_prev_28", "aov_week", "week_end",
                  "currency:GBP:0", compare_label=WEEK),
        bignumber("co-customers", "Active customers", "kpi_weeks", 2, "customers_28", "customers_prev_28",
                  "customers_week", "week_end", "integer", compare_label=WEEK),
        bignumber("co-new", "New customers", "kpi_weeks", 2, "new_28", "new_prev_28", "new_week", "week_end",
                  "integer", compare_label=WEEK),
        bignumber("co-returns", "Returned", "kpi_weeks", 2, "return_rate_28", "return_rate_prev_28",
                  "return_rate_week", "week_end", "percent", compare_label=WEEK, invert=True),
    ]
    weekly = chart("co-weekly", "Revenue per week", "weekly_revenue", 0, 8, "week", "revenue", "bar",
                   y2Fields="orders", y2ChartType="line", xFormat="date", colors="#a3492f,#d79535", height="330",
                   yFormat="compact", tooltipTotal="false",
                   seriesLabels=json.dumps({"revenue": "Revenue GBP", "orders": "Orders"}))
    hours = heatmap("co-hours", "Orders by hour", "weekday_hours", 4, "hour_label", "weekday_name", "orders", 370,
                    x_sort="hour", y_sort="weekday")
    yoy = chart("co-yoy", "Year over year", "year_over_year", 0, 5, "month_label", "y2010,y2011", "line",
                colors="#d5a582,#a3492f", height="300", yFormat="compact",
                seriesLabels=json.dumps({"y2010": "2010", "y2011": "2011"}))
    campaigns = grid("co-campaigns", "Campaigns", "campaigns", 0, 7, {
        "name": column_config("Campaign", width=250, sticky=True), "starts_on": column_config("Start", "date"),
        "days": column_config("Days", "number", 65, decimals=0),
        "revenue": column_config("Revenue", "number", 100, decimals=0),
        "uplift_pct": scale_column("Uplift %", [(-20, RED), (0, AMBER), (20, GREEN)], 90, decimals=1),
        "baseline_revenue": column_config("Baseline", "number", 95, decimals=0),
        "channel": {"title": "Channel", "audience": "optional", "hidden": True},
        "target_region": {"title": "Target", "audience": "optional", "hidden": True},
        "orders": {"title": "Orders", "audience": "optional", "hidden": True},
        "budget": {"title": "Budget", "audience": "optional", "hidden": True},
        "target_segment": {"title": "Segment", "audience": "optional", "hidden": True},
        "customers": {"title": "Customers", "audience": "optional", "hidden": True},
        "campaign_id": {"title": "Id", "audience": "internal", "hidden": True}},
        page_size=10, max_height=340, enableFilter="false", rowHeight="32", headerHeight="34")
    alerts = grid("co-alerts", "Open alerts", "open_alerts", 0, 12, {
        "subject_label": column_config("Subject", width=300, sticky=True),
        "title": column_config("Rule", width=320), "severity": badge_column("Severity", ["high", "medium"], 100),
        "first_seen": column_config("Since", "timestamp", 165), "hit_count": column_config("Weeks", "number", 80,
                                                                                           decimals=0),
        "peak_value": column_config("Peak", "number", 85, decimals=1),
        "stock_code": column_config("Product", width=100), "customer_id": column_config("Customer", width=100),
        "rule_id": {"title": "Rule id", "audience": "optional", "hidden": True},
        "last_seen": {"title": "Last hit", "audience": "internal", "hidden": True},
        "alert_id": {"title": "Alert", "audience": "optional", "hidden": True}},
        page_size=10, max_height=440, enableFilter="false",
        linkColumns={"stock_code": page_link(ids["Product 360"], "stock_code", "stock_code"),
                     "customer_id": page_link(ids["Customer 360"], "customer_id", "customer_id")})
    rows = [tiles, [weekly, hours], [yoy, campaigns], [alerts]]
    return place(rows, "overview"), queries


def products_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("product_kpis", ds["Product weeks"], sql.PRODUCT_KPIS, "Product figures, 28 days and 12 weeks"),
        query("product_tree", ds["Product weeks"], sql.PRODUCT_TREE, "Net revenue of the top products", limit=100),
        query("category_months", ds["Product weeks"], sql.CATEGORY_MONTHS, "Revenue per month and category"),
        query("top_products", ds["Products"], sql.TOP_PRODUCTS, "Top products of the period", limit=200),
        query("pair_graph", ds["Product pairs"], sql.PAIR_GRAPH, "Strongest product pairs by lift"),
        query("category_chord", ds["Product pairs"], sql.CATEGORY_CHORD, "Orders holding two categories"),
        query("low_stock", ds["Stock levels"], sql.LOW_STOCK, "Products out of stock or low at a hub", limit=200))]
    tiles = [
        bignumber("cp-products", "Products sold", "product_kpis", 2, "products_28", "products_prev_28",
                  "products_week", "week", "integer", compare_label=WEEK),
        bignumber("cp-units", "Units", "product_kpis", 2, "units_28", "units_prev_28", "units_week", "week",
                  "compact", compare_label=WEEK),
        bignumber("cp-price", "Avg unit price", "product_kpis", 2, "price_28", "price_prev_28", "price_week", "week",
                  "currency:GBP:2", compare_label=WEEK),
        bignumber("cp-returned", "Units returned", "product_kpis", 2, "unit_return_28", "unit_return_prev_28",
                  "unit_return_week", "week", "percent", compare_label=WEEK, invert=True),
        kpi("cp-out", "Out of stock 28 d", "product_kpis", 2, "out_of_stock", icon="PackageX"),
        kpi("cp-low", "Cover under 14 d", "product_kpis", 2, "low_cover", icon="PackageMinus"),
    ]
    tree = treemap("cp-tree", "Net revenue by product", "product_tree", 7, "product", "net_revenue", "category", 420)
    months = chart("cp-months", "Revenue by category", "category_months", 0, 5, "month",
                   ",".join(sql.column_of(c) for c in sql.CATEGORIES), "bar", stacked="true", xFormat="month",
                   colors=",".join(CATEGORY_COLORS[c] for c in sql.CATEGORIES), height="380", yFormat="compact",
                   seriesLabels=json.dumps({sql.column_of(c): c for c in sql.CATEGORIES}))
    top = grid("cp-top", "Top products", "top_products", 0, 12, {
        "stock_code": column_config("Code", width=95, sticky=True),
        "description": column_config("Product", width=300), "category": column_config("Category", width=170),
        "net_revenue": column_config("Net revenue", "number", 115, decimals=0),
        "change_pct": scale_column("Change %", [(-30, RED), (0, AMBER), (30, GREEN)], 100, decimals=1),
        "units": column_config("Units", "number", 90, decimals=0),
        "orders": column_config("Orders", "number", 85, decimals=0),
        "return_rate_pct": scale_column("Returned %", [(0, GREEN), (5, AMBER), (15, RED)], 110, decimals=1),
        "cover_days": column_config("Cover d", "number", 85, decimals=0),
        "stockout_days_28": column_config("Out d 28", "number", 90, decimals=0),
        "open_alerts": column_config("Alerts", "number", 75, decimals=0)},
        page_size=15, max_height=560, enableFilter="false",
        linkColumns={"stock_code": page_link(ids["Product 360"], "stock_code", "stock_code"),
                     "description": page_link(ids["Product 360"], "stock_code", "stock_code")})
    pairs = affinity_graph("cp-pairs", "Bought together", "pair_graph", 7, 480)
    affinity = chord("cp-chord", "Category affinity", "category_chord", 5, 480)
    low = grid("cp-low-stock", "Low stock", "low_stock", 0, 12, {
        "stock_code": column_config("Code", width=95, sticky=True),
        "description": column_config("Product", width=300), "warehouse_name": column_config("Hub", width=190),
        "closing_units": column_config("Stock", "number", 85, decimals=0),
        "backorder_units": column_config("Backorder", "number", 105, decimals=0),
        "cover_days": scale_column("Cover d", [(0, RED), (7, AMBER), (14, GREEN)], 90, decimals=0),
        "forecast_daily_units": column_config("Per day", "number", 85, decimals=1),
        "reorder_point": column_config("Reorder at", "number", 100, decimals=0),
        "stockout_days": column_config("Out days", "number", 90, decimals=0),
        "open_orders": column_config("Open POs", "number", 100, decimals=0)},
        page_size=10, max_height=440, enableFilter="false",
        linkColumns={"stock_code": page_link(ids["Product 360"], "stock_code", "stock_code")})
    rows = [tiles, [tree, months], [top], [pairs, affinity], [low]]
    return place(rows, "products"), queries
