"""Installs (or removes) the Service Desk content into a running Capisco.

install:   database roles (reader, writer) -> app roles IT_AGENT, CAB_MEMBER, EXTERNAL -> staging import of
           service-desk.zip (workspace, applications, pages, menu, datasets, data sources, workflows and the
           published ontology) -> data source credentials -> workflows active -> ontology check -> team groups,
           optional demo people -> mail (mailbox, SMTP profile, identity, signatures, Mail received trigger;
           install_mail.py) -> desk-hours calendar, service target policies, snippets and event triggers
           (install_records.py) -> page checks. Needs a Capisco with the conversation store, service targets and the
           mail module, the quickstart
           loaded (make quickstart) and a mail server (make mail-up, or DESK_IMAP_* / DESK_SMTP_* for a real one).
uninstall: removes the workspace and everything the import brought, the mail settings, the demo people, the app roles,
           the tenant, the snippets and event triggers; the policies are retired (--drop-db-roles also drops the two
           database roles).
check:     page checks only.
Environment: CAPISCO_URL, CAPISCO_ADMIN_USER (admin), CAPISCO_ADMIN_PASSWORD, CAPISCO_ADMIN_INITIAL_PASSWORD (only for
a fresh Capisco), DESK_DSN or DEMO_DB_PORT (owner connection to the demo DB), optional DESK_READER_PASSWORD,
DESK_WRITER_PASSWORD, DEMO_USER_PASSWORD, DESK_MAIL_PASSWORD and the DESK_IMAP_* / DESK_SMTP_* values. Secrets are
never printed.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "authoring"))

import content_model as model  # noqa: E402
import install_db  # noqa: E402
import install_mail  # noqa: E402
import install_records  # noqa: E402
import page_check  # noqa: E402
from capisco_api import Capisco, CapiscoError, from_env  # noqa: E402

ZIP_PATH = HERE / "service-desk.zip"
# What detection and the authoring decisions publish (ontology.py); the installer checks the import brought it.
ONTOLOGY_TYPES = 13
ONTOLOGY_TAXONOMIES = {"CI class", "Ticket category", "Business impact"}


def say(step: str, detail="") -> None:
    print(f"[capisco-install] {step}" + (f": {detail}" if detail != "" else ""), flush=True)


def ensure_app_roles(api: Capisco) -> str:
    """App roles are installation-wide and not part of a staging export."""
    present = {r.get("roleName") for r in api.get("/api/app-roles")}
    notes = []
    for name, description in {**model.APP_ROLES, model.PORTAL_ROLE: model.PORTAL_ROLE_DESCRIPTION}.items():
        if name not in present:
            api.post("/api/app-roles", {"roleName": name, "description": description, "technical": False})
        notes.append(f"{name} " + ("exists" if name in present else "created"))
    return ", ".join(notes)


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


def set_connections(api: Capisco, db: dict, passwords: dict) -> None:
    values = {"DESK_DB_HOST": db["host"], "DESK_DB_PORT": str(db["port"]), "DESK_DB_NAME": db["database"],
              "DESK_READER_USER": model.READER_ROLE, "DESK_WRITER_USER": model.WRITER_ROLE}
    for name, description in model.ENVIRONMENT.items():
        api.post("/api/environment-variables", {"name": name, "description": description, "secret": False,
                                                 "value": values[name]})
    for name, spec in model.DATA_SOURCES.items():
        source = api.find("/api/datasources", name=name)
        if not source:
            raise SystemExit(f"data source '{name}' missing after the import")
        body = {key: value for key, value in source.items() if key not in ("id", "createdAt", "updatedAt")}
        password = passwords.get(spec["role"])
        body.update(sourceType="DATABASE", password=password)
        api.put(f"/api/datasources/{source['id']}", body)
        test = api.post(f"/api/datasources/{source['id']}/test-connection", {})
        if not test.get("success") and not password:
            # The role existed with a password nobody here knows: give it a new one.
            body["password"] = install_db.rotate_password(spec["role"])
            api.put(f"/api/datasources/{source['id']}", body)
            test = api.post(f"/api/datasources/{source['id']}/test-connection", {})
        if not test.get("success"):
            raise SystemExit(f"connection test of '{name}' failed: {test.get('message') or test}")
        say("data source", f"{name} -> {spec['role']} (connection test ok)")


def workspace_id(api: Capisco) -> int | None:
    found = next((w for w in api.get("/api/workspaces") if w["key"] == model.WORKSPACE["key"]), None)
    return found["id"] if found else None


def our_workflows(api: Capisco) -> dict:
    ws = workspace_id(api)
    listed = api.get(f"/api/workflows?workspaceId={ws}") if ws else api.get("/api/workflows")
    return {w["name"]: w for w in listed if w["name"] in model.WORKFLOWS}


def activate_workflows(api: Capisco) -> dict:
    found = our_workflows(api)
    missing = [name for name in model.WORKFLOWS if name not in found]
    if missing:
        raise SystemExit(f"workflows missing after the import: {', '.join(missing)}")
    for name, workflow in found.items():
        if workflow.get("draftVersion"):
            api.post(f"/api/workflows/{workflow['id']}/publish", {"comment": "installed by the demo pack"})
        if not api.get(f"/api/workflows/{workflow['id']}").get("active"):
            api.put(f"/api/workflows/{workflow['id']}/toggle-status")
    return {name: found[name]["id"] for name in model.WORKFLOWS}


def our_pages(api: Capisco) -> dict:
    pages = {}
    for spec in model.APPLICATIONS:
        application = api.find("/api/applications", name=spec["name"])
        if application:
            pages.update({p["name"]: p["id"] for p in
                          api.get(f"/api/appbuilder/v2/applications/{application['id']}/pages")})
    return {name: pages[name] for name in model.PAGES if name in pages}


def check_workspace(api: Capisco) -> int:
    workspace = next((w for w in api.get("/api/workspaces") if w["key"] == model.WORKSPACE["key"]), None)
    start = our_pages(api).get(model.START_PAGE)
    if not workspace or not start or workspace.get("startPath") != f"/appbuilder/{start}/view":
        raise SystemExit(f"workspace '{model.WORKSPACE['name']}' or its start page did not arrive with the import; "
                         "this content needs Capisco 0.0.4 or newer")
    desk = api.find("/api/applications", name=model.DESK_APP["name"])
    if model.AGENT_ROLE not in (desk.get("roles") or []):
        raise SystemExit(f"application '{model.DESK_APP['name']}' arrived without its role {model.AGENT_ROLE}")
    return workspace["id"]


def check_ontology(api: Capisco) -> str:
    """The import publishes the ontology in the ZIP; its types read the datasets named after the tables."""
    answer = api.get(f"/api/ontology/admin/workspaces/{model.WORKSPACE['key']}")
    published = answer.get("published") or {}
    types = [t for t in published.get("objectTypes") or [] if t.get("status") == "ACCEPTED"]
    taxonomies = {t.get("name") for t in published.get("taxonomies") or [] if t.get("status") == "ACCEPTED"}
    if len(types) < ONTOLOGY_TYPES or not ONTOLOGY_TAXONOMIES <= taxonomies:
        raise SystemExit(f"ontology not published as expected: {len(types)} types, taxonomies {sorted(taxonomies)}")
    names = ", ".join(sorted(t["name"] for t in types))
    return f"{len(types)} object types ({names}), taxonomies {', '.join(sorted(taxonomies))}"


def ensure_people(api: Capisco, team_groups: dict) -> list:
    """The demo people (only with DEMO_USER_PASSWORD): two IT agents and one store manager; see content_model.

    Their mail address is the one in the desk's data (user@valunthi.example): Capisco's conversation store knows a
    portal user as a participant of a conversation by it. Agents join the IT staff group and their team's group (the
    team signature); the store manager holds the role EXTERNAL, so the portal shows her public messages only."""
    password = os.environ.get("DEMO_USER_PASSWORD")
    if not password:
        return ["not created (set DEMO_USER_PASSWORD to sign in as an agent, a CAB member or a store manager)"]
    if len(password) < 12:
        raise SystemExit("DEMO_USER_PASSWORD needs at least 12 characters")
    tenant = ensure_tenant(api)
    group = ensure_group(api)
    present = {u.get("username"): u for u in api.get("/api/users")}
    notes = []
    for person in model.DEMO_USERS:
        roles = ["USER"] + ([model.AGENT_ROLE] if person["agent"] else [model.PORTAL_ROLE]) + \
            ([model.CAB_ROLE] if person.get("cab") else [])
        groups = [{"id": group}, {"id": team_groups[person["team"]]}] if person["agent"] else []
        email = f"{person['username']}@{model.DESK_DOMAIN}"
        if person["username"] in present:
            user = present[person["username"]]
            held = {g.get("id") for g in user.get("groups") or []}
            wanted = {g["id"] for g in groups}
            if set(roles) - set(user.get("roles") or []) or user.get("assignedTenantId") != tenant \
                    or wanted - held or user.get("email") != email:
                api.put(f"/api/users/{user['id']}", {**{k: user.get(k) for k in ("username", "firstName",
                                                                                   "lastName")},
                                                      "email": email,
                                                      "roles": sorted(set(user.get("roles") or []) | set(roles)),
                                                      "groups": [{"id": g} for g in held | wanted],
                                                      "assignedTenantId": tenant})
            notes.append(f"{person['username']} exists (password unchanged)")
            continue
        temporary = secrets.token_urlsafe(18)
        api.post("/api/users", {"username": person["username"], "email": email,
                                "password": temporary, "firstName": person["firstName"],
                                "lastName": person["lastName"], "roles": roles, "groups": groups,
                                "assignedTenantId": tenant})
        Capisco(api.base).login(person["username"], password, temporary)
        notes.append(f"{person['username']} created ({', '.join(roles)}, tenant {model.TENANT['name']}): "
                     f"{person['what']}")
    return notes


def ensure_group(api: Capisco) -> int:
    """The group of the IT staff (see grant_object_reads)."""
    found = next((g for g in api.get("/api/groups") if g.get("name") == model.AGENT_GROUP["name"]), None)
    return (found or api.post("/api/groups", dict(model.AGENT_GROUP)))["id"]


def grant_object_reads(api: Capisco) -> str:
    """READ for the IT staff group on every dataset the published ontology reads.

    The object pages (CI 360, ticket and change objects) show a type only to someone whose group is on the access
    list of the type's dataset; an empty list means administrators only. Access lists do not travel in a staging
    export. Pages are not affected for others: the portal does not read these datasets."""
    group = ensure_group(api)
    published = api.get(f"/api/ontology/admin/workspaces/{model.WORKSPACE['key']}").get("published") or {}
    wanted = {t.get("datasetKey") for t in (published.get("objectTypes") or []) + (published.get("timeEvents") or [])
              if t.get("status") == "ACCEPTED" and t.get("datasetKey")}
    wanted |= {r.get("linkDatasetKey") for r in published.get("relations") or []
               if r.get("status") == "ACCEPTED" and r.get("linkDatasetKey")}
    granted = 0
    for dataset in api.get(f"/api/datasets?workspaceId={workspace_id(api)}"):
        if dataset["name"] not in wanted:
            continue
        acl = api.get(f"/api/datasets/{dataset['id']}/acl") or []
        if not any((entry.get("groupId") or (entry.get("group") or {}).get("id")) == group for entry in acl):
            api.post(f"/api/datasets/{dataset['id']}/acl", {"groupId": group, "accessType": "READ"})
            granted += 1
    return f"group '{model.AGENT_GROUP['name']}' reads the {len(wanted)} datasets of the object types" \
           f" ({granted} newly granted)"


def ensure_tenant(api: Capisco) -> int:
    """The fictional company as a Capisco tenant; the demo people are assigned to it."""
    found = next((t for t in api.get("/api/tenants") if t.get("name") == model.TENANT["name"]), None)
    return (found or api.post("/api/tenants", dict(model.TENANT)))["id"]


def run_checks(api: Capisco) -> bool:
    pages = our_pages(api)
    missing = [name for name in model.PAGES if name not in pages]
    reports = page_check.check_pages(api, pages)
    for name, report in reports.items():
        rows = ", ".join(f"{q}={r['rows'] if r['ok'] else 'ERROR ' + r['error']}" for q, r in report["queries"].items())
        say("page " + ("ok" if report["ok"] else "FAILED"), f"{name} (static errors {report['staticErrors']}): {rows}")
    if missing:
        say("pages missing", ", ".join(missing))
    return not missing and all(r["ok"] for r in reports.values())


def database_target(args) -> dict:
    dsn = urlparse(install_db.demo_dsn())
    return {"host": args.db_host or dsn.hostname or "127.0.0.1", "port": args.db_port or dsn.port or 5432,
            "database": (dsn.path or "/demo").lstrip("/") or "demo"}


def install(args) -> int:
    roles = install_db.ensure_roles({model.READER_ROLE: os.environ.get("DESK_READER_PASSWORD"),
                                     model.WRITER_ROLE: os.environ.get("DESK_WRITER_PASSWORD")})
    say("database roles", f"{model.READER_ROLE}, {model.WRITER_ROLE} in '{roles['database']}'"
        + (f" (created: {', '.join(roles['created'])})" if roles["created"] else " (grants renewed)"))
    problems = install_db.check_boundaries()
    if problems:
        raise SystemExit("role boundary check failed: " + "; ".join(problems[:10]))
    say("role boundaries", "reader only reads; writer adds tickets, staff, problems, changes and updates only the "
                           "columns a ticket or change action touches")
    api = from_env()
    say("app roles", ensure_app_roles(api))
    import_content(api, args.force)
    set_connections(api, database_target(args), roles["passwords"])
    flows = activate_workflows(api)
    say("workflows", f"{len(flows)} active: " + ", ".join(flows))
    say("workspace", f"'{model.WORKSPACE['name']}' opens {model.START_PAGE} (id {check_workspace(api)})")
    say("ontology", check_ontology(api))
    say("object pages", grant_object_reads(api))
    install_mail.require_module(api)
    for note in ensure_people(api, install_mail.ensure_team_groups(api)):
        say("demo people", note)
    for note in install_mail.install(api, check_workspace(api), ensure_tenant(api), flows[model.WF_MAIL_IN],
                                     install_db.note_setting):
        say("mail", note)
    say("mail", install_mail.personal_signature(api.base))
    for step, note in install_records.install(api, check_workspace(api), flows):
        say(step, note)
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
    ws = workspace_id(api)
    flows = our_workflows(api)
    for note in install_records.uninstall(api, ws, {f["id"] for f in flows.values()}):
        say("records", note)
    datasets = api.get(f"/api/datasets?workspaceId={ws}") if ws else []
    for note in install_mail.uninstall(api, ws):
        say("mail", note)
    menu = []

    def walk(nodes):
        for item in nodes or []:
            menu.append(item)
            walk(item.get("children"))
    walk(api.get("/api/menu/admin"))
    pages = our_pages(api)
    for spec in model.APPLICATIONS:
        application = api.find("/api/applications", name=spec["name"])
        if not application:
            continue
        for item in sorted((m for m in menu if m.get("applicationId") == application["id"]),
                           key=lambda m: m.get("type") == "section"):
            delete_quietly(api, f"/api/menu/admin/{item['id']}")
        for page in api.get(f"/api/appbuilder/v2/applications/{application['id']}/pages"):
            if page["name"] in pages:
                delete_quietly(api, f"/api/appbuilder/v2/pages/{page['id']}")
        delete_quietly(api, f"/api/applications/{application['id']}")
    for workflow in flows.values():
        delete_quietly(api, f"/api/workflows/{workflow['id']}")
    for dataset in datasets:
        delete_quietly(api, f"/api/datasets/{dataset['id']}")
    for name in model.DATA_SOURCES:
        source = api.find("/api/datasources", name=name)
        if source:
            delete_quietly(api, f"/api/datasources/{source['id']}")
    for variable in api.get("/api/environment-variables"):
        if variable["name"] in model.ENVIRONMENT:
            delete_quietly(api, f"/api/environment-variables/{variable['id']}")
    if ws:
        delete_quietly(api, f"/api/workspaces/{ws}")
    people = {p["username"] for p in model.DEMO_USERS}
    for user in api.get("/api/users"):
        if user.get("username") in people:
            delete_quietly(api, f"/api/users/{user['id']}")
            say("removed", user["username"])
    for role in api.get("/api/app-roles"):
        if role.get("roleName") in model.APP_ROLES:
            delete_quietly(api, f"/api/app-roles/{role['id']}")
    tenant = next((t for t in api.get("/api/tenants") if t.get("name") == model.TENANT["name"]), None)
    if tenant:
        delete_quietly(api, f"/api/tenants/{tenant['id']}")
    group = next((g for g in api.get("/api/groups") if g.get("name") == model.AGENT_GROUP["name"]), None)
    if group:
        delete_quietly(api, f"/api/groups/{group['id']}")
    say("removed", "workspace, applications, pages, menu, workflows, datasets, data sources, "
                   f"variables, app roles {', '.join(model.APP_ROLES)}, group {model.AGENT_GROUP['name']}, "
                   f"tenant {model.TENANT['name']} (the role {model.PORTAL_ROLE} is Capisco's and stays)")
    say("conversations kept", "Capisco keeps conversations and sent mail as business data; they are not deleted")
    say("ontology kept", "Capisco 0.0.4 cannot delete a published ontology; it stays as an unused record of the deleted "
                         "workspace and a new install gets its own")
    if args.drop_db_roles:
        say("database roles dropped", ", ".join(install_db.drop_roles()) or "none present")
    else:
        say("database roles kept", "they belong to the demo database; DROP_ROLES=1 removes them")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Service Desk content for Capisco")
    parser.add_argument("command", choices=("install", "uninstall", "check"))
    parser.add_argument("--db-host", help="demo DB host as Capisco sees it (default: host of the owner DSN)")
    parser.add_argument("--db-port", type=int, help="demo DB port as Capisco sees it")
    parser.add_argument("--force", action="store_true", help="overwrite local changes to the imported objects")
    parser.add_argument("--drop-db-roles", action="store_true", help="uninstall: also drop the database roles")
    args = parser.parse_args()
    if args.command == "install":
        return install(args)
    if args.command == "uninstall":
        return uninstall(args)
    return 0 if run_checks(from_env()) else 1


if __name__ == "__main__":
    sys.exit(main())
