"""CMDB: what a service is made of (service -> application -> server / database -> network) as an icon graph with
status rings and site flags, the CI class tree, and the CI list whose ids open CI 360 (the ontology's object page)."""
from __future__ import annotations

import content_model as model
from desk_kit import CI_STATUS, graph, place, sized
from layout_kit import (as_json, badge_column, column_config, filterbar, grid, heading, page, query, row, text,
                        widget)

C = model.C
DEFAULT_SERVICE = "CI-1001"   # Point of sale


def cmdb(ds: dict, ids: dict) -> dict:
    edges = ds["CI dependencies"]
    # A chosen service: everything it reaches. No service: the service and application layers of the whole company.
    graph_sql = f"""
    SELECT e.* FROM {C}.cmdb_edges e
    WHERE (('${{filter.service}}' = '' AND e.source_group IN ('Service', 'Application'))
        OR ('${{filter.service}}' <> ''
            AND e.source IN (SELECT ci_id FROM {C}.service_reach WHERE service_ci = '${{filter.service}}')
            AND e.target IN (SELECT ci_id FROM {C}.service_reach WHERE service_ci = '${{filter.service}}')))
      AND ('${{filter.site}}' = '' OR e.source_location = '${{filter.site}}' OR e.target_location = '${{filter.site}}')
    """
    in_scope = """('${filter.service}' = '' OR ci_id IN (SELECT ci_id FROM servicedesk_cockpit.service_reach
                                                       WHERE service_ci = '${filter.service}'))
       AND ('${filter.site}' = '' OR location = '${filter.site}')
       AND ('${filter.status}' = '' OR status = '${filter.status}')"""
    queries = [
        query("dependencies", edges, graph_sql, "Dependencies of the chosen service (or of all services)"),
        query("services", edges, f"SELECT value, label FROM {C}.choice_services ORDER BY label", "Services"),
        query("sites", edges, "SELECT name AS value, name AS label FROM servicedesk.locations ORDER BY name", "Sites"),
        query("classes", ds["CI catalogue"], f"""SELECT kind, ci_class, replace(status, '_', ' ') AS status,
                                                           count(*) AS items FROM {C}.ci_catalogue
                                                    WHERE {in_scope} GROUP BY 1, 2, 3""", "Items by kind and class"),
        query("items", ds["configuration_items"], f"""SELECT * FROM {C}.ci_catalogue WHERE {in_scope}
                                                    ORDER BY CASE status WHEN 'down' THEN 0 WHEN 'degraded' THEN 1
                                                             WHEN 'maintenance' THEN 2 ELSE 3 END, kind, name""",
              "Configuration items in scope", limit=200),
        query("attention", ds["CI catalogue"], f"""SELECT name || ' · ' || kind AS label, status, open_tickets,
                    location, CASE status WHEN 'down' THEN 'critical' WHEN 'degraded' THEN 'serious'
                                          WHEN 'maintenance' THEN 'warning' ELSE 'good' END AS tone
                 FROM {C}.ci_catalogue WHERE status <> 'operational' OR open_tickets > 0
                 ORDER BY CASE status WHEN 'down' THEN 0 WHEN 'degraded' THEN 1 WHEN 'maintenance' THEN 2 ELSE 3 END,
                          open_tickets DESC""", "Items that need attention"),
    ]
    filters = [{"name": "service", "label": "Service", "type": "select", "optionsQuery": "services",
                "valueField": "value", "labelField": "label", "defaultValue": DEFAULT_SERVICE},
               {"name": "site", "label": "Site", "type": "select", "optionsQuery": "sites", "valueField": "value",
                "labelField": "label"},
               {"name": "status", "label": "Status (list)", "type": "select",
                "options": [{"value": s, "label": s} for s in CI_STATUS]}]
    network = graph("cm-graph", "dependencies", 9, 640, densityDefault="compact", nodeScale="1.1",
                    nodeDetailFields=as_json([{"field": "source_status", "targetField": "target_status",
                                               "label": "Status"},
                                              {"field": "source_location", "targetField": "target_location",
                                               "label": "Site"}]),
                    edgeTooltipFields=as_json([{"field": "outcome", "label": "Relation"}]),
                    nodeActions=as_json([{"label": "Open tickets on this CI", "icon": "ListChecks",
                                          "link": {"pageId": ids["Service desk"], "params": {"ci_id": "id"}}},
                                         {"action": "isolate", "label": "Only its neighbours"},
                                         {"action": "copy", "label": "Copy the CI id", "field": "id"}]))
    network["content"] = "Service map · icon = kind, ring = status, flag = country of the site"
    attention = widget("cm-attention", "list", 9, 3, "Needs attention", queryName="attention",
                       titleTemplate="${label}", subtitleTemplate="${status} · ${location}",
                       valueTemplate="${open_tickets} open", toneField="tone", showDividers="true",
                       emptyText="Everything is operational", dataLimit="30")
    sized(attention, 300)
    classes = sized(widget("cm-classes", "sunburst", 9, 3, "Items by kind, class and status", queryName="classes",
                           levelFields="kind,ci_class,status", valueField="items", valueFormat="integer",
                           colorScheme="stable", exportMenu="false", showNotes="false", chartHeight="250"), 330)
    items = grid("cm-items", "Configuration items · the CI opens CI 360", "items", 0, 12, {
        "ci_id": column_config("CI", width=95), "name": column_config("Name", width=170),
        "kind": column_config("Kind", width=130), "ci_class": column_config("Class", width=170),
        "status": badge_column("Status", list(CI_STATUS), 120), "location": column_config("Site", width=170),
        "team": column_config("Owner team", width=180), "criticality": column_config("Criticality", "number", 95,
                                                                                     decimals=0),
        "open_tickets": column_config("Open tickets", "number", 105, decimals=0),
        "tickets_30d": column_config("Tickets 30 d", "number", 105, decimals=0),
        "changes_14d": column_config("Changes next 14 d", "number", 140, decimals=0),
        "used_by_services": column_config("Used by services", width=300)}, page_size=15, max_height=560,
        objectLinks="true")
    items["dataset"] = ds["configuration_items"]
    layout = place([[network, attention]]) + [classes]
    classes.update(column=9, columnRow=1)
    network["columnRowSpan"] = 2
    return page("CMDB", [
        row("cm-head", [heading("cm-title", "Configuration management database", level="h1", icon="Network"),
                        text("cm-context", "Pick a service to see what it runs on. Click a node for its status, site "
                                           "and open tickets; open an item's CI 360 page from the list below.")],
            columnFlow="rows", stackGap=4),
        row("cm-filters", [filterbar("cm-filterbar", filters)]),
        row("cm-map", layout, columnFlow="rows"),
        row("cm-list", [items]),
    ], queries)
