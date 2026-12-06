"""The fictional bank's world: customers, accounts, cards, payees, standing orders and 91 days of bookings.

One generator serves both sides of the demo: the Ledger API and the Risk check API load it into memory when
they start, and the pipelines write the same rows into PostgreSQL as the analytics history. So a balance
shown live on Customer 360 and the cockpit's history agree.

Everything is synthetic and seeded (standard library only). Names come from syllables (names.py), account
numbers use the unused country code ZZ (ibans.py), card numbers are only ever stored masked.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from . import ibans, names, risk_rules

UTC = timezone.utc
# The history ends here; live calls to the mock services add to it with the real clock.
AS_OF = datetime(2026, 11, 30, 23, 59, 59, tzinfo=UTC)
HISTORY_DAYS = 91
START = datetime.combine(AS_OF.date() - timedelta(days=HISTORY_DAYS - 1), datetime.min.time(), tzinfo=UTC)
PROFILES = {"quickstart": 240, "standard": 2400}
# Synthetic reference rates (EUR base) for the demo; they are not published rates of any institution.
FX_RATES = {"EUR": 1.0, "CHF": 0.9412, "USD": 1.0815, "GBP": 0.8573}
CHANNELS = (("mobile", 55), ("web", 30), ("branch", 5), ("api", 10))
FREEZE_REASONS = (("customer_request", 35), ("lost", 30), ("suspected_fraud", 20), ("travel_lock", 15))
STAFF_COUNT = 8


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def pick(rng: random.Random, weighted) -> str:
    total = sum(w for _, w in weighted)
    x = rng.uniform(0, total)
    for value, weight in weighted:
        x -= weight
        if x <= 0:
            return value
    return weighted[-1][0]


def poisson(rng: random.Random, mean: float) -> int:
    limit, k, p = math.exp(-mean), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def moment_on(rng: random.Random, day: date, busy=(8, 21)) -> datetime:
    """A time on `day`, mostly within business hours (UTC)."""
    hour = rng.randint(*busy) if rng.random() < 0.85 else rng.randint(0, 23)
    return datetime(day.year, day.month, day.day, hour, rng.randint(0, 59), rng.randint(0, 59), tzinfo=UTC)


def money(value: float) -> float:
    return round(value + 1e-9, 2)


@dataclass
class World:
    seed: int
    customers: list = field(default_factory=list)
    accounts: list = field(default_factory=list)
    cards: list = field(default_factory=list)
    beneficiaries: list = field(default_factory=list)
    standing_orders: list = field(default_factory=list)
    transactions: list = field(default_factory=list)
    payments: list = field(default_factory=list)
    card_events: list = field(default_factory=list)
    staff: list = field(default_factory=list)
    # IBAN -> registered holder name, as the Risk check API's payee directory knows it.
    directory: dict = field(default_factory=dict)

    def account(self, account_id: str) -> dict | None:
        return self._index("accounts", "account_id").get(account_id)

    def _index(self, attribute: str, key: str) -> dict:
        cache = self.__dict__.setdefault("_indexes", {})
        if attribute not in cache:
            cache[attribute] = {row[key]: row for row in getattr(self, attribute)}
        return cache[attribute]


def build(seed: int = 42, profile: str | int = "quickstart") -> World:
    count = PROFILES[profile] if isinstance(profile, str) else int(profile)
    world = World(seed=seed)
    rng = random.Random(seed)
    used = set()

    def unique(make):
        value = make()
        while value in used:
            value = make()
        used.add(value)
        return value

    world.staff = [{"staff_id": f"S-{i + 1:02d}", "name": unique(lambda: names.person(rng)),
                    "team": "Payments operations"} for i in range(STAFF_COUNT)]
    for index in range(count):
        _customer(world, rng, index, unique)
    for customer in world.customers:
        _beneficiaries(world, random.Random(f"{seed}:payees:{customer['customer_id']}"), customer, unique)
    _standing_orders(world, random.Random(f"{seed}:orders"))
    _bookings(world, random.Random(f"{seed}:bookings"))
    _card_events(world, random.Random(f"{seed}:cards"))
    _finish(world)
    return world


def _customer(world: World, rng: random.Random, index: int, unique) -> None:
    business = rng.random() < 0.2
    customer_id = f"C-{1001 + index}"
    since = date(2009, 1, 1) + timedelta(days=rng.randrange(0, (date(2026, 6, 30) - date(2009, 1, 1)).days))
    customer = {"customer_id": customer_id,
                "display_name": unique(lambda: names.business(rng) if business else names.person(rng)),
                "segment": "business" if business else "retail",
                "kyc_status": "review_due" if rng.random() < 0.08 else "verified",
                "risk_rating": pick(rng, (("low", 75), ("medium", 20), ("high", 5))),
                "customer_since": since.isoformat(),
                "preferred_channel": pick(rng, (("mobile", 60), ("web", 30), ("branch", 10)))}
    world.customers.append(customer)
    products = [("business_current" if business else "current", "EUR")]
    if business and rng.random() < 0.3:
        products.append(("business_current", "USD"))
    if not business and rng.random() < 0.08:
        products.append(("current", rng.choice(("CHF", "USD", "GBP"))))
    if rng.random() < (0.4 if business else 0.5):
        products.append(("savings", "EUR"))
    for product, currency in products:
        number = len(world.accounts) + 1
        opened = since + timedelta(days=rng.randrange(0, 200))
        overdraft = {"current": rng.choice((0, 500, 1000, 2000)), "business_current": rng.choice((5000, 20000, 50000)),
                     "savings": 0}[product] if currency == "EUR" else 0
        account = {"account_id": f"A-{200000 + number}", "customer_id": customer_id,
                   "iban": ibans.make(ibans.OWN_BANK, f"{40000000000 + number * 7919:012d}"),
                   "product": product, "currency": currency, "status": "blocked" if rng.random() < 0.02 else "open",
                   "opened_on": min(opened, START.date()).isoformat(), "overdraft_limit": overdraft}
        world.accounts.append(account)
        world.directory[account["iban"]] = customer["display_name"]
    for account in [a for a in world.accounts if a["customer_id"] == customer_id and a["product"] != "savings"]:
        kinds = ["debit"] * (rng.randint(1, 3) if business else 1)
        if not business and account["currency"] == "EUR" and rng.random() < 0.3:
            kinds.append("credit")
        for kind in kinds:
            number = len(world.cards) + 1
            world.cards.append({"card_id": f"K-{500000 + number}", "account_id": account["account_id"],
                                "customer_id": customer_id, "card_type": kind,
                                "masked_number": f"**** {rng.randint(0, 9999):04d}",
                                "expires": f"{rng.randint(2027, 2030)}-{rng.randint(1, 12):02d}",
                                "daily_limit": rng.choice((1000, 2500, 5000)) if kind == "debit" else 3000,
                                "status": "expired" if rng.random() < 0.03 else "active", "frozen_reason": None})


def _beneficiaries(world: World, rng: random.Random, customer: dict, unique) -> None:
    business = customer["segment"] == "business"
    own = [a for a in world.accounts if a["customer_id"] != customer["customer_id"] and a["product"] != "savings"]
    for _ in range(rng.randint(4, 12) if business else rng.randint(2, 6)):
        if rng.random() < 0.15:
            target = rng.choice(own)
            iban, holder = target["iban"], world.directory[target["iban"]]
        else:
            holder = names.business(rng) if rng.random() < 0.5 else names.person(rng)
            iban = unique(lambda: ibans.random_iban(rng))
            world.directory[iban] = holder
        roll = rng.random()
        saved = holder
        if roll < 0.12:  # saved with an initial or a typo: the payee check answers "close match"
            parts = holder.split()
            if parts[-1] in names.FORMS:
                word = parts[0]
                cut = rng.randrange(1, len(word) - 1)
                saved = " ".join([word[:cut] + word[cut + 1:]] + parts[1:])
            else:
                saved = f"{parts[0][0]}. {parts[-1]}"
        elif roll < 0.135:  # a nickname instead of the holder: "no match"
            saved = rng.choice(("Rent", "Landlord", "Club fees", "Savings pot"))
        world.beneficiaries.append({
            "beneficiary_id": f"B-{300000 + len(world.beneficiaries) + 1}", "customer_id": customer["customer_id"],
            "name": saved, "iban": iban, "created_on": (START - timedelta(days=rng.randrange(1, 900))).date().isoformat(),
            "holder_name": holder})


def _standing_orders(world: World, rng: random.Random) -> None:
    by_customer = {}
    for b in world.beneficiaries:
        by_customer.setdefault(b["customer_id"], []).append(b)
    for account in world.accounts:
        if account["product"] == "savings" or account["currency"] != "EUR" or account["status"] != "open":
            continue
        if rng.random() > 0.45:
            continue
        payees = by_customer.get(account["customer_id"], [])
        for payee in rng.sample(payees, k=min(len(payees), rng.randint(1, 2))):
            day = rng.choice((1, 1, 1, 5, 15, 28))
            world.standing_orders.append({
                "standing_order_id": f"SO-{700000 + len(world.standing_orders) + 1}",
                "account_id": account["account_id"], "beneficiary_id": payee["beneficiary_id"],
                "creditor_name": payee["name"], "creditor_iban": payee["iban"],
                "amount": money(rng.choice((25, 49.9, 120, 350, 650, 900, 1250, 1600)) *
                                (3 if account["product"] == "business_current" else 1)),
                "currency": "EUR", "frequency": "monthly", "day_of_month": day,
                "status": "paused" if rng.random() < 0.08 else "active"})


def _days():
    return [START.date() + timedelta(days=i) for i in range(HISTORY_DAYS)]


def _bookings(world: World, rng: random.Random) -> None:
    """Card purchases, salaries, invoices, fees and outgoing payments for every account and day."""
    payees = {}
    for b in world.beneficiaries:
        payees.setdefault(b["customer_id"], []).append(b)
    savings = {a["customer_id"]: a for a in world.accounts if a["product"] == "savings"}
    customers = {c["customer_id"]: c for c in world.customers}
    raw = []  # (moment, account_id, amount, kind, counterparty, iban, text, payment or None)
    payments = []

    def pay(account, moment, amount, creditor_name, creditor_iban, channel, beneficiary=None, holder=None,
            standing_order=None):
        if account["status"] != "open" and rng.random() < 0.9:
            return  # a blocked account rarely tries to pay; when it does, the ledger rejects it
        payments.append({"account": account, "moment": moment, "amount": money(amount), "creditor_name": creditor_name,
                         "creditor_iban": creditor_iban, "channel": channel, "beneficiary_id": beneficiary,
                         "holder": holder, "standing_order_id": standing_order})

    for account in world.accounts:
        a_rng = random.Random(f"{world.seed}:acct:{account['account_id']}")
        customer = customers[account["customer_id"]]
        business = account["product"] == "business_current"
        salary = a_rng.uniform(2200, 6500)
        own_payees = payees.get(account["customer_id"], [])
        for day in _days():
            if account["product"] == "savings":
                if day.day == 30 and day.month == 9:
                    raw.append((moment_on(a_rng, day, (2, 3)), account["account_id"], None, "interest",
                                "Demo bank", None, "Quarterly interest", None))
                continue
            if account["currency"] != "EUR":
                for _ in range(poisson(a_rng, 0.05)):
                    raw.append((moment_on(a_rng, day), account["account_id"], money(a_rng.uniform(200, 4000)),
                                "transfer_in", names.person(a_rng), ibans.random_iban(a_rng), "Incoming transfer", None))
                for _ in range(poisson(a_rng, 0.04)):
                    if own_payees:
                        b = a_rng.choice(own_payees)
                        pay(account, moment_on(a_rng, day), a_rng.uniform(100, 2500), b["name"], b["iban"],
                            pick(a_rng, CHANNELS), b["beneficiary_id"], b["holder_name"])
                continue
            if business:
                for _ in range(poisson(a_rng, 1.0)):
                    raw.append((moment_on(a_rng, day), account["account_id"],
                                money(min(60000, a_rng.lognormvariate(math.log(1800), 0.8))), "transfer_in",
                                names.business(a_rng), ibans.random_iban(a_rng), "Invoice payment", None))
                for _ in range(poisson(a_rng, 0.7)):
                    if own_payees:
                        b = a_rng.choice(own_payees)
                        pay(account, moment_on(a_rng, day),
                            min(40000, a_rng.lognormvariate(math.log(1200), 0.9)), b["name"], b["iban"],
                            pick(a_rng, CHANNELS), b["beneficiary_id"], b["holder_name"])
                if a_rng.random() < 0.03:  # a large round payment, now and then to a payee not saved before
                    amount = float(a_rng.randrange(5, 60) * 1000)
                    if a_rng.random() < 0.4:
                        holder = names.business(a_rng)
                        iban = ibans.random_iban(a_rng)
                        pay(account, moment_on(a_rng, day), amount, holder, iban, "web", None, None)
                    elif own_payees:
                        b = a_rng.choice(own_payees)
                        pay(account, moment_on(a_rng, day), amount, b["name"], b["iban"], "web", b["beneficiary_id"],
                            b["holder_name"])
                cards_per_day = 0.4
                if day.day == 1:
                    raw.append((moment_on(a_rng, day, (3, 4)), account["account_id"], -19.0, "fee", "Demo bank",
                                None, "Account fee", None))
            else:
                if day.day == 25:
                    raw.append((moment_on(a_rng, day, (6, 9)), account["account_id"], money(salary), "salary",
                                names.business(random.Random(f"{world.seed}:employer:{customer['customer_id']}")),
                                ibans.random_iban(random.Random(f"{world.seed}:empiban:{customer['customer_id']}")),
                                "Salary", None))
                for _ in range(poisson(a_rng, 0.12)):
                    if own_payees:
                        b = a_rng.choice(own_payees)
                        big = a_rng.random() < 0.02
                        amount = a_rng.uniform(2000, 30000) if big else min(5000, a_rng.lognormvariate(math.log(180), 0.9))
                        pay(account, moment_on(a_rng, day), amount, b["name"], b["iban"], pick(a_rng, CHANNELS[:3]),
                            b["beneficiary_id"], b["holder_name"])
                if a_rng.random() < 0.012:  # a one-off payment to someone not saved as payee
                    holder = names.person(a_rng)
                    iban = ibans.random_iban(a_rng)
                    typed = holder if a_rng.random() < 0.7 else names.person(a_rng)
                    pay(account, moment_on(a_rng, day), a_rng.uniform(80, 12000), typed, iban,
                        pick(a_rng, CHANNELS[:2]), None, None)
                for _ in range(poisson(a_rng, 0.08)):
                    raw.append((moment_on(a_rng, day), account["account_id"], -float(a_rng.choice((20, 50, 100, 200, 400))),
                                "cash_withdrawal", "ATM", None, "Cash withdrawal", None))
                if day.day == 1:
                    raw.append((moment_on(a_rng, day, (3, 4)), account["account_id"], -4.9, "fee", "Demo bank", None,
                                "Account fee", None))
                if day.day == 26 and customer["customer_id"] in savings:
                    target = savings[customer["customer_id"]]
                    pay(account, moment_on(a_rng, day, (6, 7)), a_rng.choice((100, 200, 300, 500)),
                        customer["display_name"], target["iban"], "standing_order", None, customer["display_name"])
                cards_per_day = 0.7
            for _ in range(poisson(a_rng, cards_per_day)):
                raw.append((moment_on(a_rng, day), account["account_id"],
                            -money(min(900, a_rng.lognormvariate(math.log(28), 0.9))), "card_purchase",
                            f"{names.word(a_rng, 2, 2)} {a_rng.choice(names.TRADES)}", None, "Card purchase", None))
        for order in [o for o in world.standing_orders if o["account_id"] == account["account_id"]]:
            if order["status"] != "active":
                continue
            for day in _days():
                if day.day == order["day_of_month"]:
                    holder = world.directory.get(order["creditor_iban"])
                    pay(account, moment_on(a_rng, day, (5, 6)), order["amount"], order["creditor_name"],
                        order["creditor_iban"], "standing_order", order["beneficiary_id"], holder,
                        order["standing_order_id"])

    _settle_payments(world, payments, raw, random.Random(f"{world.seed}:review"))
    _number(world, raw)


def _settle_payments(world: World, payments: list, raw: list, rng: random.Random) -> None:
    """Risk check, review, incidents and booking of every outgoing payment of the history."""
    from .incidents import ledger_failure_rate, risk_unavailable

    own_accounts = {a["iban"]: a for a in world.accounts}
    payments.sort(key=lambda p: (p["moment"], p["account"]["account_id"]))
    for index, p in enumerate(payments):
        account, moment = p["account"], p["moment"]
        row = {"payment_id": f"P-{10000001 + index}", "account_id": account["account_id"],
               "customer_id": account["customer_id"], "creditor_name": p["creditor_name"],
               "creditor_iban": p["creditor_iban"], "amount": p["amount"], "currency": account["currency"],
               "remittance": "Standing order" if p["channel"] == "standing_order" else rng.choice(
                   ("Invoice", "Thanks", "Rent", "Order", "Contribution", "Repayment", "Gift", "Services")),
               "channel": p["channel"], "beneficiary_id": p["beneficiary_id"],
               "standing_order_id": p["standing_order_id"], "created_at": iso(moment), "executed_at": None,
               "status": "executed", "failure_reason": None, "risk_score": None, "risk_band": None,
               "payee_match": None, "review_required": False, "review_decision": None, "reviewed_by": None,
               "reviewed_at": None, "attempts": 1, "idempotency_key": f"hist-{10000001 + index}",
               "source": "synthetic"}
        decided = moment
        if p["channel"] != "standing_order":
            if risk_unavailable(moment, rng):
                row.update(status="failed", failure_reason="risk check unavailable", attempts=0)
                world.payments.append(row)
                continue
            match = risk_rules.name_match(world.directory.get(p["creditor_iban"]), p["creditor_name"])
            scored = risk_rules.score(p["amount"], account["currency"], match)
            row.update(risk_score=scored["score"], risk_band=scored["band"], payee_match=match)
            if risk_rules.needs_review(scored["band"], match):
                row["review_required"] = True
                decided = moment + timedelta(minutes=rng.uniform(4, 180))
                approve = rng.random() < (0.55 if match == "no_match" else 0.85)
                row.update(review_decision="approved" if approve else "rejected",
                           reviewed_by=rng.choice(world.staff)["name"], reviewed_at=iso(decided))
                if not approve:
                    row["status"] = "rejected"
                    world.payments.append(row)
                    continue
        if account["status"] != "open":
            row.update(status="rejected", failure_reason="account blocked")
            world.payments.append(row)
            continue
        attempts, sent = 0, False
        while attempts < 3 and not sent:
            attempts += 1
            sent = rng.random() >= ledger_failure_rate(decided + timedelta(seconds=2 * attempts))
        row["attempts"] = attempts
        if not sent:
            row.update(status="failed", failure_reason="Ledger API unavailable after 3 attempts")
            world.payments.append(row)
            continue
        executed = decided + timedelta(seconds=rng.uniform(0.3, 2.5) + 2 * (attempts - 1))
        row["executed_at"] = iso(executed)
        world.payments.append(row)
        raw.append((executed, account["account_id"], -row["amount"],
                    "standing_order" if p["channel"] == "standing_order" else "transfer_out",
                    row["creditor_name"], row["creditor_iban"], row["remittance"], row["payment_id"]))
        target = own_accounts.get(row["creditor_iban"])
        if target is not None and target["currency"] == account["currency"]:
            payer = next(c["display_name"] for c in world.customers if c["customer_id"] == account["customer_id"])
            raw.append((executed, target["account_id"], row["amount"], "transfer_in", payer, account["iban"],
                        row["remittance"], row["payment_id"]))


def _number(world: World, raw: list) -> None:
    """Sorts the bookings, adds interest, sets opening balances so no account overdraws its limit, numbers them."""
    raw.sort(key=lambda r: (r[0], r[1], r[3]))
    by_account = {}
    for entry in raw:
        by_account.setdefault(entry[1], []).append(entry)
    rng = random.Random(f"{world.seed}:opening")
    for account in world.accounts:
        base = {"current": rng.uniform(500, 8000), "business_current": rng.uniform(20000, 300000),
                "savings": rng.uniform(1000, 60000)}[account["product"]]
        running, lowest = 0.0, 0.0
        for entry in by_account.get(account["account_id"], []):
            if entry[2] is not None:
                running += entry[2]
                lowest = min(lowest, running)
        account["opening_balance"] = money(base - lowest)
    for index, entry in enumerate(raw):
        amount = entry[2]
        if amount is None:  # quarterly interest on savings: 0.5 % p.a. of the opening balance
            amount = money(world.account(entry[1])["opening_balance"] * 0.005 / 4)
        world.transactions.append({
            "transaction_id": f"T-{100000001 + index}", "account_id": entry[1], "booked_at": iso(entry[0]),
            "amount": money(amount), "currency": world.account(entry[1])["currency"], "kind": entry[3],
            "counterparty_name": entry[4], "counterparty_iban": entry[5], "description": entry[6],
            "payment_id": entry[7]})


def _card_events(world: World, rng: random.Random) -> None:
    """Freezes and unfreezes over the history; a card frozen at the end stays frozen in the Ledger API."""
    for card in world.cards:
        if card["status"] == "expired":
            continue
        c_rng = random.Random(f"{world.seed}:card:{card['card_id']}")
        moment = START
        while True:
            moment += timedelta(days=c_rng.expovariate(1 / 600))
            if moment >= AS_OF:
                break
            reason = pick(c_rng, FREEZE_REASONS)
            channel = pick(c_rng, (("mobile", 50), ("web", 15), ("branch", 10), ("bank_staff", 25)))
            freeze_at = moment.replace(hour=c_rng.randint(7, 22), minute=c_rng.randint(0, 59))
            world.card_events.append({"card_id": card["card_id"], "customer_id": card["customer_id"],
                                      "event": "freeze", "reason": reason, "channel": channel,
                                      "at": iso(freeze_at)})
            back = {"customer_request": (0.9, 0.2, 3), "lost": (0.5, 0.5, 4), "suspected_fraud": (0.4, 1, 6),
                    "travel_lock": (1.0, 3, 14)}[reason]
            if c_rng.random() < back[0]:
                moment = freeze_at + timedelta(days=c_rng.uniform(back[1], back[2]))
                if moment < AS_OF:
                    world.card_events.append({"card_id": card["card_id"], "customer_id": card["customer_id"],
                                              "event": "unfreeze", "reason": reason,
                                              "channel": pick(c_rng, (("mobile", 60), ("web", 20), ("bank_staff", 20))),
                                              "at": iso(moment)})
                    continue
            card.update(status="frozen", frozen_reason=reason)
            break
    world.card_events.sort(key=lambda e: (e["at"], e["card_id"]))


def _finish(world: World) -> None:
    """Balances at the end of the history (the Ledger API starts from these)."""
    totals = {}
    for t in world.transactions:
        totals[t["account_id"]] = totals.get(t["account_id"], 0.0) + t["amount"]
    for account in world.accounts:
        account["balance"] = money(account["opening_balance"] + totals.get(account["account_id"], 0.0))
