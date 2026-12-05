"""Builds the fictional plant: sites, production lines, machines of type L/M/H and their sensors."""
from __future__ import annotations

import random
from datetime import date, timedelta

from plant_names import site_name

SITE_COLUMNS = ("site_id", "name", "country", "timezone", "source")
LINE_COLUMNS = ("line_id", "site_id", "name", "process", "source")
ASSET_COLUMNS = ("asset_id", "line_id", "name", "asset_class", "machine_type", "commissioned_on", "source")
SENSOR_COLUMNS = ("sensor_id", "asset_id", "quantity", "unit", "source")

# Three sites with 3, 3 and 2 lines; 30 machines in the 60/30/10 product mix of the process records.
SITE_SETUP = (("DE", "Europe/Berlin", 3), ("CH", "Europe/Zurich", 3), ("AT", "Europe/Vienna", 2))
LINE_PROCESSES = ("milling", "turning", "drilling")
MACHINES_PER_TYPE = {"L": 18, "M": 9, "H": 3}
# Sensor quantities in the order measurement ids use; the code is the sensor id suffix.
SENSOR_KINDS = (
    ("air_temperature", "K", "AT"),
    ("process_temperature", "K", "PT"),
    ("rotational_speed", "rpm", "RS"),
    ("torque", "Nm", "TQ"),
    ("tool_wear", "min", "TW"),
)
SOURCE = "synthetic"


def sensor_id(asset_id: str, code: str) -> str:
    return f"{asset_id}-{code}"


def build_sites(rng: random.Random) -> list:
    names = set()
    sites = []
    for number, (country, timezone, _) in enumerate(SITE_SETUP, start=1):
        name = site_name(rng)
        while name in names:
            name = site_name(rng)
        names.add(name)
        sites.append((f"SITE-{number}", name, country, timezone, SOURCE))
    return sites


def build_lines(sites: list) -> list:
    lines = []
    for site, (_, _, line_count) in zip(sites, SITE_SETUP):
        for number in range(1, line_count + 1):
            line_id = f"{site[0]}-L{number}"
            process = LINE_PROCESSES[(number - 1) % len(LINE_PROCESSES)]
            lines.append((line_id, site[0], f"{site[1]} {process} line {number}", process, SOURCE))
    return lines


def build_assets(rng: random.Random, lines: list) -> list:
    """Machines MC-001..MC-030; types are shuffled with the seed, then dealt over lines in turn."""
    types = [t for t, count in MACHINES_PER_TYPE.items() for _ in range(count)]
    rng.shuffle(types)
    assets = []
    for number, machine_type in enumerate(types, start=1):
        line = lines[(number - 1) % len(lines)]
        commissioned = date(2018, 1, 1) + timedelta(days=rng.randrange(0, 6 * 365))
        asset_id = f"MC-{number:03d}"
        name = f"{line[3].capitalize()} machine {asset_id} ({machine_type})"
        assets.append((asset_id, line[0], name, f"{line[3]}_machine", machine_type, commissioned.isoformat(),
                       SOURCE))
    return assets


def build_sensors(assets: list) -> list:
    return [(sensor_id(asset[0], code), asset[0], quantity, unit, SOURCE)
            for asset in assets for quantity, unit, code in SENSOR_KINDS]


def build_plant(rng: random.Random) -> dict:
    """Returns {table name: (columns, rows)} for sites, lines, assets and sensors."""
    sites = build_sites(rng)
    lines = build_lines(sites)
    assets = build_assets(rng, lines)
    return {
        "sites": (SITE_COLUMNS, sites),
        "lines": (LINE_COLUMNS, lines),
        "assets": (ASSET_COLUMNS, assets),
        "sensors": (SENSOR_COLUMNS, build_sensors(assets)),
    }
