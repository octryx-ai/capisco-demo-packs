"""Customer 360 page (page parameter customer_id): profile, figures against the segment, timeline, basket, orders."""
from __future__ import annotations

import json

import customer_sql as sql
from layout_kit import badge_column, chart, column_config, grid, heading, page, page_link, query, record, row, widget
from page_cockpit_tabs import SEGMENTS
from widget_kit import (event_timeline, lazy, place, reference_comparison, signal_list,
                        sized, tabbed, treemap)

TABS = [("overview", "Overview"), ("basket", "Basket"), ("orders", "Orders and refunds")]
CHOSEN = "{{params.customer_id}}"


def picker(ds: dict, ids: dict) -> tuple:
    queries = [query("pick_needed", ds["Customers"], sql.PICK_NEEDED, "One row while no customer is chosen"),
               query("pick", ds["Customers"], sql.PICK, "Customers to choose from", limit=300)]
    customers = grid("u-pick-grid", "Customers", "pick", 0, 12, {
        "customer_id": column_config("Customer", width=110), "country": column_config("Country", width=160),
        "segment": badge_column("Segment", SEGMENTS, 160),
        "revenue_365": column_config("Revenue 365 d", "number", 125, decimals=0),
        "orders": column_config("Orders", "number", 85, decimals=0),
        "last_order_at": column_config("Last order", "timestamp", 165),
        "recency_days": column_config("Days since", "number", 100, decimals=0),
        "top_category": column_config("Favourite category", width=190),
        "open_refunds": column_config("Open refunds", "number", 115, decimals=0),
        "churn_risk": {"title": "Churn risk", "audience": "optional", "hidden": True}}, page_size=30,
        linkColumns={"customer_id": page_link(ids["Customer 360"], "customer_id", "customer_id")})
    title = heading("u-pick-title", "Customer 360", 0, 12, "h1", "User")
    return row("u-pick", [title, customers], visibleWhen="{{queries.pick_needed.data.length}}"), queries


def header(ds: dict) -> tuple:
    queries = [query("profile", ds["Customers"], sql.PROFILE, "The chosen customer", limit=1)]
    profile = record("u-profile", "Account details", "profile", 0, 8, [
        {"field": "rfm_code", "label": "RFM"},
        {"field": "customer_since", "label": "Since", "type": "date"},
        {"field": "last_order_at", "label": "Last order", "type": "timestamp"},
        {"field": "orders", "label": "Orders", "type": "number"},
        {"field": "revenue", "label": "Revenue GBP", "type": "number", "decimals": 0},
        {"field": "next_order_due", "label": "Next order due", "type": "date"},
        {"field": "open_alerts", "label": "Open alerts", "type": "number"}],
        variant="grid", density="compact", timeZone="UTC")
    hero = widget("u-hero", "card", 0, 4,
                  '<span style="font-size:23px;font-weight:650">Customer {{params.customer_id}}</span>'
                  '<div style="margin-top:5px">{{queries.profile.data[0].country}}</div>',
                  title="Customer 360", icon="Contact", iconColor="#a3492f", iconSize=27,
                  footer="{{queries.profile.data[0].segment}}", background="#f6e3d6", padding="20")
    container = row("u-head", place([[hero, profile]]), columnFlow="rows", stackGap=10, visibleWhen=CHOSEN)
    return container, queries


def overview_tab(ds: dict, ids: dict) -> tuple:
    queries = [
        query("events", ds["Customer events"], sql.EVENTS, "Orders, refunds, campaigns and alerts", limit=2000),
        query("monthly", ds["Orders"], sql.MONTHLY, "Revenue and orders per month"),
        query("reference", ds["Customer segments"], sql.REFERENCE, "Customer against the segment average"),
        query("watch", ds["Customers"], sql.WATCH, "What needs attention"),
        query("strengths", ds["Customers"], sql.STRENGTHS, "What looks good")]
    watch = signal_list("u-watch", "Watch", "watch", 4, [
        {"field": f"watch_{n}", "icon": "alert", "source": ""} for n in range(1, 5)], "concern",
        "Nothing needs attention")
    fine = signal_list("u-fine", "Looks good", "strengths", 3, [
        {"field": f"fine_{n}", "icon": "check", "source": ""} for n in range(1, 6)], "support", "")
    monthly = chart("u-monthly", "Revenue per month", "monthly", 0, 5, "month", "revenue", "bar", y2Fields="orders",
                    y2ChartType="line", xFormat="month", height="260", colors="#a3492f,#d79535", yFormat="compact",
                    seriesLabels=json.dumps({"revenue": "Revenue GBP", "orders": "Orders"}))
    compare = reference_comparison("u-reference", "Against the segment", "reference", 12, "segment_customers", [
        {"field": "revenue_365", "label": "Revenue 365 d", "type": "number", "decimals": 0},
        {"field": "revenue_365_segment", "label": "Segment", "type": "number", "decimals": 0},
        {"field": "orders_365", "label": "Orders 365 d", "type": "number"},
        {"field": "orders_365_segment", "label": "Segment", "type": "number", "decimals": 1},
        {"field": "aov", "label": "Avg order", "type": "number", "decimals": 0},
        {"field": "aov_segment", "label": "Segment", "type": "number", "decimals": 0},
        {"field": "recency_days", "label": "Days since", "type": "number"},
        {"field": "recency_days_segment", "label": "Segment", "type": "number", "decimals": 0},
        {"field": "return_rate_pct", "label": "Returned %", "type": "number", "decimals": 1},
        {"field": "return_rate_pct_segment", "label": "Segment", "type": "number", "decimals": 1},
        {"field": "segment_customers", "label": "Customers in segment", "type": "number"}])
    events = event_timeline("u-events", "Purchase timeline", "events", 12, "Order,Refund,Campaign,Alert", 400,
                            "No events for this customer")
    rows = [[monthly, watch, fine], [events], [compare]]
    return place(rows, "overview"), queries


