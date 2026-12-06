"""Checks the exported Capisco content: ZIP and content/ agree, no secrets, every reference resolves."""
from __future__ import annotations

import json
import re
import zipfile

import content_model as model
import export_content
import pages
import workflows
from conftest import PACK_DIR

CAPISCO = PACK_DIR / "capisco"
ZIP = CAPISCO / "digital-banking.zip"
REQUIRED = {f"connector.{ref}.{op}" for ref, ops in model.REQUIRED_OPERATIONS.items() for op in ops}


def zip_files() -> dict:
    with zipfile.ZipFile(ZIP) as archive:
        return {name[len("capisco/"):]: archive.read(name).decode("utf-8") for name in archive.namelist()}


def documents(kind: str) -> list:
    return [json.loads(text) for path, text in zip_files().items()
            if path.startswith(kind + "/") and path.count("/") == kind.count("/") + 1]


def layouts() -> dict:
    names = {p["uuid"]: p["name"] for p in documents("pages")}
    return {names[d["pageUuid"]]: json.loads(d["layout"]) for d in documents("pages/layout")}


def graphs() -> dict:
    names = {w["uuid"]: w["name"] for w in documents("workflows")}
    return {names[g["workflowUuid"]]: g for g in documents("workflows/graph")}


def test_zip_and_unpacked_copy_are_identical():
    root = CAPISCO / "content" / "capisco"
    assert {str(p.relative_to(root)): p.read_text(encoding="utf-8") for p in root.rglob("*.json")} == zip_files()


def test_export_holds_only_this_pack():
    files = zip_files()
    assert {path.split("/")[0] for path in files} <= {"manifest.json", "applications", "datasets", "datasources",
                                                      "environment", "menu", "pages", "workflows", "workspaces"}
    assert export_content.foreign({p: json.loads(t) for p, t in files.items() if p != "manifest.json"}) == []
    assert json.loads(files["manifest.json"])["kinds"] == []
    assert sorted(d["name"] for d in documents("pages")) == sorted(model.PAGES)
    assert sorted(d["name"] for d in documents("workflows")) == sorted(model.WORKFLOWS)
    assert sorted(d["name"] for d in documents("datasets")) == sorted(d["name"] for d in model.DATASETS)


def test_workspace_travels_with_its_start_page():
    start = next(p["uuid"] for p in documents("pages") if p["name"] == model.START_PAGE)
    [workspace] = documents("workspaces")
    assert workspace["key"] == model.WORKSPACE["key"] and workspace["startPath"] == f"/appbuilder/{start}/view"


def test_no_secrets_and_no_addresses_travel():
    files = zip_files()
    assert export_content.secret_problems(files, []) == []
    text = "\n".join(files.values())
    assert "X-API-Key" not in text and not re.search(r"https?://\d", text) and "keys.env" not in text
    for source in documents("datasources"):
        assert source["_secretsTravel"] is False and "password" not in source
        assert "${" in source["username"] and "${" in source["connectionUrl"]


def test_pages_use_connectors_the_installer_registers():
    used = set()
    for name, layout in layouts().items():
        for query in layout["queries"]:
            if query.get("kind") == "provider":
                assert query["providerId"] in REQUIRED, (name, query["providerId"])
                used.add(query["providerId"])
            else:
                assert query["datasetId"] in {d["name"] for d in documents("datasets")}, (name, query["name"])
        for container in layout["containers"]:
            for component in container["components"]:
                props = component["properties"]
                assert not props.get("serverAction"), (name, component["id"])
                if component["type"] == "button":
                    assert props["mainAction"]["workflowName"] in model.WORKFLOWS
                if component["type"] == "formbuilder":
                    assert json.loads(props["schema"])["workflowName"] in model.WORKFLOWS
                for action in json.loads(props.get("actionButtons") or "[]"):
                    assert action["actionType"] == "workflow" and action["workflow"] in model.WORKFLOWS
    assert {"connector.ledger.list-customer-accounts", "connector.ledger-ops.get-service-health",
            "connector.risk-ops.get-service-health"} <= used


def test_workflows_call_services_only_through_connectors_and_the_service_connection():
    for name, graph in graphs().items():
        for node in json.loads(graph["nodes"]):
            config = node["data"].get("configuration", {})
            if node["type"] == "connectorNode":
                assert config["operation"] in REQUIRED, (name, node["id"])
            if node["type"] == "httpRequestNode":
                assert config["connection"] in model.SERVICE_CONNECTIONS and config["url"].startswith("/")
            if node["type"] == "approvalNode":
                assert config["allowSelfApproval"] is False  # four eyes


def test_payment_retries_reuse_one_idempotency_key():
    payment = workflows.payment()
    nodes = {n["id"]: n for n in payment["nodes"]}
    assert nodes["pay_now"]["data"]["configuration"]["retryAttempts"] == 2
    assert nodes["pay_now"]["data"]["configuration"]["params"]["idempotencyKey"] == "${payment_key}"
    assert nodes["release"]["data"]["configuration"]["headers"]["Idempotency-Key"] == "${payment_key}"
    handles = {(e["source"], e.get("sourceHandle")) for e in payment["edges"]}
    assert ("assess", "error") in handles and ("pay_now", "error") in handles  # fail closed, never silently


def test_layouts_build_from_the_model():
    ids = {name: index for index, name in enumerate(model.PAGES, 1)}
    datasets = {d["name"]: index for index, d in enumerate(model.DATASETS, 1)}
    built = pages.layouts(datasets, ids)
    assert set(built) == set(model.PAGES)
    for name, text in built.items():
        assert "input." not in json.dumps([q.get("sql", "") for q in json.loads(text)["queries"]]), name
