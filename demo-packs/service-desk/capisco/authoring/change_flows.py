"""The change workflows: request a change (standard changes pre-approved, the others decided by the CAB with four
eyes) and record how a change went."""
from __future__ import annotations

import content_model as model
from flow_kit import CALLER, agent_check, branch, edge, flow, node, refused, respond, script, sql, start

CHANGE_CHECK = """function text(v) { return v === undefined || v === null ? '' : String(v).trim(); }
var start = text(input.planned_start).replace(' ', 'T').slice(0, 16);
var hours = Number(text(input.duration_hours) || '0');
var kind = ['standard', 'normal', 'emergency'].indexOf(text(input.change_kind)) >= 0 ? text(input.change_kind) : 'normal';
var risk = ['low', 'medium', 'high'].indexOf(text(input.risk)) >= 0 ? text(input.risk) : 'medium';
output.change_ok = text(input.title).length >= 8 && text(input.ci_id) !== '' && /^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}$/.test(start)
  && hours >= 0.5 && hours <= 12 && !(kind === 'standard' && risk !== 'low');
output.kind_value = kind;
output.risk_value = risk;
output.start_value = start;
output.minutes_value = Math.round(hours * 60);
output.title_value = text(input.title);
output.ci_value = text(input.ci_id);
output.description_value = text(input.description);
output.backout_value = text(input.backout_plan) || 'Restore the previous state from the snapshot taken before.';"""
APPROVAL_SUMMARY = [{"label": "Change", "path": "create.data.0.change_id"}, {"label": "Kind", "path": "kind_value"},
                    {"label": "Risk", "path": "risk_value"}, {"label": "Starts (Bangkok)", "path": "start_value"},
                    {"label": "Minutes", "path": "minutes_value"}, {"label": "Requested by", "path": "who.data.0.username"}]


# The CAB decision touches only the change this run recorded: a reload of the history restarts the change numbers, so
# an approval left open from before could otherwise decide a newer change with the same number.
SAME_REQUEST = "to_char(requested_at AT TIME ZONE 'UTC', 'YYYYMMDDHH24MISSUS') = ?"


