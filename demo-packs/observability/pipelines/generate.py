"""Telemetry of Fernhill Books, a fictional online bookshop with two shops (tenants), as OpenTelemetry rows.

    python pipelines/generate.py --seed 42 --profile quickstart --out data/telemetry

Writes otel_logs.jsonl, otel_traces.jsonl, otel_metrics_gauge.jsonl and otel_metrics_sum.jsonl (JSONEachRow) for the
24 hours before --end (default: now, whole minutes). The same seed and end give the same rows. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import math
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

TENANTS = {"fernhill-uk": 1.0, "fernhill-eu": 0.7}
PROFILES = {"quickstart": (24, 6.0), "standard": (24 * 7, 24.0)}
SERVICES = ["web-frontend", "catalog", "inventory", "checkout", "payment", "shipping"]
VERSION = {"web-frontend": "4.12.0", "catalog": "2.3.1", "inventory": "1.9.4", "checkout": "3.0.2",
           "payment": "2.7.0", "shipping": "1.4.3"}
HOSTS = {s: [f"{s}-{i}" for i in range(1, 3)] for s in SERVICES}
SEVERITY = {"DEBUG": 5, "INFO": 9, "WARN": 13, "ERROR": 17}


class Writer:
    """Collects rows per table and writes them as JSON lines."""

    def __init__(self, out: Path):
        self.out = out
        self.rows = {"otel_logs": [], "otel_traces": [], "otel_metrics_gauge": [], "otel_metrics_sum": []}

    def write(self) -> dict:
        self.out.mkdir(parents=True, exist_ok=True)
        counts = {}
        for table, rows in self.rows.items():
            rows.sort(key=lambda r: r.get("Timestamp") or r.get("TimeUnix"))
            with (self.out / f"{table}.jsonl").open("w", encoding="utf-8") as f:
                for row in rows:
                    f.write(json.dumps(row, separators=(",", ":")) + "\n")
            counts[table] = len(rows)
        return counts


def ns_text(t: datetime) -> str:
    """ClickHouse DateTime64(9) text in UTC."""
    return t.strftime("%Y-%m-%d %H:%M:%S.%f") + "000"


def resource(tenant: str, service: str, host: str) -> dict:
    return {"service.name": service, "service.version": VERSION[service], "host.name": host,
            "deployment.environment.name": "production", "tenant.id": tenant}


class Shop:
    """One request at a time: a trace of spans with the logs they write."""

    def __init__(self, rnd: random.Random, w: Writer, incident: tuple):
        self.rnd = rnd
        self.w = w
        self.incident = incident

    def ids(self, n: int) -> str:
        return "".join(self.rnd.choice("0123456789abcdef") for _ in range(n))

    def in_incident(self, tenant: str, t: datetime) -> bool:
        start, end, who = self.incident
        return who == tenant and start <= t < end

    def span(self, tenant, trace, parent, service, name, kind, start, ms, status="Ok", message="", attrs=None):
        span_id = self.ids(16)
        host = self.rnd.choice(HOSTS[service])
        self.w.rows["otel_traces"].append({
            "Timestamp": ns_text(start), "TraceId": trace, "SpanId": span_id, "ParentSpanId": parent,
            "TraceState": "", "SpanName": name, "SpanKind": kind, "ServiceName": service,
            "ResourceAttributes": resource(tenant, service, host), "ScopeName": "fernhill.instrumentation",
            "ScopeVersion": "1.0.0", "ScopeAttributes": {}, "SpanAttributes": attrs or {},
            "Duration": int(ms * 1_000_000), "StatusCode": status, "StatusMessage": message,
            "Events.Timestamp": [], "Events.Name": [], "Events.Attributes": [],
            "Links.TraceId": [], "Links.SpanId": [], "Links.TraceState": [], "Links.Attributes": []})
        return span_id, host

    def log(self, tenant, service, host, t, level, body, trace="", span="", attrs=None):
        self.w.rows["otel_logs"].append({
            "Timestamp": ns_text(t), "TraceId": trace, "SpanId": span, "TraceFlags": 1 if trace else 0,
            "SeverityText": level, "SeverityNumber": SEVERITY[level], "ServiceName": service, "Body": body,
            "ResourceSchemaUrl": "", "ResourceAttributes": resource(tenant, service, host), "ScopeSchemaUrl": "",
            "ScopeName": "fernhill.logging", "ScopeVersion": "1.0.0", "ScopeAttributes": {},
            "LogAttributes": attrs or {}, "EventName": ""})

    def browse(self, tenant: str, t: datetime):
        trace = self.ids(32)
        book = self.rnd.randint(1000, 9999)
        db_ms = self.rnd.lognormvariate(1.6, 0.5)
        slow = self.rnd.random() < 0.02
        if slow:
            db_ms *= 25
        cat_ms = db_ms + self.rnd.uniform(2, 8)
        stock_ms = self.rnd.lognormvariate(1.2, 0.4)
        total = cat_ms + stock_ms + self.rnd.uniform(3, 12)
        route = "/books/{id}"
        root, fh = self.span(tenant, trace, "", "web-frontend", "GET " + route, "Server", t, total,
                             attrs={"http.request.method": "GET", "http.route": route,
                                    "http.response.status_code": "200"})
        cat, ch = self.span(tenant, trace, root, "catalog", "GetBook", "Server", t + ms(2), cat_ms,
                            attrs={"book.id": str(book)})
        _, dh = self.span(tenant, trace, cat, "catalog", "SELECT books", "Client", t + ms(3), db_ms,
                          attrs={"db.system": "postgresql", "db.operation": "SELECT"})
        inv, ih = self.span(tenant, trace, root, "inventory", "GetStock", "Server", t + ms(cat_ms + 3), stock_ms,
                            attrs={"book.id": str(book)})
        if slow:
            self.log(tenant, "catalog", ch, t + ms(3 + db_ms), "WARN",
                     f"Slow query: SELECT books took {db_ms:.0f} ms (book {book})", trace, cat,
                     {"db.statement.kind": "SELECT", "duration_ms": f"{db_ms:.0f}"})
        self.log(tenant, "web-frontend", fh, t + ms(total), "INFO",
                 f"GET /books/{book} 200 in {total:.0f} ms", trace, root,
                 {"http.route": route, "http.response.status_code": "200"})

    def checkout(self, tenant: str, t: datetime):
        trace = self.ids(32)
        order = f"ORD-{self.rnd.randint(100000, 999999)}"
        items = self.rnd.randint(1, 4)
        failing = self.in_incident(tenant, t) and self.rnd.random() < 0.8
        reserve_ms = self.rnd.lognormvariate(2.0, 0.3)
        pay_ms = 5000.0 if failing else self.rnd.lognormvariate(4.6, 0.35)
        ship_ms = 0 if failing else self.rnd.lognormvariate(2.4, 0.3)
        co_ms = reserve_ms + pay_ms + ship_ms + self.rnd.uniform(5, 15)
        total = co_ms + self.rnd.uniform(4, 10)
        code = "502" if failing else "200"
        root, fh = self.span(tenant, trace, "", "web-frontend", "POST /checkout", "Server", t, total,
                             "Error" if failing else "Ok", "Bad gateway" if failing else "",
                             {"http.request.method": "POST", "http.route": "/checkout",
                              "http.response.status_code": code})
        co, ch = self.span(tenant, trace, root, "checkout", "PlaceOrder", "Server", t + ms(3), co_ms,
                           "Error" if failing else "Ok", "payment failed" if failing else "",
                           {"order.id": order, "cart.items": str(items)})
        self.span(tenant, trace, co, "inventory", "ReserveStock", "Server", t + ms(5), reserve_ms,
                  attrs={"order.id": order, "cart.items": str(items)})
        pay_start = t + ms(6 + reserve_ms)
        pay, ph = self.span(tenant, trace, co, "payment", "AuthorisePayment", "Server", pay_start, pay_ms,
                            "Error" if failing else "Ok", "upstream timeout" if failing else "",
                            {"order.id": order, "payment.provider": "cardgate"})
        self.span(tenant, trace, pay, "payment", "POST cardgate /authorise", "Client", pay_start + ms(2),
                  pay_ms - 4, "Error" if failing else "Ok", "timeout" if failing else "",
                  {"server.address": "api.cardgate.example", "http.request.method": "POST"})
        if failing:
            self.log(tenant, "payment", ph, pay_start + ms(pay_ms), "ERROR",
                     f"Payment authorisation timed out after 5000 ms (order {order}, provider cardgate)",
                     trace, pay, {"order.id": order, "payment.provider": "cardgate", "error.type": "timeout"})
            self.log(tenant, "checkout", ch, t + ms(co_ms), "ERROR",
                     f"Order {order} not placed: payment failed", trace, co, {"order.id": order})
            self.log(tenant, "web-frontend", fh, t + ms(total), "WARN",
                     f"POST /checkout 502 in {total:.0f} ms", trace, root,
                     {"http.route": "/checkout", "http.response.status_code": "502"})
            return
        self.span(tenant, trace, co, "shipping", "CreateShipment", "Server", pay_start + ms(pay_ms + 2), ship_ms,
                  attrs={"order.id": order})
        self.log(tenant, "payment", ph, pay_start + ms(pay_ms), "INFO",
                 f"Payment authorised for order {order} in {pay_ms:.0f} ms", trace, pay,
                 {"order.id": order, "payment.provider": "cardgate"})
        self.log(tenant, "checkout", ch, t + ms(co_ms), "INFO", f"Order {order} placed with {items} item(s)",
                 trace, co, {"order.id": order, "cart.items": str(items)})
        self.log(tenant, "web-frontend", fh, t + ms(total), "INFO", f"POST /checkout 200 in {total:.0f} ms",
                 trace, root, {"http.route": "/checkout", "http.response.status_code": "200"})


def ms(value: float) -> timedelta:
    return timedelta(milliseconds=value)


def load_curve(t: datetime) -> float:
    """Shoppers per minute relative to the peak: quiet at night, busy in the evening (UTC)."""
    hour = t.hour + t.minute / 60
    return 0.15 + 0.85 * max(0.0, math.sin((hour - 6) / 24 * 2 * math.pi)) ** 1.5


def metrics(w: Writer, rnd: random.Random, tenant: str, t: datetime, requests: dict, errors: dict):
    unix = t.strftime("%Y-%m-%d %H:%M:%S")
    for service in SERVICES:
        host = HOSTS[service][0]
        base = {"ResourceAttributes": resource(tenant, service, host), "ResourceSchemaUrl": "",
                "ScopeName": "fernhill.metrics", "ScopeVersion": "1.0.0", "ScopeAttributes": {},
                "ScopeDroppedAttrCount": 0, "ScopeSchemaUrl": "", "ServiceName": service,
                "StartTimeUnix": unix, "TimeUnix": unix, "Flags": 0}
        cpu = min(0.98, 0.08 + 0.02 * requests.get(service, 0) + rnd.uniform(0, 0.05))
        w.rows["otel_metrics_gauge"].append({**base, "MetricName": "process.cpu.utilization",
                                             "MetricDescription": "CPU used by the process", "MetricUnit": "1",
                                             "Attributes": {}, "Value": round(cpu, 4)})
        for outcome, value in (("ok", requests.get(service, 0) - errors.get(service, 0)),
                               ("error", errors.get(service, 0))):
            w.rows["otel_metrics_sum"].append({**base, "MetricName": "http.server.requests",
                                               "MetricDescription": "Requests handled in the minute",
                                               "MetricUnit": "{request}", "Attributes": {"outcome": outcome},
                                               "Value": float(value), "AggregationTemporality": 1,
                                               "IsMonotonic": False})


def simulate(shop: "Shop", rnd: random.Random, w: Writer, start: datetime, end: datetime, peak: float) -> None:
    """Shoppers of both shops minute by minute from start to end: traces, logs and the minute's metrics."""
    t = start
    while t < end:
        for tenant, share in TENANTS.items():
            expected = peak * share * load_curve(t)
            count = sum(1 for _ in range(12) if rnd.random() < expected / 12)
            requests, errors = {}, {}
            for _ in range(count):
                at = t + timedelta(seconds=rnd.uniform(0, 59.9))
                if rnd.random() < 0.3:
                    before = len(w.rows["otel_logs"])
                    shop.checkout(tenant, at)
                    failed = any(r["SeverityText"] == "ERROR" for r in w.rows["otel_logs"][before:])
                    for s in ("web-frontend", "checkout", "inventory", "payment"):
                        requests[s] = requests.get(s, 0) + 1
                    if failed:
                        for s in ("web-frontend", "checkout", "payment"):
                            errors[s] = errors.get(s, 0) + 1
                    else:
                        requests["shipping"] = requests.get("shipping", 0) + 1
                else:
                    shop.browse(tenant, at)
                    for s in ("web-frontend", "catalog", "inventory"):
                        requests[s] = requests.get(s, 0) + 1
            metrics(w, rnd, tenant, t, requests, errors)
            if t.minute % 15 == 0:
                host = HOSTS["inventory"][0]
                shop.log(tenant, "inventory", host, t, "DEBUG", "Stock cache refreshed",
                         attrs={"cache.entries": str(rnd.randint(4000, 5200))})
        t += timedelta(minutes=1)


