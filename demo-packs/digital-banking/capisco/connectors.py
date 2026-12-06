"""Service connections and REST connectors of the Digital Banking content, registered through Capisco's REST API.

1. One service connection per external service: base URL and API key (header X-API-Key) from the environment
   (LEDGER_API_URL / LEDGER_API_KEY, RISK_API_URL / RISK_API_KEY) or, for local mocks, data/mocks/keys.env.
   The key is stored encrypted in Capisco and is never printed or exported.
2. Capisco's OpenAPI import (POST /api/connectors/openapi/preview) loads each service's /openapi.yaml through
   that connection and proposes the operations. The pack keeps the proposals as they are, splits the mock's
   operations endpoints (/v1/ops/...) into their own registration and only turns column names into labels.
3. Every READ operation of the business registrations runs once through Capisco (POST /api/connectors/test).
"""
from __future__ import annotations

import os
import re
import secrets
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "authoring"))

import content_model as model  # noqa: E402
from capisco_api import Capisco, CapiscoError  # noqa: E402

KEYS_FILE = Path(os.environ.get("MOCK_RUN_DIR", HERE.parent / "data" / "mocks")) / "keys.env"


class PolicyRefused(SystemExit):
    pass


def base_url(name: str) -> str:
    spec = model.SERVICE_CONNECTIONS[name]
    return os.environ.get(spec["url_env"]) or f"http://127.0.0.1:{spec['default_port']}"


def api_key(name: str) -> str:
    spec = model.SERVICE_CONNECTIONS[name]
    value = os.environ.get(spec["key_env"])
    if not value and KEYS_FILE.exists():
        for line in KEYS_FILE.read_text().splitlines():
            if line.startswith(spec["key_env"] + "="):
                value = line.split("=", 1)[1].strip()
    if not value:
        raise SystemExit(f"{spec['key_env']} is not set and {KEYS_FILE} has none; start the mocks (make mocks) "
                         "or export the key of the service")
    return value


def secrets_token() -> str:
    """A random one-time password (the demo approver changes it at the first sign-in)."""
    return "Tmp-" + secrets.token_urlsafe(18)


def label(name: str) -> str:
    """bookedBalance -> Booked balance, p95LatencyMs -> P95 latency ms."""
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name).replace("_", " ").split()
    text = " ".join(w if w.isupper() and len(w) > 1 else w.lower() for w in words)
    return text[:1].upper() + text[1:]


def ensure_service_connections(api: Capisco) -> dict:
    """Creates or updates both connections; returns name -> base URL."""
    done = {}
    for name, spec in model.SERVICE_CONNECTIONS.items():
        body = {"name": name, "description": spec["description"], "baseUrl": base_url(name), "authMode": "HEADER",
                "headerName": spec["header"], "secret": api_key(name), "timeoutMs": spec["timeout_ms"],
                "active": True}
        found = api.find("/api/service-connections", name=name)
        if found:
            api.put(f"/api/service-connections/{found['id']}", body)
        else:
            api.post("/api/service-connections", body)
        done[name] = body["baseUrl"]
    return done


def explain_refusal(error: CapiscoError, name: str) -> str:
    message = error.body.get("message") if isinstance(error.body, dict) else str(error.body)
    return (f"Capisco refused {name} at {base_url(name)}: {message}. Capisco's egress policy must allow this host "
            "(capisco/README.md, 'Egress policy'): start Capisco with CONNECTOR_POLICY_JSON='{\"allowedHosts\":"
            "[\"<mock host>\"]}' for a private address, or, for mocks on this machine (127.0.0.1) only, with "
            "--app.connectors.test-loopback-enabled=true")


def preview(api: Capisco, service: str) -> dict:
    try:
        return api.post("/api/connectors/openapi/preview",
                        {"serviceConnection": service, "specPath": model.SERVICE_CONNECTIONS[service]["spec"]})
    except CapiscoError as error:
        if error.status in (403, 503, 502, 400):
            raise PolicyRefused(explain_refusal(error, service)) from None
        raise


def operations_for(proposals: list, ops: bool) -> list:
    chosen = []
    for proposal in proposals:
        if proposal["path"].startswith(model.OPS_PREFIX) != ops:
            continue
        if not proposal["importable"]:
            raise SystemExit(f"OpenAPI operation {proposal['id']} is not importable: {proposal['warnings']}")
        operation = dict(proposal["operation"])
        operation["columns"] = [dict(c, label=label(c["name"])) for c in operation.get("columns", [])]
        operation["params"] = [dict(p, label=label(p["name"])) for p in operation.get("params", [])]
        chosen.append(operation)
    return chosen


def register(api: Capisco) -> dict:
    """Imports and saves every connector; returns targetRef -> number of operations."""
    previews = {service: preview(api, service) for service in model.SERVICE_CONNECTIONS}
    existing = {d["targetRef"]: d for d in api.get("/api/connectors/definitions")}
    summary = {}
    for ref, spec in model.CONNECTORS.items():
        operations = operations_for(previews[spec["service"]]["operations"], spec["ops"])
        missing = sorted(set(model.REQUIRED_OPERATIONS[ref]) - {o["id"] for o in operations})
        if missing:
            raise SystemExit(f"the OpenAPI import of {spec['service']} lacks operations the pages use: {missing}")
        body = {"connector": "rest", "label": spec["label"], "serviceConnection": spec["service"],
                "operations": operations, "readRoles": spec["readRoles"], "writeRoles": spec["writeRoles"],
                "active": True, "expectedRevision": existing[ref]["revision"] if ref in existing else 0}
        try:
            api.put(f"/api/connectors/definitions/{ref}", body)
        except CapiscoError as error:
            if error.status == 403:
                raise PolicyRefused(explain_refusal(error, spec["service"])) from None
            raise
        summary[ref] = len(operations)
    return summary


def check(api: Capisco) -> dict:
    """Runs every READ operation of the pack's connectors once; returns operation -> rows or error text."""
    catalogue = api.get("/api/connectors")
    problems = {t["targetRef"]: t["problem"] for t in catalogue["targets"] if t["targetRef"] in model.CONNECTORS}
    results = {}
    for ref, problem in problems.items():
        if problem:
            results[f"connector.{ref}"] = f"ERROR {problem}"
    for operation in catalogue["operations"]:
        if operation["targetRef"] not in model.CONNECTORS or operation["kind"] != "READ":
            continue
        params = {}
        for param in operation["params"]:
            value = model.SAMPLE_PARAMS.get(param["name"])
            if param["required"] and value is None:
                params = None
                break
            if param["required"]:
                params[param["name"]] = value
        if params is None:
            continue
        try:
            answer = api.post("/api/connectors/test", {"operation": operation["id"], "params": params, "limit": 5})
            results[operation["id"]] = len(answer.get("rows") or [])
        except CapiscoError as error:
            detail = error.body.get("message") if isinstance(error.body, dict) else error.body
            results[operation["id"]] = f"ERROR {detail}"
    return results


def remove(api: Capisco) -> list:
    removed = []
    for definition in api.get("/api/connectors/definitions"):
        if definition["targetRef"] in model.CONNECTORS:
            api.delete(f"/api/connectors/definitions/{definition['targetRef']}"
                       f"?expectedRevision={definition['revision']}")
            removed.append(definition["targetRef"])
    for name in model.SERVICE_CONNECTIONS:
        found = api.find("/api/service-connections", name=name)
        if found:
            api.delete(f"/api/service-connections/{found['id']}")
            removed.append(name)
    return removed
