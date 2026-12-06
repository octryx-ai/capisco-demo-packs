"""Customers, Cohorts, Returns and Countries tabs of the Commerce cockpit; their queries load when a tab opens."""
from __future__ import annotations

import json

import cockpit_sql_tabs as sql
from layout_kit import badge_column, chart, column_config, grid, page_link, query, scale_column
from widget_kit import (REGION_COLORS, STATUS_COLORS, bignumber, funnel, heatmap, kpi, lazy, place, sized, treemap,
                        world_map)

RED, AMBER, GREEN = "#e8a29b", "#f3d38c", "#9fd4b5"
SEGMENTS = list(sql.SEGMENT_ORDER)


def customers_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("customer_kpis", ds["Customers"], sql.CUSTOMER_KPIS, "Customer counts by segment and flag"),
        query("segments", ds["Customers"], sql.SEGMENTS, "Customers and revenue per RFM segment"),
        query("rfm_grid", ds["Customers"], sql.RFM_GRID, "Customers per recency and frequency score"),
        query("churn_risk", ds["Customers"], sql.CHURN_RISK, "High-value customers overdue for an order"),
        query("new_returning", ds["Orders"], sql.NEW_RETURNING, "Revenue of first, repeat and guest orders"))]
    tiles = [kpi("cu-active", "Active 365 d", "customer_kpis", 2, "active", icon="Users"),
             kpi("cu-champions", "Champions", "customer_kpis", 2, "champions", icon="Crown"),
             kpi("cu-risk", "At risk", "customer_kpis", 2, "at_risk", icon="UserMinus"),
             kpi("cu-churn", "Churn alerts", "customer_kpis", 2, "churn_alerts", icon="BellRing"),
             kpi("cu-repeat", "Repeat buyers", "customer_kpis", 2, "repeat_rate_pct", unit="%", decimals="1",
                       icon="Repeat"),
             kpi("cu-value", "Revenue / customer", "customer_kpis", 2, "revenue_per_customer", unit="GBP",
                       icon="Wallet")]
    segments = chart("cu-segments", "Customers by segment", "segments", 0, 5, "segment", "customers", "bar",
                     orientation="horizontal", height="330", valueLabels="all", colors="#a3492f")
    rfm = heatmap("cu-rfm", "Recency × frequency", "rfm_grid", 3, "frequency", "recency", "customers", 370,
                  x_sort="f_score", y_sort="r_score")
    value = treemap("cu-value-tree", "Revenue by segment", "segments", 4, "segment", "revenue_365", "", 370)
    mix = chart("cu-mix", "First and repeat orders", "new_returning", 0, 12, "week",
                "repeat_orders,first_orders,guest_orders", "bar", stacked="true", xFormat="date", height="280",
                yFormat="compact", colors="#a3492f,#3aa0c8,#c3cad3", seriesLabels=json.dumps(
                    {"repeat_orders": "Repeat orders", "first_orders": "First orders", "guest_orders": "Guests"}))
    churn = grid("cu-churn-grid", "Churn risk", "churn_risk", 0, 12, {
        "customer_id": column_config("Customer", width=105, sticky=True),
        "severity": badge_column("Severity", ["high", "medium"], 95), "country": column_config("Country", width=135),
        "segment": badge_column("Segment", SEGMENTS, 150),
        "revenue_365": column_config("Revenue 365 d", "number", 120, decimals=0),
        "last_order_at": column_config("Last order", "timestamp", 165),
        "recency_days": column_config("Days since", "number", 100, decimals=0),
        "median_gap_days": column_config("Usual gap d", "number", 110, decimals=0),
        "orders_365": column_config("Orders 365 d", "number", 115, decimals=0),
        "flagged_since": column_config("Flagged since", "timestamp", 165),
        "orders": {"title": "Orders", "audience": "optional", "hidden": True}},
        page_size=10, max_height=440, enableFilter="false",
        linkColumns={"customer_id": page_link(ids["Customer 360"], "customer_id", "customer_id")})
    rows = [tiles, [segments, rfm, value], [mix], [churn]]
    return place(rows, "customers"), queries


