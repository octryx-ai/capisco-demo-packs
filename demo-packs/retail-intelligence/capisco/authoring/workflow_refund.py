"""The "Approve refund" workflow: check the request is still open, wait for a person, write the decision."""
from __future__ import annotations

import content_model as model

READ_REQUEST = ("SELECT refund_id, status, customer_id, amount FROM retail.refund_requests WHERE refund_id = ?")
# The status condition makes a late or repeated decision a no-op instead of overwriting an earlier one.
WRITE_APPROVED = ("UPDATE retail.refund_requests SET status = 'approved', approver = ? "
                  "WHERE refund_id = ? AND status = 'requested'")
WRITE_REJECTED = ("UPDATE retail.refund_requests SET status = 'rejected' "
                  "WHERE refund_id = ? AND status = 'requested'")
# Open approvals name the request: the placeholders are the fields of the selected grid row.
APPROVAL_TITLE = "Refund ${refund_id} of ${amount} GBP"
APPROVAL_DESCRIPTION = "${reason|Refund}, customer ${customer_id|-} in ${country|-}, invoice ${invoice_no|-}"
SUMMARY_FIELDS = [{"label": "Refund", "path": "refund_id"}, {"label": "Customer", "path": "customer_id"},
                  {"label": "Amount GBP", "path": "amount"}, {"label": "Reason", "path": "reason"},
                  {"label": "Segment", "path": "segment"}, {"label": "Flag", "path": "flag"}]


def node(node_id: str, kind: str, label: str, x: int, y: int, configuration: dict | None = None) -> dict:
    return {"id": node_id, "type": kind, "position": {"x": x, "y": y},
            "data": {"label": label, "configuration": configuration or {}}}


def edge(source: str, target: str, handle: str | None = None) -> dict:
    item = {"id": f"e-{source}-{target}", "source": source, "target": target}
    if handle:
        item["sourceHandle"] = handle
    return item


def respond(node_id, label, x, y, decision, changed_from=None):
    template = {"refund_id": "${refund_id}", "decision": decision}
    if changed_from:
        template["rows_changed"] = "${" + changed_from + ".updateCount}"
    return node(node_id, "responseNode", label, x, y, {"responseTemplate": template})


def definition(writer_source_id: int) -> dict:
    """The workflow request body; the data source is the writer that may only touch refund_requests."""
    nodes = [
        node("start", "startNode", "Refund request selected", 0, 120,
             {"description": "Started from the Returns queue with the selected row (refund_id)."}),
        node("load_request", "dataQueryNode", "Read current status", 240, 120,
             {"dataSourceId": writer_source_id, "query": READ_REQUEST, "parameters": ["${refund_id}"],
              "maxRows": 1}),
        node("still_requested", "conditionalNode", "Still requested?", 480, 120,
             {"branches": [{"label": "requested",
                            "condition": "load_request.rowCount === 1 && load_request.data[0].status === 'requested'"}]}),
        node("decide", "approvalNode", "Customer care decides", 720, 40,
             {"title": APPROVAL_TITLE, "description": APPROVAL_DESCRIPTION, "summaryFields": SUMMARY_FIELDS,
              "approvalType": "REVIEW", "allowSelfApproval": True, "expirationHours": 72}),
        node("write_approved", "dataQueryNode", "Set approved", 980, -40,
             {"dataSourceId": writer_source_id, "mode": "write", "query": WRITE_APPROVED,
              "parameters": ["${approval.completedBy}", "${refund_id}"]}),
        node("write_rejected", "dataQueryNode", "Set rejected", 980, 120,
             {"dataSourceId": writer_source_id, "mode": "write", "query": WRITE_REJECTED,
              "parameters": ["${refund_id}"]}),
        respond("done_approved", "Approved", 1220, -40, "approved", "write_approved"),
        respond("done_rejected", "Rejected", 1220, 120, "rejected", "write_rejected"),
        respond("done_expired", "Expired", 980, 260, "expired - no change"),
        respond("not_requested", "Already decided", 720, 260, "not requested - no change"),
    ]
    edges = [edge("start", "load_request"), edge("load_request", "still_requested"),
             edge("still_requested", "decide", "branch-0"), edge("still_requested", "not_requested", "else"),
             edge("decide", "write_approved", "approved"), edge("decide", "write_rejected", "rejected"),
             edge("decide", "done_expired", "expired"),
             edge("write_approved", "done_approved"), edge("write_rejected", "done_rejected")]
    return {"name": model.WORKFLOW_NAME, "entryPoint": "start", "active": True, "nodes": nodes, "edges": edges,
            "description": "Human approval of a manual refund request. Writes only status and approver of "
                           "retail.refund_requests through the writer data source.",
            "comment": "Retail Intelligence demo pack"}
