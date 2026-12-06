"""The workflows "Initiate payment" and "Card actions": every external call goes through a Capisco connector or
the Ledger API service connection.

Initiate payment (started from the Payment desk with payee, IBAN, account, amount, currency, reference):
  prepare (idempotency key, amount) -> Risk check API: create assessment (connector node)
    -> block: invalid IBAN, nothing sent
    -> release: Ledger API: initiate payment (connector node, 2 retries with the same idempotency key)
    -> review: four-eyes approval (a second person) -> Ledger API: POST /v1/payments through the service connection
       "Ledger API" (HTTP node, same idempotency key) -> audit record
  A risk check that fails stops the payment (fail closed). The release after an approval uses the HTTP node
  because Capisco 0.0.3 resumes an approved run without the signed-in user, which a connector node needs
  (capisco/README.md, "Known limits").

Card actions (started from Customer 360 with the selected card, action and reason):
  freeze or unfreeze through the Ledger API connector.
"""
from __future__ import annotations

import content_model as model

# Run variables reach a script node as `input`; whatever it puts into `output` becomes a run variable.
PREPARE = """function text(value) { return value === undefined || value === null ? '' : String(value); }
var raw = text(input.amount).replace(/\\s/g, '').replace(',', '.');
var value = Number(raw);
output.amount_ok = raw !== '' && isFinite(value) && value >= 0.01 && value <= 1000000;
output.amount_text = output.amount_ok ? value.toFixed(2) : raw;
output.currency_code = (text(input.currency) || 'EUR').toUpperCase();
output.iban_text = text(input.iban).replace(/\\s/g, '').toUpperCase();
output.reference_text = text(input.remittance);
output.payment_key = 'desk-' + Date.now().toString(36) + '-' + Math.floor(Math.random() * 1e12).toString(36);"""

PAYMENT_BODY = {"debtorAccountId": "${debtorAccountId}", "creditorName": "${name}", "creditorIban": "${iban_text}",
                "amount": "${amount_text}", "currency": "${currency_code}",
                "remittanceInformation": "${reference_text}", "idempotencyKey": "${payment_key}",
                "channel": "ops_workspace", "riskBand": "${assess.band}"}
APPROVAL_TITLE = "Release ${amount_text} ${currency_code} to ${name}"
APPROVAL_DESCRIPTION = ("Risk score ${assess.score} (${assess.band}), payee name ${assess.payeeMatch}, "
                        "from account ${debtorAccountId}")
SUMMARY_FIELDS = [{"label": "Payee", "path": "name"}, {"label": "IBAN", "path": "iban_text"},
                  {"label": "Amount", "path": "amount_text"}, {"label": "Currency", "path": "currency_code"},
                  {"label": "From account", "path": "debtorAccountId"}]


def node(node_id: str, kind: str, label: str, x: int, y: int, configuration: dict | None = None, **data) -> dict:
    payload = {"label": label, "configuration": configuration or {}}
    payload.update(data)
    return {"id": node_id, "type": kind, "position": {"x": x, "y": y}, "data": payload}


def edge(source: str, target: str, handle: str | None = None) -> dict:
    item = {"id": f"e-{source}-{target}" + (f"-{handle}" if handle else ""), "source": source, "target": target}
    if handle:
        item["sourceHandle"] = handle
    return item


def respond(node_id: str, label: str, x: int, y: int, outcome: str, **fields) -> dict:
    template = {"outcome": outcome, **fields}
    return node(node_id, "responseNode", label, x, y, {"responseTemplate": template})


def connector(node_id: str, label: str, x: int, y: int, operation: str, params: dict, retries: int = 0) -> dict:
    configuration = {"operation": f"connector.{operation}", "params": params}
    if retries:
        configuration.update(retryAttempts=retries, retryDelayMs=800, retryBackoff="exponential",
                             retryBackoffFactor=2)
    return node(node_id, "connectorNode", label, x, y, configuration)


