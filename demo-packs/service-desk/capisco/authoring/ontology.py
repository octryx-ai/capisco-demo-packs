"""Builds the Service Desk ontology from Capisco's detection on the pack database and publishes it.

Detection (POST /api/ontology/admin/workspaces/service-desk/detections on the reader data source) proposes types for
the keyed tables, the five is-a links of the CI kinds to Configuration item (their tables share its key), the
dependency n:m relation (ci_relations) and the CI class and category trees (parent_code). There is no time event: a
ticket's history is its conversation in Capisco. This module accepts what the pages need, rejects the rest, names
everything, picks icons, adds the object actions, the ticket's record fields and the taxonomy Business impact they
choose from, then publishes. The staging export carries the published
ontology (ontology/service-desk.json).
"""
from __future__ import annotations

import io
import json
import time
import zipfile

import content_model as model

TYPES = {
    # key: (name, plural, icon, title column, property labels)
    "configuration_item": ("Configuration item", "Configuration items", "Boxes", "name",
                           {"ci_id": "CI", "class_code": "CI class", "location_id": "Site", "owner_team": "Owner team",
                            "installed_on": "Installed"}),
    # Kinds are titled by their key, so Capisco names them by the super type's title column (name).
    "service": ("Service", "Services", "Layers", "ci_id", {"ci_id": "CI", "service_hours": "Service hours",
                                                       "customer_facing": "Customer-facing"}),
    "application": ("Application", "Applications", "AppWindow", "ci_id", {"ci_id": "CI", "platform": "Platform"}),
    "server": ("Server", "Servers", "Server", "ci_id", {"ci_id": "CI", "os_family": "Operating system", "cpu_cores": "CPU cores",
                                                    "memory_gb": "Memory GB", "ip_address": "IP address"}),
    "database": ("Database", "Databases", "Database", "ci_id", {"ci_id": "CI", "size_gb": "Size GB", "backup_policy": "Backup"}),
    "network_device": ("Network device", "Network devices", "Router", "ci_id",
                       {"ci_id": "CI", "device_kind": "Device", "ip_address": "IP address", "port_count": "Ports"}),
    "location": ("Location", "Locations", "MapPin", "name", {"country_code": "Country"}),
    "ticket": ("Ticket", "Tickets", "Ticket", "title", {"ticket_id": "Ticket", "category_code": "Category",
                                                       "team_id": "Team", "ci_id": "CI", "problem_id": "Problem",
                                                       "change_id": "Change", "opened_at": "Opened",
                                                       "resolve_due_at": "Resolution due",
                                                       "response_due_at": "First answer due",
                                                       "conversation_ref": "Conversation"}),
    "problem": ("Problem", "Problems", "Bug", "title", {"problem_id": "Problem", "ci_id": "CI",
                                                       "category_code": "Category", "team_id": "Team"}),
    "change": ("Change", "Changes", "CalendarClock", "title", {"change_id": "Change", "ci_id": "CI",
                                                              "team_id": "Team", "change_kind": "Kind"}),
    "team": ("Team", "Teams", "Users", "name", {}),
    "agent": ("IT agent", "IT agents", "Headset", "display_name", {"username": "User name"}),
    "requester": ("Staff member", "Staff", "User", "display_name", {"username": "User name",
                                                                    "location_id": "Site"}),
}
# Bookkeeping of the workflows; nothing a reader needs to see.
HIDDEN_COLUMNS = {"last_actor"}
REJECTED_TYPES = {"category", "ci_class", "generation", "sla_policy", "mail_route", "desk_setting"}
RELATIONS = {
    "configuration_item_configuration_items": ("Depends on", "Needed by"),
    "configuration_item_location": ("Site", "Configuration items"),
    "configuration_item_team": ("Owner team", "Configuration items"),
    "ticket_ci": ("Configuration item", "Tickets"),
    "ticket_problem": ("Problem", "Incidents"),
    "ticket_change": ("Related change", "Tickets"),
    "ticket_team": ("Team", "Tickets"),
    "ticket_agent": ("Assignee", "Assigned tickets"),
    "ticket_requester": ("Requester", "Tickets"),
    "problem_ci": ("Configuration item", "Problems"),
    "problem_team": ("Team", "Problems"),
    "problem_agent": ("Owner", "Problems owned"),
    "change_ci": ("Configuration item", "Changes"),
    "change_team": ("Team", "Changes"),
    "change_problem": ("Fixes problem", "Changes"),
    "agent_team": ("Team", "Agents"),
    "requester_location": ("Site", "Staff"),
}
TAXONOMIES = {"ci_class": "CI class", "category": "Ticket category", "business_impact": "Business impact"}
ACTIONS = {"ticket": [{"key": "escalate", "label": "Escalate", "workflow": model.WF_ESCALATE, "icon": "Siren"}]}
# Record fields that Capisco keeps for a ticket (no table column), saved through the type's save workflow.
FIELDS = {"ticket": (model.TICKET_FIELDS, model.WF_SAVE_FIELDS)}
MANUAL_TAXONOMIES = [model.IMPACT_TAXONOMY]


