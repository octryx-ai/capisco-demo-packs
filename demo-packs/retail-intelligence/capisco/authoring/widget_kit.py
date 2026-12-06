"""Builders for the analytic widgets of the cockpit and the 360 pages, plus tab placement and lazy queries."""
from __future__ import annotations

from layout_kit import as_json, widget

# One colour per RFM segment, category and refund status wherever a widget lets the colour be fixed.
SEGMENT_COLORS = {"Champions": "#2f7d5b", "Loyal": "#5fa883", "Potential loyalists": "#3b6fb6", "New": "#3aa0c8",
                  "Promising": "#8fb3e3", "Needs attention": "#d79535", "About to sleep": "#e8913b",
                  "At risk": "#d0562f", "Hibernating": "#9aa3ad", "Lost": "#7d4b4b"}
CATEGORY_COLORS = {"Kitchen and dining": "#3b6fb6", "Home decor": "#a3492f", "Bags and storage": "#2f7d5b",
                   "Paper and craft": "#d79535", "Lights and candles": "#e8743b", "Toys and kids": "#d6589a",
                   "Seasonal": "#c0392b", "Garden and outdoor": "#6aa84f", "Fashion and accessories": "#3aa0c8",
                   "Other": "#9aa3ad"}
# Lucide names for the catalogue cards. The graph draws only icons of the built-in line set (a Lucide name would
# render after the drawing and never reach the node), so GRAPH_ICONS picks the closest built-in glyph per category.
CATEGORY_ICONS = {"Kitchen and dining": "Utensils", "Home decor": "Home", "Bags and storage": "ShoppingBag",
                  "Paper and craft": "Scissors", "Lights and candles": "LampDesk", "Toys and kids": "ToyBrick",
                  "Seasonal": "Gift", "Garden and outdoor": "Sprout", "Fashion and accessories": "Shirt",
                  "Other": "Package"}
GRAPH_ICONS = {"Kitchen and dining": "restaurant", "Home decor": "address", "Bags and storage": "grocery",
               "Paper and craft": "email", "Lights and candles": "jewelry", "Toys and kids": "games",
               "Seasonal": "entertainment", "Garden and outdoor": "location", "Fashion and accessories": "fashion",
               "Other": "unknown"}
STATUS_COLORS = {"requested": "#3b6fb6", "approved": "#3f8f6b", "rejected": "#c0392b", "refunded": "#9aa3ad"}
REGION_COLORS = {"United Kingdom": "#3b6fb6", "Europe": "#a3492f", "Rest of world": "#d79535", "Unknown": "#9aa3ad"}
# Key figure tiles: label, value, % delta and a sparkline of the last 12 weeks.
TILE_HEIGHT = 132
# Notes under a drawing (truncation, zoom hints) go into the title tooltip; titles stay the only text.
QUIET = {"showNotes": "false"}


def sized(item: dict, height: int) -> dict:
    """A fixed tile height in px; frame widgets (heatmap, map, chord, graph ...) fill the tile."""
    item["flowHeight"] = height
    return item


def lazy(query: dict) -> dict:
    """A query of a non-default tab: it runs when a widget that shows it mounts, i.e. when the tab opens."""
    query.update(runOnLoad=False, loadOnFirstUse=True)
    return query


def place(rows: list, tab: str | None = None) -> list:
    """Lays rows of widgets onto the 12-column grid (columnRow = row index) and assigns them to a section tab."""
    placed = []
    for index, items in enumerate(rows):
        column = 0
        for item in items:
            item.update(column=column, columnRow=index)
            column += item["columnSpan"]
            if tab:
                item["properties"]["sectionTab"] = tab
            placed.append(item)
        if column > 12:
            raise ValueError(f"row {index} of tab {tab} spans {column} columns")
    return placed


