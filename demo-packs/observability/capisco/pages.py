"""The pages of the Operations application as App Builder layouts: overview, logs, traces and one trace."""
from __future__ import annotations

import json

PAGES = ["Overview", "Logs", "Traces", "Trace"]


def as_json(value) -> str:
    return json.dumps(value, separators=(",", ":"))


def page(title: str, containers: list, queries: list, filters: dict | None = None) -> dict:
    settings = {"title": title}
    if filters:
        settings["pageFilters"] = filters
    return {"version": 1, "settings": settings, "containers": containers, "queries": queries}


def header(default: str) -> dict:
    """Time range, auto refresh and a service filter for the whole page; every telemetry panel follows it."""
    return {"time": {"name": "range", "defaultValue": default, "ranges": ["15m", "1h", "6h", "24h", "7d"]},
            "live": {"name": "live", "options": ["off", "15s", "30s", "1m", "5m"]},
            "filters": [{"name": "service", "label": "Service", "type": "select", "optionsQuery": "services",
                         "valueField": "value", "labelField": "value", "allowAll": True}]}


# page query params bound to the header's range, for widgets that read the page query itself (graph, filter options)
IN_RANGE = {"from": "${filter.range.from}", "to": "${filter.range.to}"}


def provider(query_name: str, provider_id: str, source: str, description: str, limit: int = 1000, run: bool = False,
             **params) -> dict:
    """A telemetry page query. Telemetry panels call it themselves with their window; `run` loads it with the page."""
    return {"name": query_name, "kind": "provider", "providerId": provider_id, "params": {"source": source, **params},
            "description": description, "runOnLoad": run, "datasetId": "", "sql": "", "limit": limit}


def services(datasets: dict) -> dict:
    return provider("services", "telemetry.logs", datasets["logs"], "Services for the page filter", limit=50, run=True,
                    view="facets", fields="service", top="30", **IN_RANGE)


def row(container_id: str, components: list, **extra) -> dict:
    return {"id": container_id, "type": "container", "layout": "1", "layoutType": "columns", "columnCount": 12,
            "columnGap": 14, "minColumnWidth": 60, "components": components, **extra}


def widget(widget_id: str, kind: str, column: int, span: int, content: str = "", height: int | None = None,
           **properties) -> dict:
    """A widget; with a height (px) it keeps that height and scrolls inside (flowHeight)."""
    item = {"id": widget_id, "type": kind, "content": content, "column": column, "columnSpan": span,
            "width": "100%", "height": "auto", "properties": properties}
    if height:
        item["flowHeight"] = height
    return item


def series(widget_id, title, query_name, column, span, value, unit, **extra):
    return widget(widget_id, "timeseries", column, span, title, queryName=query_name, timeField="time",
                  seriesField=extra.pop("seriesField", "service"), valueField=value, unit=unit, **extra)


def stat(widget_id, title, query_name, column, value, unit, reduce="avg", **extra):
    return widget(widget_id, "telemetrystat", column, 3, title, height=128, queryName=query_name, valueField=value,
                  unit=unit, reduce=reduce, **extra)


INCIDENT = [{"label": "Open incident", "icon": "Siren", "workflow": {"workflowName": "Open incident from log line"}}]


