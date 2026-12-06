"""Installs (or removes) the Digital Banking content into a running Capisco.

install:   demo DB role -> egress policy check -> service connections -> REST connectors imported from the services'
           OpenAPI documents -> staging import of digital-banking.zip (workspace included) -> data source credentials
           -> workflows active -> optional second person for four-eyes -> connector and page checks.
           Needs Capisco 0.0.3 or newer and the two mock services (make mocks) or real services with the same API.
uninstall: removes the workspace, application, pages, menu, workflows, datasets, data source, variables, connectors,
           service connections and the demo approver (--drop-db-roles also drops the database role).
check:     connector and page checks only.
Environment: CAPISCO_URL, CAPISCO_ADMIN_USER (admin), CAPISCO_ADMIN_PASSWORD, CAPISCO_ADMIN_INITIAL_PASSWORD (only for
a fresh Capisco), BANK_DSN or DEMO_DB_PORT (owner connection to the demo DB), LEDGER_API_URL / RISK_API_URL (default
http://127.0.0.1:55441 / :55442), LEDGER_API_KEY / RISK_API_KEY (default: data/mocks/keys.env), optional
BANK_READER_PASSWORD and DEMO_APPROVER_PASSWORD. Secrets are never printed.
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

import connectors  # noqa: E402
import content_model as model  # noqa: E402
import install_db  # noqa: E402
import page_check  # noqa: E402
from capisco_api import Capisco, CapiscoError, from_env  # noqa: E402

ZIP_PATH = HERE / "digital-banking.zip"
APPROVER = "payments.approver"


def say(step: str, detail="") -> None:
    print(f"[capisco-install] {step}" + (f": {detail}" if detail != "" else ""), flush=True)


def check_policy(api: Capisco) -> None:
    """Prints the installation's egress policy and whether each service's host may be called."""
    policy = api.get("/api/connectors")["policy"]
    say("egress policy", json.dumps({k: policy[k] for k in ("allowedHosts", "internalHosts", "allowPrivateNetworks",
                                                             "allowExternal")}))
    for name in model.SERVICE_CONNECTIONS:
        host = urlparse(connectors.base_url(name)).hostname
        if policy["allowedHosts"] and host not in policy["allowedHosts"] and host not in ("127.0.0.1", "localhost"):
            raise SystemExit(connectors.explain_refusal(CapiscoError("GET", "/api/connectors", 403, {
                "message": f"{host} is not on the installation's allow list"}), name))


def import_content(api: Capisco, force: bool) -> None:
    payload = ZIP_PATH.read_bytes()
    preview = api.upload("/api/staging/import/preview", ZIP_PATH.name, payload, {"mirror": "false"})
    say("import preview", f"{json.dumps(preview.get('summary', {}))}, conflicts {preview.get('conflictCount', 0)}")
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


def set_connection(api: Capisco, db: dict, password: str | None) -> None:
    values = {"BANK_DB_HOST": db["host"], "BANK_DB_PORT": str(db["port"]), "BANK_DB_NAME": db["database"],
              "BANK_READER_USER": model.READER_ROLE}
    for name, description in model.ENVIRONMENT.items():
        api.post("/api/environment-variables", {"name": name, "description": description, "secret": False,
                                                 "value": values[name]})
    source = api.find("/api/datasources", name=model.READER_SOURCE)
    if not source:
        raise SystemExit(f"data source '{model.READER_SOURCE}' missing after the import")
    body = {key: value for key, value in source.items() if key not in ("id", "createdAt", "updatedAt")}
    body.update(sourceType="DATABASE", password=password)
    api.put(f"/api/datasources/{source['id']}", body)
    test = api.post(f"/api/datasources/{source['id']}/test-connection", {})
    if not test.get("success") and not password:
        body["password"] = install_db.rotate_password()
        api.put(f"/api/datasources/{source['id']}", body)
        test = api.post(f"/api/datasources/{source['id']}/test-connection", {})
    if not test.get("success"):
        raise SystemExit(f"connection test of '{model.READER_SOURCE}' failed: {test.get('message') or test}")
    say("data source", f"{model.READER_SOURCE} -> {model.READER_ROLE} (connection test ok)")


def activate_workflows(api: Capisco) -> dict:
    ids = {}
    for name in model.WORKFLOWS:
        workflow = api.find("/api/workflows", name=name)
        if not workflow:
            raise SystemExit(f"workflow '{name}' missing after the import")
        if workflow.get("draftVersion"):
            api.post(f"/api/workflows/{workflow['id']}/publish", {"comment": "installed by the demo pack"})
        if not api.get(f"/api/workflows/{workflow['id']}").get("active"):
            api.put(f"/api/workflows/{workflow['id']}/toggle-status")
        ids[name] = workflow["id"]
    return ids


def our_pages(api: Capisco) -> dict:
    application = api.find("/api/applications", name=model.APPLICATION["name"])
    if not application:
        return {}
    by_name = {p["name"]: p["id"] for p in api.get(f"/api/appbuilder/v2/applications/{application['id']}/pages")}
    return {name: by_name[name] for name in model.PAGES if name in by_name}


def check_workspace(api: Capisco) -> int:
    workspace = next((w for w in api.get("/api/workspaces") if w["key"] == model.WORKSPACE["key"]), None)
    start = our_pages(api).get(model.START_PAGE)
    if not workspace or not start or workspace.get("startPath") != f"/appbuilder/{start}/view":
        raise SystemExit(f"workspace '{model.WORKSPACE['name']}' or its start page did not arrive with the import; "
                         "this content needs Capisco 0.0.3 or newer")
    return workspace["id"]


def ensure_approver(api: Capisco) -> str:
    """A second person for the four-eyes release (only with DEMO_APPROVER_PASSWORD).

    Role ALL_TENANTS lets a plain user see approvals of runs that an administrator started (Capisco shows an approval
    only to someone whose tenants cover the run)."""
    password = os.environ.get("DEMO_APPROVER_PASSWORD")
    if not password:
        return "not created (set DEMO_APPROVER_PASSWORD to create one)"
    if len(password) < 12:
        raise SystemExit("DEMO_APPROVER_PASSWORD needs at least 12 characters")
    found = next((u for u in api.get("/api/users") if u.get("username") == APPROVER), None)
    if found:
        return f"{APPROVER} exists (password unchanged)"
    temporary = connectors.secrets_token()
    api.post("/api/users", {"username": APPROVER, "email": f"{APPROVER}@example.org", "password": temporary,
                            "firstName": "Payments", "lastName": "Approver", "roles": ["USER", "ALL_TENANTS"]})
    Capisco(api.base).login(APPROVER, password, temporary)
    return f"{APPROVER} created (roles USER, ALL_TENANTS)"


def run_checks(api: Capisco) -> bool:
    results = connectors.check(api)
    failed = {k: v for k, v in results.items() if isinstance(v, str)}
    say("connector check " + ("ok" if not failed else "FAILED"),
        f"{len(results) - len(failed)} of {len(results)} READ operations answered"
        + (": " + json.dumps(failed) if failed else ""))
    pages = our_pages(api)
    missing = [name for name in model.PAGES if name not in pages]
    reports = page_check.check_pages(api, pages)
    for name, report in reports.items():
        rows = ", ".join(f"{q}={r['rows'] if r['ok'] else 'ERROR ' + r['error']}" for q, r in report["queries"].items())
        say("page " + ("ok" if report["ok"] else "FAILED"), f"{name} (static errors {report['staticErrors']}): {rows}")
    if missing:
        say("pages missing", ", ".join(missing))
    return not failed and not missing and all(r["ok"] for r in reports.values())


def database_target(args) -> dict:
    dsn = urlparse(install_db.demo_dsn())
    return {"host": args.db_host or dsn.hostname or "127.0.0.1", "port": args.db_port or dsn.port or 5432,
            "database": (dsn.path or "/demo").lstrip("/") or "demo"}


def install(args) -> int:
    role = install_db.ensure_role(os.environ.get("BANK_READER_PASSWORD"))
    say("database role", f"{model.READER_ROLE} in '{role['database']}'" + (" (created)" if role["created"] else
                                                                            " (grants renewed)"))
    problems = install_db.check_boundaries()
    if problems:
        raise SystemExit("role boundary check failed: " + "; ".join(problems[:10]))
    say("role boundary", "reader may only read schemas banking and banking_cockpit")
    api = from_env()
    check_policy(api)
    for name, url in connectors.ensure_service_connections(api).items():
        say("service connection", f"{name} -> {url} (key stored encrypted, header X-API-Key)")
    for ref, count in connectors.register(api).items():
        say("connector", f"{ref}: {count} operations imported from the OpenAPI document")
    import_content(api, args.force)
    set_connection(api, database_target(args), role["password"])
    say("workflows", ", ".join(f"'{n}' active (id {i})" for n, i in activate_workflows(api).items()))
    say("workspace", f"'{model.WORKSPACE['name']}' opens {model.START_PAGE} (id {check_workspace(api)})")
    say("second person", ensure_approver(api))
    ok = run_checks(api)
    say("done" if ok else "done with check failures", f"open {api.base} -> workspace {model.WORKSPACE['name']}")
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
            for item in nodes or []:
                menu.append(item)
                walk(item.get("children"))
        walk(api.get("/api/menu/admin"))
        for item in sorted((m for m in menu if m.get("applicationId") == application["id"]),
                           key=lambda m: m.get("type") == "section"):
            delete_quietly(api, f"/api/menu/admin/{item['id']}")
        for page_id in our_pages(api).values():
            delete_quietly(api, f"/api/appbuilder/v2/pages/{page_id}")
        delete_quietly(api, f"/api/applications/{application['id']}")
    for name in model.WORKFLOWS:
        workflow = api.find("/api/workflows", name=name)
        if workflow:
            delete_quietly(api, f"/api/workflows/{workflow['id']}")
    for spec in model.DATASETS:
        dataset = api.find("/api/datasets", name=spec["name"])
        if dataset:
            delete_quietly(api, f"/api/datasets/{dataset['id']}")
    source = api.find("/api/datasources", name=model.READER_SOURCE)
    if source:
        delete_quietly(api, f"/api/datasources/{source['id']}")
    for variable in api.get("/api/environment-variables"):
        if variable["name"] in model.ENVIRONMENT:
            delete_quietly(api, f"/api/environment-variables/{variable['id']}")
    say("connectors and service connections removed", ", ".join(connectors.remove(api)) or "none present")
    approver = next((u for u in api.get("/api/users") if u.get("username") == APPROVER), None)
    if approver:
        delete_quietly(api, f"/api/users/{approver['id']}")
        say("removed", APPROVER)
    say("removed", "workspace, application, pages, menu, workflows, datasets, data source, variables")
    if args.drop_db_roles:
        say("database role dropped", model.READER_ROLE if install_db.drop_role() else "none present")
    else:
        say("database role kept", "it belongs to the demo database; DROP_ROLES=1 removes it")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Digital Banking content for Capisco")
    parser.add_argument("command", choices=("install", "uninstall", "check"))
    parser.add_argument("--db-host", help="demo DB host as Capisco sees it (default: host of the owner DSN)")
    parser.add_argument("--db-port", type=int, help="demo DB port as Capisco sees it")
    parser.add_argument("--force", action="store_true", help="overwrite local changes to the imported objects")
    parser.add_argument("--drop-db-roles", action="store_true", help="uninstall: also drop the database role")
    args = parser.parse_args()
    if args.command == "install":
        return install(args)
    if args.command == "uninstall":
        return uninstall(args)
    return 0 if run_checks(from_env()) else 1


if __name__ == "__main__":
    sys.exit(main())
