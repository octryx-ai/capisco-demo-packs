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
import page_returns  # noqa: E402
import pages  # noqa: E402

ZIP = CAPISCO / "retail-intelligence.zip"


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


def widgets(layout: dict) -> list:
    return [c for container in layout["containers"] for c in container["components"]]


def test_zip_and_unpacked_copy_are_identical():
    content = CAPISCO / "content" / "capisco"
    unpacked = {str(p.relative_to(content)): p.read_text(encoding="utf-8") for p in content.rglob("*.json")}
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
            assert "${RETAIL_" in source[field], (source["name"], field)
        assert source["useCustomUrl"] is True and "_needsValueHere" not in source
    assert all(v["_valueTravels"] is False and "value" not in v for v in documents("environment"))


def test_layout_references_resolve():
    dataset_names = {d["name"] for d in documents("datasets")}
    page_uuids = {p["uuid"] for p in documents("pages")}
    for name, layout in layouts().items():
        assert {q["datasetId"] for q in layout["queries"]} <= dataset_names, name
        linked = set(re.findall(r'\\"pageId\\":\\"([0-9a-f-]{36})\\"', json.dumps(layout)))
        assert linked <= page_uuids, name
    buttons = [action for layout in layouts().values() for w in widgets(layout)
               for prop in ("actionButtons", "rowActions")
               for action in json.loads(w["properties"].get(prop) or "[]")]
    assert [(b["actionType"], b["workflow"]) for b in buttons] == [("workflow", model.WORKFLOW_NAME)]
    # Graph node cards may only navigate: every node action is a link into a page, none writes or runs anything.
    node_actions = [a for layout in layouts().values() for w in widgets(layout)
                    for a in json.loads(w["properties"].get("nodeActions") or "[]")]
    assert node_actions and all(set(a) == {"label", "icon", "side", "link"} for a in node_actions)
    assert all(w["type"] != "button" for layout in layouts().values() for w in widgets(layout))
    catalogue = layouts()["Product catalogue"]
    [repeater] = [c for c in catalogue["containers"] if c.get("repeatQuery")]
    assert repeater["repeatQuery"] == "catalogue_cards" and repeater["repeatKeyField"] == "stock_code"
    [card] = repeater["components"]
    detail = next(p["uuid"] for p in documents("pages") if p["name"] == "Product 360")
    assert f"/appbuilder/{detail}/view?stock_code={{{{row.stock_code}}}}" in card["content"]


def test_exported_queries_match_the_authoring_source():
    names = {p["name"]: p["uuid"] for p in documents("pages")}
    built = pages.layouts({d["name"]: d["name"] for d in model.DATASETS}, names)
    for name, layout in layouts().items():
        assert json.loads(built[name])["queries"] == layout["queries"], name


def test_workflow_writes_only_refund_status_through_the_writer():
    writer = next(d["uuid"] for d in documents("datasources") if d["name"] == model.WRITER_SOURCE)
    graph = documents("workflows/graph")[0]
    for node in json.loads(graph["nodes"]):
        config = node["data"]["configuration"]
        if node["type"] == "dataQueryNode":
            assert config["dataSourceId"] == writer
            if config.get("mode") == "write":
                assert re.match(r"UPDATE retail\.refund_requests SET status = '(approved|rejected)'", config["query"])
                assert config["query"].endswith("AND status = 'requested'")
        if node["type"] == "conditionalNode":
            assert all("input." not in b["condition"] for b in config["branches"])
    assert {e.get("sourceHandle") for e in json.loads(graph["edges"]) if e["source"] == "decide"} == \
        {"approved", "rejected", "expired"}


def test_approval_names_the_refund():
    nodes = json.loads(documents("workflows/graph")[0]["nodes"])
    approval = next(n["data"]["configuration"] for n in nodes if n["type"] == "approvalNode")
    row_fields = set(page_returns.request_approval_action()["workflowFields"].split(","))
    used = set(re.findall(r"\$\{([a-z_]+)", approval["title"] + approval["description"]))
    assert {"refund_id", "amount"} <= used <= row_fields
    assert {f["path"] for f in approval["summaryFields"]} <= row_fields


def test_role_grants_stay_narrow():
    grants = [line for line in (CAPISCO / "db_roles.sql").read_text(encoding="utf-8").splitlines()
              if line.startswith("GRANT")]
    for line in grants:
        assert not re.search(r"^GRANT ALL\b|\b(INSERT|DELETE|TRUNCATE)\b", line), line
    writer = [line for line in grants if model.WRITER_ROLE in line]
    assert writer == [f"GRANT USAGE ON SCHEMA retail TO {model.WRITER_ROLE};",
                      f"GRANT SELECT ON retail.refund_requests TO {model.WRITER_ROLE};",
                      f"GRANT UPDATE (status, approver) ON retail.refund_requests TO {model.WRITER_ROLE};"]
    assert not any("UPDATE" in line for line in grants if model.READER_ROLE in line)


