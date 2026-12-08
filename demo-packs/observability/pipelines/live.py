"""Keeps the shop's telemetry current: fills the gap up to now, then adds every finished minute while it runs.

    python pipelines/live.py [--incident 20] [--once] [--sources]

--incident N lets the EU shop's payment provider time out for the next N minutes, to watch an outage arrive live.
--once fills the gap and stops. --sources also feeds Loki, Tempo and OpenSearch and serves the metrics for
Prometheus (pipelines/sources.py). Rows go straight into the telemetry database (see load.py). Standard library only.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate import PROFILES, Shop, Writer, simulate  # noqa: E402
from load import call, wait  # noqa: E402

MAX_GAP = timedelta(hours=24)


def last_minute() -> datetime | None:
    text = call("SELECT toUnixTimestamp(max(TimeUnix)) FROM otel.otel_metrics_gauge").strip()
    value = int(text or 0)
    return datetime.fromtimestamp(value, timezone.utc).replace(tzinfo=None) if value > 0 else None


def insert(w: Writer, sources=None) -> dict:
    counts = {}
    if sources is not None:
        exporter, feed = sources
        exporter.add(w.rows["otel_metrics_sum"], w.rows["otel_metrics_gauge"])
        counts["sources"] = feed.push({t: list(rows) for t, rows in w.rows.items()})
    for table, rows in w.rows.items():
        if rows:
            body = "\n".join(json.dumps(r, separators=(",", ":")) for r in rows).encode("utf-8")
            call(f"INSERT INTO otel.{table} FORMAT JSONEachRow", body)
        counts[table] = len(rows)
        rows.clear()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--incident", type=int, default=0, help="minutes of payment timeouts for the EU shop, from now")
    parser.add_argument("--once", action="store_true", help="fill up to now and stop")
    parser.add_argument("--sources", action="store_true", help="also feed Loki, Tempo, OpenSearch and the Prometheus exporter")
    args = parser.parse_args()
    wait()
    sources = None
    if args.sources:
        import sources as feed

        exporter = feed.Exporter()
        exporter.serve()
        feed.ensure_index()
        sources = (exporter, feed)
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0, tzinfo=None)
    incident = (now, now + timedelta(minutes=args.incident), "fernhill-eu") if args.incident else (now, now, "")
    rnd = random.Random()
    w = Writer(Path("."))
    shop = Shop(rnd, w, incident)
    peak = PROFILES["quickstart"][1]
    start = last_minute()
    start = start + timedelta(minutes=1) if start else now - timedelta(hours=1)
    start = max(start, now - MAX_GAP)
    while True:
        end = datetime.now(timezone.utc).replace(second=0, microsecond=0, tzinfo=None)
        if end > start:
            simulate(shop, rnd, w, start, end, peak)
            print(f"{start:%H:%M}..{end:%H:%M} UTC", insert(w, sources), flush=True)
            start = end
        if args.once:
            return
        time.sleep(max(1.0, 61 - datetime.now(timezone.utc).second))


if __name__ == "__main__":
    main()
