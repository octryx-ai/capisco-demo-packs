"""Widgets of the work-queue pages: SLA chips, progress bars, timelines, lists, cards, the CI graph and requests."""
from __future__ import annotations

from layout_kit import as_json, widget

PURPLE = "#6b3fa0"
# CI status -> ring colour; kind -> icon (Lucide) and colour; relation -> edge colour.
CI_STATUS = {"operational": "#18794e", "degraded": "#c27c0e", "down": "#b3261e", "maintenance": "#2f6fb3",
             "retired": "#7b8391"}
CI_KINDS = {"Ticket": ("Ticket", "#b3261e"), "Service": ("Layers", "#6b3fa0"), "Application": ("AppWindow", "#2f6fb3"),
            "Server": ("Server", "#1f7a6d"), "Database": ("Database", "#9a5b13"),
            "Network device": ("Router", "#4b5563")}
RELATIONS = {"raised on": "#b3261e", "depends on": "#6b3fa0", "runs on": "#2f6fb3", "uses": "#1f7a6d", "hosted on": "#9a5b13",
             "connects to": "#8b93a1", "uplink": "#4b5563", "manages": "#b8a1d9", "watches": "#b8a1d9",
             "reached through": "#b8a1d9"}
SLA_CHIP = {"breached": {"text": "Overdue", "color": "#b3261e", "icon": "Siren"},
            "due_1h": {"text": "Under 1 h", "color": "#b3261e", "icon": "AlarmClock"},
            "due_4h": {"text": "Under 4 h", "color": "#c27c0e", "icon": "Clock3"},
            "on_track": {"text": "On track", "color": "#18794e", "icon": "Clock"},
            "met": {"text": "Target met", "color": "#18794e", "icon": "CircleCheck"},
            "missed": {"text": "Target missed", "color": "#b3261e", "icon": "CircleAlert"}}
PRIORITY_CHIP = {"P1": {"text": "P1 Critical", "color": "#b3261e", "icon": "Flame"},
                 "P2": {"text": "P2 High", "color": "#c27c0e", "icon": "ArrowUp"},
                 "P3": {"text": "P3 Moderate", "color": "#2f6fb3", "icon": "Minus"},
                 "P4": {"text": "P4 Low", "color": "#6b7280", "icon": "ArrowDown"}}
STATUS_CHIP = {"new": {"text": "New", "color": PURPLE}, "assigned": {"text": "Assigned", "color": "#2f6fb3"},
               "in_progress": {"text": "In progress", "color": "#2f6fb3"},
               "waiting": {"text": "Waiting for requester", "color": "#c27c0e", "icon": "Hourglass"},
               "resolved": {"text": "Resolved", "color": "#18794e", "icon": "CircleCheck"},
               "closed": {"text": "Closed", "color": "#6b7280", "icon": "Archive"}}
SLA_BANDS = [{"max": 50, "color": "#18794e"}, {"max": 85, "color": "#c27c0e"}, {"max": 100000, "color": "#b3261e"}]


def sized(item: dict, height: int) -> dict:
    item["flowHeight"] = height
    return item


def lazy(query: dict) -> dict:
    query.update(runOnLoad=False, loadOnFirstUse=True)
    return query


def place(rows: list, tab: str | None = None) -> list:
    """Lays rows of widgets onto the 12-column grid (columnRow = row index), optionally into a section tab."""
    placed = []
    for index, items in enumerate(rows):
        column = 0
        for item in items:
            item.update(column=column, columnRow=index)
            column += item["columnSpan"]
            if tab:
                item["properties"]["sectionTab"] = tab
            placed.append(item)
        if column > 12:
            raise ValueError(f"row {index} of tab {tab} spans {column} columns")
    return placed


