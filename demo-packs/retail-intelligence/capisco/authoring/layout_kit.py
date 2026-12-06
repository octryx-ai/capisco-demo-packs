"""Small builders for App Builder page layouts (containers, widgets, page queries) as plain dictionaries."""
from __future__ import annotations

import json

INK_MUTED = "#55606e"
STUDIO_THEME = {
    "primaryColor": "#a3492f", "pageBackground": "#fbf6ef", "surfaceColor": "#fffdfa",
    "surfaceSunken": "#f5e9dc", "headingColor": "#38231c", "borderColor": "#e4cfc2",
    "chartPalette": "#a3492f,#c9822c,#855842,#48786a,#636f88,#b87075,#827a45,#548893",
}
TONES = {"high": ("#fde6d8", "#9a3412"), "medium": ("#fdf0d5", "#7a4a05"),
         "open": ("#fdf0d5", "#7a4a05"), "closed": ("#eef0f3", "#3c4552"),
         "requested": ("#e6edf7", "#26497f"), "approved": ("#dff3e8", "#14532d"), "rejected": ("#fde2e1", "#8f1d1b"),
         "refunded": ("#eef0f3", "#3c4552"), "auto": ("#eef0f3", "#3c4552"), "manual": ("#e6edf7", "#26497f"),
         "received": ("#eef0f3", "#3c4552"), "late": ("#fde2e1", "#8f1d1b"),
         "better": ("#dff3e8", "#14532d"), "worse": ("#fde2e1", "#8f1d1b"), "flat": ("#eef0f3", "#3c4552"),
         "large amount": ("#fde6d8", "#9a3412"), "repeat refunds": ("#fde2e1", "#8f1d1b"),
         "key customer": ("#ede7fb", "#4c1d95"),
         "Champions": ("#dff3e8", "#14532d"), "Loyal": ("#e3f1ec", "#1f5f4a"),
         "Potential loyalists": ("#e6edf7", "#26497f"), "New": ("#e8f4fb", "#0f5674"),
         "Promising": ("#ecf2fb", "#2d4f86"), "Needs attention": ("#fdf0d5", "#7a4a05"),
         "About to sleep": ("#fbefe0", "#7c4a12"), "At risk": ("#fde6d8", "#9a3412"),
         "Hibernating": ("#eef0f3", "#3c4552"), "Lost": ("#f1e4e4", "#6b2a2a")}


def as_json(value) -> str:
    """Widget properties that hold JSON are stored as strings."""
    return json.dumps(value, separators=(",", ":"))


def page(title: str, containers: list, queries: list, **settings) -> dict:
    """A page that uses the full width of the window (no canvas maximum width)."""
    return {"version": 1, "settings": {"title": title, "themeTokens": as_json(STUDIO_THEME), **settings},
            "containers": containers, "queries": queries}


def query(name: str, dataset_id: int, sql: str, description: str, **extra) -> dict:
    return {"name": name, "kind": "sql", "datasetId": dataset_id, "sql": sql, "description": description,
            "runOnLoad": True, **extra}


def row(container_id: str, components: list, columns: int = 12, **extra) -> dict:
    return {"id": container_id, "type": "container", "layout": "1", "layoutType": "columns",
            "columnCount": columns, "columnGap": 14, "minColumnWidth": 90, "components": components, **extra}


def widget(widget_id: str, kind: str, column: int, span: int, content: str = "", **properties) -> dict:
    return {"id": widget_id, "type": kind, "content": content, "column": column, "columnSpan": span,
            "width": "100%", "height": "auto", "properties": properties}


def heading(widget_id, text, column=0, span=12, level="h2", icon=""):
    return widget(widget_id, "heading", column, span, text, level=level, icon=icon)


def text(widget_id, body, column=0, span=12, variant="muted"):
    return widget(widget_id, "text", column, span, body, variant=variant, multiline="true")


def footnote(widget_id, body, column=0, span=12):
    """One small left-aligned info line (attribution or a needed caveat), never an explanation block."""
    return widget(widget_id, "text", column, span, body, variant="caption", align="left", nowrap="true",
                  icon="Info")


def stat(widget_id, label, query_name, column, span, value_field="", agg="first", icon="", invert=False):
    return widget(widget_id, "stat", column, span, "", label=label, queryName=query_name, valueField=value_field,
                  agg=agg, value="", icon=icon, clickEvent="", decimals="0", uppercaseLabel="false",
                  invertTrendColor="true" if invert else "false")


