"""Installs (or removes) the Industrial Intelligence content into a running Capisco.

install:   demo DB roles -> import preview -> staging import of industrial-intelligence.zip -> connection values and
           data source credentials -> workflow active -> workspace -> page check through the viewer path.
uninstall: removes the workspace, application, pages, menu, workflow, datasets, data sources and variables
           (--drop-db-roles also drops the two database roles).
check:     only the page check.
Environment: CAPISCO_URL, CAPISCO_ADMIN_USER (admin), CAPISCO_ADMIN_PASSWORD, CAPISCO_ADMIN_INITIAL_PASSWORD
(only for a fresh Capisco), IIOT_DSN or DEMO_DB_PORT (owner connection to the demo DB), optional
IIOT_READER_PASSWORD / IIOT_WRITER_PASSWORD (else generated for new roles and kept on re-runs; never printed).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "authoring"))

import content_model as model  # noqa: E402
import install_db  # noqa: E402
import page_check  # noqa: E402
from build_content import retire_pages  # noqa: E402
from capisco_api import Capisco, CapiscoError, from_env  # noqa: E402

ZIP_PATH = HERE / "industrial-intelligence.zip"


def say(step: str, detail="") -> None:
    print(f"[capisco-install] {step}" + (f": {detail}" if detail != "" else ""), flush=True)


def explicit_passwords() -> dict:
    """Role passwords given in the environment; without them new roles get random ones and existing ones are kept."""
    given = {install_db.READER: os.environ.get("IIOT_READER_PASSWORD"),
             install_db.WRITER: os.environ.get("IIOT_WRITER_PASSWORD")}
    return {role: value for role, value in given.items() if value}


def import_content(api: Capisco, force: bool) -> set:
    """Previews and imports the ZIP; returns the names of data sources that existed here before."""
    payload = ZIP_PATH.read_bytes()
    preview = api.upload("/api/staging/import/preview", ZIP_PATH.name, payload, {"mirror": "false"})
    summary = preview.get("summary", {})
    say("import preview", f"{json.dumps(summary)}, conflicts {preview.get('conflictCount', 0)}")
    # Without a staging baseline Capisco counts every new object as a conflict; that is only safe to force when
    # nothing that exists here would change.
    # A data source "changed" only by variables without a value here is fine: this installer sets them next.
    changed = [f"{i['kind']} {i['name'] or i['id']}" for i in preview.get("items", []) if i.get("verdict") == "changed"
               and not (i.get("note") == "needsValue" and all(str(f).startswith("variables:") for f in i["fields"]))]
    if preview.get("conflictCount") and changed and not force:
        raise SystemExit("the import would overwrite objects changed here: " + ", ".join(changed[:10])
                         + " - re-run with --force to overwrite them")
    use_force = force or bool(preview.get("conflictCount"))
    result = api.upload("/api/staging/import", ZIP_PATH.name, payload,
                        {"mirror": "false", "publish": "true", "force": "true" if use_force else "false"})
    if isinstance(result, dict) and result.get("error"):
        raise SystemExit("import failed: " + str(result["error"]))
    say("import", json.dumps({k: result.get(k) for k in ("created", "updated", "skipped", "notes") if k in result}))
    return {i["name"] for i in preview.get("items", []) if i.get("kind") == "datasources" and i.get("verdict") != "new"}


def set_connection(api: Capisco, db: dict, known: dict, existed: set) -> None:
    """Connection values as variables, then per data source: port, a known password, a working connection."""
    values = {"IIOT_DB_HOST": db["host"], "IIOT_DB_PORT": str(db["port"]), "IIOT_DB_NAME": db["database"],
              "IIOT_READER_USER": install_db.READER, "IIOT_WRITER_USER": install_db.WRITER}
    for name, description in model.ENVIRONMENT.items():
        api.post("/api/environment-variables", {"name": name, "description": description, "secret": False,
                                                 "value": values[name]})
    for name, spec in model.DATA_SOURCES.items():
        source = api.find("/api/datasources", name=name)
        if not source:
            raise SystemExit(f"data source '{name}' missing after the import")
        body = {key: value for key, value in source.items() if key not in ("id", "createdAt", "updatedAt")}
        body.update(port=int(db["port"]), sourceType="DATABASE", password=known.get(spec["role"]))
        api.put(f"/api/datasources/{source['id']}", body)
        test = api.post(f"/api/datasources/{source['id']}/test-connection", {})
        if not test.get("success") and spec["role"] not in known:
            # Capisco holds no working password for an existing role: give the role a new one.
            body["password"] = known[spec["role"]] = install_db.rotate_password(spec["role"])
            api.put(f"/api/datasources/{source['id']}", body)
            test = api.post(f"/api/datasources/{source['id']}/test-connection", {})
        if name in existed and spec["role"] in known:
            say("note", f"'{name}' has a new password; Capisco keeps the write connection of a data source until "
                        "it restarts, so restart Capisco before approving work orders")
        if not test.get("success"):
            raise SystemExit(f"connection test of '{name}' failed: {test.get('message') or test}")
        say("data source", f"{name} -> {spec['role']} (connection test ok)")


def activate_workflow(api: Capisco) -> int:
    workflow = api.find("/api/workflows", name=model.WORKFLOW_NAME)
    if not workflow:
        raise SystemExit("workflow missing after the import")
    if workflow.get("draftVersion"):
        api.post(f"/api/workflows/{workflow['id']}/publish", {"comment": "installed by the demo pack"})
    if not api.get(f"/api/workflows/{workflow['id']}").get("active"):
        api.put(f"/api/workflows/{workflow['id']}/toggle-status")
    return workflow["id"]


def ensure_workspace(api: Capisco) -> int:
    application = api.find("/api/applications", name=model.APPLICATION["name"])
    if not application:
        raise SystemExit("application missing after the import")
    body = {**model.WORKSPACE, "applicationIds": [application["id"]]}
    existing = next((w for w in api.get("/api/workspaces") if w["key"] == model.WORKSPACE["key"]), None)
    saved = api.put(f"/api/workspaces/{existing['id']}", body) if existing else api.post("/api/workspaces", body)
    return saved["id"]


def our_pages(api: Capisco) -> dict:
    application = api.find("/api/applications", name=model.APPLICATION["name"])
    if not application:
        return {}
    pages = api.get(f"/api/appbuilder/v2/applications/{application['id']}/pages")
    by_name = {p["name"]: p["id"] for p in pages}
    return {name: by_name[name] for name in model.PAGES if name in by_name}


def run_page_check(api: Capisco) -> bool:
    pages = our_pages(api)
    missing = [name for name in model.PAGES if name not in pages]
    reports = page_check.check_pages(api, pages)
    for name, report in reports.items():
        rows = ", ".join(f"{q}={r['rows'] if r['ok'] else 'ERROR ' + r['error']}"
                         for q, r in report["queries"].items())
        say("page " + ("ok" if report["ok"] else "FAILED"), f"{name} (static errors {report['staticErrors']}): {rows}")
    if missing:
        say("pages missing", ", ".join(missing))
    return not missing and all(r["ok"] for r in reports.values())


def database_target(args) -> dict:
    """Where Capisco reaches the demo DB: the owner DSN's host/port unless --db-host/--db-port say otherwise."""
    dsn = urlparse(install_db.demo_dsn())
    return {"host": args.db_host or dsn.hostname or "127.0.0.1", "port": args.db_port or dsn.port or 5432,
            "database": (dsn.path or "/demo").lstrip("/") or "demo"}


