"""Checks that manifest, sources, licence notes, ontology and schema agree with each other."""
from __future__ import annotations

import re

import yaml

from conftest import PACK_DIR

LICENSE_FIELDS = ("license_expected", "license_status", "redistribution", "acquisition", "synthetic")


def read_yaml(relative: str) -> dict:
    return yaml.safe_load((PACK_DIR / relative).read_text(encoding="utf-8"))


def schema_columns() -> dict:
    """Maps table name to its column names, parsed from schema.sql and schema_operations.sql."""
    tables = {}
    for schema_file in ("schema.sql", "schema_operations.sql"):
        text = (PACK_DIR / "pipelines" / schema_file).read_text(encoding="utf-8")
        for name, body in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);", text, re.S):
            tables[name] = {line.split()[0] for line in body.strip().splitlines()
                            if line.strip() and not line.strip().startswith(("PRIMARY", "CHECK", "UNIQUE", "FOREIGN",
                                                                             "--", "'"))}
        for name, column in re.findall(r"ALTER TABLE (\w+) ADD COLUMN IF NOT EXISTS (\w+)", text):
            tables[name].add(column)
    return tables


def test_manifest_lists_existing_components_and_profiles():
    manifest = read_yaml("manifest.yaml")
    assert manifest["id"] == "industrial-iot" and manifest["version"] == "0.1.1"
    assert manifest["status"] == "active"
    assert manifest["profiles"] == {"quickstart": {"records": 10000}, "standard": {"records": 1000000},
                                    "full": {"records": "all"}}
    for value in manifest["components"].values():
        for path in value if isinstance(value, list) else [value]:
            assert (PACK_DIR / path).exists(), path


def test_manifest_and_sources_agree_on_licences():
    manifest = {d["id"]: d for d in read_yaml("manifest.yaml")["datasets"]}
    sources = {d["id"]: d for d in read_yaml("datasets/sources.yaml")["datasets"]}
    assert manifest.keys() == sources.keys()
    for dataset_id, entry in sources.items():
        for field in LICENSE_FIELDS:
            assert manifest[dataset_id][field] == entry[field], (dataset_id, field)
        assert entry["redistribution"] == "disabled"


def test_verified_datasets_carry_evidence_and_a_log_entry():
    licences = (PACK_DIR / "DATA-LICENSES.md").read_text(encoding="utf-8")
    notice = (PACK_DIR / "NOTICE").read_text(encoding="utf-8")
    log = licences.split("## Verification log", 1)[1]
    for entry in read_yaml("datasets/sources.yaml")["datasets"]:
        if entry["acquisition"] == "generated":
            continue
        if entry["license_status"] == "verified":
            assert re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]) and entry["license_evidence"]["url"]
            row = next(line for line in log.splitlines() if line.startswith(f"| {entry['id']} "))
            assert str(entry["license_evidence"]["checked_on"]) in row and entry["sha256"] in licences
            assert "Matzka" in notice and "CC BY 4.0" in notice
        else:
            assert entry["license_status"] == "pending_verification", entry["id"]


def test_ontology_maps_onto_schema():
    ontology, columns = read_yaml("ontology/ontology.yaml"), schema_columns()
    for name, entity in ontology["entities"].items():
        table = entity["table"].split(".")[1]
        assert table in columns, name
        expected = [entity["key"]] + entity.get("attributes", []) + [entity[k] for k in ("label", "time") if k in entity]
        assert set(expected) <= columns[table], (name, set(expected) - columns[table])
    for relation in ontology["relations"]:
        assert {relation["from"], relation["to"]} <= ontology["entities"].keys(), relation
        table, column = relation["via"].split(".")[:2]
        assert column in columns[table], relation
    assert set(ontology["hierarchy"]["levels"]) <= ontology["entities"].keys()
    for name, fact in ontology["facts"].items():
        expected = fact["keys"] + fact["attributes"] + ([fact["time"]] if "time" in fact else [])
        assert set(expected) <= columns[fact["table"].split(".")[1]], name
