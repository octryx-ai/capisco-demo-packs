"""Checks the exported Capisco content: ZIP and content/ agree, no secrets, every button runs a workflow, the agent
workflows are closed to staff, conversations come from Capisco's conversation store, answers go out as mail and notes
never do, the CAB approval needs a second person, and the ontology travels with the CMDB."""
from __future__ import annotations

import json
import re
import zipfile

import change_flows
import content_model as model
import export_content
import mail_flows
import pages
import workflows
from conftest import PACK_DIR

CAPISCO = PACK_DIR / "capisco"
ZIP = CAPISCO / "service-desk.zip"
OPEN_TO_STAFF = {model.WF_REOPEN, model.WF_RATE}
EXTENSIONS = {"conversation.add-message", "conversation.add-note", "mail.send", "conversation.watch",
              "conversation.link-record", "targets.clock", "object.set-fields", "event.emit"}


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


def components():
    for name, layout in layouts().items():
        for container in layout["containers"]:
            for component in container["components"]:
                yield name, component


def test_zip_and_unpacked_copy_are_identical():
    root = CAPISCO / "content" / "capisco"
    assert {str(p.relative_to(root)): p.read_text(encoding="utf-8") for p in root.rglob("*.json")} == zip_files()


def test_export_holds_only_this_pack():
    files = zip_files()
    assert {path.split("/")[0] for path in files} <= {"manifest.json", "applications", "datasets", "datasources",
                                                      "environment", "menu", "ontology", "pages", "workflows",
                                                      "workspaces", "calendars", "service-targets", "snippets",
                                                      "event-triggers"}
    assert export_content.foreign({p: json.loads(t) for p, t in files.items() if p != "manifest.json"}) == []
    assert export_content.case_clashes(files) == []
    assert sorted(d["name"] for d in documents("pages")) == sorted(model.PAGES)
    assert sorted(d["name"] for d in documents("workflows")) == sorted(model.WORKFLOWS)
    assert {d["name"] for d in model.DATASETS} <= {d["name"] for d in documents("datasets")}
    from deskworld.org import SLA
    assert {d["name"] for d in documents("service-targets")} == set(model.policies(SLA))
    assert {d["name"] for d in documents("snippets")} == {s["name"] for s in model.SNIPPETS}
    assert {(d["triggerType"], d["workflowName"]) for d in documents("event-triggers")} == \
        {(event, name) for name, event in model.EVENT_WORKFLOWS.items()}
    [calendar] = documents("calendars")
    assert calendar["name"] == model.CALENDAR["name"] and calendar["time_zone"] == "Asia/Bangkok"


def test_workspace_travels_with_its_start_page_and_the_agent_role():
    start = next(p["uuid"] for p in documents("pages") if p["name"] == model.START_PAGE)
    [workspace] = documents("workspaces")
    assert workspace["key"] == model.WORKSPACE["key"] and workspace["startPath"] == f"/appbuilder/{start}/view"
    roles = {a["name"]: a["roles"] for a in documents("applications")}
    assert roles == {model.DESK_APP["name"]: [model.AGENT_ROLE], model.PORTAL_APP["name"]: []}
    for item in documents("menu"):
        expected = [model.AGENT_ROLE] if item["applicationName"] == model.DESK_APP["name"] else []
        assert item["roles"] == expected, item["title"]


def test_no_secrets_and_no_addresses_travel():
    files = zip_files()
    assert export_content.secret_problems(files, []) == []
    text = "\n".join(files.values())
    assert not re.search(r"https?://\d", text) and "jdbc:postgresql://1" not in text
    for source in documents("datasources"):
        assert source["_secretsTravel"] is False and "password" not in source
        assert "${" in source["username"] and "${" in source["connectionUrl"]


