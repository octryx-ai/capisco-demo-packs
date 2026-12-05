"""Finds the owner's AI4I 2020 file, checks licence gate and sha256, and reads its rows as process records.

The file is never copied into the repository; its location comes from AI4I_CSV or sources.yaml.
"""
from __future__ import annotations

import csv
import hashlib
import os
from pathlib import Path

from license_gate import SOURCES_FILE, load_sources, require_verified
from process_records import FAILURE_MODES, ProcessRecord, record_id

DATASET_ID = "ai4i-2020"
REPO_ROOT = Path(__file__).resolve().parents[3]
RECORD_PREFIX = "ai4i"
EXPECTED_HEADER = ("UDI", "Product ID", "Type", "Air temperature [K]", "Process temperature [K]",
                   "Rotational speed [rpm]", "Torque [Nm]", "Tool wear [min]", "Machine failure",
                   "TWF", "HDF", "PWF", "OSF", "RNF")


class ChecksumMismatch(Exception):
    """Raised when the local file's sha256 differs from the one recorded in sources.yaml."""


def dataset_entry(sources_path: Path = SOURCES_FILE) -> dict:
    return load_sources(sources_path)[DATASET_ID]


def local_path(entry: dict) -> Path:
    """AI4I_CSV (or the entry's local_path_env) if set, otherwise local_path_default from the repository root."""
    configured = os.environ.get(entry.get("local_path_env", "AI4I_CSV"), "").strip()
    if configured:
        return Path(configured).expanduser()
    default = Path(entry["local_path_default"]).expanduser()
    return default if default.is_absolute() else (REPO_ROOT / default).resolve()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_checksum(path: Path, entry: dict) -> str:
    actual = file_sha256(path)
    if actual != entry["sha256"]:
        raise ChecksumMismatch(
            f"{path}: sha256 {actual} differs from {entry['sha256']} recorded for {entry['id']} in "
            f"sources.yaml. Refusing to use it; download the file again from {entry['source']}.")
    return actual


def open_verified(path=None, sources_path: Path = SOURCES_FILE) -> tuple:
    """Returns (path, sha256) after the licence gate and checksum check; raises if either fails."""
    entry = require_verified(DATASET_ID, sources_path)
    path = Path(path) if path else local_path(entry)
    if not path.is_file():
        raise FileNotFoundError(f"{DATASET_ID} file not found at {path} (set {entry['local_path_env']})")
    return path, verify_checksum(path, entry)


def available(sources_path: Path = SOURCES_FILE) -> bool:
    """True if the file exists at its configured location; says nothing about licence or checksum."""
    return local_path(dataset_entry(sources_path)).is_file()


def read_records(path: Path, limit=None) -> list:
    """Reads AI4I rows in UDI order; callers must have passed open_verified first."""
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle)
        header = tuple(next(reader))
        if header != EXPECTED_HEADER:
            raise ValueError(f"{path}: unexpected header {header}")
        records = [parse_row(row) for row in reader if row]
    records.sort(key=lambda r: r.record_no)
    return records[:limit] if limit else records


def parse_row(row: list) -> ProcessRecord:
    udi = int(row[0])
    if row[2] not in ("L", "M", "H"):
        raise ValueError(f"UDI {udi}: unknown type {row[2]!r}")
    return ProcessRecord(
        record_no=udi, record_id=record_id(RECORD_PREFIX, udi), product_type=row[2],
        air_temp_k=float(row[3]), process_temp_k=float(row[4]), speed_rpm=float(row[5]),
        torque_nm=float(row[6]), tool_wear_min=float(row[7]), machine_failure=row[8] == "1",
        failure_modes=tuple(mode for mode, flag in zip(FAILURE_MODES, row[9:14]) if flag == "1"),
    )
