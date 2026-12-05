"""Checks the licence gate, the sha256 check and the refusals in generate and load, with files the test writes."""
from __future__ import annotations

import hashlib
import json

import pytest

import ai4i_source
import load
from license_gate import LicenseGateClosed, require_verified

HEADER = ",".join(ai4i_source.EXPECTED_HEADER)
INVENTED_ROW = "1,L90001,L,300.0,310.0,1500,40.0,0,0,0,0,0,0,0"


def write_file(path, row=INVENTED_ROW):
    path.write_text(HEADER + "\n" + row + "\n", encoding="utf-8")
    return path


def write_sources(path, csv_path, sha256, status="verified"):
    path.write_text(
        "datasets:\n"
        f"  - id: ai4i-2020\n    source: https://example.invalid/ai4i\n    license_status: {status}\n"
        f"    sha256: {sha256}\n    local_path_env: AI4I_TEST_UNSET\n    local_path_default: {csv_path}\n",
        encoding="utf-8")
    return path


def test_ai4i_entry_is_verified_with_recorded_checksum():
    entry = require_verified("ai4i-2020")
    assert entry["license_expected"] == "CC BY 4.0" and entry["redistribution"] == "disabled"
    assert entry["sha256"] == "dc6630cd9b1f0f853922fad78a1b6436570d3f1ec863f1dd5c4340ac56bc8a8e"
    assert entry["license_evidence"]["checked_on"].isoformat() == "2026-12-04"
    assert entry["local_path_env"] == "AI4I_CSV"


def test_gate_stays_closed_for_pending_datasets():
    with pytest.raises(LicenseGateClosed):
        require_verified("assetopsbench")


def test_matching_checksum_is_accepted(tmp_path):
    csv_path = write_file(tmp_path / "ai4i2020.csv")
    digest = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    sources = write_sources(tmp_path / "sources.yaml", csv_path, digest)
    assert ai4i_source.open_verified(sources_path=sources) == (csv_path, digest)


def test_changed_file_is_refused(tmp_path):
    csv_path = write_file(tmp_path / "ai4i2020.csv")
    digest = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    sources = write_sources(tmp_path / "sources.yaml", csv_path, digest)
    write_file(csv_path, INVENTED_ROW.replace("300.0", "300.1"))
    with pytest.raises(ai4i_source.ChecksumMismatch):
        ai4i_source.open_verified(sources_path=sources)


def test_unverified_licence_is_refused_before_reading(tmp_path):
    csv_path = write_file(tmp_path / "ai4i2020.csv")
    digest = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    sources = write_sources(tmp_path / "sources.yaml", csv_path, digest, status="pending_verification")
    with pytest.raises(LicenseGateClosed):
        ai4i_source.open_verified(sources_path=sources)


def test_environment_variable_overrides_the_default_path(tmp_path, monkeypatch):
    monkeypatch.setenv("AI4I_CSV", str(tmp_path / "elsewhere.csv"))
    assert ai4i_source.local_path(ai4i_source.dataset_entry()) == tmp_path / "elsewhere.csv"


def test_relative_default_is_resolved_from_the_repository_root(monkeypatch):
    monkeypatch.delenv("AI4I_CSV", raising=False)
    entry = {"local_path_env": "AI4I_CSV", "local_path_default": "../downloads/ai4i2020.csv"}
    assert ai4i_source.local_path(entry) == ai4i_source.REPO_ROOT.parent / "downloads" / "ai4i2020.csv"


def test_unexpected_header_is_rejected(tmp_path):
    path = tmp_path / "other.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError):
        ai4i_source.read_records(path)


def test_load_refuses_a_file_with_another_checksum(tmp_path, monkeypatch):
    monkeypatch.setenv("AI4I_CSV", str(write_file(tmp_path / "ai4i2020.csv")))
    generation = {"source": "ai4i-2020", "ai4i_sha256": ai4i_source.dataset_entry()["sha256"]}
    with pytest.raises(ai4i_source.ChecksumMismatch):
        load.source_records(tmp_path, generation)


def test_generate_refuses_a_file_with_another_checksum(tmp_path, monkeypatch):
    import generate
    from conftest import DAYS, START

    monkeypatch.setenv("AI4I_CSV", str(write_file(tmp_path / "ai4i2020.csv")))
    for source in ("auto", "ai4i"):
        with pytest.raises(ai4i_source.ChecksumMismatch):
            generate.generate(42, "quickstart", tmp_path / source, START, DAYS, source=source)


def test_load_refuses_data_generated_from_another_file(tmp_path, ai4i_file):
    (tmp_path / "generation.json").write_text(json.dumps({"source": "ai4i-2020", "ai4i_sha256": "0" * 64}))
    with pytest.raises(load.ProvenanceMismatch):
        load.source_records(tmp_path, load.read_generation(tmp_path))
