"""Creates schema servicedesk, loads the CSV files of generate.py and moves the history to now, in one transaction.

    python pipelines/load.py --data data            # history ends at the start of the current hour
    python pipelines/load.py --data data --keep-time  # history ends at the generator's AS_OF (tests)

The generator writes a fixed history (AS_OF 2026-12-01 10:00 Bangkok time) so its files and checksum never change.
A service desk lives from "now", though: open tickets count down to their targets, changes are planned for the
coming days. The loader therefore adds the same interval to every time and date, so the last ticket is as old as
it was at AS_OF. Nothing else changes. desk_rules.sql then adds sequences and the ticket rules. The tickets still open
at AS_OF are not loaded: they come in as mail (pipelines/send_mail.py).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from db_connection import connect  # noqa: E402
from generate import TABLES  # noqa: E402

# Timestamp and date columns that move with the clock.
MOVING = {
    "configuration_items": ["installed_on"],
    "problems": ["opened_at", "resolved_at"],
    "changes": ["requested_at", "approved_at", "planned_start", "planned_end", "finished_at"],
    "tickets": ["opened_at", "response_due_at", "resolve_due_at", "first_response_at", "resolved_at", "closed_at",
                "escalated_at"],
}


def load(data: Path, keep_time: bool = False) -> dict:
    meta_path = data / "generation.json"
    if not meta_path.exists():
        raise SystemExit(f"{meta_path} is missing; run `make generate` first")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    counts = {}
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute((HERE / "schema.sql").read_text(encoding="utf-8"))
        for table, columns in TABLES.items():
            with cursor.copy(f"COPY servicedesk.{table} ({', '.join(columns)}) FROM STDIN "
                             "WITH (FORMAT csv, HEADER true, NULL '')") as copy, \
                    (data / f"{table}.csv").open("rb") as handle:
                while chunk := handle.read(1 << 16):
                    copy.write(chunk)
            cursor.execute(f"SELECT count(*) FROM servicedesk.{table}")
            counts[table] = cursor.fetchone()[0]
        wrong = {t: (counts[t], n) for t, n in meta["counts"].items() if t in TABLES and counts.get(t) != n}
        if wrong:
            raise SystemExit(f"row counts differ from generation.json: {wrong}")
        # The shift is whole hours: AS_OF is on the hour, and so is the history's new end.
        cursor.execute("SELECT CASE WHEN %s THEN interval '0' ELSE date_trunc('hour', now()) - %s::timestamptz END",
                       (keep_time, meta["as_of"]))
        shift = cursor.fetchone()[0]
        for table, columns in MOVING.items():
            sets = ", ".join(f"{c} = {c} + %(shift)s" if c != "installed_on" else
                             f"{c} = ({c} + %(shift)s)::date" for c in columns)
            cursor.execute(f"UPDATE servicedesk.{table} SET {sets}", {"shift": shift})
        cursor.execute("CREATE TABLE servicedesk.generation (key text PRIMARY KEY, value text NOT NULL)")
        for key in ("seed", "profile", "as_of", "history_start", "history_days", "sha256", "source"):
            cursor.execute("INSERT INTO servicedesk.generation VALUES (%s, %s)", (key, str(meta[key])))
        cursor.execute("INSERT INTO servicedesk.generation VALUES ('shifted_by', %s), ('loaded_at', now()::text)",
                       (str(shift),))
        cursor.execute((HERE / "desk_rules.sql").read_text(encoding="utf-8"))
        connection.commit()
    counts["shifted_by"] = str(shift)
    return counts


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=HERE.parent / "data")
    parser.add_argument("--keep-time", action="store_true", help="do not move the history to now")
    args = parser.parse_args(argv)
    counts = load(args.data, args.keep_time)
    print("loaded " + ", ".join(f"{t} {n:,}" if isinstance(n, int) else f"{t} {n}" for t, n in counts.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
