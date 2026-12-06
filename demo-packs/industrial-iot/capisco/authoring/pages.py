"""Layout of the Sites and lines page (map first), plus the entry point that builds every page of the application."""
from __future__ import annotations

import json

import content_model as model
import pages_lists
import page_control_room
import page_machine360
import page_maintenance
import page_reliability
from layout_kit import as_json, badge_column, column_config, grid, heading, page, page_link, query, row, widget
from widget_kit import STATE_COLORS, sized

# Approximate regional reference points for the fictional sites.
SITES = """WITH locations(country, latitude, longitude) AS (
    VALUES ('DE', 48.78, 9.18), ('CH', 47.38, 8.54), ('AT', 48.21, 16.37)
)
SELECT s.site_id AS plant_node, s.name AS site, s.country AS country, l.latitude, l.longitude,
       count(a.asset_id)::int AS machines, s.country || ' · regional reference point' AS detail
FROM industrial.sites s JOIN locations l USING (country)
LEFT JOIN industrial.lines ln USING (site_id) LEFT JOIN industrial.assets a USING (line_id)
GROUP BY s.site_id, l.latitude, l.longitude ORDER BY s.site_id"""

HIERARCHY = """SELECT site_id AS plant_node, NULL::text AS parent_node, name AS label, 'Factory' AS icon
FROM industrial.sites
UNION ALL
SELECT line_id, site_id, split_part(line_id, '-', 3) || ' ' || initcap(process), 'Workflow'
FROM industrial.lines
UNION ALL
SELECT asset_id, line_id, asset_id || ' · ' || machine_type, 'Cpu'
FROM industrial.assets
ORDER BY plant_node"""

# Built-in line icons of Capisco's icon library (graph nodes do not draw Lucide names, see the README limits).
NODE_ICONS = {"Site": "location", "Line": "ip", "Milling": "electronics", "Turning": "computer", "Drilling": "target"}
NODE_COLORS = {"Site": "#ad630e", "Line": "#344156", "Milling": "#526984", "Turning": "#526984", "Drilling": "#526984"}
# Both result sets use the same branch key: a tree node writes cf.plant_node (site, line or machine id), a map pin
# writes cf.site (the site name it is captioned with).
MACHINES_IN_BRANCH = """('${filter.cf.plant_node}' IN ('', h.site_id, h.line_id, h.asset_id)
     AND ('${filter.cf.site}' = '' OR h.site_name = '${filter.cf.site}'))"""
# Capisco's static page check only knows filter bars and input tiles as the source of a ${filter.x} value, so both
# cross-filters are declared here as well - the bar itself stays switched off, the strip under the page header shows
# the branch a click has set.
BRANCH_FILTER = [{"name": "cf.plant_node", "label": "Branch", "type": "text"},
                 {"name": "cf.site", "label": "Site", "type": "text"}]
# Site -> line -> machine as edges; machines carry their latest state (status ring) and the site's country (flag).
NETWORK = f"""WITH h AS (
    SELECT m.asset_id, m.name AS asset_name, m.site_id, m.site_name, m.line_id, m.state_now, s.country,
           split_part(m.line_id, '-', 3) || ' ' || initcap(l.process) AS line_label, initcap(l.process) AS process
    FROM industrial_cockpit.machine_summary m JOIN industrial.lines l USING (line_id)
    JOIN industrial.sites s ON s.site_id = m.site_id
    WHERE {MACHINES_IN_BRANCH.replace('h.', 'm.')}
)
SELECT DISTINCT site_id AS source, site_name AS source_label, 'Site' AS source_type, line_id AS target,
       line_label AS target_label, 'Line' AS target_type, site_name || ' ' || line_label AS asset_name,
       NULL::text AS asset_id, country, NULL::text AS state_now, 1 AS edge_order
FROM h
UNION ALL
SELECT line_id, line_label, 'Line', asset_id, asset_id, process, asset_name, asset_id, country, state_now, 2
FROM h
ORDER BY edge_order, source, target"""


