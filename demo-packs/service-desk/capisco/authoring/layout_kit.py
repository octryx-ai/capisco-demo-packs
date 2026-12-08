"""Small builders for App Builder page layouts (containers, widgets, page queries) as plain dictionaries."""
from __future__ import annotations

import json

INK_MUTED = "#55606e"
# Badge colours (background, text) of every status value the service desk pages show.
GOOD, WARN, BAD, INFO, QUIET, PURPLE = ("#dff3e8", "#14532d"), ("#fdf0d5", "#7a4a05"), ("#fde2e1", "#8f1d1b"), \
    ("#e6edf7", "#26497f"), ("#eef0f3", "#3c4552"), ("#efe7f8", "#4b2a78")
TONES = {
    # tickets
    "new": PURPLE, "assigned": INFO, "in_progress": INFO, "waiting": WARN, "resolved": GOOD, "closed": QUIET,
    "P1": BAD, "P2": WARN, "P3": INFO, "P4": QUIET, "incident": BAD, "request": INFO,
    "breached": BAD, "due_1h": BAD, "due_4h": WARN, "on_track": GOOD, "met": GOOD, "missed": BAD,
    "pending": QUIET, "overdue": BAD,
    # changes and problems
    "awaiting_approval": PURPLE, "approved": INFO, "rejected": BAD, "completed": GOOD, "failed": BAD,
    "cancelled": QUIET, "standard": QUIET, "normal": INFO, "emergency": BAD, "low": GOOD, "medium": WARN,
    "high": BAD, "open": WARN, "known_error": PURPLE,
    # configuration items
    "operational": GOOD, "degraded": WARN, "down": BAD, "maintenance": INFO, "retired": QUIET,
}
LABELS = {"in_progress": "in progress", "due_1h": "under 1 h", "due_4h": "under 4 h", "on_track": "on track",
          "breached": "overdue", "awaiting_approval": "waiting for CAB", "known_error": "known error",
          "P1": "P1 critical", "P2": "P2 high", "P3": "P3 moderate", "P4": "P4 low"}


def as_json(value) -> str:
    """Widget properties that hold JSON are stored as strings."""
    return json.dumps(value, separators=(",", ":"))


def page(title: str, containers: list, queries: list, **settings) -> dict:
    """A page that uses the full width of the window (no canvas maximum width)."""
    return {"version": 1, "settings": {"title": title, **settings},
            "containers": containers, "queries": queries}


def query(name: str, dataset_id: int, sql: str, description: str, **extra) -> dict:
    return {"name": name, "kind": "sql", "datasetId": dataset_id, "sql": sql, "description": description,
            "runOnLoad": True, **extra}


def live(name: str, operation: str, params: dict, description: str, **extra) -> dict:
    """A page query answered by a connector READ operation (connector.<target>.<operation>) at view time."""
    return {"name": name, "kind": "provider", "providerId": f"connector.{operation}", "params": params,
            "description": description, "runOnLoad": True, **extra}


def conversation_entries(name: str, context: str, description: str, **extra) -> dict:
    """The entries of a ticket's conversation from Capisco's conversation store (provider conversation.entries).

    The query waits for the one row of `context` and takes the conversation reference from its column
    conversation_ref; the server decides per reader which entries they see (internal ones only for the team)."""
    return {"name": name, "kind": "provider", "providerId": "conversation.entries", "contextQuery": context,
            "params": {"conversation": "${conversation_ref}"}, "requiredParams": ["conversation"],
            "description": description, "runOnLoad": True, "datasetId": "", "sql": "", **extra}


def row(container_id: str, components: list, columns: int = 12, **extra) -> dict:
    return {"id": container_id, "type": "container", "layout": "1", "layoutType": "columns",
            "columnCount": columns, "columnGap": 14, "minColumnWidth": 60, "components": components, **extra}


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
        # The company works in Bangkok time; the zone name after each value would only cut the column.
        config.update(format="timestamp", dataType="timestamp", dateFormat="dd MMM HH:mm", timeZone="Asia/Bangkok",
                      showTimeZone=False)
        width = max(int(width or 0), 130)  # "28 Jan 19:42" in full
    elif kind == "date":
        config.update(format="date", dataType="date", dateFormat="yyyy-MM-dd")
    if width:
        config["width"] = str(width)
    config.update(extra)
    return config


def badge_column(title, values, width=110) -> dict:
    """A text column rendered as coloured badges for the given status values."""
    mappings = [{"sourceValue": str(v), "displayValue": LABELS.get(str(v), str(v).replace("_", " ")),
                 "customRenderer": "badge",
                 "backgroundColor": TONES[str(v)][0], "textColor": TONES[str(v)][1]} for v in values]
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


def workflow_button(widget_id, label, workflow, payload, column, span, icon, variant="primary", **action):
    return widget(widget_id, "button", column, span, label, refreshQueries="true",
                  mainAction={"workflowName": workflow, "additionalPayload": payload,
                              "requiresSelection": False, "showResultDialog": True, **action},
                  style=as_json({"variant": variant, "icon": icon, "flat": True, "size": "sm"}))