def generate(seed: int, profile: str, out: Path, end: datetime | None = None) -> dict:
    hours, peak = PROFILES[profile]
    end = (end or datetime.now(timezone.utc)).replace(second=0, microsecond=0, tzinfo=None)
    start = end - timedelta(hours=hours)
    rnd = random.Random(seed)
    w = Writer(out)
    # The payment provider times out for the EU shop for 40 minutes at the evening peak (17:40 UTC), the last one
    # that ended at least an hour before the end.
    incident_start = (end - timedelta(hours=1, minutes=40)).replace(hour=17, minute=40)
    if incident_start + timedelta(minutes=40) > end - timedelta(hours=1):
        incident_start -= timedelta(days=1)
    shop = Shop(rnd, w, (incident_start, incident_start + timedelta(minutes=40), "fernhill-eu"))
    simulate(shop, rnd, w, start, end, peak)
    return w.write()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--profile", choices=sorted(PROFILES), default="quickstart")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "data" / "telemetry")
    parser.add_argument("--end", help="UTC end, e.g. 2026-12-08T12:00 (default: now)")
    args = parser.parse_args()
    end = datetime.fromisoformat(args.end).replace(tzinfo=timezone.utc) if args.end else None
    print(generate(args.seed, args.profile, args.out, end))


if __name__ == "__main__":
    main()
