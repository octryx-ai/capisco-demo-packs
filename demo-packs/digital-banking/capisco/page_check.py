"""Checks installed pages as a viewer loads them: the static page check, then every query of the published layout.

SQL queries run through POST /api/appbuilder/v2/pages/{id}/run and connector queries through
POST /api/page-providers/{providerId}/query, the browser's paths. Placeholders get realistic values: a sample
customer for the page parameter, values from the rows of other queries for live bindings and the
selection, and empty filters ('All').
"""
from __future__ import annotations

import json
import re

PLACEHOLDER = re.compile(r"\$\{([^}]+)}")
QUERY_BINDING = re.compile(r"\{\{queries\.(\w+)\.data\[0\]\.(\w+)}}")
VARIABLE_BINDING = re.compile(r"\{\{variables\.[\w.]+}}")
# Values a first-time viewer has (or types); every other filter starts empty ('All').
DEFAULTS = {"filter.period": "28", "param.customer_id": "C-1152"}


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
            values, missing = {}, []
            for name in set(PLACEHOLDER.findall(_text_of(q))):
                if name in DEFAULTS:
                    values[name] = DEFAULTS[name]
                elif name.startswith(("filter.", "input.", "param.")):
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
                                                "kind": "connector" if q.get("kind") == "provider" else "sql"}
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
    return {name: check_page(api, page_id, samples) for name, page_id in page_ids.items()}
