"""Loads the generated CSV files of data/ into schema retail in one transaction (schema, truncate, copy).

Before loading invoice lines of Online Retail II it checks the licence gate and that data/ was generated from the
same workbook (sha256) that is configured now.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import retail_source  # noqa: E402
from db_connection import connect, demo_dsn, run_sql_file  # noqa: E402
from license_gate import LicenseGateClosed  # noqa: E402

PACK_DIR = Path(__file__).resolve().parent.parent
# Parents before children so foreign keys hold during COPY.
TABLES = ("countries", "products", "customers", "order_lines", "warehouses", "suppliers", "stock_levels",
          "replenishment_orders", "campaigns", "staff", "refund_requests", "refund_decisions")
DERIVED_TABLES = ("rule_hits", "alerts")


class ProvenanceMismatch(Exception):
    """Raised when data/ was generated from another workbook than the one found now."""


def read_generation(data_dir: Path) -> dict:
    path = data_dir / "generation.json"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing; run generate.py first")
    return json.loads(path.read_text(encoding="utf-8"))


def check_provenance(generation: dict) -> None:
    if generation["source"] != retail_source.DATASET_ID:
        return
    path, digest = retail_source.open_verified()
    if digest != generation.get("online_retail_sha256"):
        raise ProvenanceMismatch(f"data/ was generated from sha256 {generation.get('online_retail_sha256')}, "
                                 f"but {path} has {digest}; run generate.py again")


def copy_csv(cursor, table: str, path: Path) -> None:
    with path.open(encoding="utf-8") as handle:
        header = handle.readline().strip()
        with cursor.copy(f"COPY retail.{table} ({header}) FROM STDIN WITH (FORMAT csv)") as copy:
            while chunk := handle.read(1 << 20):
                copy.write(chunk)


def load(data_dir: Path) -> dict:
    generation = read_generation(data_dir)
    check_provenance(generation)
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("SET TIME ZONE 'UTC'")
        run_sql_file(connection, PACK_DIR / "pipelines" / "schema.sql")
        cursor.execute("TRUNCATE " + ", ".join(f"retail.{t}" for t in TABLES + DERIVED_TABLES))
        for table in TABLES:
            copy_csv(cursor, table, data_dir / f"{table}.csv")
        counts = {}
        for table in TABLES:
            cursor.execute(f"SELECT count(*) FROM retail.{table}")
            counts[table] = cursor.fetchone()[0]
        cursor.execute("ANALYZE retail.order_lines")
    return {"source": generation["source"], "counts": counts}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=PACK_DIR / "data")
    args = parser.parse_args(argv)
    print(f"loading into {demo_dsn().split('@')[-1]}")
    try:
        result = load(args.data)
    except LicenseGateClosed as closed:
        print(f"licence gate closed: {closed}")
        return 3
    except (retail_source.ChecksumMismatch, ProvenanceMismatch) as refused:
        print(f"refused: {refused}")
        return 4
    except (ValueError, FileNotFoundError) as error:
        parser.error(str(error))
    print(f"source {result['source']}")
    for table, count in result["counts"].items():
        print(f"  {table:<22} {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
