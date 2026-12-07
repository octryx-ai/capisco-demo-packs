"""generate.py writes the same files for the same seed and the counts generation.json records."""
from __future__ import annotations

import csv
import json

import pytest

import generate

# Combined sha256 of the CSV files and the seed mails of the quickstart (seed 42); a change here is a change of
# the demo data.
QUICKSTART_SHA256 = "088534fb03125334e7e77e5a457c0e1c54119016b232063e073cf0ffb8566467"


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    out = tmp_path_factory.mktemp("desk")
    return out, generate.generate(42, "quickstart", out)


def test_checksum_and_counts(generated):
    out, meta = generated
    assert meta["sha256"] == QUICKSTART_SHA256
    counts = json.loads((out / "generation.json").read_text())["counts"]
    assert (counts["tickets"], counts["configuration_items"], counts["changes"], counts["problems"],
            counts["seed_mails"]) == (1980, 150, 135, 40, 54)
    for table, columns in generate.TABLES.items():
        with (out / f"{table}.csv").open(newline="", encoding="utf-8") as handle:
            rows = list(csv.reader(handle))
        assert tuple(rows[0]) == columns and len(rows) - 1 == meta["counts"][table], table


def test_history_window(generated):
    _, meta = generated
    assert (meta["as_of"], meta["history_start"], meta["history_days"]) == ("2026-12-01T03:00:00Z",
                                                                           "2026-09-02T03:00:00Z", 90)


def test_other_seed_other_data(tmp_path):
    assert generate.generate(7, "quickstart", tmp_path)["sha256"] != QUICKSTART_SHA256
