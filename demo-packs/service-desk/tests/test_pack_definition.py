"""Manifest, sources and licence notes agree; the pack has no external dataset and nothing to download."""
from __future__ import annotations

import yaml

from conftest import PACK_DIR


def read_yaml(relative: str) -> dict:
    return yaml.safe_load((PACK_DIR / relative).read_text(encoding="utf-8"))


def test_manifest_lists_existing_components():
    manifest = read_yaml("manifest.yaml")
    assert manifest["id"] == "service-desk" and manifest["status"] == "active"
    for value in manifest["components"].values():
        for path in value if isinstance(value, list) else [value]:
            assert (PACK_DIR / path).exists(), path


def test_every_dataset_is_generated_and_never_redistributed():
    manifest = {d["id"]: d for d in read_yaml("manifest.yaml")["datasets"]}
    sources = {d["id"]: d for d in read_yaml("datasets/sources.yaml")["datasets"]}
    assert manifest.keys() == sources.keys()
    for dataset_id, entry in sources.items():
        for field in ("license_expected", "license_status", "redistribution", "acquisition", "synthetic"):
            assert manifest[dataset_id][field] == entry[field], (dataset_id, field)
        assert entry["acquisition"] == "generated" and entry["synthetic"] is True
        assert entry["redistribution"] == "disabled"


def test_readmes_link_each_other():
    readme = (PACK_DIR / "README.md").read_text(encoding="utf-8")
    view = (PACK_DIR / "README-VIEW.md").read_text(encoding="utf-8")
    assert "README-VIEW.md" in readme.split("\n## ", 1)[0]
    assert "Where the data comes from" in readme and "Quick start" in readme
    for line in view.splitlines():
        if line.startswith("!["):
            target = line.split("](", 1)[1].split(")", 1)[0]
            assert (PACK_DIR / target).exists(), target
