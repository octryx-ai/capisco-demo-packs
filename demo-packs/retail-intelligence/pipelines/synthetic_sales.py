"""Synthetic fallback in the columns of Online Retail II: a fictional gift wholesaler's invoices (seeded).

Used only when the workbook is absent, so the pack and CI run without any download. Shapes follow the public
description of the real dataset (UK-heavy wholesale customers, weekday and Christmas season peaks, cancellations
with a C prefix); no row is copied from it.
"""
from __future__ import annotations

import math
import random
from datetime import datetime, timedelta

FIRST_DAY = datetime(2009, 12, 1)
LAST_MOMENT = datetime(2011, 12, 9, 12, 50)
FIRST_INVOICE = 489434
COLOURS = ("PINK", "RED", "BLUE", "IVORY", "GREEN", "BLACK", "WHITE", "PASTEL", "VINTAGE", "SKY")
MOTIFS = ("POLKA DOT", "STRIPE", "FLORAL", "BIRD", "STAR", "GINGHAM", "PAISLEY", "WOODLAND", "HEART", "RETRO")
# Item nouns with base price (GBP) and pack size; each noun is a keyword of the category rule (catalog.py).
ITEMS = (("LUNCH BAG", 1.65, 10), ("MUG", 1.25, 12), ("TEA CUP AND SAUCER", 2.95, 6), ("CAKE STAND", 9.95, 2),
         ("PLATE", 1.45, 12), ("T-LIGHT HOLDER", 2.55, 12), ("LANTERN", 3.75, 6), ("CANDLE", 1.25, 24),
         ("STORAGE BOX", 4.25, 4), ("SHOPPER BAG", 1.95, 10), ("HAMPER", 8.50, 2), ("GIFT WRAP", 0.42, 25),
         ("GREETING CARD", 0.55, 12), ("NOTEBOOK", 1.65, 12), ("TOY SET", 2.10, 8), ("JIGSAW", 3.25, 6),
         ("GARDEN MARKER", 0.85, 12), ("WATERING CAN", 2.95, 6), ("NECKLACE", 3.75, 6), ("HAIR CLIP", 0.65, 24),
         ("HANGING HEART", 1.25, 12), ("WALL SIGN", 2.95, 12), ("CUSHION COVER", 3.75, 6), ("DOORMAT", 7.95, 2),
         ("CHRISTMAS BAUBLE", 0.85, 24), ("ADVENT CALENDAR", 2.95, 6), ("PHOTO FRAME", 2.55, 6),
         ("PICNIC BASKET", 4.95, 4), ("BAKING SET", 4.25, 4), ("TISSUE PACK", 0.39, 24))
COUNTRIES = (("United Kingdom", 0.885), ("Germany", 0.02), ("France", 0.017), ("EIRE", 0.016),
             ("Netherlands", 0.008), ("Spain", 0.006), ("Belgium", 0.006), ("Switzerland", 0.005),
             ("Portugal", 0.004), ("Italy", 0.004), ("Norway", 0.003), ("Sweden", 0.003), ("Finland", 0.003),
             ("Denmark", 0.002), ("Austria", 0.002), ("Australia", 0.003), ("USA", 0.002), ("Japan", 0.002),
             ("Channel Islands", 0.002), ("Cyprus", 0.002), ("Poland", 0.001), ("Canada", 0.001),
             ("Unspecified", 0.001))
MONTH_FACTOR = {1: 0.7, 2: 0.7, 3: 0.9, 4: 0.8, 5: 0.9, 6: 0.9, 7: 0.9, 8: 0.9, 9: 1.3, 10: 1.45, 11: 1.7, 12: 0.9}
WEEKDAY_FACTOR = (1.0, 1.05, 1.0, 1.1, 0.8, 0.0, 0.75)  # Monday .. Sunday; no Saturday trade
HOURS = tuple(range(8, 20))
HOUR_WEIGHTS = (2, 7, 10, 12, 15, 14, 13, 12, 8, 5, 2, 1)
LINES_PER_INVOICE = 18
GUEST_SHARE = 0.2
CANCEL_SHARE = 0.035


def build_catalogue(rng: random.Random, size: int = 480) -> list:
    """Products (code, description, price, pack); about one in twelve carries an extra return risk."""
    products, seen, codes = [], set(), set()
    while len(products) < size:
        noun, base, pack = rng.choice(ITEMS)
        description = f"{rng.choice(COLOURS)} {rng.choice(MOTIFS)} {noun}"
        if description in seen:
            continue
        seen.add(description)
        code = str(rng.randint(20000, 90000)) + (rng.choice("ABCDEFGHJKLMNPRSTW") if rng.random() < 0.12 else "")
        if code in codes:
            continue
        codes.add(code)
        price = round(base * math.exp(rng.gauss(0, 0.25)), 2)
        products.append((code, description, max(price, 0.19), pack, rng.paretovariate(1.3)))
    return products