def test_every_button_runs_a_workflow():
    """Owner rule: buttons, grid actions, card actions and form submits all start a Capisco workflow."""
    datasets = {d["name"] for d in documents("datasets")}
    seen = set()
    for name, layout in layouts().items():
        for query in layout["queries"]:
            if query.get("kind") == "provider":
                assert query["providerId"] in ("conversation.entries", "conversation.watchers"), (name, query["name"])
            else:
                assert query["datasetId"] in datasets, (name, query["name"])
    for name, component in components():
        props = component["properties"]
        assert not props.get("serverAction"), (name, component["id"])
        if component["type"] == "button":
            assert props["mainAction"]["workflowName"] in model.WORKFLOWS, (name, component["id"])
            seen.add(props["mainAction"]["workflowName"])
        if component["type"] == "formbuilder":
            seen.add(json.loads(props["schema"])["workflowName"])
        if component["type"] == "conversation" and props.get("entryActions") != "none":  # Send and Add note
            assert props["workflowName"] in model.WORKFLOWS, (name, component["id"])
            seen.add(props["workflowName"])
        for action in json.loads(props.get("actionButtons") or "[]"):
            assert action["actionType"] == "workflow" and action["workflow"] in model.WORKFLOWS, (name, action)
            seen.add(action["workflow"])
    # Every workflow has a button, but the one the mail module starts, the ones Capisco's events start and the save
    # workflow of the ticket fields (the ontology type names it; the fields widget runs it).
    assert seen == set(model.WORKFLOWS) - {model.WF_MAIL_IN, model.WF_SAVE_FIELDS, *model.EVENT_WORKFLOWS}


def test_ticket_page_is_conversation_first():
    """The conversation takes the two thirds on the left; the sidebar holds properties, actions and context."""
    ticket = {c["id"]: c for name, c in components() if name == "Ticket"}
    talk = ticket["tk-conversation"]
    assert (talk["column"], talk["columnSpan"]) == (0, 8)
    props = talk["properties"]
    assert props["workflowName"] == model.WF_REPLY and props["queryName"] == "conversation"
    [query] = [q for q in layouts()["Ticket"]["queries"] if q["name"] == "conversation"]
    assert (query["kind"], query["providerId"], query["contextQuery"]) == ("provider", "conversation.entries", "ticket")
    assert query["params"] == {"conversation": "${conversation_ref}"}
    assert "has_conversation" in props["visibleWhen"] and "has_conversation" in ticket["tk-archive"]["properties"][
        "visibleWhen"]
    assert set(props["entryActions"].split(",")) == {"reply", "replyAll", "note"}
    send = json.loads(props["workflowInput"])
    assert send["ticket_id"] == "${param.ticket_id}" and send["reply_to"] == "${entry.id}"
    assert ticket["tk-conversation-closed"]["properties"]["entryActions"] == "none"
    side = {cid for cid, c in ticket.items() if c["column"] >= 8 and cid.startswith("tk-")}
    assert {"tk-status", "tk-priority", "tk-sla-red", "tk-properties", "tk-assign", "tk-resolve", "tk-escalate",
            "tk-link", "tk-watchers", "tk-graph", "tk-related", "tk-same-ci"} <= side
    buttons = {ticket[i]["properties"]["mainAction"]["workflowName"] for i in ("tk-assign", "tk-resolve",
                                                                               "tk-escalate", "tk-link")}
    assert buttons == {model.WF_ASSIGN, model.WF_RESOLVE, model.WF_ESCALATE, model.WF_LINK}


def test_portal_conversation_comes_from_the_store_read_only():
    """The store shows a portal user (role EXTERNAL) public messages of their own conversations; the page cannot
    write: the requester answers by mail."""
    layout = layouts()["Self-service portal"]
    [query] = [q for q in layout["queries"] if q["name"] == "conversation"]
    assert (query["providerId"], query["contextQuery"]) == ("conversation.entries", "chosen")
    [chosen] = [q for q in layout["queries"] if q["name"] == "chosen"]
    assert "${user.username}" in chosen["sql"]
    portal = {c["id"]: c for name, c in components() if name == "Self-service portal"}
    props = portal["pt-conversation"]["properties"]
    assert props["entryActions"] == "none" and props["newMessage"] is False and "workflowName" not in props
    assert json.loads(props["kindMap"]) == {"in": "out", "out": "in"}
    assert not any(c["type"] == "formbuilder" for c in portal.values())  # tickets come from mail


