"""Creates schema banking and loads the CSV files of generate.py in one transaction (truncate and reload).

    python pipelines/load.py --data data
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from db_connection import connect  # noqa: E402

# CSV file -> database columns, in the order of the CSV header (generate.TABLES).
COLUMNS = {
    "customers": "customer_id, display_name, segment, kyc_status, risk_rating, customer_since, preferred_channel",
    "accounts": "account_id, customer_id, iban, product, currency, status, opened_on, overdraft_limit, "
                "opening_balance, balance_end",
    "cards": "card_id, account_id, customer_id, card_type, masked_number, expires, daily_limit, status_end, "
             "frozen_reason_end",
    "beneficiaries": "beneficiary_id, customer_id, name, iban, created_on, holder_name",
    "standing_orders": "standing_order_id, account_id, beneficiary_id, creditor_name, creditor_iban, amount, currency, "
                       "frequency, day_of_month, status",
    "transactions": "transaction_id, account_id, booked_at, amount, currency, kind, counterparty_name, "
                    "counterparty_iban, description, payment_id",
    "payments": "payment_id, account_id, customer_id, creditor_name, creditor_iban, amount, currency, remittance, "
                "channel, beneficiary_id, standing_order_id, created_at, executed_at, status, failure_reason, "
                "risk_score, risk_band, payee_match, review_required, review_decision, reviewed_by, reviewed_at, "
                "attempts, idempotency_key",
    "card_events": "card_id, customer_id, event, reason, channel, at",
    "service_calls": "call_id, called_at, service, operation, method, http_status, outcome, latency_ms, caller, "
                     "attempt, payment_id",
    "staff": "staff_id, name, team",
    "fx_rates": "currency, rate_per_eur, source",
}


def load(data: Path) -> dict:
    meta_path = data / "generation.json"
    if not meta_path.exists():
        raise SystemExit(f"{meta_path} is missing; run `make generate` first")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    counts = {}
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute((HERE / "schema.sql").read_text(encoding="utf-8"))
        for table, columns in COLUMNS.items():
            with cursor.copy(f"COPY banking.{table} ({columns}) FROM STDIN WITH (FORMAT csv, HEADER true, NULL '')") \
                    as copy, (data / f"{table}.csv").open("rb") as handle:
                while chunk := handle.read(1 << 16):
                    copy.write(chunk)
            cursor.execute(f"SELECT count(*) FROM banking.{table}")
            counts[table] = cursor.fetchone()[0]
        for key in ("seed", "profile", "as_of", "history_start", "history_days", "call_days", "sha256", "source"):
            cursor.execute("INSERT INTO banking.generation VALUES (%s, %s)", (key, str(meta[key])))
        expected = {k: v for k, v in meta["counts"].items()}
        wrong = {t: (counts[t], expected[t]) for t in expected if counts[t] != expected[t]}
        if wrong:
            raise SystemExit(f"row counts differ from generation.json: {wrong}")
        connection.commit()
    return counts


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=HERE.parent / "data")
    args = parser.parse_args(argv)
    counts = load(args.data)
    print("loaded " + ", ".join(f"{t} {n:,}" for t, n in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
