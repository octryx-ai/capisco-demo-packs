"""Turns run time into produced, rejected and scrapped units per machine and hour (synthetic, seeded).

Output follows the machine's own records: a worn tool slows the machine and raises rejects, and so does a
failure within the next two hours.
"""
from __future__ import annotations

import bisect
import math
import random
from datetime import timedelta

from shift_calendar import break_minutes_in_hour, shift_of

PRODUCTION_COLUMNS = ("asset_id", "hour_start", "shift_date", "shift_code", "planned_minutes", "downtime_minutes",
                      "run_minutes", "ideal_units_per_hour", "produced_units", "rejected_units", "scrapped_units",
                      "source")
IDEAL_UNITS_PER_HOUR = {"L": 48, "M": 36, "H": 24}
BASE_REJECT_RATE = {"L": 0.030, "M": 0.020, "H": 0.012}
PERFORMANCE_RANGE = (0.86, 0.97)
# Night shifts run slightly slower.
SHIFT_PERFORMANCE = {"early": 1.0, "late": 1.0, "night": 0.96}
WORN_TOOL_MINUTES = 200
WORN_TOOL_SLOWDOWN = 0.93
WORN_TOOL_REJECTS = 2.0
FAILURE_REJECTS = 3.0
FAILURE_LOOKAHEAD = timedelta(hours=2)
SOURCE = "synthetic"


def hour_output(rng: random.Random, machine_type: str, shift_code: str, run_minutes: int, worn: bool,
                failure_near: bool) -> tuple:
    """Returns (produced, rejected, scrapped); always draws three numbers so the stream stays aligned."""
    performance = rng.uniform(*PERFORMANCE_RANGE) * (WORN_TOOL_SLOWDOWN if worn else 1.0)
    performance *= SHIFT_PERFORMANCE[shift_code]
    spread, scrap_share = rng.uniform(0.5, 1.5), rng.uniform(0.3, 0.6)
    produced = math.floor(run_minutes * IDEAL_UNITS_PER_HOUR[machine_type] * performance / 60)
    rate = BASE_REJECT_RATE[machine_type] * spread
    rate *= (WORN_TOOL_REJECTS if worn else 1.0) * (FAILURE_REJECTS if failure_near else 1.0)
    rejected = min(produced, round(produced * rate))
    return produced, rejected, round(rejected * scrap_share)


def last_tool_wear(times: list, wears: list, moment):
    """Tool wear of the last record at or before the moment, or None before the first record."""
    position = bisect.bisect_right(times, moment)
    return wears[position - 1] if position else None


def machine_hours(rng: random.Random, machine: dict, first, hours: int, per_hour_downtime: list) -> list:
    """machine has asset_id, machine_type, record_times, tool_wear (parallel, sorted) and failure_times (sorted)."""
    rows = []
    for hour in range(hours):
        hour_start = first + timedelta(hours=hour)
        planned = 60 - break_minutes_in_hour(hour_start.hour)
        downtime = sum(per_hour_downtime[hour].values())
        run = planned - downtime
        wear = last_tool_wear(machine["record_times"], machine["tool_wear"], hour_start + timedelta(hours=1))
        position = bisect.bisect_left(machine["failure_times"], hour_start)
        failure_near = (position < len(machine["failure_times"])
                        and machine["failure_times"][position] < hour_start + FAILURE_LOOKAHEAD)
        shift_date, shift_code = shift_of(hour_start)
        produced, rejected, scrapped = hour_output(rng, machine["machine_type"], shift_code, run,
                                                   wear is not None and wear >= WORN_TOOL_MINUTES, failure_near)
        rows.append((machine["asset_id"], hour_start, shift_date, shift_code, planned, downtime, run,
                     IDEAL_UNITS_PER_HOUR[machine["machine_type"]], produced, rejected, scrapped, SOURCE))
    return rows
