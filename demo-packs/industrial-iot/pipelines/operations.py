"""Builds the operations layer after the rules ran: decision history, downtime events and hourly production.

Usage: python3 pipelines/operations.py --seed 42
Rerunning resets rule-made work orders to 'proposed' first, so the result depends only on the data and the seed.
"""
from __future__ import annotations

import argparse
import random
import sys
from collections import Counter
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from db_connection import connect  # noqa: E402
from downtime_plan import (DOWNTIME_COLUMNS, HOURLY_DOWNTIME_COLUMNS, allocate, hourly_rows,  # noqa: E402
                           maintenance_downtime, seeded_stops)
from hourly_production import PRODUCTION_COLUMNS, machine_hours  # noqa: E402
from maintenance_history import MAINTENANCE_COLUMNS  # noqa: E402
from people import Roster  # noqa: E402
from work_order_decisions import DECISION_COLUMNS, decide_all  # noqa: E402

OPERATIONS_TABLES = ("hourly_downtime", "production_hours", "downtime_events", "work_order_decisions")


def clear_operations(cursor) -> None:
    """Removes everything this step wrote and puts rule-made work orders back to 'proposed'."""
    cursor.execute("TRUNCATE " + ", ".join(f"industrial.{t}" for t in OPERATIONS_TABLES))
    cursor.execute("DELETE FROM industrial.maintenance_events WHERE work_order_id IN "
                   "(SELECT work_order_id FROM industrial.work_orders WHERE origin = 'rule')")
    cursor.execute("UPDATE industrial.work_orders SET status = 'proposed', approved_by = NULL, completed_at = NULL "
                   "WHERE origin = 'rule'")


def copy_rows(cursor, table: str, columns: tuple, rows) -> None:
    with cursor.copy(f"COPY industrial.{table} ({', '.join(columns)}) FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)


def time_axis(cursor) -> tuple:
    """(first hour, number of hours, as_of): whole clock hours from the first record to the hour of the last."""
    cursor.execute("SELECT min(event_time), max(event_time) FROM industrial.asset_mapping")
    first_event, as_of = cursor.fetchone()
    if first_event is None:
        raise SystemExit("no records loaded; run load, features and rules first")
    first = first_event.replace(minute=0, second=0, microsecond=0)
    last = as_of.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    return first, int((last - first).total_seconds() // 3600), as_of


def read_machines(cursor) -> dict:
    cursor.execute("SELECT a.asset_id, a.machine_type, l.site_id FROM industrial.assets a "
                   "JOIN industrial.lines l USING (line_id) ORDER BY a.asset_id")
    machines = {asset_id: {"asset_id": asset_id, "machine_type": machine_type, "site_id": site_id,
                           "record_times": [], "tool_wear": [], "failure_times": []}
                for asset_id, machine_type, site_id in cursor.fetchall()}
    cursor.execute("SELECT asset_id, event_time, tool_wear_min FROM industrial.asset_features "
                   "ORDER BY asset_id, event_time")
    for asset_id, moment, wear in cursor.fetchall():
        machines[asset_id]["record_times"].append(moment)
        machines[asset_id]["tool_wear"].append(wear)
    cursor.execute("SELECT DISTINCT asset_id, event_time FROM industrial.failures ORDER BY asset_id, event_time")
    for asset_id, moment in cursor.fetchall():
        machines[asset_id]["failure_times"].append(moment)
    return machines


def build_decisions(cursor, seed: int, as_of, machines: dict) -> dict:
    cursor.execute("SELECT site_id, shift_date, shift_code, crew, person_id, role FROM industrial.shift_roster")
    roster = Roster(cursor.fetchall())
    cursor.execute("SELECT w.work_order_id, w.asset_id, w.kind, w.priority, w.created_at, a.max_risk "
                   "FROM industrial.work_orders w JOIN industrial.alerts a USING (alert_id) "
                   "WHERE w.origin = 'rule' ORDER BY w.work_order_id")
    keys = ("work_order_id", "asset_id", "kind", "priority", "created_at", "max_risk")
    proposals = [dict(zip(keys, row)) for row in cursor.fetchall()]
    site_of = {asset_id: machine["site_id"] for asset_id, machine in machines.items()}
    return decide_all(proposals, as_of, seed, site_of, roster)


def read_maintenance(cursor) -> list:
    cursor.execute("SELECT e.event_id, e.asset_id, e.action, e.started_at, e.downtime_minutes, e.failure_record_id, "
                   "ARRAY(SELECT f.failure_type FROM industrial.failures f WHERE f.record_id = e.failure_record_id "
                   "ORDER BY f.failure_type) FROM industrial.maintenance_events e ORDER BY e.event_id")
    keys = ("event_id", "asset_id", "action", "started_at", "downtime_minutes", "failure_record_id", "modes")
    return [dict(zip(keys, row)) for row in cursor.fetchall()]


def build_production(seed: int, machines: dict, maintenance: list, first, hours: int) -> dict:
    """Returns downtime events, hourly downtime and production rows for every machine."""
    end = first + timedelta(hours=hours)
    from_maintenance = maintenance_downtime(maintenance)
    result = {"downtime": [], "hourly": [], "production": []}
    for asset_id, machine in machines.items():
        events = [row for row in from_maintenance if row[1] == asset_id]
        events += seeded_stops(random.Random(f"{seed}:stops:{asset_id}"), asset_id, first, end)
        events.sort(key=lambda row: (row[4], row[0]))
        per_hour = allocate(events, first, hours)
        result["downtime"].extend(events)
        result["hourly"].extend(hourly_rows(asset_id, events, per_hour, first))
        result["production"].extend(machine_hours(random.Random(f"{seed}:production:{asset_id}"), machine, first,
                                                  hours, per_hour))
    return result


def run(seed: int) -> dict:
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("SET TIME ZONE 'UTC'")
        clear_operations(cursor)
        first, hours, as_of = time_axis(cursor)
        machines = read_machines(cursor)
        decisions = build_decisions(cursor, seed, as_of, machines)
        copy_rows(cursor, "work_order_decisions", DECISION_COLUMNS, decisions["decisions"])
        cursor.executemany("UPDATE industrial.work_orders SET status = %s, approved_by = %s, completed_at = %s "
                           "WHERE work_order_id = %s", decisions["updates"])
        copy_rows(cursor, "maintenance_events", MAINTENANCE_COLUMNS, decisions["events"])
        production = build_production(seed, machines, read_maintenance(cursor), first, hours)
        copy_rows(cursor, "downtime_events", DOWNTIME_COLUMNS, production["downtime"])
        copy_rows(cursor, "production_hours", PRODUCTION_COLUMNS, production["production"])
        copy_rows(cursor, "hourly_downtime", HOURLY_DOWNTIME_COLUMNS, production["hourly"])
    return {"as_of": as_of, "hours": hours, "decisions": Counter(d[2] for d in decisions["decisions"]),
            "executed": len(decisions["events"]), "downtime_events": Counter(d[2] for d in production["downtime"]),
            "production_hours": len(production["production"]), "hourly_downtime": len(production["hourly"])}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    summary = run(args.seed)
    print(f"as of {summary['as_of'].isoformat()}, {summary['hours']} hours per machine")
    decisions = ", ".join(f"{k}={v}" for k, v in sorted(summary["decisions"].items()))
    print(f"decisions on rule-made work orders: {decisions}; executed {summary['executed']}")
    print("downtime events: " + ", ".join(f"{k}={v}" for k, v in sorted(summary["downtime_events"].items())))
    print(f"production_hours {summary['production_hours']}, hourly_downtime {summary['hourly_downtime']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
