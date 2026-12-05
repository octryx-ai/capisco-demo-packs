"""The plant's three-shift calendar: which shift a moment belongs to and which minutes are planned breaks.

The plant clock is UTC for all sites, and every shift runs every day (continuous operation).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

SHIFT_COLUMNS = ("shift_code", "name", "starts_at", "ends_at", "break_starts_at", "break_minutes",
                 "planned_minutes", "source")
# (code, name, start hour); each shift lasts 8 hours and has one 30-minute break starting 4 hours in.
SHIFTS = (("early", "Early shift", 6), ("late", "Late shift", 14), ("night", "Night shift", 22))
SHIFT_HOURS = 8
BREAK_OFFSET_HOURS = 4
BREAK_MINUTES = 30
SOURCE = "synthetic"


def shift_rows() -> list:
    rows = []
    for code, name, start in SHIFTS:
        rows.append((code, name, f"{start:02d}:00", f"{(start + SHIFT_HOURS) % 24:02d}:00",
                     f"{(start + BREAK_OFFSET_HOURS) % 24:02d}:00", BREAK_MINUTES,
                     SHIFT_HOURS * 60 - BREAK_MINUTES, SOURCE))
    return rows


def shift_of(moment: datetime) -> tuple:
    """Returns (shift_date, shift_code); a night shift belongs to the date on which it started."""
    for code, _, start in SHIFTS:
        offset = (moment.hour - start) % 24
        if offset < SHIFT_HOURS:
            shift_date = (moment - timedelta(hours=offset)).date()
            return shift_date, code
    raise AssertionError("shifts cover the whole day")


def shift_start(shift_date: date, code: str, like: datetime) -> datetime:
    """The start moment of a shift, with the same tzinfo as `like`."""
    start_hour = next(start for c, _, start in SHIFTS if c == code)
    return datetime(shift_date.year, shift_date.month, shift_date.day, start_hour, tzinfo=like.tzinfo)


def break_minutes_in_hour(hour_of_day: int) -> int:
    """Minutes 0..n-1 of this clock hour are a planned break; 0 when the hour has no break."""
    return BREAK_MINUTES if any((start + BREAK_OFFSET_HOURS) % 24 == hour_of_day for _, _, start in SHIFTS) else 0


def shifts_between(first: datetime, last: datetime) -> list:
    """Every (shift_date, shift_code, start moment) whose shift overlaps [first, last)."""
    shifts = []
    day = first.date() - timedelta(days=1)
    while True:
        for code, _, _ in SHIFTS:
            begin = shift_start(day, code, first)
            if begin >= last:
                return shifts
            if begin + timedelta(hours=SHIFT_HOURS) > first:
                shifts.append((day, code, begin))
        day += timedelta(days=1)
