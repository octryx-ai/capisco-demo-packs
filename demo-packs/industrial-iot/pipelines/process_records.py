"""Common shape of one process record (AI4I row or synthetic fallback row) and its CSV form."""
from __future__ import annotations

import csv
from collections import namedtuple
from pathlib import Path

FAILURE_MODES = ("TWF", "HDF", "PWF", "OSF", "RNF")
PROCESS_COLUMNS = ("record_no", "record_id", "product_type", "air_temp_k", "process_temp_k", "speed_rpm",
                   "torque_nm", "tool_wear_min", "machine_failure", "failure_modes")
# Value fields in the order of synthetic_plant.SENSOR_KINDS.
VALUE_FIELDS = ("air_temp_k", "process_temp_k", "speed_rpm", "torque_nm", "tool_wear_min")

ProcessRecord = namedtuple("ProcessRecord", PROCESS_COLUMNS)


def record_id(prefix: str, record_no: int) -> str:
    return f"{prefix}-{record_no:07d}"


def to_row(record: ProcessRecord) -> tuple:
    return record[:-2] + (int(record.machine_failure), ";".join(record.failure_modes))


def write_csv(records: list, path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(PROCESS_COLUMNS)
        writer.writerows(to_row(r) for r in records)


def read_csv(path: Path) -> list:
    """Reads a process_records.csv written by write_csv."""
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return [ProcessRecord(
            record_no=int(row["record_no"]), record_id=row["record_id"], product_type=row["product_type"],
            air_temp_k=float(row["air_temp_k"]), process_temp_k=float(row["process_temp_k"]),
            speed_rpm=float(row["speed_rpm"]), torque_nm=float(row["torque_nm"]),
            tool_wear_min=float(row["tool_wear_min"]), machine_failure=row["machine_failure"] == "1",
            failure_modes=tuple(m for m in row["failure_modes"].split(";") if m),
        ) for row in reader]


def values(record: ProcessRecord) -> tuple:
    return tuple(getattr(record, field) for field in VALUE_FIELDS)