def build_customers(rng: random.Random, count: int) -> list:
    """Customers with country, first active day, lifetime in days and an order rate (orders per 30 days)."""
    names, weights = zip(*COUNTRIES)
    span = (LAST_MOMENT - FIRST_DAY).days
    customers = []
    for number in range(count):
        start = int(span * (rng.random() ** 1.6))  # more customers start early, cohorts thin out
        customers.append((str(12346 + number * 3 + rng.randint(0, 2)), rng.choices(names, weights)[0], start,
                          int(rng.expovariate(1 / 420)), min(rng.paretovariate(1.6) * 0.45, 6.0)))
    return customers


def order_days(rng: random.Random, start: int, lifetime: int, rate: float) -> list:
    """Days (offsets from FIRST_DAY) on which one customer orders, thinned by season and weekday."""
    span, day, days = (LAST_MOMENT - FIRST_DAY).days, start, []
    while day <= min(start + lifetime, span):
        moment = FIRST_DAY + timedelta(days=day)
        if rng.random() < rate / 30 * MONTH_FACTOR[moment.month] * WEEKDAY_FACTOR[moment.weekday()]:
            days.append(day)
        day += 1
    return days


def invoice_time(rng: random.Random, day: int) -> datetime:
    hour = rng.choices(HOURS, HOUR_WEIGHTS)[0]
    moment = FIRST_DAY + timedelta(days=day, hours=hour, minutes=rng.randint(0, 59))
    return min(moment, LAST_MOMENT)


def basket(rng: random.Random, catalogue: list, popularity: list, lines: int) -> list:
    picked = {}
    for product in rng.choices(catalogue, popularity, k=lines):
        picked.setdefault(product[0], product)
    return list(picked.values())


def quantity(rng: random.Random, pack: int) -> int:
    return pack * rng.choices((1, 2, 3, 4, 8), (55, 20, 10, 10, 5))[0]


def defect_windows(rng: random.Random, catalogue: list) -> dict:
    """A few products get a four-week quality problem late in the period: their return chance rises sharply."""
    risky = rng.sample(catalogue, 6)
    span = (LAST_MOMENT - FIRST_DAY).days
    return {p[0]: rng.randint(span - 200, span - 30) for p in risky}


def build_rows(seed: int, target_lines: int) -> list:
    """Source rows (Invoice, StockCode, Description, Quantity, InvoiceDate, Price, Customer ID, Country) by time."""
    rng = random.Random(f"{seed}:sales")
    catalogue = build_catalogue(rng)
    popularity = [p[4] for p in catalogue]
    customers = build_customers(rng, max(60, target_lines // 85))
    defects = defect_windows(rng, catalogue)
    orders = []
    for customer_id, country, start, lifetime, rate in customers:
        for day in order_days(rng, start, lifetime, rate):
            orders.append((invoice_time(rng, day), customer_id, country))
    span = (LAST_MOMENT - FIRST_DAY).days
    guests = int(len(orders) * GUEST_SHARE)
    for _ in range(guests):
        day = rng.randrange(span)
        if WEEKDAY_FACTOR[(FIRST_DAY + timedelta(days=day)).weekday()]:
            orders.append((invoice_time(rng, day), "", "United Kingdom"))
    orders.sort()
    lines_per_order = max(2, target_lines // max(len(orders), 1))
    rows, events = [], []
    for moment, customer_id, country in orders:
        items = basket(rng, catalogue, popularity, max(1, int(rng.expovariate(1 / lines_per_order)) + 1))
        lines = [(code, desc, quantity(rng, pack), price) for code, desc, price, pack, _ in items]
        if country != "United Kingdom":
            lines.append(("POST", "POSTAGE", len(lines) // 10 + 1, round(rng.uniform(15, 40), 2)))
        events.append((moment, "sale", customer_id, country, lines))
        day = (moment - FIRST_DAY).days
        returns = [line for line in lines if line[0] != "POST" and (
            rng.random() < CANCEL_SHARE / 4 or (line[0] in defects and 0 <= day - defects[line[0]] < 28
                                                 and rng.random() < 0.45))]
        if customer_id and returns:
            later = min(moment + timedelta(days=rng.randint(0, 20), hours=rng.randint(1, 6)), LAST_MOMENT)
            events.append((later, "cancel", customer_id, country,
                           [(c, d, -max(1, q // rng.choice((1, 2, 4))), p) for c, d, q, p in returns]))
    events.sort(key=lambda e: e[0])
    number = FIRST_INVOICE
    for moment, kind, customer_id, country, lines in events:
        invoice = ("C" if kind == "cancel" else "") + str(number)
        number += 1
        for code, desc, qty, price in lines:
            rows.append((invoice, code, desc, qty, moment, price, customer_id, country))
    return rows
