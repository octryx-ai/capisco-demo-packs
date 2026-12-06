"""Searchable product cards with links into the full product record."""
from __future__ import annotations

import cockpit_sql as sales
from layout_kit import filterbar, heading, page, query, row, select_filter, widget
from widget_kit import CATEGORY_ICONS

SEARCH_LIMIT = 96
ICONS = "CASE category " + " ".join(f"WHEN '{category}' THEN '{icon}'" for category, icon in CATEGORY_ICONS.items()) + " END"
CARDS = f"""SELECT stock_code, description, category, {ICONS} AS category_icon,
       to_char(list_price, 'FM999G999G990D00') AS price_gbp,
       to_char(net_revenue_365, 'FM999G999G990') AS revenue_gbp
FROM {sales.C}.product_summary
WHERE {sales.category()} AND ('${{filter.search}}' = '' OR
      strpos(lower(stock_code || ' ' || coalesce(description, '')), lower('${{filter.search}}')) > 0)
ORDER BY CASE WHEN lower(stock_code) = lower('${{filter.search}}') THEN 0 ELSE 1 END,
         CASE WHEN '${{filter.sort}}' = 'name' THEN description END, revenue_rank, stock_code
LIMIT {SEARCH_LIMIT}"""


def catalogue_cards(ds: dict, ids: dict) -> tuple:
    queries = [
        query("category_options", ds["Products"], sales.CATEGORY_OPTIONS, "Categories for the catalogue"),
        query("catalogue_cards", ds["Products"], CARDS, "Matching products ordered for browsing", limit=SEARCH_LIMIT),
    ]
    filters = filterbar("catalogue-filters", [
        {"name": "search", "label": "Product name or code", "type": "text"},
        {"name": "category", "label": "Category", "type": "select", "optionsQuery": "category_options",
         "valueField": "value", "labelField": "label"},
        select_filter("sort", "Sort by", [("revenue", "Net revenue"), ("name", "Product name")], "revenue")
        | {"allowAll": False},
    ])
    href = f"/appbuilder/{ids['Product 360']}/view?stock_code=" + "{{row.stock_code}}"
    body = (
        '<div style="width:min(235px,65vw);min-height:72px">'
        f'<a style="font-weight:650;color:var(--apb-heading)" href="{href}">{{{{row.description}}}}</a>'
        '<div style="font-size:12px;color:var(--apb-muted)">{{row.stock_code}}</div>'
        '<p style="margin:10px 0 0"><strong>£{{row.price_gbp}}</strong>'
        '<span style="margin-left:10px;color:var(--apb-muted)">£{{row.revenue_gbp}} net sales</span></p></div>'
    )
    card = widget("catalogue-product", "card", 0, 1, body, title="{{row.category}}",
                  icon="{{row.category_icon}}", iconColor="#a3492f", padding="16", borderColor="#dfc3b5")
    catalogue = row("catalogue", [card], columns=1, repeatQuery="catalogue_cards", repeatKeyField="stock_code",
                    repeatLayout="inline", repeatLimit=SEARCH_LIMIT, repeatPageSize=12,
                    repeatEmptyText="No matching products. Try another product name, code or category.")
    return [row("catalogue-controls", [filters]), catalogue], queries


def catalogue(ds: dict, ids: dict) -> dict:
    cards, queries = catalogue_cards(ds, ids)
    return page("Product catalogue", [
        row("catalogue-title", [heading("catalogue-h1", "Product catalogue", level="h1", icon="Library")]),
        *cards,
    ], queries)
