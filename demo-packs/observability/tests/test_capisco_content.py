"""The pages: every widget reads a page query that exists, telemetry queries name a source, the header is valid."""
from __future__ import annotations

import json

import pages
import pages_sources

DATASETS = {"logs": "dataset:otel_logs", "spans": "dataset:otel_traces", "sums": "dataset:otel_metrics_sum",
            "gauges": "dataset:otel_metrics_gauge"}
IDS = {name: i + 1 for i, name in enumerate(pages.PAGES)}


SOURCES = {"logs": "connector:fernhill-loki", "search": "connector:fernhill-search", "traces": "connector:fernhill-tempo",
           "metrics": "connector:fernhill-prometheus"}
SOURCE_IDS = {name: i + 10 for i, name in enumerate(pages_sources.PAGES)}


def layouts():
    out = {name: build(DATASETS, IDS) for name, build in pages.LAYOUTS.items()}
    out.update({f"oss {name}": build(SOURCES, SOURCE_IDS) for name, build in pages_sources.LAYOUTS.items()})
    return out


def widgets(layout):
    for container in layout["containers"]:
        yield from container["components"]


def test_every_widget_reads_a_query_of_its_page():
    for name, layout in layouts().items():
        queries = {q["name"]: q for q in layout["queries"]}
        for w in widgets(layout):
            for key in ("queryName", "traceQueryName", "logQueryName"):
                ref = w["properties"].get(key)
                if ref:
                    assert ref in queries, (name, w["id"], key, ref)


def test_telemetry_queries_name_their_source_and_a_known_view():
    views = {"telemetry.logs": {None, "lines", "facets", "histogram", "context"},
             "telemetry.traces": {None, "list", "trace", "edges", "rates"}, "telemetry.metrics": {None, "series", "names"}}
    for layout in layouts().values():
        for q in layout["queries"]:
            assert q["kind"] == "provider" and q["params"]["source"].startswith(("dataset:otel_", "connector:fernhill-"))
            assert q["params"].get("view") in views[q["providerId"]], q["name"]
            for key in ("include", "exclude"):
                if key in q["params"]:
                    assert isinstance(json.loads(q["params"][key]), dict)


def test_pages_with_a_time_range_offer_the_service_filter():
    for name, layout in layouts().items():
        header = layout["settings"].get("pageFilters")
        if name.endswith("Trace"):
            assert header is None
            continue
        assert header["time"]["name"] == "range" and header["filters"][0]["optionsQuery"] == "services"
        assert "services" in {q["name"] for q in layout["queries"]}


def test_actions_start_the_incident_workflow():
    for layout in layouts().values():
        for w in widgets(layout):
            for key in ("lineActions", "spanActions"):
                if w["properties"].get(key):
                    actions = json.loads(w["properties"][key])
                    assert all(a["workflow"]["workflowName"] == "Open incident from log line" for a in actions)
