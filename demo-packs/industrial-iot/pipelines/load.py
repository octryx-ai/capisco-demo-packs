"""Loads the generated plant, the declared mapping and the process records (AI4I or fallback) into PostgreSQL.

Idempotent: schema, truncate and copy run in one transaction; AI4I passes the licence gate and sha256 check.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ai4i_source  # noqa: E402
import process_records  # noqa: E402
from db_connection import connect, demo_dsn, run_sql_file  # noqa: E402
from license_gate import LicenseGateClosed  # noqa: E402
from record_mapping import FAILURE_COLUMNS, MEASUREMENT_COLUMNS, failure_rows, measurement_rows  # noqa: E402

PACK_DIR = Path(__file__).resolve().parent.parent
# Parents before children so foreign keys hold during COPY.
PLANT_TABLES = ("sites", "lines", "assets", "sensors", "asset_mapping", "shifts", "people", "site_assignments",
                "shift_roster")
HISTORY_TABLES = ("work_orders", "maintenance_events")
# Filled later by features.sql, rules/evaluate.py and pipelines/operations.py.
DERIVED_TABLES = ("measurements", "failures", "asset_features", "risk_scores", "alerts", "rule_metrics",
                  "measurements_stream", "work_order_decisions", "downtime_events", "hourly_downtime",
                  "production_hours")
SCHEMA_FILES = ("schema.sql", "schema_operations.sql")
COUNTED_TABLES = PLANT_TABLES + ("measurements", "failures") + HISTORY_TABLES


class ProvenanceMismatch(Exception):
    """Raised when data/ was generated from another AI4I file than the one found now."""


def read_generation(data_dir: Path) -> dict:
    path = data_dir / "generation.json"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing; run generate.py first")
    return json.loads(path.read_text(encoding="utf-8"))


def source_records(data_dir: Path, generation: dict) -> list:
    """Returns the process records named by generation.json, checking the AI4I file before reading it."""
    if generation["source"] == ai4i_source.DATASET_ID:
        path, digest = ai4i_source.open_verified()
        if digest != generation.get("ai4i_sha256"):
            raise ProvenanceMismatch(f"data/ was generated from AI4I sha256 {generation.get('ai4i_sha256')}, "
                                     f"but {path} has {digest}; run generate.py again")
        return ai4i_source.read_records(path)
    return process_records.read_csv(data_dir / "process_records.csv")


def read_mapping(path: Path) -> dict:
    import csv

    with path.open(newline="", encoding="utf-8") as handle:
        return {row["record_id"]: (row["asset_id"], row["event_time"]) for row in csv.DictReader(handle)}


def copy_csv(cursor, table: str, path: Path) -> None:
    with path.open(encoding="utf-8") as handle:
        header = handle.readline().strip()
        statement = f"COPY industrial.{table} ({header}) FROM STDIN WITH (FORMAT csv)"
        with cursor.copy(statement) as copy:
            while chunk := handle.read(1 << 20):
                copy.write(chunk)


def copy_rows(cursor, table: str, columns: tuple, rows) -> None:
    with cursor.copy(f"COPY industrial.{table} ({', '.join(columns)}) FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)


def table_counts(cursor) -> dict:
    counts = {}
    for table in COUNTED_TABLES:
        column = "source_dataset" if table == "asset_mapping" else "source"
        cursor.execute(f"SELECT {column}, count(*) FROM industrial.{table} GROUP BY 1 ORDER BY 1")
        counts[table] = dict(cursor.fetchall())
    return counts


def load(data_dir: Path) -> dict:
    generation = read_generation(data_dir)
    records = source_records(data_dir, generation)
    mapping = read_mapping(data_dir / "asset_mapping.csv")
    source = generation["source"]
    with connect() as connection, connection.cursor() as cursor:
        for schema_file in SCHEMA_FILES:
            run_sql_file(connection, PACK_DIR / "pipelines" / schema_file)
        every_table = PLANT_TABLES + HISTORY_TABLES + DERIVED_TABLES
        cursor.execute("TRUNCATE " + ", ".join(f"industrial.{t}" for t in every_table))
        for table in PLANT_TABLES + HISTORY_TABLES:
            copy_csv(cursor, table, data_dir / f"{table}.csv")
        copy_rows(cursor, "measurements", MEASUREMENT_COLUMNS, measurement_rows(records, mapping, source))
        copy_rows(cursor, "failures", FAILURE_COLUMNS, failure_rows(records, mapping, source))
        counts = table_counts(cursor)
    return counts


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=PACK_DIR / "data")
    args = parser.parse_args(argv)
    print(f"loading into {demo_dsn().split('@')[-1]}")
    try:
        counts = load(args.data)
    except LicenseGateClosed as closed:
        print(f"licence gate closed: {closed}")
        return 3
    except (ai4i_source.ChecksumMismatch, ProvenanceMismatch) as refused:
        print(f"refused: {refused}")
        return 4
    except (ValueError, FileNotFoundError) as error:
        parser.error(str(error))
    for table, by_source in counts.items():
        detail = ", ".join(f"{source}={count}" for source, count in by_source.items()) or "empty"
        print(f"{table:<20} {detail}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
