"""generate.py writes the same files for the same seed and the counts generation.json records."""
from __future__ import annotations

import csv
import json

import pytest

import generate

# Combined sha256 of the CSV files of the quickstart (seed 42); a change here is a change of the demo data.
QUICKSTART_SHA256 = "95e7f00cf96a7c4894d48b77f9e5e6305e34bc92bcae9ba1d2c97f9887a18441"


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    out = tmp_path_factory.mktemp("bank")
    return out, generate.generate(42, "quickstart", out)


def test_checksum_and_counts(generated):
    out, meta = generated
    assert meta["sha256"] == QUICKSTART_SHA256
    assert json.loads((out / "generation.json").read_text())["counts"]["payments"] == 6732
    for table, columns in generate.TABLES.items():
        with (out / f"{table}.csv").open(newline="", encoding="utf-8") as handle:
            rows = list(csv.reader(handle))
        assert tuple(rows[0]) == columns and len(rows) - 1 == meta["counts"][table], table


def test_history_window(generated):
    _, meta = generated
    assert (meta["as_of"], meta["history_start"], meta["history_days"]) == ("2026-11-30T23:59:59Z",
                                                                           "2026-09-01T00:00:00Z", 91)