def test_mail_flows():
    """New mail opens a ticket and gets an automatic confirmation; answers are mail, notes are not."""
    graph = mail_flows.mail_received(1)
    nodes = {n["id"]: n for n in graph["nodes"]}
    assert nodes["start"]["data"]["allowedRoles"] == ["ADMIN"]
    assert nodes["open"]["data"]["configuration"]["query"].startswith("INSERT")
    confirm = nodes["confirm"]["data"]
    assert confirm["extensionType"] == "mail.send" and confirm["configuration"]["automatic"] == "true"
    assert confirm["configuration"]["identity"] == "${identity.data.0.value}"
    assert "desk_settings" in nodes["identity"]["data"]["configuration"]["query"]
    reply = {n["id"]: n for n in mail_flows.reply(1)["nodes"]}
    edges = {(e["source"], e.get("sourceHandle")): e["target"] for e in mail_flows.reply(1)["edges"]}
    assert reply[edges[("route", "branch-4")]]["data"]["extensionType"] == "conversation.add-note"
    send = reply["send"]["data"]["configuration"]
    assert send["automatic"] == "false" and send["parentEntryId"] == "${reply_value}"
    assert "[' || t.ticket_id || ']" in reply["who"]["data"]["configuration"]["query"]  # ticket number in subject


def test_no_history_table():
    """What happens on a ticket is written into its conversation, never into a table of the pack."""
    for name, graph in graphs().items():
        for node in json.loads(graph["nodes"]):
            assert "ticket_events" not in json.dumps(node), (name, node["id"])
            if node["type"] == "extensionNode":
                assert node["data"]["extensionType"] in EXTENSIONS, (name, node["id"])
    for layout in layouts().values():
        assert "ticket_events" not in json.dumps(layout) and "ticket_conversation" not in json.dumps(layout)


def test_graphs_draw_icons_status_and_flags():
    found = 0
    for name, component in components():
        if component["type"] == "graph":
            props = component["properties"]
            assert props["nodeIcons"] == "true" and json.loads(props["typeIcons"]), name
            assert props["sourceHighlightField"] and props["badgeKind"] == "flag", name
            assert props["layout"] in ("cose", "radial", "concentric", "breadthfirst", "circle", "grid"), name
            found += 1
    assert found == 2


def test_agent_workflows_are_closed_to_staff():
    for name, graph in graphs().items():
        [start] = [n for n in json.loads(graph["nodes"]) if n["type"] == "startNode"]
        roles = start["data"].get("allowedRoles") or []
        if name in OPEN_TO_STAFF:
            assert roles == [], name
        elif name == model.WF_MAIL_IN or name in model.EVENT_WORKFLOWS:
            assert roles == ["ADMIN"]
        elif name == model.WF_SAVE_FIELDS:
            assert roles == [model.AGENT_ROLE, "ADMIN"], "the fields check each writer's rights themselves"
        else:
            assert roles == [model.AGENT_ROLE], name


def test_writes_go_through_the_writer_source_and_the_cab_needs_four_eyes():
    sources = {s["name"] for s in documents("datasources")}
    approvals = 0
    for name, graph in graphs().items():
        for node in json.loads(graph["nodes"]):
            config = node["data"].get("configuration", {})
            assert node["type"] not in ("httpRequestNode", "connectorNode"), (name, node["id"])
            if config.get("mode") == "write":
                assert re.match(r"\s*(INSERT|UPDATE)\b", config["query"], re.I), (name, node["id"])
            if node["type"] == "approvalNode":
                assert config["allowSelfApproval"] is False and config["requiredRoles"] == [model.CAB_ROLE]
                approvals += 1
    assert approvals == 1 and set(model.DATA_SOURCES) == sources


def kinds(flow: dict) -> dict:
    """Node id -> extension type (or node type) of a workflow definition."""
    return {n["id"]: n["data"].get("extensionType") or n["type"] for n in flow["nodes"]}


def test_mail_received_ties_the_conversation_and_starts_the_targets():
    flow = mail_flows.mail_received(1)
    found = kinds(flow)
    assert found["link"] == "conversation.link-record" and found["targets"] == "targets.clock"
    nodes = {n["id"]: n["data"]["configuration"] for n in flow["nodes"]}
    assert nodes["targets"]["operation"] == "start" and nodes["targets"]["policy"] == "${open.data.0.policy}"
    assert "${targets.clocks.resolution.dueAt}" in nodes["due"]["parameters"]
    assert nodes["resume"]["operation"] == "resume" and nodes["reopen_clock"]["operation"] == "reopen"
    assert "initcap(kind) || ' ' || priority AS policy" in nodes["open"]["query"]