def detect(api, source_id: int) -> dict:
    ws = model.WORKSPACE["key"]
    job = api.post(f"/api/ontology/admin/workspaces/{ws}/detections", {"dataSourceId": source_id})
    for _ in range(90):
        job = api.get(f"/api/ontology/admin/detections/{job['id']}")
        if job.get("state") not in ("RUNNING", "QUEUED"):
            break
        time.sleep(1)
    if job.get("state") != "DONE":
        raise SystemExit(f"ontology detection did not finish: {job}")
    return job


def decide(api) -> dict:
    """Accepts and rejects the suggestions, then edits names, icons, labels and actions of the draft."""
    ws = model.WORKSPACE["key"]
    draft = api.get(f"/api/ontology/admin/workspaces/{ws}")["draft"]["model"]
    decisions = [
        ("type", [t["key"] for t in draft["objectTypes"] if t["key"] in TYPES], "ACCEPTED"),
        ("type", [t["key"] for t in draft["objectTypes"] if t["key"] not in TYPES], "REJECTED"),
        ("relation", [r["key"] for r in draft["relations"] if r["key"] in RELATIONS], "ACCEPTED"),
        ("relation", [r["key"] for r in draft["relations"] if r["key"] not in RELATIONS], "REJECTED"),
        ("taxonomy", [t["key"] for t in draft["taxonomies"] if t["key"] in TAXONOMIES], "ACCEPTED"),
        ("taxonomy", [t["key"] for t in draft["taxonomies"] if t["key"] not in TAXONOMIES], "REJECTED"),
        ("timeEvent", [e["key"] for e in draft["timeEvents"]], "REJECTED"),
        ("specialization", [s["key"] for s in draft["specializations"]
                            if s.get("superType") == "configuration_item"], "ACCEPTED"),
        ("specialization", [s["key"] for s in draft["specializations"]
                            if s.get("superType") != "configuration_item"], "REJECTED"),
    ]
    for kind, keys, decision in decisions:
        if keys:
            api.post(f"/api/ontology/admin/workspaces/{ws}/draft/decisions",
                     {"kind": kind, "keys": keys, "decision": decision})
    draft = api.get(f"/api/ontology/admin/workspaces/{ws}")["draft"]["model"]
    for item in draft["objectTypes"]:
        if item["key"] not in TYPES:
            continue
        name, plural, icon, title, labels = TYPES[item["key"]]
        item.update(name=name, plural=plural, icon=icon, actions=ACTIONS.get(item["key"], []))
        if title:
            item["titleColumn"] = title
        if item["key"] in FIELDS and not item.get("fields"):
            # Keys come from the labels (business_impact, supplier_case, ...) and stay once published.
            item["fields"], item["fieldsWorkflow"] = [dict(f) for f in FIELDS[item["key"]][0]], FIELDS[item["key"]][1]
        for prop in item["properties"]:
            prop["label"] = labels.get(prop["column"], prop["label"])
            if prop.get("taxonomy") and prop["taxonomy"] not in TAXONOMIES:
                prop["taxonomy"] = None
            if prop["column"] == "country_code":
                prop["kind"] = "COUNTRY"
            if prop["column"] in HIDDEN_COLUMNS:
                prop["visible"] = False
    for relation in draft["relations"]:
        if relation["key"] in RELATIONS:
            relation["forwardName"], relation["backwardName"] = RELATIONS[relation["key"]]
    for taxonomy in draft["taxonomies"]:
        if taxonomy["key"] in TAXONOMIES:
            taxonomy["name"] = TAXONOMIES[taxonomy["key"]]
    present = {t["key"] for t in draft["taxonomies"]}
    draft["taxonomies"] += [dict(t) for t in MANUAL_TAXONOMIES if t["key"] not in present]
    api.put(f"/api/ontology/admin/workspaces/{ws}/draft", draft)
    return api.get(f"/api/ontology/admin/workspaces/{ws}")["draft"]


