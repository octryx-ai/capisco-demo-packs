"""Compact payment and card analytics and service health."""
from __future__ import annotations

import json

import content_model as model

from layout_kit import (as_json, badge_column, chart, column_config, filterbar, grid, heading, live, page, page_link,
                        query, record, row, scale_column, select_filter, widget, workflow_button)
from widget_kit import BAND_COLORS, SERVICE_COLORS, STATUS_COLORS, histogram, lazy, place, sized, tabbed

C = "banking_cockpit"
TABS = [("payments", "Payments"), ("cards", "Cards")]
PERIOD = f"(SELECT last_day - coalesce(nullif('${{filter.period}}', '')::int, 28) FROM {C}.clock)"
FAILED = "('server_error', 'timeout', 'rate_limited')"
LIVE_REFRESH = 15000


def labels(mapping: dict) -> str:
    return json.dumps(mapping)


def colors(names: list, palette: dict) -> str:
    return ",".join(palette[n] for n in names)


def health_queries() -> list:
    """Live health of both services, read through the operations connectors every 15 seconds."""
    return [live(f"{s}_health", f"{s}-ops.get-service-health", {}, f"{title}: status of the last 15 minutes",
                 refreshIntervalMs=LIVE_REFRESH)
            for s, title in (("ledger", "Ledger API"), ("risk", "Risk check API"))]


def health_strip(widget_id: str, title: str, query_name: str, span: int) -> dict:
    return record(widget_id, title, query_name, 0, span, [
        {"field": "status", "label": "Status", "display": "badge"},
        {"field": "faultMode", "label": "Fault", "display": "badge"},
        {"field": "callsLast15m", "label": "Calls 15 min", "type": "number"},
        {"field": "failedLast15m", "label": "Failed", "type": "number"},
        {"field": "p95LatencyMsLast15m", "label": "p95 ms", "type": "number"}],
        variant="strip", density="compact", timeZone="UTC", emptyText="Service not reachable")


def payments(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in [
        query("pay_channels", ds["Payments"], f"SELECT channel, count(*)::int AS payments FROM {C}.payment_log "
              f"WHERE (created_at AT TIME ZONE 'UTC')::date > {PERIOD} GROUP BY channel ORDER BY payments DESC", "Payments per channel"),
        query("risk_scores", ds["Payments"], f"SELECT risk_score, risk_band FROM {C}.risk_histogram "
              f"WHERE day > {PERIOD}", "Risk scores of the period", limit=20000),
        query("review_bands", ds["Payments"], "SELECT risk_band || ' risk' AS band, "
              "count(*) FILTER (WHERE review_decision = 'approved')::int AS approved, "
              "count(*) FILTER (WHERE review_decision = 'rejected')::int AS rejected "
              f"FROM {C}.review_decisions WHERE day > {PERIOD} GROUP BY risk_band "
              "ORDER BY CASE risk_band WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END",
              "Second-person decisions per risk band"),
        query("attempts", ds["Payments"], f"SELECT attempts::text || CASE attempts WHEN 1 THEN ' attempt' ELSE "
              "' attempts' END AS attempts, sum(payments) FILTER (WHERE status = 'executed')::int AS executed, "
              f"sum(payments) FILTER (WHERE status = 'failed')::int AS failed FROM {C}.payment_attempts "
              f"WHERE day > {PERIOD} AND attempts > 0 GROUP BY attempts ORDER BY attempts", "Attempts per payment"),
        query("reviews", ds["Payments"], f"SELECT * FROM {C}.review_decisions ORDER BY day DESC, payment_id DESC",
              "Second-person decisions", limit=300),
    ]] + [lazy(live("latest_payments", "ledger.list-payments", {"limit": "50"},
                    "The latest payments, live from the Ledger API", refreshIntervalMs=30000))]
    placed = place([
        [histogram("pa-risk", "Risk score by band", "risk_scores", 6, "risk_score", "risk_band", bin_width="5",
                   height=235, colors=BAND_COLORS),
         chart("pa-reviews-band", "Second-person decisions", "review_bands", 0, 3, "band", "approved,rejected",
               "bar", stacked="true", colors="#3f8f6b,#c0392b", height="235", valueLabels="all",
               seriesLabels=labels({"approved": "Approved", "rejected": "Rejected"})),
         chart("pa-attempts", "Attempts until booked", "attempts", 0, 3, "attempts", "executed,failed", "bar",
               stacked="true", colors=colors(["executed", "failed"], STATUS_COLORS), height="235", valueLabels="all",
               yScale="log", seriesLabels=labels({"executed": "Executed", "failed": "Failed"}))],
        [grid("pa-latest", "Latest payments (Ledger API, live)", "latest_payments", 0, 8, {
            "paymentId": column_config("Payment", width=130), "status": badge_column("Status", list(STATUS_COLORS)),
            "createdAt": column_config("Created", "timestamp", 165),
            "creditorName": column_config("Payee", width=190),
            "amount": column_config("Amount", "number", 110, decimals=2), "currency": column_config("Cur.", width=80),
            "channel": column_config("Channel", width=105), "riskBand": badge_column("Risk", ["low", "medium", "high"], 105),
            "customerId": column_config("Customer", width=100), "debtorAccountId": column_config("Account", width=105),
            "failureReason": column_config("Failure", width=200)}, page_size=7, max_height=330, paginationPageSizes="[7,15,30]",
            linkColumns={"customerId": page_link(ids["Customer 360"], "customer_id", "customerId")}),
         chart("pa-channels", "Channels", "pay_channels", 0, 4, "channel", "payments", "bar",
               orientation="horizontal", valueLabels="all", height="235", colors="#1d5c8a",
               seriesLabels=labels({"payments": "Payments"}))],
        [grid("pa-reviews", "Second-person decisions", "reviews", 0, 12, {
            "payment_id": column_config("Payment", width=130), "day": column_config("Decided", "date", 125),
            "review_decision": badge_column("Decision", ["approved", "rejected"]),
            "reviewed_by": column_config("By", width=160), "risk_band": badge_column("Risk", ["low", "medium", "high"], 105),
            "payee_match": badge_column("Payee name", ["match", "close_match", "no_match", "unknown"], 130),
            "amount": column_config("Amount", "number", 110, decimals=2), "currency": column_config("Cur.", width=80),
            "minutes_to_decide": column_config("Minutes", "number", 105, decimals=0)},
            page_size=10, max_height=460)],
    ], "payments")
    return placed, queries