def request_change(writer: int) -> dict:
    nodes = [
        start("Started from the Changes page form: title, ci_id, change_kind, risk, planned_start (local), "
              "duration_hours, description, backout_plan."),
        *agent_check(writer),
        script("check", "Check the request", 660, 120, CHANGE_CHECK),
        branch("valid", "Complete?", 880, 120, ("complete", "change_ok === true")),
        respond("incomplete", "Incomplete", 880, 320, "not requested: give a title (8+ characters), a CI, a start "
                "in the future and 0.5 to 12 hours; a standard change must be low risk"),
        sql("create", "Record the change", 1100, 120, writer,
            """INSERT INTO servicedesk.changes (title, change_kind, risk, status, ci_id, team_id, requested_by,
               approved_at, planned_start, planned_end, description, backout_plan)
               SELECT ?, ?, ?, CASE WHEN ? = 'standard' THEN 'approved' ELSE 'awaiting_approval' END, ci.ci_id,
                      ci.owner_team, ?, CASE WHEN ? = 'standard' THEN now() END,
                      (?::timestamp AT TIME ZONE 'Asia/Bangkok'),
                      (?::timestamp AT TIME ZONE 'Asia/Bangkok') + make_interval(mins => ?::int), ?, ?
               FROM servicedesk.configuration_items ci
               WHERE ci.ci_id = ? AND (?::timestamp AT TIME ZONE 'Asia/Bangkok') > now()
               RETURNING change_id, status, to_char(requested_at AT TIME ZONE 'UTC', 'YYYYMMDDHH24MISSUS') AS request_key""",
            ["${title_value}", "${kind_value}", "${risk_value}", "${kind_value}", CALLER, "${kind_value}",
             "${start_value}", "${start_value}", "${minutes_value}", "${description_value}", "${backout_value}",
             "${ci_value}", "${start_value}"]),
        branch("needs_cab", "CAB needed?", 1340, 120, ("recorded", "create.rowCount !== 1"),
               ("standard", "create.data[0].status === 'approved'")),
        respond("not_recorded", "Not recorded", 1340, 320, "not requested: the start lies in the past or the CI is "
                                                         "unknown"),
        respond("pre_approved", "Pre-approved", 1580, 0, "${create.data.0.change_id} is a standard change: "
                                                        "pre-approved and scheduled", changeId="${create.data.0.change_id}"),
        node("cab", "approvalNode", "CAB decides (four eyes)", 1580, 160,
             {"title": "CAB: ${create.data.0.change_id} ${title_value}",
              "description": "${kind_value} change, ${risk_value} risk, on ${ci_value}, starting ${start_value} "
                             "Bangkok time for ${minutes_value} minutes. Back-out: ${backout_value}",
              "summaryFields": APPROVAL_SUMMARY, "approvalType": "REVIEW", "allowSelfApproval": False,
              "requiredRoles": [model.CAB_ROLE],
              "expirationHours": 72}),
        sql("decider", "On the CAB?", 1820, 80, writer,
            "SELECT cab_member FROM servicedesk.agents WHERE username = ? AND active", ["${approval.completedBy}"],
            max_rows=1),
        branch("cab_ok", "CAB member?", 2040, 80, ("cab", "decider.rowCount === 1 && decider.data[0].cab_member "
                                                          "=== true")),
        sql("approve", "Approved", 2260, 0, writer,
            f"""UPDATE servicedesk.changes SET status = 'approved', approved_by = ?, approved_at = now()
               WHERE change_id = ? AND status = 'awaiting_approval' AND {SAME_REQUEST}""",
            ["${approval.completedBy}", "${create.data.0.change_id}", "${create.data.0.request_key}"], write=True),
        sql("reject", "Rejected", 1820, 260, writer,
            f"""UPDATE servicedesk.changes SET status = 'rejected', approved_by = ?, approved_at = now()
               WHERE change_id = ? AND status = 'awaiting_approval' AND {SAME_REQUEST}""",
            ["${approval.completedBy}", "${create.data.0.change_id}", "${create.data.0.request_key}"], write=True),
        sql("lapse", "Not decided or not by the CAB", 2260, 160, writer,
            f"""UPDATE servicedesk.changes SET status = 'cancelled' WHERE change_id = ? AND status = 'awaiting_approval'
                AND {SAME_REQUEST}""",
            ["${create.data.0.change_id}", "${create.data.0.request_key}"], write=True),
        respond("approved", "Approved by the CAB", 2500, 0, "${create.data.0.change_id} approved by "
                                                           "${approval.completedBy}", changeId="${create.data.0.change_id}"),
        respond("rejected", "Rejected by the CAB", 2060, 260, "${create.data.0.change_id} rejected by "
                                                             "${approval.completedBy}"),
        respond("cancelled", "Cancelled", 2500, 160, "${create.data.0.change_id} cancelled: not decided within three "
                                                    "days or not by a CAB member"),
        refused(440, 340),
    ]
    edges = [edge("start", "who"), edge("who", "is_agent"), edge("is_agent", "check", "branch-0"),
             edge("is_agent", "refused", "else"), edge("check", "valid"), edge("valid", "create", "branch-0"),
             edge("valid", "incomplete", "else"), edge("create", "needs_cab"), edge("create", "not_recorded", "error"),
             edge("needs_cab", "not_recorded", "branch-0"), edge("needs_cab", "pre_approved", "branch-1"),
             edge("needs_cab", "cab", "else"), edge("cab", "decider", "approved"), edge("cab", "reject", "rejected"),
             edge("cab", "lapse", "expired"), edge("decider", "cab_ok"), edge("cab_ok", "approve", "branch-0"),
             edge("cab_ok", "lapse", "else"), edge("approve", "approved"), edge("reject", "rejected"),
             edge("lapse", "cancelled")]
    return flow(model.WF_CHANGE, "Records a change. Standard changes are pre-approved; normal and emergency changes "
                "wait for a second person on the CAB (four eyes): only holders of the role CAB_MEMBER see the request, the "
                "requester cannot approve, and an approval by someone who is not a CAB member in the desk's data "
                "cancels the change.", nodes, edges)


def change_outcome(writer: int) -> dict:
    nodes = [start("Started from the Changes page: change_id, outcome (in_progress, completed, failed, cancelled)."),
             *agent_check(writer),
             sql("record", "Record the outcome", 660, 120, writer,
                 """UPDATE servicedesk.changes SET status = ?,
                    finished_at = CASE WHEN ? IN ('completed', 'failed') THEN now() END
                    WHERE change_id = ? AND ? IN ('in_progress', 'completed', 'failed', 'cancelled')
                      AND (status = 'approved' OR (status = 'in_progress' AND ? <> 'in_progress'))""",
                 ["${outcome}", "${outcome}", "${change_id}", "${outcome}", "${outcome}"], write=True),
             branch("changed", "Recorded?", 880, 120, ("yes", "record.updateCount === 1")),
             respond("done", "Recorded", 1100, 40, "${change_id}: ${outcome}"),
             respond("unchanged", "Not recorded", 1100, 200,
                     "not changed: only an approved change can start, and only a running one can finish"),
             refused(440, 340)]
    edges = [edge("start", "who"), edge("who", "is_agent"), edge("is_agent", "record", "branch-0"),
             edge("is_agent", "refused", "else"), edge("record", "changed"), edge("changed", "done", "branch-0"),
             edge("changed", "unchanged", "else"), edge("record", "unchanged", "error")]
    return flow(model.WF_CHANGE_DONE, "Starts an approved change or records how it ended.", nodes, edges)
