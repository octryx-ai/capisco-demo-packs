"""Layout of the Plant overview page, plus the entry point that builds every page of the application."""
from __future__ import annotations

import json

import content_model as model
import pages_lists
import page_cockpit
import page_machine360
from layout_kit import (badge_column, chart, column_config, grid, heading, page, page_link, query, row, stat,
                        widget)

HEALTH = f"SELECT * FROM ({model.ASSET_HEALTH_SQL}) h"


def filter_options(api, datasets: dict) -> dict:
    """Select options for the filter bars, read once at authoring time through Capisco's dataset query."""
    def rows(sql):
        return api.post(f"/api/datasets/{datasets['Plant hierarchy']}/query", {"query": sql, "limit": 200})["rows"]
    return {"sites": [(r["site_id"], r["site_name"]) for r in rows(
                "SELECT site_id, name AS site_name FROM industrial.sites ORDER BY site_id")],
            "rules": [(r["rule_id"], r["rule_id"]) for r in rows(
                "SELECT DISTINCT rule_id FROM industrial.alerts ORDER BY rule_id")],
            "kinds": [(r["kind"], r["kind"].replace("_", " ")) for r in rows(
                "SELECT DISTINCT kind FROM industrial.work_orders WHERE origin = 'rule' ORDER BY kind")]}


def overview(ds: dict, ids: dict) -> dict:
    health = ds["Asset health (latest)"]
    queries = [
        query("kpis", health, "SELECT count(*)::int AS machines, "
              "count(*) FILTER (WHERE health_band = 'high')::int AS high_risk, "
              "sum(open_alerts)::int AS open_alerts, sum(proposed_work_orders)::int AS proposed_work_orders "
              f"FROM ({model.ASSET_HEALTH_SQL}) h", "Plant-wide counters"),
        query("machines", health, HEALTH + " ORDER BY current_risk DESC, peak_failure_risk_24h DESC, open_alerts DESC",
              "Latest health per machine", limit=100),
        query("hierarchy", ds["Plant hierarchy"],
              "SELECT site_name, split_part(line_id, '-', 3) || ' ' || process AS line, asset_id, "
              "greatest(open_alerts, 1)::int AS open_alerts "
              f"FROM ({model.ASSET_HEALTH_SQL}) h JOIN industrial.lines USING (line_id) ORDER BY site_name, line",
              "Site, line and machine with open alerts"),
        query("by_line", health,
              "SELECT line_id, count(*) FILTER (WHERE health_band = 'high')::int AS high, "
              "count(*) FILTER (WHERE health_band = 'elevated')::int AS elevated, "
              "count(*) FILTER (WHERE health_band = 'normal')::int AS normal, "
              "round(avg(peak_failure_risk_24h)::numeric, 2)::float8 AS avg_peak_risk_24h "
              f"FROM ({model.ASSET_HEALTH_SQL}) h GROUP BY line_id ORDER BY line_id",
              "Machines per health band and line"),
    ]
    tiles = [stat("kpi-machines", "Machines", "kpis", 0, 3, "machines", icon="Cpu"),
             stat("kpi-high", "High risk now", "kpis", 3, 3, "high_risk", icon="TriangleAlert", invert=True),
             stat("kpi-alerts", "Open alerts", "kpis", 6, 3, "open_alerts", icon="BellRing", invert=True),
             stat("kpi-proposed", "To decide", "kpis", 9, 3, "proposed_work_orders",
                  icon="ClipboardCheck")]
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
    containers = [
        row("ov-head", [heading("ov-title", "Plant overview", 0, 12, "h1", "Factory")]),
        row("ov-kpis", tiles),
        row("ov-charts", [
            widget("ov-hierarchy", "sunburst", 0, 5, "Plant hierarchy",
                   queryName="hierarchy", levelFields="site_name,line,asset_id", valueField="open_alerts",
                   valueFormat="integer", colorScheme="position", exportMenu="false"),
            chart("ov-by-line", "Risk by line", "by_line", 5, 7, "line_id",
                  "high,elevated,normal", "bar", stacked="true", colors="#c2410c,#d99a1e,#3f8f6b",
                  y2Fields="avg_peak_risk_24h", y2ChartType="line", y2Min="0", y2Max="1", seriesLabels=json.dumps(
                      {"high": "High", "elevated": "Elevated", "normal": "Normal",
                       "avg_peak_risk_24h": "Peak risk 24 h"}), height="300", xLabelAngle="-30"),
        ]),
        row("ov-table", [
            grid("ov-machines", "Machines by risk", "machines", 0, 12, machine_columns, page_size=15,
                 linkColumns={"asset_name": page_link(ids["Machine 360"], "asset_id", "asset_id")}),
        ]),
    ]
    return page("Plant overview", containers, queries)


def layouts(datasets: dict, page_ids: dict, options: dict) -> dict:
    built = {"Plant cockpit": page_cockpit.cockpit(datasets, page_ids),
             "Machine 360": page_machine360.machine_360(datasets, page_ids),
             "Plant overview": overview(datasets, page_ids), **pages_lists.build(datasets, page_ids, options)}
    return {name: json.dumps(layout, indent=1, ensure_ascii=False) for name, layout in built.items()}
