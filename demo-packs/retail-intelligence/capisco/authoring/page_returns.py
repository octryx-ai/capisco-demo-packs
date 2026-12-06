"""Returns queue page: open refund requests with flags, the Approve refund workflow and the returned lines."""
from __future__ import annotations

import content_model as model
from layout_kit import (badge_column, column_config, filterbar, grid, heading, page, page_link, query, record, row,
                        select_filter, widget)
from page_cockpit_tabs import SEGMENTS

C = model.COCKPIT
STATUSES = [("requested", "requested"), ("approved", "approved"), ("rejected", "rejected"), ("refunded", "refunded")]
FLAGS = [("large amount", "large amount"), ("repeat refunds", "repeat refunds")]


def optional(filter_name: str, column: str) -> str:
    """A filter condition that is ignored while the filter is empty."""
    return f"('${{filter.{filter_name}}}' = '' OR {column} = '${{filter.{filter_name}}}')"


# A refund id (from a link) finds the request whatever its status.
WHERE = " AND ".join(["('${filter.refund}' <> '' OR " + optional("status", "status") + ")", optional("reason", "reason"),
                      optional("country", "country"), optional("flag", "flag"), optional("refund", "refund_id")])
REQUESTS = f"""SELECT refund_id, status, flag, requested_at, age_days, customer_id, country, segment, amount::float8,
       reason, channel, lines, units, policy, approver, decided_by_name, invoice_no, customer_refunds
FROM {C}.refund_queue WHERE {WHERE}
ORDER BY status = 'requested' DESC, flag <> '' DESC, requested_at"""
COUNTS = f"""SELECT count(*) FILTER (WHERE status = 'requested')::int AS to_decide,
       round(coalesce(sum(amount) FILTER (WHERE status = 'requested'), 0), 0)::float8 AS amount_waiting,
       max(age_days) FILTER (WHERE status = 'requested') AS oldest_days,
       count(*) FILTER (WHERE status = 'requested' AND flag <> '')::int AS flagged
FROM {C}.refund_queue"""
REASON_OPTIONS = "SELECT DISTINCT reason AS value, reason AS label FROM retail.refund_requests ORDER BY reason"
COUNTRY_OPTIONS = ("SELECT country AS value, country AS label FROM retail.refund_requests GROUP BY country "
                   "ORDER BY count(*) DESC")
# ${invoice_no} is the selected grid row: the query waits until a row is selected.
LINES = """SELECT l.line_no, l.stock_code, coalesce(l.description, p.description) AS description, -l.quantity AS units,
       l.unit_price::float8, round(-l.quantity * l.unit_price, 2)::float8 AS amount, l.line_kind
FROM retail.order_lines l JOIN retail.products p USING (stock_code) WHERE l.invoice_no = '${invoice_no}'
ORDER BY l.line_no"""


def query_filter(name: str, label: str, options_query: str) -> dict:
    return {"name": name, "label": label, "type": "select", "optionsQuery": options_query, "valueField": "value",
            "labelField": "label"}


def request_approval_action() -> dict:
    """Grid button that starts the approval workflow for the selected refund request."""
    return {"id": "request-approval", "label": "Request approval", "icon": "ClipboardCheck",
            "actionType": "workflow", "workflow": model.WORKFLOW_NAME,
            "workflowFields": "refund_id,customer_id,amount,reason,country,invoice_no,segment,flag,status",
            "requiresSelection": True, "multiSelectAllowed": False, "confirmationRequired": True,
            "confirmationMessage": "Start the approval for the selected refund request? It appears under Open "
                                   "approvals on this page, where it can be approved or rejected."}


