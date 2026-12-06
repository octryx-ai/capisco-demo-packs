"""Builds every page layout of the Banking Operations application as JSON text."""
from __future__ import annotations

import json

import page_calls
import page_cockpit
import page_customer
import page_operations


def layouts(datasets: dict, page_ids: dict) -> dict:
    built = {
        "Service map": page_operations.service_map(datasets, page_ids),
        "Payment desk": page_customer.payment_desk(datasets, page_ids),
        "Customer 360": page_customer.customer_360(datasets, page_ids),
        "Standing orders": page_operations.standing_orders(datasets, page_ids),
        "Service health": page_cockpit.health(datasets),
        "Service calls": page_calls.service_calls(datasets, page_ids),
        "Payments and cards": page_cockpit.analytics(datasets, page_ids),
    }
    return {name: json.dumps(layout, indent=1, ensure_ascii=False) for name, layout in built.items()}
