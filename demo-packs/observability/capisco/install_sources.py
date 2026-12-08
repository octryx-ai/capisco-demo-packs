"""The open-source stack in Capisco: a service connection and a connector target per store (Loki, Tempo, Prometheus,
OpenSearch) and the application "Operations (open source stack)". Needs the four modules on Capisco's class path
and their hosts in the connector policy (README, "The open-source stack").
"""
from __future__ import annotations

import os

from capisco_api import Capisco

SOURCES = {
    "fernhill-loki": ("loki", "Fernhill logs (Loki)", "LOKI_PORT", "55447"),
    "fernhill-tempo": ("tempo", "Fernhill traces (Tempo)", "TEMPO_PORT", "55448"),
    "fernhill-prometheus": ("prometheus", "Fernhill metrics (Prometheus)", "PROMETHEUS_PORT", "55450"),
    "fernhill-search": ("search", "Fernhill logs (OpenSearch)", "OPENSEARCH_PORT", "55451"),
}
APP = {"name": "Operations (open source stack)", "slug": "operations-oss", "description": "The same pages on Loki, Tempo, Prometheus and OpenSearch",
       "icon": "Layers", "color": "#7961db", "type": "BUILDER", "active": True, "sortOrder": 61}


def ensure_connectors(api: Capisco) -> dict:
    """Connection and target per store; readers need the role USER (the shop users have it)."""
    host = os.environ.get("SOURCES_HOST", "127.0.0.1")
    present = {c["name"]: c for c in api.get("/api/service-connections")}
    for ref, (kind, label, port_var, port) in SOURCES.items():
        body = {"name": ref, "baseUrl": f"http://{host}:{os.environ.get(port_var, port)}", "authMode": "NONE",
                "description": label}
        if ref in present:
            api.put(f"/api/service-connections/{present[ref]['id']}", body)
        else:
            api.post("/api/service-connections", body)
        definitions = {d["targetRef"]: d for d in api.get("/api/connectors/definitions")}
        revision = definitions[ref]["revision"] if ref in definitions else 0
        api.put(f"/api/connectors/definitions/{ref}", {"connector": kind, "label": label, "serviceConnection": ref,
                                                         "operations": [], "readRoles": ["USER"], "writeRoles": [],
                                                         "active": True, "expectedRevision": revision})
    return {"logs": "connector:fernhill-loki", "search": "connector:fernhill-search", "traces": "connector:fernhill-tempo",
            "metrics": "connector:fernhill-prometheus"}
