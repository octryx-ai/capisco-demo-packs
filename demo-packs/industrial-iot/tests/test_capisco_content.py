"""Checks the exported Capisco content: ZIP and content/ agree, no secrets, references resolve, grants stay narrow."""
from __future__ import annotations

import json
import re
import sys
import zipfile

from conftest import PACK_DIR

CAPISCO = PACK_DIR / "capisco"
sys.path.insert(0, str(CAPISCO))
sys.path.insert(0, str(CAPISCO / "authoring"))

import content_model as model  # noqa: E402
import export_content  # noqa: E402
import pages  # noqa: E402

ZIP = CAPISCO / "industrial-intelligence.zip"


def zip_files() -> dict:
    with zipfile.ZipFile(ZIP) as archive:
        return {name[len("capisco/"):]: archive.read(name).decode("utf-8") for name in archive.namelist()}


def documents(kind: str) -> list:
    return [json.loads(text) for path, text in zip_files().items()
            if path.startswith(kind + "/") and path.count("/") == kind.count("/") + 1]


def layouts() -> dict:
    """Page name -> parsed layout, joined over the page uuid."""
    names = {p["uuid"]: p["name"] for p in documents("pages")}
    return {names[d["pageUuid"]]: json.loads(d["layout"]) for d in documents("pages/layout")}


def test_zip_and_unpacked_copy_are_identical():
    unpacked = {str(p.relative_to(CONTENT)): p.read_text(encoding="utf-8")
                for CONTENT in [CAPISCO / "content" / "capisco"] for p in CONTENT.rglob("*.json")}
    assert unpacked == zip_files()


def test_export_holds_only_this_pack():
    files = zip_files()
    assert {path.split("/")[0] for path in files} <= {"manifest.json", "applications", "datasets", "datasources",
                                                      "environment", "menu", "pages", "workflows", "workspaces"}
    documents_by_path = {path: json.loads(text) for path, text in files.items() if path != "manifest.json"}
    assert export_content.foreign(documents_by_path) == []
    # A scoped export: its manifest covers no kind, so even a mirroring import deletes nothing in the target.
    assert json.loads(files["manifest.json"])["kinds"] == []
    assert [d["name"] for d in documents("applications")] == [model.APPLICATION["name"]]
    assert sorted(d["name"] for d in documents("datasets")) == sorted(d["name"] for d in model.DATASETS)
    assert sorted(d["name"] for d in documents("pages")) == sorted(model.PAGES)
    assert all(d["applicationName"] == model.APPLICATION["name"] for d in documents("menu"))
    assert [d["name"] for d in documents("workflows")] == [model.WORKFLOW_NAME]


def test_workspace_travels_with_its_start_page():
    cockpit = next(p["uuid"] for p in documents("pages") if p["name"] == model.START_PAGE)
    [workspace] = documents("workspaces")
    assert workspace["key"] == model.WORKSPACE["key"] and workspace["applications"] == [model.APPLICATION["name"]]
    assert workspace["startPath"] == f"/appbuilder/{cockpit}/view"


def test_no_secrets_travel():
    assert export_content.secret_problems(zip_files(), []) == []
    for source in documents("datasources"):
        assert source["_secretsTravel"] is False and "password" not in source
        for field in ("username", "connectionUrl"):
            assert "${" in source[field], (source["name"], field)
        # The custom URL carries host, port and database; nothing is left for the target to fill in.
        assert source["useCustomUrl"] is True and "_needsValueHere" not in source
    assert all(v["_valueTravels"] is False and "value" not in v for v in documents("environment"))


def test_layout_references_resolve():
    dataset_names = {d["name"] for d in documents("datasets")}
    page_uuids = {p["uuid"] for p in documents("pages")}
    for name, layout in layouts().items():
        assert {q["datasetId"] for q in layout["queries"]} <= dataset_names, name
        linked = set(re.findall(r'\\"pageId\\":\\"([0-9a-f-]{36})\\"', json.dumps(layout)))
        assert linked <= page_uuids, name
    buttons = [json.loads(c["properties"]["actionButtons"]) for c in
               (w for cont in layouts()["Work orders"]["containers"] for w in cont["components"])
               if c["properties"].get("actionButtons")]
    assert [b["workflow"] for group in buttons for b in group] == [model.WORKFLOW_NAME]


