"""Ledger API: a mock core-banking service for the digital-banking pack (standard library only).

Starts from the pack's seeded world (customers, accounts, cards, payees, standing orders and 91 days of bookings)
and keeps every change in memory: a restart returns to the seed. Contract: openapi/ledger-api.yaml.

    LEDGER_API_KEY=... python services/ledger_api.py --port 55441
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from bankworld import ibans, world as world_module  # noqa: E402
from bankworld.incidents import OPERATIONS  # noqa: E402
from mockkit import ApiError, Service, arguments, bad, iso, now, number_param, text_param  # noqa: E402

SPEC = HERE / "openapi" / "ledger-api.yaml"
VERSION = "1.0.0"
FREEZE_REASONS = ("customer_request", "lost", "suspected_fraud", "travel_lock", "bank_review")
UNFREEZE_REASONS = ("found", "resolved", "customer_request", "travel_over")
IDEMPOTENCY_HOURS = 24
MAX_AMOUNT = 1_000_000


class Ledger:
    """The bank's state in memory, built from the seeded world."""

    def __init__(self, seed: int, profile: str):
        built = world_module.build(seed, profile)
        self.world = built
        self.customers = {c["customer_id"]: c for c in built.customers}
        self.accounts = {a["account_id"]: dict(a) for a in built.accounts}
        self.cards = {c["card_id"]: dict(c, status_changed_at=None) for c in built.cards}
        for event in built.card_events:
            self.cards[event["card_id"]]["status_changed_at"] = event["at"]
        self.beneficiaries = built.beneficiaries
        self.standing_orders = built.standing_orders
        self.transactions = {}
        for t in built.transactions:
            self.transactions.setdefault(t["account_id"], []).append(t)
        self.payments = list(built.payments)
        self.idempotency = {}
        self.sequence = {"payment": 20000001, "transaction": 900000001}
        self.last_paid = {}
        for p in built.payments:
            if p["beneficiary_id"] and p["status"] == "executed":
                self.last_paid[p["beneficiary_id"]] = p["executed_at"]


def eur(amount: float, currency: str) -> float:
    return round(amount / world_module.FX_RATES[currency], 2)


def customer_view(ledger: Ledger, c: dict) -> dict:
    accounts = [a for a in ledger.accounts.values() if a["customer_id"] == c["customer_id"]]
    cards = [k for k in ledger.cards.values() if k["customer_id"] == c["customer_id"]]
    return {"customerId": c["customer_id"], "displayName": c["display_name"], "segment": c["segment"],
            "kycStatus": c["kyc_status"], "riskRating": c["risk_rating"], "customerSince": c["customer_since"],
            "preferredChannel": c["preferred_channel"], "accountCount": len(accounts), "cardCount": len(cards),
            "frozenCards": sum(1 for k in cards if k["status"] == "frozen"),
            "totalBalanceEur": round(sum(eur(a["balance"], a["currency"]) for a in accounts), 2)}


def account_view(a: dict) -> dict:
    return {"accountId": a["account_id"], "iban": a["iban"], "product": a["product"], "currency": a["currency"],
            "status": a["status"], "bookedBalance": a["balance"],
            "availableBalance": round(a["balance"] + a["overdraft_limit"], 2) if a["status"] == "open" else 0.0,
            "overdraftLimit": a["overdraft_limit"], "balanceEur": eur(a["balance"], a["currency"]),
            "openedOn": a["opened_on"]}


def card_view(k: dict) -> dict:
    return {"cardId": k["card_id"], "accountId": k["account_id"], "cardType": k["card_type"],
            "maskedNumber": k["masked_number"], "expires": k["expires"], "dailyLimit": k["daily_limit"],
            "status": k["status"], "frozenReason": k["frozen_reason"], "statusChangedAt": k["status_changed_at"]}


def payment_view(p: dict) -> dict:
    return {"paymentId": p["payment_id"], "status": p["status"], "createdAt": p["created_at"],
            "executedAt": p["executed_at"], "debtorAccountId": p["account_id"], "customerId": p["customer_id"],
            "creditorName": p["creditor_name"], "creditorIban": p["creditor_iban"], "amount": p["amount"],
            "currency": p["currency"], "remittanceInformation": p["remittance"], "channel": p["channel"],
            "riskBand": p.get("risk_band"), "reviewDecision": p.get("review_decision"),
            "reviewedBy": p.get("reviewed_by"), "failureReason": p.get("failure_reason")}