def payment() -> dict:
    nodes = [
        node("start", "startNode", "Payment requested", 0, 160,
             {"description": "Started from the Payment desk: name, iban, debtorAccountId, amount, currency, "
                             "remittance."}),
        node("prepare", "scriptNode", "Prepare", 220, 160, {}, scriptContent=PREPARE, language="javascript"),
        node("valid", "conditionalNode", "Amount valid?", 440, 160,
             {"branches": [{"label": "valid", "condition": "amount_ok === true"}]}),
        respond("invalid", "Invalid amount", 440, 340, "not sent: the amount must be between 0.01 and 1,000,000",
                amount="${amount}"),
        connector("assess", "Risk check API: assess", 660, 160, "risk.create-assessment",
                  {"creditorIban": "${iban_text}", "creditorName": "${name}", "amount": "${amount_text}",
                   "currency": "${currency_code}", "debtorAccountId": "${debtorAccountId}"}),
        respond("risk_down", "Risk check unavailable", 660, 340,
                "not sent: the risk check is unavailable, try again later", error="${_lastError}"),
        node("route", "conditionalNode", "Recommendation", 880, 160,
             {"branches": [{"label": "block", "condition": "assess.recommendation === 'block'"},
                           {"label": "review", "condition": "assess.recommendation === 'review'"}]}),
        respond("blocked", "Blocked", 880, 360, "not sent: the IBAN is not valid", score="${assess.score}"),
        connector("pay_now", "Ledger API: initiate payment", 1120, 20, "ledger.initiate-payment", PAYMENT_BODY,
                  retries=2),
        respond("executed", "Executed", 1360, 20, "executed", paymentId="${pay_now.paymentId}",
                status="${pay_now.status}", replayedAfterRetry="${pay_now.idempotentReplay}",
                riskScore="${assess.score}", riskBand="${assess.band}", payeeName="${assess.payeeMatch}",
                idempotencyKey="${payment_key}"),
        respond("pay_failed", "Not booked", 1360, 140, "not booked: the Ledger API did not accept the payment",
                error="${_lastError}", idempotencyKey="${payment_key}"),
        node("review", "approvalNode", "Second person releases", 1120, 260,
             {"title": APPROVAL_TITLE, "description": APPROVAL_DESCRIPTION, "summaryFields": SUMMARY_FIELDS,
              "approvalType": "REVIEW", "allowSelfApproval": False, "expirationHours": 24}),
        node("release", "httpRequestNode", "Ledger API: release payment", 1360, 260,
             {"connection": "Ledger API", "url": "/v1/payments", "method": "POST",
              "headers": {"Idempotency-Key": "${payment_key}"},
              "requestBody": dict(PAYMENT_BODY, approvedBy="${approval.completedBy}"), "retries": 2,
              "expectedStatusCodes": [200, 201]}),
        node("audit_released", "auditNode", "Audit: released", 1600, 260,
             {"action": "PAYMENT_RELEASED", "entityType": "PAYMENT", "entityId": "${release.data.paymentId}",
              "details": {"approvedBy": "${approval.completedBy}", "riskScore": "${assess.score}",
                          "payeeName": "${assess.payeeMatch}", "idempotencyKey": "${payment_key}"}}),
        respond("released", "Released", 1840, 260, "executed after release", paymentId="${release.data.paymentId}",
                approvedBy="${approval.completedBy}"),
        respond("release_failed", "Release not booked", 1600, 400, "approved but not booked",
                error="${_lastError}", idempotencyKey="${payment_key}"),
        node("audit_stopped", "auditNode", "Audit: stopped", 1360, 420,
             {"action": "PAYMENT_STOPPED", "entityType": "PAYMENT", "entityId": "${assess.assessmentId}",
              "details": {"decidedBy": "${approval.completedBy}", "riskScore": "${assess.score}"},
              "outcome": "REJECTED"}),
        respond("stopped", "Stopped", 1600, 520, "not sent: the second person rejected it",
                decidedBy="${approval.completedBy}"),
        respond("expired", "Expired", 1360, 560, "not sent: nobody released it within 24 hours"),
    ]
    edges = [edge("start", "prepare"), edge("prepare", "valid"), edge("valid", "assess", "branch-0"),
             edge("valid", "invalid", "else"), edge("assess", "route"), edge("assess", "risk_down", "error"),
             edge("route", "blocked", "branch-0"), edge("route", "review", "branch-1"),
             edge("route", "pay_now", "else"), edge("pay_now", "executed"), edge("pay_now", "pay_failed", "error"),
             edge("review", "release", "approved"), edge("review", "audit_stopped", "rejected"),
             edge("review", "expired", "expired"), edge("audit_stopped", "stopped"),
             edge("release", "audit_released", "success"), edge("release", "release_failed", "error"),
             edge("release", "release_failed", "timeout"),
             edge("audit_released", "released")]
    return {"name": model.WORKFLOW_PAYMENT, "entryPoint": "start", "active": True, "nodes": nodes, "edges": edges,
            "description": "Risk check, four-eyes release of risky payments and booking in the Ledger API with one "
                           "idempotency key per request.",
            "comment": "Digital Banking demo pack"}


