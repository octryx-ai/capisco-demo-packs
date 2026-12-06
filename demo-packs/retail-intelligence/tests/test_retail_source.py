"""Checks the licence gate and checksum handling of the workbook, and the real file when it is present."""
from __future__ import annotations

import pytest
import yaml

import retail_source
from conftest import PACK_DIR
from license_gate import LicenseGateClosed, require_verified


def sources_copy(tmp_path, **changes):
    document = yaml.safe_load((PACK_DIR / "datasets" / "sources.yaml").read_text(encoding="utf-8"))
    document["datasets"][0].update(changes)
    path = tmp_path / "sources.yaml"
    path.write_text(yaml.safe_dump(document), encoding="utf-8")
    return path


def test_gate_refuses_an_unverified_dataset(tmp_path):
    path = sources_copy(tmp_path, license_status="pending_verification")
    with pytest.raises(LicenseGateClosed):
        require_verified(retail_source.DATASET_ID, path)
    with pytest.raises(LicenseGateClosed):
        retail_source.open_verified(tmp_path / "any.xlsx", path)


def test_a_different_file_is_refused(tmp_path):
    impostor = tmp_path / "online_retail_II.xlsx"
    impostor.write_bytes(b"not the workbook")
    with pytest.raises(retail_source.ChecksumMismatch):
        retail_source.open_verified(impostor)


def test_missing_file_is_reported(tmp_path):
    with pytest.raises(FileNotFoundError):
        retail_source.open_verified(tmp_path / "absent.xlsx")


def test_environment_variable_sets_the_location(tmp_path, monkeypatch):
    monkeypatch.setenv("ONLINE_RETAIL_XLSX", str(tmp_path / "elsewhere.xlsx"))
    assert retail_source.local_path(retail_source.dataset_entry()) == tmp_path / "elsewhere.xlsx"


def test_real_workbook_reads_each_invoice_once(retail_file):
    stats, invoices_by_sheet_day = {}, set()
    count = 0
    for row in retail_source.read_rows(retail_file, stats):
        count += 1
        if row[4].year == 2010 and row[4].month == 12 and row[4].day <= 9:
            invoices_by_sheet_day.add(row[0])
    assert count == stats["rows"] == 1_044_848
    assert stats["skipped_overlap"] == 22_523
    assert len(invoices_by_sheet_day) == 1_088
