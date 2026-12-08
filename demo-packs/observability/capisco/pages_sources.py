"""The pages of the application "Operations (open source stack)": the same widgets as Operations, reading Loki,
Tempo, Prometheus and OpenSearch through their Capisco modules instead of ClickHouse.
"""
from __future__ import annotations

from pages import INCIDENT, as_json, header, page, provider, row, series, stat, widget

PAGES = ["Overview", "Logs", "Log search", "Traces", "Trace"]
REQUESTS = "http_server_requests_total"


def services(sources: dict) -> dict:
    return provider("services", "telemetry.logs", sources["logs"], "Services for the page filter", limit=50, run=True,
                    view="facets", fields="service", top="30", **{"from": "${filter.range.from}", "to": "${filter.range.to}"})


def overview(sources: dict, ids: dict) -> dict:
    trace_link = f"/appbuilder/{ids['Trace']}/view?trace={{trace_id}}"
    return page("Overview", [
        row("os-head", [widget("os-title", "heading", 0, 12, "Fernhill Books - open source stack", level="h2", icon="Layers")]),
        row("os-stats", [
            stat("os-rps", "Requests per second", "requests", 0, "value", "reqps", caption="Prometheus"),
            stat("os-err", "Failed requests per second", "failed", 3, "value", "reqps", thresholds="0.01:warning, 0.05:critical",
                 caption="Prometheus"),
            stat("os-errlines", "Error log lines", "volume", 6, "count", "short", reduce="sum", decimals="0", caption="Loki"),
            stat("os-cpu", "CPU, all services", "cpu", 9, "value", "percentunit", reduce="avg", caption="Prometheus, mean"),
        ]),
        row("os-red", [
            series("os-rate", "Requests per second", "requests", 0, 6, "value", "reqps", display="area", stacked=True),
            series("os-failed", "Failed requests per second", "failed", 6, 6, "value", "reqps", display="bars", stacked=True),
        ]),
        row("os-res", [
            series("os-cpu-chart", "CPU used", "cpu", 0, 6, "value", "percentunit", legend="table"),
            widget("os-errors", "logview", 6, 6, "Errors and warnings (Loki)", height=420, queryName="logs", facetFields="",
                   limit=100, initialFilters=as_json({"severity": ["error", "warn"]}), showHistogram=False,
                   traceLink=trace_link, traceQueryName="traces", lineActions=as_json(INCIDENT)),
        ]),
    ], [
        services(sources),
        provider("requests", "telemetry.metrics", sources["metrics"], "Requests per second", limit=5000, name=REQUESTS,
                 aggregation="rate"),
        provider("failed", "telemetry.metrics", sources["metrics"], "Failed requests per second", limit=5000, name=REQUESTS,
                 aggregation="rate", include=as_json({"attr.outcome": ["error"]})),
        provider("cpu", "telemetry.metrics", sources["metrics"], "CPU per service", limit=5000, name="process_cpu_utilization",
                 aggregation="avg"),
        provider("volume", "telemetry.logs", sources["logs"], "Error lines over time", limit=5000, view="histogram",
                 include=as_json({"severity": ["error"]})),
        provider("logs", "telemetry.logs", sources["logs"], "Log lines (Loki)"),
        provider("traces", "telemetry.traces", sources["traces"], "Traces (Tempo)"),
    ], header("24h"))


def logs(sources: dict, ids: dict, search: bool = False) -> dict:
    name = "Log search" if search else "Logs"
    source = sources["search"] if search else sources["logs"]
    facets = "severity,service,host" + (",attr.http_route,attr.payment_provider" if search else ",attr.http_route")
    return page(name, [
        row("ol-main", [widget("ol-view", "logview", 0, 12, f"{name} ({'OpenSearch' if search else 'Loki'})", height=820,
                               queryName="logs", facetFields=facets, limit=500, traceId="${param.trace}",
                               columns="attr.http_route" if not search else "attr.order_id",
                               traceLink=f"/appbuilder/{ids['Trace']}/view?trace={{trace_id}}", traceQueryName="traces",
                               lineActions=as_json(INCIDENT))]),
    ], [provider("services", "telemetry.logs", source, "Services for the page filter", limit=50, run=True, view="facets",
                 fields="service", top="30", **{"from": "${filter.range.from}", "to": "${filter.range.to}"}),
        provider("logs", "telemetry.logs", source, "Log lines"),
        provider("traces", "telemetry.traces", sources["traces"], "Traces (Tempo)")], header("1h"))


def traces(sources: dict, ids: dict) -> dict:
    return page("Traces", [
        row("ot-main", [widget("ot-view", "traceview", 0, 12, "Traces (Tempo)", height=820, queryName="traces", traceId="",
                               limit=300, logQueryName="logs",
                               logLink=f"/appbuilder/{ids['Logs']}/view?trace={{trace_id}}", spanActions="")]),
    ], [services(sources), provider("traces", "telemetry.traces", sources["traces"], "Traces (Tempo)"),
        provider("logs", "telemetry.logs", sources["logs"], "Log lines (Loki)")], header("1h"))


def trace(sources: dict, ids: dict) -> dict:
    return page("Trace", [
        row("oc-main", [widget("oc-view", "traceview", 0, 12, "Trace (Tempo)", height=700, queryName="traces",
                               traceId="${param.trace}", logQueryName="logs",
                               logLink=f"/appbuilder/{ids['Logs']}/view?trace={{trace_id}}", spanActions=as_json(INCIDENT))]),
    ], [provider("traces", "telemetry.traces", sources["traces"], "One trace (Tempo)"),
        provider("logs", "telemetry.logs", sources["logs"], "Log lines of the trace (Loki)")])


LAYOUTS = {"Overview": overview, "Logs": logs, "Log search": lambda s, i: logs(s, i, search=True), "Traces": traces, "Trace": trace}
