"""Checks the operations layer without a database: staff and roster, repairs, decisions, downtime and output."""
from __future__ import annotations

import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from conftest import read_csv
from downtime_plan import allocate, maintenance_downtime, seeded_stops
from hourly_production import IDEAL_UNITS_PER_HOUR, hour_output, machine_hours
from maintenance_history import REPAIR_BASE_MINUTES, primary_mode, repair_minutes
from people import CREWS, Roster, build_staff, person_name
from plant_names import is_syllable_word
from shift_calendar import break_minutes_in_hour, shift_of, shifts_between
from work_order_decisions import OPEN_WINDOW, decide, decide_all

UTC = timezone.utc
START = datetime(2026, 1, 1, tzinfo=UTC)
SITES = [("SITE-1", "Nogo Plant"), ("SITE-2", "Cezoul Plant")]


@pytest.fixture(scope="module")
def staff():
    return build_staff(random.Random("42:people"), SITES, START, START + timedelta(days=28))


def test_shift_calendar_covers_the_day_and_dates_night_shifts_by_their_start():
    assert shift_of(datetime(2026, 1, 5, 6, 0)) == (datetime(2026, 1, 5).date(), "early")
    assert shift_of(datetime(2026, 1, 5, 21, 59)) == (datetime(2026, 1, 5).date(), "late")
    assert shift_of(datetime(2026, 1, 6, 3, 0)) == (datetime(2026, 1, 5).date(), "night")
    assert sum(60 - break_minutes_in_hour(h) for h in range(24)) == 3 * 450
    starts = [s[2] for s in shifts_between(START, START + timedelta(days=1))]
    assert len(starts) == 4 and starts[0] == START - timedelta(hours=2)


def test_people_have_generated_names_only(staff, fallback_dir):
    for rows in (staff["people"][1], [tuple(r.values()) for r in read_csv(fallback_dir / "people.csv")]):
        names = [row[1] for row in rows]
        assert len(set(names)) == len(names)
        for name in names:
            given, family = name.split(" ")
            assert is_syllable_word(given) and is_syllable_word(family), name
        assert {row[5] for row in rows} == {"true"}
    assert is_syllable_word(person_name(random.Random(1)).split(" ")[1])


def test_every_shift_has_a_lead_and_technicians_of_one_crew(staff):
    people = {p[0]: p for p in staff["people"][1]}
    per_shift = {}
    for site_id, day, code, crew, person_id, role, _ in staff["shift_roster"][1]:
        per_shift.setdefault((site_id, day, code), []).append((crew, role, people[person_id][3]))
    assert len(per_shift) == len(SITES) * 30 * 3
    for (site_id, day, _), members in per_shift.items():
        assert len({crew for crew, _, _ in members}) == 1
        assert Counter(role for _, role, _ in members)["shift_lead"] == 1
        assert {home for _, _, home in members} == {site_id}
    for site_id, day in {(k[0], k[1]) for k in per_shift}:
        assert len({per_shift[(site_id, day, c)][0][0] for c in ("early", "late", "night")}) == 3
    assignments = staff["site_assignments"][1]
    assert {a[2] for a in assignments} == {"home", "support"} and len(CREWS) == 4
    assert all(people[a[0]][2] == "technician" for a in assignments if a[2] == "support")


def test_repair_rule_uses_the_longest_mode_and_stays_below_record_spacing():
    assert primary_mode(("TWF", "HDF")) == "HDF" and primary_mode(("RNF",)) == "RNF"
    rng = random.Random(3)
    for mode, base in REPAIR_BASE_MINUTES.items():
        minutes = [repair_minutes(rng, (mode,)) for _ in range(200)]
        assert 0.8 * base <= min(minutes) and max(minutes) <= 1.25 * base + 1 < 120


def proposal(number, hours_before_end, risk="0.950", priority="high"):
    return {"work_order_id": f"WO-P-{number:04d}", "asset_id": "MC-001", "kind": "tool_change",
            "priority": priority, "created_at": START + timedelta(days=28, hours=-hours_before_end),
            "max_risk": Decimal(risk)}


