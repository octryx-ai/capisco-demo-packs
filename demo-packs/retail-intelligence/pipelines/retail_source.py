"""Finds the owner's Online Retail II workbook, checks licence gate and sha256, and streams its invoice lines.

The file is never copied into the repository; its location comes from ONLINE_RETAIL_XLSX or sources.yaml. Reading
uses openpyxl in read-only (streaming) mode.
"""
from __future__ import annotations

import hashlib
import os
from datetime import datetime
from pathlib import Path

from license_gate import SOURCES_FILE, load_sources, require_verified
from transactions import SOURCE_COLUMNS

DATASET_ID = "online-retail-ii"
REPO_ROOT = Path(__file__).resolve().parents[3]
SHEETS = ("Year 2009-2010", "Year 2010-2011")
# Rule sheet-overlap/v1: the first sheet repeats 1-9 Dec 2010, which the second sheet starts with; those rows of the
# first sheet are skipped so no invoice is counted twice (22,523 lines in the published file).
OVERLAP_FROM = datetime(2010, 12, 1)
OVERLAP_RULE = "sheet-overlap/v1"


class ChecksumMismatch(Exception):
    """Raised when the local file's sha256 differs from the one recorded in sources.yaml."""


def dataset_entry(sources_path: Path = SOURCES_FILE) -> dict:
    return load_sources(sources_path)[DATASET_ID]


def local_path(entry: dict) -> Path:
    """ONLINE_RETAIL_XLSX if set, otherwise local_path_default resolved against the repository root."""
    configured = os.environ.get(entry.get("local_path_env", "ONLINE_RETAIL_XLSX"), "").strip()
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


def read_rows(path: Path, stats: dict | None = None):
    """Yields source rows (SOURCE_COLUMNS order) of both sheets in file order; callers passed open_verified first."""
    import openpyxl

    stats = stats if stats is not None else {}
    stats.update(rows=0, skipped_overlap=0)
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        if tuple(workbook.sheetnames) != SHEETS:
            raise ValueError(f"{path}: unexpected sheets {workbook.sheetnames}")
        for sheet_name in SHEETS:
            rows = workbook[sheet_name].iter_rows(values_only=True)
            header = tuple(next(rows))
            if header != SOURCE_COLUMNS:
                raise ValueError(f"{path} [{sheet_name}]: unexpected header {header}")
            for row in rows:
                if row[0] is None:
                    continue
                if sheet_name == SHEETS[0] and row[4] >= OVERLAP_FROM:
                    stats["skipped_overlap"] += 1
                    continue
                stats["rows"] += 1
                yield row
    finally:
        workbook.close()
