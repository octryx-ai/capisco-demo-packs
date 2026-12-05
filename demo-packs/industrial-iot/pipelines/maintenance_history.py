"""Builds the seeded maintenance history: scheduled inspections and calibrations, and repairs of mapped failures.

Repairs follow the declared repair rule below; everything else is independent of the failure labels.
"""
from __future__ import annotations

import math
import random
from datetime import datetime, timedelta

from record_mapping import format_time

WORK_ORDER_COLUMNS = ("work_order_id", "asset_id", "kind", "status", "priority", "origin", "alert_id",
                      "needs_approval", "approved_by", "created_at", "due_at", "completed_at", "description",
                      "source")
MAINTENANCE_COLUMNS = ("event_id", "work_order_id", "asset_id", "action", "started_at", "ended_at",
                       "downtime_minutes", "crew", "source", "technician_id", "failure_record_id")
INSPECTION_EVERY = timedelta(days=7)
# Repair rule: a record with failure modes stops its machine at the record's time for base minutes of the
# longest mode times a seeded factor in [0.8, 1.25]; the maximum (113 min) stays below a machine's record spacing.
REPAIR_BASE_MINUTES = {"HDF": 90, "PWF": 75, "OSF": 60, "RNF": 50, "TWF": 40}
REPAIR_FACTOR = (0.8, 1.25)
REPAIR_RULE = ("repair-per-failure-record/v1: every record with failure modes opens a repair work order and a "
               "maintenance event at the record's machine and time; downtime = base minutes of the longest mode "
               f"{REPAIR_BASE_MINUTES} x a seeded factor in [0.8, 1.25], rounded up")
# HDF and PWF repairs leave a follow-up check of the cooling or drive system, due five days later.
FOLLOW_UP_MODES = {"HDF": "cooling_system_check", "PWF": "drive_system_check"}
FOLLOW_UP_DUE = timedelta(days=5)
SOURCE = "synthetic"


def order(asset_id, kind, priority, created, due, description, work=None, origin="schedule") -> dict:
    """work is (action, started, minutes, downtime, failure_record_id) for executed orders, None for open ones."""
    return {"asset_id": asset_id, "kind": kind, "priority": priority, "origin": origin, "created": created,
            "due": due, "description": description, "work": work}


def scheduled_orders(rng: random.Random, asset_id: str, start: datetime, end: datetime) -> list:
    orders = []
    due = start + timedelta(hours=rng.uniform(0, 7 * 24))
    while due < end + INSPECTION_EVERY:
        work = None
        if due < end:
            work = ("inspection", due + timedelta(hours=rng.uniform(0, 4)), rng.randint(30, 90), rng.randint(0, 30),
                    None)
        orders.append(order(asset_id, "inspection", "low", due - timedelta(days=3), due, "Weekly inspection", work))
        due += INSPECTION_EVERY + timedelta(hours=rng.uniform(-12, 12))
    if rng.random() < 0.5:
        due = start + timedelta(hours=rng.uniform(0, (end - start).total_seconds() / 3600))
        minutes = rng.randint(45, 120)
        work = ("sensor_calibration", due, minutes, minutes, None)
        orders.append(order(asset_id, "calibration", "medium", due - timedelta(days=5), due,
                            "Calibrate temperature, speed and torque sensors", work))
    return orders


def primary_mode(modes) -> str:
    """The flagged mode with the longest base repair time; ties cannot occur because the bases differ."""
    return max(modes, key=lambda mode: REPAIR_BASE_MINUTES[mode])


def repair_minutes(rng: random.Random, modes) -> int:
    return math.ceil(REPAIR_BASE_MINUTES[primary_mode(modes)] * rng.uniform(*REPAIR_FACTOR))


def repair_orders(rng: random.Random, failure: tuple, end: datetime) -> list:
    """failure is (asset_id, event_time, record_id, modes); returns the repair and an optional follow-up."""
    asset_id, moment, record_id, modes = failure
    mode = primary_mode(modes)
    minutes = repair_minutes(rng, modes)
    description = f"Breakdown on record {record_id} ({', '.join(modes)}): repair {mode}"
    orders = [order(asset_id, "repair", "high", moment, moment + timedelta(hours=4), description,
                    (f"repair_{mode.lower()}", moment, minutes, minutes, record_id), origin="operator")]
    if mode in FOLLOW_UP_MODES:
        created = moment + timedelta(minutes=minutes)
        due = created + FOLLOW_UP_DUE
        started = due - timedelta(hours=rng.uniform(0, 48))
        duration = rng.randint(60, 120)
        work = None
        if started + timedelta(minutes=duration) <= end:
            work = (FOLLOW_UP_MODES[mode], started, duration, duration, None)
        orders.append(order(asset_id, "follow_up", "medium", created, due,
                            f"Follow-up after {mode} repair: {FOLLOW_UP_MODES[mode].replace('_', ' ')}", work,
                            origin="operator"))
    return orders


def open_status(item: dict, end: datetime) -> str:
    """Open orders are planned until two days before their due time, then in progress."""
    return "planned" if item["due"] - timedelta(days=2) >= end else "in_progress"


def build_maintenance(rng: random.Random, assets: list, start: datetime, end: datetime, site_of: dict,
                      roster, failures: list) -> tuple:
    """Returns (work order rows, maintenance event rows) ordered by creation time, with sequential ids.

    failures holds (asset_id, event_time, record_id, modes) per failure record in time order.
    """
    orders = []
    for asset in sorted(assets):
        orders.extend(scheduled_orders(rng, asset[0], start, end))
    for failure in failures:
        orders.extend(repair_orders(rng, failure, end))
    orders.sort(key=lambda o: (o["created"], o["asset_id"], o["kind"]))
    work_orders, events = [], []
    for number, item in enumerate(orders, start=1):
        work_order_id = f"WO-{number:05d}"
        completed = None
        status = open_status(item, end)
        if item["work"]:
            action, started, minutes, downtime, record_id = item["work"]
            finished = started + timedelta(minutes=minutes)
            technician, crew = roster.technician(rng, site_of[item["asset_id"]], started)
            events.append((f"EV-{len(events) + 1:05d}", work_order_id, item["asset_id"], action,
                           format_time(started), format_time(finished), downtime, crew, SOURCE, technician,
                           record_id))
            # A repair still running at the end of the time axis keeps its event but stays in progress.
            if finished <= end:
                completed, status = finished, "completed"
        work_orders.append((work_order_id, item["asset_id"], item["kind"], status, item["priority"],
                            item["origin"], None, "false", None, format_time(item["created"]),
                            format_time(item["due"]), format_time(completed) if completed else None,
                            item["description"], SOURCE))
    return work_orders, events