def cohorts_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("cohort_grid", ds["Cohorts"], sql.COHORT_GRID, "Retention and revenue per cohort and month",
              limit=1000),
        query("retention_curves", ds["Cohorts"], sql.RETENTION_CURVES, "Average retention by cohort group"),
        query("cohort_sizes", ds["Cohorts"], sql.COHORT_SIZES, "New customers per month"))]
    retention = heatmap("ch-retention", "Retention by cohort", "cohort_grid", 12, "month_label", "cohort",
                        "retention_pct", 680, x_sort="months_since", y_sort="cohort_month", agg="avg")
    curves = chart("ch-curves", "Retention curves", "retention_curves", 0, 6, "months_since",
                   "first_month,h1_2010,h2_2010,y2011", "line", yFormat="percent:0", yMin="0", yMax="0.6", height="300",
                   colors="#9aa3ad,#d5a582,#a3492f,#3aa0c8", seriesLabels=json.dumps(
                       {"first_month": "Dec 2009 (incl. earlier)", "h1_2010": "Jan-Jun 2010",
                        "h2_2010": "Jul-Dec 2010", "y2011": "2011"}))
    sizes = chart("ch-sizes", "New customers", "cohort_sizes", 0, 6, "month", "new_customers", "bar",
                  y2Fields="first_month_revenue", y2ChartType="line", xFormat="month", height="300",
                  colors="#a3492f,#d79535", y2Format="compact",
                  seriesLabels=json.dumps({"new_customers": "New customers", "first_month_revenue": "First month GBP"}))
    value = heatmap("ch-value", "Revenue per customer", "cohort_grid", 12, "month_label", "cohort",
                    "revenue_per_customer", 680, x_sort="months_since", y_sort="cohort_month", agg="avg")
    return place([[retention], [curves, sizes], [value]], "cohorts"), queries


def returns_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("return_kpis", ds["Refund requests"], sql.RETURN_KPIS, "Refund figures, 28 days and 12 weeks"),
        query("returns_weekly", ds["Returns"], sql.RETURNS_WEEKLY, "Returned value and return rate per week"),
        query("reasons", ds["Refund requests"], sql.REASONS, "Refund requests per reason"),
        query("category_returns", ds["Returns"], sql.CATEGORY_RETURN_GRID, "Return rate per category and month"),
        query("refund_funnel", ds["Refund requests"], sql.REFUND_FUNNEL, "Manual requests from asked to paid"),
        query("return_spikes", ds["Retail alerts"], sql.RETURN_SPIKES, "Return rate spikes per product"),
        query("deciders", ds["Refund requests"], sql.DECIDERS, "Decisions per person"))]
    week = "vs prior 28 d"
    tiles = [
        bignumber("cr-requests", "Refund requests", "return_kpis", 2, "requests_28", "requests_prev_28",
                  "requests_week", "week_end", "integer", compare_label=week, invert=True),
        bignumber("cr-amount", "Refund amount", "return_kpis", 2, "amount_28", "amount_prev_28", "amount_week",
                  "week_end", "currency:GBP:0", compare_label=week, invert=True),
        bignumber("cr-rate", "Returned", "kpi_weeks", 2, "return_rate_28", "return_rate_prev_28", "return_rate_week",
                  "week_end", "percent", compare_label=week, invert=True),
        kpi("cr-decide", "To decide", "return_kpis", 2, "to_decide", icon="Hourglass"),
        kpi("cr-approval", "Approval rate", "return_kpis", 2, "approval_rate_pct", unit="%", decimals="1",
                  icon="CircleCheck"),
        kpi("cr-lead", "Decision time", "return_kpis", 2, "median_decision_hours", unit="h", decimals="1",
                  icon="Timer")]
    weekly = chart("cr-weekly", "Returns per week", "returns_weekly", 0, 8, "week", "returned", "bar",
                   y2Fields="return_rate_pct", y2ChartType="line", xFormat="date", height="300", yFormat="compact",
                   colors="#d0562f,#3b6fb6", seriesLabels=json.dumps({"returned": "Returned GBP",
                                                                       "return_rate_pct": "Returned %"}))
    reasons = chart("cr-reasons", "Reasons", "reasons", 0, 4, "reason", "requests", "bar", orientation="horizontal",
                    height="300", valueLabels="all", colors="#d0562f")
    grid_map = heatmap("cr-categories", "Returned % by category", "category_returns", 7, "month_label", "category",
                       "return_rate_pct", 360, x_sort="month", agg="avg")
    flow = funnel("cr-funnel", "Manual refunds", "refund_funnel", 5, 360)
    spikes = grid("cr-spikes", "Return rate spikes", "return_spikes", 0, 8, {
        "stock_code": column_config("Code", width=95, sticky=True),
        "description": column_config("Product", width=230), "status": badge_column("Status", ["open", "closed"], 90),
        "severity": badge_column("Severity", ["high", "medium"], 95),
        "rate_pct": column_config("Rate %", "number", 85, decimals=1),
        "baseline_pct": column_config("Usual %", "number", 90, decimals=1),
        "units_returned": column_config("Units back", "number", 100, decimals=0),
        "last_seen": column_config("Last hit", "timestamp", 165),
        "category": {"title": "Category", "audience": "optional", "hidden": True},
        "hit_count": {"title": "Weeks", "audience": "optional", "hidden": True},
        "first_seen": {"title": "First hit", "audience": "optional", "hidden": True}},
        page_size=10, max_height=440, enableFilter="false",
        linkColumns={"stock_code": page_link(ids["Product 360"], "stock_code", "stock_code")})
    people = chart("cr-people", "Decisions by person", "deciders", 0, 4, "person", "approved,rejected", "bar",
                   orientation="horizontal", stacked="true", height="400",
                   colors=f"{STATUS_COLORS['approved']},{STATUS_COLORS['rejected']}",
                   seriesLabels=json.dumps({"approved": "Approved", "rejected": "Rejected"}))
    rows = [tiles, [weekly, reasons], [grid_map, flow], [spikes, people]]
    return place(rows, "returns"), queries


