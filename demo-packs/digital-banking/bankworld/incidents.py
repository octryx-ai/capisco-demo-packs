"""Service incidents of the history and the synthetic call log of the integration gateway.

Three declared incidents (all synthetic) shape the history; payments created during them fail or are retried in
the same way the call log shows, so the cockpit's payment and service-health figures tell one story:

| Incident | When (UTC, relative to the end of the history) | Effect |
|---|---|---|
| Ledger API outage | day -9, 13:40-15:10 | 55 % of Ledger calls answer 503; payments are retried up to 3 times |
| Risk check slowdown | day -3, 08:30-11:00 | Risk check latency x8, 15 % time out; those payments are not sent |
| Ledger rate limit | day -16, 10:30-11:30 | 35 % of Ledger reads answer 429 |

Outside them 0.2 % of calls fail at random.
"""
from __future__ import annotations

import math
import random
from datetime import datetime, timedelta

from .world import AS_OF, UTC, iso, pick, poisson

CALL_DAYS = 28
BACKGROUND_FAILURE = 0.002
TIMEOUT_MS = 10000


def _window(days_back: int, start: str, end: str):
    day = AS_OF.date() - timedelta(days=days_back)
    h1, m1 = map(int, start.split(":"))
    h2, m2 = map(int, end.split(":"))
    return (datetime(day.year, day.month, day.day, h1, m1, tzinfo=UTC),
            datetime(day.year, day.month, day.day, h2, m2, tzinfo=UTC))


INCIDENTS = {
    "ledger_outage": {"service": "ledger-api", "window": _window(9, "13:40", "15:10"), "failure": 0.55},
    "risk_slowdown": {"service": "risk-api", "window": _window(3, "08:30", "11:00"), "slow": 8, "timeout": 0.15},
    "ledger_rate_limit": {"service": "ledger-api", "window": _window(16, "10:30", "11:30"), "throttled": 0.35},
}


def _inside(name: str, moment: datetime) -> bool:
    start, end = INCIDENTS[name]["window"]
    return start <= moment < end


def ledger_failure_rate(moment: datetime) -> float:
    return INCIDENTS["ledger_outage"]["failure"] if _inside("ledger_outage", moment) else BACKGROUND_FAILURE


def risk_unavailable(moment: datetime, rng: random.Random) -> bool:
    if _inside("risk_slowdown", moment):
        return rng.random() < INCIDENTS["risk_slowdown"]["timeout"]
    return False


# operationId -> (service, method, median latency ms)
OPERATIONS = {
    "listCustomers": ("ledger-api", "GET", 60), "getCustomer": ("ledger-api", "GET", 35),
    "listCustomerAccounts": ("ledger-api", "GET", 45), "getAccountBalance": ("ledger-api", "GET", 30),
    "listAccountTransactions": ("ledger-api", "GET", 80), "listCards": ("ledger-api", "GET", 40),
    "listBeneficiaries": ("ledger-api", "GET", 40), "listStandingOrders": ("ledger-api", "GET", 45),
    "listPayments": ("ledger-api", "GET", 70), "initiatePayment": ("ledger-api", "POST", 140),
    "freezeCard": ("ledger-api", "POST", 70), "unfreezeCard": ("ledger-api", "POST", 70),
    "createAssessment": ("risk-api", "POST", 90), "checkPayee": ("risk-api", "GET", 50),
}
CALLERS = {"mobile": "mobile_app", "web": "web_banking", "branch": "branch_desk", "api": "partner_api",
           "bank_staff": "ops_workspace", "standing_order": "scheduler"}
READ_JOURNEYS = (
    (("getCustomer", "listCustomerAccounts", "listAccountTransactions"), 50),
    (("listCustomerAccounts", "getAccountBalance"), 25),
    (("listCards",), 10), (("listBeneficiaries", "listStandingOrders"), 10), (("listPayments",), 5),
)


def _latency(rng: random.Random, operation: str, moment: datetime) -> int:
    service, _, median = OPERATIONS[operation]
    value = rng.lognormvariate(math.log(median), 0.45)
    if service == "risk-api" and _inside("risk_slowdown", moment):
        value *= INCIDENTS["risk_slowdown"]["slow"]
    return int(min(value, TIMEOUT_MS - 1))


