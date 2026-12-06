"""The mock services: key check, rate limit, idempotent payments, cards, faults, journal and the risk score."""
from __future__ import annotations

import time

from http_client import call

LEDGER, RISK = "test-ledger-key", "test-risk-key"
PAYMENT = {"debtorAccountId": "A-200238", "creditorName": "Galqui Logistics Ltd",
           "creditorIban": "ZZ54VELN605622999615", "amount": "120.50", "currency": "EUR", "idempotencyKey": "test-key-01"}


def test_key_required(ledger):
    assert call(ledger.base, "GET", "/v1/customers", None)[0] == 401
    assert call(ledger.base, "GET", "/v1/customers", "wrong")[0] == 401
    status, body = call(ledger.base, "GET", "/v1/customers?limit=2", LEDGER)
    assert status == 200 and body["total"] == 240 and len(body["items"]) == 2
    status, spec = call(ledger.base, "GET", "/openapi.yaml", None)
    assert status == 200 and spec.startswith("openapi: 3")


def test_customer_views(ledger):
    status, customer = call(ledger.base, "GET", "/v1/customers/C-1152", LEDGER)
    assert status == 200 and customer["accountCount"] == 3 and customer["standingOrderCount"] == 2
    accounts = call(ledger.base, "GET", "/v1/customers/C-1152/accounts", LEDGER)[1]["items"]
    assert {a["accountId"] for a in accounts} == {"A-200238", "A-200239", "A-200240"}
    transactions = call(ledger.base, "GET", "/v1/accounts/A-200238/transactions?limit=5", LEDGER)[1]
    assert len(transactions["items"]) == 5 and transactions["items"][0]["bookedAt"] >= transactions["items"][1]["bookedAt"]
    assert call(ledger.base, "GET", "/v1/customers/C-9999", LEDGER)[0] == 404


def test_payment_is_idempotent(ledger):
    before = call(ledger.base, "GET", "/v1/accounts/A-200238/balance", LEDGER)[1]["bookedBalance"]
    status, first = call(ledger.base, "POST", "/v1/payments", LEDGER, PAYMENT)
    assert status == 201 and first["status"] == "executed" and first["idempotentReplay"] is False
    status, again = call(ledger.base, "POST", "/v1/payments", LEDGER, PAYMENT)
    assert status == 200 and again["idempotentReplay"] is True and again["paymentId"] == first["paymentId"]
    after = call(ledger.base, "GET", "/v1/accounts/A-200238/balance", LEDGER)[1]["bookedBalance"]
    assert round(before - after, 2) == 120.5
    status, conflict = call(ledger.base, "POST", "/v1/payments", LEDGER, dict(PAYMENT, amount="99"))
    assert status == 409 and conflict["error"] == "idempotency_conflict"
    header_only = {k: v for k, v in PAYMENT.items() if k != "idempotencyKey"}
    assert call(ledger.base, "POST", "/v1/payments", LEDGER, header_only, {"Idempotency-Key": "hdr-key-01"})[0] == 201
    assert call(ledger.base, "POST", "/v1/payments", LEDGER, header_only)[1]["error"] == "idempotency_key_missing"


def test_payment_rules(ledger):
    too_much = dict(PAYMENT, amount="999999", idempotencyKey="test-key-02")
    assert call(ledger.base, "POST", "/v1/payments", LEDGER, too_much)[1]["error"] == "insufficient_funds"
    bad_iban = dict(PAYMENT, creditorIban="ZZ00VELN605622999615", idempotencyKey="test-key-03")
    assert call(ledger.base, "POST", "/v1/payments", LEDGER, bad_iban)[1]["error"] == "invalid_iban"
    usd = dict(PAYMENT, currency="USD", idempotencyKey="test-key-04")
    assert call(ledger.base, "POST", "/v1/payments", LEDGER, usd)[1]["error"] == "currency_mismatch"


def test_card_freeze_and_unfreeze(ledger):
    status, frozen = call(ledger.base, "POST", "/v1/cards/K-500262/freeze", LEDGER, {"reason": "lost"})
    assert status == 200 and frozen["status"] == "frozen" and frozen["changed"] is True
    assert call(ledger.base, "POST", "/v1/cards/K-500262/freeze", LEDGER, {"reason": "lost"})[1]["changed"] is False
    assert call(ledger.base, "POST", "/v1/cards/K-500262/freeze", LEDGER, {"reason": "bored"})[0] == 400
    status, active = call(ledger.base, "POST", "/v1/cards/K-500262/unfreeze", LEDGER, {})
    assert status == 200 and active["status"] == "active"


