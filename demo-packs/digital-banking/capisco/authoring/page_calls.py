"""Service calls: what the external services received (their own journals, live) and the gateway's call history."""
from __future__ import annotations

import json

from layout_kit import badge_column, chart, column_config, filterbar, grid, heading, live, page, query, row, \
    select_filter
from widget_kit import SERVICE_COLORS, place

C = "banking_cockpit"
OUTCOMES = ["ok", "rejected", "conflict", "not_found", "denied", "rate_limited", "server_error", "timeout"]
JOURNAL = {
    "at": column_config("When", "timestamp", 165), "operation": column_config("Operation", width=175),
    "status": column_config("HTTP", "number", 85, decimals=0), "outcome": badge_column("Outcome", OUTCOMES, 120),
    "latencyMs": column_config("ms", "number", 75, decimals=0), "fault": badge_column(
        "Fault", ["errors", "slow", "timeouts", "rate_limit", "lost_response", "background"], 130),
    "idempotentReplay": column_config("Replay", width=95), "idempotencyKey": column_config("Idempotency key",
                                                                                           width=230),
    "method": column_config("Method", width=95), "path": column_config("Path", width=260),
    "requestId": column_config("Request id", width=150)}


def service_calls(ds: dict, ids: dict) -> dict:
    where = " AND ".join([
        "('${filter.service}' = '' OR service = '${filter.service}')",
        "('${filter.outcome}' = '' OR outcome = '${filter.outcome}' OR ('${filter.outcome}' = 'failed' "
        "AND outcome IN ('server_error', 'timeout', 'rate_limited')))",
        "('${filter.operation}' = '' OR operation ILIKE '%' || '${filter.operation}' || '%')"])
    queries = [
        live("ledger_journal", "ledger-ops.list-recent-requests",
             {"outcome": "${filter.outcome}", "operation": "${filter.operation}", "limit": "300"},
             "Calls the Ledger API received, newest first (live)", refreshIntervalMs=15000),
        live("risk_journal", "risk-ops.list-recent-requests",
             {"outcome": "${filter.outcome}", "operation": "${filter.operation}", "limit": "300"},
             "Calls the Risk check API received, newest first (live)", refreshIntervalMs=15000),
        query("history", ds["Service calls"], "SELECT called_at, service, operation, http_status, outcome, latency_ms, "
              f"caller, attempt, payment_id FROM {C}.call_log WHERE {where} ORDER BY called_at DESC LIMIT 500",
              "The latest 500 gateway calls of the history that match the filters", limit=1000),
        query("history_days", ds["Service calls"], "SELECT (called_at AT TIME ZONE 'UTC')::date AS day, outcome, "
              f"count(*)::int AS calls FROM {C}.call_log WHERE {where} AND outcome <> 'ok' GROUP BY 1, 2 ORDER BY 1",
              "Calls that did not succeed, per day and outcome"),
    ]
    bar = filterbar("sc-filters", [
        select_filter("outcome", "Outcome", [("failed", "failed (5xx, timeout, 429)")] + [(o, o.replace("_", " "))
                                                                                         for o in OUTCOMES])
        | {"urlParam": "outcome"},
        {"name": "operation", "label": "Operation", "type": "text", "urlParam": "operation"},
        select_filter("service", "Service (history)", [("ledger-api", "Ledger API"), ("risk-api", "Risk check API")])])
    components = place([
        [grid("sc-ledger", "Ledger API: received calls (live)", "ledger_journal", 0, 12, JOURNAL, page_size=10,
              max_height=420)],
        [grid("sc-risk", "Risk check API: received calls (live)", "risk_journal", 0, 12, JOURNAL, page_size=8,
              max_height=360)],
        [chart("sc-days", "Calls that did not succeed, per day (history)", "history_days", 0, 12, "day", "", "bar",
               seriesField="outcome", valueField="calls", stacked="true", xValueType="timestamp", xFormat="date",
               colors="#c0392b,#e0b13a,#8a8f98,#7a4a05", height="240")],
        [grid("sc-history", "Gateway call log (history, latest 500)", "history", 0, 12, {
            "called_at": column_config("When", "timestamp", 165),
            "service": badge_column("Service", ["ledger-api", "risk-api"], 120),
            "operation": column_config("Operation", width=180), "http_status": column_config("HTTP", "number", 85,
                                                                                            decimals=0),
            "outcome": badge_column("Outcome", OUTCOMES, 120), "latency_ms": column_config("ms", "number", 80,
                                                                                         decimals=0),
            "caller": column_config("Caller", width=130), "attempt": column_config("Attempt", "number", 110, decimals=0),
            "payment_id": column_config("Payment", width=130)}, page_size=15, max_height=560)],
    ])
    head = row("sc-head", [heading("sc-title", "Service calls", 0, 12, "h1", "Activity"), bar])
    body = row("sc-body", components, columnFlow="rows", stackGap=14)
    return page("Service calls", [head, body], queries)