def countries_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("export_map", ds["Orders"], sql.EXPORT_MAP, "Revenue per country outside the United Kingdom"),
        query("region_months", ds["Orders"], sql.REGION_MONTHS, "Revenue per month and region"),
        query("country_table", ds["Countries"], sql.COUNTRY_TABLE, "Revenue, growth and returns per country"),
        query("country_category", ds["Orders"], sql.COUNTRY_CATEGORY, "Category share of revenue per country"))]
    exports = world_map("cn-map", "Export revenue", "export_map", 7, "iso2", "revenue", "europe", "compact", 460)
    regions = sized(chart("cn-regions", "Revenue by region", "region_months", 0, 5, "month", "uk,europe,rest", "bar",
                    stacked="true", xFormat="month", height="410", yFormat="compact",
                    colors=",".join(REGION_COLORS[r] for r in ("United Kingdom", "Europe", "Rest of world")),
                    seriesLabels=json.dumps({"uk": "United Kingdom", "europe": "Europe", "rest": "Rest of world"})),
                    460)
    table = grid("cn-table", "Countries", "country_table", 0, 12, {
        "country": column_config("Country", width=190, sticky=True), "region": column_config("Region", width=140),
        "revenue": column_config("Revenue", "number", 115, decimals=0),
        "share_pct": column_config("Share %", "number", 90, decimals=2),
        "growth_pct": scale_column("Growth %", [(-20, RED), (0, AMBER), (20, GREEN)], 100, decimals=1),
        "orders": column_config("Orders", "number", 85, decimals=0),
        "customers": column_config("Customers", "number", 105, decimals=0),
        "aov": column_config("Avg order", "number", 100, decimals=0),
        "return_rate_pct": scale_column("Returned %", [(0, GREEN), (4, AMBER), (10, RED)], 110, decimals=1),
        "iso2": {"title": "ISO", "audience": "optional", "hidden": True}},
        page_size=15, max_height=560, enableFilter="false")
    mix = heatmap("cn-mix", "Category mix", "country_category", 12, "category", "country", "share_pct", 470,
                  y_sort="home_first", agg="avg")
    rows = [[exports, regions], [table], [mix]]
    return place(rows, "countries"), queries


BUILDERS = (customers_tab, cohorts_tab, returns_tab, countries_tab)
