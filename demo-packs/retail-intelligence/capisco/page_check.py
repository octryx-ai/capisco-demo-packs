"""Checks installed pages as a viewer loads them: the static page check, then every query of the published layout.

Queries run through POST /api/appbuilder/v2/pages/{id}/run, the browser's path, with placeholder values taken
from the rows of other queries.
"""
from __future__ import annotations

import json
import re

PLACEHOLDER = re.compile(r"\$\{([^}]+)}")
# Filter values a first-time viewer has; every other filter starts empty ('All').
FILTER_DEFAULTS = {"filter.period": "364", "filter.status": "requested", "param.pairs": "12"}


def _layout(api, page_id: int) -> dict:
    return json.loads(api.get(f"/api/appbuilder/v2/pages/{page_id}/layout?published=true")["layoutJson"])


def _run(api, page_id: int, q: dict, values: dict) -> dict:
    body = {"template": q["sql"], "queryName": q["name"], "componentId": "install-check",
            "datasetId": q["datasetId"], "values": values, "limit": q.get("limit") or 200}
    return api.post(f"/api/appbuilder/v2/pages/{page_id}/run", body)


def check_page(api, page_id: int, samples: dict) -> dict:
    """Runs one page; `samples` holds values found so far (column name -> value) and is extended."""
    static = api.get(f"/api/appbuilder/v2/pages/{page_id}/check")
    report = {"pageId": page_id, "staticErrors": static.get("errors", 0), "staticHints": static.get("hints", 0),
              "findings": [f.get("message") or f.get("code") for f in static.get("findings", [])
                           if str(f.get("severity", "")).lower() == "error"], "queries": {}}
    pending = list(_layout(api, page_id).get("queries") or [])
    # Queries without selection placeholders first; their rows supply values for the others.
    for _ in range(3):
        waiting = []
        for q in pending:
            names = set(PLACEHOLDER.findall(q["sql"]))
            values, missing = {}, []
            for name in names:
                if name in FILTER_DEFAULTS:
                    values[name] = FILTER_DEFAULTS[name]
                elif name.startswith("filter."):
                    values[name] = ""
                elif name.split(".")[-1] in samples:
                    values[name] = samples[name.split(".")[-1]]
                else:
                    missing.append(name)
            if missing:
                waiting.append(q)
                continue
            try:
                answer = _run(api, page_id, q, values)
                rows = answer.get("rows") if isinstance(answer, dict) else None
                rows = rows if rows is not None else (answer.get("data") or [])
                report["queries"][q["name"]] = {"rows": len(rows), "ok": True}
                for found in rows[:50]:
                    for key, value in found.items():
                        if value not in (None, ""):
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
    # Explore yields customer ids and stock codes, which the 360 pages need as page parameters.
    return {name: check_page(api, page_id, samples) for name, page_id in page_ids.items()}
