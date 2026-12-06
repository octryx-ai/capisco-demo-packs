"""Synthetic returns and refund process: one refund request per cancellation invoice, reasons, decisions, staff.

Rule refund-per-cancellation/v1: every cancellation invoice (C...) with a customer and a positive amount becomes one
refund request at the cancellation's time. Reason, channel, the decision and who made it are seeded; amounts, times,
customers and lines come from the data.
"""
from __future__ import annotations

import random
from collections import defaultdict
from datetime import timedelta

from names import person_name, unique

REFUND_RULE = "refund-per-cancellation/v1"
STAFF_COLUMNS = ("person_id", "name", "role", "team", "is_fictional", "source")
REQUEST_COLUMNS = ("refund_id", "invoice_no", "customer_id", "country", "requested_at", "amount", "lines", "units",
                   "reason", "channel", "policy", "status", "approver", "refunded_at", "source")
DECISION_COLUMNS = ("refund_id", "decision", "decided_by", "decided_at", "lead_hours", "note", "source")
# Reason -> (share among goods returns, chance of approval).
REASONS = {"damaged in transit": (0.24, 0.93), "wrong item sent": (0.14, 0.9), "not as described": (0.12, 0.78),
           "arrived late": (0.10, 0.72), "no longer needed": (0.22, 0.58), "duplicate order": (0.08, 0.88),
           "quality issue": (0.10, 0.82)}
SERVICE_REASON = "price adjustment"
CHANNELS = (("web form", 0.55), ("email", 0.30), ("phone", 0.15))
AUTO_LIMIT = 25.0          # below this amount the refund policy approves at once
LIVE_DAYS = 10             # manual requests of the last days stay open for the live demo
AGING_SHARE = 0.06         # and a few of the following weeks, so the queue has aging requests
AGING_DAYS = 45
SOURCE = "synthetic"


def build_staff(rng: random.Random) -> list:
    taken: set = set()
    roles = ["team_lead"] * 2 + ["agent"] * 9
    return [(f"CC-{n:02d}", unique(person_name, rng, taken), role, "Customer care", "true", SOURCE)
            for n, role in enumerate(roles, start=1)]


def cancellation_invoices(lines) -> list:
    """(invoice, customer, country, time, amount, lines, units, goods?) per cancellation invoice with a customer."""
    grouped = defaultdict(list)
    for line in lines:
        if line.invoice_kind == "cancellation" and line.customer_id:
            grouped[line.invoice_no].append(line)
    invoices = []
    for invoice, items in grouped.items():
        amount = round(-sum(item.amount for item in items), 2)
        if amount <= 0:
            continue
        goods = [item for item in items if item.line_kind == "product"]
        invoices.append((invoice, items[0].customer_id, items[0].country, items[0].invoiced_at, amount, len(items),
                         -sum(item.quantity for item in goods), bool(goods)))
    return sorted(invoices, key=lambda item: (item[3], item[0]))


def pick(rng: random.Random, weighted) -> str:
    names, weights = zip(*weighted)
    return rng.choices(names, weights)[0]


def build_refunds(seed: int, lines: list, now) -> dict:
    """Tables staff, refund_requests and refund_decisions; each request draws from its own seeded stream."""
    staff = build_staff(random.Random(f"{seed}:staff"))
    agents = [person for person in staff if person[2] == "agent"]
    leads = [person for person in staff if person[2] == "team_lead"]
    requests, decisions = [], []
    for invoice, customer, country, at, amount, count, units, goods in cancellation_invoices(lines):
        rng = random.Random(f"{seed}:refund:{invoice}")
        reason = pick(rng, [(r, w) for r, (w, _) in REASONS.items()]) if goods else SERVICE_REASON
        channel = pick(rng, CHANNELS)
        refund_id = "RF-" + invoice[1:]
        policy = "auto" if amount < AUTO_LIMIT else "manual"
        status, approver, refunded = "requested", "", ""
        if policy == "auto":
            approver = "policy"
            paid = at + timedelta(hours=rng.randint(2, 30))
            status, refunded = ("refunded", paid) if paid <= now else ("approved", "")
        elif at <= now - timedelta(days=LIVE_DAYS) and (at <= now - timedelta(days=AGING_DAYS)
                                                       or rng.random() >= AGING_SHARE):
            chance = REASONS.get(reason, (0, 0.95))[1] * (0.85 if amount > 500 else 1.0)
            approved = rng.random() < chance
            person = rng.choice(leads if amount > 500 else agents)
            decided = at + timedelta(hours=rng.uniform(2, 72))
            note = (f"{reason}; {'refund agreed' if approved else 'declined'} by {person[2].replace('_', ' ')}")
            decisions.append((refund_id, "approved" if approved else "rejected", person[0], decided,
                              round((decided - at).total_seconds() / 3600, 1), note, SOURCE))
            status = "rejected"
            if approved:
                approver = person[0]
                paid = decided + timedelta(days=rng.randint(1, 5))
                status, refunded = ("refunded", paid) if paid <= now else ("approved", "")
        requests.append((refund_id, invoice, customer, country, at, f"{amount:.2f}", count, units, reason, channel,
                         policy, status, approver, refunded, SOURCE))
    return {"staff": (STAFF_COLUMNS, staff), "refund_requests": (REQUEST_COLUMNS, requests),
            "refund_decisions": (DECISION_COLUMNS, decisions)}
