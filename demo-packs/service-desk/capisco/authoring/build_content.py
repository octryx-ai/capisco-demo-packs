"""Authors the Service Desk content on a development Capisco through its REST API (idempotent by name).

Usage: CAPISCO_URL=... CAPISCO_ADMIN_PASSWORD=... DESK_READER_PASSWORD=... DESK_WRITER_PASSWORD=...
       python build_content.py [--db-host 127.0.0.1 --db-port 55440 --db-name demo]
Order: workspace -> variables and data sources (Global, assigned to the workspace) -> datasets -> workflows ->
ontology (detection on the reader source, decisions, publish) -> applications, pages, menus -> workspace start page.
The exported ZIP in ../service-desk.zip is what users install; this script is how it was made.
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
import ontology  # noqa: E402
import pages  # noqa: E402
import workflows  # noqa: E402
from capisco_api import Capisco, from_env  # noqa: E402

DESIGN = "1"


def ensure_app_roles(api: Capisco) -> None:
    """The app roles IT_AGENT and CAB_MEMBER (roles are not part of a staging export; install.py creates them too)."""
    present = {r.get("roleName") for r in api.get("/api/app-roles")}
    for name, description in model.APP_ROLES.items():
        if name not in present:
            api.post("/api/app-roles", {"roleName": name, "description": description, "technical": False})


def ensure_workspace(api: Capisco) -> dict:
    existing = next((w for w in api.get("/api/workspaces") if w["key"] == model.WORKSPACE["key"]), None)
    if existing:
        return existing
    return api.post("/api/workspaces", {**model.WORKSPACE, "applicationIds": []})


def assign(api: Capisco, kind: str, ref, workspace_id: int) -> None:
    current = api.get(f"/api/workspace-ownership/{kind}/{ref}")
    wanted = sorted(set(current.get("assignedWorkspaceIds") or []) | {workspace_id})
    api.put(f"/api/workspace-ownership/{kind}/{ref}/assignments", {"workspaceIds": wanted})


def set_environment(api: Capisco, values: dict, workspace_id: int) -> None:
    for name, description in model.ENVIRONMENT.items():
        api.post("/api/environment-variables", {"name": name, "description": description, "secret": False,
                                                 "value": str(values[name])})
    for variable in api.get("/api/environment-variables"):
        if variable["name"] in model.ENVIRONMENT:
            assign(api, "variable", variable["id"], workspace_id)


def data_source_body(name: str, password: str | None) -> dict:
    spec = model.DATA_SOURCES[name]
    # NO_TENANT: the demo company is one tenant; without the declaration Capisco refuses plain users' queries.
    body = {"name": name, "sourceType": "DATABASE", "driverClass": "org.postgresql.Driver", "schema": model.S,
            "username": "${" + spec["user_variable"] + "}", "useCustomUrl": True, "connectionUrl": model.JDBC_URL,
            "additionalParameters": {}, "tenantKeyKind": "NO_TENANT"}
    if password:
        body["password"] = password
    return body


def upsert_data_source(api: Capisco, name: str, password: str, workspace_id: int) -> int:
    existing = api.find("/api/datasources", name=name)
    body = data_source_body(name, password)
    saved = api.put(f"/api/datasources/{existing['id']}", body) if existing else api.post("/api/datasources", body)
    test = api.post(f"/api/datasources/{saved['id']}/test-connection", {})
    if not test.get("success"):
        raise SystemExit(f"connection test of '{name}' failed: {test.get('message') or test}")
    assign(api, "data-source", saved["id"], workspace_id)
    return saved["id"]


def column_type(value) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str) and re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:", value):
        return "timestamp"
    return "string"


def upsert_dataset(api: Capisco, spec: dict, source_id: int, workspace_id: int) -> int:
    body = {"name": spec["name"], "description": spec["description"], "type": "VIRTUAL", "dataSourceId": source_id,
            "query": spec["query"], "workspaceId": workspace_id}
    existing = next((d for d in api.get(f"/api/datasets?workspaceId={workspace_id}") if d["name"] == spec["name"]),
                    None)
    saved = api.put(f"/api/datasets/{existing['id']}", body) if existing else api.post("/api/datasets", body)
    sample = api.post(f"/api/datasets/{saved['id']}/query", {"query": spec["query"], "limit": 1})
    first = (sample.get("rows") or [{}])[0]
    columns = [{"name": c, "displayName": c.replace("_", " ").capitalize(), "dataType": column_type(first.get(c)),
                "active": True} for c in sample.get("columns", [])]
    api.put(f"/api/datasets/{saved['id']}", {**body, "columns": columns})
    return saved["id"]


def upsert_workflow(api: Capisco, body: dict, workspace_id: int) -> int:
    body = {**body, "workspaceId": workspace_id}
    existing = next((w for w in api.get(f"/api/workflows?workspaceId={workspace_id}") if w["name"] == body["name"]),
                    None)
    saved = api.put(f"/api/workflows/{existing['id']}", body) if existing else api.post("/api/workflows", body)
    if api.get(f"/api/workflows/{saved['id']}").get("draftVersion"):
        api.post(f"/api/workflows/{saved['id']}/publish", {"comment": "Service Desk demo pack"})
    if not api.get(f"/api/workflows/{saved['id']}").get("active"):
        api.put(f"/api/workflows/{saved['id']}/toggle-status")
    return saved["id"]


def upsert_application(api: Capisco, spec: dict, workspace_id: int) -> int:
    existing = api.find("/api/applications", name=spec["name"])
    if existing:
        return api.put(f"/api/applications/{existing['id']}", {**existing, **spec})["id"]
    return api.post(f"/api/applications?workspaceId={workspace_id}", spec)["id"]


def ensure_pages(api: Capisco, apps: dict) -> dict:
    ids = {}
    for name in model.PAGES:
        application_id = apps[model.PAGE_APP[name]]
        present = {p["name"]: p["id"] for p in api.get(f"/api/appbuilder/v2/applications/{application_id}/pages")}
        ids[name] = present.get(name) or api.post(f"/api/appbuilder/v2/design/{DESIGN}/pages",
                                                   {"name": name, "applicationId": application_id})["id"]
        api.put(f"/api/appbuilder/v2/pages/{ids[name]}", {"name": name, "applicationId": application_id,
                                                         "slug": name.lower().replace(" ", "-")})
    return ids


def menu_entries(api: Capisco) -> list:
    flat = []

    def walk(nodes):
        for item in nodes or []:
            flat.append(item)
            walk(item.get("children"))
    walk(api.get("/api/menu/admin"))
    return flat


def publish_layout(api: Capisco, page_id: int, layout_json: str) -> None:
    api.post_raw_json(f"/api/appbuilder/v2/pages/{page_id}/layout?comment=demo%20pack", layout_json)
    api.post(f"/api/appbuilder/v2/pages/{page_id}/publish")


def ensure_menu(api: Capisco, apps: dict, page_ids: dict) -> None:
    flat = menu_entries(api)
    for app_name, application_id in apps.items():
        title, icon = model.MENU[app_name]
        section = next((i for i in flat if i.get("type") == "section" and i.get("applicationId") == application_id),
                       None)
        roles = [model.AGENT_ROLE] if app_name == model.DESK_APP["name"] else []
        body = {"title": title, "type": "section", "applicationId": application_id, "position": 10, "icon": icon,
                "visible": True, "roles": roles}
        section = api.put(f"/api/menu/admin/{section['id']}", {**section, **body}) if section \
            else api.post("/api/menu/admin", body)
        names = [n for n in model.PAGES if model.PAGE_APP[n] == app_name and n not in model.HIDDEN_PAGES]
        for position, name in enumerate(names, start=1):
            path = f"/appbuilder/{page_ids[name]}/view"
            entry = next((i for i in flat if i.get("type") == "item" and i.get("path") == path), None)
            body = {"title": name, "type": "item", "path": path, "parentId": section["id"],
                    "applicationId": application_id, "position": position * 10, "icon": model.MENU_ICONS[name],
                    "visible": True, "roles": roles}
            api.put(f"/api/menu/admin/{entry['id']}", {**entry, **body}) if entry else api.post("/api/menu/admin",
                                                                                                  body)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db-host", default="127.0.0.1")
    parser.add_argument("--db-port", default=os.environ.get("DEMO_DB_PORT", "55440"))
    parser.add_argument("--db-name", default="demo")
    parser.add_argument("--skip-ontology", action="store_true", help="keep the published ontology as it is")
    args = parser.parse_args()
    api = from_env()
    ensure_app_roles(api)
    workspace = ensure_workspace(api)
    ws = workspace["id"]
    set_environment(api, {"DESK_DB_HOST": args.db_host, "DESK_DB_PORT": args.db_port, "DESK_DB_NAME": args.db_name,
                          "DESK_READER_USER": model.READER_ROLE, "DESK_WRITER_USER": model.WRITER_ROLE}, ws)
    reader = upsert_data_source(api, model.READER_SOURCE, os.environ["DESK_READER_PASSWORD"], ws)
    writer = upsert_data_source(api, model.WRITER_SOURCE, os.environ["DESK_WRITER_PASSWORD"], ws)
    datasets = {spec["name"]: upsert_dataset(api, spec, reader, ws) for spec in model.DATASETS}
    flows = {body["name"]: upsert_workflow(api, body, ws) for body in workflows.definitions(writer)}
    if not args.skip_ontology:
        ontology.detect(api, reader)
        ontology.decide(api)
        ontology.publish(api)
        ontology.follow_tables(api)
    # The ontology's types bring their own datasets (named after their tables); the CMDB list links through them.
    datasets.update({d["name"]: d["id"] for d in api.get(f"/api/datasets?workspaceId={ws}")})
    apps = {spec["name"]: upsert_application(api, spec, ws) for spec in model.APPLICATIONS}
    page_ids = ensure_pages(api, apps)
    for name, layout_json in pages.layouts(datasets, page_ids).items():
        publish_layout(api, page_ids[name], layout_json)
    ensure_menu(api, apps, page_ids)
    for spec in model.APPLICATIONS:
        first = next(n for n in model.PAGES if model.PAGE_APP[n] == spec["name"])
        api.put(f"/api/applications/{apps[spec['name']]}", {**api.find("/api/applications", id=apps[spec['name']]),
                                                            "startPath": f"/appbuilder/{page_ids[first]}/view"})
    current = next(w for w in api.get("/api/workspaces") if w["key"] == model.WORKSPACE["key"])
    api.put(f"/api/workspaces/{ws}", {**current, **model.WORKSPACE, "applicationIds": list(apps.values()),
                                      "startPath": f"/appbuilder/{page_ids[model.START_PAGE]}/view"})
    print({"workspace": ws, "datasources": [reader, writer], "datasets": datasets, "workflows": flows,
           "applications": apps, "pages": page_ids})


if __name__ == "__main__":
    main()
