"""Changes: the change calendar, the CAB's open approvals (four eyes), a request form and the change register."""
from __future__ import annotations

import content_model as model
from desk_kit import form, place, sized
from layout_kit import as_json, badge_column, column_config, filterbar, grid, heading, page, query, row, select_filter, \
    text, widget

C = model.C


def changes(ds: dict, ids: dict) -> dict:
    board = ds["Change schedule"]
    where = """('${filter.team}' = '' OR team_id = '${filter.team}')
       AND ('${filter.status}' = '' OR status = '${filter.status}')
       AND ('${filter.risk}' = '' OR risk = '${filter.risk}')"""
    queries = [
        query("calendar", board, f"""SELECT change_id, change_id || ' ' || title AS label, team, risk, status,
                                            planned_start AT TIME ZONE 'Asia/Bangkok' AS starts,
                                            planned_end AT TIME ZONE 'Asia/Bangkok' AS ends
                                     FROM {C}.change_board
                                     WHERE planned_end > now() - interval '7 days'
                                       AND planned_start < now() + interval '16 days'
                                       AND status NOT IN ('rejected', 'cancelled') AND {where}
                                     ORDER BY planned_start""", "Changes from a week ago to two weeks ahead"),
        query("per_day", board, f"""SELECT start_day AS day, count(*) AS changes FROM {C}.change_board
                                    WHERE start_day > (now() AT TIME ZONE 'Asia/Bangkok')::date - 90 AND {where}
                                    GROUP BY 1 ORDER BY 1""", "Changes per day"),
        query("register", board, f"""SELECT * FROM {C}.change_board WHERE {where}
                                     ORDER BY upcoming DESC, CASE WHEN upcoming THEN planned_start END,
                                              planned_start DESC""", "All changes", limit=400),
        query("cis", ds["CI catalogue"], f"SELECT value, label FROM {C}.choice_cis ORDER BY label",
              "Configuration items to change"),
        query("teams", board, "SELECT team_id AS value, name AS label FROM servicedesk.teams ORDER BY name", "Teams"),
    ]
    filters = [{"name": "team", "label": "Team", "type": "select", "optionsQuery": "teams", "valueField": "value",
                "labelField": "label"},
               select_filter("status", "Status", [("awaiting_approval", "Waiting for CAB"), ("approved", "Approved"),
                                                  ("in_progress", "In progress"), ("completed", "Completed"),
                                                  ("failed", "Failed"), ("rejected", "Rejected"),
                                                  ("cancelled", "Cancelled")]),
               select_filter("risk", "Risk", [("low", "Low"), ("medium", "Medium"), ("high", "High")])]
    gantt = sized(widget("ch-gantt", "gantt", 0, 12, "Change calendar · a week back, two weeks ahead (Bangkok time)",
                         queryName="calendar", labelField="label", startField="starts", endField="ends",
                         laneField="team", colorField="risk", colorScheme="byValue",
                         colorMap=as_json({"low": "#18794e", "medium": "#c27c0e", "high": "#b3261e"}),
                         showToday="true", showNotes="false", exportMenu="false"), 560)
    request = form("ch-request", 0, 7, {
        "title": "Request a change", "submitLabel": "Send to the CAB", "columns": 2,
        "description": "Normal and emergency changes wait for a CAB member other than you. Standard changes are "
                       "pre-approved and must be low risk.",
        "workflowName": model.WF_CHANGE, "refreshQueries": ["calendar", "register", "per_day"],
        "fields": [
            {"id": "title", "label": "What changes", "type": "text", "required": True, "maxLength": 160,
             "columnSpan": 2},
            {"id": "ci_id", "label": "Configuration item", "type": "select", "required": True,
             "optionsQuery": "cis", "optionsValueField": "value", "optionsLabelField": "label"},
            {"id": "change_kind", "label": "Kind", "type": "select", "required": True, "defaultValue": "normal",
             "display": "buttons", "options": [{"value": "standard", "label": "Standard"},
                                               {"value": "normal", "label": "Normal"},
                                               {"value": "emergency", "label": "Emergency"}]},
            {"id": "planned_start", "label": "Starts (Bangkok time)", "type": "text", "required": True,
             "placeholder": "2026-12-15 22:00", "maxLength": 16},
            {"id": "duration_hours", "label": "Hours", "type": "number", "required": True, "min": 0.5, "max": 12,
             "step": 0.5, "defaultValue": 2},
            {"id": "risk", "label": "Risk", "type": "select", "required": True, "defaultValue": "medium",
             "display": "buttons", "options": [{"value": "low", "label": "Low"}, {"value": "medium", "label": "Medium"},
                                               {"value": "high", "label": "High"}]},
            {"id": "backout_plan", "label": "Back-out plan", "type": "text", "maxLength": 300},
            {"id": "description", "label": "Why and how", "type": "textarea", "maxLength": 2000, "columnSpan": 2}]})
    approvals = widget("ch-cab", "approvalpanel", 7, 5, "Waiting for the CAB (you cannot approve your own)",
                       refreshSeconds=15, maxItems=8)
    calendar = sized(widget("ch-days", "calendarheatmap", 7, 5, "Changes per day", queryName="per_day",
                            dateField="day", valueField="changes", valueFormat="integer", showNotes="false",
                            exportMenu="false"), 230)
    outcome = [{"id": f"outcome-{value}", "label": label, "icon": icon, "actionType": "workflow",
                "workflow": model.WF_CHANGE_DONE, "workflowFields": "change_id", "requiresSelection": True,
                "multiSelectAllowed": False, "workflowInput": as_json({"outcome": value}),
                "confirmationRequired": True, "confirmationMessage": f"{label}: record this for the selected change?"}
               for value, label, icon in (("in_progress", "Start", "Play"), ("completed", "Completed", "CircleCheck"),
                                          ("failed", "Failed, backed out", "CircleX"),
                                          ("cancelled", "Cancel", "Ban"))]
    register = grid("ch-register", "Change register", "register", 0, 12, {
        "change_id": column_config("Change", width=115),
        "status": badge_column("Status", ["awaiting_approval", "approved", "in_progress", "completed", "failed",
                                          "rejected", "cancelled"], 140),
        "window_local": column_config("Window (Bangkok)", width=175),
        "title": column_config("What changes", width=300),
        "change_kind": badge_column("Kind", ["standard", "normal", "emergency"], 110),
        "risk": badge_column("Risk", ["low", "medium", "high"], 90),
        "ci_name": column_config("CI", width=140), "team": column_config("Team", width=170),
        "requested_by_name": column_config("Requested by", width=150),
        "approval": column_config("CAB decision by", width=150),
        "services": column_config("Services touched", width=260),
        "incidents": column_config("Incidents", "number", 95, decimals=0)},
        page_size=15, max_height=560, showActionBar="true", actionButtons=outcome)
    plan = place([[gantt], [request, approvals]])
    request["columnRowSpan"] = 2
    calendar.update(column=7, columnRow=2)
    return page("Changes", [
        row("ch-head", [heading("ch-title", "Changes", level="h1", icon="CalendarRange"),
                        text("ch-context", "Planned work on the configuration items. Normal and emergency changes "
                                           "need a second person on the change advisory board (CAB).")],
            columnFlow="rows", stackGap=4),
        row("ch-filters", [filterbar("ch-filterbar", filters)]),
        row("ch-plan", plan + [calendar], columnFlow="rows"),
        row("ch-list", [register]),
    ], queries)