def basket_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("top_products", ds["Order lines"], sql.TOP_PRODUCTS, "Products the customer bought", limit=200),
        query("category_tree", ds["Order categories"], sql.CATEGORY_TREE, "Revenue per category"),
        query("category_vs_segment", ds["Order categories"], sql.CATEGORY_VS_SEGMENT,
              "Category shares against the segment"))]
    products = grid("u-products", "Products bought", "top_products", 0, 12, {
        "stock_code": column_config("Code", width=95, sticky=True),
        "description": column_config("Product", width=320), "category": column_config("Category", width=180),
        "revenue": column_config("Revenue", "number", 105, decimals=0),
        "units": column_config("Units", "number", 85, decimals=0),
        "orders": column_config("Orders", "number", 85, decimals=0),
        "last_bought": column_config("Last bought", "timestamp", 165)},
        page_size=15, max_height=600, enableFilter="false",
        linkColumns={"stock_code": page_link(ids["Product 360"], "stock_code", "stock_code"),
                     "description": page_link(ids["Product 360"], "stock_code", "stock_code")})
    tree = treemap("u-categories", "Categories", "category_tree", 5, "category", "revenue", "", 320)
    versus = sized(chart("u-versus", "Category mix vs segment", "category_vs_segment", 0, 7, "category",
                         "customer_share,segment_share", "bar", orientation="horizontal", yFormat="percent:0",
                         height="300", colors="#a3492f,#c3cad3",
                         seriesLabels=json.dumps({"customer_share": "This customer", "segment_share": "Segment"})),
                   320)
    return place([[tree, versus], [products]], "basket"), queries


def orders_tab(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in (
        query("orders", ds["Orders"], sql.ORDERS, "Orders of the customer", limit=1000),
        query("refunds", ds["Refund requests"], sql.REFUNDS, "Refund requests of the customer", limit=500))]
    orders = grid("u-orders", "Orders", "orders", 0, 6, {
        "invoice_no": column_config("Invoice", width=100, sticky=True),
        "invoiced_at": column_config("Time", "timestamp", 165),
        "revenue": column_config("Revenue", "number", 100, decimals=2),
        "lines": column_config("Lines", "number", 75, decimals=0),
        "units": column_config("Units", "number", 80, decimals=0),
        "customer_order_no": column_config("No.", "number", 65, decimals=0),
        "country": {"title": "Country", "audience": "optional", "hidden": True}},
        page_size=15, max_height=600, enableFilter="false")
    refunds = grid("u-refunds", "Refund requests", "refunds", 0, 6, {
        "refund_id": column_config("Refund", width=115, sticky=True),
        "requested_at": column_config("Requested", "timestamp", 165),
        "amount": column_config("Amount", "number", 95, decimals=2),
        "status": badge_column("Status", ["requested", "approved", "rejected", "refunded"], 105),
        "reason": column_config("Reason", width=160), "decided_by_name": column_config("Decided by", width=150),
        "channel": {"title": "Channel", "audience": "optional", "hidden": True},
        "approver": {"title": "Approver", "audience": "optional", "hidden": True},
        "lines": {"title": "Lines", "audience": "optional", "hidden": True},
        "invoice_no": {"title": "Invoice", "audience": "optional", "hidden": True}},
        page_size=15, max_height=600, enableFilter="false",
        linkColumns={"refund_id": page_link(ids["Returns queue"], "refund", "refund_id")})
    return place([[orders, refunds]], "orders"), queries


def customer_360(ds: dict, ids: dict) -> dict:
    pick, queries = picker(ds, ids)
    head, head_queries = header(ds)
    components = []
    for build in (overview_tab, basket_tab, orders_tab):
        placed, tab_queries = build(ds, ids)
        components += placed
        queries += tab_queries
    body = tabbed("u-tabs", TABS, components, "overview")
    body["visibleWhen"] = CHOSEN
    return page("Customer 360", [pick, head, body], queries + head_queries)