def chart(widget_id, title, query_name, column, span, x, y="", kind="line", **extra):
    props = {"chartType": kind, "queryName": query_name, "xField": x, "yFields": y, "showGrid": "true",
             "chartHeight": extra.pop("height", "240"), "markRightAxis": "false", "showNotes": "false"}
    props.update(extra)
    return widget(widget_id, "chart", column, span, title, **props)


def time_chart(widget_id, title, query_name, column, span, y, unit_label, limits=(), **extra):
    """A line chart over event_time with optional dashed limit lines [(value, label, tone)]."""
    lines = [{"axis": "y", "value": value, "label": label, "tone": tone} for value, label, tone in limits]
    return chart(widget_id, title, query_name, column, span, "event_time", y, "line", xValueType="timestamp",
                 xFormat="datetime", yAxisLabel=unit_label, lineInterpolation="linear", showLegend="false",
                 referenceLines=as_json(lines) if lines else "", **extra)


def column_config(title, kind="string", width=None, **extra) -> dict:
    config = {"title": title}
    if kind in ("number", "percent"):
        config.update(format="number", dataType="number", align="right")
    elif kind == "timestamp":
        # Every time of the demo is stored in UTC; the zone name after each value would only cut the column.
        config.update(format="timestamp", dataType="timestamp", dateFormat="yyyy-MM-dd HH:mm", timeZone="UTC",
                      showTimeZone=False)
        width = max(int(width or 0), 165)  # "2011-12-09 12:50" in full
    elif kind == "date":
        config.update(format="date", dataType="date", dateFormat="yyyy-MM-dd")
        width = max(int(width or 0), 125)  # "2011-12-09" in full
    if width:
        config["width"] = str(width)
    config.update(extra)
    return config


def badge_column(title, values, width=110) -> dict:
    """A text column rendered as coloured badges for the given status values."""
    mappings = [{"sourceValue": v, "displayValue": v, "customRenderer": "badge",
                 "backgroundColor": TONES[v][0], "textColor": TONES[v][1]} for v in values]
    return {"title": title, "dataType": "string", "useCustomRenderer": "mapping", "valueMappings": mappings,
            "width": str(width)}


def grid(widget_id, title, query_name, column, span, columns: dict, page_size=15, max_height=560, **extra):
    """An AG Grid on a named page query; `columns` maps result column -> column config (order = display order).

    compactHeader keeps the title bar to the title and a plain row count (no "n rows · m columns" line)."""
    props = {"queryName": query_name, "query": "", "pageSize": str(page_size), "pagination": "true",
             "paginationPageSizes": "[15,30,60]", "maxHeight": str(max_height), "heightMode": "adaptive",
             "columnConfigs": as_json(columns), "columnOrder": as_json(list(columns)), "filters": "[]",
             "showCheckbox": "false", "stickyCheckbox": "false", "showRowSelector": "false",
             "enableRowSelection": "true", "rowSelectionMode": "single", "enableColumnResize": "true",
             "enableColumnMove": "true", "enableSorting": "true", "enableFilter": "true", "theme": "ag-theme-alpine",
             "selectionTone": "quiet", "rowHeight": "38", "headerHeight": "40", "animateRows": "false",
             "compactHeader": "true"}
    for key, value in extra.items():
        props[key] = as_json(value) if isinstance(value, (dict, list)) else value
    return widget(widget_id, "aggrid", column, span, title, **props)


def filterbar(widget_id, filters: list, column=0, span=12, mode="fields"):
    return widget(widget_id, "filterbar", column, span, "", filters=as_json(filters), displayMode=mode)


def select_filter(name, label, options, default=""):
    entry = {"name": name, "label": label, "type": "select",
             "options": [{"value": v, "label": l} for v, l in options]}
    if default:
        entry["defaultValue"] = default
    return entry


def record(widget_id, title, query_name, column, span, fields: list, variant="grid", **extra):
    return widget(widget_id, "recordsummary", column, span, title, queryName=query_name, variant=variant,
                  fields=as_json(fields), **extra)


def page_link(page_id: int, param: str, field: str) -> dict:
    """A grid link column that opens another page with one parameter taken from the row."""
    return {"pageId": page_id, "params": {param: field}, "requiredParams": [param]}


def scale_column(title, stops, width=None, **extra) -> dict:
    """A numeric column coloured along [(value, colour)] stops (conditional formatting)."""
    return column_config(title, "number", width, useCustomRenderer="colorScale",
                         colorStops=[{"value": str(v), "color": c} for v, c in stops], **extra)
