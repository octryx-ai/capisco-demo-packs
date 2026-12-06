"""The seeded world: determinism, fictional names and numbers, consistent bookings, payments and incidents."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime

from bankworld import ibans, incidents, names, risk_rules
from bankworld import world as world_module


def fingerprint(world) -> str:
    rows = [world.customers, world.accounts, world.cards, world.beneficiaries, world.standing_orders,
            world.transactions, world.payments, world.card_events]
    return hashlib.sha256(json.dumps(rows, sort_keys=True, default=str).encode()).hexdigest()


def test_same_seed_same_world(world):
    assert fingerprint(world_module.build(42, "quickstart")) == fingerprint(world)
    assert fingerprint(world_module.build(7, 40)) != fingerprint(world_module.build(8, 40))


def test_quickstart_counts(world):
    assert (len(world.customers), len(world.accounts), len(world.cards), len(world.beneficiaries)) == (240, 376, 410,
                                                                                                       1195)
    assert (len(world.standing_orders), len(world.transactions), len(world.payments), len(world.card_events)) == \
        (151, 29364, 6732, 108)
    assert Counter(p["status"] for p in world.payments) == {"executed": 6673, "rejected": 52, "failed": 7}


def test_names_are_syllables(world):
    for customer in world.customers + world.staff:
        name = customer.get("display_name") or customer["name"]
        words = [w for w in name.split() if w not in names.TRADES and w not in names.FORMS]
        assert words and all(names.splits_into_syllables(w) for w in words), name


def test_account_numbers_are_fictional_and_valid(world):
    for iban in [a["iban"] for a in world.accounts] + [b["iban"] for b in world.beneficiaries]:
        assert iban.startswith("ZZ") and ibans.valid(iban)
    assert not ibans.valid("ZZ00DEMO040000007919")


def test_cards_only_masked(world):
    assert all(c["masked_number"].startswith("**** ") and len(c["masked_number"]) == 9 for c in world.cards)


def test_balances_follow_bookings_and_stay_covered(world):
    totals = Counter()
    for t in world.transactions:
        totals[t["account_id"]] += t["amount"]
    for account in world.accounts:
        assert round(account["opening_balance"] + totals[account["account_id"]], 2) == account["balance"]
        assert account["balance"] > -account["overdraft_limit"]


def test_reviewed_payments_need_an_approval(world):
    for p in world.payments:
        if p["review_required"] and p["status"] == "executed":
            assert p["review_decision"] == "approved" and p["reviewed_by"]
        if p["risk_band"]:
            assert risk_rules.needs_review(p["risk_band"], p["payee_match"]) == p["review_required"]
    booked = {t["payment_id"] for t in world.transactions if t["payment_id"]}
    assert all(p["payment_id"] in booked for p in world.payments if p["status"] == "executed")
    assert not any(p["payment_id"] in booked for p in world.payments if p["status"] != "executed")


def test_frozen_cards_have_a_freeze(world):
    frozen = {c["card_id"] for c in world.cards if c["status"] == "frozen"}
    last = {}
    for event in world.card_events:
        last[event["card_id"]] = event["event"]
    assert frozen == {card for card, event in last.items() if event == "freeze"}


def test_score_rules():
    assert risk_rules.score(120, "EUR", "match") == {"score": 0, "band": "low", "reasons": ["no risk factor"]}
    assert risk_rules.score(25000, "EUR", "unknown")["band"] == "high"
    assert risk_rules.score(900, "EUR", "no_match")["band"] == "medium"
    assert risk_rules.needs_review("medium", "no_match") and not risk_rules.needs_review("medium", "close_match")
    assert risk_rules.score(10, "EUR", "match", iban_ok=False)["score"] == 100
    assert risk_rules.name_match("Kalo Tenvosel", "kalo  tenvosel") == "match"
    assert risk_rules.name_match("Kalo Tenvosel", "K. Tenvosel") == "close_match"
    assert risk_rules.name_match("Dartis Bakery Ltd", "Dartis Bakry") == "close_match"
    assert risk_rules.name_match("Kalo Tenvosel", "Landlord") == "no_match"
    assert risk_rules.name_match(None, "Anyone") == "unknown"


def test_incidents_shape_the_call_log(world):
    calls = incidents.service_calls(world)
    assert len(calls) == 53597
    start, end = incidents.INCIDENTS["ledger_outage"]["window"]
    inside = [c for c in calls if c["service"] == "ledger-api" and start <= datetime.strptime(
        c["called_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=world_module.UTC) < end]
    assert sum(c["outcome"] == "server_error" for c in inside) / len(inside) > 0.3
    assert all(c["outcome"] == "ok" for c in calls if c["operation"] in ("freezeCard", "unfreezeCard"))
    failed = [p for p in world.payments if p["failure_reason"] == "Ledger API unavailable after 3 attempts"]
    assert failed and all(p["attempts"] == 3 for p in failed)
