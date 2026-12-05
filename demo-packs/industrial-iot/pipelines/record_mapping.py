"""The declared synthetic mapping that places process records on plant machines and a time axis.

AI4I does not depict this plant; RULE_STEPS below is the whole rule and is copied into generation.json.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from process_records import values
from synthetic_plant import SENSOR_KINDS, sensor_id

MAPPING_RULE = "round-robin-by-type/v1"
RULE_STEPS = (
    "Records are ordered by source row key (AI4I: UDI); this order is the time order.",
    "The k-th record of product type T (k = 0, 1, ...) goes to machine k mod n_T of the n_T machines of "
    "type T in asset_id order, so product type and machine type always agree.",
    "event_time = start + rank * step_seconds, with rank the position from step 1 and "
    "step_seconds = floor(days * 86400 / record count); every record gets a distinct time.",
    "The five values of a record become five measurements with the record's machine and event_time; "
    "its failure flags become failures at that machine and time. Values are never altered.",
)
MAPPING_COLUMNS = ("record_id", "source_dataset", "source_row_key", "product_type", "asset_id", "event_time",
                   "mapping_rule")
MEASUREMENT_COLUMNS = ("measurement_id", "sensor_id", "event_time", "value", "record_id", "source")
FAILURE_COLUMNS = ("failure_id", "asset_id", "event_time", "failure_type", "record_id", "machine_failure", "source")


def step_seconds(record_count: int, days: int) -> int:
    if record_count < 1:
        raise ValueError("need at least one record")
    return max(1, days * 86400 // record_count)


def machines_by_type(assets: list) -> dict:
    grouped = {}
    for asset in sorted(assets, key=lambda a: a[0]):
        grouped.setdefault(asset[4], []).append(asset[0])
    return grouped


def assign_assets(product_types: list, assets: list) -> list:
    """Returns the asset id for each product type in order, by rule step 2."""
    machines = machines_by_type(assets)
    seen = {}
    assigned = []
    for product_type in product_types:
        if product_type not in machines:
            raise ValueError(f"no machine of type {product_type} in the plant")
        k = seen.get(product_type, 0)
        assigned.append(machines[product_type][k % len(machines[product_type])])
        seen[product_type] = k + 1
    return assigned


def format_time(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def build_mapping(records: list, assets: list, start: datetime, step: int, source_dataset: str) -> list:
    """Returns one mapping row per record; records must already be in source row key order."""
    keys = [r.record_no for r in records]
    if keys != sorted(keys) or len(set(keys)) != len(keys):
        raise ValueError("records must have unique, ascending source row keys")
    asset_ids = assign_assets([r.product_type for r in records], assets)
    return [(r.record_id, source_dataset, r.record_no, r.product_type, asset_id,
             format_time(start + timedelta(seconds=rank * step)), MAPPING_RULE)
            for rank, (r, asset_id) in enumerate(zip(records, asset_ids))]


def measurement_rows(records: list, mapping: dict, source: str):
    """Yields measurement rows; mapping is {record_id: (asset_id, event_time)}, unmapped records are skipped."""
    for record in records:
        if record.record_id not in mapping:
            continue
        asset_id, event_time = mapping[record.record_id]
        for index, ((_, _, code), value) in enumerate(zip(SENSOR_KINDS, values(record))):
            yield (record.record_no * 10 + index, sensor_id(asset_id, code), event_time, repr(value),
                   record.record_id, source)


def failure_rows(records: list, mapping: dict, source: str):
    for record in records:
        if record.record_id not in mapping:
            continue
        asset_id, event_time = mapping[record.record_id]
        for mode in record.failure_modes:
            yield (f"{record.record_id}-{mode}", asset_id, event_time, mode, record.record_id,
                   "true" if record.machine_failure else "false", source)