def chip(widget_id, value_template, mapping, column=0, span=2, size="md", variant="soft", **extra):
    """A status pill: one raw value mapped to text, colour and icon ('*' = any other value)."""
    return widget(widget_id, "badge", column, span, "", valueTemplate=value_template, mapping=as_json(mapping),
                  variant=variant, size=size, defaultColor="#6b7280", **extra)


def progress(widget_id, label, value, column=0, span=4, maximum="100", variant="bar", bands=None, **extra):
    return widget(widget_id, "progress", column, span, "", label=label, value=value, max=maximum, variant=variant,
                  showPercent=extra.pop("showPercent", "true"), barHeight=extra.pop("barHeight", "8"),
                  ringSize=extra.pop("ringSize", "104"), ringThickness="10", color=PURPLE, trackColor="#ece8f3",
                  thresholds=as_json(bands if bands is not None else SLA_BANDS), **extra)


def timeline(widget_id, title, query_name, column=0, span=8, **extra):
    props = dict(queryName=query_name, timeField="at", titleField="${kind_label} · ${actor_name}",
                 textField="body", iconField="icon", colorField="color", sortOrder="desc", timelineStyle="outline",
                 timeFormat="datetime", timeZone="Asia/Bangkok", dataLimit="200", defaultColor=PURPLE,
                 emptyText="Nothing has happened yet")
    props.update(extra)
    return widget(widget_id, "timeline", column, span, title, **props)


def work_list(widget_id, title, query_name, column, span, link, empty, **extra):
    """A clickable list with an SLA stripe per row (tone column) that opens the ticket."""
    props = dict(queryName=query_name, titleTemplate="${ticket_id} · ${title}",
                 subtitleTemplate="${requester_name} · ${requester_site} · ${category}",
                 valueTemplate="${sla_chip}", toneField="tone", link=as_json(link), showDividers="true",
                 emptyText=empty, dataLimit="50")
    props.update(extra)
    return widget(widget_id, "list", column, span, title, **props)


def graph(widget_id, query_name, span, height, **extra):
    """Dependencies with a Lucide icon per kind, status rings, country flags and edge colours per relation."""
    props = dict(queryName=query_name, format="edges", layout="cose", graphStyle="outline", toolbar="basic",
                 nodeIcons="true", sourceLabelField="source_label", targetLabelField="target_label",
                 sourceGroupField="source_group", targetGroupField="target_group",
                 sourceHighlightField="source_status", targetHighlightField="target_status",
                 highlightColors=as_json(CI_STATUS), edgeColorField="outcome", edgeColors=as_json(RELATIONS),
                 typeIcons=as_json({kind.lower(): icon for kind, (icon, _) in CI_KINDS.items()}),
                 nodeColors=as_json({kind: color for kind, (_, color) in CI_KINDS.items()}),
                 badgeKind="flag", sourceBadgeField="source_country", targetBadgeField="target_country",
                 showNotes="false")
    props.update(extra)
    return sized(widget(widget_id, "graph", 0, span, "", **props), height)


def request_field(name, label, kind="text", mandatory=True, **extra) -> dict:
    field = {"name": name, "label": label, "type": kind, "mandatory": mandatory}
    field.update(extra)
    return field


def action_button(widget_id, label, workflow, payload, column, span, icon, variant="secondary", fields=None,
                  confirm=None, success=None, **properties):
    """A standalone button that runs a workflow (optionally asking for request fields first)."""
    action = {"workflowName": workflow, "additionalPayload": payload, "requiresSelection": False,
              "showResultDialog": True}
    if fields:
        action["requestFields"] = as_json(fields)
    if confirm:
        action.update(confirmationRequired=True, confirmationMessage=confirm)
    if success:
        action["successMessage"] = success
    return widget(widget_id, "button", column, span, label, refreshQueries="true", mainAction=action,
                  style=as_json({"variant": variant, "icon": icon, "flat": True, "size": "sm"}), **properties)


def form(widget_id, column, span, schema: dict, content=""):
    return widget(widget_id, "formbuilder", column, span, content, schema=as_json(schema))
