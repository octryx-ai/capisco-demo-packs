"""Fallback process records in the AI4I column shape, used when the AI4I file is absent.

Each machine keeps its own cooling state and tool; failure labels follow noisy physical limits.
"""
from __future__ import annotations

import math
import random

from process_records import ProcessRecord, record_id
from record_mapping import assign_assets

RECORD_PREFIX = "syn"
PRODUCT_MIX = (("L", 6), ("M", 3), ("H", 1))
WEAR_PER_RECORD = {"L": 3, "M": 4, "H": 5}
OVERSTRAIN_LIMIT = {"L": 11000.0, "M": 12000.0, "H": 13000.0}
TOOL_LIFE_MIN = (195.0, 245.0)
TOOL_FAILURE_SHARE = 0.35
RANDOM_FAILURE_RATE = 0.001


class MachineState:
    """Cooling offset and tool of one machine between its records."""

    def __init__(self, rng: random.Random):
        self.cooling_offset = rng.gauss(0.0, 0.5)
        self.tool_wear = 0.0
        self.tool_life = rng.uniform(*TOOL_LIFE_MIN)


def product_types(rng: random.Random, count: int) -> list:
    types, weights = zip(*PRODUCT_MIX)
    return rng.choices(types, weights=weights, k=count)


def failure_modes(rng: random.Random, product_type: str, delta: float, speed: float, torque: float,
                  wear: float, tool_failed: bool) -> tuple:
    """Labels each mode with thresholds jittered per record, so the limits are blurred, not exact."""
    power = torque * speed * 2 * math.pi / 60
    modes = []
    if tool_failed:
        modes.append("TWF")
    if delta < 8.6 + rng.gauss(0, 0.1) and speed < 1380 + rng.gauss(0, 15):
        modes.append("HDF")
    if power < 3500 + rng.gauss(0, 100) or power > 9000 + rng.gauss(0, 100):
        modes.append("PWF")
    if wear * torque > OVERSTRAIN_LIMIT[product_type] * (1 + rng.gauss(0, 0.02)):
        modes.append("OSF")
    if rng.random() < RANDOM_FAILURE_RATE:
        modes.append("RNF")
    return tuple(modes)


def build_records(rng: random.Random, count: int, assets: list, records_per_day: float) -> list:
    """Returns count records in time order; each record's machine follows the declared mapping rule."""
    types = product_types(rng, count)
    asset_ids = assign_assets(types, assets)
    machines = {asset[0]: MachineState(rng) for asset in sorted(assets)}
    ambient_walk = 0.0
    records = []
    for index, (product_type, asset_id) in enumerate(zip(types, asset_ids)):
        machine = machines[asset_id]
        ambient_walk = 0.98 * ambient_walk + rng.gauss(0, 0.25)
        air = 300.0 + 1.5 * math.sin(2 * math.pi * index / records_per_day) + ambient_walk
        machine.cooling_offset = 0.97 * machine.cooling_offset + rng.gauss(0, 0.2)
        delta = 10.0 + machine.cooling_offset + rng.gauss(0, 0.35)
        torque = min(80.0, max(4.0, rng.gauss(40.0, 9.5)))
        speed = min(2900.0, max(1150.0, 1540.0 - 10.0 * (torque - 40.0) + rng.gauss(0, 70)))
        machine.tool_wear += WEAR_PER_RECORD[product_type] + rng.randint(0, 2)
        tool_failed = False
        if machine.tool_wear >= machine.tool_life:
            tool_failed = rng.random() < TOOL_FAILURE_SHARE
        air_k, process_k = round(air, 1), round(air + delta, 1)
        speed_rpm, torque_nm, wear = float(round(speed)), round(torque, 1), float(round(machine.tool_wear))
        modes = failure_modes(rng, product_type, process_k - air_k, speed_rpm, torque_nm, wear, tool_failed)
        records.append(ProcessRecord(
            record_no=index + 1, record_id=record_id(RECORD_PREFIX, index + 1), product_type=product_type,
            air_temp_k=air_k, process_temp_k=process_k, speed_rpm=speed_rpm, torque_nm=torque_nm,
            tool_wear_min=wear, machine_failure=bool(modes), failure_modes=modes))
        if machine.tool_wear >= machine.tool_life:
            machine.tool_wear = 0.0
            machine.tool_life = rng.uniform(*TOOL_LIFE_MIN)
    return records
