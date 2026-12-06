"""Runs SQL files against the demo PostgreSQL, one transaction per file, and prints any query results.

Usage: python3 pipelines/run_sql.py pipelines/features.sql tests/validation.sql
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from db_connection import connect  # noqa: E402


def print_result(cursor) -> None:
    columns = [column.name for column in cursor.description]
    rows = cursor.fetchall()
    widths = [max([len(c)] + [len(str(r[i])) for r in rows]) for i, c in enumerate(columns)]
    print("  ".join(c.ljust(w) for c, w in zip(columns, widths)))
    for row in rows:
        print("  ".join(str(v).ljust(w) for v, w in zip(row, widths)))
    print()


def run_file(path: Path) -> None:
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(path.read_text(encoding="utf-8"))
        while True:
            if cursor.description is not None:
                print_result(cursor)
            if not cursor.nextset():
                break
    print(f"ran {path}")


def main(argv=None) -> int:
    paths = [Path(arg) for arg in (argv if argv is not None else sys.argv[1:])]
    if not paths:
        print(__doc__)
        return 2
    for path in paths:
        run_file(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
