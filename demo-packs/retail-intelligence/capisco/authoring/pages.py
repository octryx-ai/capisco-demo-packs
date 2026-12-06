"""Entry point that builds every page of the Commerce application as layout JSON text."""
from __future__ import annotations

import json

import page_catalogue
import page_explore
import page_customer360
import page_product360
import page_returns


def layouts(datasets: dict, page_ids: dict) -> dict:
    built = {"Explore": page_explore.explore(datasets, page_ids),
             "Product catalogue": page_catalogue.catalogue(datasets, page_ids),
             "Customer 360": page_customer360.customer_360(datasets, page_ids),
             "Product 360": page_product360.product_360(datasets, page_ids),
             "Returns queue": page_returns.returns_queue(datasets, page_ids)}
    return {name: json.dumps(layout, indent=1, ensure_ascii=False) for name, layout in built.items()}