def test_decisions_are_seeded_per_order_and_keep_recent_proposals_open(staff):
    roster = Roster(staff["shift_roster"][1])
    as_of = START + timedelta(days=28)
    proposals = [proposal(n, hours) for n, hours in enumerate(range(1, 600, 7))]
    first = decide_all(proposals, as_of, 42, {"MC-001": "SITE-1"}, roster)
    again = decide_all(list(reversed(proposals)), as_of, 42, {"MC-001": "SITE-1"}, roster)
    assert first == again and first["decisions"]
    assert decide_all(proposals, as_of, 7, {"MC-001": "SITE-1"}, roster) != first
    decided = {d[1] for d in first["decisions"]}
    for item in proposals:
        if item["created_at"] > as_of - OPEN_WINDOW:
            assert item["work_order_id"] not in decided
    on_duty = {(r[0], r[1], r[2], r[4]) for r in staff["shift_roster"][1]}
    for decision_id, order_id, decision, person, decided_at, lead, note, _ in first["decisions"]:
        assert decided_at <= as_of and lead >= 0
        day, code = shift_of(decided_at)
        assert ("SITE-1", day.isoformat(), code, person) in on_duty
    for event in first["events"]:
        assert event[5] <= as_of and event[6] > 0
    statuses = Counter(u[0] for u in first["updates"])
    assert set(statuses) <= {"approved", "rejected", "completed"} and statuses["completed"]
    assert decide(proposal(1, 1), as_of, 42, "SITE-1", roster) is None


def test_overlapping_downtime_goes_to_the_most_severe_reason_and_never_into_breaks():
    first = datetime(2026, 1, 1, 9, tzinfo=UTC)
    events = [("DT-idle", "MC-001", "idle", None, first, first + timedelta(minutes=120), "no material", None, None,
               "s"),
              ("DT-fail", "MC-001", "failure", "HDF", first + timedelta(minutes=30), first + timedelta(minutes=90),
               "HDF failure", "EV-1", "rec-1", "s")]
    per_hour = allocate(events, first, 3)
    assert per_hour[0] == Counter({0: 30, 1: 30})
    # 10:00 is the early shift's break hour: its first 30 minutes are not planned time.
    assert per_hour[1] == Counter({0: 30}) and per_hour[2] == Counter()


def test_maintenance_downtime_classifies_repairs_as_failures():
    moment = START + timedelta(hours=5)
    rows = maintenance_downtime([
        {"event_id": "EV-1", "asset_id": "MC-001", "action": "repair_hdf", "started_at": moment,
         "downtime_minutes": 80, "failure_record_id": "rec-1", "modes": ["HDF", "TWF"]},
        {"event_id": "EV-2", "asset_id": "MC-001", "action": "inspection", "started_at": moment,
         "downtime_minutes": 0, "failure_record_id": None, "modes": []},
        {"event_id": "EV-3", "asset_id": "MC-001", "action": "sensor_calibration", "started_at": moment,
         "downtime_minutes": 50, "failure_record_id": None, "modes": []}])
    assert [(r[2], r[3], r[7], r[8]) for r in rows] == [("failure", "HDF", "EV-1", "rec-1"),
                                                         ("planned_maintenance", None, "EV-3", None)]
    assert rows[0][5] - rows[0][4] == timedelta(minutes=80)


def test_seeded_stops_are_deterministic_and_carry_a_cause():
    end = START + timedelta(days=7)
    first = seeded_stops(random.Random("42:stops:MC-001"), "MC-001", START, end)
    assert first == seeded_stops(random.Random("42:stops:MC-001"), "MC-001", START, end)
    assert first and all(r[2] in ("changeover", "idle") and r[6] and START <= r[4] < r[5] for r in first)


def test_hourly_output_respects_ideal_rate_and_quality_bounds():
    rng = random.Random(5)
    for machine_type in IDEAL_UNITS_PER_HOUR:
        for run in (0, 13, 30, 60):
            for worn in (False, True):
                produced, rejected, scrapped = hour_output(rng, machine_type, "night", run, worn, worn)
                assert produced * 60 <= run * IDEAL_UNITS_PER_HOUR[machine_type]
                assert 0 <= scrapped <= rejected <= produced


def test_machine_hours_run_time_is_planned_minus_downtime():
    first = datetime(2026, 1, 1, tzinfo=UTC)
    machine = {"asset_id": "MC-001", "machine_type": "L", "record_times": [first + timedelta(hours=1)],
               "tool_wear": [210.0], "failure_times": [first + timedelta(hours=3)]}
    per_hour = [Counter({0: 20}) if hour == 2 else Counter() for hour in range(24)]
    rows = machine_hours(random.Random(1), machine, first, 24, per_hour)
    assert len(rows) == 24 and [r[3] for r in rows[:6]] == ["night"] * 6
    assert rows[2][4:7] == (30, 20, 10)  # 02:00 holds the night break
    assert all(r[6] == r[4] - r[5] for r in rows)