def sync_properties(api, types: list) -> bool:
    """Brings each accepted type's properties in line with its table; True when something changed."""
    ws = next(w for w in api.get("/api/workspaces") if w["key"] == model.WORKSPACE["key"])["id"]
    datasets = {d["name"]: d["id"] for d in api.get(f"/api/datasets?workspaceId={ws}")}
    changed = False
    for item in types:
        if item["key"] not in TYPES or item.get("datasetKey") not in datasets:
            continue
        columns = api.post(f"/api/datasets/{datasets[item['datasetKey']]}/query",
                           {"query": f"SELECT * FROM {model.S}.{item['table']}", "limit": 1}).get("columns") or []
        labels = TYPES[item["key"]][4]
        kept = [p for p in item["properties"] if p["column"] in columns]
        known = {p["column"] for p in kept}
        added = [{"column": c, "label": labels.get(c, c.replace("_", " ").capitalize()), "kind": "TEXT",
                  "visible": c not in HIDDEN_COLUMNS, "dataType": "text"} for c in columns if c not in known]
        if columns and (added or len(kept) != len(item["properties"])):
            item["properties"] = kept + added
            changed = True
    return changed


def follow_tables(api) -> bool:
    """A new detection keeps an accepted type as it was, and a draft edit cannot add or remove properties, so a
    column added to or dropped from a table after the first detection would never reach the type. The published
    model is therefore synced with the tables and imported again as an ontology file (a new version)."""
    ws = model.WORKSPACE["key"]
    published = api.get(f"/api/ontology/admin/workspaces/{ws}").get("published") or {}
    if not published or not sync_properties(api, published.get("objectTypes") or []):
        return False
    document = {"ownerWorkspace": ws, "workspace": ws, "model": published}
    manifest = {"counts": {"ontology": 1}, "failed": [], "kinds": [], "scope": {"workspace": ws}}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("capisco/manifest.json", json.dumps(manifest))
        archive.writestr(f"capisco/ontology/{ws}.json", json.dumps(document))
    api.upload("/api/staging/import", "ontology.zip", buffer.getvalue(),
               {"mirror": "false", "publish": "true", "force": "true"})
    return True


def publish(api) -> dict:
    return api.post(f"/api/ontology/admin/workspaces/{model.WORKSPACE['key']}/publish")


def type_datasets(api, workspace_id: int) -> dict:
    """Type key -> the dataset that accepting the type created in the workspace."""
    draft = api.get(f"/api/ontology/admin/workspaces/{model.WORKSPACE['key']}")
    model_ = (draft.get("draft") or {}).get("model") or {"objectTypes": draft.get("published", {}).get("objectTypes", [])}
    names = {t["key"]: t.get("datasetKey") for t in model_["objectTypes"]}
    found = {d["name"]: d["id"] for d in api.get(f"/api/datasets?workspaceId={workspace_id}")}
    return {key: found.get(name) for key, name in names.items() if name}