def test_faults_journal_and_stats(ledger):
    fault = call(ledger.base, "POST", "/v1/ops/faults", LEDGER, {"mode": "errors", "rate": "1",
                                                                 "durationSeconds": "30"})[1]
    assert fault["mode"] == "errors" and fault["until"]
    assert call(ledger.base, "GET", "/v1/customers/C-1152", LEDGER)[0] == 503
    assert call(ledger.base, "GET", "/v1/ops/health", LEDGER)[1]["status"] == "down"
    call(ledger.base, "POST", "/v1/ops/faults", LEDGER, {"mode": "lost_response", "operation": "initiatePayment"})
    payment = dict(PAYMENT, idempotencyKey="test-key-lost")
    assert call(ledger.base, "POST", "/v1/payments", LEDGER, payment)[0] == 503  # booked, answer lost
    status, replay = call(ledger.base, "POST", "/v1/payments", LEDGER, payment)
    assert status == 200 and replay["idempotentReplay"] is True
    call(ledger.base, "POST", "/v1/ops/faults", LEDGER, {"mode": "none"})
    journal = call(ledger.base, "GET", "/v1/ops/requests?limit=3&operation=payment", LEDGER)[1]["items"]
    assert [j["status"] for j in journal[:2]] == [200, 503] and journal[1]["fault"] == "lost_response"
    stats = {s["operation"]: s for s in call(ledger.base, "GET", "/v1/ops/stats", LEDGER)[1]["items"]}
    assert stats["getCustomer"]["failed"] == 1 and stats["initiatePayment"]["calls"] == 2
    assert call(ledger.base, "POST", "/v1/ops/faults", LEDGER, {"mode": "melt"})[0] == 400


def test_slow_and_timeout_faults(ledger):
    call(ledger.base, "POST", "/v1/ops/faults", LEDGER, {"mode": "slow", "extraLatencyMs": "300"})
    started = time.monotonic()
    assert call(ledger.base, "GET", "/v1/fx-rates", LEDGER)[0] == 200
    assert time.monotonic() - started >= 0.3
    call(ledger.base, "POST", "/v1/ops/faults", LEDGER, {"mode": "timeouts"})
    assert call(ledger.base, "GET", "/v1/fx-rates", LEDGER)[0] == 504


def test_rate_limit(ledger):
    ledger.service.bucket.tokens = 0
    ledger.service.options.rate_limit = 0.001
    status, body = call(ledger.base, "GET", "/v1/fx-rates", LEDGER)
    assert status == 429 and body["error"] == "rate_limited"


def test_risk_assessment(risk):
    status, low = call(risk.base, "POST", "/v1/assessments", RISK, {
        "creditorIban": "ZZ54VELN605622999615", "creditorName": "Galqui Logistics Ltd", "amount": "120",
        "currency": "EUR"})
    assert status == 201 and (low["band"], low["payeeMatch"], low["recommendation"]) == ("low", "match", "release")
    high = call(risk.base, "POST", "/v1/assessments", RISK, {"creditorIban": "ZZ54VELN605622999614",
                                                             "creditorName": "Anyone", "amount": "25000",
                                                             "currency": "EUR"})[1]
    assert high["recommendation"] == "block"  # wrong check digits
    review = call(risk.base, "POST", "/v1/assessments", RISK, {"creditorIban": "ZZ54VELN605622999615",
                                                               "creditorName": "Galqui Holdings", "amount": "900",
                                                               "currency": "EUR"})[1]
    assert (review["payeeMatch"], review["recommendation"]) == ("no_match", "review")
    check = call(risk.base, "GET", "/v1/payee-check?iban=ZZ54VELN605622999615&name=Galqui%20Logistcs", RISK)[1]
    assert check["result"] == "close_match" and check["suggestedName"] == "Galqui Logistics Ltd"
    assert call(risk.base, "GET", "/v1/assessments?limit=10", RISK)[1]["total"] == 3