def cards(ds: dict, ids: dict) -> tuple:
    queries = [lazy(q) for q in [
        query("card_counts", ds["Card events"], "SELECT sum(cards) FILTER (WHERE status = 'active')::int AS active, "
              "sum(cards) FILTER (WHERE status = 'frozen')::int AS frozen, "
              "sum(cards) FILTER (WHERE status = 'expired')::int AS expired, "
              f"(SELECT count(*) FROM {C}.card_event_log WHERE event = 'freeze' "
              f"AND (at AT TIME ZONE 'UTC')::date > {PERIOD})::int "
              f"AS freezes FROM {C}.cards_by_status", "Cards per status"),
        query("card_days", ds["Card events"], f"SELECT day, freezes, unfreezes FROM {C}.card_events_daily "
              f"WHERE day > {PERIOD} ORDER BY day", "Freezes and unfreezes per day"),
        query("reasons", ds["Card events"], "SELECT replace(reason, '_', ' ') AS reason, "
              "sum(freezes) FILTER (WHERE channel = 'mobile')::int AS mobile, "
              "sum(freezes) FILTER (WHERE channel = 'web')::int AS web, "
              "sum(freezes) FILTER (WHERE channel = 'branch')::int AS branch, "
              "sum(freezes) FILTER (WHERE channel = 'bank_staff')::int AS bank_staff "
              f"FROM {C}.freeze_reasons GROUP BY reason ORDER BY sum(freezes) DESC", "Freeze reasons by channel"),
        query("card_log", ds["Card events"], f"SELECT * FROM {C}.card_event_log ORDER BY at DESC", "Card events",
              limit=300),
    ]]
    placed = place([
        [chart("ca-days", "Freezes and unfreezes per day", "card_days", 0, 7, "day", "freezes,unfreezes", "bar",
               colors="#2f6db3,#3f8f6b", xValueType="timestamp", xFormat="date", height="235",
               seriesLabels=labels({"freezes": "Freezes", "unfreezes": "Unfreezes"})),
         chart("ca-reasons", "Freeze reasons (91 days)", "reasons", 0, 5, "reason", "mobile,web,branch,bank_staff",
               "bar", orientation="horizontal", stacked="true", colors="#2f6db3,#6c9bd2,#9aa3ad,#c47a1d",
               height="235", seriesLabels=labels({"mobile": "Mobile", "web": "Web", "branch": "Branch",
                                                  "bank_staff": "Bank staff"}))],
        [grid("ca-log", "Card events", "card_log", 0, 12, {
            "at": column_config("When", "timestamp", 165), "event": badge_column("Event", ["freeze", "unfreeze"], 95),
            "reason": column_config("Reason", width=150), "channel": column_config("Channel", width=110),
            "masked_number": column_config("Card", width=100), "card_type": column_config("Type", width=80),
            "display_name": column_config("Customer", width=200),
            "status_now": badge_column("Status now", ["active", "frozen", "expired"], 110),
            "customer_id": {"title": "Customer id", "audience": "internal", "hidden": True}},
            page_size=7, max_height=330, paginationPageSizes="[7,15,30]",
            linkColumns={"display_name": page_link(ids["Customer 360"], "customer_id", "customer_id")})],
    ], "cards")
    return placed, queries


