"""Writes the synthetic plant, the declared AI4I mapping (or fallback records) and maintenance history as CSV.

Usage: python3 pipelines/generate.py --source auto --profile quickstart --seed 42 --out data
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ai4i_source  # noqa: E402
import process_records  # noqa: E402
from license_gate import LicenseGateClosed  # noqa: E402
from maintenance_history import MAINTENANCE_COLUMNS, REPAIR_RULE, WORK_ORDER_COLUMNS, build_maintenance  # noqa: E402
from people import Roster, build_staff  # noqa: E402
from record_mapping import MAPPING_COLUMNS, MAPPING_RULE, RULE_STEPS, build_mapping, step_seconds  # noqa: E402
from shift_calendar import SHIFT_COLUMNS, shift_rows  # noqa: E402
from synthetic_plant import build_plant  # noqa: E402
from synthetic_process import build_records  # noqa: E402

PROFILES = {"quickstart": 10_000, "standard": 1_000_000}
SOURCES = ("auto", "ai4i", "synthetic")
PACK_DIR = Path(__file__).resolve().parent.parent
SYNTHETIC_SOURCE = "synthetic"


def resolve_records(profile: str, source: str):
    """Returns the record count, or None for 'all rows of AI4I'."""
    if profile in PROFILES:
        return PROFILES[profile]
    if profile == "full":
        if source == SYNTHETIC_SOURCE:
            raise ValueError("'full' means all rows of AI4I; for synthetic records give a number")
        return None
    if not profile.isdigit() or int(profile) < 100:
        raise ValueError(f"profile must be quickstart, standard, full or a number >= 100, got {profile!r}")
    return int(profile)


def resolve_source(requested: str) -> str:
    """'auto' picks AI4I when its file exists at the configured path, otherwise the synthetic fallback."""
    if requested not in SOURCES:
        raise ValueError(f"source must be one of {', '.join(SOURCES)}")
    if requested == "auto":
        return ai4i_source.DATASET_ID if ai4i_source.available() else SYNTHETIC_SOURCE
    return ai4i_source.DATASET_ID if requested == "ai4i" else SYNTHETIC_SOURCE


def build_tables(seed: int, profile: str, source: str, start: datetime, days: int) -> tuple:
    """Returns ({table: (columns, rows)}, provenance dict); each part uses its own seeded stream."""
    plant = build_plant(random.Random(f"{seed}:plant"))
    assets = plant["assets"][1]
    provenance = {"source": source, "mapping_rule": MAPPING_RULE, "mapping_steps": list(RULE_STEPS),
                  "repair_rule": REPAIR_RULE}
    limit = resolve_records(profile, source)
    tables = dict(plant)
    if source == ai4i_source.DATASET_ID:
        path, digest = ai4i_source.open_verified()
        available = ai4i_source.read_records(path)
        records = available[:limit] if limit else available
        provenance.update({"ai4i_sha256": digest, "ai4i_rows_available": len(available)})
        if limit and limit > len(available):
            print(f"AI4I has {len(available)} rows; profile {profile} uses all of them")
    else:
        records_per_day = limit / days
        records = build_records(random.Random(f"{seed}:process"), limit, assets, records_per_day)
        tables["process_records"] = (process_records.PROCESS_COLUMNS, [process_records.to_row(r) for r in records])
    step = step_seconds(len(records), days)
    mapping = build_mapping(records, assets, start, step, source)
    tables["asset_mapping"] = (MAPPING_COLUMNS, mapping)
    end = start + timedelta(seconds=step * len(records))
    staff = build_staff(random.Random(f"{seed}:people"), plant["sites"][1], start, end)
    tables["shifts"] = (SHIFT_COLUMNS, shift_rows())
    tables.update(staff)
    site_of = {line[0]: line[1] for line in plant["lines"][1]}
    site_of = {asset[0]: site_of[asset[1]] for asset in assets}
    work_orders, events = build_maintenance(random.Random(f"{seed}:maintenance"), assets, start, end, site_of,
                                            Roster(staff["shift_roster"][1]), failure_records(records, mapping))
    tables["work_orders"] = (WORK_ORDER_COLUMNS, work_orders)
    tables["maintenance_events"] = (MAINTENANCE_COLUMNS, events)
    provenance.update({"records": len(records), "step_seconds": step, "end": end.isoformat()})
    return tables, provenance


def failure_records(records: list, mapping: list) -> list:
    """(asset_id, event_time, record_id, modes) for every record with failure modes, in time order."""
    return [(row[4], datetime.strptime(row[5], "%Y-%m-%dT%H:%M:%SZ"), record.record_id, record.failure_modes)
            for record, row in zip(records, mapping) if record.failure_modes]


def write_tables(tables: dict, out_dir: Path) -> dict:
    """Writes one CSV per table and returns row counts and SHA-256 checksums."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stale = out_dir / "process_records.csv"
    if "process_records" not in tables and stale.exists():
        stale.unlink()
    summary = {}
    for name, (columns, rows) in tables.items():
        path = out_dir / f"{name}.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(columns)
            writer.writerows(rows)
        summary[name] = {"rows": len(rows), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    return summary


def combined_checksum(summary: dict) -> str:
    digest = hashlib.sha256()
    for name in sorted(summary):
        digest.update(f"{name}:{summary[name]['sha256']}\n".encode())
    return digest.hexdigest()


def generate(seed: int, profile: str, out_dir: Path, start: datetime, days: int, source: str = "auto") -> dict:
    resolved = resolve_source(source)
    tables, provenance = build_tables(seed, profile, resolved, start, days)
    summary = write_tables(tables, out_dir)
    report = {"seed": seed, "profile": profile, "start": start.isoformat(), "days": days, **provenance,
              "tables": summary, "checksum": combined_checksum(summary)}
    (out_dir / "generation.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--profile", default="quickstart", help="quickstart, standard, full or a record count")
    parser.add_argument("--source", default="auto", help="auto (AI4I if present), ai4i or synthetic")
    parser.add_argument("--out", type=Path, default=PACK_DIR / "data")
    parser.add_argument("--start", default="2026-01-01", help="first moment of the time axis (UTC)")
    parser.add_argument("--days", type=int, default=28)
    args = parser.parse_args(argv)
    try:
        report = generate(args.seed, args.profile, args.out, datetime.fromisoformat(args.start), args.days,
                          args.source)
    except (ValueError, FileNotFoundError, ai4i_source.ChecksumMismatch) as error:
        parser.error(str(error))
    except LicenseGateClosed as closed:
        print(f"licence gate closed: {closed}")
        return 3
    if report["source"] == SYNTHETIC_SOURCE:
        print("AI4I file not used: process records are the synthetic fallback (source 'synthetic')")
    print(f"source {report['source']}, {report['records']} records, one every {report['step_seconds']} s")
    for name, info in report["tables"].items():
        print(f"{name:<20} {info['rows']:>9}")
    print(f"checksum {report['checksum']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
