"""The OpenAPI documents match the services, and the operations the pages use exist in them."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

import content_model as model

SERVICES = Path(__file__).resolve().parent.parent / "services"


def spec(name: str) -> dict:
    return yaml.safe_load((SERVICES / "openapi" / name).read_text(encoding="utf-8"))


def operations(document: dict) -> dict:
    return {op["operationId"]: (method.upper(), path) for path, item in document["paths"].items()
            for method, op in item.items() if method in ("get", "post")}


def kebab(operation_id: str) -> str:
    return re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", operation_id).lower()


def routes(module_name: str, key_env: str, monkeypatch) -> dict:
    import importlib

    import mockkit

    monkeypatch.setenv(key_env, "test-key")
    module = importlib.import_module(module_name)
    service = module.build_service(mockkit.arguments(module_name, 0, key_env, ["--port", "0"]))
    return {operation: method for method, _pattern, operation, _handler, _ops in service.routes}


def test_specs_match_the_services(monkeypatch):
    for file, module, key in (("ledger-api.yaml", "ledger_api", "LEDGER_API_KEY"),
                              ("risk-api.yaml", "risk_api", "RISK_API_KEY")):
        document = spec(file)
        assert document["openapi"].startswith("3.")
        declared = operations(document)
        served = routes(module, key, monkeypatch)
        assert set(declared) == set(served), file
        assert all(declared[op][0] == served[op] for op in declared), file


def test_pages_use_declared_operations():
    ledger, risk = operations(spec("ledger-api.yaml")), operations(spec("risk-api.yaml"))
    for ref, required in model.REQUIRED_OPERATIONS.items():
        document = ledger if ref.startswith("ledger") else risk
        ops = {kebab(op) for op, (_, path) in document.items()
               if path.startswith(model.OPS_PREFIX) == model.CONNECTORS[ref]["ops"]}
        assert set(required) == ops, ref


def test_list_answers_have_items():
    for file in ("ledger-api.yaml", "risk-api.yaml"):
        document = spec(file)
        for path, item in document["paths"].items():
            get = item.get("get")
            if not get or "{" in path.split("/")[-1]:
                continue
            schema = get["responses"]["200"]["content"]["application/json"]["schema"]
            if "$ref" in schema or "allOf" in schema or path.endswith(("balance", "health", "faults", "payee-check")):
                continue
            assert "items" in schema["properties"], path