def fault_button(widget_id: str, text: str, target: str, params: dict, variant: str, icon: str) -> dict:
    """The workflow invokes the ADMIN-only operations connector."""
    defaults = {"mode": "none", "rate": "1", "durationSeconds": "120", "extraLatencyMs": "0", "operation": ""}
    return workflow_button(widget_id, text, model.WORKFLOW_FAULT, {**defaults, **params, "target": target},
                           0, 4, icon, variant, confirmationRequired=True, confirmationMessage=f"{text}?")


def health(ds: dict) -> dict:
    stats = {"operation": column_config("Operation", width=190), "calls": column_config("Calls", "number", 70,
                                                                                         decimals=0),
             "failed": column_config("Failed", "number", 70, decimals=0),
             "errorRate": scale_column("Error rate", [(0, "#dff3e8"), (0.05, "#fdf0d5"), (0.25, "#fde2e1")], 95,
                                       decimals=3),
             "p50LatencyMs": column_config("p50 ms", "number", 90, decimals=0),
             "p95LatencyMs": column_config("p95 ms", "number", 90, decimals=0),
             "lastFailureAt": column_config("Last failure", "timestamp", 165)}
    queries = [lazy(q) for q in [
        live("ledger_stats", "ledger-ops.list-operation-stats", {"windowMinutes": "15"},
             "Ledger API: calls, failures and latency per operation, last 15 minutes", refreshIntervalMs=LIVE_REFRESH),
        live("risk_stats", "risk-ops.list-operation-stats", {"windowMinutes": "15"},
             "Risk check API: calls, failures and latency per operation, last 15 minutes",
             refreshIntervalMs=LIVE_REFRESH),
        query("latency_hours", ds["Service calls"], "SELECT hour, CASE WHEN service = 'ledger-api' "
              "THEN 'Ledger API' ELSE 'Risk check API' END AS service, p95_ms "
              f"FROM {C}.service_hours WHERE hour >= (SELECT as_of - interval '7 days' FROM {C}.clock) ORDER BY hour",
              "Hourly p95 latency in the last seven days of history", limit=400),
        query("latency_targets", ds["Service calls"], "SELECT CASE WHEN service = 'ledger-api' THEN 'Ledger API' "
              "ELSE 'Risk check API' END AS service, percentile_disc(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95, "
              f"250 AS target, 150 AS good, 250 AS budget, 500 AS high FROM {C}.call_log "
              f"WHERE called_at >= (SELECT as_of - interval '7 days' FROM {C}.clock) GROUP BY 1",
              "Historical p95 against the 250 ms demo latency target"),
        query("gateway_week", ds["Cockpit figures"],
              f"SELECT failed_calls_7d, failed_calls_prev_7d FROM {C}.kpi_days ORDER BY day DESC LIMIT 1",
              "Gateway failures across both services, last two weeks of history"),
    ]]
    buttons = [fault_button("sh-outage", "Ledger errors 2 min", "ledger-ops",
                            {"mode": "errors", "rate": "0.6", "durationSeconds": "120"}, "danger", "Unplug"),
               fault_button("sh-lost", "Lost payment answers", "ledger-ops",
                            {"mode": "lost_response", "rate": "1", "operation": "initiatePayment",
                             "durationSeconds": "300"}, "secondary", "MailQuestion"),
               fault_button("sh-slow", "Slow risk checks 2 min", "risk-ops",
                            {"mode": "slow", "extraLatencyMs": "2500", "durationSeconds": "120"}, "secondary",
                            "Hourglass"),
               fault_button("sh-risk-down", "Risk check outage 2 min", "risk-ops",
                            {"mode": "errors", "rate": "1", "durationSeconds": "120"}, "danger", "ShieldOff"),
               fault_button("sh-clear-ledger", "Clear Ledger fault", "ledger-ops", {"mode": "none"}, "outline",
                            "RotateCcw"),
               fault_button("sh-clear-risk", "Clear Risk fault", "risk-ops", {"mode": "none"}, "outline",
                            "RotateCcw")]
    gauges = [
        sized(widget(f"sh-{service}-gauge", "gauge", 0, 3, "", label=f"{label} · live p95",
                     queryName=f"{service}_health", valueField="p95LatencyMsLast15m", value="", max="600",
                     target="250", format="integer", unit="ms", showNotes="false",
                     thresholds=as_json([{"max": 25, "status": "good"}, {"max": 42, "status": "warning"},
                                         {"max": 100, "status": "critical"}])), 200)
        for service, label in (("ledger", "Ledger"), ("risk", "Risk check"))
    ]
    horizon = sized(widget("sh-horizon", "horizon", 0, 12, "Latency deviations · hourly p95",
                            queryName="latency_hours", timeField="hour", seriesField="service", valueFields="p95_ms",
                            valueFormat="integer", baseline="mean", bands="3", scale="shared", rowHeight="34",
                            subtitle="7 days of gateway history · ms above or below each service’s mean",
                            showNotes="false", exportMenu="false"), 200)
    bullet = sized(widget("sh-bullet", "bullet", 0, 6, "p95 latency against budget",
                           queryName="latency_targets", labelField="service", valueField="p95", targetField="target",
                           rangeFields="good,budget,high", direction="lowerIsBetter", sharedScale="true",
                           subtitle="7 days of history · target 250 ms", valueFormat="integer",
                           showNotes="false", exportMenu="false"), 200)
    placed = place([
        [*gauges, bullet],
        [dict(horizon, columnSpan=9),
         record("sh-week", "Gateway failures · history", "gateway_week", 0, 3, [
             {"field": "failed_calls_7d", "label": "Last 7 days", "type": "number"},
             {"field": "failed_calls_prev_7d", "label": "Previous 7 days", "type": "number"},
         ], variant="rows")],
        [health_strip("sh-ledger", "Ledger API now", "ledger_health", 6),
         health_strip("sh-risk", "Risk check API now", "risk_health", 6)],
        [grid("sh-ledger-ops", "Ledger operations · last 15 min", "ledger_stats", 0, 6, stats, page_size=10,
              max_height=370, enableFilter="false", pagination="false"),
         grid("sh-risk-ops", "Risk operations · last 15 min", "risk_stats", 0, 6, stats, page_size=10,
              max_height=370, enableFilter="false", pagination="false")],
    ])
    for q in queries:
        q.update(runOnLoad=True, loadOnFirstUse=False)
    head = row("sh-head", [heading("sh-title", "Service health", level="h1", icon="HeartPulse")])
    fault_controls = row("sh-faults", place([[heading("sh-fault-title", "Exercise fault handling", level="h3")],
                                             buttons[:3], buttons[3:]]),
                         columnFlow="rows", stackGap=8,
                         visibleWhen="{{user.roles.includes('ADMIN') || user.roles.includes('ROLE_ADMIN')}}")
    return page("Service health", [head, row("sh-body", placed, columnFlow="rows", stackGap=12), fault_controls],
                health_queries() + queries)


def analytics(ds: dict, ids: dict) -> dict:
    pay_widgets, pay_queries = payments(ds, ids)
    card_widgets, card_queries = cards(ds, ids)
    head = row("bc-head", [heading("bc-title", "Payments and cards", level="h1", icon="ChartNoAxesCombined"),
                           filterbar("bc-filters", [select_filter("period", "History", [(i, f"{i} days")
                                                   for i in ("7", "28", "91")], default="28") | {"allowAll": False}],
                                     column=9, span=3)])
    return page("Payments and cards", [head, tabbed("bc-tabs", TABS, pay_widgets + card_widgets, "payments")],
                pay_queries + card_queries)
