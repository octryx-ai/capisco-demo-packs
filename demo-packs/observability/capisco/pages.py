"""The pages of the Operations application as App Builder layouts: overview, logs, traces and one trace."""
from __future__ import annotations

import json

PAGES = ["Overview", "Logs", "Traces", "Trace"]


def as_json(value) -> str:
    return json.dumps(value, separators=(",", ":"))


def page(title: str, containers: list, queries: list) -> dict:
    return {"version": 1, "settings": {"title": title}, "containers": containers, "queries": queries}


def provider(query_name: str, provider_id: str, source: str, description: str, limit: int = 1000, **params) -> dict:
    return {"name": query_name, "kind": "provider", "providerId": provider_id, "params": {"source": source, **params},
            "description": description, "runOnLoad": True, "datasetId": "", "sql": "", "limit": limit}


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


def metric_chart(widget_id, title, query_name, column, span, unit):
    return widget(widget_id, "chart", column, span, title, chartType="line", chartHeight="260", queryName=query_name, xField="time",
                  seriesField="series", valueField="value", xValueType="timestamp", xFormat="datetime",
                  yAxisLabel=unit, showLegend="true", showGrid="true", lineInterpolation="linear")


INCIDENT = [{"label": "Open incident", "icon": "Siren", "workflow": {"workflowName": "Open incident from log line"}}]


def overview(datasets: dict, ids: dict) -> dict:
    return page("Overview", [
        row("ov-head", [widget("ov-title", "heading", 0, 12, "Fernhill Books - operations", level="h2", icon="Activity")]),
        row("ov-map", [
            widget("ov-graph", "graph", 0, 7, "Service map (last hour)", height=440, queryName="edges",
                   sourceField="source", targetField="target", edgeLabelField="calls", weightField="calls",
                   edgeColorField="status", edgeColors=as_json({"ok": "#238551", "warning": "#c87619", "critical": "#cd4246"}),
                   targetHighlightField="target_status",
                   highlightColors=as_json({"warning": "#c87619", "critical": "#cd4246"}),
                   edgeTooltipFields="calls,errors,error_rate,p95_ms", layout="dagre", showEdgeLabels="true"),
            widget("ov-errors", "logview", 7, 5, "Errors and warnings", height=440, queryName="logs",
                   facetFields="", defaultRange="-24h", limit=100, liveSeconds=10,
                   initialSearch="", initialFilters=as_json({"severity": ["ERROR", "WARN"]}), traceId="", traceLink=f"/appbuilder/{ids['Trace']}/view?trace={{trace_id}}",
                   lineActions=as_json(INCIDENT)),
        ]),
        row("ov-metrics", [
            metric_chart("ov-requests", "Failed requests per service (per 10 minutes)", "failed", 0, 6, "requests"),
            metric_chart("ov-cpu", "CPU used per service", "cpu", 6, 6, "share"),
        ]),
    ], [
        provider("edges", "telemetry.traces", datasets["spans"], "Calls between services", view="edges", **{"from": "-1h"}),
        provider("logs", "telemetry.logs", datasets["logs"], "Error and warning lines"),
        provider("failed", "telemetry.metrics", datasets["sums"], "Failed requests per service", limit=5000,
                 name="http.server.requests", aggregation="sum", step="10m",
                 include=as_json({"attr.outcome": ["error"]}), **{"from": "-24h"}),
        provider("cpu", "telemetry.metrics", datasets["gauges"], "CPU per service", limit=5000, name="process.cpu.utilization",
                 aggregation="avg", step="10m", **{"from": "-24h"}),
    ])


def logs(datasets: dict, ids: dict) -> dict:
    return page("Logs", [
        row("lg-main", [widget("lg-view", "logview", 0, 12, "Logs", height=760, queryName="logs",
                               facetFields="severity,service,host,attr.http.route,attr.payment.provider",
                               defaultRange="-1h", limit=500, liveSeconds=5, initialSearch="", traceId="${param.trace}",
                               traceLink=f"/appbuilder/{ids['Trace']}/view?trace={{trace_id}}",
                               lineActions=as_json(INCIDENT))]),
    ], [provider("logs", "telemetry.logs", datasets["logs"], "Log lines of the shop")])


def traces(datasets: dict, ids: dict) -> dict:
    return page("Traces", [
        row("tr-main", [widget("tr-view", "traceview", 0, 12, "Traces", height=760, queryName="traces",
                               traceId="", defaultRange="-1h", limit=200,
                               logLink=f"/appbuilder/{ids['Logs']}/view?trace={{trace_id}}", spanActions="")]),
    ], [provider("traces", "telemetry.traces", datasets["spans"], "Traces of the shop")])


def trace(datasets: dict, ids: dict) -> dict:
    return page("Trace", [
        row("tc-main", [widget("tc-view", "traceview", 0, 12, "Trace", height=640, queryName="traces",
                               traceId="${param.trace}", defaultRange="-24h", limit=100,
                               logLink=f"/appbuilder/{ids['Logs']}/view?trace={{trace_id}}",
                               spanActions=as_json([{"label": "Open incident", "icon": "Siren",
                                                     "workflow": {"workflowName": "Open incident from log line"}}]))]),
    ], [provider("traces", "telemetry.traces", datasets["spans"], "One trace")])


LAYOUTS = {"Overview": overview, "Logs": logs, "Traces": traces, "Trace": trace}
