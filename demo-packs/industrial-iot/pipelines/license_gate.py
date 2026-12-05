"""Blocks use of an external dataset until the owner has verified its licence in datasets/sources.yaml."""
from __future__ import annotations

from pathlib import Path

SOURCES_FILE = Path(__file__).resolve().parent.parent / "datasets" / "sources.yaml"


class LicenseGateClosed(Exception):
    """Raised when a dataset's licence is not marked as verified."""


def load_sources(path: Path = SOURCES_FILE) -> dict:
    import yaml

    with path.open(encoding="utf-8") as handle:
        document = yaml.safe_load(handle)
    return {entry["id"]: entry for entry in document["datasets"]}


def require_verified(dataset_id: str, path: Path = SOURCES_FILE) -> dict:
    """Returns the dataset entry if its license_status is 'verified', otherwise raises LicenseGateClosed."""
    sources = load_sources(path)
    if dataset_id not in sources:
        raise LicenseGateClosed(f"{dataset_id}: not listed in {path.name}")
    entry = sources[dataset_id]
    status = entry.get("license_status")
    if status != "verified":
        raise LicenseGateClosed(
            f"{dataset_id}: license_status is '{status}'. Read the licence at its source, record the result "
            f"in DATA-LICENSES.md and set license_status: verified in {path.name} before using it."
        )
    return entry
