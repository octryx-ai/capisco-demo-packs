"""The shop's telemetry in the open-source stack: logs to Loki and OpenSearch, spans to Tempo (OTLP), metrics for
Prometheus to scrape.

    python pipelines/sources.py load [data/telemetry]
    python pipelines/sources.py openmetrics [data/telemetry] > data/backfill.om

Takes the rows of generate.py (the ClickHouse layout) and writes them in each store's own format; live.py --sources
does the same every minute. Ports as in docker-compose.yml. Standard library only.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
LOKI = f"http://127.0.0.1:{os.environ.get('LOKI_PORT', '55447')}"
TEMPO_OTLP = f"http://127.0.0.1:{os.environ.get('TEMPO_OTLP_PORT', '55449')}"
OPENSEARCH = f"http://127.0.0.1:{os.environ.get('OPENSEARCH_PORT', '55451')}"
EXPORTER_PORT = int(os.environ.get("METRICS_EXPORTER_PORT", "55452"))
INDEX = "logs-fernhill"
KIND = {"Server": "SPAN_KIND_SERVER", "Client": "SPAN_KIND_CLIENT", "Internal": "SPAN_KIND_INTERNAL",
        "Producer": "SPAN_KIND_PRODUCER", "Consumer": "SPAN_KIND_CONSUMER"}


def post(url: str, body: bytes, content_type: str = "application/json") -> bytes:
    request = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": content_type})
    try:
        with urllib.request.urlopen(request, timeout=120) as answer:
            return answer.read()
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{url} refused: {e.read().decode('utf-8', 'replace')[:400]}") from None


def nanos(text: str) -> int:
    """ClickHouse DateTime64(9) text (UTC) as epoch nanoseconds."""
    seconds, _, fraction = text.partition(".")
    t = datetime.strptime(seconds, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    return int(t.timestamp()) * 1_000_000_000 + int((fraction or "0").ljust(9, "0")[:9])


def snake(key: str) -> str:
    return key.replace(".", "_").replace("-", "_")


# ------------------------------------------------------------------------------------------------------------ logs

def to_loki(rows: list[dict]) -> int:
    """Streams by shop, service, level and host; trace, span and attributes as structured metadata."""
    streams = defaultdict(list)
    for r in rows:
        res = r["ResourceAttributes"]
        labels = (res["tenant.id"], r["ServiceName"], r["SeverityText"].lower(), res.get("host.name", ""))
        meta = {snake(k): str(v) for k, v in r["LogAttributes"].items()}
        if r["TraceId"]:
            meta.update(trace_id=r["TraceId"], span_id=r["SpanId"])
        streams[labels].append([str(nanos(r["Timestamp"])), r["Body"], meta])
    payload = [{"stream": {"tenant": t, "service_name": s, "level": l, "host": h}, "values": sorted(v)}
               for (t, s, l, h), v in streams.items()]
    for i in range(0, len(payload), 200):
        post(f"{LOKI}/loki/api/v1/push", json.dumps({"streams": payload[i:i + 200]}).encode())
    return len(rows)


def ensure_index() -> None:
    """Text for the message, keywords for every other text field (facets aggregate on them)."""
    mapping = {"settings": {"number_of_replicas": 0}, "mappings": {
        "dynamic_templates": [{"text": {"match_mapping_type": "string", "mapping": {"type": "keyword", "ignore_above": 512}}}],
        "properties": {"@timestamp": {"type": "date"}, "message": {"type": "text"}}}}
    request = urllib.request.Request(f"{OPENSEARCH}/{INDEX}", data=json.dumps(mapping).encode(), method="PUT",
                                     headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(request, timeout=60).read()
    except urllib.error.HTTPError as e:
        if "resource_already_exists" not in e.read().decode("utf-8", "replace"):
            raise


def to_opensearch(rows: list[dict]) -> int:
    """One document per line in ECS field names, the shop in tenant.id."""
    lines = []
    for r in rows:
        ns = nanos(r["Timestamp"])
        stamp = datetime.fromtimestamp(ns // 1_000_000_000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + f".{(ns // 1_000_000) % 1000:03d}Z"
        doc = {"@timestamp": stamp, "message": r["Body"], "log": {"level": r["SeverityText"]},
               "service": {"name": r["ServiceName"]}, "host": {"name": r["ResourceAttributes"].get("host.name", "")},
               "tenant": {"id": r["ResourceAttributes"]["tenant.id"]},
               "labels": {snake(k): str(v) for k, v in r["LogAttributes"].items()}}
        if r["TraceId"]:
            doc["trace"], doc["span"] = {"id": r["TraceId"]}, {"id": r["SpanId"]}
        lines += [json.dumps({"index": {"_index": INDEX}}), json.dumps(doc)]
    for i in range(0, len(lines), 4000):
        answer = json.loads(post(f"{OPENSEARCH}/_bulk", ("\n".join(lines[i:i + 4000]) + "\n").encode(), "application/x-ndjson"))
        if answer.get("errors"):
            raise SystemExit("OpenSearch refused documents of the bulk load")
    post(f"{OPENSEARCH}/{INDEX}/_refresh", b"")
    return len(rows)


# ----------------------------------------------------------------------------------------------------------- spans

def attributes(values: dict) -> list[dict]:
    return [{"key": k, "value": {"stringValue": str(v)}} for k, v in values.items()]


def to_tempo(rows: list[dict]) -> int:
    """OTLP JSON, one resource per shop, service and host."""
    by_resource = defaultdict(list)
    for r in rows:
        start = nanos(r["Timestamp"])
        span = {"traceId": r["TraceId"], "spanId": r["SpanId"], "name": r["SpanName"],
                "kind": KIND.get(r["SpanKind"], "SPAN_KIND_INTERNAL"), "startTimeUnixNano": str(start),
                "endTimeUnixNano": str(start + int(r["Duration"])), "attributes": attributes(r["SpanAttributes"]),
                "status": {"code": "STATUS_CODE_ERROR" if r["StatusCode"] == "Error" else "STATUS_CODE_OK",
                           "message": r["StatusMessage"]}}
        if r["ParentSpanId"]:
            span["parentSpanId"] = r["ParentSpanId"]
        by_resource[json.dumps(r["ResourceAttributes"], sort_keys=True)].append(span)
    batch, size = [], 0
    for resource, spans in by_resource.items():
        for i in range(0, len(spans), 1000):
            batch.append({"resource": {"attributes": attributes(json.loads(resource))},
                          "scopeSpans": [{"scope": {"name": "fernhill.instrumentation"}, "spans": spans[i:i + 1000]}]})
            size += len(spans[i:i + 1000])
            if size >= 2000:
                post(f"{TEMPO_OTLP}/v1/traces", json.dumps({"resourceSpans": batch}).encode())
                batch, size = [], 0
    if batch:
        post(f"{TEMPO_OTLP}/v1/traces", json.dumps({"resourceSpans": batch}).encode())
    return len(rows)


# --------------------------------------------------------------------------------------------------------- metrics

class Exporter:
    """The shop's metrics in the Prometheus text format: request counters and CPU per shop and service."""

    def __init__(self):
        self.lock = threading.Lock()
        self.requests = defaultdict(float)
        self.cpu = {}

    def add(self, sums: list[dict], gauges: list[dict]) -> None:
        with self.lock:
            for r in sums:
                key = (r["ResourceAttributes"]["tenant.id"], r["ServiceName"], r["Attributes"].get("outcome", ""))
                self.requests[key] += float(r["Value"])
            for r in gauges:
                self.cpu[(r["ResourceAttributes"]["tenant.id"], r["ServiceName"])] = float(r["Value"])

    def text(self) -> str:
        with self.lock:
            out = ["# TYPE http_server_requests_total counter"]
            out += [f'http_server_requests_total{{tenant="{t}",service="{s}",outcome="{o}"}} {v}' for (t, s, o), v in sorted(self.requests.items())]
            out.append("# TYPE process_cpu_utilization gauge")
            out += [f'process_cpu_utilization{{tenant="{t}",service="{s}"}} {v}' for (t, s), v in sorted(self.cpu.items())]
            return "\n".join(out) + "\n"

    def serve(self) -> None:
        exporter = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = exporter.text().encode()
                self.send_response(200 if self.path == "/metrics" else 404)
                self.send_header("Content-Type", "text/plain; version=0.0.4")
                self.end_headers()
                self.wfile.write(body if self.path == "/metrics" else b"")

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("0.0.0.0", EXPORTER_PORT), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()


