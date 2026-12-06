"""Product 360 page (page parameter stock_code): profile, 28-day figures, demand, buyers, companions, stock, returns."""
from __future__ import annotations

import json

import product_sql as sql
from page_catalogue import catalogue_cards
from layout_kit import badge_column, chart, column_config, grid, heading, page, page_link, query, record, row, widget
from widget_kit import affinity_graph, lazy, place, tabbed, world_map

TABS = [("overview", "Overview"), ("stock", "Stock"), ("returns", "Returns")]
CHOSEN = "{{params.stock_code}}"


def picker(ds: dict, ids: dict) -> tuple:
    cards, queries = catalogue_cards(ds, ids)
    for container in cards:
        container["visibleWhen"] = "{{queries.pick_needed.data.length}}"
    queries.append(query("pick_needed", ds["Products"], sql.PICK_NEEDED, "No product code is selected"))
    return cards, queries


def header(ds: dict) -> tuple:
    queries = [query("profile", ds["Products"], sql.PROFILE, "The chosen product", limit=1)]
    profile = record("p-profile", "Product details", "profile", 0, 8, [
        {"field": "list_price", "label": "Price GBP", "type": "number", "decimals": 2},
        {"field": "on_sale_since", "label": "On sale since", "type": "date"},
        {"field": "last_sale", "label": "Last sale", "type": "date"},
        {"field": "revenue_rank", "label": "Rank", "type": "number"},
        {"field": "stock_units", "label": "Stock", "type": "number"},
        {"field": "cover_days", "label": "Cover days", "type": "number"},
        {"field": "open_alerts", "label": "Open alerts", "type": "number"}],
        variant="grid", density="compact", timeZone="UTC")
    hero = widget("p-hero", "card", 0, 4, "<strong>{{queries.profile.data[0].description}}</strong>",
                  title="Product 360", subtitle="{{queries.profile.data[0].category}}",
                  footer="{{queries.profile.data[0].stock_code}}", icon="PackageOpen", iconColor="#a3492f",
                  background="#f6e3d6", padding="20")
    container = row("p-head", place([[hero, profile]]), columnFlow="rows", stackGap=10, visibleWhen=CHOSEN)
    return container, queries


def overview_tab(ds: dict, ids: dict) -> tuple:
    queries = [
        query("weekly", ds["Product weeks"], sql.WEEKLY, "Units, revenue and returns per week"),
        query("countries", ds["Product weeks"], sql.COUNTRIES, "Revenue per country, last 365 days"),
        query("buyers", ds["Customers"], sql.BUYER_SEGMENTS, "Buyers per RFM segment, last 365 days"),
        query("companions", ds["Product pairs"], sql.COMPANIONS, "Products bought with this one"),
        query("alerts", ds["Retail alerts"], sql.ALERTS, "Rule alerts on this product")]
    weekly = chart("p-weekly", "Units per week", "weekly", 0, 8, "week", "units_sold", "bar", y2Fields="revenue",
                   y2ChartType="line", xFormat="date", height="300", colors="#a3492f,#d79535", y2Format="compact",
                   seriesLabels=json.dumps({"units_sold": "Units", "revenue": "Revenue GBP"}))
    buyers = chart("p-buyers", "Buyers by segment", "buyers", 0, 4, "segment", "customers", "bar",
                   orientation="horizontal", height="300", valueLabels="all", colors="#a3492f")
    companions = affinity_graph("p-companions", "Bought with", "companions", 8, 560, focus="${param.stock_code}",
                                page_id=ids["Product 360"], wide=True, style="solid")
    countries = world_map("p-map", "Where it sells", "countries", 4, "iso2", "revenue", "data", "compact", 560)
    alerts = grid("p-alerts", "Alerts", "alerts", 0, 12, {
        "title": column_config("Rule", width=320, sticky=True), "severity": badge_column("Severity", ["high", "medium"]),
        "status": badge_column("Status", ["open", "closed"], 90), "first_seen": column_config("First", "timestamp", 165),
        "last_seen": column_config("Last", "timestamp", 165), "hit_count": column_config("Weeks", "number", 80,
                                                                                         decimals=0),
        "peak_value": column_config("Peak", "number", 80, decimals=1),
        "alert_id": {"title": "Alert", "audience": "optional", "hidden": True}},
        page_size=10, max_height=360, enableFilter="false")
    rows = [[weekly, buyers], [companions, countries], [alerts]]
    return place(rows, "overview"), queries


