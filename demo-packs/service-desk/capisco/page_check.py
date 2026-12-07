"""Checks installed pages as a viewer loads them: the static page check, then every query of the published layout.

SQL queries run through POST /api/appbuilder/v2/pages/{id}/run and provider queries (connectors, the conversation
store) through POST /api/page-providers/{providerId}/query, the browser's paths. Placeholders get realistic values:
an open ticket for the ticket pages, values from the rows of other queries for live bindings and the selection, the
one row of its context query for a query bound to a record, and empty filters ('All'). ${user.username} is filled by
the server with the signed-in user.
"""
from __future__ import annotations

import json
import re

PLACEHOLDER = re.compile(r"\$\{([^}]+)}")
QUERY_BINDING = re.compile(r"\{\{queries\.(\w+)\.data\[0\]\.(\w+)}}")
VARIABLE_BINDING = re.compile(r"\{\{variables\.[\w.]+}}")
# Values a first-time viewer has (or types); every other filter starts empty ('All').
DEFAULTS = {"filter.service": "CI-1001"}


def _layout(api, page_id: int) -> dict:
    return json.loads(api.get(f"/api/appbuilder/v2/pages/{page_id}/layout?published=true")["layoutJson"])


def _text_of(q: dict) -> str:
    return "\n".join(str(v) for v in (q.get("params") or {}).values()) if q.get("kind") == "provider" else q["sql"]


def _run(api, page_id: int, q: dict, values: dict) -> list:
    if q.get("kind") == "provider":
        params = {}
        for key, template in (q.get("params") or {}).items():
            resolved = PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), "")), str(template))
            if resolved != "":
                params[key] = resolved
        answer = api.post(f"/api/page-providers/{q['providerId']}/query",
                          {"queryName": q["name"], "pageId": page_id, "params": params, "limit": q.get("limit") or 200})
    else:
        answer = api.post(f"/api/appbuilder/v2/pages/{page_id}/run",
                          {"template": q["sql"], "queryName": q["name"], "componentId": "install-check",
                           "datasetId": q["datasetId"], "values": values, "limit": q.get("limit") or 200})
    rows = answer.get("rows") if isinstance(answer, dict) else None
    return rows if rows is not None else (answer.get("data") or [])


def sample_ticket(api, page_ids: dict) -> None:
    """An open ticket for param.ticket_id, taken from the queue page as a viewer sees it."""
    if "Service desk" not in page_ids:
        return
    for q in _layout(api, page_ids["Service desk"]).get("queries") or []:
        if q["name"] == "queue":
            values = {name: "" for name in set(PLACEHOLDER.findall(q["sql"]))}
            rows = _run(api, page_ids["Service desk"], q, values)
            if rows:
                DEFAULTS["param.ticket_id"] = rows[0]["ticket_id"]
                DEFAULTS["param.ticket"] = rows[0]["ticket_id"]


def check_page(api, page_id: int, samples: dict) -> dict:
    """Runs one page; `samples` holds values found so far (column name -> value) and is extended."""
    static = api.get(f"/api/appbuilder/v2/pages/{page_id}/check")
    report = {"pageId": page_id, "staticErrors": static.get("errors", 0), "staticHints": static.get("hints", 0),
              "findings": [f.get("message") or f.get("code") for f in static.get("findings", [])
                           if str(f.get("severity", "")).lower() == "error"], "queries": {}}
    pending = list(_layout(api, page_id).get("queries") or [])
    results = {}
    for _ in range(3):
        waiting = []
        for q in pending:
            context = q.get("contextQuery")
            if context and context not in results:
                waiting.append(q)
                continue
            if context:
                # Like the browser: the query takes its values from the one row of its record, or does not run.
                row = (results[context] or [None])[0] or {}
                names = set(PLACEHOLDER.findall(_text_of(q)))
                if not all(row.get(name) not in (None, "") for name in names):
                    results[q["name"]] = []
                    report["queries"][q["name"]] = {"rows": 0, "ok": True, "kind": "provider",
                                                    "note": "its record gives no value, so it does not run"}
                    continue
                try:
                    results[q["name"]] = rows = _run(api, page_id, q, {name: row[name] for name in names})
                    report["queries"][q["name"]] = {"rows": len(rows), "ok": True, "kind": "provider"}
                except Exception as error:  # reported, not raised
                    report["queries"][q["name"]] = {"ok": False, "error": str(error)[:400]}
                continue
            values, missing = {}, []
            for name in set(PLACEHOLDER.findall(_text_of(q))):
                if name in DEFAULTS:
                    values[name] = DEFAULTS[name]
                elif name.startswith(("filter.", "input.", "param.")) or name == "user.username":
                    values[name] = ""
                elif name in samples:
                    values[name] = samples[name]
                else:
                    missing.append(name)
            for binding in VARIABLE_BINDING.findall(_text_of(q)):
                values[binding] = ""  # No workflow result exists when the page opens.
            for binding in QUERY_BINDING.finditer(_text_of(q)):
                query_name, field = binding.groups()
                if query_name not in results:
                    missing.append(query_name)
                else:
                    first = (results[query_name] or [{}])[0]
                    values[binding[0]] = first.get(field, "")
            if missing:
                waiting.append(q)
                continue
            try:
                rows = _run(api, page_id, q, values)
                results[q["name"]] = rows
                report["queries"][q["name"]] = {"rows": len(rows), "ok": True,
                                                "kind": "provider" if q.get("kind") == "provider" else "sql"}
                for key, value in (rows[0] if rows else {}).items():
                    samples.setdefault(key, value)
            except Exception as error:  # reported, not raised: the installer prints every failing query
                report["queries"][q["name"]] = {"ok": False, "error": str(error)[:400]}
        pending = waiting
        if not pending:
            break
    for q in pending:
        report["queries"][q["name"]] = {"ok": False, "error": "no value for its placeholders"}
    report["ok"] = report["staticErrors"] == 0 and all(r["ok"] for r in report["queries"].values())
    return report


def check_pages(api, page_ids: dict) -> dict:
    samples: dict = {}
    sample_ticket(api, page_ids)
    return {name: check_page(api, page_id, samples) for name, page_id in page_ids.items()}