def overview(ds: dict, ids: dict) -> dict:
    hierarchy = ds["Plant hierarchy"]
    health = ds["Asset health (latest)"]
    queries = [
        query("site_map", hierarchy, SITES, "Regional locations of the three fictional sites"),
        query("plant_tree", hierarchy, HIERARCHY, "Site, line and machine navigation"),
        query("asset_network", ds["Machine summary"], NETWORK, "Line membership and latest machine state"),
        query("machines", health, f"SELECT * FROM ({model.ASSET_HEALTH_SQL}) h WHERE {MACHINES_IN_BRANCH} "
              "ORDER BY current_risk DESC, peak_failure_risk_24h DESC, open_alerts DESC",
              "Latest health of the machines in the selected branch", limit=100),
    ]
    machine_columns = {
        "asset_name": column_config("Machine", width=230, sticky=True),
        "health_band": badge_column("Health", ["high", "elevated", "normal"]),
        "current_risk": column_config("Risk now", "number", 100, decimals=2),
        "current_risk_rule": column_config("Driving rule", width=200),
        "peak_failure_risk_24h": column_config("Peak 24 h", "number", 100, decimals=2),
        "line_name": column_config("Line", width=260),
        "machine_type": column_config("Type", width=70),
        "last_measurement": column_config("Last measurement", "timestamp", 150),
        "open_alerts": column_config("Open alerts", "number", 105, decimals=0),
        "proposed_work_orders": column_config("To decide", "number", 95, decimals=0),
        "asset_id": {"title": "Id", "audience": "internal", "hidden": True},
    }
    branch = {"crossFilterEmit": "fields", "crossFilterFields": "plant_node"}
    pin = {"crossFilterEmit": "fields", "crossFilterFields": "site"}
    machine_link = page_link(ids["Machine 360"], "asset_id", "asset_id")
    network = widget(
        "ov-network", "graph", 0, 12, "Line and asset network", queryName="asset_network", format="edges",
        sourceField="source", targetField="target", sourceLabelField="source_label", targetLabelField="target_label",
        sourceGroupField="source_type", targetGroupField="target_type", layout="cose", graphStyle="outline",
        densityDefault="standard", nodeScale="1.2", nodeIcons="true", typeIcons=as_json(NODE_ICONS),
        nodeColors=as_json(NODE_COLORS), badgeKind="flag", sourceBadgeField="country", targetBadgeField="country",
        targetHighlightField="state_now", highlightColors=as_json(STATE_COLORS),
        edgeColorField="state_now", edgeColors=as_json(STATE_COLORS),
        nodeCard="true", targetTitleField="asset_name", showNodeLabels="true", showSummary="false",
        nodeDetailFields=as_json([{"field": "state_now", "label": "State"}, {"field": "country", "label": "Country"}]),
        nodeActions=as_json([{"label": "Machine 360", "icon": "Cpu", "side": "target", "link": machine_link,
                              "groups": ["Milling", "Turning", "Drilling"]}]),
    )
    containers = [
        row("ov-head", [heading("ov-title", "Sites and lines", 0, 12, "h1", "Map")]),
        row("ov-branch", [widget("ov-branch-filter", "filterbar", 0, 12, "", filters=as_json(BRANCH_FILTER),
                                 visibleWhen="{{ false }}")]),
        row("ov-navigation", [
            widget("ov-map", "geomap", 0, 8, "Site locations", queryName="site_map", basemap="outline",
                   latField="latitude", lonField="longitude", labelField="site",
                   colorField="country", detailField="detail", height="420", showSummary="false", **pin),
            widget("ov-tree", "tree", 8, 4, "Plant hierarchy", queryName="plant_tree",
                   idField="plant_node", parentField="parent_node", labelField="label", iconField="icon",
                   initialDepth="1", dataLimit="100", **branch),
        ]),
        row("ov-graph", [sized(network, 560)]),
        row("ov-table", [
            grid("ov-machines", "Machines by risk", "machines", 0, 12, machine_columns, page_size=15,
                 linkColumns={"asset_name": machine_link}, enableFilter="false"),
        ]),
    ]
    return page("Sites and lines", containers, queries, crossFilter="on")


def layouts(datasets: dict, page_ids: dict) -> dict:
    built = {"Control room": page_control_room.control_room(datasets, page_ids),
             "Sites and lines": overview(datasets, page_ids),
             "Machine 360": page_machine360.machine_360(datasets, page_ids),
             "Maintenance plan": page_maintenance.maintenance_plan(datasets, page_ids),
             "Reliability analysis": page_reliability.reliability(datasets, page_ids),
             **pages_lists.build(datasets, page_ids)}
    return {name: json.dumps(layout, indent=1, ensure_ascii=False) for name, layout in built.items()}
