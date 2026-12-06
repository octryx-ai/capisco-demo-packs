"""Writes the fictional bank's history as CSV files (standard library only).

    python pipelines/generate.py --seed 42 --profile quickstart --out data

The rows come from bankworld.world (the same world the mock services serve) and bankworld.incidents (the
integration gateway's call log). generation.json records seed, profile, end of history and a checksum.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PACK))

from bankworld import incidents, world as world_module  # noqa: E402

TABLES = {
    "customers": ("customer_id", "display_name", "segment", "kyc_status", "risk_rating", "customer_since",
                  "preferred_channel"),
    "accounts": ("account_id", "customer_id", "iban", "product", "currency", "status", "opened_on", "overdraft_limit",
                 "opening_balance", "balance"),
    "cards": ("card_id", "account_id", "customer_id", "card_type", "masked_number", "expires", "daily_limit",
              "status", "frozen_reason"),
    "beneficiaries": ("beneficiary_id", "customer_id", "name", "iban", "created_on", "holder_name"),
    "standing_orders": ("standing_order_id", "account_id", "beneficiary_id", "creditor_name", "creditor_iban",
                        "amount", "currency", "frequency", "day_of_month", "status"),
    "transactions": ("transaction_id", "account_id", "booked_at", "amount", "currency", "kind", "counterparty_name",
                     "counterparty_iban", "description", "payment_id"),
    "payments": ("payment_id", "account_id", "customer_id", "creditor_name", "creditor_iban", "amount", "currency",
                 "remittance", "channel", "beneficiary_id", "standing_order_id", "created_at", "executed_at",
                 "status", "failure_reason", "risk_score", "risk_band", "payee_match", "review_required",
                 "review_decision", "reviewed_by", "reviewed_at", "attempts", "idempotency_key"),
    "card_events": ("card_id", "customer_id", "event", "reason", "channel", "at"),
    "service_calls": ("call_id", "called_at", "service", "operation", "method", "http_status", "outcome",
                      "latency_ms", "caller", "attempt", "payment_id"),
    "staff": ("staff_id", "name", "team"),
}


def rows_of(world, calls) -> dict:
    return {"customers": world.customers, "accounts": world.accounts, "cards": world.cards,
            "beneficiaries": world.beneficiaries, "standing_orders": world.standing_orders,
            "transactions": world.transactions, "payments": world.payments, "card_events": world.card_events,
            "service_calls": calls, "staff": world.staff}


def cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def generate(seed: int, profile: str, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    world = world_module.build(seed, profile)
    calls = incidents.service_calls(world)
    digest = hashlib.sha256()
    counts = {}
    for table, rows in rows_of(world, calls).items():
        columns = TABLES[table]
        path = out / f"{table}.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(columns)
            for row in rows:
                writer.writerow([cell(row.get(c)) for c in columns])
        digest.update(path.read_bytes())
        counts[table] = len(rows)
    with (out / "fx_rates.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("currency", "rate_per_eur", "source"))
        for currency, rate in world_module.FX_RATES.items():
            writer.writerow((currency, rate, "synthetic demo rate"))
    meta = {"seed": seed, "profile": profile, "as_of": world_module.iso(world_module.AS_OF),
            "history_start": world_module.iso(world_module.START), "history_days": world_module.HISTORY_DAYS,
            "call_days": incidents.CALL_DAYS, "counts": counts, "sha256": digest.hexdigest(), "source": "synthetic"}
    (out / "generation.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--profile", default="quickstart",
                        help="quickstart (240 customers), standard (2,400) or a number of customers")
    parser.add_argument("--out", type=Path, default=PACK / "data")
    args = parser.parse_args(argv)
    profile = args.profile if args.profile in world_module.PROFILES else int(args.profile)
    meta = generate(args.seed, profile, args.out)
    print(json.dumps({k: meta[k] for k in ("seed", "profile", "as_of", "counts")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
