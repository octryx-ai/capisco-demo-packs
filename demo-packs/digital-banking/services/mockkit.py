"""Shared machinery of the pack's mock services (standard library only).

Each service is a small threaded HTTP server with:
- API key auth: header X-API-Key, compared in constant time; the key comes from the environment, never a file here.
- A token-bucket rate limit per key (429 with Retry-After).
- Simulated latency per operation (seeded log-normal around a median, scaled by --latency-scale).
- Fault injection, switched on at start (--fault) or at run time (POST /v1/ops/faults): errors (503), slow,
  timeouts (504 after a wait), rate_limit and lost_response (the write is done, the answer is lost: 503;
  a replay with the same idempotency key is answered normally).
- A journal of the last calls and per-operation statistics, served under /v1/ops/*.
- The OpenAPI document of the service at /openapi.yaml (no key needed).
"""
from __future__ import annotations

import argparse
import hmac
import json
import math
import os
import random
import re
import sys
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

UTC = timezone.utc
FAULT_MODES = ("none", "errors", "slow", "timeouts", "rate_limit", "lost_response")
JOURNAL_SIZE = 2000
MAX_BODY = 64 * 1024


def now() -> datetime:
    return datetime.now(UTC)


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.headers = status, code, message, headers or {}


def bad(message: str, code: str = "invalid_request") -> ApiError:
    return ApiError(400, code, message)


def text_param(body: dict, name: str, required=True, maximum=200) -> str | None:
    value = body.get(name)
    if value is None or str(value).strip() == "":
        if required:
            raise bad(f"{name} is required")
        return None
    value = str(value).strip()
    if len(value) > maximum:
        raise bad(f"{name} is longer than {maximum} characters")
    return value


def number_param(body: dict, name: str, required=True, low=None, high=None) -> float | None:
    """Numbers arrive as JSON numbers or as text (a REST connector's body template fills in text)."""
    raw = body.get(name)
    if raw is None or str(raw).strip() == "":
        if required:
            raise bad(f"{name} is required")
        return None
    try:
        value = float(str(raw).strip())
    except ValueError:
        raise bad(f"{name} must be a number") from None
    if math.isnan(value) or (low is not None and value < low) or (high is not None and value > high):
        raise bad(f"{name} is out of range")
    return value


class Bucket:
    def __init__(self, rate: float, burst: float):
        self.rate, self.burst, self.tokens, self.at = rate, burst, burst, time.monotonic()

    def take(self, rate: float) -> bool:
        current = time.monotonic()
        self.tokens = min(self.burst, self.tokens + (current - self.at) * rate)
        self.at = current
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