def card() -> dict:
    nodes = [
        node("start", "startNode", "Card selected", 0, 120,
             {"description": "Started from Customer 360 with cardId, status, action (freeze or unfreeze) and "
                             "reason."}),
        node("route", "conditionalNode", "Freeze or unfreeze?", 240, 120,
             {"branches": [{"label": "freeze", "condition": "action === 'freeze'"},
                           {"label": "unfreeze", "condition": "action === 'unfreeze'"}]}),
        connector("freeze", "Ledger API: freeze card", 480, 20, "ledger.freeze-card",
                  {"cardId": "${cardId}", "reason": "${reason}"}),
        connector("unfreeze", "Ledger API: unfreeze card", 480, 220, "ledger.unfreeze-card",
                  {"cardId": "${cardId}", "reason": "resolved"}),
        respond("frozen", "Frozen", 720, 20, "card ${freeze.status}", cardId="${cardId}",
                changed="${freeze.changed}", previousStatus="${freeze.previousStatus}"),
        respond("unfrozen", "Unfrozen", 720, 220, "card ${unfreeze.status}", cardId="${cardId}",
                changed="${unfreeze.changed}", previousStatus="${unfreeze.previousStatus}"),
        respond("failed", "Not changed", 720, 360, "not changed", cardId="${cardId}", error="${_lastError}"),
        respond("unknown", "Unknown action", 240, 320, "not changed: choose freeze or unfreeze"),
    ]
    edges = [edge("start", "route"), edge("route", "freeze", "branch-0"), edge("route", "unfreeze", "branch-1"),
             edge("route", "unknown", "else"), edge("freeze", "frozen"), edge("unfreeze", "unfrozen"),
             edge("freeze", "failed", "error"), edge("unfreeze", "failed", "error")]
    return {"name": model.WORKFLOW_CARD, "entryPoint": "start", "active": True, "nodes": nodes, "edges": edges,
            "description": "Freezes or unfreezes a card through the Ledger API connector.",
            "comment": "Digital Banking demo pack"}


def service_fault() -> dict:
    params = {name: "${" + name + "}" for name in
              ("mode", "rate", "durationSeconds", "extraLatencyMs", "operation")}
    nodes = [
        node("start", "startNode", "Fault requested", 0, 120),
        node("target", "conditionalNode", "Which service?", 240, 120,
             {"branches": [{"label": "Ledger", "condition": "target === 'ledger-ops'"},
                           {"label": "Risk", "condition": "target === 'risk-ops'"}]}),
        connector("ledger_fault", "Set Ledger fault", 480, 0, "ledger-ops.set-fault", params),
        connector("risk_fault", "Set Risk fault", 480, 240, "risk-ops.set-fault", params),
        respond("applied", "Fault applied", 720, 0, "Fault applied"),
        respond("failed", "Fault was not applied", 720, 240, "Fault was not applied", error="${_lastError}"),
        respond("unknown", "Unknown service", 480, 450, "Fault was not applied: unknown service"),
    ]
    edges = [edge("start", "target"), edge("target", "ledger_fault", "branch-0"),
             edge("target", "risk_fault", "branch-1"), edge("target", "unknown", "else")]
    for service in ("ledger_fault", "risk_fault"):
        edges.extend([edge(service, "applied"), edge(service, "failed", "error")])
    return {"name": model.WORKFLOW_FAULT, "entryPoint": "start", "active": True, "nodes": nodes, "edges": edges,
            "description": "Runs the operations connector's administrator-only fault control.",
            "comment": "Digital Banking demo pack"}


def check_payee() -> dict:
    unpack = """var values = JSON.parse(String(input.payeeDetails || '{}'));
output.check_iban = String(values.iban || '').replace(/\\s/g, '').toUpperCase();
output.check_name = String(values.name || '').trim();"""
    nodes = [
        node("start", "startNode", "Payee check requested", 0, 120),
        node("extract", "scriptNode", "Read the payee fields", 220, 120, {}, scriptContent=unpack, language="javascript"),
        connector("check", "Risk check API: check name", 440, 120, "risk.check-payee",
                  {"iban": "${check_iban}", "name": "${check_name}"}),
        respond("checked", "Name checked", 680, 0, "${check.rows.0.result}", registeredName="${check.rows.0.suggestedName}",
                ibanValid="${check.rows.0.ibanValid}", customerId="${customerId}"),
        respond("unavailable", "Name check unavailable", 680, 240, "Check unavailable",
                customerId="${customerId}"),
    ]
    edges = [edge("start", "extract"), edge("extract", "check"), edge("extract", "unavailable", "error"),
             edge("check", "checked"), edge("check", "unavailable", "error")]
    return {"name": model.WORKFLOW_PAYEE, "entryPoint": "start", "active": True, "nodes": nodes, "edges": edges,
            "description": "Checks a name and IBAN before a payment is submitted.",
            "comment": "Digital Banking demo pack"}


def definitions() -> list:
    return [payment(), card(), service_fault(), check_payee()]