def test_exported_queries_match_the_authoring_source():
    """The export is what authoring/pages.py produces (page queries word for word)."""
    names = {p["name"]: p["uuid"] for p in documents("pages")}
    datasets = {d["name"]: d["name"] for d in model.DATASETS}
    built = pages.layouts(datasets, names)
    for name, layout in layouts().items():
        assert json.loads(built[name])["queries"] == layout["queries"], name


def test_workflow_writes_only_work_orders_through_the_writer():
    writer = next(d["uuid"] for d in documents("datasources") if d["name"] == model.WRITER_SOURCE)
    graph = documents("workflows/graph")[0]
    nodes = json.loads(graph["nodes"])
    for node in nodes:
        config = node["data"]["configuration"]
        if node["type"] == "dataQueryNode":
            assert config["dataSourceId"] == writer
            if config.get("mode") == "write":
                assert re.match(r"UPDATE industrial\.work_orders SET status = '(approved|rejected)'", config["query"])
                assert config["query"].endswith("AND status = 'proposed'")
        if node["type"] == "conditionalNode":
            assert all("input." not in b["condition"] for b in config["branches"])
    assert {e.get("sourceHandle") for e in json.loads(graph["edges"]) if e["source"] == "decide"} == \
        {"approved", "rejected", "expired"}


def test_approval_names_the_work_order():
    """Open approvals show which order a request is about: placeholders and summary fields from the grid row."""
    nodes = json.loads(documents("workflows/graph")[0]["nodes"])
    approval = next(n["data"]["configuration"] for n in nodes if n["type"] == "approvalNode")
    row_fields = set(pages.pages_lists.request_approval_action()["workflowFields"].split(","))
    used = set(re.findall(r"\$\{([a-z_]+)", approval["title"] + approval["description"]))
    assert "work_order_id" in used and used <= row_fields
    assert [f["path"] for f in approval["summaryFields"]][:2] == ["work_order_id", "asset_id"]
    assert {f["path"] for f in approval["summaryFields"]} <= row_fields


def test_role_grants_stay_narrow():
    grants = [line for line in (CAPISCO / "db_roles.sql").read_text(encoding="utf-8").splitlines()
              if line.startswith("GRANT")]
    for line in grants:
        assert not re.search(r"^GRANT ALL\b|\b(INSERT|DELETE|TRUNCATE)\b", line), line
    writer = [line for line in grants if "capisco_wo_writer" in line]
    assert writer == ["GRANT USAGE ON SCHEMA industrial TO capisco_wo_writer;",
                      "GRANT SELECT ON industrial.work_orders TO capisco_wo_writer;",
                      "GRANT UPDATE (status, approved_by) ON industrial.work_orders TO capisco_wo_writer;"]
    assert not any("UPDATE" in line for line in grants if "capisco_reader" in line)