class Service:
    """Routes, state and the simulation of one mock service."""

    def __init__(self, name: str, version: str, spec_path: Path, options):
        self.name, self.version, self.spec_path, self.options = name, version, spec_path, options
        self.routes = []
        self.lock = threading.RLock()
        self.rng = random.Random(f"{options.seed}:{name}:latency")
        self.started = now()
        self.journal = deque(maxlen=JOURNAL_SIZE)
        self.bucket = Bucket(options.rate_limit, options.burst)
        self.fault = {"mode": "none"}
        if options.fault and options.fault != "none":
            self.set_fault({"mode": options.fault, "rate": options.fault_rate, "durationSeconds": 3600})
        key = os.environ.get(options.key_env, "")
        if not key and not options.allow_without_key:
            raise SystemExit(f"{options.key_env} is not set: the service needs an API key (see services/README.md)")
        self.key = key.encode("utf-8")
        self.medians = {}
        self.add("GET", "/v1/ops/health", "getServiceHealth", self.ops_health, ops=True)
        self.add("GET", "/v1/ops/stats", "listOperationStats", self.ops_stats, ops=True)
        self.add("GET", "/v1/ops/requests", "listRecentRequests", self.ops_requests, ops=True)
        self.add("GET", "/v1/ops/faults", "getFault", self.ops_get_fault, ops=True)
        self.add("POST", "/v1/ops/faults", "setFault", self.ops_set_fault, ops=True)

    # ---- routing ---------------------------------------------------------
    def add(self, method: str, template: str, operation: str, handler, median_ms: float = 40, ops=False):
        pattern = re.compile("^" + re.sub(r"\{(\w+)}", r"(?P<\1>[^/]+)", template) + "$")
        self.routes.append((method, pattern, operation, handler, ops))
        self.medians[operation] = median_ms

    def match(self, method: str, path: str):
        allowed = False
        for m, pattern, operation, handler, ops in self.routes:
            found = pattern.match(path)
            if found:
                if m == method:
                    return operation, handler, ops, found.groupdict()
                allowed = True
        raise ApiError(405 if allowed else 404, "method_not_allowed" if allowed else "not_found",
                       "No such operation")

    # ---- simulation ------------------------------------------------------
    def active_fault(self, operation: str) -> dict | None:
        with self.lock:
            fault = dict(self.fault)
        if fault["mode"] == "none":
            return None
        if fault.get("until") and now() >= fault["until"]:
            with self.lock:
                self.fault = {"mode": "none"}
            return None
        if fault.get("operation") and fault["operation"] != operation:
            return None
        return fault

    def latency(self, operation: str) -> float:
        with self.lock:
            value = self.rng.lognormvariate(math.log(self.medians.get(operation, 40)), 0.45)
        return value * self.options.latency_scale / 1000.0

    def chance(self, rate: float) -> bool:
        with self.lock:
            return self.rng.random() < rate

    def set_fault(self, body: dict) -> dict:
        mode = str(body.get("mode") or "none").strip()
        if mode not in FAULT_MODES:
            raise bad("mode must be one of " + ", ".join(FAULT_MODES))
        fault = {"mode": mode}
        if mode != "none":
            fault["rate"] = number_param(body, "rate", False, 0, 1)
            fault["rate"] = 1.0 if fault["rate"] is None else fault["rate"]
            fault["extraLatencyMs"] = int(number_param(body, "extraLatencyMs", False, 0, 60000) or 1500)
            fault["operation"] = text_param(body, "operation", False, 80)
            seconds = number_param(body, "durationSeconds", False, 5, 3600) or 120
            fault["since"] = now()
            fault["until"] = now() + timedelta(seconds=seconds)
        with self.lock:
            self.fault = fault
        return self.fault_view()

    def fault_view(self) -> dict:
        with self.lock:
            fault = dict(self.fault)
        if fault.get("until") and now() >= fault["until"]:
            fault = {"mode": "none"}
        return {"service": self.name, "mode": fault["mode"], "rate": fault.get("rate"),
                "extraLatencyMs": fault.get("extraLatencyMs") if fault["mode"] == "slow" else None,
                "operation": fault.get("operation"),
                "since": iso(fault["since"]) if fault.get("since") else None,
                "until": iso(fault["until"]) if fault.get("until") else None}

    # ---- journal and statistics ------------------------------------------
    def record(self, entry: dict) -> None:
        with self.lock:
            self.journal.append(entry)

    def window(self, minutes: float) -> list:
        since = now() - timedelta(minutes=minutes)
        with self.lock:
            return [e for e in self.journal if e["_at"] >= since]

    @staticmethod
    def failed(entry: dict) -> bool:
        return entry["status"] >= 500 or entry["status"] == 429

    @staticmethod
    def percentile(values: list, share: float):
        if not values:
            return None
        ordered = sorted(values)
        return ordered[min(len(ordered) - 1, int(math.ceil(share * len(ordered))) - 1)]

    def ops_health(self, request) -> dict:
        recent = self.window(15)
        errors = sum(1 for e in recent if self.failed(e))
        rate = errors / len(recent) if recent else 0.0
        fault = self.fault_view()
        status = "ok"
        if fault["mode"] in ("errors", "timeouts", "lost_response") and (fault["rate"] or 0) >= 0.9:
            status = "down"
        elif fault["mode"] != "none" or rate >= 0.05:
            status = "degraded"
        return {"service": self.name, "version": self.version, "status": status, "faultMode": fault["mode"],
                "faultUntil": fault["until"], "callsLast15m": len(recent), "failedLast15m": errors,
                "errorRateLast15m": round(rate, 4),
                "p95LatencyMsLast15m": self.percentile([e["latencyMs"] for e in recent], 0.95),
                "uptimeSeconds": int((now() - self.started).total_seconds()), "startedAt": iso(self.started)}

    def ops_stats(self, request) -> dict:
        minutes = number_param(request.query, "windowMinutes", False, 1, 1440) or 15
        groups = {}
        for entry in self.window(minutes):
            groups.setdefault(entry["operation"], []).append(entry)
        items = []
        for operation in sorted(groups):
            entries = groups[operation]
            latencies = [e["latencyMs"] for e in entries]
            failed = [e for e in entries if self.failed(e)]
            items.append({"operation": operation, "calls": len(entries), "failed": len(failed),
                          "errorRate": round(len(failed) / len(entries), 4),
                          "p50LatencyMs": self.percentile(latencies, 0.5),
                          "p95LatencyMs": self.percentile(latencies, 0.95),
                          "lastStatus": entries[-1]["status"], "lastCallAt": entries[-1]["at"],
                          "lastFailureAt": failed[-1]["at"] if failed else None})
        return {"service": self.name, "windowMinutes": minutes, "items": items}

    def ops_requests(self, request) -> dict:
        limit = int(number_param(request.query, "limit", False, 1, JOURNAL_SIZE) or 200)
        outcome = text_param(request.query, "outcome", False, 20)
        operation = (text_param(request.query, "operation", False, 80) or "").lower()
        with self.lock:
            entries = [e for e in self.journal if operation in e["operation"].lower()]
        if outcome == "failed":
            entries = [e for e in entries if self.failed(e) or e["status"] == 504]
        elif outcome:
            entries = [e for e in entries if e["outcome"] == outcome]
        items = [{k: v for k, v in e.items() if not k.startswith("_")} for e in reversed(entries[-limit:])]
        return {"service": self.name, "items": items, "total": len(entries)}

    def ops_get_fault(self, request) -> dict:
        return self.fault_view()

    def ops_set_fault(self, request) -> dict:
        return self.set_fault(request.body)

    # ---- running -----------------------------------------------------------
    def serve(self) -> None:
        server = ThreadingHTTPServer((self.options.host, self.options.port), make_handler(self))
        server.daemon_threads = True
        print(f"{self.name} {self.version} listening on http://{self.options.host}:{self.options.port} "
              f"(seed {self.options.seed}, OpenAPI at /openapi.yaml)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()


class Request:
    def __init__(self, path_params: dict, query: dict, body: dict, headers):
        self.params, self.query, self.body, self.headers = path_params, query, body, headers


def outcome_of(status: int) -> str:
    if status < 400:
        return "ok"
    return {429: "rate_limited", 503: "server_error", 504: "timeout", 401: "denied", 403: "denied",
            404: "not_found", 409: "conflict", 422: "rejected"}.get(status, "client_error" if status < 500 else "server_error")


def make_handler(service: Service):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"{service.name}/{service.version}"
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # the journal replaces the access log
            if service.options.verbose:
                sys.stderr.write("%s %s\n" % (service.name, fmt % args))

        def do_GET(self):
            self.handle_call("GET")

        def do_POST(self):
            self.handle_call("POST")

        def do_PUT(self):
            self.handle_call("PUT")

        def do_DELETE(self):
            self.handle_call("DELETE")

        def send(self, status: int, payload, headers: dict | None = None, content_type="application/json"):
            raw = payload if isinstance(payload, bytes) else json.dumps(payload, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(raw)

        def handle_call(self, method: str):
            started = time.monotonic()
            request_id = uuid.uuid4().hex[:16]
            url = urlparse(self.path)
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(length, MAX_BODY + 1)) if length else b""
            if url.path in ("/openapi.yaml", "/openapi.yml"):
                self.send(200, service.spec_path.read_bytes(), content_type="application/yaml")
                return
            operation, ops, status, fault_used, replay, key_used = "unknown", False, 500, "", False, None
            payload, headers = None, {"X-Request-Id": request_id}
            try:
                operation, handler, ops, params = service.match(method, url.path)
                if service.key and not hmac.compare_digest(
                        (self.headers.get("X-API-Key") or "").encode("utf-8"), service.key):
                    raise ApiError(401, "unauthorized", "Missing or wrong X-API-Key")
                fault = None if ops else service.active_fault(operation)
                rate = service.options.rate_limit
                if fault and fault["mode"] == "rate_limit" and service.chance(fault["rate"]):
                    rate = 1.0
                    fault_used = "rate_limit"
                with service.lock:
                    allowed = ops or service.bucket.take(rate)
                if not allowed:
                    raise ApiError(429, "rate_limited", "Too many requests", {"Retry-After": "1"})
                if len(raw) > MAX_BODY:
                    raise bad("Body too large")
                try:
                    body = json.loads(raw.decode("utf-8")) if raw else {}
                except ValueError:
                    raise bad("Body is not valid JSON") from None
                if not isinstance(body, dict):
                    raise bad("Body must be a JSON object")
                query = {k: v[-1] for k, v in parse_qs(url.query).items()}
                if not ops:
                    time.sleep(service.latency(operation))
                    if fault and fault["mode"] == "slow" and service.chance(fault["rate"]):
                        fault_used = "slow"
                        time.sleep(fault["extraLatencyMs"] / 1000.0)
                    if fault and fault["mode"] == "errors" and service.chance(fault["rate"]):
                        fault_used = "errors"
                        raise ApiError(503, "unavailable", "Service unavailable (simulated)")
                    if fault and fault["mode"] == "timeouts" and service.chance(fault["rate"]):
                        fault_used = "timeouts"
                        time.sleep(service.options.timeout_seconds)
                        raise ApiError(504, "timeout", "Upstream timeout (simulated)")
                    if service.options.error_rate and service.chance(service.options.error_rate):
                        fault_used = "background"
                        raise ApiError(503, "unavailable", "Service unavailable (simulated background error)")
                request = Request(params, query, body, self.headers)
                key_used = self.headers.get("Idempotency-Key") or body.get("idempotencyKey")
                result = handler(request)
                status = 200
                if isinstance(result, tuple):
                    status, result = result
                replay = isinstance(result, dict) and bool(result.get("idempotentReplay"))
                # A replay (same idempotency key) is never lost, so a retry always learns the first result.
                if fault and fault["mode"] == "lost_response" and method == "POST" and not replay \
                        and service.chance(fault["rate"]):
                    fault_used = "lost_response"
                    raise ApiError(503, "unavailable", "Answer lost after the change was made (simulated)")
                payload = result
            except ApiError as error:
                status = error.status
                headers.update(error.headers)
                payload = {"error": error.code, "message": error.message, "requestId": request_id}
            except Exception as error:  # a bug in a mock must still answer
                status = 500
                payload = {"error": "internal", "message": type(error).__name__, "requestId": request_id}
            elapsed = int((time.monotonic() - started) * 1000)
            if not ops and operation != "unknown":
                at = now()
                service.record({"_at": at, "at": iso(at), "requestId": request_id, "method": method,
                                "path": url.path, "operation": operation, "status": status,
                                "outcome": outcome_of(status), "latencyMs": elapsed,
                                "idempotencyKey": key_used, "idempotentReplay": replay, "fault": fault_used or None})
            self.send(status, payload, headers)

    return Handler


def arguments(name: str, port: int, key_env: str, argv=None):
    parser = argparse.ArgumentParser(description=f"{name} mock service")
    parser.add_argument("--host", default=os.environ.get("MOCK_HOST", "127.0.0.1"),
                        help="address to listen on (default 127.0.0.1; see services/README.md for Capisco's policy)")
    parser.add_argument("--port", type=int, default=port)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--profile", default="quickstart")
    parser.add_argument("--latency-scale", type=float, default=1.0, help="multiplies every simulated latency")
    parser.add_argument("--error-rate", type=float, default=0.0, help="share of calls answered 503 at random")
    parser.add_argument("--rate-limit", type=float, default=25.0, help="requests per second per key")
    parser.add_argument("--burst", type=float, default=60.0)
    parser.add_argument("--fault", default="none", choices=FAULT_MODES, help="fault active from the start (1 h)")
    parser.add_argument("--fault-rate", type=float, default=1.0)
    parser.add_argument("--timeout-seconds", type=float, default=12.0, help="wait of a simulated timeout")
    parser.add_argument("--allow-without-key", action="store_true", help="tests only: no API key check")
    parser.add_argument("--verbose", action="store_true")
    options = parser.parse_args(argv)
    options.key_env = key_env
    return options