def install(args) -> int:
    target = database_target(args)
    roles = install_db.ensure_roles(explicit_passwords())
    say("database roles", f"{install_db.READER}, {install_db.WRITER} in '{roles['database']}'"
                          + (f" (created {', '.join(roles['created'])})" if roles["created"] else " (grants renewed)"))
    problems = install_db.check_boundaries()
    if problems:
        raise SystemExit("role boundary check failed: " + "; ".join(problems))
    say("role boundaries", "reader is read-only, writer limited to work_orders.status/approved_by")
    api = from_env()
    existed = import_content(api, args.force)
    set_connection(api, target, roles["passwords"], existed)
    application = api.find("/api/applications", name=model.APPLICATION["name"])
    retired = retire_pages(api, application["id"]) if application else []
    if retired:
        say("retired pages removed", ", ".join(retired) + " (replaced by Machine 360)")
    say("workflow", f"'{model.WORKFLOW_NAME}' active (id {activate_workflow(api)})")
    say("workspace", f"'{model.WORKSPACE['name']}' (id {ensure_workspace(api)})")
    ok = run_page_check(api)
    say("done" if ok else "done with page check failures", f"open {api.base} -> workspace {model.WORKSPACE['name']}")
    return 0 if ok else 1


def delete_quietly(api: Capisco, path: str) -> bool:
    try:
        api.delete(path)
        return True
    except CapiscoError as error:
        say("could not delete", f"{path}: HTTP {error.status}")
        return False


