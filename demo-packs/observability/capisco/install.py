"""Installs the observability pack into a running Capisco (0.0.6 or later): one command, safe to repeat.

    CAPISCO_URL=... CAPISCO_ADMIN_PASSWORD=... python capisco/install.py [--with-sources]

Creates the two shops as tenants, the workspace Operations, the ClickHouse data source with its tenant column, one
dataset per OpenTelemetry table with its telemetry shape, a group and a demo user per shop, the workflow behind
"Open incident" and the Operations application with its pages. Every page reads through the telemetry providers.
"""
from __future__ import annotations

import base64
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from capisco_api import Capisco, CapiscoError, from_env  # noqa: E402
import pages  # noqa: E402

WORKSPACE = {"key": "operations", "name": "Operations", "description": "Logs, traces and metrics of Fernhill Books",
             "icon": "Activity", "color": "#147eb3", "sortOrder": 60}
TENANTS = [{"name": "Fernhill UK", "externalKey": "fernhill-uk"}, {"name": "Fernhill EU", "externalKey": "fernhill-eu"}]
SOURCE = "Fernhill telemetry (demo)"
TABLES = {"logs": "otel_logs", "spans": "otel_traces", "sums": "otel_metrics_sum", "gauges": "otel_metrics_gauge"}
GROUP = "Operations"
USERS = [("ops.uk", "Olivia", "Hart", "fernhill-uk"), ("ops.eu", "Elias", "Brandt", "fernhill-eu")]
APP = {"name": "Operations", "slug": "operations", "description": "Service map, logs and traces of Fernhill Books",
       "icon": "Activity", "color": "#147eb3", "type": "BUILDER", "active": True, "sortOrder": 60}
DESIGN = "1"


def clickhouse(query: str) -> str:
    port = os.environ.get("TELEMETRY_DB_HTTP_PORT", "55446")
    request = urllib.request.Request(f"http://127.0.0.1:{port}/?" + urllib.parse.urlencode({"query": query}))
    request.add_header("Authorization", "Basic " + base64.b64encode(b"demo:demo").decode())
    with urllib.request.urlopen(request, timeout=60) as answer:
        return answer.read().decode("utf-8")


def ensure_workspace(api: Capisco) -> int:
    found = next((w for w in api.get("/api/workspaces") if w["key"] == WORKSPACE["key"]), None)
    return (found or api.post("/api/workspaces", WORKSPACE))["id"]


def ensure_tenants(api: Capisco) -> dict:
    present = {t.get("externalKey"): t for t in api.get("/api/tenants")}
    return {t["externalKey"]: (present.get(t["externalKey"]) or api.post("/api/tenants", t))["id"] for t in TENANTS}


def ensure_source(api: Capisco, workspace: int) -> int:
    port = os.environ.get("TELEMETRY_DB_HTTP_PORT", "55446")
    body = {"name": SOURCE, "driverClass": "com.clickhouse.jdbc.ClickHouseDriver", "useCustomUrl": True,
            "connectionUrl": f"jdbc:clickhouse://127.0.0.1:{port}/otel", "host": "127.0.0.1", "port": int(port),
            "database": "otel", "username": "demo", "password": "demo", "sourceType": "DATABASE",
            "tenantColumn": "TenantId", "tenantKeyKind": "DATA_ID"}
    found = api.find("/api/datasources", name=SOURCE)
    saved = api.put(f"/api/datasources/{found['id']}", {**found, **body}) if found else api.post("/api/datasources", body)
    api.put(f"/api/workspace-ownership/data-source/{saved['id']}/assignments", {"workspaceIds": [workspace]})
    test = api.post(f"/api/datasources/{saved['id']}/test-connection", {})
    if not test.get("success"):
        raise SystemExit(f"connection test of '{SOURCE}' failed: {test.get('message') or test}")
    return saved["id"]


def columns(table: str) -> list:
    out = []
    for line in clickhouse(f"DESCRIBE TABLE otel.{table} FORMAT TSV").splitlines():
        name, kind = line.split("\t")[:2]
        if "." in name:
            continue  # nested Events/Links parts
        out.append({"name": name, "displayName": name, "dataType": kind, "active": True})
    return out


def ensure_datasets(api: Capisco, workspace: int, source: int, group: int) -> dict:
    present = {d["name"]: d for d in api.get(f"/api/datasets?workspaceId={workspace}")}
    out = {}
    for role, table in TABLES.items():
        body = {"name": table, "description": f"OpenTelemetry table otel.{table}", "type": "STATIC",
                "dataSourceId": source, "tableName": f"otel.{table}", "workspaceId": workspace, "global": False,
                "columns": columns(table)}
        found = present.get(table)
        saved = api.put(f"/api/datasets/{found['id']}", {**found, **body}) if found else api.post("/api/datasets", body)
        suggestion = api.get(f"/api/datasets/{saved['id']}/telemetry").get("suggestion")
        if not suggestion:
            raise SystemExit(f"{table} does not look like an OpenTelemetry table")
        api.put(f"/api/datasets/{saved['id']}/telemetry", suggestion)
        if not any((a.get("group") or {}).get("id") == group for a in api.get(f"/api/datasets/{saved['id']}/acl") or []):
            api.post(f"/api/datasets/{saved['id']}/acl", {"groupId": group, "accessType": "READ"})
        out[role] = f"dataset:{table}"
    return out


