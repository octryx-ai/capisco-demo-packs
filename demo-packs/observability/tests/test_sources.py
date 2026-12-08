"""The open-source stack feed: each store gets the same rows in its own format, with the shop on every record."""
from __future__ import annotations

import json

import pytest

import sources


@pytest.fixture()
def sent(monkeypatch):
    calls = []

    def post(url, body, content_type="application/json"):
        calls.append((url, body.decode("utf-8"), content_type))
        return b'{"errors": false}'

    monkeypatch.setattr(sources, "post", post)
    return calls


def test_loki_streams_carry_the_shop_and_metadata(day, sent):
    rows = day["otel_logs"][:200]
    assert sources.to_loki(rows) == 200
    streams = [s for url, body, _ in sent for s in json.loads(body)["streams"]]
    assert all(set(s["stream"]) == {"tenant", "service_name", "level", "host"} for s in streams)
    assert {s["stream"]["tenant"] for s in streams} <= {"fernhill-uk", "fernhill-eu"}
    assert sum(len(s["values"]) for s in streams) == 200
    first = streams[0]["values"][0]
    assert first[0].isdigit() and len(first[0]) == 19 and isinstance(first[2], dict)


def test_tempo_gets_otlp_with_resource_and_status(day, sent):
    rows = day["otel_traces"][:300]
    assert sources.to_tempo(rows) == 300
    payload = json.loads(sent[0][1])
    resource = payload["resourceSpans"][0]["resource"]["attributes"]
    assert any(a["key"] == "tenant.id" for a in resource)
    span = payload["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    assert span["kind"].startswith("SPAN_KIND_") and span["status"]["code"] in ("STATUS_CODE_OK", "STATUS_CODE_ERROR")
    assert int(span["endTimeUnixNano"]) > int(span["startTimeUnixNano"])
    assert sum(len(r["scopeSpans"][0]["spans"]) for url, body, _ in sent for r in json.loads(body)["resourceSpans"]) == 300


def test_opensearch_documents_use_ecs_names(day, sent):
    assert sources.to_opensearch(day["otel_logs"][:50]) == 50
    url, body, content_type = sent[0]
    assert url.endswith("/_bulk") and content_type == "application/x-ndjson"
    docs = [json.loads(line) for line in body.splitlines()[1::2]]
    assert all(d["tenant"]["id"] in ("fernhill-uk", "fernhill-eu") and d["@timestamp"].endswith("Z") for d in docs)
    assert {"message", "log", "service", "host", "labels"} <= set(docs[0])


def test_metrics_as_openmetrics_and_for_scraping(day):
    sums, gauges = day["otel_metrics_sum"][:120], day["otel_metrics_gauge"][:60]
    text = sources.openmetrics(sums, gauges)
    assert text.endswith("# EOF\n") and 'http_server_requests_total{tenant="' in text
    counts = [float(line.split()[1]) for line in text.splitlines() if line.startswith("http_server_requests_total")]
    assert counts and all(c >= 0 for c in counts)
    exporter = sources.Exporter()
    exporter.add(sums, gauges)
    scraped = exporter.text()
    assert "# TYPE process_cpu_utilization gauge" in scraped and 'outcome="error"' in scraped
