"""Service levels: per team how many tickets met their target, how fast, how the backlog ages, week by week."""
from __future__ import annotations

import content_model as model
from desk_kit import place, progress, sized
from layout_kit import as_json, chart, heading, page, query, row, text, widget

C = model.C


def service_levels(ds: dict, ids: dict) -> dict:
    queries = [
        query("teams", ds["Team service levels"], f"""SELECT *, team || ' · ' || resolved_30d || ' resolved · median '
                                                             || coalesce(median_hours::text, '-') || ' h · '
                                                             || open_now || ' open, ' || overdue_now || ' overdue'
                                                             AS line FROM {C}.team_service_levels
                                                      ORDER BY attainment_pct NULLS LAST""",
              "Per team: last 30 days and the backlog now"),
        query("overall", ds["Team service levels"], f"""SELECT round(sum(attainment_pct * resolved_30d)
                                                                    / nullif(sum(resolved_30d), 0), 1) AS attainment,
                   round(sum(response_pct * resolved_30d) / nullif(sum(resolved_30d), 0), 1) AS response,
                   sum(open_now) AS open_now, sum(overdue_now) AS overdue_now
                 FROM {C}.team_service_levels""", "Whole desk"),
        query("weekly", ds["Service levels by week"], f"""SELECT week, team, attainment_pct / 100.0 AS attainment
                                                           FROM {C}.sla_weekly ORDER BY week""",
              "Share resolved within target per team and week"),
        query("durations", ds["Ticket board"], f"""SELECT priority_text, team, resolution_hours FROM {C}.ticket_board
                                              WHERE resolved_at > now() - interval '30 days'
                                                AND resolution_hours < 400 ORDER BY priority""",
              "Resolution times of the last 30 days"),
        query("flow", ds["Daily ticket flow"], f"SELECT day, opened, resolved, open_at_end FROM {C}.daily_flow",
              "Opened, resolved and open per day"),
        query("aging", ds["Ticket board"], f"""SELECT substr(age_bucket, 3) AS age, count(*) AS tickets
                                          FROM {C}.backlog_aging GROUP BY age_bucket ORDER BY age_bucket""",
              "Open tickets by age"),
    ]
    team_rows = row("sl-teams", [
        text("sl-team-line", "{{row.line}}", 0, 4, "default"),
        progress("sl-team-resolve", "Resolved within target · goal 90 %", "{{row.attainment_pct}}", 4, 3,
                 bands=[{"max": 80, "color": "#b3261e"}, {"max": 90, "color": "#c27c0e"},
                        {"max": 100, "color": "#18794e"}]),
        progress("sl-team-answer", "First answer within target", "{{row.response_pct}}", 7, 3,
                 bands=[{"max": 80, "color": "#b3261e"}, {"max": 90, "color": "#c27c0e"},
                        {"max": 100, "color": "#18794e"}]),
        progress("sl-team-happy", "Satisfaction", "{{row.satisfaction}}", 10, 2, maximum="5",
                 bands=[{"max": 60, "color": "#b3261e"}, {"max": 80, "color": "#c27c0e"},
                        {"max": 100, "color": "#18794e"}]),
    ], repeatQuery="teams", repeatKeyField="team_id", appearance="list-row", repeatEmptyText="No teams")
    overall = row("sl-overall", place([[
        progress("sl-all-resolve", "Whole desk: resolved within target", "{{queries.overall.data[0].attainment}}",
                 span=3, variant="ring", bands=[{"max": 80, "color": "#b3261e"}, {"max": 90, "color": "#c27c0e"},
                                                {"max": 100, "color": "#18794e"}]),
        progress("sl-all-answer", "Whole desk: first answer within target", "{{queries.overall.data[0].response}}",
                 span=3, variant="ring", bands=[{"max": 80, "color": "#b3261e"}, {"max": 90, "color": "#c27c0e"},
                                                {"max": 100, "color": "#18794e"}]),
        progress("sl-all-overdue", "Open tickets past their target", "{{queries.overall.data[0].overdue_now}}",
                 span=3, variant="ring", maximum="{{queries.overall.data[0].open_now}}",
                 bands=[{"max": 10, "color": "#18794e"}, {"max": 25, "color": "#c27c0e"},
                        {"max": 100, "color": "#b3261e"}]),
        text("sl-all-note", "Targets run in clock hours from the moment a ticket is opened: incidents P1 4 h, P2 8 h, "
                            "P3 1 day, P4 3 days; requests P2 2 days, P3 5 days, P4 10 days.", span=3),
    ]]), columnFlow="rows", appearance="panel")
    weekly = sized(widget("sl-weekly", "timeseriestable", 0, 6, "Resolved within target, week by week",
                          queryName="weekly", entityField="team", timeField="week", valueFields="attainment",
                          agg="avg", valueFormat="percent:0", compare="previous", changeAs="difference",
                          colorRule="upGood", sortBy="", exportMenu="false"), 330)
    spread = sized(widget("sl-spread", "boxplot", 6, 6, "Hours to resolve by priority · last 30 days",
                          queryName="durations", groupField="priority_text", valueField="resolution_hours",
                          showNotes="false"), 330)
    flow = chart("sl-flow", "Opened and resolved per day, and the open backlog", "flow", 0, 7, "day",
                 "opened,resolved", "line", y2Fields="open_at_end", y2ChartType="line", xValueType="timestamp",
                 xFormat="date", height="280", colors="#6b3fa0,#18794e,#c27c0e",
                 seriesLabels=as_json({"opened": "Opened", "resolved": "Resolved", "open_at_end": "Open at day end"}))
    aging = chart("sl-aging", "How old the open tickets are", "aging", 7, 5, "age", "tickets", "bar",
                  height="280", showLegend="false", colors="#6b3fa0")
    sized(flow, 360)
    sized(aging, 360)
    return page("Service levels", [
        row("sl-head", [heading("sl-title", "Service levels", level="h1", icon="Gauge"),
                        text("sl-context", "How the desk keeps its promises: last 30 days per team, the backlog now, "
                                           "week by week.")], columnFlow="rows", stackGap=4),
        overall,
        row("sl-team-title", [heading("sl-team-heading", "Teams, weakest first", level="h3", icon="Users")]),
        team_rows,
        row("sl-trends", place([[weekly, spread], [flow, aging]]), columnFlow="rows"),
    ], queries)
