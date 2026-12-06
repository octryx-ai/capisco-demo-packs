"""Synthetic warehouses, suppliers, weekly stock levels and replenishment orders for the best-selling products.

Demand is the real (or fallback) units sold; stock and purchase orders are simulated around it. The simulation
never removes a sale: demand above the stock on hand becomes a backorder that the next delivery fills.
"""
from __future__ import annotations

import random
from collections import defaultdict
from datetime import date, timedelta

from countries import region_of
from names import syllable_word, unique
from stable_ids import stable_id

WAREHOUSE_RULE = "warehouse-by-destination/v1"
STOCK_RULE = "reorder-point/v1"
WAREHOUSE_COLUMNS = ("warehouse_id", "name", "role", "country_iso2", "serves", "source")
SUPPLIER_COLUMNS = ("supplier_id", "name", "lead_time_days", "reliability", "source")
STOCK_COLUMNS = ("warehouse_id", "stock_code", "week_start", "opening_units", "demand_units", "received_units",
                 "closing_units", "backorder_units", "stockout_days", "forecast_daily_units", "reorder_point",
                 "source")
ORDER_COLUMNS = ("po_id", "warehouse_id", "stock_code", "supplier_id", "ordered_on", "expected_on", "received_on",
                 "units", "status", "source")
TOP_PRODUCTS = 200
SAFETY_DAYS = 7
COVER_DAYS = 28
SOURCE = "synthetic"


def build_network(rng: random.Random) -> tuple:
    taken: set = set()
    warehouses = [("WH-N", f"{unique(syllable_word, rng, taken)} North hub", "UK north", "GB",
                   "United Kingdom (odd customer or invoice number)", SOURCE),
                  ("WH-S", f"{unique(syllable_word, rng, taken)} South hub", "UK south and export", "GB",
                   "United Kingdom (even number), rest of world", SOURCE),
                  ("WH-EU", f"{unique(syllable_word, rng, taken)} Continental hub", "Europe", "NL", "Europe", SOURCE)]
    suppliers = [(f"SUP-{n:02d}", f"{unique(syllable_word, rng, taken)} Trading", rng.choice((7, 10, 14, 21)),
                  round(rng.uniform(0.7, 0.97), 2), SOURCE) for n in range(1, 9)]
    return warehouses, suppliers


def warehouse_of(line) -> str:
    """Rule warehouse-by-destination/v1: Europe ships from WH-EU; UK splits by number parity; the rest from WH-S."""
    region = region_of(line.country)
    if region == "Europe":
        return "WH-EU"
    if region == "United Kingdom":
        number = int(line.customer_id or "".join(ch for ch in line.invoice_no if ch.isdigit()))
        return "WH-N" if number % 2 else "WH-S"
    return "WH-S"


def daily_demand(lines) -> tuple:
    """Units sold per (warehouse, product, day) for the TOP_PRODUCTS products by units."""
    units, demand = defaultdict(int), defaultdict(int)
    for line in lines:
        if line.is_sale:
            units[line.stock_code] += line.quantity
            demand[(warehouse_of(line), line.stock_code, line.invoiced_at.date())] += line.quantity
    top = {code for code, _ in sorted(units.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_PRODUCTS]}
    return top, {key: value for key, value in demand.items() if key[1] in top}


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def simulate(rng: random.Random, demand: dict, top: set, suppliers: list, first: date, last: date) -> tuple:
    """Daily stock per warehouse and product; returns weekly rows and purchase orders (rule reorder-point/v1)."""
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    stock_rows, orders = [], []
    for warehouse in ("WH-N", "WH-S", "WH-EU"):
        for code in sorted(top):
            series = [demand.get((warehouse, code, d), 0) for d in days]
            if sum(series) == 0:
                continue
            supplier = suppliers[int(stable_id("s", code)[2:], 16) % len(suppliers)]
            lead, reliability = supplier[2], supplier[3]
            window = sum(series[:28])
            forecast = max(window / 28, 0.1)
            stock, backorder, open_order = round(forecast * 35), 0, None
            week = None
            for index, day in enumerate(days):
                if index > 28:  # window = demand of the 28 days before this one
                    window += series[index - 1] - series[index - 29]
                if index >= 28:
                    forecast = max(window / 28, 0.1)
                day_open = stock
                reorder_point = forecast * (lead + SAFETY_DAYS)
                received = 0
                if open_order and open_order["arrives"] == day:
                    received = open_order["units"]
                    stock += received
                    open_order = None
                filled = min(backorder, stock)
                stock, backorder = stock - filled, backorder - filled
                sold = series[index]
                short = max(sold - stock, 0)
                stock, backorder = max(stock - sold, 0), backorder + short
                if open_order is None and stock - backorder <= reorder_point:
                    units = max(12, int(round(forecast * COVER_DAYS / 12 + 0.5)) * 12) + backorder
                    delay = 0 if rng.random() < reliability else rng.randint(1, 12)
                    open_order = {"ordered": day, "expected": day + timedelta(days=lead),
                                  "arrives": day + timedelta(days=lead + delay), "units": units}
                    orders.append((warehouse, code, supplier[0], open_order))
                if week is None or day.weekday() == 0:
                    if week:
                        stock_rows.append(week)
                    week = [warehouse, code, week_start(day), day_open, 0, 0, 0, 0, 0, 0, 0, SOURCE]
                week[4] += sold
                week[5] += received
                week[6], week[7] = stock, backorder
                week[8] += 1 if short or (stock == 0 and backorder) else 0
                week[9], week[10] = round(forecast, 2), round(reorder_point)
            stock_rows.append(week)
    return [tuple(row) for row in stock_rows], order_rows(orders, last)


def order_rows(orders: list, last: date) -> list:
    rows = []
    for warehouse, code, supplier, order in orders:
        arrived = order["arrives"] if order["arrives"] <= last else None
        status = "received" if arrived else ("late" if order["expected"] < last else "open")
        rows.append((stable_id("PO", warehouse, code, order["ordered"]), warehouse, code, supplier, order["ordered"],
                     order["expected"], arrived or "", order["units"], status, SOURCE))
    return rows


def build_stock(seed: int, lines: list) -> dict:
    """Tables warehouses, suppliers, stock_levels and replenishment_orders as {table: (columns, rows)}."""
    rng = random.Random(f"{seed}:stock")
    warehouses, suppliers = build_network(rng)
    top, demand = daily_demand(lines)
    first = min(line.invoiced_at for line in lines).date()
    last = max(line.invoiced_at for line in lines).date()
    stock, orders = simulate(rng, demand, top, suppliers, first, last)
    return {"warehouses": (WAREHOUSE_COLUMNS, warehouses), "suppliers": (SUPPLIER_COLUMNS, suppliers),
            "stock_levels": (STOCK_COLUMNS, stock), "replenishment_orders": (ORDER_COLUMNS, orders)}