def limit_of(request, default=50, maximum=500) -> int:
    return int(number_param(request.query, "limit", False, 1, maximum) or default)


def build_service(options) -> Service:
    ledger = Ledger(options.seed, options.profile)
    service = Service("ledger-api", VERSION, SPEC, options)
    median = {name: spec[2] for name, spec in OPERATIONS.items()}

    def customer_of(request) -> dict:
        found = ledger.customers.get(request.params["customerId"])
        if not found:
            raise ApiError(404, "not_found", "Unknown customer")
        return found

    def account_of(account_id: str) -> dict:
        found = ledger.accounts.get(account_id)
        if not found:
            raise ApiError(404, "not_found", "Unknown account")
        return found

    def list_customers(request):
        segment = text_param(request.query, "segment", False, 20)
        search = (text_param(request.query, "q", False, 80) or "").lower()
        rows = [c for c in ledger.customers.values()
                if (not segment or c["segment"] == segment)
                and (not search or search in c["display_name"].lower() or search in c["customer_id"].lower())]
        offset = int(number_param(request.query, "offset", False, 0, 100000) or 0)
        limit = limit_of(request)
        with service.lock:
            items = [customer_view(ledger, c) for c in rows[offset:offset + limit]]
        return {"items": items, "total": len(rows), "limit": limit, "offset": offset}

    def get_customer(request):
        customer = customer_of(request)
        with service.lock:
            view = customer_view(ledger, customer)
            view["beneficiaryCount"] = sum(1 for b in ledger.beneficiaries if b["customer_id"] == customer["customer_id"])
            view["standingOrderCount"] = sum(
                1 for o in ledger.standing_orders if ledger.accounts[o["account_id"]]["customer_id"] == customer["customer_id"])
        return view

    def list_accounts(request):
        customer = customer_of(request)
        with service.lock:
            items = [account_view(a) for a in ledger.accounts.values() if a["customer_id"] == customer["customer_id"]]
        return {"items": items, "total": len(items)}

    def get_balance(request):
        account = account_of(request.params["accountId"])
        with service.lock:
            view = account_view(account)
        return {"accountId": view["accountId"], "currency": view["currency"], "bookedBalance": view["bookedBalance"],
                "availableBalance": view["availableBalance"], "asOf": iso(now())}

    def list_transactions(request):
        account = account_of(request.params["accountId"])
        kind = text_param(request.query, "kind", False, 30)
        with service.lock:
            rows = [t for t in ledger.transactions.get(account["account_id"], []) if not kind or t["kind"] == kind]
            rows = list(reversed(rows))
        items = [{"transactionId": t["transaction_id"], "bookedAt": t["booked_at"], "amount": t["amount"],
                  "currency": t["currency"], "kind": t["kind"], "counterpartyName": t["counterparty_name"],
                  "counterpartyIban": t["counterparty_iban"], "description": t["description"],
                  "paymentId": t["payment_id"]} for t in rows[:limit_of(request, 100, 1000)]]
        return {"items": items, "total": len(rows)}

    def list_cards(request):
        customer = customer_of(request)
        with service.lock:
            items = [card_view(k) for k in ledger.cards.values() if k["customer_id"] == customer["customer_id"]]
        return {"items": items, "total": len(items)}

    def change_card(request, freeze: bool):
        reason = text_param(request.body, "reason", freeze, 40)
        allowed = FREEZE_REASONS if freeze else UNFREEZE_REASONS
        if reason and reason not in allowed:
            raise bad("reason must be one of " + ", ".join(allowed))
        with service.lock:
            card = ledger.cards.get(request.params["cardId"])
            if not card:
                raise ApiError(404, "not_found", "Unknown card")
            if card["status"] == "expired":
                raise ApiError(409, "card_expired", "An expired card cannot change")
            previous = card["status"]
            target = "frozen" if freeze else "active"
            changed = previous != target
            if changed:
                card.update(status=target, frozen_reason=reason if freeze else None, status_changed_at=iso(now()))
            return {"cardId": card["card_id"], "status": card["status"], "previousStatus": previous,
                    "changed": changed, "changedAt": card["status_changed_at"], "reason": reason}

    def list_beneficiaries(request):
        customer = customer_of(request)
        with service.lock:
            items = [{"beneficiaryId": b["beneficiary_id"], "name": b["name"], "iban": b["iban"],
                      "createdOn": b["created_on"], "lastPaidAt": ledger.last_paid.get(b["beneficiary_id"])}
                     for b in ledger.beneficiaries if b["customer_id"] == customer["customer_id"]]
        return {"items": items, "total": len(items)}

    def list_standing_orders(request):
        customer = customer_of(request)
        today = now().date()
        items = []
        for o in ledger.standing_orders:
            if ledger.accounts[o["account_id"]]["customer_id"] != customer["customer_id"]:
                continue
            next_day = today.replace(day=min(o["day_of_month"], 28))
            if next_day <= today:
                next_day = (next_day.replace(day=1) + timedelta(days=32)).replace(day=min(o["day_of_month"], 28))
            items.append({"standingOrderId": o["standing_order_id"], "accountId": o["account_id"],
                          "creditorName": o["creditor_name"], "creditorIban": o["creditor_iban"],
                          "amount": o["amount"], "currency": o["currency"], "frequency": o["frequency"],
                          "dayOfMonth": o["day_of_month"], "nextExecution": next_day.isoformat() if
                          o["status"] == "active" else None, "status": o["status"]})
        return {"items": items, "total": len(items)}

    def initiate_payment(request):
        body = request.body
        key = text_param({"k": request.headers.get("Idempotency-Key") or body.get("idempotencyKey")}, "k", False, 80)
        if not key:
            raise bad("idempotencyKey (body) or the Idempotency-Key header is required", "idempotency_key_missing")
        debtor = text_param(body, "debtorAccountId", True, 20)
        creditor_name = text_param(body, "creditorName", True, 70)
        creditor_iban = text_param(body, "creditorIban", True, 34).replace(" ", "").upper()
        amount = number_param(body, "amount", True, 0.01, MAX_AMOUNT)
        if round(amount, 2) != amount:
            raise bad("amount has more than two decimals")
        currency = text_param(body, "currency", True, 3).upper()
        remittance = text_param(body, "remittanceInformation", False, 140) or ""
        channel = text_param(body, "channel", False, 20) or "api"
        fingerprint = hashlib.sha256(json.dumps([debtor, creditor_name, creditor_iban, amount, currency, remittance],
                                                sort_keys=True).encode()).hexdigest()
        with service.lock:
            known = ledger.idempotency.get(key)
            if known and known["at"] > now() - timedelta(hours=IDEMPOTENCY_HOURS):
                if known["fingerprint"] != fingerprint:
                    raise ApiError(409, "idempotency_conflict", "This idempotency key was used for another payment")
                return 200, dict(known["answer"], idempotentReplay=True)
            if not ibans.valid(creditor_iban):
                raise ApiError(422, "invalid_iban", "The creditor IBAN check digits are wrong")
            account = account_of(debtor)
            if account["status"] != "open":
                raise ApiError(422, "account_blocked", "The debtor account is blocked")
            if currency != account["currency"]:
                raise ApiError(422, "currency_mismatch", f"The account is held in {account['currency']}")
            if amount > account["balance"] + account["overdraft_limit"]:
                raise ApiError(422, "insufficient_funds", "The available balance does not cover the amount")
            moment = iso(now())
            payment_id = f"P-{ledger.sequence['payment']}"
            ledger.sequence["payment"] += 1
            account["balance"] = round(account["balance"] - amount, 2)
            transaction = {"transaction_id": f"T-{ledger.sequence['transaction']}", "account_id": debtor,
                           "booked_at": moment, "amount": -amount, "currency": currency, "kind": "transfer_out",
                           "counterparty_name": creditor_name, "counterparty_iban": creditor_iban,
                           "description": remittance or "Payment", "payment_id": payment_id}
            ledger.sequence["transaction"] += 1
            ledger.transactions.setdefault(debtor, []).append(transaction)
            target = next((a for a in ledger.accounts.values() if a["iban"] == creditor_iban), None)
            if target and target["currency"] == currency and target["status"] == "open":
                target["balance"] = round(target["balance"] + amount, 2)
                ledger.transactions.setdefault(target["account_id"], []).append(dict(
                    transaction, transaction_id=f"T-{ledger.sequence['transaction']}", account_id=target["account_id"],
                    amount=amount, kind="transfer_in", counterparty_name=ledger.customers[account["customer_id"]]
                    ["display_name"], counterparty_iban=account["iban"]))
                ledger.sequence["transaction"] += 1
            payment = {"payment_id": payment_id, "account_id": debtor, "customer_id": account["customer_id"],
                       "creditor_name": creditor_name, "creditor_iban": creditor_iban, "amount": amount,
                       "currency": currency, "remittance": remittance, "channel": channel, "created_at": moment,
                       "executed_at": moment, "status": "executed", "risk_band": text_param(body, "riskBand", False, 10),
                       "review_decision": None, "reviewed_by": text_param(body, "approvedBy", False, 80),
                       "failure_reason": None}
            ledger.payments.append(payment)
            answer = {"paymentId": payment_id, "status": "executed", "idempotentReplay": False,
                      "executedAt": moment, "bookedBalance": account["balance"], "amount": amount,
                      "currency": currency, "debtorAccountId": debtor, "creditorName": creditor_name}
            ledger.idempotency[key] = {"fingerprint": fingerprint, "answer": answer, "at": now()}
        return 201, answer

    def list_payments(request):
        customer = text_param(request.query, "customerId", False, 20)
        status = text_param(request.query, "status", False, 20)
        account = text_param(request.query, "accountId", False, 20)
        with service.lock:
            rows = [p for p in reversed(ledger.payments)
                    if (not customer or p["customer_id"] == customer) and (not status or p["status"] == status)
                    and (not account or p["account_id"] == account)]
        return {"items": [payment_view(p) for p in rows[:limit_of(request)]], "total": len(rows)}

    def get_payment(request):
        with service.lock:
            found = next((p for p in ledger.payments if p["payment_id"] == request.params["paymentId"]), None)
        if not found:
            raise ApiError(404, "not_found", "Unknown payment")
        return payment_view(found)

    def fx_rates(request):
        return {"items": [{"currency": c, "ratePerEur": r, "source": "synthetic demo rate", "asOf": "2026-11-30"}
                          for c, r in world_module.FX_RATES.items() if c != "EUR"]}

    routes = [
        ("GET", "/v1/customers", "listCustomers", list_customers),
        ("GET", "/v1/customers/{customerId}", "getCustomer", get_customer),
        ("GET", "/v1/customers/{customerId}/accounts", "listCustomerAccounts", list_accounts),
        ("GET", "/v1/customers/{customerId}/cards", "listCards", list_cards),
        ("GET", "/v1/customers/{customerId}/beneficiaries", "listBeneficiaries", list_beneficiaries),
        ("GET", "/v1/customers/{customerId}/standing-orders", "listStandingOrders", list_standing_orders),
        ("GET", "/v1/accounts/{accountId}/balance", "getAccountBalance", get_balance),
        ("GET", "/v1/accounts/{accountId}/transactions", "listAccountTransactions", list_transactions),
        ("POST", "/v1/cards/{cardId}/freeze", "freezeCard", lambda r: change_card(r, True)),
        ("POST", "/v1/cards/{cardId}/unfreeze", "unfreezeCard", lambda r: change_card(r, False)),
        ("GET", "/v1/payments", "listPayments", list_payments),
        ("POST", "/v1/payments", "initiatePayment", initiate_payment),
        ("GET", "/v1/payments/{paymentId}", "getPayment", get_payment),
        ("GET", "/v1/fx-rates", "listFxRates", fx_rates),
    ]
    for method, path, operation, handler in routes:
        service.add(method, path, operation, handler, median.get(operation, 40))
    service.ledger = ledger
    return service


def main(argv=None) -> None:
    build_service(arguments("Ledger API", 55441, "LEDGER_API_KEY", argv)).serve()


if __name__ == "__main__":
    main()
