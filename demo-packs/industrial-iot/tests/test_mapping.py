"""Checks the declared synthetic mapping: every record mapped exactly once, by type, in time order."""
from __future__ import annotations

import random
from collections import Counter, defaultdict
from datetime import datetime

import pytest

import ai4i_source
from conftest import read_csv
from process_records import ProcessRecord
from record_mapping import build_mapping, failure_rows, machines_by_type, measurement_rows, step_seconds
from synthetic_plant import build_plant

START = datetime(2026, 1, 1)
HEADER = ",".join(ai4i_source.EXPECTED_HEADER)
# Invented rows in the AI4I column layout, written with a byte order mark and CRLF endings.
SAMPLE_ROWS = (
    "3,L90003,L,301.0,311.0,1500,40.0,12,0,0,0,0,0,0",
    "1,M90001,M,300.0,310.0,1600,35.0,0,0,0,0,0,0,0",
    "2,L90002,L,301.5,309.9,1350,60.0,9,1,0,1,0,1,0",
    "4,H90004,H,299.5,310.5,1450,45.0,20,0,0,0,0,0,0",
)


def plant_assets():
    return build_plant(random.Random("42:plant"))["assets"][1]


def write_sample(path):
    path.write_bytes(("﻿" + HEADER + "\r\n" + "\r\n".join(SAMPLE_ROWS) + "\r\n").encode("utf-8"))
    return path


def test_ai4i_rows_are_parsed_in_udi_order(tmp_path):
    records = ai4i_source.read_records(write_sample(tmp_path / "ai4i2020.csv"))
    assert [r.record_no for r in records] == [1, 2, 3, 4]
    second = records[1]
    assert second.record_id == "ai4i-0000002" and second.product_type == "L"
    assert second.failure_modes == ("HDF", "OSF") and second.machine_failure is True
    assert (second.air_temp_k, second.speed_rpm, second.tool_wear_min) == (301.5, 1350.0, 9.0)


def check_mapping(records, assets):
    mapping = build_mapping(records, assets, START, step_seconds(len(records), 28), "test")
    types = {a[0]: a[4] for a in assets}
    assert Counter(row[0] for row in mapping) == Counter(r.record_id for r in records)
    assert all(types[row[4]] == row[3] for row in mapping)
    times = [row[5] for row in mapping]
    assert times == sorted(times) and len(set(times)) == len(times)
    return mapping


def test_every_sample_record_is_mapped_exactly_once(tmp_path):
    records = ai4i_source.read_records(write_sample(tmp_path / "ai4i2020.csv"))
    check_mapping(records, plant_assets())


def test_round_robin_within_each_type():
    assets = plant_assets()
    machines = machines_by_type(assets)
    records = [ProcessRecord(n, f"r-{n}", "LMH"[n % 3], 300.0, 310.0, 1500.0, 40.0, 0.0, False, ())
               for n in range(1, 301)]
    mapping = check_mapping(records, assets)
    seen = defaultdict(int)
    for row in mapping:
        product_type = row[3]
        assert row[4] == machines[product_type][seen[product_type] % len(machines[product_type])]
        seen[product_type] += 1


@pytest.mark.parametrize("second_key", [4, 5])
def test_mapping_rejects_unordered_or_duplicate_keys(second_key):
    record = ProcessRecord(5, "r-5", "L", 300.0, 310.0, 1500.0, 40.0, 0.0, False, ())
    with pytest.raises(ValueError):
        build_mapping([record, record._replace(record_no=second_key)], plant_assets(), START, 60, "test")


def test_measurements_keep_each_record_together(tmp_path):
    records = ai4i_source.read_records(write_sample(tmp_path / "ai4i2020.csv"))
    mapping_rows = build_mapping(records, plant_assets(), START, 60, "ai4i-2020")
    mapping = {row[0]: (row[4], row[5]) for row in mapping_rows[:3]}
    rows = list(measurement_rows(records, mapping, "ai4i-2020"))
    assert len(rows) == 15 and len({r[0] for r in rows}) == 15
    for record_id, (asset_id, event_time) in mapping.items():
        own = [r for r in rows if r[4] == record_id]
        assert len(own) == 5 and {r[2] for r in own} == {event_time}
        assert all(r[1].startswith(asset_id + "-") for r in own)
    failures = list(failure_rows(records, mapping, "ai4i-2020"))
    assert [f[3] for f in failures] == ["HDF", "OSF"]


def test_real_ai4i_rows_are_each_mapped_exactly_once(ai4i_file):
    records = ai4i_source.read_records(ai4i_file)
    assert [r.record_no for r in records] == list(range(1, 10_001))
    mapping = check_mapping(records, plant_assets())
    assert Counter(row[2] for row in mapping) == Counter(range(1, 10_001))
    lookup = {row[0]: (row[4], row[5]) for row in mapping}
    measurement_ids = [row[0] for row in measurement_rows(records, lookup, "ai4i-2020")]
    assert len(measurement_ids) == len(set(measurement_ids)) == 50_000
    assert Counter(row[3] for row in failure_rows(records, lookup, "ai4i-2020")) == {
        "TWF": 46, "HDF": 115, "PWF": 95, "OSF": 98, "RNF": 19}


def test_generated_ai4i_mapping_covers_the_file(tmp_path, ai4i_file):
    import generate
    from conftest import DAYS

    report = generate.generate(42, "quickstart", tmp_path / "ai4i", START, DAYS, source="ai4i")
    assert report["source"] == "ai4i-2020" and report["records"] == 10_000
    assert report["ai4i_sha256"] == ai4i_source.dataset_entry()["sha256"]
    mapping = read_csv(tmp_path / "ai4i" / "asset_mapping.csv")
    assert sorted(int(row["source_row_key"]) for row in mapping) == list(range(1, 10_001))
    assert not (tmp_path / "ai4i" / "process_records.csv").exists()
    again = generate.generate(42, "quickstart", tmp_path / "again", START, DAYS, source="ai4i")
    assert again["checksum"] == report["checksum"]
