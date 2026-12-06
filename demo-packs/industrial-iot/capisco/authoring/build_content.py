"""Authors the Industrial Intelligence content on a development Capisco through its REST API (idempotent by name).

Usage: CAPISCO_URL=... CAPISCO_ADMIN_PASSWORD=... IIOT_READER_PASSWORD=... IIOT_WRITER_PASSWORD=...
       python build_content.py [--db-host 127.0.0.1 --db-port 55440 --db-name demo]
The exported ZIP in ../industrial-intelligence.zip is what users install; this script is how it was made.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import content_model as model  # noqa: E402
import pages  # noqa: E402
import workflow_approve  # noqa: E402
from capisco_api import Capisco, from_env  # noqa: E402

DESIGN = "1"


def set_environment(api: Capisco, values: dict) -> None:
    for name, description in model.ENVIRONMENT.items():
        api.post("/api/environment-variables", {"name": name, "description": description, "secret": False,
                                                 "value": str(values[name])})


def data_source_body(name: str, password: str | None) -> dict:
    spec = model.DATA_SOURCES[name]
    # The custom URL names host, port and database; Capisco needs no separate port with it.
    body = {"name": name, "sourceType": "DATABASE", "driverClass": "org.postgresql.Driver", "schema": "industrial",
            "username": "${" + spec["user_variable"] + "}", "useCustomUrl": True, "connectionUrl": model.JDBC_URL,
            "additionalParameters": {}}
    if password:
        body["password"] = password
    return body


def upsert_data_source(api: Capisco, name: str, password: str) -> int:
    existing = api.find("/api/datasources", name=name)
    body = data_source_body(name, password)
    saved = api.put(f"/api/datasources/{existing['id']}", body) if existing else api.post("/api/datasources", body)
    test = api.post(f"/api/datasources/{saved['id']}/test-connection", {})
    if not test.get("success"):
        raise SystemExit(f"connection test of '{name}' failed: {test.get('message') or test}")
    return saved["id"]


def column_type(value) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str) and re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:", value):
        return "timestamp"
    return "string"


def upsert_dataset(api: Capisco, spec: dict, source_id: int) -> int:
    body = {"name": spec["name"], "description": spec["description"], "type": "VIRTUAL",
            "dataSourceId": source_id, "query": spec["query"]}
    existing = api.find("/api/datasets", name=spec["name"])
    saved = api.put(f"/api/datasets/{existing['id']}", body) if existing else api.post("/api/datasets", body)
    # Columns from one sample row, so the dataset is self-describing in Data and in the chart builder.
    sample = api.post(f"/api/datasets/{saved['id']}/query", {"query": spec["query"], "limit": 1})
    first = (sample.get("rows") or [{}])[0]
    columns = [{"name": c, "displayName": c.replace("_", " ").capitalize(), "dataType": column_type(first.get(c)),
                "active": True} for c in sample.get("columns", [])]
    api.put(f"/api/datasets/{saved['id']}", {**body, "columns": columns})
    return saved["id"]


def upsert_application(api: Capisco) -> int:
    existing = api.find("/api/applications", name=model.APPLICATION["name"])
    if existing:
        return api.put(f"/api/applications/{existing['id']}", {**existing, **model.APPLICATION})["id"]
    return api.post("/api/applications", model.APPLICATION)["id"]


def upsert_workflow(api: Capisco, writer_id: int) -> int:
    body = workflow_approve.definition(writer_id)
    existing = api.find("/api/workflows", name=model.WORKFLOW_NAME)
    saved = api.put(f"/api/workflows/{existing['id']}", body) if existing else api.post("/api/workflows", body)
    # Creating publishes version 1 at once; an update writes a draft that is published here.
    if api.get(f"/api/workflows/{saved['id']}").get("draftVersion"):
        api.post(f"/api/workflows/{saved['id']}/publish", {"comment": "Industrial Intelligence demo pack"})
    if not api.get(f"/api/workflows/{saved['id']}").get("active"):
        api.put(f"/api/workflows/{saved['id']}/toggle-status")
    return saved["id"]


def ensure_pages(api: Capisco, application_id: int) -> dict:
    present = {p["name"]: p["id"] for p in api.get(f"/api/appbuilder/v2/design/{DESIGN}/pages")}
    # Renamed pages keep their id (and uuid), so installations of the previous content update them in place.
    for old, new in model.RENAMED_PAGES.items():
        if old in present and new not in present:
            present[new] = present.pop(old)
    ids = {}
    for name in model.PAGES:
        ids[name] = present.get(name) or api.post(f"/api/appbuilder/v2/design/{DESIGN}/pages",
                                                   {"name": name, "applicationId": application_id})["id"]
        api.put(f"/api/appbuilder/v2/pages/{ids[name]}", {"name": name, "applicationId": application_id,
                                                         "slug": name.lower().replace(" ", "-")})
    return ids


def retire_pages(api: Capisco, application_id: int) -> list:
    """Deletes pages this content no longer ships (model.RETIRED_PAGES) with their menu entries."""
    removed = []
    for found in api.get(f"/api/appbuilder/v2/applications/{application_id}/pages"):
        if found["name"] not in model.RETIRED_PAGES:
            continue
        path = f"/appbuilder/{found['id']}/view"
        for entry in menu_entries(api):
            if entry.get("type") == "item" and entry.get("path") == path:
                api.delete(f"/api/menu/admin/{entry['id']}")
        api.delete(f"/api/appbuilder/v2/pages/{found['id']}")
        removed.append(found["name"])
    return removed


def menu_entries(api: Capisco) -> list:
    flat = []

    def walk(nodes):
        for node in nodes or []:
            flat.append(node)
            walk(node.get("children"))
    walk(api.get("/api/menu/admin"))
    return flat


def publish_layout(api: Capisco, page_id: int, layout_json: str) -> None:
    api.post_raw_json(f"/api/appbuilder/v2/pages/{page_id}/layout?comment=demo%20pack", layout_json)
    api.post(f"/api/appbuilder/v2/pages/{page_id}/publish")


def ensure_menu(api: Capisco, application_id: int, page_ids: dict) -> None:
    flat = menu_entries(api)
    section = next((i for i in flat if i.get("type") == "section" and i.get("applicationId") == application_id), None)
    body = {"title": model.MENU_SECTION, "type": "section", "applicationId": application_id, "position": 10,
            "icon": model.WORKSPACE["icon"], "visible": True}
    section = api.put(f"/api/menu/admin/{section['id']}", {**section, **body}) if section \
        else api.post("/api/menu/admin", body)
    for position, name in enumerate(model.PAGES, start=1):
        path = f"/appbuilder/{page_ids[name]}/view"
        entry = next((i for i in flat if i.get("type") == "item" and i.get("path") == path), None)
        body = {"title": name, "type": "item", "path": path, "parentId": section["id"],
                "applicationId": application_id, "position": position * 10, "icon": model.PAGE_ICONS[name],
                "visible": True}
        api.put(f"/api/menu/admin/{entry['id']}", {**entry, **body}) if entry else api.post("/api/menu/admin", body)


def ensure_workspace(api: Capisco, application_id: int, start_page_id: int) -> int:
    """The workspace travels in the staging export, its start page by page uuid."""
    existing = next((w for w in api.get("/api/workspaces") if w["key"] == model.WORKSPACE["key"]), None)
    body = {**model.WORKSPACE, "applicationIds": [application_id],
            "startPath": f"/appbuilder/{start_page_id}/view"}
    if existing:
        return api.put(f"/api/workspaces/{existing['id']}", body)["id"]
    return api.post("/api/workspaces", body)["id"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db-host", default="127.0.0.1")
    parser.add_argument("--db-port", default=os.environ.get("DEMO_DB_PORT", "55440"))
    parser.add_argument("--db-name", default="demo")
    args = parser.parse_args()
    api = from_env()
    set_environment(api, {"IIOT_DB_HOST": args.db_host, "IIOT_DB_PORT": args.db_port, "IIOT_DB_NAME": args.db_name,
                          "IIOT_READER_USER": "capisco_reader", "IIOT_WRITER_USER": "capisco_wo_writer"})
    reader = upsert_data_source(api, model.READER_SOURCE, os.environ["IIOT_READER_PASSWORD"])
    writer = upsert_data_source(api, model.WRITER_SOURCE, os.environ["IIOT_WRITER_PASSWORD"])
    datasets = {spec["name"]: upsert_dataset(api, spec, reader) for spec in model.DATASETS}
    application = upsert_application(api)
    workflow = upsert_workflow(api, writer)
    retired = retire_pages(api, application)
    page_ids = ensure_pages(api, application)
    for name, layout_json in pages.layouts(datasets, page_ids).items():
        publish_layout(api, page_ids[name], layout_json)
    ensure_menu(api, application, page_ids)
    api.put(f"/api/applications/{application}",
            {**api.find("/api/applications", id=application),
             "startPath": f"/appbuilder/{page_ids[model.START_PAGE]}/view"})
    workspace = ensure_workspace(api, application, page_ids[model.START_PAGE])
    print({"datasources": [reader, writer], "datasets": datasets, "application": application,
           "workflow": workflow, "pages": page_ids, "retired": retired, "workspace": workspace})


if __name__ == "__main__":
    main()