def uninstall(args) -> int:
    api = from_env()
    for workspace in api.get("/api/workspaces"):
        if workspace["key"] == model.WORKSPACE["key"]:
            delete_quietly(api, f"/api/workspaces/{workspace['id']}")
    application = api.find("/api/applications", name=model.APPLICATION["name"])
    if application:
        menu = []

        def walk(nodes):
            for node in nodes or []:
                menu.append(node)
                walk(node.get("children"))
        walk(api.get("/api/menu/admin"))
        for item in sorted((m for m in menu if m.get("applicationId") == application["id"]),
                           key=lambda m: m.get("type") == "section"):
            delete_quietly(api, f"/api/menu/admin/{item['id']}")
        for page_id in our_pages(api).values():
            delete_quietly(api, f"/api/appbuilder/v2/pages/{page_id}")
        delete_quietly(api, f"/api/applications/{application['id']}")
    workflow = api.find("/api/workflows", name=model.WORKFLOW_NAME)
    if workflow:
        delete_quietly(api, f"/api/workflows/{workflow['id']}")
    for spec in model.DATASETS:
        dataset = api.find("/api/datasets", name=spec["name"])
        if dataset:
            delete_quietly(api, f"/api/datasets/{dataset['id']}")
    kept = []
    for name in model.DATA_SOURCES:
        source = api.find("/api/datasources", name=name)
        if source and not delete_quietly(api, f"/api/datasources/{source['id']}"):
            kept.append(name)
    for variable in api.get("/api/environment-variables"):
        if variable["name"] in model.ENVIRONMENT:
            delete_quietly(api, f"/api/environment-variables/{variable['id']}")
    say("removed", "workspace, application, pages, menu, workflow, datasets, variables"
                   + ("" if kept else ", data sources"))
    if kept:
        # Capisco keeps a query log per data source and refuses the delete while entries exist.
        say("kept", f"{', '.join(kept)}: Capisco refuses to delete a data source with query-log entries; its "
                    "housekeeping removes them after 14 days, then run uninstall again"
                    + ("; with the database roles dropped they cannot connect." if args.drop_db_roles else "."))
    if args.drop_db_roles:
        say("database roles dropped", ", ".join(install_db.drop_roles()) or "none present")
    else:
        say("database roles kept", "they belong to the demo database; DROP_ROLES=1 removes them")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Industrial Intelligence content for Capisco")
    parser.add_argument("command", choices=("install", "uninstall", "check"))
    parser.add_argument("--db-host", help="demo DB host as Capisco sees it (default: host of the owner DSN)")
    parser.add_argument("--db-port", type=int, help="demo DB port as Capisco sees it")
    parser.add_argument("--force", action="store_true", help="overwrite local changes to the imported objects")
    parser.add_argument("--drop-db-roles", action="store_true",
                        help="uninstall: also drop the two database roles and end their sessions")
    args = parser.parse_args()
    if args.command == "install":
        return install(args)
    if args.command == "uninstall":
        return uninstall(args)
    return 0 if run_page_check(from_env()) else 1


if __name__ == "__main__":
    sys.exit(main())
