"""Checks the generator: determinism, plant shape, fallback mode and the synthetic maintenance history."""
from __future__ import annotations

import json
from collections import Counter

import pytest

import generate
from conftest import DAYS, START, read_csv
from plant_names import SITE_WORDS, is_syllable_word
from process_records import FAILURE_MODES
from synthetic_plant import MACHINES_PER_TYPE, SENSOR_KINDS

# Pinned output of `generate.py --seed 42 --profile quickstart --source synthetic`; update only on purpose.
FALLBACK_SEED42_CHECKSUM = "31744eb2514f6994a41d326b5bc895974da3b1d2c78ac733e0f6080776fe814f"


def run(tmp_path, name, seed=7, profile="2000", source="synthetic"):
    return generate.generate(seed, profile, tmp_path / name, START, DAYS, source=source)


def test_same_seed_gives_identical_files(tmp_path):
    first, second = run(tmp_path, "first"), run(tmp_path, "second")
    assert first["checksum"] == second["checksum"]
    for name in first["tables"]:
        assert (tmp_path / "first" / f"{name}.csv").read_bytes() == (tmp_path / "second" / f"{name}.csv").read_bytes()


def test_other_seed_gives_other_data(tmp_path):
    assert run(tmp_path, "first")["checksum"] != run(tmp_path, "other", seed=8)["checksum"]


def test_fallback_quickstart_matches_pinned_checksum(fallback_dir):
    report = json.loads((fallback_dir / "generation.json").read_text(encoding="utf-8"))
    assert report["checksum"] == FALLBACK_SEED42_CHECKSUM
    assert report["source"] == "synthetic" and report["records"] == 10_000


@pytest.mark.parametrize("profile", ["full", "99", "lots"])
def test_rejects_unsupported_synthetic_profiles(profile):
    with pytest.raises(ValueError):
        generate.resolve_records(profile, "synthetic")


def test_full_profile_means_all_ai4i_rows():
    assert generate.resolve_records("full", "ai4i-2020") is None


def test_auto_falls_back_to_synthetic_without_the_file(tmp_path, monkeypatch):
    monkeypatch.setenv("AI4I_CSV", str(tmp_path / "absent" / "ai4i2020.csv"))
    report = run(tmp_path, "auto", source="auto")
    assert report["source"] == "synthetic" and "ai4i_sha256" not in report
    mapping = read_csv(tmp_path / "auto" / "asset_mapping.csv")
    assert {row["source_dataset"] for row in mapping} == {"synthetic"}
    assert (tmp_path / "auto" / "process_records.csv").exists()


def test_explicit_ai4i_source_needs_the_file(tmp_path, monkeypatch):
    monkeypatch.setenv("AI4I_CSV", str(tmp_path / "absent.csv"))
    with pytest.raises(FileNotFoundError):
        run(tmp_path, "ai4i", source="ai4i")


def test_plant_shape_and_fictional_names(fallback_dir):
    sites = read_csv(fallback_dir / "sites.csv")
    assets = read_csv(fallback_dir / "assets.csv")
    assert len(sites) == 3 and len(read_csv(fallback_dir / "lines.csv")) == 8
    assert Counter(a["machine_type"] for a in assets) == Counter(MACHINES_PER_TYPE)
    assert len(read_csv(fallback_dir / "sensors.csv")) == len(assets) * len(SENSOR_KINDS)
    for site in sites:
        word, rest = site["name"].split(" ", 1)
        assert is_syllable_word(word) and rest in SITE_WORDS, site


def test_fallback_records_carry_every_failure_mode(fallback_dir):
    records = read_csv(fallback_dir / "process_records.csv")
    modes = Counter(m for r in records for m in r["failure_modes"].split(";") if m)
    assert set(modes) == set(FAILURE_MODES)
    for record in records:
        assert (record["machine_failure"] == "1") == bool(record["failure_modes"])
        assert record["record_id"].startswith("syn-")


def test_maintenance_history_is_consistent(fallback_dir):
    orders = {o["work_order_id"]: o for o in read_csv(fallback_dir / "work_orders.csv")}
    events = read_csv(fallback_dir / "maintenance_events.csv")
    people = {p["person_id"]: p for p in read_csv(fallback_dir / "people.csv")}
    assert {o["origin"] for o in orders.values()} <= {"schedule", "operator"}
    assert {o["source"] for o in orders.values()} == {"synthetic"}
    for event in events:
        order = orders[event["work_order_id"]]
        assert order["asset_id"] == event["asset_id"] and event["started_at"] <= event["ended_at"]
        assert order["status"] == "completed" or (order["status"] == "in_progress" and order["kind"] == "repair")
        assert people[event["technician_id"]]["role"] == "technician"
        assert int(event["downtime_minutes"]) >= 0
    completed = {o for o, row in orders.items() if row["status"] == "completed"}
    assert completed <= {e["work_order_id"] for e in events}


def test_every_failure_record_gets_one_repair_at_its_time(fallback_dir):
    records = {r["record_id"]: r for r in read_csv(fallback_dir / "process_records.csv") if r["failure_modes"]}
    mapping = {m["record_id"]: m for m in read_csv(fallback_dir / "asset_mapping.csv")}
    repairs = [e for e in read_csv(fallback_dir / "maintenance_events.csv") if e["failure_record_id"]]
    assert sorted(e["failure_record_id"] for e in repairs) == sorted(records)
    for event in repairs:
        placed = mapping[event["failure_record_id"]]
        assert (event["asset_id"], event["started_at"]) == (placed["asset_id"], placed["event_time"])
        assert event["action"].startswith("repair_") and event["downtime_minutes"] != "0"