def _call(rng, calls, moment, operation, caller, payment_id=None, attempt=1, force=None):
    """Appends one call; `force` sets the outcome (ok, server_error, timeout, rate_limited, rejected)."""
    service, method, _ = OPERATIONS[operation]
    latency = _latency(rng, operation, moment)
    outcome = force
    if outcome is None:
        if service == "ledger-api" and method == "GET" and _inside("ledger_rate_limit", moment) \
                and rng.random() < INCIDENTS["ledger_rate_limit"]["throttled"]:
            outcome = "rate_limited"
        elif service == "ledger-api" and rng.random() < ledger_failure_rate(moment):
            outcome = "server_error"
        elif service == "risk-api" and rng.random() < BACKGROUND_FAILURE:
            outcome = "server_error"
        else:
            outcome = "ok"
    status = {"ok": 201 if method == "POST" else 200, "server_error": 503, "timeout": 504, "rate_limited": 429,
              "rejected": 422}[outcome]
    if outcome == "timeout":
        latency = TIMEOUT_MS
    elif outcome in ("server_error", "rate_limited"):
        latency = int(rng.uniform(5, 40))
    calls.append({"called_at": iso(moment), "service": service, "operation": operation, "method": method,
                  "http_status": status, "outcome": outcome, "latency_ms": latency, "caller": caller,
                  "attempt": attempt, "payment_id": payment_id, "source": "synthetic"})


def service_calls(world, seed: int | None = None) -> list:
    """The integration gateway's log of calls to the Ledger and Risk check APIs over the last CALL_DAYS days."""
    rng = random.Random(f"{world.seed if seed is None else seed}:calls")
    since = AS_OF - timedelta(days=CALL_DAYS)
    calls = []
    for p in world.payments:
        created = datetime.strptime(p["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        if created < since:
            continue
        caller = CALLERS[p["channel"]]
        if p["channel"] != "standing_order":
            if p["failure_reason"] == "risk check unavailable":
                _call(rng, calls, created, "createAssessment", caller, p["payment_id"], force="timeout")
                continue
            _call(rng, calls, created, "createAssessment", caller, p["payment_id"], force="ok")
        if p["status"] == "rejected" and p["failure_reason"] is None:
            continue  # stopped in review: never sent to the ledger
        sent_at = datetime.strptime(p["reviewed_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC) \
            if p["reviewed_at"] else created
        for attempt in range(1, p["attempts"] + 1):
            last = attempt == p["attempts"]
            if p["failure_reason"] == "account blocked":
                outcome = "rejected"
            else:
                outcome = "ok" if last and p["status"] == "executed" else "server_error"
            _call(rng, calls, sent_at + timedelta(seconds=2 * attempt), "initiatePayment", caller, p["payment_id"],
                  attempt, force=outcome)
    for event in world.card_events:
        moment = datetime.strptime(event["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        if moment >= since:
            _call(rng, calls, moment, "freezeCard" if event["event"] == "freeze" else "unfreezeCard",
                  CALLERS.get(event["channel"], "ops_workspace"), force="ok")
    sessions_per_day = len(world.customers) * 4
    for offset in range(CALL_DAYS):
        day = (since + timedelta(days=offset + 1)).date()
        for _ in range(poisson(rng, sessions_per_day)):
            hour = rng.randint(7, 22) if rng.random() < 0.9 else rng.randint(0, 23)
            moment = datetime(day.year, day.month, day.day, hour, rng.randint(0, 59), rng.randint(0, 59), tzinfo=UTC)
            caller = pick(rng, (("mobile_app", 62), ("web_banking", 28), ("ops_workspace", 7), ("partner_api", 3)))
            journey = pick(rng, READ_JOURNEYS)
            for step, operation in enumerate(journey):
                _call(rng, calls, moment + timedelta(seconds=step * rng.uniform(0.5, 6)), operation, caller)
    calls.sort(key=lambda c: (c["called_at"], c["service"], c["operation"]))
    for index, call in enumerate(calls):
        call["call_id"] = index + 1
    return calls