def returns_queue(ds: dict, ids: dict) -> dict:
    refunds = ds["Refund requests"]
    queries = [
        query("reason_options", refunds, REASON_OPTIONS, "Reasons for the filter"),
        query("country_options", refunds, COUNTRY_OPTIONS, "Countries for the filter"),
        query("counts", refunds, COUNTS, "Open requests, amount waiting, oldest"),
        query("requests", refunds, REQUESTS, "Filtered refund requests", limit=3000),
        query("lines", ds["Order lines"], LINES, "Lines of the selected cancellation invoice", limit=200),
    ]
    columns = {
        "refund_id": column_config("Refund", width=115, sticky=True),
        "status": badge_column("Status", [s for s, _ in STATUSES], 115),
        "flag": badge_column("Flag", [f for f, _ in FLAGS], 145),
        "amount": column_config("Amount GBP", "number", 115, decimals=2),
        "requested_at": column_config("Requested", "timestamp", 165),
        "age_days": column_config("Age d", "number", 75, decimals=0),
        "customer_id": column_config("Customer", width=105), "country": column_config("Country", width=140),
        "segment": badge_column("Segment", SEGMENTS, 160), "reason": column_config("Reason", width=160),
        "channel": column_config("Channel", width=100), "lines": column_config("Lines", "number", 70, decimals=0),
        "approver": column_config("Approver", width=110),
        "units": {"title": "Units", "audience": "optional", "hidden": True},
        "policy": {"title": "Policy", "audience": "optional", "hidden": True},
        "decided_by_name": {"title": "Decided by", "audience": "optional", "hidden": True},
        "customer_refunds": {"title": "Customer refunds", "audience": "optional", "hidden": True},
        "invoice_no": {"title": "Invoice", "audience": "internal", "hidden": True},
    }
    for field in ("requested_at", "country", "segment", "channel", "lines", "approver"):
        columns[field].update(audience="optional", hidden=True)
    workload = record("rq-workload", "Open workload", "counts", 0, 12, [
        {"field": "to_decide", "label": "To decide", "type": "number", "emphasis": True},
        {"field": "amount_waiting", "label": "Waiting GBP", "type": "number"},
        {"field": "oldest_days", "label": "Oldest in days", "type": "number"},
        {"field": "flagged", "label": "Flagged", "type": "number"},
    ], variant="strip", density="compact")
    containers = [
        row("rq-head", [heading("rq-title", "Returns queue", 0, 12, "h1", "Undo2"),
                        filterbar("rq-filters", [
                            select_filter("status", "Status", STATUSES, default="requested"),
                            query_filter("reason", "Reason", "reason_options"),
                            query_filter("country", "Country", "country_options"),
                            select_filter("flag", "Flag", FLAGS),
                            {"name": "refund", "label": "Refund id", "type": "text", "urlParam": "refund"}])]),

        row("rq-work", [
            workload | {"columnSpan": 7},
            grid("rq-grid", "Refund requests", "requests", 0, 7, columns, page_size=15, max_height=640,
                 showActionBar="true", enableFilter="false", actionButtons=[request_approval_action()],
                 linkColumns={"customer_id": page_link(ids["Customer 360"], "customer_id", "customer_id")}),
            widget("rq-approvals", "approvalpanel", 7, 5, "Open approvals", refreshSeconds=10, maxItems=10),
            record("rq-selected", "Selected request", "", 7, 5, [
                {"field": "refund_id", "label": "Refund"}, {"field": "status", "label": "Status"},
                {"field": "customer_id", "label": "Customer"}, {"field": "segment", "label": "Segment"},
                {"field": "amount", "label": "Amount GBP", "type": "number", "decimals": 2},
                {"field": "reason", "label": "Reason"}, {"field": "customer_refunds", "label": "Refunds so far",
                                                         "type": "number"}],
                variant="rows", emptyText="Select a request in the table"),
            grid("rq-lines", "Returned lines", "lines", 7, 5, {
                "stock_code": column_config("Code", width=80), "description": column_config("Product", width=170),
                "units": column_config("Units", "number", 65, decimals=0),
                "amount": column_config("GBP", "number", 80, decimals=2),
                "unit_price": {"title": "Price", "audience": "optional", "hidden": True},
                "line_kind": {"title": "Kind", "audience": "optional", "hidden": True},
                "line_no": {"title": "Line", "audience": "internal", "hidden": True}},
                page_size=50, max_height=360, pagination="false", enableFilter="false",
                visibleWhen="{{selection && selection.invoice_no}}",
                linkColumns={"stock_code": page_link(ids["Product 360"], "stock_code", "stock_code")}),
        ], columnFlow="regions", contextColumn=7, stickyContext=True),
    ]
    return page("Returns queue", containers, queries)