def overview(datasets: dict, ids: dict) -> dict:
    trace_link = f"/appbuilder/{ids['Trace']}/view?trace={{trace_id}}"
    return page("Overview", [
        row("ov-head", [widget("ov-title", "heading", 0, 12, "Fernhill Books - operations", level="h2", icon="Activity")]),
        row("ov-stats", [
            stat("ov-rps", "Requests per second", "rates", 0, "per_second", "reqps", caption="mean over the range"),
            stat("ov-err", "Failed requests", "rates", 3, "errors/calls", "percent", thresholds="1:warning, 5:critical",
                 caption="share of all calls"),
            stat("ov-p95", "Slowest p95 latency", "rates", 6, "p95_ms", "ms", reduce="max", thresholds="1000:warning, 3000:critical",
                 caption="worst bucket and service"),
            stat("ov-errlines", "Error log lines", "volume", 9, "count", "short", reduce="sum", decimals="0", caption="severity ERROR"),
        ]),
        row("ov-red", [
            series("ov-rate", "Requests per second", "rates", 0, 6, "per_second", "reqps", display="area", stacked=True),
            series("ov-errrate", "Failed requests (%)", "rates", 6, 6, "error_rate", "percent", thresholds="5:critical"),
        ]),
        row("ov-res", [
            series("ov-latency", "p95 latency", "rates", 0, 6, "p95_ms", "ms", legend="table"),
            series("ov-cpu", "CPU used", "cpu", 6, 6, "value", "percentunit", seriesField="series", legend="table"),
        ]),
        row("ov-map", [
            widget("ov-graph", "graph", 0, 6, "Service map", height=460, queryName="edges",
                   sourceField="source", targetField="target", edgeLabelField="calls", weightField="calls",
                   edgeColorField="status", edgeColors=as_json({"ok": "#238551", "warning": "#c87619", "critical": "#cd4246"}),
                   targetHighlightField="target_status",
                   highlightColors=as_json({"warning": "#c87619", "critical": "#cd4246"}),
                   edgeTooltipFields="calls,errors,error_rate,p95_ms", layout="dagre", showEdgeLabels="true"),
            widget("ov-errors", "logview", 6, 6, "Errors and warnings", height=460, queryName="logs",
                   facetFields="", limit=100, initialFilters=as_json({"severity": ["ERROR", "WARN"]}), showHistogram=False,
                   traceLink=trace_link, traceQueryName="traces", lineActions=as_json(INCIDENT)),
        ]),
        row("ov-failed", [
            series("ov-failed-metric", "Failed requests (metric http.server.requests)", "failed", 0, 12, "value", "short",
                   display="bars", stacked=True, seriesField="series", legend="table", chartHeight=180),
        ]),
    ], [
        services(datasets),
        provider("edges", "telemetry.traces", datasets["spans"], "Calls between services", run=True, view="edges", **IN_RANGE),
        provider("rates", "telemetry.traces", datasets["spans"], "Calls, errors and latency per service", limit=5000, view="rates"),
        provider("volume", "telemetry.logs", datasets["logs"], "Error lines over time", limit=5000, view="histogram",
                 include=as_json({"severity": ["ERROR"]})),
        provider("logs", "telemetry.logs", datasets["logs"], "Log lines"),
        provider("traces", "telemetry.traces", datasets["spans"], "Traces"),
        provider("failed", "telemetry.metrics", datasets["sums"], "Failed requests per service", limit=5000,
                 name="http.server.requests", aggregation="sum", include=as_json({"attr.outcome": ["error"]})),
        provider("cpu", "telemetry.metrics", datasets["gauges"], "CPU per service", limit=5000, name="process.cpu.utilization",
                 aggregation="avg"),
    ], header("24h"))


def logs(datasets: dict, ids: dict) -> dict:
    return page("Logs", [
        row("lg-main", [widget("lg-view", "logview", 0, 12, "Logs", height=820, queryName="logs",
                               facetFields="severity,service,host,attr.http.route,attr.payment.provider",
                               limit=500, initialSearch="", traceId="${param.trace}", columns="attr.http.route",
                               traceLink=f"/appbuilder/{ids['Trace']}/view?trace={{trace_id}}", traceQueryName="traces",
                               lineActions=as_json(INCIDENT))]),
    ], [services(datasets), provider("logs", "telemetry.logs", datasets["logs"], "Log lines of the shop"),
        provider("traces", "telemetry.traces", datasets["spans"], "Traces of the shop")], header("1h"))


def traces(datasets: dict, ids: dict) -> dict:
    return page("Traces", [
        row("tr-main", [widget("tr-view", "traceview", 0, 12, "Traces", height=820, queryName="traces",
                               traceId="", limit=500, logQueryName="logs",
                               logLink=f"/appbuilder/{ids['Logs']}/view?trace={{trace_id}}", spanActions="")]),
    ], [services(datasets), provider("traces", "telemetry.traces", datasets["spans"], "Traces of the shop"),
        provider("logs", "telemetry.logs", datasets["logs"], "Log lines of the shop")], header("1h"))


def trace(datasets: dict, ids: dict) -> dict:
    return page("Trace", [
        row("tc-main", [widget("tc-view", "traceview", 0, 12, "Trace", height=700, queryName="traces",
                               traceId="${param.trace}", logQueryName="logs",
                               logLink=f"/appbuilder/{ids['Logs']}/view?trace={{trace_id}}",
                               spanActions=as_json(INCIDENT))]),
    ], [provider("traces", "telemetry.traces", datasets["spans"], "One trace"),
        provider("logs", "telemetry.logs", datasets["logs"], "Log lines of the trace")])


LAYOUTS = {"Overview": overview, "Logs": logs, "Traces": traces, "Trace": trace}