def stock_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("stock", ds["Stock levels"], sql.STOCK, "Closing stock per hub and week"),
        query("hubs_now", ds["Stock levels"], sql.HUBS_NOW, "Stock per hub this week"),
        query("replenishments", ds["Replenishment orders"], sql.REPLENISHMENTS, "Purchase orders", limit=500))]
    names = {"north": "North hub", "south": "South hub", "continental": "Continental hub"}
    levels = chart("p-stock", "Stock by hub", "stock", 0, 8, "week_start", ",".join(names), "line", xFormat="date",
                   height="320", colors="#3b6fb6,#d79535,#a3492f", lineInterpolation="step",
                   seriesLabels=json.dumps(names))
    flow = chart("p-flow", "Demand and receipts", "stock", 0, 4, "week_start", "demand,received", "bar",
                 xFormat="date", height="320", colors="#9aa3ad,#3f8f6b",
                 seriesLabels=json.dumps({"demand": "Demand", "received": "Received"}))
    hubs = grid("p-hubs", "Hubs this week", "hubs_now", 0, 12, {
        "warehouse_name": column_config("Hub", width=220, sticky=True),
        "closing_units": column_config("Stock", "number", 90, decimals=0),
        "backorder_units": column_config("Backorder", "number", 105, decimals=0),
        "forecast_daily_units": column_config("Per day", "number", 90, decimals=1),
        "cover_days": column_config("Cover d", "number", 90, decimals=0),
        "reorder_point": column_config("Reorder at", "number", 105, decimals=0),
        "stockout_days": column_config("Out days", "number", 95, decimals=0)},
        page_size=5, max_height=200, pagination="false", enableFilter="false")
    orders = grid("p-orders", "Replenishment orders", "replenishments", 0, 12, {
        "po_id": column_config("Order", width=175, sticky=True), "warehouse_name": column_config("Hub", width=200),
        "supplier_name": column_config("Supplier", width=170), "ordered_on": column_config("Ordered", "date", 110),
        "expected_on": column_config("Expected", "date", 110), "received_on": column_config("Received", "date", 110),
        "units": column_config("Units", "number", 85, decimals=0),
        "status": badge_column("Status", ["received", "open", "late"], 100),
        "days_late": column_config("Days late", "number", 95, decimals=0)},
        page_size=10, max_height=440, enableFilter="false")
    return place([[levels, flow], [hubs], [orders]], "stock"), queries


def returns_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("return_weeks", ds["Product weeks"], sql.RETURN_WEEKS, "Units returned and return rate per week"),
        query("return_reasons", ds["Refund requests"], sql.RETURN_REASONS, "Units returned per refund reason"),
        query("refunds", ds["Refund requests"], sql.REFUNDS, "Refund requests holding this product", limit=500))]
    weeks = chart("p-return-weeks", "Returns per week", "return_weeks", 0, 8, "week", "units_returned", "bar",
                  y2Fields="returned_pct", y2ChartType="line", xFormat="date", height="300", colors="#d0562f,#3b6fb6",
                  seriesLabels=json.dumps({"units_returned": "Units back", "returned_pct": "Returned %"}))
    reasons = chart("p-reasons", "Reasons", "return_reasons", 0, 4, "reason", "units", "bar",
                    orientation="horizontal", height="300", valueLabels="all", colors="#d0562f")
    refunds = grid("p-refunds", "Refund requests", "refunds", 0, 12, {
        "refund_id": column_config("Refund", width=115, sticky=True),
        "requested_at": column_config("Requested", "timestamp", 165),
        "customer_id": column_config("Customer", width=100), "country": column_config("Country", width=150),
        "units": column_config("Units", "number", 80, decimals=0),
        "line_amount": column_config("Amount", "number", 95, decimals=2),
        "reason": column_config("Reason", width=170),
        "status": badge_column("Status", ["requested", "approved", "rejected", "refunded"], 105)},
        page_size=10, max_height=440, enableFilter="false",
        linkColumns={"customer_id": page_link(ids["Customer 360"], "customer_id", "customer_id"),
                     "refund_id": page_link(ids["Returns queue"], "refund", "refund_id")})
    return place([[weeks, reasons], [refunds]], "returns"), queries


def product_360(ds: dict, ids: dict) -> dict:
    pick, queries = picker(ds, ids)
    head, head_queries = header(ds)
    components = []
    for build in (overview_tab, stock_tab, returns_tab):
        placed, tab_queries = build(ds, ids)
        components += placed
        queries += tab_queries
    body = tabbed("p-tabs", TABS, components, "overview")
    body["visibleWhen"] = CHOSEN
    fallback = row("p-pick-title", [heading("p-title", "Product catalogue", level="h1", icon="Library")],
                   visibleWhen="{{queries.pick_needed.data.length}}")
    return page("Product 360", [fallback, *pick, head, body], queries + head_queries)
