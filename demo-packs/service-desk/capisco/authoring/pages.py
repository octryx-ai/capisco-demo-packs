"""Builds every page layout of the Service Desk workspace as JSON text."""
from __future__ import annotations

import json

import page_changes
import page_cmdb
import page_levels
import page_portal
import page_ticket
import page_work


def layouts(datasets: dict, page_ids: dict) -> dict:
    built = {
        "My work": page_work.my_work(datasets, page_ids),
        "Service desk": page_work.service_desk(datasets, page_ids),
        "Ticket": page_ticket.ticket(datasets, page_ids),
        "Changes": page_changes.changes(datasets, page_ids),
        "CMDB": page_cmdb.cmdb(datasets, page_ids),
        "Service levels": page_levels.service_levels(datasets, page_ids),
        "Self-service portal": page_portal.portal(datasets, page_ids),
    }
    return {name: json.dumps(layout, indent=1, ensure_ascii=False) for name, layout in built.items()}