def test_policies_match_the_desk_targets():
    from deskworld.org import SLA
    policies = model.policies(SLA)
    assert set(policies) == {model.policy_name(k, p) for k, p in SLA}
    assert policies["Incident P1"]["calendar"] is None, "a critical incident counts around the clock"
    assert policies["Request P4"]["calendar"] == model.CALENDAR["name"]
    assert [t["minutes"] for t in policies["Incident P2"]["targets"]] == list(SLA[("incident", "P2")])


def test_target_events_escalate_and_reopen_without_a_user():
    graphs_ = graphs()
    for name in model.EVENT_WORKFLOWS:
        assert name in graphs_, name
    flows = {f["name"]: f for f in workflows.definitions(1)}
    assert "target.breached" == model.EVENT_WORKFLOWS[model.WF_BREACHED]
    assert kinds(flows[model.WF_REOPENED])["again"] == "targets.clock"
    announce = next(n for n in flows[model.WF_REOPEN]["nodes"] if n["id"] == "announce")
    assert announce["data"]["configuration"]["name"] == model.REOPENED_EVENT
    assert model.EVENT_WORKFLOWS[model.WF_REOPENED] == "event." + model.REOPENED_EVENT
    wait = {n["id"]: n["data"]["configuration"] for n in flows[model.WF_WAIT]["nodes"]}
    assert wait["pause"]["operation"] == "pause"
    assert kinds(flows[model.WF_ASSIGN])["watch"] == "conversation.watch"
    escalate = {n["id"]: n["data"]["configuration"] for n in flows[model.WF_ESCALATE]["nodes"]}
    assert escalate["retarget"]["operation"] == "change" and escalate["retarget"]["policy"] == "${escalate.data.0.policy}"


def test_ontology_travels_with_the_cmdb_types_taxonomies_and_ticket_fields():
    [ontology] = documents("ontology")
    assert ontology["workspace"] == model.WORKSPACE["key"]
    content = ontology["model"]
    accepted = {t["name"] for t in content["objectTypes"] if t["status"] == "ACCEPTED"}
    assert {"Service", "Application", "Server", "Database", "Network device", "Location",
            "Configuration item", "Ticket", "Problem", "Change"} <= accepted
    assert {t["name"] for t in content["taxonomies"] if t["status"] == "ACCEPTED"} == {"CI class", "Ticket category",
                                                                                      "Business impact"}
    ticket = next(t for t in content["objectTypes"] if t["key"] == "ticket")
    assert [f["key"] for f in ticket["fields"]] == ["business_impact", "supplier_case", "loan_device", "follow_up_on",
                                                    "workaround_in_place", "cost_thb"]
    assert ticket["fieldsWorkflow"] == model.WF_SAVE_FIELDS
    cost = ticket["fields"][-1]
    assert cost["readers"] == cost["editors"] == "BUILDERS", "only builders see the cost"
    is_a = {(s["subType"], s["superType"]) for s in content["specializations"] if s["status"] == "ACCEPTED"}
    assert is_a == {(kind, "configuration_item") for kind in ("service", "application", "server", "database",
                                                              "network_device")}
    datasets = {d["name"] for d in documents("datasets")}
    for item in content["objectTypes"]:
        if item["status"] == "ACCEPTED" and not item.get("abstractType"):
            assert item["datasetKey"] in datasets, item["key"]


def test_layouts_build_from_the_model():
    ids = {name: index for index, name in enumerate(model.PAGES, 1)}
    datasets = {d["name"]: index for index, d in enumerate(model.DATASETS, 1)}
    datasets.update({name: 100 + index for index, name in enumerate(("configuration_items", "tickets"))})
    built = pages.layouts(datasets, ids)
    assert set(built) == set(model.PAGES)
    for name, text in built.items():
        for query in json.loads(text)["queries"]:
            # Only server-filled values reach SQL: filters, page parameters and the signed-in user.
            for placeholder in re.findall(r"\$\{([^}]+)}", query["sql"]):
                assert placeholder.split(".")[0] in ("filter", "param", "user"), (name, placeholder)


def test_cab_decision_touches_only_its_own_request():
    """A reload restarts the change numbers; a decision must not reach a newer change with the same number."""
    nodes = {n["id"]: n for n in change_flows.request_change(1)["nodes"]}
    for node_id in ("approve", "reject", "lapse"):
        config = nodes[node_id]["data"]["configuration"]
        assert change_flows.SAME_REQUEST in config["query"] and "${create.data.0.request_key}" in config["parameters"]
    assert "request_key" in nodes["create"]["data"]["configuration"]["query"]
