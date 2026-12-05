"""The "Approve work order" workflow: check the order is still proposed, wait for a person, write the decision."""
from __future__ import annotations

import content_model as model

READ_ORDER = ("SELECT work_order_id, status, asset_id, kind, priority FROM industrial.work_orders "
              "WHERE work_order_id = ?")
# The status condition makes a late or repeated decision a no-op instead of overwriting an earlier one.
WRITE_APPROVED = ("UPDATE industrial.work_orders SET status = 'approved', approved_by = ? "
                  "WHERE work_order_id = ? AND status = 'proposed'")
WRITE_REJECTED = ("UPDATE industrial.work_orders SET status = 'rejected' "
                  "WHERE work_order_id = ? AND status = 'proposed'")
# Open approvals name the order: the placeholders are the fields of the selected grid row.
APPROVAL_TITLE = "Approve ${work_order_id} on ${asset_id}"
APPROVAL_DESCRIPTION = "${kind|Work order}, priority ${priority|-}, proposed after alert ${alert_id|-}"
SUMMARY_FIELDS = [{"label": "Work order", "path": "work_order_id"}, {"label": "Machine", "path": "asset_id"},
                  {"label": "Kind", "path": "kind"}, {"label": "Priority", "path": "priority"},
                  {"label": "Alert", "path": "alert_id"}]


def node(node_id: str, kind: str, label: str, x: int, y: int, configuration: dict | None = None) -> dict:
    return {"id": node_id, "type": kind, "position": {"x": x, "y": y},
            "data": {"label": label, "configuration": configuration or {}}}


def edge(source: str, target: str, handle: str | None = None) -> dict:
    item = {"id": f"e-{source}-{target}", "source": source, "target": target}
    if handle:
        item["sourceHandle"] = handle
    return item


def respond(node_id, label, x, y, decision, changed_from=None):
    template = {"work_order_id": "${work_order_id}", "decision": decision}
    if changed_from:
        template["rows_changed"] = "${" + changed_from + ".updateCount}"
    return node(node_id, "responseNode", label, x, y, {"responseTemplate": template})


def definition(writer_source_id: int) -> dict:
    """The workflow request body; the data source is the writer that may only touch work_orders."""
    nodes = [
        node("start", "startNode", "Work order selected", 0, 120,
             {"description": "Started from the Work orders page with the selected row (work_order_id)."}),
        node("load_order", "dataQueryNode", "Read current status", 240, 120,
             {"dataSourceId": writer_source_id, "query": READ_ORDER, "parameters": ["${work_order_id}"],
              "maxRows": 1}),
        node("still_proposed", "conditionalNode", "Still proposed?", 480, 120,
             {"branches": [{"label": "proposed",
                            "condition": "load_order.rowCount === 1 && load_order.data[0].status === 'proposed'"}]}),
        node("decide", "approvalNode", "Maintenance planner decides", 720, 40,
             {"title": APPROVAL_TITLE, "description": APPROVAL_DESCRIPTION, "summaryFields": SUMMARY_FIELDS,
              "approvalType": "REVIEW", "allowSelfApproval": True, "expirationHours": 72}),
        node("write_approved", "dataQueryNode", "Set approved", 980, -40,
             {"dataSourceId": writer_source_id, "mode": "write", "query": WRITE_APPROVED,
              "parameters": ["${approval.completedBy}", "${work_order_id}"]}),
        node("write_rejected", "dataQueryNode", "Set rejected", 980, 120,
             {"dataSourceId": writer_source_id, "mode": "write", "query": WRITE_REJECTED,
              "parameters": ["${work_order_id}"]}),
        respond("done_approved", "Approved", 1220, -40, "approved", "write_approved"),
        respond("done_rejected", "Rejected", 1220, 120, "rejected", "write_rejected"),
        respond("done_expired", "Expired", 980, 260, "expired - no change"),
        respond("not_proposed", "Already decided", 720, 260, "not proposed - no change"),
    ]
    edges = [edge("start", "load_order"), edge("load_order", "still_proposed"),
             edge("still_proposed", "decide", "branch-0"), edge("still_proposed", "not_proposed", "else"),
             edge("decide", "write_approved", "approved"), edge("decide", "write_rejected", "rejected"),
             edge("decide", "done_expired", "expired"),
             edge("write_approved", "done_approved"), edge("write_rejected", "done_rejected")]
    return {"name": model.WORKFLOW_NAME, "entryPoint": "start", "active": True, "nodes": nodes, "edges": edges,
            "description": "Human approval of a rule-proposed maintenance work order. Writes only status and "
                           "approved_by of industrial.work_orders through the writer data source.",
            "comment": "Industrial Intelligence demo pack"}