def openmetrics(sums: list[dict], gauges: list[dict]) -> str:
    """The metric rows as OpenMetrics for promtool's backfill: counters summed up over time, CPU as it is."""
    lines, total = ["# TYPE http_server_requests counter"], defaultdict(float)
    for r in sorted(sums, key=lambda r: r["TimeUnix"]):
        key = (r["ResourceAttributes"]["tenant.id"], r["ServiceName"], r["Attributes"].get("outcome", ""))
        total[key] += float(r["Value"])
        t, s, o = key
        lines.append(f'http_server_requests_total{{tenant="{t}",service="{s}",outcome="{o}"}} {total[key]} {stamp(r["TimeUnix"])}')
    lines.append("# TYPE process_cpu_utilization gauge")
    for r in sorted(gauges, key=lambda r: r["TimeUnix"]):
        lines.append(f'process_cpu_utilization{{tenant="{r["ResourceAttributes"]["tenant.id"]}",service="{r["ServiceName"]}"}} '
                     f'{float(r["Value"])} {stamp(r["TimeUnix"])}')
    return "\n".join(lines) + "\n# EOF\n"


def stamp(text: str) -> int:
    return int(datetime.strptime(text[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp())


def push(rows: dict) -> dict:
    """One batch of every table to Loki, OpenSearch and Tempo."""
    logs, spans = rows.get("otel_logs", []), rows.get("otel_traces", [])
    return {"loki": to_loki(logs) if logs else 0, "opensearch": to_opensearch(logs) if logs else 0,
            "tempo": to_tempo(spans) if spans else 0}


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in ("load", "openmetrics"):
        raise SystemExit(__doc__)
    folder = Path(sys.argv[2]) if len(sys.argv) > 2 else PACK / "data" / "telemetry"
    if sys.argv[1] == "openmetrics":
        read = lambda t: [json.loads(line) for line in (folder / f"{t}.jsonl").read_text(encoding="utf-8").splitlines()]
        sys.stdout.write(openmetrics(read("otel_metrics_sum"), read("otel_metrics_gauge")))
        return
    rows = {t: [json.loads(line) for line in (folder / f"{t}.jsonl").read_text(encoding="utf-8").splitlines()]
            for t in ("otel_logs", "otel_traces")}
    ensure_index()
    print(push(rows))


if __name__ == "__main__":
    main()
