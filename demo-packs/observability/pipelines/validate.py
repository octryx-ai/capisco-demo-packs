"""Prints the rows per OpenTelemetry table and tenant, and fails when a table is empty or a row has no tenant.

    python pipelines/validate.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from load import TABLES, call, wait  # noqa: E402


def counts() -> dict:
    out = {}
    for table in TABLES:
        rows = call(f"SELECT TenantId, count() FROM otel.{table} GROUP BY TenantId ORDER BY TenantId FORMAT TSV")
        out[table] = dict((line.split("\t")[0], int(line.split("\t")[1])) for line in rows.strip().splitlines())
    return out


def main() -> None:
    wait()
    problems = []
    for table, per_tenant in counts().items():
        print(f"{table:22} " + "  ".join(f"{tenant or '(none)'}={n}" for tenant, n in per_tenant.items()))
        if not per_tenant:
            problems.append(f"{table} is empty")
        if "" in per_tenant:
            problems.append(f"{table} has {per_tenant['']} rows without a tenant")
    if problems:
        raise SystemExit("; ".join(problems))


if __name__ == "__main__":
    main()
