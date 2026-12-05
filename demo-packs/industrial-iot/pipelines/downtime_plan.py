"""Builds downtime events with their causes and splits them into minutes per machine and clock hour.

Failures and maintenance come from maintenance_events; changeovers and idle stops are seeded and synthetic.
"""
from __future__ import annotations

import random
from collections import Counter
from datetime import timedelta

from maintenance_history import primary_mode
from shift_calendar import break_minutes_in_hour, shifts_between
from stable_ids import stable_id

DOWNTIME_COLUMNS = ("downtime_event_id", "asset_id", "reason", "failure_mode", "started_at", "ended_at", "cause",
                    "maintenance_event_id", "failure_record_id", "source")
HOURLY_DOWNTIME_COLUMNS = ("asset_id", "hour_start", "downtime_event_id", "reason", "failure_mode", "minutes")
# When events overlap, each minute goes to the most severe reason; breaks are never downtime.
PRIORITY = {"idle": 1, "changeover": 2, "planned_maintenance": 3, "failure": 4}
# (chance per machine and shift, shortest and longest minutes, latest start in minutes after the shift start)
CHANGEOVER = (0.30, 15, 40, 60)
IDLE = (0.07, 20, 90, 420)
IDLE_CAUSES = ("no material", "no operator", "upstream line stop")
SOURCE = "synthetic"


def maintenance_downtime(events: list) -> list:
    """events are dicts with event_id, asset_id, action, started_at, downtime_minutes, failure_record_id, modes.

    A repair (event with a failure record) is reason 'failure' with the record's primary mode; any other
    work with downtime is 'planned_maintenance'.
    """
    rows = []
    for event in events:
        if event["downtime_minutes"] <= 0:
            continue
        ended = event["started_at"] + timedelta(minutes=event["downtime_minutes"])
        if event["failure_record_id"]:
            mode = primary_mode(event["modes"])
            reason, cause = "failure", f"{mode} failure on record {event['failure_record_id']}: {event['action']}"
        else:
            mode, reason, cause = None, "planned_maintenance", event["action"].replace("_", " ")
        rows.append((stable_id("DT", event["event_id"]), event["asset_id"], reason, mode, event["started_at"],
                     ended, cause, event["event_id"], event["failure_record_id"], SOURCE))
    return rows


def seeded_stops(rng: random.Random, asset_id: str, first, last) -> list:
    """Changeovers near the start of a shift and occasional idle stops, for every shift starting in [first, last)."""
    rows = []
    for _, _, begin in shifts_between(first, last):
        for reason, (chance, shortest, longest, latest) in (("changeover", CHANGEOVER), ("idle", IDLE)):
            happens = rng.random() < chance
            offset, minutes = rng.randint(0, latest), rng.randint(shortest, longest)
            cause = "batch changeover" if reason == "changeover" else rng.choice(IDLE_CAUSES)
            if not happens or begin < first:
                continue
            started = begin + timedelta(minutes=offset)
            rows.append((stable_id("DT", asset_id, reason, started.isoformat()), asset_id, reason, None, started,
                         started + timedelta(minutes=minutes), cause, None, None, SOURCE))
    return rows


def minute_index(first, moment) -> int:
    return round((moment - first).total_seconds() / 60)


def allocate(events: list, first, hours: int) -> list:
    """Returns one Counter {event index: planned minutes} per hour for one machine's events."""
    grid = [-1] * (hours * 60)
    ordered = sorted(range(len(events)), key=lambda i: PRIORITY[events[i][2]])
    for index in ordered:
        start = max(0, minute_index(first, events[index][4]))
        stop = min(len(grid), minute_index(first, events[index][5]))
        if stop > start:
            grid[start:stop] = [index] * (stop - start)
    per_hour = []
    for hour in range(hours):
        breaks = break_minutes_in_hour((first + timedelta(hours=hour)).hour)
        cells = grid[hour * 60 + breaks:(hour + 1) * 60]
        per_hour.append(Counter(cell for cell in cells if cell >= 0))
    return per_hour


def hourly_rows(asset_id: str, events: list, per_hour: list, first) -> list:
    rows = []
    for hour, counts in enumerate(per_hour):
        hour_start = first + timedelta(hours=hour)
        for index in sorted(counts, key=lambda i: events[i][0]):
            event = events[index]
            rows.append((asset_id, hour_start, event[0], event[2], event[3], counts[index]))
    return rows
