"""Builds the fictional maintenance staff: crews of technicians and shift leads per site, and the shift roster.

Every name is two syllable words from plant_names.SYLLABLES, so no generated person is a real one.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from plant_names import syllable_word
from shift_calendar import SHIFTS, shift_of

PEOPLE_COLUMNS = ("person_id", "name", "role", "site_id", "crew", "is_fictional", "source")
ASSIGNMENT_COLUMNS = ("person_id", "site_id", "assignment", "valid_from", "source")
ROSTER_COLUMNS = ("site_id", "shift_date", "shift_code", "crew", "person_id", "role", "source")
# Four crews rotate over three shifts, so each day one crew is off: crew (day + shift + 1) mod 4 works.
CREWS = ("A", "B", "C", "D")
TECHNICIANS_PER_CREW = (2, 3)
SOURCE = "synthetic"


def person_name(rng: random.Random) -> str:
    """A given name of two syllables and a family name of three, e.g. 'Kevar Halrosno'."""
    return f"{syllable_word(rng, 2, 2)} {syllable_word(rng, 3, 3)}"


def build_people(rng: random.Random, sites: list) -> list:
    """One shift lead and two or three technicians per crew and site; names are unique."""
    names, people = set(), []
    for site in sites:
        for crew in CREWS:
            roles = ["shift_lead"] + ["technician"] * rng.choice(TECHNICIANS_PER_CREW)
            for role in roles:
                name = person_name(rng)
                while name in names:
                    name = person_name(rng)
                names.add(name)
                people.append((f"PER-{len(people) + 1:03d}", name, role, site[0], crew, "true", SOURCE))
    return people


def build_assignments(rng: random.Random, people: list, sites: list, start: datetime) -> list:
    """Each person works at the home site; the first technician of each site also supports the next site."""
    site_ids = [s[0] for s in sites]
    rows = []
    for person in people:
        since = (start - timedelta(days=rng.randrange(60, 1500))).date().isoformat()
        rows.append((person[0], person[3], "home", since, SOURCE))
    for index, site_id in enumerate(site_ids):
        helper = next(p for p in people if p[3] == site_id and p[2] == "technician")
        since = (start - timedelta(days=rng.randrange(10, 60))).date().isoformat()
        rows.append((helper[0], site_ids[(index + 1) % len(site_ids)], "support", since, SOURCE))
    return rows


def working_crew(day_index: int, shift_index: int) -> str:
    return CREWS[(day_index + shift_index + 1) % len(CREWS)]


def build_roster(people: list, sites: list, start: datetime, end: datetime) -> list:
    """One row per person on duty, for every shift from the night before `start` up to `end`."""
    first_day = start.date() - timedelta(days=1)
    rows = []
    for site in sites:
        crew_members = {crew: [p for p in people if p[3] == site[0] and p[4] == crew] for crew in CREWS}
        day = first_day
        while day <= end.date():
            day_index = (day - start.date()).days
            for shift_index, (code, _, _) in enumerate(SHIFTS):
                crew = working_crew(day_index, shift_index)
                for person in crew_members[crew]:
                    rows.append((site[0], day.isoformat(), code, crew, person[0], person[2], SOURCE))
            day += timedelta(days=1)
    return rows


def build_staff(rng: random.Random, sites: list, start: datetime, end: datetime) -> dict:
    """Returns {table name: (columns, rows)} for people, site_assignments and shift_roster."""
    people = build_people(rng, sites)
    return {
        "people": (PEOPLE_COLUMNS, people),
        "site_assignments": (ASSIGNMENT_COLUMNS, build_assignments(rng, people, sites, start)),
        "shift_roster": (ROSTER_COLUMNS, build_roster(people, sites, start, end)),
    }


class Roster:
    """Answers who is on duty at a site at a moment; rows are shift_roster rows from CSV or the database."""

    def __init__(self, rows):
        self._duty = {}
        for site_id, shift_date, shift_code, crew, person_id, role, *_ in rows:
            key = (site_id, str(shift_date)[:10], shift_code)
            entry = self._duty.setdefault(key, {"crew": crew, "shift_lead": [], "technician": []})
            entry[role].append(person_id)

    def on_duty(self, site_id: str, moment: datetime) -> dict:
        """{'crew', 'shift_lead': [...], 'technician': [...]} for the shift containing the moment."""
        shift_date, code = shift_of(moment)
        key = (site_id, shift_date.isoformat(), code)
        if key not in self._duty:
            raise KeyError(f"no roster for {site_id} on {shift_date} {code}")
        return self._duty[key]

    def technician(self, rng: random.Random, site_id: str, moment: datetime) -> tuple:
        """Picks an on-duty technician; returns (person_id, crew code)."""
        duty = self.on_duty(site_id, moment)
        return rng.choice(sorted(duty["technician"])), f"{site_id}-{duty['crew']}"