def defined_relations() -> dict:
    """Tables of schema industrial and views of schema industrial_cockpit, as the pipeline SQL creates them."""
    sql = {path.name: path.read_text(encoding="utf-8") for path in (PACK_DIR / "pipelines").glob("*.sql")}
    tables = {name for text in sql.values() for name in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", text)}
    views = {view for file, text in sql.items() if file.startswith(("cockpit_", "machine_360"))
             for view in re.findall(r"CREATE VIEW (\w+)", text)}
    return {"industrial": tables, "industrial_cockpit": views}


def widgets(layout: dict) -> list:
    return [c for container in layout["containers"] for c in container["components"]]


def test_page_queries_read_only_existing_tables_and_views():
    known = defined_relations()
    for name, layout in layouts().items():
        for q in layout["queries"]:
            for schema, relation in re.findall(r"\b(industrial_cockpit|industrial)\.(\w+)", q["sql"]):
                assert relation in known[schema], (name, q["name"], f"{schema}.{relation}")
    control_room = " ".join(q["sql"] for q in layouts()["Control room"]["queries"])
    assert "industrial_cockpit.machine_day" in control_room


def test_widgets_name_existing_queries():
    for name, layout in layouts().items():
        queries = {q["name"] for q in layout["queries"]}
        for item in widgets(layout):
            props = item["properties"]
            used = [props.get("queryName"), props.get("eventsQuery")]
            used += [f.get("optionsQuery") for f in json.loads(props.get("filters") or "[]")]
            assert {u for u in used if u} <= queries, (name, item["id"])


def test_section_tabs_hold_their_widgets_and_load_lazily():
    """Every widget sits on an existing tab; queries shown only on a non-default tab wait until that tab opens."""
    for name in ("Reliability analysis", "Machine 360"):
        layout = layouts()[name]
        tabbed = [c for c in layout["containers"] if c.get("sectionTabs")]
        assert len(tabbed) == 1, name
        tabs = [t["id"] for t in json.loads(tabbed[0]["sectionTabs"])]
        default = tabbed[0]["defaultSectionTab"]
        assert default == tabs[0]
        shown_on = {}
        for item in widgets(layout):
            tab = item["properties"].get("sectionTab")
            assert tab is None or tab in tabs, (name, item["id"])
            shown_on.setdefault(item["properties"].get("queryName"), set()).add(tab or default)
        assert {t for places in shown_on.values() for t in places} == set(tabs), name
        for q in layout["queries"]:
            places = shown_on.get(q["name"], set())
            if places and default not in places:
                assert q["loadOnFirstUse"] is True and q["runOnLoad"] is False, (name, q["name"])
            elif places:
                assert not q.get("loadOnFirstUse") and q.get("runOnLoad", True), (name, q["name"])
    labels = [t["label"] for c in layouts()["Reliability analysis"]["containers"] if c.get("sectionTabs")
              for t in json.loads(c["sectionTabs"])]
    assert labels == ["Health", "Failures", "Segments"]
    # The other pages have no tabs: the control room is a wall, the rest are single views.
    tabbed_pages = {name for name, layout in layouts().items() if any(c.get("sectionTabs") for c in layout["containers"])}
    assert tabbed_pages == {"Reliability analysis", "Machine 360"}


def test_machine_links_open_machine_360():
    uuids = {p["name"]: p["uuid"] for p in documents("pages")}
    target = uuids["Machine 360"]
    assert not set(model.RETIRED_PAGES) & set(uuids)
    for name, layout in layouts().items():
        for item in widgets(layout):
            links = json.loads(item["properties"].get("linkColumns") or "{}")
            for column, link in links.items():
                if column in ("asset_id", "asset_name"):
                    assert link["pageId"] == target and link["params"] == {"asset_id": "asset_id"}, (name, item["id"])
    machine = " ".join(q["sql"] for q in layouts()["Machine 360"]["queries"])
    assert "${param.asset_id}" in machine


def test_menu_order_and_start_page():
    uuids = {p["name"]: p["uuid"] for p in documents("pages")}
    items = sorted((m for m in documents("menu") if m["type"] == "item"), key=lambda m: m["position"])
    assert [m["title"] for m in items] == model.PAGES
    assert all(m["path"] == f"/appbuilder/{uuids[m['title']]}/view" for m in items)
    assert [m["icon"] for m in items] == [model.PAGE_ICONS[name] for name in model.PAGES]
    application = documents("applications")[0]
    assert application["start_path"] == f"/appbuilder/{uuids[model.START_PAGE]}/view"


def test_renamed_pages_keep_their_uuid():
    """Pages of pack 0.1 travel under their new names with the old uuid, so an update renames them in place."""
    uuids = {p["name"]: p["uuid"] for p in documents("pages")}
    assert set(model.RENAMED_PAGES.values()) <= set(model.PAGES)
    assert not set(model.RENAMED_PAGES) & set(uuids)
    pack_0_1 = {"Plant cockpit": "10ea36d2-17bd-436d-b41c-128d7b3d42b9",
                "Plant overview": "8e3bc63c-15e6-4196-aaf2-e5b1ef18ce23",
                "Alerts": "8d2e650e-043f-4e70-9556-e219c82e8457"}
    assert {old: uuids[new] for old, new in model.RENAMED_PAGES.items()} == pack_0_1


def kinds(name: str) -> dict:
    """Widget type -> widgets of that type on the page."""
    found: dict = {}
    for item in widgets(layouts()[name]):
        found.setdefault(item["type"], []).append(item)
    return found


def test_control_room_is_a_wall_of_instruments():
    layout = layouts()["Control room"]
    settings = layout["settings"]
    assert settings["crossFilter"] == "on"
    strip = settings["pageFilters"]
    assert [f["name"] for f in strip["filters"]] == ["site", "line", "type", "period"]
    assert strip["live"]["name"] == "live" and strip["live"]["defaultValue"] == "off"
    found = kinds("Control room")
    assert {"partition", "gauge", "bullet", "statetimeline"} <= set(found)
    assert not {"bignumber", "stat", "recordsummary"} & set(found)
    [hierarchy] = found["partition"]
    assert hierarchy["properties"]["levelFields"] == "site_name,line_label,asset_id"
    assert hierarchy["columnRowSpan"] == 2
    live = [q for q in layout["queries"] if q.get("refreshFrom") == "live"]
    assert {q["name"] for q in live} >= {"fleet_health", "health_targets", "states"}
    assert all("${filter.cf.asset_id}" in q["sql"] for q in live)
    # The hidden bar only declares the cross-filter for the static page check.
    [declared] = [w for w in found["filterbar"]]
    assert declared["properties"]["visibleWhen"] == "{{ false }}"
    assert [f["name"] for f in json.loads(declared["properties"]["filters"])] == ["cf.asset_id"]


def test_asset_graph_shows_icons_flags_status_and_links():
    [graph] = kinds("Sites and lines")["graph"]
    props = graph["properties"]
    assert props["nodeIcons"] == "true" and props["badgeKind"] == "flag"
    assert set(json.loads(props["typeIcons"])) == {"Site", "Line", "Milling", "Turning", "Drilling"}
    assert props["targetHighlightField"] == "state_now" and props["edgeColorField"] == "state_now"
    [action] = json.loads(props["nodeActions"])
    uuids = {p["name"]: p["uuid"] for p in documents("pages")}
    assert action["link"]["pageId"] == uuids["Machine 360"]
    assert {"geomap", "tree", "aggrid"} <= set(kinds("Sites and lines"))


def test_each_page_has_its_own_signature_widgets():
    expected = {"Control room": {"partition", "gauge", "bullet", "statetimeline"},
                "Sites and lines": {"geomap", "tree", "graph"},
                "Machine 360": {"keyvalue", "recordtimeline", "radar", "gauge", "horizon"},
                "Maintenance plan": {"gantt"},
                "Reliability analysis": {"horizon", "waterfall", "parcoords", "sankey"},
                "Alert triage": {"jsonviewer"},
                "Work orders": {"approvalpanel"},
                "Rule quality": {"roc", "confusion"}}
    for name, types in expected.items():
        assert types <= set(kinds(name)), name


def test_every_button_runs_a_workflow():
    for name, layout in layouts().items():
        for item in widgets(layout):
            assert item["type"] not in ("button", "buttongroup", "formbuilder"), (name, item["id"])
            for action in json.loads(item["properties"].get("actionButtons") or "[]"):
                assert action["actionType"] == "workflow" and action["workflow"] == model.WORKFLOW_NAME, name


def test_workspace_has_its_own_colour_and_icon():
    [workspace] = documents("workspaces")
    assert workspace["color"] == model.WORKSPACE["color"] == "#ad630e"
    assert workspace["icon"] == model.WORKSPACE["icon"] == "RadioTower"
