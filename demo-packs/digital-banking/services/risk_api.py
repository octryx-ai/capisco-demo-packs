"""Risk check API: a mock payee-name check and payment risk score for the digital-banking pack.

The payee directory (IBAN -> registered holder) comes from the pack's seeded world; the score follows the
documented rules in bankworld/risk_rules.py. Assessments are kept in memory. Contract: openapi/risk-api.yaml.

    RISK_API_KEY=... python services/risk_api.py --port 55442
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from bankworld import ibans, risk_rules, world as world_module  # noqa: E402
from bankworld.incidents import OPERATIONS  # noqa: E402
from mockkit import ApiError, Service, arguments, iso, now, number_param, text_param  # noqa: E402

SPEC = HERE / "openapi" / "risk-api.yaml"
VERSION = "1.0.0"
CURRENCIES = ("EUR", "CHF", "USD", "GBP")


def build_service(options) -> Service:
    directory = world_module.build(options.seed, options.profile).directory
    service = Service("risk-api", VERSION, SPEC, options)
    assessments = []
    median = {name: spec[2] for name, spec in OPERATIONS.items()}

    def payee(iban: str, name: str) -> dict:
        iban = iban.replace(" ", "").upper()
        valid = ibans.valid(iban)
        result = risk_rules.name_match(directory.get(iban), name) if valid else "no_match"
        return {"iban": iban, "ibanValid": valid, "result": result,
                # As in name-check schemes, the registered name is only shown back for a close match.
                "suggestedName": directory.get(iban) if result == "close_match" else None}

    def check_payee(request):
        iban = text_param(request.query, "iban", True, 34)
        name = text_param(request.query, "name", True, 70)
        return dict(payee(iban, name), checkedAt=iso(now()))

    def create_assessment(request):
        body = request.body
        iban = text_param(body, "creditorIban", True, 34)
        name = text_param(body, "creditorName", True, 70)
        amount = number_param(body, "amount", True, 0.01, 10_000_000)
        currency = (text_param(body, "currency", True, 3) or "").upper()
        if currency not in CURRENCIES:
            raise ApiError(400, "invalid_request", "currency must be one of " + ", ".join(CURRENCIES))
        check = payee(iban, name)
        scored = risk_rules.score(amount, currency, check["result"], check["ibanValid"])
        review = risk_rules.needs_review(scored["band"], check["result"])
        with service.lock:
            assessment = {"assessmentId": f"RA-{len(assessments) + 1:06d}", "score": scored["score"],
                          "band": scored["band"], "payeeMatch": check["result"],
                          "recommendation": "block" if not check["ibanValid"] else "review" if review else "release",
                          "reasons": "; ".join(scored["reasons"]), "suggestedName": check["suggestedName"],
                          "assessedAt": iso(now()), "debtorAccountId": text_param(body, "debtorAccountId", False, 20),
                          "creditorName": name, "creditorIban": check["iban"], "amount": amount, "currency": currency}
            assessments.append(assessment)
        return 201, assessment

    def get_assessment(request):
        with service.lock:
            found = next((a for a in assessments if a["assessmentId"] == request.params["assessmentId"]), None)
        if not found:
            raise ApiError(404, "not_found", "Unknown assessment")
        return found

    def list_assessments(request):
        limit = int(number_param(request.query, "limit", False, 1, 500) or 50)
        with service.lock:
            items = list(reversed(assessments))[:limit]
        return {"items": items, "total": len(assessments)}

    service.add("POST", "/v1/assessments", "createAssessment", create_assessment, median["createAssessment"])
    service.add("GET", "/v1/assessments", "listAssessments", list_assessments, 45)
    service.add("GET", "/v1/assessments/{assessmentId}", "getAssessment", get_assessment, 35)
    service.add("GET", "/v1/payee-check", "checkPayee", check_payee, median["checkPayee"])
    return service


def main(argv=None) -> None:
    build_service(arguments("Risk check API", 55442, "RISK_API_KEY", argv)).serve()


if __name__ == "__main__":
    main()
