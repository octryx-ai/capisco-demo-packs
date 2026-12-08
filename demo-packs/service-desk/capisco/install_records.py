"""What the desk keeps in Capisco besides pages and workflows: the desk-hours calendar, one service target policy per
kind and priority, the team's snippets and the event triggers of Target at risk, Target missed and Ticket reopened.
They travel in service-desk.zip (Capisco's staging carries them with the workspace); this step checks them after the
import and sets what is missing or different, so a Capisco whose staging does not carry them yet gets them too. Each
step is idempotent (by name); uninstall removes what it added.
"""
from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "authoring"), str(HERE.parent)]

import content_model as model  # noqa: E402
from deskworld.org import SLA  # noqa: E402

NOTE = "Service Desk demo pack"


def ensure_calendar(api) -> str:
    body = dict(model.CALENDAR)
    found = next((c for c in api.get("/api/business-calendars") if c.get("name") == body["name"]), None)
    if found:
        api.put(f"/api/business-calendars/{found['id']}", {**found, **body})
        return f"{body['name']} kept ({body['timeZone']}, 07:00-22:00 every day)"
    api.post("/api/business-calendars", body)
    return f"{body['name']} created ({body['timeZone']}, 07:00-22:00 every day)"


def ensure_policies(api) -> str:
    """An unchanged definition changes nothing; a changed one is a new version (running clocks keep theirs)."""
    ws = model.WORKSPACE["key"]
    versions = []
    for name, definition in model.policies(SLA).items():
        saved = api.put(f"/api/service-targets/policies/{quote(name)}?workspace={ws}",
                        {"definition": definition, "note": NOTE})
        versions.append(f"{name} v{saved.get('version')}")
    return ", ".join(versions)


def ensure_snippets(api, workspace: int) -> str:
    present = {s.get("name"): s for s in api.get(f"/api/conversation-snippets?workspaceId={workspace}")
               if not s.get("personal")}
    notes = []
    for snippet in model.SNIPPETS:
        body = {"workspaceId": workspace, "name": snippet["name"], "language": "en", "body": snippet["body"],
                "prompts": snippet["prompts"], "personal": False}
        if snippet["name"] in present:
            api.put(f"/api/conversation-snippets/{present[snippet['name']]['id']}", body)
            notes.append(snippet["name"] + " kept")
        else:
            api.post("/api/conversation-snippets", body)
            notes.append(snippet["name"] + " created")
    return ", ".join(notes)


def ensure_triggers(api, flows: dict) -> str:
    """One subscription per event workflow (Messaging > Triggers); older ones of the same workflow are replaced."""
    notes = []
    subscriptions = api.get("/api/messaging/subscriptions")
    for name, event in model.EVENT_WORKFLOWS.items():
        workflow = flows[name]
        mine = [s for s in subscriptions if s.get("workflowId") == workflow]
        if any(s.get("triggerType") == event for s in mine):
            notes.append(f"{event} -> {name} kept")
            continue
        for old in mine:
            api.delete(f"/api/messaging/subscriptions/{old['id']}")
        api.post("/api/messaging/subscriptions", {"triggerType": event, "workflowId": workflow, "accountId": None})
        notes.append(f"{event} -> {name}")
    return ", ".join(notes)


def install(api, workspace: int, flows: dict) -> list:
    return [("calendar", ensure_calendar(api)), ("service targets", ensure_policies(api)),
            ("snippets", ensure_snippets(api, workspace)), ("event triggers", ensure_triggers(api, flows))]


def uninstall(api, workspace: int | None, flow_ids: set) -> list:
    """Retires the policies (running clocks stay as history), deletes the snippets and the event subscriptions. The
    calendar stays: other workspaces may count in it."""
    notes = []
    for sub in api.get("/api/messaging/subscriptions"):
        if sub.get("workflowId") in flow_ids and sub.get("triggerType") in model.EVENT_WORKFLOWS.values():
            api.delete(f"/api/messaging/subscriptions/{sub['id']}")
            notes.append("trigger " + sub["triggerType"] + " removed")
    if workspace is None:
        return notes
    ws = model.WORKSPACE["key"]
    for policy in api.get(f"/api/service-targets/policies?workspace={ws}"):
        if policy.get("active"):
            api.delete(f"/api/service-targets/policies/{quote(policy['name'])}?workspace={ws}")
            notes.append(f"policy {policy['name']} retired")
    names = {s["name"] for s in model.SNIPPETS}
    for snippet in api.get(f"/api/conversation-snippets?workspaceId={workspace}"):
        if snippet.get("name") in names and not snippet.get("personal"):
            api.delete(f"/api/conversation-snippets/{snippet['id']}")
            notes.append(f"snippet {snippet['name']} deleted")
    return notes