def tabbed(container_id: str, tabs: list, components: list, default: str) -> dict:
    """A 12-column container whose widgets are split over section tabs [(id, label)]."""
    return {"id": container_id, "type": "container", "layout": "1", "layoutType": "columns", "columnCount": 12,
            "columnGap": 14, "stackGap": 14, "minColumnWidth": 70, "columnFlow": "rows", "components": components,
            "sectionTabs": as_json([{"id": i, "label": label} for i, label in tabs]), "defaultSectionTab": default}


def bignumber(widget_id, label, query, span, value, compare="", trend="", time="", fmt="compact", decimals="1",
              unit="", compare_label="", invert=False, height=TILE_HEIGHT):
    """A key figure with delta against `compare` and a sparkline of `trend` (weekly history, 12 points).

    No description line and no absolute difference: a tile is label, value, % delta and sparkline."""
    return sized(widget(widget_id, "bignumber", 0, span, "", label=label, queryName=query,
                        valueField=value, agg="first", compareField=compare, compareLabel=compare_label,
                        trendField=trend, timeField=time, format=fmt, decimals=decimals, unit=unit,
                        showSparkline="true" if trend else "false", showAbsoluteDelta="false",
                        invertDelta="true" if invert else "false"), height)


def kpi(widget_id, label, query, span, value, fmt="", unit="", icon="", decimals="0"):
    """A stat tile for a figure without history, label as written like the bignumber tiles."""
    return widget(widget_id, "stat", 0, span, "", label=label, queryName=query, valueField=value, agg="first",
                  format=fmt, unit=unit, icon=icon, decimals=decimals, invertTrendColor="false", clickEvent="",
                  uppercaseLabel="false")


def heatmap(widget_id, title, query, span, x, y, value, height=320, x_sort="", y_sort="", agg="sum"):
    """Cells show the value as delivered (no format setting in Capisco 0.0.3), so queries round it."""
    props = dict(queryName=query, xField=x, yField=y, valueField=value, agg=agg, maxCells="2500", **QUIET)
    if x_sort:
        props["xSortField"] = x_sort
    if y_sort:
        props["ySortField"] = y_sort
    return sized(widget(widget_id, "heatmap", 0, span, title, **props), height)


def treemap(widget_id, title, query, span, label, value, group="", height=360, limit="100"):
    """Each group names itself in its top-left tile (Capisco 0.0.3)."""
    return sized(widget(widget_id, "treemap", 0, span, title, queryName=query, labelField=label, valueField=value,
                        groupField=group, dataLimit=limit, **QUIET), height)


def histogram(widget_id, title, query, span, value, group="", bin_width="", bins="20", log=False, height=320,
              colors=None):
    return sized(widget(widget_id, "histogram", 0, span, title, queryName=query, valueField=value, groupField=group,
                        groupMode="stacked", bins=bins, binWidth=bin_width, logScale="true" if log else "false",
                        showMarkers="false", dataLimit="20000", maxGroups="10", colorMap=as_json(colors or {}),
                        **QUIET), height)


def world_map(widget_id, title, query, span, country, value, region="europe", fmt="compact", height=420, link=None):
    """A choropleth of ISO alpha-2 codes; a click opens nothing unless `link` names a page parameter."""
    props = dict(queryName=query, mapLevel="countries", countryField=country, valueField=value, agg="sum",
                 valueFormat=fmt, region=region, colorSteps="6", exportMenu="false", **QUIET)
    if link:
        props.update(pointClick="param", pointParam=link)
    return sized(widget(widget_id, "choropleth", 0, span, title, **props), height)


def chord(widget_id, title, query, span, height=420):
    return sized(widget(widget_id, "chord", 0, span, title, queryName=query, sourceField="source",
                        targetField="target", valueField="value", dataLimit="500", **QUIET), height)


