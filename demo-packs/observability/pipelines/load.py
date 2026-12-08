"""Creates the OpenTelemetry tables in the telemetry database and loads the generated rows.

    python pipelines/load.py [data/telemetry]

The database is ClickHouse on 127.0.0.1:$TELEMETRY_DB_HTTP_PORT (default 55446), user and password demo (local only).
Standard library only: statements and rows go over ClickHouse's HTTP interface.
"""
from __future__ import annotations

import base64
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
TABLES = ["otel_logs", "otel_traces", "otel_metrics_gauge", "otel_metrics_sum"]


def url(query: str = "") -> str:
    host = os.environ.get("TELEMETRY_DB_HOST", "127.0.0.1")
    port = os.environ.get("TELEMETRY_DB_HTTP_PORT", "55446")
    return f"http://{host}:{port}/" + (("?" + urllib.parse.urlencode({"query": query})) if query else "")


def call(query: str, body: bytes | None = None) -> str:
    user = os.environ.get("TELEMETRY_DB_USER", "demo")
    password = os.environ.get("TELEMETRY_DB_PASSWORD", "demo")
    request = urllib.request.Request(url(query) if body is not None else url(), data=body if body is not None
                                     else query.encode("utf-8"), method="POST")
    request.add_header("Authorization", "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode())
    try:
        with urllib.request.urlopen(request, timeout=300) as answer:
            return answer.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        raise SystemExit(f"ClickHouse refused: {e.read().decode('utf-8', 'replace')[:500]}") from None


def wait(seconds: int = 60) -> None:
    end = time.time() + seconds
    while True:
        try:
            call("SELECT 1")
            return
        except (OSError, SystemExit):
            if time.time() > end:
                raise SystemExit("the telemetry database does not answer; start it with `make up`")
            time.sleep(1)


def create() -> None:
    call("CREATE DATABASE IF NOT EXISTS otel")
    text = (PACK / "pipelines" / "schema.sql").read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if not line.lstrip().startswith("--")]
    for statement in "\n".join(lines).split(";"):
        if statement.strip():
            call(statement)


def load(folder: Path) -> dict:
    wait()
    create()
    counts = {}
    for table in TABLES:
        data = (folder / f"{table}.jsonl").read_bytes()
        call(f"INSERT INTO otel.{table} FORMAT JSONEachRow", data)
        counts[table] = int(call(f"SELECT count() FROM otel.{table}").strip())
    return counts


if __name__ == "__main__":
    print(load(Path(sys.argv[1]) if len(sys.argv) > 1 else PACK / "data" / "telemetry"))