def defined_relations() -> dict:
    sql = {p.name: p.read_text(encoding="utf-8") for p in (PACK_DIR / "pipelines").glob("*.sql")}
    tables = {n for text in sql.values() for n in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", text)}
    cockpit = {n for f in ("marts.sql", "cockpit.sql") for n in re.findall(r"CREATE (?:TABLE|VIEW) (\w+)", sql[f])}
    return {"retail": tables, "retail_cockpit": cockpit}


def test_page_queries_read_only_existing_tables_and_views():
    known = defined_relations()
    for name, layout in layouts().items():
        for q in layout["queries"]:
            for schema, relation in re.findall(r"\b(retail_cockpit|retail)\.(\w+)", q["sql"]):
                assert relation in known[schema], (name, q["name"], f"{schema}.{relation}")


def test_widgets_name_existing_queries_and_ids_are_unique():
    for name, layout in layouts().items():
        queries = {q["name"] for q in layout["queries"]}
        ids = [c["id"] for c in layout["containers"]] + [w["id"] for w in widgets(layout)]
        assert len(ids) == len(set(ids)), name
        for item in widgets(layout):
            props = item["properties"]
            used = [props.get("queryName")] + [f.get("optionsQuery") for f in json.loads(props.get("filters") or "[]")]
            assert {u for u in used if u} <= queries, (name, item["id"])


def test_section_tabs_hold_their_widgets_and_load_lazily():
    for name in ("Explore", "Customer 360", "Product 360"):
        layout = layouts()[name]
        [tabbed] = [c for c in layout["containers"] if c.get("sectionTabs")]
        tabs = [t["id"] for t in json.loads(tabbed["sectionTabs"])]
        default = tabbed["defaultSectionTab"]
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
    labels = [t["label"] for c in layouts()["Explore"]["containers"] if c.get("sectionTabs")
              for t in json.loads(c["sectionTabs"])]
    assert labels == ["Sales", "Baskets", "Journeys", "Cohorts", "Returns analysis", "Markets", "Details"]


def test_links_open_the_360_pages_with_their_parameter():
    uuids = {p["name"]: p["uuid"] for p in documents("pages")}
    for name, layout in layouts().items():
        for item in widgets(layout):
            for column, link in json.loads(item["properties"].get("linkColumns") or "{}").items():
                if column == "customer_id":
                    assert link["pageId"] == uuids["Customer 360"] and link["params"] == {"customer_id": column}
                if column == "stock_code":
                    assert link["pageId"] == uuids["Product 360"] and link["params"] == {"stock_code": column}
    for page, param in (("Customer 360", "customer_id"), ("Product 360", "stock_code")):
        sql = " ".join(q["sql"] for q in layouts()[page]["queries"])
        # Ids are digits: a bare placeholder would become a number, so every use is quoted.
        assert f"'${{param.{param}}}'" in sql and not re.search(rf"[^']\$\{{param\.{param}\}}", sql)


def test_menu_order_and_start_page():
    uuids = {p["name"]: p["uuid"] for p in documents("pages")}
    items = sorted((m for m in documents("menu") if m["type"] == "item"), key=lambda m: m["position"])
    assert [m["title"] for m in items] == model.PAGES
    assert all(m["path"] == f"/appbuilder/{uuids[m['title']]}/view" for m in items)
    assert documents("applications")[0]["start_path"] == f"/appbuilder/{uuids[model.START_PAGE]}/view"


def test_object_names_do_not_collide_with_other_packs():
    """Capisco matches datasets, data sources, workflows and variables by name across workspaces on import."""
    mine = {(kind, d.get("name")) for kind in ("applications", "datasets", "datasources", "environment", "workflows")
            for d in documents(kind)}
    for other in PACK_DIR.parent.glob("*/capisco/content/capisco"):
        if other.parent.parent.parent == PACK_DIR:
            continue
        theirs = {(path.parent.name, json.loads(path.read_text(encoding="utf-8")).get("name"))
                  for path in other.glob("*/*.json")}
        assert not mine & theirs, (other.parent.parent.parent.name, mine & theirs)


def test_analysis_tabs_stay_short_and_the_basket_graph_is_bounded():
    layout = layouts()["Explore"]
    per_tab = {}
    for item in widgets(layout):
        tab = item["properties"].get("sectionTab")
        if tab and item["type"] not in ("select", "filterbar", "heading", "text"):
            per_tab.setdefault(tab, []).append(item)
    assert all(len(items) <= 4 for tab, items in per_tab.items() if tab != "details"), per_tab.keys()
    assert not any(i["type"] == "aggrid" for tab, items in per_tab.items() if tab != "details" for i in items)
    [graph] = [i for i in per_tab["products"] if i["type"] == "graph"]
    assert graph["columnSpan"] == 12 and graph["flowHeight"] >= 900
    [limit] = [i for i in widgets(layout) if i["properties"].get("pageParam") == "pairs"]
    assert limit["properties"].get("sectionTab") == "products"
    pair_sql = next(q["sql"] for q in layout["queries"] if q["name"] == "pair_graph")
    assert "${param.pairs}" in pair_sql and "ORDER BY p.lift DESC" in pair_sql