def affinity_graph(widget_id, title, query, span, height=460, focus="", colors=None, page_id=None, wide=False,
                  edge_labels=False, style="classic"):
    """Products as nodes coloured by category, with lift-based edge colours and product alert rings.

    Captions are the short names of the query; the node card names the product in full and, with `page_id`, offers
    a link into Product 360 (a link, not a workflow button). `wide` spreads the drawing over a large tile."""
    props = dict(queryName=query, format="edges", sourceField="source", targetField="target",
                 sourceLabelField="source_label", targetLabelField="target_label",
                 sourceTitleField="source_title", targetTitleField="target_title",
                 sourceGroupField="source_group",
                 targetGroupField="target_group", weightField="weight", edgeLabelField="edge_label",
                 layout="cose", maxNodes="80", graphStyle=style, toolbar="basic",
                 showEdgeLabels="true" if edge_labels else "false",
                 nodeColors=as_json(colors or CATEGORY_COLORS), legendFilter="true", nodeIcons="true",
                 nodeCard="true", typeIcons=as_json(GRAPH_ICONS), defaultIcon="unknown",
                 sourceHighlightField="source_state", targetHighlightField="target_state",
                 highlightColors=as_json({"alert": "#a9281d"}),
                 edgeColorField="affinity", edgeColors=as_json({"Strong lift": "#a3492f", "Regular lift": "#d5a582"}),
                 nodeDetailFields=as_json([{"field": "source_revenue", "targetField": "target_revenue",
                                            "label": "Net sales 365 d", "format": "currency:GBP:0"}]),
                 edgeTooltipFields=as_json([{"field": "together", "label": "Orders together", "format": "integer"},
                                            {"field": "lift", "label": "Lift", "format": "decimal:1"},
                                            {"field": "confidence_ab", "label": "Confidence", "format": "percent:0"}]),
                 **QUIET)
    if wide:
        props.update(densityDefault="wide", layoutDefault="free", nodeScale="1.3")
    if page_id:
        # Only navigation links: the owner rule reserves buttons for workflows. A node keeps the row it was first
        # seen in, so each side reads its own stock code column.
        props["nodeActions"] = as_json([
            {"label": "Product 360", "icon": "search", "side": "source",
             "link": {"pageId": page_id, "params": {"stock_code": "source"}, "requiredParams": ["stock_code"]}},
            {"label": "Product 360", "icon": "search", "side": "target",
             "link": {"pageId": page_id, "params": {"stock_code": "target"}, "requiredParams": ["stock_code"]}}])
    if focus:
        props["focusNode"] = focus
    return sized(widget(widget_id, "graph", 0, span, title, **props), height)


def signal_list(widget_id, title, query, span, signals: list, tone="concern", empty=""):
    return widget(widget_id, "signallist", 0, span, title, queryName=query, tone=tone, signals=as_json(signals),
                  sourcePlacement="row", emptyText=empty)


def reference_comparison(widget_id, title, query, span, count_field, fields: list, insufficient=""):
    """No notice line: without a sourceNotice Capisco 0.0.3 draws no box."""
    return widget(widget_id, "referencecomparison", 0, span, title, queryName=query, countField=count_field,
                  minimumCount="3", maximumCount="100000", fields=as_json(fields), sourceNotice="",
                  insufficientText=insufficient or "Too few customers in this segment for a comparison.")


def event_timeline(widget_id, title, query, span, lanes: str, height=420, empty="No events", **extra):
    props = dict(queryName=query, timelineStyle="lanes", timeField="started_at", endField="ended_at",
                 labelField="", labelFormat="text", colorField="tone", laneField="lane", laneOrder=lanes,
                 idField="ref_id", timeZone="UTC", zoom="true", showRangeControl="true", clickAction="select",
                 topLabels="0",
                 colors=as_json({"critical": "critical", "warning": "warning", "good": "good", "info": "#3b6fb6"}),
                 tooltipFields=as_json([{"field": "title", "label": "What"}, {"field": "detail", "label": "Detail"}]),
                 emptyText=empty, **QUIET)
    props.update(extra)
    return sized(widget(widget_id, "eventtimeline", 0, span, title, **props), height)


def funnel(widget_id, label, query, span, height=320):
    return sized(widget(widget_id, "funnel", 0, span, "", label=label, queryName=query, stages="",
                        labelField="label", valueField="items", format="integer", decimals="0", **QUIET), height)