def ensure_people(api: Capisco, workspace: int, tenants: dict) -> int:
    group = api.find("/api/groups", name=GROUP) or api.post("/api/groups", {"name": GROUP, "description": "Operations staff"})
    password = os.environ.get("DEMO_USER_PASSWORD")
    present = {u.get("username"): u for u in api.get("/api/users")}
    for username, first, last, tenant in USERS:
        user = present.get(username)
        if user:
            held = {g.get("id") for g in user.get("groups") or []}
            if group["id"] not in held or user.get("assignedTenantId") != tenants[tenant]:
                api.put(f"/api/users/{user['id']}", {**{k: user.get(k) for k in ("username", "firstName", "lastName", "email")},
                                                     "roles": sorted(set(user.get("roles") or []) | {"USER"}),
                                                     "groups": [{"id": g} for g in held | {group["id"]}],
                                                     "assignedTenantId": tenants[tenant]})
            continue
        if not password:
            continue
        api.post("/api/users", {"username": username, "firstName": first, "lastName": last,
                                "email": f"{username}@fernhill.example", "password": password, "roles": ["USER"],
                                "groups": [{"id": group["id"]}], "assignedTenantId": tenants[tenant], "active": True})
    try:
        api.post(f"/api/workspaces/{workspace}/members", {"groupId": group["id"], "role": "USER"})
    except CapiscoError:
        pass  # already a member
    return group["id"]


def ensure_workflow(api: Capisco, workspace: int) -> None:
    name = "Open incident from log line"
    nodes = [{"id": "start", "type": "startNode", "position": {"x": 0, "y": 0}, "data": {"label": "Start", "configuration": {}}},
             {"id": "responseNode-1", "type": "responseNode", "position": {"x": 0, "y": 160},
              "data": {"label": "Incident", "configuration": {"responseTemplate": {
                  "message": "Incident opened for ${selectedRow.service}: ${selectedRow.body}",
                  "trace": "${selectedRow.trace_id}"}}}}]
    body = {"name": name, "description": "Opens an incident for a log line or span", "entryPoint": "start",
            "active": True, "nodes": nodes, "edges": [{"id": "e1", "source": "start", "target": "responseNode-1"}],
            "workspaceId": workspace}
    found = next((w for w in api.get(f"/api/workflows?workspaceId={workspace}") if w["name"] == name), None)
    saved = api.put(f"/api/workflows/{found['id']}", body) if found else api.post("/api/workflows", body)
    if api.get(f"/api/workflows/{saved['id']}").get("draftVersion"):
        api.post(f"/api/workflows/{saved['id']}/publish", {"comment": "observability pack"})


def ensure_pages(api: Capisco, workspace: int, datasets: dict, app_def: dict = APP, layouts=pages) -> dict:
    found = api.find("/api/applications", name=app_def["name"])
    app = found["id"] if found else api.post(f"/api/applications?workspaceId={workspace}", app_def)["id"]
    present = {p["name"]: p["id"] for p in api.get(f"/api/appbuilder/v2/applications/{app}/pages")}
    ids = {}
    for name in layouts.PAGES:
        ids[name] = present.get(name) or api.post(f"/api/appbuilder/v2/design/{DESIGN}/pages",
                                                   {"name": name, "applicationId": app})["id"]
        api.put(f"/api/appbuilder/v2/pages/{ids[name]}", {"name": name, "applicationId": app,
                                                          "slug": name.lower().replace(" ", "-")})
    for name, build in layouts.LAYOUTS.items():
        api.post_raw_json(f"/api/appbuilder/v2/pages/{ids[name]}/layout?comment=observability%20pack",
                          json.dumps(build(datasets, ids)))
        api.post(f"/api/appbuilder/v2/pages/{ids[name]}/publish")
    return ids


def main() -> None:
    api = from_env()
    workspace = ensure_workspace(api)
    tenants = ensure_tenants(api)
    source = ensure_source(api, workspace)
    group = ensure_people(api, workspace, tenants)
    datasets = ensure_datasets(api, workspace, source, group)
    ensure_workflow(api, workspace)
    ids = ensure_pages(api, workspace, datasets)
    base = os.environ.get("CAPISCO_URL", "")
    print(f"[observability] done: {base}/appbuilder/{ids['Overview']}/view (workspace {WORKSPACE['name']})")
    if "--with-sources" in sys.argv:
        import install_sources
        import pages_sources

        oss = ensure_pages(api, workspace, install_sources.ensure_connectors(api), install_sources.APP, pages_sources)
        print(f"[observability] open source stack: {base}/appbuilder/{oss['Overview']}/view")


if __name__ == "__main__":
    main()
